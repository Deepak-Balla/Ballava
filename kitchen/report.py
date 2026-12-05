"""The family's week at the table, in a few lines to share on WhatsApp: leafy greens, vegetables and protein (how many days
of the last 7 had them), sweets and fried food, dishes that came round again and again, and a tip or two for next week.

It reads the food diary, and for the days before today it also counts planned meals nobody logged, as the kitchen's stock
count does (kitchen/groceries.py), so families who plan but rarely log still get a fair picture. One serving per dish, in
food groups (planner.groups_of): a friendly nudge, not a medical report. Nothing here goes to the AI.
"""
from . import i18n, planner, seasons

GROUPS = ('greens', 'veg', 'protein', 'wholegrain', 'fruit')
GOAL = {'greens': 4, 'veg': 5, 'protein': 5}  # days out of 7 that make a good week
MOST = {'sweets': 3, 'fried': 2}              # more than this in a week gets a tip
ENOUGH = 5                                    # meals needed before there's a report
LINE = {'greens': '🥬 Leafy greens: {n} of 7 days', 'veg': '🥕 Vegetables: {n} of 7 days', 'protein': '🫘 Protein: {n} of 7 days',
        'wholegrain': '🌾 Whole grains: {n} of 7 days', 'fruit': '🍌 Fruit: {n} of 7 days'}


def week_meals(log, plan, today, extra=None):
    """(the 7 dates, the meals eaten): what was logged, and planned meals of past days that weren't."""
    start = planner.add_days(today, -6)
    dates = [planner.add_days(start, i) for i in range(7)]
    meals, logged = [], set()
    for e in log:
        if start <= e['date'] <= today:
            recipe = planner.lookup(e.get('recipeId'), extra) if e.get('recipeId') else None
            meals.append({'date': e['date'], 'recipe': recipe, 'name': str(e.get('name') or (recipe or {}).get('name') or ''), 'planned': False})
            logged.add((e['date'], e.get('slot')))
    for date in dates[:-1]:
        day = plan.get(date) if isinstance(plan.get(date), dict) else {}
        for slot, id_ in [*((s, day.get(s)) for s in planner.SLOTS), ('snack', day.get('sweet'))]:
            recipe = planner.lookup(id_, extra) if isinstance(id_, str) else None
            if recipe and (date, slot) not in logged:
                meals.append({'date': date, 'recipe': recipe, 'name': recipe['name'], 'planned': True})
    return dates, meals


def weekly(ctx, plan=None, now=None, ideas=True):
    """The report for the 7 days up to today, or None when fewer than ENOUGH meals were logged or planned.
    `ctx` is api.context(...) (with 'climate' for better ideas); `ideas` adds dishes to try in the tips."""
    plan = plan if isinstance(plan, dict) else {}
    today = planner.day_key(now, ctx['tz'])
    dates, meals = week_meals(ctx['log'], plan, today, ctx['extra'])
    if len(meals) < ENOUGH:
        return None
    groups = {d: set() for d in dates}
    sweets = fried = 0
    counts = {}
    for m in meals:
        r = m['recipe']
        if r:
            found = set(planner.groups_of(r))
            groups[m['date']] |= found | ({'veg'} if found & {'greens', 'vegetables'} else set())
            sweets += 'sweet' in r['tags'] or 'dessert' in r['meal']
            fried += 'fried' in seasons.kinds_of(r)
        key = r['id'] if r else m['name'].strip().lower()
        if key:
            row = counts.setdefault(key, {'id': r['id'] if r else None, 'name': i18n.dish(r['id'], r['name']) if r else m['name'], 'times': 0})
            row['times'] += 1
    days = {g: sum(1 for d in dates if g in groups[d]) for g in GROUPS}
    repeats = sorted((c for c in counts.values() if c['times'] >= 3), key=lambda c: -c['times'])[:2]
    tips = _tips(ctx, days, sweets, fried, repeats, {m['recipe']['id'] for m in meals if m['recipe']}, today, ideas)
    good = all(days[g] >= n for g, n in GOAL.items()) and sweets <= MOST['sweets'] and fried <= MOST['fried'] and not repeats
    text = [i18n.t(LINE[g], n=days[g]) for g in GROUPS]
    text.append(i18n.t('🍬 Sweets: {sweets} · 🍟 Fried: {fried}', sweets=sweets, fried=fried))
    text.extend(i18n.t('🔁 {dish}: {n} times this week', dish=c['name'], n=c['times']) for c in repeats)
    text.extend('👉 ' + tip for tip in tips)
    return {'from': dates[0], 'to': today, 'meals': len(meals), 'planned': sum(m['planned'] for m in meals),
            'days': days, 'goal': GOAL, 'sweets': sweets, 'fried': fried, 'repeats': repeats, 'tips': tips, 'good': good, 'text': text}


def _tips(ctx, days, sweets, fried, repeats, eaten, today, ideas):
    """At most two things to do next week, the biggest gap first."""
    ranked = []

    def dishes(group):
        if not ideas:
            return ''
        if not ranked:  # worked out once, only when a tip needs dishes
            ranked.extend(planner.recommend(**ctx, date=planner.add_days(today, 1), fasting_applies=False))
        picks = [r['recipe'] for r in ranked if group in planner.groups_of(r['recipe']) and r['recipe']['id'] not in eaten
                 and set(r['recipe']['meal']) & {'breakfast', 'lunch', 'dinner'}][:2]
        eaten.update(r['id'] for r in picks)  # the next tip suggests other dishes
        return i18n.t(' or ').join(i18n.dish(r['id'], r['name']) for r in picks)

    tips = []
    for group, words, with_dishes in (
            ('greens', 'Add leafy greens on {n} more days next week.', 'Add leafy greens on {n} more days next week, like {dishes}.'),
            ('protein', 'Add dal, paneer, eggs or sprouts on {n} more days next week.',
             'Add dal, paneer, eggs or sprouts on {n} more days next week, like {dishes}.'),
            ('veg', 'Add a vegetable on {n} more days next week.', 'Add a vegetable on {n} more days next week, like {dishes}.')):
        gap = GOAL[group] - days[group]
        if gap > 0:
            names = dishes('vegetables' if group == 'veg' else group)
            tips.append(i18n.t(with_dishes, n=gap, dishes=names) if names else i18n.t(words, n=gap))
    if sweets > MOST['sweets']:
        tips.append(i18n.t('{n} sweets this week. Keep a few for special days.', n=sweets))
    if fried > MOST['fried']:
        tips.append(i18n.t('{n} fried dishes this week. Try roasting or an air fryer for a few.', n=fried))
    if repeats:
        tips.append(i18n.t('{dish} came {n} times. Time for something new?', dish=repeats[0]['name'], n=repeats[0]['times']))
    return tips[:2] or [i18n.t('A well-balanced week. Keep it up!')]
