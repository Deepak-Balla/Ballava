"""Help while cooking (Cook mode), beyond the instant voice commands the phone understands by itself.

- Hands-free questions in plain words: "how much dal?", "when do the tomatoes go in?", "what's next?", "can I use ghee
  instead?". Built-in answers come first (instant, and they work without AI). Anything else goes to the AI when it's
  on, which answers for this recipe and step, and can also ask the app to do something (next step, a timer...).
- The camera check: a photo of the pan, and whether it's done yet. Needs the AI.

The AI only ever suggests an action. It's checked here (a known kind, a real step, a sensible timer) before the phone
sees it, and the phone checks it again before doing it.
"""
import re

from . import dishnames, engine, i18n, planner
from .security import ApiError

ACTIONS = ('next', 'back', 'goto', 'repeat', 'timer', 'stop_timers', 'whistle', 'whistle_target', 'listen_whistles', 'finish', 'check',
           'quiet', 'slower', 'faster')
VERDICTS = {'not_yet': 'Not yet', 'almost': 'Almost there', 'ready': 'Ready', 'overdone': 'Overdone', 'unclear': "Can't tell"}
HEAT = ('lower', 'same', 'higher', 'off')
NOT_UNDERSTOOD = "Sorry, I didn't catch that. Could you say it another way?"


# ---------------------------------------------------------------- the recipe being cooked
def _text(value, most):
    return str(value or '').strip()[:most]


def _number(value, low, high):
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return n if low <= n <= high else None


def recipe_for(body, extra=None):
    """The recipe on the Cook screen: from the recipe book by id, or the AI recipe the phone sent with it."""
    rid = _text(body.get('recipeId'), 60)
    found = planner.lookup(rid, extra) if rid else None
    if found:
        return found
    raw = body.get('recipe')
    if not isinstance(raw, dict) or not isinstance(raw.get('steps'), list) or not raw['steps']:
        raise ApiError(400, 'Which recipe are you cooking?')
    lines = []
    for it in raw.get('ingredients') if isinstance(raw.get('ingredients'), list) else []:
        if isinstance(it, dict):
            options = [_text(o, 40) for o in it.get('options', []) if isinstance(o, str)][:4] if isinstance(it.get('options'), list) else []
            lines.append({'options': options, 'qty': _text(it.get('qty'), 40), 'optional': bool(it.get('optional')), 'custom': _text(it.get('custom'), 60)})
    steps = [{'text': _text(s.get('text'), 500), 'minutes': _number(s.get('minutes'), 0, 600), 'whistles': _number(s.get('whistles'), 0, 20)}
             for s in raw['steps'][:40] if isinstance(s, dict) and s.get('text')]
    if not steps:
        raise ApiError(400, 'Which recipe are you cooking?')
    return {'id': rid, 'name': _text(raw.get('name'), 80) or 'this dish', 'diet': raw.get('diet') if raw.get('diet') in ('veg', 'egg', 'nonveg') else 'veg',
            'ingredients': lines[:40], 'steps': steps}


def step_index(body, recipe):
    try:
        i = int(body.get('step') or 0)
    except (TypeError, ValueError):
        i = 0
    return max(0, min(len(recipe['steps']) - 1, i))


def line_name(it):
    return it.get('custom') or i18n.t(' or ').join(engine.name_of(o) for o in it['options'])


def spoken_amount(it):
    """'1, chopped' + Tomato -> '1 tomato, chopped': how a person says it. In Hindi, Telugu or Tamil: 'टमाटर: 1, कटा हुआ'."""
    qty, name = str(it.get('qty') or '').strip(), line_name(it).lower()
    if i18n.current() != 'en':
        return f'{line_name(it)}: {i18n.text(qty)}' if qty else line_name(it)
    amount, _, how = qty.partition(',')
    return ' '.join(x for x in (amount.strip(), name) if x) + (f', {how.strip()}' if how.strip() else '')


def _say(text, action=None):
    return {'say': text, 'action': action}


def _names(id_):
    """Every way a step might mention an ingredient: its name, id and other names."""
    ing = engine.BY_ID.get(id_) or {}
    return {engine.normalize(n) for n in [id_.replace('_', ' '), ing.get('name', ''), *ing.get('aliases', [])] if n and len(n) > 2}


def _mentions(step_text, ids):
    text = ' ' + engine.normalize(step_text) + ' '
    return any(f' {n} ' in text or f' {n}s ' in text for i in ids for n in _names(i))


# ---------------------------------------------------------------- hands-free: built-in answers
# What people ask, in English, Hinglish, Hindi, Telugu and Tamil. With the app in Hindi, Telugu or Tamil, speech recognition
# writes what it hears in that script, English words included ('स्टेप', 'స్టెప్', 'ஸ்டெப்').
ASK_NEXT = re.compile(r"what'?s? (is )?(the )?next|what comes (next|after)|next step (kya|what)|aage kya|then what|"
                      r'आगे क्या|अगला क्या|अगले स्टेप में क्या|इसके बाद क्या|उसके बाद क्या|फिर क्या|'
                      r'తరువాత ఏ|తర్వాత ఏ|తరువాతి (?:స్టెప్|దశ) ఏ|నెక్స్ట్ ఏ|'
                      r'அடுத்து என்ன|அடுத்தது என்ன|அடுத்த (?:ஸ்டெப்|படி) என்ன|அப்புறம் என்ன|பிறகு என்ன|நெக்ஸ்ட் என்ன')
ASK_STEPS_LEFT = re.compile(r'how many (more )?steps|steps (are )?left|kitne steps?|कितने (?:स्टेप|चरण)|ఎన్ని (?:స్టెప్|దశ)|எத்தனை (?:ஸ்டெப்|படி)')
ASK_AMOUNT = re.compile(r'how much|how many|kitna|kitni|kitne|quantity|amount|measure|कितना|कितनी|कितने|मात्रा|'
                        r'ఎంత|ఎన్ని|మోతాదు|కొలత|எவ்வளவு|எவ்ளோ|எத்தனை|அளவு')
ABOUT_TIME = re.compile(r'\b(time|minutes?|whistles?|steps?|long)\b|समय|टाइम|मिनट|देर|सीटी|स्टेप|'
                        r'సమయం|టైం|టైమ్|నిమిష|సేపు|విజిల్|స్టెప్| దశ|நேரம்|நிமிட|விசில்|ஸ்டெப்| படி|டைம்')
ASK_WHEN = re.compile(r'\bwhen\b|which step|what step|\bkab\b|where do|कब|किस स्टेप|ఎప్పుడు|ఏ స్టెప్|ఏ దశ|எப்போது|எப்ப|எந்த ஸ்டெப்|எந்தப் படி|எந்த படி')
ASK_INGREDIENTS = re.compile(r'\b(ingredients?|what do i need|what all|saamaan|samaan|kya kya chahiye)\b|सामग्री|सामान|क्या क्या|इंग्रीडिएंट|'
                             r'పదార్థాలు|కావలసిన|కావాల్సిన|ఏమేమి|ఇంగ్రీడియంట్|பொருட்கள்|தேவையான|என்னென்ன|இங்க்ரீடியண்ட்')
ASK_HOW_LONG = re.compile(r'how long|kitni der|kitna time|how many minutes|कितनी देर|कितना समय|कितना टाइम|कितने मिनट|'
                          r'ఎంతసేపు|ఎంత సేపు|ఎంత సమయం|ఎంత టైం|ఎన్ని నిమిషా|எவ்வளவு நேரம்|எவ்ளோ நேரம்|எத்தனை நிமிட')
LEFT = re.compile(r'\b(left|remaining|baaki|bacha)\b|बाकी|बचा|बची|మిగిలి|மீதி')
ASK_NOW = re.compile(r"what (step|do i do|should i do|to do now|now)|which step am i|where am i|what am i (on|doing)|current step|"
                     r'अभी क्या|अब क्या|कौन सा स्टेप|कौनसा स्टेप|ఇప్పుడు ఏ|ఏ స్టెప్లో|ఏ స్టెప్ లో|ఏ దశలో|'
                     r'இப்போ என்ன|இப்போது என்ன|எந்த ஸ்டெப்ல|எந்த ஸ்டெப்பில்|எந்தப் படியில்|எந்த படியில')
ASK_PREVIOUS = re.compile(r'what was (the )?(previous|last|earlier) step|previous step (kya|what)|pichla step kya|'
                          r'पिछला स्टेप क्या|पिछले स्टेप में क्या|पहले क्या था|(?:ముందు|మునుపటి|ముందటి) (?:స్టెప్|దశ) ఏ|'
                          r'முந்தைய (?:ஸ்டெப்|படி) என்ன|முன்னாடி என்ன')
ASK_HEAT = re.compile(r'\b(flame|heat|aanch|anch|gas|stove)\b|आंच|आँच|गैस|फ्लेम|మంట|స్టవ్|సెగ|ఫ్లేమ్|தீ|அடுப்பு|ஸ்டவ்|ஃப்ளேம்')
HEAT_IN_STEP = re.compile(r'\b(?:on|over|at)\s+(low|medium[- ]low|medium[- ]high|medium|high|full|gentle)\b|'
                          r'\b(low|medium[- ]low|medium[- ]high|medium|high|full|gentle)\s+(?:heat|flame)\b')
HEAT_WORDS = {'low': 'low', 'gentle': 'low', 'medium-low': 'medium-low', 'medium': 'medium', 'medium-high': 'medium-high', 'high': 'high', 'full': 'high'}
HEAT_SAY = {'low': 'Keep the heat low for this step.', 'medium-low': 'Keep the heat medium-low for this step.',
            'medium': 'Keep the heat medium for this step.', 'medium-high': 'Keep the heat medium-high for this step.',
            'high': 'Keep the heat high for this step.'}


STAPLES = ('salt', 'oil', 'water')


def _local_names(id_):
    """An ingredient's names in Hindi, Telugu and Tamil ('तूर दाल', 'కందిపప్పు', 'துவரம் பருப்பு')."""
    return [n for n in (i18n.words(lang).get(f'i:{id_}') for lang in i18n.LANGS) if n]


def _lines_named(t, lines):
    """The recipe's ingredient lines a question names, and the ingredients it names. Besides the full names, a short one counts
    for a line of this recipe: 'दाल' for तूर दाल, 'పప్పు' for కందిపప్పు, 'பருப்பு' for துவரம் பருப்பு."""
    mentioned = engine.parse_ingredients(t)['found']
    named = [it for it in lines if set(mentioned) & set(it['options'])]
    if not named:
        said = [w for w in dishnames.words(t) if len(w) >= 3 and re.search(rf'[{engine.INDIC}]', w)]
        named = [it for it in lines if any(n == w or n.endswith(w) for o in it['options'] for n in _local_names(o) for w in said)]
    return mentioned, named


def builtin_reply(text, recipe, i):
    """An answer to a cooking question about this recipe, without AI. None when it needs more thought (the AI).
    Asked in English, Hinglish, Hindi, Telugu or Tamil; spoken in the app's language."""
    tr, step_text = i18n.t, lambda k: i18n.text(steps[k]['text'])
    t = ' ' + re.sub('[\u200c\u200d]', '', str(text)).lower().strip() + ' '  # no invisible joiners ('స్టెప్\u200cలో')
    steps, lines = recipe['steps'], recipe['ingredients']
    n = len(steps)
    mentioned, named = _lines_named(t, lines)
    asks_amount = ASK_AMOUNT.search(t) and not ABOUT_TIME.search(t)

    if ASK_PREVIOUS.search(t):
        if i == 0:
            return _say(tr('This is the first step.') + ' ' + step_text(0))
        return _say(tr('Step {n} was: {text}', n=i, text=step_text(i - 1)))
    if ASK_NEXT.search(t):
        if i + 1 >= n:
            return _say(tr('This is the last step. Say done when you finish.'))
        return _say(tr('Next is step {n}: {text}', n=i + 2, text=step_text(i + 1)))
    if ASK_STEPS_LEFT.search(t):
        left = n - i - 1
        return _say(tr("You're on step {n} of {count}.", n=i + 1, count=n) + ' ' + (tr('This is the last one.') if not left else tr('{n} more to go.', n=left)))
    if asks_amount and named:
        it = named[0]
        return _say(tr('Use {amount}.', amount=spoken_amount(it)) + (' ' + tr('It is optional.') if it.get('optional') else ''))
    # Salt, oil and water aren't in the ingredient lists (every kitchen has them), but the steps say when they go in.
    staple = [m for m in mentioned if m in STAPLES][:1]
    at_step = lambda ids: [k for k, s in enumerate(steps) if _mentions(s['text'], ids)]  # noqa: E731
    if asks_amount and mentioned:
        if 'salt' in mentioned:
            return _say(tr('Salt to taste: add a little, taste, and add more if it needs it.'))
        at = at_step(set(mentioned[:2]))
        if at:
            return _say(tr('Step {n} says: {text}', n=at[0] + 1, text=step_text(at[0])))
        return _say(tr("This recipe doesn't use {items}.", items=', '.join(engine.name_of(m) for m in mentioned[:2])))
    if (named or staple) and ASK_WHEN.search(t):
        ids = {o for it in named for o in it['options']} or set(staple)
        name = line_name(named[0]) if named else engine.name_of(staple[0])
        at = at_step(ids)
        if not at:
            return None
        k = at[0]
        if k == i:
            return _say(tr('{name} goes in in this step: {text}', name=name, text=step_text(k)))
        return _say(tr('{name} goes in at step {n}: {text}', name=name, n=k + 1, text=step_text(k)) + ' ' + tr('Say step {n} to go there.', n=k + 1))
    if ASK_INGREDIENTS.search(t) and not named:
        need = [spoken_amount(it) for it in lines if not it.get('optional')][:12]
        extra = [line_name(it).lower() for it in lines if it.get('optional')][:6]
        if not need:
            return None
        return _say(tr('You need {items}.', items='; '.join(need)) + (' ' + tr('If you like: {items}.', items=', '.join(extra)) if extra else ''))
    if ASK_HOW_LONG.search(t) and not LEFT.search(t):
        step = steps[i]
        if step.get('minutes'):
            m = step['minutes']
            return _say(tr('About 1 minute for this step. Say timer to start one.') if m == 1 else tr('About {n} minutes for this step. Say timer to start one.', n=f'{m:g}'))
        if step.get('whistles'):
            w = step['whistles']
            return _say(tr('Cook for 1 whistle. Say whistle each time you hear one.') if w == 1 else tr('Cook for {n} whistles. Say whistle each time you hear one.', n=f'{w:g}'))
    if ASK_HEAT.search(t):
        m = HEAT_IN_STEP.search(steps[i]['text'].lower())
        if m:
            return _say(tr(HEAT_SAY[HEAT_WORDS[(m.group(1) or m.group(2)).replace(' ', '-')]]))
    if ASK_NOW.search(t) and not named:
        return _say(tr("You're on step {n} of {count}.", n=i + 1, count=n) + ' ' + step_text(i))
    return None


# ---------------------------------------------------------------- hands-free: what the AI is told, and what it may do
def _recipe_text(recipe, i):
    lines = '\n'.join(f"- {it.get('qty', '')} {line_name(it)}{' (optional)' if it.get('optional') else ''}".replace('-  ', '- ')
                      for it in recipe['ingredients'])
    steps = '\n'.join(f"{'>> ' if k == i else ''}Step {k + 1}: {s['text']}"
                      + (f" ({s['minutes']:g} min)" if s.get('minutes') else '') + (f" ({s['whistles']:g} whistles)" if s.get('whistles') else '')
                      for k, s in enumerate(recipe['steps']))
    return f"RECIPE: {recipe['name']} (diet: {recipe.get('diet', 'veg')})\nINGREDIENTS:\n{lines}\nSTEPS (>> marks the one they are on):\n{steps}"


def _minutes_on_step(body):
    secs = _number(body.get('elapsed'), 0, 6 * 3600)
    return f'They have been on this step for about {round(secs / 60)} minutes.' if secs and secs >= 60 else 'They just started this step.'


def _conversation(body):
    """What the cook and Chef said just before (from the phone, newest last), so a follow-up like "and how much of it?" makes sense."""
    said = body.get('history') if isinstance(body.get('history'), list) else []
    lines = [f"{'Cook' if h.get('who') == 'you' else 'You'}: {_text(h.get('text'), 300)}"
             for h in said[-6:] if isinstance(h, dict) and _text(h.get('text'), 300)]
    return '\nCONVERSATION SO FAR (oldest first):\n' + '\n'.join(lines) if lines else ''


def voice_context(recipe, i, body):
    timers = [t for t in body.get('timers', []) if isinstance(t, dict)][:5] if isinstance(body.get('timers'), list) else []
    running = '; '.join(f"{_text(t.get('label'), 30)}: {round((_number(t.get('left'), 0, 86400) or 0) / 60, 1)} min left" for t in timers) or 'none'
    w = body.get('whistles') if isinstance(body.get('whistles'), dict) else {}
    whistles = f"Whistles this step: {int(_number(w.get('count'), 0, 50) or 0)} of {int(_number(w.get('target'), 0, 50) or 0)}." if w.get('target') else ''
    # Said without "Chef" and not as a question: it may be talk in the kitchen, not meant for us.
    unsure = ('\nThey did not call you by name and it is not clearly a question or a request: answer only if it is about this cooking.'
              if body.get('maybe') is True else '')
    return (f"{_recipe_text(recipe, i)}\nThey are on step {i + 1} of {len(recipe['steps'])}. {_minutes_on_step(body)}\nTimers running: {running}. "
            f"{whistles}{_conversation(body)}{unsure}")


def clean_action(action, recipe):
    """An action the AI asked for, if it's one the app can do with sensible values. Otherwise None."""
    if not isinstance(action, dict) or action.get('type') not in ACTIONS:
        return None
    kind = action['type']
    if kind == 'goto':
        step = _number(action.get('step'), 1, len(recipe['steps']))
        return {'type': 'goto', 'step': int(step)} if step else None
    if kind == 'timer':
        secs = _number(action.get('seconds'), 5, 4 * 3600)
        return {'type': 'timer', 'seconds': int(secs), 'label': _text(action.get('label'), 30)} if secs else None
    if kind == 'whistle_target':
        count = _number(action.get('count'), 1, 15)
        return {'type': 'whistle_target', 'count': int(count)} if count else None
    return {'type': kind}


IGNORE = {'ignore': True, 'say': '', 'action': None, 'source': 'ai'}


def clean_voice_reply(data, recipe):
    """The AI's answer, with only actions the app can do. `actions` in order (`action` is the first, for older phones), and `offer`:
    one it suggests, done when the cook says yes (so only with something said, which asks)."""
    if not isinstance(data, dict) or data.get('ignore') is True:
        return dict(IGNORE)
    say = re.sub(r'[*#_`]+', '', _text(data.get('say'), 400))
    asked = data.get('actions') if isinstance(data.get('actions'), list) else [data.get('action')]
    actions = [a for a in (clean_action(x, recipe) for x in asked[:3]) if a]
    offer = clean_action(data.get('offer'), recipe) if say else None
    if not say and not actions:
        return dict(IGNORE)
    return {'say': say, 'action': actions[0] if actions else None, 'actions': actions, 'offer': offer, 'source': 'ai'}


# ---------------------------------------------------------------- the camera check
def check_context(recipe, i, body):
    step = recipe['steps'][i]
    goal = (f" The step says about {step['minutes']:g} minutes." if step.get('minutes') else '')
    return (f"{_recipe_text(recipe, i)}\nThey are on step {i + 1}: \"{step['text']}\".{goal} {_minutes_on_step(body)}\n"
            f"Look at the photo and judge this step.")


MEAT_CHECK = 'Before serving, check inside: no pink, and the juices run clear.'


def clean_check(data, recipe):
    verdict = data.get('verdict') if isinstance(data, dict) and data.get('verdict') in VERDICTS else 'unclear'
    say = re.sub(r'[*#_`]+', '', _text((data or {}).get('say') if isinstance(data, dict) else '', 300))
    if not say:
        say = i18n.t("I can't tell from this photo. Try again closer, with more light and less steam.") if verdict == 'unclear' else i18n.t(VERDICTS[verdict]) + '.'
    minutes = _number((data or {}).get('minutes') if isinstance(data, dict) else None, 0.5, 60)
    heat = data.get('heat') if isinstance(data, dict) and data.get('heat') in HEAT else None
    # A photo can't show that meat or eggs are cooked through: always say how to make sure.
    if recipe.get('diet') in ('nonveg', 'egg') and verdict == 'ready' and 'pink' not in say.lower():
        say = f'{say} {i18n.t(MEAT_CHECK)}'
    return {'verdict': verdict, 'label': i18n.t(VERDICTS[verdict]), 'say': say,
            'minutes': max(1, round(minutes)) if minutes and verdict in ('not_yet', 'almost') else None, 'heat': heat}
