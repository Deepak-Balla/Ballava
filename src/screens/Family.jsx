import React, { useState } from 'react';
import { dayKey, getCatalog, WEEKDAYS } from '../catalog.js';
import { api } from '../lib.js';
import { Header, Empty, ingName } from '../ui.jsx';
import { t, dayName } from '../i18n.js';
import { birthdayText, occasionText } from '../specialdays.jsx';
import { chosenFor, fastingActions } from '../fasting.jsx';

const ALLERGIES = ['dairy', 'gluten', 'nuts', 'egg', 'seafood'];
const blank = { name: '', diet: 'nonveg', jain: false, noOnionGarlic: false, diabetic: false, allergies: [], spice: 2, age: 'adult', goals: [], fastWeekdays: [], tiffin: false, likes: [], dislikes: [], dob: '' };
const toggle = (list, v) => (list.includes(v) ? list.filter(x => x !== v) : [...list, v]);
const KINDS = [['anniversary', '💍 Anniversary'], ['puja', '🙏 Puja at home'], ['exam', '📚 Exam days']];
const blankDay = { kind: 'anniversary', name: '', date: '', end: '', who: [], noOnionGarlic: true, yearly: false };

// Family → Special days: the family's own days. Ballava reminds you a week before and plans those days to suit
// (kitchen/planner.py -> occasion_on). Shared with the family, like everything here, and never sent to the AI.
function SpecialDays({ members, occasions, setOccasions, notify }) {
  const [form, setForm] = useState(blankDay);
  const set = (k, v) => setForm(f => ({ ...f, [k]: v }));
  const kids = members.filter(m => ['toddler', 'child', 'teen'].includes(m.age));
  const people = kids.length ? kids : members;
  function add(e) {
    e.preventDefault();
    if (!form.date) { notify(t("Please choose a date")); return; }
    if (form.kind === 'exam' && members.length && !form.who.length) { notify(t("Choose who has exams")); return; }
    const day = { id: Date.now().toString(36), kind: form.kind, name: form.kind === 'exam' ? '' : form.name.trim(), date: form.date };
    if (form.kind === 'exam') Object.assign(day, { end: form.end && form.end >= form.date ? form.end : form.date, who: form.who });
    if (form.kind === 'puja') Object.assign(day, { noOnionGarlic: form.noOnionGarlic, yearly: form.yearly });
    setOccasions(list => [...list, day]);
    notify(t("Added. Ballava reminds you a week before and plans that day's meals to suit."));
    setForm({ ...blankDay, kind: form.kind });
  }
  return (
    <section className="card form special-days" aria-labelledby="special-days">
      <h3 id="special-days">{t("🎉 Special days")}</h3>
      <p className="muted small">{t("Anniversaries, a puja at home, or exam days. Ballava reminds you a week before and plans the meals to suit: special dishes and a sweet, or lighter food for exams.")}</p>
      {occasions.map(o => (
        <div key={o.id} className="row between special-day">
          <span>{occasionText(o)}</span>
          <button type="button" className="btn link danger" onClick={() => setOccasions(list => list.filter(x => x.id !== o.id))} aria-label={t("Remove {name}", { name: occasionText(o) })}>{t("Remove")}</button>
        </div>
      ))}
      <form onSubmit={add}>
        <div className="chips wrap" role="group" aria-label={t("Kind of day")}>
          {KINDS.map(([id, label]) => <button type="button" key={id} className={'chip' + (form.kind === id ? ' on' : '')} aria-pressed={form.kind === id} onClick={() => set('kind', id)}>{t(label)}</button>)}
        </div>
        {form.kind !== 'exam' && (
          <label>{form.kind === 'anniversary' ? t("Whose (optional)") : t("Name of the puja (optional)")}
            <input value={form.name} onChange={e => set('name', e.target.value)} placeholder={form.kind === 'anniversary' ? t("e.g. Amma & Appa") : t("e.g. Satyanarayan puja")} />
          </label>
        )}
        <label>{form.kind === 'anniversary' ? t("Wedding date") : form.kind === 'exam' ? t("First day") : t("Date")}
          <input type="date" value={form.date} min="1900-01-01" onChange={e => set('date', e.target.value)} />
        </label>
        {form.kind === 'exam' && (
          <>
            <label>{t("Last day")}<input type="date" value={form.end} min={form.date || undefined} onChange={e => set('end', e.target.value)} /></label>
            {people.length > 0 && (
              <fieldset><legend>{t("Who has exams")}</legend>
                <div className="chips wrap">
                  {people.map(m => <button type="button" key={m.name} className={'chip' + (form.who.includes(m.name) ? ' on' : '')} aria-pressed={form.who.includes(m.name)} onClick={() => set('who', toggle(form.who, m.name))}>{m.name}</button>)}
                </div>
              </fieldset>
            )}
          </>
        )}
        {form.kind === 'puja' && (
          <div className="checks">
            <label className="check"><input type="checkbox" checked={form.noOnionGarlic} onChange={e => set('noOnionGarlic', e.target.checked)} /> {t("No onion or garlic that day")}</label>
            <label className="check"><input type="checkbox" checked={form.yearly} onChange={e => set('yearly', e.target.checked)} /> {t("Every year")}</label>
          </div>
        )}
        <button className="btn primary" type="submit">{t("Add special day")}</button>
      </form>
    </section>
  );
}

export default function Family(ctx) {
  const { members, setMembers, notify } = ctx;
  const today = dayKey();
  const fastingToday = chosenFor(today, ctx).who;
  const fastingNow = m => fastingToday.includes(m.name);
  function setFasting(m, on) { // just for today
    const who = members.filter(x => (x === m ? on : fastingNow(x))).map(x => x.name);
    fastingActions(ctx).choose(today, who.length === members.length ? ['*'] : who);
  }
  const { goals: GOALS, ageGroups: AGE_GROUPS } = getCatalog();
  const [form, setForm] = useState(blank);
  const [editing, setEditing] = useState(null);
  const [likes, setLikes] = useState('');
  const [dislikes, setDislikes] = useState('');
  const set = (k, v) => setForm(f => ({ ...f, [k]: v }));

  async function save(e) {
    e.preventDefault();
    const name = form.name.trim();
    if (!name) { notify(t("Please enter a name")); return; }
    const parse = async text => (text.trim() ? (await api('parse', { text })).found : []);
    let liked, disliked;
    try { [liked, disliked] = await Promise.all([parse(likes), parse(dislikes)]); } catch (err) { notify(err.message); return; }
    const m = { ...form, name, likes: liked, dislikes: disliked };
    if (editing !== null) setMembers(members.map((x, i) => (i === editing ? m : x)));
    else setMembers([...members, m]);
    notify(editing !== null ? t("Updated {name}", { name }) : t("Added {name}. Dishes now suit them too.", { name }));
    setForm(blank); setEditing(null); setLikes(''); setDislikes('');
  }

  function startEdit(m, i) {
    setForm({ ...blank, ...m }); setEditing(i);
    setLikes((m.likes || []).map(ingName).join(', ')); setDislikes((m.dislikes || []).map(ingName).join(', '));
  }

  const describe = m => [
    m.diet === 'veg' ? t("Vegetarian") : m.diet === 'egg' ? t("Eggetarian") : t("Eats everything"),
    m.jain && t("Jain"), m.noOnionGarlic && t("No onion/garlic"), m.diabetic && t("Diabetic"), fastingNow(m) && t("Fasting today"),
    m.allergies.length && t('Allergic: {items}', { items: m.allergies.map(a => t(a)).join(', ') }), ['', t("Mild spice"), t("Medium spice"), t("Loves spice")][m.spice],
    m.age && m.age !== 'adult' && t(AGE_GROUPS.find(a => a[0] === m.age)?.[1] || ''),
    ...(m.goals || []).map(g => t(GOALS.find(x => x[0] === g)?.[1] || '')), m.tiffin && t("Takes tiffin"),
    m.fastWeekdays?.length && t('Fasts {days}', { days: m.fastWeekdays.map(d => dayName(d)).join(', ') }),
    birthdayText(m),
    m.dislikes?.length && t('Dislikes {items}', { items: m.dislikes.map(ingName).join(', ') }),
  ].filter(Boolean).join(' · ');

  return (
    <div className="screen">
      <Header title={t('Family')} back="more" />
      <p className="muted">{t("Add who you cook for. Ballava then only suggests dishes that work for everyone, and tells you when to take out a mild portion.")}</p>
      {members.length === 0 && <Empty title={t("No one added yet")}>{t("Cooking just for yourself? You can skip this.")}</Empty>}
      <div className="members">
        {members.map((m, i) => (
          <div key={i} className="member card">
            <div><b>{m.name}</b><div className="muted small">{describe(m)}</div></div>
            <div className="row">
              <label className="switch small"><input type="checkbox" checked={fastingNow(m)} onChange={e => setFasting(m, e.target.checked)} /> {t("Fasting today")}</label>
              <button className="btn link" onClick={() => startEdit(m, i)}>{t("Edit")}</button>
              <button className="btn link danger" onClick={() => setMembers(members.filter((_, k) => k !== i))}>{t("Remove")}</button>
            </div>
          </div>
        ))}
      </div>

      <form className="card form" onSubmit={save}>
        <h3>{editing !== null ? t("Edit {value}", { value: members[editing]?.name }) : t("Add a family member")}</h3>
        <label>{t("Name")}<input value={form.name} onChange={e => set('name', e.target.value)} placeholder={t("e.g. Amma")} /></label>
        <label>{t("Food habit")}
          <select value={form.diet} onChange={e => set('diet', e.target.value)}>
            <option value="nonveg">{t("Eats everything")}</option>
            <option value="egg">{t("Vegetarian + egg")}</option>
            <option value="veg">{t("Vegetarian")}</option>
          </select>
        </label>
        <div className="checks">
          <label className="check"><input type="checkbox" checked={form.jain} onChange={e => set('jain', e.target.checked)} /> {t("Jain")}</label>
          <label className="check"><input type="checkbox" checked={form.noOnionGarlic} onChange={e => set('noOnionGarlic', e.target.checked)} /> {t("No onion/garlic")}</label>
          <label className="check"><input type="checkbox" checked={form.diabetic} onChange={e => set('diabetic', e.target.checked)} /> {t("Diabetic")}</label>
        </div>
        <fieldset><legend>{t("Allergies")}</legend>
          <div className="chips wrap">
            {ALLERGIES.map(a => (
              <button type="button" key={a} className={'chip' + (form.allergies.includes(a) ? " on" : '')} aria-pressed={form.allergies.includes(a)}
                onClick={() => set('allergies', form.allergies.includes(a) ? form.allergies.filter(x => x !== a) : [...form.allergies, a])}>{a}</button>
            ))}
          </div>
        </fieldset>
        <label>{t("Spice level")}
          <select value={form.spice} onChange={e => set('spice', Number(e.target.value))}>
            <option value={1}>{t("Mild")}</option><option value={2}>{t("Medium")}</option><option value={3}>{t("Loves spice")}</option>
          </select>
        </label>
        <label>{t("Age group")}
          <select value={form.age} onChange={e => set('age', e.target.value)}>
            {AGE_GROUPS.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </select>
        </label>
        <label>{t("Date of birth (optional)")}
          <input type="date" value={form.dob || ''} max={today} min="1900-01-01" onChange={e => set('dob', e.target.value)} />
          <span className="muted small">{t("Ballava reminds you a week before their birthday and plans a special menu for the day.")}</span>
        </label>
        <fieldset><legend>{t("Health goals")}</legend>
          <div className="chips wrap">
            {GOALS.map(([id, label]) => <button type="button" key={id} className={'chip' + (form.goals.includes(id) ? " on" : '')} aria-pressed={form.goals.includes(id)} onClick={() => set('goals', toggle(form.goals, id))}>{label}</button>)}
          </div>
        </fieldset>
        <fieldset><legend>{t("Fasts every week on (those days get fasting dishes)")}</legend>
          <div className="chips wrap">
            {WEEKDAYS.map((d, i) => <button type="button" key={d} className={'chip' + (form.fastWeekdays.includes(i) ? " on" : '')} aria-pressed={form.fastWeekdays.includes(i)} onClick={() => set('fastWeekdays', toggle(form.fastWeekdays, i))}>{dayName(i)}</button>)}
          </div>
        </fieldset>
        <label className="check"><input type="checkbox" checked={form.tiffin} onChange={e => set('tiffin', e.target.checked)} /> {t("Takes a tiffin on school or work days")}</label>
        <label>{t("Loves")}<input value={likes} onChange={e => setLikes(e.target.value)} placeholder={t("e.g. paneer, aloo")} /></label>
        <label>{t("Doesn't like")}<input value={dislikes} onChange={e => setDislikes(e.target.value)} placeholder={t("e.g. karela, baingan")} /></label>
        <div className="row">
          <button className="btn primary" type="submit">{editing !== null ? t("Save changes") : t("Add member")}</button>
          {editing !== null && <button type="button" className="btn link" onClick={() => { setForm(blank); setEditing(null); setLikes(''); setDislikes(''); }}>{t("Cancel")}</button>}
        </div>
      </form>
      <SpecialDays members={members} occasions={ctx.occasions || []} setOccasions={ctx.setOccasions} notify={notify} />
      <p className="muted small">{t("Allergy matching is a helper, not a guarantee. Always check packaged ingredients' labels. Health goals only guide suggestions and are not medical advice, so please follow your doctor or dietitian.")}</p>
    </div>
  );
}
