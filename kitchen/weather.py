"""The week's weather for a family's city, for weather picks (kitchen/seasons.py): pakodas when it rains, coolers when it's hot.

A family picks its city in Settings (only these cities, so the server never looks up an address someone typed). The server
asks Open-Meteo (https://open-meteo.com, no key needed) for that city's 7-day forecast, sending only the city's map
position, and keeps the answer for a few hours, so every family in a city shares one lookup. If the weather service is
slow or down, there's simply no weather: the month's season still counts. WEATHER_URL='' turns this off.
"""
import json
import logging
import math
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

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
TIMEOUT = 4
USER_AGENT = 'Mozilla/5.0 (compatible; weather-lookup/1.0)'  # a plain name, nothing about the site or the family

_kept = {}  # city -> (until, forecast)
_lock = threading.Lock()


def city_list():
    """[[id, name, latitude, longitude], ...] for the Settings picker, A to Z. With the map positions, "Use my location"
    finds the nearest city on the phone itself, so the family's own position never reaches the server."""
    return sorted(([k, *v] for k, v in CITIES.items()), key=lambda c: c[1])


def _get(url):
    """GET and parse JSON. Raises on any problem. (Tests replace this.)"""
    request = urllib.request.Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'})
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310  fixed https address, fixed cities
        return json.loads(response.read(200_000))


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


def forecast(city):
    """The next 7 days' weather for one of CITIES ({} when there's no city, no weather service, or it didn't answer)."""
    if not settings.WEATHER_URL or city not in CITIES:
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
        query = urllib.parse.urlencode({
            'latitude': lat, 'longitude': lon, 'timezone': 'auto', 'forecast_days': 7,
            'daily': 'weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,precipitation_probability_max'})
        try:
            joiner = '&' if '?' in settings.WEATHER_URL else '?'  # a paid plan's address carries its key: ...?apikey=...
            found = _parse(_get(f'{settings.WEATHER_URL}{joiner}{query}'))
        except (OSError, ValueError, urllib.error.URLError) as err:
            log.warning('Weather for %s: %s', city, err)
            found = None
        _kept[city] = (time.time() + (FRESH_FOR if found else RETRY_AFTER), found or {})
        return found or {}
