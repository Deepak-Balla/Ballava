// Keeps family data in step between this device and the server.
// The app always reads and writes this device first, so it works offline.
// When signed in, changes are sent up in the background and other people's changes come down.
// Each account's data is kept apart on the device (src/account.js), so several accounts can be used in different tabs.
import { useEffect, useRef, useState } from 'react';
import { api } from './lib.js';
import { storeKey, setSpace, currentSpace, spaceFor, tabAccount } from './account.js';

const KEYS = ['pantry', 'members', 'shopping', 'history', 'aiRecipes', 'filters', 'plan', 'pins', 'prefs', 'savedDishes', 'occasions', 'spending'];
// The plain names that are a person's data (a guest's, or from before accounts were kept apart). Other plain names
// (the recipe book, the voting id...) belong to the device.
const PERSONAL = /^ballava\.(pantry|members|shopping|history|aiRecipes|filters|plan|pins|prefs|savedDishes|occasions|spending|_versions|_dirty|chats|chat|brain\..+)$/;
const ACCOUNT_DATA = /^ballava\.a\d+\./;

const copy = v => (v === undefined ? v : JSON.parse(JSON.stringify(v)));
const read = (key, fallback) => {
  try { const raw = localStorage.getItem(storeKey(key)); return raw ? JSON.parse(raw) : copy(fallback); } catch { return copy(fallback); }
};
const write = (key, value) => {
  try { localStorage.setItem(storeKey(key), JSON.stringify(value)); } catch { /* private mode: keep in memory */ }
};
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const isEmpty = v => v == null || (Array.isArray(v) ? v.length === 0 : typeof v === 'object' && Object.keys(v).length === 0);

// Before accounts were kept apart, the signed-in account's data used the plain names, and 'ballava._user' said whose it
// was. Move it to that account's own place, once, before anything reads it.
(function moveOldData() {
  try {
    const owner = JSON.parse(localStorage.getItem('ballava._user') || 'null')?.id;
    if (owner == null) return;
    const to = 'ballava.' + spaceFor(owner);
    for (const k of Object.keys(localStorage)) {
      if (!PERSONAL.test(k)) continue;
      if (localStorage.getItem(to + k.slice(8)) == null) localStorage.setItem(to + k.slice(8), localStorage.getItem(k));
      localStorage.removeItem(k);
    }
    localStorage.setItem(to + '_me', localStorage.getItem('ballava._user'));
    localStorage.removeItem('ballava._user');
    if (!currentSpace() && (!tabAccount() || tabAccount() === String(owner))) setSpace(owner);
  } catch { /* nothing stored */ }
}());

const hooks = new Map();
// `gen` goes up when the tab switches account, so an answer still on its way for the old account is ignored.
const sync = { signedIn: false, versions: read('_versions', {}), dirty: new Set(read('_dirty', [])), timer: null, pushing: false, ticker: null, onLost: null, gen: 0 };
const saveMeta = () => { write('_versions', sync.versions); write('_dirty', [...sync.dirty]); };

const ID_OF = {
  pantry: x => x.id, shopping: x => x.id, members: x => x.name,
  history: x => x.id || `${x.at}:${x.name}`, pins: x => `${x.recipeId}:${x.weekday}`, savedDishes: x => x.id, occasions: x => x.id, spending: x => x.id,
};

// When two people changed the same thing, keep both sides. This device wins on the same item.
export function mergeValues(key, local, remote) {
  if (remote == null) return local;
  if (local == null) return remote;
  const idOf = ID_OF[key];
  if (idOf) {
    const out = new Map(remote.map(x => [idOf(x), x]));
    for (const x of local) out.set(idOf(x), x);
    return [...out.values()];
  }
  return { ...remote, ...local };
}

function apply(key, value) {
  const hook = hooks.get(key);
  if (hook && !same(hook.get(), value)) hook.set(value);
}

function schedule(ms = 700) {
  if (!sync.signedIn) return;
  clearTimeout(sync.timer);
  sync.timer = setTimeout(push, ms);
}

function markDirty(key) {
  if (!sync.signedIn) return;
  sync.dirty.add(key);
  saveMeta();
  schedule();
}

// Like useState, but saved on this device and shared with the family.
export function useSynced(key, initial) {
  const [value, setValue] = useState(() => read(key, initial));
  const latest = useRef(value);
  latest.current = value;
  const skipNext = useRef(true);
  useEffect(() => {
    hooks.set(key, { initial, get: () => latest.current, set: v => { skipNext.current = true; latest.current = v; setValue(v); } });
    return () => hooks.delete(key);
  }, [key]);
  useEffect(() => {
    write(key, value);
    if (skipNext.current) { skipNext.current = false; return; }
    markDirty(key);
  }, [key, value]);
  return [value, setValue];
}

async function push() {
  if (!sync.signedIn || sync.pushing || !navigator.onLine) return;
  sync.pushing = true;
  const gen = sync.gen;
  try {
    for (const key of [...sync.dirty]) {
      const value = hooks.get(key)?.get();
      if (value === undefined) continue;
      try {
        const { version } = await api('state', { key, value, baseVersion: sync.versions[key] || 0 });
        if (gen !== sync.gen) return; // this tab switched account meanwhile
        sync.versions[key] = version;
        if (same(hooks.get(key)?.get(), value)) sync.dirty.delete(key);
      } catch (e) {
        if (gen !== sync.gen) return;
        if (e.status === 409) {
          sync.versions[key] = e.data.version;
          apply(key, mergeValues(key, hooks.get(key)?.get(), e.data.value));
        } else if (e.status === 401) {
          sync.onLost?.();
          return;
        } else break; // offline or server trouble: the next tick tries again
      }
    }
    saveMeta();
  } finally {
    sync.pushing = false;
    if (sync.dirty.size && sync.signedIn) sync.timer = setTimeout(push, 2500);
  }
}

async function pull(merge = false) {
  if (!sync.signedIn) return;
  const gen = sync.gen;
  const { items } = await api('state');
  if (gen !== sync.gen) return; // this tab switched account meanwhile
  for (const key of KEYS) {
    const remote = items[key];
    const local = hooks.get(key)?.get();
    if (merge) {
      if (!remote) { if (!isEmpty(local)) sync.dirty.add(key); continue; }
      sync.versions[key] = remote.version;
      const merged = mergeValues(key, local, remote.value);
      apply(key, merged);
      if (!same(merged, remote.value)) sync.dirty.add(key);
    } else if (remote && remote.version !== sync.versions[key] && !sync.dirty.has(key)) {
      sync.versions[key] = remote.version;
      apply(key, remote.value);
    }
  }
  saveMeta();
  if (sync.dirty.size) schedule(100);
}

const refresh = () => { pull().catch(() => {}); push(); };

// merge = true when this device's data should be added to the family's (first sign-in, joining a family).
export async function startSync({ merge = false, onLost } = {}) {
  sync.signedIn = true;
  sync.onLost = onLost;
  if (!sync.ticker) {
    sync.ticker = setInterval(refresh, 20000);
    window.addEventListener('online', refresh);
    window.addEventListener('focus', refresh);
  }
  await pull(merge).catch(() => {});
  push();
}

export const syncNow = () => pull();

export function pendingChanges() { return sync.dirty.size; }

export function stopSync() {
  sync.signedIn = false;
  clearInterval(sync.ticker);
  clearTimeout(sync.timer);
  sync.ticker = null;
  window.removeEventListener('online', refresh);
  window.removeEventListener('focus', refresh);
}

// After joining another family: forget this device's version numbers, then merge.
export async function rejoin(onLost) {
  sync.versions = {};
  sync.dirty.clear();
  saveMeta();
  await startSync({ merge: true, onLost });
}

// What someone did on this device without an account. Taken away from the plain names, to bring into their account.
function takeGuestData() {
  const out = {};
  try {
    for (const key of [...KEYS, 'chats']) {
      const raw = localStorage.getItem('ballava.' + key);
      if (!raw) continue;
      const value = JSON.parse(raw);
      if (!isEmpty(value)) out[key] = value;
    }
    for (const k of Object.keys(localStorage)) if (PERSONAL.test(k)) localStorage.removeItem(k);
  } catch { /* nothing stored */ }
  return Object.keys(out).length ? out : null;
}

/**
 * Points this tab's family data at an account's own (or a guest's, with null), and loads what's kept for it on this
 * device. `bringGuest`: someone just signed in, so what they did here without an account comes along (startSync then
 * merges it with the family's data on the server). Another account's data never does.
 */
export function openStore(id, { bringGuest = false } = {}) {
  const guest = bringGuest && id ? takeGuestData() : null;
  if (spaceFor(id) === currentSpace() && !guest) { setSpace(id); return; }
  stopSync();
  sync.gen += 1;
  setSpace(id);
  if (guest?.chats && !localStorage.getItem(storeKey('chats'))) write('chats', guest.chats);
  sync.versions = read('_versions', {});
  sync.dirty = new Set(read('_dirty', []));
  for (const [key, hook] of hooks) {
    const mine = read(key, hook.initial);
    hook.set(guest?.[key] != null ? mergeValues(key, guest[key], mine) : mine);
  }
}

// Signing out removes that account's data from this device, because phones get shared. (`everyone`: every account's.)
export function wipeDevice({ everyone = false } = {}) {
  stopSync();
  try {
    const mine = storeKey('');
    for (const k of Object.keys(localStorage)) {
      const gone = everyone ? ACCOUNT_DATA.test(k) || k === 'ballava.last' : currentSpace() ? k.startsWith(mine) : PERSONAL.test(k);
      if (gone) localStorage.removeItem(k);
    }
  } catch { /* nothing stored */ }
}
