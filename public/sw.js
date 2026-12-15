// Ballava service worker: lets the app open even with no internet.
const CACHE = 'ballava-__BUILD__';
const SHELL = ['./', 'index.html', 'app.js?v=__BUILD__', 'app.css?v=__BUILD__', 'manifest.webmanifest', 'icon.svg', 'icon-192.png'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim()));
});

// The daily phone alert (Settings -> Phone alerts; written by kitchen/reminders.py, encrypted for this phone only).
self.addEventListener('push', e => {
  let msg = {};
  try { msg = e.data ? e.data.json() : {}; } catch { msg = { body: e.data ? e.data.text() : '' }; }
  const actions = Array.isArray(msg.actions) ? msg.actions.slice(0, 2) : []; // "Remove from kitchen", "Add to shopping list"
  e.waitUntil(self.registration.showNotification(msg.title || 'Ballava', {
    body: msg.body || '', tag: msg.tag || 'ballava', icon: 'icon-192.png', badge: 'icon-192.png', actions,
    data: { url: msg.url || './', act: msg.act || null },
  }));
});

// A button on the alert: done straight away, without opening the app (kitchen/reminders.py press). The alert carries a
// signed note of whose it is and what it named; the answer is shown as a short notice. If that fails, the app opens instead.
function pressButton(n, action) {
  const done = say => self.registration.showNotification('Ballava', { body: say, tag: 'ballava-done', icon: 'icon-192.png', badge: 'icon-192.png', data: { url: n.data.url } });
  return fetch(new URL('api/push/act', self.registration.scope), {
    method: 'POST', credentials: 'omit', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ token: n.data.act, action }),
  }).then(r => r.json().then(a => (r.ok ? done(a.say) : done(a.error || 'Ballava')))).catch(() => self.clients.openWindow(new URL(n.data.url || './', self.registration.scope).href));
}

// Tapping a notice (the cooker whistles are done, or the daily alert) brings Ballava back to the front, on the right screen.
self.addEventListener('notificationclick', e => {
  e.notification.close();
  if (e.action && e.notification.data && e.notification.data.act) { e.waitUntil(pressButton(e.notification, e.action)); return; }
  const url = new URL((e.notification.data && e.notification.data.url) || './', self.registration.scope);
  const target = url.origin === location.origin ? url.href : self.registration.scope; // only ever our own pages
  e.waitUntil(self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(open => {
    const tab = open[0];
    if (!tab) return self.clients.openWindow(target);
    return tab.focus().then(t => (target !== self.registration.scope && 'navigate' in t ? t.navigate(target) : t)).catch(() => tab.focus());
  }));
});

self.addEventListener('fetch', e => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET' || url.origin !== location.origin || url.pathname.includes('/api/') || url.pathname.startsWith('/v/') || url.pathname.includes('admin')
    || url.searchParams.has('code') || url.searchParams.has('error')) return; // API always live; sign-in details are never kept
  e.respondWith(
    caches.match(e.request).then(hit => hit || fetch(e.request).then(res => {
      const copy = res.clone();
      if (res.ok) caches.open(CACHE).then(c => c.put(e.request, copy));
      return res;
    }).catch(() => caches.match('index.html')))
  );
});
