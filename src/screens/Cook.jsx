import React, { useEffect, useRef, useState } from 'react';
import { ingredient, lineName, useSoon } from '../catalog.js';
import { Empty, Sheet, Stars, ingName } from '../ui.jsx';
import { speak, speakLines, stopSpeaking, ourVoice, beep, keepAwake, fmtTime, go, SpeechRec, speechLang, useBrain, api, askToNotify, notifyOutside } from '../lib.js';
import { listenForWhistles } from '../whistle.js';
import { understand, withoutWakeWord, withoutOurVoice, soundsDirected, answerTo, severalThings, talksAbout, spokenTime, shortTime, HELP } from '../handsfree.js';
import CookCamera from '../CookCamera.jsx';
import { BachaoList } from './Bachao.jsx';
import { useVoice } from './Listen.jsx';
import { t, tb, tText, currentLang, hasWords, loadLanguage, translatorFor, VOICE_LANGS } from '../i18n.js';

// What the server needs to know about an AI recipe (one that isn't in the recipe book).
const slim = r => ({ name: r.name, diet: r.diet, ingredients: r.ingredients, steps: r.steps });
// A short fingerprint of a recipe's steps, so a translation is kept for exactly these steps.
const fingerprint = text => { let h = 0; for (const c of text) h = (h * 31 + c.codePointAt(0)) | 0; return (h >>> 0).toString(36); };
// Chrome on Android doesn't really listen non-stop: it can hand over the same words twice, or again with the next words added
// on. There, each sentence gets a listener of its own, started again straight after (which it handles well).
const ANDROID = typeof navigator !== 'undefined' && /Android/i.test(navigator.userAgent || '');
// A step that uses the pressure cooker, and how many whistles its text asks for ('4 whistles', '2-3 seeti').
// ("Let the pressure drop", "heat oil in a pressure cooker" and "steam without the whistle" don't count whistles.)
const mentionsCooker = s => (/\b(whistles?|seeti|siti)\b/i.test(s.text) || /\bpressure[- ]?cook(?!er)/i.test(s.text))
  && !/\b(without|no|remove)( the)? (whistle|weight)/i.test(s.text);
const whistlesInText = s => { const m = String(s.text).match(/(\d+)\s*(?:-\s*\d+\s*)?(?:whistles?|seeti|siti)\b/i); return m ? Number(m[1]) : null; };
const SENSITIVITY_CHOICES = [['less', 'Fewer false alarms'], ['normal', 'Normal'], ['more', 'Hears softer whistles']];
const OFFER_FOR = 45000; // how long a yes still answers what Chef offered
const CHAT_FOR = 25000; // after Chef answers or asks something, how long what's said next is probably for Chef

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
  // Hands-free is a conversation with Chef (src/handsfree.js).
  const [talk, setTalk] = useState([]); // what was said lately, newest last: { id, who: 'you' or 'chef', text, dim }
  const history = useRef([]); // the same, for the server: the AI follows the conversation
  const offer = useRef(null); // { action, until }: what Chef just offered ("Shall I start a timer?"), done on a yes
  const chatting = useRef(0); // until when what the cook says is probably for Chef (it just answered or asked something)
  const noted = useRef(0);
  const stepAt = useRef(Date.now()); // when this step started: a hint for "is it done yet?"
  useEffect(() => { stepAt.current = Date.now(); }, [i]);

  // 🔊 The language the steps are read aloud in (here or in Settings → Cooking): the app's own, unless the cook picks another.
  const [voiceLang, pickVoiceLang] = useState(() => (VOICE_LANGS.some(([id]) => id === prefs.voiceLang) ? prefs.voiceLang : currentLang()));
  const setVoiceLang = code => { pickVoiceLang(code); if (setPrefs) setPrefs(p => ({ ...p, voiceLang: code })); };
  const [wordsFor, setWordsFor] = useState(null); // the language whose app words are on this phone now
  useEffect(() => {
    let gone = false;
    loadLanguage(voiceLang).finally(() => { if (!gone) setWordsFor(voiceLang); });
    return () => { gone = true; };
  }, [voiceLang]);
  const tv = translatorFor(voiceLang); // the words to say, in the voice language (English where the app has none for it)
  const say = text => speak(text, { lang: voiceLang });
  const voiceOnPhone = useVoice(voiceLang);
  const voiceName = VOICE_LANGS.find(([id]) => id === voiceLang)?.[1] || 'English';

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
    // Hands-free, Chef says so, and when it was this step's timer offers to move on.
    if (!handsFree) return;
    const c = stateRef.current, on = due.some(tm => tm.step === c.i) && !c.info.last;
    c.reply([c.tv("Time's up: {items}.", { items: due.map(tm => tm.label).join(', ') }), on && c.tv("Shall we go to the next step?")],
      { offering: on ? { type: 'next' } : null });
  }, [now]);
  const steps = recipe.steps;
  const step = steps[i];
  const last = i === steps.length - 1;

  // The steps in the voice language. Recipe-book dishes have the app's own words in Hindi, Telugu and Tamil. Anything else
  // (an AI recipe, or Kannada, Malayalam...) is translated once by the AI and kept on this phone; until then, or without
  // the AI, the steps are read in English.
  const reading = readAloud || handsFree;
  const [aiSteps, setAiSteps] = useState(null); // {lang, step, steps} | {lang, loading} | {lang, failed} | {lang, off}
  const wordsReady = wordsFor === voiceLang;
  const needsAi = voiceLang !== 'en' && steps.some(s => tv(s.text) === s.text);
  const haveAi = aiSteps?.lang === voiceLang && aiSteps.steps?.length === steps.length;
  useEffect(() => {
    if (!reading || !wordsReady || !needsAi) return undefined;
    const key = `ballava.steps.${voiceLang}.${fingerprint(steps.map(s => s.text).join('\n'))}`;
    let kept = null;
    try { kept = JSON.parse(localStorage.getItem(key) || 'null'); } catch { /* not saved */ }
    if (kept?.steps?.length === steps.length) { setAiSteps(kept); return undefined; }
    if (!aiStatus.ai) { setAiSteps({ lang: voiceLang, off: true }); return undefined; }
    let gone = false;
    setAiSteps({ lang: voiceLang, loading: true });
    api('cook/steps', { recipeId: recipe.id, recipe: recipe.ai ? slim(recipe) : undefined, lang: voiceLang })
      .then(r => {
        if (gone) return;
        if (r?.steps?.length !== steps.length) throw new Error('Not every step came back');
        setAiSteps(r);
        try { localStorage.setItem(key, JSON.stringify(r)); } catch { /* storage full: it's still used now */ }
      })
      .catch(() => { if (!gone) setAiSteps({ lang: voiceLang, failed: true }); });
    return () => { gone = true; };
  }, [voiceLang, reading, wordsReady, needsAi, aiStatus.ai]);
  // Still waiting for the steps' words in the voice language (reading them now would read English).
  const translating = reading && (!wordsReady || (needsAi && !(aiSteps?.lang === voiceLang && !aiSteps.loading)));
  const stepSaid = k => {
    const english = steps[k].text, own = tv(english);
    return own !== english || voiceLang === 'en' ? own : (haveAi && aiSteps.steps[k]) || english;
  };
  // "Step 3. ..." in the voice language: the app's words, or the AI's word for "step" ('ಹಂತ') in the other languages.
  const stepLine = k => (haveAi && !hasWords(voiceLang) && aiSteps.step ? `${aiSteps.step} ${k + 1}. ${stepSaid(k)}`
    : tv("Step {value}. {text}", { value: k + 1, text: stepSaid(k) }));

  const startTimer = (minutes, label, at = i) => setTimers(ts => [...ts, { id: Date.now(), label, endsAt: Date.now() + minutes * 60000, done: false, step: at }]);
  // Hands-free means eyes-free too: moving to a step always reads it out, and Chef offers what the step needs.
  const goTo = n => {
    const k = Math.max(0, Math.min(steps.length - 1, n));
    setI(k);
    if (!reading) return;
    const o = handsFree ? offerFor(k) : null;
    offer.current = o && { action: o.action, until: Date.now() + OFFER_FOR };
    speakLines([stepLine(k), o?.ask], { lang: voiceLang });
  };
  // The new step slides in from the side it comes from; a swipe across the step moves to the next or the one before.
  const shown = useRef(i);
  const way = i < shown.current ? 'back' : 'next';
  useEffect(() => { shown.current = i; }, [i]);
  const swipe = useRef(null);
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
      if (reading) say(tv("Whistle {n} of {of}.", { n, of }));
    }
  };
  // What the server needs to know about the cooking, for hands-free questions and the camera check (and which language
  // its answers are read aloud in).
  const cooking = () => ({ recipeId: recipe.id, recipe: recipe.ai ? slim(recipe) : undefined, step: stateRef.current.i,
    elapsed: Math.round((Date.now() - stepAt.current) / 1000), voiceLang });

  // ---- Hands-free: what was said, on screen (the last few lines of the conversation).
  const note = (who, text, dim = false) => {
    if (!text) return 0;
    const id = ++noted.current;
    setTalk(list => [...list.filter(e => !e.dim), { id, who, text, dim }].slice(-4));
    if (!dim) history.current = [...history.current, { id, who, text: String(text).slice(0, 300) }].slice(-8);
    return id;
  };
  // Heard, but it wasn't for Chef after all: it fades, and isn't part of the conversation.
  const unnote = id => {
    setTalk(list => list.map(e => (e.id === id ? { ...e, dim: true } : e)));
    history.current = history.current.filter(e => e.id !== id);
  };
  // Chef says something back: aloud, one line after another, and on screen. After an answer or a question, what the cook says
  // next is probably for Chef, so it listens more closely for a while (`chat`).
  const reply = (lines, { offering = null, chat = false } = {}) => {
    offer.current = offering ? { action: offering, until: Date.now() + OFFER_FOR } : null;
    const said = lines.filter(Boolean);
    if (!said.length) return;
    speakLines(said, { lang: voiceLang });
    note('chef', said.join(' '));
    if (chat || offering) chatting.current = Date.now() + CHAT_FOR + said.join(' ').length * 70;
  };
  // What a step needs, offered when Chef reads it out: to listen for the cooker's whistles, or a timer for the step's time.
  const offerFor = k => {
    if (hasCounter(k) && watch == null) return { action: { type: 'listen_whistles', step: k }, ask: tv("Shall I listen for the whistles?") };
    const secs = Math.round((steps[k].minutes || 0) * 60);
    if (!secs || timers.some(tm => !tm.done && tm.step === k)) return null;
    return { action: { type: 'timer', seconds: secs, label: t('Step {n}', { n: k + 1 }), step: k },
      ask: tv("Shall I start a timer for {spokenTime}?", { spokenTime: spokenTime(secs, tv) }) };
  };

  // Does one thing hands-free asked for (understood on the phone, or sent back by the server). Returns what to say about it:
  // { line }, or { step } for a step to read out. Null when it isn't something the app can do.
  const perform = action => {
    const at = n => { const k = Math.max(0, Math.min(steps.length - 1, n)); setI(k); return { step: k }; };
    switch (action.type) {
      case 'next': return last ? { line: tv("That was the last step. Say done to finish.") } : at(i + 1);
      case 'back': return at(i - 1);
      case 'goto': return at(action.step - 1);
      case 'repeat': return { step: i };
      case 'timer': {
        if (!(action.seconds > 0)) return null;
        startTimer(action.seconds / 60, action.label || shortTime(action.seconds), action.step ?? i);
        return { line: tv("Timer started for {spokenTime}.", { spokenTime: spokenTime(action.seconds, tv) }) };
      }
      case 'stop_timers': setTimers(ts => ts.filter(tm => tm.done)); return { line: running.length ? tv("Timer stopped.") : tv("No timer is running.") };
      case 'time_left': {
        const left = running.map(tm => `${tm.label}, ${spokenTime(Math.max(1, Math.round((tm.endsAt - Date.now()) / 1000)), tv)}`);
        return { line: left.length ? tv("{items} left.", { items: left.join('. ') }) : tv("No timer is running.") };
      }
      case 'whistle': {
        const n = (whistles[cookerStep] || 0) + 1;
        setCounters(c => new Set(c).add(cookerStep));
        addWhistle(cookerStep);
        return { line: n >= targetOf(cookerStep) ? '' : tv("Whistle {n} of {targetOf}.", { n, targetOf: targetOf(cookerStep) }) }; // the alarm speaks
      }
      case 'whistle_count': return { line: tv('{n} of {of} whistles.', { n: whistles[cookerStep] || 0, of: targetOf(cookerStep) }) };
      case 'whistle_target': {
        const n = Math.max(1, Math.min(15, Math.round(action.count) || 0));
        setCounters(c => new Set(c).add(cookerStep));
        setTargets(tm => ({ ...tm, [cookerStep]: n }));
        return { line: tv("Okay, {n} whistles.", { n }) };
      }
      case 'listen_whistles': {
        const k = action.step ?? i;
        setCounters(c => new Set(c).add(k)); setWatch(k);
        return { line: tv("Listening for whistles. I will tell you after {targetOf}.", { targetOf: targetOf(k) }) };
      }
      case 'finish':
        if (!last) return { line: tv("There are {value} more steps to go.", { value: steps.length - i - 1 }) };
        stopSpeaking(); setFinishing(true); return { line: '' };
      case 'check':
        if (!aiStatus.ai) return { line: tv("The camera check needs the AI, and it is switched off.") };
        setCamOpen(true); setCheckRequest(n => n + 1);
        return { line: tv("Let me look.") };
      case 'quiet': setAlarm(null); stopSpeaking(); return { line: '' };
      case 'slower': case 'faster': {
        const rate = Math.max(0.6, Math.min(1.4, (Number(prefs.voiceRate) || 0.95) + (action.type === 'slower' ? -0.15 : 0.15)));
        if (setPrefs) setPrefs(p => ({ ...p, voiceRate: Math.round(rate * 100) / 100 }));
        return { line: action.type === 'slower' ? tv("Okay, I will speak slower.") : tv("Okay, I will speak faster.") };
      }
      case 'help': return { line: tv(HELP) };
      default: return null;
    }
  };
  // Does what was asked, and says so: the answer first (the AI's, or the recipe's), then the step it moved to, read out, then
  // what Chef offers for that step. An answer replaces the app's own "Timer started..." (it already says what was done).
  const carryOut = (actions, said = '', { chat = false, offering = null } = {}) => {
    const lines = [said];
    let moved = null;
    for (const action of actions) {
      const out = perform(action);
      if (!out) continue;
      if (out.step != null) moved = out.step;
      else if (!said) lines.push(out.line);
    }
    let offered = offering;
    if (moved != null) {
      lines.push(stepLine(moved));
      const o = offered ? null : offerFor(moved);
      if (o) { lines.push(o.ask); offered = o.action; }
    }
    reply(lines, { offering: offered, chat });
  };

  // What the phone shouldn't settle by itself goes to the server: Python answers from the recipe, or the AI, which follows the
  // conversation (kitchen/cooking.py). `fallback`: the phone's own idea of what was meant, for when the server can't do better.
  // One at a time.
  const asking = useRef(false);
  const ask = async (said, heard, { maybe = false, fallback = null } = {}) => {
    const now = () => stateRef.current;
    if (asking.current) { note('you', heard, true); return; } // heard, but still busy with the last one
    asking.current = true;
    const before = history.current.slice(-6).map(({ who, text }) => ({ who, text }));
    const id = note('you', heard);
    const own = () => now().carryOut(fallback.action ? [fallback.action] : [], fallback.action ? '' : fallback.say);
    setVoice(v => ({ ...v, thinking: true }));
    try {
      const r = await api('cook/voice', { text: said, ...cooking(), history: before, maybe,
        timers: running.map(tm => ({ label: tm.label, left: Math.round((tm.endsAt - Date.now()) / 1000) })),
        whistles: { count: whistles[cookerStep] || 0, target: hasCounter(cookerStep) ? targetOf(cookerStep) : 0 } });
      if (r.ignore) { if (fallback) own(); else unnote(id); return; }
      if (r.source === 'none' && fallback) { own(); return; } // no AI (or it's busy): the phone's idea beats "didn't catch that"
      const actions = Array.isArray(r.actions) ? r.actions : r.action ? [r.action] : [];
      now().carryOut(actions, r.say, { chat: true, offering: r.offer || null });
    } catch (err) {
      if (fallback) own();
      else now().reply([err.status ? err.message : now().tv("I couldn't reach Ballava. Check the internet and try again.")]);
    } finally {
      asking.current = false;
      setVoice(v => ({ ...v, thinking: false }));
    }
  };
  // What this step is about (its words, the dish's ingredients): talk about it is probably for Chef.
  const topic = () => [step.text, stepSaid(i), ...(recipe.ingredients || []).map(it => `${lineName(it)} ${(it.options || []).join(' ').replace(/_/g, ' ')}`)].join(' ');
  stateRef.current = { i, ask, say, tv, voiceLang, heardWhistle, watch, note, reply, carryOut, offerFor, topic, offer, chatting, ai: !!aiStatus.ai,
    alarm: !!alarm, info: { i, n: steps.length, step, last, timersRunning: running.length > 0 } };

  // Read aloud: the step, once its words in the voice language are here (straight away for the app's own words), and again
  // in a newly picked language. Switching it off stops the voice.
  const wasReading = useRef(readAloud);
  useEffect(() => {
    if (readAloud && !translating) say(stepLine(i));
    else if (!readAloud && wasReading.current) stopSpeaking();
    wasReading.current = readAloud;
  }, [readAloud, translating, voiceLang]);

  // Hands-free: talk to Chef while your hands are busy, in your own words, in the app's language (English, Hindi, Telugu or
  // Tamil). Said briefly, the everyday things happen at once on the phone (src/handsfree.js); anything else that's for Chef
  // goes to the server, which follows the conversation. Talk that isn't for us is left alone.
  const [voice, setVoice] = useState({ state: 'off', thinking: false }); // state: off | starting | listening | error
  useEffect(() => {
    if (!handsFree || !SpeechRec) { setVoice({ state: 'off', thinking: false }); setTalk([]); history.current = []; offer.current = null; return undefined; }
    let stopped = false, rec = null, retry = null, failures = 0, last = { said: '', at: 0 };
    // `heard`: what speech recognition is surest of; `others`: its other guesses, for a command it wasn't sure of.
    const act = (heard, others = []) => {
      const s = stateRef.current;
      const { wake, said } = withoutWakeWord(heard); // "Chef, ..." is always for us
      if (wake && !said) { s.note('you', heard); s.reply([s.tv("Yes?")], { chat: true }); return; }
      // The answer to what Chef just asked: "Shall I start a timer for 5 minutes?" "Haan, kar do."
      const answer = answerTo(said);
      const offered = s.offer.current && Date.now() < s.offer.current.until ? s.offer.current.action : null;
      if (answer && offered) {
        s.note('you', heard);
        if (answer === 'yes') s.carryOut([offered]); else s.reply([s.tv("Okay.")]);
        return;
      }
      if (answer === 'yes' && s.alarm) { s.note('you', heard); s.carryOut([{ type: 'quiet' }]); return; } // "OK" to the whistle alarm
      const directed = soundsDirected(said, wake);
      const words = said.split(/\s+/).length;
      // A long sentence that isn't a question or a request is never a command, even with "back" or "next" in it.
      const local = words > 6 && !directed ? null : understand(said, s.info)
        || (directed ? null : others.map(o => withoutWakeWord(o).said).filter(o => o && o.split(/\s+/).length <= 6).map(o => understand(o, s.info)).find(Boolean));
      // Said briefly, the everyday things happen at once. Longer, or several things at once, and the AI works out what was
      // meant (with the phone's own idea to fall back on).
      if (local && (!s.ai || (words <= 6 && !severalThings(said)))) {
        s.note('you', heard);
        s.carryOut(local.action ? [local.action] : [], local.action ? '' : local.say);
        return;
      }
      // A question or a request, an answer to Chef, or talk about this step or the dish's ingredients.
      if (local || directed || Date.now() < s.chatting.current || talksAbout(said, s.topic())) {
        s.ask(said, heard, { maybe: !local && !directed, fallback: local });
        return;
      }
      s.note('you', heard, true); // heard, but not for Chef
    };
    // The microphone hears the app's own voice too. While we're reading aloud, what was heard is often our voice, the
    // cook's, or both run together ("...cook until soft next"). Returns what to act on, or null for our own voice.
    const fromTheCook = heard => {
      const ours = ourVoice();
      if (!ours || withoutWakeWord(heard).wake) return heard; // "Chef, ..." is always the cook
      const { mine, share, count } = withoutOurVoice(heard, ours);
      if (!mine) return null; // all our own words
      if (count <= 3) return heard; // short, and not all ours: "next", "stop", "how much dal"
      const info = stateRef.current.info;
      // Mostly the cook's words: a command said over our voice ("go to step 4", "timer one and a half minutes").
      if (share >= 0.5 && count <= 6 && understand(heard, info)?.action) return heard;
      // Mostly our voice, with a short command added on: just the command.
      if (mine.split(' ').length <= 3 && understand(mine, info)?.action) return mine;
      return null; // a question over our voice needs "Chef, ..." so we never answer ourselves
    };
    const begin = () => {
      if (stopped) return;
      const seen = new Map(); // result number -> {text, at}, for this listener
      let started = false;
      rec = new SpeechRec(); // a fresh recogniser each time is more reliable, especially on Android
      // In the voice language when the phone understands commands in it (English, Hindi, Telugu, Tamil), else the app's.
      const { voiceLang: vl } = stateRef.current;
      rec.lang = speechLang(hasWords(vl) ? vl : currentLang()); // hi-IN, te-IN, ta-IN or en-IN
      rec.continuous = !ANDROID; rec.interimResults = false; rec.maxAlternatives = 3;
      rec.onstart = () => { started = true; setVoice(v => ({ ...v, state: 'listening' })); };
      rec.onresult = e => {
        failures = 0;
        for (let k = e.resultIndex ?? 0; k < e.results.length; k++) {
          const result = e.results[k];
          if (result.isFinal === false) continue;
          const heard = String(result[0]?.transcript || '').trim().toLowerCase();
          // Some browsers hand over a result again, or again with more words added on: only what's new counts.
          const before = seen.get(k), now = Date.now();
          seen.set(k, { text: heard, at: now });
          const again = before && now - before.at < 3000 && (heard === before.text || heard.startsWith(before.text + ' '));
          const fresh = again ? heard.slice(before.text.length).trim() : heard;
          // ...and Chrome on Android can hand over the same words twice, as a new result.
          if (!fresh || fresh.split(/\s+/).length > 25 || (fresh === last.said && now - last.at < 1500)) continue;
          last = { said: fresh, at: now };
          const said = fromTheCook(fresh);
          if (!said) continue;
          if (ourVoice()) stopSpeaking(); // the cook is talking: stop and listen
          const others = again ? [] : Array.from({ length: Math.min(3, result.length || 0) }, (_, a) => String(result[a]?.transcript || '').trim()).slice(1).filter(Boolean);
          act(said, others);
        }
      };
      rec.onerror = ev => {
        // Silence and being stopped are normal. Anything else (the network, say) waits a little longer each time.
        if (!['no-speech', 'aborted'].includes(ev.error)) failures += 1;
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
      // Browsers stop listening after a pause (and on Android, after every sentence): start again straight away, so
      // nothing the cook says is missed. After a failure (no network, a listener that never started), wait a little longer each time.
      rec.onend = () => {
        if (stopped) return;
        if (!started) failures += 1;
        retry = setTimeout(begin, failures ? Math.min(5000, 500 * failures) : 250);
      };
      try { setVoice(v => ({ ...v, state: 'starting' })); rec.start(); } catch { failures += 1; retry = setTimeout(begin, 1000); }
    };
    begin();
    const s = stateRef.current, o = s.offerFor(s.i);
    s.reply([s.tv("Hands-free is on. Just talk to me while you cook."), o?.ask], { offering: o?.action });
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
      if (rings % 3 === 0) say(tv("That's {n} whistles. Turn off the stove now, and let the pressure drop on its own.", { n }));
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

      <div className="step-swipe" onTouchStart={e => { const p = e.touches[0]; swipe.current = e.touches.length === 1 ? [p.clientX, p.clientY] : null; }}
        onTouchEnd={e => {
          const from = swipe.current, p = e.changedTouches[0];
          swipe.current = null;
          if (!from) return;
          const dx = p.clientX - from[0], dy = p.clientY - from[1];
          if (Math.abs(dx) > 60 && Math.abs(dx) > Math.abs(dy) * 1.5 && (dx < 0 ? !last : i > 0)) goTo(dx < 0 ? i + 1 : i - 1);
        }}>
        <div className="step-num">{t('Step {n} of {of}', { n: i + 1, of: steps.length })}</div>
        <p className="step-text" aria-live="polite"><span key={i} className={'step-in ' + way}>{tText(step.text)}</span></p>
      </div>
      {/* Hands-free: the conversation with Chef, right under the step it's about. */}
      {handsFree && (
        <div className={'voice-status ' + voice.state}>
          <div className="voice-state" role="status">
            <span className="voice-dot" aria-hidden="true" />
            {voice.thinking ? t("Thinking…") : voice.state === 'listening' ? t("Listening…") : voice.state === 'starting' ? t("Starting the microphone…") : t("Microphone off")}
          </div>
          {/* The conversation so far: the last few things said, yours on the right. Faded: heard, but not for Chef. */}
          {(talk.length > 0 || voice.thinking) && (
            <div className="voice-talk" aria-live="polite">
              {talk.map(e => <p key={e.id} className={'said ' + e.who + (e.dim ? ' dim' : '')}>{e.who === 'you' ? `“${e.text}”` : e.text}</p>)}
              {voice.thinking && <p className="said chef typing" aria-hidden="true"><i /><i /><i /></p>}
            </div>
          )}
        </div>
      )}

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
            if (!r.say || !(reading || auto || !r.verdict)) return;
            const line = r.label ? `${r.label}. ${r.say}` : r.say;
            say(line);
            if (handsFree) note('chef', line);
          }}
          onClose={() => { setCamOpen(false); setCheckRequest(0); }} />
      ) : aiStatus.ai && (
        <button className="btn ghost cam-btn" onClick={() => setCamOpen(true)}>{t("📷 Is it done? Check with the camera")}</button>
      )}

      <div className="cook-tools">
        {!hasCounter(i) && <button className="btn link small-btn" onClick={() => setCounters(c => new Set(c).add(i))}>{t("🔔 Count cooker whistles on this step")}</button>}
        <label className="switch"><input type="checkbox" checked={readAloud} onChange={e => setReadAloud(e.target.checked)} /> {t("🔊 Read steps aloud")}</label>
        <label className="voice-lang">{t("Read aloud in")}{' '}
          <select value={voiceLang} onChange={e => setVoiceLang(e.target.value)}>
            {VOICE_LANGS.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </select>
        </label>
        {reading && voiceLang !== 'en' && voiceOnPhone === 'no' && (
          <p className="note info small">{t("This phone has no {language} voice yet. Add one in the phone's settings, under Text-to-speech, or pick another language.", { language: voiceName })}</p>
        )}
        {reading && aiSteps?.lang === voiceLang && aiSteps.loading && <p className="muted small" role="status">{t("Getting the steps in {language}…", { language: voiceName })}</p>}
        {reading && aiSteps?.lang === voiceLang && (aiSteps.off || aiSteps.failed) && (
          <p className="muted small">{aiSteps.off ? t("Reading the steps in {language} needs the AI, so they are read in English.", { language: voiceName })
            : t("Couldn't get the steps in {language}, so they are read in English.", { language: voiceName })}</p>
        )}
        {SpeechRec
          ? <label className="switch"><input type="checkbox" checked={handsFree} onChange={e => setHandsFree(e.target.checked)} /> {t("🎤 Hands-free: just talk to Chef while you cook")}</label>
          : <p className="muted small">{t("Hands-free needs Chrome or Edge (voice commands aren't available in this browser).")}</p>}
      </div>

      <div className="cook-nav">
        <button className="btn ghost big" onClick={() => goTo(i - 1)} disabled={i === 0}>{t("‹ Back")}</button>
        {last
          ? <button className="btn primary big" onClick={() => { stopSpeaking(); setFinishing(true); }}>{t("Done cooking ✓")}</button>
          : <button className="btn primary big" onClick={() => goTo(i + 1)}>{t("Next ›")}</button>}
      </div>

      {showBachao && (
        <Sheet label={t("Bachao: kitchen rescue")} onClose={() => setShowBachao(false)}>{close => (<>
          <div className="row between"><h3>{t("What went wrong?")}</h3><button className="icon-btn" onClick={close} aria-label={t("Close")}>✕</button></div>
          <BachaoList />
        </>)}</Sheet>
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
