"""Small safety helpers: rate limits, phone numbers and one-time sign-in codes."""
import hashlib
import hmac
import ipaddress
import json
import logging
import re
import secrets
import urllib.error
import urllib.parse
import urllib.request
from base64 import b64encode
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from . import i18n
from .models import Attempt, PhoneCode

log = logging.getLogger('kitchen')


class ApiError(Exception):
    """An error to show the user, with an HTTP status code."""

    def __init__(self, status, message, payload=None):
        super().__init__(message)
        self.status, self.message, self.payload = status, message, payload


def limited(key, max_hits, window_seconds):
    """True when `key` has been used `max_hits` times in the window. Otherwise counts this use."""
    since = timezone.now() - timedelta(seconds=window_seconds)
    if Attempt.objects.filter(key=key, at__gte=since).count() >= max_hits:
        return True
    Attempt.objects.create(key=key)
    if secrets.randbelow(200) == 0:  # tidy up old rows now and then
        Attempt.objects.filter(at__lt=timezone.now() - timedelta(days=1)).delete()
    return False


def clear_limit(key):
    Attempt.objects.filter(key=key).delete()


def client_ip(request):
    header = settings.CLIENT_IP_HEADER
    if header:
        try:
            return str(ipaddress.ip_address(request.headers.get(header, '').strip()))
        except ValueError:
            pass
    return request.META.get('REMOTE_ADDR', 'x')


# ---------------------------------------------------------------- sign-in codes to a mobile number
# A 6-digit code goes to the number by WhatsApp (Meta's WhatsApp Cloud API) or SMS (Twilio), whichever the person picks
# of the ways set up here (config/settings.py). Signing in with a mobile number, signing in to an email account with
# the number saved on it, and adding a number to an account all use it. The code is kept only as a fingerprint.
CHANNELS = ('whatsapp', 'sms')


def normalize_phone(raw):
    s = re.sub(r'[\s()-]', '', str(raw or ''))
    if re.fullmatch(r'[6-9]\d{9}', s):
        return '+91' + s
    if re.fullmatch(r'\+[1-9]\d{7,14}', s):
        return s
    return None


def masked(phone):
    """+91 ••••• ••210: enough to recognise your own number, not enough to learn someone else's. The spaces don't break,
    so it stays on one line."""
    if phone.startswith('+91') and len(phone) == 13:
        return f'+91\u00a0•••••\u00a0••{phone[-3:]}'
    return phone[:3] + '\u00a0' + '•' * (len(phone) - 6) + phone[-3:]


def whatsapp_ready():
    return bool(settings.WHATSAPP_TOKEN and settings.WHATSAPP_PHONE_ID and settings.WHATSAPP_TEMPLATE)


def sms_ready():
    return bool(settings.TWILIO_SID and settings.TWILIO_TOKEN and settings.TWILIO_FROM)


READY = {'whatsapp': whatsapp_ready, 'sms': sms_ready}


def channels():
    """The ways a code can go out here. In test mode (OTP_DEV_MODE) every way is offered; one that isn't set up shows the code on screen."""
    return list(CHANNELS) if settings.OTP_DEV_MODE else [c for c in CHANNELS if READY[c]()]


def auth_config():
    ways = channels()
    return {'phone': bool(ways), 'channels': ways, 'devOtp': settings.OTP_DEV_MODE and not all(READY[c]() for c in CHANNELS)}


def _code_hash(phone, code):
    return hashlib.sha256(f'{phone}{code}'.encode()).hexdigest()


def _send(req, way):
    try:
        with urllib.request.urlopen(req, timeout=15):
            pass
    except urllib.error.HTTPError as err:
        try:
            said = err.read()[:300].decode('utf-8', 'replace')
        except Exception:  # noqa: BLE001
            said = ''
        log.warning('%s code failed: %s %s', way, err.code, said)
        raise ApiError(502, f'We could not send the code by {way}. Please try again.') from err
    except Exception as err:  # noqa: BLE001  any failure means the code did not go out
        log.warning('%s code failed: %s', way, err)
        raise ApiError(502, f'We could not send the code by {way}. Please try again.') from err


def _template_language():
    """The WhatsApp template's language: the app's, if the template was made in it."""
    lang = i18n.current()
    return next((code for code in settings.WHATSAPP_LANGUAGES if code.split('_')[0].lower() == lang), settings.WHATSAPP_LANGUAGES[0])


def send_whatsapp(phone, code, host=''):
    """An authentication template ("123456 is your verification code.", with a button that copies it). Meta writes the words."""
    payload = {'messaging_product': 'whatsapp', 'recipient_type': 'individual', 'to': phone.lstrip('+'), 'type': 'template',
               'template': {'name': settings.WHATSAPP_TEMPLATE, 'language': {'code': _template_language()}, 'components': [
                   {'type': 'body', 'parameters': [{'type': 'text', 'text': code}]},
                   {'type': 'button', 'sub_type': 'url', 'index': '0', 'parameters': [{'type': 'text', 'text': code}]}]}}
    req = urllib.request.Request(f'{settings.WHATSAPP_API}/{settings.WHATSAPP_PHONE_ID}/messages', data=json.dumps(payload).encode(),
                                 headers={'Authorization': 'Bearer ' + settings.WHATSAPP_TOKEN, 'Content-Type': 'application/json'}, method='POST')
    _send(req, 'WhatsApp')


def send_sms(phone, code, host=''):
    """The last line ("@ballava.online #123456") lets Android fill the code in by itself, on this site only."""
    text = i18n.t('Your Ballava code is {code}. It expires in 10 minutes. Never share it with anyone.', code=code)
    if host:
        text += f'\n\n@{host} #{code}'
    sender = settings.TWILIO_FROM
    fields = {'To': phone, 'Body': text, ('MessagingServiceSid' if sender.startswith('MG') else 'From'): sender}
    auth = b64encode(f'{settings.TWILIO_SID}:{settings.TWILIO_TOKEN}'.encode()).decode()
    req = urllib.request.Request(f'https://api.twilio.com/2010-04-01/Accounts/{settings.TWILIO_SID}/Messages.json',
                                 data=urllib.parse.urlencode(fields).encode(), headers={'Authorization': 'Basic ' + auth}, method='POST')
    _send(req, 'SMS')


def send_code(phone, channel, ip, host=''):
    """A new code for `phone`, sent by `channel` ('whatsapp' or 'sms'; empty: SMS if it's set up, otherwise the first way).
    Answers {sent, channel, to} (`to`: the number, partly hidden), and in test mode `devCode` too."""
    ways = channels()
    if not ways:
        raise ApiError(503, 'Phone sign-in is not set up on this server yet. Please use email.')
    channel = channel or ('sms' if 'sms' in ways else ways[0])
    if channel not in ways:
        raise ApiError(400, "Codes can't be sent that way here. Please choose another.")
    if not any(phone.startswith('+' + cc) for cc in settings.PHONE_COUNTRY_CODES):
        raise ApiError(400, "Codes can't be sent to numbers in that country yet.")
    if limited('otp:' + phone, 5, 3600) or limited('otpip:' + ip, 20, 3600):
        raise ApiError(429, 'Too many codes requested. Please try again later.')
    code = f'{secrets.randbelow(900000) + 100000}'
    PhoneCode.objects.update_or_create(phone=phone, defaults={
        'code_hash': _code_hash(phone, code), 'expires_at': timezone.now() + timedelta(minutes=10), 'attempts': 0})
    answer = {'sent': True, 'channel': channel, 'to': masked(phone)}
    if READY[channel]():
        {'whatsapp': send_whatsapp, 'sms': send_sms}[channel](phone, code, host)
    else:
        log.info('Test-mode sign-in code for %s: %s', phone, code)
        answer['devCode'] = code
    return answer


def request_code(raw_phone, ip, channel=None, host=''):
    phone = normalize_phone(raw_phone)
    if not phone:
        raise ApiError(400, 'Please enter a valid mobile number.')
    return send_code(phone, channel, ip, host)


def check_code(raw_phone, code):
    phone = normalize_phone(raw_phone)
    row = PhoneCode.objects.filter(phone=phone).first() if phone else None
    if not row or row.expires_at < timezone.now():
        raise ApiError(400, 'That code has expired. Please ask for a new one.')
    if row.attempts >= 5:
        row.delete()
        raise ApiError(429, 'Too many wrong tries. Please ask for a new code.')
    if not hmac.compare_digest(_code_hash(phone, str(code or '')), row.code_hash):
        row.attempts += 1
        row.save(update_fields=['attempts'])
        raise ApiError(400, 'That code is not right. Please check and try again.')
    return phone
