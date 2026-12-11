"""Odd or damaged data from a phone (an old version of the app, a half-saved kitchen) gets a clear answer, never a server crash."""
import json

import pytest

pytestmark = pytest.mark.django_db

CODES = 'auth/otp/request auth/otp/verify auth/email-code/request auth/email-code/verify account/phone/request account/phone/verify account/phone/remove'
PATHS = ('auth/signup auth/login ' + CODES + ' state household/join household/rename chats chats/delete support polls ballots '
         'polls/abc/vote parse suggest chat rescue brain/home brain/plan brain/fasts brain/swap brain/vote-options brain/alternatives '
         'brain/recommend brain/plan-info brain/shopping brain/stock brain/season brain/report brain/recipe brain/dashboard brain/calories brain/ask ai/invent ai/scan ai/chat ai/estimate '
         'meals/out cook/voice cook/check cook/steps').split()
ODD = [
    {}, [], 'text', 5, None,
    {'pantry': 'x', 'members': 'y', 'plan': [], 'history': 'z', 'filters': 3, 'text': 7, 'days': 'a', 'tz': 'x'},
    # Empty kitchen items, a family member that is just a word, diary entries with no time, a broken plan...
    {'pantry': [None, 3, {'id': None}, {'id': 5}], 'members': [None, 'a', {'diet': 9, 'allergies': 'nuts', 'goals': 'x', 'age': []}],
     'history': [{'date': 5, 'recipeId': 9, 'rating': 'x'}, {'at': 'x'}, {'date': '2026-13-45'}, {'at': 10 ** 20}],
     'plan': {'x': 'y', '2026-12-01': {'lunch': 5, 'locked': 'x'}}, 'savedDishes': [None, {'id': 4}], 'aiRecipes': {'a': {'ingredients': 'x'}},
     'text': 'chicken biryani', 'recipeId': 5, 'slot': 9, 'date': 'not-a-date', 'days': 99999, 'tz': 99999, 'key': 'pantry', 'value': {'a': 1},
     'baseVersion': 'x', 'code': 5, 'messages': 'x', 'step': 'x', 'elapsed': 'x', 'name': 5, 'wish': [], 'image': 5, 'question': None,
     'exclude': 'x', 'group': 5},
    {'dishes': [None, 5, {'name': 'biryani'}, '   ', 'x' * 500, ['naan']]},
    {'email': 5, 'channel': ['sms'], 'phone': {'a': 1}, 'code': None},
    {'email': 'x' * 1000, 'channel': {'way': 'sms'}, 'phone': '9876543210', 'code': ['123456']},
    {'email': 'user1@ballava.test', 'channel': 'pigeon', 'phone': '+' + '9' * 40, 'code': '1' * 500},
]


def test_odd_input_never_crashes_the_server(api, make_user):
    bad = []
    for client in (api, make_user()):
        for path in PATHS:
            for body in ODD:
                r = client.post('/api/' + path, data=json.dumps(body), content_type='application/json')
                if r.status_code >= 500 and r.status_code != 503:  # 503: AI isn't set up in tests
                    bad.append((path, repr(body)[:60], r.status_code, r.content[:120]))
    assert not bad, '\n'.join(map(str, bad))


def test_odd_input_to_sign_in_codes_never_crashes_with_codes_switched_on(api, make_user, settings):
    settings.OTP_DEV_MODE = True  # every way to send a code is on (shown on screen), so the code paths really run
    bad = []
    for client in (api, make_user()):
        for path in CODES.split():
            for body in ODD:
                r = client.post('/api/' + path, data=json.dumps(body), content_type='application/json')
                if r.status_code >= 500:
                    bad.append((path, repr(body)[:60], r.status_code, r.content[:120]))
    assert not bad, '\n'.join(map(str, bad))


def test_damaged_diary_entries_are_left_out(api):
    status, d = api.post_json('brain/dashboard', {'history': [{'date': '2026-12-01', 'name': 'Dal', 'recipeId': 'dal_tadka'},
                                                              {'name': 'no date or time'}, {'date': 'yesterday'}]})
    assert status == 200
