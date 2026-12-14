"""How much to buy, and what's running low.

- amounts(): for the shopping list, how much of each item the coming week's plan needs, for this many people, as a pack you
  can actually buy ("500 g", "1 kg", "2 bunches", "6 pcs"), with the dishes that need it.
- use_up(): food that goes off today or tomorrow, each with a dish that uses it (one already planned, or the best the
  kitchen can make), for the Dashboard and the phone alert ("Paneer goes off tomorrow: Palak Paneer tonight?").
- gone_off(): food still in the kitchen whose last day has passed, for the phone alert ("Curd has gone off").
- stock(): for kitchen staples that keep (atta, rice, dals, spices, sugar, ghee...), about how much is left, worked out from
  what was bought (the list's amount, or a usual pack), the meals cooked since (the food diary, or else the plan), and what
  the plan needs next. Anything that won't last the week is "running low".

Amounts come from the recipes' own quantities (kitchen/nutrition.py turns "1/2 cup" into grams). They're estimates, and
the screens say "about".
"""
import math

from . import i18n
from .data.ingredients import ASSUMED, BY_ID
from .nutrition import grams as grams_of
from .engine import now_ms, suggest
from .planner import INDIA, SLOTS, add_days, day_key, days_between, lookup, normalize_log


def _category(id_):
    return (BY_ID.get(id_) or {}).get('category')


def _measure(id_, unit):
    return ((BY_ID.get(id_) or {}).get('measures') or {}).get(unit)


# Bought by count, not weight.
COUNTED = {'egg', 'lemon', 'coconut', 'banana', 'apple', 'orange', 'mango', 'raw_mango', 'papaya', 'guava', 'pomegranate', 'pineapple', 'pear',
           'avocado', 'kiwi', 'watermelon'}
# Bought in a bottle: one is plenty for a week.
BOTTLES = {'soy_sauce', 'tomato_ketchup', 'vinegar'}
# Packs these come in (grams, or ml for liquids).
PACKS = {'paneer': 200, 'butter': 100, 'cheese': 200, 'cream': 200, 'curd': 200, 'ghee': 200, 'bread': 400, 'coconut_milk': 200,
         'dosa_batter': 500, 'makhana': 100, 'cashew': 100, 'soya_chunks': 200}
LIQUIDS = {'milk', 'cream', 'coconut_milk'}
SMALL = {'ginger', 'garlic', 'green_chilli'}  # bought by 50 g or so


def _weight(g):
    """1250 -> '1.25 kg'; 400 -> '400 g'."""
    if g >= 1000:
        kg = round(g / 1000, 2)
        return i18n.t('{n} kg', n=f'{kg:g}')
    return i18n.t('{n} g', n=int(round(g)))


def _volume(ml):
    if ml >= 1000:
        return i18n.t('{n} L', n=f'{round(ml / 1000, 2):g}')
    return i18n.t('{n} ml', n=int(round(ml)))


def _up(g, step):
    return max(step, math.ceil(g / step - 1e-9) * step)


def buy(id_, g):
    """(text, grams) of what to buy, for `g` grams needed: a size the shops sell."""
    cat = _category(id_)
    if g <= 0 or cat == 'Leftovers':  # leftovers come from the day before, not the shop
        return None, 0
    if id_ in COUNTED:
        piece = _measure(id_, 'piece') or 100
        n = math.ceil(g / piece - 1e-9)
        if id_ == 'egg':
            n = _up(n, 6)
        return (i18n.t('1 pc') if n == 1 else i18n.t('{n} pcs', n=n)), n * piece
    if id_ in BOTTLES:
        return i18n.t('1 bottle'), g
    bunch = _measure(id_, 'bunch')
    if bunch and cat == 'Vegetables':
        n = math.ceil(g / bunch - 1e-9)
        return (i18n.t('1 bunch') if n == 1 else i18n.t('{n} bunches', n=n)), n * bunch
    if id_ == 'curry_leaves':
        return i18n.t('1 bunch'), g
    if id_ in LIQUIDS:
        step = PACKS.get(id_, 500)
        ml = _up(g * 240 / (_measure(id_, 'cup') or 240), step)
        return _volume(ml), ml
    if id_ in PACKS:
        out = _up(g, PACKS[id_])
        return _weight(out), out
    if id_ in SMALL:
        out = _up(g, 50)
        return _weight(out), out
    if cat in ('Vegetables', 'Fruits', 'Meat & Fish'):
        out = _up(g, 250)
        return _weight(out), out
    if cat == 'Spices':
        return (i18n.t('1 small pack') if g <= 100 else _weight(_up(g, 100))), _up(g, 100)
    if cat in ('Grains & Flours', 'Dals & Beans', 'Basics & Sauces'):
        out = next((p for p in (250, 500, 1000, 2000, 5000) if g <= p), _up(g, 5000))
        return _weight(out), out
    out = _up(g, 100)
    return _weight(out), out


def _people(recipe, day, slot, members):
    """How many people a dish is cooked for: a lunchbox for one child, a fasting meal for those fasting, a main meal for
    everyone else. No family added yet: as many as the recipe says."""
    day = day if isinstance(day, dict) else {}
    fasting = str(day.get('fastFor') or '')
    some = len(fasting.split(', ')) if fasting and fasting != 'all' else 0
    if slot == 'tiffin':
        return 1
    if slot == 'vrat':
        return max(1, some)
    if not members:
        return recipe.get('serves') or 2
    return max(1, len(members) - (some if day.get('vrat') else 0))


def _uses(recipe, day, slot, members):
    """[(ingredient options, grams)] one planned or cooked dish uses, for the people eating it."""
    serves = recipe.get('serves')
    serves = serves if isinstance(serves, (int, float)) and 0 < serves < 100 else 2
    factor = _people(recipe, day, slot, members) / serves
    out = []
    for it in recipe.get('ingredients') or ():
        if not isinstance(it, dict) or it.get('optional') or it.get('custom') or not isinstance(it.get('options'), list) or not it['options']:
            continue
        g, _ = grams_of(it['options'][0], it.get('qty'))
        out.append((it['options'], g * factor))
    return out


def _day_dishes(day):
    """(recipe id, slot kind) for everything planned on a day."""
    if not isinstance(day, dict):
        return
    for s in [*SLOTS, 'sweet']:
        if isinstance(day.get(s), str):
            yield day[s], s
    for key, kind in (('tiffins', 'tiffin'), ('vrat', 'vrat'), ('fast', 'vrat')):  # `fast`: plans made by older versions
        group = day.get(key)
        for rid in (group.values() if isinstance(group, dict) else ()):
            if isinstance(rid, str):
                yield rid, kind


def amounts(plan, start, days=7, members=(), extra=None, ids=None):
    """{id: {'amount': '500 g', 'grams': 500, 'need': 420, 'dishes': [names]}} for what the plan from `start` needs.
    `ids` (the shopping list) decides which of a dish's alternatives you're buying ("ghee or oil": whichever is on the list)."""
    wanted = set(ids or ())
    need, dishes = {}, {}
    for i in range(days):
        day = (plan or {}).get(add_days(start, i))
        for rid, slot in _day_dishes(day):
            recipe = lookup(rid, extra)
            if not recipe:
                continue
            for options, g in _uses(recipe, day, slot, members):
                id_ = next((o for o in options if o in wanted), options[0])
                need[id_] = need.get(id_, 0) + g
                names = dishes.setdefault(id_, {})
                names.setdefault(recipe['id'], recipe['name'])
    out = {}
    for id_, g in need.items():
        if ids is not None and id_ not in wanted:
            continue
        text, bought = buy(id_, g)
        if text:
            out[id_] = {'amount': text, 'grams': round(bought), 'need': round(g), 'dishes': [i18n.dish(r, n) for r, n in dishes[id_].items()]}
    return out


# ---------------------------------------------------- what's running low
# Staples that keep, tracked once they're in the kitchen. A usual pack, when we don't know how much was bought.
STAPLE_CATEGORIES = ('Grains & Flours', 'Dals & Beans', 'Spices', 'Basics & Sauces', 'Dairy & Eggs')
USUAL_PACK = {'rice': 5000, 'atta': 5000, 'besan': 500, 'sooji': 500, 'poha': 500, 'maida': 500, 'sabudana': 500, 'vermicelli': 500,
              'jaggery': 500, 'ghee': 500, 'peanuts': 500, 'cashew': 250, 'soya_chunks': 200, 'makhana': 100, 'noodles': 300, 'pasta': 500,
              'whole_spices': 50, 'hing': 50, 'cardamom': 50, 'kasuri_methi': 25, 'tamarind': 200, 'black_pepper': 50}
CATEGORY_PACK = {'Spices': 100}


def tracked(id_):
    """Is this a staple whose stock we follow? Things that keep (no 'use within' days), not salt, oil or water, not bottles."""
    info = BY_ID.get(id_)
    return bool(info) and info.get('category') in STAPLE_CATEGORIES and not info.get('shelfDays') and id_ not in ASSUMED \
        and id_ not in BOTTLES and id_ not in ('cheese', 'butter')


def usual_pack(id_):
    return USUAL_PACK.get(id_) or CATEGORY_PACK.get(_category(id_)) or 1000


def _left_text(g):
    if g < 60:
        return i18n.t('almost none left')
    step = 50 if g < 1000 else 250
    return i18n.t('about {amount} left', amount=_weight(max(step, round(g / step) * step)))


def stock(pantry=(), history=(), plan=None, members=(), extra=None, now=None, tz=INDIA, shopping=()):
    """Staples in the kitchen, with about how much is left: {'items': {id: {left, bought, daysLeft, low, leftText, note}},
    'low': [the ones running low and not on the shopping list yet, most urgent first, with what to buy]}."""
    today = day_key(now, tz)
    eaten = {}
    for e in normalize_log(history, tz):
        if e.get('recipeId'):
            eaten.setdefault(e['date'], []).append(e)
    plan = plan if isinstance(plan, dict) else {}
    memo = {}

    def used_on(d):
        """{ingredient id: grams} cooked on a day: what the food diary says, and (before today) planned meals nobody logged,
        which were most likely cooked anyway. Today's not-yet-cooked meals count as coming, not used."""
        if d not in memo:
            day, logged = plan.get(d) or {}, eaten.get(d, [])
            done = {e['slot'] for e in logged} | ({'sweet'} if any(e['slot'] == 'snack' for e in logged) else set())  # a sweet is logged as a snack
            dishes = [(e['recipeId'], e['slot']) for e in logged]
            if d < today:
                dishes += [(rid, s) for rid, s in _day_dishes(day) if s not in done]
            memo[d] = _total(dishes, day, members, extra)
        return memo[d]

    coming = {}
    for i in range(7):
        d = add_days(today, i)
        day = plan.get(d) or {}
        done = {e['slot'] for e in eaten.get(d, [])} if i == 0 else set()
        for id_, g in _total([(rid, s) for rid, s in _day_dishes(day) if s not in done], day, members, extra).items():
            coming[id_] = coming.get(id_, 0) + g

    on_list = {str(s.get('id')) if isinstance(s, dict) else str(s) for s in shopping or ()}
    items, low = {}, []
    for p in pantry:
        id_ = p.get('id')
        if not tracked(id_) or id_ in items:
            continue
        since = day_key(_ms(p.get('stockFrom')) or _ms(p.get('addedAt')) or (now if now is not None else now_ms()), tz)
        try:
            bought = float(p.get('amount') or 0)
        except (TypeError, ValueError):
            bought = 0
        if not 0 < bought < 100000:  # not told (or nonsense): a usual pack
            bought = usual_pack(id_)
        elapsed = max(0, days_between(since, today))
        start = add_days(today, -min(elapsed, 120))  # a year-old item: the last four months tell enough
        used = sum(used_on(add_days(start, i)).get(id_, 0) for i in range(days_between(start, today) + 1))
        need = coming.get(id_, 0)
        left = max(0.0, bought - used)
        rate = used / elapsed if elapsed >= 3 and used > 0 else need / 7
        days_left = int(left / rate) if rate > 0 else None
        is_low = (used > 0 or need > 0) and (left <= 0.2 * bought or left < need or (days_left is not None and days_left <= 5))
        note = (i18n.t("Not enough for this week's plan") if need > left
                else i18n.t('Enough for about {n} days', n=days_left) if days_left is not None and days_left < 60 else '')
        row = {'id': id_, 'left': round(left), 'bought': round(bought), 'daysLeft': days_left, 'low': is_low, 'leftText': _left_text(left), 'note': note}
        items[id_] = row
        if is_low and id_ not in on_list:
            text, g = buy(id_, max(need * 2, bought))  # what was bought last time, or two weeks of the plan
            low.append({**row, 'name': i18n.ingredient(id_, BY_ID[id_]['name']), 'buy': text, 'buyGrams': round(g)})
    low.sort(key=lambda r: (r['daysLeft'] if r['daysLeft'] is not None else 99, r['left'] / max(1, r['bought'])))
    return {'items': items, 'low': low}


def _ms(value):
    """A timestamp in milliseconds, or None for anything else."""
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < value < 1e14 else None


def _total(dishes, day, members, extra):
    """{ingredient id: grams} for some dishes (the first choice of each ingredient)."""
    out = {}
    for rid, slot in dishes:
        recipe = lookup(rid, extra)
        if recipe:
            for options, g in _uses(recipe, day, slot, members):
                out[options[0]] = out.get(options[0], 0) + g
    return out


# ---------------------------------------------------- use it before it goes off
def _name(id_):
    """An item's name in this request's language. The family's own items (not in Ballava's list) by their id, tidied as
    the screens do it: 'ragi_malt' -> 'Ragi malt'."""
    plain = id_.replace('_', ' ')
    return i18n.ingredient(id_, (BY_ID.get(id_) or {}).get('name') or plain[:1].upper() + plain[1:])


def _uses_item(recipe, id_):
    return any(isinstance(it, dict) and not it.get('optional') and id_ in (it.get('options') or ()) for it in recipe.get('ingredients') or ())


def use_up(pantry=(), plan=None, members=(), extra=None, extra_recipes=(), hidden=(), ratings=None, now=None, tz=INDIA, within=1, limit=3):
    """Food that goes off within `within` days (not already gone off), soonest first, each with a dish that uses it:
    [{id, name, days, dish: {id, name} | None, planned: {'day': 'today'|'tomorrow', 'slot'} | None}]. A dish already in
    today's or tomorrow's plan comes first; otherwise the best dish the kitchen can make (or nearly) with it."""
    now = now if now is not None else now_ms()
    today = day_key(now, tz)
    kitchen = [p for p in pantry if not p.get('expiresAt') or _ms(p['expiresAt'])]  # a damaged date: left out, not a crash
    # Days by the family's calendar: paneer that goes off at noon goes off "today", even at 10 in the morning.
    until = {p['id']: days_between(today, day_key(p['expiresAt'], tz)) for p in kitchen if p.get('expiresAt')}
    soon = sorted((p for p in kitchen if 0 <= until.get(p['id'], -1) <= within), key=lambda p: p['expiresAt'])[:limit]
    if not soon:
        return []
    plan = plan if isinstance(plan, dict) else {}
    pool = None
    out = []
    for p in soon:
        id_ = p['id']
        dish, planned = None, None
        for when, d in (('today', today), ('tomorrow', add_days(today, 1))):
            hit = next(((r, s) for rid, s in _day_dishes(plan.get(d)) if (r := lookup(rid, extra)) and _uses_item(r, id_)), None)
            if hit:
                dish, planned = hit[0], {'day': when, 'slot': hit[1]}
                break
        if not dish:
            if pool is None:
                ideas = suggest(pantry=kitchen, members=members, ratings=ratings, now=now, extra_recipes=extra_recipes, hidden=hidden)
                pool = ideas['ready'] + [x for x in ideas['almost'] if len(x['majorMissing']) <= 1]
            hit = next((x for x in pool if id_ in x['usesSoon']), None)
            dish = hit['recipe'] if hit else None
        out.append({'id': id_, 'name': _name(id_), 'days': until[id_],
                    'dish': {'id': dish['id'], 'name': i18n.dish(dish['id'], dish['name'])} if dish else None, 'planned': planned})
    return out


def gone_off(pantry=(), now=None, tz=INDIA):
    """Food still in the kitchen whose last day has passed, by the family's calendar, most recently gone first:
    [{id, name, day}], `day` being the day it went off."""
    today = day_key(now if now is not None else now_ms(), tz)
    gone = {}
    for p in pantry:
        if _ms(p.get('expiresAt')) and (day := day_key(p['expiresAt'], tz)) < today:
            gone.setdefault(p['id'], day)
    return [{'id': id_, 'name': _name(id_), 'day': day} for id_, day in sorted(gone.items(), key=lambda x: x[1], reverse=True)]
