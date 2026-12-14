"""New kitchen items: the AI adds them to Ballava's ingredient list by itself, and dishes are suggested with what was added.

When a family types or photographs something Ballava doesn't know yet ('kohlrabi'), the AI describes it: category, diet,
allergens, other names, nutrition, how long it keeps, and a few dishes made with it. It is saved as a real Ingredient, marked
as added by the AI so admins can check it, and from then on every family has it: recipes and calories count it, and it keeps
for the right number of days. All the new items of one photo or one line of typing are one question to the AI.

When the AI is off, busy or unsure, the item stays the family's own, as before (engine.kitchen_items), and admins are told
(missing.py). Adding things to the kitchen never fails because of this.
"""
import difflib
import hashlib
import logging
import re

from django.core.cache import cache
from django.db import IntegrityError, transaction

from . import ai, catalog, engine, recipe_editor
from .data.ingredients import ASSUMED
from .security import ApiError

log = logging.getLogger(__name__)
MOST = 6  # new items the AI describes in one go; any more stay the family's own this time
REMEMBERED = 30 * 24 * 3600  # what the AI said about a name, so it's asked once
NOT_FOOD = '-'


def _key(id_):
    return 'learn:' + hashlib.sha256(id_.encode()).hexdigest()[:32]


def names_it(given, data):
    """True when the AI's answer is about the item asked: the name given is its name or one of its other names, spelled
    nearly the same or with a word more or less ('Basil leaves', 'Basil'). Guards against answers in the wrong order."""
    asked = engine.normalize(given)
    aliases = data.get('aliases')
    aliases = aliases if isinstance(aliases, list) else str(aliases or '').split(',')
    for name in [data.get('name'), *aliases]:
        name = engine.normalize(name or '')
        if not asked or not name:
            continue
        if asked.replace(' ', '') == name.replace(' ', '') or asked.rstrip('s') == name.rstrip('s'):
            return True
        a, b = set(asked.split()), set(name.split())
        if (a <= b or b <= a) and any(len(w) >= 4 for w in a & b):
            return True
        if len(asked) >= 5 and difflib.SequenceMatcher(None, asked, name).ratio() >= 0.85:
            return True
    return False


def _dish_ideas(data):
    """'Kohlrabi Sabzi, Kohlrabi Dal': at most 3 dish names, as the Ingredient keeps them."""
    out = []
    for d in data.get('dishes') if isinstance(data.get('dishes'), list) else []:
        name = re.sub(r'\s+', ' ', re.sub(r'[,;|]', ' ', str(d))).strip(' .-')[:50]
        if re.search(r'[^\W\d_]', name) and name.lower() not in (o.lower() for o in out):
            out.append(name)
    return ', '.join(out[:3])


def _save(data):
    """(id, made): the new ingredient from the AI's details, or the one Ballava already has by the AI's name ('kathirikai' is
    brinjal), with made False. (None, False) when the details won't do."""
    for _ in range(2):
        try:
            with transaction.atomic():
                made, id_ = recipe_editor.new_ingredient(data, added_by_ai=True, dish_ideas=_dish_ideas(data))
            return id_, made is not None
        except ValueError:
            return None, False
        except IntegrityError:  # another family added it at the same moment: it's known now
            catalog.live()
    return None, False


def learn(items, allowed):
    """`items`: new items of the family's own, from engine.kitchen_items. `allowed()` raises ApiError when they have asked
    the AI too much this minute (api._ai_allowed). Returns (ids of the ingredients these items are now, the ingredients just
    added as the phone's catalog has them, the items that stay the family's own)."""
    found, ask, own = [], [], []
    if not items or not ai.ai_key():
        return found, [], list(items)
    for item in items:
        known = cache.get(_key(item['id']))
        if known and known in engine.BY_ID:
            found += [known] if known not in found else []
        elif known == NOT_FOOD or len(ask) >= MOST:
            own.append(item)
        else:
            ask.append(item)
    if not ask:
        return found, [], own
    try:
        allowed()
        answers = ai.describe_ingredients([i['name'] for i in ask])
    except ApiError as err:  # AI busy, failed, or asked too much this minute
        log.info("New kitchen items stay the family's own: %s", err)
        return found, [], own + ask
    except Exception:
        log.exception("New kitchen items stay the family's own")
        return found, [], own + ask
    made = []
    for item, data in zip(ask, answers):
        if data is False:
            cache.set(_key(item['id']), NOT_FOOD, REMEMBERED)
        id_, new = _save(data) if data and names_it(item['name'], data) else (None, False)
        if not id_:
            own.append(item)
            continue
        cache.set(_key(item['id']), id_, REMEMBERED)
        found += [id_] if id_ not in found else []
        if new:
            made.append(id_)
            log.info('The AI added %s to the ingredient list', id_)
    catalog.live()
    return found, [engine.BY_ID[i] for i in made if i in engine.BY_ID], own


def known_as(own_id):
    """The ingredient an item of the family's own turned out to be (after learn()), or None."""
    known = cache.get(_key(own_id))
    return known if known and known in engine.BY_ID else None


def dishes_with(ids, pantry, members=(), extra_recipes=(), hidden=(), limit=4):
    """Recipe-book dishes made with what was just put in the kitchen (`ids` that weren't in `pantry`), best first: the ones
    they can cook now, then ones that need a thing or two more. Masalas and what every kitchen has don't count (every dish
    has salt). [{id, uses: [ingredient ids], missing: [ids of what they don't have]}]"""
    have = {p['id'] for p in pantry}
    new = [i for i in dict.fromkeys(ids) if i not in have and i in engine.BY_ID]
    main = [i for i in new if i not in ASSUMED and not engine.is_spice(i)]
    if not main:
        return []
    found = engine.suggest(pantry=[*pantry, *({'id': i} for i in new)], members=members, extra_recipes=extra_recipes, hidden=hidden)
    out = []
    for r in found['ready'] + found['almost']:
        uses = [i for i in main if any(i in it['options'] for it in r['recipe']['ingredients'])]
        if uses:
            out.append({'id': r['recipe']['id'], 'uses': uses, 'missing': [options[0] for options in r['missing']]})
    return out[:limit]
