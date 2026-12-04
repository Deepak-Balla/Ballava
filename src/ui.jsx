import React from 'react';
import { photoUrl, hasCatalog } from './catalog.js';
import { t } from './i18n.js';
import { useWebPhoto } from './webphotos.js';

export { ingName } from './catalog.js';

// A dish's photo: its own (recipe book, or one an admin uploaded), or else a real photo found by its name (src/webphotos.js).
// Without one (nothing found, or offline and not seen yet), a plain tile with a bowl outline, never a broken picture.
// Decorative: the dish's name is always next to it.
export function DishPhoto({ recipe, size = 'small', className = '', children }) {
  const url = photoUrl(recipe?.id, size);
  const web = useWebPhoto(url || !hasCatalog() ? null : recipe);
  const wanted = url || web?.[size] || null;
  const [failed, setFailed] = React.useState(null);
  const src = wanted && failed !== wanted ? wanted : null;
  return (
    <div className={`dish-photo ${className}${src ? '' : ' art'}`} aria-hidden="true">
      {src ? <img src={src} alt="" loading="lazy" decoding="async" onError={() => setFailed(src)} /> : <BowlOutline />}
      {children}
    </div>
  );
}

const BowlOutline = () => (
  <svg className="art-icon" viewBox="0 0 48 48" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" focusable="false">
    <path d="M8 24h32a16 16 0 0 1-32 0Z" />
    <path d="M17 43.5h14" />
    <path d="M18 18c-1.6-2 1.6-3.6 0-6M24 18c-1.6-2 1.6-3.6 0-6M30 18c-1.6-2 1.6-3.6 0-6" />
  </svg>
);

export function DietDot({ diet }) {
  const label = diet === 'veg' ? t("Vegetarian") : diet === 'egg' ? t("Contains egg") : t("Non-vegetarian");
  return <span className={'diet-dot ' + diet} title={label} aria-label={label} />;
}

export function Spice({ level }) {
  return <span className="spice" title={['', t("Mild"), t("Medium"), t("Hot")][level]}>{['', t("Mild"), t("Medium"), t("Hot")][level]}</span>;
}

export function Stars({ value = 0, onChange, size = 'md' }) {
  return (
    <div className={'stars ' + size} role="radiogroup" aria-label={t("Rating")}>
      {[1, 2, 3, 4, 5].map(n => (
        <button key={n} type="button" role="radio" aria-checked={value === n} aria-label={n > 1 ? t('{n} stars', { n }) : t('1 star')}
          className={n <= value ? 'on' : ''} onClick={() => onChange && onChange(n)} disabled={!onChange}>★</button>
      ))}
    </div>
  );
}

export function Header({ title, back, right }) {
  return (
    <header className="topbar">
      {back ? <button className="icon-btn" onClick={() => { location.hash = '#/' + (typeof back === 'string' ? back : 'home'); }} aria-label={t("Back")}>‹</button> : <span className="brand-mark">B</span>}
      <h1>{title}</h1>
      <div className="topbar-right">{right}</div>
    </header>
  );
}

export function Empty({ title, children }) {
  return <div className="empty"><h3>{title}</h3>{children}</div>;
}

// Shown while the Python brain is thinking, or when it couldn't be reached.
export function Thinking({ state, children = t("Thinking…") }) {
  if (state.error && !state.data) return <div className="note warn">{state.error.message}</div>;
  if (state.loading && !state.data) return <p className="muted thinking" role="status">{children}</p>;
  if (state.data?.offline) return <p className="muted small">{t("You're offline, so this may be out of date.")}</p>;
  return null;
}

// ❤️ Save a dish. `saved` / `onToggle` come from App (the family's saved dishes, shared between phones).
export function SaveButton({ recipe, isSaved, toggleSave, className = '' }) {
  if (!recipe || !toggleSave) return null;
  const on = isSaved(recipe.id);
  return (
    <button type="button" className={'save-btn ' + (on ? 'on ' : '') + className} aria-pressed={on}
      aria-label={on ? t("Remove {name} from saved dishes", { name: recipe.name }) : t("Save {name}", { name: recipe.name })} title={on ? t("Saved") : t("Save this dish")}
      onClick={e => { e.stopPropagation(); toggleSave(recipe); }}>
      <span aria-hidden="true">{on ? '♥' : '♡'}</span>
    </button>
  );
}

export const kcalOf = recipe => recipe?.nutrition?.kcal ?? null;
const g = v => `${Math.round(v || 0)} g`;

// Calories and nutrients for one serving, with honest notes about what the estimate includes.
export function NutritionCard({ n }) {
  if (!n || n.kcal == null) return null;
  const tiles = [[t("Protein"), n.protein, 'protein'], [t("Carbs"), n.carbs, 'carbs'], [t("Fat"), n.fat, 'fat'], [t("Fibre"), n.fibre, 'fibre']];
  const amount = n.oilTsp === 1.5 ? t('1½ tsp') : n.oilTsp === 3 ? t('1 tbsp') : t('{n} tsp', { n: n.oilTsp });
  const oil = n.oilTsp ? ' ' + t('Includes about {amount} of cooking oil per serving.', { amount }) : '';
  return (
    <section className="card nutrition" aria-label={t("Nutrition per serving")}>
      <div className="nutri-head">
        <div><b className="nutri-kcal">{n.kcal}</b> <span>{t("kcal")}</span></div>
        <span className="muted small">{t("per serving · approx.")}</span>
      </div>
      <div className="nutri-tiles">
        {tiles.map(([label, v, cls]) => <div key={label} className={'nutri-tile ' + cls}><b>{g(v)}</b><span>{label}</span></div>)}
      </div>
      <p className="muted small">
        {t('Whole dish ≈ {kcal} kcal, serves {serves}.', { kcal: n.totalKcal, serves: n.serves })}{oil}
        {n.source === 'ai' ? ' ' + t('Estimated by AI.') : ''}
        {n.unknown?.length ? ' ' + t('Not counted: {items}.', { items: n.unknown.join(', ') }) : ''} {t("Optional items aren't counted.")}
      </p>
    </section>
  );
}

export function expiryLabel(days) {
  if (days === null) return { text: t("Keeps well"), cls: 'ok' };
  if (days < 0) return { text: t("Expired"), cls: 'bad' };
  if (days === 0) return { text: t("Use today"), cls: 'bad' };
  if (days === 1) return { text: t("1 day left"), cls: 'warn' };
  if (days === 2) return { text: t("2 days left"), cls: 'warn' };
  return { text: t("{days} days left", { days }), cls: 'ok' };
}
