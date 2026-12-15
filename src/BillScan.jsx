// 🧾 Add groceries from a bill: a photo of a shop's bill, or a screenshot of an online order.
// The picture goes to Python (kitchen/api.py -> ai_bill), the AI reads what was bought, how much and the total, and the
// family sees it first: they untick anything that shouldn't go into the kitchen and fix the total, then one tap adds the
// items (with how much was bought, so Ballava can tell when they run low) and records what was spent (screens/Spending.jsx).
import React, { useRef, useState } from 'react';
import { api, shrinkImage } from './lib.js';
import { addIngredients, dayKey } from './catalog.js';
import { ingName } from './ui.jsx';
import { t } from './i18n.js';
import { LiveCamera, canLiveCamera } from './PhotoScan.jsx';
import { rupees, amountTyped } from './money.js';

const BIG = 2000; // a long bill needs more detail than a fridge photo

function Review({ bill, ctx, onDone }) {
  const { addToPantry, addSpending, notify } = ctx;
  const [chosen, setChosen] = useState(() => new Set(bill.items.map(i => i.id)));
  const [total, setTotal] = useState(bill.total ? String(bill.total) : '');
  const flip = id => setChosen(s => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  function save() {
    const items = bill.items.filter(i => chosen.has(i.id));
    const added = items.length ? addToPantry(items.map(i => ({ id: i.id, shelfDays: i.shelfDays, grams: i.grams, restock: true }))) : [];
    const amount = amountTyped(total);
    if (amount) addSpending({ amount, what: bill.shop || '', kind: 'groceries', from: 'bill', items: bill.items.length, date: bill.date || dayKey() });
    notify([items.length ? t("{count} item(s) in your kitchen", { count: items.length }) : '', amount ? t("{amount} added to this month's spending", { amount: rupees(amount) }) : '']
      .filter(Boolean).join(' · ') || t("Nothing was added."));
    onDone(added);
  }
  return (
    <div className="card bill-review" role="region" aria-label={t("From your bill")}>
      <h3>{t("🧾 From your bill")}{bill.shop ? <span className="muted small"> · {bill.shop}</span> : null}</h3>
      {bill.items.length === 0
        ? <p className="muted">{t("I couldn't read any food items. Try a straight, well-lit photo of the whole bill.")}</p>
        : <p className="muted small">{t("Untick anything that shouldn't go into your kitchen.")}</p>}
      <ul className="bill-items">
        {bill.items.map(i => (
          <li key={i.id}>
            <label className="check">
              <input type="checkbox" checked={chosen.has(i.id)} onChange={() => flip(i.id)} />
              <span>{i.name || ingName(i.id)}{i.qty ? <small className="muted"> · {i.qty}</small> : null}</span>
            </label>
            {i.price ? <span className="muted small">{rupees(i.price)}</span> : null}
          </li>
        ))}
      </ul>
      {bill.skipped > 0 && <p className="muted small">{t("{count} other line(s) on the bill weren't food, so they were left out.", { count: bill.skipped })}</p>}
      <div className="form">
        <label>{t("Total paid (₹)")}
          <input inputMode="decimal" value={total} onChange={e => setTotal(e.target.value)} placeholder={t("e.g. 850")} />
        </label>
      </div>
      <div className="row">
        <button className="btn primary" onClick={save} disabled={!chosen.size && !amountTyped(total)}>{t("Add to kitchen and spending")}</button>
        <button className="btn link sm" onClick={() => onDone(null)}>{t("Cancel")}</button>
      </div>
    </div>
  );
}

/** The 🧾 button, and what was read from the bill for the family to check. `ctx`: addToPantry, addSpending, notify. */
export default function BillScan({ ctx, label = t("🧾 Scan a bill"), className = 'btn ghost sm' }) {
  const [open, setOpen] = useState(false);
  const [live, setLive] = useState(false);
  const [busy, setBusy] = useState(false);
  const [bill, setBill] = useState(null);
  const camInput = useRef(null);
  const fileInput = useRef(null);

  async function read(image) {
    setOpen(false); setLive(false); setBusy(true); setBill(null);
    try {
      const data = await api('ai/bill', { image, mediaType: 'image/jpeg' });
      addIngredients(data.learned); // first, so new items get their names and shelf life
      setBill(data);
    } catch (err) {
      ctx.notify(err.message);
    }
    setBusy(false);
  }
  async function onFile(e) {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    try { read(await shrinkImage(file, BIG)); } catch (err) { ctx.notify(err.message); }
  }

  return (
    <>
      <span className="photo-scan">
        <button type="button" className={className} disabled={busy} onClick={() => setOpen(o => !o)} aria-expanded={open}>
          {busy ? t("⏳ Reading the bill…") : label}
        </button>
        {open && (
          <div className="photo-menu" role="menu">
            <button role="menuitem" onClick={() => (canLiveCamera() ? setLive(true) : camInput.current.click())}>{t("📸 Photo of a bill")}</button>
            <button role="menuitem" onClick={() => fileInput.current.click()}>{t("🖼️ Order screenshot or saved photo")}</button>
            <span className="muted small">{t("AI reads what you bought and what it cost. You check it before anything is added.")}</span>
          </div>
        )}
        <input ref={camInput} type="file" accept="image/*" capture="environment" onChange={onFile} hidden aria-label={t("Take a photo of a bill")} />
        <input ref={fileInput} type="file" accept="image/*" onChange={onFile} hidden aria-label={t("Choose a bill or order screenshot")} />
      </span>
      {live && <LiveCamera onShot={read} onClose={() => setLive(false)} notify={ctx.notify} max={BIG} hint={t("Hold the bill flat, with good light, so every line shows.")} />}
      {bill && <Review bill={bill} ctx={ctx} onDone={() => setBill(null)} />}
    </>
  );
}
