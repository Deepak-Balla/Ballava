"""Real-browser test of how the app moves (src/motion.js): pages that slide and remember where you were, the tab highlight,
panels that close with Esc or a pull, the keyboard on a computer, and "Less movement" turning it all off."""
import re

import pytest
from playwright.sync_api import expect

from .e2e_helpers import WIDE, browser, device, errors, more, site, snap, tab  # noqa: F401

pytestmark = pytest.mark.e2e

GLIDER = """(() => { const g = document.querySelector('.tab-glider').getBoundingClientRect();
  const a = document.querySelector('.tabbar button.active').getBoundingClientRect();
  return { left: Math.round(g.left - a.left), width: Math.round(a.width - g.width), top: Math.round(g.top - a.top), shown: getComputedStyle(document.querySelector('.tab-glider')).opacity }; })()"""


def start(page, site):
    page.goto(site)
    page.get_by_role('button', name='Continue without an account').click()
    page.get_by_role('button', name='Try with a sample kitchen').first.click()
    page.locator('.dish-card').nth(4).wait_for()


@pytest.fixture(scope='module')
def page(device, site):
    p = device()
    start(p, site)
    return p


def test_filter_chips_keep_their_whole_names(page):
    sizes = page.evaluate("[...document.querySelectorAll('.chips.scroll .chip')].map(c => c.scrollWidth - c.clientWidth)")
    assert sizes and max(sizes) <= 0, f'a chip is squeezed narrower than its name: {sizes}'


def test_a_tap_ripples(page):
    page.evaluate("""(() => { const c = document.querySelector('.chips.scroll .chip'), r = c.getBoundingClientRect();
      c.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0, clientX: r.x + 8, clientY: r.y + 8 })); })()""")
    assert page.evaluate("!!document.querySelector('.chips.scroll .chip .ripple')")
    page.locator('.ripple').wait_for(state='detached')  # and it goes away by itself


def test_going_back_returns_to_the_same_place_on_the_page(page):
    page.evaluate('window.scrollTo(0, 700)')
    page.wait_for_timeout(100)
    page.locator('.dish-card').nth(3).click()
    page.locator('.recipe-title').wait_for()
    page.wait_for_timeout(500)
    assert page.evaluate('window.scrollY') == 0, 'a new page starts at the top'
    page.evaluate('window.scrollTo(0, 500)')
    expect(page.locator('html')).to_have_attribute('data-scrolled', '')  # the top bar with ‹ Back turns to glass
    assert page.evaluate("Math.round(document.querySelector('.topbar').getBoundingClientRect().top)") == 0, 'and stays at the top'
    page.get_by_role('button', name='Back').click()
    page.locator('.dish-card').first.wait_for()
    page.wait_for_function('() => Math.abs(window.scrollY - 700) < 3')


def test_the_tab_highlight_follows_the_tab(page):
    for name in ['Plan', 'List', 'Dashboard']:
        tab(page, name)
        page.wait_for_timeout(700)
        where = page.evaluate(GLIDER)
        assert where == {'left': 3, 'width': 6, 'top': 0, 'shown': '1'}, (name, where)


def test_tapping_the_open_tab_goes_back_to_its_top(page):
    page.evaluate('window.scrollTo(0, 600)')
    tab(page, 'Dashboard')
    page.wait_for_function('() => window.scrollY === 0')


def test_chef_closes_with_esc_and_slides_away(page):
    tab(page, 'Ballava Chef')
    chef = page.get_by_role('dialog', name='Ballava Chef')
    chef.wait_for()
    page.keyboard.press('Escape')
    expect(page.locator('.sheet.closing')).to_have_count(1)
    chef.wait_for(state='detached')


def test_pulling_chef_down_closes_it(page):
    tab(page, 'Ballava Chef')
    chef = page.get_by_role('dialog', name='Ballava Chef')
    chef.wait_for()
    page.wait_for_timeout(500)
    head = page.locator('.assistant-head').bounding_box()
    x, y = head['x'] + 40, head['y'] + 10
    touch = page.context.new_cdp_session(page)
    touch.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': x, 'y': y}]})
    for step in range(1, 9):
        touch.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': [{'x': x, 'y': y + step * 25}]})
    touch.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
    chef.wait_for(state='detached')


def test_a_short_pull_springs_back(page):
    tab(page, 'Ballava Chef')
    chef = page.get_by_role('dialog', name='Ballava Chef')
    chef.wait_for()
    page.wait_for_timeout(500)
    head = page.locator('.assistant-head').bounding_box()
    x, y = head['x'] + 40, head['y'] + 10
    touch = page.context.new_cdp_session(page)
    touch.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': x, 'y': y}]})
    for step in range(1, 4):
        touch.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': [{'x': x, 'y': y + step * 10}]})
    page.wait_for_timeout(300)
    touch.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
    page.wait_for_timeout(600)
    expect(chef).to_be_visible()
    assert page.evaluate("document.querySelector('.sheet-inner.assistant').style.transform") == ''
    page.keyboard.press('Escape')
    chef.wait_for(state='detached')


def test_less_movement_turns_the_slides_off(page):
    more(page, 'Settings')
    page.get_by_label('Less movement').check()
    page.wait_for_timeout(600)  # the slide into Settings is over
    page.evaluate("""window.__nav = []; new MutationObserver(() => { const way = document.documentElement.dataset.nav; if (way) window.__nav.push(way); })
      .observe(document.documentElement, { attributes: true, attributeFilter: ['data-nav'] });""")
    tab(page, 'Plan')
    page.get_by_role('heading', name='Weekly plan').wait_for()
    tab(page, 'Ballava Chef')
    page.get_by_role('dialog', name='Ballava Chef').wait_for()
    page.keyboard.press('Escape')
    expect(page.get_by_role('dialog', name='Ballava Chef')).to_have_count(0)  # straight away, no slide
    assert page.evaluate('window.__nav') == [], 'no page slid'
    more(page, 'Settings')
    page.get_by_label('Less movement').uncheck()


def swipe(page, selector, dx):
    box = page.locator(selector).bounding_box()
    x, y = box['x'] + box['width'] / 2, box['y'] + box['height'] / 2
    touch = page.context.new_cdp_session(page)
    touch.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': [{'x': x, 'y': y}]})
    for step in range(1, 6):
        touch.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': [{'x': x + dx * step / 5, 'y': y}]})
    touch.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})


def test_a_swipe_moves_through_the_steps_in_cook_mode(page, site):
    page.goto(f'{site}#/cook/curd_rice')
    step = page.locator('.step-num')
    expect(step).to_have_text(re.compile(r'^Step 1 of \d+$'))
    swipe(page, '.step-text', -160)  # to the left: the next step
    expect(step).to_have_text(re.compile(r'^Step 2 of \d+$'))
    expect(page.locator('.step-text .step-in.next')).to_have_count(1)
    swipe(page, '.step-text', 160)  # to the right: back
    expect(step).to_have_text(re.compile(r'^Step 1 of \d+$'))
    expect(page.locator('.step-text .step-in.back')).to_have_count(1)
    swipe(page, '.step-text', 160)  # nothing before the first step
    expect(step).to_have_text(re.compile(r'^Step 1 of \d+$'))


def test_on_a_computer_the_keyboard_opens_chef_and_the_search_box(device, site, errors):
    page = device(WIDE)
    start(page, site)
    tab(page, 'Kitchen')
    page.get_by_label('Add ingredients').wait_for()
    page.locator('body').click(position={'x': 600, 'y': 5})
    page.keyboard.press('/')
    expect(page.get_by_label('Add ingredients')).to_be_focused()
    page.keyboard.press('Escape')
    page.locator('body').click(position={'x': 600, 'y': 5})
    page.keyboard.press('Control+k')
    page.get_by_role('dialog', name='Ballava Chef').wait_for()
    page.keyboard.press('Control+k')
    page.get_by_role('dialog', name='Ballava Chef').wait_for(state='detached')
    tab(page, 'Cook')
    page.locator('.dish-card').nth(1).hover()
    page.wait_for_timeout(500)
    assert page.evaluate("getComputedStyle(document.querySelectorAll('.dish-card')[1]).transform") != 'none', 'a dish lifts under the mouse'
    snap(page, '53-desktop-hover')
    assert errors == []
