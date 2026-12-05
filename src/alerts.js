// 🔔 Phone alerts (Settings -> Phone alerts). The server writes and sends the daily alert (kitchen/reminders.py) and
// encrypts it for this phone only (kitchen/push.py); public/sw.js shows it. This file asks the browser for permission and a
// push address, and gives that to the server.
import { api } from './lib.js';
import { t } from './i18n.js';

const supported = () => typeof window !== 'undefined' && 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window;
const standalone = () => window.navigator.standalone === true || window.matchMedia?.('(display-mode: standalone)').matches;
// iPhones and iPads only give alerts to an app opened from the Home Screen.
const isIos = () => /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);

function keyBytes(b64) {
  const text = atob(b64.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (b64.length % 4)) % 4));
  return Uint8Array.from(text, c => c.charCodeAt(0));
}

async function current() {
  try {
    const reg = await navigator.serviceWorker?.getRegistration();
    return (reg && (await reg.pushManager.getSubscription())) || null;
  } catch { return null; }
}

/** 'on' | 'off' | 'blocked' | 'homescreen' (iPhone: add to Home Screen first) | 'unsupported' */
export async function alertsState() {
  if (isIos() && !standalone()) return 'homescreen';
  if (!supported()) return 'unsupported';
  if (Notification.permission === 'denied') return 'blocked';
  return (await current()) ? 'on' : 'off';
}

/** Ask permission, sign this phone up, and tell the server (which sends a first alert, so you see it works). */
export async function turnOn(lang) {
  const { key } = await api('push/key');
  if (!key) throw new Error(t("Phone alerts aren't set up on this server."));
  if ((await Notification.requestPermission()) !== 'granted') throw new Error(t("Allow notifications for Ballava in your browser's settings, then try again."));
  const reg = await navigator.serviceWorker.getRegistration();
  if (!reg) throw new Error(t("Alerts need Ballava opened from its https address. Open it there and try again."));
  const sub = (await reg.pushManager.getSubscription()) || (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key) }));
  return api('push/subscribe', { subscription: sub.toJSON(), lang, tz: new Date().getTimezoneOffset() });
}

/** No more alerts on this phone. */
export async function turnOff() {
  const sub = await current();
  if (!sub) return;
  try { await api('push/unsubscribe', { endpoint: sub.endpoint }); } finally { await sub.unsubscribe().catch(() => {}); }
}

/** When the app opens: keep the server's copy of this phone's language and time zone up to date (no alert is sent). */
export async function refreshAlerts(lang) {
  const sub = await current();
  if (sub) await api('push/subscribe', { subscription: sub.toJSON(), lang, tz: new Date().getTimezoneOffset(), quiet: true }).catch(() => {});
}

/** Signing out: this phone's push address, so the server can stop alerts for that account. */
export async function pushEndpoint() {
  return (await current())?.endpoint;
}

/** After signing out, if the alerts were that account's: forget them on this phone too. */
export async function forgetAlerts() {
  await (await current())?.unsubscribe().catch(() => {});
}
