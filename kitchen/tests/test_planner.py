"""Tests for the planner (kitchen/planner.py): no repeats, family diets, weekly plans, dashboard."""
import re
from datetime import datetime, timedelta, timezone

from kitchen.engine import ALL_RECIPES, RECIPE_BY_ID, household_check
from kitchen import engine, i18n
from kitchen.planner import (SLOTS, TIFFIN_IDS, add_days, assistant_reply, base_of, birthday_of, birthdays_on, dashboard, day_key, day_recipe_ids,
                             days_between, members_on, occasion_on, occasions_on,
                             fast_on, goal_score, groups_of, leftover_chains, mains_of, menu_message, normalize_log, plan_groceries,
                             plan_week, plates_for, prep_for, prep_tonight, recommend, repeat_check, slot_now)

R = RECIPE_BY_ID
MONDAY = '2026-11-09'
IST = timezone(timedelta(hours=5, minutes=30))
NOW = int(datetime(2026, 11, 9, 12, 0, tzinfo=IST).timestamp() * 1000)
KITCHEN = [{'id': i} for i in ['rice', 'toor_dal', 'moong_dal', 'onion', 'tomato', 'potato', 'atta', 'curd', 'egg', 'turmeric', 'cumin',
                               'mustard_seeds', 'red_chilli_powder', 'coriander_powder', 'poha', 'peas', 'spinach', 'green_chilli', 'ginger', 'garlic', 'lemon']]


def logged(rid, days_ago, **extra):
    return {'recipeId': rid, 'name': R[rid]['name'] if rid in R else rid, 'date': add_days(MONDAY, -days_ago), 'slot': 'dinner', **extra}


def test_enough_recipes_for_a_varied_week():
    for slot in SLOTS:
        assert len([r for r in ALL_RECIPES if slot in r['meal']]) >= 25, slot
    assert len([r for r in ALL_RECIPES if 'vrat' in r['tags']]) >= 5
    for rid in TIFFIN_IDS:
        assert rid in R


def test_dates_work_across_months_and_time_zones():
    assert add_days('2026-11-30', 1) == '2026-12-01'
    assert days_between('2026-11-30', '2026-12-02') == 2
    assert day_key(NOW) == MONDAY
    # 11:30 pm in India on Monday is still Monday for the family, even though it is Monday 6 pm in London.
    late = int(datetime(2026, 11, 9, 23, 30, tzinfo=IST).timestamp() * 1000)
    assert day_key(late, tz=-330) == MONDAY
    assert day_key(late, tz=0) == MONDAY
    early = int(datetime(2026, 11, 10, 1, 0, tzinfo=IST).timestamp() * 1000)
    assert day_key(early, tz=-330) == '2026-11-10'
    assert day_key(early, tz=0) == MONDAY  # the same moment, but a UTC server would call it Monday
    assert slot_now(int(datetime(2026, 11, 9, 8, 0, tzinfo=IST).timestamp() * 1000)) == 'breakfast'


def test_knows_what_a_dish_is_about():
    assert 'potato' in mains_of(R['aloo_gobi']) and 'onion' not in mains_of(R['aloo_gobi'])
    assert base_of(R['lemon_rice']) == 'rice'
    assert base_of(R['aloo_paratha']) == 'wheat'
    assert 'greens' in groups_of(R['palak_paneer'])
    assert 'protein' in groups_of(R['dal_tadka'])
    assert 'protein' not in groups_of(R['jeera_rice'])


def test_same_dish_pushed_down_more_when_recent():
    p = lambda d: repeat_check(R['dal_tadka'], [logged('dal_tadka', d)], MONDAY)['penalty']  # noqa: E731
    assert p(1) > p(5) > p(10) > 0
    assert p(20) == 0
    assert '1 day ago' in repeat_check(R['dal_tadka'], [logged('dal_tadka', 1)], MONDAY)['reasons'][0]


def test_same_main_ingredient_counts_as_a_repeat():
    log = [logged('aloo_gobi', 1)]
    r = repeat_check(R['jeera_aloo'], log, MONDAY)
    assert r['penalty'] > 0 and 'potato' in r['reasons'][0].lower()
    assert repeat_check(R['fish_curry'], log, MONDAY)['penalty'] == 0


def test_rice_at_every_meal_is_noticed():
    log = [{'recipeId': 'lemon_rice', 'date': MONDAY, 'slot': 'lunch'}]
    assert repeat_check(R['veg_pulao'], log, MONDAY)['penalty'] >= 10


def test_recommendations_avoid_what_was_just_eaten():
    first = recommend(pantry=KITCHEN, slot='dinner', date=MONDAY, now=NOW)[0]['recipe']['id']
    nxt = recommend(pantry=KITCHEN, slot='dinner', date=MONDAY, now=NOW, log=[{'recipeId': first, 'date': add_days(MONDAY, -1), 'slot': 'dinner'}])
    assert nxt[0]['recipe']['id'] != first


def test_pinned_tradition_is_not_a_repeat_and_comes_first():
    pins = [{'recipeId': 'rajma_masala', 'weekday': 0, 'slot': 'lunch'}]
    sunday = add_days(MONDAY, 6)
    log = [{'recipeId': 'rajma_masala', 'date': add_days(sunday, -7), 'slot': 'lunch'}]
    assert repeat_check(R['rajma_masala'], log, sunday, pins)['penalty'] == 0
    top = recommend(pantry=KITCHEN, slot='lunch', date=sunday, now=NOW, pins=pins, log=log)[0]
    assert top['recipe']['id'] == 'rajma_masala' and 'Sun favourite' in top['why'][0]


def test_family_goals_change_the_ranking():
    assert goal_score(R['dal_palak'], [{'name': 'Amma', 'diabetic': True}])['bonus'] > goal_score(R['jeera_rice'], [{'name': 'Amma', 'diabetic': True}])['bonus']
    assert goal_score(R['hakka_noodles'], [{'name': 'Dad', 'goals': ['bp']}])['bonus'] < 0
    kid = goal_score(R['veg_sandwich'], [{'name': 'Riya', 'age': 'child'}])
    assert kid['bonus'] > 0 and 'Riya' in kid['why'][0]
    hates = goal_score(R['karela_fry'], [{'name': 'Ravi', 'dislikes': ['bitter_gourd']}])['bonus']
    loves = goal_score(R['karela_fry'], [{'name': 'Ravi', 'likes': ['bitter_gourd']}])['bonus']
    assert hates < loves


def test_family_safety_rules_always_win():
    veg = [{'name': 'Amma', 'diet': 'veg'}]
    rows = recommend(pantry=[{'id': i} for i in ['chicken', 'onion', 'tomato']], members=veg, slot='dinner', date=MONDAY, now=NOW)
    assert rows and all(r['recipe']['diet'] == 'veg' for r in rows)
    nuts = [{'name': 'Riya', 'allergies': ['nuts']}]
    assert all('nuts' not in r['recipe']['allergens'] for r in recommend(pantry=KITCHEN, members=nuts, date=MONDAY, now=NOW))


def test_pregnancy_hides_raw_sprouts():
    mum = [{'name': 'Sita', 'goals': ['pregnancy']}]
    assert household_check(R['sprouts_chaat'], mum)['ok'] is False
    assert household_check(R['sprouts_curry'], mum)['ok'] is True


def test_one_meal_many_plates():
    family = [{'name': 'Riya', 'age': 'toddler', 'spice': 1}, {'name': 'Dadaji', 'goals': ['bp'], 'age': 'senior', 'spice': 2},
              {'name': 'Amma', 'diabetic': True, 'spice': 2}, {'name': 'Ravi', 'spice': 3, 'dislikes': ['peanuts']}]
    plates = plates_for(R['kanda_poha'], family)
    tips = lambda who: ' '.join(next((p['tips'] for p in plates if p['who'] == who), []))  # noqa: E731
    assert 'before salt and chilli' in tips('Riya') and 'whole nuts' in tips('Riya')
    assert 'lightly' in tips('Dadaji')
    assert 'smaller portion' in tips('Amma')
    assert 'Leave out peanuts' in tips('Ravi')
    assert 'before adding chilli' in plates_for(R['mutton_curry'], [{'name': 'Sita', 'spice': 1}])[0]['tips'][0]
    assert plates_for(R['jeera_rice'], []) == []


def test_weekly_plan_has_21_different_meals():
    plan = plan_week(start=MONDAY, pantry=KITCHEN, now=NOW)
    ids = [d[s] for d in plan.values() for s in SLOTS]
    assert len(ids) == 21 and all(ids) and len(set(ids)) == 21


def test_weekly_plan_respects_the_whole_family():
    members = [{'name': 'Amma', 'diet': 'veg', 'noOnionGarlic': True, 'allergies': ['nuts']}]
    plan = plan_week(start=MONDAY, pantry=KITCHEN, now=NOW, members=members)
    for day in plan.values():
        for rid in day_recipe_ids(day):
            assert household_check(R[rid], members)['ok'], rid


def test_weekly_plan_keeps_locked_meals():
    first = plan_week(start=MONDAY, pantry=KITCHEN, now=NOW)
    first[MONDAY].update(dinner='chole', locked=['dinner'])
    again = plan_week(start=MONDAY, pantry=KITCHEN, now=NOW, existing=first)
    assert again[MONDAY]['dinner'] == 'chole'
    assert not any(day[s] == 'chole' for d, day in again.items() if d != MONDAY for s in SLOTS)


def test_tiffin_on_school_days_for_each_child_never_repeated():
    members = [{'name': 'Riya', 'age': 'child', 'tiffin': True}, {'name': 'Kabir', 'age': 'teen', 'tiffin': True, 'allergies': ['gluten']}, {'name': 'Amma'}]
    plan = plan_week(start=MONDAY, pantry=KITCHEN, now=NOW, members=members)
    week = list(plan)[:5]
    for kid in ('Riya', 'Kabir'):
        boxes = [plan[d]['tiffins'][kid] for d in week]
        assert all(boxes) and len(set(boxes)) == 5
    assert all('gluten' not in R[plan[d]['tiffins']['Kabir']]['allergens'] for d in week)
    assert plan[add_days(MONDAY, 5)]['tiffins'] == {} and plan[add_days(MONDAY, 6)]['tiffins'] == {}


def is_vrat(id_):
    return 'vrat' in R[id_]['tags']


def test_fasting_dishes_contain_only_fasting_food():
    dishes = [r for r in ALL_RECIPES if 'vrat' in r['tags']]
    for r in dishes:
        for it in r['ingredients']:
            if not it['optional']:
                assert all(i in engine.VRAT_OK for i in it['options']), (r['id'], it['options'])
    for slot in SLOTS:
        assert len([r for r in dishes if slot in r['meal']]) >= 8, f'enough variety for {slot}'


def test_everyone_fasting_gets_three_fasting_meals_that_day_only():
    family = [{'name': 'Amma', 'fastWeekdays': [1]}, {'name': 'Dad', 'fastWeekdays': [1]}]
    fasts = {MONDAY: fast_on(MONDAY, family)}
    assert fasts[MONDAY] == {'all': True, 'who': ['Amma', 'Dad'], 'festival': None, 'key': 'all'}
    plan = plan_week(start=MONDAY, pantry=KITCHEN, now=NOW, members=family, fasts=fasts)
    day = plan[MONDAY]
    assert all(is_vrat(day[s]) for s in SLOTS) and len({day[s] for s in SLOTS}) == 3
    assert day['fastFor'] == 'all' and 'vrat' not in day
    mains = [R[day[s]]['ingredients'][0]['options'][0] for s in SLOTS]
    assert len(set(mains)) == 3, f'not potatoes all day: {mains}'
    others = [plan[add_days(MONDAY, i)] for i in range(1, 7)]
    assert all('fastFor' not in d for d in others)
    # Fasting dishes aren't pushed on ordinary days.
    assert sum(is_vrat(d[s]) for d in others for s in ('lunch', 'dinner')) <= 1


def test_one_person_fasting_gets_their_own_meals_and_the_rest_eat_as_usual():
    family = [{'name': 'Dad', 'fastWeekdays': [1], 'diet': 'veg'}, {'name': 'Riya'}]
    fasts = {MONDAY: fast_on(MONDAY, family)}
    plan = plan_week(start=MONDAY, pantry=KITCHEN, now=NOW, members=family, fasts=fasts)
    day = plan[MONDAY]
    assert day['fastFor'] == 'Dad' and set(day['vrat']) == set(SLOTS)
    assert all(is_vrat(i) for i in day['vrat'].values()) and len(set(day['vrat'].values())) == 3
    assert not all(is_vrat(day[s]) for s in SLOTS)
    assert set(day['vrat'].values()) <= set(day_recipe_ids(day)), 'groceries and prep count the fasting meals too'
    assert 'vrat' not in plan[add_days(MONDAY, 1)]
    # A fasting meal the family locked stays.
    locked = {MONDAY: {**day, 'vrat': {**day['vrat'], 'lunch': 'danyachi_amti'}, 'locked': ['vrat:lunch']}}
    again = plan_week(start=MONDAY, days=1, pantry=KITCHEN, now=NOW, members=family, fasts=fasts, existing=locked)
    assert again[MONDAY]['vrat']['lunch'] == 'danyachi_amti'
    assert 'Vrat, Dad' in menu_message(day) and R[day['vrat']['dinner']]['name'] in menu_message(day)


def test_fasting_meals_respect_allergies_and_diet_rules():
    family = [{'name': 'Amma', 'allergies': ['nuts', 'dairy'], 'jain': True}]
    plan = plan_week(start=MONDAY, pantry=KITCHEN, now=NOW, members=family, fasts={MONDAY: fast_on(MONDAY, family, choices={MONDAY: ['*']})})
    for s in SLOTS:
        r = R[plan[MONDAY][s]]
        assert is_vrat(r['id']) and r['jainOk'] and not {'nuts', 'dairy'} & set(r['allergens']), r['id']


def test_a_locked_meal_stays_even_on_a_fasting_day():
    plan = plan_week(start=MONDAY, days=1, pantry=KITCHEN, now=NOW, fasts={MONDAY: fast_on(MONDAY, choices={MONDAY: ['*']})},
                     existing={MONDAY: {'lunch': 'dal_tadka', 'locked': ['lunch']}})
    assert plan[MONDAY]['lunch'] == 'dal_tadka' and is_vrat(plan[MONDAY]['dinner'])


def test_fasting_festivals_are_kept_unless_the_family_says_no():
    day = add_days(MONDAY, 2)
    festivals = [{'id': 'ek', 'name': 'Ekadashi', 'date': day, 'fast': True}, {'id': 'x', 'name': 'Bhogi', 'date': add_days(day, 1), 'fast': False}]
    fast = fast_on(day, [], festivals)
    assert fast == {'all': True, 'who': [], 'festival': 'Ekadashi', 'key': 'all'}
    assert fast_on(add_days(day, 1), [], festivals) is None, 'a festival that is not a fast'
    assert fast_on(day, [], festivals, not_kept=['ek']) is None
    plan = plan_week(start=MONDAY, pantry=KITCHEN, now=NOW, fasts={day: fast})
    assert plan[day]['festival'] == 'Ekadashi' and all(is_vrat(plan[day][s]) for s in SLOTS)
    assert 'Ekadashi' in menu_message(plan[day])
    # Small children, and people who are pregnant or diabetic, aren't put on a festival fast automatically...
    family = [{'name': 'Amma'}, {'name': 'Riya', 'age': 'child'}, {'name': 'Nani', 'diabetic': True}, {'name': 'Meera', 'goals': ['pregnancy']}]
    assert fast_on(day, family, festivals)['who'] == ['Amma']
    # ...but what the family chooses for the day always wins.
    assert fast_on(day, family, festivals, choices={day: ['Amma', 'Riya']})['who'] == ['Amma', 'Riya']
    assert fast_on(day, family, festivals, choices={day: ['*']})['all'] is True
    assert fast_on(day, family, festivals, choices={day: []}) is None


def test_choosing_a_fasting_day_and_skipping_a_weekly_one():
    family = [{'name': 'Amma', 'fastWeekdays': [1]}, {'name': 'Dad'}]
    assert fast_on(MONDAY, family)['key'] == 'Amma'
    assert fast_on(MONDAY, family, choices={MONDAY: []}) is None
    assert fast_on(add_days(MONDAY, 3), family) is None
    assert fast_on(add_days(MONDAY, 3), family, choices={add_days(MONDAY, 3): ['Dad']})['who'] == ['Dad']
    # A "Fasting today" tick from an older version counts for today only.
    assert fast_on(MONDAY, [{'name': 'Dad', 'fasting': True}], today=MONDAY)['all']
    assert fast_on(add_days(MONDAY, 1), [{'name': 'Dad', 'fasting': True}], today=MONDAY) is None


def test_built_in_chef_suggests_fasting_dishes():
    ask = lambda q, members: assistant_reply(q, pantry=KITCHEN, members=members, now=NOW)  # noqa: E731
    everyone = ask('What should I cook for dinner?', [{'name': 'Amma', 'fasting': True}])
    assert 'fasting day' in everyone['reply'] and everyone['dishes'] and all(is_vrat(d) for d in everyone['dishes'])
    some = ask('What should I cook for dinner?', [{'name': 'Amma', 'fasting': True}, {'name': 'Dad'}])
    assert 'For Amma (fasting)' in some['reply'] and not all(is_vrat(d) for d in some['dishes'])
    for q in ('What can I eat during my vrat?', 'nomulu recipes', 'ideas for my fast'):
        assert all(is_vrat(d) for d in ask(q, [])['dishes']) and ask(q, [])['dishes'], q
    assert not all(is_vrat(d) for d in ask('breakfast ideas, what should I make', [])['dishes'])


def test_prep_reminders():
    assert 'Soak' in prep_for(R['rajma_masala'])
    assert 'batter' in prep_for(R['idli']).lower()
    assert 'fridge' in prep_for(R['chicken_curry'])
    prep = prep_tonight({add_days(MONDAY, 1): {'lunch': 'rajma_masala', 'breakfast': 'jeera_rice'}}, MONDAY)
    assert [p['name'] for p in prep] == ['Rajma Masala']
    assert prep_tonight({}, MONDAY) == []


def test_leftover_chains():
    rice = leftover_chains(R['jeera_rice'])
    assert rice[0]['item'] == 'leftover_rice' and 'Lemon Rice' in rice[0]['ideas']
    assert any(c['item'] == 'leftover_dal' for c in leftover_chains(R['dal_tadka']))
    assert any(c['item'] == 'leftover_roti' for c in leftover_chains(R['aloo_paratha']))


def test_grocery_list_only_what_is_missing():
    groceries = plan_groceries({MONDAY: {'dinner': 'palak_paneer', 'lunch': 'matar_paneer'}}, MONDAY, pantry=[{'id': 'spinach'}])
    assert len(next(g for g in groceries if g['id'] == 'paneer')['dishes']) == 2
    assert not any(g['id'] in ('spinach', 'salt') for g in groceries)


def test_old_history_entries_still_work():
    entry = normalize_log([{'recipeId': 'idli', 'name': 'Idli', 'at': NOW}])[0]
    assert entry['date'] == MONDAY and entry['slot'] in SLOTS


def test_dashboard_is_calm_when_empty():
    d = dashboard([], now=NOW)
    assert d['total'] == 0 and d['variety'] is None and d['insights'] == []


def test_dashboard_spots_missing_greens_and_repeats():
    d = dashboard([logged('jeera_rice', 0), logged('jeera_rice', 1), logged('jeera_rice', 2), logged('dal_tadka', 3), logged('palak_paneer', 6)], now=NOW)
    text = ' | '.join(i['text'] for i in d['insights'])
    assert d['weekCount'] == 5 and d['groups']['greens'] == 1 and d['lastGroup']['greens'] == 6
    assert 'No leafy greens in 6 days' in text and 'Jeera Rice was made 3 times' in text
    assert d['variety'] == 60


def test_dashboard_remembers_forgotten_favourites():
    d = dashboard([logged('rajma_masala', 30, rating=5), logged('idli', 1), logged('dal_tadka', 2)], now=NOW)
    assert "haven't made Rajma Masala in 30 days" in ' '.join(i['text'] for i in d['insights'])
    assert d['missed'][0]['id'] == 'rajma_masala'


def test_dashboard_counts_meals_from_outside():
    d = dashboard([{'recipeId': None, 'name': 'Pizza (ordered)', 'date': MONDAY, 'slot': 'dinner'}], now=NOW)
    assert d['total'] == 1 and d['top'][0]['name'] == 'Pizza (ordered)'


def test_dashboard_praises_real_variety():
    ids = ['idli', 'dal_tadka', 'palak_paneer', 'poriyal', 'mixed_veg', 'kootu']
    d = dashboard([logged(i, n) for n, i in enumerate(ids)], now=NOW)
    assert any(i['kind'] == 'good' and 'variety' in i['text'] for i in d['insights'])


def test_menu_for_the_cook_in_their_language():
    day = {'breakfast': 'idli', 'lunch': 'dal_tadka', 'dinner': 'mutton_curry', 'tiffins': {'Riya': 'veg_sandwich'}}
    hi = menu_message(day, lang='hi', members=[{'name': 'Sita', 'spice': 1}])
    # All of it in the cook's language, dish names too, so it reads (and sounds) right: names of people stay as they are.
    assert 'आज का मेन्यू' in hi and 'नाश्ता: इडली' in hi and 'टिफ़िन, Riya: वेज सैंडविच' in hi and 'Sita (घर जैसी मटन करी)' in hi
    assert not re.search(r'Idli|Tiffin|Mutton', hi)
    assert 'ఈ రోజు మెనూ' in menu_message(day, lang='te') and 'అల్పాహారం: ఇడ్లీ' in menu_message(day, lang='te')
    assert 'இன்றைய மெனு' in menu_message(day, lang='ta')
    assert menu_message(day, lang='hi', tomorrow=True).startswith('कल का मेन्यू:')
    assert menu_message({**day, 'sweet': 'gajar_halwa'}).splitlines()[4] == 'Sweet: Gajar ka Halwa'
    assert i18n.current() == 'en', 'the request language is put back'


def test_ask_ballava_answers_common_questions():
    plan = {MONDAY: {'dinner': 'dal_tadka'}, add_days(MONDAY, 1): {'lunch': 'rajma_masala'}}
    ask = lambda q, **kw: assistant_reply(q, pantry=KITCHEN, plan=kw.get('plan', plan), now=NOW, log=[])['reply']  # noqa: E731
    assert 'Your plan says Dal Tadka' in ask('What should I cook tonight?')
    assert 'tiffin ideas' in ask('tiffin ideas')
    assert 'Rajma Masala' in ask("what's for tomorrow?")
    assert 'Soak' in ask('what should I prep tonight')
    assert 'Palak Paneer' in ask('I have paneer and spinach')
    assert 'Try "What should I cook tonight?"' in ask('hello')
    assert 'Plan my week' in ask('tomorrow', plan={})


def test_ask_ballava_answers_food_questions_without_ai():
    """The questions the old keyword matcher got wrong: calories, protein, fixes, and two named ingredients."""
    ask = lambda q, **kw: assistant_reply(q, pantry=KITCHEN, now=NOW, log=[], **kw)  # noqa: E731
    kcal = R['dal_tadka']['nutrition']['kcal']
    assert f'Dal Tadka: about {kcal} kcal per serving' in ask('How many calories in dal tadka?')['reply']
    assert 'Curd Rice: about' in ask('Is curd rice healthy?')['reply']
    assert 'Paneer: 265 kcal' in ask('calories in paneer')['reply']
    assert 'Kanda Poha: about' in ask('calories in this?', current=R['kanda_poha'])['reply'], 'the open recipe'
    protein = ask('Give me a high protein lunch')
    assert protein['reply'].startswith('Protein-rich ideas') and all(R[i]['nutrition']['protein'] >= 12 for i in protein['dishes'])
    light = ask('light dinner ideas for weight loss')
    assert light['dishes'] and all(R[i]['nutrition']['kcal'] <= 400 for i in light['dishes'])
    assert 'Spread it on a plate' in ask('My rice is too sticky')['reply'], 'a Bachao fix'
    eggs = ask('what can I make with egg and onion')
    assert eggs['dishes'] and all('egg' in {o for it in R[i]['ingredients'] for o in it['options']} for i in eggs['dishes'][:2])


def test_calorie_dashboard_adds_up_and_suggests_a_lighter_swap():
    from kitchen.planner import calorie_dashboard
    hist = [logged('aloo_paratha', d, slot='breakfast') for d in range(3)] + [logged('dal_tadka', 0, slot='lunch')]
    hist.append({'name': 'Samosa from the shop', 'date': MONDAY, 'slot': 'snack', 'nutrition': {'kcal': 260, 'protein': 4, 'carbs': 30, 'fat': 14}})
    d = calorie_dashboard(hist, now=NOW, days=7, plan={MONDAY: {'dinner': 'palak_paneer'}}, members=[{'name': 'A', 'diet': 'veg'}])
    paratha, dal = R['aloo_paratha']['nutrition']['kcal'], R['dal_tadka']['nutrition']['kcal']
    assert d['today']['kcal'] == paratha + dal + 260 and d['today']['counted'] == 3
    assert d['daysLogged'] == 3 and d['avgKcal'] == round((3 * paratha + dal + 260) / 3)
    assert sum(d['macros']['split'].values()) in (99, 100, 101)
    assert d['dishes'][0]['name'] == 'Aloo Paratha' and d['dishes'][0]['times'] == 3
    assert d['planned']['today'] == {'kcal': R['palak_paneer']['nutrition']['kcal'], 'meals': 1}
    swap = d['swap']
    assert swap['from']['id'] == 'aloo_paratha' and swap['saves'] >= 120 and {'breakfast', 'lunch'} & set(R[swap['to']['id']]['meal'])
    assert R[swap['to']['id']]['diet'] == 'veg', 'the swap suits the family'


def test_dishes_are_recognised_by_their_everyday_names():
    from kitchen.planner import mentioned_recipe
    for q, rid in [('how do i make chole?', 'chole'), ('chicken pulao recipe', 'chicken_pulao'), ('calories in ragi dosa', 'ragi_dosa'),
                   ('how to make dosa', 'plain_dosa'), ('give me palak paneer', 'palak_paneer'), ('dal tadka', 'dal_tadka')]:
        assert (mentioned_recipe(q) or {}).get('id') == rid, q
    assert mentioned_recipe('i have curd and rice') is None, 'ingredients are not dish names'


def test_plan_requests_are_told_apart_from_questions():
    from kitchen.planner import plan_request
    today, tomorrow = MONDAY, add_days(MONDAY, 1)
    asks = lambda q: plan_request(q, now=NOW)  # noqa: E731
    assert asks('Plan my day') == {'kind': 'day', 'date': today}
    assert asks('make a menu for tomorrow') == {'kind': 'day', 'date': tomorrow}
    assert asks('Plan my week') == {'kind': 'week', 'date': today}
    assert asks('aaj ka plan banao') == {'kind': 'day', 'date': today}
    for q in ["What's planned for tomorrow?", 'show me the plan', "what's on the menu today", 'How do I make dal tadka?', 'plan']:
        assert asks(q) is None, q


def test_names_dish():
    from kitchen.engine import names_dish
    assert names_dish('give me chicken biryani', 'Chicken Biryani')
    assert names_dish('chicken biryani please', 'Easy Chicken Biryani')
    assert not names_dish('something with eggs', 'Quick Egg Tomato Rice')
    assert not names_dish('chicken biryani', 'Quick Egg Tomato Rice'), 'a different dish is not what they asked for'


def test_ask_ballava_respects_the_family():
    kw = dict(pantry=[{'id': i} for i in ['chicken', 'onion', 'tomato']], members=[{'name': 'Amma', 'diet': 'veg'}], now=NOW, log=[])
    assert 'chicken' not in assistant_reply('dinner ideas', **kw)['reply'].lower()
    assert 'Chicken' not in assistant_reply('I have chicken and onion', **kw)['reply'].split('make:')[-1]


# ---- special days: Sundays and birthdays
SUNDAY = add_days(MONDAY, 6)
WEDNESDAY = add_days(MONDAY, 2)


def is_special(id_):
    return 'special' in R[id_]['tags']


def test_sunday_breakfast_and_lunch_are_special_dishes():
    plan = plan_week(start=MONDAY, pantry=KITCHEN, now=NOW)
    sunday = plan[SUNDAY]
    assert sunday['special'] == 'sunday' and is_special(sunday['breakfast']) and is_special(sunday['lunch'])
    assert 'breakfast' not in R[sunday['lunch']]['meal'], 'a proper Sunday lunch, not a breakfast dish that also does for lunch'
    assert not any(is_special(plan[d][s]) for d in plan if d != SUNDAY for s in SLOTS), 'kept for Sunday, not used up on weekdays'
    assert all('special' not in plan[d] for d in plan if d != SUNDAY)
    assert len({d[s] for d in plan.values() for s in SLOTS}) == 21, 'still no repeats'
    # A vegetarian family gets vegetarian specials
    members = [{'name': 'Amma', 'diet': 'veg'}]
    veg = plan_week(start=MONDAY, pantry=KITCHEN, now=NOW, members=members)[SUNDAY]
    assert is_special(veg['lunch']) and household_check(R[veg['lunch']], members)['ok']
    # Swapping Sunday lunch offers special dishes first, and says why
    rows = recommend(pantry=KITCHEN, slot='lunch', date=SUNDAY, now=NOW, occasion=occasion_on(SUNDAY, 'lunch'))
    assert is_special(rows[0]['recipe']['id']) and rows[0]['why'][0] == 'Sunday special'
    # Dinner after the big lunch is an ordinary one
    assert occasion_on(SUNDAY, 'dinner')['kind'] == 'everyday'
    # Settings -> Sunday specials off: an ordinary Sunday
    assert 'special' not in plan_week(start=MONDAY, pantry=KITCHEN, now=NOW, sundays=False)[SUNDAY]
    assert occasion_on(SUNDAY, 'lunch', sundays=False)['kind'] == 'everyday'


def test_a_birthday_gets_special_meals_and_a_sweet():
    family = [{'name': 'Asha', 'age': 'child', 'dob': '2017-11-11', 'likes': ['paneer']}, {'name': 'Dad'}]
    plan = plan_week(start=MONDAY, pantry=KITCHEN, now=NOW, members=family)
    day = plan[WEDNESDAY]
    assert day['birthday'] == ['Asha'] and all(is_special(day[s]) for s in SLOTS)
    assert 'sweet' in R[day['sweet']]['tags'] and day['sweet'] in day_recipe_ids(day), 'the sweet counts for groceries too'
    assert [d for d in plan if plan[d].get('birthday')] == [WEDNESDAY] and not any(plan[d].get('sweet') for d in plan if d != WEDNESDAY)
    rows = recommend(pantry=KITCHEN, slot='lunch', date=WEDNESDAY, now=NOW, members=family, occasion=occasion_on(WEDNESDAY, 'lunch', family))
    assert "For Asha's birthday" in rows[0]['why']
    assert occasion_on(WEDNESDAY, None, [*family, {'name': 'Ravi', 'dob': '2017-11-11'}])['names'] == 'Asha and Ravi'


def test_birthday_dates():
    assert birthday_of({'dob': '2017-11-11'}) == (11, 11)
    for bad in ('2017-02-30', '2017-13-01', 'soon', '', None, '11/11/2017'):
        assert birthday_of({'dob': bad}) is None, bad
    leapling = [{'name': 'Dev', 'dob': '2016-02-29'}]
    assert birthdays_on('2027-02-28', leapling) == leapling, '29 February is kept on the 28th in other years'
    assert birthdays_on('2028-02-28', leapling) == [] and birthdays_on('2028-02-29', leapling) == leapling
    assert birthdays_on('not a date', leapling) == []


def test_no_birthday_sweet_for_a_diabetic_and_a_fast_comes_first():
    plan = plan_week(start=MONDAY, pantry=KITCHEN, now=NOW, members=[{'name': 'Nani', 'diabetic': True, 'dob': '1950-11-11'}])
    assert plan[WEDNESDAY]['birthday'] == ['Nani'] and 'sweet' not in plan[WEDNESDAY]
    # Everyone fasting on the birthday: fasting dishes all day, and a fasting sweet
    family = [{'name': 'Amma', 'dob': '1970-11-11', 'fastWeekdays': [3]}]
    day = plan_week(start=MONDAY, pantry=KITCHEN, now=NOW, members=family, fasts={WEDNESDAY: fast_on(WEDNESDAY, family)})[WEDNESDAY]
    assert all(is_vrat(day[s]) for s in SLOTS) and is_vrat(day['sweet']) and day['birthday'] == ['Amma']
    # Everyone fasting on a Sunday: no Sunday special that day
    family = [{'name': 'Amma', 'fastWeekdays': [0]}, {'name': 'Dad', 'fastWeekdays': [0]}]
    day = plan_week(start=MONDAY, pantry=KITCHEN, now=NOW, members=family, fasts={SUNDAY: fast_on(SUNDAY, family)})[SUNDAY]
    assert all(is_vrat(day[s]) for s in SLOTS) and 'special' not in day


# ---- the family's own days: anniversaries, a puja at home, exam days
ANNIVERSARY = {'kind': 'anniversary', 'name': 'Amma & Appa', 'date': '2001-11-10', 'yearly': True}
PUJA = {'kind': 'puja', 'name': 'Satyanarayan puja', 'date': WEDNESDAY, 'yearly': False, 'noOnionGarlic': True}
EXAMS = {'kind': 'exam', 'name': '', 'date': add_days(MONDAY, 3), 'end': add_days(MONDAY, 4), 'who': ['Riya']}
KIDS = [{'name': 'Amma'}, {'name': 'Riya', 'age': 'child', 'tiffin': True}]


def uses_onion_or_garlic(id_):
    return any(o in ('onion', 'garlic') for it in R[id_]['ingredients'] if not it['optional'] for o in it['options'])


def test_an_anniversary_comes_every_year_with_special_dishes_and_a_sweet():
    assert occasions_on('2026-11-10', [ANNIVERSARY]) == [ANNIVERSARY] and occasions_on('2000-11-10', [ANNIVERSARY]) == [], 'not before the wedding'
    leap = {**ANNIVERSARY, 'date': '2004-02-29'}
    assert occasions_on('2027-02-28', [leap]) and not occasions_on('2028-02-28', [leap]) and occasions_on('2028-02-29', [leap])
    plan = plan_week(start=MONDAY, pantry=KITCHEN, now=NOW, members=KIDS, occasions=[ANNIVERSARY])
    day = plan['2026-11-10']
    assert day['occasion'] == {'kind': 'anniversary', 'name': 'Amma & Appa'} and all(is_special(day[s]) for s in SLOTS)
    assert 'sweet' in R[day['sweet']]['tags']
    rows = recommend(pantry=KITCHEN, slot='lunch', date='2026-11-10', now=NOW, occasion=occasion_on('2026-11-10', 'lunch', KIDS, True, [ANNIVERSARY]))
    assert rows[0]['why'][0] == "For Amma & Appa's anniversary"
    # A birthday on the same day comes first
    assert occasion_on('2026-11-10', None, [{'name': 'Riya', 'dob': '2018-11-10'}], True, [ANNIVERSARY])['kind'] == 'birthday'


def test_a_puja_day_has_no_onion_or_garlic_and_a_sweet_for_prasad():
    plan = plan_week(start=MONDAY, pantry=KITCHEN, now=NOW, members=KIDS, occasions=[PUJA])
    day = plan[WEDNESDAY]
    assert day['occasion'] == {'kind': 'puja', 'name': 'Satyanarayan puja'} and day['sweet']
    assert not any(uses_onion_or_garlic(i) for i in day_recipe_ids(day)), 'the meals, the lunchbox and the sweet'
    assert any(uses_onion_or_garlic(plan[d][s]) for d in plan if d != WEDNESDAY for s in SLOTS), 'only that day'
    assert all(m['noOnionGarlic'] for m in members_on(WEDNESDAY, KIDS, [PUJA])) and members_on(MONDAY, KIDS, [PUJA]) == KIDS
    # A family that cooks onion and garlic on that puja day
    kept = plan_week(start=MONDAY, pantry=KITCHEN, now=NOW, members=KIDS, occasions=[{**PUJA, 'noOnionGarlic': False}])
    assert members_on(WEDNESDAY, KIDS, [{**PUJA, 'noOnionGarlic': False}]) == KIDS and kept[WEDNESDAY]['occasion']['kind'] == 'puja'
    # Every year, if they keep it every year
    assert occasions_on(add_days(WEDNESDAY, 365), [{**PUJA, 'yearly': True}]) and not occasions_on(add_days(WEDNESDAY, 365), [PUJA])


def test_exam_days_get_lighter_meals_and_lunchboxes():
    def kcal(i):
        return (R[i].get('nutrition') or {}).get('kcal') or 0
    plan = plan_week(start=MONDAY, pantry=KITCHEN, now=NOW, members=KIDS, occasions=[EXAMS])
    plain = plan_week(start=MONDAY, pantry=KITCHEN, now=NOW, members=KIDS)
    exam_days = [EXAMS['date'], EXAMS['end']]
    for d in exam_days:
        assert plan[d]['occasion'] == {'kind': 'exam', 'name': 'Riya'} and 'sweet' not in plan[d]
        assert all(kcal(plan[d][s]) < 650 and not is_special(plan[d][s]) for s in SLOTS), {s: plan[d][s] for s in SLOTS}
    assert sum(kcal(plan[d][s]) for d in exam_days for s in SLOTS) <= sum(kcal(plain[d][s]) for d in exam_days for s in SLOTS)
    assert 'occasion' not in plan[add_days(MONDAY, 5)]
    rows = recommend(pantry=KITCHEN, slot='dinner', date=EXAMS['date'], now=NOW, occasion=occasion_on(EXAMS['date'], 'dinner', KIDS, True, [EXAMS]))
    assert 'Light for exam days' in rows[0]['why']
    # Exam days on a Sunday: lighter meals, not the big Sunday lunch
    sunday_exams = {**EXAMS, 'date': SUNDAY, 'end': SUNDAY}
    assert occasion_on(SUNDAY, 'lunch', KIDS, True, [sunday_exams])['kind'] == 'exam'
