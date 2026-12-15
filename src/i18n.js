// The app in English, Hindi, Telugu, Tamil, and any other language whose words file has been added (build.mjs finds them).
//
// Every word on screen goes through t('English words', {name: value}). For Hindi, Telugu or Tamil, the words come from
// kitchen/locales/<lang>.json (the same files the server uses), fetched once and then kept on the device for offline use.
// Recipe text has its own keys there: 'r:<recipe id>' (the dish's name), 'r:<recipe id>:<step number>' and 'i:<ingredient id>'.
// Anything without a translation yet (a dish an admin just added, say) shows in English.
import { createElement } from 'react';

const NATIVE = { hi: 'हिन्दी', te: 'తెలుగు', ta: 'தமிழ்', kn: 'ಕನ್ನಡ', ml: 'മലയാളം', mr: 'मराठी', bn: 'বাংলা', gu: 'ગુજરાતી' };
const WRITTEN = typeof __LANGS__ !== 'undefined' ? __LANGS__ : ['hi', 'te', 'ta']; // set by build.mjs: the words files there are
export const LANGS = [['en', 'English'], ...WRITTEN.filter(code => NATIVE[code]).map(code => [code, NATIVE[code]])];
// Cook mode can read a recipe aloud in more languages than the app is written in. In these, the steps come from the AI
// (kitchen/api.py cook_steps), and the phone's own voice for the language speaks them. Keep in step with kitchen/i18n.py VOICE_LANGS.
export const VOICE_LANGS = [...LANGS, ...[...Object.entries(NATIVE), ['pa', 'ਪੰਜਾਬੀ'], ['or', 'ଓଡ଼ିଆ'], ['ur', 'اردو']]
  .filter(([code]) => !LANGS.some(([id]) => id === code))];
/** Does the app have its own words for this language (English, Hindi, Telugu, Tamil, and any added)? */
export const hasWords = code => known(code);
const BUILD = typeof __BUILD__ !== 'undefined' ? __BUILD__ : 'dev'; // set by build.mjs: new words with every new version
const known = code => LANGS.some(([id]) => id === code);
const saveKey = code => `ballava.words.${code}`;

let lang = 'en';
let words = {};

function saved(code) {
  try { return JSON.parse(localStorage.getItem(saveKey(code)) || 'null'); } catch { return null; }
}

/** Use a language straight away, with the words already on this device (if any). Cheap: call it on every render. */
export function useLanguage(next) {
  const code = known(next) ? next : 'en';
  if (code === lang) return false;
  lang = code;
  words = code === 'en' ? {} : saved(code)?.words || {};
  try { document.documentElement.lang = code; } catch { /* not in a browser */ }
  return true;
}

/** Fetch this language's words if this device doesn't have the current ones. Resolves true when they changed. */
export async function loadLanguage(code) {
  if (!known(code) || code === 'en' || saved(code)?.build === BUILD) return false;
  try {
    const res = await fetch(`locales/${code}.json?v=${BUILD}`);
    if (!res.ok) return false;
    const fresh = await res.json();
    try { localStorage.setItem(saveKey(code), JSON.stringify({ build: BUILD, words: fresh })); } catch { /* storage full: use them anyway */ }
    if (lang === code) words = fresh;
    return lang === code;
  } catch {
    return false; // offline: keep what we have
  }
}

export const currentLang = () => lang;

/** The words in the app's language. {name} in them is filled in from `params`. */
export function t(text, params) {
  let out = (lang !== 'en' && words[text]) || text;
  if (params) out = out.replace(/\{(\w+)\}/g, (m, k) => (params[k] ?? m));
  return out;
}

/** A t() for another language than the app's (the cook's menu page): its words if this device has them (loadLanguage
 * fetches them), else English. */
export function translatorFor(code) {
  const dict = !known(code) || code === 'en' ? {} : code === lang ? words : saved(code)?.words || {};
  return (text, params) => {
    let out = dict[text] || text;
    if (params) out = out.replace(/\{(\w+)\}/g, (m, k) => (params[k] ?? m));
    return out;
  };
}

/** Like t(), for words with bold parts: '<b>{dish}</b> added the most calories'. Gives text and <b> elements. */
export function tb(text, params) {
  return t(text, params).split(/(<b>.*?<\/b>)/g).filter(Boolean)
    .map((part, i) => (part.startsWith('<b>') ? createElement('b', { key: i }, part.slice(3, -4)) : part));
}

// Days and months: the browser's own names in the app's language. English stays exactly as before ('Sat 5 Dec').
const LOCALES = { hi: 'hi-IN', te: 'te-IN', ta: 'ta-IN', kn: 'kn-IN', ml: 'ml-IN', mr: 'mr-IN', bn: 'bn-IN', gu: 'gu-IN' };
const SHORT_DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const LONG_DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
/** 0 is Sunday. */
export function dayName(index, style = 'short') {
  if (lang === 'en') return (style === 'long' ? LONG_DAYS : SHORT_DAYS)[index];
  return new Date(2024, 0, 7 + index).toLocaleDateString(LOCALES[lang], { weekday: style });
}
/** 0 is January. */
export const monthName = (index, style = 'long') => new Date(2024, index, 1).toLocaleString(lang === 'en' ? 'en' : LOCALES[lang], { month: style });

// Recipe-book text in the app's language, when it has been translated (the built-in dishes); otherwise as written.
export const tRecipeName = (id, english) => (lang !== 'en' && words[`r:${id}`]) || english;
export const tIngredient = (id, english) => (lang !== 'en' && words[`i:${id}`]) || english;
/** Recipe and Bachao text (a step, a note, an amount like "1 cup, chopped", a fix), keyed by its English text:
 * when an admin edits the English, the old translation stops matching and the new English shows instead. */
export const tText = english => (lang !== 'en' && english && words[english]) || english;
/** A dish's name in the app's language, for {id, name} the server sends back. */
export const dishName = r => (r ? tRecipeName(r.id, r.name) : '');
