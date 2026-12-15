"""Phone alerts: Web Push encryption and signing (kitchen/push.py), and the daily alert (kitchen/reminders.py)."""
import json
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from django.contrib.auth.models import User

from kitchen import push, reminders
from kitchen.models import FamilyData, PushSubscription
from kitchen.planner import add_days

pytestmark = pytest.mark.django_db
IST = timezone(timedelta(hours=5, minutes=30))
DAY = 86400000

# RFC 8291, section 5: the worked example.
RFC = {'as_private': 'yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw', 'ua_private': 'q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94',
       'ua_public': 'BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4', 'auth': 'BTBZMqHH6r4Tts7J_aSIgg',
       'salt': 'DGv6ra1nlYgDCS1FRnbzlw',
       'message': 'DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN'}
ENDPOINT = 'https://fcm.googleapis.com/fcm/send/abc123'


def test_encryption_matches_the_standard():
    body = push.encrypt(b'When I grow up, I want to be a watermelon', RFC['ua_public'], RFC['auth'], salt=push.unb64u(RFC['salt']),
                        server_key=push._private(RFC['as_private']))
    assert push.b64u(body) == RFC['message']
    assert push.decrypt(body, push._private(RFC['ua_private']), push.unb64u(RFC['auth'])) == b'When I grow up, I want to be a watermelon'


def test_each_message_is_encrypted_afresh_and_only_that_phone_can_read_it():
    phone = Phone()
    a, b = push.encrypt(b'hello', phone.p256dh, phone.auth), push.encrypt(b'hello', phone.p256dh, phone.auth)
    assert a != b and phone.read(a) == phone.read(b) == b'hello'
    with pytest.raises(Exception):
        Phone().read(a)
    with pytest.raises(ValueError):
        push.encrypt(b'x', 'short', phone.auth)


def test_the_signature_is_one_push_services_accept(settings):
    settings.VAPID_PRIVATE_KEY, public = push.new_keys()
    settings.VAPID_SUBJECT = 'mailto:alerts@example.com'
    header = push.vapid_header(ENDPOINT, now=1_800_000_000)
    token, k = header.removeprefix('vapid t=').split(', k=')
    assert k == public == push.public_key()
    head, claims, sig = token.split('.')
    assert json.loads(push.unb64u(head)) == {'typ': 'JWT', 'alg': 'ES256'}
    assert json.loads(push.unb64u(claims)) == {'aud': 'https://fcm.googleapis.com', 'exp': 1_800_000_000 + 12 * 3600, 'sub': 'mailto:alerts@example.com'}
    raw = push.unb64u(sig)
    key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), push.unb64u(public))
    key.verify(encode_dss_signature(int.from_bytes(raw[:32], 'big'), int.from_bytes(raw[32:], 'big')), f'{head}.{claims}'.encode(), ec.ECDSA(hashes.SHA256()))


def test_only_real_push_services_are_sent_to():
    for url in (ENDPOINT, 'https://updates.push.services.mozilla.com/wpush/v2/x', 'https://web.push.apple.com/QA', 'https://db5p.notify.windows.com/w/?token=x'):
        assert push.allowed(url), url
    for url in ('http://fcm.googleapis.com/x', 'https://fcm.googleapis.com:8443/x', 'https://localhost/x', 'https://169.254.169.254/latest',
                'https://fcm.googleapis.com.evil.example/x', 'https://evilfcm.googleapis.com.example/x', 'file:///etc/passwd', '', None):
        assert not push.allowed(url), url


class Phone:
    """A browser's side of Web Push: its keys, and what it received."""
    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.p256dh = push.b64u(push._point(self.key.public_key()))
        self.secret = b'0123456789abcdef'
        self.auth = push.b64u(self.secret)

    def read(self, body):
        return push.decrypt(body, self.key, self.secret)

    def subscription(self, endpoint=ENDPOINT):
        return {'endpoint': endpoint, 'keys': {'p256dh': self.p256dh, 'auth': self.auth}}


class Outbox(list):
    status = 201  # what the push service answers


@pytest.fixture
def outbox(settings, monkeypatch):
    """Phone alerts switched on, with what would be sent to the push service kept here instead."""
    settings.VAPID_PRIVATE_KEY = push.new_keys()[0]
    settings.REMINDER_HOUR = 9
    sent = Outbox()

    def fake_post(url, data, headers, timeout=10):
        sent.append({'url': url, 'data': data, 'headers': headers})
        return sent.status
    monkeypatch.setattr(push, '_post', fake_post)
    return sent


def test_turning_alerts_on_needs_an_account_and_sends_a_first_alert(api, make_user, outbox):
    phone = Phone()
    status, _ = api.post_json('push/subscribe', {'subscription': phone.subscription()})
    assert status == 401
    user = make_user()
    key = json.loads(user.get('/api/push/key').content)
    assert key['key'] == push.public_key() and key['hour'] == 9
    status, d = user.post_json('push/subscribe', {'subscription': phone.subscription(), 'lang': 'hi', 'tz': -330})
    assert status == 200 and d['sent']
    sub = PushSubscription.objects.get()
    assert (sub.endpoint, sub.lang, sub.tz, str(sub.user_id)) == (ENDPOINT, 'hi', -330, user.id)
    # The first alert, encrypted for this phone, in Hindi, signed with the site's key.
    hello = json.loads(phone.read(outbox[0]['data']))
    assert hello['tag'] == 'ballava-hello' and hello['url'] == './#/dashboard'
    assert outbox[0]['headers']['Content-Encoding'] == 'aes128gcm' and outbox[0]['headers']['Authorization'].startswith('vapid t=')
    # The app keeping the language up to date: no second alert.
    status, d = user.post_json('push/subscribe', {'subscription': phone.subscription(), 'lang': 'te', 'quiet': True})
    assert status == 200 and not d['sent'] and len(outbox) == 1 and PushSubscription.objects.get().lang == 'te'
    # A made-up address is refused, so the server never calls anywhere else.
    for bad in ({'subscription': phone.subscription('https://intranet.example/hook')}, {'subscription': {'endpoint': ENDPOINT, 'keys': {}}}, {}):
        assert user.post_json('push/subscribe', bad)[0] == 400
    status, _ = user.post_json('push/unsubscribe', {'endpoint': ENDPOINT})
    assert status == 200 and not PushSubscription.objects.exists()


def test_without_a_key_alerts_are_simply_off(api, make_user):
    assert json.loads(api.get('/api/push/key').content)['key'] is None
    assert make_user().post_json('push/subscribe', {'subscription': Phone().subscription()})[0] == 503
    assert reminders.send_due() == {'sent': 0, 'quiet': 0, 'gone': 0, 'failed': 0}


def at(hour, day=5):
    """A moment on 5 December 2026 in India."""
    return datetime(2026, 12, day, hour, 0, tzinfo=IST)


def family(user, **data):
    household = User.objects.get(pk=user.id).profile.household
    for key, value in data.items():
        FamilyData.objects.create(household=household, key=key, value=value)


def subscribe(user, phone, lang='en'):
    return PushSubscription.objects.create(user=User.objects.get(pk=user.id), endpoint=ENDPOINT, p256dh=phone.p256dh, auth=phone.auth, lang=lang)


def test_the_daily_alert_says_what_matters_once_a_day(make_user, outbox):
    user, phone = make_user(), Phone()
    now = at(10)
    ms = int(now.timestamp() * 1000)
    today = '2026-12-05'
    family(user,
           members=[{'name': 'Amma'}, {'name': 'Riya', 'dob': '2015-12-12'}],
           pantry=[{'id': i} for i in ('spinach', 'onion', 'garlic', 'green_chilli', 'cumin')]
           + [{'id': 'paneer', 'addedAt': ms - 3 * DAY, 'expiresAt': ms + 20 * 3600 * 1000},
              {'id': 'toor_dal', 'addedAt': ms - 4 * DAY, 'amount': 500}],
           plan={add_days(today, d): {'lunch': 'dal_tadka'} for d in range(-4, 7)},
           occasions=[{'kind': 'anniversary', 'name': 'Amma & Appa', 'date': '2001-12-05'}])
    subscribe(user, phone)
    assert reminders.send_due(now=at(8)) == {'sent': 0, 'quiet': 0, 'gone': 0, 'failed': 0}  # before 9 o'clock their time
    assert reminders.send_due(now=now)['sent'] == 1
    msg = json.loads(phone.read(outbox[0]['data']))
    lines = [msg['title'], *msg['body'].split('\n')]
    assert lines[0] == '💍 Happy anniversary, Amma & Appa!'
    assert "🎂 Riya's birthday is in a week. Ballava can plan a special menu." in lines
    assert any(line.startswith('⏳ Paneer goes off tomorrow. How about ') for line in lines), lines
    assert any(line.startswith('📉 Running low: ') and 'Toor' in line for line in lines), lines
    assert msg['url'] == './#/dashboard' and msg['tag'] == 'ballava-daily'
    # Once a day, even if asked again (another server process, or the scheduler and the app at once).
    assert reminders.send_due(now=at(18))['sent'] == 0 and len(outbox) == 1
    # Next day: the staple running low isn't said again for a week.
    assert reminders.send_due(now=at(10, day=6))['sent'] == 1
    tomorrow = json.loads(phone.read(outbox[1]['data']))
    assert 'Running low' not in tomorrow['title'] + tomorrow['body']


def test_alerts_come_in_the_familys_language_and_stop_when_the_phone_unsubscribes(make_user, outbox):
    user, phone = make_user(), Phone()
    ms = int(at(10).timestamp() * 1000)
    family(user, pantry=[{'id': 'paneer', 'expiresAt': ms + 2 * 3600 * 1000}, {'id': 'curd', 'expiresAt': ms + 26 * 3600 * 1000}],
           members=[{'name': 'Amma'}])
    subscribe(user, phone, lang='hi')
    reminders.send_due(now=at(10))
    msg = json.loads(phone.read(outbox[0]['data']))
    assert 'पनीर' in msg['title'] and 'दही' in msg['body']  # paneer goes off today, curd tomorrow
    outbox.status = 410  # the browser was reset: the push service says it's gone
    assert reminders.send_due(now=at(10, day=6))['gone'] == 1 and not PushSubscription.objects.exists()


def test_food_that_has_gone_off_is_said_once_and_every_item_going_off_is_named(make_user, outbox):
    user, phone = make_user(), Phone()
    ms = int(at(10).timestamp() * 1000)
    family(user, members=[{'name': 'Amma'}],
           pantry=[{'id': 'curd', 'expiresAt': ms - 2 * DAY},  # went off on 3 December
                   {'id': 'amma_pickle', 'expiresAt': ms - DAY},  # the family's own item, went off yesterday
                   {'id': 'rice'}]  # keeps
           + [{'id': i, 'expiresAt': ms + 3600 * 1000} for i in ('paneer', 'milk', 'spinach', 'tomato')])  # go off today
    subscribe(user, phone)
    assert reminders.send_due(now=at(10))['sent'] == 1
    msg = json.loads(phone.read(outbox[0]['data']))
    lines = [msg['title'], *msg['body'].split('\n')]
    assert sum(line.startswith('⏳') and ' goes off today.' in line for line in lines) == 2, lines  # the first two, with a dish
    assert '⏳ Also going off today or tomorrow: Spinach, Tomato.' in lines, lines  # and the rest by name
    assert '⚠️ Gone off: Amma pickle, Curd. Check them, and take them out of My kitchen.' in lines, lines
    # Next day: what went off yesterday is said, and what was said already isn't (still in the kitchen, still on the Dashboard).
    assert reminders.send_due(now=at(10, day=6))['sent'] == 1
    msg = json.loads(phone.read(outbox[1]['data']))
    lines = [msg['title'], *msg['body'].split('\n')]
    assert '⚠️ Gone off: Paneer, Milk, Spinach, Tomato. Check them, and take them out of My kitchen.' in lines, lines
    assert 'Curd' not in msg['title'] + msg['body'] and 'pickle' not in msg['title'] + msg['body']
    # A month on, anything still in the kitchen is said once more.
    assert reminders.send_due(now=datetime(2027, 1, 5, 10, tzinfo=IST))['sent'] == 1
    msg = json.loads(phone.read(outbox[2]['data']))
    assert 'Amma pickle, Curd' in msg['body'] and 'Paneer' not in msg['body']


def test_one_item_gone_off_is_said_plainly_in_the_familys_language(make_user, outbox):
    user, phone = make_user(), Phone()
    family(user, pantry=[{'id': 'curd', 'expiresAt': int(at(10).timestamp() * 1000) - DAY}], members=[{'name': 'Amma'}])
    subscribe(user, phone)
    reminders.send_due(now=at(10))
    assert json.loads(phone.read(outbox[0]['data']))['body'] == '⚠️ Curd has gone off. Check it, and take it out of My kitchen.'
    PushSubscription.objects.update(lang='te', last_sent_on=None, told={})
    reminders.send_due(now=at(11))
    assert json.loads(phone.read(outbox[1]['data']))['body'] == '⚠️ పెరుగు పాడైపోయింది. ఒకసారి చూసి, నా వంటగది నుంచి తీసేయండి.'


def test_a_long_alert_keeps_what_fits_and_says_the_rest_another_day(monkeypatch):
    ms = int(at(10).timestamp() * 1000)
    data = {'members': [{'name': 'Amma'}], 'pantry': [{'id': 'paneer', 'expiresAt': ms + 3600 * 1000}, {'id': 'curd', 'expiresAt': ms - DAY}]}
    full, told = reminders.compose(data, ms, -330)
    lines = [full['title'], *full['body'].split('\n')]
    assert len(lines) == 2 and told == {'gone:curd:2026-12-04': '2026-12-05'}
    monkeypatch.setattr(push, 'MAX_PAYLOAD', len(push.payload(reminders._message(lines[:1]))))  # room for the first line only
    short, told = reminders.compose(data, ms, -330)
    assert short == reminders._message(lines[:1]) and told == {}, "what wasn't said isn't remembered as said"


def test_nothing_to_say_means_no_alert(make_user, outbox):
    user, phone = make_user(), Phone()
    family(user, pantry=[{'id': 'rice'}], members=[{'name': 'Amma'}])
    subscribe(user, phone)
    assert reminders.send_due(now=at(10)) == {'sent': 0, 'quiet': 1, 'gone': 0, 'failed': 0} and outbox == []


def test_signing_out_stops_that_accounts_alerts_on_this_phone(make_user, outbox):
    user, phone = make_user(), Phone()
    user.post_json('push/subscribe', {'subscription': phone.subscription()})
    status, d = user.post_json('auth/logout', {'pushEndpoint': ENDPOINT})
    assert status == 200 and d['pushRemoved'] and not PushSubscription.objects.exists()


def test_a_scheduler_can_send_them_with_the_secret(api, settings, outbox):
    assert api.get('/api/cron/reminders').status_code == 404  # no CRON_SECRET: not there
    settings.CRON_SECRET = 'a-long-random-secret'
    assert api.get('/api/cron/reminders', HTTP_X_CRON_SECRET='wrong').status_code == 403
    r = api.get('/api/cron/reminders', HTTP_X_CRON_SECRET='a-long-random-secret')
    assert r.status_code == 200 and json.loads(r.content) == {'sent': 0, 'quiet': 0, 'gone': 0, 'failed': 0}


def test_the_alerts_buttons_take_gone_off_food_out_and_put_what_is_low_on_the_list(make_user, outbox, api):
    user, phone = make_user(), Phone()
    ms = int(at(10).timestamp() * 1000)
    family(user, members=[{'name': 'Amma'}], shopping=[{'id': 'onion', 'done': False}],
           pantry=[{'id': 'curd', 'expiresAt': ms - 2 * DAY}, {'id': 'rice'}, {'id': 'toor_dal', 'addedAt': ms - 4 * DAY, 'amount': 500}],
           plan={add_days('2026-12-05', d): {'lunch': 'dal_tadka'} for d in range(-4, 7)})  # dal every day: the toor dal runs low
    subscribe(user, phone, lang='hi')
    reminders.send_due(now=at(10))
    msg = json.loads(phone.read(outbox[0]['data']))
    assert [a['action'] for a in msg['actions']] == ['remove', 'list'] and msg['actions'][0]['title'] == 'रसोई से हटाएँ'
    household = User.objects.get(pk=user.id).profile.household
    version = FamilyData.objects.get(household=household, key='pantry').version

    # Tapped on the phone: the service worker sends the alert's note back, with no cookie and no CSRF token.
    status, done = api.post_json('push/act', {'token': msg['act'], 'action': 'remove'})
    assert status == 200 and 'दही' in done['say']
    pantry = FamilyData.objects.get(household=household, key='pantry')
    assert [p['id'] for p in pantry.value] == ['rice', 'toor_dal'] and pantry.version == version + 1, 'a new version, so every phone takes it'
    assert api.post_json('push/act', {'token': msg['act'], 'action': 'remove'})[1]['say'] == 'पहले से ही मेरी रसोई से बाहर है।'

    status, done = api.post_json('push/act', {'token': msg['act'], 'action': 'list'})
    shopping = FamilyData.objects.get(household=household, key='shopping').value
    assert status == 200 and [s['id'] for s in shopping] == ['onion', 'toor_dal'] and shopping[1]['done'] is False and shopping[1]['grams'] > 0
    assert api.post_json('push/act', {'token': msg['act'], 'action': 'list'})[1]['say'] == 'पहले से ही आपकी खरीदारी की सूची में है।'


def test_alert_buttons_cannot_be_forged_reused_late_or_used_after_leaving_the_family(make_user, api, settings):
    user = make_user()
    household = User.objects.get(pk=user.id).profile.household
    family(user, pantry=[{'id': 'curd', 'expiresAt': 1}, {'id': 'milk', 'expiresAt': 2}])
    note = reminders.sign_act({'u': int(user.id), 'h': household.pk}, {'remove': ['curd']})
    assert api.post_json('push/act', {'token': note[:-2] + 'xx', 'action': 'remove'})[0] == 403
    assert api.post_json('push/act', {'token': note, 'action': 'list'})[0] == 400, 'only the buttons that came with that alert'
    forged = reminders.sign_act({'u': int(user.id), 'h': household.pk + 999}, {'remove': ['milk']})
    assert api.post_json('push/act', {'token': forged, 'action': 'remove'})[0] == 403
    old = reminders.signing.TimestampSigner(salt=reminders.ACT_SALT)
    import time as clock
    real = clock.time
    try:
        clock.time = lambda: real() - (reminders.ACT_DAYS + 1) * 86400
        stale = reminders.signing.dumps({'u': int(user.id), 'h': household.pk, 'remove': ['milk']}, salt=reminders.ACT_SALT)
    finally:
        clock.time = real
    assert old and api.post_json('push/act', {'token': stale, 'action': 'remove'})[0] == 403
    pantry = FamilyData.objects.get(household=household, key='pantry').value
    assert [p['id'] for p in pantry] == ['curd', 'milk'], 'nothing changed'
    assert api.post_json('push/act', {'token': note, 'action': 'remove'})[0] == 200


def test_bought_again_since_the_alert_stays_in_the_kitchen(make_user, api):
    user = make_user()
    household = User.objects.get(pk=user.id).profile.household
    family(user, pantry=[{'id': 'curd', 'expiresAt': 4102444800000}])  # bought again: good till 2100
    note = reminders.sign_act({'u': int(user.id), 'h': household.pk}, {'remove': ['curd']})
    assert api.post_json('push/act', {'token': note, 'action': 'remove'})[1]['say'] == 'Already out of My kitchen.'
    assert FamilyData.objects.get(household=household, key='pantry').value == [{'id': 'curd', 'expiresAt': 4102444800000}]


def test_grocery_spending_near_or_over_the_budget_is_said_once_a_month():
    ms = int(at(10).timestamp() * 1000)
    data = {'members': [{'name': 'Amma'}], 'prefs': {'budget': 12000},
            'spending': [{'id': 'a', 'date': '2026-12-02', 'amount': 9000}, {'id': 'b', 'date': '2026-12-04', 'amount': '2000.5'},
                         {'id': 'c', 'date': '2026-11-30', 'amount': 5000}, {'id': 'd', 'date': '2026-12-01', 'amount': 'lots'}]}
    msg, told = reminders.compose(data, ms, -330)
    assert msg['body'] == '💸 Groceries this month: ₹11,001 of your ₹12,000 budget.' and told['budget:2026-12:near'] == '2026-12-05'
    assert reminders.compose(data, ms, -330, told)[0] is None, 'said once'
    data['spending'].append({'id': 'e', 'date': '2026-12-05', 'amount': 1500})
    msg, told = reminders.compose(data, ms, -330, told)
    assert msg['body'] == '💸 Groceries this month: ₹12,501, over your ₹12,000 budget.'
    assert reminders.compose(data, ms, -330, told)[0] is None
    data['prefs'] = {'budget': 'none'}
    assert reminders.compose(data, ms, -330)[0] is None
    assert reminders.rupees(120000) == '₹1,20,000' and reminders.rupees(999) == '₹999' and reminders.rupees(12345678) == '₹1,23,45,678'
