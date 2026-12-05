// 📉 What's running low, and food to use before it goes off. Python works both out (kitchen/groceries.py -> stock, use_up):
// how much of each staple was bought (the shopping list's amount, or a usual pack), what the meals since used (the food
// diary, or else the plan), and what the plan needs next. They're estimates, so the screens say "about", and "Still have
// enough" puts a staple right when Ballava is wrong.
import React from 'react';
import { daysLeft } from './catalog.js';
import { useBrain, go } from './lib.js';
import { t } from './i18n.js';
import { ingName, expiryLabel } from './ui.jsx';

/** { data: { items: {id: {left, bought, daysLeft, low, leftText, note}}, low: [...], useUp: [...] }, loading } */
export function useStock(ctx, enabled = true) {
  const { pantry, members, history, aiRecipes, savedDishes, plan, shopping } = ctx;
  return useBrain('stock', { pantry, members, history, aiRecipes, savedDishes, plan, shopping: shopping.map(s => s.id) }, enabled && pantry.length > 0);
}

/** "Bought more" or "Ballava is wrong, there's plenty": the staple is counted again from today, as a full pack. */
export function refill(setPantry, id) {
  setPantry(p => p.map(x => (x.id === id ? { ...x, stockFrom: Date.now(), amount: undefined } : x)));
}

/** The Dashboard card: staples that won't last the week, with what to buy. */
export function RunningLowCard({ ctx, stock }) {
  const { addToShopping, setPantry, notify } = ctx;
  const low = stock?.low || [];
  if (!low.length) return null;
  const add = rows => {
    addToShopping(rows.map(r => ({ id: r.id, amount: r.buy, grams: r.buyGrams })));
    notify(rows.length === 1 ? t("Added {item} to your shopping list", { item: ingName(rows[0].id) }) : t("Added {count} item(s) to your shopping list", { count: rows.length }));
  };
  const enough = id => { refill(setPantry, id); notify(t("Got it. Ballava counts {item} from today.", { item: ingName(id) })); };
  return (
    <section className="card low-card">
      <h3>{t("📉 Running low")}</h3>
      {low.slice(0, 5).map(r => (
        <div key={r.id} className="low-row">
          <span className="low-what"><b>{ingName(r.id)}</b><small className="muted">{r.leftText}{r.note ? ` · ${r.note}` : ''}</small></span>
          <button className="btn sm" onClick={() => add([r])} aria-label={t("Add {item} to the shopping list", { item: ingName(r.id) })}>{t("+ List")}</button>
          <button className="btn sm ghost" onClick={() => enough(r.id)} aria-label={t("Still have enough {item}", { item: ingName(r.id) })}>{t("Still have enough")}</button>
        </div>
      ))}
      {low.length > 1 && <button className="btn link sm" onClick={() => add(low)}>{t("+ Add all {count} to the shopping list", { count: low.length })}</button>}
      <p className="muted small">{t("Worked out from what you bought and the meals since.")}</p>
    </section>
  );
}

/** One "use it soon" line's dish: already in today's or tomorrow's plan, or one to try. */
function DishIdea({ idea }) {
  if (!idea?.dish) return null;
  const text = !idea.planned ? t("Try {dish} →", { dish: idea.dish.name })
    : idea.planned.day === 'today' ? t("In today's plan: {dish}", { dish: idea.dish.name }) : t("In tomorrow's plan: {dish}", { dish: idea.dish.name });
  return <button className="btn link sm use-dish" onClick={() => go('recipe/' + idea.dish.id)}>{text}</button>;
}

/** The Dashboard's "Use these soon" rows, each with a dish that uses it up. */
export function UseSoonRows({ soon, stock }) {
  const ideas = Object.fromEntries((stock?.useUp || []).map(x => [x.id, x]));
  return soon.slice(0, 5).map(p => (
    <div key={p.id} className="use-row">
      <div className="row between"><span>{ingName(p.id)}</span><span className={'p-exp ' + expiryLabel(daysLeft(p)).cls}>{expiryLabel(daysLeft(p)).text}</span></div>
      <DishIdea idea={ideas[p.id]} />
    </div>
  ));
}
