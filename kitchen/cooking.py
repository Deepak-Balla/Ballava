"""Help while cooking (Cook mode), beyond the instant voice commands the phone understands by itself.

- Hands-free questions in plain words: "how much dal?", "when do the tomatoes go in?", "what's next?", "can I use ghee
  instead?". Built-in answers come first (instant, and they work without AI). Anything else goes to the AI when it's
  on, which answers for this recipe and step, and can also ask the app to do something (next step, a timer...).
- The camera check: a photo of the pan, and whether it's done yet. Needs the AI.

The AI only ever suggests an action. It's checked here (a known kind, a real step, a sensible timer) before the phone
sees it, and the phone checks it again before doing it.
"""
import re

from . import engine, i18n, planner
from .security import ApiError

ACTIONS = ('next', 'back', 'goto', 'repeat', 'timer', 'stop_timers', 'whistle', 'finish', 'check')
VERDICTS = {'not_yet': 'Not yet', 'almost': 'Almost there', 'ready': 'Ready', 'overdone': 'Overdone', 'unclear': "Can't tell"}
HEAT = ('lower', 'same', 'higher', 'off')
NOT_UNDERSTOOD = "Sorry, I didn't get that. Say help to hear what I understand."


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
def builtin_reply(text, recipe, i):
    """An answer to a cooking question about this recipe, without AI. None when it needs more thought (the AI).
    Spoken in the app's language (the questions themselves are English or Hinglish, like the voice commands)."""
    tr, step_text = i18n.t, lambda k: i18n.text(steps[k]['text'])
    t = ' ' + str(text).lower().strip() + ' '
    steps, lines = recipe['steps'], recipe['ingredients']
    n = len(steps)
    mentioned = engine.parse_ingredients(t)['found']
    named = [it for it in lines if set(mentioned) & set(it['options'])]
    asks_amount = re.search(r'how much|how many|kitna|kitni|kitne|quantity|amount|measure', t) and not re.search(r'\b(time|minutes?|whistles?|steps?)\b', t)

    if re.search(r"what'?s? (is )?(the )?next|what comes (next|after)|next step (kya|what)|aage kya|then what", t):
        if i + 1 >= n:
            return _say(tr('This is the last step. Say done when you finish.'))
        return _say(tr('Next is step {n}: {text}', n=i + 2, text=step_text(i + 1)))
    if re.search(r'how many (more )?steps|steps (are )?left|kitne steps?', t):
        left = n - i - 1
        return _say(tr("You're on step {n} of {count}.", n=i + 1, count=n) + ' ' + (tr('This is the last one.') if not left else tr('{n} more to go.', n=left)))
    if asks_amount and named:
        it = named[0]
        return _say(tr('Use {amount}.', amount=spoken_amount(it)) + (' ' + tr('It is optional.') if it.get('optional') else ''))
    if asks_amount and mentioned:
        return _say(tr("This recipe doesn't use {items}.", items=', '.join(engine.name_of(m) for m in mentioned[:2])))
    if named and re.search(r'\bwhen\b|which step|what step|\bkab\b|where do', t):
        ids = {o for it in named for o in it['options']}
        at = [k for k, s in enumerate(steps) if _mentions(s['text'], ids)]
        if not at:
            return None
        k = at[0]
        if k == i:
            return _say(tr('{name} goes in in this step: {text}', name=line_name(named[0]), text=step_text(k)))
        return _say(tr('{name} goes in at step {n}: {text}', name=line_name(named[0]), n=k + 1, text=step_text(k)) + ' ' + tr('Say step {n} to go there.', n=k + 1))
    if re.search(r'\b(ingredients?|what do i need|what all|saamaan|samaan|kya kya chahiye)\b', t) and not named:
        need = [spoken_amount(it) for it in lines if not it.get('optional')][:12]
        extra = [line_name(it).lower() for it in lines if it.get('optional')][:6]
        if not need:
            return None
        return _say(tr('You need {items}.', items='; '.join(need)) + (' ' + tr('If you like: {items}.', items=', '.join(extra)) if extra else ''))
    if re.search(r'how long|kitni der|kitna time|how many minutes', t) and not re.search(r'\b(left|remaining|baaki|bacha)\b', t):
        step = steps[i]
        if step.get('minutes'):
            m = step['minutes']
            return _say(tr('About 1 minute for this step. Say timer to start one.') if m == 1 else tr('About {n} minutes for this step. Say timer to start one.', n=f'{m:g}'))
        if step.get('whistles'):
            w = step['whistles']
            return _say(tr('Cook for 1 whistle. Say whistle each time you hear one.') if w == 1 else tr('Cook for {n} whistles. Say whistle each time you hear one.', n=f'{w:g}'))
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


def voice_context(recipe, i, body):
    timers = [t for t in body.get('timers', []) if isinstance(t, dict)][:5] if isinstance(body.get('timers'), list) else []
    running = '; '.join(f"{_text(t.get('label'), 30)}: {round((_number(t.get('left'), 0, 86400) or 0) / 60, 1)} min left" for t in timers) or 'none'
    w = body.get('whistles') if isinstance(body.get('whistles'), dict) else {}
    whistles = f"Whistles this step: {int(_number(w.get('count'), 0, 50) or 0)} of {int(_number(w.get('target'), 0, 50) or 0)}." if w.get('target') else ''
    return f"{_recipe_text(recipe, i)}\nThey are on step {i + 1} of {len(recipe['steps'])}. {_minutes_on_step(body)}\nTimers running: {running}. {whistles}"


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
    return {'type': kind}


def clean_voice_reply(data, recipe):
    if not isinstance(data, dict) or data.get('ignore') is True:
        return {'ignore': True, 'say': '', 'action': None, 'source': 'ai'}
    say = re.sub(r'[*#_`]+', '', _text(data.get('say'), 400))
    action = clean_action(data.get('action'), recipe)
    if not say and not action:
        return {'ignore': True, 'say': '', 'action': None, 'source': 'ai'}
    return {'say': say, 'action': action, 'source': 'ai'}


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
