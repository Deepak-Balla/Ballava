import React, { useEffect, useRef, useState } from 'react';
import { ingredient, useSoon } from '../catalog.js';
import { Empty, Stars, ingName } from '../ui.jsx';
import { speak, stopSpeaking, isSpeaking, beep, keepAwake, fmtTime, go, SpeechRec, useBrain, api } from '../lib.js';
import { understand, withoutWakeWord, soundsDirected, spokenTime, shortTime, HELP } from '../handsfree.js';
import CookCamera from '../CookCamera.jsx';
import { BachaoList } from './Bachao.jsx';

// What the server needs to know about an AI recipe (one that isn't in the recipe book).
const slim = r => ({ name: r.name, diet: r.diet, ingredients: r.ingredients, steps: r.steps });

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
  const [listenWhistle, setListenWhistle] = useState(false);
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
      case 'whistle': setWhistles(w => ({ ...w, [i]: (w[i] || 0) + 1 })); return talk(say || 'Whistle counted.');
      case 'whistle_count': return talk(step.whistles ? `${whistles[i] || 0} of ${step.whistles} whistles.` : `${whistles[i] || 0} whistles so far.`);
      case 'finish':
        if (!last) return talk(`There are ${steps.length - i - 1} more steps. Say next.`);
        stopSpeaking(); setFinishing(true); return true;
      case 'check':
        if (!aiStatus.ai) return talk('The camera check needs the AI, and it is switched off.');
        setCamOpen(true); setCheckRequest(n => n + 1);
        return talk(say || 'Let me look.');
      case 'quiet': stopSpeaking(); return true;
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
        whistles: { count: whistles[i] || 0, target: step.whistles || 0 } });
      if (r.ignore) { setVoice(v => ({ ...v, heard: `${heard} → (not for me)`, thinking: false })); return; }
      setVoice(v => ({ ...v, heard: `${heard} → ${r.action ? r.action.type.replace('_', ' ') : 'answer'}`, answer: r.say, thinking: false }));
      const spoke = r.action ? stateRef.current.run(r.action, r.say) : false;
      if (!spoke && r.say) speak(r.say);
    } catch (err) {
      setVoice(v => ({ ...v, heard: `${heard} → ?`, thinking: false }));
      speak(err.status ? err.message : "I couldn't reach Ballava. Check the internet and try again.");
    } finally { asking.current = false; }
  };
  stateRef.current = { i, run, ask, info: { i, n: steps.length, step, last, timersRunning: running.length > 0 } };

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
          notify(ev.error === 'audio-capture' ? 'No microphone found for hands-free mode.'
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

  // Whistle listening (beta): counts loud, high-pitched sounds lasting over half a second.
  useEffect(() => {
    if (!listenWhistle) return;
    let stream, ctx, raf, loudSince = 0, cooldownUntil = 0, cancelled = false;
    (async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        if (cancelled) return;
        ctx = new (window.AudioContext || window.webkitAudioContext)();
        const an = ctx.createAnalyser(); an.fftSize = 2048;
        ctx.createMediaStreamSource(stream).connect(an);
        const freq = new Uint8Array(an.frequencyBinCount);
        const binHz = ctx.sampleRate / an.fftSize;
        const loop = () => {
          an.getByteFrequencyData(freq);
          let hi = 0, all = 0;
          freq.forEach((v, k) => { all += v; if (k * binHz > 1500) hi += v; });
          const loud = all / freq.length > 40 && hi / Math.max(1, all) > 0.55;
          const t = performance.now();
          if (loud && t > cooldownUntil) {
            if (!loudSince) loudSince = t;
            if (t - loudSince > 600) {
              cooldownUntil = t + 5000; loudSince = 0;
              const k = stateRef.current.i;
              setWhistles(w => ({ ...w, [k]: (w[k] || 0) + 1 }));
            }
          } else if (!loud) loudSince = 0;
          raf = requestAnimationFrame(loop);
        };
        loop();
      } catch {
        notify('Microphone not available. Tap the button for each whistle instead.');
        setListenWhistle(false);
      }
    })();
    return () => { cancelled = true; cancelAnimationFrame(raf); stream && stream.getTracks().forEach(t => t.stop()); ctx && ctx.close(); };
  }, [listenWhistle]);

  // Alert when the whistle count is reached.
  const wCount = whistles[i] || 0;
  const wTarget = step.whistles;
  const alerted = useRef({});
  useEffect(() => {
    if (wTarget && wCount >= wTarget && !alerted.current[i]) {
      alerted.current[i] = true; beep(4);
      notify('That\'s enough whistles! Turn off the stove and let the pressure drop on its own.');
      if (readAloud) speak('Turn off the stove now.');
    }
  }, [wCount, wTarget, i]);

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

      <div className="step-num">Step {i + 1} of {steps.length}</div>
      <p className="step-text" aria-live="polite">{step.text}</p>

      {step.minutes && (
        <button className="btn timer-btn" onClick={() => startTimer(step.minutes, `Step ${i + 1}`)}>⏱ Start {step.minutes}-minute timer</button>
      )}

      {wTarget && (
        <div className="whistle card">
          <div className="whistle-count"><b>{wCount}</b> / {wTarget} whistles</div>
          <button className="btn primary big" onClick={() => setWhistles(w => ({ ...w, [i]: (w[i] || 0) + 1 }))}>I heard a whistle (+1)</button>
          <div className="row">
            <button className="btn link" onClick={() => setWhistles(w => ({ ...w, [i]: Math.max(0, (w[i] || 0) - 1) }))}>Undo</button>
            <label className="switch"><input type="checkbox" checked={listenWhistle} onChange={e => setListenWhistle(e.target.checked)} /> Listen for whistles (beta)</label>
          </div>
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
