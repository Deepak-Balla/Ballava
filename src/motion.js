// Motion and touch: what makes Ballava feel like an app rather than a web page.
// - Pages slide: forward into a recipe, back out of it, sideways between the tabs (the browser's View Transitions; where
//   a browser has none, each page fades in instead, styles.css).
// - Going back returns to the same place on the page.
// - A ripple where you tap, a light buzz on Android phones (Settings → Look), and on a computer a soft light that follows
//   the mouse over dishes and menus.
// - A thin bar along the top while Ballava is working something out.
// "Less movement" (Settings → Look) or the phone's own reduce-motion setting turns all of it off.
import { useLayoutEffect, useRef } from 'react';

const root = () => document.documentElement;
export const reduced = () => root().dataset.motion === 'reduce' || !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

// ---- Page changes
const TABS = ['dashboard', 'track', 'home', 'plan', 'pantry', 'list', 'more']; // in the order of the navigation bar
const depth = screen => (TABS.includes(screen) ? 0 : screen === 'cook' ? 2 : 1); // a tab, a page inside one, cook mode
const screenOf = address => address.split('/')[0];

let trail = []; // the addresses visited in this tab, newest last
const scrolls = new Map(); // address -> how far down that page was
let seq = 0;

/** `from` and `to` are addresses ('recipe/dal_tadka'). Which way the page goes, and where to scroll the new one to. */
export function pageChange(from, to) {
  if (!trail.length) trail = [from];
  scrolls.set(from, window.scrollY);
  if (scrolls.size > 60) scrolls.delete(scrolls.keys().next().value);
  const back = trail.length > 1 && trail[trail.length - 2] === to;
  if (back) trail.pop();
  else trail = [...trail, to].slice(-40);
  const a = screenOf(from), b = screenOf(to);
  const way = back ? 'back' : depth(b) !== depth(a) ? (depth(b) > depth(a) ? 'forward' : 'back')
    : depth(a) === 0 && TABS.indexOf(b) < TABS.indexOf(a) ? 'back' : 'forward';
  return { way, y: back ? scrolls.get(to) || 0 : 0 };
}

/** Runs `update` (which changes the page) with the old page sliding out and the new one in, where the browser can. */
export function withTransition(update, way = 'forward') {
  const el = root();
  if (!document.startViewTransition || reduced() || document.visibilityState !== 'visible') { update(); return; }
  const id = ++seq;
  el.classList.add('vt'); // from now on pages slide instead of fading in (styles.css)
  el.dataset.nav = way;
  let vt;
  try { vt = document.startViewTransition(update); } catch { delete el.dataset.nav; update(); return; }
  // A transition that's cut short (another page change came quickly) is fine: the page still changes.
  vt.ready.catch(() => {});
  vt.updateCallbackDone.catch(() => {});
  vt.finished.catch(() => {}).then(() => { if (id === seq) delete el.dataset.nav; });
}

/** Scrolls to `y`. The page may still be filling in (a list arriving), so it keeps trying for a moment, unless you scroll. */
export function scrollToY(y) {
  window.scrollTo(0, y);
  if (y <= 0) return;
  let tries = 0, timer = 0;
  const stop = () => { clearTimeout(timer); ['wheel', 'touchstart', 'keydown'].forEach(n => window.removeEventListener(n, stop)); };
  ['wheel', 'touchstart', 'keydown'].forEach(n => window.addEventListener(n, stop, { passive: true }));
  const again = () => {
    if (++tries > 16 || Math.abs(window.scrollY - y) < 2) { stop(); return; }
    window.scrollTo(0, y);
    timer = setTimeout(again, 60);
  };
  timer = setTimeout(again, 60);
}

// ---- The bar along the top, for waits long enough to notice
let working = 0, showing = 0;
export function busy(change) {
  const was = working;
  working = Math.max(0, working + change);
  if (working && !was) showing = setTimeout(() => { root().dataset.busy = ''; }, 300);
  if (!working) { clearTimeout(showing); delete root().dataset.busy; }
}

// ---- Tap and hover
const RIPPLE = ['.btn:not(.link)', '.chip', '.seg', '.menu-item', '.dish-card', '.quick-grid button', '.saved-tile-btn', '.swap-option', '.icon-btn',
  '.tabbar button:not(.ai-tab)', '.recent-chat', '.chat-list-open', '.swatch', '.ask-bar', '.soon-banner', '.link-card'].join(', ');
const BUZZ = '.tabbar button, .chip, .seg, .save-btn, .swatch, .stars button, .btn.primary, input[type="checkbox"]';
const GLOW = '.dish-card, .menu-item, .quick-grid button, .saved-tile-btn, .swap-option';

function ripple(el, x, y) {
  const box = el.getBoundingClientRect();
  const size = Math.hypot(box.width, box.height) * 2;
  const dot = document.createElement('span');
  dot.className = 'ripple';
  dot.setAttribute('aria-hidden', 'true');
  dot.style.cssText = `width:${size}px;height:${size}px;left:${x - box.left - size / 2}px;top:${y - box.top - size / 2}px`;
  el.appendChild(dot);
  const gone = () => dot.remove();
  dot.addEventListener('animationend', gone);
  setTimeout(gone, 1000);
}

/** Once, when the app starts (src/main.jsx). */
export function installFeel() {
  const mouse = window.matchMedia?.('(hover: hover) and (pointer: fine)');
  document.addEventListener('pointerdown', e => {
    if (e.button !== 0 || reduced()) return;
    const el = e.target.closest?.(RIPPLE);
    if (el && !el.disabled) ripple(el, e.clientX, e.clientY);
  }, { passive: true });
  // A light buzz for a tap that changes something (only phones can, and only Android ones do).
  document.addEventListener('click', e => {
    if (root().dataset.haptics === 'off' || !navigator.vibrate || mouse?.matches || !e.target.closest?.(BUZZ)) return;
    try { navigator.vibrate(8); } catch { /* not allowed here */ }
  }, true);
  if (mouse) {
    let frame = 0, last = null;
    document.addEventListener('pointermove', e => {
      last = e;
      if (frame) return;
      frame = requestAnimationFrame(() => {
        frame = 0;
        const el = mouse.matches && last.target.closest?.(GLOW);
        if (!el) return;
        const box = el.getBoundingClientRect();
        el.style.setProperty('--mx', `${Math.round(last.clientX - box.left)}px`);
        el.style.setProperty('--my', `${Math.round(last.clientY - box.top)}px`);
      });
    }, { passive: true });
  }
  // Scrolled down: the top bar of an inner page turns to glass (styles.css).
  let down = null;
  const onScroll = () => {
    const now = window.scrollY > 8;
    if (now === down) return;
    down = now;
    if (now) root().dataset.scrolled = ''; else delete root().dataset.scrolled;
  };
  window.addEventListener('scroll', onScroll, { passive: true });
  onScroll();
}

/** Items of a list glide to their new places when it changes (a ticked item moving down, one removed above), and new ones
 * fade in. The list must be positioned (styles.css) and each item carry data-flip="<its id>". */
export function useFlip(ref) {
  const before = useRef(null);
  useLayoutEffect(() => {
    const list = ref.current;
    if (!list) return;
    const now = new Map();
    for (const el of list.children) if (el.dataset.flip) now.set(el.dataset.flip, [el.offsetLeft, el.offsetTop]);
    const was = before.current;
    before.current = now;
    if (!was || reduced() || typeof list.animate !== 'function') return;
    for (const el of list.children) {
      const key = el.dataset.flip;
      if (!key) continue;
      const a = was.get(key), b = now.get(key);
      if (!a) el.animate([{ opacity: 0, transform: 'scale(.96)' }, { opacity: 1, transform: 'none' }], { duration: 260, easing: 'ease-out' });
      else if (Math.abs(a[0] - b[0]) > 1 || Math.abs(a[1] - b[1]) > 1) {
        el.animate([{ transform: `translate(${a[0] - b[0]}px, ${a[1] - b[1]}px)` }, { transform: 'none' }], { duration: 340, easing: 'cubic-bezier(.2, .8, .2, 1)' });
      }
    }
  });
}
