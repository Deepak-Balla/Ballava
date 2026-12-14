"""The daily phone alert (Settings -> Phone alerts): one short message a day, in the family's language, from REMINDER_HOUR
their time, and only when there's something worth saying:

- special days: a birthday, anniversary, puja or exam days a week before, and on the day;
- food that goes off today or tomorrow, with a dish to use it in ("Paneer goes off tomorrow. How about Palak Paneer?");
- food that has gone off and is still in the kitchen ("Curd has gone off. Check it, and take it out of My kitchen.");
- staples running low (each said at most once a week);
- grocery spending close to or over the family's monthly budget (More -> Grocery spending), once a month each;
- rain or a hot day in the family's city (Settings -> Season and weather), with a dish for it;
- on Sundays, the week at the table in one line (kitchen/report.py).

Two buttons can come with it: "Remove from kitchen" for food that has gone off, and "Add to shopping list" for staples
running low. A tap works without opening the app: the alert carries a signed note of whose it is and what it named
(sign_act), and the phone sends it back to /api/push/act, which changes the family's data (press).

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
from django.core import signing
from django.db import transaction
from django.utils import timezone

from . import groceries, i18n, planner, push, report, seasons
from .models import FamilyData, Household, PushSubscription
from .security import ApiError

log = logging.getLogger('kitchen')
URL = './#/dashboard'
LOW_AGAIN_DAYS = 7
SOON_WITH_DISH, SOON_MAX = 2, 6  # food going off today or tomorrow: the first two with a dish to use it in, the rest named
GONE_MAX = 4  # food that has gone off, named per alert (any more come the next day)
REMEMBER_DAYS = 30  # how long what was said is remembered
ICON = {'birthday': '🎂', 'anniversary': '💍', 'puja': '🙏', 'exam': '📚'}
BUDGET_NEAR = 0.9  # of the monthly budget: said once when spending gets here, and once more if it goes over
ACT_SALT, ACT_DAYS = 'ballava.alert-button', 3  # an alert's buttons work for 3 days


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


def compose(data, now_ms, tz, told=None, act=None):
    """(message or None, what to remember as told) for one family: {title, body, url, tag}, and with `act` ({u: the user,
    h: their family, lang}) the buttons: {actions: [{action, title}], act: the signed note the buttons send back}."""
    from .api import context
    told = dict(told or {})
    today = planner.day_key(now_ms, tz)
    remembered = planner.add_days(today, -REMEMBER_DAYS)  # what was said before this is forgotten
    prefs = data.get('prefs') if isinstance(data.get('prefs'), dict) else {}
    body = {key: data.get(key) for key in ('pantry', 'members', 'history', 'aiRecipes', 'savedDishes', 'pins')}
    ctx = context({**body, 'tz': tz, 'fastDays': prefs.get('fastDays'), 'notKept': prefs.get('notKept')})
    plan = data.get('plan') if isinstance(data.get('plan'), dict) else {}
    lines = [(line, {}) for line in _special_lines(data, today)]  # (what to say, what to remember once it's said)
    buttons = {}  # the line's place -> (the button, what it acts on), when `act` says whose alert it is
    soon = groceries.use_up(ctx['pantry'], plan, ctx['members'], ctx['extra'], ctx['extra_recipes'], ctx['hidden'], ctx['ratings'],
                            now=now_ms, tz=tz, within=1, limit=SOON_MAX)
    lines.extend((_use_up_line(item), {}) for item in soon[:SOON_WITH_DISH])
    if more := soon[SOON_WITH_DISH:]:
        lines.append((i18n.t('⏳ Also going off today or tomorrow: {items}.', items=', '.join(x['name'] for x in more)), {}))
    # Food that has gone off: said once, and again a month later (when `told` forgets it) if it's still in the kitchen.
    gone = [g for g in groceries.gone_off(ctx['pantry'], now=now_ms, tz=tz)
            if str(told.get(f"gone:{g['id']}:{g['day']}") or '') < remembered][:GONE_MAX]
    if gone:
        buttons[len(lines)] = ('remove', [g['id'] for g in gone])
        names = ', '.join(g['name'] for g in gone)
        lines.append((i18n.t('⚠️ {item} has gone off. Check it, and take it out of My kitchen.', item=names) if len(gone) == 1
                      else i18n.t('⚠️ Gone off: {items}. Check them, and take them out of My kitchen.', items=names),
                      {f"gone:{g['id']}:{g['day']}": today for g in gone}))
    shopping = [s for s in data.get('shopping') or [] if isinstance(s, (str, dict))]
    low = groceries.stock(ctx['pantry'], ctx['log'], plan, ctx['members'], ctx['extra'], now=now_ms, tz=tz, shopping=shopping)['low']
    recent = planner.add_days(today, -LOW_AGAIN_DAYS)
    fresh_low = [r for r in low if str(told.get('low:' + r['id']) or '') <= recent][:3]
    if fresh_low:
        buttons[len(lines)] = ('list', [[r['id'], r.get('buy') or '', r.get('buyGrams') or 0] for r in fresh_low])
        lines.append((i18n.t('📉 Running low: {items}. Add them to your shopping list?', items=', '.join(r['name'] for r in fresh_low)),
                      {'low:' + r['id']: today for r in fresh_low}))
    if (budget := _budget_line(data, prefs, today, told)):
        lines.append(budget)
    if prefs.get('seasonal') is not False and isinstance(prefs.get('city'), str) and prefs['city']:
        lines.extend((line, {}) for line in _weather_lines(ctx, prefs['city'], today, tz))
    if planner.weekday_of(today) == 0 and (week := report.weekly(ctx, plan, now=now_ms, ideas=False)):
        lines.append((i18n.t('🥗 This week: leafy greens on {greens} of 7 days, protein on {protein}. Open Ballava for the full report.',
                             greens=week['days']['greens'], protein=week['days']['protein']), {}))
    # A push message holds about 3 KB (less in Hindi, Telugu or Tamil letters): the last lines wait for another day.
    while lines and len(push.payload(_message([line for line, _ in lines], buttons, act))) > push.MAX_PAYLOAD:
        lines.pop()
    message = _message([line for line, _ in lines], buttons, act) if lines else None
    for _, said in lines:
        told.update(said)
    return message, {k: v for k, v in told.items() if isinstance(v, str) and v >= remembered}


def _message(texts, buttons=None, act=None):
    title, rest = ('Ballava', texts) if len(texts) == 1 else (texts[0], texts[1:])
    message = {'title': title, 'body': '\n'.join(rest), 'url': URL, 'tag': 'ballava-daily'}
    shown = [b for at, b in sorted((buttons or {}).items()) if at < len(texts)][:2]  # phones show two buttons at most
    if act and shown:
        message['actions'] = [{'action': kind, 'title': BUTTON[kind]()} for kind, _ in shown]
        message['act'] = sign_act(act, dict(shown))
    return message


BUTTON = {'remove': lambda: i18n.t('Remove from kitchen'), 'list': lambda: i18n.t('Add to shopping list')}


def sign_act(act, what):
    """The note an alert's buttons send back: whose alert it is, and what it named. Signed, so it can't be made up or changed."""
    return signing.dumps({'u': act['u'], 'h': act['h'], 'lang': act.get('lang') or 'en', **what}, salt=ACT_SALT, compress=True)


def press(token, action):
    """A button on the alert was tapped (/api/push/act): take the gone-off food out of the kitchen ('remove'), or put what's
    running low on the shopping list ('list'). Returns what to show on the phone. The family's data gets a new version, so
    every phone takes the change."""
    try:
        note = signing.loads(str(token or ''), salt=ACT_SALT, max_age=ACT_DAYS * 86400)
    except signing.BadSignature:  # also when it's too old
        raise ApiError(403, 'This alert is too old. Open Ballava to do it there.') from None
    if action not in BUTTON or not note.get(action):
        raise ApiError(400, 'Unknown button.')
    lang = i18n.use(note.get('lang'))  # the answer in the family's language
    try:
        return _press(note, action)
    finally:
        i18n.done(lang)


def _press(note, action):
    household = Household.objects.filter(pk=note.get('h'), people__user_id=note.get('u')).first()
    if not household:  # they left the family, or the account is gone
        raise ApiError(403, 'This alert is too old. Open Ballava to do it there.')
    key = 'pantry' if action == 'remove' else 'shopping'
    with transaction.atomic():
        row = FamilyData.objects.select_for_update().filter(household=household, key=key).first()
        value = row.value if row and isinstance(row.value, list) else []
        if action == 'remove':  # only what is still past its date: something bought again since then stays
            now = time.time() * 1000
            gone = {p['id'] for p in value if isinstance(p, dict) and p.get('id') in {str(i) for i in note['remove']}
                    and isinstance(p.get('expiresAt'), (int, float)) and p['expiresAt'] < now}
            done = sorted(gone)
            new = [p for p in value if not (isinstance(p, dict) and p.get('id') in gone)]
        else:
            have = {(s.get('id') if isinstance(s, dict) else s) for s in value}
            rows = [{'id': str(i), 'done': False, **({'amount': str(a)[:40]} if a else {}), **({'grams': g} if isinstance(g, int) and g > 0 else {})}
                    for i, a, g in note['list'] if str(i) not in have]
            done, new = [r['id'] for r in rows], value + rows
        if done:
            if row:
                row.value, row.version = new, row.version + 1
                row.save()
            else:
                FamilyData.objects.create(household=household, key=key, value=new, version=1)
    names = ', '.join(groceries._name(i) for i in done)
    if action == 'remove':
        say = i18n.t('Taken out of My kitchen: {items}.', items=names) if done else i18n.t('Already out of My kitchen.')
    else:
        say = i18n.t('Added to your shopping list: {items}.', items=names) if done else i18n.t('Already on your shopping list.')
    return {'ok': True, 'say': say}


def rupees(amount):
    """15000 -> '₹15,000', 120000 -> '₹1,20,000' (Indian grouping)."""
    whole = str(int(float(amount) + 0.5))  # half a rupee rounds up, as on a bill
    head, groups = whole[:-3], [whole[-3:]]
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return '₹' + ','.join(groups)


def _budget_line(data, prefs, today, told):
    """This month's grocery spending against the family's budget: said when it reaches 90%, and again if it goes over."""
    try:
        budget = float(prefs.get('budget') or 0)
    except (TypeError, ValueError):
        return None
    if budget <= 0:
        return None
    month, spent = today[:7], 0.0
    for s in data.get('spending') or []:
        if isinstance(s, dict) and str(s.get('date') or '')[:7] == month:
            try:
                spent += max(0.0, float(s.get('amount') or 0))
            except (TypeError, ValueError):
                continue
    level = 'over' if spent > budget else 'near' if spent >= budget * BUDGET_NEAR else None
    key = f'budget:{month}:{level}'
    if not level or told.get(key):
        return None
    text = (i18n.t("💸 Groceries this month: {spent}, over your {budget} budget.", spent=rupees(spent), budget=rupees(budget)) if level == 'over'
            else i18n.t("💸 Groceries this month: {spent} of your {budget} budget.", spent=rupees(spent), budget=rupees(budget)))
    return text, {key: today, f'budget:{month}:near': today}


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
        act = {'u': sub.user_id, 'h': household.pk, 'lang': sub.lang} if household else None
        return compose(family_data(household), int(now.timestamp() * 1000), sub.tz, sub.told, act=act)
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
