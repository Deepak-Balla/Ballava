// 📷 Add kitchen items from a photo: take one with the camera, or pick one from the gallery.
// On phones the phone's own camera opens. On a computer with a webcam, a live camera view opens in the app.
// The photo goes to Python (kitchen/api.py -> ai_scan), the AI names what it sees, and the items are added
// to the kitchen straight away, with Undo. Anything Ballava didn't know is added to its ingredient list by the AI first
// (kitchen/learn.py), and dishes made with what was added come back too (CookWith.jsx).
import React, { useEffect, useRef, useState } from 'react';
import { api, shrinkImage } from './lib.js';
import { ingName, newToBallava, addIngredients, addedToBallava } from './catalog.js';
import { t } from './i18n.js';

export const canLiveCamera = () => typeof navigator !== 'undefined' && !!navigator.mediaDevices?.getUserMedia && window.isSecureContext
  && !window.matchMedia?.('(pointer: coarse)').matches; // phones: their own camera app is better

export function LiveCamera({ onShot, onClose, notify, hint = t("Point at your fridge, shelf or vegetable basket, with good light."), max = 1024 }) {
  const video = useRef(null);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    let stream;
    navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment', width: { ideal: 1280 } }, audio: false })
      .then(s => { stream = s; if (video.current) { video.current.srcObject = s; setReady(true); } })
      .catch(() => { notify(t("The camera is not available. Choose a photo instead.")); onClose(); });
    return () => stream && stream.getTracks().forEach(track => track.stop());
  }, []);
  const snap = () => {
    const v = video.current;
    const scale = Math.min(1, max / Math.max(v.videoWidth, v.videoHeight));
    const c = document.createElement('canvas');
    c.width = Math.round(v.videoWidth * scale); c.height = Math.round(v.videoHeight * scale);
    c.getContext('2d').drawImage(v, 0, 0, c.width, c.height);
    onShot(c.toDataURL('image/jpeg', 0.85).split(',')[1]);
  };
  return (
    <div className="sheet camera-sheet" role="dialog" aria-label={t("Take a photo")}>
      <div className="sheet-inner camera">
        <video ref={video} autoPlay playsInline muted aria-label={t("Camera view")} />
        <p className="muted small">{hint}</p>
        <div className="row">
          <button className="btn primary big" onClick={snap} disabled={!ready}>{t("📸 Take photo")}</button>
          <button className="btn ghost" onClick={onClose}>{t("Cancel")}</button>
        </div>
      </div>
    </div>
  );
}

const list = ids => ids.map(ingName).join(', ');

// What a scan did, in words, so the kitchen and Recipe Studio say it the same way.
export function scanLines(data) {
  if (!data.seen.length) return [data.unknown?.length ? t("I saw {items}, but couldn't add it.", { items: data.unknown.join(', ') }) : t("I couldn't spot any ingredients. Try a closer, brighter photo.")];
  const already = data.seen.filter(id => !data.added.includes(id));
  return [
    data.added.length ? t("Added {list} to your kitchen.", { list: list(data.added) }) : t("You already had everything I could see."),
    data.added.length && already.length ? t("Already in your kitchen: {list}.", { list: list(already) }) : '',
    data.learned?.length ? `${addedToBallava(data.learned.map(i => i.id))}.` : '',
    data.fresh.length ? `${newToBallava(data.fresh)}.` : '',
    data.unknown?.length ? t("Couldn't add: {items}.", { items: data.unknown.join(', ') }) : '',
  ].filter(Boolean);
}

/**
 * The 📷 button. Props:
 *   onScanned({ found, extra, unknown, seen, added, fresh, learned, dishes })  called after the items are added to the kitchen:
 *     seen = every item it spotted, added = the ones that were new to the kitchen,
 *     fresh = added items that aren't in Ballava's ingredient list yet (they're kept as the family's own),
 *     learned = ingredients the AI just added to Ballava's list, dishes = recipe-book dishes made with what was added
 *   addToPantry(items) -> ids actually added
 *   pantry, members: the kitchen before the photo, and the family, so the dishes suit them
 */
export default function PhotoScan({ addToPantry, notify, onScanned, onStart, pantry, members, compact = false, label = t("📷 Photo") }) {
  const [open, setOpen] = useState(false);
  const [live, setLive] = useState(false);
  const [busy, setBusy] = useState(false);
  const camInput = useRef(null);
  const fileInput = useRef(null);

  async function scan(image) {
    setOpen(false); setLive(false); setBusy(true);
    onStart?.();
    try {
      const data = await api('ai/scan', { image, mediaType: 'image/jpeg', ...(pantry && { pantry, members: members || [] }) });
      addIngredients(data.learned); // first, so the new items get their names and shelf life
      const extra = data.extra || [];
      const added = addToPantry([...data.found, ...extra]);
      const own = extra.map(x => x.id);
      onScanned({ ...data, learned: data.learned || [], dishes: data.dishes || [], seen: [...data.found, ...own], added, fresh: own.filter(id => added.includes(id)) });
    } catch (err) {
      onScanned({ error: err.message, found: [], unknown: [], seen: [], added: [], fresh: [], learned: [], dishes: [] });
    }
    setBusy(false);
  }
  async function onFile(e) {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    try { scan(await shrinkImage(file)); } catch (err) { notify(err.message); }
  }

  return (
    <span className={'photo-scan' + (compact ? " compact" : '')}>
      <button type="button" className={compact ? 'icon-btn photo-btn' : 'btn ghost photo-btn'} disabled={busy} onClick={() => setOpen(o => !o)}
        aria-label={t("Add items from a photo")} aria-expanded={open} title={t("Add items from a photo")}>
        {busy ? '⏳' : compact ? '📷' : label}
      </button>
      {open && (
        <div className="photo-menu" role="menu">
          <button role="menuitem" onClick={() => (canLiveCamera() ? setLive(true) : camInput.current.click())}>{t("📸 Take a photo")}</button>
          <button role="menuitem" onClick={() => fileInput.current.click()}>{t("🖼️ Choose a photo")}</button>
          <span className="muted small">{t("AI spots the items and adds them to your kitchen.")}</span>
        </div>
      )}
      <input ref={camInput} type="file" accept="image/*" capture="environment" onChange={onFile} hidden aria-label={t("Take a photo with the camera")} />
      <input ref={fileInput} type="file" accept="image/*" onChange={onFile} hidden aria-label={t("Choose a photo of your kitchen")} />
      {live && <LiveCamera onShot={scan} onClose={() => setLive(false)} notify={notify} />}
    </span>
  );
}
