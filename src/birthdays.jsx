// 🎂 Birthdays: a date of birth on a family member (Family screen) brings a reminder a week before, and a special menu
// with a sweet on the day. Python plans that day (kitchen/planner.py -> occasion_on, birthday_sweet); this file works out
// whose birthday is coming and shows the card. The date of birth stays with the family's own data: it's never sent to the AI.
import React, { useState } from 'react';
import { SLOTS, dayKey } from './catalog.js';
import { brain, go } from './lib.js';
import { t, monthName, dishName } from './i18n.js';
import { listNames, whenLabel } from './fasting.jsx';

export const REMIND_DAYS = 7;

const pad = n => String(n).padStart(2, '0');
const leap = y => (y % 4 === 0 && y % 100 !== 0) || y % 400 === 0;

// 'YYYY-MM-DD' -> { y, mo, d }, or null for anything that isn't a real date.
function born(dob) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(dob || '').trim());
  if (!m) return null;
  const [y, mo, d] = m.slice(1).map(Number);
  return mo >= 1 && mo <= 12 && d >= 1 && d <= new Date(2024, mo, 0).getDate() ? { y, mo, d } : null;
}

// The birthday in a given year. Someone born on 29 February has it on the 28th in other years (as the planner does).
const birthdayIn = (year, b) => `${year}-${pad(b.mo)}-${pad(b.mo === 2 && b.d === 29 && !leap(year) ? 28 : b.d)}`;
const daysFrom = (a, b) => Math.round((new Date(b + 'T12:00:00') - new Date(a + 'T12:00:00')) / 86400000);

/** "Birthday 12 Dec", for the family list. */
export function birthdayText(member) {
  const b = born(member?.dob);
  return b ? t('Birthday {date}', { date: `${b.d} ${monthName(b.mo - 1, 'short')}` }) : '';
}

/** Birthdays in the next `within` days (today included): [{ date, days, people: [{ name, age }] }], soonest first. */
export function upcomingBirthdays(members, today = dayKey(), within = REMIND_DAYS) {
  const byDate = {};
  const year = Number(today.slice(0, 4));
  for (const m of members || []) {
    const b = born(m.dob);
    if (!b || !m.name || m.dob > today) continue;
    let date = birthdayIn(year, b);
    if (date < today) date = birthdayIn(year + 1, b);
    const days = daysFrom(today, date);
    if (days > within) continue;
    const age = Number(date.slice(0, 4)) - b.y;
    (byDate[date] ||= { date, days, people: [] }).people.push({ name: m.name, age: age > 0 && age < 130 ? age : null });
  }
  return Object.values(byDate).sort((a, b) => a.days - b.days);
}

const ageText = people => people.filter(p => p.age).map(p => t('{name} turns {age}', { name: p.name, age: p.age })).join(' · ');

/** The reminder: from a week before, with a button that plans the special menu for the day. `here` hides "See the menu". */
export function BirthdayCard({ ctx, here = false }) {
  const { members, plan, setPlan, family, findRecipe, log, notify } = ctx;
  const today = dayKey();
  const [busy, setBusy] = useState(null);
  const coming = upcomingBirthdays(members, today);
  if (!coming.length) return null;

  // Plans the day again with the birthday in mind. Locked meals, and anything already cooked today, stay.
  async function planDay(date) {
    setBusy(date);
    try {
      const day = plan[date];
      const cooked = day && date === today ? SLOTS.filter(s => log.some(e => e.date === today && e.slot === s && e.recipeId === day[s])) : [];
      const existing = day ? { ...plan, [date]: { ...day, locked: [...new Set([...(day.locked || []), ...cooked])] } } : plan;
      const made = await brain('plan', { ...family, start: date, days: 1, existing });
      const fresh = made.offline ? null : made.plan?.[date];
      if (!fresh) { notify(t("You're offline. Connect to the internet and try again.")); return; }
      setPlan(p => ({ ...p, [date]: { ...fresh, ...(p[date]?.vote ? { vote: p[date].vote } : {}), ...(p[date]?.poll ? { poll: p[date].poll } : {}) } }));
      notify(t("The birthday menu is planned. Lock what you like, swap what you don't."));
    } catch (e) { notify(e.message); } finally { setBusy(null); }
  }

  return (
    <div className="card birthday-card">
      {coming.map(({ date, days, people }) => {
        const who = listNames(people.map(p => p.name));
        const day = plan[date];
        const sweet = day?.sweet && findRecipe(day.sweet);
        const ages = ageText(people);
        return (
          <div key={date} className="birthday-row">
            <h3>🎂 {days === 0 ? t('Happy birthday, {who}!', { who }) : t("{who}'s birthday", { who })}</h3>
            <p className="muted small">{whenLabel(date, today)}{ages ? ` · ${ages}` : ''}</p>
            {day?.birthday ? (
              <>
                <p className="small">{sweet ? t('✨ A special menu is planned, with {sweet} to finish.', { sweet: dishName(sweet) }) : t('✨ A special menu is planned.')}</p>
                {!here && <button className="btn sm ghost" onClick={() => go('plan')}>{t("See the menu")}</button>}
              </>
            ) : (
              <>
                <p className="small">{t("Ballava can plan a special menu for the day, with a sweet.")}</p>
                <button className="btn sm primary" disabled={busy === date} onClick={() => planDay(date)}>{busy === date ? t("Planning…") : t("Plan the birthday menu")}</button>
              </>
            )}
          </div>
        );
      })}
    </div>
  );
}
