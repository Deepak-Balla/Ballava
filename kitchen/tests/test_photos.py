"""Dish photos: admins upload one (or have the AI make one), and the app shows it on the dish's card and recipe page."""
import html
import io
from types import SimpleNamespace

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from kitchen import ai, photos
from kitchen.models import RecipePhoto
from .conftest import Api
from .test_api import gemini_error, gemini_errors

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
    assert photo.source == 'upload' and photo.credit == 'Photo: Asha'

    catalog = Api().get_json('catalog')[1]
    assert catalog['photos'] == {'dal_tadka': photo.version}, 'phones learn which dishes have a photo'
    r = client.get(f'/photos/dal_tadka-small.webp?v={photo.version}')
    assert r.status_code == 200 and r['Content-Type'] == 'image/webp' and 'immutable' in r['Cache-Control']
    assert sizes(b''.join(r))[1] == (480, 360)
    assert 'immutable' not in client.get('/photos/dal_tadka-large.webp')['Cache-Control'], 'without its version, only kept briefly'
    assert client.get('/photos/no_such_dish-small.webp').status_code == 404

    book = admin_client.get('/admin/recipe-book/?photo=yes').content.decode()
    assert 'Dal Tadka' in book and 'Jeera Rice' not in book and '1 of' in book
    page = html.unescape(admin_client.post('/admin/recipe-book/dal_tadka/photo/', {'action': 'remove'}, follow=True).content.decode())
    assert 'The photo of Dal Tadka is removed' in page and not RecipePhoto.objects.exists()


def test_bad_photos_are_explained_and_nothing_changes(admin_client):
    page = html.unescape(upload(admin_client, data=b'%PDF-1.4 not an image', name='menu.pdf').content.decode())
    assert "isn't a photo Ballava can read" in page and not RecipePhoto.objects.exists()
    assert admin_client.post('/admin/recipe-book/not_a_recipe/photo/', {'action': 'remove'}).status_code == 404
    assert admin_client.get('/admin/recipe-book/dal_tadka/photo/').status_code == 405


def test_family_accounts_cannot_change_photos(make_user):
    family = make_user()
    r = family.post('/admin/recipe-book/dal_tadka/photo/', {'action': 'upload', 'photo': SimpleUploadedFile('a.jpg', jpeg(), 'image/jpeg')})
    assert r.status_code == 302 and not RecipePhoto.objects.exists(), 'sent to sign in as an admin'


class FakeImageAI:
    def __init__(self, data=None, error=None):
        self.data, self.error, self.calls, self.models = data, error, [], self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def generate_content(self, *, model, contents, config):
        self.calls.append({'model': model, 'prompt': contents, 'config': config})
        if self.error:
            raise self.error
        part = SimpleNamespace(inline_data=SimpleNamespace(data=self.data, mime_type='image/png'))
        return SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=[part]))])


@pytest.fixture
def image_ai(monkeypatch, settings):
    def install(**kw):
        fake = FakeImageAI(**kw)
        settings.AI_PROVIDER = 'gemini'
        monkeypatch.setenv('GEMINI_API_KEY', 'test-key')
        monkeypatch.setattr(ai, '_gemini_client', lambda: fake)
        return fake
    return install


def test_an_admin_can_have_the_ai_make_a_photo(admin_client, image_ai, settings):
    fake = image_ai(data=jpeg(1024, 768))
    page = html.unescape(admin_client.get('/admin/recipe-book/dal_tadka/').content.decode())
    assert 'Make a photo with AI' in page
    page = html.unescape(admin_client.post('/admin/recipe-book/dal_tadka/photo/', {'action': 'ai'}, follow=True).content.decode())
    assert 'Made a photo with AI' in page and RecipePhoto.objects.get().source == 'ai'
    call = fake.calls[0]
    assert call['model'] == settings.GEMINI_IMAGE_MODEL and 'Dal Tadka' in call['prompt'] and 'No text' in call['prompt']


def test_the_free_gemini_plan_says_photos_need_a_paid_plan(admin_client, image_ai):
    image_ai(error=gemini_error(gemini_errors.ClientError, 429, 'Quota exceeded for metric: free_tier_requests, limit: 0, model: x'))
    page = html.unescape(admin_client.post('/admin/recipe-book/dal_tadka/photo/', {'action': 'ai'}, follow=True).content.decode())
    assert 'needs a paid Gemini plan' in page and not RecipePhoto.objects.exists()


def test_no_ai_photo_button_without_gemini(admin_client):
    assert 'Make a photo with AI' not in admin_client.get('/admin/recipe-book/dal_tadka/').content.decode()
