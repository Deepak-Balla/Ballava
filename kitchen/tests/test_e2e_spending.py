"""Real-browser test: grocery spending. A bill is scanned from the Kitchen (the AI is a stand-in): the family unticks one
item, and the rest goes into the kitchen and the total into this month's spending. Then a budget, an amount typed by hand,
and what was paid when ticking off the shopping list, all on the Grocery spending screen. Run: pytest -m e2e"""
import re

import pytest
from playwright.sync_api import expect

from kitchen import ai
from .e2e_helpers import PHOTO, browser, device, errors, more, no_sideways_scroll, site, snap, tab  # noqa: F401

pytestmark = pytest.mark.e2e

BILL = {'shop': 'Corner Kirana', 'date': None, 'total': 1234.5, 'items': [
    {'name': 'Paneer', 'qty': '200 g', 'grams': 200, 'price': 90},
    {'name': 'Spinach', 'qty': '2 bunches', 'grams': None, 'price': 40}]}
LAST_MONTH = """() => {
  const d = new Date(); d.setDate(1); d.setMonth(d.getMonth() - 1);
  const day = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-05`;
  localStorage.setItem('ballava.spending', JSON.stringify([{ id: 'old', at: d.getTime(), date: day, amount: 1000, kind: 'groceries', from: 'typed', what: 'Last month' }]));
  return d.toLocaleString('en-IN', { month: 'long' });
}"""


@pytest.fixture(scope='module')
def page(device, site):
    p = device()
    p.goto(site)
    p.get_by_role('button', name='Continue without an account').click()
    p.get_by_role('button', name='Try with a sample kitchen').click()
    return p


def pantry(page):
    return {i['id']: i for i in page.evaluate("() => JSON.parse(localStorage.getItem('ballava.pantry') || '[]')")}


def test_a_scanned_bill_fills_the_kitchen_and_the_months_spending(page, monkeypatch, errors):
    monkeypatch.setattr(ai, 'read_bill', lambda image, media_type: BILL)
    last_month = page.evaluate(LAST_MONTH)
    page.reload()
    tab(page, 'Kitchen')
    assert 'paneer' not in pantry(page) and 'spinach' not in pantry(page)

    page.get_by_role('button', name='🧾 Scan a bill').click()
    with page.expect_file_chooser() as chooser:
        page.get_by_role('menuitem', name='🖼️ Order screenshot or saved photo').click()
    chooser.value.set_files(PHOTO)
    review = page.get_by_role('region', name='From your bill')
    expect(review).to_contain_text('Corner Kirana')
    expect(review.get_by_role('checkbox')).to_have_count(2)
    expect(review.get_by_label('Total paid (₹)')).to_have_value('1234.5')
    review.get_by_role('checkbox', name=re.compile('Spinach')).uncheck()  # not for the kitchen
    snap(page, '57-bill-review')
    review.get_by_role('button', name='Add to kitchen and spending').click()
    page.get_by_text(re.compile(r"1 item\(s\) in your kitchen · ₹1,234\.50 added to this month's spending")).wait_for()
    expect(review).to_have_count(0)
    items = pantry(page)
    assert 'paneer' in items and 'spinach' not in items
    assert items['paneer'].get('amount') == 200, items['paneer']  # how much was bought, for "running low"

    more(page, 'Grocery spending')
    page.get_by_role('heading', name='Grocery spending').wait_for()
    summary = page.get_by_role('region', name='This month')
    expect(summary).to_contain_text('₹1,234.50')
    expect(summary).to_contain_text(f'₹234.50 more than {last_month}')
    expect(page.locator('.spend-list li', has_text='Corner Kirana')).to_contain_text('2 items')

    summary.get_by_role('button', name='Set a budget').click()
    summary.get_by_label('Monthly grocery budget (₹)').fill('1300')
    summary.get_by_role('button', name='Save').click()
    page.get_by_text('Monthly budget set to ₹1,300').wait_for()
    expect(summary.get_by_role('progressbar', name='Budget used')).to_have_attribute('aria-valuenow', '95')
    expect(summary.locator('.progress.near')).to_have_count(1)
    expect(summary).to_contain_text('₹65.50 left of ₹1,300')

    form = page.locator('form', has=page.get_by_role('heading', name='✍️ Add what you spent'))
    form.get_by_role('button', name='Add', exact=True).click()
    page.get_by_text('Please enter how much was spent.').wait_for()
    form.get_by_label('Amount (₹)').fill('100')
    form.get_by_label('What for (optional)').fill('Milk for the week')
    form.get_by_role('group', name='Kind of spending').get_by_role('button', name='Milk & dairy').click()
    form.get_by_role('button', name='Add', exact=True).click()
    expect(summary).to_contain_text('₹1,334.50')
    expect(summary.locator('.progress.over')).to_have_count(1)
    expect(summary).to_contain_text("₹34.50 over this month's budget")
    where = page.get_by_role('region', name='Where it went')
    expect(where).to_contain_text('Groceries')
    expect(where).to_contain_text('Milk & dairy')
    expect(page.get_by_text('Kept on this phone. Sign in to share it with your family.')).to_be_visible()
    no_sideways_scroll(page, 'spending')
    snap(page, '58-spending')

    page.get_by_role('button', name='Previous month').click()
    expect(page.locator('.spend-list li')).to_have_count(1)
    expect(page.locator('.spend-list')).to_contain_text('Last month')
    expect(page.get_by_role('heading', name='✍️ Add what you spent')).to_have_count(0)  # only this month takes new amounts
    page.get_by_role('button', name='Next month').click()
    page.get_by_role('button', name=re.compile('Remove Milk for the week')).click()
    expect(summary).to_contain_text('₹1,234.50')
    assert not errors, errors


def test_what_was_paid_for_the_shopping_list_counts_too(page, errors):
    tab(page, 'List')
    page.get_by_role('heading', name='Shopping list').wait_for()
    page.get_by_label('Add to shopping list').fill('spinach')
    page.get_by_label('Add to shopping list').press('Enter')
    row = page.locator('.shop-list li', has_text='Spinach')
    expect(page.get_by_label('Spent on these (₹, optional)')).to_have_count(0)  # only once something is ticked
    row.get_by_role('checkbox').check()
    page.get_by_label('Spent on these (₹, optional)').fill('40')
    page.get_by_role('button', name=re.compile('I bought the ticked items')).click()
    page.get_by_text(re.compile(r"Moved 1 item\(s\) into your kitchen · ₹40 added to this month's spending")).wait_for()
    assert 'spinach' in pantry(page)

    tab(page, 'More')
    expect(page.get_by_role('button', name='Grocery spending')).to_contain_text('₹1,274.50 this month')
    page.get_by_role('button', name='Grocery spending').click()
    expect(page.locator('.spend-list li', has_text='From the shopping list')).to_contain_text('₹40')
    assert not errors, errors
