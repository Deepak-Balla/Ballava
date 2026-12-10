// The family dashboard: calories, nutrients and every meal with its calories (Overview), and the food diary.
// Python works the numbers out (kitchen/planner.py -> calorie_dashboard). Calories are one serving of each logged
// meal, so they're a rough guide per person, not a medical report.
import React, { useState } from 'react';
import { WEEKDAYS, SLOTS, SLOT_LABEL, dayKey, addDays, slotNow, useSoon } from '../catalog.js';
import { Thinking, Sheet } from '../ui.jsx';
import { api, go, useBrain, whatsappLink } from '../lib.js';
import { t, tb, dayName, monthName, dishName } from '../i18n.js';
import { firstName } from '../Assistant.jsx';
import Track from './Track.jsx';
import { TodayCard, DEMO } from './Home.jsx';
import { FestivalCard } from '../fasting.jsx';
import { SpecialDaysCard } from '../specialdays.jsx';
import { RunningLowCard, UseSoonRows, useStock } from '../stock.jsx';
import { SeasonCard, WeeklyReport } from '../season.jsx';
import { VoteResults, ballotOf, useBallots } from '../votes.jsx';


function greeting(hour) {
  if (hour < 5) return [t("Hello"), t("Up early? Here's your kitchen.")];
  if (hour < 12) return [t("Good morning"), t("Breakfast time. Here's your day in the kitchen.")];
  if (hour < 17) return [t("Good afternoon"), t("Lunch done? Here's how the day looks.")];
  return [t("Good evening"), t("Dinner plans? Here's your kitchen tonight.")];
}

// Votes the family is casting right now, from plans shared on WhatsApp.
function VoteCards(ctx) {
  const today = dayKey();
  const groups = [...new Set(Object.entries(ctx.plan).filter(([d]) => d >= today).map(([, day]) => ballotOf(day)).filter(Boolean))];
  const [ballots, update] = useBallots(groups, n => ctx.notify(n > 1 ? t('🗳 {n} new family votes', { n }) : t('🗳 1 new family vote')));
  return groups.map(g => ballots[g] && <section key={g} className="card vote-card"><VoteResults ballot={ballots[g]} ctx={ctx} onUpdate={update} /></section>);
}

// Greeting by name, today's menu, shortcuts and what to use up: the first thing you see.
function Welcome(ctx) {
  const { auth, prefs, setPrefs, pantry, shopping, savedDishes, plan, findRecipe, log, logMeal, notify, openAssistant, addToPantry, catalog } = ctx;
  const now = new Date();
  const [hi, line] = greeting(now.getHours());
  const name = firstName(auth, prefs);
  const [asking, setAsking] = useState(false);
  const soon = useSoon(pantry);
  const stock = useStock(ctx); // what's running low, and a dish for each thing that goes off soon
  const toBuy = shopping.filter(s => !s.done).length;
  return (
    <>
      <header className="dash-hello">
        <div>
          <p className="dash-date">{dayName(now.getDay(), 'long')}, {now.getDate()} {monthName(now.getMonth())}</p>
          <h1>{hi}{name ? `, ${name}` : ''} <span aria-hidden="true">👋</span></h1>
          <p className="muted">{line}</p>
          {!auth.user && !name && (asking ? (
            <form className="row nowrap name-form" onSubmit={e => { e.preventDefault(); const v = String(new FormData(e.target).get('name') || '').trim().slice(0, 30); if (v) setPrefs(p => ({ ...p, name: v })); setAsking(false); }}>
              <input name="name" aria-label={t("Your name")} placeholder={t("Your name")} autoFocus />
              <button className="btn sm primary" type="submit">{t("Save")}</button>
            </form>
          ) : <button className="btn link sm" onClick={() => setAsking(true)}>{t("What should I call you?")}</button>)}
        </div>
        <button className="btn primary chef-cta" onClick={openAssistant}><span aria-hidden="true">🧑‍🍳</span> {t("Ask Chef")}</button>
      </header>

      {catalog.announcements.map(a => <div key={a.id} className="note info">📣 {a.text}</div>)}

      <SpecialDaysCard ctx={ctx} />
      <FestivalCard ctx={ctx} within={30} />
      <VoteCards {...ctx} />

      {pantry.length === 0 ? (
        <section className="card welcome-card">
          <h2 className="hero-brand small-brand">{t("Ballava")}</h2>
          <p className="hero-tag">{t("Cooks with you today. For you tomorrow.")}</p>
          <p>{t("Tell me what's in your kitchen and I'll tell you what to cook, keep everyone's diet in mind, and count the calories for you.")}</p>
          <div className="row">
            <button className="btn primary" onClick={() => go('pantry')}>{t("Add what I have")}</button>
            <button className="btn ghost" onClick={() => { addToPantry(DEMO); notify(t("Loaded a sample Indian kitchen. Here is what you can cook.")); go('home'); }}>{t("Try with a sample kitchen")}</button>
          </div>
        </section>
      ) : (
        <div className="hub-grid">
          <TodayCard {...ctx} />
          <section className="card quick-card" aria-label={t("Shortcuts")}>
            <h3>{t("Shortcuts")}</h3>
            <div className="quick-grid">
              <button onClick={() => go('home')}><span aria-hidden="true">🍳</span><b>{t("What can I cook?")}</b><small>{t('{count} items in your kitchen', { count: pantry.length })}</small></button>
              <button onClick={() => go('plan')}><span aria-hidden="true">🗓️</span><b>{t("Plan my week")}</b><small>{t("No repeats, family-friendly")}</small></button>
              <button onClick={openAssistant}><span aria-hidden="true">🧑‍🍳</span><b>{t("Ask Chef")}</b><small>{t("Any recipe, calories, swaps")}</small></button>
              <button onClick={() => go('list')}><span aria-hidden="true">🛒</span><b>{t("Shopping list")}</b><small>{toBuy ? t("{toBuy} to buy", { toBuy }) : t("All done")}</small></button>
              <button onClick={() => go('saved')}><span aria-hidden="true">❤️</span><b>{t("Saved dishes")}</b><small>{t('{count} saved', { count: savedDishes.length })}</small></button>
              <button onClick={() => go('ai')}><span aria-hidden="true">✨</span><b>{t("Recipe Studio")}</b><small>{t("Get or invent a recipe")}</small></button>
            </div>
          </section>
          <div className="hub-stack">
            {soon.length > 0 && (
              <section className="card soon-card">
                <h3>{t("⏳ Use these soon")}</h3>
                <UseSoonRows soon={soon} stock={stock.data} />
                <button className="btn link sm" onClick={() => go('home')}>{t("Dishes that use them up →")}</button>
              </section>
            )}
            <RunningLowCard ctx={ctx} stock={stock.data} />
            <SeasonCard ctx={ctx} />
          </div>
        </div>
      )}
    </>
  );
}

const DEFAULT_GOAL = 1800;
const PERIODS = [[7, '7 days'], [14, '14 days'], [30, '30 days']]; // labels translated where shown
const dayLabel = (date, today) => (date === today ? t("Today") : `${dayName(new Date(date + 'T12:00:00').getDay())} ${Number(date.slice(8))}`);
const fmt = n => (n == null ? '–' : Math.round(n).toLocaleString('en-IN'));

function GoalRing({ kcal, goal }) {
  const pct = Math.min(100, Math.round((kcal / goal) * 100));
  const over = kcal > goal;
  return (
    <div className={'goal-ring' + (over ? " over" : '')} style={{ '--p': pct }} role="img" aria-label={t("{kcal} of {goal} kcal today", { kcal, goal })}>
      <div><b>{fmt(kcal)}</b><span>{t('of {goal} kcal', { goal: fmt(goal) })}</span></div>
    </div>
  );
}

function MealKcal({ meal, ai, setHistory, notify }) {
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState('');
  const [busy, setBusy] = useState(false);
  const save = nutrition => setHistory(h => h.map(x => (x.id && x.id === meal.id ? { ...x, nutrition } : x)));
  if (meal.kcal != null) return <span className="kcal-cell">{fmt(meal.kcal)}{meal.source === 'ai' ? <small title={t("Estimated by AI")}> ✨</small> : meal.source === 'manual' ? <small title={t("Typed by you")}> ✎</small> : null}</span>;
  if (!meal.id) return <span className="muted small">–</span>;
  if (editing) {
    return (
      <form className="kcal-edit" onSubmit={e => { e.preventDefault(); const n = Number(value); if (n > 0 && n < 5000) { save({ kcal: n, source: 'manual' }); notify(t("Saved {n} kcal for {name}", { n, name: meal.name })); } setEditing(false); }}>
        <input type="number" inputMode="numeric" min="1" max="4999" aria-label={t("Calories for {name}", { name: meal.name })} value={value} onChange={e => setValue(e.target.value)} autoFocus />
        <button className="btn sm primary" type="submit">{t("OK")}</button>
      </form>
    );
  }
  return (
    <span className="kcal-actions">
      <button className="btn link sm" onClick={() => setEditing(true)}>{t("Add kcal")}</button>
      {ai && (
        <button className="btn link sm" disabled={busy} aria-label={t("Estimate calories for {name} with AI", { name: meal.name })} onClick={async () => {
          setBusy(true);
          try { const n = await api('ai/estimate', { name: meal.name }); save(n); notify(t("About {kcal} kcal for {name} (AI estimate)", { kcal: n.kcal, name: meal.name })); } catch (e) { notify(e.message); }
          setBusy(false);
        }}>{busy ? '…' : t("✨ Estimate")}</button>
      )}
    </span>
  );
}

const MEALS = [...SLOTS, 'snack'];
const MEALS_SHOWN = 6; // the rest behind "Show all"

// 🍽 Food eaten out (a party, a restaurant, a friend's place), in a small window opened from the calorie meter. It goes in the
// food diary with its calories (kitchen/api.py -> meals_out), so the day's total stays right, and today's menu shows that
// meal as eaten.
function AteOutSheet({ ctx, onClose }) {
  const { logMeal, notify } = ctx;
  const today = dayKey();
  const [slot, setSlot] = useState(slotNow());
  const [date, setDate] = useState(today);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);

  async function add(e, close) {
    e.preventDefault();
    const dishes = text.split(/[,;\n+]/).map(s => s.trim()).filter(Boolean);
    if (!dishes.length) { notify(t("Type what you ate")); return; }
    setBusy(true);
    let meals;
    try {
      ({ meals } = await api('meals/out', { dishes }));
    } catch (err) {
      if (err.status) { notify(err.message); setBusy(false); return; }
      meals = dishes.slice(0, 8).map(name => ({ name, kcal: null })); // offline: kept now, the calories can be added later
    }
    for (const m of meals) logMeal({ recipeId: m.recipeId || null, name: m.name, date, slot, nutrition: m.nutrition || null, out: true });
    const items = meals.map(m => (m.kcal != null ? `${m.name} (${t('≈ {kcal} kcal', { kcal: m.kcal })})` : m.name)).join(', ');
    const none = meals.filter(m => m.kcal == null).map(m => m.name);
    notify([t("Added to {meal}: {items}", { meal: t(SLOT_LABEL[slot]), items }),
      none.length ? t("Add calories for {items} in Meals and calories below.", { items: none.join(', ') }) : ''].filter(Boolean).join(' '));
    close();
  }

  return (
    <Sheet label={t("🍽 Ate out?")} onClose={onClose} className="ate-out-wrap" innerClass="ate-out-sheet">{close => (
      <form className="ate-out" onSubmit={e => add(e, close)}>
        <div className="row between nowrap">
          <h3>{t("🍽 Ate out?")}</h3>
          <button type="button" className="icon-btn" onClick={close} aria-label={t("Close")}>✕</button>
        </div>
        <p className="muted small">{t("A party, a restaurant or a friend's place: add what you had, so your calories stay right.")}</p>
        <div className="ate-out-when">
          <div className="chips wrap" role="group" aria-label={t("Meal")}>
            {MEALS.map(s => <button type="button" key={s} className={'chip' + (slot === s ? " on" : '')} aria-pressed={slot === s} onClick={() => setSlot(s)}>{t(SLOT_LABEL[s])}</button>)}
          </div>
          <div className="chips wrap" role="group" aria-label={t("Day")}>
            {[[today, t("Today")], [addDays(today, -1), t("Yesterday")]].map(([d, label]) => (
              <button type="button" key={d} className={'chip' + (date === d ? " on" : '')} aria-pressed={date === d} onClick={() => setDate(d)}>{label}</button>
            ))}
          </div>
        </div>
        <div className="row nowrap">
          <input value={text} onChange={e => setText(e.target.value)} aria-label={t("Dishes you ate out")} placeholder={t("e.g. Chicken biryani, raita, gulab jamun")} autoFocus />
          <button className="btn primary" type="submit" disabled={busy}>{busy ? '…' : t("Add")}</button>
        </div>
      </form>
    )}</Sheet>
  );
}

// Where the calories come from, by meal, and the dishes adding the most: one card, one view at a time.
const BREAKDOWN = [['macros', 'Nutrients'], ['meals', 'By meal'], ['dishes', 'Top dishes']];

function Breakdown({ d }) {
  const [view, setView] = useState('macros');
  const s = d.macros.split;
  const donut = `conic-gradient(var(--green) 0 ${s.protein}%, #e0a100 ${s.protein}% ${s.protein + s.carbs}%, var(--accent) ${s.protein + s.carbs}% 100%)`;
  const slotMax = Math.max(1, ...Object.values(d.bySlot));
  return (
    <section className="card breakdown-card" aria-label={t("Calorie breakdown")}>
      <div className="segments mini" role="group" aria-label={t("Calorie breakdown")}>
        {BREAKDOWN.map(([id, label]) => <button key={id} className={'seg' + (view === id ? " on" : '')} aria-pressed={view === id} onClick={() => setView(id)}>{t(label)}</button>)}
      </div>
      {view === 'macros' && (
        <>
          <div className="macro-wrap">
            <div className="donut" style={{ background: donut }} role="img" aria-label={t("Protein {protein}%, carbs {carbs}%, fat {fat}%", { protein: s.protein, carbs: s.carbs, fat: s.fat })}><span /></div>
            <ul className="macro-legend">
              <li><i className="sw protein" /> {t("Protein")} <b>{s.protein}%</b> <small>{fmt(d.macros.protein)} g</small></li>
              <li><i className="sw carbs" /> {t("Carbs")} <b>{s.carbs}%</b> <small>{fmt(d.macros.carbs)} g</small></li>
              <li><i className="sw fat" /> {t("Fat")} <b>{s.fat}%</b> <small>{fmt(d.macros.fat)} g</small></li>
            </ul>
          </div>
          <p className="muted small">{s.protein < 12 ? t("Protein is on the low side: dals, paneer, eggs or sprouts help.") : s.fat > 35 ? t("Quite a lot from fat: try less oil or ghee in tadkas.") : t("A good balance. Keep it up!")}</p>
        </>
      )}
      {view === 'meals' && (
        <>
          {MEALS.filter(x => d.bySlot[x] != null).map(x => (
            <div key={x} className="bar-row">
              <span className="bar-label">{t(SLOT_LABEL[x])}</span>
              <span className="bar"><span style={{ width: `${(d.bySlot[x] / slotMax) * 100}%` }} /></span>
              <b className="bar-count wide">{fmt(d.bySlot[x])}</b>
            </div>
          ))}
          <p className="muted small">{t("kcal for one serving, on average.")}</p>
        </>
      )}
      {view === 'dishes' && d.dishes.slice(0, 6).map(x => (
        <div key={x.id || x.name} className="row between top-dish">
          <span>{x.name} <small className="muted">× {x.times}</small></span>
          <span className="muted small">{tb('{each} kcal each · <b>{total}</b> total', { each: fmt(x.kcal), total: fmt(x.totalKcal) })}</span>
        </div>
      ))}
      {d.swap && (
        <div className="swap-tip">
          <p className="small"><b>{t("💡 Lighter swap")}:</b> {tb('<b>{from}</b> added the most calories ({fromKcal} kcal a serving). Next time, try <b>{to}</b> ({toKcal} kcal) and save about <b>{saves} kcal</b>.', { from: dishName(d.swap.from), fromKcal: fmt(d.swap.from.kcal), to: dishName(d.swap.to), toKcal: fmt(d.swap.to.kcal), saves: fmt(d.swap.saves) })}</p>
          <button className="btn sm" onClick={() => go('recipe/' + d.swap.to.id)}>{t('See {name}', { name: dishName(d.swap.to) })}</button>
        </div>
      )}
    </section>
  );
}

function Overview(ctx) {
  const { history, setHistory, aiRecipes, plan, members, prefs, setPrefs, savedDishes, pantry, notify, aiStatus } = ctx;
  const [days, setDays] = useState(7);
  const [editGoal, setEditGoal] = useState(false);
  const [ateOut, setAteOut] = useState(false);
  const [allMeals, setAllMeals] = useState(false);
  const goal = Number(prefs.kcalGoal) || DEFAULT_GOAL;
  const brain = useBrain('calories', { history, aiRecipes, plan, members, savedDishes, days });
  const d = brain.data;
  const today = dayKey();
  if (!d) return <Thinking state={brain} skeleton={4}>{t("Adding up your calories…")}</Thinking>;

  const top = Math.max(goal, ...d.days.map(x => x.kcal), 1);
  const left = goal - d.today.kcal;
  const meals = allMeals ? d.meals : d.meals.slice(0, MEALS_SHOWN);
  const report = [t("Ballava dashboard ({days} days)", { days }), t("Average: {n} kcal a day per person, protein {n2} g", { n: fmt(d.avgKcal), n2: fmt(d.avgProtein) }),
    t("Today: {n} of {n2} kcal", { n: fmt(d.today.kcal), n2: fmt(goal) }), ...d.dishes.slice(0, 3).map(x => t("- {name}: {times}x, {n} kcal a serving", { name: x.name, times: x.times, n: fmt(x.kcal) }))].join('\n');

  return (
    <div className="ov">
      <Thinking state={brain} />
      <section className="card today-kcal">
        <GoalRing kcal={d.today.kcal} goal={goal} />
        <div className="today-kcal-text">
          <div className="row between nowrap today-kcal-head">
            <h3>{t("Today")}</h3>
            <button className="btn sm ate-out-btn" onClick={() => setAteOut(true)} aria-haspopup="dialog">{t("🍽 Ate out?")}</button>
          </div>
          <p className={left < 0 ? 'bad-text' : 'muted'}>{d.today.counted === 0 ? t("Nothing with calories logged yet today.") : left >= 0 ? t("{n} kcal left of your goal", { n: fmt(left) }) : t("{n} kcal over your goal", { n: fmt(-left) })}</p>
          <p className="muted small">{t('Protein {protein} g · Carbs {carbs} g · Fat {fat} g', { protein: fmt(d.today.protein), carbs: fmt(d.today.carbs), fat: fmt(d.today.fat) })}</p>
          {d.planned.today && <p className="small">{tb(d.planned.today.meals > 1 ? '📅 Planned today: <b>{kcal} kcal</b> ({meals} meals)' : '📅 Planned today: <b>{kcal} kcal</b> (1 meal)', { kcal: fmt(d.planned.today.kcal), meals: d.planned.today.meals })}</p>}
          {d.planned.tomorrow && <p className="small">{tb('📅 Planned tomorrow: <b>{kcal} kcal</b>', { kcal: fmt(d.planned.tomorrow.kcal) })}</p>}
          {editGoal ? (
            <form className="row nowrap goal-form" onSubmit={e => { e.preventDefault(); const v = Number(new FormData(e.target).get('goal')); if (v >= 800 && v <= 5000) setPrefs(p => ({ ...p, kcalGoal: v })); setEditGoal(false); }}>
              <input name="goal" type="number" min="800" max="5000" step="50" defaultValue={goal} aria-label={t("Daily calorie goal per person")} autoFocus />
              <button className="btn sm primary" type="submit">{t("Save")}</button>
            </form>
          ) : <button className="btn link sm" onClick={() => setEditGoal(true)}>{t('Daily goal: {kcal} kcal per person · change', { kcal: fmt(goal) })}</button>}
        </div>
      </section>
      {ateOut && <AteOutSheet ctx={ctx} onClose={() => setAteOut(false)} />}

      <div className="dash-side">
      <div className="chips" role="group" aria-label={t("Period")}>
        {PERIODS.map(([n, label]) => <button key={n} className={'chip' + (days === n ? " on" : '')} aria-pressed={days === n} onClick={() => setDays(n)}>{t(label)}</button>)}
      </div>

      <div className="dash-stats">
        <div><span aria-hidden="true">🔥</span><b>{fmt(d.avgKcal)}</b><small>{t("avg kcal a day")}</small></div>
        <div><span aria-hidden="true">💪</span><b>{d.avgProtein == null ? '–' : `${fmt(d.avgProtein)} g`}</b><small>{t("avg protein a day")}</small></div>
        <div><span aria-hidden="true">🍽</span><b>{d.meals.length}</b><small>{t("meals logged")}</small></div>
        <div><span aria-hidden="true">📆</span><b>{d.daysLogged}/{days}</b><small>{t("days logged")}</small></div>
        <div><span aria-hidden="true">❤️</span><b>{savedDishes.length}</b><small>{t("saved dishes")}</small></div>
        <div><span aria-hidden="true">🧺</span><b>{pantry.length}</b><small>{t("in your kitchen")}</small></div>
      </div>
      </div>

      <section className={'card kcal-card' + (d.daysLogged > 0 ? '' : ' span-2')}>
        <div className="row between"><h3>{t("🔥 Calories per day")}</h3><span className="muted small">{t('goal line {kcal}', { kcal: fmt(goal) })}</span></div>
        <div className={'kcal-bars' + (days > 14 ? " many" : '')} style={{ '--cols': d.days.length }} role="img"
          aria-label={t('Calories per day: {days}', { days: d.days.map(x => `${x.date.slice(5)} ${x.kcal}`).join(', ') })}>
          {d.days.map(x => (
            <div key={x.date} className={'kcal-col' + (x.kcal > goal ? " over" : '')}>
              <span className="kcal-val">{x.kcal && days <= 14 ? fmt(x.kcal) : ''}</span>
              <span className="kcal-bar"><span style={{ height: `${(x.kcal / top) * 100}%` }} /><i className="goal-mark" style={{ bottom: `${(goal / top) * 100}%` }} /></span>
              <span className="kcal-day">{days <= 14 ? dayLabel(x.date, today).split(' ')[0] : Number(x.date.slice(8)) % 5 === 0 ? Number(x.date.slice(8)) : ''}</span>
            </div>
          ))}
        </div>
      </section>

      {d.daysLogged > 0 && <Breakdown d={d} />}

      <WeeklyReport ctx={ctx} />

      <section className="card meals-card">
        <div className="row between"><h3>{t("🍛 Meals and calories")}</h3><span className="muted small">{d.uncounted ? t("{uncounted} without calories", { uncounted: d.uncounted }) : 'per serving'}</span></div>
        {d.meals.length === 0 ? <p className="muted">{t("Nothing logged in this period. Log meals in the Food diary, or finish cooking a recipe.")}</p> : (
          <div className="table-wrap">
            <table className="meal-table">
              <thead><tr><th>{t("Day")}</th><th>{t("Dish")}</th><th className="num">{t("kcal")}</th><th className="num">{t("Protein")}</th></tr></thead>
              <tbody>
                {meals.map((m, i) => (
                  <tr key={(m.id || m.date + m.name) + i}>
                    <td className="when">{dayLabel(m.date, today)}<small>{t(SLOT_LABEL[m.slot] || m.slot || '')}</small></td>
                    <td>{m.recipeId ? <button className="btn link sm" onClick={() => go('recipe/' + m.recipeId)}>{m.name}</button> : m.name}
                      {m.out && <span className="ate-out-mark" title={t("Eaten out")} aria-label={t("Eaten out")}> 🍽</span>}</td>
                    <td className="num"><MealKcal meal={m} ai={aiStatus.ai} setHistory={setHistory} notify={notify} /></td>
                    <td className="num">{m.protein ? `${fmt(m.protein)} g` : ''}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {d.meals.length > MEALS_SHOWN && (
          <button className="btn link sm" onClick={() => setAllMeals(a => !a)} aria-expanded={allMeals}>
            {allMeals ? t("Show fewer") : t("Show all {count} meals", { count: d.meals.length })}
          </button>
        )}
        {d.uncounted > 0 && <p className="muted small">{aiStatus.ai ? t('Food from outside or typed by name has no calories yet: add them yourself, or let AI estimate them.') : t('Food from outside or typed by name has no calories yet: add them yourself.')}</p>}
      </section>

      <div className="span-2 share-row">
        <a className="btn whatsapp" href={whatsappLink(report)} target="_blank" rel="noreferrer">{t("Share this summary on WhatsApp")}</a>
        <p className="muted small center">{t("Calories are one serving of each logged meal, from Ballava's recipe numbers. A rough guide per person, not medical advice.")}</p>
      </div>
    </div>
  );
}

export default function Dashboard(props) {
  const { view } = props;
  return (
    <div className="screen dashboard">
      {view === 'overview' && <Welcome {...props} />}
      {view === 'diary' && <header className="dash-hello"><div><p className="dash-date">{t("Dashboard")}</p><h1>{t("Food diary")}</h1></div></header>}
      <div className="segments" role="group" aria-label={t("Dashboard view")}>
        <button className={'seg' + (view === 'overview' ? " on" : '')} aria-pressed={view === 'overview'} onClick={() => go('dashboard')}>{t("📊 Overview")}</button>
        <button className={'seg' + (view === 'diary' ? " on" : '')} aria-pressed={view === 'diary'} onClick={() => go('track')}>{t("📖 Food diary")}</button>
      </div>
      {view === 'diary' ? <Track {...props} embedded /> : <Overview {...props} />}
    </div>
  );
}
