"""Real photos for dishes that aren't in the recipe book (kitchen/webphotos.py): a freely licensed photo of exactly that dish, found
once by its name, kept and served by Ballava itself, and credited. Never a photo of another dish, of it being made, or a non-free one.
The web is faked here: nothing leaves the computer while testing."""
import html
import io
import json
import urllib.parse
from datetime import timedelta

import pytest
from django.utils import timezone
from PIL import Image

from kitchen import webphotos
from kitchen.models import WebPhoto
from .test_photos import jpeg

pytestmark = pytest.mark.django_db


def commons_page(title, url, license_='CC BY-SA 4.0', artist='<a href="https://example.org/u/Asha">Asha</a>', width=2400, height=1600,
                 mime='image/jpeg', restrictions=''):
    return {'title': f'File:{title}', 'imageinfo': [{
        'url': url, 'thumburl': url, 'width': width, 'height': height, 'mime': mime, 'descriptionurl': f'https://commons.wikimedia.org/wiki/File:{title}',
        'extmetadata': {'LicenseShortName': {'value': license_}, 'Artist': {'value': artist}, 'Restrictions': {'value': restrictions},
                        'LicenseUrl': {'value': 'https://creativecommons.org/licenses/by-sa/4.0'}}}]}


BHEL_PURI_ON_COMMONS = [
    commons_page('Bhel puri making.jpg', 'https://img.test/making.jpg'),  # being made, not ready to eat
    commons_page('Bhel Puri stall at Juhu.jpg', 'https://img.test/stall.jpg'),  # a stall
    commons_page('Chicken curry.jpg', 'https://img.test/curry.jpg'),  # another dish
    commons_page('Bhel puri plate.jpg', 'https://img.test/notfree.jpg', license_='All rights reserved'),  # not free
    commons_page('Bhel puri tiny.jpg', 'https://img.test/tiny.jpg', width=300, height=200),  # too small
    commons_page('Bhel Puri.jpg', 'https://img.test/bhel.jpg'),  # this one
]


class FakeWeb:
    """Stands in for Wikimedia Commons, Openverse and the photos they point to. Records every address asked for."""

    def __init__(self, commons=(), openverse=(), photos=None):
        self.commons, self.openverse, self.asked = list(commons), list(openverse), []
        self.photos = photos or {}

    def __call__(self, url):
        self.asked.append(url)
        if url.startswith(webphotos.COMMONS):
            return json.dumps({'query': {'pages': self.commons}} if self.commons else {'batchcomplete': True}).encode()
        if url.startswith(webphotos.OPENVERSE):
            return json.dumps({'results': self.openverse}).encode()
        if url in self.photos:
            return self.photos[url]
        raise OSError(f'not found: {url}')

    @property
    def searches(self):
        return [u for u in self.asked if u.startswith((webphotos.COMMONS, webphotos.OPENVERSE))]

    @property
    def downloads(self):
        return [u for u in self.asked if u not in self.searches]


@pytest.fixture
def web(monkeypatch, settings):
    settings.DISH_PHOTO_SEARCH = True

    def install(**kw):
        fake = FakeWeb(**kw)
        monkeypatch.setattr(webphotos, '_get', fake)
        return fake
    return install


def test_a_dish_not_in_the_book_gets_a_real_credited_photo(api, web):
    fake = web(commons=BHEL_PURI_ON_COMMONS, photos={u: jpeg() for u in ('https://img.test/bhel.jpg', 'https://img.test/making.jpg',
                                                                          'https://img.test/notfree.jpg', 'https://img.test/curry.jpg')})
    status, body = api.post_json('dish/photo', {'name': 'Bhel Puri'})
    assert status == 200 and body['photo'], body
    assert fake.downloads == ['https://img.test/bhel.jpg'], 'never the making-of, a stall, another dish, a non-free or a tiny photo'
    assert 'bhel+puri' in urllib.parse.unquote(fake.searches[0]).lower().replace(' ', '+'), 'only the dish name is searched'
    credit = body['photo']['credit']
    assert credit == {'title': 'Bhel Puri', 'by': 'Asha', 'license': 'CC BY-SA 4.0', 'licenseUrl': 'https://creativecommons.org/licenses/by-sa/4.0',
                      'link': 'https://commons.wikimedia.org/wiki/File:Bhel Puri.jpg', 'source': 'Wikimedia Commons'}
    small, large = body['photo']['small'], body['photo']['large']
    assert small.startswith('photos/web/') and small.endswith(f"-small.webp?v={WebPhoto.objects.get().version}")

    # Served by Ballava itself (the phone never reaches another site), resized like an uploaded photo, cached for good
    r = api.get('/' + large)
    assert r.status_code == 200 and r['Content-Type'] == 'image/webp' and 'immutable' in r['Cache-Control']
    assert Image.open(io.BytesIO(r.content)).size == (1200, 900)
    assert Image.open(io.BytesIO(api.get('/' + small).content)).size == (480, 360)
    assert 'immutable' not in api.get('/' + large.split('?')[0])['Cache-Control'], 'an old link is checked again soon'

    # Found once: the same dish, however it's spelled, never searches again
    asked = len(fake.asked)
    for name in ('bhel puri', 'Bhel  Puri', 'BHEL PURI'):
        assert api.post_json('dish/photo', {'name': name})[1]['photo'] == body['photo']
    assert len(fake.asked) == asked and WebPhoto.objects.count() == 1


def test_openverse_is_asked_when_commons_has_none(api, web):
    found = {'title': 'Pav bhaji', 'url': 'https://img.test/pav.jpg', 'creator': 'Ravi K', 'license': 'by', 'license_version': '2.0',
             'license_url': 'https://creativecommons.org/licenses/by/2.0/', 'foreign_landing_url': 'https://www.flickr.com/photos/ravi/1',
             'source': 'flickr', 'width': 1600, 'height': 1200, 'tags': [{'name': 'mumbai'}, {'name': 'street food'}]}
    nope = [{**found, 'title': 'Pav bhaji masala packet', 'url': 'https://img.test/packet.jpg'},  # a packet of spice mix
            {**found, 'title': 'Pav bhaji', 'url': 'https://img.test/nc.jpg', 'license': 'by-nc'}]  # not free to reuse
    fake = web(openverse=nope + [found], photos={'https://img.test/pav.jpg': jpeg(), 'https://img.test/packet.jpg': jpeg(),
                                                 'https://img.test/nc.jpg': jpeg()})
    body = api.post_json('dish/photo', {'name': 'Pav Bhaji'})[1]
    assert fake.downloads == ['https://img.test/pav.jpg']
    assert body['photo']['credit'] == {'title': 'Pav bhaji', 'by': 'Ravi K', 'license': 'CC BY 2.0', 'source': 'Flickr',
                                       'licenseUrl': 'https://creativecommons.org/licenses/by/2.0/', 'link': 'https://www.flickr.com/photos/ravi/1'}


def test_another_name_is_tried_and_a_broken_photo_is_skipped(api, web):
    fake = web(commons=[commons_page('Pesarattu.jpg', 'https://img.test/broken.jpg'), commons_page('Pesarattu dosa.jpg', 'https://img.test/ok.jpg')],
               photos={'https://img.test/broken.jpg': b'not a picture', 'https://img.test/ok.jpg': jpeg()})
    body = api.post_json('dish/photo', {'name': 'పెసరట్టు', 'alt': 'Pesarattu / Green moong dosa'})[1]
    assert body['photo']['credit']['title'] == 'Pesarattu dosa', 'the English name is searched when the name is in Telugu'
    assert fake.downloads == ['https://img.test/broken.jpg', 'https://img.test/ok.jpg']


def test_no_photo_rather_than_a_wrong_one_and_that_is_remembered(api, web):
    fake = web(commons=[commons_page('Chicken curry.jpg', 'https://img.test/curry.jpg')], photos={'https://img.test/curry.jpg': jpeg()})
    assert api.post_json('dish/photo', {'name': 'Chicken Biryani'})[1] == {'photo': None, 'later': False}
    assert fake.downloads == [] and WebPhoto.objects.get().credit is None
    searched = len(fake.searches)
    assert api.post_json('dish/photo', {'name': 'chicken biryani'})[1]['photo'] is None
    assert len(fake.searches) == searched, "a dish with no photo isn't searched again right away"
    WebPhoto.objects.update(checked_at=timezone.now() - webphotos.TRY_AGAIN_AFTER - timedelta(hours=1))
    api.post_json('dish/photo', {'name': 'chicken biryani'})
    assert len(fake.searches) > searched, 'a week later, someone may have added one'
    r = api.get(f"/photos/web/{webphotos.key_for('chicken biryani')}-large.webp")
    assert r.status_code == 404


def test_ingredients_and_switched_off_search_never_reach_the_web(api, web, settings):
    fake = web(commons=BHEL_PURI_ON_COMMONS, photos={'https://img.test/bhel.jpg': jpeg()})
    for name in ('paneer', 'rice', '', '!!!'):
        assert api.post_json('dish/photo', {'name': name})[1]['photo'] is None
    assert fake.asked == []
    settings.DISH_PHOTO_SEARCH = False
    assert api.post_json('dish/photo', {'name': 'Bhel Puri'})[1]['photo'] is None and fake.asked == []


def test_a_site_that_is_down_is_not_a_problem(api, web, monkeypatch):
    def down(url):
        raise OSError('timed out')
    web()
    monkeypatch.setattr(webphotos, '_get', down)
    assert api.post_json('dish/photo', {'name': 'Bhel Puri'})[1]['photo'] is None


def test_one_phone_cannot_search_endlessly(api, web):
    fake = web()
    for n in range(12):
        assert api.post_json('dish/photo', {'name': f'Curry {chr(97 + n) * 3}'})[1] == {'photo': None, 'later': False}
    searched = len(fake.searches)
    assert api.post_json('dish/photo', {'name': 'Curry zzz'})[1] == {'photo': None, 'later': True}, 'ask again later'
    assert len(fake.searches) == searched
    assert api.post_json('dish/photo', {'name': 'Curry aaa'})[1] == {'photo': None, 'later': False}, 'already looked up: no search needed'


def test_found_photos_are_credited_and_the_privacy_policy_says_what_is_sent(client, api, web, settings):
    web(commons=BHEL_PURI_ON_COMMONS, photos={'https://img.test/bhel.jpg': jpeg()})
    api.post_json('dish/photo', {'name': 'Bhel Puri'})
    page = html.unescape(client.get('/photo-credits').content.decode())
    assert 'Photos found for other dishes' in page and 'Bhel Puri' in page and 'Asha' in page and 'CC BY-SA 4.0' in page
    assert 'Wikimedia Commons and Openverse' in html.unescape(client.get('/privacy').content.decode()), 'they get the dish name'
    settings.DISH_PHOTO_SEARCH = False
    assert 'Openverse' not in html.unescape(client.get('/privacy').content.decode())


@pytest.mark.parametrize('name, words', [
    ('Easy Homemade Bhel Puri', ['bhel', 'puri']), ('Paneer Tikka with Mint Chutney', ['paneer', 'tikka']),
    ('Masala Dosa (crispy)', ['masala', 'dosa']), ('भेल पूरी', []),
])
def test_the_words_a_photo_must_name(name, words):
    assert webphotos._core(name) == words
