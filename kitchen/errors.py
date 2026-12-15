"""Error reports: so whoever runs Ballava hears when something breaks for a family, instead of finding out from a complaint.

Every error is written to the server's log (on Render: your service > Logs). With SENTRY_DSN set (a free project at sentry.io),
errors also go to Sentry, which groups them and emails you: crashes on the server, and errors in the app's screens on people's
phones (the phone tells the server, POST /api/report-error, and the server passes it on, so the phone talks to no other site).

What a report holds: what went wrong and where (the code, the page's address without anything after ?, the app's screen by
name only, the browser).
Never sent: who it was, cookies, what they typed or sent (request bodies), what was asked of the AI or what it answered, or the
values inside the code when it failed. Ballava's privacy policy says so when this is switched on.
"""
import logging
import re

log = logging.getLogger('kitchen')
_on = {'sentry': False}
# Anything after ? or # can carry a sign-in code, a token or a vote link: never sent.
_AFTER_PATH = re.compile(r'[?#].*$', re.S)
LONGEST = {'message': 300, 'where': 200, 'stack': 3000, 'version': 40, 'browser': 300}


_SCREEN = re.compile(r'#/[a-z-]{1,40}', re.I)


def path_only(url):
    return _AFTER_PATH.sub('', str(url or ''))[:300]


def screen_only(where):
    """'/#/recipe/dal?x=1' -> '/#/recipe': the page and the app's screen (its name only, never what's after it)."""
    where = str(where or '')
    screen = _SCREEN.match(where, where.find('#')) if '#' in where else None
    return path_only(where) + (screen.group(0) if screen else '')


def scrub(event, hint=None):
    """The last check before an error leaves the server: what went wrong and where, never who or what they sent."""
    event.pop('user', None)
    request = event.get('request')
    if isinstance(request, dict):
        headers = request.get('headers') if isinstance(request.get('headers'), dict) else {}
        event['request'] = {'url': path_only(request.get('url')), 'method': request.get('method'),
                            'headers': {k: v for k, v in headers.items() if k.lower() == 'user-agent'}}
    for crumb in (event.get('breadcrumbs') or {}).get('values') or []:
        scrub_crumb(crumb)
    return event


def scrub_crumb(crumb, hint=None):
    """Breadcrumbs (what happened just before) keep the addresses the server called, without anything after ?."""
    data = crumb.get('data') if isinstance(crumb, dict) else None
    if isinstance(data, dict) and 'url' in data:
        data['url'] = path_only(data['url'])
    return crumb


def start(dsn, release=None, environment=None):
    """Switch on Sentry (from config/settings.py, when SENTRY_DSN is set)."""
    import sentry_sdk
    sentry_sdk.init(
        dsn=dsn, release=release or None, environment=environment, before_send=scrub, before_breadcrumb=scrub_crumb,
        traces_sample_rate=0,  # errors only: no performance tracing
        data_collection={
            'user_info': False, 'cookies': {'mode': 'off'}, 'http_bodies': [], 'url_query_params': {'mode': 'off'},
            'http_headers': {'request': {'mode': 'allowlist', 'terms': ['user-agent']}},
            'gen_ai': {'inputs': False, 'outputs': False}, 'stack_frame_variables': False, 'database_query_data': False,
        },
    )
    _on['sentry'] = True


def sentry_on():
    return _on['sentry']


def region(dsn):
    """Where Sentry keeps the reports, from the DSN's address: an account made in its EU region sends to ...ingest.de.sentry.io."""
    host = str(dsn or '').split('@')[-1].split('/')[0].lower()
    return 'Germany' if '.de.sentry.io' in host else 'the United States'


def clip(value, field):
    return str(value or '').strip()[:LONGEST[field]]


def phone_error(message, where='', stack='', version='', browser=''):
    """An error in the app's screens on someone's phone. Logged, and passed on to Sentry when it's switched on."""
    message, where = clip(message, 'message') or 'Unknown error', screen_only(clip(where, 'where'))
    log.warning('Error in the app on a phone: %s (at %s, version %s)', message, where or '?', clip(version, 'version') or '?')
    if not _on['sentry']:
        return False
    import sentry_sdk
    with sentry_sdk.new_scope() as scope:
        scope.set_tag('side', 'phone')
        scope.set_context('app', {'where': where, 'version': clip(version, 'version'), 'browser': clip(browser, 'browser')})
        scope.set_extra('stack', clip(stack, 'stack'))
        scope.fingerprint = ['phone', message]  # the same error on many phones is one issue, not hundreds
        sentry_sdk.capture_message(f'In the app: {message}', level='error')
    return True
