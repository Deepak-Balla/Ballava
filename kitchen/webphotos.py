"""Real photos for dishes that aren't in the recipe book: 'bhel puri' from Chef's AI, a Recipe Studio idea, a family's own dish.

Recipe-book dishes have hand-picked photos (kitchen/photos.py). Any other dish is looked up by its name, once, on Wikimedia
Commons and then Openverse (Flickr): freely licensed photos only (Creative Commons BY / BY-SA, CC0, public domain), whose title
(or tags) name every word of the dish, so a 'chicken biryani' never gets a chicken curry. Nothing that close: no photo, rather
than a wrong one. The photo is kept in the database, resized like an uploaded one, with who took it and its licence (shown under
it on the recipe page, and on the photo credits page). Searches that found nothing are kept for a while too.

Only the dish's name leaves the server; phones only ever load the photo from this server (/photos/web/<key>-<size>.webp).
Switch it off with DISH_PHOTO_SEARCH=0.
"""
import hashlib
import html
import json
import logging
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from . import dishnames, engine
from .models import WebPhoto
from .photos import PhotoError, prepare

log = logging.getLogger(__name__)

COMMONS = 'https://commons.wikimedia.org/w/api.php'
OPENVERSE = 'https://api.openverse.org/v1/images/'
TIMEOUT = 8
MOST_BYTES = 12 * 1024 * 1024
TRY_AGAIN_AFTER = timedelta(days=7)  # a dish nobody had a photo of: look again after this
FREE = re.compile(r'^(cc0|public domain|pd\b|pd-|cc[ -]by(-sa)?[ -]\d)', re.I)
OPENVERSE_LICENSE = {'by': 'CC BY', 'by-sa': 'CC BY-SA', 'cc0': 'CC0', 'pdm': 'Public domain'}
# Not a photo of the dish ready to eat.
NOT_THE_DISH = re.compile(r'\b(logo|map|menu|packet|package|pack|box|label|sign|board|shop|store|restaurant|stall|vendor|plant|field|farm|'
                          r'crop|seeds?|flower|tree|diagram|icon|svg|cartoon|drawing|illustration|stamp|woman|man|girl|boy|people|'
                          r'wedding|temple|raw|uncooked|market|bazaar|screenshot|advert\w*|poster|mix|masala powder|instant|ready to eat|'
                          r'deer|car|truck|bus|dog|cat|bird|portrait|selfie|building|crowd|class|kolam|rangoli|'
                          r'making|preparation|preparing|process|ingredients)\b', re.I)
# Words in a dish's name that a photo's title needn't repeat.
DESCRIPTIVE = set('easy quick simple healthy homemade home style special classic tasty the a an of with and in on for my our recipe dish '
                  'leftover one pot fresh'.split())


def key_for(name):
    """A short, address-safe key for a dish name ('Bhel Puri' and 'bhel  puri' share one)."""
    return hashlib.sha1(' '.join(dishnames.words(name)).encode()).hexdigest()[:20]


def _core(name):
    """The words a photo must name: 'Easy Homemade Bhel Puri' -> ['bhel', 'puri']. Latin letters only: search engines know
    the English names."""
    name = re.split(r'\bwith\b|\(', str(name or '').lower())[0]
    return [w for w in re.findall(r'[a-z0-9]+', name) if w not in DESCRIPTIVE][:6]


def _names(text):
    return re.findall(r'[a-z0-9]+', str(text or '').lower())


def _names_all(want, text):
    have = _names(text)
    return bool(want) and all(any(dishnames._same_word(w, h) for h in have) for w in want)


def _unwanted(text, want):
    """Says it isn't the dish ready to eat, unless that word is part of the dish's own name ('raw mango chutney')."""
    return any(m.group(0).lower() not in want for m in NOT_THE_DISH.finditer(text))


def _text(value):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', '', str(value or '')))).strip()


RESTING = {}  # site -> until when we leave it alone, after it said "too many requests"


def _get(url):
    """GET, with a plain name for this program. Raises on any problem. (Tests replace this.)"""
    site = urllib.parse.urlparse(url).netloc
    if RESTING.get(site, 0) > time.time():
        raise OSError(f'{site} asked us to wait')
    request = urllib.request.Request(url, headers={'User-Agent': settings.DISH_PHOTO_USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310  (fixed https addresses)
            return response.read(MOST_BYTES + 1)
    except urllib.error.HTTPError as err:
        if err.code in (429, 503):  # "too many requests": wait as long as it asks, two minutes at least
            wait = str(err.headers.get('Retry-After') or '')
            RESTING[site] = time.time() + max(120, int(wait) if wait.isdigit() else 0)
        raise


def _commons(name, want):
    params = {'action': 'query', 'format': 'json', 'formatversion': 2, 'generator': 'search', 'gsrnamespace': 6, 'gsrlimit': 20,
              'gsrsearch': f'{name} filetype:bitmap', 'prop': 'imageinfo', 'iiprop': 'url|size|mime|extmetadata', 'iiurlwidth': 1200,
              'iiextmetadatafilter': 'LicenseShortName|Artist|LicenseUrl|Restrictions'}
    pages = json.loads(_get(COMMONS + '?' + urllib.parse.urlencode(params))).get('query', {}).get('pages', [])
    out = []
    for p in pages:
        info = (p.get('imageinfo') or [None])[0] or {}
        meta = info.get('extmetadata') or {}
        title = re.sub(r'^File:|\.\w+$', '', p.get('title') or '')
        license_ = _text((meta.get('LicenseShortName') or {}).get('value'))
        w, h = info.get('width') or 0, info.get('height') or 0
        if (info.get('mime') not in ('image/jpeg', 'image/png', 'image/webp') or w < 640 or h < 480 or not 0.6 <= w / max(h, 1) <= 2.2
                or not FREE.match(license_) or _text((meta.get('Restrictions') or {}).get('value'))
                or _unwanted(title, want) or not _names_all(want, title)):
            continue
        out.append({'url': info.get('thumburl') or info.get('url'), 'score': 10 - len(_names(title)) + min(w, 2000) / 1000,
                    'credit': {'title': title[:120], 'by': _text((meta.get('Artist') or {}).get('value'))[:120] or 'Unknown',
                               'license': license_[:40], 'licenseUrl': _text((meta.get('LicenseUrl') or {}).get('value'))[:300],
                               'link': info.get('descriptionurl') or '', 'source': 'Wikimedia Commons'}})
    return out


def _openverse(name, want):
    params = {'q': name, 'license_type': 'commercial,modification', 'page_size': 20}
    results = json.loads(_get(OPENVERSE + '?' + urllib.parse.urlencode(params))).get('results', [])
    out = []
    for x in results:
        w, h = x.get('width') or 0, x.get('height') or 0
        title = (x.get('title') or '').strip()
        tags = ' '.join(t.get('name', '') for t in x.get('tags') or [] if isinstance(t, dict))
        if (x.get('source') == 'wikimedia' or x.get('license') not in OPENVERSE_LICENSE or w < 800 or h < 560 or not 0.6 <= w / max(h, 1) <= 2.2
                or _unwanted(f'{title} {tags}', want) or not (_names_all(want, title) or _names_all(want, f'{title} {tags}'))):
            continue
        license_ = OPENVERSE_LICENSE[x['license']] + (f" {x.get('license_version') or '2.0'}" if x['license'] in ('by', 'by-sa') else '')
        out.append({'url': x.get('url'), 'score': 3 * _names_all(want, title) - len(_names(title)) / 10 + min(w, 2000) / 1000,
                    'credit': {'title': title[:120] or 'Untitled', 'by': (x.get('creator') or 'Unknown').strip()[:120], 'license': license_,
                               'licenseUrl': x.get('license_url') or '', 'link': x.get('foreign_landing_url') or '',
                               'source': 'Flickr' if x.get('source') == 'flickr' else (x.get('source') or 'Openverse').title()}})
    return out


def _search(names):
    """The best photo for any of these names: Wikimedia Commons first, then Openverse. ({'url', 'credit'}, or None.)"""
    for search in (_commons, _openverse):
        for name in names:
            want = _core(name)
            if not want:
                continue
            try:
                found = sorted(search(name, want), key=lambda c: -c['score'])
            except Exception as err:  # noqa: BLE001  a site that's down or slow: try the next one
                log.warning('Dish photo search (%s) failed for %r: %s', search.__name__, name, err)
                continue
            for candidate in found[:3]:
                try:
                    return {**candidate, 'sizes': prepare(_get(candidate['url']))}
                except (PhotoError, OSError, ValueError) as err:
                    log.info('Dish photo %s skipped: %s', candidate['url'], err)
    return None


def lookup(name, alt='', may_search=lambda: True):
    """The real photo for a dish name: {'key', 'v', 'credit'}, or None. Searched once; later it comes from the database.
    `may_search()` is asked before searching the web (a limit on how often one phone may)."""
    names = [n for n in dict.fromkeys(str(x or '').strip()[:80] for x in [name, *re.split(r'\s*/\s*', str(alt or ''))]) if _core(n)]
    if not names:
        return None
    key = key_for(names[0])
    row = WebPhoto.objects.filter(key=key).defer('large', 'small').first()
    if row and (row.credit or timezone.now() - row.checked_at < TRY_AGAIN_AFTER):
        return {'key': key, 'v': row.version, 'credit': row.credit} if row.credit else None
    if not settings.DISH_PHOTO_SEARCH or not may_search():
        return None
    found = _search(names)
    with transaction.atomic():
        row, _ = WebPhoto.objects.update_or_create(key=key, defaults={
            'name': names[0], 'credit': found and found['credit'],
            'large': found and found['sizes']['large'], 'small': found and found['sizes']['small']})
    return {'key': key, 'v': row.version, 'credit': row.credit} if found else None


def credits():
    """Every photo found this way, for the photo credits page."""
    return [{'name': r['name'], **r['credit']} for r in WebPhoto.objects.exclude(credit=None).order_by('name').values('name', 'credit')]


def looks_like_a_dish(name):
    """Worth searching for: a few words, not a single ingredient ('paneer' is an ingredient; 'paneer tikka' is a dish)."""
    words = _core(name)
    return 1 <= len(words) <= 6 and not (len(words) == 1 and engine.parse_ingredients(name)['found'] and not engine.parse_ingredients(name)['unknown'])
