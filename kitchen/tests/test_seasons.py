"""Seasonal and weather picks (kitchen/seasons.py, kitchen/weather.py), the weekly family report (kitchen/report.py) and
the cook's menu in their language, with a link that reads it aloud."""
import json

import pytest

from kitchen import planner, report, reminders, seasons, weather
from kitchen.engine import RECIPE_BY_ID
from kitchen.planner import add_days, day_key, normalize_log
from .test_push import Phone, at, family, outbox, subscribe  # noqa: F401  (outbox is a fixture)

R = RECIPE_BY_ID
INDIA = -330
KITCHEN = [{'id': i} for i in ['onion', 'tomato', 'potato', 'atta', 'rice', 'toor_dal', 'curd', 'besan', 'spinach', 'carrot', 'milk', 'ghee',
                               'sugar', 'green_chilli', 'ginger', 'garlic', 'cumin', 'turmeric', 'mustard_seeds', 'mustard_greens', 'makki_atta']]
RAIN = {'max': 29, 'min': 24, 'rain': 18.0, 'chance': 90, 'code': 63}
HEAT = {'max': 41, 'min': 29, 'rain': 0.0, 'chance': 0, 'code': 0}
MILD = {'max': 28, 'min': 18, 'rain': 0.0, 'chance': 5, 'code': 2}


def months_only():
    return {'months': True, 'forecast': {}, 'city': ''}


def with_weather(**days):
    return {'months': True, 'forecast': dict(days), 'city': 'delhi'}


def seasonal(date, climate, **extra):
    rows = planner.recommend(pantry=KITCHEN, members=[{'name': 'Amma'}], date=date, climate=climate, fasting_applies=False, **extra)
    return {r['recipe']['id']: r for r in rows}


# ------------------------------------------------------------------ the weather
def open_meteo(days):
    """What Open-Meteo answers, for these {date: {max, min, rain, chance, code}}."""
    dates = list(days)
    return {'daily': {'time': dates, 'temperature_2m_max': [days[d]['max'] for d in dates], 'temperature_2m_min': [days[d]['min'] for d in dates],
                      'precipitation_sum': [days[d]['rain'] for d in dates], 'precipitation_probability_max': [days[d]['chance'] for d in dates],
                      'weather_code': [days[d]['code'] for d in dates]}}


@pytest.fixture
def forecast(settings, monkeypatch):
    """The weather service switched on, answering with `forecast.days`; `forecast.asked` lists every address it was asked."""
    settings.WEATHER_URL = 'https://api.open-meteo.com/v1/forecast'
    monkeypatch.setattr(weather, '_kept', {})

    class Service:
        days, asked, down = {}, [], False

    def fake_get(url):
        Service.asked.append(url)
        if Service.down:
            raise OSError('timed out')
        return open_meteo(Service.days)
    monkeypatch.setattr(weather, '_get', fake_get)
    return Service


def test_the_forecast_is_asked_once_per_city_and_only_for_known_cities(forecast):
    forecast.days = {'2026-07-15': RAIN, '2026-07-16': MILD}
    assert weather.forecast('hyderabad') == {'2026-07-15': {'max': 29, 'min': 24, 'rain': 18.0, 'chance': 90, 'code': 63},
                                             '2026-07-16': {'max': 28, 'min': 18, 'rain': 0.0, 'chance': 5, 'code': 2}}
    assert weather.forecast('hyderabad') and len(forecast.asked) == 1, 'kept for a few hours, shared by every family in the city'
    assert 'latitude=17.39' in forecast.asked[0] and 'longitude=78.49' in forecast.asked[0], 'only the city is sent'
    assert weather.forecast('Atlantis') == {} and weather.forecast('') == {} and len(forecast.asked) == 1, 'no lookups of made-up places'


def test_a_paid_weather_plan_keeps_its_key_in_the_address(forecast, settings):
    settings.WEATHER_URL = 'https://customer-api.open-meteo.com/v1/forecast?apikey=k123'
    forecast.days = {'2026-07-15': RAIN}
    assert weather.forecast('pune')
    assert forecast.asked[0].startswith('https://customer-api.open-meteo.com/v1/forecast?apikey=k123&latitude=18.52')


def test_a_weather_service_that_is_down_means_no_weather_for_a_while(forecast, settings):
    forecast.down = True
    assert weather.forecast('pune') == {}
    forecast.down = False
    assert weather.forecast('pune') == {} and len(forecast.asked) == 1, 'not asked again straight away'
    settings.WEATHER_URL = ''
    weather._kept.clear()
    assert weather.forecast('pune') == {} and len(forecast.asked) == 1, 'WEATHER_URL empty: weather is off'


def test_odd_answers_from_the_weather_service_are_skipped():
    assert weather._parse(None) == {}
    assert weather._parse({'daily': {'time': ['2026-07-15', 'bad', '2026-07-17'], 'temperature_2m_max': [30, 31, None],
                                     'temperature_2m_min': [20, 21, 22]}}) == {'2026-07-15': {'max': 30, 'min': 20, 'rain': 0, 'chance': 0, 'code': 0}}
    assert weather._parse_met(None) == {} and weather._parse_met({'properties': {'timeseries': 'odd'}}) == {}
    assert weather._parse_met({'properties': {'timeseries': [{'time': 'bad'}, {'data': {}}, {'time': '2026-07-15T06:00:00Z', 'data': 'odd'}]}}) == {}


# ------------------------------------------------------------------ MET Norway, the default weather service
MET = 'https://api.met.no/weatherapi/locationforecast/2.0/compact'


def met_norway(steps):
    """MET Norway's compact answer, for steps of (UTC time, temperature, rain in mm over the period, symbol, period hours)."""
    return {'type': 'Feature', 'properties': {'meta': {'units': {'air_temperature': 'celsius', 'precipitation_amount': 'mm'}},
            'timeseries': [{'time': when, 'data': {'instant': {'details': {'air_temperature': temp}},
                                                   f'next_{hours}_hours': {'summary': {'symbol_code': symbol}, 'details': {'precipitation_amount': rain}}}}
                           for when, temp, rain, symbol, hours in steps]}}


MET_STEPS = [  # India is 5:30 ahead of UTC: 18:30 UTC is midnight
    ('2026-07-14T17:00:00Z', 27.0, 0.0, 'cloudy', 1),                 # 22:30 on the 14th
    ('2026-07-14T18:00:00Z', 26.0, 0.5, 'lightrain', 1),              # 23:30 on the 14th
    ('2026-07-14T19:00:00Z', 25.4, 2.0, 'rain', 1),                   # 00:30 on the 15th
    ('2026-07-15T06:00:00Z', 29.2, 3.5, 'heavyrainandthunder', 1),
    ('2026-07-15T07:00:00Z', 28.6, 0.0, 'partlycloudy_day', 1),
    ('2026-07-15T08:00:00Z', 28.0, 6.0, 'rainshowers_day', 6),        # 6 hours of rain...
    ('2026-07-15T09:00:00Z', 27.5, 1.0, 'lightrain', 1),              # ...that already include this hour's
    ('2026-07-15T18:00:00Z', 26.0, 1.0, 'cloudy', 6),                 # every 6 hours from here
    ('2026-07-16T00:00:00Z', 24.0, 0.0, 'fair_day', 6),
    ('2026-07-16T06:00:00Z', 33.0, 0.0, 'clearsky_day', 6),
]


def test_met_norways_forecast_becomes_indian_days():
    assert weather._parse_met(met_norway(MET_STEPS)) == {
        '2026-07-14': {'max': 27, 'min': 26, 'rain': 0.5, 'chance': 0, 'code': 61},
        '2026-07-15': {'max': 29, 'min': 25, 'rain': 12.5, 'chance': 0, 'code': 95},  # thunder is the day's weather
        '2026-07-16': {'max': 33, 'min': 24, 'rain': 0.0, 'chance': 0, 'code': 1}}
    day = seasons.mood('2026-07-15', {'months': True, 'forecast': weather._parse_met(met_norway(MET_STEPS)), 'city': 'pune'})
    assert day['rainy'] and seasons.describe(day) == {'icon': '🌧️', 'text': 'Rain likely · 25–29°C', 'kind': 'rainy'}
    codes = {s: weather._symbol_code(s) for s in ('heavyrainshowers_night', 'lightrainshowers_day', 'rainshowers_polartwilight', 'heavyrain',
                                                  'lightsleet', 'lightssleetshowersandthunder_day', 'partlycloudy_day', 'cloudy', 'fog', 'odd')}
    assert codes == {'heavyrainshowers_night': 82, 'lightrainshowers_day': 80, 'rainshowers_polartwilight': 81, 'heavyrain': 65,
                     'lightsleet': 66, 'lightssleetshowersandthunder_day': 95, 'partlycloudy_day': 2, 'cloudy': 3, 'fog': 45, 'odd': None}


def test_met_norway_is_asked_with_the_app_and_a_contact_as_its_terms_ask(settings, monkeypatch):
    settings.WEATHER_URL, settings.PUBLIC_URL, settings.WEATHER_CONTACT = MET, 'https://family-kitchen.example', ''
    monkeypatch.setattr(weather, '_kept', {})
    asked = []
    monkeypatch.setattr(weather, '_get', lambda url: asked.append(url) or met_norway(MET_STEPS))
    assert weather.forecast('hyderabad')['2026-07-15']['rain'] == 12.5
    assert asked == [MET + '?lat=17.39&lon=78.49'], 'only the city, as MET asks (no more than 4 decimals)'
    assert weather.user_agent() == 'Ballava/1.0 https://family-kitchen.example', "the site's own address, by default"
    settings.WEATHER_CONTACT = 'kitchen-team@family-kitchen.example'
    assert weather.user_agent() == 'Ballava/1.0 kitchen-team@family-kitchen.example'
    assert weather.credit()['name'] == 'MET Norway' and weather.service() == 'met'
    monkeypatch.setattr(weather, '_get', lambda url: asked.append(url) or {'properties': {'timeseries': [{'time': '2026-07-15T06:00:00Z', 'data': {'instant': []}}]}})
    assert weather.forecast('pune') == {}, 'an answer in a shape we do not know: no weather, and no error page'
    settings.WEATHER_CONTACT = settings.PUBLIC_URL = ''
    weather._kept.clear()
    assert weather.user_agent() is None and weather.forecast('pune') == {} and len(asked) == 2, 'no contact: MET is not asked'
    settings.WEATHER_URL = 'https://api.open-meteo.com/v1/forecast'
    assert weather.service() == 'open-meteo' and weather.user_agent() == weather.PLAIN_AGENT, 'Open-Meteo needs nothing about the site'


# ------------------------------------------------------------------ the season and the day
def test_what_a_day_calls_for_comes_from_the_month_or_the_forecast():
    assert seasons.mood('2026-12-07', months_only())['cold']
    assert seasons.mood('2026-05-11', months_only())['hot']
    assert seasons.mood('2026-07-15', months_only())['monsoon'] and not seasons.mood('2026-07-15', months_only())['rainy'], \
        'a monsoon month is not rain every day'
    rainy = seasons.mood('2026-07-15', with_weather(**{'2026-07-15': RAIN}))
    assert rainy['rainy'] and not rainy['monsoon'] and seasons.describe(rainy) == {'icon': '🌧️', 'text': 'Rain likely · 24–29°C', 'kind': 'rainy'}
    warm_winter = seasons.mood('2026-12-07', with_weather(**{'2026-12-07': MILD}))
    assert not warm_winter['cold'], 'a warm December day in Chennai is not a cold day'
    assert seasons.describe(warm_winter) == {'icon': '🌤️', 'text': '18–28°C', 'kind': None}
    assert warm_winter['wintry'], '...but an 18 °C morning still feels like winter'
    chennai = seasons.mood('2026-12-07', with_weather(**{'2026-12-07': {'max': 29, 'min': 22, 'rain': 0.0, 'chance': 0, 'code': 3}}))
    assert not chennai['cold'] and not chennai['wintry'], "Chennai's December has no winter"
    assert seasons.heading(chennai) == "🌤️ Today's weather", 'with a city, the Dashboard shows the weather even on an ordinary day'
    assert seasons.heading(warm_winter) == '❄️ Winter warmers'
    assert seasons.climate(tz=300) is None, "families on another continent's time: India's seasons don't apply"
    assert seasons.climate(tz=INDIA, on=False) is None and seasons.mood('2026-12-07', None) is None


def test_winter_brings_warming_dishes_and_its_own_produce():
    december, may = seasonal('2026-12-07', months_only()), seasonal('2026-05-11', months_only())
    assert december['sarson_ka_saag']['seasonal'] == 'Warming for winter' and 'Warming for winter' in december['sarson_ka_saag']['why']
    assert december['sarson_ka_saag']['score'] - may['sarson_ka_saag']['score'] >= 40, 'sarson ka saag hardly comes up in May'
    assert may['sarson_ka_saag']['seasonal'] is None and may['gajar_halwa']['seasonal'] is None
    assert may['masala_chaas']['seasonal'] == 'Cooling for summer'
    assert seasonal('2026-12-07', None)['sarson_ka_saag']['seasonal'] is None, 'switched off: no nudges'
    # Picking a city doesn't take winter away where mornings are cool (Hyderabad), only where there's no winter (Chennai).
    cool_morning = seasonal('2026-12-07', with_weather(**{'2026-12-07': MILD}))
    assert cool_morning['sarson_ka_saag']['seasonal'] == 'Warming for winter'
    warm_night = seasonal('2026-12-07', with_weather(**{'2026-12-07': {'max': 29, 'min': 22, 'rain': 0.0, 'chance': 0, 'code': 3}}))
    assert warm_night['sarson_ka_saag']['seasonal'] == 'In season now', 'still its produce season, but not warming food at 29 °C'


def test_a_rainy_day_brings_pakodas_and_a_hot_one_coolers():
    rain = with_weather(**{'2026-07-15': RAIN})
    rows = seasonal('2026-07-15', rain)
    assert rows['onion_pakoda']['seasonal'] == 'For a rainy day' and rows['tomato_rasam']['seasonal'] == 'For a rainy day'
    ranked = sorted(rows.values(), key=lambda r: -r['score'])
    assert seasons.idea_for(seasons.mood('2026-07-15', rain), ranked) == 'onion_pakoda'
    heat = with_weather(**{'2026-05-11': HEAT})
    hot = seasonal('2026-05-11', heat)
    assert hot['onion_pakoda']['score'] < seasonal('2026-05-11', None)['onion_pakoda']['score'], 'nothing deep-fried in the heat'
    idea = seasons.idea_for(seasons.mood('2026-05-11', heat), sorted(hot.values(), key=lambda r: -r['score']))
    assert idea in seasons.COOLING and ('snack' in R[idea]['meal'] or 'side' in R[idea]['meal']), idea
    assert seasons.idea_for(seasons.mood('2026-05-11', months_only()), list(hot.values())) is None, 'ideas only with a real forecast'


def test_a_familys_own_recipes_are_judged_by_whats_in_them():
    bajji = {'id': 'mirchi_bajji', 'meal': ['snack'], 'tags': [], 'ingredients': [{'options': ['besan'], 'optional': False}],
             'steps': [{'text': 'Dip the chillies in batter and deep fry them.'}]}
    raita = {'id': 'boondi_raita', 'meal': ['side'], 'tags': ['no-cook'], 'ingredients': [{'options': ['curd'], 'optional': False}], 'steps': []}
    assert seasons.kinds_of(bajji) == {'rainy', 'fried'} and seasons.kinds_of(raita) == {'cooling'}


def test_the_plan_follows_the_season():
    week = planner.plan_week(start='2026-12-07', days=7, pantry=KITCHEN, members=[{'name': 'Amma'}], climate=months_only())
    dishes = [d[s] for d in week.values() for s in planner.SLOTS]
    assert sum('warming' in seasons.kinds_of(R[i]) for i in dishes if i) >= 7, dishes
    summer = planner.plan_week(start='2026-05-11', days=7, pantry=KITCHEN, members=[{'name': 'Amma'}], climate=months_only())
    assert 'sarson_ka_saag' not in [d[s] for d in summer.values() for s in planner.SLOTS]


# ------------------------------------------------------------------ the API
@pytest.mark.django_db
def test_seasonal_picks_and_the_weather_reach_the_screens(api, forecast):
    today = day_key()
    forecast.days = {today: RAIN, add_days(today, 1): HEAT, add_days(today, 2): MILD}
    body = {'pantry': KITCHEN, 'members': [{'name': 'Amma'}], 'city': 'mumbai'}
    status, d = api.post_json('brain/season', body)
    assert status == 200 and d['title'] == '🌧️ Rain today: something hot and crisp' and d['city'] == 'Mumbai'
    assert d['weather']['kind'] == 'rainy' and len(d['picks']) == 3 and d['picks'][0]['why'] == 'For a rainy day'
    assert 'snack' in R[d['picks'][0]['id']]['meal'], 'snacks first on a rainy day'
    plan = {add_days(today, i): {'breakfast': 'idli', 'lunch': 'dal_tadka', 'dinner': 'jeera_rice'} for i in range(3)}
    status, info = api.post_json('brain/plan-info', {**body, 'plan': plan, 'lang': 'hi'})
    assert info['weather'][today]['kind'] == 'rainy' and info['weather'][today]['idea'] == 'onion_pakoda'
    assert info['weather'][add_days(today, 1)]['kind'] == 'hot' and info['weather'][add_days(today, 1)]['idea'] in seasons.COOLING
    assert info['weather'][add_days(today, 2)] == {'icon': '🌤️', 'text': '18–28°C', 'kind': None, 'idea': None}
    assert info['menu'].startswith('आज का मेन्यू:') and info['menuTomorrow'].startswith('कल का मेन्यू:') and 'इडली' in info['menu']
    assert info['listenLabel'] == 'सुनने के लिए दबाएँ' and info['shareBase'].startswith('http')
    assert len(forecast.asked) == 1, 'one lookup for the city'
    forecast.days[today] = {'max': 29, 'min': 22, 'rain': 0.0, 'chance': 0, 'code': 3}
    weather._kept.clear()
    _, ordinary = api.post_json('brain/season', body)
    assert ordinary['title'] == "🌤️ Today's weather" and ordinary['weather'] == {'icon': '☁️', 'text': '22–29°C', 'kind': None}, \
        'an ordinary day still shows the weather on the Dashboard'
    _, off = api.post_json('brain/season', {**body, 'seasonal': False})
    assert off['title'] is None and off['picks'] == []
    _, info = api.post_json('brain/plan-info', {**body, 'plan': plan, 'city': ''})
    assert info['weather'] == {} and info['menu'].startswith("Today's menu:")


@pytest.mark.django_db
def test_the_city_list_comes_with_the_catalog_only_when_weather_is_on(api, settings):
    assert api.get_json('catalog')[1]['cities'] == [] and api.get_json('catalog')[1]['weatherCredit'] is None
    settings.WEATHER_URL = MET
    from kitchen import catalog
    assert ['hyderabad', 'Hyderabad', 17.39, 78.49] in catalog.public_catalog()['cities'], 'with the map position, for Use my location'
    assert catalog.public_catalog()['weatherCredit'] == {'name': 'MET Norway', 'text': 'Weather data from MET Norway', 'url': 'https://www.met.no/en'}
    settings.WEATHER_URL = 'https://api.open-meteo.com/v1/forecast'
    assert catalog.public_catalog()['weatherCredit']['text'] == 'Weather data by Open-Meteo.com', 'the screens thank whoever gave the weather'


# ------------------------------------------------------------------ the weekly report
def week_ctx(history, members=({'name': 'Amma'},)):
    return {'pantry': KITCHEN, 'members': list(members), 'log': normalize_log(history, INDIA), 'tz': INDIA, 'ratings': {}, 'pins': [],
            'extra_recipes': [], 'hidden': [], 'extra': {}, 'climate': months_only()}


SATURDAY = int(at(12).timestamp() * 1000)  # 5 December 2026


def ate(rid, date, slot='lunch'):
    return {'recipeId': rid, 'name': R[rid]['name'] if rid in R else rid, 'date': date, 'slot': slot}


def test_the_weekly_report_counts_days_sweets_fried_food_and_repeats():
    history = [ate('dal_tadka', '2026-12-01'), ate('dal_tadka', '2026-12-02'), ate('dal_tadka', '2026-12-03'),
               ate('gajar_halwa', '2026-12-03', 'snack'), ate('onion_pakoda', '2026-12-04', 'snack'), ate('palak_paneer', '2026-12-05'),
               {'name': 'Pizza from outside', 'date': '2026-12-04', 'slot': 'dinner'}, ate('dal_tadka', '2026-11-20')]
    plan = {'2026-11-30': {'breakfast': 'idli', 'lunch': 'sambar', 'dinner': 'jeera_rice'},
            '2026-12-01': {'lunch': 'aloo_gobi', 'dinner': 'palak_paneer'}}  # Tuesday's lunch was logged as something else
    r = report.weekly(week_ctx(history), plan, now=SATURDAY)
    assert (r['from'], r['to'], r['meals'], r['planned']) == ('2026-11-29', '2026-12-05', 11, 4)
    assert r['days']['greens'] == 2 and r['days']['protein'] == 6 and r['sweets'] == 1 and r['fried'] == 1
    assert r['repeats'] == [{'id': 'dal_tadka', 'name': 'Dal Tadka', 'times': 3}] and not r['good']
    assert r['tips'][0].startswith('Add leafy greens on 2 more days next week, like ') and len(r['tips']) == 2
    assert r['text'][0] == '🥬 Leafy greens: 2 of 7 days' and '🔁 Dal Tadka: 3 times this week' in r['text']
    names = r['tips'][0].split('like ')[1].rstrip('.').split(' or ')
    assert all('greens' in planner.groups_of(next(x for x in R.values() if x['name'] == n)) for n in names), names


def test_a_good_week_says_so_and_too_few_meals_mean_no_report_yet():
    good = ['palak_paneer', 'dal_palak', 'methi_dal', 'palak_paneer', 'dal_palak', 'methi_dal', 'sarson_ka_saag']
    history = [ate(rid, add_days('2026-11-29', i)) for i, rid in enumerate(good)]
    history += [ate(rid, add_days('2026-11-29', i), 'dinner') for i, rid in enumerate(['mixed_veg', 'aloo_gobi', 'bhindi_fry', 'beans_thoran',
                                                                                       'cabbage_peas', 'poriyal', 'mixed_veg'])]
    r = report.weekly(week_ctx(history), {}, now=SATURDAY)
    assert r['good'] and r['tips'] == ['A well-balanced week. Keep it up!'] and r['days']['greens'] == 7
    assert report.weekly(week_ctx(history[:4]), {}, now=SATURDAY) is None


@pytest.mark.django_db
def test_the_weekly_report_through_the_api(api):
    today = day_key()
    history = [ate('dal_tadka', add_days(today, -i)) for i in range(6)]
    status, d = api.post_json('brain/report', {'history': history, 'members': [{'name': 'Amma'}], 'plan': {}}, HTTP_X_BALLAVA_LANG='hi')
    assert status == 200 and d['report']['repeats'][0]['times'] == 6
    assert d['report']['text'][0] == '🥬 हरी पत्तेदार सब्ज़ियाँ: 7 में से 0 दिन' and 'दाल तड़का' in d['report']['repeats'][0]['name']
    assert api.post_json('brain/report', {'history': []})[1] == {'report': None}


# ------------------------------------------------------------------ the phone alert
@pytest.mark.django_db
def test_sunday_alerts_sum_up_the_week_and_rain_brings_a_pakoda_idea(make_user, outbox, forecast):  # noqa: F811
    user, phone = make_user(), Phone()
    forecast.days = {'2026-12-06': RAIN}
    family(user, members=[{'name': 'Amma'}], pantry=KITCHEN, prefs={'city': 'chennai'},
           plan={add_days('2026-12-06', d): {'lunch': 'dal_tadka', 'dinner': 'palak_paneer'} for d in range(-6, 1)})
    subscribe(user, phone)
    assert reminders.send_due(now=at(10, day=6))['sent'] == 1
    msg = json.loads(phone.read(outbox[0]['data']))
    lines = [msg['title'], *msg['body'].split('\n')]
    assert '🌧️ Rain today. How about Onion Pakoda with chai?' in lines, lines
    assert '🥗 This week: leafy greens on 6 of 7 days, protein on 6. Open Ballava for the full report.' in lines, lines
