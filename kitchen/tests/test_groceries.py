"""How much to buy, what's running low, and what to cook before it goes off (kitchen/groceries.py)."""
import pytest

from kitchen import groceries
from kitchen.groceries import amounts, buy, gone_off, stock, tracked, use_up
from kitchen.planner import add_days, day_key

from .test_planner import MONDAY, NOW

DAY = 86400000
THREE = [{'name': 'Amma'}, {'name': 'Appa'}, {'name': 'Riya'}]
SIX = THREE + [{'name': 'Dadi'}, {'name': 'Dada'}, {'name': 'Kiran'}]


def test_amounts_are_worked_out_for_the_family_and_rounded_to_what_shops_sell():
    plan = {MONDAY: {'lunch': 'dal_tadka'}, add_days(MONDAY, 2): {'dinner': 'dal_tadka'}}
    # Dal Tadka serves 3 with 3/4 cup (150 g) of toor dal: twice this week for three people is 300 g, so a 500 g pack.
    three = amounts(plan, MONDAY, 7, THREE, ids=['toor_dal', 'tomato'])
    assert three['toor_dal']['need'] == 300 and three['toor_dal']['amount'] == '500 g' and three['toor_dal']['grams'] == 500
    assert three['toor_dal']['dishes'] == ['Dal Tadka']  # the same dish twice is named once
    assert set(three) == {'toor_dal', 'tomato'}  # only what's on the list
    # Twice the people, twice the dal.
    assert amounts(plan, MONDAY, 7, SIX, ids=['toor_dal'])['toor_dal']['need'] == 600
    assert amounts(plan, MONDAY, 7, SIX, ids=['toor_dal'])['toor_dal']['amount'] == '1 kg'
    # Days outside the week don't count.
    assert amounts({add_days(MONDAY, 9): {'lunch': 'dal_tadka'}}, MONDAY, 7, THREE, ids=['toor_dal']) == {}


def test_the_dal_on_the_list_is_the_one_counted():
    plan = {MONDAY: {'lunch': 'dal_tadka'}}  # toor, moong or masoor dal
    assert set(amounts(plan, MONDAY, 7, THREE, ids=['moong_dal'])) == {'moong_dal'}
    assert set(amounts(plan, MONDAY, 7, THREE, ids=['toor_dal'])) == {'toor_dal'}


def test_a_lunchbox_is_for_one_and_a_fasting_meal_for_those_fasting():
    one = amounts({MONDAY: {'tiffins': {'Riya': 'dal_tadka'}}}, MONDAY, 7, SIX, ids=['toor_dal'])['toor_dal']['need']
    assert one == 50  # a third of a dish that serves 3
    some = {MONDAY: {'lunch': 'dal_tadka', 'fastFor': 'Amma, Appa', 'vrat': {'lunch': 'sabudana_khichdi'}}}
    assert amounts(some, MONDAY, 7, SIX, ids=['toor_dal'])['toor_dal']['need'] == 200  # four of the six eat the dal


def test_what_to_buy_comes_in_sizes_shops_sell():
    assert buy('egg', 125) == ('6 pcs', 300)  # by the half dozen
    assert buy('egg', 400)[0] == '12 pcs'
    assert buy('lemon', 30)[0] == '1 pc'
    assert buy('spinach', 300)[0] == '2 bunches'
    assert buy('milk', 700) == ('1 L', 1000)
    assert buy('paneer', 300) == ('400 g', 400)
    assert buy('potato', 1350) == ('1.5 kg', 1500)
    assert buy('ginger', 12) == ('50 g', 50)
    assert buy('turmeric', 9)[0] == '1 small pack'
    assert buy('rice', 600) == ('1 kg', 1000)
    assert buy('leftover_rice', 400) == (None, 0)  # from the day before, not the shop
    assert buy('rice', 0) == (None, 0)


def test_only_staples_that_keep_are_followed():
    assert all(tracked(i) for i in ('atta', 'rice', 'toor_dal', 'ghee', 'turmeric', 'sugar'))
    assert not any(tracked(i) for i in ('paneer', 'milk', 'tomato', 'salt', 'oil', 'soy_sauce', 'nonsense'))


def dal_every_day(start, days):
    return {add_days(start, i): {'lunch': 'dal_tadka'} for i in range(days)}


def test_a_staple_that_wont_last_the_week_is_running_low():
    plan = {**dal_every_day(add_days(MONDAY, -4), 4), **dal_every_day(MONDAY, 7)}
    pantry = [{'id': 'toor_dal', 'addedAt': NOW - 4 * DAY, 'amount': 1000}, {'id': 'rice', 'addedAt': NOW - 4 * DAY}]
    out = stock(pantry, [], plan, THREE, now=NOW)
    dal = out['items']['toor_dal']
    # Four days of dal for three (150 g a day) since it was bought: about 400 g of the kilo left, and the week needs 1050 g.
    assert dal['left'] == 400 and dal['bought'] == 1000 and dal['low']
    assert dal['leftText'] == 'about 400 g left' and dal['note'] == "Not enough for this week's plan"
    assert [r['id'] for r in out['low']] == ['toor_dal']
    assert out['low'][0]['buy'] and out['low'][0]['buyGrams'] >= 1000
    # Rice isn't in any meal: a usual pack, untouched, and not running low.
    assert out['items']['rice']['left'] == 5000 and not out['items']['rice']['low'] and out['items']['rice']['daysLeft'] is None
    # Already on the shopping list: not said again.
    assert stock(pantry, [], plan, THREE, now=NOW, shopping=[{'id': 'toor_dal'}])['low'] == []


def test_the_food_diary_counts_and_restocking_starts_afresh():
    pantry = [{'id': 'toor_dal', 'addedAt': NOW - 3 * DAY, 'amount': 500}]
    diary = [{'recipeId': 'dal_tadka', 'name': 'Dal Tadka', 'date': add_days(MONDAY, -d), 'slot': 'dinner'} for d in (1, 2, 3)]
    out = stock(pantry, diary, {}, THREE, now=NOW)['items']['toor_dal']
    assert out['left'] == 50 and out['low']  # three dals logged, no plan needed
    # A planned meal that was logged isn't counted twice.
    planned = {add_days(MONDAY, -d): {'dinner': 'dal_tadka'} for d in (1, 2, 3)}
    assert stock(pantry, diary, planned, THREE, now=NOW)['items']['toor_dal']['left'] == 50
    # Bought again today ("I bought the ticked items", or "Still have enough"): counted from today.
    again = [{'id': 'toor_dal', 'addedAt': NOW - 3 * DAY, 'stockFrom': NOW, 'amount': 1000}]
    row = stock(again, diary, {}, THREE, now=NOW)['items']['toor_dal']
    assert row['left'] == 1000 and not row['low']


def test_nothing_is_running_low_without_meals_to_go_by():
    pantry = [{'id': i, 'addedAt': NOW - 30 * DAY} for i in ('atta', 'rice', 'toor_dal', 'ghee')]
    out = stock(pantry, [], {}, THREE, now=NOW)
    assert out['low'] == [] and all(not r['low'] for r in out['items'].values())


@pytest.fixture
def paneer_kitchen():
    return [{'id': i} for i in ('spinach', 'onion', 'garlic', 'green_chilli', 'cumin', 'tomato', 'ginger')] + [
        {'id': 'paneer', 'addedAt': NOW - 3 * DAY, 'expiresAt': NOW + 20 * 3600 * 1000},  # goes off tomorrow
        {'id': 'milk', 'addedAt': NOW - 5 * DAY, 'expiresAt': NOW - 30 * 3600 * 1000},  # went off yesterday: not suggested
        {'id': 'curd', 'addedAt': NOW, 'expiresAt': NOW + 5 * DAY}]  # fine for days


def test_food_going_off_comes_with_a_dish_to_use_it_in(paneer_kitchen):
    out = use_up(paneer_kitchen, {}, THREE, now=NOW)
    assert [x['id'] for x in out] == ['paneer'] and out[0]['days'] == 1
    assert out[0]['dish'] and out[0]['planned'] is None
    assert any('paneer' in it['options'] for it in groceries.lookup(out[0]['dish']['id'])['ingredients'])
    # A dish already planned for today or tomorrow comes first.
    plan = {add_days(MONDAY, 1): {'dinner': 'palak_paneer'}}
    out = use_up(paneer_kitchen, plan, THREE, now=NOW)
    assert out[0]['dish'] == {'id': 'palak_paneer', 'name': 'Palak Paneer'} and out[0]['planned'] == {'day': 'tomorrow', 'slot': 'dinner'}
    assert use_up([{'id': 'rice'}], {}, THREE, now=NOW) == []


def test_food_that_has_gone_off_by_the_familys_calendar(paneer_kitchen):
    # Monday 9 November, noon in India: the milk went off yesterday; paneer goes off tomorrow; the rest is fine or keeps.
    assert gone_off(paneer_kitchen, now=NOW) == [{'id': 'milk', 'name': 'Milk', 'day': '2026-11-08'}]
    midnight = NOW - 12 * 3600 * 1000
    assert [g['id'] for g in gone_off([{'id': 'curd', 'expiresAt': midnight - 1}, {'id': 'ghee', 'expiresAt': midnight}], now=NOW)] == ['curd'], \
        'what goes off today has not gone off yet'
    # Most recently gone first; the family's own items by a tidy name; a damaged date is left out, not a crash.
    kitchen = [{'id': 'curd', 'expiresAt': NOW - 3 * DAY}, {'id': 'amma_pickle', 'expiresAt': NOW - DAY}, {'id': 'rice', 'expiresAt': 'soon'},
               {'id': 'ghee'}]
    assert [(g['name'], g['day']) for g in gone_off(kitchen, now=NOW)] == [('Amma pickle', '2026-11-08'), ('Curd', '2026-11-06')]


@pytest.mark.django_db
def test_amounts_running_low_and_use_up_through_the_api(api):
    today = day_key()  # the server plans from the real today
    plan = {today: {'lunch': 'dal_tadka'}}
    _, d = api.post_json('brain/shopping', {'plan': plan, 'members': THREE, 'items': [{'id': 'toor_dal'}, 'tomato', 'kohlrabi']})
    assert d['amounts']['toor_dal']['amount'] and d['amounts']['toor_dal']['dishes'] == ['Dal Tadka']
    assert 'kohlrabi' not in d['amounts']  # added by hand, no dish needs it
    # The Plan screen's groceries say how much too.
    status, info = api.post_json('brain/plan-info', {'plan': {**plan, add_days(today, 1): {'lunch': 'jeera_rice'}}, 'members': THREE})
    rice = next(g for g in info['groceries'] if g['id'] == 'rice')
    assert status == 200 and rice['amount'] == '500 g' and rice['grams'] == 500  # Jeera Rice (serves 2, 185 g) for three: 278 g
    pantry = [{'id': 'toor_dal', 'addedAt': 1, 'amount': 100}, {'id': 'paneer', 'expiresAt': 10 ** 13}]
    status, s = api.post_json('brain/stock', {'pantry': pantry, 'plan': {}, 'members': THREE, 'shopping': ['x']})
    assert status == 200 and set(s) == {'items', 'low', 'useUp'} and 'toor_dal' in s['items'] and s['useUp'] == []
