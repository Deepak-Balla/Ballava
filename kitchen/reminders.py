"""The daily phone alert (Settings -> Phone alerts): one short message a day, in the family's language, from REMINDER_HOUR
their time, and only when there's something worth saying:

- special days: a birthday, anniversary, puja or exam days a week before, and on the day;
- food that goes off today or tomorrow, with a dish to use it in ("Paneer goes off tomorrow. How about Palak Paneer?");
- food that has gone off and is still in the kitchen ("Curd has gone off. Check it, and take it out of My kitchen.");
- staples running low (each said at most once a week);
- rain or a hot day in the family's city (Settings -> Season and weather), with a dish for it;
- on Sundays, the week at the table in one line (kitchen/report.py).

It's worked out from the family's saved data (FamilyData), the same way the Dashboard does (kitchen/groceries.py), and sent
with kitchen/push.py. Nothing here goes to the AI. send_due() runs when someone opens the app (maybe_send, at most every few
minutes per server process), from a scheduler (/api/cron/reminders), or by hand (python manage.py send_reminders). Each
phone is "claimed" in the database before sending, so two servers never send the same alert twice.
"""
import logging
import threading
import time
from datetime import timedelta, timezone as dt_timezone

from django.conf import settings
from django.utils import timezone

from . import groceries, i18n, planner, push, report, seasons
from .models import FamilyData, PushSubscription

log = logging.getLogger('kitchen')
URL = './#/dashboard'
LOW_AGAIN_DAYS = 7
SOON_WITH_DISH, SOON_MAX = 2, 6  # food going off today or tomorrow: the first two with a dish to use it in, the rest named
GONE_MAX = 4  # food that has gone off, named per alert (any more come the next day)
REMEMBER_DAYS = 30  # how long what was said is remembered
ICON = {'birthday': '🎂', 'anniversary': '💍', 'puja': '🙏', 'exam': '📚'}


def family_data(household):
    return {d.key: d.value for d in FamilyData.objects.filter(household=household)} if household else {}


def _special_lines(data, today):
    """Birthdays and the family's own days, today and a week from today."""
    from .api import occasions as clean_occasions  # the same checks as the screens' requests
    members = [m for m in data.get('members') or [] if isinstance(m, dict)]
    days = clean_occasions({'occasions': data.get('occasions')})
    week = planner.add_days(today, 7)
    lines = []
    for date in (today, week):
        soon = date != today
        born = [str(m.get('name') or '') for m in planner.birthdays_on(date, members) if m.get('name') and str(m.get('dob')) <= today]
        if born:
            who = planner._said(born)
            lines.append(i18n.t("🎂 {who}'s birthday is in a week. Ballava can plan a special menu.", who=who) if soon
                         else i18n.t('🎂 Happy birthday, {who}!', who=who))
        for o in planner.occasions_on(date, days):
            name = o.get('name') or ''
            if o['kind'] == 'exam':
                if o['date'] != date:  # only when they start
                    continue
                lines.append(i18n.t('📚 Exam days start in a week. Ballava can plan lighter meals.') if soon
                             else i18n.t('📚 Exam days start today. Good luck!'))
            elif o['kind'] == 'anniversary':
                what = i18n.t("{who}'s anniversary", who=name) if name else i18n.t('Anniversary')
                lines.append(i18n.t('💍 {what} is in a week. Ballava can plan a special menu.', what=what) if soon
                             else i18n.t('💍 Happy anniversary, {who}!', who=name) if name else i18n.t('💍 Happy anniversary!'))
            else:
                what = name or i18n.t('Puja at home')
                lines.append(i18n.t('🙏 {what} is in a week. Ballava can plan a special menu.', what=what) if soon
                             else i18n.t('🙏 {what} today.', what=what))
    return lines


def _use_up_line(item):
    when_today = item['days'] <= 0
    name, dish = item['name'], (item.get('dish') or {}).get('name')
    if dish and item.get('planned'):
        return (i18n.t("⏳ {item} goes off today. It's in {dish}, already planned.", item=name, dish=dish) if when_today
                else i18n.t("⏳ {item} goes off tomorrow. It's in {dish}, already planned.", item=name, dish=dish))
    if dish:
        return (i18n.t('⏳ {item} goes off today. How about {dish}?', item=name, dish=dish) if when_today
                else i18n.t('⏳ {item} goes off tomorrow. How about {dish}?', item=name, dish=dish))
    return i18n.t('⏳ {item} goes off today.', item=name) if when_today else i18n.t('⏳ {item} goes off tomorrow.', item=name)


def compose(data, now_ms, tz, told=None):
    """(message or None, what to remember as told) for one family: {title, body, url, tag}."""
    from .api import context
    told = dict(told or {})
    today = planner.day_key(now_ms, tz)
    remembered = planner.add_days(today, -REMEMBER_DAYS)  # what was said before this is forgotten
    prefs = data.get('prefs') if isinstance(data.get('prefs'), dict) else {}
    body = {key: data.get(key) for key in ('pantry', 'members', 'history', 'aiRecipes', 'savedDishes', 'pins')}
    ctx = context({**body, 'tz': tz, 'fastDays': prefs.get('fastDays'), 'notKept': prefs.get('notKept')})
    plan = data.get('plan') if isinstance(data.get('plan'), dict) else {}
    lines = [(line, {}) for line in _special_lines(data, today)]  # (what to say, what to remember once it's said)
    soon = groceries.use_up(ctx['pantry'], plan, ctx['members'], ctx['extra'], ctx['extra_recipes'], ctx['hidden'], ctx['ratings'],
                            now=now_ms, tz=tz, within=1, limit=SOON_MAX)
    lines.extend((_use_up_line(item), {}) for item in soon[:SOON_WITH_DISH])
    if more := soon[SOON_WITH_DISH:]:
        lines.append((i18n.t('⏳ Also going off today or tomorrow: {items}.', items=', '.join(x['name'] for x in more)), {}))
    # Food that has gone off: said once, and again a month later (when `told` forgets it) if it's still in the kitchen.
    gone = [g for g in groceries.gone_off(ctx['pantry'], now=now_ms, tz=tz)
            if str(told.get(f"gone:{g['id']}:{g['day']}") or '') < remembered][:GONE_MAX]
    if gone:
        names = ', '.join(g['name'] for g in gone)
        lines.append((i18n.t('⚠️ {item} has gone off. Check it, and take it out of My kitchen.', item=names) if len(gone) == 1
                      else i18n.t('⚠️ Gone off: {items}. Check them, and take them out of My kitchen.', items=names),
                      {f"gone:{g['id']}:{g['day']}": today for g in gone}))
    shopping = [s for s in data.get('shopping') or [] if isinstance(s, (str, dict))]
    low = groceries.stock(ctx['pantry'], ctx['log'], plan, ctx['members'], ctx['extra'], now=now_ms, tz=tz, shopping=shopping)['low']
    recent = planner.add_days(today, -LOW_AGAIN_DAYS)
    fresh_low = [r for r in low if str(told.get('low:' + r['id']) or '') <= recent][:3]
    if fresh_low:
        lines.append((i18n.t('📉 Running low: {items}. Add them to your shopping list?', items=', '.join(r['name'] for r in fresh_low)),
                      {'low:' + r['id']: today for r in fresh_low}))
    if prefs.get('seasonal') is not False and isinstance(prefs.get('city'), str) and prefs['city']:
        lines.extend((line, {}) for line in _weather_lines(ctx, prefs['city'], today, tz))
    if planner.weekday_of(today) == 0 and (week := report.weekly(ctx, plan, now=now_ms, ideas=False)):
        lines.append((i18n.t('🥗 This week: leafy greens on {greens} of 7 days, protein on {protein}. Open Ballava for the full report.',
                             greens=week['days']['greens'], protein=week['days']['protein']), {}))
    # A push message holds about 3 KB (less in Hindi, Telugu or Tamil letters): the last lines wait for another day.
    while lines and len(push.payload(_message([line for line, _ in lines]))) > push.MAX_PAYLOAD:
        lines.pop()
    message = _message([line for line, _ in lines]) if lines else None
    for _, said in lines:
        told.update(said)
    return message, {k: v for k, v in told.items() if isinstance(v, str) and v >= remembered}


def _message(lines):
    title, rest = ('Ballava', lines) if len(lines) == 1 else (lines[0], lines[1:])
    return {'title': title, 'body': '\n'.join(rest), 'url': URL, 'tag': 'ballava-daily'}


def _weather_lines(ctx, city, today, tz):
    """Rain or a hot day in the family's city today, with a dish for it (seasons.idea_for)."""
    climate = seasons.climate(city=city, tz=tz)
    mood = seasons.mood(today, climate)
    if not mood or not mood['weather'] or not (mood['rainy'] or mood['hot']):
        return []
    idea = seasons.idea_for(mood, planner.recommend(**{**ctx, 'climate': climate}, date=today, fasting_applies=False))
    if not idea:
        return []
    dish = i18n.dish(idea, planner.lookup(idea, ctx['extra'])['name'])
    if mood['rainy']:
        return [i18n.t('🌧️ Rain today. How about {dish} with chai?', dish=dish)]
    return [i18n.t('🔥 A hot day ({temp}°C). Keep {dish} ready.', temp=mood['weather']['max'], dish=dish)]


def local_now(now, tz):
    """The family's clock: `tz` is the browser's getTimezoneOffset() (India: -330), so local time is UTC minus it."""
    return now.astimezone(dt_timezone.utc).replace(tzinfo=None) - timedelta(minutes=tz)


def send_due(now=None, force=False):
    """Send today's alert to every phone where it's past REMINDER_HOUR and today's hasn't gone yet. `force` ignores the hour
    (python manage.py send_reminders --now). Returns counts."""
    counts = {'sent': 0, 'quiet': 0, 'gone': 0, 'failed': 0}
    if not push.public_key():
        return counts
    now = now or timezone.now()
    for sub in list(PushSubscription.objects.select_related('user__profile__household')):  # few rows; no open cursor while sending
        local = local_now(now, sub.tz)
        today = local.date()
        if sub.last_sent_on == today or (local.hour < settings.REMINDER_HOUR and not force):
            continue
        # Claim today's alert for this phone first, so another server process doesn't send it too.
        if not PushSubscription.objects.filter(pk=sub.pk).exclude(last_sent_on=today).update(last_sent_on=today):
            continue
        try:
            message, told = _for(sub, now)
        except Exception:  # noqa: BLE001  one family's odd data must not stop the others' alerts
            log.exception('Could not write the phone alert for subscription %s', sub.pk)
            counts['failed'] += 1
            continue
        if not message:
            counts['quiet'] += 1
            continue
        result = push.send({'endpoint': sub.endpoint, 'p256dh': sub.p256dh, 'auth': sub.auth}, message, topic='daily')
        if result == push.GONE:  # the phone turned alerts off, or the browser was reinstalled
            sub.delete()
            counts['gone'] += 1
        elif result:
            PushSubscription.objects.filter(pk=sub.pk).update(told=told)
            counts['sent'] += 1
        else:
            counts['failed'] += 1
    return counts


def _for(sub, now):
    household = getattr(getattr(sub.user, 'profile', None), 'household', None)
    token = i18n.use(sub.lang)
    try:
        return compose(family_data(household), int(now.timestamp() * 1000), sub.tz, sub.told)
    finally:
        i18n.done(token)


_last_try = {'at': 0.0}
_lock = threading.Lock()
EVERY_SECONDS = 600


def maybe_send():
    """Called when someone opens the app: sends any alerts that are due, at most every 10 minutes per server process, in
    the background so the app doesn't wait. Free hosting that sleeps when nobody visits can use /api/cron/reminders."""
    if not settings.VAPID_PRIVATE_KEY or settings.TESTING:  # tests call send_due() themselves
        return
    with _lock:
        if time.monotonic() - _last_try['at'] < EVERY_SECONDS and _last_try['at']:
            return
        _last_try['at'] = time.monotonic()

    def run():
        from django.db import connection
        try:
            send_due()
        except Exception:  # noqa: BLE001  alerts must never break the app
            log.exception('Sending phone alerts failed')
        finally:
            connection.close()
    threading.Thread(target=run, name='ballava-reminders', daemon=True).start()
