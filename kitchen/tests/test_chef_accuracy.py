"""Chef answers about exactly the dish someone names: 'chicken biryani' never gets chicken curry, 'masala dosa' never gets plain
dosa. With the AI on, with the AI busy, and with it off."""
import json

import pytest

from kitchen import dishnames, engine, planner
from .test_api import BIRYANI, gemini, gemini_errors, gemini_error  # noqa: F401

pytestmark = pytest.mark.django_db

NONVEG = {'members': [{'name': 'Ravi', 'diet': 'nonveg'}], 'pantry': [{'id': i} for i in ('chicken', 'rice', 'onion', 'tomato', 'curd', 'paneer')]}


@pytest.mark.parametrize('question, dish', [
    ('give recipe of chicken biryani', 'chicken biryani'), ('chicken biryani', 'chicken biryani'),
    ('Give me the recipe of chicken biryani for 4 people', 'chicken biryani'), ('how do i make paneer butter masala?', 'paneer butter masala'),
    ('masala dosa recipe', 'masala dosa'), ('calories in masala dosa', 'masala dosa'), ('butter chicken', 'butter chicken'),
    ('make chicken 65', 'chicken 65'), ('chicken biryani kaise banaye', 'chicken biryani'), ('andhra chicken curry recipe', 'andhra chicken curry'),
    ('what can i make with paneer', None), ('i have paneer and spinach', None), ('what should i cook tonight', None), ('tiffin ideas', None),
    ('rice is too sticky', None), ('how to make rice less sticky', None), ('high protein dinner', None), ('give me ideas for dinner', None),
    ('plan my week', None), ('tell me a joke', None), ('how many calories', None), ('dal', None),
])
def test_which_dish_a_question_names(question, dish):
    assert dishnames.asked_dish(question) == dish


@pytest.mark.parametrize('question, dish', [
    # However people ask for help with a dish, it's that dish
    ('can you help me to make bhel puri', 'bhel puri'), ('help me make bhel puri', 'bhel puri'), ('guide me in making pav bhaji', 'pav bhaji'),
    ('teach me to cook rasam', 'rasam'), ('can you make bhel puri', 'bhel puri'), ("let's make bhel puri", 'bhel puri'),
    ('i want to make thepla', 'thepla'), ('steps to make bhel puri', 'bhel puri'), ('what do i need to make bhel puri', 'bhel puri'),
    # in Hindi, Telugu and Tamil, typed in their own script or in English letters
    ('भेल पूरी कैसे बनाएं', 'भेल पूरी'), ('मुझे भेल पूरी बनाना है', 'भेल पूरी'), ('भेल पूरी की रेसिपी', 'भेल पूरी'),
    ('పెసరట్టు ఎలా చేయాలి', 'పెసరట్టు'), ('పెసరట్టు రెసిపీ', 'పెసరట్టు'), ('bhel puri ela cheyali', 'bhel puri'),
    ('பொங்கல் எப்படி செய்வது', 'பொங்கல்'), ('பேல் பூரி செய்முறை', 'பேல் பூரி'), ('bhel puri eppadi seivadhu', 'bhel puri'),
    # and requests that aren't for a dish still aren't
    ('can you make it spicier', None), ('can you make a shopping list', None), ('help me make dinner quickly', None),
    ('help me plan my week', None), ('can you make my week healthier', None), ('i want to cook tonight', None),
    ('खाना कैसे बनाएं', None), ('आज क्या बनाएं', None), ('ఈరోజు ఏం వండాలి', None), ('இன்று என்ன சமைக்கலாம்', None),
])
def test_asking_for_help_with_a_dish_in_any_words(question, dish):
    assert dishnames.asked_dish(question) == dish


@pytest.mark.parametrize('question', ['आलू पराठा कैसे बनाएं', 'ఆలూ పరాటా ఎలా చేయాలి', 'ஆலு பராத்தா எப்படி செய்வது', 'help me make aloo paratha'])
def test_a_recipe_book_dish_named_in_hindi_telugu_or_tamil(question):
    assert planner.mentioned_recipe(question)['id'] == 'aloo_paratha'


def test_without_ai_help_with_a_new_dish_is_about_that_dish_not_the_plan(api):
    """'Can you help me to make bhel puri' once got "Your plan says Masala Oats. Other good options: ..." """
    plan = {planner.day_key(None): {slot: 'masala_oats' for slot in ('breakfast', 'lunch', 'dinner')}}
    for question in ('can you help me to make bhel puri', 'भेल पूरी कैसे बनाएं', 'bhel puri ela cheyali'):
        body = api.post_json('ai/chat', {'text': question, 'plan': plan, **NONVEG})[1]
        assert "isn't in the recipe book" in body['reply'] and 'Your plan says' not in body['reply'] and body['dishes'] == [], body
    body = api.post_json('ai/chat', {'text': 'help me make aloo paratha', **NONVEG})[1]
    assert body['dishes'] == ['aloo_paratha'] and body['reply'].startswith('Aloo Paratha:')


@pytest.mark.parametrize('question, recipe_id', [
    ('how do i make dal tadka', 'dal_tadka'), ('chicken curry recipe', 'chicken_curry'), ('leftover dal tadka', 'dal_tadka'),
    ('how do i make chole', 'chole'), ('calories in dal tadka?', 'dal_tadka'),
    ('masala dosa recipe', None), ('chole bhature', None), ('andhra chicken curry', None), ('aloo dosa', None),
])
def test_a_recipe_book_name_inside_a_longer_dish_is_not_that_dish(question, recipe_id):
    r = planner.mentioned_recipe(question)
    assert (r and r['id']) == recipe_id


def test_names_match_only_the_same_dish():
    assert dishnames.dish_matches('chicken biryani', 'Hyderabadi Chicken Dum Biryani')
    assert dishnames.dish_matches('chicken biryani', 'Chicken Biriyani'), 'spelling slips are fine'
    assert not dishnames.dish_matches('chicken biryani', 'Home-style Chicken Curry')
    assert not dishnames.dish_matches('masala dosa', 'Dosa')


@pytest.mark.parametrize('question', ['give recipe of chicken biryani', 'chicken biryani', 'how to make mutton biryani', 'butter chicken',
                                      'make chicken 65', 'paneer butter masala', 'how do i make paneer butter masala', 'how to make masala chai'])
def test_without_ai_a_dish_not_in_the_book_is_never_swapped(api, question):
    body = api.post_json('ai/chat', {'text': question, **NONVEG})[1]
    assert "isn't in the recipe book" in body['reply'] and body['dishes'] == [], body
    assert 'Masala tastes raw' not in body['reply'] and 'you could make' not in body['reply']


def test_without_ai_the_plainer_book_dish_is_named_as_that(api):
    body = api.post_json('ai/chat', {'text': 'masala dosa recipe', **NONVEG})[1]
    assert body['reply'].startswith("Masala dosa isn't in the recipe book") and 'A plainer dish in the recipe book: Dosa' in body['reply']
    assert body['dishes'] == ['plain_dosa']
    body = api.post_json('ai/chat', {'text': 'calories in chicken biryani', **NONVEG})[1]
    assert "don't have its calories" in body['reply'] and 'Chicken: 140 kcal' not in body['reply']


def test_without_ai_everyday_questions_still_work(api):
    assert api.post_json('ai/chat', {'text': 'how do i make dal tadka', **NONVEG})[1]['dishes'] == ['dal_tadka']
    assert 'you could make' in api.post_json('ai/chat', {'text': 'what can i make with paneer', **NONVEG})[1]['reply']
    assert 'mushy' in api.post_json('ai/chat', {'text': 'how to make rice less sticky', **NONVEG})[1]['reply']
    assert 'Paneer: 265 kcal' in api.post_json('ai/chat', {'text': 'calories in paneer', **NONVEG})[1]['reply']


def test_ai_is_told_the_dish_is_not_in_the_book(api, gemini):
    fake = gemini(text=json.dumps({'reply': 'Here is chicken biryani.', 'recipe': BIRYANI}))
    body = api.post_json('ai/chat', {'text': 'give recipe of chicken biryani', **NONVEG})[1]
    assert body['recipe']['name'] == 'Chicken Biryani' and body['dishes'] == [] and len(fake.calls) == 1
    assert 'NOT IN THE RECIPE BOOK: "chicken biryani"' in fake.calls[0]['config'].system_instruction


@pytest.mark.parametrize('first', [
    {'reply': 'Try Home-style Chicken Curry, you have chicken!', 'dishes': ['chicken_curry']},  # a book dish instead
    {'reply': 'Here is a chicken curry.', 'recipe': {**BIRYANI, 'name': 'Chicken Curry', 'requested': False}},  # a different new dish
])
def test_ai_answering_about_another_dish_is_asked_again(api, gemini, first):
    fake = gemini(text=[json.dumps(first), json.dumps(BIRYANI)])
    body = api.post_json('ai/chat', {'text': 'give recipe of chicken biryani', **NONVEG})[1]
    assert body['recipe']['name'] == 'Chicken Biryani' and body['dishes'] == [], 'exactly the dish they named, nothing else'
    assert body['reply'].startswith("Here's Chicken Biryani") and len(fake.calls) == 2
    assert 'Ravi' not in fake.calls[1]['contents'][0], 'family names never leave the server'


def test_when_the_ai_is_busy_the_quick_answer_is_honest(api, gemini):
    gemini(error=gemini_error(gemini_errors.ClientError, 429))
    body = api.post_json('ai/chat', {'text': 'give recipe of chicken biryani', **NONVEG})[1]
    assert body['source'] == 'builtin' and 'free AI limit' in body['note']
    assert "isn't in the recipe book" in body['reply'] and 'ask again in a minute' in body['reply'].lower() and body['dishes'] == []


def test_ai_is_not_told_masala_dosa_is_plain_dosa(api, gemini):
    fake = gemini(text=json.dumps({'reply': 'Masala dosa.', 'recipe': {**BIRYANI, 'name': 'Masala Dosa', 'diet': 'veg'}}))
    body = api.post_json('ai/chat', {'text': 'how do i make masala dosa', **NONVEG})[1]
    system = fake.calls[0]['config'].system_instruction
    assert 'answer about exactly this dish' not in system and 'NOT IN THE RECIPE BOOK: "masala dosa"' in system
    assert body['recipe']['name'] == 'Masala Dosa'


def test_recipe_studio_gives_exactly_the_named_dish(api, gemini):
    fake = gemini(text=[json.dumps({**BIRYANI, 'name': 'Chicken Curry', 'requested': False}), json.dumps(BIRYANI)])
    status, body = api.post_json('ai/invent', {'pantry': ['Chicken'], 'wish': 'chicken biryani'})
    assert status == 200 and body['recipe']['name'] == 'Chicken Biryani' and len(fake.calls) == 2
    assert 'they asked for exactly "chicken biryani"' in fake.calls[1]['contents'][0]
    fake = gemini(text=json.dumps({**BIRYANI, 'name': 'Masala Dosa', 'diet': 'veg'}))
    status, body = api.post_json('ai/invent', {'pantry': ['Rice'], 'wish': 'masala dosa'})
    assert status == 200 and not body.get('fromBook') and body['recipe']['name'] == 'Masala Dosa', 'not the plain Dosa from the book'


@pytest.mark.parametrize('typed, items, own', [
    ('almond milk', [], ['almond_milk']), ('peanut butter', [], ['peanut_butter']), ('soya milk', [], ['soya_milk']),
    ('rice flour', [], ['rice_flour']), ('coconut oil', ['oil'], []), ('egg noodles', ['noodles'], []),
    ('almond milk, tomato and bread', ['tomato', 'bread'], ['almond_milk']), ('milk', ['milk'], []), ('coconut milk', ['coconut_milk'], []),
])
def test_products_named_after_something_are_not_that_thing(typed, items, own):
    found, extra, _ = engine.kitchen_items(engine.split_items(typed), leftovers=True)
    assert found == items and [x['id'] for x in extra] == own
