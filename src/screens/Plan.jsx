import React, { useEffect, useMemo, useState } from 'react';
import { SLOTS, SLOT_LABEL, WEEKDAYS, addDays, dayKey, getCatalog } from '../catalog.js';
import { Header, DietDot, DishPhoto, Empty, ingName } from '../ui.jsx';
import { brain, go, speakLines, stopSpeaking, useBrain, whatsappLink } from '../lib.js';
import { FastToggle, FestivalCard, fastingActions, fastsText, festivalsOn, listNames, planNeedsFast } from '../fasting.jsx';
import { SpecialDaysCard, KIND_ICON, occasionPill } from '../specialdays.jsx';
import { ShareSheet, VoteResults, ballotOf, shareBaseFor, useBallots } from '../votes.jsx';
import { listenLink, spokenLines } from './Listen.jsx';
import { t, LANGS, dayName, monthName, dishName } from '../i18n.js';

// All the planning happens in Python (kitchen/planner.py). This screen shows the plan and sends taps back.

const dateLabel = (key, today) => {
  if (key === today) return t("Today");
  if (key === addDays(today, 1)) return t("Tomorrow");
  const d = new Date(key + 'T12:00:00');
  return `${dayName(d.getDay())} ${d.getDate()} ${monthName(d.getMonth(), 'short')}`;
};

const dayIds = day => (day ? [...SLOTS.map(s => day[s]), day.sweet, ...Object.values(day.tiffins || {}), ...Object.values(day.fast || {})].filter(Boolean) : []);

// Changing one planned meal: a page of ideas from Python (kitchen/api.py -> alternatives), each new page skipping
// everything already shown, plus a search through the whole recipe book.
function SwapPicker({ date, slot, vrat = false, today, plan, setPlan, family, findRecipe, catalog, notify, onClose }) {
  const current = vrat ? plan[date]?.vrat?.[slot] : plan[date]?.[slot];
  const [seen, setSeen] = useState(current ? [current] : []);
  const [page, setPage] = useState({ loading: true, options: [], more: false });
  const [q, setQ] = useState('');
  const label = vrat ? t('Fasting {meal} · {date}', { meal: t(SLOT_LABEL[slot]), date: dateLabel(date, today) }) : `${t(SLOT_LABEL[slot])} · ${dateLabel(date, today)}`;

  async function load(exclude) {
    setPage(p => ({ ...p, loading: true }));
    try {
      const r = await brain('alternatives', { ...family, plan, date, slot, vrat, start: today, exclude, limit: 6 });
      setPage({ loading: false, options: r.options.filter(o => findRecipe(o.id)), more: r.more });
    } catch (e) { notify(e.message); setPage({ loading: false, options: [], more: false }); }
  }
  useEffect(() => { load(seen); }, []);

  function choose(id) {
    setPlan(p => ({ ...p, [date]: { ...p[date], ...(vrat ? { vrat: { ...p[date]?.vrat, [slot]: id } } : { [slot]: id }),
      locked: [...new Set([...(p[date]?.locked || []), vrat ? 'vrat:' + slot : slot])] } }));
    notify(t('{dish} for {meal} (locked, so a refresh keeps it)', { dish: findRecipe(id)?.name, meal: label.toLowerCase() }));
    onClose();
  }
  const hidden = new Set(catalog.hidden);
  const found = q.trim().length > 1 ? getCatalog().recipes.filter(r => !hidden.has(r.id) && r.id !== current
    && `${r.name} ${dishName(r)} ${r.alt || ''} ${r.cuisine} ${t(r.cuisine || '')}`.toLowerCase().includes(q.trim().toLowerCase())).slice(0, 8) : [];

  const Option = ({ r, why = [], missing = [] }) => (
    <button className="swap-option" onClick={() => choose(r.id)}>
      <b><DietDot diet={r.diet} /> {r.name}</b>
      <span className="muted small">{t('{time} min', { time: r.time })}{r.nutrition?.kcal != null ? ` · ${t('{kcal} kcal', { kcal: r.nutrition.kcal })}` : ''}{r.meal.includes(slot) ? '' : ` · ${t('usually {meals}', { meals: r.meal.map(m => t(SLOT_LABEL[m] || m)).join('/') })}`}</span>
      {(why.length > 0 || missing.length > 0) && (
        <span className="small">{why.map(w => <span key={w} className="pill good">{w}</span>)}{missing.length > 0 && <span className="pill warn">{t('Need {items}', { items: missing.join(', ') })}</span>}</span>
      )}
    </button>
  );

  return (
    <div className="sheet" role="dialog" aria-label={t("Change {label}", { label })} onClick={e => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="sheet-inner swap-picker">
        <div className="row between"><h3>{t('Change {label}', { label })}</h3><button className="icon-btn" onClick={onClose} aria-label={t("Close")}>✕</button></div>
        {current && findRecipe(current) && <p className="muted small">{t('Now: {name}', { name: findRecipe(current).name })}</p>}
        {page.loading ? <p className="muted thinking" role="status">{t("Finding ideas…")}</p> : page.options.length === 0
          ? <p className="muted">{t("No more ideas that suit everyone this week. Try searching below.")}</p>
          : <div className="swap-list">{page.options.map(o => <Option key={o.id} r={findRecipe(o.id)} why={o.why} missing={o.missing} />)}</div>}
        <div className="row">
          {page.more && !page.loading && (
            <button className="btn ghost sm" onClick={() => { const next = [...seen, ...page.options.map(o => o.id)]; setSeen(next); load(next); }}>{t("🔁 Show other ideas")}</button>
          )}
          {page.options[0] && <button className="btn sm" onClick={() => choose(page.options[0].id)}>{t("✨ Just pick for me")}</button>}
        </div>
        <input className="search" type="search" value={q} onChange={e => setQ(e.target.value)} placeholder={t("Or search any recipe: biryani, dosa, paneer…")} aria-label={t("Search all recipes")} />
        {found.length > 0 && <div className="swap-list">{found.map(r => <Option key={r.id} r={r} />)}</div>}
      </div>
    </div>
  );
}

// 👩‍🍳 Today's or tomorrow's menu for a house cook, all in the cook's language (kitchen/planner.py -> menu_message). It goes
// on WhatsApp, with a "tap to listen" link that reads it aloud on the cook's phone (src/screens/Listen.jsx), or is read out
// here, for a cook standing in the kitchen.
function CookMenu({ info, lang, setLang, prefs, setPrefs }) {
  const { menu, menuTomorrow, listenLabel, shareBase } = info;
  const [which, setWhich] = useState(menu ? 'today' : 'tomorrow');
  const [playing, setPlaying] = useState(false);
  useEffect(() => () => stopSpeaking(), []);
  const text = (which === 'today' ? menu : menuTomorrow) || menu || menuTomorrow;
  const withLink = prefs.menuVoice !== false;
  const message = withLink ? `${text}\n\n🔊 ${listenLabel}: ${listenLink(shareBaseFor(shareBase), lang, text)}` : text;
  const stop = () => { stopSpeaking(); setPlaying(false); };
  return (
    <div className="card cook-menu">
      <h3>{t("👩‍🍳 Send the menu to your cook")}</h3>
      <div className="row">
        {menu && menuTomorrow && (
          <div className="chips" role="group" aria-label={t("Which day")}>
            {[['today', 'Today'], ['tomorrow', 'Tomorrow']].map(([id, label]) => (
              <button key={id} type="button" className={'chip' + (which === id ? " on" : '')} aria-pressed={which === id} onClick={() => { stop(); setWhich(id); }}>{t(label)}</button>
            ))}
          </div>
        )}
        <select value={lang} aria-label={t("Menu language")} onChange={e => { stop(); setLang(e.target.value); }}>
          {LANGS.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
        </select>
      </div>
      <pre className="menu-preview" lang={lang}>{text}</pre>
      <div className="row">
        <button type="button" className="btn ghost" aria-pressed={playing}
          onClick={() => { if (playing) { stop(); return; } setPlaying(true); speakLines(spokenLines(text), { lang, rate: 0.9, onEnd: () => setPlaying(false) }); }}>
          {playing ? t("⏹ Stop") : t("🔊 Listen")}</button>
        <a className="btn whatsapp" href={whatsappLink(message)} target="_blank" rel="noreferrer">{t("Share on WhatsApp")}</a>
      </div>
      <label className="setting switch">
        <input type="checkbox" checked={withLink} onChange={e => setPrefs(p => ({ ...p, menuVoice: e.target.checked }))} />
        <span><b>{t("Add a 🔊 tap-to-listen link")}</b> <span className="muted small">{t("The cook taps it and hears the menu in their language. Nothing is saved anywhere: the menu is inside the link.")}</span></span>
      </label>
    </div>
  );
}

// The city's weather on a plan day, and on a rainy or hot one, a dish for it on top of the plan (kitchen/api.py -> week_weather).
function DayWeather({ weather, findRecipe }) {
  if (!weather) return null;
  const idea = weather.idea && findRecipe(weather.idea);
  return (
    <>
      <span className={'pill weather' + (weather.kind ? ' ' + weather.kind : '')}>{weather.icon} {weather.text}</span>
      {idea && (
        <button className="btn link sm weather-idea" onClick={() => go('recipe/' + idea.id)}>
          {weather.kind === 'rainy' ? t("🌧️ Rainy evening? {dish} with chai →", { dish: idea.name }) : t("🥤 Hot day? Keep {dish} ready →", { dish: idea.name })}
        </button>
      )}
    </>
  );
}

function Row({ label, recipe, locked, onLock, onSwap, onCooked, cooked }) {
  return (
    <div className="plan-row">
      <span className="plan-slot">{label}</span>
      {recipe ? (
        <button className="plan-dish" onClick={() => go('recipe/' + recipe.id)}>
          <DishPhoto recipe={recipe} className="mini" />
          <span><DietDot diet={recipe.diet} /> {recipe.name} <span className="muted small">{t('{time} min', { time: recipe.time })}</span></span>
        </button>
      ) : <span className="muted plan-dish">{t("Nothing suitable found")}</span>}
      <span className="plan-actions">
        {onCooked && recipe && (cooked ? <span className="pill good" title={t("Logged")}>✓</span> : <button className="icon-btn sm" onClick={onCooked} aria-label={t("Mark {name} as cooked", { name: recipe.name })}>✓</button>)}
        {onLock && <button className={'icon-btn sm' + (locked ? " on" : '')} onClick={onLock} aria-pressed={!!locked} aria-label={locked ? t('Unlock {label}', { label }) : t('Lock {label}', { label })}>{locked ? '🔒' : '🔓'}</button>}
        {onSwap && <button className="icon-btn sm" onClick={onSwap} aria-label={t("Swap {label}", { label })}>⇄</button>}
      </span>
    </div>
  );
}

export default function Plan(ctx) {
  const { pantry, log, plan, setPlan, pins, setPins, prefs, setPrefs, catalog, family, fasts, findRecipe, addToShopping, logMeal, notify } = ctx;
  const today = dayKey();
  const [lang, setMenuLang] = useState(prefs.menuLang || 'hi');
  const [busy, setBusy] = useState(false);
  const [sharing, setSharing] = useState(null); // a date, or 'week', while the share sheet is open
  const [changing, setChanging] = useState(null); // { date, slot } while the swap picker is open
  const days = useMemo(() => Array.from({ length: 7 }, (_, i) => addDays(today, i)), [today]);
  const planned = days.some(d => dayIds(plan[d]).length > 0);
  // Prep reminders, groceries, the cook's menu and portion tips, all from Python.
  const info = useBrain('plan-info', { ...family, plan, lang }, planned);
  const { prep = [], groceries = [], menu = null, menuTomorrow = null, plateTips = 0, weather = {} } = info.data || {};
  const [ballots, updateBallot] = useBallots(days.map(d => ballotOf(plan[d])), n => notify(n > 1 ? t('🗳 {n} new family votes', { n }) : t('🗳 1 new family vote')));

  async function makePlan() {
    setBusy(true);
    try {
      const { plan: fresh } = await brain('plan', { ...family, start: today, existing: plan });
      // Keep the last 60 days so the dashboard and repeat checks have history.
      const cutoff = addDays(today, -60);
      const kept = Object.fromEntries(Object.entries(plan).filter(([d]) => d >= cutoff && !fresh[d]));
      for (const [d, day] of Object.entries(fresh)) { if (plan[d]?.vote) day.vote = plan[d].vote; if (plan[d]?.poll) day.poll = plan[d].poll; }
      setPlan({ ...kept, ...fresh });
      notify(t("Your week is planned. Lock what you like, swap what you don't."));
    } catch (e) { notify(e.message); }
    setBusy(false);
  }

  const toggleLock = (date, slot) => setPlan(p => {
    const locked = p[date].locked || [];
    return { ...p, [date]: { ...p[date], locked: locked.includes(slot) ? locked.filter(s => s !== slot) : [...locked, slot] } };
  });

  const swap = (date, slot, vrat) => setChanging({ date, slot, vrat });

  const cookedToday = (id, slot) => log.some(e => e.recipeId === id && e.date === today && e.slot === slot);

  function addGroceries() {
    addToShopping(groceries.map(g => g.id));
    notify(t("Added {count} item(s) to your shopping list", { count: groceries.length }));
  }

  return (
    <div className="screen">
      <Header title={t('Weekly plan')} />
      {sharing && <ShareSheet date={sharing === 'week' ? null : sharing} ctx={ctx} onClose={() => setSharing(null)} />}
      {changing && <SwapPicker {...changing} today={today} plan={plan} setPlan={setPlan} family={family} findRecipe={findRecipe} catalog={catalog}
        notify={notify} onClose={() => setChanging(null)} />}
      <button className="btn primary big" onClick={makePlan} disabled={busy}>{busy ? t("Planning your week…") : planned ? t("Refresh unlocked meals") : t('Plan my week')}</button>
      {planned && <button className="btn whatsapp share-week" onClick={() => setSharing('week')}>{t("📤 Share the week on WhatsApp and vote")}</button>}
      {!pantry.length && <p className="muted small">{t("Tip: add your kitchen items first, so the plan uses what you already have.")}</p>}

      {prep.length > 0 && (
        <div className="card prep-card">
          <h3>🌙 {t('Prep for tomorrow')}</h3>
          {prep.map(p => <p key={p.recipeId}><b>{p.name}:</b> {p.text}</p>)}
        </div>
      )}

      <SpecialDaysCard ctx={ctx} here />

      {!planned && <Empty title={t("No plan yet")}>{t("Tap the button above. Ballava plans 7 days of meals around your kitchen, your family's diets and what you ate recently.")}</Empty>}

      <div className="plan-grid">
      {planned && days.map(date => {
        const day = plan[date];
        if (!day) return null;
        const lock = day.locked || [];
        const canLog = date === today;
        return (
          <section key={date} className="card plan-day">
            <div className="row between"><h3>{dateLabel(date, today)}</h3><FastToggle date={date} ctx={ctx} /></div>
            {planNeedsFast(date, ctx) && (
              <div className="note info fast-note">{fasts[date] ? t(fasts[date].festival ? '{fasting} this day for {festival}.' : '{fasting} this day.', { fasting: fastsText(fasts[date]), festival: t(fasts[date].festival || '') }) : t("Nobody fasts this day now.")}{' '}
                <button className="btn sm primary" onClick={() => fastingActions(ctx).replan(date)}>{fasts[date] ? t("Plan fasting meals") : t("Plan usual meals")}</button></div>
            )}
            <div className="day-pills"><span>
              {festivalsOn(catalog, date).map(f => <span key={f.id} className="pill warn">🪔 {t(f.name)}</span>)}
              {day.birthday?.length > 0 && <span className="pill birthday">🎂 {t("{who}'s birthday", { who: listNames(day.birthday) })}</span>}
              {day.occasion && <span className="pill birthday">{KIND_ICON[day.occasion.kind]} {occasionPill(day.occasion)}</span>}
              {day.special === 'sunday' && <span className="pill good">✨ {t("Sunday special")}</span>}
              <DayWeather weather={weather[date]} findRecipe={findRecipe} />
            </span></div>
            {SLOTS.map(slot => (
              <Row key={slot} label={t(SLOT_LABEL[slot])} recipe={day[slot] && findRecipe(day[slot])} locked={lock.includes(slot)}
                onLock={() => toggleLock(date, slot)} onSwap={() => swap(date, slot)} cooked={cookedToday(day[slot], slot)}
                onCooked={canLog ? () => { const r = findRecipe(day[slot]); logMeal({ recipeId: r.id, name: r.name, date, slot }); notify(t("Logged {name}", { name: r.name })); } : undefined} />
            ))}
            {day.sweet && findRecipe(day.sweet) && <Row label={t("🎂 Sweet")} recipe={findRecipe(day.sweet)} cooked={cookedToday(day.sweet, 'snack')}
              onCooked={canLog ? () => { const r = findRecipe(day.sweet); logMeal({ recipeId: r.id, name: r.name, date, slot: 'snack' }); notify(t("Logged {name}", { name: r.name })); } : undefined} />}
            {Object.entries(day.tiffins || {}).map(([who, id]) => <Row key={'t' + who} label={t("Tiffin · {who}", { who })} recipe={findRecipe(id)} />)}
            {day.vrat && <p className="muted small vrat-head">{t('🪔 Fasting dishes for {who}', { who: day.fastFor })}</p>}
            {SLOTS.filter(slot => day.vrat?.[slot]).map(slot => (
              <Row key={'v' + slot} label={t('Vrat · {meal}', { meal: t(SLOT_LABEL[slot]) })} recipe={findRecipe(day.vrat[slot])} locked={lock.includes('vrat:' + slot)}
                onLock={() => toggleLock(date, 'vrat:' + slot)} onSwap={() => swap(date, slot, true)} cooked={cookedToday(day.vrat[slot], slot)}
                onCooked={canLog ? () => { const r = findRecipe(day.vrat[slot]); logMeal({ recipeId: r.id, name: r.name, date, slot }); notify(t("Logged {name}", { name: r.name })); } : undefined} />
            ))}
            {Object.entries(day.fast || {}).map(([who, id]) => <Row key={'f' + who} label={t("Vrat · {who}", { who })} recipe={findRecipe(id)} />)}
            {date === today && plateTips > 0 && <p className="muted small">{plateTips > 1 ? t('🍽 {n} portion tips today. Open a dish to see who needs what.', { n: plateTips }) : t('🍽 1 portion tip today. Open a dish to see who needs what.')}</p>}
            {ballotOf(day)
              ? ballots[ballotOf(day)] && <VoteResults ballot={ballots[ballotOf(day)]} date={date} ctx={ctx} onUpdate={updateBallot} />
              : <button className="btn link small-btn" onClick={() => setSharing(date)}>{t("🗳 Share on WhatsApp and vote")}</button>}
          </section>
        );
      })}
      </div>

      {planned && (
        <div className="card">
          <h3>{t("🛒 Groceries for this plan")}</h3>
          {info.loading && !info.data ? <p className="muted">{t("Working out what you need…")}</p> : groceries.length === 0 ? <p className="muted">{t("You have everything for this plan.")}</p> : (
            <>
              <p className="muted small">{groceries.slice(0, 8).map(g => (g.amount ? `${ingName(g.id)} (${g.amount})` : ingName(g.id))).join(', ')}{groceries.length > 8 ? ` ${t('and {n} more', { n: groceries.length - 8 })}` : ''}</p>
              <button className="btn ghost" onClick={addGroceries}>{t('+ Add {count} items to shopping list', { count: groceries.length })}</button>
            </>
          )}
        </div>
      )}

      {(menu || menuTomorrow) && (
        <CookMenu info={info.data} lang={lang} prefs={prefs} setPrefs={setPrefs}
          setLang={v => { setMenuLang(v); setPrefs(p => ({ ...p, menuLang: v })); }} />
      )}

      {pins.length > 0 && (
        <div className="card">
          <h3>{t("⭐ Family traditions")}</h3>
          <p className="muted small">{t("These always come first on their day, and never count as repeats.")}</p>
          {pins.map(p => (
            <div key={p.recipeId + p.weekday} className="row between">
              <span>{dayName(p.weekday)}: {findRecipe(p.recipeId)?.name || p.recipeId}</span>
              <button className="btn link danger" onClick={() => setPins(pins.filter(x => x !== p))}>{t("Remove")}</button>
            </div>
          ))}
        </div>
      )}

      <FestivalCard ctx={ctx} />
    </div>
  );
}
