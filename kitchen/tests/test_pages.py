"""The privacy policy at /privacy: always there, and true to how this server is set up."""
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
