"""Family accounts signed in on this browser.

Several family accounts can be signed in on one browser at the same time. Each tab of the app uses one of them (like
switching Google accounts), and signing in to one never signs out another. An admin's sign-in to the admin portal sits
beside them, and neither replaces the other:
- admins use Django's own sign-in (request.user), which family accounts never use;
- family accounts are kept in the session as a list of {id, hash}. The hash is a fingerprint of the password, so changing
  the password signs that account out everywhere, and so does an admin switching the account off.
Each request from the app names the account it acts for in the X-Ballava-Account header. Without one, it's the account
that signed in most recently; with an account that isn't signed in here, it's none (never another account instead).
"""
from django.contrib.auth import BACKEND_SESSION_KEY, HASH_SESSION_KEY, SESSION_KEY, user_logged_in
from django.contrib.auth.models import AnonymousUser, User
from django.db import transaction
from django.middleware.csrf import rotate_token
from django.utils.crypto import constant_time_compare

from . import supabase

KEY = 'ballava_accounts'
HEADER = 'X-Ballava-Account'
NONE = 'none'  # a tab on the sign-in page: no account, even when some are signed in on this browser
MOST = 6  # accounts on one browser


def _entries(request):
    raw = request.session.get(KEY)
    return [e for e in raw if isinstance(e, dict) and isinstance(e.get('id'), int)] if isinstance(raw, list) else []


def _forget_cache(request):
    request.__dict__.pop('_ballava_accounts', None)


def _adopt_old_sign_in(request):
    """Someone signed in before accounts were kept this way (with Django's own sign-in): they stay signed in."""
    if SESSION_KEY not in request.session:
        return
    user = request.user
    if not user.is_authenticated or user.is_staff or not hasattr(user, 'profile'):
        return
    entries = [e for e in _entries(request) if e['id'] != user.pk] + [{'id': user.pk, 'hash': user.get_session_auth_hash()}]
    for key in (SESSION_KEY, BACKEND_SESSION_KEY, HASH_SESSION_KEY):
        request.session.pop(key, None)
    request.session[KEY] = entries[-MOST:]
    request.user = AnonymousUser()


def signed_in(request):
    """The family accounts signed in on this browser that still may be (active, password unchanged), most recent last."""
    if '_ballava_accounts' in request.__dict__:
        return request._ballava_accounts
    _adopt_old_sign_in(request)
    entries = _entries(request)
    users = {u.pk: u for u in User.objects.filter(pk__in=[e['id'] for e in entries], is_active=True, is_staff=False, profile__isnull=False)
             .select_related('profile', 'profile__household')}
    keep = [e for e in entries if e['id'] in users and constant_time_compare(str(e.get('hash', '')), users[e['id']].get_session_auth_hash())]
    if len(keep) != len(entries):
        request.session[KEY] = keep
    request._ballava_accounts = [users[e['id']] for e in keep]
    return request._ballava_accounts


def current(request):
    """The family account this request acts for, or None."""
    users = signed_in(request)
    want = request.headers.get(HEADER, '').strip()
    if not users or want == NONE:
        return None
    if not want:
        return users[-1]
    return next((u for u in users if str(u.pk) == want), None)


def sign_in(request, user):
    """Adds a family account to this browser (or makes it the most recent). The others stay signed in, and so does an admin."""
    entries = [e for e in _entries(request) if e['id'] != user.pk] + [{'id': user.pk, 'hash': user.get_session_auth_hash()}]
    request.session.cycle_key()  # a new session id at every sign-in, so nobody can plant one beforehand
    request.session[KEY] = entries[-MOST:]
    rotate_token(request)
    _forget_cache(request)
    user_logged_in.send(sender=user.__class__, request=request, user=user)  # records last_login


def sign_out(request, user_id=None):
    """Signs one account out of this browser, or all of them (user_id=None). An admin stays signed in."""
    signed_in(request)  # first, move an old-style sign-in over
    entries = [e for e in _entries(request) if user_id is not None and e['id'] != user_id]
    _forget_cache(request)
    if not entries and SESSION_KEY not in request.session:
        request.session.flush()  # nobody is left: start clean
        return
    request.session[KEY] = entries


def keep_while(request, action):
    """Runs `action` (an admin signing out, which empties the session) and keeps the family accounts signed in."""
    entries = _entries(request)
    result = action()
    if entries:
        request.session[KEY] = entries
    return result


def summary(user):
    """How an account is shown on the sign-in page's "Continue as" list and in Account."""
    return {'id': str(user.pk), 'name': user.first_name, 'contact': user.email or user.profile.phone or ''}


def delete_account(user):
    """Deletes an account everywhere: the person, their family too if nobody else is left in it, and their sign-in at
    Supabase (so the email is free for a new account). The same whether they delete it themselves, an admin does it in
    the admin portal, or the 6-month clean-up does. Returns True if their family went too."""
    profile = getattr(user, 'profile', None)
    supabase_id = profile.supabase_id if profile else None
    with transaction.atomic():
        household = profile.household if profile else None
        user.delete()
        family_gone = bool(household) and not household.people.exists()
        if family_gone:
            household.delete()
    supabase.delete_person(supabase_id)  # after the deletion here is saved; if Supabase can't be reached, it says so in the logs
    return family_gone
