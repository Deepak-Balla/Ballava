import { t } from './i18n.js';
// Hands-free cooking: what the cook says, turned into something to do. It's a conversation with Chef, in your own words:
// - The everyday things, said briefly ("next", "timer 5 minutes", "go to step 4"), are understood right here, instantly.
// - Anything longer, several things at once, questions, and what the cook just tells Chef ("the onions are golden") go to
//   the server, which follows the conversation (with the AI, when it's on).
// - Chef offers what a step needs ("Shall I start a timer for 5 minutes?"), and a plain yes or no answers it (answerTo).
// The phone understands English, Hinglish, Hindi, Telugu and Tamil. With the app in
// Hindi, Telugu or Tamil the phone listens in that language, and speech recognition writes what it hears in that script,
// English words included ('नेक्स्ट', 'టైమర్', 'ஸ்டெப்'), so those are understood too. Anything else that sounds meant for us
// ("how much dal?", "नमक कितना डालूं?", "నెయ్యి బదులు నూనె వాడొచ్చా?", "chef, skip to the tadka") goes to Python
// (kitchen/cooking.py), which answers from the recipe, or asks the AI when it's switched on. Talk that isn't for us is left alone.
//
// understand() returns { action, say, label } (or null). Actions are the same ones the server may send back:
//   next, back, goto {step}, repeat, timer {seconds, label}, stop_timers, whistle, whistle_target {count}, listen_whistles,
//   finish, check, quiet, slower, faster
// plus a few that only the phone does: time_left, whistle_count, help.

const NUMBER = {
  a: 1, an: 1, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, eleven: 11, twelve: 12,
  fifteen: 15, twenty: 20, thirty: 30, forty: 40, fifty: 50, sixty: 60, half: 0.5,
  ek: 1, do: 2, teen: 3, char: 4, chaar: 4, paanch: 5, panch: 5, chhe: 6, saat: 7, aath: 8, nau: 9, das: 10, pandrah: 15, bees: 20, tees: 30,
  aadha: 0.5, adha: 0.5, dedh: 1.5, dhai: 2.5, dhaai: 2.5,
  // Hindi
  'एक': 1, 'दो': 2, 'तीन': 3, 'चार': 4, 'पांच': 5, 'पाँच': 5, 'छह': 6, 'छः': 6, 'छे': 6, 'सात': 7, 'आठ': 8, 'नौ': 9, 'दस': 10,
  'बारह': 12, 'पंद्रह': 15, 'पन्द्रह': 15, 'बीस': 20, 'पच्चीस': 25, 'तीस': 30, 'चालीस': 40, 'पैंतालीस': 45, 'पचास': 50, 'साठ': 60,
  'आधा': 0.5, 'आधे': 0.5, 'आधी': 0.5, 'डेढ': 1.5, 'ढाई': 2.5,
  // Telugu
  'ఒక': 1, 'ఒకటి': 1, 'రెండు': 2, 'మూడు': 3, 'నాలుగు': 4, 'ఐదు': 5, 'అయిదు': 5, 'ఆరు': 6, 'ఏడు': 7, 'ఎనిమిది': 8, 'తొమ్మిది': 9,
  'పది': 10, 'పన్నెండు': 12, 'పదిహేను': 15, 'ఇరవై': 20, 'పాతిక': 25, 'ముప్పై': 30, 'నలభై': 40, 'యాభై': 50, 'అరవై': 60, 'అర': 0.5,
  // Tamil
  'ஒரு': 1, 'ஒன்று': 1, 'இரண்டு': 2, 'ரெண்டு': 2, 'மூன்று': 3, 'மூணு': 3, 'நான்கு': 4, 'நாலு': 4, 'ஐந்து': 5, 'அஞ்சு': 5, 'ஆறு': 6,
  'ஏழு': 7, 'எட்டு': 8, 'ஒன்பது': 9, 'பத்து': 10, 'பன்னிரண்டு': 12, 'பதினைந்து': 15, 'இருபது': 20, 'முப்பது': 30, 'நாற்பது': 40,
  'ஐம்பது': 50, 'அறுபது': 60, 'அரை': 0.5, 'ஒன்றரை': 1.5, 'இரண்டரை': 2.5, 'ரெண்டரை': 2.5, 'மூன்றரை': 3.5, 'மூணரை': 3.5,
};
const ORDINAL = {
  first: 1, second: 2, third: 3, fourth: 4, fifth: 5, sixth: 6, seventh: 7, eighth: 8, ninth: 9, tenth: 10,
  pehla: 1, pahla: 1, doosra: 2, dusra: 2, teesra: 3, tisra: 3, chautha: 4,
  'पहला': 1, 'पहले': 1, 'पहली': 1, 'दूसरा': 2, 'दूसरे': 2, 'दूसरी': 2, 'तीसरा': 3, 'तीसरे': 3, 'तीसरी': 3, 'चौथा': 4, 'चौथे': 4,
  'पांचवां': 5, 'पांचवें': 5, 'पांचवे': 5, 'पाँचवाँ': 5, 'पाँचवें': 5, 'छठा': 6, 'छठे': 6, 'सातवां': 7, 'सातवें': 7, 'आठवां': 8, 'आठवें': 8,
  'మొదటి': 1, 'రెండో': 2, 'రెండవ': 2, 'మూడో': 3, 'మూడవ': 3, 'నాలుగో': 4, 'నాలుగవ': 4, 'ఐదో': 5, 'ఐదవ': 5, 'ఆరో': 6, 'ఆరవ': 6,
  'ఏడో': 7, 'ఏడవ': 7, 'ఎనిమిదో': 8, 'ఎనిమిదవ': 8,
  'முதல்': 1, 'முதலாவது': 1, 'முதலாம்': 1, 'இரண்டாவது': 2, 'ரெண்டாவது': 2, 'இரண்டாம்': 2, 'மூன்றாவது': 3, 'மூணாவது': 3,
  'மூன்றாம்': 3, 'நான்காவது': 4, 'நாலாவது': 4, 'நான்காம்': 4, 'ஐந்தாவது': 5, 'அஞ்சாவது': 5, 'ஐந்தாம்': 5, 'ஆறாவது': 6, 'ஆறாம்': 6,
  'ஏழாவது': 7, 'எட்டாவது': 8,
};
const UNIT = {
  sec: 1, secs: 1, second: 1, seconds: 1, min: 60, mins: 60, minute: 60, minutes: 60, minat: 60, mint: 60,
  hour: 3600, hours: 3600, hr: 3600, hrs: 3600, ghanta: 3600, ghante: 3600,
};
// Hindi, Telugu and Tamil add endings to a unit ('నిమిషాల', 'நிமிடத்துக்கு'): what it starts with is enough.
const UNIT_START = [['मिनट', 60], ['मिनिट', 60], ['सेकंड', 1], ['सेकेंड', 1], ['घंट', 3600], ['నిమిష', 60], ['నిముష', 60], ['మినిట్', 60],
  ['సెకన', 1], ['సెకండ', 1], ['గంట', 3600], ['நிமிட', 60], ['நிமிஷ', 60], ['மினிட்', 60], ['வினாடி', 1], ['விநாடி', 1], ['நொடி', 1],
  ['செகண்ட்', 1], ['மணி', 3600]];
const unitOf = w => UNIT[w] || UNIT_START.find(([start]) => w.startsWith(start))?.[1];

// Words, in any script: a match is a whole word (or, with X after it, a word and its endings).
const L = '[\\p{L}\\p{M}\\p{N}]';
const X = '[\\p{L}\\p{M}]*';
const anyOf = (...lists) => new RegExp(`(?<!${L})(?:${lists.join('|')})(?!${L})`, 'u');

const STOP = anyOf('stop|cancel|clear|band|bandh|off|remove', 'बंद|रोको|रोक दो|हटाओ|हटा दो|कैंसल|स्टॉप|ऑफ',
  `ఆప${X}|ఆఫ్|క్యాన్సిల్|స్టాప్|తీసే${X}`, `நிறுத்த${X}|நிறுத்து${X}|ஆஃப்|கேன்சல்|ஸ்டாப்`);
const TIMER = anyOf('timers?|alarm', 'टाइमर|अलार्म', `టైమర్${X}|అలారం|అలార్మ్`, `டைமர்${X}|அலாரம்${X}`);
const TIME = anyOf('time', 'समय|टाइम|देर', `సమయం|టైం|టైమ్|సేపు|ఎంతసేపు`, 'நேரம்|டைம்');
const LEFT = anyOf('left|remaining|baaki|bacha', 'बचा|बची|बाकी', `మిగిల${X}|ఇంకా|ఇంక`, 'மீதி|இன்னும்|பாக்கி');
const HOW_MUCH = anyOf('कितना|कितनी|कितने', `ఎంత${X}|ఎన్ని`, 'எவ்வளவு|எவ்ளோ|எத்தனை');
const WHISTLE = anyOf('whistles?|seeti|siti', 'सीटी|सीटियां|सीटियाँ|व्हिसल|विसल', `విజిల్${X}|కూత${X}`, `விசில்${X}`);
const LISTEN = anyOf(`गिन${X}|सुन${X}`, `లెక్క${X}|విన${X}|విను`, `எண்ண${X}|எண்ணு${X}|கேள${X}|கவனி${X}`);
const CHECK = anyOf('चेक|देखो|देख लो|देखिए|क्या (?:हो|पक|बन|गल) गया|(?:हो|पक|बन|गल) गया क्या|तैयार है क्या|रेडी है क्या',
  `చెక్|చూడు|చూడండి|అయిందా|ఉడికిందా|వేగిందా|రెడీనా|రెడీ అయిందా`, 'செக்|பாரு|பாருங்க|பாருங்கள்|ஆச்சா|வெந்துடுச்சா|வெந்துச்சா|வெந்ததா|ரெடியா');
const HELP_WORDS = anyOf('help|commands', 'मदद|हेल्प', 'సహాయం|హెల్ప్', 'உதவி|ஹெல்ப்');
const SET = anyOf('set|start|for|ka|ke liye|lagao|laga', 'का|की|के लिए|लगाओ|लगा दो|लगाइए|सेट|शुरू', `పెట్ట${X}|పెట్టు|సెట్|మొదలు${X}`,
  `வை|வைங்க|வையுங்க${X}|செட்|ஆரம்பி${X}|தொடங்கு${X}`);
const GO = anyOf('go|jump|take|move|skip', 'जाओ|जाइए|चलो|ले चलो', `వెళ్${X}|వెళ్ళు|వెళ్లు`, `போ|போங்க${X}|செல்${X}`);
const FIRST = anyOf('first step|start over|start again|from the (?:start|beginning)|shuru se|restart', 'शुरू से|फिर से शुरू|पहला स्टेप|पहले स्टेप',
  `మొదటి నుండి|మొదటి నుంచి|మొదటి (?:స్టెప్|దశ)${X}|మళ్ళీ మొదలు${X}`, `முதலிலிருந்து|ஆரம்பத்திலிருந்து|முதல் (?:ஸ்டெப்|படி)${X}|முதல்ல இருந்து`);
const LAST = anyOf('last step|final step|aakhri step|akhri step', 'आखिरी स्टेप|अंतिम स्टेप|लास्ट स्टेप', `చివరి (?:స్టెప్|దశ)${X}|లాస్ట్ స్టెప్${X}`,
  `கடைசி (?:ஸ்டெப்|படி)${X}|லாஸ்ட் ஸ்டெப்${X}`);
const NEXT = anyOf('next|aage|agla|aagla|forward|continue|move on|go ahead|chalo', 'अगला|अगले|आगे|नेक्स्ट|आगे बढो|चलो',
  `తరువాత${X}|తర్వాత${X}|నెక్స్ట్|ముందుకు|తదుపరి`, `அடுத்த${X}|நெக்ஸ்ட்|தொடர${X}|தொடரு${X}`);
const BACK = anyOf('back|previous|peeche|pichla|pichhe', 'पीछे|पिछला|पिछले|वापस|बैक', 'వెనక్కి|వెనుకకు|వెనక్కు|వెనుక|ముందటి|మునుపటి|బ్యాక్',
  'பின்னால்|பின்னாடி|பின்னே|முந்தைய|முந்தின|பேக்');
const REPEAT = anyOf('repeat|again|dobara|phir se|say that|pardon|read (?:it|that|the step|this)', 'दोबारा|दुबारा|फिर से|फिरसे|रिपीट|फिर बोलो|एक बार और|फिर से पढो',
  'మళ్ళీ|మళ్లీ|రిపీట్|ఇంకోసారి|మరోసారి', 'மீண்டும்|மறுபடியும்|மறுபடி|திரும்ப சொல்லு|திரும்ப சொல்|ரிப்பீட்|இன்னொரு முறை');
const DONE = anyOf('done|finish|finished|khatam|ho gaya|complete', 'खतम|खत्म|हो गया|पूरा हो गया|बन गया|डन|फिनिश|समाप्त',
  'అయిపోయింది|పూర్తయింది|పూర్తి అయింది|పూర్తి|అయింది|డన్|ఫినిష్', 'முடிஞ்சுது|முடிந்தது|முடிச்சாச்சு|முடிந்துவிட்டது|ஆச்சு|டன்|ஃபினிஷ்');
const QUIET = anyOf('stop|quiet|chup|pause|shut up|bas|stove is off|turned (?:it )?off|switched (?:it )?off|band kar diya',
  'चुप|रुको|रुक जाओ|बस|शांत|बंद करो|स्टॉप|पॉज', `ఆగు|ఆగండి|ఆప${X}|నిశ్శబ్దం|చాలు|ఊరుకో|స్టాప్`, `நிறுத்த${X}|நிறுத்து${X}|அமைதி|போதும்|சும்மா இரு|ஸ்டாப்`);
const SLOWER = anyOf('slower|slow down|dheere|dheeme|aaram se', 'धीरे|धीमे|धीमा|आराम से|स्लो', `నెమ్మది${X}|మెల్ల${X}|స్లో`, `மெதுவ${X}|மெல்ல${X}|ஸ்லோ`);
const FASTER = anyOf('faster|speed up|quicker|jaldi|tez', 'जल्दी|तेज|फास्ट', 'త్వరగా|వేగంగా|ఫాస్ట్', `வேகம${X}|சீக்கிரம்|ஃபாஸ்ட்`);
const FLAME = anyOf('flame|aanch|heat|gas|stove', 'आंच|आँच|गैस|फ्लेम', 'మంట|స్టవ్|సెగ|ఫ్లేమ్', 'தீ|அடுப்பு|ஸ்டவ்|ஃப்ளேம்'); // "धीमी आंच": the stove, not my voice

const WAKE = new RegExp(`^(?:(?:hey|hi|ok|okay|हे|ओके|హే|ఓకే|ஹே|ஓகே) )?(?:chef|ballava|bhallava|bulava|शेफ|बल्लवा|बल्लव|भल्लवा|`
  + `షెఫ్|చెఫ్|బల్లవ|బల్లావ|ஷெஃப்|செஃப்|ஷெப்|செப்|பல்லவா)(?!${L})[\\s,.!]*`, 'u');
// A question: in English it starts the sentence; in Hindi, Telugu and Tamil the question word can be anywhere ("नमक कितना डालूं"),
// and a Telugu or Tamil yes-or-no question ends in -ా / -ா ("వాడొచ్చా", "போடலாமா").
const QUESTION = /^(what|whats|what's|how|when|which|why|where|can|could|should|shall|is|are|do|does|did|will|would|kya|kitna|kitni|kitne|kab|kaise|kaun|kahan)\b/;
const QUESTION_ANYWHERE = anyOf('क्या|कितना|कितनी|कितने|कब|कैसे|कौन|कौनसा|कहां|कहाँ|क्यों|किस',
  `ఏమి|ఏం|ఏంటి|ఏమిటి|ఎంత${X}|ఎన్ని|ఎప్పుడు|ఎలా|ఏది|ఎక్కడ|ఎందుకు|ఏ`, `என்ன|எவ்வளவு|எவ்ளோ|எத்தனை|எப்போ${X}|எப்ப|எப்படி|எது|எங்கே|ஏன்|எந்த`);
const YES_NO = /(?:చ్చా|ందా|ాలా|ారా|ానా|லாமா|ணுமா|ச்சா|ததா|ுமா|ியா|ாமா)$/u;
const REQUEST = /^(tell|give|set|start|make|add|skip|show|read|remind|go|take|turn|batao|bata|bolo|please|i need|i want|help me)\b/;
const REQUEST_ANYWHERE = anyOf('बताओ|बताइए|बता दो|बोलो|दिखाओ|लगाओ|लगा दो|करो|कीजिए|कर दो|चाहिए|सकते|सकती|सकता|डालूं|डालूँ|डालें',
  `చెప్ప${X}|చూపించ${X}|పెట్ట${X}|కావాలి|వేయాలా|వాడొచ్చా`, `சொல்லு${X}|சொல்லுங்க${X}|காட்டு${X}|வையுங்க${X}|வேண்டும்|வேணும்|போடலாமா|போடணுமா`);

// A short answer to what Chef just asked: "yes please", "haan kar do", "సరే", "no, not now", "வேண்டாம்".
const YES = anyOf('yes|yeah|yep|yup|ya|sure|ok|okay|alright|all right|do it|go ahead|of course|why not|haan|han|haa|haanji|theek hai|thik hai|kar do|chalo',
  'हां|हाँ|हा|हांजी|ठीक है|कर दो|करो|चलो|बिल्कुल|ओके|यस', 'అవును|ఔను|సరే|ఓకే|యస్|ఎస్|చేయి|చెయ్యి|పెట్టు|కానివ్వు|తప్పకుండా',
  'ஆமா|ஆமாம்|சரி|ஓகே|எஸ்|பண்ணு|போடு|வை|கண்டிப்பா');
const NO = anyOf('no|nope|nah|not now|not yet|later|leave it|skip it|nahi|nahin|na|mat', 'नहीं|नही|ना|नो|मत|अभी नहीं|रहने दो|बाद में',
  'వద్దు|వొద్దు|లేదు|నో|ఇప్పుడు కాదు|అక్కర్లేదు', 'இல்ல|இல்லை|வேண்டாம்|வேணாம்|நோ|அப்புறம்');
const POLITE = anyOf('please|thanks|thank you|ji|chef', 'जी|प्लीज|धन्यवाद|शुक्रिया', 'అండి|ప్లీజ్|థాంక్స్', 'ப்ளீஸ்|நன்றி');
// More than one thing at once ("next, and start the timer"): the AI sorts that out, when it's on.
const AND = anyOf('and|then|also|after that|plus', 'और|उसके बाद|साथ में', 'మరియు|ఆ తర్వాత|కూడా', 'அப்புறம்|பிறகு|மற்றும்|அப்பறம்');
// Little words that say nothing about the cooking, for talksAbout.
const COMMON = new Set(('the and are was with for this that then now your you its add put take keep cook let make into from over until till '
  + 'about just some more less very too all can will would should does did have has had not yes okay please what how when').split(' ')
  .concat('में है हैं और को की का के से पर तक फिर अब यह वह भी कर करें करो दें दो लें लो हो गया गई रहा रही'.split(' '))
  .concat('మరియు లో ని ను కి కు తో ఇప్పుడు చేయండి వేయండి ఉంది'.split(' '))
  .concat('மற்றும் இல் உடன் இப்போது சேர்க்கவும் போடவும் உள்ளது'.split(' ')));

/** What speech recognition heard, written one way: small letters, plain digits, no nukta or invisible joiners. */
export function tidy(heard) {
  return String(heard || '').normalize('NFD').replace(/[़‌‍]/g, '').normalize('NFC').toLowerCase()
    .replace(/[०-९௦-௯౦-౯]/g, d => String(d.charCodeAt(0) - (d >= '౦' ? 0xc66 : d >= '௦' ? 0xbe6 : 0x966)))
    .replace(/[?!।,]+/g, ' ').replace(/\s+/g, ' ').trim();
}

const numberWord = w => (/^\d+(\.\d+)?$/.test(w) ? Number(w) : NUMBER[w] ?? (w.endsWith('న్నర') ? (NUMBER[w.slice(0, -4)] ?? NaN) + 0.5 : undefined));

// "two and a half minutes" -> 150, "90 seconds" -> 90, "do minute" -> 120, "5 min 30 sec" -> 330, "half a minute" -> 30,
// "पांच मिनट" -> 300, "రెండున్నర నిమిషాలు" -> 150, "ஐந்து நிமிட" -> 300. Null when no amount of time was said.
export function secondsIn(said) {
  const words = tidy(said).replace(/(\d)(\p{L})/gu, '$1 $2').replace(/[^\p{L}\p{M}\p{N}.\s]/gu, ' ').split(/\s+/).filter(Boolean);
  let total = 0, amount = null, found = false, plusHalf = false;
  for (const w of words) {
    const unit = unitOf(w);
    if (unit) {
      if (amount != null) { total += amount * unit; found = true; }
      amount = null;
      continue;
    }
    if (w === 'and' || w === 'और' || (w === 'a' && amount != null)) continue;
    if (w === 'साढे' || w === 'sadhe' || w === 'saade') { plusHalf = true; continue; } // "साढ़े तीन" is three and a half
    let n = numberWord(w);
    if (n == null || Number.isNaN(n)) { amount = null; continue; }
    if (plusHalf) { n += 0.5; plusHalf = false; }
    amount = w === 'half' && amount != null ? amount + 0.5 : (amount ?? 0) + n;
  }
  return found && total > 0 ? Math.round(total) : null;
}

// The app reads a step as 'स्टेप 3', 'దశ 3' or 'படி 3', and people say it back that way too.
const STEP_WORD = w => ['step', 'steps', 'चरण', 'దశ', 'దశకు', 'దశకి', 'படி', 'படிக்கு', 'படியில்'].includes(w)
  || ['स्टेप', 'स्टैप', 'స్టెప్', 'ஸ்டெப்'].some(s => w.startsWith(s));
const NUMBER_SIGN = new Set(['number', 'no', 'नंबर', 'नम्बर', 'నంబర్', 'நம்பர்']);
const ordinalDigits = w => { const m = /^(\d+)(?:st|nd|rd|th|वां|वाँ|वा|वें|वे|వ|వది|வது|ஆவது|ஆம்|ம்)?$/u.exec(w || ''); return m ? Number(m[1]) : null; };

// "go to step 3", "step three", "third step", "3rd step", "teesra step", "स्टेप नंबर 4", "चौथे स्टेप", "3వ స్టెప్‌కి",
// "மூணாவது ஸ்டெப்" -> the step number. Null when no step number was said.
export function stepIn(said) {
  const ws = tidy(said).split(' ');
  for (let k = 0; k < ws.length; k++) {
    if (!STEP_WORD(ws[k])) continue;
    const j = NUMBER_SIGN.has(ws[k + 1]) ? k + 2 : k + 1;
    const after = ws[j];
    if (after && !['a', 'an', 'half'].includes(after)) {
      const n = numberWord(after) ?? ORDINAL[after];
      if (Number.isInteger(n) && n > 0) return n;
    }
    const b = NUMBER_SIGN.has(ws[k - 1]) ? k - 2 : k - 1;
    const before = ws[b];
    if (before) {
      const n = ORDINAL[before] ?? ordinalDigits(before) ?? (b < k - 1 ? numberWord(before) : null); // "तीन नंबर स्टेप"
      if (Number.isInteger(n) && n > 0) return n;
    }
  }
  return null;
}

// 150 -> "2 minutes 30 seconds" (to say, in the language `tr` gives) and "2 min 30 s" (on the timer).
export function spokenTime(sec, tr = t) {
  const m = Math.floor(sec / 60), s = sec % 60;
  return [m && (m > 1 ? tr('{n} minutes', { n: m }) : tr('1 minute')), s && (s > 1 ? tr('{n} seconds', { n: s }) : tr('1 second'))].filter(Boolean).join(' ');
}
export const shortTime = sec => [Math.floor(sec / 60) && t('{n} min', { n: Math.floor(sec / 60) }), sec % 60 && t('{n} s', { n: sec % 60 })].filter(Boolean).join(' ');

// "chef, how much dal" -> { wake: true, said: 'how much dal' }
export function withoutWakeWord(heard) {
  const said = tidy(heard);
  const rest = said.replace(WAKE, '');
  return { wake: rest !== said, said: rest.trim() };
}

const wordsOf = text => tidy(text).replace(/[^\p{L}\p{M}\p{N}\s]/gu, ' ').split(' ').filter(Boolean);
// The same word, or nearly ('minute' and 'minutes', 'onion' and 'onions'): speech recognition doesn't always write a word
// exactly the way the app said it.
const sameWord = (a, b) => {
  if (a === b) return true;
  const shorter = Math.min(a.length, b.length);
  if (shorter < 5) return false;
  let k = 0;
  while (k < shorter && a[k] === b[k]) k++;
  return k >= Math.ceil(shorter * 0.8);
};

/**
 * While the app reads aloud, the microphone hears its voice as well as the cook's, often in one go ("...fry until golden next").
 * `ours` is what the app is saying. Returns { mine, share, count }: the words that weren't ours, what part of all the words
 * they are (1: all the cook's, 0: all our own voice), and how many words were heard.
 */
export function withoutOurVoice(heard, ours) {
  const all = wordsOf(heard);
  if (!ours || !all.length) return { mine: all.join(' '), share: 1, count: all.length };
  const said = wordsOf(ours);
  const mine = all.filter(w => !said.some(s => sameWord(w, s)));
  return { mine: mine.join(' '), share: mine.length / all.length, count: all.length };
}

/** "yes", "no", or null when it's more than a plain answer ("yes, and go to step 4" is a request of its own). */
export function answerTo(heard) {
  const said = tidy(heard);
  if (!said || said.split(' ').length > 5) return null;
  const left = re => said.replace(new RegExp(re.source, 'gu'), ' ').replace(new RegExp(POLITE.source, 'gu'), ' ').trim();
  if (NO.test(said) && !left(NO)) return 'no';
  if (YES.test(said) && !left(YES)) return 'yes';
  return null;
}

/** Several things asked at once: "go to the next step and start a timer". ("One and a half minutes" is one thing.) */
export const severalThings = heard => {
  const said = tidy(heard).replace(/\band a half\b/g, '');
  return said.split(' ').length >= 4 && AND.test(said);
};

/** Does what was said share a real word with `text` (this step, the ingredients)? "The onions are golden" is about a step that
 * says "add the onion": probably meant for Chef, even without a question. */
export function talksAbout(heard, text) {
  const real = w => w.length >= 3 && !COMMON.has(w) && !/^\d+$/.test(w);
  const theirs = wordsOf(heard).filter(real);
  if (!theirs.length) return false;
  const ours = wordsOf(text).filter(real);
  return theirs.some(w => ours.some(o => sameWord(w, o)));
}

const isQuestion = said => QUESTION.test(said) || QUESTION_ANYWHERE.test(said) || YES_NO.test(said);

// Is it worth asking the server? A question or a request, or anything said after "Chef".
export const soundsDirected = (said, wake) => wake || isQuestion(said) || REQUEST.test(said) || REQUEST_ANYWHERE.test(said);

/**
 * The instant commands. `s` is what the Cook screen knows: { i, n, step, last, timersRunning }.
 * Returns { action, say, label }, or null when the phone can't tell (a question for the server, or talk that isn't for us).
 */
export function understand(heard, s) {
  const said = tidy(heard).replace(/^(?:(?:can|could|would|will) you (?:please )?|please )/, ''); // "can you go back" is "go back"
  const has = re => re.test(said);
  const question = isQuestion(said);
  const short = said.split(' ').length <= 4;

  if (has(STOP) && has(TIMER)) return { action: { type: 'stop_timers' }, label: t('timers off') };
  if (s.timersRunning && (has(/\b(time left|how much time|how long left|how long is left|kitna time|kitni der|time remaining|remaining)\b/)
    || (has(TIME) && (has(LEFT) || has(HOW_MUCH))))) {
    return { action: { type: 'time_left' }, label: t('time left') };
  }
  if (has(/\b(how many whistles|kitni seeti|kitni siti|whistles (so far|done|left))\b/) || (has(WHISTLE) && has(HOW_MUCH))) {
    return { action: { type: 'whistle_count' }, label: t('whistles?') };
  }
  if (has(/\b(listen|count|gin)\w* (for |the |to )*(whistles?|seeti|siti|cooker)\b/) || (has(WHISTLE) && has(LISTEN))) {
    return { action: { type: 'listen_whistles' }, label: t('listening for whistles') };
  }
  if (has(/\b(check|dekho|dekh lo|look at)\b/) || has(/\b(is|are) (it|this|that|they|these|the \w+)( \w+)? (done|ready|cooked|golden|brown|fried)\b/)
    || has(/\b(done|ready|ho gaya|pak gaya|ban gaya) (yet|kya)\b/) || has(/\bkya (ho|pak|ban) gaya\b/) || has(CHECK)) {
    return { action: { type: 'check' }, label: t('camera check') };
  }
  if (has(HELP_WORDS) && short) return { action: { type: 'help' }, label: t('help') };

  const secs = secondsIn(said);
  if ((has(TIMER) || has(/\bremind me\b/) || (secs && has(SET))) && (secs || !question)) {
    const sec = secs || (s.step.minutes ? Math.round(s.step.minutes * 60) : null);
    if (!sec) return { say: t('Say how long, for example: timer 5 minutes.'), label: t('timer?') };
    return { action: { type: 'timer', seconds: sec, label: secs ? '' : t('Step {n}', { n: s.i + 1 }) }, label: t('{time} timer', { time: shortTime(sec) }) };
  }
  const n = stepIn(said);
  if (n && (!question || has(GO))) {
    return n > s.n ? { say: t('This recipe has {count} steps.', { count: s.n }), label: t('no step {n}', { n }) } : { action: { type: 'goto', step: n }, label: t('step {n}', { n }) };
  }
  if (question) return null; // "how long?", "what's next?", "नमक कितना?": the server knows the recipe
  if (has(FIRST)) return { action: { type: 'goto', step: 1 }, label: t('first step') };
  if (has(LAST)) return { action: { type: 'goto', step: s.n }, label: t('last step') };
  if (has(NEXT)) return { action: { type: 'next' }, label: t('next step') };
  if (has(BACK)) return { action: { type: 'back' }, label: t('previous step') };
  if (has(REPEAT) || said === 'read') return { action: { type: 'repeat' }, label: t('repeat') };
  if (has(WHISTLE)) return { action: { type: 'whistle' }, label: t('whistle +1') };
  if (has(DONE)) return { action: { type: 'finish' }, label: s.last ? t('finish') : t('not yet') };
  if (has(QUIET)) return { action: { type: 'quiet' }, label: t('quiet') };
  if (has(SLOWER) && !has(FLAME)) return { action: { type: 'slower' }, label: t('slower') };
  if (has(FASTER) && !has(FLAME)) return { action: { type: 'faster' }, label: t('faster') };
  return null;
}

// One string, so it has one translation. (No list of words to learn: say it however you like.)
export const HELP = 'Just talk to me in your own words. I can move through the steps, read one again, set timers, count the cooker whistles, look at the pan with the camera, and answer anything about this recipe, like how much dal or what to use instead of ghee.';
