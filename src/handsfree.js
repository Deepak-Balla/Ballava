import { t } from './i18n.js';
// Hands-free cooking: what the cook says, turned into something to do.
// The everyday commands are understood right here, instantly, in English and common Hindi words. Anything else that sounds
// meant for us ("how much dal?", "can I use ghee instead?", "chef, skip to the tadka") goes to Python (kitchen/cooking.py),
// which answers from the recipe, or asks the AI when it's switched on. Talk that isn't for us is left alone.
//
// understand() returns { action, say, label } (or null). Actions are the same ones the server may send back:
//   next, back, goto {step}, repeat, timer {seconds, label}, stop_timers, whistle, finish, check
// plus a few that only the phone does: time_left, whistle_count, listen_whistles, quiet, slower, faster, help.

const NUMBER = {
  a: 1, an: 1, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, eleven: 11, twelve: 12,
  fifteen: 15, twenty: 20, thirty: 30, forty: 40, fifty: 50, sixty: 60, half: 0.5,
  ek: 1, do: 2, teen: 3, char: 4, chaar: 4, paanch: 5, panch: 5, chhe: 6, saat: 7, aath: 8, nau: 9, das: 10, pandrah: 15, bees: 20, tees: 30,
  aadha: 0.5, adha: 0.5, dedh: 1.5, dhai: 2.5, dhaai: 2.5,
};
const ORDINAL = {
  first: 1, second: 2, third: 3, fourth: 4, fifth: 5, sixth: 6, seventh: 7, eighth: 8, ninth: 9, tenth: 10,
  pehla: 1, pahla: 1, doosra: 2, dusra: 2, teesra: 3, tisra: 3, chautha: 4,
};
const UNIT = {
  sec: 1, secs: 1, second: 1, seconds: 1, min: 60, mins: 60, minute: 60, minutes: 60, minat: 60, mint: 60,
  hour: 3600, hours: 3600, hr: 3600, hrs: 3600, ghanta: 3600, ghante: 3600,
};
const WAKE = /^(?:hey |hi |ok |okay )?(?:chef|ballava|bhallava|bulava)\b[\s,.!]*/;
const QUESTION = /^(what|whats|what's|how|when|which|why|where|can|could|should|shall|is|are|do|does|did|will|would|kya|kitna|kitni|kitne|kab|kaise|kaun|kahan)\b/;
const REQUEST = /^(tell|give|set|start|make|add|skip|show|read|remind|go|take|turn|batao|bata|bolo|please|i need|i want|help me)\b/;

const numberWord = w => (/^\d+(\.\d+)?$/.test(w) ? Number(w) : NUMBER[w]);

// "two and a half minutes" -> 150, "90 seconds" -> 90, "do minute" -> 120, "5 min 30 sec" -> 330, "half a minute" -> 30.
// Null when no amount of time was said.
export function secondsIn(said) {
  const words = String(said).toLowerCase().replace(/(\d)([a-z])/g, '$1 $2').replace(/[^a-z0-9.\s]/g, ' ').split(/\s+/).filter(Boolean);
  let total = 0, amount = null, found = false;
  for (const w of words) {
    if (UNIT[w]) {
      if (amount != null) { total += amount * UNIT[w]; found = true; }
      amount = null;
      continue;
    }
    if (w === 'and' || (w === 'a' && amount != null)) continue;
    const n = numberWord(w);
    if (n == null) { amount = null; continue; }
    amount = w === 'half' && amount != null ? amount + 0.5 : (amount ?? 0) + n;
  }
  return found && total > 0 ? Math.round(total) : null;
}

// "go to step 3", "step three", "third step", "3rd step", "teesra step" -> 3. Null when no step number was said.
export function stepIn(said) {
  let m = said.match(/\bstep (?:number |no )?([a-z0-9]+)\b/);
  if (m && !['a', 'an', 'half'].includes(m[1])) {
    const n = numberWord(m[1]) ?? ORDINAL[m[1]];
    if (Number.isInteger(n) && n > 0) return n;
  }
  m = said.match(/\b(\d+)(?:st|nd|rd|th)? step\b/);
  if (m) return Number(m[1]);
  m = said.match(/\b([a-z]+) step\b/);
  return (m && ORDINAL[m[1]]) || null;
}

// 150 -> "2 minutes 30 seconds" (to say) and "2 min 30 s" (on the timer).
export function spokenTime(sec) {
  const m = Math.floor(sec / 60), s = sec % 60;
  return [m && (m > 1 ? t('{n} minutes', { n: m }) : t('1 minute')), s && (s > 1 ? t('{n} seconds', { n: s }) : t('1 second'))].filter(Boolean).join(' ');
}
export const shortTime = sec => [Math.floor(sec / 60) && t('{n} min', { n: Math.floor(sec / 60) }), sec % 60 && t('{n} s', { n: sec % 60 })].filter(Boolean).join(' ');

// "chef, how much dal" -> { wake: true, said: 'how much dal' }
export function withoutWakeWord(said) {
  const rest = said.replace(WAKE, '');
  return { wake: rest !== said, said: rest.trim() };
}

// Is it worth asking the server? A question or a request, or anything said after "Chef".
export const soundsDirected = (said, wake) => wake || QUESTION.test(said) || REQUEST.test(said);

/**
 * The instant commands. `s` is what the Cook screen knows: { i, n, step, last, timersRunning }.
 * Returns { action, say, label }, or null when the phone can't tell (a question for the server, or talk that isn't for us).
 */
export function understand(heard, s) {
  const said = heard.replace(/^(?:(?:can|could|would|will) you (?:please )?|please )/, ''); // "can you go back" is "go back"
  const has = re => re.test(said);
  const question = QUESTION.test(said);

  if (has(/\b(stop|cancel|clear|band|bandh|off|remove)\b.*\btimers?\b|\btimers?\b.*\b(stop|cancel|off|band|bandh)\b/)) {
    return { action: { type: 'stop_timers' }, label: t('timers off') };
  }
  if (s.timersRunning && has(/\b(time left|how much time|how long left|how long is left|kitna time|kitni der|time remaining|remaining)\b/)) {
    return { action: { type: 'time_left' }, label: t('time left') };
  }
  if (has(/\b(how many whistles|kitni seeti|kitni siti|whistles (so far|done|left))\b/)) return { action: { type: 'whistle_count' }, label: t('whistles?') };
  if (has(/\b(listen|count|gin)\w* (for |the |to )*(whistles?|seeti|siti|cooker)\b/)) return { action: { type: 'listen_whistles' }, label: t('listening for whistles') };
  if (has(/\b(check|dekho|dekh lo|look at)\b/) || has(/\b(is|are) (it|this|that|they|these|the \w+)( \w+)? (done|ready|cooked|golden|brown|fried)\b/)
    || has(/\b(done|ready|ho gaya|pak gaya|ban gaya) (yet|kya)\b/) || has(/\bkya (ho|pak|ban) gaya\b/)) {
    return { action: { type: 'check' }, label: t('camera check') };
  }
  if (has(/\b(help|commands)\b/)) return { action: { type: 'help' }, label: t('help') };

  const secs = secondsIn(said);
  if ((has(/\b(timer|alarm|remind me)\b/) || (secs && has(/\b(set|start|for|ka|ke liye|lagao|laga)\b/))) && (secs || !question)) {
    const sec = secs || (s.step.minutes ? Math.round(s.step.minutes * 60) : null);
    if (!sec) return { say: t('Say how long, for example: timer 5 minutes.'), label: t('timer?') };
    return { action: { type: 'timer', seconds: sec, label: secs ? '' : t('Step {n}', { n: s.i + 1 }) }, label: t('{time} timer', { time: shortTime(sec) }) };
  }
  const n = stepIn(said);
  if (n && (!question || has(/\b(go|jump|take|move|skip)\b/))) {
    return n > s.n ? { say: t('This recipe has {count} steps.', { count: s.n }), label: t('no step {n}', { n }) } : { action: { type: 'goto', step: n }, label: t('step {n}', { n }) };
  }
  if (question) return null; // "how long?", "what's next?", "how much salt?": the server knows the recipe
  if (has(/\b(first step|start over|start again|from the (start|beginning)|shuru se|restart)\b/)) return { action: { type: 'goto', step: 1 }, label: t('first step') };
  if (has(/\b(last step|final step|aakhri step|akhri step)\b/)) return { action: { type: 'goto', step: s.n }, label: t('last step') };
  if (has(/\b(next|aage|agla|aagla|forward|continue|move on|go ahead|chalo)\b/)) return { action: { type: 'next' }, label: t('next step') };
  if (has(/\b(back|previous|peeche|pichla|pichhe)\b/)) return { action: { type: 'back' }, label: t('previous step') };
  if (has(/\b(repeat|again|dobara|phir se|say that|pardon)\b|^read$|\bread (it|that|the step|this)\b/)) return { action: { type: 'repeat' }, label: t('repeat') };
  if (has(/\b(whistle|whistles|seeti|siti)\b/)) return { action: { type: 'whistle' }, label: t('whistle +1') };
  if (has(/\b(done|finish|finished|khatam|ho gaya|complete)\b/)) return { action: { type: 'finish' }, label: s.last ? t('finish') : t('not yet') };
  if (has(/\b(stop|quiet|chup|pause|shut up|bas|stove is off|turned (it )?off|switched (it )?off|band kar diya)\b/)) return { action: { type: 'quiet' }, label: t('quiet') };
  if (has(/\b(slower|slow down|dheere|dheeme|aaram se)\b/)) return { action: { type: 'slower' }, label: t('slower') };
  if (has(/\b(faster|speed up|quicker|jaldi|tez)\b/)) return { action: { type: 'faster' }, label: t('faster') };
  return null;
}

export const HELP = 'Say next, back, step 3, repeat, timer 5 minutes, stop timer, whistle, listen for whistles, is it done, slower, or done. '
  + 'Or just ask, like: how much dal, what is next, or what can I use instead of ghee.';
