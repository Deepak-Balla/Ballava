"""Web addresses: /admin for the admin portal, /api/... for the phone app. Everything else is the app itself."""
from django.urls import include, path, re_path
from django.views.generic import RedirectView

from kitchen import api, pages
from kitchen.admin import admin_site

urlpatterns = [
    path('admin/', admin_site.urls),
    path('api/', include('kitchen.urls')),
    # Short voting links, as shared on WhatsApp: /v/<ballot> or /v/<ballot>/<meal>-<dish>
    path('v/<slug:group>', api.vote_link),
    path('about', pages.about, name='about'),
    path('terms', pages.terms, name='terms'),
    path('privacy', pages.privacy, name='privacy'),
    path('photo-credits', pages.photo_credits, name='photo_credits'),
    re_path(r'^photos/(?P<recipe_id>[\w-]{1,40})-(?P<size>large|small)\.webp$', pages.photo, name='photo'),
    re_path(r'^photos/web/(?P<key>[0-9a-f]{20})-(?P<size>large|small)\.webp$', pages.web_photo, name='web_photo'),
    re_path(r'^v/(?P<group>[\w-]+)/(?P<choice>\d+-\d+)$', api.vote_link),
    # Browsers ask for /favicon.ico on every page, including the admin portal.
    path('favicon.ico', RedirectView.as_view(url='/icon.svg', permanent=True)),
]
