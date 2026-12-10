"""Real-browser test: a family types something Ballava doesn't know, the AI adds it to the ingredient list, and dishes made
with what they added are offered; one tap turns a dish idea into a full recipe. The AI is a stand-in.   Run: pytest -m e2e"""
import re

import pytest
from playwright.sync_api import expect

from kitchen import ai
from kitchen.models import Ingredient
from .e2e_helpers import browser, device, errors, site, snap, tab  # noqa: F401
from .test_learn import KOHLRABI

pytestmark = pytest.mark.e2e
SABZI = {'name': 'Kohlrabi Sabzi', 'time': 25, 'spice': 2, 'ingredients': [{'name': 'kohlrabi', 'quantity': '2'}, {'name': 'onion', 'quantity': '1'}],
         'steps': [{'text': 'Peel and dice the kohlrabi', 'minutes': 5}, {'text': 'Cook with onion and masala until soft', 'minutes': 15}],
         'why': 'Kohlrabi cooks like a sweet, tender turnip'}


@pytest.fixture(scope='module')
def page(device, site):
    p = device()
    p.goto(site)
    p.get_by_role('button', name='Continue without an account').click()
    p.get_by_role('button', name='Try with a sample kitchen').click()
    return p


def test_the_ai_adds_a_new_item_and_offers_dishes_with_it(page, monkeypatch, errors):
    monkeypatch.setattr(ai, 'ai_key', lambda: 'test-key')
    monkeypatch.setattr(ai, 'describe_ingredients', lambda names: [KOHLRABI if n == 'Kohlrabi' else None for n in names])
    asked = []

    def invent(**kw):
        asked.append(kw['wish'])
        return SABZI
    monkeypatch.setattr(ai, 'invent_recipe', invent)
    page.reload()  # so the app sees the AI is on
    tab(page, 'Kitchen')
    page.get_by_label('Add ingredients').fill('kohlrabi, paneer')
    page.get_by_role('button', name='Add', exact=True).click()
    page.get_by_text(re.compile('Kohlrabi is new to Ballava, so we added it to the ingredient list')).wait_for()
    item = page.locator('.pantry-list li', has=page.locator('.p-name', has_text='Kohlrabi'))
    expect(item.locator('.p-kcal')).to_contain_text('27 kcal')  # a real ingredient, with its calories
    expect(item.locator('.pill.own')).to_have_count(0)
    assert Ingredient.objects.get().added_by_ai

    card = page.locator('.scan-result', has=page.locator('.cook-with'))
    expect(card.get_by_role('heading', name='🍳 Cook with it')).to_be_visible()
    expect(card.locator('.dish-chip', has_text='Paneer').first).to_be_visible()  # recipe-book dishes with the paneer
    snap(page, '54-new-item-added-by-ai')
    card.get_by_role('button', name='✨ Kohlrabi Sabzi').click()
    expect(page.locator('.recipe-title')).to_contain_text('Kohlrabi Sabzi')
    assert asked == ['Kohlrabi Sabzi']
    assert not errors, errors
