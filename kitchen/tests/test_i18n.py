"""Tests for Hindi, Telugu and Tamil: the word files, what the server says back, and typing item names in them."""
import json
import re

import pytest

from kitchen import cooking, engine, i18n

SCRIPT = {'hi': (0x0900, 0x097F), 'te': (0x0C00, 0x0C7F), 'ta': (0x0B80, 0x0BFF)}
WORDS = {lang: i18n.words(lang) for lang in i18n.LANGS}
PLACEHOLDER = re.compile(r'\{(\w+)\}')


def in_script(text, lang):
    lo, hi = SCRIPT[lang]
    return any(lo <= ord(c) <= hi for c in text)


def test_the_three_languages_have_the_same_words():
    assert WORDS['hi'] and set(WORDS['hi']) == set(WORDS['te']) == set(WORDS['ta'])


@pytest.mark.parametrize('lang', i18n.LANGS)
def test_translations_keep_placeholders_and_bold_and_use_their_script(lang):
    for key, out in WORDS[lang].items():
        if not key.startswith(('r:', 'i:')):
            assert sorted(PLACEHOLDER.findall(out)) == sorted(PLACEHOLDER.findall(key)), (lang, key, out)
            assert out.count('<b>') == key.count('<b>') and out.count('</b>') == key.count('</b>'), (lang, key, out)
        others = [o for o in SCRIPT if o != lang]
        assert not any(in_script(out, o) for o in others), (lang, key, out)
        assert in_script(out, lang) or out == key, (lang, key, out)


def recipe_texts():
    for r in engine.ALL_RECIPES:
        yield f"r:{r['id']}"
        yield from (s['text'] for s in r['steps'])
        yield from (it['qty'] for it in r['ingredients'] if re.search('[A-Za-z]', it.get('qty') or ''))
        yield from (r[note] for note in ('prep', 'safety', 'tip') if r.get(note))


def test_every_built_in_recipe_ingredient_and_fix_is_translated():
    needed = set(recipe_texts()) | {f"i:{ing['id']}" for ing in engine.INGREDIENTS}
    for fix in engine.RESCUES:
        needed.update(x for x in [fix['title'], *fix['fixes'], fix.get('myth'), fix.get('safety')] if x)
    missing = sorted(needed - set(WORDS['hi']))
    assert not missing, missing[:10]


def voice(api, text, lang, step=0):
    status, data = api.post_json('cook/voice', {'recipeId': 'dal_tadka', 'step': step, 'text': text}, HTTP_X_BALLAVA_LANG=lang)
    assert status == 200, data
    return data['say']


@pytest.mark.django_db
def test_hands_free_answers_in_the_app_language(api):
    hi = WORDS['hi']
    recipe = next(r for r in engine.ALL_RECIPES if r['id'] == 'dal_tadka')
    step2 = hi[recipe['steps'][1]['text']]
    assert voice(api, "what's next", 'hi') == f'अगला स्टेप 2: {step2}'
    assert voice(api, 'how many steps left', 'te', step=4) == 'మీరు 6లో దశ 5 వద్ద ఉన్నారు. ఇంకా 1 మిగిలాయి.'
    amount = voice(api, 'how much dal', 'ta')
    assert in_script(amount, 'ta') and '3/4' in amount and not re.search('[A-Za-z]', amount), amount
    assert voice(api, 'can I use ghee instead of oil', 'hi') == hi[cooking.NOT_UNDERSTOOD]
    assert voice(api, "what's next", 'en').startswith('Next is step 2:'), 'English is unchanged'


@pytest.mark.django_db
def test_errors_come_back_in_the_app_language(api):
    r = api.post('/api/parse', data='{not json', content_type='application/json', HTTP_X_BALLAVA_LANG='te')
    assert r.status_code == 400 and r.json()['error'] == WORDS['te']['Invalid JSON']
    r = api.post('/api/parse', data='{not json', content_type='application/json', HTTP_X_BALLAVA_LANG='fr')
    assert r.json()['error'] == 'Invalid JSON', 'a language we do not have stays English'
    assert i18n.current() == 'en', 'the next request starts in English again'


def test_spoken_language_for_the_ai():
    token = i18n.use('ta')
    try:
        assert i18n.spoken_language() == 'Tamil' and i18n.t('Ready') == WORDS['ta']['Ready']
        assert i18n.text('A step an admin just wrote') == 'A step an admin just wrote', 'new text stays English, not stale'
    finally:
        i18n.done(token)
    assert i18n.spoken_language() == ''


@pytest.mark.parametrize('text, found', [
    ('2 टमाटर, प्याज़ और चावल', ['tomato', 'onion', 'rice']),
    ('प्याज, गेहूं का आटा', ['onion', 'atta']),  # typed without the nukta, and with ं for ँ
    ('ఉల్లిపాయ, టమాటా మరియు కంది పప్పు', ['onion', 'tomato', 'toor_dal']),
    ('வெங்காயம், தக்காளி மற்றும் தேங்காய்', ['onion', 'tomato', 'coconut']),
    ('इडली बैटर', ['dosa_batter']),
])
def test_items_can_be_typed_in_hindi_telugu_and_tamil(text, found):
    parsed = engine.parse_ingredients(text)
    assert sorted(parsed['found']) == sorted(found) and parsed['unknown'] == [], parsed


def test_new_items_in_indian_scripts_keep_their_vowel_signs():
    assert engine.split_items('टमाटर और कोहलरबी') == ['टमाटर', 'कोहलरबी']
    assert engine._food_name('200g कोहलरबी') == 'कोहलरबी'
    assert engine.item_id('कोहलरबी') == 'कोहलरबी'


def test_word_files_are_valid_json_for_the_phone():
    for lang in i18n.LANGS:
        path = i18n.FOLDER / f'{lang}.json'
        assert json.loads(path.read_text(encoding='utf-8')) == WORDS[lang]
