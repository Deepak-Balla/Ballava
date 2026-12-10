"""Tests for help while cooking (hands-free questions, the camera check) and for adding anything to the kitchen."""
import json

import pytest

from kitchen import ai, cooking, engine
from kitchen.data.recipes import RECIPES
from .test_api import gemini  # noqa: F401  (a pretend AI)

pytestmark = pytest.mark.django_db
DAL = {'recipeId': 'dal_tadka'}
NONVEG = next(r['id'] for r in RECIPES if r.get('diet') == 'nonveg' or any('chicken' in i for i in r.get('ing', [])))
PHOTO = {'image': 'aGVsbG8=', 'mediaType': 'image/jpeg'}


def voice(api, text, **extra):
    status, data = api.post_json('cook/voice', {**DAL, 'step': 0, 'text': text, **extra})
    assert status == 200, data
    return data


# ---------------------------------------------------------------- anything goes in the kitchen
def test_broccoli_and_common_fruit_are_known_now():
    found = engine.parse_ingredients('broccoli, zucchini, santra, angoor, anar, amrood, butter fruit')['found']
    assert set(found) == {'broccoli', 'zucchini', 'orange', 'grapes', 'pomegranate', 'guava', 'avocado'}


def test_typed_items_not_in_the_list_are_still_added(api):
    _, data = api.post_json('parse', {'text': '2 broccoli, 200g kohlrabi, brinjel and pak choi, ++'})
    assert data['found'] == ['broccoli', 'brinjal'], 'a spelling slip is forgiven'
    assert [(x['id'], x['name'], x['shelfDays']) for x in data['extra']] == [('kohlrabi', 'Kohlrabi', 5), ('pak_choi', 'Pak choi', 5)]
    assert data['unknown'] == ['++'], 'what is not a food is not added'
    _, data = api.post_json('parse', {'text': 'tamatar pyaz mysteryfruit'})
    assert data['found'] == ['tomato', 'onion'] and data['unknown'] == ['mysteryfruit'], 'words run together are reported, not guessed'


def test_a_photo_adds_everything_it_saw(api, monkeypatch):
    monkeypatch.setattr(ai, 'scan_photo', lambda image, media_type: ['Broccoli', 'Cherry tomatoes', 'Red bell pepper', 'Dragon fruit', 'Chicken breast'])
    monkeypatch.setattr(ai, 'ai_key', lambda: 'test')
    monkeypatch.setattr(ai, 'describe_ingredients', lambda names: [None] * len(names))  # no answer about dragon fruit: kept as their own
    _, data = api.post_json('ai/scan', PHOTO)
    assert data['found'] == ['broccoli', 'tomato', 'capsicum', 'chicken'], "'cherry' only describes the tomatoes"
    assert [(x['id'], x['category']) for x in data['extra']] == [('dragon_fruit', 'Fruits')] and data['unknown'] == []


def test_short_words_are_not_bent_into_other_ingredients():
    assert engine.kitchen_items(['pear', 'kale'])[0] == ['pear']
    assert [x['id'] for x in engine.kitchen_items(['kale'])[1]] == ['kale'], 'kale is not kela (banana)'


# ---------------------------------------------------------------- hands-free: answered from the recipe, no AI needed
def test_hands_free_answers_from_the_recipe(api):
    assert voice(api, 'how much dal')['say'] == 'Use 3/4 cup toor dal or moong dal or masoor dal.'
    assert voice(api, 'kitna tamatar dalna hai')['say'] == 'Use 1 tomato, chopped.'
    tomato = voice(api, 'when do the tomatoes go in')
    assert tomato['say'].startswith('Tomato goes in at step 4') and tomato['action'] is None, 'it says where, without jumping there'
    assert voice(api, "what's next")['say'].startswith('Next is step 2:')
    assert voice(api, 'how many steps left', step=4)['say'] == "You're on step 5 of 6. 1 more to go."
    assert voice(api, 'how much paneer')['say'] == "This recipe doesn't use Paneer."
    assert 'If you like: onion' in voice(api, 'what are the ingredients')['say']
    assert voice(api, 'how long', step=3)['say'] == 'About 5 minutes for this step. Say timer to start one.'


def test_hands_free_without_ai_says_it_did_not_understand(api):
    data = voice(api, 'can I use ghee instead of oil')
    assert data == {'say': cooking.NOT_UNDERSTOOD, 'action': None, 'source': 'none'}


def test_hands_free_asks_the_ai_with_the_recipe_and_step(api, gemini):
    fake = gemini(text=json.dumps({'say': 'Yes, ghee works well here and adds flavour.', 'action': None}))
    data = voice(api, 'can I use ghee instead of oil', step=2, elapsed=130, timers=[{'label': 'Tadka', 'left': 45}])
    assert data == {'say': 'Yes, ghee works well here and adds flavour.', 'action': None, 'actions': [], 'offer': None, 'source': 'ai'}
    told = fake.calls[0]['config'].system_instruction
    assert '>> Step 3:' in told and 'Dal Tadka' in told and 'about 2 minutes' in told and 'Tadka: 0.8 min left' in told
    assert 'can I use ghee' in fake.calls[0]['contents'][0]


@pytest.mark.parametrize('action, expected', [
    ({'type': 'goto', 'step': 3}, {'type': 'goto', 'step': 3}),
    ({'type': 'goto', 'step': 99}, None),
    ({'type': 'timer', 'seconds': 150, 'label': 'Onions'}, {'type': 'timer', 'seconds': 150, 'label': 'Onions'}),
    ({'type': 'timer', 'seconds': 0}, None),
    ({'type': 'delete_account'}, None),
    ('next', None),
    ({'type': 'next'}, {'type': 'next'}),
    ({'type': 'whistle_target', 'count': 4}, {'type': 'whistle_target', 'count': 4}),
    ({'type': 'whistle_target', 'count': 99}, None),
    ({'type': 'listen_whistles'}, {'type': 'listen_whistles'}),
])
def test_the_ai_can_only_ask_for_safe_actions(api, gemini, action, expected):
    gemini(text=json.dumps({'say': 'Done.', 'action': action}))
    assert voice(api, 'chef please do it')['action'] == expected


def test_hands_free_follows_the_conversation(api, gemini):
    """What was said just before goes to the AI, so "and how much of it?" makes sense."""
    fake = gemini(text='{"say": "Half a teaspoon.", "actions": []}')
    history = [{'who': 'you', 'text': 'when does the jeera go in'}, {'who': 'chef', 'text': 'Jeera goes in at step 3, in the tadka.'},
               'junk', {'who': 'you'}, {'who': 'you', 'text': 'x' * 900}]
    assert voice(api, 'and how much of it', history=history)['say'] == 'Half a teaspoon.'
    told = fake.calls[0]['config'].system_instruction
    assert 'CONVERSATION SO FAR (oldest first):\nCook: when does the jeera go in\nYou: Jeera goes in at step 3, in the tadka.\nCook: xxx' in told
    assert 'x' * 301 not in told, 'each line is kept short'
    assert 'did not call you by name' not in told


def test_the_ai_can_do_several_things_and_offer_one_more(api, gemini):
    gemini(text=json.dumps({'say': 'Golden is perfect. On to the tomatoes. Shall I start a 3 minute timer?',
                            'actions': [{'type': 'next'}, {'type': 'delete_account'}, {'type': 'timer', 'seconds': 0}],
                            'offer': {'type': 'timer', 'seconds': 180, 'label': 'Tomatoes'}}))
    data = voice(api, 'the onions are golden now', maybe=True)
    assert data['actions'] == [{'type': 'next'}] and data['action'] == {'type': 'next'}, 'only what the app can do, in order'
    assert data['offer'] == {'type': 'timer', 'seconds': 180, 'label': 'Tomatoes'}
    gemini(text=json.dumps({'say': '', 'actions': [], 'offer': {'type': 'next'}}))
    assert voice(api, 'hmm')['ignore'] is True, 'an offer needs a question to go with it'


def test_what_may_not_be_for_us_goes_only_to_the_ai(api, gemini):
    """Said without "Chef" and not as a question ("the gas is on high"): the built-in answers are for questions, so it's the
    AI's to judge, told that it may not be for it. Without the AI, it's left alone (never "Sorry, I didn't catch that")."""
    assert voice(api, 'the gas is on high', maybe=True) == {'ignore': True, 'say': '', 'action': None, 'source': 'none'}
    assert voice(api, "what's next")['source'] == 'builtin', 'a question is still answered from the recipe'
    fake = gemini(text='{"say": "Turn it down to medium so the onions do not burn.", "actions": []}')
    assert voice(api, 'the gas is on high', maybe=True)['say'].startswith('Turn it down')
    assert 'did not call you by name' in fake.calls[0]['config'].system_instruction


def test_talk_that_is_not_for_us_is_ignored(api, gemini):
    gemini(text='{"ignore": true}')
    assert voice(api, 'did you call your mother today')['ignore'] is True


def test_hands_free_works_for_an_ai_recipe(api, gemini):
    fake = gemini(text='{"say": "Fry them till golden.", "action": null}')
    recipe = {'name': 'Broccoli Stir Fry', 'diet': 'veg', 'ingredients': [{'options': ['broccoli'], 'qty': '2 cups', 'optional': False}],
              'steps': [{'text': 'Heat oil.', 'minutes': 1}, {'text': 'Toss the broccoli on high heat.', 'minutes': 4}]}
    _, data = api.post_json('cook/voice', {'recipeId': 'ai_123', 'recipe': recipe, 'step': 1, 'text': 'how much broccoli'})
    assert data['say'] == 'Use 2 cups broccoli.' and not fake.calls, 'answered from the recipe it sent'
    assert api.post_json('cook/voice', {'recipeId': 'nope', 'text': 'next'})[0] == 400


def test_when_the_ai_is_busy_simple_commands_still_work(api, gemini, settings):
    gemini(text='{"say": "x"}')
    settings.AI_RATE_LIMIT = 0
    data = voice(api, 'can I use ghee instead of oil')
    assert data['source'] == 'none' and data['say'].startswith('I can only do the simple commands right now.')


# ---------------------------------------------------------------- reading aloud in the cook's voice language
def test_hands_free_answers_in_the_voice_language_even_when_the_screen_is_in_english(api):
    said = voice(api, 'how much dal', voiceLang='te')['say']
    assert any('ఀ' <= c <= '౿' for c in said) and '3/4' in said, said
    assert voice(api, 'how much dal', voiceLang='en')['say'] == 'Use 3/4 cup toor dal or moong dal or masoor dal.'
    assert voice(api, 'how much dal', voiceLang='kn')['say'].startswith('Use 3/4 cup'), 'no AI: the built-in answer, in English'


def test_in_a_language_the_app_has_no_words_for_the_ai_answers_in_it(api, gemini):
    fake = gemini(text=json.dumps({'say': 'ಮುಕ್ಕಾಲು ಕಪ್ ತೊಗರಿ ಬೇಳೆ.', 'action': None}))
    data = voice(api, 'how much dal', voiceLang='kn')
    assert data == {'say': 'ಮುಕ್ಕಾಲು ಕಪ್ ತೊಗರಿ ಬೇಳೆ.', 'action': None, 'actions': [], 'offer': None, 'source': 'ai'}
    assert 'read aloud in Kannada' in fake.calls[0]['config'].system_instruction


def test_the_steps_are_translated_once_for_reading_aloud(api, gemini):
    from django.core.cache import cache
    cache.clear()
    steps = [f'ಹಂತದ ಪಠ್ಯ {k}' for k in range(1, 7)]  # dal tadka has 6 steps
    fake = gemini(text=json.dumps({'step': 'ಹಂತ', 'steps': ['1. ' + steps[0], *steps[1:]]}))
    status, data = api.post_json('cook/steps', {**DAL, 'lang': 'kn'})
    assert status == 200 and data == {'lang': 'kn', 'step': 'ಹಂತ', 'steps': steps}, 'the numbering it added is taken off'
    told = fake.calls[0]
    assert 'into Kannada' in told['config'].system_instruction and '3. Heat ghee or oil.' in told['contents'][0]
    assert api.post_json('cook/steps', {**DAL, 'lang': 'kn'}) == (200, data) and len(fake.calls) == 1, 'the same steps are kept, not asked again'
    assert api.post_json('cook/steps', {**DAL, 'lang': 'en'})[0] == 400
    assert api.post_json('cook/steps', {**DAL, 'lang': 'xx'})[0] == 400


def test_a_translation_that_lost_a_step_is_not_used(api, gemini):
    from django.core.cache import cache
    cache.clear()
    gemini(text=json.dumps({'step': 'ಹಂತ', 'steps': ['only one']}))
    assert api.post_json('cook/steps', {**DAL, 'lang': 'kn'})[0] == 502


def test_translating_steps_needs_the_ai(api):
    from django.core.cache import cache
    cache.clear()
    assert api.post_json('cook/steps', {**DAL, 'lang': 'ml'})[0] == 503


# ---------------------------------------------------------------- the camera check
def test_camera_check_needs_the_ai(api):
    status, data = api.post_json('cook/check', {**DAL, **PHOTO, 'step': 3})
    assert status == 503


def test_camera_check_says_what_it_sees(api, gemini):
    fake = gemini(text=json.dumps({'verdict': 'not_yet', 'say': 'Light golden at the edges. Keep frying on medium.', 'minutes': 2.4, 'heat': 'same'}))
    status, data = api.post_json('cook/check', {**DAL, **PHOTO, 'step': 3, 'elapsed': 200})
    assert status == 200 and data == {'verdict': 'not_yet', 'label': 'Not yet', 'say': 'Light golden at the edges. Keep frying on medium.',
                                      'minutes': 2, 'heat': 'same'}
    call = fake.calls[0]
    assert call['contents'][0].inline_data.data == b'hello', 'the photo goes to the AI'
    assert 'They are on step 4: "Add onion and cook until golden' in call['config'].system_instruction and 'about 3 minutes' in call['config'].system_instruction


def test_camera_check_never_promises_meat_is_safe(api, gemini):
    gemini(text='{"verdict": "ready", "say": "Nicely browned, take it off the heat.", "minutes": 3}')
    _, data = api.post_json('cook/check', {'recipeId': NONVEG, **PHOTO, 'step': 0})
    assert data['verdict'] == 'ready' and data['say'].endswith(cooking.MEAT_CHECK) and data['minutes'] is None


def test_camera_check_answers_are_checked(api, gemini):
    gemini(text='{"verdict": "perfect!!", "say": "", "heat": "nuclear"}')
    _, data = api.post_json('cook/check', {**DAL, **PHOTO})
    assert data['verdict'] == 'unclear' and data['heat'] is None and 'closer, with more light' in data['say']
    assert api.post_json('cook/check', {**DAL, 'image': '<html>', 'mediaType': 'text/html'})[0] == 400
    assert api.post_json('cook/check', {**PHOTO})[0] == 400, 'which recipe?'
