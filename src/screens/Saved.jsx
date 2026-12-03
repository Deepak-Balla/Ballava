import React, { useMemo, useState } from 'react';
import { dayKey, missingFor } from '../catalog.js';
import { Header, Empty, DietDot, DishPhoto, SaveButton, kcalOf } from '../ui.jsx';
import { go } from '../lib.js';
import { t, dishName } from '../i18n.js';

const FILTERS = [['all', 'All'], ['breakfast', 'Breakfast'], ['main', 'Lunch & dinner'], ['snack', 'Snacks'], ['quick', 'Under 20 min'], ['light', 'Light (≤400 kcal)']];
const SORTS = [['recent', 'Recently saved'], ['forgotten', 'Not made lately'], ['quick', 'Quickest'], ['light', 'Fewest calories']];

const daysSince = (date, today) => Math.round((new Date(today + 'T12:00:00') - new Date(date + 'T12:00:00')) / 86400000);

export default function Saved({ savedDishes, isSaved, toggleSave, findRecipe, log, pantry }) {
  const [q, setQ] = useState('');
  const [filter, setFilter] = useState('all');
  const [sort, setSort] = useState('recent');
  const today = dayKey();

  const lastMade = useMemo(() => {
    const out = {};
    for (const e of log) if (e.recipeId && (!out[e.recipeId] || e.date > out[e.recipeId])) out[e.recipeId] = e.date;
    return out;
  }, [log]);

  const rows = savedDishes.map(s => ({ ...s, recipe: findRecipe(s.id) })).filter(s => s.recipe).filter(({ recipe: r }) => {
    const text = `${r.name} ${dishName(r)} ${r.alt || ''} ${r.cuisine || ''} ${r.cuisine ? t(r.cuisine) : ''}`.toLowerCase();
    if (q && !text.includes(q.toLowerCase())) return false;
    if (filter === 'breakfast') return r.meal.includes('breakfast');
    if (filter === 'main') return r.meal.includes('lunch') || r.meal.includes('dinner');
    if (filter === 'snack') return r.meal.includes('snack');
    if (filter === 'quick') return r.time <= 20;
    if (filter === 'light') return (kcalOf(r) ?? 999) <= 400;
    return true;
  });
  const since = id => (lastMade[id] ? daysSince(lastMade[id], today) : 9999);
  rows.sort((a, b) => (sort === 'forgotten' ? since(b.id) - since(a.id)
    : sort === 'quick' ? a.recipe.time - b.recipe.time
      : sort === 'light' ? (kcalOf(a.recipe) ?? 999) - (kcalOf(b.recipe) ?? 999)
        : (b.at || 0) - (a.at || 0)));

  return (
    <div className="screen">
      <Header title={t("Saved dishes")} back="more" />
      {savedDishes.length === 0 ? (
        <Empty title={t("Nothing saved yet")}>{t("Tap the ♡ on any dish to keep it here. Saved dishes come up a little more often in your plans.")}</Empty>
      ) : (
        <>
          <input className="search" type="search" aria-label={t("Search saved dishes")} placeholder={t("Search {count} saved dishes", { count: savedDishes.length })} value={q} onChange={e => setQ(e.target.value)} />
          <div className="chips scroll" role="group" aria-label={t("Show")}>
            {FILTERS.map(([id, label]) => <button key={id} className={'chip' + (filter === id ? " on" : '')} aria-pressed={filter === id} onClick={() => setFilter(id)}>{t(label)}</button>)}
          </div>
          <div className="row sort-row">
            <label className="muted small" htmlFor="saved-sort">{t("Sort")}</label>
            <select id="saved-sort" value={sort} onChange={e => setSort(e.target.value)}>{SORTS.map(([id, label]) => <option key={id} value={id}>{t(label)}</option>)}</select>
          </div>
          {rows.length === 0 && <p className="muted">{t("No saved dishes match. Try another filter.")}</p>}
          <div className="dish-list">
            {rows.map(({ id, recipe: r }) => {
              const miss = missingFor(r, pantry);
              const days = lastMade[id] ? daysSince(lastMade[id], today) : null;
              return (
                <div key={id} className="dish-wrap">
                  <button className="dish-card" onClick={() => go('recipe/' + id)}>
                    <DishPhoto recipe={r} />
                    <div className="dish-info">
                      <div className="dish-title"><DietDot diet={r.diet} /> {r.name}</div>
                      {r.alt && <div className="dish-alt">{r.alt}</div>}
                      <div className="dish-meta">{t('{time} min', { time: r.time })}{kcalOf(r) != null ? ` · ${t('{kcal} kcal', { kcal: kcalOf(r) })}` : ''} · {r.ai ? t("AI original") : t(r.cuisine)}</div>
                      <div className={'dish-status ' + (miss.length ? 'need' : 'have')}>{miss.length > 1 ? t('Need {count} items', { count: miss.length }) : miss.length ? t('Need 1 item') : t("You can cook this now")}</div>
                      <div className="pill">{days === null ? t("Not made yet") : days === 0 ? t("Made today") : days > 1 ? t('Made {days} days ago', { days }) : t('Made 1 day ago')}</div>
                    </div>
                  </button>
                  <SaveButton recipe={r} isSaved={isSaved} toggleSave={toggleSave} className="corner" />
                </div>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
}
