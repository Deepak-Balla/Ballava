"""Real-browser test of sign-in codes by WhatsApp or SMS, with Ballava's own email accounts (no Supabase). Test mode shows
each code on screen instead of sending it. Someone makes an account with their email and adds their mobile number
straight away; another day they sign in with a code on WhatsApp instead of the password; then they change and remove the
number in Account.   Run: pytest -m e2e"""
import re

import pytest
from playwright.sync_api import expect

from .e2e_helpers import browser, device, errors, more, no_sideways_scroll, site, snap  # noqa: F401

pytestmark = pytest.mark.e2e
LAKSHMI = {'name': 'Lakshmi', 'email': 'lakshmi@ballava.test', 'password': 'kadai-masala-42'}


@pytest.fixture(scope='module', autouse=True)
def codes_shown_on_screen(site):
    from django.conf import settings
    settings.OTP_DEV_MODE = True
    yield
    settings.OTP_DEV_MODE = False


def shown_code(p):
    return p.locator('.note.info b').last.inner_text().strip()


def test_a_new_email_account_adds_its_mobile_number(device, site):
    p = device()
    p.goto(site)
    p.get_by_role('button', name='Create one here').click()
    p.get_by_label('Your name').fill(LAKSHMI['name'])
    p.get_by_label('Email').fill(LAKSHMI['email'])
    p.get_by_label('Password', exact=True).fill(LAKSHMI['password'])
    p.get_by_role('checkbox').check()
    p.get_by_role('button', name='Create account').last.click()
    p.get_by_role('heading', name='Add your mobile number?').wait_for()
    p.get_by_text('Then you can also get sign-in codes by WhatsApp or SMS.').wait_for()
    expect(p.get_by_role('button', name='Continue without an account')).to_have_count(0)  # signed in already: only "skip"
    p.get_by_label('Mobile number').fill('98480 22338')
    p.get_by_role('button', name='Send code').click()
    p.get_by_text('We sent a code on WhatsApp to +91 ••••• ••338.').wait_for()
    snap(p, '58-add-mobile-after-sign-up')
    no_sideways_scroll(p, 'add mobile number')
    p.get_by_label('6-digit code').fill(shown_code(p))
    p.get_by_role('button', name='Save number').click()
    p.get_by_role('navigation', name='Main').wait_for()
    more(p, 'Account')
    expect(p.locator('.phone-card')).to_contain_text('+919848022338')
    p.context.close()


def test_signing_in_to_an_email_account_with_a_code_on_whatsapp(device, site):
    p = device()
    p.goto(site)
    p.get_by_role('button', name='Sign in with a code instead').click()
    p.get_by_role('heading', name='Sign in with a code').wait_for()
    p.get_by_label('Email').fill(LAKSHMI['email'])
    ways = p.get_by_role('group', name='Send the code by')
    expect(ways.get_by_role('button')).to_have_text(['💬 WhatsApp', '📱 SMS'])  # no email codes without Supabase
    p.get_by_text('It goes to the mobile number saved on your account.').wait_for()
    p.get_by_role('button', name='Send code').click()
    p.get_by_text('We sent a code on WhatsApp to +91 ••••• ••338.').wait_for()
    snap(p, '59-email-account-code-on-whatsapp')
    code = shown_code(p)
    p.get_by_label('6-digit code').fill(str((int(code) % 899999) + 100001))
    p.get_by_role('button', name='Sign in', exact=True).click()
    p.get_by_role('alert').get_by_text(re.compile('not right')).wait_for()
    p.get_by_label('6-digit code').fill(code)
    p.get_by_role('button', name='Sign in', exact=True).click()
    p.get_by_role('navigation', name='Main').wait_for()
    more(p, 'Account')
    p.get_by_text(LAKSHMI['email']).wait_for()
    p.context.close()


def test_an_email_without_a_number_is_told_what_to_do(device, site):
    p = device()
    p.goto(site)
    p.get_by_role('button', name='Sign in with a code instead').click()
    p.get_by_label('Email').fill('nobody@ballava.test')
    p.get_by_role('button', name='Send code').click()
    p.get_by_role('alert').get_by_text('No mobile number is saved for this email. Sign in with your password, then add your number in Account.').wait_for()
    p.get_by_role('button', name='Use my password instead').click()
    p.get_by_label('Password', exact=True).wait_for()
    p.context.close()


def test_changing_and_removing_the_number_in_account(device, site):
    p = device()
    p.goto(site)
    p.get_by_label('Email').fill(LAKSHMI['email'])
    p.get_by_label('Password', exact=True).fill(LAKSHMI['password'])
    p.get_by_role('button', name='Sign in', exact=True).last.click()
    p.get_by_role('navigation', name='Main').wait_for()
    more(p, 'Account')
    card = p.locator('.phone-card')
    card.get_by_role('button', name='Change number').click()
    card.get_by_label('Mobile number').fill('9848022339')
    card.get_by_role('group', name='Send the code by').get_by_role('button', name='SMS', exact=True).click()
    card.get_by_role('button', name='Send code').click()
    card.get_by_text('We sent a code by SMS to +91 ••••• ••339.').wait_for()
    card.get_by_label('6-digit code').fill(shown_code(p))
    card.get_by_role('button', name='Save number').click()
    p.get_by_text('Mobile number saved').wait_for()
    expect(card).to_contain_text('+919848022339')
    snap(p, '60-account-mobile-number')
    card.get_by_role('button', name='Remove').click()
    p.get_by_text('Mobile number removed').wait_for()
    expect(card).to_contain_text('No mobile number yet.')
    p.context.close()


def test_no_javascript_errors(errors):
    assert not errors, errors
