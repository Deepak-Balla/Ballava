"""Phone alerts (Web Push), without an extra library: the message is encrypted for the one browser that asked for it
(RFC 8291, aes128gcm) and signed with the site's VAPID key (RFC 8292), then handed to that browser's push service
(Google's for Chrome on Android, Mozilla's for Firefox, Apple's for an iPhone with Ballava on the Home Screen). The push
service only passes the encrypted message on; it can't read it.

Set VAPID_PRIVATE_KEY (python manage.py vapid_keys makes one). Without it, phone alerts are simply off.
"""
import base64
import json
import logging
import os
import struct
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from django.conf import settings

log = logging.getLogger('kitchen')

# Only these push services are ever sent to, so a made-up "subscription" can't make the server call any other address.
PUSH_HOSTS = ('fcm.googleapis.com', 'android.googleapis.com', 'updates.push.services.mozilla.com', 'push.services.mozilla.com',
              'web.push.apple.com', 'notify.windows.com')
RECORD_SIZE = 4096
MAX_PAYLOAD = 3000  # well within one record


def b64u(data):
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode()


def unb64u(text):
    text = str(text or '')
    return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))


def _point(key):
    return key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


# ------------------------------------------------------------------ keys
def new_keys():
    """(private, public) VAPID keys, base64url: the private one is 32 bytes, the public one a 65-byte P-256 point."""
    key = ec.generate_private_key(ec.SECP256R1())
    return b64u(key.private_numbers().private_value.to_bytes(32, 'big')), b64u(_point(key.public_key()))


def _private(text):
    return ec.derive_private_key(int.from_bytes(unb64u(text), 'big'), ec.SECP256R1())


def public_key():
    """The site's public key, which the browser needs to subscribe. None when phone alerts aren't set up."""
    if not settings.VAPID_PRIVATE_KEY:
        return None
    try:
        return b64u(_point(_private(settings.VAPID_PRIVATE_KEY).public_key()))
    except (ValueError, TypeError):
        log.error('VAPID_PRIVATE_KEY is not a valid key: phone alerts are off')
        return None


def allowed(endpoint):
    """Is this a real browser push service address?"""
    try:
        parts = urlsplit(str(endpoint or ''))
    except ValueError:
        return False
    host = (parts.hostname or '').lower()
    return parts.scheme == 'https' and not parts.port and any(host == h or host.endswith('.' + h) for h in PUSH_HOSTS)


# ------------------------------------------------------------ encryption
def _hkdf(salt, ikm, info, length):
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(ikm)


def encrypt(payload, p256dh, auth, *, salt=None, server_key=None):
    """The aes128gcm body for one browser: salt | record size | our public key | the encrypted message (RFC 8291 + 8188)."""
    ua_public = unb64u(p256dh)
    auth_secret = unb64u(auth)
    if len(ua_public) != 65 or len(auth_secret) < 16:
        raise ValueError('Not a push subscription key')
    ua_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    server_key = server_key or ec.generate_private_key(ec.SECP256R1())
    as_public = _point(server_key.public_key())
    secret = server_key.exchange(ec.ECDH(), ua_key)
    ikm = _hkdf(auth_secret, secret, b'WebPush: info\x00' + ua_public + as_public, 32)
    salt = salt or os.urandom(16)
    cek = _hkdf(salt, ikm, b'Content-Encoding: aes128gcm\x00', 16)
    nonce = _hkdf(salt, ikm, b'Content-Encoding: nonce\x00', 12)
    sealed = AESGCM(cek).encrypt(nonce, payload + b'\x02', None)  # \x02: the last (and only) record
    return salt + struct.pack('!I', RECORD_SIZE) + bytes([len(as_public)]) + as_public + sealed


def decrypt(body, ua_private, auth_secret):
    """What a browser does with encrypt()'s body (for tests)."""
    salt, id_len = body[:16], body[20]
    as_public, sealed = body[21:21 + id_len], body[21 + id_len:]
    secret = ua_private.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public))
    ikm = _hkdf(auth_secret, secret, b'WebPush: info\x00' + _point(ua_private.public_key()) + as_public, 32)
    plain = AESGCM(_hkdf(salt, ikm, b'Content-Encoding: aes128gcm\x00', 16)).decrypt(_hkdf(salt, ikm, b'Content-Encoding: nonce\x00', 12), sealed, None)
    return plain.rstrip(b'\x00')[:-1]


# --------------------------------------------------------------- signing
def subject():
    """Who to contact about these messages, for the push services: VAPID_SUBJECT, else the privacy contact or the site."""
    if settings.VAPID_SUBJECT:
        return settings.VAPID_SUBJECT
    if '@' in settings.PRIVACY_CONTACT:
        return 'mailto:' + settings.PRIVACY_CONTACT
    return settings.PUBLIC_URL or 'https://localhost'


def vapid_header(endpoint, now=None):
    """'vapid t=<signed token>, k=<public key>' for one push service (RFC 8292). Good for 12 hours."""
    parts = urlsplit(endpoint)
    head = b64u(json.dumps({'typ': 'JWT', 'alg': 'ES256'}, separators=(',', ':')).encode())
    claims = b64u(json.dumps({'aud': f'{parts.scheme}://{parts.netloc}', 'exp': int(now or time.time()) + 12 * 3600, 'sub': subject()},
                             separators=(',', ':')).encode())
    key = _private(settings.VAPID_PRIVATE_KEY)
    r, s = decode_dss_signature(key.sign(f'{head}.{claims}'.encode(), ec.ECDSA(hashes.SHA256())))
    token = f'{head}.{claims}.{b64u(r.to_bytes(32, "big") + s.to_bytes(32, "big"))}'
    return f'vapid t={token}, k={b64u(_point(key.public_key()))}'


# --------------------------------------------------------------- sending
def _post(url, data, headers, timeout=10):
    """POST to a push service: its HTTP status. (Tests replace this.)"""
    req = urllib.request.Request(url, data=data, headers=headers, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310  only the push services in PUSH_HOSTS
            return r.status
    except urllib.error.HTTPError as err:
        return err.code


GONE = 'gone'


def payload(message):
    """The bytes sent for a message, before encryption. They must fit in MAX_PAYLOAD."""
    return json.dumps(message, ensure_ascii=False, separators=(',', ':')).encode()


def send(subscription, message, ttl=12 * 3600, topic=None):
    """Send {title, body, url, tag} to one subscription ({endpoint, p256dh, auth}). True when the push service took it,
    GONE when the browser has unsubscribed (forget it), False otherwise."""
    endpoint = subscription['endpoint']
    if not settings.VAPID_PRIVATE_KEY or not allowed(endpoint):
        return False
    data = payload(message)
    if len(data) > MAX_PAYLOAD:
        raise ValueError('Push message too long')
    headers = {'TTL': str(ttl), 'Content-Encoding': 'aes128gcm', 'Content-Type': 'application/octet-stream', 'Urgency': 'normal',
               'Authorization': vapid_header(endpoint)}
    if topic:
        headers['Topic'] = topic[:32]
    try:
        status = _post(endpoint, encrypt(data, subscription['p256dh'], subscription['auth']), headers)
    except (OSError, ValueError) as err:
        log.warning('Push failed: %s', err)
        return False
    if status in (404, 410):
        return GONE
    if status >= 400:
        log.warning('Push service said %s', status)
        return False
    return True
