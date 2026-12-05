"""Seasonal and weather picks: sarson ka saag and gajar halwa in winter, cooling food in the heat, pakodas when it rains.

What a day calls for (`mood`) comes from two things:
- The month, India's way: winter (December to February), summer (March to May), the monsoon (June to September) and
  the mild months after it. Families whose phones keep another part of the world's time skip this: their seasons differ.
- The forecast for the family's city, if they picked one in Settings (kitchen/weather.py): rain, a hot day or a cold one.
  When there is a forecast, it wins over the month.
The planner (planner.recommend) gives dishes that suit the day a nudge, with the reason ("Warming for winter"). Dishes made
from one season's produce (sarson ka saag, aam panna) hardly come up out of it. Families can switch all this off in Settings.
"""
import functools
import re

from . import i18n, weather
from .nutrition import DEEP_FRY

SEASON_OF_MONTH = {12: 'winter', 1: 'winter', 2: 'winter', 3: 'summer', 4: 'summer', 5: 'summer',
                   6: 'monsoon', 7: 'monsoon', 8: 'monsoon', 9: 'monsoon', 10: 'autumn', 11: 'autumn'}
# Time zones (minutes, as phones give them) where India's seasons hold: Pakistan (-300) to Bangladesh (-360).
SOUTH_ASIA = range(-360, -299)

# Dishes from the recipe book for each kind of day. Family and AI recipes are judged by what's in them (kinds_of).
WARMING = {'sarson_ka_saag', 'gajar_halwa', 'bajra_roti', 'jowar_roti', 'methi_dal', 'dal_palak', 'rajma_masala', 'thepla',
           'ragi_porridge', 'aloo_paratha', 'veg_paratha', 'dal_paratha', 'palak_paneer', 'moong_khichdi', 'gatte_sabzi', 'mooli_bhurji',
           'pongal', 'bisi_bele', 'sooji_halwa', 'pepper_chicken', 'dal_dhokli', 'kala_chana_curry', 'matar_paneer', 'peas_pulao'}
COOLING = {'curd_rice', 'cucumber_raita', 'kachumber', 'lemon_rice', 'coconut_rice', 'mango_lassi', 'fruit_curd_bowl', 'masala_chaas',
           'aam_panna', 'samak_curd_rice', 'banana_smoothie', 'sprouts_chaat', 'kadhi', 'lauki_chana', 'turai_sabzi', 'avial',
           'mint_chutney', 'karela_fry'}
RAINY = {'onion_pakoda', 'veg_cutlet', 'corn_chaat', 'masala_noodles', 'beetroot_tikki', 'tomato_rasam', 'moong_khichdi', 'pappu_charu',
         'sambar', 'dal_dhokli', 'masala_omelette', 'egg_bhurji', 'sabudana_vada'}
# Made from one season's produce: these hardly come up in other months.
IN_SEASON = {'sarson_ka_saag': {11, 12, 1, 2, 3}, 'gajar_halwa': {11, 12, 1, 2, 3}, 'aam_panna': {3, 4, 5, 6}, 'mango_lassi': {4, 5, 6, 7}}
WARMING_INGREDIENTS = {'bajra', 'jowar', 'makki_atta', 'mustard_greens', 'methi', 'sesame'}
COOLING_INGREDIENTS = {'curd', 'cucumber', 'raw_mango', 'watermelon', 'mint'}

BONUS = 12            # a dish that suits the day
IN_SEASON_BONUS = 8   # ...and more for one made from this season's produce
OUT_OF_SEASON = -30
HOT_C, COLD_DAY_C, COLD_NIGHT_C, RAIN_MM = 35, 22, 12, 4
# An ordinary day by the forecast still feels like its season when the weather agrees: cool mornings in winter (Hyderabad,
# Bengaluru, Kolkata), a warm afternoon in summer. Chennai's 22 °C December nights don't count as winter.
COOL_NIGHT_C, WARM_DAY_C = 18, 32
RAIN_CODES = set(range(51, 68)) | set(range(80, 83)) | set(range(95, 100))  # WMO weather codes: drizzle, rain, showers, storms


def climate(city='', tz=-330, on=True):
    """What the planner needs to know about seasons and weather, or None when they shouldn't count."""
    if not on:
        return None
    try:
        months = int(tz) in SOUTH_ASIA
    except (TypeError, ValueError):
        months = False
    found = weather.forecast(city) if city else {}
    if not months and not found:
        return None
    return {'months': months, 'forecast': found, 'city': city if found else ''}


def mood(date, climate):
    """What one day calls for: {'season', 'weather' (that day's forecast, or None), 'rainy', 'hot', 'cold', 'monsoon',
    'wintry', 'summery'}. `hot` and `cold` are the weather's own (a hot or cold day), or the month's when there's no
    forecast; `wintry` and `summery` are an ordinary day by the forecast that still feels like its season."""
    if not climate or not isinstance(date, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', date):
        return None
    month = int(date[5:7])
    season = SEASON_OF_MONTH.get(month) if climate['months'] else None
    f = (climate.get('forecast') or {}).get(date)
    if f:
        rainy = f['rain'] >= RAIN_MM or (f['rain'] >= 1 and (f['chance'] >= 60 or f['code'] in RAIN_CODES))
        hot = f['max'] >= HOT_C
        cold = not hot and (f['max'] <= COLD_DAY_C or f['min'] <= COLD_NIGHT_C)
        ordinary = not (rainy or hot or cold)
        wintry = ordinary and season == 'winter' and f['min'] <= COOL_NIGHT_C
        summery = ordinary and season == 'summer' and f['max'] >= WARM_DAY_C
    else:
        rainy, hot, cold = False, season == 'summer', season == 'winter'
        wintry = summery = False
    return {'date': date, 'month': month, 'season': season, 'weather': f, 'rainy': rainy, 'hot': hot, 'cold': cold,
            'monsoon': season == 'monsoon' and not f, 'wintry': wintry, 'summery': summery}


@functools.lru_cache(maxsize=2048)
def _fried(steps):
    return bool(DEEP_FRY.search(steps))


def kinds_of(recipe):
    """Which kinds of day a dish suits: 'warming', 'cooling', 'rainy' (and 'fried', for deep-fried dishes)."""
    rid = recipe.get('id')
    tags = recipe.get('tags') or []
    required = {o for it in recipe.get('ingredients') or [] if not it.get('optional') for o in it.get('options') or []}
    fried = _fried(' '.join(str(s.get('text') or '') for s in recipe.get('steps') or [] if isinstance(s, dict)).lower())
    kinds = set()
    if rid in WARMING or required & WARMING_INGREDIENTS:
        kinds.add('warming')
    if rid in COOLING or ('no-cook' in tags and required & COOLING_INGREDIENTS) or required & {'raw_mango', 'watermelon'}:
        kinds.add('cooling')
    if rid in RAINY or (fried and 'snack' in (recipe.get('meal') or [])):
        kinds.add('rainy')
    if fried:
        kinds.add('fried')
    return kinds


def score(recipe, m):
    """(bonus, why) for a dish on a day with mood `m`."""
    if not m:
        return 0, None
    months = IN_SEASON.get(recipe.get('id'))
    if months and m['season'] is not None and m['month'] not in months:
        return OUT_OF_SEASON, None
    kinds = kinds_of(recipe)
    extra = IN_SEASON_BONUS if months else 0
    bonus, why = 0, None
    if m['rainy'] and 'rainy' in kinds:
        bonus, why = BONUS + extra, i18n.t('For a rainy day')
    elif (m['cold'] or m['wintry']) and 'warming' in kinds:
        bonus, why = BONUS + extra, i18n.t('Warming for a cold day') if m['weather'] and m['cold'] else i18n.t('Warming for winter')
    elif (m['hot'] or m['summery']) and 'cooling' in kinds:
        bonus, why = BONUS + extra, i18n.t('Cooling for a hot day') if m['weather'] and m['hot'] else i18n.t('Cooling for summer')
    elif m['monsoon'] and 'rainy' in kinds:
        bonus, why = BONUS // 2, i18n.t('A monsoon favourite')
    elif months:
        bonus, why = extra, i18n.t('In season now')
    if (m['hot'] or m['summery']) and not m['rainy']:
        bonus -= (8 if 'fried' in kinds else 0) + (6 if 'warming' in kinds else 0)
    return bonus, why


ICONS = ((0, '☀️'), (2, '🌤️'), (3, '☁️'), (48, '🌫️'), (57, '🌦️'), (67, '🌧️'), (77, '🌨️'), (82, '🌧️'), (99, '⛈️'))


def describe(m):
    """A day's weather for the screens: {'icon', 'text', 'kind'} (kind: 'rainy', 'hot', 'cold' or None). None without a forecast."""
    f = m and m['weather']
    if not f:
        return None
    temp = f"{f['min']}–{f['max']}°C"
    kind = 'rainy' if m['rainy'] else 'hot' if m['hot'] else 'cold' if m['cold'] else None
    label = {'rainy': i18n.t('Rain likely'), 'hot': i18n.t('Hot day'), 'cold': i18n.t('Cold day')}.get(kind)
    icon = {'rainy': '🌧️', 'hot': '🔥', 'cold': '❄️'}.get(kind) or next((i for code, i in ICONS if f['code'] <= code), '🌤️')
    return {'icon': icon, 'text': f'{label} · {temp}' if label else temp, 'kind': kind}


def heading(m):
    """The title for today's seasonal picks, or None when the day doesn't call for anything special. With the city's
    forecast there's always one, so the Dashboard shows the weather even on an ordinary day."""
    if not m:
        return None
    if m['weather']:
        kind = 'rainy' if m['rainy'] else 'hot' if m['hot'] else 'cold' if m['cold'] else 'winter' if m['wintry'] else 'summer' if m['summery'] else ''
        return {'rainy': i18n.t('🌧️ Rain today: something hot and crisp'), 'hot': i18n.t('🔥 A hot day: keep it cool'),
                'cold': i18n.t('❄️ A cold day: something warming'), 'winter': i18n.t('❄️ Winter warmers'),
                'summer': i18n.t('☀️ Summer coolers')}.get(kind) or i18n.t("🌤️ Today's weather")
    return {'winter': i18n.t('❄️ Winter warmers'), 'summer': i18n.t('☀️ Summer coolers'), 'monsoon': i18n.t('🌦️ Monsoon favourites')}.get(m['season'])


def idea_for(m, rows):
    """One extra idea for a day (not a meal of the plan): pakodas with chai when it rains, a cooler when it's hot.
    `rows` are planner.recommend results for that day, best first. Returns a recipe id or None."""
    if not m or not (m['rainy'] or (m['hot'] and m['weather'])):
        return None
    want = 'rainy' if m['rainy'] else 'cooling'
    for r in rows:
        recipe = r['recipe']
        if want in kinds_of(recipe) and ('snack' in recipe['meal'] or (want == 'cooling' and 'side' in recipe['meal'])):
            return recipe['id']
    return None
