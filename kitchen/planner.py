"""Ballava planner: decides what to cook, day after day.

Plain Python functions with no Django code. Log entries look like
{'recipeId': ..., 'name': ..., 'date': 'YYYY-MM-DD', 'slot': 'dinner', 'rating': 4}.

About dates: the server may run in a different time zone from the family (Docker usually runs
on UTC). So every function that needs "today" takes `tz`, the phone's time-zone offset in
minutes, exactly as the browser reports it (India is -330). It defaults to India.
"""
import calendar
import functools
import re
from datetime import date as Date, datetime, timedelta, timezone

from . import dishnames, i18n, nutrition, seasons
from .data.ingredients import ASSUMED, BY_ID
from .data.rescue import RESCUES
from .engine import (FLAVOURINGS, LIGHT_KCAL, PROTEIN_G, RECIPE_BY_ID, find_rescue, household_check, match_recipe, now_ms,
                     nutrition_ok, parse_ingredients, recipes_from, suggest, use_soon)
from .nutrition import summary as nutrition_summary

SLOTS = ['breakfast', 'lunch', 'dinner']
SLOT_LABEL = {'breakfast': 'Breakfast', 'lunch': 'Lunch', 'dinner': 'Dinner', 'snack': 'Snack'}
WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
INDIA = -330

# Health goals a family member can have. These only nudge the ranking; they are not medical advice.
GOALS = [['bp', 'Low salt (BP)'], ['weight', 'Weight care'], ['pcos', 'PCOS'], ['pregnancy', 'Pregnant']]
AGE_GROUPS = [['toddler', 'Toddler (1-3)'], ['child', 'Child (4-12)'], ['teen', 'Teen'], ['adult', 'Adult'], ['senior', 'Senior']]


# ------------------------------------------------------------------- dates
def _local(t, tz):
    return datetime.fromtimestamp(t / 1000, timezone.utc) - timedelta(minutes=tz)


def day_key(t=None, tz=INDIA):
    """A timestamp in milliseconds -> the family's date, like '2026-11-09'."""
    return _local(t if t is not None else now_ms(), tz).strftime('%Y-%m-%d')


def add_days(key, n):
    return (Date.fromisoformat(key) + timedelta(days=n)).isoformat()


def days_between(a, b):
    return (Date.fromisoformat(b) - Date.fromisoformat(a)).days


def weekday_of(key):
    """0 = Sunday ... 6 = Saturday (the same numbering the app uses)."""
    return (Date.fromisoformat(key).weekday() + 1) % 7


def slot_now(t=None, tz=INDIA):
    h = _local(t if t is not None else now_ms(), tz).hour
    return 'breakfast' if h < 11 else 'lunch' if h < 16 else 'dinner'


def _when(h):
    """An entry's timestamp in milliseconds, or None if it has no usable one."""
    at = h.get('at')
    return at if isinstance(at, (int, float)) and not isinstance(at, bool) and 0 < at < 1e14 else None


def _is_day(value):
    try:
        return isinstance(value, str) and bool(Date.fromisoformat(value)) and len(value) == 10
    except ValueError:
        return False


def normalize_log(history=(), tz=INDIA):
    """Older history entries only have a timestamp, so fill in the day and the meal. An entry with neither a real date nor a
    timestamp (from an old or damaged copy on a phone) is left out, rather than breaking the screen."""
    out = []
    for h in history:
        at = _when(h)
        date = h['date'] if _is_day(h.get('date')) else day_key(at, tz) if at is not None else None
        if date:
            slot = h.get('slot') if isinstance(h.get('slot'), str) and h.get('slot') else slot_now(at, tz) if at is not None else 'dinner'
            out.append({**h, 'date': date, 'slot': slot})
    return out


# ---------------------------------------------------- what is in a dish
AROMATICS = {'onion', 'tomato', 'garlic', 'ginger', *FLAVOURINGS}
NOT_PROTEIN = {'peanuts', 'cashew'}
GREENS = {'spinach', 'methi', 'mustard_greens'}
WHOLE_GRAINS = {'atta', 'oats', 'ragi', 'jowar', 'bajra', 'makki_atta', 'kuttu', 'samak', 'leftover_roti'}
NOT_VEG = AROMATICS | {'potato', 'sweet_potato', 'sweet_corn'}
BASES = {
    'rice': ['rice', 'leftover_rice', 'dosa_batter', 'poha'],
    'wheat': ['atta', 'maida', 'bread', 'sooji', 'noodles', 'pasta', 'vermicelli', 'leftover_roti'],
    'millet': ['ragi', 'jowar', 'bajra'],
}


def lookup(id_, extra=None):
    return (extra or {}).get(id_) or RECIPE_BY_ID.get(id_)


def _required(recipe):
    return [i for i in recipe['ingredients'] if not i['optional']]


def _category(id_):
    return BY_ID.get(id_, {}).get('category')


def _name(id_):
    return i18n.ingredient(id_, BY_ID.get(id_, {}).get('name', id_))


def mains_of(recipe):
    """The ingredients a dish is "about" (no masalas, onion, tomato and so on)."""
    out = []
    for it in _required(recipe):
        id_, cat = it['options'][0], _category(it['options'][0])
        if not cat or id_ in AROMATICS or cat in ('Spices', 'Basics & Sauces') or id_ in out:
            continue
        out.append(id_)
    return out


def base_of(recipe):
    for base, ids in BASES.items():
        if any(not it['optional'] and any(i in ids for i in it['options']) for it in recipe['ingredients']):
            return base
    return None


def groups_of(recipe):
    """Food groups for the dashboard. A dish counts when it really contains the group."""
    ids = [i for it in recipe['ingredients'] if not it['optional'] for i in it['options']]
    has = lambda test: any(test(i) for i in ids)  # noqa: E731
    groups = []
    if has(lambda i: i in GREENS):
        groups.append('greens')
    if has(lambda i: _category(i) == 'Vegetables' and i not in NOT_VEG and i not in GREENS):
        groups.append('vegetables')
    if has(lambda i: (_category(i) == 'Dals & Beans' and i not in NOT_PROTEIN) or _category(i) == 'Meat & Fish'
           or i in ('egg', 'paneer', 'leftover_dal', 'besan')):
        groups.append('protein')
    if has(lambda i: i in WHOLE_GRAINS):
        groups.append('wholegrain')
    if has(lambda i: _category(i) == 'Fruits'):
        groups.append('fruit')
    return groups


# ---------------------------------------------------- no-repeat scoring
def _nice_list(ids):
    return i18n.t(' and ').join(_name(i).lower() for i in ids)


def repeat_check(recipe, log, date, pins=(), extra=None):
    """How much to push a dish down because of what was eaten around `date`."""
    penalty, reasons = 0, []
    pinned = any(p['recipeId'] == recipe['id'] for p in pins)
    mains, base = mains_of(recipe), base_of(recipe)
    main_hit = base_hit = 0
    last_days = None
    for e in log:
        gap = abs(days_between(e['date'], date))
        if gap > 13:
            continue
        if e.get('recipeId') == recipe['id']:
            if last_days is None or gap < last_days:
                last_days = gap
            continue
        other = lookup(e.get('recipeId'), extra)
        if not other or gap > 2:
            continue
        shared = [m for m in mains_of(other) if m in mains]
        if shared:
            main_hit += 16 if gap <= 1 else 8
            if gap <= 1 and not reasons:
                reasons.append(i18n.t('Had {items} today', items=_nice_list(shared)) if gap == 0 else i18n.t('Had {items} recently', items=_nice_list(shared)))
        if gap == 0 and base and base_of(other) == base:
            base_hit += 10
    if last_days is not None and not pinned:
        penalty += 90 if last_days <= 2 else 55 if last_days <= 6 else 20
        reasons.insert(0, i18n.t('Already on the menu today') if last_days == 0
                       else i18n.t('Made {days} days ago', days=last_days) if last_days > 1 else i18n.t('Made 1 day ago'))
    penalty += min(main_hit, 32) + min(base_hit, 20)
    return {'penalty': penalty, 'reasons': reasons, 'lastDays': last_days}


# ---------------------------------------------------- family diet
SALTY = ['soy_sauce', 'noodles', 'tomato_ketchup', 'chaat_masala', 'cheese']


def goal_score(recipe, members=()):
    bonus, why = 0, []
    tags = recipe['tags']
    uses = lambda id_: any(not it['optional'] and id_ in it['options'] for it in recipe['ingredients'])  # noqa: E731
    groups = groups_of(recipe)

    def note(text):
        if text not in why:
            why.append(text)

    t = i18n.t
    for m in members:
        goals = m.get('goals') or []
        who = m.get('name') or t('someone')
        if m.get('diabetic') and 'diabetic-friendly' in tags:
            bonus += 10
            note(t("Good for {who}'s sugar", who=who))
        if 'bp' in goals and any(uses(i) for i in SALTY):
            bonus -= 14
        if 'weight' in goals:
            if 'high-protein' in tags:
                bonus += 6
                note(t('Filling and light for {who}', who=who))
            if 'sweet' in tags:
                bonus -= 15
        if 'pcos' in goals and ('diabetic-friendly' in tags or 'high-protein' in tags):
            bonus += 6
            note(t('Balanced for {who}', who=who))
        if 'pregnancy' in goals and ('high-protein' in tags or 'greens' in groups):
            bonus += 6
            note(t('Protein and iron for {who}', who=who))
        if m.get('age') in ('toddler', 'child') and 'kid-friendly' in tags:
            bonus += 8
            note(t('{who} will like this', who=who))
        if any(uses(i) for i in m.get('likes') or []):
            bonus += 6
            note(t('{who} loves this', who=who))
        if any(uses(i) for i in m.get('dislikes') or []):
            bonus -= 22
    return {'bonus': bonus, 'why': why}


def plates_for(recipe, members=()):
    """"One meal, many plates": small changes so one pot works for everyone."""
    plates = []

    def add(who, text):
        row = next((p for p in plates if p['who'] == who), None)
        if row is None:
            plates.append({'who': who, 'tips': [text]})
        elif text not in row['tips']:
            row['tips'].append(text)

    def uses(ids, optional=None):
        return any((optional is None or it['optional'] == optional) and any(i in ids for i in it['options']) for it in recipe['ingredients'])

    base = base_of(recipe)
    t = i18n.t
    for m in members:
        who = m.get('name') or t('Someone')
        goals = m.get('goals') or []
        if m.get('spice') and m['spice'] < recipe['spice'] and recipe['hasChilli']:
            add(who, t('Take out their portion before adding chilli.'))
        if m.get('age') == 'toddler':
            add(who, t('Take out their portion before salt and chilli go in, and mash it well.'))
            if uses(['peanuts', 'cashew']):
                add(who, t('Leave out whole nuts, as they can cause choking.'))
        if m.get('age') == 'senior' and recipe['time'] > 0 and uses(['rice', 'leftover_rice', 'toor_dal', 'moong_dal', 'chana_dal']):
            add(who, t('Cook their portion a little softer if chewing is hard.'))
        if 'bp' in goals:
            add(who, t('Salt their portion lightly and add lemon for flavour instead.'))
        if m.get('diabetic') and base in ('rice', 'wheat'):
            add(who, t('Serve a smaller portion of rice or roti, with more dal and sabzi.'))
        if 'weight' in goals and uses(['ghee', 'butter', 'cream']):
            add(who, t('Use less ghee, butter or cream on their plate.'))
        if 'pregnancy' in goals and recipe['diet'] != 'veg':
            add(who, t('Make sure meat, fish and eggs are fully cooked.'))
        for id_ in m.get('dislikes') or []:
            if uses([id_], True):
                add(who, t('Leave out {item} from their portion.', item=_name(id_).lower()))
        opt_allergen = next((a for a in m.get('allergies') or [] if any(
            it['optional'] and any(a in BY_ID.get(i, {}).get('allergens', []) for i in it['options']) for it in recipe['ingredients'])), None)
        if opt_allergen:
            add(who, t('Skip the optional {allergen} items, they are allergic.', allergen=t(opt_allergen)))
    return plates


# ---------------------------------------------------- recommendations
def _hash(s):
    """A small, stable number per (date, dish), so plans vary from day to day but never at random."""
    h = 7
    for c in s:
        h = (h * 31 + ord(c)) & 0xFFFFFFFF
    return abs(h - 0x100000000 if h >= 0x80000000 else h)


# Existing dishes that pack well. Leftover-rice dishes are kept out on purpose: a lunchbox sits warm for hours.
TIFFIN_IDS = {'kanda_poha', 'rava_upma', 'besan_chilla', 'aloo_paratha', 'veg_pulao', 'veg_fried_rice', 'hakka_noodles', 'masala_pasta',
              'veg_sandwich', 'idli', 'jeera_aloo'}


def fits_slot(recipe, slot):
    if slot == 'tiffin':
        return 'tiffin' in recipe['tags'] or recipe['id'] in TIFFIN_IDS
    return slot in recipe['meal'] and 'side' not in recipe['meal']


# ---------------------------------------------------- special days: Sundays, birthdays and the family's own days
SPECIAL_BONUS = 35  # enough to put a special dish first, not enough to beat a family tradition (a pin) or a diet rule
EVERYDAY_SPECIAL = -12  # on other days special dishes come up a little less, so there are some left for Sunday
SUNDAY_SLOTS = ('breakfast', 'lunch')  # and a lighter dinner after the big lunch


def birthday_of(member):
    """(month, day) of a family member's birthday, or None. `dob` is 'YYYY-MM-DD', as the Family screen saves it."""
    m = re.fullmatch(r'(\d{4})-(\d{2})-(\d{2})', str(member.get('dob') or '').strip()) if isinstance(member, dict) else None
    if not m:
        return None
    month, day = int(m[2]), int(m[3])
    return (month, day) if 1 <= month <= 12 and 1 <= day <= calendar.monthrange(2024, month)[1] else None


def birthdays_on(date, members=()):
    """The family members whose birthday it is. Someone born on 29 February has it on the 28th in other years."""
    try:
        y, mo, d = map(int, str(date).split('-'))
    except ValueError:
        return []
    out = []
    for m in members:
        born = birthday_of(m)
        if born and (born == (mo, d) or (born == (2, 29) and (mo, d) == (2, 28) and not calendar.isleap(y))):
            out.append(m)
    return out


def _said(names):
    """'Asha', 'Asha and Ravi', 'Asha, Ravi and Dev', in this request's language."""
    names = [n for n in names if n]
    return names[0] if len(names) == 1 else i18n.t('{items} and {value}', items=', '.join(names[:-1]), value=names[-1]) if names else ''


def _every_year(first, date):
    """Does a yearly day that began on `first` (a wedding, say) fall on `date`? 29 February is kept on the 28th in other years."""
    try:
        y, mo, d = map(int, date.split('-'))
        _, fmo, fd = map(int, first.split('-'))
    except ValueError:
        return False
    return first <= date and ((fmo, fd) == (mo, d) or ((fmo, fd) == (2, 29) and (mo, d) == (2, 28) and not calendar.isleap(y)))


def occasions_on(date, occasions=()):
    """The family's own days on `date` (Family -> Special days): an anniversary (every year), a puja at home (that day, or
    every year), or exam days (from `date` to `end`). Each is {kind, name, date, yearly, end, who, noOnionGarlic}."""
    found = []
    for o in occasions or ():
        if o['kind'] == 'exam':
            if o['date'] <= date <= o.get('end', o['date']):
                found.append(o)
        elif o['date'] == date or (o.get('yearly') and _every_year(o['date'], date)):
            found.append(o)
    return found


def members_on(date, members=(), occasions=()):
    """Who eats what on `date`: on a puja day kept without onion or garlic, nobody gets onion or garlic."""
    if not any(o['kind'] == 'puja' and o.get('noOnionGarlic', True) for o in occasions_on(date, occasions)):
        return members
    return [{**m, 'noOnionGarlic': True} for m in members or [{'name': 'Everyone'}]]


def occasion_on(date, slot=None, members=(), sundays=True, occasions=()):
    """What kind of meal it is: someone's birthday or the family's anniversary or puja (every meal), exam days (lighter meals),
    a Sunday (breakfast and lunch; `sundays` is the family's "Sunday specials" setting), or an everyday one. The first of
    these that applies wins. `slot` None asks about the whole day."""
    born = birthdays_on(date, members)
    if born:
        return {'kind': 'birthday', 'who': born, 'names': _said([str(m.get('name') or i18n.t('Someone')) for m in born]), 'slot': slot}
    found = occasions_on(date, occasions)
    for kind in ('anniversary', 'puja'):
        hits = [o for o in found if o['kind'] == kind]
        if hits:
            return {'kind': kind, 'who': [], 'names': _said([o.get('name') for o in hits]), 'slot': slot}
    exam = [n for o in found if o['kind'] == 'exam' for n in o.get('who') or []]
    if any(o['kind'] == 'exam' for o in found):
        return {'kind': 'exam', 'who': [m for m in members if m.get('name') in exam], 'names': _said(list(dict.fromkeys(exam))), 'slot': slot}
    if sundays and weekday_of(date) == 0 and (slot is None or slot in SUNDAY_SLOTS):
        return {'kind': 'sunday', 'who': [], 'slot': slot}
    return {'kind': 'everyday', 'who': [], 'slot': slot}


@functools.cache
def _deep_fried(recipe_id, steps):
    return bool(nutrition.DEEP_FRY.search(steps.lower()))


def _exam_score(recipe, occasion):
    """Exam days: lighter, steadier food (protein, greens, not too heavy), nothing deep-fried, and what the children like."""
    kcal = (recipe.get('nutrition') or {}).get('kcal') or 0
    bonus = 0
    if (kcal and kcal <= 450) or 'high-protein' in recipe['tags'] or 'greens' in groups_of(recipe):
        bonus += 15
    if _deep_fried(recipe['id'], ' '.join(st['text'] for st in recipe['steps'])):
        bonus -= 25
    if kcal >= 650:
        bonus -= 15
    if 'special' in recipe['tags']:
        bonus += EVERYDAY_SPECIAL
    for m in occasion['who']:
        if any(not it['optional'] and any(i in it['options'] for i in m.get('likes') or []) for it in recipe['ingredients']):
            bonus += 8
    return bonus, (i18n.t('Light for exam days') if bonus > 0 else None)


def _special_score(recipe, occasion):
    """(bonus, why) for a dish on a special day: special dishes first, and on a birthday what that person loves most."""
    if not occasion:
        return 0, None
    if occasion['kind'] == 'everyday':
        return (EVERYDAY_SPECIAL if 'special' in recipe['tags'] else 0), None
    if occasion['kind'] == 'exam':
        return _exam_score(recipe, occasion)
    names = occasion.get('names')
    because = {'sunday': i18n.t('Sunday special'), 'birthday': i18n.t("For {who}'s birthday", who=names),
               'anniversary': i18n.t("For {who}'s anniversary", who=names) if names else i18n.t('For the anniversary'),
               'puja': i18n.t('For the puja: {name}', name=names) if names else i18n.t('For the puja')}[occasion['kind']]
    bonus, why = 0, None
    # A special lunch or dinner is a proper main meal (biryani, chole), not a breakfast dish that also does for lunch.
    if 'special' in recipe['tags'] and not (occasion.get('slot') in ('lunch', 'dinner') and 'breakfast' in recipe['meal']):
        bonus += SPECIAL_BONUS
        why = because
    for m in occasion['who']:
        if any(not it['optional'] and any(i in it['options'] for i in m.get('likes') or []) for it in recipe['ingredients']):
            bonus += 15
            why = why or because
        if m.get('age') in ('toddler', 'child') and 'kid-friendly' in recipe['tags']:
            bonus += 10
    return bonus, why


def recommend(pantry=(), members=(), ratings=None, log=(), pins=(), filters=None, slot=None, date=None, now=None,
              extra_recipes=(), hidden=(), extra=None, only_vrat=False, fasting_applies=True, tz=INDIA, occasion=None, climate=None):
    """Best dishes for one meal on one day. Unlike suggest(), this also considers dishes you'd need to shop for.
    `occasion` (from occasion_on) puts special dishes first on Sundays and birthdays. `climate` (seasons.climate) brings
    up dishes that suit the season and the day's weather."""
    ratings, filters = ratings or {}, filters or {}
    now = now or now_ms()
    date = date or day_key(now, tz)
    pantry_ids = [p['id'] for p in pantry]
    soon_ids = [p['id'] for p in use_soon(pantry, now)]
    diners = list(members) if fasting_applies else [{**m, 'fasting': False} for m in members]
    weekday = weekday_of(date)
    mood = seasons.mood(date, climate)
    out = []
    for recipe in recipes_from(extra_recipes, hidden):
        if slot and not fits_slot(recipe, slot):
            continue
        if only_vrat and 'vrat' not in recipe['tags']:
            continue
        if filters.get('veg') and recipe['diet'] != 'veg':
            continue
        if filters.get('quick') and recipe['time'] > 20:
            continue
        if filters.get('healthy') and 'diabetic-friendly' not in recipe['tags']:
            continue
        if not nutrition_ok(recipe, filters):
            continue
        house = household_check(recipe, diners)
        if not house['ok']:
            continue
        m = match_recipe(recipe, pantry_ids, soon_ids)
        coverage = m['majorHave'] / max(1, m['majorTotal'])
        rep = repeat_check(recipe, log, date, pins, extra)
        goal = goal_score(recipe, diners)
        pin = next((p for p in pins if p['recipeId'] == recipe['id'] and p['weekday'] == weekday
                    and (not slot or not p.get('slot') or p['slot'] == slot)), None)
        rating = ratings.get(recipe['id'])
        special, special_why = _special_score(recipe, occasion)
        season, season_why = seasons.score(recipe, mood)
        season_why = season_why if season > 0 else None
        score = (coverage * 60 - len(m['majorMissing']) * 8 + len(m['usesSoon']) * 15 + m['optionalHave'] + special + season
                 + ((rating - 3) * 6 if rating else 0) + goal['bonus'] - rep['penalty'] + _hash(date + recipe['id']) % 9 + (200 if pin else 0))
        if 'vrat' in recipe['tags'] and not filters.get('vrat'):
            if only_vrat:
                score += 10 if ((recipe.get('nutrition') or {}).get('kcal') or 0) >= 180 else 0  # a meal, not just a side
            elif not any(m.get('fasting') for m in diners):
                score -= 20 if slot in ('lunch', 'dinner') else 8
        why = [w for w in (special_why, season_why) if w]
        if only_vrat:
            why.append(i18n.t('Good for your fast'))
        if pin:
            why.append(i18n.t('Your {day} favourite', day=i18n.t(WEEKDAYS[weekday])))
        if m['usesSoon']:
            why.append(i18n.t('Uses up {items}', items=_nice_list(m['usesSoon'])))
        why.extend(goal['why'])
        if rating and rating >= 4:
            why.append(i18n.t('Your family rated this highly'))
        if not m['majorMissing']:
            why.append(i18n.t('You have everything'))
        out.append({'recipe': recipe, **m, 'coverage': coverage, 'score': score, 'why': why[:3], 'repeat': rep, 'notes': house['notes'],
                    'seasonal': season_why})
    out.sort(key=lambda r: (-r['score'], r['recipe']['time']))
    return out


def keeps_festival_fasts(m):
    """Small children, and people who are pregnant or diabetic, keep their usual meals unless the family chooses otherwise."""
    return m.get('age') not in ('toddler', 'child') and not m.get('diabetic') and 'pregnancy' not in (m.get('goals') or [])


def fast_on(date, members=(), festivals=(), choices=None, not_kept=(), today=None):
    """Who fasts on a day, or None. What the family chose for that day wins (`choices`: {date: ['*'] for everyone, or names,
    or [] for nobody}). Otherwise it's everyone's weekly fast days, and festivals marked as fasts in the admin portal, except
    the ones this family doesn't keep (`not_kept`: festival ids)."""
    names = [m.get('name') for m in members]
    kept = [f for f in festivals if f['date'] == date and f.get('fast') and f['id'] not in not_kept]
    chosen = (choices or {}).get(date)
    if isinstance(chosen, list):
        everyone = '*' in chosen
        who = names if everyone else [n for n in names if n in chosen]
    else:
        everyone = bool(kept) and not names
        who = [m.get('name') for m in members if weekday_of(date) in (m.get('fastWeekdays') or [])
               or (kept and keeps_festival_fasts(m)) or (date == today and m.get('fasting'))]
    everyone = everyone or (bool(names) and len(who) == len(names))
    if not who and not everyone:
        return None
    return {'all': everyone, 'who': who, 'festival': ' and '.join(f['name'] for f in kept) or None,
            'key': 'all' if everyone else ', '.join(sorted(map(str, who)))}


def split_family(members, fast):
    """(the people fasting, the people eating as usual)"""
    if not fast:
        return [], list(members)
    fasting = [m for m in members if fast['all'] or m.get('name') in fast['who']]
    return fasting, [m for m in members if m not in fasting]


def main_item(recipe):
    """The ingredient a dish is built on: samak for Samak Pulao, potato for Vrat Wale Aloo."""
    return next((it['options'][0] for it in recipe['ingredients'] if not it['optional']), None)


def differently(rows, used):
    """The best dish not built on something already eaten that day (or simply the best), and note what it uses."""
    pick = next((r for r in rows if main_item(r['recipe']) not in used), rows[0] if rows else None)
    if pick:
        used.add(main_item(pick['recipe']))
    return [pick] if pick else []


def vrat_ideas(slot=None, **ctx):
    """Fasting dishes for a meal, best first. If none made for that meal suit them, any fasting dish."""
    args = {**ctx, 'only_vrat': True, 'fasting_applies': False}
    return recommend(**args, slot=slot) or (recommend(**args) if slot else [])


def birthday_sweet(date, members=(), fast=None, log=(), tz=INDIA, **rest):
    """A sweet for a birthday, anniversary or puja (prasad) that suits everyone eating it (a fasting sweet when everyone fasts), or None. Nobody who is
    diabetic is given one: the family's usual rule for sweets."""
    everyone_fasts = bool(fast and fast['all'])
    eaters = members if everyone_fasts else split_family(members, fast)[1]
    rows = recommend(**rest, members=eaters, date=date, log=log, only_vrat=everyone_fasts, fasting_applies=False, tz=tz)
    rows = [r for r in rows if 'sweet' in r['recipe']['tags'] and (everyone_fasts or 'dessert' in r['recipe']['meal'])]
    return rows[0]['recipe']['id'] if rows else None


def plan_week(start=None, days=7, existing=None, log=(), fasts=None, members=(), tz=INDIA, sundays=True, occasions=(), **rest):
    """Plan the week: {'YYYY-MM-DD': {breakfast, lunch, dinner, tiffins: {name: id}, locked: [...]}}.
    `fasts` is {date: fast_on(...)}. When everyone fasts, all three meals are fasting (vrat) dishes. When some do, the others
    eat as usual and the people fasting get their own `vrat` meals. `fastFor` says who it was planned for.
    Anything the family locked is kept and never overwritten (a fasting meal is locked as "vrat:lunch").
    Special days: on someone's birthday every meal is a special dish, with a sweet (`birthday`: their names, `sweet`: the dish);
    on Sundays breakfast and lunch are (`special`: 'sunday'), unless `sundays` is off. The family's own days (`occasions`, see
    occasions_on) show as `occasion`: {kind, name}: an anniversary or a puja gets special dishes and a sweet (a puja kept without
    onion or garlic has none all day), and exam days get lighter meals."""
    existing = existing or {}
    start = start or day_key(rest.get('now'), tz)
    plan = {}
    sim = list(log)

    def remember(recipe_id, date, slot):
        sim.append({'recipeId': recipe_id, 'date': date, 'slot': slot})

    for date, day in existing.items():
        for s in SLOTS:
            if day.get(s):
                remember(day[s], date, s)
            if (day.get('vrat') or {}).get(s):
                remember(day['vrat'][s], date, 'vrat:' + s)
    for i in range(days):
        date = add_days(start, i)
        old = existing.get(date) or {}
        locked = old.get('locked') or []
        day = {'locked': locked, 'tiffins': {}}
        fast = (fasts or {}).get(date)
        eating = members_on(date, members, occasions)  # the same people; on a puja day, with no onion or garlic
        fasting, usual = split_family(eating, fast)
        mains = set()  # what the fasting dishes of this day are built on
        for slot in SLOTS:
            if slot in locked and old.get(slot):
                day[slot] = old[slot]
                continue
            day_log = [e for e in sim if not (e['date'] == date and e['slot'] == slot)]
            if fast and fast['all']:
                ranked = differently(vrat_ideas(**rest, members=eating, slot=slot, date=date, log=day_log, tz=tz), mains)
            else:
                ranked = recommend(**rest, members=usual, slot=slot, date=date, log=day_log, fasting_applies=False, tz=tz,
                                   occasion=occasion_on(date, slot, members, sundays, occasions))
            day[slot] = ranked[0]['recipe']['id'] if ranked else None
            if ranked:
                remember(ranked[0]['recipe']['id'], date, slot)
        # School days: a separate, non-repeating lunchbox for each child who takes one.
        if 1 <= weekday_of(date) <= 5:
            for kid in (m for m in eating if m.get('tiffin')):
                tiffin_log = [{**e, 'slot': 'tiffin'} for e in sim if e['slot'] == 'tiffin:' + kid['name']]
                pick = vrat_ideas if kid.get('name') in {m.get('name') for m in fasting} else recommend
                occ = occasion_on(date, 'tiffin', members, False, occasions)
                extra_args = {'occasion': occ} if pick is recommend and occ['kind'] == 'exam' else {}  # a light lunchbox in exam week
                ranked = pick(**rest, members=[{**kid, 'fasting': False}], slot='tiffin', date=date, log=tiffin_log, tz=tz, **extra_args)
                if ranked:
                    day['tiffins'][kid['name']] = ranked[0]['recipe']['id']
                    remember(ranked[0]['recipe']['id'], date, 'tiffin:' + kid['name'])
        special = occasion_on(date, None, members, sundays, occasions)
        if special['kind'] == 'birthday':
            day['birthday'] = [str(m.get('name') or '') for m in special['who']]  # the phone says them in its language
        elif special['kind'] in ('anniversary', 'puja', 'exam'):
            day['occasion'] = {'kind': special['kind'], 'name': special['names']}
        if special['kind'] in ('birthday', 'anniversary', 'puja'):
            sweet = birthday_sweet(date, eating, fast, [e for e in sim if not (e['date'] == date and e['slot'] == 'sweet')], tz=tz, **rest)
            if sweet:
                day['sweet'] = sweet
                remember(sweet, date, 'sweet')
        elif special['kind'] == 'sunday' and not (fast and fast['all']):
            day['special'] = 'sunday'
        if fast:
            day['fastFor'] = fast['key']
            if fast['festival']:
                day['festival'] = fast['festival']
            if not fast['all']:  # fasting meals for the people fasting, so the others still eat as usual
                day['vrat'] = {}
                for slot in SLOTS:
                    if 'vrat:' + slot in locked and (old.get('vrat') or {}).get(slot):
                        day['vrat'][slot] = old['vrat'][slot]
                        continue
                    vrat_log = [e for e in sim if not (e['date'] == date and e['slot'] == 'vrat:' + slot)]
                    ranked = differently(vrat_ideas(**rest, members=fasting, slot=slot, date=date, log=vrat_log, tz=tz), mains)
                    if ranked:
                        day['vrat'][slot] = ranked[0]['recipe']['id']
                        remember(ranked[0]['recipe']['id'], date, 'vrat:' + slot)
        plan[date] = day
    return plan


PLAN_ASK = re.compile(r'\b(plan|planner|menu)\b')
PLAN_FOR = re.compile(r'\b(day|today|todays|tomorrow|tomorrows|week|weekly|meals?|breakfast|lunch|dinner|aaj|kal)\b')
NOT_A_PLAN_REQUEST = re.compile(r"\bplanned\b|what'?s (on |in )?(the |my |our )?(plan|menu)|what is (on |in )?(the |my |our )?(plan|menu)|show (me )?(the |my )?(plan|menu)")


def plan_request(text, now=None, tz=INDIA):
    """'Plan my day' / 'make a menu for tomorrow' / 'plan my week' -> {'kind': 'day'|'week', 'date': 'YYYY-MM-DD'}.
    Questions about the existing plan ("what's planned for tomorrow?") are not requests to plan."""
    q = str(text or '').lower()
    if not PLAN_ASK.search(q) or not PLAN_FOR.search(q) or NOT_A_PLAN_REQUEST.search(q):
        return None
    today = day_key(now, tz)
    if re.search(r'\bweek', q):
        return {'kind': 'week', 'date': today}
    return {'kind': 'day', 'date': add_days(today, 1) if re.search(r'\b(tomorrow|tomorrows|kal)\b', q) else today}


def chat_plan(text, plan=None, now=None, fasts=None, **ctx):
    """When someone asks Chef to plan, make the plan the same way the Plan tab does (no repeats, family rules,
    what's in the kitchen, locked meals kept): {'kind', 'days': {date: {breakfast, lunch, dinner, ...}}} or None."""
    req = plan_request(text, now, ctx.get('tz', INDIA))
    if not req:
        return None
    days = 7 if req['kind'] == 'week' else 1
    made = plan_week(start=req['date'], days=days, existing=plan or {}, fasts=fasts, **ctx)
    return {'kind': req['kind'], 'days': made}


OCCASION_SAID = {'anniversary': 'an anniversary, special dishes', 'puja': 'a puja at home, special dishes', 'exam': 'exam days, lighter meals'}


def plan_summary(made, extra=None, today=None):
    """Plain-text plan, for the built-in answer and for the AI to talk about."""
    lines = []
    for date, day in made['days'].items():
        meals = [(s, lookup(day.get(s), extra)) for s in SLOTS]
        meals = [(s, r) for s, r in meals if r]
        kcal = sum((r.get('nutrition') or {}).get('kcal') or 0 for _, r in meals)
        head = 'Today' if date == today else 'Tomorrow' if today and date == add_days(today, 1) else WEEKDAYS[weekday_of(date)] + ' ' + date[8:]
        vrat = [(s, r) for s in SLOTS if (r := lookup((day.get('vrat') or {}).get(s), extra))]
        if day.get('fastFor') == 'all':
            head += f" (fasting day{': ' + day['festival'] if day.get('festival') else ''}, all vrat dishes)"
        elif (day.get('occasion') or {}).get('kind') in OCCASION_SAID:  # no names: this text may go to the AI
            head += f" ({OCCASION_SAID[day['occasion']['kind']]})"
        elif day.get('special') == 'sunday':
            head += ' (Sunday special)'
        if sweet := lookup(day.get('sweet'), extra):  # a birthday sweet. Whose birthday isn't said: this text may go to the AI.
            meals.append(('sweet', sweet))
        lines.append(f"{head}: " + ', '.join(f"{SLOT_LABEL.get(s, s).lower()} {r['name']}" for s, r in meals) + (f" (about {kcal} kcal)" if kcal else '')
                     + (f"; for those fasting: {', '.join(f'{SLOT_LABEL[s].lower()} ' + r['name'] for s, r in vrat)}" if vrat else ''))
    return '\n'.join(lines)


def day_recipe_ids(day=None):
    day = day or {}
    return [i for i in [*(day.get(s) for s in SLOTS), day.get('sweet'), *(day.get('tiffins') or {}).values(),
                        *(day.get('vrat') or {}).values(), *(day.get('fast') or {}).values()] if i]  # `fast`: plans made by older versions


# ---------------------------------------------------- prep and leftovers
def prep_for(recipe):
    """What must be done the night before, so tomorrow's meals actually happen."""
    if recipe.get('prep'):
        return recipe['prep']
    uses = lambda id_: any(not it['optional'] and id_ in it['options'] for it in recipe['ingredients'])  # noqa: E731
    if uses('dosa_batter'):
        return 'Check you have batter. Fresh batter needs 8-12 hours to ferment.'
    if any(uses(i) for i in ('chicken', 'mutton', 'fish', 'prawns')):
        return 'If it is frozen, move it to the fridge tonight.'
    if uses('chickpeas'):
        return 'If using dry chana, soak it tonight.'
    return None


def prep_tonight(plan, date, extra=None):
    tomorrow = (plan or {}).get(add_days(date, 1))
    if not tomorrow:
        return []
    out, seen = [], set()
    for id_ in day_recipe_ids(tomorrow):
        r = lookup(id_, extra)
        text = r and prep_for(r)
        if text and id_ not in seen:
            seen.add(id_)
            out.append({'recipeId': id_, 'name': r['name'], 'text': text})
    return out


# After cooking: what could be left over, and what it can turn into tomorrow.
CHAINS = [
    ('leftover_rice', lambda r: base_of(r) == 'rice' and any('rice' in i['options'] for i in r['ingredients']), ['lemon_rice', 'curd_rice', 'tomato_rice']),
    ('leftover_dal', lambda r: any(not i['optional'] and any(o in ('toor_dal', 'moong_dal', 'masoor_dal') for o in i['options'])
                                   for i in r['ingredients']), ['dal_paratha']),
    ('leftover_roti', lambda r: any(not i['optional'] and 'atta' in i['options'] for i in r['ingredients']), ['chapati_upma']),
    ('leftover_sabzi', lambda r: ('lunch' in r['meal'] or 'dinner' in r['meal']) and 'vegetables' in groups_of(r), ['veg_cutlet']),
]


def leftover_chains(recipe):
    return [{'item': item, 'name': BY_ID[item]['name'], 'ideas': [RECIPE_BY_ID[i]['name'] for i in ideas if i in RECIPE_BY_ID]}
            for item, test, ideas in CHAINS if test(recipe)]


# ---------------------------------------------------- groceries
def plan_groceries(plan, start, days=7, pantry=(), extra=None):
    """Everything the plan needs that is not in the kitchen, with the dishes that need it."""
    have = {p['id'] for p in pantry} | set(ASSUMED)
    need = {}
    for i in range(days):
        for id_ in day_recipe_ids((plan or {}).get(add_days(start, i))):
            r = lookup(id_, extra)
            if not r:
                continue
            for it in _required(r):
                if any(o in have for o in it['options']):
                    continue
                dishes = need.setdefault(it['options'][0], [])
                if r['name'] not in dishes:
                    dishes.append(r['name'])
    rows = [{'id': k, 'name': _name(k), 'category': _category(k) or 'Other', 'dishes': v} for k, v in need.items()]
    return sorted(rows, key=lambda g: (g['category'].casefold(), g['name'].casefold()))


# ---------------------------------------------------- dashboard
GROUP_TEXT = {'greens': 'leafy greens', 'vegetables': 'vegetables', 'protein': 'protein', 'wholegrain': 'whole grains', 'fruit': 'fruit'}


def dashboard(history=(), now=None, days=7, extra=None, tz=INDIA):
    log = normalize_log(history, tz)
    today = day_key(now, tz)
    in_range = lambda e: 0 <= days_between(e['date'], today) < days  # noqa: E731
    recent = [e for e in log if in_range(e)]

    groups = {g: 0 for g in GROUP_TEXT}
    last_group = {}
    for e in log:
        r = lookup(e.get('recipeId'), extra) if e.get('recipeId') else None
        if not r:
            continue
        for g in groups_of(r):
            if in_range(e):
                groups[g] += 1
            gap = days_between(e['date'], today)
            if gap >= 0 and (g not in last_group or gap < last_group[g]):
                last_group[g] = gap

    counts = {}
    for e in log:
        key = e.get('recipeId') or e['name']
        row = counts.setdefault(key, {'id': e.get('recipeId'), 'name': e['name'], 'count': 0, 'last': e['date'], 'rating': None})
        row['count'] += 1
        if e['date'] > row['last']:
            row['last'] = e['date']
        if e.get('rating'):
            row['rating'] = e['rating']
    rows = list(counts.values())
    recent_names = list(dict.fromkeys(e.get('recipeId') or e['name'] for e in recent))
    variety = round(len(recent_names) / len(recent) * 100) if recent else None
    repeats = [{**counts[k], 'week': sum(1 for e in recent if (e.get('recipeId') or e['name']) == k)} for k in recent_names]
    repeats = sorted((r for r in repeats if r['week'] >= 3), key=lambda r: -r['week'])
    missed = [r for r in rows if r['id'] and ((r['rating'] or 0) >= 4 or r['count'] >= 3) and days_between(r['last'], today) >= 21]
    missed.sort(key=lambda r: r['last'])
    missed.sort(key=lambda r: -(r['rating'] or 0))

    # Friendly, useful nudges. Only say something when there is enough history to be fair.
    insights = []
    if len(log) >= 3:
        for g in ('greens', 'vegetables', 'protein'):
            gap = last_group.get(g)
            if gap is None:
                insights.append({'kind': 'tip', 'text': i18n.t('No {group} logged yet. Want to add some this week?', group=i18n.t(GROUP_TEXT[g])), 'group': g})
            elif gap >= 4:
                insights.append({'kind': 'tip', 'text': i18n.t('No {group} in {days} days. Want to add some tomorrow?', group=i18n.t(GROUP_TEXT[g]), days=gap), 'group': g})
        for r in repeats[:1]:
            insights.append({'kind': 'tip', 'text': i18n.t('{dish} was made {count} times this week. Time for a change?', dish=i18n.dish(r['id'], r['name']), count=r['week'])})
        for r in missed[:2]:
            insights.append({'kind': 'idea', 'text': i18n.t("You haven't made {dish} in {days} days. It was a family favourite.", dish=i18n.dish(r['id'], r['name']),
                                                            days=days_between(r['last'], today)), 'recipeId': r['id']})
        if variety is not None and variety >= 80 and len(recent) >= 5:
            insights.append({'kind': 'good', 'text': i18n.t('Lovely variety! {count} different dishes this week.', count=len(recent_names))})
        if groups['greens'] + groups['vegetables'] >= 4:
            insights.append({'kind': 'good', 'text': i18n.t('Plenty of vegetables on the table this week.')})

    by_day = {}
    for e in log:
        by_day.setdefault(e['date'], []).append(e)
    return {
        'total': len(log), 'weekCount': len(recent), 'variety': variety, 'groups': groups, 'lastGroup': last_group,
        'insights': insights, 'byDay': by_day, 'top': sorted(rows, key=lambda r: -r['count'])[:5],
        'saved': sum(len(h.get('saved') or []) for h in log), 'repeats': repeats, 'missed': missed,
    }


# ---------------------------------------------------- the family's calorie dashboard
NUTRIENTS = ('kcal', 'protein', 'carbs', 'fat', 'fibre')


def meal_nutrition(entry, extra=None):
    """Nutrition of one serving of a logged meal: what the family typed or the AI estimated for it (a biryani eaten out is
    richer than the recipe's), or else the recipe's."""
    n = entry.get('nutrition')
    if isinstance(n, dict) and isinstance(n.get('kcal'), (int, float)) and 0 < n['kcal'] < 5000:
        return {**{k: float(n.get(k) or 0) for k in NUTRIENTS}, 'source': n.get('source') or 'manual'}
    r = lookup(entry.get('recipeId'), extra) if entry.get('recipeId') else None
    if r and r.get('nutrition'):
        return {**{k: r['nutrition'].get(k, 0) for k in NUTRIENTS}, 'source': r['nutrition'].get('source', 'ballava')}
    return None


def calorie_dashboard(history=(), now=None, days=7, extra=None, tz=INDIA, plan=None, members=(), extra_recipes=(), hidden=()):
    """Calories for the family dashboard: one serving of each logged meal per day (a rough per-person guide),
    the split of protein, carbs and fat, calories by meal, every meal with its calories, the dishes that add the most,
    what's planned, and one lighter swap idea."""
    log = normalize_log(history, tz)
    today = day_key(now, tz)
    dates = [add_days(today, -i) for i in range(days - 1, -1, -1)]
    in_range = set(dates)
    per_day = {d: {**dict.fromkeys(NUTRIENTS, 0.0), 'meals': 0, 'counted': 0} for d in dates}
    slots, meals, dishes = {}, [], {}
    for e in log:
        if e['date'] not in in_range:
            continue
        n = meal_nutrition(e, extra)
        day = per_day[e['date']]
        day['meals'] += 1
        meals.append({'date': e['date'], 'slot': e.get('slot'), 'name': e.get('name'), 'recipeId': e.get('recipeId'), 'id': e.get('id'),
                      'out': e.get('out') is True,  # eaten out (a party, a restaurant)
                      **({k: round(n[k]) if k == 'kcal' else round(n[k], 1) for k in NUTRIENTS} if n else {}),
                      'source': n['source'] if n else None})
        if not n:
            continue
        day['counted'] += 1
        for k in NUTRIENTS:
            day[k] += n[k]
        slots.setdefault(e.get('slot') or 'other', []).append(n['kcal'])
        key = e.get('recipeId') or (e.get('name') or '').lower()
        row = dishes.setdefault(key, {'id': e.get('recipeId'), 'name': e.get('name'), 'times': 0, 'kcal': round(n['kcal']), 'totalKcal': 0})
        row['times'] += 1
        row['totalKcal'] += round(n['kcal'])
    rows = [{'date': d, **{k: round(v) if k == 'kcal' else (round(v, 1) if isinstance(v, float) else v) for k, v in per_day[d].items()}}
            for d in dates]
    logged = [r for r in rows if r['counted']]
    totals = {k: sum(r[k] for r in logged) for k in ('protein', 'carbs', 'fat')}
    energy = 4 * totals['protein'] + 4 * totals['carbs'] + 9 * totals['fat']
    split = {k: round((4 if k != 'fat' else 9) * totals[k] / energy * 100) if energy else 0 for k in totals}
    avg = lambda key: round(sum(r[key] for r in logged) / len(logged), 1 if key != 'kcal' else None) if logged else None  # noqa: E731

    # What's planned: calories for today and tomorrow, one serving of each planned meal. A meal they ate out instead (a party,
    # a restaurant) isn't cooked, so its planned dish doesn't count.
    plan = plan or {}
    ate_out = {(e['date'], e['slot']) for e in log if e.get('out') is True}

    def planned(d):
        ids = [plan.get(d, {}).get(s) for s in SLOTS if (d, s) not in ate_out]
        ns = [lookup(i, extra)['nutrition'] for i in ids if i and lookup(i, extra) and lookup(i, extra).get('nutrition')]
        return {'kcal': round(sum(n['kcal'] for n in ns)), 'meals': len(ns)} if ns else None

    return {
        'days': rows, 'today': next(r for r in rows if r['date'] == today), 'avgKcal': avg('kcal'), 'avgProtein': avg('protein'),
        'daysLogged': len(logged), 'macros': {**{k: round(v) for k, v in totals.items()}, 'split': split},
        'bySlot': {s: round(sum(v) / len(v)) for s, v in slots.items()},
        'meals': sorted(meals, key=lambda m: (m['date'], SLOTS.index(m['slot']) if m['slot'] in SLOTS else 9), reverse=True),
        'dishes': sorted(dishes.values(), key=lambda d: -d['totalKcal'])[:10],
        'uncounted': sum(1 for m in meals if m.get('kcal') is None),
        'planned': {'today': planned(today), 'tomorrow': planned(add_days(today, 1))},
        'swap': lighter_swap(dishes, extra, members, extra_recipes, hidden),
    }


def lighter_swap(dishes, extra=None, members=(), extra_recipes=(), hidden=()):
    """The dish adding the most calories this week, and a lighter dish for the same meal that suits the family."""
    for d in sorted(dishes.values(), key=lambda d: -d['totalKcal']):
        heavy = lookup(d['id'], extra) if d['id'] else None
        if not heavy or d['kcal'] < 350:
            continue
        meals = set(heavy['meal']) - {'side', 'dessert'}
        heavy_ids = {o for it in heavy['ingredients'] for o in it['options']}
        best = None
        for r in recipes_from(extra_recipes, hidden):
            n = r.get('nutrition') or {}
            if r['id'] == heavy['id'] or not meals & set(r['meal']) or n.get('kcal') is None or n['kcal'] > d['kcal'] - 120:
                continue
            if n.get('protein', 0) < 6 or not household_check(r, [{**m, 'fasting': False} for m in members])['ok']:
                continue
            shared = len(heavy_ids & {o for it in r['ingredients'] for o in it['options']})
            if not best or shared > best[0]:
                best = (shared, r)
        if best:
            r = best[1]
            return {'from': {'id': heavy['id'], 'name': heavy['name'], 'kcal': d['kcal']},
                    'to': {'id': r['id'], 'name': r['name'], 'kcal': r['nutrition']['kcal']}, 'saves': d['kcal'] - r['nutrition']['kcal']}
    return None


# ---------------------------------------------------- sharing with a house cook
MENU_WORDS = {
    'en': {'hello': "Today's menu", 'tomorrow': "Tomorrow's menu", 'breakfast': 'Breakfast', 'lunch': 'Lunch', 'dinner': 'Dinner',
           'note': 'Special portions', 'listen': 'Tap to listen'},
    'hi': {'hello': 'आज का मेन्यू', 'tomorrow': 'कल का मेन्यू', 'breakfast': 'नाश्ता', 'lunch': 'दोपहर का खाना', 'dinner': 'रात का खाना',
           'note': 'खास ध्यान दें', 'listen': 'सुनने के लिए दबाएँ'},
    'te': {'hello': 'ఈ రోజు మెనూ', 'tomorrow': 'రేపటి మెనూ', 'breakfast': 'అల్పాహారం', 'lunch': 'మధ్యాహ్న భోజనం', 'dinner': 'రాత్రి భోజనం',
           'note': 'ప్రత్యేక గమనిక', 'listen': 'వినడానికి నొక్కండి'},
    'ta': {'hello': 'இன்றைய மெனு', 'tomorrow': 'நாளைய மெனு', 'breakfast': 'காலை உணவு', 'lunch': 'மதிய உணவு', 'dinner': 'இரவு உணவு',
           'note': 'சிறப்பு குறிப்பு', 'listen': 'கேட்க தொடவும்'},
}


def menu_message(day, lang='en', members=(), extra=None, tomorrow=False):
    """The day's menu for a house cook, all in the cook's language (dish names too), for WhatsApp and for reading aloud."""
    w = MENU_WORDS.get(lang, MENU_WORDS['en'])
    day = day or {}
    token = i18n.use(lang)
    try:
        t = i18n.t
        name = lambda r: i18n.dish(r['id'], r['name'])  # noqa: E731
        lines, notes = [w['tomorrow' if tomorrow else 'hello'] + ':'], []
        if day.get('fastFor') == 'all':
            lines.append(t('Vrat') + (f" ({t(day['festival'])})" if day.get('festival') else ''))
        for s in SLOTS:
            r = day.get(s) and lookup(day[s], extra)
            if not r:
                continue
            lines.append(f"{w[s]}: {name(r)}")
            notes.extend(f"{p['who']} ({name(r)}): {' '.join(p['tips'])}" for p in plates_for(r, members))
        if (r := lookup(day.get('sweet'), extra)):
            lines.append(t('Sweet: {dish}', dish=name(r)))
        for who, id_ in (day.get('tiffins') or {}).items():
            if r := lookup(id_, extra):
                lines.append(t('Tiffin, {who}: {dish}', who=who, dish=name(r)))
        vrat = [f"{w[s]} {name(r)}" for s in SLOTS if (r := lookup((day.get('vrat') or {}).get(s), extra))]
        if vrat:
            lines.append(t('Vrat, {who}: {dishes}', who=day.get('fastFor'), dishes=', '.join(vrat)))
        if notes:
            lines.extend(['', w['note'] + ':', *notes[:6]])
        return '\n'.join(lines)
    finally:
        i18n.done(token)


# ---------------------------------------------------- Ask Ballava
NUTRITION_WORDS = ('calorie', 'kcal', 'nutrition', 'protein', 'carb', 'fat in', 'fibre', 'fiber', 'healthy')
HOW_WORDS = ('how do', 'how to', 'how can', 'fix', 'too ', 'sticky', 'salty', 'burnt', 'burned', 'soggy', 'bitter', 'watery', 'mushy',
             'lumpy', 'curdled', 'split', 'sour', 'raw taste', 'went wrong', 'save it', 'rescue')


VRAT_ASK = re.compile(r'\b(vrat|vratam|vratham|fasting|upvas|upvaas|upavas|upavasam|ekadashi|phalahar|falahar|farali|nomu|nomulu|(?:on|for|my|our|during) (?:a |the )?fast)\b')


DESCRIPTORS = {'punjabi', 'instant', 'quick', 'easy', 'one-pot', 'homestyle', 'home-style', 'simple', 'classic', 'everyday', 'plain',
               'south', 'north', 'indian', 'style', 'special', 'healthy', 'spicy', 'crispy', 'soft'}


def recipe_names(r):
    """Every way people might name a dish: 'Punjabi Chole' is also 'chole' (its id) and 'One-Pot Chicken Pulao' is 'chicken pulao'."""
    names = {r['name'].lower(), r['id'].replace('_', ' '), *(a.strip().lower() for a in (r.get('alt') or '').split(' / '))}
    names.add(' '.join(w for w in r['name'].lower().split() if w not in DESCRIPTORS))
    names.update(i18n.words(lang).get(f"r:{r['id']}", '') for lang in i18n.LANGS)  # 'आलू पराठा', 'ఆలూ పరాటా', 'ஆலு பராத்தா'
    return {n for n in names if len(n) > 3}


def mentioned_recipe(q, extra_recipes=(), hidden=()):
    """The recipe a question names ('calories in dal tadka?', 'how do I make chole'), preferring the longest name that matches.
    A name inside a longer dish's name doesn't count: 'masala dosa' is not Dosa, and 'chole bhature' is not Chole."""
    q = str(q or '').lower()
    best = None
    for r in recipes_from(extra_recipes, hidden):
        for name in recipe_names(r):
            if (not best or len(name) > best[0]) and dishnames.names_exactly(q, name):
                best = (len(name), r)
    return best[1] if best else None


def not_in_book(dish, ai_busy=False, **ctx):
    """The built-in answer for a dish that isn't in the recipe book by that name. If the book has kinds of it ('paratha': Aloo
    Paratha...), those. Otherwise say so honestly: never a different dish in its place, at most a plainer form of it that the
    book has (Dosa for masala dosa), clearly named as that."""
    diners = [{**m, 'fasting': False} for m in ctx.get('members') or []]
    book = [r for r in recipes_from(ctx.get('extra_recipes') or (), ctx.get('hidden') or ()) if household_check(r, diners)['ok']]
    t = i18n.t
    kinds = [r for r in book if dishnames.dish_matches(dish, r['name'], r.get('alt'))][:3]
    if kinds:
        names = [i18n.dish(r['id'], r['name']) for r in kinds]
        listed = names[0] if len(names) == 1 else ', '.join(names[:-1]) + t(' and ') + names[-1]
        return {'reply': t('The recipe book has {dishes}. Tap one for the full recipe and steps.', dishes=listed), 'dishes': [r['id'] for r in kinds]}
    plainer = dishnames.simpler_dishes(dish, book, recipe_names)[:2]
    lines = [t("{dish} isn't in the recipe book yet, so I can't give you its exact recipe from here.", dish=dish[:1].upper() + dish[1:]),
             t("Please ask again in a minute: Chef's AI will give you the full recipe.") if ai_busy
             else t("With Chef's AI switched on, I can give you its full recipe and tell you what to buy.")]
    if plainer:
        lines.append(t('A plainer dish in the recipe book: {dishes}.', dishes=t(' or ').join(i18n.dish(r['id'], r['name']) for r in plainer)))
    return {'reply': '\n'.join(lines), 'dishes': [r['id'] for r in plainer]}


def _nice_names(people):
    names = [m.get('name') or 'Someone' for m in people]
    return names[0] if len(names) == 1 else ', '.join(names[:-1]) + ' and ' + names[-1]


def assistant_reply(text, plan=None, now=None, tz=INDIA, current=None, ai_busy=False, **ctx):
    """The built-in assistant (used when AI is off or busy). It knows the family, the plan, the kitchen and
    the calories of every dish. ctx: pantry, members, ratings, log, pins, extra_recipes, hidden, extra.
    `current` is the recipe the user is looking at, if any. `ai_busy`: the AI is on but couldn't answer just now."""
    q = str(text or '').lower()
    plan = plan or {}
    now = now or now_ms()
    today = day_key(now, tz)
    extra = ctx.get('extra')
    name_of = lambda id_: (lookup(id_, extra) or {}).get('name')  # noqa: E731
    members = ctx.get('members') or []
    fasting = [m for m in members if m.get('fasting')]
    usual = [m for m in members if not m.get('fasting')]

    def ideas(slot=None, **over):
        """Today's ideas: fasting dishes when everyone fasts; otherwise for the people eating as usual."""
        args = {**ctx, 'date': today, 'now': now, 'tz': tz, **over}
        if fasting and not usual:
            return vrat_ideas(slot, **args)
        return recommend(**{**args, 'members': usual}, slot=slot, fasting_applies=False)

    def vrat_rows(slot=None):
        return vrat_ideas(slot, **{**ctx, 'members': fasting or members, 'date': today, 'now': now, 'tz': tz})

    def dish_lines(rows):
        return '\n'.join(f"{n}. {r['recipe']['name']} ({r['recipe']['time']} min){', ' + r['why'][0].lower() if r['why'] else ''}"
                         for n, r in enumerate(rows[:3], 1))

    asks = lambda *words: any(w in q for w in words)  # noqa: E731
    named = mentioned_recipe(q, ctx.get('extra_recipes') or (), ctx.get('hidden') or ())
    # A dish they named that isn't in the book ('chicken biryani'): answered honestly, never with a dish that shares a word.
    wanted = None if named else dishnames.asked_dish(q)
    new_dish = wanted if wanted and (dishnames.is_dish(wanted) or dishnames.asked_recipe_of(q)) else None
    found_now = parse_ingredients(q)['found']
    wants_list = asks('high protein', 'high-protein', 'protein rich', 'protein-rich', 'more protein', 'low calorie', 'low-calorie',
                      'less calorie', 'light ', 'lose weight', 'weight loss', 'diet food')

    if asks(*NUTRITION_WORDS) and not wants_list:
        # "Calories in dal tadka?" (a named dish), "calories in paneer?" (an ingredient), or "calories in this?" (the open recipe)
        if new_dish and dishnames.is_dish(new_dish):
            return {'reply': f"{new_dish[:1].upper() + new_dish[1:]} isn't in the recipe book yet, so I don't have its calories. "
                             + ("Ask again in a minute and Chef's AI will estimate them." if ai_busy else "Chef's AI can estimate them when it's on."),
                    'dishes': []}
        about = named or (None if found_now else current)
        if about and about.get('nutrition'):
            n = about['nutrition']
            extra_line = ' (The AI estimated this.)' if n.get('source') == 'ai' else ''
            return {'reply': f"{about['name']}: {nutrition_summary(n)}. The whole dish (serves {n['serves']}) is about "
                             f"{n['totalKcal']} kcal.{extra_line}\nThese are estimates: oil, portion size and brands change them.",
                    'dishes': [about['id']] if about is not current else []}
        lines = [f"{BY_ID[i]['name']}: {round(BY_ID[i]['nutrition']['kcal'])} kcal, protein {BY_ID[i]['nutrition']['protein']} g "
                 f"per 100 g" for i in found_now[:4] if (BY_ID.get(i) or {}).get('nutrition')]
        if lines:
            return {'reply': '\n'.join(lines) + '\n(Approximate values.)'}
    if wants_list:
        protein = asks('protein')
        slot = 'breakfast' if asks('breakfast', 'nashta') else 'lunch' if asks('lunch') else 'dinner' if asks('dinner', 'tonight') else None
        rows = ideas(slot, filters={'protein' if protein else 'light': True})
        # Protein-rich: most protein for the calories. Light: fewest calories. Both from the family's best matches.
        n = lambda r: r['recipe']['nutrition']  # noqa: E731
        rows = sorted(rows[:12], key=lambda r: -n(r)['protein'] / max(1, n(r)['kcal']) if protein else n(r)['kcal'])[:3]
        if rows:
            head = f'Protein-rich ideas ({PROTEIN_G} g or more a serving):' if protein else f'Lighter ideas ({LIGHT_KCAL} kcal or less a serving):'
            return {'reply': head + '\n' + '\n'.join(
                        f"{n}. {r['recipe']['name']}: {r['recipe']['nutrition']['kcal']} kcal, protein {round(r['recipe']['nutrition']['protein'])} g"
                        for n, r in enumerate(rows, 1)), 'dishes': [r['recipe']['id'] for r in rows]}
    if named and not wants_list:
        # "How do I make dal tadka?" / "chicken curry recipe": exactly that dish, and what's missing for it.
        missing = [_name(o[0]) for o in match_recipe(named, [p['id'] for p in ctx.get('pantry') or []])['missing']]
        n = named.get('nutrition') or {}
        house = household_check(named, [{**m, 'fasting': False} for m in ctx.get('members') or []])
        lines = [f"{named['name']}: {named['time']} min, serves {named['serves']}"
                 + (f", about {n['kcal']} kcal a serving" if n.get('kcal') is not None else '') + '.',
                 f"You're missing: {', '.join(missing)}." if missing else 'You have everything you need.',
                 'Tap below for the full recipe and steps.']
        if not house['ok']:
            lines.insert(1, f"Please note: {house['reason']}.")
        return {'reply': '\n'.join(lines), 'dishes': [named['id']]}
    if new_dish:
        return not_in_book(new_dish, ai_busy, **ctx)
    if asks(*HOW_WORDS) and not named:
        fixes = find_rescue(q)
        if fixes and len(fixes) < len(RESCUES):
            r = fixes[0]
            tips = '\n'.join(f'- {f}' for f in r['fixes'][:4])
            return {'reply': f"{r['title']}:\n{tips}" + (f"\nMyth check: {r['myth']}" if r.get('myth') else '')}

    if VRAT_ASK.search(q) and not named:
        slot = 'breakfast' if asks('breakfast', 'nashta') else 'lunch' if asks('lunch') else 'dinner' if asks('dinner', 'tonight') else None
        rows = vrat_rows(slot)[:4]
        if rows:
            return {'reply': 'Fasting (vrat) dishes that suit you:\n' + '\n'.join(
                        f"{n}. {r['recipe']['name']} ({r['recipe']['time']} min)" for n, r in enumerate(rows, 1))
                    + '\nEvery family keeps a fast a little differently, so skip anything yours avoids.',
                    'dishes': [r['recipe']['id'] for r in rows]}
    if asks('tomorrow', 'kal'):
        day = plan.get(add_days(today, 1)) or {}
        names = [f'{SLOT_LABEL[s]}: {name_of(day[s])}' for s in SLOTS if day.get(s)]
        if names:
            return {'reply': "Tomorrow's plan:\n" + '\n'.join(names)}
        return {'reply': 'Nothing is planned for tomorrow yet. Open the Plan tab and tap "Plan my week".'}
    if asks('prep', 'soak', 'tonight i', 'ready for'):
        prep = prep_tonight(plan, today, extra)
        return {'reply': '\n'.join(f"{p['name']}: {p['text']}" for p in prep) if prep else 'Nothing to prepare tonight.'}
    if asks('tiffin', 'lunchbox', 'lunch box', 'dabba'):
        rows = recommend(**ctx, slot='tiffin', date=today, now=now, fasting_applies=False, tz=tz)
        return {'reply': 'Good tiffin ideas:\n' + dish_lines(rows), 'dishes': [r['recipe']['id'] for r in rows[:3]]}
    slot = ('breakfast' if asks('breakfast', 'nashta') else 'lunch' if asks('lunch') else 'dinner' if asks('dinner', 'tonight', 'raat')
            else slot_now(now, tz) if asks('cook', 'make', 'banau', 'banaun', 'what should') else None)
    found = parse_ingredients(q)['found']
    if slot and not found:
        planned = (plan.get(today) or {}).get(slot)
        rows = ideas(slot)
        if fasting and not usual:
            return {'reply': f"It's a fasting day, so for {SLOT_LABEL[slot].lower()} I'd suggest:\n{dish_lines(rows)}", 'dishes': [r['recipe']['id'] for r in rows[:3]]}
        head = f'Your plan says {name_of(planned)}. Other good options:' if planned else f'For {SLOT_LABEL[slot].lower()}, I\'d suggest:'
        dishes = [r['recipe']['id'] for r in rows[:3]]
        tail = ''
        if fasting:
            vrat = vrat_rows(slot)[:2]
            tail = f"\nFor {_nice_names(fasting)} (fasting): {', '.join(r['recipe']['name'] for r in vrat)}" if vrat else ''
            dishes += [r['recipe']['id'] for r in vrat]
        return {'reply': f'{head}\n{dish_lines(rows)}{tail}', 'dishes': dishes}
    if found:
        # The things they named, plus what's already in the kitchen. Dishes using more of the named things come first.
        kitchen = [{'id': i} for i in found] + [p for p in ctx.get('pantry') or [] if p.get('id') not in found]
        result = suggest(pantry=kitchen, members=ctx.get('members') or [],
                         extra_recipes=ctx.get('extra_recipes') or [], hidden=ctx.get('hidden') or [])
        rows = result['ready'] + result['almost']
        uses = lambda r: sum(1 for i in found if any(i in it['options'] for it in r['recipe']['ingredients']))  # noqa: E731
        pick = sorted((r for r in rows if uses(r)), key=lambda r: (-uses(r), bool(r['majorMissing']), -r['score']))[:3]
        if pick:
            def status(r):
                return f", needs {', '.join(_name(o[0]) for o in r['majorMissing'])}" if r['majorMissing'] else ''
            return {'reply': f"With {', '.join(_name(i) for i in found)} you could make:\n"
                             + '\n'.join(f"{n}. {r['recipe']['name']} ({r['recipe']['time']} min{status(r)})" for n, r in enumerate(pick, 1)),
                    'dishes': [r['recipe']['id'] for r in pick]}
    return {'reply': 'I can answer simple questions right now. Try "What should I cook tonight?", "Tiffin ideas", '
                     '"Calories in dal tadka?", "High protein dinner", "Rice is too sticky" or "I have paneer and spinach".'}
