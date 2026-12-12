"""Real-browser test of new kitchen items: a family adds something Ballava doesn't know, the admins are told in the
admin portal and add it, and the family's item becomes a Ballava ingredient.   Run: pytest -m e2e"""
import re
import time

import pytest
from django.contrib.auth.models import User
from playwright.sync_api import expect

from kitchen.api import new_family_user
from kitchen.models import MissingIngredient
from .e2e_helpers import DESKTOP, browser, device, errors, site, snap, tab  # noqa: F401

pytestmark = pytest.mark.e2e
ADMIN = {'email': 'admin@ballava.test', 'password': 'admin-secret-pass-123'}
LATA = {'name': 'Lata', 'email': 'lata@ballava.test', 'password': 'kadai-masala-42'}


@pytest.fixture(scope='module')
def people(site):
    User.objects.create_superuser(ADMIN['email'], ADMIN['email'], ADMIN['password'])
    new_family_user(LATA['name'], email=LATA['email'], password=LATA['password'])


@pytest.fixture(scope='module')
def phone(device, site, people):
    p = device()
    p.goto(site)
    p.get_by_label('Email').fill(LATA['email'])
    p.get_by_label('Password', exact=True).fill(LATA['password'])
    p.get_by_role('button', name='Sign in', exact=True).last.click()
    p.get_by_role('navigation', name='Main').wait_for()
    return p


def test_a_family_adds_something_new(phone):
    tab(phone, 'Kitchen')
    phone.get_by_label('Add ingredients').fill('kohlrabi, tamatar')
    phone.get_by_role('button', name='Add', exact=True).click()
    phone.get_by_text(re.compile("Kohlrabi is new to Ballava, so recipes don't count it yet. We'll ask the Ballava team to add it")).wait_for()
    item = phone.locator('.pantry-list li', has=phone.locator('.p-name', has_text='Kohlrabi'))
    expect(item.locator('.pill.own')).to_have_text('your own')
    for _ in range(60):  # the kitchen is saved to the account in the background
        if MissingIngredient.objects.filter(item_id='kohlrabi').exists():
            break
        time.sleep(0.25)
    assert [m.item_id for m in MissingIngredient.objects.all()] == ['kohlrabi'], 'tomato is a Ballava ingredient already'


def test_the_admin_is_told_and_adds_it(device, site):
    admin = device(DESKTOP)
    admin.goto(site + 'admin/')
    admin.get_by_label('Admin username').fill(ADMIN['email'])
    admin.get_by_label('Admin password').fill(ADMIN['password'])
    admin.get_by_role('button', name='Sign in to admin').click()
    nav = admin.get_by_role('navigation', name='Ballava sections')
    expect(nav.get_by_role('link', name=re.compile('Ingredients')).locator('.b-count')).to_have_text('1')
    expect(admin.locator('.b-missing')).to_contain_text("Kohlrabi isn't in Ballava yet")
    expect(admin.locator('.b-missing')).to_contain_text("In 1 family's kitchen")
    snap(admin, '43-new-item-dashboard')

    nav.get_by_role('link', name=re.compile('Ingredients')).click()  # where the red count leads
    card = admin.locator('.b-missing-card')
    expect(card).to_contain_text("Ballava doesn't know these yet")
    snap(admin, '43b-new-item-ingredients')
    card.get_by_role('link', name='➕ Add to Ballava').click()
    expect(admin.locator('#id_ingredient_id')).to_have_value('kohlrabi')
    expect(admin.locator('#id_name')).to_have_value('Kohlrabi')
    expect(admin.locator('#id_category')).to_have_value('Vegetables')
    admin.locator('#id_kcal').fill('27')
    admin.locator('#id_protein').fill('1.7')
    admin.get_by_role('button', name='Save', exact=True).click()
    admin.get_by_text(re.compile("Kohlrabi was in 1 family's kitchen, and is off the list of new items to add")).wait_for()
    expect(nav.locator('.b-count')).to_have_count(0)
    assert MissingIngredient.objects.get().status == 'added'


def test_the_family_item_is_a_ballava_ingredient_now(phone, errors):
    phone.reload()
    tab(phone, 'Kitchen')
    item = phone.locator('.pantry-list li', has=phone.locator('.p-name', has_text='Kohlrabi'))
    expect(item.locator('.p-kcal')).to_contain_text('27 kcal')
    expect(item.locator('.pill.own')).to_have_count(0)
    snap(phone, '44-new-item-linked')
    assert not errors, errors
