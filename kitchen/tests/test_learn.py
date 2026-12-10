"""New kitchen items: the AI adds them to Ballava's ingredient list by itself, and dishes are suggested with what was added
(kitchen/learn.py). The AI is always a stand-in."""
import json

import anthropic
import pytest

from kitchen import ai, engine, learn
from kitchen.models import Ingredient, MissingIngredient
from .test_api import api_error, claude, gemini  # noqa: F401  (pretend AIs)

pytestmark = pytest.mark.django_db
PHOTO = {'image': 'aGVsbG8=', 'mediaType': 'image/jpeg'}
KOHLRABI = {'name': 'Kohlrabi', 'category': 'Vegetables', 'diet': 'veg', 'allergens': [], 'aliases': ['kohlrabi', 'knol khol', 'ganth gobhi'],
            'kcal': 27, 'protein': 1.7, 'carbs': 6.2, 'fat': 0.1, 'fibre': 3.6, 'grams_per_cup': 135, 'grams_per_piece': 150, 'shelf_days': 14,
            'dishes': ['Kohlrabi Sabzi', 'Knol Khol Dal, Andhra style', 'Kohlrabi Raita', 'Kohlrabi Soup']}
DRAGON_FRUIT = {'name': 'Dragon Fruit', 'category': 'Fruits', 'diet': 'veg', 'aliases': ['dragon fruit', 'pitaya'], 'kcal': 60, 'protein': 1.2,
                'carbs': 13, 'fat': 0.4, 'fibre': 3, 'grams_per_piece': 350, 'shelf_days': 5, 'dishes': ['Dragon Fruit Smoothie']}


def answers(*items):
    return json.dumps({'items': list(items)})


def learn_text(api, text, **more):
    status, data = api.post_json('parse', {'text': text, 'learn': True, **more})
    assert status == 200, data
    return data


def test_a_typed_item_ballava_does_not_know_is_added_by_the_ai(api, claude):
    fake = claude(text=answers(KOHLRABI))
    data = learn_text(api, '2 tamatar, 200g kohlrabi')
    assert data['found'] == ['tomato', 'kohlrabi'] and data['extra'] == [], 'a real ingredient now, not an item of their own'
    [new] = data['learned']
    assert (new['id'], new['category'], new['shelfDays'], new['nutrition']['kcal'], new['measures']) == ('kohlrabi', 'Vegetables', 14, 27, {'cup': 135, 'piece': 150})
    assert new['dishIdeas'] == ['Kohlrabi Sabzi', 'Knol Khol Dal Andhra style', 'Kohlrabi Raita'], 'three at most, without commas'
    row = Ingredient.objects.get(ingredient_id='kohlrabi')
    assert row.added_by_ai and 'knol khol' in row.aliases, 'marked for the admins to check'
    assert '1. Kohlrabi' in fake.calls[0]['messages'][0]['content'] and fake.calls[0]['output_config'] == {'effort': 'low'}
    # From now on every family has it, by its other names too, without asking the AI again.
    assert learn_text(api, 'knol khol')['found'] == ['kohlrabi']
    assert engine.kitchen_items(['Kohlrabi'])[0] == ['kohlrabi'] and len(fake.calls) == 1
    assert 'kohlrabi' in [i['id'] for i in api.get_json('catalog')[1]['ingredients']]


def test_a_photo_asks_about_all_its_new_items_at_once_and_suggests_dishes(api, claude, monkeypatch):
    monkeypatch.setattr(ai, 'scan_photo', lambda image, media_type: ['Paneer', 'Kohlrabi', 'Dragon fruit', 'Turmeric powder'])
    fake = claude(text=answers(KOHLRABI, DRAGON_FRUIT))
    kitchen = ['onion', 'tomato', 'capsicum', 'ginger', 'garlic', 'green_chilli', 'turmeric']
    status, data = api.post_json('ai/scan', {**PHOTO, 'pantry': kitchen, 'members': [{'name': 'Asha', 'diet': 'veg'}]})
    assert status == 200, data
    assert data['found'] == ['paneer', 'turmeric', 'kohlrabi', 'dragon_fruit'] and data['extra'] == []
    assert len(fake.calls) == 1 and '1. Kohlrabi\n2. Dragon fruit' in fake.calls[0]['messages'][0]['content'], 'one question for both'
    assert sorted(i['id'] for i in data['learned']) == ['dragon_fruit', 'kohlrabi']
    dishes = data['dishes']
    assert dishes and all(d['uses'] == ['paneer'] for d in dishes), 'dishes with what was added: turmeric was there already'
    assert all(engine.RECIPE_BY_ID[d['id']]['diet'] == 'veg' for d in dishes), 'and they suit the family'
    assert [bool(d['missing']) for d in dishes] == sorted(bool(d['missing']) for d in dishes), 'the ones they can cook now first'


def test_what_the_ai_says_is_not_food_stays_their_own_and_it_is_asked_once(api, claude):
    fake = claude(text=answers({'name': None}))
    data = learn_text(api, 'kitchen roll')
    assert [x['id'] for x in data['extra']] == ['kitchen_roll'] and data['learned'] == [] and not Ingredient.objects.exists()
    learn_text(api, 'kitchen roll')
    assert len(fake.calls) == 1


def test_an_answer_about_something_else_is_not_saved(api, claude):
    claude(text=answers({**KOHLRABI, 'name': 'Pak Choi', 'aliases': ['bok choy']}))
    assert [x['id'] for x in learn_text(api, 'kohlrabi')['extra']] == ['kohlrabi'] and not Ingredient.objects.exists()
    claude()  # an answer that isn't about ingredients at all (a recipe)
    assert [x['id'] for x in learn_text(api, 'kohlrabi')['extra']] == ['kohlrabi'] and not Ingredient.objects.exists()


def test_another_name_of_an_ingredient_ballava_has_is_that_ingredient(api, claude):
    fake = claude(text=answers({**KOHLRABI, 'name': 'Brinjal', 'aliases': ['ringna', 'baingan'], 'dishes': []}))
    data = learn_text(api, 'ringna')
    assert data['found'] == ['brinjal'] and data['learned'] == [] and data['extra'] == [] and not Ingredient.objects.exists()
    assert learn_text(api, 'ringna')['found'] == ['brinjal'] and len(fake.calls) == 1, 'remembered'


def test_new_items_stay_their_own_when_the_ai_is_off_busy_or_asked_too_much(api, claude, settings):
    data = learn_text(api, 'kohlrabi')  # no AI on this server
    assert [x['id'] for x in data['extra']] == ['kohlrabi'] and data['learned'] == []
    claude(error=api_error(anthropic.RateLimitError, 429))
    assert [x['id'] for x in learn_text(api, 'kohlrabi')['extra']] == ['kohlrabi'], 'adding to the kitchen still works'
    fake = claude(text=answers(KOHLRABI))
    settings.AI_RATE_LIMIT = 0
    assert [x['id'] for x in learn_text(api, 'kohlrabi')['extra']] == ['kohlrabi'] and fake.calls == []
    settings.AI_RATE_LIMIT = 10
    assert learn_text(api, 'kohlrabi')['found'] == ['kohlrabi'], 'not remembered as unknown: asked again later'


def test_only_the_kitchen_and_shopping_list_ask(api, claude):
    fake = claude(text=answers(KOHLRABI))
    _, data = api.post_json('parse', {'text': 'kohlrabi'})  # the Family screen's allergy box, say
    assert [x['id'] for x in data['extra']] == ['kohlrabi'] and 'learned' not in data and fake.calls == []


def test_a_family_whose_kitchen_had_it_already_links_up(make_user, claude):
    family = make_user()
    assert family.post_json('state', {'key': 'pantry', 'value': [{'id': 'kohlrabi'}], 'baseVersion': 0})[0] == 200
    assert MissingIngredient.objects.get().status == MissingIngredient.NEW, 'the admins were told'
    claude(text=answers(KOHLRABI))
    assert learn_text(family, 'kohlrabi')['found'] == ['kohlrabi']
    row = MissingIngredient.objects.get()
    assert (row.status, row.added_as) == (MissingIngredient.ADDED, 'kohlrabi'), 'off the list: their item is the new ingredient now'


def test_gemini_adds_new_items_too(api, gemini):
    gemini(text=answers(KOHLRABI))
    assert learn_text(api, 'kohlrabi')['learned'][0]['id'] == 'kohlrabi'


def test_dishes_are_for_what_was_just_added():
    veg = [{'name': 'Asha', 'diet': 'veg'}]
    assert learn.dishes_with(['turmeric', 'salt'], []) == [], 'every dish has salt'
    assert learn.dishes_with(['paneer'], [{'id': 'paneer'}]) == [], 'they had it already'
    assert learn.dishes_with(['kohlrabi'], []) == [], 'not an ingredient Ballava has'
    rows = learn.dishes_with(['paneer', 'chicken'], [{'id': 'onion'}, {'id': 'tomato'}], members=veg, limit=10)
    assert rows and all(r['uses'] == ['paneer'] for r in rows), 'no chicken dishes for a vegetarian family'
    assert all(isinstance(m, str) for r in rows for m in r['missing'])


def test_admins_see_what_the_ai_added(admin_client):
    Ingredient.objects.create(ingredient_id='kohlrabi', name='Kohlrabi', category='Vegetables', added_by_ai=True, dish_ideas='Kohlrabi Sabzi')
    assert 'Kohlrabi' in admin_client.get('/admin/kitchen/ingredient/?added_by_ai__exact=1').content.decode()
    assert 'Ingredients the AI added, to check' in admin_client.get('/admin/').content.decode()
    assert 'Added by AI' in admin_client.get('/admin/ingredient-book/').content.decode()
    form = admin_client.get(f'/admin/kitchen/ingredient/{Ingredient.objects.get().pk}/change/').content.decode()
    assert 'Kohlrabi Sabzi' in form and 'Check the details, then untick this' in form
