"""Real-browser test of several people signed in on one browser at once (each tab its own account), with an admin
beside them, and one sign-in page for everyone.   Run: pytest -m e2e"""
import re

import pytest
from django.contrib.auth.models import User
from playwright.sync_api import expect

from kitchen.api import new_family_user
from .e2e_helpers import EXPECTED_NOISE, browser, device, errors, more, site, snap, tab  # noqa: F401

pytestmark = pytest.mark.e2e
PW = 'kadai-masala-42'
ASHA, RAVI = 'asha@ballava.test', 'ravi@ballava.test'
ADMIN = {'email': 'admin@ballava.test', 'password': 'admin-secret-pass-123'}


@pytest.fixture(scope='module')
def people(site):
    User.objects.create_superuser(ADMIN['email'], ADMIN['email'], ADMIN['password'])
    new_family_user('Asha', email=ASHA, password=PW)
    new_family_user('Ravi', email=RAVI, password=PW)


def new_tab(p, errors):
    """Another tab of the same browser: the same cookies and storage."""
    t = p.context.new_page()
    t.on('pageerror', lambda e: errors.append(str(e)))
    t.on('console', lambda m: m.type == 'error' and not EXPECTED_NOISE.search(m.text) and errors.append(m.text))
    return t


def sign_in(p, email):
    p.get_by_label('Email').fill(email)
    p.get_by_label('Password').fill(PW)
    p.get_by_role('button', name='Sign in', exact=True).last.click()
    p.get_by_role('navigation', name='Main').wait_for()


def signed_in_as(p, name):
    p.reload()
    more(p, 'Account')
    expect(p.get_by_role('heading', name=name, exact=True)).to_be_visible()


def test_two_people_and_an_admin_in_one_browser(device, site, people, errors):
    asha = device()
    asha.goto(site)
    sign_in(asha, ASHA)
    tab(asha, 'Kitchen')
    asha.get_by_label('Add ingredients').fill('paneer')
    asha.get_by_role('button', name='Add', exact=True).click()
    asha.locator('.pantry-list .p-name', has_text='Paneer').wait_for()

    # A second tab starts as whoever signed in last, and adds another account.
    ravi = new_tab(asha, errors)
    ravi.goto(site)
    signed_in_as(ravi, 'Asha')
    ravi.get_by_role('button', name='➕ Add another account').click()
    ravi.locator('.account-chooser').get_by_text('Asha', exact=True).wait_for()
    sign_in(ravi, RAVI)
    tab(ravi, 'Kitchen')
    expect(ravi.locator('.pantry-list .p-name', has_text='Paneer')).to_have_count(0)  # his own kitchen, not Asha's

    # Asha's tab is still Asha, with her kitchen. Ravi signing in didn't sign her out.
    signed_in_as(asha, 'Asha')
    asha.locator('.accounts-here').get_by_text('Ravi', exact=True).wait_for()
    tab(asha, 'Kitchen')
    asha.locator('.pantry-list .p-name', has_text='Paneer').wait_for()

    # An admin signs in, in a third tab, from the same sign-in page. Nobody is signed out.
    admin = new_tab(asha, errors)
    admin.goto(site + 'admin/')
    expect(admin.get_by_role('button', name='Admin', exact=True)).to_have_attribute('aria-pressed', 'true')
    admin.get_by_label('Admin username').fill(ADMIN['email'])
    admin.get_by_label('Admin password').fill(ADMIN['password'])
    admin.get_by_role('button', name='Sign in to admin').click()
    admin.get_by_text('Meals logged').wait_for()
    signed_in_as(asha, 'Asha')
    signed_in_as(ravi, 'Ravi')

    # Signing out of the admin portal goes to the one sign-in page (Sign in, Create account, Admin), and the family
    # accounts are still signed in there.
    admin.get_by_role('button', name='Log out').click()
    admin.wait_for_url(re.compile(r'#/login$'))
    chooser = admin.locator('.account-chooser')
    chooser.get_by_text('Asha', exact=True).wait_for()
    chooser.get_by_text('Ravi', exact=True).wait_for()
    tabs = admin.get_by_role('group', name='Who is signing in')
    for name in ('Sign in', 'Create account', 'Admin'):
        expect(tabs.get_by_role('button', name=name, exact=True)).to_be_visible()
    snap(admin, '20b-login-after-admin')
    signed_in_as(asha, 'Asha')

    # Ravi signs out: only Ravi. His tab can continue as Asha.
    signed_in_as(ravi, 'Ravi')
    ravi.get_by_role('button', name='Sign out', exact=True).click()
    ravi.wait_for_url(re.compile(r'#/login$'))
    expect(ravi.locator('.account-chooser').get_by_text('Ravi', exact=True)).to_have_count(0)
    signed_in_as(asha, 'Asha')
    ravi.locator('.account-chooser').get_by_role('button', name=re.compile('Asha')).click()
    ravi.get_by_role('navigation', name='Main').wait_for()
    tab(ravi, 'Kitchen')
    ravi.locator('.pantry-list .p-name', has_text='Paneer').wait_for()
    assert not errors, errors
    asha.context.close()
