import React, { useState } from 'react';
import { getCatalog, WEEKDAYS, photoUrl, hasCatalog } from '../catalog.js';
import { useWebPhoto } from '../webphotos.js';
import { Header, DietDot, DishPhoto, Spice, Stars, Empty, ingName, SaveButton, NutritionCard } from '../ui.jsx';
import { go, whatsappLink, useBrain } from '../lib.js';
import { t, tText, dayName } from '../i18n.js';

// The recipe book's tags, as people read them (the same words as the admin portal's recipe editor).
const TAGS = {
  'quick': 'Quick', 'kid-friendly': 'Kid-friendly', 'tiffin': 'Good for tiffin', 'high-protein': 'High protein',
  'diabetic-friendly': 'Diabetic-friendly', 'gluten-free': 'Gluten-free', 'jain': 'Jain', 'vrat': 'Fasting (vrat)', 'one-pot': 'One pot',
  'no-cook': 'No cooking', 'leftover': 'Uses leftovers', 'sweet': 'Sweet', 'comfort': 'Comfort food',
};

// Who took the photo: the photographers share them freely, on condition that they're named.
// Until the credit arrives its line is kept free, so the page doesn't jump.
function PhotoCredit({ credit }) {
  if (!credit) return <p className="photo-credit" aria-hidden="true">&nbsp;</p>;
  if (!credit.link) return <p className="photo-credit">📷 {credit.by}</p>;
  const license = credit.licenseUrl ? <a href={credit.licenseUrl} target="_blank" rel="noopener license">{credit.license}</a> : credit.license;
  return (
    <p className="photo-credit">
      📷 {t('Photo: {by}', { by: credit.by })} · {license} · <a href={credit.link} target="_blank" rel="noopener">{credit.source}</a>
    </p>
  );
}

export default function Recipe({ recipe, pantry, addToShopping, notify, ratings, pins, setPins, family, isSaved, toggleSave, openAssistant }) {
  const [weekday, setWeekday] = useState(0);
  // Python (kitchen/api.py -> recipe_info): can the family eat it, portion tips, and when it was last made.
  const info = useBrain('recipe', { ...family, recipeId: recipe?.id }, !!recipe);
  const found = useWebPhoto(recipe && hasCatalog() && !photoUrl(recipe.id) ? recipe : null); // a photo found by its name: credit it
  if (!recipe) return <div className="screen"><Header title={t("Recipe")} back /><Empty title={t("Recipe not found")}>{t("It may have been removed.")} <a href="#/home">{t("Go home")}</a></Empty></div>;
  const have = new Set([...pantry.map(p => p.id), ...getCatalog().assumed]);
  const missing = recipe.ingredients.filter(it => !it.optional && !it.options.some(id => have.has(id)));
  const house = info.data?.house || { ok: true, notes: [] };
  const plates = info.data?.plates || [];
  const lastMade = info.data?.lastDays ?? null;
  const shareText = info.data?.shareText || `${recipe.name} (${t('{time} min', { time: recipe.time })})`;

  return (
    <div className="screen recipe">
      <Header title="" back right={(
        <div className="row nowrap">
          <SaveButton recipe={recipe} isSaved={isSaved} toggleSave={toggleSave} className="big" />
          <a className="icon-btn" href={whatsappLink(shareText)} target="_blank" rel="noreferrer" aria-label={t("Share on WhatsApp")}>⤴</a>
        </div>
      )} />
      <div className="recipe-cols">
      <div className="recipe-left">
      <DishPhoto recipe={recipe} size="large" className="hero" />
      {photoUrl(recipe.id) ? <PhotoCredit credit={info.data?.photo} /> : found && <PhotoCredit credit={found.credit} />}
      <h2 className="recipe-title"><DietDot diet={recipe.diet} /> {recipe.name}</h2>
      {recipe.alt && <p className="dish-alt">{recipe.alt}</p>}
      <div className="meta-row">
        <span>⏱ {t('{time} min', { time: recipe.time })}</span><span>🍽 {t('Serves {n}', { n: recipe.serves })}</span><Spice level={recipe.spice} /><span>{t(recipe.cuisine)}</span>
      </div>
      <div className="tags">{recipe.tags.map(tag => <span key={tag} className="tag">{TAGS[tag] ? t(TAGS[tag]) : tag.replace(/-/g, ' ')}</span>)}</div>
      {ratings[recipe.id] && <div className="your-rating">{t("Your rating")} <Stars value={ratings[recipe.id]} size="sm" /></div>}

      <NutritionCard n={recipe.nutrition} />
      <button className="ask-bar" onClick={openAssistant}>
        <span aria-hidden="true">🧑‍🍳</span> <span>{t("Ask Chef about this dish: calories, swaps, a kid-friendly version…")}</span>
      </button>

      {!house.ok && <div className="note bad">{house.reason}</div>}
      {house.ok && house.notes.map(n => <div key={n} className="note info">{n}</div>)}
      {lastMade !== null && <div className="note warn">{lastMade === 0 ? t("You already made this today.") : lastMade > 1 ? t('You made this {days} days ago.', { days: lastMade }) : t('You made this 1 day ago.')}</div>}
      {plates.length > 0 && (
        <div className="card plates">
          <h3>🍽 {t('One meal, many plates')}</h3>
          {plates.map(p => <p key={p.who}><b>{p.who}:</b> {p.tips.join(' ')}</p>)}
        </div>
      )}
      {recipe.prep && <div className="note warn"><b>{t("Plan ahead:")}</b> {tText(recipe.prep)}</div>}
      {recipe.safety && <div className="note bad"><b>{t("Food safety:")}</b> {tText(recipe.safety)}</div>}
      {recipe.tip && <div className="note info"><b>{t("Tip:")}</b> {tText(recipe.tip)}</div>}
      </div>

      <div className="recipe-right">
      <h3 className="section-title">{t("Ingredients")}</h3>
      <ul className="ing-list">
        {recipe.ingredients.map((it, i) => {
          const ok = it.options.some(id => have.has(id));
          const label = it.custom || it.options.map(ingName).join(t(" or "));
          const kcal = recipe.nutrition?.lines?.[i]?.kcal;
          return (
            <li key={i} className={ok ? 'have' : it.optional ? 'opt' : 'miss'}>
              <span className="mark" aria-hidden="true">{ok ? '✓' : it.optional ? '·' : '✕'}</span>
              <span className="ing-label">{label}{it.optional && <em> {t("(optional)")}</em>}</span>
              <span className="qty">{tText(it.qty)}{kcal >= 1 && <span className="line-kcal">{t('≈ {kcal} kcal', { kcal })}</span>}</span>
            </li>
          );
        })}
      </ul>
      {missing.length > 0 && (
        <button className="btn ghost" onClick={() => { addToShopping(missing.map(it => it.options[0])); notify(t("Added {count} item(s) to your shopping list", { count: missing.length })); }}>
          {t('+ Add {count} missing to shopping list', { count: missing.length })}
        </button>
      )}

      <h3 className="section-title">{t("Steps")}</h3>
      <ol className="step-list">
        {recipe.steps.map((s, i) => (
          <li key={i}>{tText(s.text)}{s.minutes && <span className="pill">⏱ {t('{time} min', { time: s.minutes })}</span>}{s.whistles && <span className="pill">{t('{n} whistles', { n: s.whistles })}</span>}</li>
        ))}
      </ol>

      <div className="row pin-row">
        <span className="muted small">{t("Family tradition?")}</span>
        <select aria-label={t("Day of the week")} value={weekday} onChange={e => setWeekday(Number(e.target.value))}>
          {WEEKDAYS.map((d, i) => <option key={d} value={i}>{t('Every {day}', { day: dayName(i) })}</option>)}
        </select>
        <button className="btn sm" onClick={() => {
          if (!pins.some(p => p.recipeId === recipe.id && p.weekday === weekday)) setPins([...pins, { recipeId: recipe.id, weekday, slot: recipe.meal.includes('lunch') ? 'lunch' : recipe.meal[0] }]);
          notify(t("{name} is now your {value} favourite", { name: recipe.name, value: dayName(weekday) }));
        }}>{t("⭐ Pin")}</button>
      </div>
      </div>
      </div>

      <div className="sticky-cta">
        <button className="btn primary big" onClick={() => go('cook/' + recipe.id)}>{t('Start cooking')}</button>
      </div>
    </div>
  );
}
