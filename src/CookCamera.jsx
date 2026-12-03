// 📷 "Is it done yet?" in Cook mode. Point the camera at the pan, and the AI looks: what it sees, and what to do now
// (keep frying, lower the heat, it's ready). "Keep checking" looks again every 30 seconds until it's ready and says so out
// loud, so you can stay at the stove. Python asks the AI (kitchen/api.py -> cook_check, kitchen/cooking.py); photos aren't kept.
// The live view needs https or localhost; otherwise the phone's own camera takes one photo at a time.
import React, { useEffect, useRef, useState } from 'react';
import { api, shrinkImage } from './lib.js';
import { t } from './i18n.js';

const EVERY = 30000, MOST = 20; // keep checking: every 30 seconds, at most 20 times (10 minutes)
const canLive = () => typeof navigator !== 'undefined' && !!navigator.mediaDevices?.getUserMedia && window.isSecureContext;
const TONE = { not_yet: 'warn', almost: 'info', ready: 'good', overdone: 'bad', unclear: '' };
const HEAT = { lower: '🔥 Lower the heat', higher: '🔥 Turn the heat up', off: '🔥 Turn the heat off' }; // translated where shown

/**
 * Props:
 *   context()          what the server needs about the cooking: { recipeId, recipe, step, elapsed }
 *   stepIndex          the step on screen (a new step starts fresh)
 *   checkRequest       a number that goes up when the cook says "is it done?"
 *   onResult(result, keepChecking)   { verdict, label, say, minutes, heat }, to say it out loud
 *   startTimer(minutes, label)
 */
export default function CookCamera({ context, stepIndex, checkRequest, onResult, startTimer, onClose, notify }) {
  const video = useRef(null);
  const fileInput = useRef(null);
  const busyRef = useRef(false);
  const autoRef = useRef(false);
  const [mode, setMode] = useState(canLive() ? 'live' : 'photo');
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const [auto, setAuto] = useState(false);

  useEffect(() => {
    if (mode !== 'live') return undefined;
    let stream, gone = false;
    navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment', width: { ideal: 1280 } }, audio: false })
      .then(s => {
        stream = s;
        if (gone) { s.getTracks().forEach(track => track.stop()); return; }
        if (video.current) video.current.srcObject = s; // ready once the first picture arrives (onLoadedData)
      })
      .catch(() => { notify(t("The live camera is not available here, so take a photo instead.")); setMode('photo'); });
    return () => { gone = true; if (stream) stream.getTracks().forEach(track => track.stop()); };
  }, [mode]);

  const frame = () => {
    const v = video.current;
    if (!v?.videoWidth) return null;
    const scale = Math.min(1, 1024 / Math.max(v.videoWidth, v.videoHeight));
    const c = document.createElement('canvas');
    c.width = Math.round(v.videoWidth * scale); c.height = Math.round(v.videoHeight * scale);
    c.getContext('2d').drawImage(v, 0, 0, c.width, c.height);
    return c.toDataURL('image/jpeg', 0.85).split(',')[1];
  };

  async function check(image = frame()) {
    if (!image || busyRef.current) return;
    busyRef.current = true; setBusy(true);
    try {
      const r = await api('cook/check', { image, mediaType: 'image/jpeg', ...context() });
      setResult(r);
      onResult(r, autoRef.current);
      if (r.verdict === 'ready' || r.verdict === 'overdone') setAuto(false);
    } catch (err) {
      setResult({ error: err.message });
      setAuto(false);
    }
    busyRef.current = false; setBusy(false);
  }

  async function onFile(e) {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    try { await check(await shrinkImage(file)); } catch (err) { notify(err.message); }
  }

  // Keep checking: now, then every 30 seconds, until it's ready (or 10 minutes pass).
  useEffect(() => {
    autoRef.current = auto;
    if (!auto) return undefined;
    let n = 0;
    check();
    const timer = setInterval(() => {
      n += 1;
      if (n >= MOST) { setAuto(false); notify(t("Stopped checking after 10 minutes. Tap Check now to look again.")); return; }
      check();
    }, EVERY);
    return () => clearInterval(timer);
  }, [auto]);

  // A new step is a new question.
  useEffect(() => { setResult(null); setAuto(false); }, [stepIndex]);

  // "Is it done?" said aloud: look now. (The phone's own camera can only be opened by a tap.)
  useEffect(() => {
    if (!checkRequest) return;
    if (mode === 'live' && ready) check();
    else if (mode === 'photo') onResult({ say: t("Tap Take a photo, and I will look.") });
  }, [checkRequest, ready]);

  return (
    <section className="card cook-cam" aria-label={t("Check with the camera")}>
      <div className="row between">
        <h3>{t("📷 Is it done?")}</h3>
        <button className="icon-btn sm" onClick={onClose} aria-label={t("Close the camera")}>✕</button>
      </div>
      {mode === 'live'
        ? <video ref={video} autoPlay playsInline muted aria-label={t("Camera view of your pan")} onLoadedData={() => setReady(true)} />
        : <p className="muted small">{t("Take a photo of the pan from above: close up, with good light and not too much steam.")}</p>}
      <div className="row">
        {mode === 'live'
          ? <button className="btn primary" onClick={() => check()} disabled={!ready || busy}>{busy ? t("Looking…") : t("🔍 Check now")}</button>
          : <button className="btn primary" onClick={() => fileInput.current.click()} disabled={busy}>{busy ? t("Looking…") : t("📸 Take a photo")}</button>}
        {mode === 'live' && (
          <label className="switch"><input type="checkbox" checked={auto} disabled={!ready} onChange={e => setAuto(e.target.checked)} /> {t("Keep checking every 30 s")}</label>
        )}
      </div>
      <input ref={fileInput} type="file" accept="image/*" capture="environment" hidden onChange={onFile} aria-label={t("Photo of your pan")} />
      {result && (result.error ? <p className="note bad" role="alert">{result.error}</p> : (
        <div className={'cam-verdict ' + (TONE[result.verdict] || '')} role="status" aria-live="polite">
          <b>{result.label}</b>
          <span>{result.say}</span>
          {HEAT[result.heat] && <span className="cam-heat">{t(HEAT[result.heat])}</span>}
          {result.minutes && <button className="btn sm" onClick={() => startTimer(result.minutes, t("Camera check"))}>{t('⏱ Timer for {minutes} min', { minutes: result.minutes })}</button>}
        </div>
      ))}
      {auto && <p className="muted small" role="status">{t("Checking every 30 seconds. I'll say when it's ready.")}</p>}
      <p className="muted small">{t("A guess from a photo, so trust your eyes, nose and taste too. Photos go to the AI to judge and aren't saved.")}</p>
    </section>
  );
}
