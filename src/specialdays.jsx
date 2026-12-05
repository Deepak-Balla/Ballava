// 🎉 Special days: birthdays (a date of birth on a family member) and the family's own days (Family → Special days):
// anniversaries, a puja at home, and exam days. Each brings a reminder a week before, and the day's meals planned to suit:
// special dishes and a sweet for a birthday, anniversary or puja (a puja without onion or garlic, if the family keeps it so),
// lighter meals on exam days. Python plans the days (kitchen/planner.py -> occasion_on); this file works out what's coming
// and shows the card. None of it is sent to the AI.
import React, { useState } from 'react';
import { SLOTS, addDays, dayKey } from './catalog.js';
import { brain, go } from './lib.js';
import { t, dayName, monthName, dishName } from './i18n.js';
import { listNames, whenLabel } from './fasting.jsx';

export const REMIND_DAYS = 7;
export const KIND_ICON = { birthday: '🎂', anniversary: '💍', puja: '🙏', exam: '📚' };

const pad = n => String(n).padStart(2, '0');
const leap = y => (y % 4 === 0 && y % 100 !== 0) || y % 400 === 0;

// 'YYYY-MM-DD' -> { y, mo, d }, or null for anything that isn't a real date.
function parse(value) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(value || '').trim());
  if (!m) return null;
  const [y, mo, d] = m.slice(1).map(Number);
  return mo >= 1 && mo <= 12 && d >= 1 && d <= new Date(2024, mo, 0).getDate() ? { y, mo, d } : null;
}

// The day in a given year. 29 February is kept on 28 February in other years (as the planner does).
const inYear = (year, b) => `${year}-${pad(b.mo)}-${pad(b.mo === 2 && b.d === 29 && !leap(year) ? 28 : b.d)}`;
const daysFrom = (a, b) => Math.round((new Date(b + 'T12:00:00') - new Date(a + 'T12:00:00')) / 86400000);
// The next time a yearly day comes round, today included.
function nextYearly(b, today) {
  const year = Number(today.slice(0, 4));
  const date = inYear(year, b);
  return date < today ? inYear(year + 1, b) : date;
}
const short = date => { const d = new Date(date + 'T12:00:00'); return `${d.getDate()} ${monthName(d.getMonth(), 'short')}`; };
const longer = date => { const d = new Date(date + 'T12:00:00'); return `${dayName(d.getDay())} ${short(date)}`; };

// "Amma & Appa's anniversary", "Satyanarayan puja", "Exam days: Riya"
export const occasionPill = o => (o.kind === 'anniversary' ? (o.name ? t("{who}'s anniversary", { who: o.name }) : t('Anniversary'))
  : o.kind === 'puja' ? o.name || t('Puja at home') : o.name ? t('Exam days: {who}', { who: o.name }) : t('Exam days'));

/** "Birthday 12 Dec", for the family list. */
export function birthdayText(member) {
  const b = parse(member?.dob);
  return b ? t('Birthday {date}', { date: short(inYear(2024, b)) }) : '';
}

/** One of the family's own days, in a line: "💍 Amma & Appa's anniversary · 14 Feb". */
export function occasionText(o) {
  if (o.kind === 'anniversary') {
    return `💍 ${o.name ? t("{who}'s anniversary", { who: o.name }) : t('Anniversary')} · ${parse(o.date) ? short(o.date) : ''}`;
  }
  if (o.kind === 'puja') {
    const when = o.yearly ? t('{date}, every year', { date: short(o.date) }) : `${longer(o.date)} ${o.date.slice(0, 4)}`;
    return `🙏 ${o.name || t('Puja at home')} · ${when}${o.noOnionGarlic !== false ? ` · ${t('no onion or garlic')}` : ''}`;
  }
  return `📚 ${o.who?.length ? t('Exams: {who}', { who: listNames(o.who) }) : t('Exam days')} · ${short(o.date)}${o.end && o.end !== o.date ? ` – ${short(o.end)}` : ''}`;
}

/**
 * What's coming in the next `within` days (today included), soonest first:
 * [{ kind, date, days, key, who, people?, years?, start?, end?, noOnionGarlic? }]. Birthdays on the same day are one entry.
 * Exam days already under way start today (`start` is their first day).
 */
export function upcomingDays(members, occasions, today = dayKey(), within = REMIND_DAYS) {
  const out = [];
  const birthdays = {};
  for (const m of members || []) {
    const b = parse(m.dob);
    if (!b || !m.name || m.dob > today) continue;
    const date = nextYearly(b, today);
    const age = Number(date.slice(0, 4)) - b.y;
    (birthdays[date] ||= { kind: 'birthday', date, people: [] }).people.push({ name: m.name, age: age > 0 && age < 130 ? age : null });
  }
  out.push(...Object.values(birthdays).map(e => ({ ...e, who: listNames(e.people.map(p => p.name)) })));
  for (const o of occasions || []) {
    const first = parse(o.date);
    if (!first) continue;
    if (o.kind === 'exam') {
      const end = o.end && o.end >= o.date ? o.end : o.date;
      if (end < today) continue;
      out.push({ kind: 'exam', date: o.date < today ? today : o.date, start: o.date, end, who: listNames(o.who || []), id: o.id });
    } else if (o.kind === 'anniversary' || (o.kind === 'puja' && o.yearly)) {
      if (o.date > addDays(today, within)) continue;
      const date = o.date >= today ? o.date : nextYearly(first, today);
      const years = Number(date.slice(0, 4)) - first.y;
      out.push({ kind: o.kind, date, who: o.name || '', years: o.kind === 'anniversary' && years > 0 ? years : null, noOnionGarlic: o.noOnionGarlic !== false, id: o.id });
    } else if (o.kind === 'puja' && o.date >= today) {
      out.push({ kind: 'puja', date: o.date, who: o.name || '', noOnionGarlic: o.noOnionGarlic !== false, id: o.id });
    }
  }
  return out.map(e => ({ ...e, days: daysFrom(today, e.date), key: `${e.kind}:${e.start || e.date}:${e.id || e.who}` }))
    .filter(e => e.days >= 0 && e.days <= within).sort((a, b) => a.days - b.days);
}

function heading(e) {
  if (e.kind === 'birthday') return e.days === 0 ? t('Happy birthday, {who}!', { who: e.who }) : t("{who}'s birthday", { who: e.who });
  if (e.kind === 'anniversary') {
    if (e.days === 0) return e.who ? t('Happy anniversary, {who}!', { who: e.who }) : t('Happy anniversary!');
    return e.who ? t("{who}'s anniversary", { who: e.who }) : t('Anniversary');
  }
  if (e.kind === 'puja') return e.who || t('Puja at home');
  return e.who ? t('Exam days: {who}', { who: e.who }) : t('Exam days');
}

/** The one-time message when the app opens: a week before, and on the day. */
export function remindText(e, today = dayKey()) {
  const when = whenLabel(e.date, today);
  if (e.kind === 'exam') return t('📚 Exam days start {when}. Ballava can plan lighter meals.', { when });
  if (e.days === 0) return `${KIND_ICON[e.kind]} ${heading(e)}`;
  return t('{icon} {what}: {when}. Ballava can plan a special menu for the day.', { icon: KIND_ICON[e.kind], what: heading(e), when });
}

// The plan days an entry covers: one day, or the exam days within the week that's planned.
const daysOf = (e, today) => {
  if (e.kind !== 'exam') return [e.date];
  const last = [e.end, addDays(today, 6)].sort()[0];
  const out = [];
  for (let d = e.date; d <= last; d = addDays(d, 1)) out.push(d);
  return out.length ? out : [e.date];
};
const plannedFor = (e, day) => (e.kind === 'birthday' ? !!day?.birthday?.length : day?.occasion?.kind === e.kind);

/** The reminder: from a week before, with a button that plans the day(s). `here` (on the Plan tab) hides "See the menu". */
export function SpecialDaysCard({ ctx, here = false }) {
  const { members, occasions, plan, setPlan, family, findRecipe, log, notify } = ctx;
  const today = dayKey();
  const [busy, setBusy] = useState(null);
  const coming = upcomingDays(members, occasions, today);
  if (!coming.length) return null;

  // Plans the day(s) again with the occasion in mind. Locked meals, and anything already cooked today, stay.
  async function planDays(e) {
    setBusy(e.key);
    try {
      const dates = daysOf(e, today);
      const existing = { ...plan };
      for (const d of dates) {
        const day = plan[d];
        const cooked = day && d === today ? SLOTS.filter(s => log.some(x => x.date === today && x.slot === s && x.recipeId === day[s])) : [];
        if (day) existing[d] = { ...day, locked: [...new Set([...(day.locked || []), ...cooked])] };
      }
      const made = await brain('plan', { ...family, start: dates[0], days: dates.length, existing });
      if (made.offline || !made.plan) { notify(t("You're offline. Connect to the internet and try again.")); return; }
      setPlan(p => {
        const next = { ...p };
        for (const [d, fresh] of Object.entries(made.plan)) {
          next[d] = { ...fresh, ...(p[d]?.vote ? { vote: p[d].vote } : {}), ...(p[d]?.poll ? { poll: p[d].poll } : {}) };
        }
        return next;
      });
      notify(e.kind === 'exam' ? t("Lighter meals are planned. Lock what you like, swap what you don't.")
        : e.kind === 'birthday' ? t("The birthday menu is planned. Lock what you like, swap what you don't.")
          : t("The special menu is planned. Lock what you like, swap what you don't."));
    } catch (err) { notify(err.message); } finally { setBusy(null); }
  }

  return (
    <div className="card birthday-card special-card">
      {coming.map(e => {
        const days = daysOf(e, today);
        const done = days.every(d => plannedFor(e, plan[d]));
        const sweet = e.kind !== 'exam' && plan[e.date]?.sweet && findRecipe(plan[e.date].sweet);
        const extra = e.kind === 'birthday' ? e.people.filter(p => p.age).map(p => t('{name} turns {age}', { name: p.name, age: p.age })).join(' · ')
          : e.years ? t('{n} years', { n: e.years }) : e.kind === 'puja' && e.noOnionGarlic ? t('no onion or garlic') : '';
        const when = e.kind === 'exam' && e.end !== e.date ? `${whenLabel(e.date, today)} – ${longer(e.end)}` : whenLabel(e.date, today);
        return (
          <div key={e.key} className="birthday-row">
            <h3>{KIND_ICON[e.kind]} {heading(e)}</h3>
            <p className="muted small">{when}{extra ? ` · ${extra}` : ''}</p>
            {done ? (
              <>
                <p className="small">{e.kind === 'exam' ? t('✨ Lighter meals are planned.')
                  : sweet ? t('✨ A special menu is planned, with {sweet} to finish.', { sweet: dishName(sweet) }) : t('✨ A special menu is planned.')}</p>
                {!here && <button className="btn sm ghost" onClick={() => go('plan')}>{t("See the menu")}</button>}
              </>
            ) : (
              <>
                <p className="small">{e.kind === 'exam' ? t("Ballava can plan lighter meals for these days: protein, greens, nothing deep-fried.")
                  : e.kind === 'puja' && e.noOnionGarlic ? t("Ballava can plan a special menu without onion or garlic, with a sweet for prasad.")
                    : t("Ballava can plan a special menu for the day, with a sweet.")}</p>
                <button className="btn sm primary" disabled={busy === e.key} onClick={() => planDays(e)}>
                  {busy === e.key ? t("Planning…") : e.kind === 'exam' ? t("Plan lighter meals") : e.kind === 'birthday' ? t("Plan the birthday menu") : t("Plan the special menu")}
                </button>
              </>
            )}
          </div>
        );
      })}
    </div>
  );
}
