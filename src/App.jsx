import React, { useEffect, useLayoutEffect, useMemo, useRef, useState, useCallback } from 'react';
import { useHashRoute, go, api, useBrain } from './lib.js';
import { useSynced, startSync, rejoin, wipeDevice, openStore } from './sync.js';
import { pinAccount, NONE, storeKey } from './account.js';
import { useLanguage, loadLanguage, t } from './i18n.js';
import { defaultExpiry, dayKey, slotNow, getCatalog, setCatalog as storeCatalog, recipeById, hasCatalog, relabel, DAY } from './catalog.js';
import Home from './screens/Home.jsx';
import Pantry from './screens/Pantry.jsx';
import Recipe from './screens/Recipe.jsx';
import Cook from './screens/Cook.jsx';
import Bachao from './screens/Bachao.jsx';
import Family from './screens/Family.jsx';
import Shopping from './screens/Shopping.jsx';
import AiChef from './screens/AiChef.jsx';
import Plan from './screens/Plan.jsx';
import Dashboard from './screens/Dashboard.jsx';
import More from './screens/More.jsx';
import Account from './screens/Account.jsx';
import Login from './screens/Login.jsx';
import Vote from './screens/Vote.jsx';
import Listen from './screens/Listen.jsx';
import Saved from './screens/Saved.jsx';
import Settings from './screens/Settings.jsx';
import Support from './screens/Support.jsx';
import Spending from './screens/Spending.jsx';
import Assistant from './Assistant.jsx';
import { applyLook } from './look.js';
import { upcomingDays, remindText } from './specialdays.jsx';
import { refreshAlerts } from './alerts.js';
import { hasReturned } from './supabase.js';
import { reduced } from './motion.js';

// Pages anyone can open from a WhatsApp link, with no account: the family vote, and the cook's menu read aloud.
const PUBLIC_PAGES = ['vote', 'listen'];
const isGuest = () => { try { return localStorage.getItem('ballava.guest') === '1'; } catch { return false; } };
// The sign-in page (#/login: "Add another account", or after an admin signs out) starts this tab with no account, even
// when some are signed in on this browser: they're listed there, one tap away.
const onSignInPage = () => /^#\/login\b/.test(location.hash);
if (onSignInPage()) pinAccount(NONE);
const typing = el => !!el && (/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName) || el.isContentEditable);

// The soft highlight behind the open tab, gliding to whichever tab you tap (in the sidebar on a computer, it slides up
// and down). Placed by measuring the tab, so it fits every language's labels.
function TabGlider({ watch }) {
  const ref = useRef(null);
  useLayoutEffect(() => {
    const glider = ref.current, nav = glider?.parentElement;
    if (!nav) return undefined;
    const place = () => {
      const on = nav.querySelector('button.active:not(.ai-tab)');
      glider.style.opacity = on ? '1' : '0';
      if (!on) return;
      const inset = parseFloat(getComputedStyle(glider).getPropertyValue('--inset')) || 0;
      glider.style.transform = `translate(${on.offsetLeft + inset}px, ${on.offsetTop}px)`;
      glider.style.width = `${on.offsetWidth - inset * 2}px`;
      glider.style.height = `${on.offsetHeight}px`;
    };
    place();
    const frame = requestAnimationFrame(() => glider.classList.add('ready')); // glide from now on, not into its first place
    const watcher = typeof ResizeObserver === 'function' ? new ResizeObserver(place) : null;
    watcher?.observe(nav);
    document.fonts?.ready.then(place).catch(() => {});
    return () => { cancelAnimationFrame(frame); watcher?.disconnect(); };
  }, [watch]);
  return <span ref={ref} className="tab-glider" aria-hidden="true" />;
}

export default function App() {
  const route = useHashRoute();
  const [pantry, setPantry] = useSynced('pantry', []);
  const [members, setMembers] = useSynced('members', []);
  const [shopping, setShopping] = useSynced('shopping', []);
  const [history, setHistory] = useSynced('history', []);
  const [aiRecipes, setAiRecipes] = useSynced('aiRecipes', {});
  const [filters, setFilters] = useSynced('filters', {});
  const [plan, setPlan] = useSynced('plan', {});
  const [pins, setPins] = useSynced('pins', []);
  const [prefs, setPrefs] = useSynced('prefs', {});
  const [savedDishes, setSavedDishes] = useSynced('savedDishes', []);
  const [occasions, setOccasions] = useSynced('occasions', []); // Family → Special days: anniversaries, pujas, exam days
  const [spending, setSpending] = useSynced('spending', []); // More → Grocery spending: {id, date, amount, what, kind, from}
  const [chatOpen, setChatOpen] = useState(false);
  const [catalog, setCatalog] = useState(getCatalog);
  const [catalogFailed, setCatalogFailed] = useState(false);
  const [toast, setToast] = useState(null);
  const [aiStatus, setAiStatus] = useState({ checked: false, ai: false, server: false });
  const [auth, setAuth] = useState({ checked: false, user: null, household: null, accounts: [], admin: null });
  const [supportUnread, setSupportUnread] = useState(0); // replies from the Ballava team not opened yet
  const [guest, setGuest] = useState(() => isGuest() && !hasReturned() && !onSignInPage());

  // The app's language: the words already on this device straight away, then the latest ones (a re-render shows them).
  if (useLanguage(prefs.lang)) relabel();
  const [, wordsArrived] = useState(0);
  useEffect(() => {
    setCatalog(getCatalog());
    loadLanguage(prefs.lang).then(changed => { if (changed) { relabel(); setCatalog(getCatalog()); wordsArrived(n => n + 1); } });
  }, [prefs.lang]);
  // Settings → Look (theme, colour, text size...), applied to the whole page, even before signing in.
  useEffect(() => { applyLook(prefs); }, [prefs.theme, prefs.accent, prefs.textSize, prefs.reduceMotion, prefs.showCalories, prefs.voiceRate, prefs.haptics]);
  // Settings → Open the app on: only when the app opens without a page in the address.
  useEffect(() => { if (!location.hash && prefs.startPage && prefs.startPage !== 'dashboard') go(prefs.startPage); }, []);

  // A message at the top for a few seconds. It slides away at the end, or when tapped.
  const toastTimers = useRef([]);
  const dismissToast = useCallback((id, after = 0) => {
    toastTimers.current.push(setTimeout(() => setToast(x => (x && x.id === id ? { ...x, leaving: true } : x)), after));
    toastTimers.current.push(setTimeout(() => setToast(x => (x && x.id === id ? null : x)), after + 300));
  }, []);
  const notify = useCallback((msg) => {
    const id = Date.now() + Math.random();
    toastTimers.current.forEach(clearTimeout);
    toastTimers.current = [];
    setToast({ text: msg, id });
    dismissToast(id, 3200);
  }, [dismissToast]);

  // Signed out (here, or in another tab): this account's data leaves the device, and the tab shows the sign-in page,
  // where other accounts signed in on this browser are one tap away.
  const signedOut = useCallback(() => {
    wipeDevice();
    pinAccount(NONE);
    location.hash = '#/login';
    location.reload();
  }, []);

  // The server said "not signed in" while saving. Double-check before clearing this phone,
  // so a passing server hiccup never throws away changes that haven't been saved yet.
  const sessionLost = useCallback(async () => {
    try {
      const me = await api('me');
      if (!me.user) signedOut();
    } catch { /* can't tell right now: keep everything and try again later */ }
  }, [signedOut]);

  // Who this tab is signed in as. Several family accounts can be signed in on one browser; this tab keeps its own
  // (src/account.js), and its family data is that account's own on this device.
  const loadMe = useCallback(async ({ merge = false, rejoined = false } = {}) => {
    const me = await api('me');
    if (me.user) pinAccount(me.user.id); // a new tab keeps the account it started with
    openStore(me.user?.id || null, { bringGuest: merge && !!me.user });
    setAuth({ checked: true, user: me.user, household: me.household || null, accounts: me.accounts || [], admin: me.admin || null });
    setSupportUnread(me.supportUnread || 0);
    if (!me.user) return;
    if (rejoined) await rejoin(sessionLost);
    else await startSync({ merge, onLost: sessionLost });
  }, [sessionLost]);

  // Is the AI switched on? Asked when the app opens, again whenever Chef or Recipe Studio opens,
  // and when you come back to the tab, so a server restart or a newly added key never leaves it stuck on "off".
  const held = useRef({ stamp: null, loading: false }); // which version of the recipe book and festivals this screen has
  const loadCatalog = useCallback(async () => {
    if (held.current.loading) return;
    held.current.loading = true;
    try {
      const c = await api('catalog');
      storeCatalog(c);
      setCatalog(getCatalog());
      held.current.stamp = c.stamp;
    } finally { held.current.loading = false; }
  }, []);
  const refreshAi = useCallback(() => api('health')
    .then(d => { setAiStatus({ checked: true, ai: !!d.ai, provider: d.aiProvider || null, server: true, retentionDays: d.retentionDays });
      // Admins changed something (a festival, an announcement, a recipe)? Fetch it, without a reload.
      if (d.catalog !== held.current.stamp) loadCatalog().catch(() => {});
      return d;
    })
    .catch(() => setAiStatus(s => ({ ...s, checked: true, server: false }))), []);
  useEffect(() => {
    const onFocus = () => refreshAi();
    window.addEventListener('focus', onFocus);
    const timer = setInterval(() => document.visibilityState === 'visible' && refreshAi(), 30000);
    return () => { window.removeEventListener('focus', onFocus); clearInterval(timer); };
  }, [refreshAi]);

  // Ballava keeps things for 6 months (the server decides how long). Old meals, saved dishes and AI recipes are
  // trimmed on this phone too, so they don't linger offline or for people using it without an account.
  useEffect(() => {
    const days = aiStatus.retentionDays;
    if (!days) return;
    const cutMs = Date.now() - days * 86400000;
    const cutDay = dayKey(cutMs);
    const fresh = h => (h.date ? h.date >= cutDay : (h.at || 0) >= cutMs);
    if (history.some(h => !fresh(h))) setHistory(hs => hs.filter(fresh));
    if (savedDishes.some(s => s.at && s.at < cutMs)) setSavedDishes(ss => ss.filter(s => !s.at || s.at >= cutMs));
    const keep = new Set(savedDishes.map(s => s.id));
    if (Object.values(aiRecipes).some(r => r.createdAt && r.createdAt < cutMs && !keep.has(r.id))) {
      setAiRecipes(rs => Object.fromEntries(Object.entries(rs).filter(([id, r]) => !r.createdAt || r.createdAt >= cutMs || keep.has(id))));
    }
    try {
      const chats = JSON.parse(localStorage.getItem(storeKey('chats')) || 'null');
      if (chats?.list?.some(c => (c.at || 0) < cutMs)) {
        localStorage.setItem(storeKey('chats'), JSON.stringify({ ...chats, list: chats.list.filter(c => (c.at || 0) >= cutMs) }));
      }
    } catch { /* nothing saved */ }
  }, [aiStatus.retentionDays]);

  useEffect(() => {
    loadMe().catch(() => {
      // No connection: if this device was signed in, keep working from what it has.
      let cached = null;
      try { cached = JSON.parse(localStorage.getItem(storeKey('_me')) || 'null'); } catch { /* nothing stored */ }
      setAuth({ checked: true, user: cached, household: null, accounts: [], admin: null });
      if (cached) startSync({ onLost: sessionLost });
    });
    // The recipe book comes from the Python server, and is kept on the phone for offline use.
    loadCatalog().catch(() => setCatalogFailed(true)).then(refreshAi);
  }, [loadMe]);

  useEffect(() => {
    try { if (auth.user) localStorage.setItem(storeKey('_me'), JSON.stringify(auth.user)); } catch { /* ignore */ }
  }, [auth.user]);

  // 🔔 Phone alerts come in the app's language and at the family's time: keep the server's copy of both up to date.
  useEffect(() => { if (auth.user?.id) refreshAlerts(prefs.lang || 'en'); }, [auth.user?.id, prefs.lang]);

  // A reply from the Ballava team shows as a red dot on More, even when the app stays open.
  useEffect(() => {
    if (!auth.user) return undefined;
    const check = () => api('me').then(me => { if (me.user) setSupportUnread(me.supportUnread || 0); }).catch(() => {});
    window.addEventListener('focus', check);
    return () => window.removeEventListener('focus', check);
  }, [auth.user]);

  // Latest rating per recipe: Ballava learns your "andaaz" (taste) from this.
  const ratings = useMemo(() => {
    const r = {};
    for (const h of history) if (h.rating && h.recipeId) r[h.recipeId] = h.rating;
    return r;
  }, [history]);

  // Older diary entries only have a timestamp; give each a day and a meal for display.
  const log = useMemo(() => history.map(h => ({ ...h, date: h.date || dayKey(h.at), slot: h.slot || slotNow(h.at) })), [history]);
  // What the family knows, sent along whenever the Python brain is asked something.
  // sundaySpecial: biryani, puri bhaji and other special dishes on Sunday mornings and afternoons (on unless switched off).
  // seasonal and city: dishes for the season and the city's weather (Settings -> Season and weather).
  const family = useMemo(() => ({ pantry, members, history, pins, aiRecipes, savedDishes, occasions, fastDays: prefs.fastDays, notKept: prefs.notKept,
    sundaySpecial: prefs.sundaySpecial !== false, seasonal: prefs.seasonal !== false, city: prefs.city || '' }),
  [pantry, members, history, pins, aiRecipes, savedDishes, occasions, prefs.fastDays, prefs.notKept, prefs.sundaySpecial, prefs.seasonal, prefs.city]);
  // Who fasts in the next month (weekly fasts, fasting festivals and chosen days), worked out by Python.
  const fastInfo = useBrain('fasts', { ...family, festivals: catalog.festivals }, auth.checked && hasCatalog() && !PUBLIC_PAGES.includes(route[0]));
  const fasts = fastInfo.data?.fasts || null;
  // "Fasting today" used to stay ticked for ever. It's now a choice for one day, so yesterday's fast ends by itself.
  useEffect(() => {
    const ticked = members.filter(m => m.fasting).map(m => m.name);
    if (!ticked.length) return;
    const today = dayKey();
    setPrefs(p => ({ ...p, fastDays: { ...p.fastDays, [today]: ticked.length === members.length ? ['*'] : ticked } }));
    setMembers(ms => ms.map(({ fasting: _f, ...m }) => m));
  }, [members]);

  // 🎉 A birthday, anniversary, puja or exam days (Family) are said once a week before, and once on the day. The Dashboard keeps a card.
  useEffect(() => {
    if (!auth.checked || PUBLIC_PAGES.includes(route[0])) return;
    const today = dayKey();
    const told = prefs.daysTold || {};
    const said = e => `${e.key}:${e.days ? 'soon' : 'day'}`;
    const due = upcomingDays(members, occasions, today).filter(e => !(e.kind === 'exam' && e.start < today) && !told[said(e)]);
    if (!due.length) return;
    notify(remindText(due[0], today));
    const still = Object.fromEntries(Object.entries(told).filter(([, date]) => date >= today));
    setPrefs(p => ({ ...p, daysTold: { ...still, ...Object.fromEntries(due.map(e => [said(e), e.date])) } }));
  }, [auth.checked, members, occasions, prefs.daysTold]);

  // `items` are ingredient ids, or {id, shelfDays, grams, restock}: shelfDays for an item of the family's own (not in
  // Ballava's list yet, so the server guessed how long it keeps), grams for how much was bought (from the shopping list,
  // so Ballava can tell when it runs low), and restock for something bought again: it's counted afresh from today, with
  // a new use-by date. Returns the ids that were actually new (so messages can be accurate).
  const addToPantry = useCallback((items) => {
    const now = Date.now();
    const days = {}, grams = {}, again = new Set();
    const ids = items.map(it => {
      if (typeof it === 'string') return it;
      if (it.shelfDays) days[it.id] = it.shelfDays;
      if (it.grams > 0) grams[it.id] = it.grams;
      if (it.restock) again.add(it.id);
      return it.id;
    });
    const have = new Set(pantry.map(p => p.id));
    const added = [...new Set(ids)].filter(id => !have.has(id));
    const expiry = id => (days[id] ? now + days[id] * DAY : defaultExpiry(id, now));
    const amount = id => (grams[id] ? { amount: grams[id] } : {});
    if (added.length || [...again].some(id => have.has(id))) {
      setPantry(prev => {
        const h = new Set(prev.map(p => p.id));
        const kept = prev.map(p => (again.has(p.id) ? { ...p, stockFrom: now, amount: grams[p.id], expiresAt: expiry(p.id) ?? p.expiresAt } : p));
        return [...kept, ...added.filter(id => !h.has(id)).map(id => ({ id, addedAt: now, expiresAt: expiry(id), ...amount(id) }))];
      });
    }
    return added;
  }, [pantry, setPantry]);

  // Like addToPantry: ids, or {id, shelfDays} for an item of the family's own (kept, for when it's bought), with
  // {amount, grams} when Ballava says how much to buy (a staple running low: "5 kg").
  const addToShopping = useCallback((items) => {
    setShopping(prev => {
      const have = new Set(prev.map(s => s.id));
      const rows = items.map(it => (typeof it === 'string' ? { id: it }
        : { id: it.id, shelfDays: it.shelfDays || undefined, amount: it.amount || undefined, grams: it.grams || undefined }));
      return [...prev, ...rows.filter(r => !have.has(r.id) && have.add(r.id)).map(r => ({ ...r, done: false }))];
    });
  }, [setShopping]);

  // 🧾 Money spent on groceries ({amount, what, kind, from: 'typed' | 'list' | 'bill', items, date}), shared with the family.
  const addSpending = useCallback(entry => {
    const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
    setSpending(list => [...list, { id, at: Date.now(), date: dayKey(), kind: 'groceries', ...entry }]);
  }, [setSpending]);

  // `nutrition`: calories typed in or estimated for this meal ({kcal, protein, carbs, fat, source}); `out`: eaten out (a party,
  // a restaurant), from the dashboard's "Ate out?" box.
  const logMeal = useCallback(({ recipeId = null, name, date = dayKey(), slot = slotNow(), rating = null, saved = [], nutrition = null, out = false }) => {
    const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
    setHistory(h => [...h, { id, recipeId, name, date, slot, at: Date.now(), rating, saved, ...(nutrition && { nutrition }), ...(out && { out: true }) }]);
  }, [setHistory]);

  const findRecipe = useCallback(id => recipeById(id) || aiRecipes[id], [aiRecipes, catalog]);

  // ❤️ Saved dishes, shared with the family. AI recipes are kept in aiRecipes, so saving one keeps it too.
  const savedIds = useMemo(() => new Set(savedDishes.map(s => s.id)), [savedDishes]);
  const isSaved = useCallback(id => savedIds.has(id), [savedIds]);
  const toggleSave = useCallback(recipe => {
    const on = savedIds.has(recipe.id);
    setSavedDishes(list => (on ? list.filter(s => s.id !== recipe.id) : [...list.filter(s => s.id !== recipe.id), { id: recipe.id, at: Date.now() }]));
    if (!on && recipe.ai) setAiRecipes(r => ({ ...r, [recipe.id]: recipe }));
    notify(on ? t("Removed {name} from saved dishes", { name: recipe.name }) : t("Saved {name} ❤️", { name: recipe.name }));
  }, [savedIds, setSavedDishes, setAiRecipes, notify]);

  const [screen, param, extraParam] = route;
  // Moving to another screen closes the AI window; the old #/ask address opens it.
  useEffect(() => { setChatOpen(screen === 'ask'); }, [screen, param]);
  // On a computer: Ctrl+K (⌘K on a Mac) opens and closes Chef, and / jumps to the page's box to type in.
  useEffect(() => {
    const onKey = e => {
      if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === 'k') { e.preventDefault(); setChatOpen(o => !o); return; }
      if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey || typing(document.activeElement)) return;
      const box = document.querySelector('main .add-bar input, main input[type="search"], main input.search');
      if (box) { e.preventDefault(); box.focus(); }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);
  if (screen === 'vote') return <Vote group={param} choice={extraParam} />;
  if (screen === 'listen') return <Listen code={param} />;

  if (!auth.checked) return <div className="splash"><span className="brand-mark">B</span></div>;
  if ((!auth.user && !guest) || screen === 'login') {
    const start = () => { if (onSignInPage()) go('dashboard'); };
    return <Login accounts={auth.accounts} admin={auth.admin} start={param} problem={extraParam}
      onDone={async () => { await loadMe({ merge: true }); start(); }}
      onChoose={async id => { pinAccount(id); await loadMe(); start(); }}
      onGuest={() => { try { localStorage.setItem('ballava.guest', '1'); } catch { /* ok */ } pinAccount(''); openStore(null); setGuest(true); go('dashboard'); }}
      server={aiStatus.server || !aiStatus.checked} />;
  }

  if (!hasCatalog()) {
    return (
      <div className="splash">
        <div className="center">
          <span className="brand-mark">B</span>
          <p className="muted">{catalogFailed ? t("Ballava needs an internet connection the first time it opens. Please connect and refresh.") : t("Loading recipes…")}</p>
        </div>
      </div>
    );
  }

  const ctx = {
    pantry, setPantry, addToPantry, members, setMembers, occasions, setOccasions, shopping, setShopping, addToShopping, history, setHistory, log, logMeal, ratings, aiRecipes, setAiRecipes,
    filters, setFilters, notify, aiStatus, findRecipe, plan, setPlan, pins, setPins, prefs, setPrefs, catalog, family, fasts, fastsLoading: fastInfo.loading, auth, loadMe, signedOut,
    spending, setSpending, addSpending, savedDishes, isSaved, toggleSave, openAssistant: () => setChatOpen(true), refreshAi, supportUnread, setSupportUnread,
  };

  let body;
  switch (screen) {
    case 'pantry': body = <Pantry {...ctx} />; break;
    case 'recipe': body = <Recipe {...ctx} recipe={findRecipe(param)} />; break;
    case 'cook': body = <Cook {...ctx} recipe={findRecipe(param)} />; break;
    case 'bachao': body = <Bachao {...ctx} />; break;
    case 'family': body = <Family {...ctx} />; break;
    case 'list': body = <Shopping {...ctx} />; break;
    case 'ai': body = <AiChef {...ctx} />; break;
    case 'plan': body = <Plan {...ctx} />; break;
    case 'dashboard': case 'track': body = <Dashboard {...ctx} view={screen === 'track' ? 'diary' : 'overview'} />; break;
    case 'more': body = <More {...ctx} />; break;
    case 'saved': body = <Saved {...ctx} />; break;
    case 'settings': body = <Settings {...ctx} />; break;
    case 'account': body = <Account {...ctx} />; break;
    case 'support': body = <Support {...ctx} param={param} />; break;
    case 'spending': body = <Spending {...ctx} />; break;
    default: body = <Home {...ctx} />; // also #/ask, the old chat address: Home with the AI window open
  }

  // The Dashboard comes first; 🧑‍🍳 Chef sits in the middle of the bar, one tap away on every screen.
  // On a computer the same bar becomes a sidebar on the left (see the end of styles.css).
  const tabs = [
    ['dashboard', t("Dashboard"), '📊'], ['home', t("Cook"), '🍳'], ['plan', t("Plan"), '🗓️'], ['chef', t("Chef"), '🧑‍🍳'], ['pantry', t("Kitchen"), '🧺'],
    ['list', t("List"), '🛒'], ['more', t("More"), '☰'],
  ];
  const moreScreens = ['more', 'family', 'bachao', 'account', 'saved', 'settings', 'support', 'spending'];
  const active = id => (id === 'more' ? moreScreens.includes(screen)
    : id === 'dashboard' ? ['dashboard', 'track'].includes(screen)
      : screen === id || (id === 'home' && !['plan', 'track', 'dashboard', 'pantry', 'list', ...moreScreens].includes(screen)));
  const hideNav = screen === 'cook';
  const listCount = shopping.filter(s => !s.done).length;

  return (
    <div className={'app' + (hideNav ? " no-nav" : '') + (chatOpen ? " chat-open" : '')}>
      <main>{body}</main>
      {chatOpen && <Assistant screen={screen} param={param} onClose={() => setChatOpen(false)} ctx={ctx} />}
      {toast && <div key={toast.id} className={'toast' + (toast.leaving ? ' leaving' : '')} role="status" onClick={() => dismissToast(toast.id)}>{toast.text}</div>}
      {!hideNav && (
        <nav className="tabbar" aria-label={t("Main")}>
          <TabGlider watch={`${screen}|${chatOpen}|${prefs.lang || ''}`} />
          <a className="nav-brand" href="#/dashboard" aria-label={t("Ballava, go to the dashboard")}><span className="brand-mark" aria-hidden="true">B</span><span>{t("Ballava")}</span></a>
          {tabs.map(([id, label, icon]) => (id === 'chef' ? (
            <button key={id} className={'ai-tab' + (chatOpen ? " active" : '')} onClick={() => setChatOpen(o => !o)}
              aria-label={t("Ballava Chef")} aria-expanded={chatOpen}>
              <span className="ai-orb" aria-hidden="true">{icon}</span>
              <span>{label}</span>
            </button>
          ) : (
            <button key={id} className={active(id) && !chatOpen ? 'active' : ''} onClick={() => {
              setChatOpen(false);
              // The page you're on: back to its top, as on a phone's own apps.
              if (!chatOpen && location.hash.replace(/^#\/?/, '') === id) window.scrollTo({ top: 0, behavior: reduced() ? 'auto' : 'smooth' });
              else go(id);
            }}
              aria-label={t(label) + (id === 'more' && supportUnread > 0 ? ', ' + (supportUnread === 1 ? t('1 new reply from the Ballava team') : t('{count} new replies from the Ballava team', { count: supportUnread })) : '')}>
              <span className="tab-icon" aria-hidden="true">{icon}</span>
              <span>{t(label)}</span>
              {id === 'list' && listCount > 0 && <span className="badge">{listCount}</span>}
              {id === 'more' && supportUnread > 0 && <span className="badge">{supportUnread}</span>}
            </button>
          )))}
        </nav>
      )}
    </div>
  );
}
