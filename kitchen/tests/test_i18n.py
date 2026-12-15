"""Tests for Hindi, Telugu and Tamil: the word files, what the server says back, and typing item names in them."""
import json
import re
from pathlib import Path

import pytest

from kitchen import cooking, engine, i18n

SCRIPT = {code: letters for code, (_, _, letters) in i18n.WRITTEN.items()}
WORDS = {lang: i18n.words(lang) for lang in i18n.LANGS}
PLACEHOLDER = re.compile(r'\{(\w+)\}')
ROOT = Path(__file__).resolve().parents[2]
HELP = re.search(r"export const HELP = '(.+)';", (ROOT / 'src' / 'handsfree.js').read_text(encoding='utf-8')).group(1)  # what 'help' says


def in_script(text, lang):
    lo, hi = SCRIPT[lang]
    return any(lo <= ord(c) <= hi for c in text)


def test_every_language_has_the_same_words():
    assert {'hi', 'te', 'ta'} <= set(i18n.LANGS) and WORDS['hi']
    for lang in i18n.LANGS:
        assert set(WORDS[lang]) == set(WORDS['hi']), (lang, sorted(set(WORDS['hi']) ^ set(WORDS[lang]))[:10])


@pytest.mark.parametrize('lang', i18n.LANGS)
def test_translations_keep_placeholders_and_bold_and_use_their_script(lang):
    for key, out in WORDS[lang].items():
        if not key.startswith(('r:', 'i:')):
            assert sorted(PLACEHOLDER.findall(out)) == sorted(PLACEHOLDER.findall(key)), (lang, key, out)
            assert out.count('<b>') == key.count('<b>') and out.count('</b>') == key.count('</b>'), (lang, key, out)
        others = [o for o in SCRIPT if SCRIPT[o] != SCRIPT[lang]]  # Marathi and Hindi share Devanagari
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
@pytest.mark.parametrize('lang, nxt, left, amount, when, how_long, now, before', [
    ('hi', 'आगे क्या है', 'कितने स्टेप बाकी हैं', 'दाल कितनी डालूं', 'टमाटर कब डालना है', 'कितनी देर पकाना है', 'अब क्या करना है', 'पिछला स्टेप क्या था'),
    ('te', 'తరువాత ఏమిటి', 'ఎన్ని దశలు ఉన్నాయి', 'పప్పు ఎంత వేయాలి', 'టమాటా ఎప్పుడు వేయాలి', 'ఎంతసేపు ఉడికించాలి', 'ఇప్పుడు ఏం చేయాలి', 'ముందు దశ ఏమిటి'),
    ('ta', 'அடுத்து என்ன', 'எத்தனை படிகள் இருக்கு', 'பருப்பு எவ்வளவு போடணும்', 'தக்காளி எப்போது போடணும்', 'எவ்வளவு நேரம் வேகவைக்கணும்',
     'இப்போ என்ன செய்யணும்', 'முந்தைய படி என்ன'),
])
def test_hands_free_questions_in_hindi_telugu_and_tamil(api, lang, nxt, left, amount, when, how_long, now, before):
    """Asked in the language the app is in (speech recognition writes it in that script), answered from the recipe in it."""
    w = WORDS[lang]
    recipe = next(r for r in engine.ALL_RECIPES if r['id'] == 'dal_tadka')
    step = lambda k: w[recipe['steps'][k]['text']]  # noqa: E731
    assert voice(api, nxt, lang) == w['Next is step {n}: {text}'].format(n=2, text=step(1))
    assert voice(api, left, lang, step=4) == w["You're on step {n} of {count}."].format(n=5, count=6) + ' ' + w['{n} more to go.'].format(n=1)
    said = voice(api, amount, lang)  # 'दाल', 'పప్పు', 'பருப்பு': a short name for this recipe's toor dal
    assert w['i:toor_dal'] in said and '3/4' in said, said
    assert voice(api, when, lang).startswith(w['{name} goes in at step {n}: {text}'].split('{n}')[0].format(name=w['i:tomato']))
    assert voice(api, how_long, lang, step=3) == w['About {n} minutes for this step. Say timer to start one.'].format(n=5)
    assert voice(api, now, lang, step=1) == w["You're on step {n} of {count}."].format(n=2, count=6) + ' ' + step(1)
    assert voice(api, before, lang, step=2) == w['Step {n} was: {text}'].format(n=2, text=step(1))


@pytest.mark.django_db
def test_hands_free_knows_salt_water_and_the_heat(api):
    """Salt and water are never in the ingredient list, but cooks ask about them; and 'what flame?' is in many steps."""
    assert voice(api, 'how much salt', 'en') == 'Salt to taste: add a little, taste, and add more if it needs it.'
    assert voice(api, 'नमक कितना डालूं', 'hi') == WORDS['hi']['Salt to taste: add a little, taste, and add more if it needs it.']
    assert voice(api, 'how much water', 'en').startswith('Step 1 says: Rinse the dal')
    assert voice(api, 'how much paneer', 'en') == "This recipe doesn't use Paneer."
    poha = next(r for r in engine.ALL_RECIPES if r['id'] == 'kanda_poha')
    low = next(k for k, s in enumerate(poha['steps']) if ' on low' in s['text'].lower())
    for text, lang in [('what flame', 'en'), ('आंच कितनी रखूं', 'hi'), ('మంట ఎంత ఉండాలి', 'te'), ('தீ எவ்வளவு வைக்கணும்', 'ta')]:
        status, data = api.post_json('cook/voice', {'recipeId': 'kanda_poha', 'step': low, 'text': text}, HTTP_X_BALLAVA_LANG=lang)
        assert data['say'] == (WORDS[lang] if lang != 'en' else {}).get('Keep the heat low for this step.', 'Keep the heat low for this step.'), data


def test_the_phone_understands_everyday_words_in_each_language():
    """Said briefly, 'अगला', 'ఐదు నిమిషాల టైమర్' or 'விசில் எண்ணு' happen at once, on the phone. And a plain yes or no ('సరే', 'அப்புறம்')
    answers what Chef just offered ("Shall I start a timer?"). Checked by running the phone's own code (src/handsfree.js) in Node."""
    import shutil
    import subprocess
    node = shutil.which('node')
    if not node:
        pytest.skip('Node.js is not installed')
    said = {
        'hi': ['अगला', 'पीछे', 'स्टेप 3', 'फिर से', '5 मिनट का टाइमर', 'टाइमर बंद करो', 'सीटी', 'सीटी गिनो', 'हो गया क्या', 'धीरे', 'खत्म', 'मदद'],
        'te': ['తరువాత', 'వెనక్కి', 'దశ 3', 'మళ్ళీ', 'ఐదు నిమిషాల టైమర్', 'టైమర్ ఆపు', 'విజిల్', 'విజిల్స్ లెక్కపెట్టు', 'అయిందా', 'నెమ్మదిగా',
               'అయిపోయింది', 'సహాయం'],
        'ta': ['அடுத்து', 'பின்னால்', 'படி 3', 'மீண்டும்', 'ஐந்து நிமிட டைமர்', 'டைமர் நிறுத்து', 'விசில்', 'விசில் எண்ணு', 'ஆச்சா', 'மெதுவா',
               'முடிஞ்சுது', 'உதவி'],
    }
    expected = ['next', 'back', 'goto', 'repeat', 'timer', 'stop_timers', 'whistle', 'listen_whistles', 'check', 'slower', 'finish', 'help']
    replies = {'en': ['yes', 'yes please', 'okay chef', 'sure, go ahead', 'no', 'no thanks', 'not now', 'yes and go to step 4', 'next'],
               'hi': ['हाँ', 'हाँ जी, कर दो', 'ठीक है', 'नहीं', 'अभी नहीं', 'नो', 'अगला'],
               'te': ['సరే', 'అవును', 'ఓకే', 'వద్దు', 'ఇప్పుడు కాదు', 'నో', 'తరువాత'],
               'ta': ['சரி', 'ஆமா', 'ஓகே', 'வேண்டாம்', 'இல்ல', 'நோ', 'அடுத்து']}
    answers = {'en': ['yes', 'yes', 'yes', 'yes', 'no', 'no', 'no', None, None], 'hi': ['yes', 'yes', 'yes', 'no', 'no', 'no', None],
               'te': ['yes', 'yes', 'yes', 'no', 'no', 'no', None], 'ta': ['yes', 'yes', 'yes', 'no', 'no', 'no', None]}
    script = ("import { understand, answerTo } from './src/handsfree.js';"
              "const s = { i: 1, n: 6, step: { minutes: 5 }, last: false, timersRunning: true };"
              "const [said, replies] = JSON.parse(process.argv[1]);"
              "const each = (o, f) => Object.fromEntries(Object.entries(o).map(([l, ps]) => [l, ps.map(f)]));"
              "console.log(JSON.stringify([each(said, p => understand(p, s)?.action?.type || null), each(replies, answerTo)]));")
    out = subprocess.run([node, '--input-type=module', '-e', script, json.dumps([said, replies], ensure_ascii=False)], cwd=ROOT,
                         capture_output=True, text=True, encoding='utf-8', timeout=60)
    assert out.returncode == 0, out.stderr
    got, answered = json.loads(out.stdout)
    for lang in said:
        assert got[lang] == expected, (lang, list(zip(said[lang], got[lang])))
    for lang in replies:
        assert answered[lang] == answers[lang], (lang, list(zip(replies[lang], answered[lang])))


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


def test_translate_app_writes_a_new_language_checked_and_in_steps(tmp_path, monkeypatch):
    """manage.py translate_app kn: the AI translates in batches; answers that lose a {placeholder} or <b> or aren't in Kannada
    letters are not used, progress is kept, and the file is written only when every text is done."""
    from django.core.management import call_command
    from django.core.management.base import CommandError
    words = {'Hello, {name}!': 'नमस्ते, {name}!', '<b>{dish}</b> today': 'आज <b>{dish}</b>', 'r:dal_tadka': 'दाल तड़का', 'i:toor_dal': 'तूर दाल'}
    (tmp_path / 'hi.json').write_text(json.dumps(words, ensure_ascii=False), encoding='utf-8')
    monkeypatch.setattr(i18n, 'FOLDER', tmp_path)
    monkeypatch.setenv('ANTHROPIC_API_KEY', 'test-key')
    asked, bad = [], {'on': True}

    def fake_ai(system, text, **kw):
        asked.append(json.loads(text))
        out = {n: 'ಕನ್ನಡ ' + english for n, english in json.loads(text).items()}
        if bad['on']:  # the first time, one answer loses its placeholder
            out = {n: (v.replace('{name}', '') if '{name}' in v else v) for n, v in out.items()}
        return json.dumps(out, ensure_ascii=False)
    monkeypatch.setattr('kitchen.ai.call_ai', fake_ai)
    with pytest.raises(CommandError):
        call_command('translate_app', 'hi', yes=True)
    call_command('translate_app', 'kn', yes=True, batch=3)
    assert sorted(asked[0].values()) == ['<b>{dish}</b> today', 'Dal Tadka', 'Hello, {name}!'] and len(asked) == 2
    assert not (tmp_path / 'kn.json').exists() and (tmp_path / 'kn.json.partial').exists(), 'not finished: one answer was not used'
    bad['on'] = False
    call_command('translate_app', 'kn', yes=True)
    assert asked[-1] == {'1': 'Hello, {name}!'}, 'only what was left'
    done = json.loads((tmp_path / 'kn.json').read_text(encoding='utf-8'))
    assert done == {'Hello, {name}!': 'ಕನ್ನಡ Hello, {name}!', '<b>{dish}</b> today': 'ಕನ್ನಡ <b>{dish}</b> today',
                    'r:dal_tadka': 'ಕನ್ನಡ Dal Tadka', 'i:toor_dal': 'ಕನ್ನಡ Toor dal'}
    assert not (tmp_path / 'kn.json.partial').exists()
