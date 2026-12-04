import React, { useEffect, useRef, useState } from 'react';
import { ingredient, useSoon } from '../catalog.js';
import { Empty, Stars, ingName } from '../ui.jsx';
import { speak, stopSpeaking, isSpeaking, beep, keepAwake, fmtTime, go, SpeechRec, speechLang, useBrain, api, askToNotify, notifyOutside } from '../lib.js';
import { listenForWhistles } from '../whistle.js';
import { understand, withoutWakeWord, soundsDirected, spokenTime, shortTime, HELP } from '../handsfree.js';
import CookCamera from '../CookCamera.jsx';
import { BachaoList } from './Bachao.jsx';
import { t, tb, tText } from '../i18n.js';

// What the server needs to know about an AI recipe (one that isn't in the recipe book).
const slim = r => ({ name: r.name, diet: r.diet, ingredients: r.ingredients, steps: r.steps });
// A step that uses the pressure cooker, and how many whistles its text asks for ('4 whistles', '2-3 seeti').
// ("Let the pressure drop", "heat oil in a pressure cooker" and "steam without the whistle" don't count whistles.)
const mentionsCooker = s => (/\b(whistles?|seeti|siti)\b/i.test(s.text) || /\bpressure[- ]?cook(?!er)/i.test(s.text))
  && !/\b(without|no|remove)( the)? (whistle|weight)/i.test(s.text);
const whistlesInText = s => { const m = String(s.text).match(/(\d+)\s*(?:-\s*\d+\s*)?(?:whistles?|seeti|siti)\b/i); return m ? Number(m[1]) : null; };
const SENSITIVITY_CHOICES = [['less', 'Fewer false alarms'], ['normal', 'Normal'], ['more', 'Hears softer whistles']];

export default function Cook(props) {
  if (!props.recipe) return <div className="screen"><Empty title={t("Recipe not found")}><a href="#/home">{t("Go home")}</a></Empty></div>;
  return <CookMode key={props.recipe.id} {...props} />;
}

function CookMode({ recipe, pantry, setPantry, logMeal, addToPantry, notify, family, openAssistant, prefs = {}, setPrefs, aiStatus = {} }) {
  const [i, setI] = useState(0);
  const [timers, setTimers] = useState([]); // {id, label, endsAt, done}
  const [now, setNow] = useState(Date.now());
  // Settings → Cooking can switch these on every time you start cooking.
  const [readAloud, setReadAloud] = useState(!!prefs.readAloud);
  const [handsFree, setHandsFree] = useState(!!prefs.handsFree && !!SpeechRec);
  const [whistles, setWhistles] = useState({}); // step index -> count
  const [targets, setTargets] = useState({}); // step index -> whistles to stop at, when the cook changed it
  const [counters, setCounters] = useState(() => new Set()); // steps where the cook added a whistle counter
  const [watch, setWatch] = useState(null); // the step whose cooker we're listening to (it keeps listening on other steps)
  const [level, setLevel] = useState(null); // { level, like }: the sound meter while listening
  const [alarm, setAlarm] = useState(null); // { step, listening }: the whistles are done, ringing until someone says OK
  const [showBachao, setShowBachao] = useState(false);
  const [finishing, setFinishing] = useState(false);
  const [camOpen, setCamOpen] = useState(false); // 📷 "Is it done?"
  const [checkRequest, setCheckRequest] = useState(0); // goes up when the cook says "is it done?"
  const stateRef = useRef({});
  const stepAt = useRef(Date.now()); // when this step started: a hint for "is it done yet?"
  useEffect(() => { stepAt.current = Date.now(); }, [i]);

  // Keep the screen on and tick the timers.
  useEffect(() => {
    let lock; keepAwake().then(l => { lock = l; });
    const tick = setInterval(() => setNow(Date.now()), 500);
    return () => { clearInterval(tick); try { lock && lock.release(); } catch { /* */ } stopSpeaking(); };
  }, []);

  useEffect(() => {
    const due = timers.filter(tm => !tm.done && now >= tm.endsAt);
    if (!due.length) return;
    beep();
    notify(t("⏰ Timer done: {items}", { items: due.map(tm => tm.label).join(', ') }));
    setTimers(ts => ts.map(tm => (due.some(d => d.id === tm.id) ? { ...tm, done: true } : tm)));
  }, [now]);
  const steps = recipe.steps;
  const step = steps[i];
  const last = i === steps.length - 1;

  const startTimer = (minutes, label) => setTimers(ts => [...ts, { id: Date.now(), label, endsAt: Date.now() + minutes * 60000, done: false }]);
  // Hands-free means eyes-free too: moving to a step always reads it out.
  const goTo = n => { const k = Math.max(0, Math.min(steps.length - 1, n)); setI(k); if (readAloud || handsFree) speak(t("Step {value}. {text}", { value: k + 1, text: tText(steps[k].text) })); };
  const running = timers.filter(tm => !tm.done);
  // 🔔 Whistles: every step can count them; a cooker step (or one where the cook asked) shows the counter.
  const targetOf = k => targets[k] ?? steps[k].whistles ?? whistlesInText(steps[k]) ?? 3;
  const hasCounter = k => !!steps[k].whistles || mentionsCooker(steps[k]) || counters.has(k) || watch === k;
  const cookerStep = watch ?? i; // where a whistle that is heard or said counts
  const addWhistle = (k, d = 1) => setWhistles(w => ({ ...w, [k]: Math.max(0, (w[k] || 0) + d) }));
  const heardWhistle = k => {
    const n = (whistles[k] || 0) + 1, of = targetOf(k);
    addWhistle(k);
    if (n < of) {
      beep(1);
      notify(t("🔔 Whistle {n} of {of}", { n, of }));
      if (readAloud || handsFree) speak(t("Whistle {n} of {of}.", { n, of }));
    }
  };
  // What the server needs to know about the cooking, for hands-free questions and the camera check.
  const cooking = () => ({ recipeId: recipe.id, recipe: recipe.ai ? slim(recipe) : undefined, step: stateRef.current.i,
    elapsed: Math.round((Date.now() - stepAt.current) / 1000) });

  // Does what hands-free asked for: understood on the phone, or sent back by the server (which may add what to `say`).
  // Returns true when it said something itself.
  const run = (action, say) => {
    const talk = text => { speak(text); return true; };
    switch (action.type) {
      case 'next': if (last) return talk(t("That was the last step. Say done to finish.")); goTo(i + 1); return true;
      case 'back': goTo(i - 1); return true;
      case 'goto': goTo(action.step - 1); return true;
      case 'repeat': return talk(t("Step {value}. {text}", { value: i + 1, text: tText(step.text) }));
      case 'timer': {
        if (!(action.seconds > 0)) return false;
        startTimer(action.seconds / 60, action.label || shortTime(action.seconds));
        return talk(say || t("Timer started for {spokenTime}.", { spokenTime: spokenTime(action.seconds) }));
      }
      case 'stop_timers': setTimers(ts => ts.filter(tm => tm.done)); return talk(say || (running.length ? t("Timer stopped.") : t("No timer is running.")));
      case 'time_left': {
        const left = running.map(tm => `${tm.label}, ${spokenTime(Math.max(1, Math.round((tm.endsAt - Date.now()) / 1000)))}`);
        return talk(left.length ? t("{items} left.", { items: left.join('. ') }) : t("No timer is running."));
      }
      case 'whistle': {
        const n = (whistles[cookerStep] || 0) + 1;
        setCounters(c => new Set(c).add(cookerStep));
        addWhistle(cookerStep);
        return n >= targetOf(cookerStep) ? true : talk(say || t("Whistle {n} of {targetOf}.", { n, targetOf: targetOf(cookerStep) }));
      }
      case 'whistle_count': return talk(t('{n} of {of} whistles.', { n: whistles[cookerStep] || 0, of: targetOf(cookerStep) }));
      case 'listen_whistles':
        setCounters(c => new Set(c).add(i)); setWatch(i);
        return talk(t("Listening for whistles. I will tell you after {targetOf}.", { targetOf: targetOf(i) }));
      case 'finish':
        if (!last) return talk(t("There are {value} more steps. Say next.", { value: steps.length - i - 1 }));
        stopSpeaking(); setFinishing(true); return true;
      case 'check':
        if (!aiStatus.ai) return talk(t("The camera check needs the AI, and it is switched off."));
        setCamOpen(true); setCheckRequest(n => n + 1);
        return talk(say || t("Let me look."));
      case 'quiet': setAlarm(null); stopSpeaking(); return true;
      case 'slower': case 'faster': {
        const rate = Math.max(0.6, Math.min(1.4, (Number(prefs.voiceRate) || 0.95) + (action.type === 'slower' ? -0.15 : 0.15)));
        if (setPrefs) setPrefs(p => ({ ...p, voiceRate: Math.round(rate * 100) / 100 }));
        return talk(action.type === 'slower' ? t("Okay, I will speak slower.") : t("Okay, I will speak faster."));
      }
      case 'help': return talk(t(HELP));
      default: return false;
    }
  };

  // Anything the phone didn't understand by itself, but that sounded meant for us: Python answers it from the recipe,
  // or asks the AI (kitchen/cooking.py). One question at a time.
  const asking = useRef(false);
  const ask = async (said, heard) => {
    if (asking.current) return;
    asking.current = true;
    setVoice(v => ({ ...v, heard: `${heard} → …`, answer: '', thinking: true }));
    try {
      const r = await api('cook/voice', { text: said, ...cooking(), timers: running.map(tm => ({ label: tm.label, left: Math.round((tm.endsAt - Date.now()) / 1000) })),
        whistles: { count: whistles[cookerStep] || 0, target: hasCounter(cookerStep) ? targetOf(cookerStep) : 0 } });
      if (r.ignore) { setVoice(v => ({ ...v, heard: t("{heard} → (not for me)", { heard }), thinking: false })); return; }
      setVoice(v => ({ ...v, heard: `${heard} → ${r.action ? r.action.type.replace('_', ' ') : 'answer'}`, answer: r.say, thinking: false }));
      const spoke = r.action ? stateRef.current.run(r.action, r.say) : false;
      if (!spoke && r.say) speak(r.say);
    } catch (err) {
      setVoice(v => ({ ...v, heard: `${heard} → ?`, thinking: false }));
      speak(err.status ? err.message : t("I couldn't reach Ballava. Check the internet and try again."));
    } finally { asking.current = false; }
  };
  stateRef.current = { i, run, ask, heardWhistle, watch, info: { i, n: steps.length, step, last, timersRunning: running.length > 0 } };

  useEffect(() => { if (readAloud) speak(t("Step {value}. {text}", { value: i + 1, text: tText(step.text) })); else stopSpeaking(); }, [readAloud]);

  // Hands-free: talk to Ballava while your hands are busy, in the app's language (English, Hindi, Telugu or Tamil). The everyday
  // commands work instantly on the phone (src/handsfree.js); questions and requests in your own words go to the server.
  // Talk that isn't for us is ignored.
  const [voice, setVoice] = useState({ state: 'off', heard: '' }); // off | starting | listening | error
  useEffect(() => {
    if (!handsFree || !SpeechRec) { setVoice({ state: 'off', heard: '' }); return undefined; }
    let stopped = false, rec = null, retry = null, failures = 0;
    // `heard`: what speech recognition is surest of; `others`: its other guesses, for a command it wasn't sure of.
    const act = (heard, others = []) => {
      const s = stateRef.current;
      const { wake, said } = withoutWakeWord(heard); // "Chef, ..." is always for us
      const directed = soundsDirected(said, wake);
      const show = label => setVoice(v => ({ ...v, heard: `${heard} → ${label}`, answer: '' }));
      if (wake && !said) { show('listening'); speak(t("Yes?")); return; }
      // A long sentence that isn't a question or a request is people talking (or the TV), not a command.
      if (said.split(/\s+/).length > 6 && !directed) { show('?'); return; }
      const local = understand(said, s.info)
        || (directed ? null : others.map(o => withoutWakeWord(o).said).filter(o => o && o.split(/\s+/).length <= 6).map(o => understand(o, s.info)).find(Boolean));
      if (local) {
        show(local.label);
        const spoke = local.action ? s.run(local.action) : false;
        if (!spoke && local.say) speak(local.say);
      } else if (directed) s.ask(said, heard);
      else show('?');
    };
    const begin = () => {
      if (stopped) return;
      rec = new SpeechRec(); // a fresh recogniser each time is more reliable, especially on Android
      rec.lang = speechLang(); rec.continuous = true; rec.interimResults = false; rec.maxAlternatives = 3; // hi-IN, te-IN, ta-IN or en-IN
      rec.onstart = () => { failures = 0; setVoice(v => ({ ...v, state: 'listening' })); };
      rec.onresult = e => {
        for (let k = e.resultIndex ?? 0; k < e.results.length; k++) {
          const result = e.results[k];
          if (result.isFinal === false) continue;
          const said = String(result[0]?.transcript || '').trim().toLowerCase();
          const others = Array.from({ length: Math.min(3, result.length || 0) }, (_, a) => String(result[a]?.transcript || '').trim()).slice(1).filter(Boolean);
          const words = said.split(/\s+/).length;
          // While we're reading aloud, only a short, clear command ("next", "stop") counts (so our own voice is never
          // taken as a question), and it interrupts the reading. Very long speech is never a question for us.
          if (!said || words > 25 || (isSpeaking() && words > 2)) continue;
          if (isSpeaking()) stopSpeaking();
          act(said, others);
        }
      };
      rec.onerror = ev => {
        if (['not-allowed', 'service-not-allowed', 'audio-capture'].includes(ev.error)) {
          stopped = true;
          setVoice({ state: 'error', heard: '' });
          // Some phones let only one thing use the microphone: listening for whistles comes first.
          notify(ev.error === 'audio-capture' && stateRef.current.watch != null ? t("This phone can't listen for whistles and voice commands at once, so hands-free is off. Whistles are still being counted.")
            : ev.error === 'audio-capture' ? t("No microphone found for hands-free mode.")
              : t("Hands-free needs the microphone. Allow it in your browser (and open Ballava on https or localhost)."));
          setHandsFree(false);
        }
      };
      // Browsers stop listening after a pause or a network hiccup: start again, gently.
      rec.onend = () => { if (!stopped) { failures += 1; retry = setTimeout(begin, Math.min(5000, 300 * failures)); } };
      try { setVoice(v => ({ ...v, state: 'starting' })); rec.start(); } catch { retry = setTimeout(begin, 1000); }
    };
    begin();
    speak(t("Hands-free is on. Say next, back, or timer 5 minutes, or just ask me, like how much dal."));
    return () => { stopped = true; clearTimeout(retry); try { rec && rec.abort(); } catch { /* */ } };
  }, [handsFree]);

  // 🎧 Listening for the cooker's whistles (src/whistle.js). It stays with the cooker's step, so you can move on.
  const sensitivity = prefs.whistleSensitivity || 'normal';
  useEffect(() => {
    if (watch == null) { setLevel(null); return undefined; }
    let stop = null, gone = false;
    listenForWhistles({ sensitivity, onLevel: l => { if (!gone) setLevel(l); }, onWhistle: () => { if (!gone) stateRef.current.heardWhistle(watch); } })
      .then(s => { if (gone) s(); else stop = s; })
      .catch(() => {
        if (gone) return;
        notify(t("The microphone isn't available, so whistles can't be heard. Tap +1 for each whistle instead."));
        setWatch(null);
      });
    return () => { gone = true; if (stop) stop(); };
  }, [watch, sensitivity]);

  // Enough whistles: ring until someone says the stove is off (and tell them outside the app, if it's in the background).
  const alerted = useRef({});
  useEffect(() => {
    for (const [key, n] of Object.entries(whistles)) {
      const k = Number(key);
      if (n < targetOf(k)) { alerted.current[k] = false; continue; } // an undo, or a higher target: ring again later
      if (alerted.current[k] || !hasCounter(k)) continue;
      alerted.current[k] = true;
      setAlarm({ step: k, listening: watch === k });
      if (watch === k) setWatch(null); // done listening
      notifyOutside(t("🔔 {n} whistles: turn off the stove", { n }), t("{name}: the cooker has whistled {n} times. Let the pressure drop on its own.", { name: recipe.name, n }));
    }
  }, [whistles, targets]);
  useEffect(() => {
    if (!alarm) return undefined;
    const n = whistles[alarm.step] || 0;
    let rings = 0;
    const ring = () => {
      beep(3);
      if (rings % 3 === 0) speak(t("That's {n} whistles. Turn off the stove now, and let the pressure drop on its own.", { n }));
      rings += 1;
      if (rings >= 30) clearInterval(again); // about 3 minutes; the card stays until it's dismissed
    };
    ring();
    const again = setInterval(ring, 6000);
    return () => clearInterval(again);
  }, [alarm]);
  const stopAlarm = () => { setAlarm(null); stopSpeaking(); };
  useEffect(() => { if (finishing) { setWatch(null); setAlarm(null); } }, [finishing]);
  const listen = on => {
    if (on) { askToNotify(); setWatch(i); } else setWatch(null);
  };

  if (finishing) return <Finish recipe={recipe} pantry={pantry} setPantry={setPantry} logMeal={logMeal} addToPantry={addToPantry} notify={notify} family={family} />;

  return (
    <div className="screen cook">
      <div className="cook-top">
        <button className="icon-btn" onClick={() => go('recipe/' + recipe.id)} aria-label={t("Exit cook mode")}>✕</button>
        <div className="cook-title">{recipe.name}</div>
        {openAssistant && <button className="btn sm" onClick={openAssistant} aria-label={t("Ask Ballava Chef")}>{t("🧑‍🍳 Chef")}</button>}
        <button className="btn bachao sm" onClick={() => setShowBachao(true)}>{t("🛟 Bachao!")}</button>
      </div>
      <div className="progress" aria-label={t("Step {value} of {count}", { value: i + 1, count: steps.length })}><div style={{ width: `${((i + 1) / steps.length) * 100}%` }} /></div>

      {alarm && (
        <div className="whistle-alarm" role="alertdialog" aria-label={t("Whistles done")}>
          <b>{t('🔔 {n} whistles! Turn off the stove.', { n: whistles[alarm.step] || 0 })}</b>
          <span>{t("Let the pressure drop on its own before you open the cooker.")}</span>
          <div className="row">
            <button className="btn primary" onClick={stopAlarm}>{t("✓ Stove is off")}</button>
            <button className="btn ghost" onClick={() => { addWhistle(alarm.step, -1); if (alarm.listening) setWatch(alarm.step); stopAlarm(); }}>{t("That wasn't a whistle")}</button>
          </div>
        </div>
      )}
      {watch != null && watch !== i && (
        <button className="whistle-banner" onClick={() => goTo(watch)}>
          {tb('🎧 Listening for the cooker (step {step}): <b>{n} of {of}</b> whistles', { step: watch + 1, n: whistles[watch] || 0, of: targetOf(watch) })}
        </button>
      )}

      <div className="step-num">{t('Step {n} of {of}', { n: i + 1, of: steps.length })}</div>
      <p className="step-text" aria-live="polite">{tText(step.text)}</p>

      {step.minutes && (
        <button className="btn timer-btn" onClick={() => startTimer(step.minutes, t('Step {n}', { n: i + 1 }))}>{t('⏱ Start {minutes}-minute timer', { minutes: step.minutes })}</button>
      )}

      {hasCounter(i) && (
        <div className="whistle card">
          <div className="whistle-count">{tb('<b>{n}</b> / {of} whistles', { n: whistles[i] || 0, of: targetOf(i) })}</div>
          <div className="whistle-target">
            <button className="icon-btn sm" onClick={() => setTargets(tm => ({ ...tm, [i]: Math.max(1, targetOf(i) - 1) }))} aria-label={t("Stop at one whistle fewer")}>−</button>
            <span>{t('Stop at {n}', { n: targetOf(i) })}</span>
            <button className="icon-btn sm" onClick={() => setTargets(tm => ({ ...tm, [i]: Math.min(15, targetOf(i) + 1) }))} aria-label={t("Stop at one whistle more")}>+</button>
          </div>
          <button className="btn primary big" onClick={() => heardWhistle(i)}>{t("I heard a whistle (+1)")}</button>
          <div className="row">
            <button className="btn link" onClick={() => addWhistle(i, -1)}>{t("Undo")}</button>
            <label className="switch"><input type="checkbox" checked={watch === i} onChange={e => listen(e.target.checked)} /> {t("🎧 Listen, and tell me when it's done")}</label>
          </div>
          {watch === i && (
            <div className="whistle-listen">
              <div className="whistle-meter" aria-hidden="true"><span className={level?.like ? 'like' : ''} style={{ width: `${Math.round((level?.level || 0) * 100)}%` }} /></div>
              <p className="muted small" role="status">{level?.like ? t("That sounds like a whistle…") : t("Listening. Keep the phone within a few metres of the cooker; the screen stays on.")}</p>
              <div className="chips wrap" role="group" aria-label={t("How easily it hears a whistle")}>
                {SENSITIVITY_CHOICES.map(([id, label]) => (
                  <button key={id} className={'chip' + (sensitivity === id ? " on" : '')} aria-pressed={sensitivity === id}
                    onClick={() => setPrefs && setPrefs(p => ({ ...p, whistleSensitivity: id }))}>{t(label)}</button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {timers.length > 0 && (
        <div className="timers">
          {timers.map(tm => {
            const left = Math.max(0, Math.round((tm.endsAt - now) / 1000));
            return (
              <div key={tm.id} className={'timer' + (tm.done ? " done" : '')}>
                <span>{tm.label}</span><b>{tm.done ? t("Done!") : fmtTime(left)}</b>
                <button className="icon-btn sm" onClick={() => setTimers(ts => ts.filter(x => x.id !== tm.id))} aria-label={t("Remove timer")}>✕</button>
              </div>
            );
          })}
        </div>
      )}

      {camOpen ? (
        <CookCamera context={cooking} stepIndex={i} checkRequest={checkRequest} startTimer={startTimer} notify={notify}
          onResult={(r, auto) => {
            if (r.verdict === 'ready') beep(2);
            if (r.say && (readAloud || handsFree || auto || !r.verdict)) speak(r.label ? `${r.label}. ${r.say}` : r.say);
          }}
          onClose={() => { setCamOpen(false); setCheckRequest(0); }} />
      ) : aiStatus.ai && (
        <button className="btn ghost cam-btn" onClick={() => setCamOpen(true)}>{t("📷 Is it done? Check with the camera")}</button>
      )}

      <div className="cook-tools">
        {!hasCounter(i) && <button className="btn link small-btn" onClick={() => setCounters(c => new Set(c).add(i))}>{t("🔔 Count cooker whistles on this step")}</button>}
        <label className="switch"><input type="checkbox" checked={readAloud} onChange={e => setReadAloud(e.target.checked)} /> {t("🔊 Read steps aloud")}</label>
        {SpeechRec
          ? <label className="switch"><input type="checkbox" checked={handsFree} onChange={e => setHandsFree(e.target.checked)} /> {t("🎤 Hands-free: talk while you cook, like \"next\", \"timer 5 minutes\", \"how much dal?\" or \"is it done?\"")}</label>
          : <p className="muted small">{t("Hands-free needs Chrome or Edge (voice commands aren't available in this browser).")}</p>}
        {handsFree && (
          <div className={'voice-status ' + voice.state} role="status" aria-live="polite">
            <span className="voice-dot" aria-hidden="true" />
            {voice.thinking ? t("Thinking…") : voice.state === 'listening' ? t("Listening…") : voice.state === 'starting' ? t("Starting the microphone…") : t("Microphone off")}
            {voice.heard && <span className="voice-heard">{t('Heard: “{said}”', { said: voice.heard })}</span>}
            {voice.answer && <span className="voice-answer">{voice.answer}</span>}
          </div>
        )}
      </div>

      <div className="cook-nav">
        <button className="btn ghost big" onClick={() => goTo(i - 1)} disabled={i === 0}>{t("‹ Back")}</button>
        {last
          ? <button className="btn primary big" onClick={() => { stopSpeaking(); setFinishing(true); }}>{t("Done cooking ✓")}</button>
          : <button className="btn primary big" onClick={() => goTo(i + 1)}>{t("Next ›")}</button>}
      </div>

      {showBachao && (
        <div className="sheet" role="dialog" aria-label={t("Bachao: kitchen rescue")}>
          <div className="sheet-inner">
            <div className="row between"><h3>{t("What went wrong?")}</h3><button className="icon-btn" onClick={() => setShowBachao(false)} aria-label={t("Close")}>✕</button></div>
            <BachaoList />
          </div>
        </div>
      )}
    </div>
  );
}

function Finish({ recipe, pantry, setPantry, logMeal, addToPantry, notify, family }) {
  const [rating, setRating] = useState(0);
  // Python works out what could be left over, and what it turns into tomorrow.
  const chains = useBrain('recipe', { ...family, recipeId: recipe.id }).data?.leftovers || [];
  const [left, setLeft] = useState(() => new Set());
  const soonIds = new Set(useSoon(pantry).map(p => p.id));
  // Perishable items from this recipe that are in the kitchen: offer to mark them used up.
  const usable = pantry.filter(p => ingredient(p.id)?.shelfDays && ingredient(p.id).shelfDays <= 7 && recipe.ingredients.some(it => it.options.includes(p.id)));
  const [used, setUsed] = useState(() => new Set(usable.filter(p => soonIds.has(p.id)).map(p => p.id)));

  function save() {
    const saved = [...used].filter(id => soonIds.has(id));
    logMeal({ recipeId: recipe.id, name: recipe.name, rating: rating || null, saved });
    if (used.size) setPantry(pantry.filter(p => !used.has(p.id)));
    if (left.size) addToPantry([...left]);
    notify(saved.length ? t("Saved! You rescued {count} item(s) from going to waste.", { count: saved.length }) : t("Saved! Enjoy your meal."));
    go('home');
  }

  return (
    <div className="screen finish">
      <h2>{t("Bon appétit! 🎉")}</h2>
      <p>{tb('How did <b>{name}</b> turn out?', { name: recipe.name })}</p>
      <Stars value={rating} onChange={setRating} size="lg" />
      <p className="muted small">{t("Your ratings teach Ballava your taste (your \"andaaz\").")}</p>
      {usable.length > 0 && (
        <div className="card">
          <h3>{t("Did you use these up?")}</h3>
          {usable.map(p => (
            <label key={p.id} className="check">
              <input type="checkbox" checked={used.has(p.id)} onChange={e => { const n = new Set(used); e.target.checked ? n.add(p.id) : n.delete(p.id); setUsed(n); }} />
              {ingName(p.id)} {soonIds.has(p.id) && <span className="pill warn">{t("was about to spoil")}</span>}
            </label>
          ))}
          <p className="muted small">{t("Ticked items are removed from your kitchen.")}</p>
        </div>
      )}
      {chains.length > 0 && (
        <div className="card">
          <h3>{t("Anything left over?")}</h3>
          {chains.map(c => (
            <label key={c.item} className="check">
              <input type="checkbox" checked={left.has(c.item)} onChange={e => { const n = new Set(left); e.target.checked ? n.add(c.item) : n.delete(c.item); setLeft(n); }} />
              <span>{c.name} <span className="muted small">{t('becomes {ideas} tomorrow', { ideas: c.ideas.slice(0, 2).join(t(' or ')) })}</span></span>
            </label>
          ))}
        </div>
      )}
      <button className="btn primary big" onClick={save}>{t("Save and finish")}</button>
    </div>
  );
}
