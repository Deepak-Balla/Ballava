"""Plain web pages outside the app: the privacy policy (/privacy), who took the dish photos (/photo-credits), and the dish
photos admins uploaded (/photos/...)."""
from django.conf import settings
from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from . import ai, security, weather, webphotos
from .models import RecipePhoto, WebPhoto

PRIVACY_UPDATED = '11 December 2026'


def privacy(request):
    """The privacy policy. It follows how this server is set up: which AI, which sign-in services, how long data is kept."""
    return render(request, 'kitchen/privacy.html', {
        'updated': PRIVACY_UPDATED, 'retention': settings.DATA_RETENTION_DAYS,
        'owner': settings.SITE_OWNER, 'contact': settings.PRIVACY_CONTACT,
        'ai_name': ai.provider_label() if ai.ai_key() else '', 'supabase': bool(settings.SUPABASE_AUTH_URL), 'phone': bool(security.channels()),
        'whatsapp': security.whatsapp_ready(), 'sms': security.sms_ready(),
        'photo_search': settings.DISH_PHOTO_SEARCH, 'push': bool(settings.VAPID_PRIVATE_KEY), 'weather': weather.credit(),
        'weather_met': weather.service() == 'met',
    })


def photo_credits(request):
    """Who took each built-in dish photo, and its licence: the credit the photographers asked for."""
    from . import engine, photos
    names = {r['id']: r['name'] for r in engine.ALL_RECIPES}
    rows = sorted(({'id': rid, 'name': names.get(rid, rid), **p} for rid, p in photos.BUILT_IN.items()), key=lambda x: x['name'].lower())
    return render(request, 'kitchen/photo_credits.html', {'rows': rows, 'found': webphotos.credits()})


@require_GET
def photo(request, recipe_id, size):
    """A dish's photo. The address carries its version (?v=...), so browsers may keep it for a year."""
    field = {'large': 'large', 'small': 'small'}.get(size)
    row = RecipePhoto.objects.filter(recipe_id=recipe_id).only(field, 'updated_at').first() if field else None
    if not row:
        raise Http404('No photo')
    response = HttpResponse(bytes(getattr(row, field)), content_type='image/webp')
    response['Cache-Control'] = 'public, max-age=31536000, immutable' if request.GET.get('v') == str(row.version) else 'public, max-age=300'
    return response


@require_GET
def web_photo(request, key, size):
    """A photo found for a dish that isn't in the recipe book (kitchen/webphotos.py). Versioned like the others."""
    row = WebPhoto.objects.filter(key=key).exclude(credit=None).only(size, 'checked_at').first()
    if not row or not getattr(row, size):
        raise Http404('No photo')
    response = HttpResponse(bytes(getattr(row, size)), content_type='image/webp')
    response['Cache-Control'] = 'public, max-age=31536000, immutable' if request.GET.get('v') == str(row.version) else 'public, max-age=300'
    return response
