// Keeps a copy of the page on the device, so it opens without a signal.
// With a signal it opens the newest version, but never waits more than 3 seconds for it.
// The orders are not in here: the page saves them in the browser's own storage.
const CACHE = 'sales-tracker', FILES = ['./', 'app.webmanifest', 'icon-192.png', 'icon-512.png'];

self.addEventListener('install', e => e.waitUntil(caches.open(CACHE).then(c => c.addAll(FILES)).then(() => self.skipWaiting())));
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));

self.addEventListener('fetch', e => {
  if (e.request.method !== 'GET' || !e.request.url.startsWith(self.registration.scope)) return;
  e.respondWith(answer(e));
});

async function answer(e) {
  const cache = await caches.open(CACHE), kept = await cache.match(e.request, { ignoreSearch: true });
  const fresh = fetch(e.request.url, { cache: 'no-cache' }).then(async reply => {
    if (reply.ok) await cache.put(e.request, reply.clone());
    return reply.ok || !kept ? reply : kept;
  });
  if (!kept) return fresh;
  e.waitUntil(fresh.catch(() => {}));       // a slow reply still updates the copy for next time
  return Promise.race([fresh.catch(() => kept), new Promise(done => setTimeout(done, 3000, kept))]);
}
