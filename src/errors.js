// 🧯 When something breaks in the app's screens, tell the server (POST /api/report-error, kitchen/errors.py), which writes it
// to its log and, when it's set up, passes it on to Sentry so whoever runs Ballava hears about it.
// Only what went wrong and where: the error's message and where in the code, and which screen (the address without
// anything after ? and nothing but the screen's name after #). Never what was on the screen or typed.
import { api } from './lib.js';

const BUILD = typeof __BUILD__ !== 'undefined' ? __BUILD__ : 'dev';
const MOST = 5; // per visit, so a loop of errors doesn't flood the server
const sent = new Set();

/** '#/recipe/dal_tadka?x=1' -> '#/recipe' : the screen, not what's in it. */
const screen = () => {
  const route = (location.hash.match(/^#\/[a-z-]+/i) || [''])[0];
  return location.pathname + route;
};

// Only errors from Ballava's own code: not from browser add-ons or other sites' scripts.
const ours = file => !file || file.startsWith(location.origin);

function report(message, stack) {
  const text = String(message || '').slice(0, 300);
  if (!text || sent.size >= MOST || sent.has(text) || /ResizeObserver loop|Script error\.?$/.test(text)) return;
  sent.add(text);
  api('report-error', { message: text, stack: String(stack || '').slice(0, 3000), where: screen(), version: BUILD }).catch(() => {});
}

export function installErrorReports() {
  if (typeof window === 'undefined' || navigator.webdriver) return; // browser tests check for errors themselves
  window.addEventListener('error', e => { if (ours(e.filename)) report(e.message, e.error?.stack || `${e.filename}:${e.lineno}:${e.colno}`); });
  window.addEventListener('unhandledrejection', e => {
    const err = e.reason;
    if (err?.status) return; // an answer from our own server (offline, signed out...): the screens already say so
    report(err?.message || String(err), err?.stack);
  });
}
