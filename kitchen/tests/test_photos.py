"""Dish photos: every recipe-book dish has a real, credited photo built in; admins can upload their own instead."""
import html
import io
import re
from pathlib import Path

import pytest
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from kitchen import engine, photos
from kitchen.models import RecipePhoto
from .conftest import Api

PUBLIC = Path(settings.BASE_DIR) / 'public' / 'dishes'
SOURCES = {'Wikimedia Commons': 'https://commons.wikimedia.org/wiki/File:', 'Flickr': 'https://www.flickr.com/photos/'}
FREE = re.compile(r'^(CC0|Public domain|CC BY(-SA)? [1-4]\.[05]( [a-z]{2})?)$')  # e.g. CC BY-SA 4.0, CC BY 2.5, CC BY 3.0 us

pytestmark = pytest.mark.django_db


def jpeg(width=1600, height=1000, colour=(200, 120, 40)):
    buf = io.BytesIO()
    Image.new('RGB', (width, height), colour).save(buf, 'JPEG')
    return buf.getvalue()


def sizes(data):
    image = Image.open(io.BytesIO(data))
    return image.format, image.size


def upload(admin_client, recipe_id='dal_tadka', data=None, name='dal.jpg', **extra):
    return admin_client.post(f'/admin/recipe-book/{recipe_id}/photo/', {'action': 'upload', 'credit': 'Photo: Asha',
                                                                        'photo': SimpleUploadedFile(name, data or jpeg(), 'image/jpeg'), **extra}, follow=True)


def test_photos_are_cropped_and_shrunk_once():
    out = photos.prepare(jpeg(3000, 1000))  # very wide: cropped around the middle, never squashed
    assert sizes(out['large']) == ('WEBP', (1200, 900)) and sizes(out['small']) == ('WEBP', (480, 360))
    with pytest.raises(photos.PhotoError, match="isn't a photo"):
        photos.prepare(b'not a picture at all')
    with pytest.raises(photos.PhotoError, match='too small'):
        photos.prepare(jpeg(200, 150))


def test_an_admin_adds_a_photo_and_everyone_sees_it(admin_client, client):
    page = html.unescape(upload(admin_client).content.decode())
    assert 'Photo added to Dal Tadka' in page and '/photos/dal_tadka-large.webp?v=' in page and 'Photo: Asha' in page
    photo = RecipePhoto.objects.get()
    assert photo.credit == 'Photo: Asha'

    catalog = Api().get_json('catalog')[1]
    assert catalog['photos'] == {'dal_tadka': photo.version}, 'phones learn which dishes have their own photo'
    assert Api().post_json('brain/recipe', {'recipeId': 'dal_tadka'})[1]['photo'] == {'by': 'Photo: Asha'}, 'credited under the photo'
    r = client.get(f'/photos/dal_tadka-small.webp?v={photo.version}')
    assert r.status_code == 200 and r['Content-Type'] == 'image/webp' and 'immutable' in r['Cache-Control']
    assert sizes(b''.join(r))[1] == (480, 360)
    assert 'immutable' not in client.get('/photos/dal_tadka-large.webp')['Cache-Control'], 'without its version, only kept briefly'
    assert client.get('/photos/no_such_dish-small.webp').status_code == 404

    book = admin_client.get('/admin/recipe-book/').content.decode()
    assert '(1 your own)' in book and '/photos/dal_tadka-small.webp' in book and '/dishes/dal_tadka-small.webp' not in book
    page = html.unescape(admin_client.post('/admin/recipe-book/dal_tadka/photo/', {'action': 'remove'}, follow=True).content.decode())
    assert 'Your photo of Dal Tadka is removed. The app shows its built-in photo again.' in page and not RecipePhoto.objects.exists()


def test_bad_photos_are_explained_and_nothing_changes(admin_client):
    page = html.unescape(upload(admin_client, data=b'%PDF-1.4 not an image', name='menu.pdf').content.decode())
    assert "isn't a photo Ballava can read" in page and not RecipePhoto.objects.exists()
    assert admin_client.post('/admin/recipe-book/not_a_recipe/photo/', {'action': 'remove'}).status_code == 404
    assert admin_client.get('/admin/recipe-book/dal_tadka/photo/').status_code == 405


def test_family_accounts_cannot_change_photos(make_user):
    family = make_user()
    r = family.post('/admin/recipe-book/dal_tadka/photo/', {'action': 'upload', 'photo': SimpleUploadedFile('a.jpg', jpeg(), 'image/jpeg')})
    assert r.status_code == 302 and not RecipePhoto.objects.exists(), 'sent to sign in as an admin'


def test_every_recipe_book_dish_has_a_real_credited_photo():
    assert set(photos.BUILT_IN) == {r['id'] for r in engine.ALL_RECIPES}
    for rid, p in photos.BUILT_IN.items():
        assert FREE.match(p['license']), (rid, p['license'])
        assert p['by'] and p['link'].startswith(SOURCES[p['source']]), rid
        assert p['license_url'] or p['license'] in ('CC0', 'Public domain'), rid
        for size, shape in (('large', (1200, 900)), ('small', (480, 360))):
            assert sizes((PUBLIC / f'{rid}-{size}.webp').read_bytes()) == ('WEBP', shape), (rid, size)
    assert sorted(f.name for f in PUBLIC.iterdir()) == sorted(f'{rid}-{size}.webp' for rid in photos.BUILT_IN for size in ('large', 'small')), \
        'no stray pictures'


def test_phones_get_the_built_in_photos_and_their_credit(api):
    catalog = api.get_json('catalog')[1]
    assert catalog['builtInPhotos']['dal_tadka'] == photos.BUILT_IN['dal_tadka']['v'] and catalog['photos'] == {}
    credit = api.post_json('brain/recipe', {'recipeId': 'dal_tadka'})[1]['photo']
    built_in = photos.BUILT_IN['dal_tadka']
    assert credit == {'by': built_in['by'], 'license': built_in['license'], 'licenseUrl': built_in['license_url'], 'link': built_in['link'],
                      'source': built_in['source']}


def test_the_photo_credits_page_names_every_photographer(client):
    page = html.unescape(client.get('/photo-credits').content.decode())
    for p in photos.BUILT_IN.values():
        assert p['by'] in page and p['link'] in page
    assert '/dishes/dal_tadka-small.webp?v=' in page


def test_admins_see_the_built_in_photo_and_can_replace_it(admin_client):
    page = html.unescape(admin_client.get('/admin/recipe-book/dal_tadka/').content.decode())
    assert '/dishes/dal_tadka-large.webp?v=' in page and 'Built-in photo by' in page and 'Replace the photo' in page
    assert 'with AI' not in page, 'no AI-made photos'
    book = admin_client.get('/admin/recipe-book/').content.decode()
    assert f'{len(photos.BUILT_IN)} of {len(photos.BUILT_IN)} have a photo' in book and '/dishes/jeera_rice-small.webp' in book
