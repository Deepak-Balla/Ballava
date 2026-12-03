"""Plain web pages outside the app: the privacy policy (/privacy), and dish photos (/photos/...)."""
from django.conf import settings
from django.http import Http404, HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET

from . import ai, security
from .models import RecipePhoto

PRIVACY_UPDATED = '3 December 2026'


def privacy(request):
    """The privacy policy. It follows how this server is set up: which AI, which sign-in services, how long data is kept."""
    return render(request, 'kitchen/privacy.html', {
        'updated': PRIVACY_UPDATED, 'retention': settings.DATA_RETENTION_DAYS,
        'owner': settings.SITE_OWNER, 'contact': settings.PRIVACY_CONTACT,
        'ai_name': ai.provider_label() if ai.ai_key() else '', 'supabase': bool(settings.SUPABASE_AUTH_URL), 'phone': security.twilio_ready(),
    })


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
