// The recipe book and ingredient list, as sent by the Python server (GET /api/catalog).
// Kept on the phone so recipes, cook mode and the kitchen list still work offline.
// Only small display helpers live here. All the real thinking happens in Python (kitchen/engine.py, kitchen/planner.py).
import { currentSpace } from './account.js';
import { t, currentLang, tRecipeName, tIngredient } from './i18n.js';

const EMPTY = { recipes: [], hidden: [], ingredients: [], categories: [], kits: [], assumed: ['salt', 'oil', 'water'], rescues: [],
  announcements: [], festivals: [], goals: [], ageGroups: [], photos: {}, builtInPhotos: {} };

// `raw` is the catalog as the server sent it (in English, and what's kept on the device); `current` is what the screens
// show, with the dishes' names in the app's language.
let raw = load();
let current = relabelled(raw);
let byId = index(current);

function load() {
  try { return { ...EMPTY, ...JSON.parse(localStorage.getItem('ballava.catalog') || '{}') }; } catch { return { ...EMPTY }; }
}

function index(c) {
  return {
    ingredients: Object.fromEntries(c.ingredients.map(i => [i.id, i])),
    recipes: Object.fromEntries(c.recipes.map(r => [r.id, r])),
  };
}

function relabelled(c) {
  return currentLang() === 'en' ? c : { ...c, recipes: c.recipes.map(r => ({ ...r, name: tRecipeName(r.id, r.name) })) };
}

export function setCatalog(c) {
  raw = { ...EMPTY, ...c };
  current = relabelled(raw);
  byId = index(current);
  try { localStorage.setItem('ballava.catalog', JSON.stringify(raw)); } catch { /* storage full: keep in memory */ }
}

/** After the app's language changes: the dishes' names in the new language. */
export function relabel() {
  current = relabelled(raw);
  byId = index(current);
}

export const getCatalog = () => current;
export const hasCatalog = () => current.recipes.length > 0;
export const ingredient = id => byId.ingredients[id];
// Items of the family's own (not in Ballava's list yet, like 'pak_choi') show their name: 'Pak choi'.
const pretty = id => { const s = String(id).replace(/_/g, ' '); return s.charAt(0).toUpperCase() + s.slice(1); };
export const ingName = id => tIngredient(id, byId.ingredients[id]?.name || pretty(id));
export const isOwnItem = id => !byId.ingredients[id];
// What to say about items added to the kitchen that aren't in Ballava's list (no full stop at the end). A signed-in
// family's kitchen is saved to their account, and the server asks the admins to add them (kitchen/missing.py).
export function newToBallava(ids) {
  const items = ids.map(ingName).join(', ');
  const many = ids.length > 1;
  const said = many ? t("{items} are new to Ballava, so recipes don't count them yet", { items }) : t("{items} is new to Ballava, so recipes don't count it yet", { items });
  return currentSpace() ? `${said}. ${many ? t("We'll ask the Ballava team to add them") : t("We'll ask the Ballava team to add it")}` : said;
}
export const recipeById = id => byId.recipes[id];

// ---- Dish photos (kitchen/photos.py): a photo an admin uploaded, or else the dish's built-in photo. The catalog says which
// dishes have which, with a version, so each picture is downloaded once and kept.
export function photoUrl(id, size = 'small') {
  if (!id) return null;
  const mine = current.photos?.[id], builtIn = current.builtInPhotos?.[id];
  return mine ? `photos/${encodeURIComponent(id)}-${size}.webp?v=${mine}`
    : builtIn ? `dishes/${encodeURIComponent(id)}-${size}.webp?v=${builtIn}` : null;
}
// Until a dish has a photo, it gets a tile with a fitting emoji and colour, so every dish has a picture.
const LOOKS = [
  [/kheer|halwa|sheera|payasam|ladoo|laddu|barfi|jamun|jalebi|dessert|sweets?\b(?! ?(potato|corn))/, '🍮', 'rose'],
  [/lassi|milkshake|smoothie|shake|chai|\btea\b|coffee|juice/, '🥤', 'mint'],
  [/sweet potato/, '🍠', 'saffron'],
  [/salad|kachumber|sprouts|chaat|usal|sweet corn/, '🥗', 'leaf'],
  [/egg|omelette|anda/, '🍳', 'sun'],
  [/chicken|mutton|keema|murgh|lamb/, '🍗', 'chilli'],
  [/fish|prawn|crab|meen/, '🐟', 'sea'],
  [/noodle|hakka|chowmein/, '🍜', 'saffron'],
  [/pasta|macaroni/, '🍝', 'saffron'],
  [/biryani|pulao|pulav|rice|khichdi|pongal|bath\b|bhath|pulihora/, '🍚', 'gold'],
  [/dosa|uttapam|chilla|cheela|thepla|paratha|roti|bhakri|naan|puri|kulcha|phulka/, '🫓', 'wheat'],
  [/idli|dhokla/, '🍥', 'cream'],
  [/raita|kadhi|curd bowl/, '🥣', 'cream'],
  [/soup|rasam|charu|shorba/, '🍲', 'saffron'],
  [/sandwich|toast|bread/, '🥪', 'wheat'],
  [/chutney|pickle/, '🫙', 'leaf'],
  [/makhana|roasted|tikki|cutlet|vada|pakora|bonda|samosa/, '🧆', 'wheat'],
  [/porridge|oats|upma|poha|semiya/, '🥣', 'wheat'],
  [/dal|pappu|sambar|amti|dhokli|kuzhambu|kootu/, '🥘', 'gold'],
  [/paneer/, '🧀', 'cream'],
];
// The colour follows the main ingredient, so tomato rice and lemon rice don't look alike.
const TONES = [[/tomato|tamatar|rasam|tikka|kuzhambu/, 'chilli'], [/lemon|nimbu|pulihora/, 'sun'], [/curd|dahi|coconut|thayir|milk/, 'cream'],
  [/palak|spinach|methi|matar|peas|beans|veg|vegetable|keerai|sprouts|bhindi|pudina|mint/, 'leaf'], [/jeera|bajra|jowar|ragi|atta/, 'wheat']];
export function dishLook(recipe) {
  const text = `${recipe?.id || ''} ${recipe?.name || ''}`.toLowerCase().replace(/_/g, ' ');
  const hit = LOOKS.find(([re]) => re.test(text)) || [null, '🍛', 'saffron'];
  const tone = TONES.find(([re]) => re.test(text));
  return { emoji: hit[1], tone: tone ? tone[1] : hit[2] };
}

// ---- Dates, as the family sees them (the server is told our time zone).
export const DAY = 86400000;
export const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
export const SLOTS = ['breakfast', 'lunch', 'dinner'];
export const SLOT_LABEL = { breakfast: 'Breakfast', lunch: 'Lunch', dinner: 'Dinner', snack: 'Snack' };

export function dayKey(t = Date.now()) {
  const d = new Date(t);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}
export function addDays(key, n) {
  const d = new Date(key + 'T12:00:00');
  d.setDate(d.getDate() + n);
  return dayKey(d.getTime());
}
export function slotNow(t = Date.now()) {
  const h = new Date(t).getHours();
  return h < 11 ? 'breakfast' : h < 16 ? 'lunch' : 'dinner';
}

// ---- Freshness labels for the kitchen list.
export function defaultExpiry(id, now = Date.now()) {
  const d = ingredient(id)?.shelfDays;
  return d ? now + d * DAY : null;
}
export function daysLeft(item, now = Date.now()) {
  return item.expiresAt ? Math.ceil((item.expiresAt - now) / DAY) : null;
}
export function useSoon(pantry, now = Date.now(), within = 2) {
  return pantry.filter(p => { const d = daysLeft(p, now); return d !== null && d <= within; }).sort((a, b) => a.expiresAt - b.expiresAt);
}

export const shoppingText = ids => t('Ballava shopping list:') + '\n' + ids.map(id => `- ${ingName(id)}`).join('\n');

// What a dish needs that isn't in the kitchen (required items only; salt, oil and water are assumed).
export function missingFor(recipe, pantry) {
  if (!recipe) return [];
  const have = new Set([...pantry.map(p => p.id), ...current.assumed]);
  return recipe.ingredients.filter(it => !it.optional && !it.options.some(id => have.has(id)));
}
export const lineName = it => it.custom || it.options.map(ingName).join(t(' or '));

// The first meal of the day a dish suits, for "plan it for tomorrow".
export const slotFor = recipe => SLOTS.find(s => recipe?.meal?.includes(s)) || 'dinner';
