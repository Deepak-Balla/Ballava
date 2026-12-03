// 🔔 Listening for pressure-cooker whistles.
//
// A cooker whistle is loud, high (most of its sound is between 1 and 7 kHz), close to one pitch (a whistle, not a hiss
// like a running tap or a mixer), and lasts about a second or more. The detector looks for all four, compared with the
// kitchen's own background sound, which it keeps learning while nothing is whistling. It counts one whistle per sound,
// then waits for quiet, so a long whistle is never counted twice.
//
// It runs on the audio thread, so it keeps listening when the screen dims or another app is open (the browser shows that
// the microphone is on). The phone's noise suppression is switched off, because it can remove a steady whistle.

export const SENSITIVITY = {
  less: { gain: 16, peakDb: -58, tonal: 0.35, minMs: 900 },
  normal: { gain: 8, peakDb: -66, tonal: 0.25, minMs: 700 },
  more: { gain: 4, peakDb: -74, tonal: 0.16, minMs: 500 },
};
const WARM_UP = 20; // frames (about a second) spent learning the background before anything can count
const GAP_MS = 300; // a whistle may flutter: short dips don't end it
const QUIET_MS = 1500; // after a count, this much quiet before the next whistle can start
const APART_MS = 6000; // two whistles are never closer than this

const power = db => (Number.isFinite(db) ? 10 ** (db / 10) : 0);

/**
 * The detector on its own (no microphone), fed one spectrum at a time: push(decibelsPerBin, timeMs).
 * Calls onWhistle() for each whistle, and onLevel({ level 0-1, like }) a few times a second for a sound meter.
 */
export function whistleDetector({ sampleRate, fftSize, sensitivity = 'normal', onWhistle, onLevel }) {
  const cfg = SENSITIVITY[sensitivity] || SENSITIVITY.normal;
  const binHz = sampleRate / fftSize;
  const lowFrom = Math.max(1, Math.floor(80 / binHz)), from = Math.floor(1000 / binHz), to = Math.ceil(7000 / binHz);
  let baseline = 0, frames = 0, startedAt = 0, lastLikeAt = 0, lastCountAt = -Infinity, counted = false, levelAt = 0;

  return function push(db, now) {
    let low = 0, band = 0, peak = 0, peakAt = from;
    for (let k = lowFrom; k < from; k++) low += power(db[k]);
    for (let k = from; k <= to && k < db.length; k++) {
      const p = power(db[k]);
      band += p;
      if (p > peak) { peak = p; peakAt = k; }
    }
    let near = 0;
    for (let k = Math.max(from, peakAt - 2); k <= Math.min(to, peakAt + 2); k++) near += power(db[k]);

    const floor = Math.max(baseline, 1e-11);
    const loud = band > floor * cfg.gain && 10 * Math.log10(peak || 1e-30) > cfg.peakDb;
    const tonal = band > 0 ? near / band : 0;
    const high = band / ((band + low) || 1);
    const like = frames >= WARM_UP && loud && tonal >= cfg.tonal && high >= 0.6;

    if (like) {
      if (!startedAt) startedAt = now;
      lastLikeAt = now;
    } else {
      if (startedAt && now - lastLikeAt > GAP_MS) startedAt = 0;
      // Keep learning the background while nothing is whistling.
      if (!counted) baseline = frames < WARM_UP ? (baseline * frames + band) / (frames + 1) : baseline * 0.97 + band * 0.03;
    }
    frames += 1;
    if (!counted && startedAt && now - startedAt >= cfg.minMs && now - lastCountAt >= APART_MS) {
      counted = true; lastCountAt = now;
      onWhistle?.();
    }
    if (counted && now - lastLikeAt > QUIET_MS) counted = false;

    if (onLevel && now - levelAt > 150) {
      levelAt = now;
      const level = band > 0 ? Math.log10(band / floor) / Math.log10(cfg.gain * 4) : 0;
      onLevel({ level: Math.max(0, Math.min(1, level)), like });
    }
  };
}

/** Starts listening. Resolves to stop(); rejects when there's no microphone or it isn't allowed. */
export async function listenForWhistles({ sensitivity, onWhistle, onLevel }) {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false } });
  const ctx = new (window.AudioContext || window.webkitAudioContext)();
  if (ctx.state === 'suspended') await ctx.resume().catch(() => {});
  const source = ctx.createMediaStreamSource(stream);
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 2048;
  analyser.smoothingTimeConstant = 0.4;
  // A silent processing node: its callback runs on the audio thread, about 20 times a second, even in the background.
  const tick = ctx.createScriptProcessor(2048, 1, 1);
  const mute = ctx.createGain();
  mute.gain.value = 0;
  source.connect(analyser);
  source.connect(tick);
  tick.connect(mute);
  mute.connect(ctx.destination);
  const db = new Float32Array(analyser.frequencyBinCount);
  const push = whistleDetector({ sampleRate: ctx.sampleRate, fftSize: analyser.fftSize, sensitivity, onWhistle, onLevel });
  tick.onaudioprocess = () => { analyser.getFloatFrequencyData(db); push(db, performance.now()); };
  return () => {
    tick.onaudioprocess = null;
    stream.getTracks().forEach(track => track.stop());
    ctx.close().catch(() => {});
  };
}
