// Real photos for dishes that aren't in the recipe book ('Bhel Puri' from Chef's AI, a Recipe Studio idea, a family's own dish).
// The server finds a freely licensed photo by the dish's name and serves it itself (kitchen/webphotos.py). This phone remembers
// the answer, so each dish is asked about once: a found photo for 60 days, "none found" for 3 (someone may add one).
import { useEffect, useState } from 'react';
import { api } from './lib.js';

const STORE = 'ballava.webPhotos';
const DAY = 86400000;
const asking = new Map(); // dish -> the answer on its way
let saved = null;

const keyOf = name => String(name || '').toLowerCase().replace(/\s+/g, ' ').trim();
const fresh = hit => !!hit && Date.now() - hit.at < (hit.photo ? 60 : 3) * DAY;

function all() {
  if (!saved) { try { saved = JSON.parse(localStorage.getItem(STORE) || '{}') || {}; } catch { saved = {}; } }
  return saved;
}

function remember(key, photo) {
  const kept = all();
  kept[key] = { photo, at: Date.now() };
  const keys = Object.keys(kept);
  keys.slice(0, Math.max(0, keys.length - 300)).forEach(k => delete kept[k]); // the 300 newest are plenty
  try { localStorage.setItem(STORE, JSON.stringify(kept)); } catch { /* full or private mode: just ask again next time */ }
}

/** What this phone already knows: the photo, null (none found), or undefined (not asked yet). */
export function knownWebPhoto(name) {
  const hit = all()[keyOf(name)];
  return fresh(hit) ? hit.photo : undefined;
}

/** { small, large, credit } for a dish, or null. Offline, or when the server says "later", it isn't remembered. */
export function findWebPhoto(name, alt = '') {
  const key = keyOf(name);
  if (!key) return Promise.resolve(null);
  const known = knownWebPhoto(key);
  if (known !== undefined) return Promise.resolve(known);
  if (!asking.has(key)) {
    asking.set(key, api('dish/photo', { name, alt })
      .then(r => { if (!r.later) remember(key, r.photo || null); return r.photo || null; })
      .catch(() => null)
      .finally(() => setTimeout(() => asking.delete(key), 60000)));
  }
  return asking.get(key);
}

/** The photo found for a recipe that has none of its own (pass null when it has one). */
export function useWebPhoto(recipe) {
  const name = recipe?.name || '', alt = recipe?.alt || '';
  const [photo, setPhoto] = useState(() => (name ? knownWebPhoto(name) ?? null : null));
  useEffect(() => {
    if (!name) { setPhoto(null); return undefined; }
    let live = true;
    findWebPhoto(name, alt).then(p => { if (live) setPhoto(p); });
    return () => { live = false; };
  }, [name, alt]);
  return name ? photo : null;
}
