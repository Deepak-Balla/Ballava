"""Sign-in codes by WhatsApp (Meta's Cloud API) or SMS (Twilio): signing in with a mobile number, signing in to an email
account with the number saved on it, and adding, changing or removing that number. Nothing real is ever sent."""
import io
import json
import urllib.error
import urllib.parse

import pytest
from django.contrib.auth.models import User

from kitchen.models import Profile
from .conftest import Api

pytestmark = pytest.mark.django_db


class Sent:
    """Stands in for the internet: keeps each request, and can fail like Meta or Twilio would."""

    def __init__(self, monkeypatch, fail=None):
        self.requests, self.fail = [], fail
        monkeypatch.setattr('kitchen.security.urllib.request.urlopen', self)

    def __call__(self, req, timeout):
        self.requests.append(req)
        if self.fail:
            raise urllib.error.HTTPError(req.full_url, self.fail, 'error', {}, io.BytesIO(b'{"error": {"code": 131030}}'))
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def whatsapp(settings):
    settings.WHATSAPP_TOKEN, settings.WHATSAPP_PHONE_ID, settings.WHATSAPP_TEMPLATE = 'meta-token', '1234567890', 'ballava_code'
    settings.WHATSAPP_LANGUAGES = ['en', 'hi']


@pytest.fixture
def sms(settings):
    settings.TWILIO_SID, settings.TWILIO_TOKEN, settings.TWILIO_FROM = 'AC123', 'twilio-token', '+15550000000'


@pytest.fixture
def test_mode(settings):
    settings.OTP_DEV_MODE = True


def code_for(api, phone, channel='whatsapp', path='auth/otp/request', **body):
    status, answer = api.post_json(path, {'phone': phone, 'channel': channel, **body})
    assert status == 200, answer
    return answer['devCode']


# ---------------------------------------------------------------- how codes go out
def test_the_ways_set_up_are_the_ways_offered(api, settings, whatsapp):
    settings.OTP_DEV_MODE = False
    assert api.get_json('auth/config')[1] | {'supabase': None} == {'phone': True, 'channels': ['whatsapp'], 'devOtp': False, 'supabase': None}
    status, answer = api.post_json('auth/otp/request', {'phone': '9000000001', 'channel': 'sms'})
    assert status == 400 and 'another' in answer['error'], 'SMS is not set up here'


def test_test_mode_offers_every_way_and_shows_the_code(api, test_mode):
    assert api.get_json('auth/config')[1]['channels'] == ['whatsapp', 'sms']
    status, answer = api.post_json('auth/otp/request', {'phone': '98765 43210', 'channel': 'whatsapp'})
    assert status == 200 and answer['channel'] == 'whatsapp' and answer['to'] == '+91\u00a0•••••\u00a0••210' and len(answer['devCode']) == 6


def test_a_code_on_whatsapp_uses_the_approved_template_in_the_app_language(api, monkeypatch, settings, whatsapp):
    settings.OTP_DEV_MODE = False
    sent = Sent(monkeypatch)
    status, answer = api.post_json('auth/otp/request', {'phone': '9000000004', 'channel': 'whatsapp'}, HTTP_X_BALLAVA_LANG='hi')
    assert status == 200 and 'devCode' not in answer and answer['to'] == '+91\u00a0•••••\u00a0••004'
    req = sent.requests[0]
    assert req.full_url == 'https://graph.facebook.com/v24.0/1234567890/messages' and req.get_header('Authorization') == 'Bearer meta-token'
    body = json.loads(req.data)
    code = body['template']['components'][0]['parameters'][0]['text']
    assert body['to'] == '919000000004' and body['template']['name'] == 'ballava_code' and body['template']['language'] == {'code': 'hi'}
    assert body['template']['components'][1] == {'type': 'button', 'sub_type': 'url', 'index': '0', 'parameters': [{'type': 'text', 'text': code}]}
    assert len(code) == 6 and code.isdigit()
    other = Api().post_json('auth/otp/verify', {'phone': '9000000004', 'code': code, 'name': 'Meena', 'consent': True})
    assert other[0] == 200 and other[1]['user']['phone'] == '+919000000004', 'the code from WhatsApp signs in'


def test_a_language_the_template_lacks_falls_back_to_the_first(api, monkeypatch, settings, whatsapp):
    settings.OTP_DEV_MODE = False
    sent = Sent(monkeypatch)
    api.post_json('auth/otp/request', {'phone': '9000000005', 'channel': 'whatsapp'}, HTTP_X_BALLAVA_LANG='ta')
    assert json.loads(sent.requests[0].data)['template']['language'] == {'code': 'en'}


def test_a_code_by_sms_goes_through_twilio_and_android_can_fill_it_in(api, monkeypatch, settings, sms):
    settings.OTP_DEV_MODE = False
    sent = Sent(monkeypatch)
    status, answer = api.post_json('auth/otp/request', {'phone': '9000000003', 'channel': 'sms'})
    assert status == 200 and 'devCode' not in answer and answer['channel'] == 'sms'
    req = sent.requests[0]
    fields = urllib.parse.parse_qs(req.data.decode())
    text = fields['Body'][0]
    code = text.split('is ')[1][:6]
    assert 'twilio.com' in req.full_url and fields['From'] == ['+15550000000'] and fields['To'] == ['+919000000003']
    assert text.startswith(f'Your Ballava code is {code}.') and text.endswith(f'\n\n@testserver #{code}'), 'the last line is for Android'


def test_a_twilio_messaging_service_can_send_instead_of_a_number(api, monkeypatch, settings, sms):
    settings.OTP_DEV_MODE, settings.TWILIO_FROM = False, 'MG0123456789'
    sent = Sent(monkeypatch)
    api.post_json('auth/otp/request', {'phone': '9000000006', 'channel': 'sms'})
    fields = urllib.parse.parse_qs(sent.requests[0].data.decode())
    assert fields['MessagingServiceSid'] == ['MG0123456789'] and 'From' not in fields


def test_the_old_app_without_a_choice_still_gets_an_sms(api, monkeypatch, settings, whatsapp, sms):
    settings.OTP_DEV_MODE = False
    sent = Sent(monkeypatch)
    assert api.post_json('auth/otp/request', {'phone': '9000000007'})[1]['channel'] == 'sms'
    assert 'twilio.com' in sent.requests[0].full_url


def test_a_message_that_cannot_be_sent_says_so(api, monkeypatch, settings, whatsapp):
    settings.OTP_DEV_MODE = False
    Sent(monkeypatch, fail=400)
    status, answer = api.post_json('auth/otp/request', {'phone': '9000000008', 'channel': 'whatsapp'})
    assert status == 502 and answer['error'] == 'We could not send the code by WhatsApp. Please try again.'


def test_codes_only_go_to_the_countries_allowed(api, settings, test_mode):
    status, answer = api.post_json('auth/otp/request', {'phone': '+14155550123', 'channel': 'sms'})
    assert status == 400 and 'country' in answer['error'], 'nobody can run up the bill with codes sent abroad'
    settings.PHONE_COUNTRY_CODES = ['91', '1']
    assert api.post_json('auth/otp/request', {'phone': '+14155550123', 'channel': 'sms'})[0] == 200


def test_too_many_codes_to_one_number_are_refused(api, test_mode):
    statuses = [api.post_json('auth/otp/request', {'phone': '9000000009', 'channel': 'sms'})[0] for _ in range(6)]
    assert statuses == [200] * 5 + [429]


# ---------------------------------------------------------------- an email account's code on the phone
def add_number(user, phone='9876500001', channel='whatsapp'):
    code = code_for(user, phone, channel, path='account/phone/request')
    status, answer = user.post_json('account/phone/verify', {'phone': phone, 'code': code})
    assert status == 200, answer
    return answer['user']


def test_an_email_account_signs_in_with_a_code_on_its_mobile_number(make_user, test_mode):
    owner = make_user()
    assert add_number(owner)['phone'] == '+919876500001'
    phone = Api()
    status, answer = phone.post_json('auth/email-code/request', {'email': owner.email.upper(), 'channel': 'whatsapp'})
    assert status == 200 and answer['to'] == '+91\u00a0•••••\u00a0••001' and answer['channel'] == 'whatsapp'
    wrong = str((int(answer['devCode']) % 899999) + 100001)
    assert phone.post_json('auth/email-code/verify', {'email': owner.email, 'code': wrong})[0] == 400
    status, signed = phone.post_json('auth/email-code/verify', {'email': owner.email, 'code': answer['devCode']})
    assert status == 200 and signed['user']['id'] == owner.id and 'isNew' not in signed
    assert phone.get_json('me')[1]['user']['email'] == owner.email
    assert phone.post_json('auth/email-code/verify', {'email': owner.email, 'code': answer['devCode']})[0] == 400, 'a code works once'


def test_no_number_saved_means_no_code_by_phone(make_user, api, test_mode):
    owner = make_user()
    for email in (owner.email, 'nobody@ballava.test'):
        status, answer = api.post_json('auth/email-code/request', {'email': email, 'channel': 'sms'})
        assert status == 404 and 'No mobile number is saved for this email' in answer['error']
    assert api.post_json('auth/email-code/verify', {'email': owner.email, 'code': '123456'})[0] == 400


def test_a_code_for_one_account_never_opens_another(make_user, test_mode):
    asha, ravi = make_user(), make_user()
    add_number(asha, '9876500002')
    add_number(ravi, '9876500003')
    code = Api().post_json('auth/email-code/request', {'email': asha.email, 'channel': 'sms'})[1]['devCode']
    assert Api().post_json('auth/email-code/verify', {'email': ravi.email, 'code': code})[0] == 400


def test_asking_for_codes_for_an_email_again_and_again_is_slowed(make_user, api, test_mode):
    owner = make_user()
    add_number(owner, '9876500004')
    statuses = [api.post_json('auth/email-code/request', {'email': owner.email, 'channel': 'sms'})[0] for _ in range(7)]
    assert 429 in statuses


def test_the_same_number_signs_in_to_the_same_account(make_user, test_mode):
    owner = make_user()
    add_number(owner, '9876500005')
    phone = Api()
    code = code_for(phone, '9876500005', 'sms')
    status, answer = phone.post_json('auth/otp/verify', {'phone': '9876500005', 'code': code})
    assert status == 200 and answer['user']['id'] == owner.id and not answer['isNew']


# ---------------------------------------------------------------- the number on an account
def test_a_number_is_saved_only_with_its_code(make_user, test_mode):
    owner = make_user()
    code = code_for(owner, '9876500006', path='account/phone/request')
    wrong = str((int(code) % 899999) + 100001)
    assert owner.post_json('account/phone/verify', {'phone': '9876500006', 'code': wrong})[0] == 400
    assert Profile.objects.get(user_id=owner.id).phone is None
    assert Api().post_json('account/phone/request', {'phone': '9876500006', 'channel': 'sms'})[0] == 401, 'signed in only'


def test_a_number_on_another_account_cannot_be_taken(make_user, test_mode):
    asha, ravi = make_user(), make_user()
    add_number(asha, '9876500007')
    status, answer = ravi.post_json('account/phone/request', {'phone': '9876500007', 'channel': 'sms'})
    assert status == 409 and 'already used' in answer['error']
    status, answer = asha.post_json('account/phone/request', {'phone': '9876500007', 'channel': 'sms'})
    assert status == 400, 'already yours'


def test_an_email_account_can_remove_its_number(make_user, test_mode):
    owner = make_user()
    add_number(owner, '9876500008')
    status, answer = owner.post_json('account/phone/remove')
    assert status == 200 and answer['user']['phone'] is None
    assert Api().post_json('auth/email-code/request', {'email': owner.email, 'channel': 'sms'})[0] == 404


def test_a_mobile_account_changes_its_number_but_cannot_remove_it(api, test_mode):
    code = code_for(api, '9876500009', 'sms')
    assert api.post_json('auth/otp/verify', {'phone': '9876500009', 'code': code, 'name': 'Meena', 'consent': True})[0] == 200
    status, answer = api.post_json('account/phone/remove')
    assert status == 400 and "can't be removed" in answer['error']
    assert add_number(api, '9876500010', 'sms')['phone'] == '+919876500010'
    assert User.objects.filter(username='phone:+919876500010').exists(), 'known by the new number'
    again = Api()
    code = code_for(again, '9876500010', 'sms')
    assert again.post_json('auth/otp/verify', {'phone': '9876500010', 'code': code})[1]['user']['name'] == 'Meena'
    fresh = Api()
    code = code_for(fresh, '9876500009', 'sms')
    status, answer = fresh.post_json('auth/otp/verify', {'phone': '9876500009', 'code': code, 'name': 'Someone new', 'consent': True})
    assert status == 200 and answer['isNew'], 'the old number is free for someone else'
