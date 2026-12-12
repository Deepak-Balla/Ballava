// Small browser helpers: saved state, voice, sound, sharing.
import { useEffect, useMemo, useState } from 'react';
import { flushSync } from 'react-dom';
import { tabAccount, pinAccount, storeKey } from './account.js';
import { currentLang, t } from './i18n.js';
import { busy, pageChange, scrollToY, withTransition } from './motion.js';

// Voices and speech recognition in the app's language (or another one: the cook's menu is read in the cook's, and Cook mode
// can read the steps in any of i18n.js VOICE_LANGS).
const LOCALES = { hi: 'hi-IN', te: 'te-IN', ta: 'ta-IN', kn: 'kn-IN', ml: 'ml-IN', mr: 'mr-IN', bn: 'bn-IN', gu: 'gu-IN', pa: 'pa-IN', or: 'or-IN', ur: 'ur-IN' };
export const speechLang = (code = currentLang()) => LOCALES[code] || 'en-IN';

// The phone's voice for a language ('hi-IN'), or null if it has none. Phones load their voices a moment after the page.
export function voiceFor(locale) {
  try {
    const voices = speechSynthesis.getVoices();
    const want = locale.toLowerCase(), base = want.split('-')[0];
    const tag = v => v.lang.replace('_', '-').toLowerCase();
    return voices.find(v => tag(v) === want) || voices.find(v => tag(v).split('-')[0] === base) || null;
  } catch { return null; }
}

// State that survives a page reload (saved in this browser only).
export function useStored(key, initial) {
  const [value, setValue] = useState(() => {
    try {
      const raw = localStorage.getItem('ballava.' + key);
      return raw ? JSON.parse(raw) : initial;
    } catch { return initial; }
  });
  useEffect(() => {
    try { localStorage.setItem('ballava.' + key, JSON.stringify(value)); } catch { /* private mode: keep in memory */ }
  }, [key, value]);
  return [value, setValue];
}

const address = () => location.hash.replace(/^#\/?/, '') || 'dashboard'; // the Dashboard is the first screen
export function useHashRoute() {
  const read = () => address().split('/');
  const [route, setRoute] = useState(read);
  useEffect(() => {
    try { history.scrollRestoration = 'manual'; } catch { /* an old browser */ }
    let at = address();
    // The new page slides in (src/motion.js). A new page starts at the top; going back returns to where you were.
    const on = () => {
      if (address() === at) return; // the same page ('#/' and '#/dashboard')
      const { way, y } = pageChange(at, address());
      at = address();
      withTransition(() => { flushSync(() => setRoute(read())); scrollToY(y); }, way);
    };
    window.addEventListener('hashchange', on);
    return () => window.removeEventListener('hashchange', on);
  }, []);
  return route;
}
export const go = path => { location.hash = '#/' + path; };

// ---- Voice input (speech to text). Works in Chrome / Edge / Android.
export const SpeechRec = typeof window !== 'undefined' && (window.SpeechRecognition || window.webkitSpeechRecognition);

export function listenOnce(onText, onEnd) {
  if (!SpeechRec) return null;
  const rec = new SpeechRec();
  rec.lang = speechLang();
  rec.interimResults = false;
  rec.onresult = e => onText(e.results[0][0].transcript);
  rec.onend = () => onEnd && onEnd();
  rec.onerror = () => onEnd && onEnd();
  try { rec.start(); } catch { onEnd && onEnd(); }
  return rec;
}

// ---- Read aloud (text to speech).
// Hands-free mode must not hear the app's own voice as a command, so we remember what we are saying and until when.
let speakingUntil = 0; // until about when we're speaking (and the tail of our voice can still reach the microphone)
let giveUpAt = 0; // after this, a browser that still says it is speaking is wrong (some phones never say they've finished)
let speech = 0; // which speech is the latest: one that was cut off must not end the one that replaced it
let saying = ''; // what we're saying (or just said)
let voiceRate = 0.95; // Settings → Cooking → Voice speed
export const setVoiceRate = rate => { voiceRate = Number(rate) || 0.95; };
export function speak(text, options) { speakLines([text], options); }

// How long a line takes to say: about 13 letters a second at normal speed (Indian scripts have more letters per sound,
// which makes this generous for them), and a moment for the voice to start.
const takes = (text, rate) => 1500 + (String(text).length * 75) / (rate || 1);

/** Read lines one after another (one long text gets cut off on some phones). `lang`: 'hi', 'te', 'kn'... (default: the app's);
 * `rate`: the speed (default: Settings -> Voice speed); `onEnd` after the last line (or when stopped). */
export function speakLines(lines, { lang, rate, onEnd } = {}) {
  try {
    if (!('speechSynthesis' in window)) { onEnd?.(); return; }
    speechSynthesis.cancel();
    const id = ++speech;
    const locale = speechLang(lang);
    // The language's own voice, always: left to choose, some phones read Telugu or Kannada with the English voice (or not at all).
    const voice = voiceFor(locale);
    const parts = lines.map(l => String(l || '').trim()).filter(Boolean);
    const speed = rate || voiceRate;
    const ms = parts.reduce((sum, line) => sum + takes(line, speed), 0);
    saying = parts.join(' ');
    speakingUntil = Date.now() + ms * 1.5; // until it finishes (or about then, if the browser never says)
    giveUpAt = Date.now() + ms * 3 + 5000;
    const ended = () => { if (id === speech) speakingUntil = Date.now() + 1200; }; // the tail of our voice can still arrive
    parts.forEach((line, i) => {
      const u = new SpeechSynthesisUtterance(line);
      u.lang = locale;
      if (voice) u.voice = voice;
      u.rate = speed;
      if (i === parts.length - 1) u.onend = () => { ended(); onEnd?.(); };
      u.onerror = () => { ended(); if (i === parts.length - 1) onEnd?.(); };
      speechSynthesis.speak(u);
    });
    if (!parts.length) onEnd?.();
  } catch { onEnd?.(); }
}
export function stopSpeaking() {
  try {
    speech += 1; // what was cut off can't end anything now
    speechSynthesis.cancel();
    speakingUntil = Math.min(speakingUntil, Date.now() + 600);
    giveUpAt = Math.min(giveUpAt, speakingUntil);
  } catch { /* ignore */ }
}
export const isSpeaking = () => Date.now() < speakingUntil
  || (typeof speechSynthesis !== 'undefined' && speechSynthesis.speaking && Date.now() < giveUpAt);
/** What the app is saying aloud, or said a moment ago ('' otherwise): the microphone hears it too. */
export const ourVoice = () => (isSpeaking() ? saying : '');

// ---- Alarm beep + vibration for timers.
let audioCtx;
export function beep(times = 3) {
  try {
    audioCtx ||= new (window.AudioContext || window.webkitAudioContext)();
    for (let i = 0; i < times; i++) {
      const o = audioCtx.createOscillator();
      const g = audioCtx.createGain();
      o.frequency.value = 880;
      o.connect(g); g.connect(audioCtx.destination);
      const at = audioCtx.currentTime + i * 0.45;
      g.gain.setValueAtTime(0.0001, at);
      g.gain.exponentialRampToValueAtTime(0.4, at + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, at + 0.35);
      o.start(at); o.stop(at + 0.4);
    }
  } catch { /* ignore */ }
  try { navigator.vibrate && navigator.vibrate([300, 150, 300, 150, 300]); } catch { /* ignore */ }
}

// ---- A notice outside the app (cooker whistles done), for when Ballava is in the background.
// Only if the person allowed notifications; the alarm on the page rings either way.
export async function askToNotify() {
  try { if ('Notification' in window && Notification.permission === 'default') await Notification.requestPermission(); } catch { /* not supported */ }
}
export async function notifyOutside(title, body) {
  try {
    if (!('Notification' in window) || Notification.permission !== 'granted' || !document.hidden) return;
    const options = { body, tag: 'ballava-cook', renotify: true, requireInteraction: true, icon: 'icon-192.png', vibrate: [400, 200, 400, 200, 400] };
    const reg = await navigator.serviceWorker?.getRegistration();
    if (reg) await reg.showNotification(title, options); else new Notification(title, options); // phones only allow the first
  } catch { /* the alarm on the page still rings */ }
}

// ---- Keep the screen on while cooking.
export async function keepAwake() {
  try { return await navigator.wakeLock.request('screen'); } catch { return null; }
}

export const whatsappLink = text => 'https://wa.me/?text=' + encodeURIComponent(text);

export function fmtTime(sec) {
  const m = Math.floor(sec / 60), s = sec % 60;
  return `${m}:${String(s).padStart(2, '0')}`;
}

// Shrink a photo before sending it to the AI (saves data, and phones take huge photos).
export function shrinkImage(file, max = 1024) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => {
      const scale = Math.min(1, max / Math.max(img.width, img.height));
      const c = document.createElement('canvas');
      c.width = Math.round(img.width * scale); c.height = Math.round(img.height * scale);
      c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
      resolve(c.toDataURL('image/jpeg', 0.85).split(',')[1]);
      URL.revokeObjectURL(img.src);
    };
    img.onerror = () => reject(new Error(t('Could not read that photo')));
    img.src = URL.createObjectURL(file);
  });
}

// ---- Talking to the Python server (Django). ----
// Django only accepts changes that carry its CSRF token, which it hands out in a cookie on any API call.
const csrfToken = () => (document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/) || [])[1];

// Several family accounts can be signed in on one browser: every request says which one this tab is for (src/account.js).
const SIGN_IN = /^auth\/(login|signup|supabase|otp\/verify|email-code\/verify)$/;

export async function api(path, body) {
  if (body && !csrfToken()) await fetch('api/auth/config').catch(() => {});
  const headers = { ...(tabAccount() ? { 'X-Ballava-Account': tabAccount() } : {}), ...(currentLang() !== 'en' ? { 'X-Ballava-Lang': currentLang() } : {}) };
  const res = await fetch('api/' + path, body ? {
    method: 'POST', headers: { ...headers, 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken() || '' }, body: JSON.stringify(body),
  } : { headers });
  let data = {};
  try { data = await res.json(); } catch { /* not JSON */ }
  if (!res.ok) throw Object.assign(new Error(data.error || t('Request failed ({status})', { status: res.status })), { status: res.status, data });
  if (SIGN_IN.test(path) && data.user?.id) pinAccount(data.user.id); // whoever just signed in here is this tab's account
  return data;
}

// Asks the Python "brain" (kitchen/planner.py) to think. The last good answer is remembered,
// so when there's no connection the screen can still show something useful.
export async function brain(name, body) {
  const key = storeKey('brain.' + name); // this account's last answer
  busy(1); // a thin bar along the top, if this takes a while (src/motion.js)
  try {
    const data = await api('brain/' + name, { ...body, tz: new Date().getTimezoneOffset() });
    try { localStorage.setItem(key, JSON.stringify(data)); } catch { /* storage full */ }
    return data;
  } catch (err) {
    if (err.status) throw err; // the server answered with a real error
    let cached = null;
    try { cached = JSON.parse(localStorage.getItem(key) || 'null'); } catch { /* nothing saved */ }
    if (cached) return { ...cached, offline: true };
    throw Object.assign(new Error(t("You're offline. Connect to the internet and try again.")), { offline: true });
  } finally { busy(-1); }
}

// The brain's answers this visit, by question: going back to a page shows its last answer at once (and asks again
// behind it), instead of "Thinking…". Kept in memory only, for the last few questions.
const answers = new Map();
const KEEP = 40;
function fingerprint(text) { // a short name for a long question (cyrb53)
  let h1 = 0xdeadbeef, h2 = 0x41c6ce57;
  for (let i = 0; i < text.length; i++) {
    const c = text.charCodeAt(i);
    h1 = Math.imul(h1 ^ c, 2654435761); h2 = Math.imul(h2 ^ c, 1597334677);
  }
  h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
  h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
  return (4294967296 * (2097151 & h2) + (h1 >>> 0)).toString(36);
}
function remember(id, data) {
  answers.delete(id);
  answers.set(id, data);
  if (answers.size > KEEP) answers.delete(answers.keys().next().value);
}

// React hook: re-asks the brain whenever `body` changes. Returns { data, loading, error }.
export function useBrain(name, body, enabled = true) {
  const key = JSON.stringify(body);
  const lang = currentLang(); // the answers come in the app's language
  const id = useMemo(() => `${storeKey('brain.' + name)}:${lang}:${fingerprint(key)}`, [name, key, lang]);
  const [state, setState] = useState(() => ({ data: (enabled && answers.get(id)) || null, loading: enabled, error: null }));
  useEffect(() => {
    if (!enabled) return undefined;
    let live = true;
    const known = answers.get(id);
    setState(s => ({ ...s, data: known || s.data, loading: true }));
    const timer = setTimeout(() => {
      brain(name, body).then(data => { if (!data.offline) remember(id, data); if (live) setState({ data, loading: false, error: null }); })
        .catch(error => live && setState(s => ({ ...s, loading: false, error })));
    }, 150);
    return () => { live = false; clearTimeout(timer); };
  }, [name, key, enabled]);
  return state;
}
