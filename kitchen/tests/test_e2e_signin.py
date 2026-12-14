"""Real-browser test of signing in with Supabase (a stand-in for it: see fake_supabase.py).   Run: pytest -m e2e"""
import re
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import expect

from kitchen import supabase
from .e2e_helpers import browser, device, errors, more, no_sideways_scroll, site, snap  # noqa: F401
from .fake_supabase import CODE, GOOGLE_CLIENT, PUBLISHABLE, SECRET, FakeSupabase

pytestmark = pytest.mark.e2e
PASSWORD = 'kadai-masala-42'


@pytest.fixture(scope='module')
def auth(site):
    from django.conf import settings
    fake = FakeSupabase()
    settings.SUPABASE_URL = settings.SUPABASE_AUTH_URL = fake.url
    settings.SUPABASE_PUBLISHABLE_KEY, settings.SUPABASE_SECRET_KEY = PUBLISHABLE, SECRET
    settings.SECURE_CSP['connect-src'].append(fake.url)
    supabase._settings.update(at=0.0, data=None)
    yield fake
    settings.SUPABASE_URL = settings.SUPABASE_AUTH_URL = settings.SUPABASE_PUBLISHABLE_KEY = settings.SUPABASE_SECRET_KEY = ''
    settings.SECURE_CSP['connect-src'].remove(fake.url)
    supabase._settings.update(at=0.0, data=None)
    fake.stop()


def home(p):
    p.get_by_role('navigation', name='Main').wait_for()


def sign_in(p, site, email, password=PASSWORD):
    p.goto(site)
    p.get_by_label('Email').fill(email)
    p.get_by_label('Password', exact=True).fill(password)
    p.get_by_role('button', name='Sign in', exact=True).last.click()


def test_create_an_account_with_a_code_from_the_email(device, site, auth):
    p = device()
    p.goto(site)
    p.get_by_role('button', name='Continue with Google').wait_for()
    # One sign-in page: Google first, then email. Making an account is a small link underneath.
    p.get_by_role('heading', name='Sign in').wait_for()
    expect(p.get_by_role('group', name='Who is signing in')).to_have_count(0)
    expect(p.get_by_label('Your name')).to_have_count(0)
    snap(p, '20-login-supabase')
    no_sideways_scroll(p, 'sign in')
    p.get_by_role('button', name='Create one here').click()
    p.get_by_role('heading', name='Create your account').wait_for()
    expect(p.get_by_role('button', name='Continue with Google')).to_be_visible()
    snap(p, '20-login-create')
    p.get_by_role('button', name='Sign in', exact=True).click()  # "Already have an account? Sign in"
    expect(p.get_by_label('Your name')).to_have_count(0)
    p.get_by_role('button', name='Create one here').click()
    p.get_by_label('Your name').fill('Asha')
    p.get_by_label('Email').fill('Asha@Example.com')
    p.get_by_label('Password', exact=True).fill(PASSWORD)
    p.get_by_role('button', name='Create account').last.click()
    p.get_by_role('alert').get_by_text(re.compile('Please agree')).wait_for()
    p.get_by_role('checkbox').check()
    p.get_by_role('button', name='Create account').last.click()
    p.get_by_text('We sent an email to asha@example.com').wait_for()
    snap(p, '20-login-code')
    p.get_by_label('Code from the email').fill('000000')
    p.get_by_role('button', name='Confirm and continue').click()
    p.get_by_role('alert').get_by_text(re.compile('not right, or it has expired')).wait_for()
    p.get_by_role('button', name='Send the email again').click()
    p.get_by_text('A new email is on its way').wait_for()
    p.get_by_label('Code from the email').fill(CODE)
    p.get_by_role('button', name='Confirm and continue').click()
    home(p)
    more(p, 'Account')
    p.get_by_text('asha@example.com').wait_for()
    stored = p.evaluate("Object.entries(localStorage).map(e => e.join('=')).join(' ') + document.cookie")
    assert 'token-' not in stored, "Supabase's token isn't kept in the browser"
    # Still signed in after a reload; and out means out.
    p.reload()
    home(p)
    more(p, 'Account')
    p.get_by_role('button', name='Sign out').click()
    p.get_by_role('button', name='Continue with Google').wait_for()
    p.context.close()


def test_creating_an_account_for_an_email_that_has_one_says_so(device, site, auth):
    """Supabase answers as if it made the account but sends no email: Ballava says so and offers to sign in instead."""
    auth.add('nila@example.com', name='Nila')
    emails = len(auth.emails)
    p = device()
    p.goto(site)
    p.get_by_role('button', name='Create one here').click()
    p.get_by_label('Your name').fill('Nila')
    p.get_by_label('Email').fill('Nila@Example.com')
    p.get_by_label('Password', exact=True).fill(PASSWORD)
    p.get_by_role('checkbox').check()
    p.get_by_role('button', name='Create account').last.click()
    p.get_by_role('alert').get_by_text('An account with this email already exists. Please sign in.').wait_for()
    p.get_by_role('heading', name='Sign in').wait_for()
    expect(p.get_by_label('Code from the email')).to_have_count(0)
    expect(p.get_by_label('Email')).to_have_value('Nila@Example.com')
    assert len(auth.emails) == emails, 'no email was sent'
    p.get_by_role('button', name='Sign in', exact=True).last.click()  # the password is still filled in
    home(p)  # she already agreed on the form she just filled in
    p.context.close()


def test_sign_in_and_wrong_passwords(device, site, auth):
    p = device()
    sign_in(p, site, 'asha@example.com', 'wrong-password')
    p.get_by_role('alert').get_by_text('That email or password is not right.').wait_for()
    p.get_by_role('button', name='Show password').click()  # what did I type?
    expect(p.get_by_label('Password', exact=True)).to_have_attribute('type', 'text')
    p.get_by_label('Password', exact=True).fill(PASSWORD)
    p.get_by_role('button', name='Sign in', exact=True).last.click()
    home(p)
    p.context.close()


def test_signing_in_before_confirming_sends_a_new_code(device, site, auth):
    auth.add('half@example.com', confirmed=False, name='Half')
    p = device()
    sign_in(p, site, 'half@example.com')
    p.get_by_text("Your email isn't confirmed yet").wait_for()
    p.get_by_label('Code from the email').fill(CODE)
    p.get_by_role('button', name='Confirm and continue').click()
    home(p)
    p.context.close()


def test_forgotten_password(device, site, auth):
    p = device()
    p.goto(site)
    p.get_by_role('button', name='Forgot your password?').click()
    p.get_by_label('Email').fill('asha@example.com')
    p.get_by_role('button', name='Email me a code').click()
    p.get_by_text('If asha@example.com has an account, an email is on its way').wait_for()
    p.get_by_label('Code from the email').fill(CODE)
    p.get_by_label('New password', exact=True).fill('new-masala-43')
    p.get_by_label('Confirm new password').fill('new-masala-34')  # a slip of the finger
    p.get_by_role('button', name='Set new password').click()
    p.get_by_role('alert').get_by_text("The two passwords don't match. Please type them again.").wait_for()
    assert auth.users['asha@example.com']['_password'] == PASSWORD, 'nothing changed, and the code is still good'
    # The eye shows what was typed, to spot the slip.
    eye = p.get_by_role('button', name='Show password').last
    expect(p.get_by_label('Confirm new password')).to_have_attribute('type', 'password')
    eye.click()
    expect(eye).to_have_attribute('aria-pressed', 'true')
    expect(p.get_by_label('Confirm new password')).to_have_attribute('type', 'text')
    snap(p, '20-login-new-password')
    p.get_by_label('Confirm new password').fill('new-masala-43')
    p.get_by_role('button', name='Set new password').click()
    home(p)
    p.context.close()
    p = device()
    sign_in(p, site, 'asha@example.com', 'new-masala-43')
    home(p)
    p.context.close()


def test_continue_with_google(device, site, auth):
    p = device()
    p.goto(site)
    p.get_by_role('button', name='Continue with Google').click()
    # Back from Google for the first time: agree, and you're in.
    p.get_by_role('heading', name='Welcome to Ballava!').wait_for()
    assert 'code=' not in p.url, 'the one-time code is taken out of the address bar'
    assert p.get_by_label('Your name').input_value() == 'Asha Google'
    expect(p.get_by_role('button', name='Agree and continue')).to_be_disabled()
    snap(p, '20-login-consent')
    p.get_by_role('checkbox').check()
    p.get_by_role('button', name='Agree and continue').click()
    home(p)
    p.context.close()
    # Next time there is nothing to fill in.
    p = device()
    p.goto(site)
    p.get_by_role('button', name='Continue with Google').click()
    home(p)
    p.context.close()


def test_continue_with_google_comes_straight_back_here(device, site, auth):
    """With GOOGLE_CLIENT_ID the browser goes to Google itself, and Google sends it straight back here: Google's account chooser
    names this site, not the Supabase project. Supabase then checks Google's ID token against the nonce this browser holds."""
    from django.conf import settings
    asked = []

    def google(route):  # the person picks their Google account, and Google sends the browser back with an ID token
        q = {k: v[0] for k, v in parse_qs(urlsplit(route.request.url).query).items()}
        asked.append(q)
        token = auth.google_id_token(q['client_id'], q['nonce'], 'kiran.google@example.com', name='Kiran Google')
        route.fulfill(status=302, headers={'Location': f"{q['redirect_uri']}#id_token={token}&authuser=0&prompt=consent"})

    settings.GOOGLE_CLIENT_ID = GOOGLE_CLIENT
    through_supabase = auth.calls.count(('GET', '/authorize'))
    try:
        p = device()
        p.route('https://accounts.google.com/**', google)
        p.goto(site)
        p.get_by_role('button', name='Continue with Google').click()
        p.get_by_role('heading', name='Welcome to Ballava!').wait_for()
        assert (asked[0]['redirect_uri'], asked[0]['client_id'], asked[0]['response_type']) == (site, GOOGLE_CLIENT, 'id_token')
        assert re.fullmatch('[0-9a-f]{64}', asked[0]['nonce']), 'only the hash of the nonce goes to Google'
        assert auth.calls.count(('GET', '/authorize')) == through_supabase, 'Supabase is not on the way to Google'
        assert 'id_token' not in p.url, 'the token is taken out of the address bar'
        assert p.get_by_label('Your name').input_value() == 'Kiran Google'
        p.get_by_role('checkbox').check()
        p.get_by_role('button', name='Agree and continue').click()
        home(p)
        p.context.close()
        # Google's token is no use in a browser that didn't ask for it (someone sent you their link).
        stolen = auth.google_id_token(GOOGLE_CLIENT, 'a' * 64, 'kiran.google@example.com')
        tries = auth.calls.count(('POST', '/token'))
        p = device()
        p.goto(f'{site}#id_token={stolen}')
        p.get_by_role('alert').get_by_text('Please sign in again from this browser.').wait_for()
        assert 'id_token' not in p.url and auth.calls.count(('POST', '/token')) == tries, 'not even tried at Supabase'
        p.context.close()
    finally:
        settings.GOOGLE_CLIENT_ID = ''


def test_links_from_emails_and_stolen_codes(device, site, auth):
    # The link in a reset email brings a token in the address.
    p = device()
    p.goto(f"{site}#access_token={auth.token(auth.users['asha@example.com'])}&type=recovery&expires_in=3600")
    p.get_by_role('heading', name='Choose a new password').wait_for()
    assert 'access_token' not in p.url
    p.get_by_label('New password', exact=True).fill('newer-masala-44')
    p.get_by_label('Confirm new password').fill('newer-masala-44')
    p.get_by_role('button', name='Set new password').click()
    home(p)
    p.context.close()
    # A code that this browser didn't ask for is useless (someone sent you their link).
    auth.pkce['stolen'] = ('asha@example.com', 'challenge-of-another-browser')
    p = device()
    p.goto(site + '?code=stolen')
    p.get_by_role('alert').get_by_text('Please sign in again from this browser.').wait_for()
    p.goto(site + '?error=access_denied&error_code=otp_expired&error_description=Email+link+is+invalid')
    p.get_by_role('alert').get_by_text(re.compile('expired or was already used')).wait_for()
    p.context.close()


def test_the_link_in_a_standard_sign_up_email(device, site, auth):
    new = auth.add('link@example.com', name='Link')
    p = device()
    p.goto(f"{site}#access_token={auth.token(new)}&type=signup&expires_in=3600")
    p.get_by_role('heading', name='Welcome to Ballava!').wait_for()
    assert 'access_token' not in p.url
    p.get_by_role('checkbox').check()
    p.get_by_role('button', name='Agree and continue').click()
    p.get_by_role('navigation', name='Main').wait_for()
    p.context.close()


def test_an_email_that_cannot_be_sent_says_so(device, site, auth, errors):
    """Supabase can't hand the email to its sender (a wrong SMTP password, say): a clear message, not "Error sending..."."""
    auth.mail_down = True
    try:
        p = device()
        p.goto(site)
        p.get_by_role('button', name='Create one here').click()
        p.get_by_label('Your name').fill('Ravi')
        p.get_by_label('Email').fill('ravi@example.com')
        p.get_by_label('Password', exact=True).fill(PASSWORD)
        p.get_by_role('checkbox').check()
        p.get_by_role('button', name='Create account').last.click()
        p.get_by_role('alert').get_by_text(re.compile("We couldn't send the email just now")).wait_for()
        assert 'ravi@example.com' not in auth.users, 'nothing saved, so trying again later works'
        auth.mail_down = False
        p.get_by_role('button', name='Create account').last.click()
        p.get_by_text('We sent an email to ravi@example.com').wait_for()
        p.context.close()
    finally:
        auth.mail_down = False
        errors[:] = [e for e in errors if 'status of 500' not in e]  # the browser notes the failed answer; that's the point here


def test_sign_in_with_a_code_by_email_or_on_whatsapp(device, site, auth):
    from django.conf import settings
    settings.OTP_DEV_MODE = True  # codes by WhatsApp and SMS are on, shown on screen
    try:
        auth.add('meena@example.com', name='Meena')
        p = device()
        sign_in(p, site, 'meena@example.com')  # her first time in Ballava: she agrees, then may add her number
        p.get_by_role('checkbox').check()
        p.get_by_role('button', name='Agree and continue').click()
        p.get_by_role('heading', name='Add your mobile number?').wait_for()
        p.get_by_label('Mobile number').fill('9848011111')
        p.get_by_role('button', name='Send code').click()
        p.get_by_label('6-digit code').fill(p.locator('.note.info b').inner_text().strip())
        p.get_by_role('button', name='Save number').click()
        home(p)
        p.context.close()

        p = device()  # another day: a code by email instead of the password
        p.goto(site)
        p.get_by_role('button', name='Sign in with a code instead').click()
        p.get_by_label('Email').fill('Meena@Example.com')
        ways = p.get_by_role('group', name='Send the code by')
        expect(ways.get_by_role('button')).to_have_text(['✉️ Email', '💬 WhatsApp', '📱 SMS'])
        snap(p, '20-login-code-instead')
        p.get_by_role('button', name='Send code').click()
        p.get_by_text('We sent an email to meena@example.com').wait_for()
        assert auth.emails[-1] == 'meena@example.com'
        p.get_by_label('Code from the email').fill(CODE)
        p.get_by_role('button', name='Sign in', exact=True).click()
        home(p)
        p.context.close()

        p = device()  # or on WhatsApp, to the number on her account
        p.goto(site)
        p.get_by_role('button', name='Sign in with a code instead').click()
        p.get_by_label('Email').fill('meena@example.com')
        p.get_by_role('group', name='Send the code by').get_by_role('button', name='WhatsApp', exact=True).click()
        p.get_by_text('It goes to the mobile number saved on your account.').wait_for()
        p.get_by_role('button', name='Send code').click()
        p.get_by_text('We sent a code on WhatsApp to +91 ••••• ••111.').wait_for()
        p.get_by_label('6-digit code').fill(p.locator('.note.info b').inner_text().strip())
        p.get_by_role('button', name='Sign in', exact=True).click()
        home(p)
        more(p, 'Account')
        p.get_by_text('meena@example.com').wait_for()
        expect(p.locator('.phone-card')).to_contain_text('+919848011111')
        p.context.close()

        p = device()  # nobody by that email: said plainly
        p.goto(site)
        p.get_by_role('button', name='Sign in with a code instead').click()
        p.get_by_label('Email').fill('nobody@example.com')
        p.get_by_role('button', name='Send code').click()
        p.get_by_role('alert').get_by_text('No account uses this email yet. Create one instead.').wait_for()
        p.context.close()
    finally:
        settings.OTP_DEV_MODE = False


def test_no_javascript_errors(errors):
    assert errors == []
