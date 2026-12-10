"""Real-browser test: the family ate out (a party), so they add what they had in the calorie dashboard's "Ate out?" box. The
calories count, the meal shows as eaten out, and today's menu stops suggesting the planned dinner. The AI is a stand-in.
Run: pytest -m e2e"""
import re

import pytest
from playwright.sync_api import expect

from kitchen import ai
from .e2e_helpers import browser, device, errors, site, snap  # noqa: F401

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

    box = page.locator('form.ate-out')
    expect(box.get_by_role('heading', name='🍽 Ate out?')).to_be_visible()
    box.get_by_role('group', name='Meal').get_by_role('button', name='Dinner').click()
    box.get_by_label('Dishes you ate out').fill('Chicken biryani, gulab jamun')
    snap(page, '55-ate-out-box')
    box.get_by_role('button', name='Add', exact=True).click()
    page.get_by_text(re.compile(r'Added to Dinner: Chicken biryani \(≈ 720 kcal\), gulab jamun \(≈ 300 kcal\)')).wait_for()

    expect(menu).to_contain_text('Ate out: Chicken biryani, gulab jamun')  # not "cook dal tonight" any more
    expect(menu.get_by_role('button', name=re.compile('Dal Tadka'))).to_have_count(0)
    row = page.locator('.meal-table tr', has_text='Chicken biryani')
    expect(row.locator('.ate-out-mark')).to_have_count(1)
    expect(row).to_contain_text('720')
    expect(page.locator('.goal-ring')).to_contain_text('1,020')
    expect(page.locator('.today-kcal')).not_to_contain_text('Planned today')  # the dal isn't cooked now
    snap(page, '56-ate-out-counted')
    assert not errors, errors
