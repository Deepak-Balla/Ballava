"""Dish photos: real photos, so anyone can see what a dish looks like.

Every recipe-book dish has a built-in photo: freely licensed (Creative Commons or public domain), from Wikimedia Commons or
Flickr, with who took it, its licence and where it came from in kitchen/data/dish_photos.json. The pictures themselves are public/dishes/<recipe>-<size>.webp.

An admin can upload their own photo of any dish (in the admin portal): it replaces the built-in one, and removing it brings the
built-in one back. Uploads are cropped to 4:3 and stored twice, as WebP, in the database: 1200 x 900 for the recipe page and
480 x 360 for cards, served at /photos/<recipe>-<size>.webp.

The catalog tells phones which dishes have which photo, with a version, so browsers and the offline cache keep each one until
it changes.
"""
import io
import json
from pathlib import Path

from django.db import transaction

from .models import RecipePhoto

BUILT_IN = json.loads((Path(__file__).resolve().parent / 'data' / 'dish_photos.json').read_text(encoding='utf-8'))

SIZES = {'large': (1200, 900), 'small': (480, 360)}
MOST_BYTES = 15 * 1024 * 1024


class PhotoError(ValueError):
    pass


def _fit(image, size):
    """Crop to the size's shape around the middle, then shrink to it."""
    from PIL import ImageOps
    return ImageOps.fit(image, size, method=3, centering=(0.5, 0.5))  # 3 = bicubic


def prepare(data):
    """{'large': bytes, 'small': bytes} from an uploaded photo (JPEG, PNG or WebP). Raises PhotoError."""
    from PIL import Image, ImageOps, UnidentifiedImageError
    if not data:
        raise PhotoError('Please choose a photo.')
    if len(data) > MOST_BYTES:
        raise PhotoError('That photo is too big (15 MB at most).')
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as err:
        raise PhotoError("That file isn't a photo Ballava can read. Use a JPEG, PNG or WebP.") from err
    image = ImageOps.exif_transpose(image).convert('RGB')  # phone photos come sideways otherwise
    if min(image.size) < 300:
        raise PhotoError('That photo is too small. Use one at least 600 pixels wide.')
    out = {}
    for name, size in SIZES.items():
        buf = io.BytesIO()
        _fit(image, size).save(buf, 'WEBP', quality=82 if name == 'large' else 78, method=6)
        out[name] = buf.getvalue()
    return out


def save(recipe_id, data, credit=''):
    """Store an admin's photo of a dish (replacing any they added before). Returns the RecipePhoto."""
    sizes = prepare(data)
    with transaction.atomic():
        photo, _ = RecipePhoto.objects.update_or_create(recipe_id=recipe_id, defaults={**sizes, 'credit': credit[:120]})
    return photo


def versions():
    """{recipe id: version} for every dish with an uploaded photo."""
    return {pid: int(at.timestamp()) for pid, at in RecipePhoto.objects.values_list('recipe_id', 'updated_at')}


def built_in_versions():
    """{recipe id: version} for every dish with a built-in photo."""
    return {pid: p['v'] for pid, p in BUILT_IN.items()}


def credit(recipe_id):
    """Who to thank for the photo the app shows for this dish, for the line under it. None when there's nothing to say."""
    row = RecipePhoto.objects.filter(recipe_id=recipe_id).values('credit').first()
    if row is not None:
        return {'by': row['credit']} if row['credit'] else None
    p = BUILT_IN.get(recipe_id)
    return p and {'by': p['by'], 'license': p['license'], 'licenseUrl': p['license_url'], 'link': p['link'], 'source': p['source']}
