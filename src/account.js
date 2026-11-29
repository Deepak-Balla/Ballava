// Which family account this tab uses, and where that account's things are kept on this device.
//
// Several family accounts can be signed in on one browser at the same time (kitchen/accounts.py). Each tab keeps its
// own, like switching Google accounts: it's remembered in sessionStorage, which belongs to the tab. A new tab starts
// with whoever signed in last. Every request says which account it's for (lib.js -> api()).
//
// Each account's kitchen, family, plan, chats and saved answers are kept apart on the device ('ballava.a12.pantry'),
// so two accounts never see or mix each other's data. Without an account (a guest) they're plain ('ballava.pantry').
// Things that belong to the device, not a person (the recipe book, the voting id), stay plain too.

const TAB = 'ballava.account';
const LAST = 'ballava.last';
export const NONE = 'none'; // this tab is on the sign-in page: no account, even if some are signed in

const get = (store, k) => { try { return store.getItem(k) || ''; } catch { return ''; } };
const put = (store, k, v) => { try { if (v) store.setItem(k, v); else store.removeItem(k); } catch { /* private mode */ } };
const session = typeof sessionStorage !== 'undefined' ? sessionStorage : null;
const local = typeof localStorage !== 'undefined' ? localStorage : null;

let tab = session ? get(session, TAB) : '';
/** This tab's account id, NONE, or '' (not decided yet: the server uses whoever signed in last). */
export const tabAccount = () => tab;
export function pinAccount(id) {
  tab = id ? String(id) : '';
  if (session) put(session, TAB, tab);
}

export const spaceFor = id => (id && id !== NONE ? `a${id}.` : '');
// Until the server says who this is, use this tab's account, or the one used last on this device (for offline starts).
let space = spaceFor(tab || (local ? get(local, LAST) : ''));
export const currentSpace = () => space;
export function setSpace(id) {
  space = spaceFor(id);
  if (space && local) put(local, LAST, String(id));
}
/** Where `name` is kept on this device, for the account this tab uses. */
export const storeKey = name => `ballava.${space}${name}`;
