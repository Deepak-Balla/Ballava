import React, { useMemo, useRef } from 'react';
import { useSoon, daysLeft, defaultExpiry, dayKey, addDays, SLOTS, SLOT_LABEL } from '../catalog.js';
import { go, useBrain } from '../lib.js';
import { t, tb } from '../i18n.js';
import { FastPicker, FastToggle, fastingText, whoFasts } from '../fasting.jsx';
import { DietDot, DishPhoto, ingName, expiryLabel, Thinking, SaveButton, kcalOf } from '../ui.jsx';
import { useFlip } from '../motion.js';

const FILTERS = [
  ['veg', 'Veg only'], ['quick', 'Under 20 min'], ['light', 'Light (≤400 kcal)'], ['protein', 'Protein-rich'], ['leftover', 'Leftover magic'],
  ['healthy', 'Diabetic-friendly'], ['vrat', 'Vrat / fasting'],
];

const DEMO = ['rice', 'toor_dal', 'onion', 'tomato', 'potato', 'green_chilli', 'curd', 'leftover_rice', 'egg', 'poha', 'lemon', 'coriander',
  'turmeric', 'red_chilli_powder', 'cumin', 'mustard_seeds', 'garam_masala', 'coriander_powder', 'peanuts', 'atta'];

function greeting() {
  const h = new Date().getHours();
  if (h < 11) return t("Good morning! Breakfast time?");
  if (h < 16) return t("Lunch plans?");
  if (h < 19) return t("Chai-time snack?");
  return t("What's for dinner tonight?");
}

export function DishCard({ r, isSaved, toggleSave }) {
  const { recipe } = r;
  const status = r.majorMissing.length === 0
    ? (r.spiceMissing.length ? t("Have main items · check {items}", { items: r.spiceMissing.map(o => ingName(o[0])).join(', ') }) : t("You have everything"))
    : t("Need {items}", { items: r.majorMissing.map(o => ingName(o[0])).join(', ') });
  const kcal = kcalOf(recipe);
  return (
    <div className="dish-wrap" data-flip={recipe.id}>
      <button className="dish-card" onClick={() => go('recipe/' + recipe.id)}>
        <DishPhoto recipe={recipe}>
          <div className="dish-ring" style={{ '--p': Math.round(r.coverage * 100) }} aria-hidden="true">
            <span>{Math.round(r.coverage * 100)}%</span>
          </div>
        </DishPhoto>
        <div className="dish-info">
          <div className="dish-title"><DietDot diet={recipe.diet} /> {recipe.name}</div>
          {recipe.alt && <div className="dish-alt">{recipe.alt}</div>}
          <div className="dish-meta">{t('{time} min', { time: recipe.time })} · {t(recipe.cuisine)}{kcal != null && <> · <span className="kcal">{t('{kcal} kcal', { kcal })}</span></>}</div>
          <div className={'dish-status ' + (r.majorMissing.length ? 'need' : 'have')}>{status}</div>
          {r.usesSoon.length > 0 && <div className="pill warn">{t('Uses up {items}', { items: r.usesSoon.map(ingName).join(', ') })}</div>}
          {r.notes.length > 0 && <div className="pill info">{r.notes[0]}</div>}
          {r.goalWhy && <div className="pill good">{r.goalWhy}</div>}
          {r.repeat?.reasons[0] && <div className="pill">{r.repeat.reasons[0]}</div>}
        </div>
      </button>
      <SaveButton recipe={recipe} isSaved={isSaved} toggleSave={toggleSave} className="corner" />
    </div>
  );
}

// Saved dishes that haven't been made for a while: an easy "what about this?" row on the home screen.
function SavedRow({ savedDishes, findRecipe, log, isSaved, toggleSave }) {
  const last = {};
  for (const e of log) if (e.recipeId && (!last[e.recipeId] || e.date > last[e.recipeId])) last[e.recipeId] = e.date;
  const week = addDays(dayKey(), -6);
  const rows = savedDishes.map(s => findRecipe(s.id)).filter(r => r && !(last[r.id] >= week))
    .sort((a, b) => (last[a.id] || '').localeCompare(last[b.id] || '')).slice(0, 8);
  if (!rows.length) return null;
  return (
    <>
      <h3 className="section-title">{t("❤️ From your saved dishes")} <button className="btn link sm" onClick={() => go('saved')}>{t("See all")}</button></h3>
      <div className="saved-row" role="list">
        {rows.map(r => (
          <div key={r.id} className="saved-tile" role="listitem">
            <button className="saved-tile-btn" onClick={() => go('recipe/' + r.id)}>
              <b><DietDot diet={r.diet} /> {r.name}</b>
              <span className="muted small">{t('{time} min', { time: r.time })}{kcalOf(r) != null ? ` · ${t('{kcal} kcal', { kcal: kcalOf(r) })}` : ''}</span>
              <span className="muted small">{last[r.id] ? t("Last made {items}", { items: last[r.id].slice(5).split('-').reverse().join('/') }) : t("Not made yet")}</span>
            </button>
            <SaveButton recipe={r} isSaved={isSaved} toggleSave={toggleSave} className="corner" />
          </div>
        ))}
      </div>
    </>
  );
}

export function TodayCard(ctx) {
  const { plan, findRecipe, log, logMeal, notify } = ctx;
  const today = dayKey();
  const day = plan[today];
  const slots = SLOTS.filter(s => day?.[s] && findRecipe(day[s]));
  if (!slots.length) {
    return (
      <div className="card today-card">
        <div className="row between"><h3>{t("Today's menu")}</h3><FastToggle date={today} ctx={ctx} /></div>
        <p className="muted">{t("Let Ballava decide. Plan the whole week in one tap.")}</p>
        <button className="btn primary" onClick={() => go('plan')}>{t('Plan my week')}</button>
      </div>
    );
  }
  return (
    <div className="card today-card">
      <div className="row between"><h3>{t("Today's menu")}</h3><button className="btn link" onClick={() => go('plan')}>{t("Change")}</button></div>
      <FastToggle date={today} ctx={ctx} />
      {[...slots.map(s => [s, day[s], false]), ...SLOTS.filter(s => day.vrat?.[s] && findRecipe(day.vrat[s])).map(s => [s, day.vrat[s], true])].map(([s, id, vrat]) => {
        const r = findRecipe(id);
        const done = log.some(e => e.date === today && e.slot === s && e.recipeId === r.id);
        // Eaten out instead (logged on the dashboard): say so, rather than still suggesting the planned dish.
        const out = vrat ? [] : log.filter(e => e.date === today && e.slot === s && e.out);
        if (out.length) {
          return (
            <div key={s} className="plan-row">
              <span className="plan-slot">{t(SLOT_LABEL[s])}</span>
              <span className="plan-out">🍽 {t("Ate out: {items}", { items: out.map(e => e.name).join(', ') })}</span>
              <span className="plan-actions"><span className="pill good">✓</span></span>
            </div>
          );
        }
        return (
          <div key={(vrat ? 'v' : '') + s} className="plan-row">
            <span className="plan-slot">{vrat && '🪔 '}{t(SLOT_LABEL[s])}</span>
            <button className="plan-dish" onClick={() => go('recipe/' + r.id)}><DishPhoto recipe={r} className="mini" /><span><DietDot diet={r.diet} /> {r.name}</span></button>
            <span className="plan-actions">
              {done ? <span className="pill good">✓</span> : <button className="icon-btn sm" aria-label={t("Mark {name} as cooked", { name: r.name })} onClick={() => { logMeal({ recipeId: r.id, name: r.name, date: today, slot: s }); notify(t("Logged {name}", { name: r.name })); }}>✓</button>}
            </span>
          </div>
        );
      })}
    </div>
  );
}

export default function Home(ctx) {
  const { pantry, addToPantry, members, filters, setFilters, history, log, plan, aiRecipes, aiStatus, notify, findRecipe, catalog, family,
    savedDishes, isSaved, toggleSave, openAssistant } = ctx;
  const today = dayKey();
  // Python (kitchen/api.py -> home) ranks the dishes: what you have, what's spoiling, recent repeats and family goals.
  const brain = useBrain('home', { ...family, filters, plan }, pantry.length > 0);
  const withRecipe = rows => (rows || []).map(r => ({ ...r, recipe: findRecipe(r.recipe) })).filter(r => r.recipe);
  const ready = useMemo(() => withRecipe(brain.data?.ready), [brain.data, findRecipe]);
  const almost = useMemo(() => withRecipe(brain.data?.almost), [brain.data, findRecipe]);
  const fast = brain.data?.fast || null; // someone fasts today
  const vrat = useMemo(() => withRecipe(brain.data?.vrat), [brain.data, findRecipe]);
  const tips = brain.data?.tips || [];
  const prep = brain.data?.prep || [];
  const eveningNudge = new Date().getHours() >= 18 && !log.some(e => e.date === today);
  const soon = useSoon(pantry);
  const saved = history.reduce((n, h) => n + (h.saved?.length || 0), 0);
  const cookNow = useRef(null);
  useFlip(cookNow); // a filter chip moves the dishes to their new places

  if (!pantry.length) {
    return (
      <div className="screen">
        <section className="hero">
          <div className="hero-brand">{t("Ballava")}</div>
          <p className="hero-tag">{t("Cooks with you today. For you tomorrow.")}</p>
          <p>{t("Tell me what's in your kitchen and I'll tell you what to cook, then guide you step by step.")}</p>
          <button className="btn primary big" onClick={() => go('pantry')}>{t("Add what I have")}</button>
          <button className="btn ghost" onClick={() => { addToPantry(DEMO); notify(t("Loaded a sample Indian kitchen. Edit it anytime in Kitchen.")); }}>{t("Try with a sample kitchen")}</button>
        </section>
        <section className="card how">
          <h3>{t("How it works")}</h3>
          <ol>
            <li><b>{t("Kitchen:")}</b> {t("type or say what you have, in English, Hindi, Telugu or Tamil words.")}</li>
            <li><b>{t("Cook:")}</b> {t("get dishes ranked by what you already have and what's about to spoil.")}</li>
            <li><b>{t("Cook mode:")}</b> {t("big steps, timers, whistle counter and read-aloud.")}</li>
            <li><b>{t("Bachao:")}</b> {t("too salty? Burnt? Get a fix in seconds.")}</li>
          </ol>
        </section>
      </div>
    );
  }

  return (
    <div className="screen">
      <header className="home-head">
        <div>
          <div className="hero-brand small">{t("Ballava")}</div>
          <h2>{greeting()}</h2>
        </div>
        <div className="home-actions">
          <button className="btn ghost sm" onClick={() => go('saved')} aria-label={t("Saved dishes ({count})", { count: savedDishes.length })}>♥ {savedDishes.length || t("Saved")}</button>
          <button className="btn ghost sm" onClick={() => go('ai')}>{t("✨ Recipe Studio")}</button>
        </div>
      </header>
      <button className="ask-bar" onClick={openAssistant}>
        <span aria-hidden="true">💬</span> <span>{t("Ask anything: \"What's for dinner?\", \"Calories in poha?\"")}</span>
      </button>

      {catalog.announcements.map(a => <div key={a.id} className="note info">📣 {a.text}</div>)}
      <TodayCard {...ctx} />
      {prep.length > 0 && (
        <button className="card prep-card link-card" onClick={() => go('plan')}>
          <h3>🌙 {t('Prep for tomorrow')}</h3>
          {prep.slice(0, 2).map(p => <p key={p.recipeId}><b>{p.name}:</b> {p.text}</p>)}
        </button>
      )}
      {eveningNudge && <button className="soon-banner" onClick={() => go('track')}><b>{t('What did you make today?')}</b> {t("One tap keeps your diary up to date.")}</button>}

      <div className="stats">
        <div><b>{history.length}</b><span>{t("meals cooked")}</span></div>
        <div><b>{saved}</b><span>{t("items saved from waste")}</span></div>
        <div><b>{pantry.length}</b><span>{t("in your kitchen")}</span></div>
      </div>

      {soon.length > 0 && (
        <button className="soon-banner" onClick={() => go('pantry')}>
          <b>{t("Use soon:")}</b> {soon.slice(0, 4).map(p => `${ingName(p.id)} (${expiryLabel(daysLeft(p)).text.toLowerCase()})`).join(', ')}
        </button>
      )}

      <div className="chips scroll" role="group" aria-label={t("Filters")}>
        {FILTERS.map(([k, label]) => (
          <button key={k} className={'chip' + (filters[k] ? " on" : '')} aria-pressed={!!filters[k]}
            onClick={() => setFilters({ ...filters, [k]: !filters[k] })}>{t(label)}</button>
        ))}
      </div>
      {members.length > 0 && <p className="muted small">{t('Showing dishes that suit everyone in your family ({names}).', { names: members.map(m => m.name).join(', ') })}</p>}

      <Thinking state={brain} skeleton={3} kind="dish">{t("Finding dishes for you…")}</Thinking>
      {fast && (
        <section className="fast-today">
          <h3 className="section-title">{fast.all ? t('🪔 Fasting dishes') : t('🪔 Fasting dishes for {who}', { who: whoFasts(fast) })} <span className="count">{vrat.length}</span></h3>
          <p className="muted small">{t(fast.festival ? '{fasting} today for {festival}.' : '{fasting} today.', { fasting: fastingText(fast), festival: t(fast.festival || '') })}{fast.all ? '' : ` ${t('Dishes for the others come after these.')}`} {t('Families keep a fast in different ways, so skip anything yours avoids.')}</p>
          <FastPicker date={today} ctx={ctx} />
          <div className="dish-list">{vrat.map(r => <DishCard key={r.recipe.id} r={r} isSaved={isSaved} toggleSave={toggleSave} />)}</div>
        </section>
      )}
      {!fast?.all && <><h3 className="section-title">{t('Cook now')} <span className="count">{ready.length}</span></h3>
      {brain.data && ready.length === 0 && <p className="muted">{t("Nothing complete yet. Check \"Almost there\" below, or add more to your kitchen.")}</p>}
      <div className="dish-list" ref={cookNow}>{ready.slice(0, 12).map(r => <DishCard key={r.recipe.id} r={r} isSaved={isSaved} toggleSave={toggleSave} />)}</div></>}

      <SavedRow savedDishes={fast?.all ? savedDishes.filter(s => findRecipe(s.id)?.tags?.includes('vrat')) : savedDishes} findRecipe={findRecipe} log={log} isSaved={isSaved} toggleSave={toggleSave} />

      {tips.length > 0 && (
        <div className="card tip-card">
          <h3>{t("Buy just one thing")}</h3>
          {tips.map(tip => (
            <p key={tip.id}>{tb(tip.dishes.length > 1 ? '<b>{name}</b> unlocks {count} more dishes: {dishes}' : '<b>{name}</b> unlocks 1 more dish: {dishes}', { name: ingName(tip.id), count: tip.dishes.length, dishes: tip.dishes.slice(0, 3).join(', ') })}</p>
          ))}
        </div>
      )}

      {!fast?.all && <><h3 className="section-title">{t('Almost there')} <span className="count">{almost.length}</span></h3>
      <div className="dish-list">{almost.slice(0, 10).map(r => <DishCard key={r.recipe.id} r={r} isSaved={isSaved} toggleSave={toggleSave} />)}</div></>}

      {Object.keys(aiRecipes).length > 0 && (
        <>
          <h3 className="section-title">{t("Your AI creations")}</h3>
          <div className="dish-list">
            {Object.values(aiRecipes).slice(-8).reverse().map(rec => (
              <div key={rec.id} className="dish-wrap">
                <button className="dish-card slim" onClick={() => go('recipe/' + rec.id)}>
                  <DishPhoto recipe={rec} />
                  <div className="dish-info"><div className="dish-title"><DietDot diet={rec.diet} /> {rec.name}</div>
                    <div className="dish-meta">{t('{time} min', { time: rec.time })}{kcalOf(rec) != null ? ` · ${t('{kcal} kcal', { kcal: kcalOf(rec) })}` : ''} · {t('AI original')}</div></div>
                </button>
                <SaveButton recipe={rec} isSaved={isSaved} toggleSave={toggleSave} className="corner" />
              </div>
            ))}
          </div>
        </>
      )}
      {!aiStatus.ai && aiStatus.checked && <p className="muted small center">{t("Want brand-new dishes and fridge-photo scanning? See ✨ Recipe Studio.")}</p>}
    </div>
  );
}

export { DEMO, defaultExpiry };
