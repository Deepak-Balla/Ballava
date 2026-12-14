"""The public pages: the home page (/about), the terms of use (/terms) and the privacy policy (/privacy), always there, and
true to how this server is set up."""
import pytest

pytestmark = pytest.mark.django_db


def test_privacy_policy_page(client, settings, monkeypatch):
    page = client.get('/privacy')
    assert page.status_code == 200
    html = page.content.decode()
    assert 'Privacy policy' in html and 'Digital Personal Data Protection Act, 2023' in html
    assert f'after {settings.DATA_RETENTION_DAYS} days' in html and 'Delete my account' in html and 'Download my data' in html
    assert 'AI features are switched off' in html and 'Supabase' not in html and 'Twilio' not in html, 'only what this server really uses'
    settings.AI_PROVIDER, settings.PRIVACY_CONTACT, settings.SITE_OWNER = 'gemini', 'privacy@example.com', 'The Ballava team'
    monkeypatch.setenv('GEMINI_API_KEY', 'test-key')
    html = client.get('/privacy').content.decode()
    assert 'Google Gemini' in html and 'without names' in html and 'mailto:privacy@example.com' in html and 'run by The Ballava team' in html
    assert 'push service' not in html  # phone alerts are off on this server
    settings.VAPID_PRIVATE_KEY = 'set'
    assert 'push service' in client.get('/privacy').content.decode()
    assert 'Open-Meteo' not in html  # weather is off on this server
    assert "the menu travels inside the link itself" in html
    settings.WEATHER_URL = 'https://api.open-meteo.com/v1/forecast'
    text = ' '.join(client.get('/privacy').content.decode().split())
    assert "Open-Meteo: the weather for the city you pick" in text and 'Your exact location is never sent' in text
    assert 'names this app' not in text
    settings.WEATHER_URL = 'https://api.met.no/weatherapi/locationforecast/2.0/compact'  # the default
    text = ' '.join(client.get('/privacy').content.decode().split())
    assert 'MET Norway (the Norwegian Meteorological Institute): the weather for the city you pick' in text
    assert 'each request also names this app and how to reach the people who run it' in text and 'Open-Meteo' not in text


def test_privacy_policy_tells_about_error_reports_spending_and_bills(client, settings):
    text = ' '.join(client.get('/privacy').content.decode().split())
    assert 'Error reports.' in text and 'never includes who you are' in text and 'Sentry' not in text, 'Sentry is off on this server'
    assert 'Grocery spending, if you note it.' in text and 'grocery spending entries' in text
    assert 'bill photos or order screenshots' in text
    settings.SENTRY_DSN = 'https://key@o1.ingest.de.sentry.io/2'
    assert 'Sentry: receives the error reports above, so we hear when something breaks (in Germany)' in ' '.join(
        client.get('/privacy').content.decode().split())
    settings.SENTRY_DSN = 'https://key@o1.ingest.us.sentry.io/2'
    assert '(in the United States)' in client.get('/privacy').content.decode()


def test_home_page_says_what_ballava_is(client, settings, monkeypatch):
    page = client.get('/about')
    assert page.status_code == 200
    html = page.content.decode()
    assert 'A free cooking app for Indian families' in html and 'English, Hindi, Telugu and Tamil' in html
    assert 'href="/privacy"' in html and 'href="/terms"' in html and 'Google Play' not in html and 'Ballava Chef' not in html
    settings.PLAY_STORE_URL = 'https://play.google.com/store/apps/details?id=online.ballava.twa'
    monkeypatch.setenv('GEMINI_API_KEY', 'test-key')
    settings.AI_PROVIDER = 'gemini'
    html = client.get('/about').content.decode()
    assert 'Get it on Google Play' in html and 'id=online.ballava.twa' in html and 'Ballava Chef' in html
    assert client.post('/about').status_code == 405


def test_terms_of_use(client, settings, monkeypatch):
    page = client.get('/terms')
    assert page.status_code == 200
    text = ' '.join(page.content.decode().split())
    assert 'Terms of use' in text and 'laws of India' in text and 'Ballava Chef, Recipe Studio' not in text
    settings.AI_PROVIDER, settings.PRIVACY_CONTACT = 'gemini', 'help@example.com'
    monkeypatch.setenv('GEMINI_API_KEY', 'test-key')
    text = ' '.join(client.get('/terms').content.decode().split())
    assert 'come from Google Gemini, an AI' in text and 'mailto:help@example.com' in text


def test_the_app_links_to_the_home_page_terms_and_privacy():
    from pathlib import Path
    src = Path(__file__).resolve().parents[2] / 'src' / 'screens'
    for name in ('Login.jsx', 'More.jsx'):
        code = (src / name).read_text(encoding='utf-8')
        assert '/about' in code and '/terms' in code and '/privacy' in code, name
