"""Error reports (kitchen/errors.py): whoever runs Ballava hears when something breaks, and never who it was or what they typed."""
import json
import logging

import pytest

from kitchen import errors

pytestmark = pytest.mark.django_db


def test_scrub_keeps_what_and_where_and_drops_who_and_what_they_sent():
    event = {
        'message': 'boom', 'user': {'id': 7, 'email': 'asha@example.com', 'ip_address': '1.2.3.4'},
        'request': {'url': 'https://ballava.online/api/auth/supabase?code=SECRET#access_token=abc', 'method': 'POST',
                    'headers': {'User-Agent': 'Phone', 'Cookie': 'sessionid=xyz', 'X-CSRFToken': 'tok', 'Authorization': 'Bearer q'},
                    'data': {'password': 'kadai-masala-42'}, 'cookies': {'sessionid': 'xyz'}, 'query_string': 'code=SECRET'},
        'breadcrumbs': {'values': [{'category': 'httplib', 'data': {'url': 'https://example.com/v1?key=SECRET', 'method': 'GET'}}]},
    }
    out = errors.scrub(event)
    assert out['message'] == 'boom' and 'user' not in out
    assert out['request'] == {'url': 'https://ballava.online/api/auth/supabase', 'method': 'POST', 'headers': {'User-Agent': 'Phone'}}
    assert out['breadcrumbs']['values'][0]['data']['url'] == 'https://example.com/v1'
    assert 'SECRET' not in json.dumps(out) and 'kadai' not in json.dumps(out) and 'xyz' not in json.dumps(out)


def test_where_keeps_the_screen_name_only():
    assert errors.screen_only('/#/recipe/dal_tadka?x=1') == '/#/recipe'
    assert errors.screen_only('/?code=SECRET#/plan') == '/#/plan'
    assert errors.screen_only('/#access_token=abc&refresh_token=def') == '/'
    assert errors.screen_only('') == ''


def test_errors_on_phones_are_logged(api, caplog):
    with caplog.at_level(logging.WARNING, logger='kitchen'):
        status, out = api.post_json('report-error', {'message': "Cannot read properties of undefined (reading 'qty')",
                                                     'where': '/#/recipe/paneer_butter_masala', 'stack': 'at Recipe (app.js:1:2)', 'version': 'abc'})
    assert status == 200 and out == {'ok': True}
    assert "reading 'qty'" in caplog.text and '(at /#/recipe,' in caplog.text and 'paneer' not in caplog.text
    assert api.get('/api/report-error').status_code == 405


def test_error_reports_go_to_sentry_when_it_is_on(api, monkeypatch):
    import sentry_sdk
    sent = []
    monkeypatch.setitem(errors._on, 'sentry', True)
    monkeypatch.setattr(sentry_sdk, 'capture_message', lambda text, level=None: sent.append((text, level)))
    api.post_json('report-error', {'message': 'x' * 1000, 'where': '/#/plan?week=2'})
    assert sent == [('In the app: ' + 'x' * 300, 'error')]


def test_error_reports_are_rate_limited(api):
    answers = [api.post_json('report-error', {'message': f'error {n}'})[1]['ok'] for n in range(31)]
    assert answers[:30] == [True] * 30 and answers[30] is False


def test_sentry_is_off_in_tests_and_without_a_dsn(settings):
    assert settings.SENTRY_DSN == '' and not errors.sentry_on()
