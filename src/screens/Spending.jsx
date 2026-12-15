// 🧾 Grocery spending: what the family spends on food each month, shared with everyone in the family.
// Entries come from a scanned bill (BillScan.jsx), from "I bought the ticked items" on the shopping list, or typed in here.
// With a monthly budget, the daily phone alert says when the month's spending gets close to it (kitchen/reminders.py).
import React, { useState } from 'react';
import { Header, Empty } from '../ui.jsx';
import { dayKey } from '../catalog.js';
import { t, monthName } from '../i18n.js';
import BillScan from '../BillScan.jsx';
import { rupees, amountTyped, KINDS, kindOf, kindLabel, monthOf, monthTotal, shiftMonth } from '../money.js';

const monthLabel = month => { const [y, m] = month.split('-').map(Number); return `${monthName(m - 1)} ${y}`; };
const dayLabel = day => `${Number(day.slice(8, 10))} ${monthName(Number(day.slice(5, 7)) - 1, 'short')}`;
const FROM = { bill: '🧾', list: '🛒', typed: '✍️' };

function AddForm({ addSpending, notify }) {
  const blank = { amount: '', what: '', kind: 'groceries', date: dayKey() };
  const [form, setForm] = useState(blank);
  const set = (k, v) => setForm(f => ({ ...f, [k]: v }));
  function add(e) {
    e.preventDefault();
    const amount = amountTyped(form.amount);
    if (!amount) { notify(t("Please enter how much was spent.")); return; }
    addSpending({ amount, what: form.what.trim().slice(0, 60), kind: form.kind, from: 'typed', date: form.date || dayKey() });
    notify(t("{amount} added to this month's spending", { amount: rupees(amount) }));
    setForm({ ...blank, kind: form.kind });
  }
  return (
    <form className="card form" onSubmit={add} aria-labelledby="add-spend">
      <h3 id="add-spend">{t("✍️ Add what you spent")}</h3>
      <div className="row nowrap">
        <label className="grow">{t("Amount (₹)")}
          <input inputMode="decimal" value={form.amount} onChange={e => set('amount', e.target.value)} placeholder={t("e.g. 850")} />
        </label>
        <label>{t("Date")}
          <input type="date" value={form.date} max={dayKey()} onChange={e => set('date', e.target.value)} />
        </label>
      </div>
      <label>{t("What for (optional)")}
        <input value={form.what} onChange={e => set('what', e.target.value)} maxLength={60} placeholder={t("e.g. Vegetables from the market")} />
      </label>
      <div className="chips wrap" role="group" aria-label={t("Kind of spending")}>
        {KINDS.map(([id]) => <button type="button" key={id} className={'chip' + (form.kind === id ? ' on' : '')} aria-pressed={form.kind === id} onClick={() => set('kind', id)}>{kindLabel(id)}</button>)}
      </div>
      <button className="btn primary" type="submit">{t("Add")}</button>
    </form>
  );
}

function Budget({ prefs, setPrefs, notify }) {
  const [editing, setEditing] = useState(false);
  const [value, setValue] = useState(prefs.budget ? String(prefs.budget) : '');
  function save(e) {
    e.preventDefault();
    const budget = amountTyped(value);
    setPrefs(p => ({ ...p, budget: budget || undefined }));
    notify(budget ? t("Monthly budget set to {amount}", { amount: rupees(budget) }) : t("Monthly budget removed"));
    setEditing(false);
  }
  if (!editing) {
    return (
      <div className="row between budget-line">
        <span className="muted small">{prefs.budget ? t("Monthly budget: {amount}", { amount: rupees(prefs.budget) }) : t("No monthly budget set")}</span>
        <button className="btn link sm" onClick={() => setEditing(true)}>{prefs.budget ? t("Change") : t("Set a budget")}</button>
      </div>
    );
  }
  return (
    <form className="form budget-form" onSubmit={save}>
      <label>{t("Monthly grocery budget (₹)")}
        <input inputMode="decimal" value={value} onChange={e => setValue(e.target.value)} placeholder={t("e.g. 12000")} autoFocus />
      </label>
      <p className="muted small">{t("The daily phone alert tells you when this month's spending gets close to it. Leave it empty for no budget.")}</p>
      <div className="row">
        <button className="btn primary sm" type="submit">{t("Save")}</button>
        <button className="btn link sm" type="button" onClick={() => setEditing(false)}>{t("Cancel")}</button>
      </div>
    </form>
  );
}

export default function Spending(ctx) {
  const { spending, setSpending, addSpending, prefs, setPrefs, notify, auth } = ctx;
  const thisMonth = monthOf(dayKey());
  const [month, setMonth] = useState(thisMonth);
  const entries = spending.filter(s => monthOf(s.date) === month).sort((a, b) => b.date.localeCompare(a.date) || (b.at || 0) - (a.at || 0));
  const total = monthTotal(spending, month);
  const before = monthTotal(spending, shiftMonth(month, -1));
  const budget = Number(prefs.budget) || 0;
  const byKind = KINDS.map(([id]) => [id, entries.filter(s => (s.kind || 'groceries') === id).reduce((n, s) => n + (Number(s.amount) || 0), 0)]).filter(([, n]) => n > 0);
  const most = Math.max(1, ...byKind.map(([, n]) => n));
  const used = budget ? total / budget : 0;
  const remove = id => setSpending(list => list.filter(s => s.id !== id));

  return (
    <div className="screen">
      <Header title={t("Grocery spending")} back="more" />
      <div className="row between month-nav">
        <button className="icon-btn" onClick={() => setMonth(m => shiftMonth(m, -1))} aria-label={t("Previous month")}>‹</button>
        <h2>{monthLabel(month)}</h2>
        <button className="icon-btn" onClick={() => setMonth(m => shiftMonth(m, 1))} disabled={month >= thisMonth} aria-label={t("Next month")}>›</button>
      </div>

      <section className="card spend-summary" aria-label={t("This month")}>
        <b className="spend-total">{rupees(total)}</b>
        <p className="muted small">
          {before > 0 ? (total > before
            ? t("{amount} more than {month}", { amount: rupees(total - before), month: monthName(Number(shiftMonth(month, -1).slice(5)) - 1) })
            : t("{amount} less than {month}", { amount: rupees(before - total), month: monthName(Number(shiftMonth(month, -1).slice(5)) - 1) }))
            : entries.length ? t("{count} entries this month", { count: entries.length }) : t("Nothing added for this month yet.")}
        </p>
        {budget > 0 && month === thisMonth && (
          <>
            <div className={'progress' + (used >= 1 ? ' over' : used >= 0.9 ? ' near' : '')} role="progressbar" aria-valuenow={Math.round(used * 100)} aria-valuemin={0} aria-valuemax={100}
              aria-label={t("Budget used")}><div style={{ width: `${Math.min(100, used * 100)}%` }} /></div>
            <p className={'small ' + (used >= 1 ? 'danger' : 'muted')}>{used >= 1
              ? t("{amount} over this month's budget", { amount: rupees(total - budget) })
              : t("{amount} left of {budget}", { amount: rupees(budget - total), budget: rupees(budget) })}</p>
          </>
        )}
        <Budget prefs={prefs} setPrefs={setPrefs} notify={notify} />
      </section>

      {month === thisMonth && (
        <div className="row bill-row">
          <BillScan ctx={ctx} className="btn primary" label={t("🧾 Scan a bill or order")} />
          <span className="muted small">{t("The items go into your kitchen and the total into this month.")}</span>
        </div>
      )}

      {byKind.length > 1 && (
        <section className="card spend-bars" aria-labelledby="by-kind">
          <h3 id="by-kind">{t("Where it went")}</h3>
          {byKind.map(([id, n]) => (
            <div key={id} className="bar-row">
              <span className="bar-label">{kindLabel(id)}</span>
              <span className="bar"><span style={{ width: `${(n / most) * 100}%` }} /></span>
              <b className="bar-count">{rupees(n)}</b>
            </div>
          ))}
        </section>
      )}

      {entries.length === 0
        ? <Empty title={t("No spending yet")}>{t("Scan a bill, tell Ballava what you paid when you tick off the shopping list, or add it below.")}</Empty>
        : (
          <ul className="spend-list" aria-label={t("Spending in {month}", { month: monthLabel(month) })}>
            {entries.map(s => (
              <li key={s.id}>
                <span className="spend-day">{dayLabel(s.date)}</span>
                <span className="spend-what">{FROM[s.from] || '🧾'} {s.what || (s.from === 'list' ? t("From the shopping list") : s.from === 'bill' ? t("Grocery bill") : t(kindOf(s.kind)[2]))}
                  <small className="muted">{kindLabel(s.kind)}{s.items ? ` · ${t("{count} items", { count: s.items })}` : ''}</small></span>
                <b>{rupees(s.amount)}</b>
                <button className="icon-btn sm remove" onClick={() => remove(s.id)} aria-label={t("Remove {name}", { name: `${s.what || ''} ${rupees(s.amount)}`.trim() })}>✕</button>
              </li>
            ))}
          </ul>
        )}

      {month === thisMonth && <AddForm addSpending={addSpending} notify={notify} />}
      <p className="muted small center">{auth?.user ? t("Shared with your family: everyone sees the same totals.") : t("Kept on this phone. Sign in to share it with your family.")}</p>
    </div>
  );
}
