"""The API the phone app talks to. Every view takes and returns JSON.

Two groups:
  * accounts and family data: sign-in, sync, family code, voting, download/delete my data
  * the "brain": the screens send what they know (kitchen, family, diary) and Python does the thinking
"""
import contextlib
import functools
import hashlib
import json
import logging
import re
import secrets
import string
from datetime import datetime, timedelta

from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.http import JsonResponse
from django.http.request import split_domain_port
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt, ensure_csrf_cookie

from . import (accounts, ai, assistant, catalog, cooking, dishnames, engine, errors, groceries, i18n, learn, missing, photos, planner, push,
               reminders, retention, report, seasons, supabase, weather, webphotos)
from .models import AiUsage, ChatThread, FamilyData, Household, PhoneCode, Poll, Profile, PushSubscription, SupportMessage, SupportRequest, Vote
from .security import ApiError, auth_config, check_code, clear_limit, client_ip, limited, normalize_phone, request_code, send_code

log = logging.getLogger('kitchen')
SMALL, STATE, PHOTO = 200 * 1024, 1024 * 1024, 8 * 1024 * 1024
CONSENT_ERROR = "Please agree to how Ballava stores your family's food and health details."


# ---------------------------------------------------------------- plumbing
def endpoint(methods=('POST',), limit=SMALL):
    """Turns a function(request, body) into a JSON API view with friendly errors."""
    def wrap(fn):
        @functools.wraps(fn)
        def view(request, *args, **kwargs):
            if request.method not in methods:
                return JsonResponse({'error': 'Use ' + ' or '.join(methods)}, status=405)
            lang = i18n.use(request.headers.get('X-Ballava-Lang', 'en'))  # the screen's language, for the words we send back
            try:
                return _answer(request, fn, body_limit=limit, args=args, kwargs=kwargs)
            finally:
                i18n.done(lang)
        # Every API response also hands the browser its CSRF cookie, which it sends back on changes.
        return ensure_csrf_cookie(view)
    return wrap


def _answer(request, fn, body_limit, args, kwargs):
    """Run one API function and turn what happens into a JSON answer, with friendly errors in the screen's language."""
    try:
        body = {}
        if request.method == 'POST':
            if len(request.body) > body_limit:
                raise ApiError(413, 'Request too large')
            try:
                body = json.loads(request.body or b'{}')
            except ValueError:
                raise ApiError(400, 'Invalid JSON') from None
            if not isinstance(body, dict):
                raise ApiError(400, 'Invalid JSON')
        result = fn(request, body, *args, **kwargs)
        return JsonResponse(result, safe=False)
    except ApiError as err:
        return JsonResponse(err.payload or {'error': i18n.t(err.message)}, status=err.status)
    except ValueError as err:
        return JsonResponse({'error': i18n.t(str(err) or 'Something was not right with that request.')}, status=400)
    except Exception:  # noqa: BLE001  never show internals to the user
        log.exception('API error on %s', request.path)
        return JsonResponse({'error': i18n.t('Something went wrong on the server.')}, status=500)


def app_user(request):
    """The family account this request acts for (several can be signed in on one browser; see kitchen/accounts.py),
    or None. Admin logins are kept out of the family app."""
    return accounts.current(request)


def require_user(request):
    user = app_user(request)
    if not user:
        raise ApiError(401, 'Please sign in first.')
    return user


def clean_name(value):
    return str(value or '').strip()[:60]


def public_user(user):
    return {'id': str(user.pk), 'name': user.first_name, 'email': user.email or None, 'phone': user.profile.phone, 'role': 'user'}


def household_info(user):
    h = user.profile.household
    if not h:
        return None
    people = list(h.people.order_by('user__date_joined').values_list('user__first_name', flat=True))
    return {'id': str(h.pk), 'name': h.name, 'inviteCode': h.invite_code, 'people': people}


def new_family_user(name, *, email=None, phone=None, password=None):
    username = email or f'phone:{phone}'
    user = User(username=username, email=email or '', first_name=name)
    if password:
        user.set_password(password)
    else:
        user.set_unusable_password()
    user.save()
    household = Household.objects.create(name=f"{name}'s family")
    Profile.objects.create(user=user, household=household, phone=phone, consent_at=timezone.now())
    return user


# ---------------------------------------------------------------- basics
@endpoint(methods=('GET',))
def health(request, body):
    on = bool(ai.ai_key())
    reminders.maybe_send()  # an uptime monitor that keeps the site awake also keeps the daily phone alerts on time
    return {'ok': True, 'ai': on, 'aiProvider': ai.provider_label() if on else None, 'retentionDays': retention.days(),
            'catalog': catalog.stamp(), 'version': '2.3.0'}  # `catalog` changes whenever admins change something


@endpoint()
def report_error(request, body):
    """An error in the app's screens on a phone (src/errors.js): logged, and passed on to Sentry when it's set up
    (kitchen/errors.py). Only what went wrong and where: never what was on the screen."""
    if limited('error-report:' + client_ip(request), 30, 3600):
        return {'ok': False}
    errors.phone_error(body.get('message'), body.get('where'), body.get('stack'), body.get('version'), request.headers.get('User-Agent'))
    return {'ok': True}


@endpoint(methods=('GET',))
def catalog_view(request, body):
    return catalog.public_catalog()


@endpoint(methods=('GET',))
def config_view(request, body):
    return {**auth_config(), 'supabase': supabase.public_config()}


# ---------------------------------------------------------------- sign-in
def own_passwords_only():
    if supabase.enabled():
        raise ApiError(403, 'Please use the sign-in on the Ballava screen. (Reload the page if you don\'t see it.)')


@endpoint()
def supabase_login(request, body):
    """Someone signed in with Supabase (email or Google): {accessToken, name, consent}. Starts their Ballava session.
    The first time, they must agree to how their data is stored: until then the answer is {needsConsent: true}."""
    if not supabase.enabled():
        raise ApiError(404, 'Supabase sign-in is not set up on this server.')
    if limited('supabase:' + client_ip(request), 40, 900):
        raise ApiError(429, 'Too many tries. Please wait 15 minutes and try again.')
    who = supabase.person(body.get('accessToken'))
    profile = Profile.objects.select_related('user').filter(supabase_id=who['id']).first()
    user, is_new = profile.user if profile else User.objects.filter(username=who['email']).first(), False
    if user and (user.is_staff or not user.is_active or not hasattr(user, 'profile')):
        raise ApiError(403, 'This account cannot sign in here.')
    if user and not profile:
        # They had a Ballava account before. Same email, proven to be theirs: it's the same person, with all their data.
        if not who['proven']:
            raise ApiError(409, 'An account with this email already exists. Please sign in with Google, or ask the owner to switch on "Confirm email" in Supabase.')
        Profile.objects.filter(pk=user.profile.pk).update(supabase_id=who['id'])
        user.set_unusable_password()  # the old password no longer opens anything
        user.save(update_fields=['password'])
    if not user:
        name = clean_name(body.get('name')) or who['name'] or who['email'].split('@')[0].capitalize()
        if not body.get('consent'):
            return {'needsConsent': True, 'name': name, 'email': who['email']}
        if limited('signup:' + client_ip(request), settings.SIGNUP_RATE_LIMIT, 3600):
            raise ApiError(429, 'Too many sign-ups from here. Please try again later.')
        with transaction.atomic():
            user, is_new = new_family_user(name, email=who['email']), True
            Profile.objects.filter(user=user).update(supabase_id=who['id'])
    elif user.email != who['email'] and not User.objects.filter(username=who['email']).exclude(pk=user.pk).exists():
        user.email = user.username = who['email']  # they changed it at Supabase
        user.save(update_fields=['email', 'username'])
    user = User.objects.get(pk=user.pk)
    accounts.sign_in(request, user)
    return {'user': public_user(user), 'isNew': is_new}


@endpoint()
def signup(request, body):
    own_passwords_only()
    ip = client_ip(request)
    if limited('signup:' + ip, settings.SIGNUP_RATE_LIMIT, 3600):
        raise ApiError(429, 'Too many sign-ups from here. Please try again later.')
    name = clean_name(body.get('name'))
    email = str(body.get('email') or '').strip().lower()
    password = str(body.get('password') or '')
    if not name:
        raise ApiError(400, 'Please enter your name.')
    try:
        from django.core.validators import validate_email
        validate_email(email)
    except ValidationError:
        raise ApiError(400, 'Please enter a valid email address.') from None
    if len(password) > 200:
        raise ApiError(400, 'That password is too long.')
    try:
        validate_password(password, User(username=email, email=email, first_name=name))
    except ValidationError as err:
        raise ApiError(400, ' '.join(err.messages)) from None
    if not body.get('consent'):
        raise ApiError(400, CONSENT_ERROR)
    if User.objects.filter(username=email).exists():
        raise ApiError(409, 'An account with this email already exists. Please sign in.')
    user = new_family_user(name, email=email, password=password)
    accounts.sign_in(request, user)
    return {'user': public_user(user), 'isNew': True}


@endpoint()
def login_view(request, body):
    own_passwords_only()
    email = str(body.get('email') or '').strip().lower()
    key = f'login:{email}:{client_ip(request)}'
    if limited(key, 6, 900):
        raise ApiError(429, 'Too many tries. Please wait 15 minutes and try again.')
    user = authenticate(request, username=email, password=str(body.get('password') or ''))
    if not user or user.is_staff or not hasattr(user, 'profile'):
        raise ApiError(401, 'That email or password is not right.')
    clear_limit(key)
    accounts.sign_in(request, user)
    return {'user': public_user(user)}


def _site_host(request):
    """This site's name (ballava.online), for the line in an SMS that lets the phone fill the code in by itself."""
    return split_domain_port(request.get_host())[0]


@endpoint()
def otp_request(request, body):
    """A code to sign in with a mobile number: {phone, channel: 'whatsapp' | 'sms'}."""
    return request_code(body.get('phone'), client_ip(request), body.get('channel'), _site_host(request))


@endpoint()
def otp_verify(request, body):
    phone = check_code(body.get('phone'), body.get('code'))
    profile = Profile.objects.select_related('user').filter(phone=phone).first()
    if profile and (not profile.user.is_active or profile.user.is_staff):
        raise ApiError(403, 'This account cannot sign in here.')
    is_new = profile is None
    if is_new:
        if not body.get('consent'):
            raise ApiError(400, CONSENT_ERROR)
        name = clean_name(body.get('name'))
        if not name:
            raise ApiError(400, 'Please enter your name.')
        user = new_family_user(name, phone=phone)
    else:
        user = profile.user
    PhoneCode.objects.filter(phone=phone).delete()
    accounts.sign_in(request, user)
    return {'user': public_user(user), 'isNew': is_new}


def _email_account(raw):
    """The family account with this email address, if it may sign in here."""
    email = str(raw or '').strip().lower()
    if not email or len(email) > 254:
        return None
    people = User.objects.filter(is_active=True, is_staff=False, profile__isnull=False).select_related('profile')
    return people.filter(username=email).first() or people.filter(email__iexact=email).first()


@endpoint()
def email_code_request(request, body):
    """Signing in to an email account with a code sent to the mobile number saved on it: {email, channel: 'whatsapp' | 'sms'}.
    (A code by email comes from Supabase itself.) Answers {sent, channel, to}, `to` being the number partly hidden."""
    email = str(body.get('email') or '').strip().lower()
    if limited('emailcode:' + client_ip(request), 20, 3600) or limited('emailcode:' + email, 6, 3600):
        raise ApiError(429, 'Too many codes requested. Please try again later.')
    user = _email_account(email)
    if not (user and user.profile.phone):
        raise ApiError(404, 'No mobile number is saved for this email. Get the code by email, or sign in with your password and add your number in Account.'
                       if supabase.enabled() else 'No mobile number is saved for this email. Sign in with your password, then add your number in Account.')
    return send_code(user.profile.phone, body.get('channel'), client_ip(request), _site_host(request))


@endpoint()
def email_code_verify(request, body):
    """{email, code}: the code sent to that account's mobile number. Signs in to the email account."""
    user = _email_account(body.get('email'))
    if not (user and user.profile.phone):
        raise ApiError(400, 'That code has expired. Please ask for a new one.')
    phone = check_code(user.profile.phone, body.get('code'))
    PhoneCode.objects.filter(phone=phone).delete()
    clear_limit('emailcode:' + str(body.get('email') or '').strip().lower())
    accounts.sign_in(request, user)
    return {'user': public_user(user)}


# ---------------------------------------------------------------- this account's mobile number
def _taken(phone, user):
    if Profile.objects.filter(phone=phone).exclude(user=user).exists():
        raise ApiError(409, 'This number is already used by another Ballava account.')


@endpoint()
def account_phone_request(request, body):
    """Adding or changing this account's mobile number: a code goes to the new number first. {phone, channel}"""
    user = require_user(request)
    phone = normalize_phone(body.get('phone'))
    if not phone:
        raise ApiError(400, 'Please enter a valid mobile number.')
    if phone == user.profile.phone:
        raise ApiError(400, 'That is already your mobile number.')
    _taken(phone, user)
    return send_code(phone, body.get('channel'), client_ip(request), _site_host(request))


@endpoint()
def account_phone_verify(request, body):
    """{phone, code}: the number is theirs, so it's saved on the account. Codes by WhatsApp or SMS can then sign them in."""
    user = require_user(request)
    phone = check_code(body.get('phone'), body.get('code'))
    _taken(phone, user)
    PhoneCode.objects.filter(phone=phone).delete()
    try:
        with transaction.atomic():
            Profile.objects.filter(user=user).update(phone=phone)
            if user.username.startswith('phone:'):  # an account made with a mobile number is known by it
                user.username = 'phone:' + phone
                user.save(update_fields=['username'])
    except IntegrityError:
        raise ApiError(409, 'This number is already used by another Ballava account.') from None
    return {'user': public_user(User.objects.select_related('profile').get(pk=user.pk))}


@endpoint()
def account_phone_remove(request, body):
    user = require_user(request)
    if not user.email:
        raise ApiError(400, "Your mobile number is how you sign in, so it can't be removed. You can change it instead.")
    Profile.objects.filter(user=user).update(phone=None)
    return {'user': public_user(User.objects.select_related('profile').get(pk=user.pk))}


@endpoint()
def logout_view(request, body):
    """Signs this tab's account out of this browser ({all: true}: every family account). Other accounts and an admin
    stay signed in. Returns the accounts still signed in here."""
    leaving = list(accounts.signed_in(request)) if body.get('all') is True else [u for u in [app_user(request)] if u]
    # This phone's alerts stop if they were for an account signing out (another account here may have them instead).
    removed = isinstance(body.get('pushEndpoint'), str) and leaving and         PushSubscription.objects.filter(endpoint=body['pushEndpoint'], user__in=leaving).delete()[0] > 0
    if body.get('all') is True:
        accounts.sign_out(request)
    elif leaving:
        accounts.sign_out(request, leaving[0].pk)
    return {'ok': True, 'accounts': [accounts.summary(u) for u in accounts.signed_in(request)], 'pushRemoved': bool(removed)}


# ------------------------------------------------------------ phone alerts
PUSH_PER_USER = 10


@endpoint(methods=('GET',))
def push_key(request, body):
    """The key a browser needs to sign up for phone alerts, or null when this server doesn't send them."""
    return {'key': push.public_key(), 'hour': settings.REMINDER_HOUR}


@endpoint()
def push_subscribe(request, body):
    """This phone wants the daily alert: keep what the browser gave (its push address and keys), and send a first message
    so they can see it works."""
    user = require_user(request)
    if not push.public_key():
        raise ApiError(503, "Phone alerts aren't set up on this server.")
    sub, keys = _dict(body.get('subscription')), _dict(_dict(body.get('subscription')).get('keys'))
    url, p256dh, auth = str(sub.get('endpoint') or ''), str(keys.get('p256dh') or ''), str(keys.get('auth') or '')
    try:
        ok = len(url) <= 1000 and push.allowed(url) and len(push.unb64u(p256dh)) == 65 and 16 <= len(push.unb64u(auth)) <= 64
    except ValueError:
        ok = False
    if not ok:
        raise ApiError(400, "This browser's alerts can't be used. Try Chrome, or add Ballava to your Home Screen on an iPhone.")
    try:
        tz = max(-840, min(840, int(body.get('tz', planner.INDIA))))
    except (TypeError, ValueError):
        tz = planner.INDIA
    lang = body.get('lang') if body.get('lang') in i18n.LANGS else 'en'
    PushSubscription.objects.update_or_create(endpoint=url, defaults={'user': user, 'p256dh': p256dh, 'auth': auth, 'lang': lang, 'tz': tz})
    for old in PushSubscription.objects.filter(user=user).order_by('-created_at')[PUSH_PER_USER:]:
        old.delete()
    if body.get('quiet') is True:  # the app keeping the language and time zone up to date, not someone turning alerts on
        return {'ok': True, 'sent': False}
    sent = push.send({'endpoint': url, 'p256dh': p256dh, 'auth': auth},
                     {'title': i18n.t('🔔 Phone alerts are on'), 'body': i18n.t("Ballava will tell you when food is about to go off or has gone off, staples run low, or a special day is coming."),
                      'url': reminders.URL, 'tag': 'ballava-hello'})
    return {'ok': True, 'sent': sent is True}


@endpoint()
def push_unsubscribe(request, body):
    """No more alerts on this phone."""
    user = require_user(request)
    PushSubscription.objects.filter(user=user, endpoint=str(body.get('endpoint') or '')).delete()
    return {'ok': True}


@csrf_exempt  # sent by the phone's service worker (public/sw.js), which has no page to take a CSRF token from; the signed note is the proof
@endpoint()
def push_act(request, body):
    """A button on the daily alert: {token: the alert's signed note, action: 'remove' or 'list'} (kitchen/reminders.py press)."""
    if limited('push-act:' + client_ip(request), 30, 3600):
        raise ApiError(429, 'Too many tries. Please try again later.')
    return reminders.press(body.get('token'), body.get('action'))  # answers in the family's language, from the note


@endpoint(methods=('GET', 'POST'))
def cron_reminders(request, body):
    """For a scheduler (cron-job.org, a Render cron job...): send the alerts that are due. Needs CRON_SECRET, in an
    X-Cron-Secret header (or ?key=)."""
    if not settings.CRON_SECRET:
        raise ApiError(404, 'Not found')
    given = request.headers.get('X-Cron-Secret') or request.GET.get('key') or ''
    if not secrets.compare_digest(given.encode(), settings.CRON_SECRET.encode()):
        raise ApiError(403, 'Not allowed')
    return reminders.send_due()


@endpoint(methods=('GET',))
def me(request, body):
    """Who this tab is signed in as. Also the other family accounts signed in on this browser (`accounts`, for "Continue
    as..."), and the admin's name when one is signed in here (`admin`). Both are left out when there are none."""
    retention.maybe_cleanup()  # once a day: remove what's older than 6 months
    reminders.maybe_send()  # phone alerts that are due, in the background
    user = app_user(request)
    extra = {}
    if (others := accounts.signed_in(request)):
        extra['accounts'] = [accounts.summary(u) for u in reversed(others)]  # most recent first
    if request.user.is_authenticated and request.user.is_staff:
        extra['admin'] = request.user.get_short_name() or request.user.get_username()
    if not user:
        return {'user': None, **extra}
    Profile.objects.filter(pk=user.profile.pk).update(last_seen=timezone.now())
    return {'user': public_user(user), 'household': household_info(user), 'supportUnread': support_unread(user), **extra}


# ---------------------------------------------------------------- family data
def read_state(user):
    return {'items': {row.key: {'value': row.value, 'version': row.version} for row in FamilyData.objects.filter(household=user.profile.household)}}


@endpoint(methods=('GET', 'POST'), limit=STATE)
def state(request, body):
    """GET: all of the family's data. POST {key, value, baseVersion}: save one piece.
    If someone else saved first, the answer is 409 with the latest copy, so the phone can merge and retry."""
    user = require_user(request)
    if request.method == 'GET':
        return read_state(user)
    key, value, base = body.get('key'), body.get('value'), body.get('baseVersion', 0)
    if key not in FamilyData.KEYS:
        raise ApiError(400, 'Unknown data type.')
    if value is None:
        raise ApiError(400, 'Nothing to save.')
    # Anything older than 6 months is never stored again, even if an old phone still has it.
    saved_ids = None
    if key == 'aiRecipes':
        saved = FamilyData.objects.filter(household=user.profile.household, key='savedDishes').values_list('value', flat=True).first()
        saved_ids = {s.get('id') for s in (saved or []) if isinstance(s, dict)}
    value = retention.prune_value(key, value, saved_ids=saved_ids)
    with transaction.atomic():
        row = FamilyData.objects.select_for_update().filter(household=user.profile.household, key=key).first()
        current = row.version if row else 0
        if current != base:
            raise ApiError(409, 'Someone else updated this.', {'error': 'Someone else updated this.', 'value': row.value if row else None, 'version': current})
        before = row.value if row else None
        if row:
            row.value, row.version = value, current + 1
            row.save()
        else:
            row = FamilyData.objects.create(household=user.profile.household, key=key, value=value, version=1)
    if key == 'pantry':
        missing.noticed(user.profile.household, before, value)  # items Ballava doesn't know: the admins are told
    return {'version': row.version}


def _leave_household(user):
    """Returns the household to delete if this user was the last one in it."""
    h = user.profile.household
    return h if h and not h.people.exclude(pk=user.profile.pk).exists() else None


@endpoint()
def join_household(request, body):
    user = require_user(request)
    if limited('join:' + client_ip(request), 15, 3600):
        raise ApiError(429, 'Too many tries. Please try again later.')
    target = Household.objects.filter(invite_code=str(body.get('code') or '').strip().upper()).first()
    if not target:
        raise ApiError(404, 'That family code is not right.')
    if target != user.profile.household:
        with transaction.atomic():
            orphan = _leave_household(user)
            Profile.objects.filter(pk=user.profile.pk).update(household=target)
            if orphan:
                orphan.delete()
    return {'ok': True}


@endpoint()
def rename_household(request, body):
    user = require_user(request)
    name = clean_name(body.get('name'))
    if not name:
        raise ApiError(400, 'Please enter a name.')
    Household.objects.filter(pk=user.profile.household_id).update(name=name)
    return {'ok': True}


@endpoint(methods=('GET',))
def export_account(request, body):
    user = require_user(request)
    polls = list(Poll.objects.filter(household=user.profile.household).values('title', 'date', 'slot', 'options'))
    return {'exportedAt': timezone.now().isoformat(), 'account': public_user(user), 'household': household_info(user),
            'data': read_state(user)['items'], 'polls': polls, 'chats': [chat_json(t) for t in user.chats.all()],
            'support': [support_json(t) for t in user.support_requests.prefetch_related('messages')]}


@endpoint()
def delete_account(request, body):
    user = require_user(request)
    if body.get('confirm') != 'DELETE':
        raise ApiError(400, 'Please type DELETE to confirm.')
    accounts.sign_out(request, user.pk)
    accounts.delete_account(user)
    return {'ok': True}


# ---------------------------------------------------------------- Help & support: problems and questions for the team
# Private to the person who sent them (not shared with the family). Admins answer them in the admin portal.
SUPPORT_SUBJECT, SUPPORT_TEXT = 100, 2000


def support_json(ticket):
    msgs = list(ticket.messages.all())
    seen = ticket.user_seen_at
    return {
        'id': ticket.pk, 'category': ticket.category, 'categoryLabel': ticket.get_category_display(), 'subject': ticket.subject,
        'status': ticket.status, 'statusLabel': ticket.get_status_display(),
        'createdAt': ticket.created_at.isoformat(), 'updatedAt': ticket.updated_at.isoformat(),
        'unread': any(m.from_team and (not seen or m.created_at > seen) for m in msgs),
        'messages': [{'fromTeam': m.from_team, 'text': m.text, 'at': m.created_at.isoformat()} for m in msgs],
    }


def support_unread(user):
    """How many of their requests have a reply from the team they haven't opened yet."""
    return (SupportMessage.objects.filter(ticket__user=user, from_team=True)
            .filter(Q(ticket__user_seen_at__isnull=True) | Q(created_at__gt=F('ticket__user_seen_at')))
            .values('ticket').distinct().count())


def support_text(value, most, empty_error):
    text = str(value or '').strip()
    if not text:
        raise ApiError(400, empty_error)
    if len(text) > most:
        raise ApiError(400, f'Please keep it under {most} characters.')
    return text


def own_ticket(user, number):
    ticket = SupportRequest.objects.filter(pk=number, user=user).first()
    if not ticket:
        raise ApiError(404, 'That support request was not found.')
    return ticket


@endpoint(methods=('GET', 'POST'))
def support(request, body):
    """GET: your support requests, newest first. POST {category, subject, message}: send a new one to the team."""
    user = require_user(request)
    if request.method == 'GET':
        tickets = user.support_requests.prefetch_related('messages').order_by('-updated_at')
        return {'requests': [support_json(t) for t in tickets]}
    subject = support_text(body.get('subject'), SUPPORT_SUBJECT, 'Please say in a few words what it is about.')
    message = support_text(body.get('message'), SUPPORT_TEXT, 'Please tell the team what happened.')
    category = body.get('category') if body.get('category') in dict(SupportRequest.CATEGORIES) else 'other'
    if limited(f'support:{user.pk}', 10, 86400):
        raise ApiError(429, "You've sent a lot of requests today. Please add to one you already sent, or try again tomorrow.")
    with transaction.atomic():
        ticket = SupportRequest.objects.create(user=user, category=category, subject=subject, user_seen_at=timezone.now(),
                                               device=request.headers.get('User-Agent', '')[:300])
        SupportMessage.objects.create(ticket=ticket, author=user, text=message)
    return {'request': support_json(ticket)}


@endpoint()
def support_reply(request, body, number):
    """Add to your request. Writing again on a resolved one opens it again."""
    user = require_user(request)
    ticket = own_ticket(user, number)
    text = support_text(body.get('text'), SUPPORT_TEXT, 'Please write your message.')
    if limited(f'support-reply:{user.pk}', 60, 3600):
        raise ApiError(429, 'Too many messages. Please wait a little and try again.')
    with transaction.atomic():
        SupportMessage.objects.create(ticket=ticket, author=user, text=text)
        if ticket.status == SupportRequest.RESOLVED:
            ticket.status, ticket.resolved_at = SupportRequest.OPEN, None
        ticket.user_seen_at = timezone.now()
        ticket.save()
    return {'request': support_json(ticket)}


@endpoint()
def support_resolve(request, body, number):
    """The person says their problem is solved."""
    ticket = own_ticket(require_user(request), number)
    if ticket.status != SupportRequest.RESOLVED:
        ticket.status, ticket.resolved_at = SupportRequest.RESOLVED, timezone.now()
        ticket.save()
    return {'request': support_json(ticket)}


@endpoint()
def support_read(request, body, number):
    """They opened it, so the team's replies are no longer new. (Doesn't move it up the list.)"""
    ticket = own_ticket(require_user(request), number)
    SupportRequest.objects.filter(pk=ticket.pk).update(user_seen_at=timezone.now())
    return {'ok': True}


# ---------------------------------------------------------------- Ballava Chef: your saved chats
MAX_CHATS, MAX_CHAT_MESSAGES = 50, 100
CHAT_ID = re.compile(r'[a-z0-9]{4,40}')
# What a saved message may hold (the same fields the phone shows). Anything else is dropped.
MESSAGE_TEXT = {'from': 10, 'text': 4000, 'recipeId': 60, 'warning': 200, 'source': 20, 'note': 300}
MESSAGE_LISTS = {'dishes': 60, 'shopping': 60, 'followups': 80, 'found': 60, 'added': 60}


def clean_message(m):
    if not isinstance(m, dict) or m.get('from') not in ('me', 'bot'):
        return None
    out = {k: str(m[k])[:n] for k, n in MESSAGE_TEXT.items() if m.get(k) not in (None, '')}
    out.update({k: [str(x)[:n] for x in m[k][:15]] for k, n in MESSAGE_LISTS.items() if isinstance(m.get(k), list) and m[k]})
    for k in ('error', 'done', 'undone', 'planned'):
        if m.get(k) is True:
            out[k] = True
    plan = m.get('plan')
    if isinstance(plan, dict) and isinstance(plan.get('days'), dict):  # a plan Chef made: dates and dish ids only
        out['plan'] = {'kind': 'week' if plan.get('kind') == 'week' else 'day',
                       'days': {str(d)[:10]: {**{s: str(v)[:60] for s, v in day.items()
                                                 if s in (*planner.SLOTS, 'fastFor', 'festival', 'sweet', 'special') and isinstance(v, str)},
                                              **({'vrat': {s: str(v)[:60] for s, v in day['vrat'].items() if s in planner.SLOTS}} if isinstance(day.get('vrat'), dict) else {}),
                                              **({'birthday': [str(x)[:40] for x in day['birthday'][:10]]} if isinstance(day.get('birthday'), list) else {}),
                                              **({'occasion': {'kind': str(day['occasion'].get('kind'))[:20], 'name': str(day['occasion'].get('name') or '')[:60]}}
                                                 if isinstance(day.get('occasion'), dict) else {})}
                                for d, day in list(plan['days'].items())[:7] if isinstance(day, dict)}}
    if isinstance(m.get('at'), (int, float)):
        out['at'] = int(m['at'])
    return out


def chat_json(thread):
    return {'id': thread.chat_id, 'title': thread.title, 'at': thread.at, 'messages': thread.messages}


@endpoint(methods=('GET', 'POST'), limit=STATE)
def chats(request, body):
    """GET: your saved chats with Ballava Chef, newest first. POST {id, title, at, messages}: save one."""
    user = require_user(request)
    if request.method == 'GET':
        return {'chats': [chat_json(t) for t in user.chats.all()[:MAX_CHATS]]}
    chat_id = str(body.get('id') or '')
    if not CHAT_ID.fullmatch(chat_id):
        raise ApiError(400, 'Unknown chat.')
    messages = [m for m in map(clean_message, _list(body.get('messages'))[-MAX_CHAT_MESSAGES:]) if m]
    try:
        at = int(body.get('at') or 0)
    except (TypeError, ValueError):
        at = 0
    thread, _ = ChatThread.objects.update_or_create(user=user, chat_id=chat_id, defaults={
        'title': str(body.get('title') or 'Chat')[:80], 'at': at, 'messages': messages})
    for old in user.chats.all()[MAX_CHATS:]:  # keep the newest 50
        old.delete()
    return {'ok': True, 'id': thread.chat_id}


@endpoint()
def delete_chats(request, body):
    """{id}: delete one chat. {all: true}: delete them all."""
    user = require_user(request)
    if body.get('all') is True:
        user.chats.all().delete()
    else:
        user.chats.filter(chat_id=str(body.get('id') or '')).delete()
    return {'ok': True}


# ---------------------------------------------------------------- family vote
def voter_key(request, raw):
    """Who is voting. A signed-in family member is always the same voter, on any device. Anyone else is known by a
    random id their phone keeps ("g:" in front, so nobody can pretend to be a signed-in person)."""
    user = app_user(request)
    if user:
        return f'u:{user.pk}'
    raw = str(raw or '').strip()[:60]
    return 'g:' + raw if raw else ''


def dish_facts(id_):
    """What helps someone choose. (A family's own AI recipes aren't in the recipe book, so they show just their name.)"""
    r = planner.lookup(id_, catalog.live()['extra'])
    return {'diet': r['diet'], 'time': r['time'], 'kcal': (r.get('nutrition') or {}).get('kcal')} if r else {}


def poll_json(poll, voter=''):
    """One meal's vote: the dishes, how many votes each has, who voted, and what this voter chose."""
    votes = list(poll.votes.order_by('pk').values_list('option_id', 'name', 'voter'))
    options = [{**o, **dish_facts(o['id']), 'votes': sum(1 for v in votes if v[0] == o['id']), 'voters': [v[1] for v in votes if v[0] == o['id'] and v[1]]}
               for o in poll.options]
    top = max([o['votes'] for o in options] + [0])
    return {'token': poll.token, 'title': poll.title, 'date': poll.date, 'slot': poll.slot, 'options': options,
            'closed': poll.closes_at < timezone.now(), 'total': len(votes),
            'leaders': [o['id'] for o in options if top and o['votes'] == top],
            'mine': next((v[0] for v in votes if voter and v[2] == voter), None)}


def find_poll(token):
    poll = Poll.objects.filter(token=token).first()
    if not poll:
        raise ApiError(404, 'This vote was not found.')
    return poll


def clean_options(raw):
    out = []
    for o in _list(raw)[:5]:
        if isinstance(o, dict) and o.get('id') and o.get('name') and str(o['id'])[:40] not in [x['id'] for x in out]:
            out.append({'id': str(o['id'])[:40], 'name': str(o['name'])[:80]})
    return out


def valid_date(value):
    try:
        return datetime.strptime(str(value), '%Y-%m-%d')
    except ValueError:
        return None


def vote_closes(date):
    """Voting stays open until the end of the day the meal is for (at least 12 hours from now)."""
    day = valid_date(date)
    if not day:
        return timezone.now() + timedelta(days=3)
    soonest, latest = timezone.now() + timedelta(hours=12), timezone.now() + timedelta(days=9)
    return min(max(timezone.make_aware(day + timedelta(days=1)), soonest), latest)


def share_base(request):
    """The address to put in a shared link. `localhost` only opens on this computer, so use PUBLIC_URL, or the first
    Wi-Fi address in DJANGO_ALLOWED_HOSTS."""
    if settings.PUBLIC_URL:
        return settings.PUBLIC_URL
    host, _, port = request.get_host().partition(':')
    if host in ('localhost', '127.0.0.1'):
        lan = next((h for h in settings.ALLOWED_HOSTS if re.fullmatch(r'\d{1,3}(\.\d{1,3}){3}', h) and not h.startswith('127.')), None)
        if lan:
            return f'http://{lan}' + (f':{port}' if port else '')
    return request.build_absolute_uri('/').rstrip('/')


def ballot_json(group, voter=''):
    """Every meal of a shared plan. A link to a single older vote works too."""
    polls = list(Poll.objects.filter(group=group).order_by('position')) or [find_poll(group)]
    return {'group': group, 'note': polls[0].note, 'meals': [poll_json(p, voter) for p in polls]}


LINK_LETTERS = string.ascii_letters + string.digits


def open_ballot(request, user, meals, note=''):
    if limited(f'poll:{user.pk}', 30, 3600):
        raise ApiError(429, 'Too many votes started. Please try again later.')
    group = ''.join(secrets.choice(LINK_LETTERS) for _ in range(10))  # short, so the one link in the message stays readable
    with transaction.atomic():
        for n, m in enumerate(meals):
            Poll.objects.create(token=secrets.token_hex(16), group=group, position=n, household=user.profile.household,
                                note=note, title=m['title'], date=m['date'], slot=m['slot'], options=m['options'], closes_at=vote_closes(m['date']))
    return {**ballot_json(group), 'shareBase': share_base(request)}


@endpoint()
def create_poll(request, body):
    """A vote about one meal."""
    user = require_user(request)
    options = clean_options(body.get('options'))
    if len(options) < 2:
        raise ApiError(400, 'A vote needs at least two dishes.')
    made = open_ballot(request, user, [{'title': str(body.get('title') or 'What should we eat?')[:100], 'options': options,
                                        'date': str(body.get('date') or '')[:10], 'slot': str(body.get('slot') or 'dinner')[:20]}])
    return {'token': made['meals'][0]['token'], 'group': made['group'], 'shareBase': made['shareBase']}


@endpoint()
def create_ballot(request, body):
    """Share a plan for voting: {meals: [{date, slot, options: [{id, name}]}]}, for a day or a week."""
    user = require_user(request)
    meals = []
    for m in _list(body.get('meals'))[:21]:
        if not isinstance(m, dict) or m.get('slot') not in planner.SLOTS or not valid_date(m.get('date')):
            raise ApiError(400, 'Unknown meal.')
        options = clean_options(m.get('options'))
        if len(options) >= 2:
            fast = str(m.get('fast') or '').strip()[:60]  # "Nomulu": everyone fasts that day
            meals.append({'title': planner.SLOT_LABEL[m['slot']] + (f' ({fast})' if fast else ''), 'date': m['date'], 'slot': m['slot'], 'options': options})
    if not meals:
        raise ApiError(400, 'A vote needs at least two dishes for a meal.')
    return open_ballot(request, user, meals, str(body.get('note') or '').strip()[:200])


@endpoint(methods=('GET',))
def get_ballot(request, body, group):
    return {**ballot_json(group, voter_key(request, request.GET.get('voter'))), 'shareBase': share_base(request)}


@endpoint(methods=('GET',))
def get_poll(request, body, token):
    return poll_json(find_poll(token), voter_key(request, request.GET.get('voter')))


@endpoint()
def cast_vote(request, body, token):
    if limited(f'vote:{token}:{client_ip(request)}', 120, 3600):
        raise ApiError(429, 'Too many votes. Please try again later.')
    poll = find_poll(token)
    if poll.closes_at < timezone.now():
        raise ApiError(410, 'This vote has closed.')
    voter = voter_key(request, body.get('voter'))
    if not voter:
        raise ApiError(400, 'Missing voter.')
    if not any(o['id'] == body.get('optionId') for o in poll.options):
        raise ApiError(400, 'Please choose one of the dishes.')
    user = app_user(request)
    name = clean_name(body.get('name')) or (user.first_name if user else '')
    Vote.objects.update_or_create(poll=poll, voter=voter, defaults={'option_id': body['optionId'], 'name': name})
    return poll_json(poll, voter)


def vote_link(request, group, choice=''):
    """The short link in a WhatsApp message. It gives WhatsApp a preview, then opens the voting page in the app.
    Nothing is counted here (WhatsApp itself opens links to preview them): the page casts the vote."""
    polls = list(Poll.objects.filter(group=group).order_by('position'))
    count = f'{len(polls)} meals to choose' if len(polls) > 1 else 'Choose your favourite'
    return render(request, 'kitchen/vote_link.html', {
        'about': (f'{polls[0].note} · ' if polls and polls[0].note else '') + count + '. No account needed.',
        'target': f'/#/vote/{group}' + (f'/{choice}' if choice else ''), 'image': share_base(request) + '/icon-512.png',
        'title': 'Vote: what should we eat?' if polls else 'This vote was not found'})


# ---------------------------------------------------------------- the brain
def _list(value):
    return value if isinstance(value, list) else []


def _dict(value):
    return value if isinstance(value, dict) else {}


def kitchen_items(body):
    """The kitchen the phone sent, as {id, ...} items. Plain ids are fine too; empty or odd entries are left out."""
    items = [{'id': p} if isinstance(p, str) else p for p in _list(body.get('pantry'))]
    return [p for p in items if isinstance(p, dict) and isinstance(p.get('id'), str) and p['id']]


def context(body):
    """Turns what the phone sent into the arguments the planner functions take."""
    live = catalog.live()
    try:
        tz = max(-840, min(840, int(body.get('tz', planner.INDIA))))
    except (TypeError, ValueError):
        tz = planner.INDIA
    history = [h for h in _list(body.get('history')) if isinstance(h, dict) and (h.get('date') or h.get('at'))]
    ratings = {}
    # A saved (hearted) dish counts like a 4-star rating until the family rates it, so it comes up a little more often.
    for s in _list(body.get('savedDishes')):
        if isinstance(s, dict) and isinstance(s.get('id'), str):
            ratings[s['id']] = 4
    for h in history:
        if h.get('rating') and h.get('recipeId'):
            ratings[h['recipeId']] = h['rating']
    ai_recipes = {k: v for k, v in _dict(body.get('aiRecipes')).items() if isinstance(v, dict) and v.get('ingredients')}
    pantry = kitchen_items(body)
    # Who fasts today decides who can eat what today. (No family added yet? Then it's the one person using the app.)
    members = [m for m in _list(body.get('members')) if isinstance(m, dict)]
    today = planner.day_key(None, tz)
    fast = fasting(body, members, today, today).get(today)
    if members or fast:
        members = [{**m, 'fasting': bool(fast) and (fast['all'] or m.get('name') in fast['who'])} for m in members or [{'name': 'Everyone'}]]
    return {
        'pantry': pantry,
        'members': members,
        'pins': [p for p in _list(body.get('pins')) if isinstance(p, dict) and 'recipeId' in p and 'weekday' in p],
        'log': planner.normalize_log(history, tz), 'ratings': ratings, 'tz': tz,
        'extra_recipes': live['recipes'], 'hidden': live['hidden'], 'extra': {**ai_recipes, **live['extra']},
    }


def fasting(body, members, start, today, days=1):
    """{date: who fasts}, only the days somebody does: weekly fasts, fasting festivals, and what the family chose for a day."""
    festivals, choices, not_kept = catalog.festivals(), _dict(body.get('fastDays')), [str(x) for x in _list(body.get('notKept'))]
    dates = [planner.add_days(start, i) for i in range(days)]
    return {d: f for d in dates if (f := planner.fast_on(d, members, festivals, choices, not_kept, today))}


def fast_text(fast):
    who = 'Everyone is' if fast['all'] else f"{' and '.join(map(str, fast['who']))} {'is' if len(fast['who']) == 1 else 'are'}"
    return f"{who} fasting today{' for ' + fast['festival'] if fast['festival'] else ''}"


def ranked(rows, limit=None):
    """Results for the screens: the recipe as its id (the phone already has the full recipe book)."""
    return [{**r, 'recipe': r['recipe']['id']} for r in rows[:limit]]


def _new_items(request, body, found, extra):
    """Items Ballava doesn't know yet: the AI adds them to the ingredient list (kitchen/learn.py). Then, when the phone sent
    its kitchen, the recipe-book dishes made with what was just added. Returns the answer's `found`, `extra`, `learned`
    (ingredients just added, for the phone's catalog) and `dishes`."""
    known, learned, extra = learn.learn(extra, lambda: _ai_allowed(request))
    found = found + [i for i in known if i not in found]
    dishes = []
    if isinstance(body.get('pantry'), list):
        live = catalog.live()
        members = [m for m in _list(body.get('members')) if isinstance(m, dict)]
        dishes = learn.dishes_with(found, kitchen_items(body), members, live['recipes'], live['hidden'])
    return {'found': found, 'extra': extra, 'learned': learned, 'dishes': dishes}


@endpoint(limit=STATE)
def parse_view(request, body):
    """Typed items: `found` known ingredients (spelling slips forgiven), `extra` new items of the family's own (not in the
    ingredient list yet), and `unknown` what was not taken (it didn't look like a food). With `learn`, the AI adds new
    items to the ingredient list first (they come back in `found` and `learned`), and with `pantry`, `dishes` made with them."""
    catalog.live()  # include ingredients that admins added
    text = str(body.get('text') or '')[:2000]
    found = engine.parse_ingredients(text)['found']
    more, extra, skipped = engine.kitchen_items(engine.split_items(text), leftovers=True)
    found, extra = found + [i for i in more if i not in found], extra[:30]
    if body.get('learn') is not True:
        return {'found': found, 'extra': extra, 'unknown': skipped}
    return {**_new_items(request, body, found, extra), 'unknown': skipped}


@endpoint(limit=STATE)
def suggest_view(request, body):
    live = catalog.live()
    members = [m for m in _list(body.get('members')) if isinstance(m, dict)]
    result = engine.suggest(pantry=kitchen_items(body), members=members, filters=_dict(body.get('filters')),
                            extra_recipes=live['recipes'], hidden=live['hidden'])
    slim = lambda r: {'id': r['recipe']['id'], 'name': r['recipe']['name'], 'time': r['recipe']['time'],  # noqa: E731
                      'missing': r['missing'], 'usesSoon': r['usesSoon'], 'notes': r['notes']}
    return {'ready': [slim(r) for r in result['ready']], 'almost': [slim(r) for r in result['almost']]}


@endpoint()
def chat_view(request, body):
    live = catalog.live()
    return engine.chat_reply(str(body.get('text') or '')[:1000], extra_recipes=live['recipes'], hidden=live['hidden'])


@endpoint()
def rescue_view(request, body):
    catalog.live()
    return engine.find_rescue(str(body.get('text') or ''))


@endpoint(limit=STATE)
def home(request, body):
    """The Cook screen: what to cook now, ranked so recent repeats go down and family goals go up."""
    ctx = context(body)
    today = planner.day_key(None, ctx['tz'])
    fast = fasting(body, ctx['members'], today, today).get(today)
    fasters, usual = planner.split_family(ctx['members'], fast)
    eating = ctx['members'] if fast and fast['all'] else usual
    params = dict(pantry=ctx['pantry'], members=eating, filters=_dict(body.get('filters')), ratings=ctx['ratings'],
                  extra_recipes=ctx['extra_recipes'], hidden=ctx['hidden'])
    found = engine.suggest(**params)

    def rank(rows):
        out = []
        for r in rows:
            repeat = planner.repeat_check(r['recipe'], ctx['log'], today, ctx['pins'], ctx['extra'])
            goal = planner.goal_score(r['recipe'], eating)
            out.append({**r, 'repeat': repeat, 'goalWhy': goal['why'][0] if goal['why'] else None, 'rank': r['score'] - repeat['penalty'] + goal['bonus']})
        return sorted(out, key=lambda r: -r['rank'])

    # On a fasting day: fasting dishes for the people fasting, whatever is in the kitchen.
    vrat = planner.vrat_ideas(**{**ctx, 'members': fasters, 'filters': _dict(body.get('filters'))}, date=today)[:8] if fast else []
    return {'fast': fast, 'vrat': ranked(vrat), 'ready': ranked(rank(found['ready'])), 'almost': ranked(rank(found['almost'])),
            'tips': engine.buy_tips(**params), 'prep': planner.prep_tonight(_dict(body.get('plan')), today, ctx['extra']), 'today': today}


@endpoint(limit=STATE)
def plan_week(request, body):
    ctx = context(body)
    start = str(body.get('start') or planner.day_key(None, ctx['tz']))
    try:
        days = max(1, min(7, int(body.get('days') or 7)))
    except (TypeError, ValueError):
        days = 7
    if not valid_date(start):
        raise ApiError(400, 'Unknown day.')
    fasts = fasting(body, ctx['members'], start, planner.day_key(None, ctx['tz']), days)
    return {'plan': planner.plan_week(start=start, days=days, existing=_dict(body.get('existing')), fasts=fasts, sundays=sundays(body),
                                      occasions=occasions(body), **with_climate(ctx, body))}


def with_climate(ctx, body):
    """The context, with the season and the city's weather for the planner (kitchen/seasons.py). Only the endpoints that
    plan meals ask for it, since it may look the weather up. Off when the family switched seasonal picks off."""
    city = body.get('city') if isinstance(body.get('city'), str) else ''
    return {**ctx, 'climate': seasons.climate(city=city, tz=ctx['tz'], on=body.get('seasonal') is not False)}


def sundays(body):
    """The family's "Sunday specials" setting (on unless they switched it off)."""
    return body.get('sundaySpecial') is not False


OCCASION_KINDS = ('anniversary', 'puja', 'exam')


def occasions(body):
    """The family's own special days (Family -> Special days), checked: an anniversary (every year), a puja at home (once, or
    every year; without onion or garlic unless they said otherwise), or exam days (a few days to a month, for some of the family)."""
    out = []
    for o in _list(body.get('occasions'))[:40]:
        if not isinstance(o, dict) or o.get('kind') not in OCCASION_KINDS or not valid_date(o.get('date')):
            continue
        day = {'kind': o['kind'], 'name': str(o.get('name') or '').strip()[:60], 'date': o['date'],
               'yearly': o['kind'] == 'anniversary' or (o['kind'] == 'puja' and o.get('yearly') is True)}
        if o['kind'] == 'exam':
            end = o.get('end') if valid_date(o.get('end')) and o['end'] >= o['date'] else o['date']
            day['end'] = min(end, planner.add_days(o['date'], 31))
            day['who'] = [str(n)[:40] for n in _list(o.get('who'))[:12] if isinstance(n, str)]
        if o['kind'] == 'puja':
            day['noOnionGarlic'] = o.get('noOnionGarlic') is not False
        out.append(day)
    return out


@endpoint(limit=STATE)
def fasts_view(request, body):
    """Who fasts in the next month and why, with fasting dishes that suit them."""
    ctx = context(body)
    today = planner.day_key(None, ctx['tz'])
    found = fasting(body, ctx['members'], today, today, 31)
    for date in list(found)[:6]:
        rows = planner.vrat_ideas(**{**ctx, 'members': planner.split_family(ctx['members'], found[date])[0]}, date=date)
        found[date] = {**found[date], 'ideas': [r['recipe']['id'] for r in rows[:4]]}
    return {'fasts': found}


def slot_options(ctx, body, date, slot, exclude=(), vrat=False):
    """Dishes that could replace one planned meal, best first. Never anything else planned that week, and never
    a dish already tried for this meal (`exclude`), so swapping keeps finding new ideas instead of bouncing
    between the same two (dosa, idli, dosa...). On a day everyone fasts, and for `vrat` (the meals of the people
    fasting when others aren't), only fasting dishes."""
    plan = _dict(body.get('plan'))
    if slot not in planner.SLOTS or not valid_date(date):
        raise ApiError(400, 'Unknown meal.')
    start = str(body.get('start') or date)
    days = [planner.add_days(start, i) for i in range(7)]
    week = {i for d in days for i in planner.day_recipe_ids(plan.get(d))}
    tried = {str(x) for x in exclude}
    day_log = ctx['log'] + [{'recipeId': plan[d][s], 'date': d, 'slot': s} for d in days for s in planner.SLOTS
                            if (plan.get(d) or {}).get(s) and not (d == date and s == slot)]
    fast = fasting(body, ctx['members'], date, planner.day_key(None, ctx['tz'])).get(date)
    days_of = occasions(body)
    fasters, usual = planner.split_family(planner.members_on(date, ctx['members'], days_of), fast)
    ctx = {**ctx, 'log': day_log}
    if vrat or (fast and fast['all']):
        rows = planner.vrat_ideas(**{**ctx, 'members': fasters or ctx['members']}, slot=slot, date=date)
        new = [r for r in rows if r['recipe']['id'] not in week and r['recipe']['id'] not in tried]
        # There are fewer fasting dishes, so one from another day may come back, but never from the same day.
        same_day = set(planner.day_recipe_ids(plan.get(date)))
        return new or [r for r in rows if r['recipe']['id'] not in same_day and r['recipe']['id'] not in tried]
    rows = planner.recommend(**{**ctx, 'members': usual}, slot=slot, date=date, fasting_applies=False,
                             occasion=planner.occasion_on(date, slot, ctx['members'], sundays(body), days_of))
    return [r for r in rows if r['recipe']['id'] not in week and r['recipe']['id'] not in tried]


def asked_options(body):
    return slot_options(with_climate(context(body), body), body, str(body.get('date') or ''), body.get('slot'), _list(body.get('exclude')), body.get('vrat') is True)


@endpoint(limit=STATE)
def swap(request, body):
    """Pick a different dish for one meal: the best one not planned this week and not tried already."""
    rows = asked_options(body)
    return {'recipeId': rows[0]['recipe']['id'] if rows else None}


@endpoint(limit=STATE)
def alternatives(request, body):
    """A page of ideas for one planned meal, with why each one fits and what it needs."""
    try:
        limit = max(1, min(12, int(body.get('limit') or 6)))
    except (TypeError, ValueError):
        limit = 6
    rows = asked_options(body)
    return {'options': [{'id': r['recipe']['id'], 'why': r['why'][:2], 'missing': [engine.name_of(o[0]) for o in r['majorMissing']]}
                        for r in rows[:limit]], 'more': len(rows) > limit}


@endpoint(limit=STATE)
def vote_options(request, body):
    """What the family can vote on: for each meal, the planned dish and two more that suit everyone (fasting dishes on a fast)."""
    ctx = with_climate(context(body), body)
    plan, used, out = _dict(body.get('plan')), set(), []
    for m in _list(body.get('meals'))[:21]:
        if not isinstance(m, dict):
            continue
        date, slot = str(m.get('date') or ''), m.get('slot')
        rows = slot_options(ctx, body, date, slot, used)[:2]
        used.update(r['recipe']['id'] for r in rows)
        planned = planner.lookup(_dict(plan.get(date)).get(slot), ctx['extra'])
        dishes = ([planned] if planned else []) + [r['recipe'] for r in rows]
        fast = fasting(body, ctx['members'], date, planner.day_key(None, ctx['tz'])).get(date)
        label = (fast['festival'] or 'fasting day') if fast and fast['all'] else ''
        out.append({'date': date, 'slot': slot, 'fast': label, 'options': [{'id': d['id'], 'name': d['name']} for d in dishes]})
    return {'meals': out}


@endpoint(limit=STATE)
def recommend_view(request, body):
    ctx = with_climate(context(body), body)
    slot = body.get('slot') if body.get('slot') in [*planner.SLOTS, 'tiffin'] else None
    today = planner.day_key(None, ctx['tz'])
    date = body['date'] if valid_date(body.get('date')) else today
    fast = fasting(body, ctx['members'], date, today).get(date)
    if fast and fast['all']:
        rows = planner.vrat_ideas(**ctx, slot=slot, date=date)
    else:
        rows = planner.recommend(**ctx, slot=slot, date=date, fasting_applies=False)
    return {'ids': [r['recipe']['id'] for r in rows[:max(1, min(20, int(body.get('limit') or 3)))]]}


@endpoint(limit=STATE)
def plan_info(request, body):
    """Everything the Plan screen shows besides the plan itself."""
    ctx = context(body)
    plan = _dict(body.get('plan'))
    today = planner.day_key(None, ctx['tz'])
    day = plan.get(today) or {}
    plate_tips = sum(len(planner.plates_for(r, ctx['members'])) for s in planner.SLOTS if (r := planner.lookup(day.get(s), ctx['extra'])))
    rows = planner.plan_groceries(plan, today, pantry=ctx['pantry'], extra=ctx['extra'])
    amounts = groceries.amounts(plan, today, 7, ctx['members'], ctx['extra'], [g['id'] for g in rows])
    lang = body['lang'] if isinstance(body.get('lang'), str) and body['lang'] in planner.MENU_WORDS else 'en'
    tomorrow = plan.get(planner.add_days(today, 1)) or {}
    menu = lambda d, **kw: planner.menu_message(d, lang=lang, members=ctx['members'], extra=ctx['extra'], **kw) if planner.day_recipe_ids(d) else None  # noqa: E731
    return {
        'today': today,
        'prep': planner.prep_tonight(plan, today, ctx['extra']),
        'groceries': [{**g, 'amount': amounts.get(g['id'], {}).get('amount'), 'grams': amounts.get(g['id'], {}).get('grams')} for g in rows],
        'menu': menu(day), 'menuTomorrow': menu(tomorrow, tomorrow=True), 'listenLabel': planner.MENU_WORDS[lang]['listen'],
        'shareBase': share_base(request),
        'plateTips': plate_tips,
        'weather': week_weather(with_climate(ctx, body), today),
    }


def week_weather(ctx, today):
    """The city's weather for each of the next 7 days, when the family picked a city: {date: {icon, text, kind, idea}}. On a
    rainy or hot day, `idea` is one more dish for it (pakodas with chai, a cooler), on top of the plan."""
    climate, out = ctx['climate'], {}
    if not climate or not climate['forecast']:
        return out
    for i in range(7):
        date = planner.add_days(today, i)
        mood = seasons.mood(date, climate)
        shown = seasons.describe(mood)
        if not shown:
            continue
        idea = None
        if shown['kind'] in ('rainy', 'hot'):
            idea = seasons.idea_for(mood, planner.recommend(**ctx, date=date, fasting_applies=False))
        out[date] = {**shown, 'idea': idea}
    return out


@endpoint(limit=STATE)
def report_view(request, body):
    """The family's week at the table (kitchen/report.py), or {'report': None} until a few meals were logged or planned."""
    ctx = context(body)
    ctx['climate'] = seasons.climate(tz=ctx['tz'], on=body.get('seasonal') is not False)  # the season, without a weather lookup
    return {'report': report.weekly(ctx, _dict(body.get('plan')))}


@endpoint(limit=STATE)
def season_view(request, body):
    """Today's seasonal picks for the Dashboard: a title for the day (winter, a hot day, rain), its weather when the family
    picked a city, and a few dishes that suit it and everyone eating."""
    ctx = with_climate(context(body), body)
    today = planner.day_key(None, ctx['tz'])
    mood = seasons.mood(today, ctx['climate'])
    title = seasons.heading(mood)
    out = {'title': title, 'weather': seasons.describe(mood), 'city': weather.CITIES.get((ctx['climate'] or {}).get('city'), [''])[0], 'picks': []}
    if not title:
        return out
    fast = fasting(body, ctx['members'], today, today).get(today)
    rows = planner.vrat_ideas(**ctx, date=today) if fast and fast['all'] else planner.recommend(**ctx, date=today, fasting_applies=False)
    rows = [r for r in rows if r['seasonal']]
    snack_first = bool(mood['rainy'])
    rows.sort(key=lambda r: (r['recipe']['meal'] == ['side'], not (snack_first and 'snack' in r['recipe']['meal'])))  # stable: best first otherwise
    out['picks'] = [{'id': r['recipe']['id'], 'why': r['seasonal']} for r in rows[:3]]
    return out


@endpoint(limit=STATE)
def shopping_amounts(request, body):
    """How much of each shopping-list item the coming week's plan needs, for this family: {id: {amount, grams, need,
    dishes}}. Items the plan doesn't use (added by hand) aren't in it."""
    ctx = context(body)
    ids = [s for s in (x.get('id') if isinstance(x, dict) else x for x in _list(body.get('items'))) if isinstance(s, str)][:300]
    plan = _dict(body.get('plan'))
    return {'amounts': groceries.amounts(plan, planner.day_key(None, ctx['tz']), 7, ctx['members'], ctx['extra'], ids)}


@endpoint(limit=STATE)
def stock_view(request, body):
    """About how much of each staple is left in the kitchen and what's running low (`items`, `low`), and food that goes off
    in the next two days with a dish to use it in (`useUp`)."""
    ctx = context(body)
    shopping = [x for x in _list(body.get('shopping')) if isinstance(x, (str, dict))]
    plan = _dict(body.get('plan'))
    out = groceries.stock(ctx['pantry'], ctx['log'], plan, ctx['members'], ctx['extra'], tz=ctx['tz'], shopping=shopping)
    out['useUp'] = groceries.use_up(ctx['pantry'], plan, ctx['members'], ctx['extra'], ctx['extra_recipes'], ctx['hidden'], ctx['ratings'],
                                    tz=ctx['tz'], within=2, limit=5)
    return out


@endpoint(limit=STATE)
def recipe_info(request, body):
    """Everything the recipe page needs about this family: can they eat it, portion tips, last made."""
    ctx = context(body)
    recipe = planner.lookup(str(body.get('recipeId') or ''), ctx['extra'])
    if not recipe:
        raise ApiError(404, 'Recipe not found.')
    house = engine.household_check(recipe, [{**m, 'fasting': False} for m in ctx['members']])
    today = planner.day_key(None, ctx['tz'])
    fast = fasting(body, ctx['members'], today, today).get(today)
    if fast and house['ok'] and 'vrat' not in recipe['tags']:
        text = fast_text(fast) + ", and this isn't a fasting (vrat) dish."
        house = {'ok': False, 'reason': text} if fast['all'] else {**house, 'notes': [text, *house['notes']]}
    return {
        'house': house,
        'plates': planner.plates_for(recipe, ctx['members']) if house['ok'] else [],
        'lastDays': planner.repeat_check(recipe, ctx['log'], today, (), ctx['extra'])['lastDays'],
        'leftovers': planner.leftover_chains(recipe),
        'shareText': engine.recipe_text(recipe),
        'photo': photos.credit(recipe['id']),
    }


@endpoint(limit=STATE)
def dashboard_view(request, body):
    ctx = context(body)
    return planner.dashboard([*ctx['log']], extra=ctx['extra'], tz=ctx['tz'])


@endpoint(limit=STATE)
def calories_view(request, body):
    """The family dashboard: calories per day, nutrients, every meal with its calories, plans and a lighter swap."""
    ctx = context(body)
    try:
        days = max(1, min(31, int(body.get('days') or 7)))
    except (TypeError, ValueError):
        days = 7
    return planner.calorie_dashboard(ctx['log'], days=days, extra=ctx['extra'], tz=ctx['tz'], plan=_dict(body.get('plan')),
                                     members=ctx['members'], extra_recipes=ctx['extra_recipes'], hidden=ctx['hidden'])


@endpoint(limit=STATE)
def ask(request, body):
    ctx = context(body)
    current = planner.lookup(str(body.get('recipeId') or ''), ctx['extra']) if body.get('recipeId') else None
    return planner.assistant_reply(str(body.get('text') or '')[:500], plan=_dict(body.get('plan')), current=current, **ctx)


# ---------------------------------------------------------------- AI Chef
def _ai_allowed(request):
    user = app_user(request)
    who = f'user:{user.pk}' if user else 'ip:' + client_ip(request)
    if limited('ai:' + who, settings.AI_RATE_LIMIT, 60):
        raise ApiError(429, 'Too many AI requests. Please wait a minute.')
    row, _ = AiUsage.objects.get_or_create(day=timezone.localdate(), who=who)
    AiUsage.objects.filter(pk=row.pk).update(calls=F('calls') + 1)  # counted in the database, so two at once are both counted


@endpoint()
def ai_invent(request, body):
    wish = str(body.get('wish') or '')[:300]
    live = catalog.live()
    # Asked for a dish that's already in the recipe book? Give exactly that one (no AI needed).
    book = planner.mentioned_recipe(wish.lower(), live['recipes'], live['hidden'])
    if book:
        return {'recipe': book, 'fromBook': True}
    _ai_allowed(request)
    household = [m for m in _list(body.get('household')) if isinstance(m, dict)]
    diners = [{**m, 'fasting': False} for m in household]
    fast = body.get('fasting') is True or (bool(household) and all(m.get('fasting') for m in household))  # everyone fasts today
    args = dict(pantry=_list(body.get('pantry')), household=household, wish=wish, meal=body.get('meal'), fasting=fast)
    wanted = dishnames.asked_dish(wish)
    wanted = wanted if wanted and dishnames.is_dish(wanted) else None
    avoid = None
    for attempt in range(2):  # if an invented idea breaks a family rule, or isn't the dish they named, ask once more, saying why
        raw = ai.invent_recipe(**args, avoid=avoid)
        try:
            recipe = engine.normalize_ai_recipe(raw)
        except ValueError as err:
            raise ApiError(502, f'{err}. Please try again.') from err
        if wanted and attempt == 0 and not dishnames.dish_matches(wanted, recipe['name'], recipe.get('alt')):
            avoid = f'they asked for exactly "{wanted}", and you gave {recipe["name"]}. Give exactly "{wanted}", named that way'
            continue
        house = engine.household_check(recipe, diners)
        if house['ok'] and fast and 'vrat' not in recipe['tags']:
            house = {'ok': False, 'reason': "Everyone is fasting today, and this isn't a fasting (vrat) dish"}
        if house['ok']:
            return {'recipe': recipe}
        if recipe.get('requested') or engine.names_dish(wish, recipe['name']):
            # They asked for this dish by name: give exactly that, with a clear warning, never a different dish.
            return {'recipe': {**recipe, 'requested': True, 'warning': house['reason']}, 'warning': house['reason']}
        avoid = house['reason']
    raise ApiError(502, f"The AI's idea didn't suit your family ({avoid}). Please try again, or add a wish like \"vegetarian\".")


@endpoint()
def ai_estimate(request, body):
    """Calories for a meal that isn't in the recipe book, for the food diary."""
    name = str(body.get('name') or '').strip()
    if not name:
        raise ApiError(400, 'Please give the name of the food.')
    _ai_allowed(request)
    return ai.estimate_meal(name)


EATEN_OUT_MOST = 8  # dishes at one meal out


@endpoint()
def meals_out(request, body):
    """Food eaten out (a party, a restaurant, a friend's place), for the calorie tracker: {dishes: ['Chicken biryani', ...]}.
    Each dish comes back as the food diary keeps it: the recipe-book dish it is, if any, and its calories. When the AI is on, it
    estimates a serving as it's made outside, all the dishes in one go. Otherwise a recipe-book dish counts the recipe's
    calories, and anything else is kept without calories, for the family to type in."""
    names = []
    for x in _list(body.get('dishes')):
        name = re.sub(r'\s+', ' ', str(x if isinstance(x, (str, int, float)) else '')).strip(' ,.;')[:80]
        if re.search(r'[^\W\d_]', name) and name.lower() not in [n.lower() for n in names]:
            names.append(name)
    if not names:
        raise ApiError(400, 'Which dishes did you have?')
    names = names[:EATEN_OUT_MOST]
    live = catalog.live()
    recipes = engine.recipes_from(live['recipes'], live['hidden'])
    meals = []
    for name in names:
        # The book's dish by its name ('dal tadka'), or the one dish whose name has every word they used ('chicken biryani' is
        # Chicken Dum Biryani; 'biryani' alone could be veg or chicken, so it's neither).
        book = planner.mentioned_recipe(name.lower(), live['recipes'], live['hidden'])
        kinds = [] if book else [r for r in recipes if dishnames.dish_matches(name, r['name'], r.get('alt'))]
        book = book or (kinds[0] if len(kinds) == 1 else None)
        meals.append({'name': name, 'recipeId': book['id'] if book else None, 'nutrition': None})
    if ai.ai_key():
        try:
            _ai_allowed(request)
            for meal, found in zip(meals, ai.estimate_eaten_out(names)):
                meal['nutrition'] = found
        except ApiError as err:  # AI busy or failed: the meal is still logged
            log.info('Could not estimate food eaten out: %s', err)
    for meal in meals:
        n = planner.meal_nutrition(meal, live['extra'])
        meal['kcal'] = round(n['kcal']) if n else None
    return {'meals': meals}


@endpoint(limit=STATE)
def ai_chat(request, body):
    """The kitchen assistant on every screen. Uses the AI when it's on, and the built-in brain otherwise
    (or when the AI is busy), so there is always an answer."""
    question = str(body.get('text') or '').strip()[:1000]
    if not question:
        raise ApiError(400, 'Please type a question.')
    ctx = context(body)
    current = planner.lookup(str(body.get('recipeId') or ''), ctx['extra']) if body.get('recipeId') else None
    named = planner.mentioned_recipe(question.lower(), ctx['extra_recipes'], ctx['hidden'])  # "how do I make dal tadka?"
    # A dish they named that the recipe book doesn't have ("chicken biryani"): the answer is exactly that dish, never another.
    wanted = None if named else dishnames.asked_dish(question)
    new_dish = wanted if wanted and dishnames.is_dish(wanted) else None
    if new_dish and any(dishnames.dish_matches(new_dish, r['name'], r.get('alt')) for r in engine.recipes_from(ctx['extra_recipes'], ctx['hidden'])):
        new_dish = None  # 'paratha': the book has kinds of it (Aloo Paratha...), so the AI may suggest those
    # "Plan my day" / "plan my week": make a real plan (the Plan tab's rules), which the phone can add with one tap.
    today = planner.day_key(None, ctx['tz'])
    fasts = fasting(body, ctx['members'], today, today, 8)
    made = planner.chat_plan(question, plan=_dict(body.get('plan')), fasts=fasts, sundays=sundays(body), occasions=occasions(body),
                             **with_climate(ctx, body)) if planner.plan_request(question, tz=ctx['tz']) else None
    if made:
        named = new_dish = None

    def built_in(note=None):
        if made:
            head = 'Here is your week, with no repeats' if made['kind'] == 'week' else "Here's a plan"
            reply = f"{head}:\n{planner.plan_summary(made, ctx['extra'], today)}\nTap “Add to my plan” to use it."
            return {'reply': reply, 'dishes': [], 'recipe': None, 'shopping': [], 'plan': made, 'source': 'builtin', 'note': note}
        r = planner.assistant_reply(question, plan=_dict(body.get('plan')), current=current, ai_busy=bool(note), **ctx)
        return {'reply': r['reply'], 'dishes': r.get('dishes', []), 'recipe': None, 'shopping': [], 'source': 'builtin', 'note': note}

    if not ai.ai_key():
        return built_in()
    try:
        _ai_allowed(request)
    except ApiError as err:
        return built_in(err.message)
    history = [('assistant' if m.get('from') == 'bot' else 'user', str(m.get('text') or '')[:1500])
               for m in _list(body.get('messages'))[-8:] if isinstance(m, dict) and m.get('text')]
    try:
        data = ai.chat(question, assistant.context_text(ctx, body, current, named=named, made=made, festivals=catalog.festivals(), fasts=fasts,
                                                        wanted=new_dish), history)
    except ApiError as err:
        log.warning('AI chat fell back to the built-in answers: %s', err.message)
        return built_in(err.message)
    if not (named or new_dish or made):
        # The words weren't ones the app knows ("my kids are begging for bhel puri"), but the AI says which dish they asked about.
        named, new_dish = _asked_by_name(data, ctx)
    out = assistant.clean_reply(data, ctx, current, question=question, named=named, made=made, wanted=new_dish)
    if new_dish and not out['recipe']:
        # The AI answered about something else: ask once more, for exactly the dish they named.
        recipe = _exact_recipe(request, new_dish, ctx)
        if recipe:
            out.update(recipe=recipe, dishes=[], reply=f"Here's {recipe['name']}. Tap the recipe below for the ingredients and steps; "
                                                       "it shows what you need to buy.")
        elif not dishnames.dish_matches(new_dish, out['reply']):
            out['reply'] = planner.not_in_book(new_dish, ai_busy=True, **ctx)['reply']
    return out


@endpoint()
def dish_photo(request, body):
    """A real photo for a dish that isn't in the recipe book (kitchen/webphotos.py). Body: {name, alt}.
    Returns {photo: {small, large, credit}} or {photo: null}; `later: true` when it couldn't look just now (ask again later)."""
    name, alt = str(body.get('name') or '').strip()[:80], str(body.get('alt') or '').strip()[:120]
    if not webphotos.looks_like_a_dish(name) and not webphotos.looks_like_a_dish(alt):
        return {'photo': None}
    who = 'photo:' + client_ip(request)
    busy = []

    def may_search():  # a search reaches other sites: a few new dishes a minute from one phone is plenty
        busy.append(limited(who, 12, 60))
        return not busy[-1]

    found = webphotos.lookup(name, alt, may_search)
    if not found:
        return {'photo': None, 'later': bool(busy and busy[-1])}
    at = f"photos/web/{found['key']}-{{}}.webp?v={found['v']}"
    return {'photo': {'small': at.format('small'), 'large': at.format('large'), 'credit': found['credit']}}


def _asked_by_name(data, ctx):
    """(recipe-book dish, other dish) the AI says the question asked about, in any words or language. (None, None) otherwise."""
    asked = str(data.get('asked') or '').strip()[:80] if isinstance(data, dict) else ''
    if not dishnames.one_dish(asked):
        return None, None
    book = planner.mentioned_recipe(asked.lower(), ctx['extra_recipes'], ctx['hidden'])
    if book:
        return book, None
    if any(dishnames.dish_matches(asked, r['name'], r.get('alt')) for r in engine.recipes_from(ctx['extra_recipes'], ctx['hidden'])):
        return None, None  # 'paratha': the book has kinds of it, which the AI may suggest
    return None, asked.lower()


def _exact_recipe(request, dish, ctx):
    """One recipe for exactly this dish, from the AI, or None. A family rule it breaks becomes a warning (they asked for it).
    Family members are described without their names, as in the chat."""
    try:
        _ai_allowed(request)
        raw = ai.invent_recipe(pantry=[engine.name_of(p['id']) for p in ctx['pantry']],
                               household=[assistant.describe_member(n, m) for n, m in enumerate(ctx['members'][:12], 1)], wish=dish)
        recipe = engine.normalize_ai_recipe(raw)
    except (ApiError, ValueError, TypeError, KeyError) as err:
        log.warning('No exact recipe for %r: %s', dish, getattr(err, 'message', err))
        return None
    if not dishnames.dish_matches(dish, recipe['name'], recipe.get('alt')):
        return None
    house = engine.household_check(recipe, [{**m, 'fasting': False} for m in ctx['members']])
    return recipe if house['ok'] else {**recipe, 'requested': True, 'warning': house['reason']}


# ---------------------------------------------------------------- Cook mode: hands-free questions and the camera check
@contextlib.contextmanager
def _read_aloud_in(body):
    """Cook mode reads its answers aloud in the cook's voice language (`voiceLang`), which can differ from the screen's.
    For English, Hindi, Telugu or Tamil, the app's own words switch to it for this answer. For a language the app has no
    words for (Kannada, Malayalam...), gives its name: only the AI can answer in it. Otherwise gives None."""
    voice = str(body.get('voiceLang') or '')
    if voice == 'en' or voice in i18n.LANGS:
        token = i18n.use(voice)
        try:
            yield None
        finally:
            i18n.done(token)
    else:
        yield i18n.VOICE_LANGS.get(voice)


@endpoint(limit=STATE)
def cook_voice(request, body):
    """Hands-free mode, for what the phone didn't understand by itself. Body: {text, recipeId (or recipe, for an AI recipe),
    step, elapsed, timers, whistles, voiceLang}. Returns {say, action, source}, or {ignore: true} when the words weren't meant
    for us. Built-in answers come first; the AI when it's on; otherwise a friendly "didn't get that". Also, optionally: history (what
    the cook and Chef said just before, [{who: 'you' or 'chef', text}]) and maybe (true: not said as a question or a request, so it
    may not be for us: only the AI can tell, and without it, it's left alone)."""
    text = str(body.get('text') or '').strip()[:300]
    if not text:
        raise ApiError(400, 'Nothing was heard.')
    recipe = cooking.recipe_for(body, catalog.live()['extra'])
    i = cooking.step_index(body, recipe)
    with _read_aloud_in(body) as other_language:
        # The built-in answers speak the app's languages only: in another one, the AI answers when it's on.
        maybe = body.get('maybe') is True
        # The built-in answers are for questions ("the gas is on" isn't asking about the heat).
        reply = None if maybe or (other_language and ai.ai_key()) else cooking.builtin_reply(text, recipe, i)
        if reply:
            return {**reply, 'source': 'builtin'}
        if not ai.ai_key():
            if maybe:
                return {'ignore': True, 'say': '', 'action': None, 'source': 'none'}
            return {'say': i18n.t(cooking.NOT_UNDERSTOOD), 'action': None, 'source': 'none'}
        try:
            _ai_allowed(request)
            return cooking.clean_voice_reply(ai.cook_voice(text, cooking.voice_context(recipe, i, body), language=other_language), recipe)
        except ApiError as err:
            log.warning('Hands-free fell back to the simple commands: %s', err.message)
            return {'say': i18n.t('I can only do the simple commands right now.') + ' ' + i18n.t(err.message), 'action': None, 'source': 'none'}


@endpoint(limit=PHOTO)
def cook_check(request, body):
    """The camera check in Cook mode: a photo of the pan, and is this step done yet? Body: {image, mediaType, recipeId (or recipe),
    step, elapsed, voiceLang}. Returns {verdict, label, say, minutes, heat}. Needs the AI. The photo is not kept."""
    recipe = cooking.recipe_for(body, catalog.live()['extra'])
    i = cooking.step_index(body, recipe)
    _ai_allowed(request)
    with _read_aloud_in(body) as other_language:
        data = ai.check_doneness(body.get('image'), body.get('mediaType') or 'image/jpeg', cooking.check_context(recipe, i, body),
                                 language=other_language)
        return cooking.clean_check(data, recipe)


STEPS_KEPT = 30 * 24 * 3600  # a translation of the same steps is the same: keep it a month


@endpoint(limit=STATE)
def cook_steps(request, body):
    """The recipe's steps in the cook's voice language, to read aloud in Cook mode. The phone asks only for steps the app has
    no words for: an AI recipe, a dish an admin just added, or a language like Kannada or Malayalam. Body: {recipeId (or
    recipe), lang}. Returns {lang, step, steps}: the word for 'Step', and the steps in order. Needs the AI."""
    lang = str(body.get('lang') or '')
    if lang not in i18n.VOICE_LANGS or lang == 'en':
        raise ApiError(400, 'Which language should the steps be read in?')
    recipe = cooking.recipe_for(body, catalog.live()['extra'])
    texts = [s['text'] for s in recipe['steps']]
    key = 'cook-steps:' + hashlib.sha256(json.dumps([lang, texts], ensure_ascii=False).encode()).hexdigest()
    kept = cache.get(key)
    if kept:
        return kept
    _ai_allowed(request)
    out = {'lang': lang, **ai.translate_steps(texts, i18n.VOICE_LANGS[lang])}
    cache.set(key, out, STEPS_KEPT)
    return out


@endpoint(limit=PHOTO)
def ai_scan(request, body):
    _ai_allowed(request)
    names = ai.scan_photo(body.get('image'), body.get('mediaType') or 'image/jpeg')
    catalog.live()
    # One name at a time, so 'Broccoli, Cherry tomatoes' never runs together. Anything that isn't in the ingredient
    # list is added to it by the AI (`learned`), or else kept as an item of their own (`extra`): the AI saw it, so it's in
    # their kitchen.
    found, extra, skipped = engine.kitchen_items(names)
    return {'names': names, **_new_items(request, body, found, extra), 'unknown': skipped}


@endpoint(limit=PHOTO)
def ai_bill(request, body):
    """🧾 A photo of a grocery bill or a screenshot of an online order (src/BillScan.jsx): what was bought, matched to
    Ballava's ingredients (one row per ingredient, with how much in all), the shop, the date and the total paid.
    Nothing is saved here: the phone shows it first, and the family picks what goes into the kitchen and the spending."""
    _ai_allowed(request)
    bill = ai.read_bill(body.get('image'), body.get('mediaType') or 'image/jpeg')
    catalog.live()
    rows, new = [], []
    for item in bill['items']:
        found, extra, _ = engine.kitchen_items([item['name']])
        rows.append((item, found[0] if found else extra[0]['id'] if extra else None))
        new += [x for x in extra[:1] if all(n['id'] != x['id'] for n in new)]
    _, learned, own = learn.learn(new, lambda: _ai_allowed(request))
    own = {x['id']: x for x in own}
    items = {}
    for item, id_ in rows:
        if id_ and id_ not in engine.BY_ID:  # new to Ballava: the AI just added it to the ingredients, or it stays their own
            id_ = learn.known_as(id_) or (id_ if id_ in own else None)
        if not id_:
            continue  # not a food
        row = items.setdefault(id_, {'id': id_, 'names': [], 'qty': [], 'grams': 0, 'price': 0, **(
            {'shelfDays': own[id_].get('shelfDays'), 'name': own[id_]['name']} if id_ in own else {})})
        row['names'].append(item['name'])
        row['qty'] += [item['qty']] if item['qty'] else []
        row['grams'] += item['grams'] or 0
        row['price'] += item['price'] or 0
    out = [{**r, 'qty': ' + '.join(r['qty'])[:60], 'grams': r['grams'] or None, 'price': round(r['price'], 2) or None, 'names': r['names'][:3]}
           for r in items.values()]
    total = bill['total'] or (round(sum(i['price'] or 0 for i in bill['items']), 2) or None)
    return {'shop': bill['shop'], 'date': bill['date'], 'total': total, 'items': out, 'learned': learned,
            'skipped': len(bill['items']) - sum(len(r['names']) for r in items.values())}
