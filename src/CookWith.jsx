// 🍳 What to cook with what was just put in the kitchen: recipe-book dishes made with it (from Python: learn.dishes_with),
// and for a new ingredient no recipe uses yet, dishes the AI suggested when it added it, turned into a full recipe with a tap.
import React, { useState } from 'react';
import { go } from './lib.js';
import { recipeById, ingName } from './catalog.js';
import { inventDish } from './invent.js';
import { t } from './i18n.js';

function choices({ dishes = [], learned = [] }, ai) {
  const book = dishes.map(d => ({ ...d, recipe: recipeById(d.id) })).filter(d => d.recipe);
  const ideas = ai ? learned.filter(i => !book.some(d => d.uses.includes(i.id))).flatMap(i => i.dishIdeas || []).slice(0, 4) : [];
  return { book, ideas };
}

/** Is there anything to show for this result ({dishes, learned} from ai/scan or parse)? */
export function hasCookWith(result, ai) {
  const { book, ideas } = choices(result || {}, ai);
  return book.length + ideas.length > 0;
}

export default function CookWith({ dishes, learned, ctx }) {
  const [busy, setBusy] = useState('');
  const { book, ideas } = choices({ dishes, learned }, ctx.aiStatus?.ai);
  if (!book.length && !ideas.length) return null;

  async function make(name) {
    setBusy(name);
    try { await inventDish(ctx, name); } catch (e) { ctx.notify(e.message); }
    setBusy('');
  }

  return (
    <div className="cook-with">
      <h4>{t("🍳 Cook with it")}</h4>
      <div className="chips wrap">
        {book.map(d => (
          <button key={d.id} className="chip dish-chip" onClick={() => go('recipe/' + d.id)}>
            {d.recipe.name}{d.missing.length ? <span className="muted"> · {t("Need {items}", { items: d.missing.map(ingName).join(', ') })}</span> : null}
          </button>
        ))}
        {ideas.map(name => (
          <button key={name} className="chip dish-chip" disabled={!!busy} onClick={() => make(name)}>
            {busy === name ? t("Cooking up your recipe…") : `✨ ${name}`}
          </button>
        ))}
      </div>
    </div>
  );
}
