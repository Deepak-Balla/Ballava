// ⚙️ Settings: everything you can make your own. Saved in your account (prefs), so it follows you everywhere.
import React, { useEffect, useState } from 'react';
import { Header } from '../ui.jsx';
import { api, go, speak } from '../lib.js';
import { alertsState, turnOn, turnOff } from '../alerts.js';
import { storeKey } from '../account.js';
import { LANGS, VOICE_LANGS, currentLang, loadLanguage, t, translatorFor } from '../i18n.js';
import { getCatalog } from '../catalog.js';
import { ACCENTS, CHEF_LANGUAGES, CHEF_LENGTHS, START_PAGES, TEXT_SIZES, THEMES, VOICE_SPEEDS } from '../look.js';

function Choice({ label, options, value, onChange, hint }) {
  return (
    <fieldset className="setting">
      <legend>{label}</legend>
      <div className="chips wrap" role="group" aria-label={label}>
        {options.map(([v, text]) => (
          <button key={String(v)} type="button" className={'chip' + (value === v ? " on" : '')} aria-pressed={value === v} onClick={() => onChange(v)}>{t(text)}</button>
        ))}
      </div>
      {hint && <p className="muted small">{hint}</p>}
    </fieldset>
  );
}

function Toggle({ label, checked, onChange, hint }) {
  return (
    <label className="setting switch">
      <input type="checkbox" checked={!!checked} onChange={e => onChange(e.target.checked)} />
      <span><b>{label}</b>{hint && <span className="muted small"> {hint}</span>}</span>
    </label>
  );
}

// 🔔 The daily phone alert (kitchen/reminders.py). Hidden when this server doesn't send alerts.
function PhoneAlerts({ auth, lang, notify }) {
  const [server, setServer] = useState(undefined); // { key, hour }
  const [state, setState] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    api('push/key').then(setServer, () => setServer(null));
    alertsState().then(setState);
  }, []);
  if (!server?.key) return null;

  async function change(on) {
    setBusy(true);
    try {
      if (on) {
        const r = await turnOn(lang);
        notify(r.sent ? t("Phone alerts are on. A first one is on its way.") : t("Phone alerts are on."));
      } else {
        await turnOff();
        notify(t("Phone alerts are off on this phone."));
      }
    } catch (e) { notify(e.message); }
    setState(await alertsState());
    setBusy(false);
  }

  return (
    <section className="card">
      <h3>{t("🔔 Phone alerts")}</h3>
      <p className="muted small">{t("One short message a day, from about {hour}:00: food that's about to go off (with a dish to use it in) or has gone off, staples running low, and birthdays and special days a week ahead.", { hour: server.hour })}</p>
      {!auth.user ? <p className="small">{t("Sign in to get alerts on your phone.")}</p>
        : state === 'homescreen' ? <p className="small">{t("On an iPhone, first add Ballava to your Home Screen (Share, then Add to Home Screen), and open it from there.")}</p>
          : state === 'unsupported' ? <p className="small">{t("This browser can't show alerts. Try Chrome.")}</p>
            : state === 'blocked' ? <p className="small">{t("Notifications are blocked for Ballava. Allow them in your browser's site settings, then come back.")}</p>
              : state && <Toggle label={t("Alerts on this phone")} checked={state === 'on'} onChange={v => !busy && change(v)} />}
    </section>
  );
}

const DEFAULTS = { theme: 'system', accent: 'saffron', textSize: 1, reduceMotion: false, haptics: true, showCalories: true, startPage: 'dashboard',
  readAloud: false, handsFree: false, voiceRate: 0.95, voiceLang: '', chefLength: 'normal', chefLanguage: 'auto', kcalGoal: 1800 };
// Cook mode reads aloud in the app's language, or in one picked here (more languages than the app is written in).
const READ_ALOUD_IN = [['', 'Same as the app'], ...VOICE_LANGS];

/** "Hear it": a sample step in the language Cook mode will read aloud in. */
function hearSample(voiceLang) {
  const lang = voiceLang || currentLang();
  const line = 'Step 1. Heat oil in a pan and add the mustard seeds.';
  loadLanguage(lang).finally(() => speak(translatorFor(lang)(line), { lang }));
}

// 🌦️ Seasonal and weather picks (kitchen/seasons.py). The city list comes with the catalog, and only when this server
// looks up the weather (kitchen/weather.py).
const FAR_KM = 300; // further than this from every city on the list (abroad, say): its weather would be wrong

/** The city on the list nearest to a position: {id, name, km}. Worked out here, on the phone. */
export function nearestCity(cities, lat, lon) {
  const rad = x => (x * Math.PI) / 180;
  let best = null;
  for (const [id, name, cityLat, cityLon] of cities) {
    if (typeof cityLat !== 'number' || typeof cityLon !== 'number') continue;
    const a = Math.sin(rad(cityLat - lat) / 2) ** 2 + Math.cos(rad(lat)) * Math.cos(rad(cityLat)) * Math.sin(rad(cityLon - lon) / 2) ** 2;
    const km = 12742 * Math.asin(Math.sqrt(a)); // the earth's diameter, in km
    if (!best || km < best.km) best = { id, name, km };
  }
  return best;
}

// 📍 Use my location: the phone (GPS, or Wi-Fi on a laptop) says where it is, and the nearest city on the list is picked.
// The position stays on the device and is forgotten straight away: only the city is saved, as if picked from the list.
// Browsers allow this on https and localhost only, so the button hides elsewhere.
function LocateMe({ cities, onCity }) {
  const [state, setState] = useState(null); // null | 'busy' | {near} | {far} | {error}
  if (typeof navigator === 'undefined' || !navigator.geolocation || !window.isSecureContext) return null;
  function locate() {
    setState('busy');
    navigator.geolocation.getCurrentPosition(pos => {
      const near = nearestCity(cities, pos.coords.latitude, pos.coords.longitude);
      if (!near || near.km > FAR_KM) { setState({ far: near }); return; }
      onCity(near.id);
      setState({ near });
    }, err => setState({ error: err.code === 1 ? 'denied' : 'failed' }),
    { enableHighAccuracy: false, timeout: 15000, maximumAge: 10 * 60 * 1000 }); // a rough position is plenty for a city
  }
  const km = n => Math.max(1, Math.round(n.km));
  return (
    <>
      <button type="button" className="btn ghost sm" onClick={locate} disabled={state === 'busy'}>
        {state === 'busy' ? t("Finding where you are…") : t("📍 Use my location")}</button>
      {state?.near && <span className="small" role="status">{state.near.km <= 60 ? t("📍 Found you near {city}.", { city: t(state.near.name) })
        : t("📍 The nearest city on our list is {city}, about {km} km away.", { city: t(state.near.name), km: km(state.near) })}</span>}
      {state?.far && <span className="small warn-text" role="status">{state.far
        ? t("You seem to be far from the cities on our list (the nearest is {city}, {km} km away). Pick one yourself, or choose No city.", { city: t(state.far.name), km: km(state.far) })
        : t("Couldn't find where you are. Pick your city from the list.")}</span>}
      {state?.error && <span className="small warn-text" role="status">{state.error === 'denied'
        ? t("Location is turned off for Ballava. Allow it in your browser, or pick your city from the list.")
        : t("Couldn't find where you are. Pick your city from the list.")}</span>}
    </>
  );
}

function SeasonSettings({ prefs, set }) {
  const { cities = [], weatherCredit: credit } = getCatalog();
  const on = prefs.seasonal !== false;
  return (
    <section className="card">
      <h3>{t("🌦️ Season and weather")}</h3>
      <Toggle label={t("Seasonal picks")} checked={on} onChange={v => set('seasonal', v)}
        hint={t("Sarson ka saag and gajar halwa in winter, cooling food in summer, pakodas when it rains: in your plan and on the Dashboard.")} />
      {on && cities.length > 0 && (
        <div className="setting city-setting">
          <label htmlFor="city-pick"><b>{t("Your city, for rain and hot days")}</b></label>
          <div className="row city-row">
            <select id="city-pick" value={prefs.city || ''} onChange={e => set('city', e.target.value)}>
              <option value="">{t("No city (the season only)")}</option>
              {cities.map(([id, name]) => <option key={id} value={id}>{t(name)}</option>)}
            </select>
            <LocateMe cities={cities} onCity={id => set('city', id)} />
          </div>
          <span className="muted small">{t("Ballava's server asks a weather service for this city's weather. It sends only the city, nothing about you.")}{' '}
            {t("If you use your location, it stays on your device: only the city is saved.")}{' '}
            {credit && <a href={credit.url} target="_blank" rel="noreferrer">{t(credit.text)}</a>}</span>
        </div>
      )}
    </section>
  );
}

export default function Settings({ prefs, setPrefs, filters, setFilters, notify, auth }) {
  const p = { ...DEFAULTS, ...prefs };
  const set = (key, value) => setPrefs(old => ({ ...old, [key]: value }));
  const [goal, setGoal] = useState(String(p.kcalGoal));

  async function clearChats() {
    try { localStorage.removeItem(storeKey('chats')); } catch { /* nothing saved */ }
    if (auth.user) { try { await api('chats/delete', { all: true }); } catch (e) { notify(e.message); return; } }
    notify(t("Your chats with Chef are deleted."));
  }

  return (
    <div className="screen settings">
      <Header title={'⚙️ ' + t('Settings')} back="more" />
      <p className="muted small">{auth.user ? t("Saved in your account, so they follow you to every phone and computer.") : t("Saved on this device. Sign in to keep them everywhere.")}</p>

      <section className="card">
        <h3>{t("🎨 Look")}</h3>
        <Choice label={t("Theme")} options={THEMES} value={p.theme} onChange={v => set('theme', v)} />
        <fieldset className="setting">
          <legend>{t("Colour")}</legend>
          <div className="swatches" role="group" aria-label={t("Colour")}>
            {ACCENTS.map(([id, name, hex]) => (
              <button key={id} type="button" className={'swatch' + (p.accent === id ? " on" : '')} style={{ '--sw': hex }} aria-pressed={p.accent === id}
                aria-label={t(name)} title={t(name)} onClick={() => set('accent', id)}><span aria-hidden="true" />{t(name)}</button>
            ))}
          </div>
        </fieldset>
        <Choice label={t("Text size")} options={TEXT_SIZES} value={p.textSize} onChange={v => set('textSize', v)} hint="Larger text is easier to read from across the kitchen." />
        <Toggle label={t("Less movement")} checked={p.reduceMotion} onChange={v => set('reduceMotion', v)} hint="Turns off animations." />
        <Toggle label={t("Buzz on taps")} checked={p.haptics} onChange={v => set('haptics', v)} hint={t("A light buzz when you tap a tab or a button, on Android phones.")} />
        <Toggle label={t("Show calories")} checked={p.showCalories} onChange={v => set('showCalories', v)} hint="On dishes, recipes and your kitchen. The Dashboard always shows them." />
      </section>

      <section className="card">
        <h3>{t("🏠 Starting the app")}</h3>
        <Choice label={t("Open the app on")} options={START_PAGES} value={p.startPage} onChange={v => set('startPage', v)} />
        <fieldset className="setting">
          <legend>{t('Language')}</legend>
          <div className="chips wrap" role="group" aria-label={t("Language")}>
            {LANGS.map(([id, label]) => <button key={id} type="button" className={'chip' + ((prefs.lang || 'en') === id ? " on" : '')} aria-pressed={(prefs.lang || 'en') === id} onClick={() => set('lang', id)}>{label}</button>)}
          </div>
        </fieldset>
      </section>

      <PhoneAlerts auth={auth} lang={prefs.lang || 'en'} notify={notify} />

      <section className="card">
        <h3>{t("🍳 Cooking")}</h3>
        <Toggle label={t("Read steps aloud")} checked={p.readAloud} onChange={v => set('readAloud', v)} hint="Switched on whenever you start cooking." />
        <Toggle label={t("Hands-free cooking")} checked={p.handsFree} onChange={v => set('handsFree', v)} hint={t("Switched on whenever you start cooking: just talk to Chef in your own words.")} />
        <Choice label={t("Voice speed")} options={VOICE_SPEEDS} value={p.voiceRate} onChange={v => { set('voiceRate', v); }} />
        <Choice label={t("Read aloud in")} options={READ_ALOUD_IN} value={p.voiceLang || ''} onChange={v => set('voiceLang', v)}
          hint={t("Recipes the app has no words for in this language are translated by the AI, once, when you start cooking.")} />
        <button className="btn sm" type="button" onClick={() => hearSample(p.voiceLang)}>{t("🔊 Hear it")}</button>
      </section>

      <section className="card">
        <h3>{t("🥗 Food and health")}</h3>
        <Toggle label={t("Vegetarian dishes only")} checked={filters.veg} onChange={v => setFilters(f => ({ ...f, veg: v }))} hint="Hides egg, meat and fish everywhere you choose dishes." />
        <Toggle label={t("Sunday specials")} checked={p.sundaySpecial !== false} onChange={v => set('sundaySpecial', v)}
          hint={t("Biryani, puri bhaji, paneer and other special dishes for Sunday breakfast and lunch in your plan.")} />
        <form className="setting row" onSubmit={e => { e.preventDefault(); const n = Number(goal); if (n >= 800 && n <= 5000) { set('kcalGoal', n); notify(t("Daily goal: {n} kcal", { n })); } else notify(t("Choose between 800 and 5000 kcal.")); }}>
          <label>{t("Daily calorie goal per person")} <input type="number" min="800" max="5000" step="50" value={goal} onChange={e => setGoal(e.target.value)} /></label>
          <button className="btn sm" type="submit">{t("Save")}</button>
        </form>
        <button className="btn link sm" type="button" onClick={() => go('family')}>{t("Diets, allergies and health goals: Family →")}</button>
      </section>

      <SeasonSettings prefs={prefs} set={set} />

      <section className="card">
        <h3>{t("🧑‍🍳 Chef")}</h3>
        <Choice label={t("Answers")} options={CHEF_LENGTHS} value={p.chefLength} onChange={v => set('chefLength', v)} />
        <Choice label={t("Chef replies in")} options={CHEF_LANGUAGES} value={p.chefLanguage} onChange={v => set('chefLanguage', v)} />
        <button className="btn link sm danger" type="button" onClick={clearChats}>{t("Delete all my chats")}</button>
      </section>

      <section className="card">
        <h3>{t("🔒 Your data")}</h3>
        <p className="muted small">{t("Kept for 6 months: diary meals, saved dishes, AI recipes and chats go 6 months after their date.")}</p>
        <button className="btn link sm" type="button" onClick={() => go('account')}>{t("Download or delete my data: Account →")}</button>
      </section>

      <button className="btn ghost" type="button" onClick={() => { setPrefs(old => ({ lang: old.lang, name: old.name, fastDays: old.fastDays, notKept: old.notKept, menuLang: old.menuLang })); notify(t("Settings are back to normal.")); }}>{t("Reset settings")}</button>
    </div>
  );
}
