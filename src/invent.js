// One full recipe from the AI (kitchen/api.py -> ai_invent) for a dish name or a wish, made for the family: their diets,
// allergies, who is fasting. Then it opens. Used by Recipe Studio and by the dish ideas for a new ingredient (CookWith.jsx).
import { api, go } from './lib.js';
import { ingName } from './ui.jsx';
import { dayKey } from './catalog.js';
import { isFasting } from './fasting.jsx';
import { t } from './i18n.js';

export async function inventDish({ pantry, members, fasts, setAiRecipes, notify }, wish = '', meal = '') {
  const data = await api('ai/invent', {
    pantry: pantry.map(p => ingName(p.id)),
    household: members.map(m => ({ diet: m.diet, jain: m.jain, noOnionGarlic: m.noOnionGarlic, diabetic: m.diabetic, fasting: isFasting(fasts?.[dayKey()], m.name), allergies: m.allergies, spice: m.spice, age: m.age, goals: m.goals })),
    wish, meal, fasting: !!fasts?.[dayKey()]?.all,
  });
  const recipe = data.recipe; // already checked and cleaned by Python (engine.normalize_ai_recipe)
  if (data.fromBook) {
    notify(t("{name} is already in your recipe book. Here it is!", { name: recipe.name }));
  } else {
    setAiRecipes(r => ({ ...r, [recipe.id]: recipe }));
    if (data.warning) notify(t("Here's {name}, as you asked. Please note: {warning}.", { name: recipe.name, warning: data.warning }));
  }
  go('recipe/' + recipe.id);
  return recipe;
}
