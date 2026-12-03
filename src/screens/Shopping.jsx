import React, { useState } from 'react';
import { shoppingText } from '../catalog.js';
import { Header, Empty, ingName } from '../ui.jsx';
import { whatsappLink, api } from '../lib.js';
import { t } from '../i18n.js';

export default function Shopping({ shopping, setShopping, addToShopping, addToPantry, notify }) {
  const [text, setText] = useState('');
  const open = shopping.filter(s => !s.done);
  const done = shopping.filter(s => s.done);

  async function add(e) {
    e.preventDefault();
    let found, extra, unknown;
    try { ({ found, extra = [], unknown } = await api('parse', { text })); } catch (err) { notify(err.message); return; }
    addToShopping([...found, ...extra]); // items not in Ballava's list yet are kept too
    if (unknown.length) notify(t("Didn't recognise: {items}", { items: unknown.join(', ') }));
    setText('');
  }
  const toggle = id => setShopping(shopping.map(s => (s.id === id ? { ...s, done: !s.done } : s)));

  function bought() {
    const added = addToPantry(done.map(s => (s.shelfDays ? { id: s.id, shelfDays: s.shelfDays } : s.id)));
    setShopping(open);
    notify(t("Moved {count} item(s) into your kitchen", { count: added.length }));
  }

  return (
    <div className="screen">
      <Header title={t("Shopping list")} />
      <form className="add-bar" onSubmit={add}>
        <input value={text} onChange={e => setText(e.target.value)} placeholder={t("Add items: paneer, dhaniya…")} aria-label={t("Add to shopping list")} />
        <button className="btn primary" type="submit">{t("Add")}</button>
      </form>
      {shopping.length === 0 && <Empty title={t("Your list is empty")}>{t("Open any recipe and tap \"Add missing to shopping list\".")}</Empty>}
      <ul className="shop-list">
        {[...open, ...done].map(s => (
          <li key={s.id} className={s.done ? 'done' : ''}>
            <label className="check"><input type="checkbox" checked={s.done} onChange={() => toggle(s.id)} /> {ingName(s.id)}</label>
            <button className="icon-btn sm remove" onClick={() => setShopping(shopping.filter(x => x.id !== s.id))} aria-label={t("Remove {ingName}", { ingName: ingName(s.id) })}>✕</button>
          </li>
        ))}
      </ul>
      {shopping.length > 0 && (
        <div className="stack">
          {done.length > 0 && <button className="btn primary" onClick={bought}>{t("✓ I bought the ticked items: add to my kitchen")}</button>}
          {open.length > 0 && <a className="btn whatsapp" href={whatsappLink(shoppingText(open.map(s => s.id)))} target="_blank" rel="noreferrer">{t("Share list on WhatsApp")}</a>}
        </div>
      )}
    </div>
  );
}
