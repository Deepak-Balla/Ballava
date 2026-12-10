"""Real-browser test: the family ate out (a party), so they open "Ate out?" in the calorie meter and add what they had in
its small window. The calories count, the meal shows as eaten out, and today's menu stops suggesting the planned dinner.
Also the shorter dashboard: one breakdown card with tabs, and the meals table showing the latest few until asked for all.
The AI is a stand-in. Run: pytest -m e2e"""
import re
from datetime import timedelta

import pytest
from django.utils import timezone
from playwright.sync_api import expect

from kitchen import ai
from .e2e_helpers import WIDE, browser, device, errors, site, snap  # noqa: F401

pytestmark = pytest.mark.e2e
TODAYS_DINNER = """() => {
  const d = new Date();
  const today = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  localStorage.setItem('ballava.plan', JSON.stringify({ [today]: { dinner: 'dal_tadka' } }));
}"""


@pytest.fixture(scope='module')
def page(device, site):
    p = device()
    p.goto(site)
    p.get_by_role('button', name='Continue without an account').click()
    p.get_by_role('button', name='Try with a sample kitchen').click()
    return p


def test_food_eaten_out_counts_and_today_menu_says_so(page, monkeypatch, errors):
    monkeypatch.setattr(ai, 'ai_key', lambda: 'test-key')
    monkeypatch.setattr(ai, 'estimate_eaten_out', lambda names: [
        {'kcal': 720, 'protein': 28, 'carbs': 82, 'fat': 30, 'source': 'ai'}, {'kcal': 300, 'protein': 4, 'carbs': 45, 'fat': 12, 'source': 'ai'}])
    page.evaluate(TODAYS_DINNER)  # Ballava planned dal for dinner
    page.goto(page.url.split('#')[0] + '#/dashboard')
    page.reload()
    menu = page.locator('.today-card')
    expect(menu).to_contain_text('Dal Tadka')

    expect(page.locator('form.ate-out')).to_have_count(0)  # a button in the calorie meter, not another card to scroll past
    page.locator('.today-kcal').get_by_role('button', name='🍽 Ate out?').click()
    box = page.get_by_role('dialog', name='🍽 Ate out?')
    expect(box.get_by_label('Dishes you ate out')).to_be_focused()
    box.get_by_role('button', name='Close').click()  # changed their mind
    expect(box).to_have_count(0)

    page.locator('.today-kcal').get_by_role('button', name='🍽 Ate out?').click()
    box.get_by_role('group', name='Meal').get_by_role('button', name='Dinner').click()
    box.get_by_label('Dishes you ate out').fill('Chicken biryani, gulab jamun')
    snap(page, '55-ate-out-box')
    box.get_by_role('button', name='Add', exact=True).click()
    page.get_by_text(re.compile(r'Added to Dinner: Chicken biryani \(≈ 720 kcal\), gulab jamun \(≈ 300 kcal\)')).wait_for()
    expect(box).to_have_count(0)  # the window closes by itself

    expect(menu).to_contain_text('Ate out: Chicken biryani, gulab jamun')  # not "cook dal tonight" any more
    expect(menu.get_by_role('button', name=re.compile('Dal Tadka'))).to_have_count(0)
    row = page.locator('.meal-table tr', has_text='Chicken biryani')
    expect(row.locator('.ate-out-mark')).to_have_count(1)
    expect(row).to_contain_text('720')
    expect(page.locator('.goal-ring')).to_contain_text('1,020')
    expect(page.locator('.today-kcal')).not_to_contain_text('Planned today')  # the dal isn't cooked now
    snap(page, '56-ate-out-counted')
    assert not errors, errors


def week_of_meals():
    now = timezone.localtime()
    meals = [(0, 'breakfast', 'aloo_paratha', 'Aloo Paratha'), (1, 'breakfast', 'aloo_paratha', 'Aloo Paratha'), (2, 'breakfast', 'kanda_poha', 'Kanda Poha'),
             (1, 'lunch', 'palak_paneer', 'Palak Paneer'), (2, 'lunch', 'dal_tadka', 'Dal Tadka'), (3, 'dinner', 'gajar_halwa', 'Gajar Halwa'),
             (0, 'lunch', 'jeera_rice', 'Jeera Rice'), (1, 'dinner', None, 'Pizza from outside'), (4, 'dinner', 'dal_tadka', 'Dal Tadka')]
    return [{'id': f'w{i}', 'recipeId': rid, 'name': name, 'date': f'{now - timedelta(days=d):%Y-%m-%d}', 'slot': slot,
             'at': int((now - timedelta(days=d)).timestamp() * 1000), 'rating': None, 'saved': []}
            for i, (d, slot, rid, name) in enumerate(meals)]


def test_breakdown_tabs_and_meals_shown_a_few_at_a_time(page, errors):
    page.evaluate("h => localStorage.setItem('ballava.history', JSON.stringify(h))", week_of_meals())
    page.reload()
    card = page.get_by_role('region', name='Calorie breakdown')
    expect(card.get_by_role('button', name='Nutrients')).to_have_attribute('aria-pressed', 'true')
    expect(card).to_contain_text('Protein')
    expect(card).to_contain_text('Lighter swap')  # the swap tip lives in the same card
    card.get_by_role('button', name='By meal').click()
    expect(card.locator('.bar-row', has_text='Breakfast')).to_have_count(1)
    card.get_by_role('button', name='Top dishes').click()
    expect(card.locator('.top-dish').first).to_contain_text('Aloo Paratha')

    table = page.locator('.meal-table tbody tr')
    expect(table).to_have_count(6)  # the latest few; the rest one tap away
    more = page.get_by_role('button', name='Show all 9 meals')
    expect(more).to_have_attribute('aria-expanded', 'false')
    more.click()
    expect(table).to_have_count(9)
    page.get_by_role('button', name='Show fewer').click()
    expect(table).to_have_count(6)
    assert not errors, errors


def test_ate_out_is_a_small_window_on_a_computer(device, site):
    p = device(WIDE)
    p.goto(site)
    p.get_by_role('button', name='Continue without an account').click()
    p.get_by_role('button', name='Try with a sample kitchen').click()
    p.goto(site + '#/dashboard')
    p.locator('.today-kcal').get_by_role('button', name='🍽 Ate out?').click()
    box = p.locator('.sheet-inner.ate-out-sheet')
    box.wait_for()
    p.wait_for_timeout(300)  # it slides in
    size = box.bounding_box()
    assert size['width'] <= 440 and 1440 * 0.25 < size['x'] + size['width'] / 2 < 1440 * 0.75, size  # small, in the middle
    snap(p, '57-ate-out-window-desktop')
    p.keyboard.press('Escape')
    expect(box).to_have_count(0)
