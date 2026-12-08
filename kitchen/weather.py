"""The week's weather for a family's city, for weather picks (kitchen/seasons.py): pakodas when it rains, coolers when it's hot.

A family picks its city in Settings (only these cities, so the server never looks up an address someone typed). The server
asks a weather service for that city's forecast, sending only the city's map position, and keeps the answer for a few
hours, so every family in a city shares one lookup. If the weather service is slow or down, there's simply no weather:
the month's season still counts. WEATHER_URL='' turns this off.

Two services, chosen by WEATHER_URL:
- MET Norway (https://api.met.no, the default): free, also for businesses, and it limits each app rather than each server
  address (cloud hosts share addresses, and Open-Meteo's free service refuses them once others used up its daily limit).
  Its terms: name the app and a contact in every request (USER_AGENT, from WEATHER_CONTACT or the site's own address),
  credit "MET Norway", and don't ask more often than needed (we ask once per city every few hours).
- Open-Meteo (https://open-meteo.com): when WEATHER_URL is one of its addresses (a paid plan's carries its key).
Both end up as the same daily summary: {'YYYY-MM-DD': {'max', 'min', 'rain' (mm), 'chance' (%), 'code' (WMO weather code)}}.
"""
import json
import logging
import math
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from django.conf import settings

log = logging.getLogger('kitchen')

# id: (name, latitude, longitude)
CITIES = {
    'agra': ('Agra', 27.18, 78.01), 'ahmedabad': ('Ahmedabad', 23.02, 72.57), 'amritsar': ('Amritsar', 31.63, 74.87),
    'bengaluru': ('Bengaluru', 12.97, 77.59), 'bhopal': ('Bhopal', 23.26, 77.41), 'bhubaneswar': ('Bhubaneswar', 20.30, 85.82),
    'chandigarh': ('Chandigarh', 30.73, 76.78), 'chennai': ('Chennai', 13.08, 80.27), 'coimbatore': ('Coimbatore', 11.02, 76.96),
    'dehradun': ('Dehradun', 30.32, 78.03), 'delhi': ('Delhi', 28.61, 77.21), 'goa': ('Goa', 15.49, 73.83),
    'guwahati': ('Guwahati', 26.14, 91.74), 'hyderabad': ('Hyderabad', 17.39, 78.49), 'indore': ('Indore', 22.72, 75.86),
    'jaipur': ('Jaipur', 26.91, 75.79), 'jammu': ('Jammu', 32.73, 74.86), 'kanpur': ('Kanpur', 26.45, 80.33),
    'kochi': ('Kochi', 9.93, 76.27), 'kolkata': ('Kolkata', 22.57, 88.36), 'kozhikode': ('Kozhikode', 11.26, 75.78),
    'lucknow': ('Lucknow', 26.85, 80.95), 'ludhiana': ('Ludhiana', 30.90, 75.86), 'madurai': ('Madurai', 9.93, 78.12),
    'mangaluru': ('Mangaluru', 12.91, 74.86), 'mumbai': ('Mumbai', 19.08, 72.88), 'mysuru': ('Mysuru', 12.30, 76.64),
    'nagpur': ('Nagpur', 21.15, 79.09), 'nashik': ('Nashik', 20.00, 73.79), 'patna': ('Patna', 25.59, 85.14),
    'puducherry': ('Puducherry', 11.94, 79.81), 'pune': ('Pune', 18.52, 73.86), 'raipur': ('Raipur', 21.25, 81.63),
    'ranchi': ('Ranchi', 23.34, 85.31), 'shimla': ('Shimla', 31.10, 77.17), 'srinagar': ('Srinagar', 34.08, 74.80),
    'surat': ('Surat', 21.17, 72.83), 'thiruvananthapuram': ('Thiruvananthapuram', 8.52, 76.94),
    'tiruchirappalli': ('Tiruchirappalli', 10.79, 78.70), 'tirupati': ('Tirupati', 13.63, 79.42), 'vadodara': ('Vadodara', 22.31, 73.18),
    'varanasi': ('Varanasi', 25.32, 82.97), 'vijayawada': ('Vijayawada', 16.51, 80.65), 'visakhapatnam': ('Visakhapatnam', 17.69, 83.22),
    'warangal': ('Warangal', 17.97, 79.59),
}
FRESH_FOR = 3 * 3600   # a forecast is kept this long
RETRY_AFTER = 30 * 60  # after the weather service failed, try again after this
TIMEOUT = 6
PLAIN_AGENT = 'Mozilla/5.0 (compatible; weather-lookup/1.0)'  # Open-Meteo: a plain name, nothing about the site or the family
INDIA_TIME = timezone(timedelta(hours=5, minutes=30))  # every city on the list keeps India's time
# MET Norway's weather symbols (rain_day, lightrainshowersandthunder_night...) as the WMO weather codes the rest of the app
# knows (seasons.ICONS and RAIN_CODES). Checked in this order, so "heavyrainshowers" isn't taken for "rain".
SYMBOLS = (('thunder', 95), ('heavysleet', 67), ('sleet', 66), ('heavysnow', 75), ('snow', 73), ('heavyrainshowers', 82),
           ('lightrainshowers', 80), ('rainshowers', 81), ('heavyrain', 65), ('lightrain', 61), ('rain', 63), ('fog', 45),
           ('partlycloudy', 2), ('cloudy', 3), ('fair', 1), ('clearsky', 0))
CREDITS = {'met': {'name': 'MET Norway', 'text': 'Weather data from MET Norway', 'url': 'https://www.met.no/en'},
           'open-meteo': {'name': 'Open-Meteo', 'text': 'Weather data by Open-Meteo.com', 'url': 'https://open-meteo.com/'}}

_kept = {}  # city -> (until, forecast)
_lock = threading.Lock()
_told = set()  # warnings already logged once


def service():
    """'met', 'open-meteo', or None when the weather is off."""
    if not settings.WEATHER_URL:
        return None
    return 'open-meteo' if 'open-meteo' in urllib.parse.urlsplit(settings.WEATHER_URL).netloc else 'met'


def credit():
    """Who to thank on the screens and the privacy page ({'name', 'text', 'url'}), or None when the weather is off."""
    return CREDITS.get(service())


def user_agent():
    """MET Norway wants each request to say which app it is and how to reach whoever runs it; None if there's no contact."""
    if service() != 'met':
        return PLAIN_AGENT
    contact = settings.WEATHER_CONTACT or settings.PUBLIC_URL
    return f'Ballava/1.0 {contact}' if contact else None


def city_list():
    """[[id, name, latitude, longitude], ...] for the Settings picker, A to Z. With the map positions, "Use my location"
    finds the nearest city on the phone itself, so the family's own position never reaches the server."""
    return sorted(([k, *v] for k, v in CITIES.items()), key=lambda c: c[1])


def _get(url):
    """GET and parse JSON. Raises on any problem. (Tests replace this.)"""
    request = urllib.request.Request(url, headers={'User-Agent': user_agent(), 'Accept': 'application/json'})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310  fixed https address, fixed cities
        return json.loads(response.read(1_000_000))


def _number(x):
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) else None


def _parse(data):
    """Open-Meteo's daily arrays -> {'YYYY-MM-DD': {'max', 'min', 'rain' (mm), 'chance' (%), 'code' (WMO weather code)}}."""
    daily = (data or {}).get('daily') or {}
    days = daily.get('time') or []
    column = lambda name: list(daily.get(name) or []) + [None] * len(days)  # noqa: E731
    highs, lows, rain = column('temperature_2m_max'), column('temperature_2m_min'), column('precipitation_sum')
    chance, code = column('precipitation_probability_max'), column('weather_code')
    out = {}
    for i, day in enumerate(days):
        hi, lo = _number(highs[i]), _number(lows[i])
        if not isinstance(day, str) or len(day) != 10 or hi is None or lo is None:
            continue
        out[day] = {'max': round(hi), 'min': round(lo), 'rain': round(_number(rain[i]) or 0, 1),
                    'chance': round(_number(chance[i]) or 0), 'code': int(_number(code[i]) or 0)}
    return out


def _symbol_code(symbol):
    symbol = symbol if isinstance(symbol, str) else ''
    return next((code for word, code in SYMBOLS if word in symbol), None)


def _parse_met(data):
    """MET Norway's forecast (hourly for the first days, then every 6 hours, times in UTC) -> the same daily summary, by
    India's calendar days. Highs and lows come from the temperatures at each time step, rain is added up (hourly amounts
    while there are any, then the 6-hour ones, so nothing counts twice), and the day's weather is its most notable symbol
    (rain over clouds), as Open-Meteo's daily code is. MET gives no chance of rain, so 'chance' is 0: the symbols say it."""
    steps = (((data or {}).get('properties') or {}).get('timeseries')) or []
    days, counted_until = {}, None
    for step in steps if isinstance(steps, list) else []:
        try:
            when = datetime.fromisoformat(str(step['time']).replace('Z', '+00:00')).astimezone(INDIA_TIME)
            values = step['data']
            if not isinstance(values, dict):
                continue
        except (KeyError, TypeError, ValueError):
            continue
        day = days.setdefault(when.date().isoformat(), {'temps': [], 'rain': 0.0, 'codes': []})
        temp = _number(((values.get('instant') or {}).get('details') or {}).get('air_temperature'))
        if temp is not None:
            day['temps'].append(temp)
        hours = 1 if isinstance(values.get('next_1_hours'), dict) else 6
        period = values.get('next_1_hours') or values.get('next_6_hours') or {}
        if not isinstance(period, dict):
            continue
        if counted_until is None or when >= counted_until:  # rain already counted in an earlier 6-hour amount isn't added again
            day['rain'] += _number((period.get('details') or {}).get('precipitation_amount')) or 0
            counted_until = when + timedelta(hours=hours)
        code = _symbol_code((period.get('summary') or {}).get('symbol_code'))
        if code is not None:
            day['codes'].append(code)
    return {d: {'max': round(max(v['temps'])), 'min': round(min(v['temps'])), 'rain': round(v['rain'], 1), 'chance': 0,
                'code': max(v['codes'], default=0)}
            for d, v in days.items() if len(v['temps']) >= 2}


def _address(lat, lon):
    if service() == 'met':
        query = urllib.parse.urlencode({'lat': lat, 'lon': lon})  # at most 4 decimals, as MET asks (the list has 2)
    else:
        query = urllib.parse.urlencode({
            'latitude': lat, 'longitude': lon, 'timezone': 'auto', 'forecast_days': 7,
            'daily': 'weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max'})
    joiner = '&' if '?' in settings.WEATHER_URL else '?'  # a paid plan's address carries its key: ...?apikey=...
    return f'{settings.WEATHER_URL}{joiner}{query}'


def forecast(city):
    """The next week's weather for one of CITIES ({} when there's no city, no weather service, or it didn't answer)."""
    if not settings.WEATHER_URL or city not in CITIES:
        return {}
    if not user_agent():
        if 'contact' not in _told:
            _told.add('contact')
            log.warning('Weather is off: MET Norway asks for a contact. Set WEATHER_CONTACT (an email or web address) or PUBLIC_URL.')
        return {}
    now = time.time()
    kept = _kept.get(city)
    if kept and kept[0] > now:
        return kept[1]
    with _lock:  # one lookup per city at a time; the others wait for it
        kept = _kept.get(city)
        if kept and kept[0] > time.time():
            return kept[1]
        _, lat, lon = CITIES[city]
        try:
            answer = _get(_address(lat, lon))
            found = _parse_met(answer) if service() == 'met' else _parse(answer)
            if not found:
                log.warning('Weather for %s: the answer had no forecast days in it', city)
        except (OSError, ValueError, TypeError, AttributeError, KeyError, urllib.error.URLError) as err:  # an odd answer: no weather, not an error page
            log.warning('Weather for %s: %s', city, err)
            found = None
        _kept[city] = (time.time() + (FRESH_FOR if found else RETRY_AFTER), found or {})
        return found or {}
