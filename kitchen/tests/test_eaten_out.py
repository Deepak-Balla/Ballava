"""Food eaten out (a party, a restaurant): added on the calorie dashboard, with its calories, so the day's total stays right
(api.meals_out). The AI is always a stand-in."""
import json
from datetime import datetime, timedelta, timezone

import anthropic
import pytest

from kitchen import planner
from kitchen.data.recipes import RECIPES
from .test_api import api_error, claude  # noqa: F401  (a pretend AI)

pytestmark = pytest.mark.django_db
PARTY = ['Chicken biryani', 'raita', 'Gulab jamun']
ESTIMATES = json.dumps({'items': [{'kcal': 720, 'protein': 28, 'carbs': 82, 'fat': 30}, {'kcal': 90, 'protein': 4, 'carbs': 8, 'fat': 4},
                                  {'kcal': 300, 'protein': 4, 'carbs': 45, 'fat': 12}]})


def eaten_out(api, dishes):
    status, data = api.post_json('meals/out', {'dishes': dishes})
    assert status == 200, data
    return data['meals']


def test_the_ai_estimates_food_eaten_out_in_one_go(api, claude):
    fake = claude(text=ESTIMATES)
    meals = eaten_out(api, PARTY)
    assert [(m['name'], m['recipeId'], m['kcal']) for m in meals] == [
        ('Chicken biryani', 'chicken_biryani', 720), ('raita', 'cucumber_raita', 90), ('Gulab jamun', None, 300)], \
        "the restaurant's calories, linked to the book's dish (the only raita in it)"
    assert meals[0]['nutrition'] == {'kcal': 720, 'protein': 28.0, 'carbs': 82.0, 'fat': 30.0, 'source': 'ai'}
    assert len(fake.calls) == 1 and '1. Chicken biryani\n2. raita\n3. Gulab jamun' in fake.calls[0]['messages'][0]['content']
    assert 'made outside' in fake.calls[0]['system'] and fake.calls[0]['output_config'] == {'effort': 'low'}


def test_without_the_ai_book_dishes_count_the_recipe(api, claude):
    meals = eaten_out(api, ['Chicken biryani', 'Paradise special shawarma'])  # no AI on this server
    book = next(r for r in RECIPES if r['id'] == 'chicken_biryani')
    assert meals[0]['recipeId'] == 'chicken_biryani' and meals[0]['nutrition'] is None
    assert meals[0]['kcal'] == round(planner.meal_nutrition({'recipeId': 'chicken_biryani'})['kcal']) and book
    assert meals[1]['kcal'] is None, 'typed in later by the family'
    claude(error=api_error(anthropic.RateLimitError, 429))
    assert eaten_out(api, ['Chicken biryani'])[0]['kcal'] == meals[0]['kcal'], 'the AI being busy never loses the meal'


def test_not_food_and_odd_answers_have_no_calories(api, claude):
    claude(text=json.dumps({'items': [{'kcal': None}, {'kcal': 99999}]}))
    assert [m['kcal'] for m in eaten_out(api, ['a plastic spoon', 'mystery thing', 'samosa'])] == [None, None, None]


def test_what_was_typed_is_tidied(api):
    meals = eaten_out(api, ['  naan ', 'Naan', None, 5, {'name': 'x'}, '...', *[f'dish {c}' for c in 'abcdefghij']])
    assert [m['name'] for m in meals][:3] == ['naan', 'dish a', 'dish b'] and len(meals) == 8, 'no repeats, eight at most'
    assert api.post_json('meals/out', {'dishes': ['  ', 3]}) == (400, {'error': 'Which dishes did you have?'})


def test_the_dashboard_counts_the_meal_as_eaten_out(api):
    out = {'date': '2026-12-01', 'slot': 'dinner', 'name': 'Chicken biryani', 'recipeId': 'chicken_biryani', 'out': True,
           'nutrition': {'kcal': 720, 'protein': 28, 'carbs': 82, 'fat': 30, 'source': 'ai'}}
    snack = {'date': '2026-12-01', 'slot': 'snack', 'name': 'Pani puri', 'out': True, 'nutrition': {'kcal': 250, 'source': 'manual'}}
    noon = datetime(2026, 12, 1, 12, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    plan = {'2026-12-01': {'lunch': 'jeera_rice', 'dinner': 'dal_tadka'}}
    d = planner.calorie_dashboard([out, snack], now=int(noon.timestamp() * 1000), days=1, plan=plan)
    assert d['today']['kcal'] == 970, "the restaurant biryani's calories, not the home recipe's"
    assert d['planned']['today']['meals'] == 1, 'the planned dal is not cooked: they ate out for dinner'
    assert [(m['name'], m['out'], m['source']) for m in d['meals']] == [('Pani puri', True, 'manual'), ('Chicken biryani', True, 'ai')]
    assert d['bySlot'] == {'dinner': 720, 'snack': 250}
