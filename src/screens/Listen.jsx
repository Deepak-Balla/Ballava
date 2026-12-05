// 🔊 The day's menu read aloud for a house cook, in the cook's language, for cooks who'd rather listen than read. It opens
// from the "tap to listen" link in the menu sent on WhatsApp (Plan -> Send the menu to your cook), with no account needed.
// The menu travels inside the link, after the # (browsers never send that part to any server), so nothing about the
// family is stored or sent anywhere to make it work. The phone's own voice reads it (Web Speech).
import React, { useEffect, useState } from 'react';
import { speakLines, speechLang, stopSpeaking, voiceFor } from '../lib.js';
import { LANGS, loadLanguage, translatorFor } from '../i18n.js';

const MOST = 3000; // characters: a menu with portion notes is well under this

/** The code in a listen link: {l: language, m: the menu}, as base64url. */
export function listenCode(lang, text) {
  let bin = '';
  new TextEncoder().encode(JSON.stringify({ l: lang, m: String(text || '').slice(0, MOST) })).forEach(b => { bin += String.fromCharCode(b); });
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

/** {lang, text} from a listen link's code, or null if it's broken. */
export function readListenCode(code) {
  try {
    const b64 = String(code || '').replace(/-/g, '+').replace(/_/g, '/');
    const bin = atob(b64 + '='.repeat((4 - (b64.length % 4)) % 4));
    const data = JSON.parse(new TextDecoder().decode(Uint8Array.from(bin, c => c.charCodeAt(0))));
    const text = typeof data?.m === 'string' ? data.m.slice(0, MOST) : '';
    return text.trim() ? { lang: LANGS.some(([id]) => id === data.l) ? data.l : 'en', text } : null;
  } catch { return null; }
}

/** The language of a link cut short (copied in part, say): it's at the very start of the code, {"l":"hi",... */
function languageOf(code) {
  try {
    const m = /^\{"l":"(\w+)"/.exec(atob(String(code || '').slice(0, 16).replace(/-/g, '+').replace(/_/g, '/')));
    return m && LANGS.some(([id]) => id === m[1]) ? m[1] : null;
  } catch { return null; }
}

export const listenLink = (base, lang, text) => `${base}/#/listen/${listenCode(lang, text)}`;

// What to say: the menu's lines without emoji, each one read on its own, with a pause between them.
export const spokenLines = text => String(text || '').split('\n')
  .map(line => line.replace(/[\p{Extended_Pictographic}\u200d\ufe0f*_]/gu, '').trim()).filter(Boolean);

/** Can this phone speak `lang`? 'yes', 'no', 'checking' (voices load a moment after the page) or 'none' (no speech at all). */
export function useVoice(lang) {
  const has = () => (typeof speechSynthesis === 'undefined' ? 'none' : voiceFor(speechLang(lang)) ? 'yes' : speechSynthesis.getVoices().length ? 'no' : 'checking');
  const [voice, setVoice] = useState(has);
  useEffect(() => {
    if (typeof speechSynthesis === 'undefined') return undefined;
    const check = () => setVoice(has());
    check();
    speechSynthesis.addEventListener?.('voiceschanged', check);
    const giveUp = setTimeout(() => setVoice(v => (v === 'checking' ? 'no' : v)), 3000);
    return () => { speechSynthesis.removeEventListener?.('voiceschanged', check); clearTimeout(giveUp); };
  }, [lang]);
  return voice;
}

export default function Listen({ code }) {
  const menu = readListenCode(code);
  const lang = menu?.lang || languageOf(code) || 'en'; // a broken link still says so in the cook's language
  const [, wordsArrived] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [slow, setSlow] = useState(false);
  const voice = useVoice(lang);
  const tl = translatorFor(lang); // this page speaks the cook's language, whatever the phone's app language is
  useEffect(() => { loadLanguage(lang).finally(() => wordsArrived(n => n + 1)); }, [lang]);
  useEffect(() => () => stopSpeaking(), []);

  const lines = menu ? menu.text.split('\n') : [];
  const language = LANGS.find(([id]) => id === lang)?.[1] || 'English';
  function play() {
    setPlaying(true);
    speakLines(spokenLines(menu.text), { lang, rate: slow ? 0.7 : 0.9, onEnd: () => setPlaying(false) });
  }
  function stop() { stopSpeaking(); setPlaying(false); }

  return (
    <div className="app no-nav listen-page" lang={lang}>
      <main className="screen">
        <div className="hero-brand">{tl("Ballava")}</div>
        {!menu ? <div className="note bad" role="alert">{tl("This link is broken. Please ask for the menu again.")}</div> : (
          <section className="card listen-card">
            <h1>{lines[0].replace(/:\s*$/, '')}</h1>
            {voice !== 'none' && (
              <div className="listen-controls">
                <button className="btn primary listen-play" onClick={playing ? stop : play} aria-pressed={playing}>{playing ? tl("⏹ Stop") : tl("🔊 Listen")}</button>
                <label className="listen-slow"><input type="checkbox" checked={slow} onChange={e => { setSlow(e.target.checked); if (playing) stop(); }} /> {tl("Slower")}</label>
              </div>
            )}
            {voice === 'no' && <p className="note info">{tl("This phone has no {language} voice yet, so it may not read this well. You can add one in the phone's settings, under Text-to-speech. The menu is below too.", { language })}</p>}
            {voice === 'none' && <p className="note info">{tl("This browser can't read aloud. Here is the menu.")}</p>}
            <div className="listen-text">{lines.slice(1).map((line, i) => (line.trim() ? <p key={i}>{line}</p> : <hr key={i} />))}</div>
          </section>
        )}
      </main>
    </div>
  );
}
