"""Plain web pages outside the app: the home page (/about), the terms of use (/terms), the privacy policy (/privacy), who took
the dish photos (/photo-credits), and the dish photos admins uploaded (/photos/...)."""
from django.conf import settings
from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from . import ai, errors, i18n, security, weather, webphotos
from .models import RecipePhoto, WebPhoto

PRIVACY_UPDATED = '14 December 2026'
TERMS_UPDATED = '14 December 2026'


def _said(names):
    """['Hindi', 'Telugu', 'Tamil'] -> 'Hindi, Telugu and Tamil'."""
    return names[0] if len(names) == 1 else ', '.join(names[:-1]) + ' and ' + names[-1]


@require_GET
def about(request):
    """Ballava's public home page: what it does, for people who haven't signed in (and for Google's and the Play Store's
    reviewers, who look for a home page that says what the app is)."""
    return render(request, 'kitchen/about.html', {
        'contact': settings.PRIVACY_CONTACT, 'play_store': settings.PLAY_STORE_URL, 'ai': bool(ai.ai_key()),
        'language_names': _said([i18n.NAMES[code] for code in i18n.LANGS]),
        'site': settings.PUBLIC_URL or request.build_absolute_uri('/').rstrip('/'),
    })


@require_GET
def terms(request):
    """The terms of use, with the health and food-safety disclaimer. Like the privacy policy, it follows how this server is
    set up (which AI)."""
    return render(request, 'kitchen/terms.html', {
        'updated': TERMS_UPDATED, 'owner': settings.SITE_OWNER, 'contact': settings.PRIVACY_CONTACT,
        'ai': ai.provider_label() if ai.ai_key() else '',
    })


def privacy(request):
    """The privacy policy. It follows how this server is set up: which AI, which sign-in services, how long data is kept."""
    return render(request, 'kitchen/privacy.html', {
        'updated': PRIVACY_UPDATED, 'retention': settings.DATA_RETENTION_DAYS,
        'errors': errors.region(settings.SENTRY_DSN) if settings.SENTRY_DSN else '',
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
