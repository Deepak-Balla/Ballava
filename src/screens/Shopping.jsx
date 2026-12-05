import React, { useState } from 'react';
import { englishName, shoppingText } from '../catalog.js';
import { Header, Empty, ingName } from '../ui.jsx';
import { whatsappLink, api } from '../lib.js';
import { t } from '../i18n.js';
import { SHOPS, shopById } from '../shops.js';

export default function Shopping({ shopping, setShopping, addToShopping, addToPantry, notify, prefs, setPrefs }) {
  const [text, setText] = useState('');
  const shop = shopById(prefs.shopApp); // the grocery app the family orders from (Settings-like choice, kept in prefs)
  const [opened, setOpened] = useState([]); // items already opened in that app this visit, so you can see where you are
  const pickShop = id => { setPrefs(p => ({ ...p, shopApp: p.shopApp === id ? null : id })); setOpened([]); };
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
            {shop && !s.done && (
              <a className={'btn sm shop-find' + (opened.includes(s.id) ? ' opened' : '')} href={shop.search(englishName(s.id))} target="_blank" rel="noreferrer"
                onClick={() => setOpened(o => [...new Set([...o, s.id])])} aria-label={t("Find {item} on {shop}", { item: ingName(s.id), shop: shop.name })}>
                {opened.includes(s.id) ? '✓ ' : ''}{shop.name} ↗
              </a>
            )}
            <button className="icon-btn sm remove" onClick={() => setShopping(shopping.filter(x => x.id !== s.id))} aria-label={t("Remove {ingName}", { ingName: ingName(s.id) })}>✕</button>
          </li>
        ))}
      </ul>
      {open.length > 0 && (
        <div className="card order-card">
          <h3>{t("🛒 Order online")}</h3>
          <div className="chips wrap" role="group" aria-label={t("Order from")}>
            {SHOPS.map(s => <button key={s.id} type="button" className={'chip' + (shop?.id === s.id ? ' on' : '')} aria-pressed={shop?.id === s.id} onClick={() => pickShop(s.id)}>{s.name}</button>)}
          </div>
          <p className="muted small">{shop
            ? t("Tap {shop} ↗ next to an item: it opens in {shop}, already searched. Add it to your cart there, then come back for the next one.", { shop: shop.name })
            : t("Pick the app you order groceries from. Each item then opens in it already searched, so you don't type anything.")}</p>
        </div>
      )}
      {shopping.length > 0 && (
        <div className="stack">
          {done.length > 0 && <button className="btn primary" onClick={bought}>{t("✓ I bought the ticked items: add to my kitchen")}</button>}
          {open.length > 0 && <a className="btn whatsapp" href={whatsappLink(shoppingText(open.map(s => s.id)))} target="_blank" rel="noreferrer">{t("Share list on WhatsApp")}</a>}
        </div>
      )}
    </div>
  );
}
