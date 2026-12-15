import React, { useRef, useState } from 'react';
import { englishName, shoppingText, addIngredients, addedToBallava } from '../catalog.js';
import { Header, Empty, ingName } from '../ui.jsx';
import { whatsappLink, api, useBrain } from '../lib.js';
import { t } from '../i18n.js';
import { SHOPS, shopById } from '../shops.js';
import { listNames } from '../fasting.jsx';
import { useFlip } from '../motion.js';
import { rupees, amountTyped } from '../money.js';

// "about 500 g · for Dal Tadka and Sambar": how much this week's plan needs (Python works it out for the family's size,
// kitchen/groceries.py -> amounts), or what Ballava said to buy for a staple running low.
function amountLine(a) {
  if (!a?.amount) return '';
  const n = a.dishes?.length || 0;
  const what = n === 0 ? '' : n <= 2 ? t('for {dishes}', { dishes: listNames(a.dishes) }) : t('for {count} dishes this week', { count: n });
  return [t('about {amount}', { amount: a.amount }), what].filter(Boolean).join(' · ');
}

export default function Shopping({ shopping, setShopping, addToShopping, addToPantry, addSpending, notify, prefs, setPrefs, plan, members, aiRecipes }) {
  const [text, setText] = useState('');
  const [spent, setSpent] = useState(''); // what the ticked items cost, if they say: goes into Grocery spending
  const planned = Object.keys(plan || {}).length > 0;
  const need = useBrain('shopping', { plan, members, aiRecipes, items: shopping.map(s => s.id) }, shopping.length > 0 && planned);
  const fromPlan = need.data?.amounts || {};
  const amountOf = s => (s.amount ? { amount: s.amount, grams: s.grams } : fromPlan[s.id]); // a staple running low says its own
  const shop = shopById(prefs.shopApp); // the grocery app the family orders from (Settings-like choice, kept in prefs)
  const [opened, setOpened] = useState([]); // items already opened in that app this visit, so you can see where you are
  const pickShop = id => { setPrefs(p => ({ ...p, shopApp: p.shopApp === id ? null : id })); setOpened([]); };
  const list = useRef(null);
  useFlip(list); // a ticked item glides down to the bought ones
  const open = shopping.filter(s => !s.done);
  const done = shopping.filter(s => s.done);

  async function add(e) {
    e.preventDefault();
    let found, extra, unknown, learned;
    try { ({ found, extra = [], unknown, learned = [] } = await api('parse', { text, learn: true })); } catch (err) { notify(err.message); return; }
    addIngredients(learned); // items Ballava didn't know: the AI added them to its ingredient list (kitchen/learn.py)
    addToShopping([...found, ...extra]); // items not in Ballava's list yet are kept too
    const notes = [learned.length ? addedToBallava(learned.map(i => i.id)) : '', unknown.length ? t("Didn't recognise: {items}", { items: unknown.join(', ') }) : ''];
    if (notes.some(Boolean)) notify(notes.filter(Boolean).join('. '));
    setText('');
  }
  const toggle = id => setShopping(shopping.map(s => (s.id === id ? { ...s, done: !s.done } : s)));

  // Into the kitchen, with how much was bought, so Ballava can tell when it runs low. Something already there is restocked.
  function bought() {
    addToPantry(done.map(s => ({ id: s.id, shelfDays: s.shelfDays, grams: amountOf(s)?.grams, restock: true })));
    const amount = amountTyped(spent);
    if (amount) addSpending({ amount, what: '', kind: 'groceries', from: 'list', items: done.length });
    setShopping(open);
    setSpent('');
    notify([t("Moved {count} item(s) into your kitchen", { count: done.length }), amount ? t("{amount} added to this month's spending", { amount: rupees(amount) }) : '']
      .filter(Boolean).join(' · '));
  }

  return (
    <div className="screen">
      <Header title={t("Shopping list")} />
      <form className="add-bar" onSubmit={add}>
        <input value={text} onChange={e => setText(e.target.value)} placeholder={t("Add items: paneer, dhaniya…")} aria-label={t("Add to shopping list")} />
        <button className="btn primary" type="submit">{t("Add")}</button>
      </form>
      {shopping.length === 0 && <Empty title={t("Your list is empty")}>{t("Open any recipe and tap \"Add missing to shopping list\".")}</Empty>}
      <ul className="shop-list" ref={list}>
        {[...open, ...done].map(s => (
          <li key={s.id} data-flip={s.id} className={s.done ? 'done' : ''}>
            <label className="check"><input type="checkbox" checked={s.done} onChange={() => toggle(s.id)} />
              <span className="shop-what">{ingName(s.id)}{amountLine(amountOf(s)) && <small className="shop-amount">{amountLine(amountOf(s))}</small>}</span>
            </label>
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
          {done.length > 0 && (
            <label className="spent-box">{t("Spent on these (₹, optional)")}
              <input inputMode="decimal" value={spent} onChange={e => setSpent(e.target.value)} placeholder={t("e.g. 850")} />
            </label>
          )}
          {done.length > 0 && <button className="btn primary" onClick={bought}>{t("✓ I bought the ticked items: add to my kitchen")}</button>}
          {open.length > 0 && <a className="btn whatsapp" href={whatsappLink(shoppingText(open.map(s => s.id), Object.fromEntries(open.map(s => [s.id, amountOf(s)?.amount]))))} target="_blank" rel="noreferrer">{t("Share list on WhatsApp")}</a>}
        </div>
      )}
    </div>
  );
}
