import React, { useEffect, useRef, useState } from 'react';
import { ingredient, useSoon } from '../catalog.js';
import { Empty, Stars, ingName } from '../ui.jsx';
import { speak, stopSpeaking, isSpeaking, beep, keepAwake, fmtTime, go, SpeechRec, useBrain, api, askToNotify, notifyOutside } from '../lib.js';
import { listenForWhistles } from '../whistle.js';
import { understand, withoutWakeWord, soundsDirected, spokenTime, shortTime, HELP } from '../handsfree.js';
import CookCamera from '../CookCamera.jsx';
import { BachaoList } from './Bachao.jsx';

// What the server needs to know about an AI recipe (one that isn't in the recipe book).
const slim = r => ({ name: r.name, diet: r.diet, ingredients: r.ingredients, steps: r.steps });
// A step that uses the pressure cooker, and how many whistles its text asks for ('4 whistles', '2-3 seeti').
// ("Let the pressure drop", "heat oil in a pressure cooker" and "steam without the whistle" don't count whistles.)
const mentionsCooker = s => (/\b(whistles?|seeti|siti)\b/i.test(s.text) || /\bpressure[- ]?cook(?!er)/i.test(s.text))
  && !/\b(without|no|remove)( the)? (whistle|weight)/i.test(s.text);
const whistlesInText = s => { const m = String(s.text).match(/(\d+)\s*(?:-\s*\d+\s*)?(?:whistles?|seeti|siti)\b/i); return m ? Number(m[1]) : null; };
const SENSITIVITY_CHOICES = [['less', 'Fewer false alarms'], ['normal', 'Normal'], ['more', 'Hears softer whistles']];

export default function Cook(props) {
  if (!props.recipe) return <div className="screen"><Empty title="Recipe not found"><a href="#/home">Go home</a></Empty></div>;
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
    const t = setInterval(() => setNow(Date.now()), 500);
    return () => { clearInterval(t); try { lock && lock.release(); } catch { /* */ } stopSpeaking(); };
  }, []);

  useEffect(() => {
    const due = timers.filter(t => !t.done && now >= t.endsAt);
    if (!due.length) return;
    beep();
    notify(`⏰ Timer done: ${due.map(t => t.label).join(', ')}`);
    setTimers(ts => ts.map(t => (due.some(d => d.id === t.id) ? { ...t, done: true } : t)));
  }, [now]);
  const steps = recipe.steps;
  const step = steps[i];
  const last = i === steps.length - 1;

  const startTimer = (minutes, label) => setTimers(ts => [...ts, { id: Date.now(), label, endsAt: Date.now() + minutes * 60000, done: false }]);
  // Hands-free means eyes-free too: moving to a step always reads it out.
  const goTo = n => { const k = Math.max(0, Math.min(steps.length - 1, n)); setI(k); if (readAloud || handsFree) speak(`Step ${k + 1}. ${steps[k].text}`); };
  const running = timers.filter(t => !t.done);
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
      notify(`🔔 Whistle ${n} of ${of}`);
      if (readAloud || handsFree) speak(`Whistle ${n} of ${of}.`);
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
      case 'next': if (last) return talk('That was the last step. Say done to finish.'); goTo(i + 1); return true;
      case 'back': goTo(i - 1); return true;
      case 'goto': goTo(action.step - 1); return true;
      case 'repeat': return talk(`Step ${i + 1}. ${step.text}`);
      case 'timer': {
        if (!(action.seconds > 0)) return false;
        startTimer(action.seconds / 60, action.label || shortTime(action.seconds));
        return talk(say || `Timer started for ${spokenTime(action.seconds)}.`);
      }
      case 'stop_timers': setTimers(ts => ts.filter(t => t.done)); return talk(say || (running.length ? 'Timer stopped.' : 'No timer is running.'));
      case 'time_left': {
        const left = running.map(t => `${t.label}, ${spokenTime(Math.max(1, Math.round((t.endsAt - Date.now()) / 1000)))}`);
        return talk(left.length ? `${left.join('. ')} left.` : 'No timer is running.');
      }
      case 'whistle': {
        const n = (whistles[cookerStep] || 0) + 1;
        setCounters(c => new Set(c).add(cookerStep));
        addWhistle(cookerStep);
        return n >= targetOf(cookerStep) ? true : talk(say || `Whistle ${n} of ${targetOf(cookerStep)}.`);
      }
      case 'whistle_count': return talk(`${whistles[cookerStep] || 0} of ${targetOf(cookerStep)} whistles.`);
      case 'listen_whistles':
        setCounters(c => new Set(c).add(i)); setWatch(i);
        return talk(`Listening for whistles. I will tell you after ${targetOf(i)}.`);
      case 'finish':
        if (!last) return talk(`There are ${steps.length - i - 1} more steps. Say next.`);
        stopSpeaking(); setFinishing(true); return true;
      case 'check':
        if (!aiStatus.ai) return talk('The camera check needs the AI, and it is switched off.');
        setCamOpen(true); setCheckRequest(n => n + 1);
        return talk(say || 'Let me look.');
      case 'quiet': setAlarm(null); stopSpeaking(); return true;
      case 'slower': case 'faster': {
        const rate = Math.max(0.6, Math.min(1.4, (Number(prefs.voiceRate) || 0.95) + (action.type === 'slower' ? -0.15 : 0.15)));
        if (setPrefs) setPrefs(p => ({ ...p, voiceRate: Math.round(rate * 100) / 100 }));
        return talk(action.type === 'slower' ? 'Okay, I will speak slower.' : 'Okay, I will speak faster.');
      }
      case 'help': return talk(HELP);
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
      const r = await api('cook/voice', { text: said, ...cooking(), timers: running.map(t => ({ label: t.label, left: Math.round((t.endsAt - Date.now()) / 1000) })),
        whistles: { count: whistles[cookerStep] || 0, target: hasCounter(cookerStep) ? targetOf(cookerStep) : 0 } });
      if (r.ignore) { setVoice(v => ({ ...v, heard: `${heard} → (not for me)`, thinking: false })); return; }
      setVoice(v => ({ ...v, heard: `${heard} → ${r.action ? r.action.type.replace('_', ' ') : 'answer'}`, answer: r.say, thinking: false }));
      const spoke = r.action ? stateRef.current.run(r.action, r.say) : false;
      if (!spoke && r.say) speak(r.say);
    } catch (err) {
      setVoice(v => ({ ...v, heard: `${heard} → ?`, thinking: false }));
      speak(err.status ? err.message : "I couldn't reach Ballava. Check the internet and try again.");
    } finally { asking.current = false; }
  };
  stateRef.current = { i, run, ask, heardWhistle, watch, info: { i, n: steps.length, step, last, timersRunning: running.length > 0 } };

  useEffect(() => { if (readAloud) speak(`Step ${i + 1}. ${step.text}`); else stopSpeaking(); }, [readAloud]);

  // Hands-free: talk to Ballava while your hands are busy. The everyday commands work instantly on the phone
  // (src/handsfree.js); questions and requests in your own words go to the server. Talk that isn't for us is ignored.
  const [voice, setVoice] = useState({ state: 'off', heard: '' }); // off | starting | listening | error
  useEffect(() => {
    if (!handsFree || !SpeechRec) { setVoice({ state: 'off', heard: '' }); return undefined; }
    let stopped = false, rec = null, retry = null, failures = 0;
    const act = heard => {
      const s = stateRef.current;
      const { wake, said } = withoutWakeWord(heard); // "Chef, ..." is always for us
      const directed = soundsDirected(said, wake);
      const show = label => setVoice(v => ({ ...v, heard: `${heard} → ${label}`, answer: '' }));
      if (wake && !said) { show('listening'); speak('Yes?'); return; }
      // A long sentence that isn't a question or a request is people talking (or the TV), not a command.
      if (said.split(/\s+/).length > 6 && !directed) { show('?'); return; }
      const local = understand(said, s.info);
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
      rec.lang = 'en-IN'; rec.continuous = true; rec.interimResults = false; rec.maxAlternatives = 3;
      rec.onstart = () => { failures = 0; setVoice(v => ({ ...v, state: 'listening' })); };
      rec.onresult = e => {
        for (let k = e.resultIndex ?? 0; k < e.results.length; k++) {
          const result = e.results[k];
          if (result.isFinal === false) continue;
          const said = String(result[0]?.transcript || '').trim().toLowerCase();
          const words = said.split(/\s+/).length;
          // While we're reading aloud, only a short, clear command ("next", "stop") counts (so our own voice is never
          // taken as a question), and it interrupts the reading. Very long speech is never a question for us.
          if (!said || words > 25 || (isSpeaking() && words > 2)) continue;
          if (isSpeaking()) stopSpeaking();
          act(said);
        }
      };
      rec.onerror = ev => {
        if (['not-allowed', 'service-not-allowed', 'audio-capture'].includes(ev.error)) {
          stopped = true;
          setVoice({ state: 'error', heard: '' });
          // Some phones let only one thing use the microphone: listening for whistles comes first.
          notify(ev.error === 'audio-capture' && stateRef.current.watch != null ? 'This phone can\'t listen for whistles and voice commands at once, so hands-free is off. Whistles are still being counted.'
            : ev.error === 'audio-capture' ? 'No microphone found for hands-free mode.'
              : 'Hands-free needs the microphone. Allow it in your browser (and open Ballava on https or localhost).');
          setHandsFree(false);
        }
      };
      // Browsers stop listening after a pause or a network hiccup: start again, gently.
      rec.onend = () => { if (!stopped) { failures += 1; retry = setTimeout(begin, Math.min(5000, 300 * failures)); } };
      try { setVoice(v => ({ ...v, state: 'starting' })); rec.start(); } catch { retry = setTimeout(begin, 1000); }
    };
    begin();
    speak('Hands-free is on. Say next, back, or timer 5 minutes, or just ask me, like how much dal.');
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
        notify("The microphone isn't available, so whistles can't be heard. Tap +1 for each whistle instead.");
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
      notifyOutside(`🔔 ${n} whistles: turn off the stove`, `${recipe.name}: the cooker has whistled ${n} times. Let the pressure drop on its own.`);
    }
  }, [whistles, targets]);
  useEffect(() => {
    if (!alarm) return undefined;
    const n = whistles[alarm.step] || 0;
    let rings = 0;
    const ring = () => {
      beep(3);
      if (rings % 3 === 0) speak(`That's ${n} whistles. Turn off the stove now, and let the pressure drop on its own.`);
      rings += 1;
      if (rings >= 30) clearInterval(t); // about 3 minutes; the card stays until it's dismissed
    };
    ring();
    const t = setInterval(ring, 6000);
    return () => clearInterval(t);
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
        <button className="icon-btn" onClick={() => go('recipe/' + recipe.id)} aria-label="Exit cook mode">✕</button>
        <div className="cook-title">{recipe.name}</div>
        {openAssistant && <button className="btn sm" onClick={openAssistant} aria-label="Ask Ballava Chef">🧑‍🍳 Chef</button>}
        <button className="btn bachao sm" onClick={() => setShowBachao(true)}>🛟 Bachao!</button>
      </div>
      <div className="progress" aria-label={`Step ${i + 1} of ${steps.length}`}><div style={{ width: `${((i + 1) / steps.length) * 100}%` }} /></div>

      {alarm && (
        <div className="whistle-alarm" role="alertdialog" aria-label="Whistles done">
          <b>🔔 {whistles[alarm.step] || 0} whistles! Turn off the stove.</b>
          <span>Let the pressure drop on its own before you open the cooker.</span>
          <div className="row">
            <button className="btn primary" onClick={stopAlarm}>✓ Stove is off</button>
            <button className="btn ghost" onClick={() => { addWhistle(alarm.step, -1); if (alarm.listening) setWatch(alarm.step); stopAlarm(); }}>That wasn't a whistle</button>
          </div>
        </div>
      )}
      {watch != null && watch !== i && (
        <button className="whistle-banner" onClick={() => goTo(watch)}>
          🎧 Listening for the cooker (step {watch + 1}): <b>{whistles[watch] || 0} of {targetOf(watch)}</b> whistles
        </button>
      )}

      <div className="step-num">Step {i + 1} of {steps.length}</div>
      <p className="step-text" aria-live="polite">{step.text}</p>

      {step.minutes && (
        <button className="btn timer-btn" onClick={() => startTimer(step.minutes, `Step ${i + 1}`)}>⏱ Start {step.minutes}-minute timer</button>
      )}

      {hasCounter(i) && (
        <div className="whistle card">
          <div className="whistle-count"><b>{whistles[i] || 0}</b> / {targetOf(i)} whistles</div>
          <div className="whistle-target">
            <button className="icon-btn sm" onClick={() => setTargets(t => ({ ...t, [i]: Math.max(1, targetOf(i) - 1) }))} aria-label="Stop at one whistle fewer">−</button>
            <span>Stop at {targetOf(i)}</span>
            <button className="icon-btn sm" onClick={() => setTargets(t => ({ ...t, [i]: Math.min(15, targetOf(i) + 1) }))} aria-label="Stop at one whistle more">+</button>
          </div>
          <button className="btn primary big" onClick={() => heardWhistle(i)}>I heard a whistle (+1)</button>
          <div className="row">
            <button className="btn link" onClick={() => addWhistle(i, -1)}>Undo</button>
            <label className="switch"><input type="checkbox" checked={watch === i} onChange={e => listen(e.target.checked)} /> 🎧 Listen, and tell me when it's done</label>
          </div>
          {watch === i && (
            <div className="whistle-listen">
              <div className="whistle-meter" aria-hidden="true"><span className={level?.like ? 'like' : ''} style={{ width: `${Math.round((level?.level || 0) * 100)}%` }} /></div>
              <p className="muted small" role="status">{level?.like ? 'That sounds like a whistle…' : 'Listening. Keep the phone within a few metres of the cooker; the screen stays on.'}</p>
              <div className="chips wrap" role="group" aria-label="How easily it hears a whistle">
                {SENSITIVITY_CHOICES.map(([id, label]) => (
                  <button key={id} className={'chip' + (sensitivity === id ? ' on' : '')} aria-pressed={sensitivity === id}
                    onClick={() => setPrefs && setPrefs(p => ({ ...p, whistleSensitivity: id }))}>{label}</button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {timers.length > 0 && (
        <div className="timers">
          {timers.map(t => {
            const left = Math.max(0, Math.round((t.endsAt - now) / 1000));
            return (
              <div key={t.id} className={'timer' + (t.done ? ' done' : '')}>
                <span>{t.label}</span><b>{t.done ? 'Done!' : fmtTime(left)}</b>
                <button className="icon-btn sm" onClick={() => setTimers(ts => ts.filter(x => x.id !== t.id))} aria-label="Remove timer">✕</button>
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
        <button className="btn ghost cam-btn" onClick={() => setCamOpen(true)}>📷 Is it done? Check with the camera</button>
      )}

      <div className="cook-tools">
        {!hasCounter(i) && <button className="btn link small-btn" onClick={() => setCounters(c => new Set(c).add(i))}>🔔 Count cooker whistles on this step</button>}
        <label className="switch"><input type="checkbox" checked={readAloud} onChange={e => setReadAloud(e.target.checked)} /> 🔊 Read steps aloud</label>
        {SpeechRec
          ? <label className="switch"><input type="checkbox" checked={handsFree} onChange={e => setHandsFree(e.target.checked)} /> 🎤 Hands-free: talk while you cook, like "next", "timer 5 minutes", "how much dal?" or "is it done?"</label>
          : <p className="muted small">Hands-free needs Chrome or Edge (voice commands aren't available in this browser).</p>}
        {handsFree && (
          <div className={'voice-status ' + voice.state} role="status" aria-live="polite">
            <span className="voice-dot" aria-hidden="true" />
            {voice.thinking ? 'Thinking…' : voice.state === 'listening' ? 'Listening…' : voice.state === 'starting' ? 'Starting the microphone…' : 'Microphone off'}
            {voice.heard && <span className="voice-heard">Heard: “{voice.heard}”</span>}
            {voice.answer && <span className="voice-answer">{voice.answer}</span>}
          </div>
        )}
      </div>

      <div className="cook-nav">
        <button className="btn ghost big" onClick={() => goTo(i - 1)} disabled={i === 0}>‹ Back</button>
        {last
          ? <button className="btn primary big" onClick={() => { stopSpeaking(); setFinishing(true); }}>Done cooking ✓</button>
          : <button className="btn primary big" onClick={() => goTo(i + 1)}>Next ›</button>}
      </div>

      {showBachao && (
        <div className="sheet" role="dialog" aria-label="Bachao: kitchen rescue">
          <div className="sheet-inner">
            <div className="row between"><h3>What went wrong?</h3><button className="icon-btn" onClick={() => setShowBachao(false)} aria-label="Close">✕</button></div>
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
    notify(saved.length ? `Saved! You rescued ${saved.length} item(s) from going to waste.` : 'Saved! Enjoy your meal.');
    go('home');
  }

  return (
    <div className="screen finish">
      <h2>Bon appétit! 🎉</h2>
      <p>How did <b>{recipe.name}</b> turn out?</p>
      <Stars value={rating} onChange={setRating} size="lg" />
      <p className="muted small">Your ratings teach Ballava your taste (your "andaaz").</p>
      {usable.length > 0 && (
        <div className="card">
          <h3>Did you use these up?</h3>
          {usable.map(p => (
            <label key={p.id} className="check">
              <input type="checkbox" checked={used.has(p.id)} onChange={e => { const n = new Set(used); e.target.checked ? n.add(p.id) : n.delete(p.id); setUsed(n); }} />
              {ingName(p.id)} {soonIds.has(p.id) && <span className="pill warn">was about to spoil</span>}
            </label>
          ))}
          <p className="muted small">Ticked items are removed from your kitchen.</p>
        </div>
      )}
      {chains.length > 0 && (
        <div className="card">
          <h3>Anything left over?</h3>
          {chains.map(c => (
            <label key={c.item} className="check">
              <input type="checkbox" checked={left.has(c.item)} onChange={e => { const n = new Set(left); e.target.checked ? n.add(c.item) : n.delete(c.item); setLeft(n); }} />
              <span>{c.name} <span className="muted small">becomes {c.ideas.slice(0, 2).join(' or ')} tomorrow</span></span>
            </label>
          ))}
        </div>
      )}
      <button className="btn primary big" onClick={save}>Save and finish</button>
    </div>
  );
}
