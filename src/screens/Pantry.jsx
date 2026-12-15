import React, { useRef, useState } from 'react';
import { getCatalog, daysLeft, useSoon, ingredient, isOwnItem, newToBallava, addIngredients, addedToBallava } from '../catalog.js';
import { Header, ingName, expiryLabel } from '../ui.jsx';
import { SpeechRec, listenOnce, api } from '../lib.js';
import PhotoScan, { scanLines } from '../PhotoScan.jsx';
import BillScan from '../BillScan.jsx';
import CookWith, { hasCookWith } from '../CookWith.jsx';
import { t } from '../i18n.js';
import { useStock, refill } from '../stock.jsx';
import { useFlip } from '../motion.js';

const DAY = 86400000;

export default function Pantry(ctx) {
  const { pantry, setPantry, addToPantry, notify, members, aiStatus } = ctx;
  const stock = useStock(ctx).data?.items || {}; // staples: about how much is left (kitchen/groceries.py)
  const { ingredients: INGREDIENTS, categories: CATEGORIES, kits: KITS, assumed: ASSUMED } = getCatalog();
  const [text, setText] = useState('');
  const [listening, setListening] = useState(false);
  const [cat, setCat] = useState('Vegetables');
  const [confirmClear, setConfirmClear] = useState(false);
  const [scanned, setScanned] = useState(null); // what the last photo added
  const [typedIn, setTypedIn] = useState(null); // dishes with what was last typed in: {dishes, learned}
  const have = new Set(pantry.map(p => p.id));

  // Python (kitchen/engine.py) understands what was typed: "2 tamatar, pyaz" -> tomato, onion.
  // Anything that isn't in Ballava's list yet ("kohlrabi") is added to it by the AI (`learned`, kitchen/learn.py), or
  // else kept as the family's own item (`extra`). `dishes`: recipe-book dishes made with what was added.
  async function addText(typed) {
    let found, extra, unknown, learned, dishes;
    try {
      ({ found, extra = [], unknown, learned = [], dishes = [] } = await api('parse', { text: typed, learn: true, pantry, members }));
    } catch (e) { notify(e.status ? e.message : t("You're offline. Pick items from the list below instead.")); return []; }
    addIngredients(learned); // first, so the new items get their names and shelf life
    const wanted = [...found.filter(id => !ASSUMED.includes(id)), ...extra];
    const added = addToPantry(wanted);
    const already = wanted.map(w => w.id || w).filter(id => !added.includes(id));
    const fresh = extra.map(x => x.id).filter(id => added.includes(id));
    const parts = [];
    if (added.length) parts.push(t("Added {items}", { items: added.map(ingName).join(', ') }));
    if (already.length) parts.push(t("Already have {items}", { items: already.map(ingName).join(', ') }));
    if (learned.length) parts.push(addedToBallava(learned.map(i => i.id)));
    if (fresh.length) parts.push(newToBallava(fresh));
    if (unknown.length) parts.push(t("Didn't recognise: {items}", { items: unknown.join(', ') }));
    notify(parts.join('. ') || t("Type ingredients separated by commas."));
    if (wanted.length) setText('');
    setScanned(null);
    setTypedIn(hasCookWith({ dishes, learned }, aiStatus?.ai) ? { dishes, learned } : null);
    return added;
  }

  function mic() {
    setListening(true);
    listenOnce(said => { setText(said); addText(said); }, () => setListening(false));
  }

  const toggle = id => {
    if (have.has(id)) setPantry(pantry.filter(p => p.id !== id));
    else addToPantry([id]);
  };
  const shift = (id, days) => setPantry(pantry.map(p => {
    if (p.id !== id) return p;
    const base = p.expiresAt ?? Date.now();
    return { ...p, expiresAt: base + days * DAY };
  }));

  const soonIds = new Set(useSoon(pantry).map(p => p.id));
  const list = useRef(null);
  useFlip(list); // items glide into their new places
  const sorted = [...pantry].sort((a, b) => {
    const da = daysLeft(a), db = daysLeft(b);
    return (da ?? 999) - (db ?? 999) || ingName(a.id).localeCompare(ingName(b.id));
  });

  return (
    <div className="screen">
      <Header title={t("My kitchen")} />
      <form className="add-bar" onSubmit={e => { e.preventDefault(); addText(text); }}>
        <input value={text} onChange={e => setText(e.target.value)} aria-label={t("Add ingredients")}
          placeholder={t("e.g. 2 tamatar, pyaz, paneer, leftover rice")} />
        {SpeechRec && <button type="button" className={'icon-btn mic' + (listening ? " live" : '')} onClick={mic} aria-label={t("Speak ingredients")}>🎤</button>}
        <PhotoScan compact addToPantry={addToPantry} notify={notify} pantry={pantry} members={members}
          onStart={() => { setTypedIn(null); setScanned({ busy: true }); }} onScanned={setScanned} />
        <button className="btn primary" type="submit">{t("Add")}</button>
      </form>
      <p className="muted small">{t("Type, 🎤 say, or 📷 snap a photo of your fridge. Any language's names work: aloo, palak, kodi, pesarapappu… Salt, oil and water are always assumed.")}</p>
      <div className="row bill-row">
        <BillScan ctx={ctx} />
        <span className="muted small">{t("Just shopped? Scan the bill or the order screenshot to add everything at once.")}</span>
      </div>

      {scanned && (
        <div className="card scan-result" role="status">
          {scanned.busy ? <p className="muted">{t("📷 Looking at your photo…")}</p> : scanned.error ? (
            <p className="note bad">{scanned.error}</p>
          ) : (
            <>
              <h3>{t("📷 From your photo")}</h3>
              {scanLines(scanned).map((line, k) => <p key={k} className={k ? 'muted small' : scanned.added.length ? '' : 'muted'}>{line}</p>)}
              <CookWith dishes={scanned.dishes} learned={scanned.learned} ctx={ctx} />
            </>
          )}
          {!scanned.busy && (
            <div className="row">
              {scanned.added?.length > 0 && <button className="btn sm" onClick={() => { setPantry(p => p.filter(x => !scanned.added.includes(x.id))); notify(t("Undone. Those items were removed.")); setScanned(null); }}>{t("Undo")}</button>}
              <button className="btn link sm" onClick={() => setScanned(null)}>{t("Close")}</button>
            </div>
          )}
        </div>
      )}

      {typedIn && !scanned && (
        <div className="card scan-result" role="status">
          <CookWith {...typedIn} ctx={ctx} />
          <div className="row"><button className="btn link sm" onClick={() => setTypedIn(null)}>{t("Close")}</button></div>
        </div>
      )}

      <div className="kits">
        {KITS.map(k => (
          <button key={k.id} className="btn ghost sm" onClick={() => { const a = addToPantry(k.items); notify(a.length ? t("Added {count} items from {name}", { count: a.length, name: k.name }) : t("{name} already added", { name: k.name })); }}>+ {k.name}</button>
        ))}
      </div>

      <h3 className="section-title">{t("In your kitchen")} <span className="count">{pantry.length}</span></h3>
      {pantry.length === 0 && <p className="muted">{t("Nothing yet. Type above, tap a kit, or pick from the list below.")}</p>}
      <ul className="pantry-list" ref={list}>
        {sorted.map(p => {
          const d = daysLeft(p);
          const left = d === null && stock[p.id];
          const lab = left ? { text: left.leftText, cls: left.low ? 'warn' : 'ok' } : expiryLabel(d);
          return (
            <li key={p.id} data-flip={p.id} className={soonIds.has(p.id) ? 'soon' : ''}>
              <span className="p-name">{ingName(p.id)}
                {isOwnItem(p.id) && <span className="pill own" title={t("Not in Ballava's ingredient list yet, so recipes don't count it.")}>{t("your own")}</span>}
                {ingredient(p.id)?.nutrition?.kcal != null && (
                  <span className="p-kcal" title={t("Approximate, per 100 g")}>{t('{kcal} kcal · {protein} g protein /100 g', { kcal: Math.round(ingredient(p.id).nutrition.kcal), protein: ingredient(p.id).nutrition.protein })}</span>
                )}
              </span>
              <span className={'p-exp ' + lab.cls} title={left?.note || undefined}>{lab.text}</span>
              {left?.low && (
                <button className="icon-btn sm" onClick={() => { refill(setPantry, p.id); notify(t("Got it. Ballava counts {item} from today.", { item: ingName(p.id) })); }}
                  aria-label={t("I have more {item}", { item: ingName(p.id) })} title={t("I have more {item}", { item: ingName(p.id) })}>↻</button>
              )}
              {d !== null && (
                <span className="p-adjust">
                  <button className="icon-btn sm" onClick={() => shift(p.id, -1)} aria-label={t("One day less for {ingName}", { ingName: ingName(p.id) })}>−</button>
                  <button className="icon-btn sm" onClick={() => shift(p.id, 1)} aria-label={t("One day more for {ingName}", { ingName: ingName(p.id) })}>+</button>
                </span>
              )}
              <button className="icon-btn sm remove" onClick={() => toggle(p.id)} aria-label={t("Remove {ingName}", { ingName: ingName(p.id) })}>✕</button>
            </li>
          );
        })}
      </ul>
      {pantry.length > 0 && (
        <button className="btn link danger" onClick={() => { if (confirmClear) { setPantry([]); setConfirmClear(false); notify(t("Kitchen cleared")); } else { setConfirmClear(true); setTimeout(() => setConfirmClear(false), 4000); } }}>
          {confirmClear ? t("Tap again to clear everything") : t("Clear kitchen")}
        </button>
      )}

      <h3 className="section-title">{t("Pick from the list")}</h3>
      <div className="chips scroll">
        {CATEGORIES.filter(c => c !== 'Basics & Sauces' || true).map(c => (
          <button key={c} className={'chip' + (cat === c ? " on" : '')} onClick={() => setCat(c)}>{t(c)}</button>
        ))}
      </div>
      <div className="chips wrap">
        {INGREDIENTS.filter(i => i.category === cat && !ASSUMED.includes(i.id)).map(i => (
          <button key={i.id} className={'chip ing' + (have.has(i.id) ? " on" : '')} aria-pressed={have.has(i.id)} onClick={() => toggle(i.id)}
            title={i.nutrition ? t("About {n} kcal per 100 g", { n: Math.round(i.nutrition.kcal) }) : undefined}>
            {have.has(i.id) ? '✓ ' : '+ '}{i.name}
          </button>
        ))}
      </div>
    </div>
  );
}
