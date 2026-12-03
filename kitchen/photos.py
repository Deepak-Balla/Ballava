"""Dish photos: an admin uploads one (or has the AI make one), and every phone shows it on the dish's card and recipe page.

Each photo is cropped to 4:3 and stored twice, as WebP: 1200 x 900 for the recipe page and 480 x 360 for cards. The catalog
tells phones which dishes have a photo (and its version), and they load /photos/<recipe>-<size>.webp?v=<version>, which
browsers and the offline cache keep until it changes.
"""
import io

from django.db import transaction

from .models import RecipePhoto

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


def save(recipe_id, data, source=RecipePhoto.UPLOAD, credit=''):
    """Store a dish's photo (replacing any it had). Returns the RecipePhoto."""
    sizes = prepare(data)
    with transaction.atomic():
        photo, _ = RecipePhoto.objects.update_or_create(recipe_id=recipe_id, defaults={**sizes, 'source': source, 'credit': credit[:120]})
    return photo


def versions():
    """{recipe id: version} for every dish with a photo: what the phone needs to show them."""
    return {pid: int(at.timestamp()) for pid, at in RecipePhoto.objects.values_list('recipe_id', 'updated_at')}
