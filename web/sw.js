// Keeps the page on the device, so it opens without a signal.
// With a signal it opens the newest version, but never waits more than 3 seconds for it.
// A browser that is closed while it writes can lose both the old file and the new one. So there are two copies, a file is
// only written when it has changed, and the second copy is left alone until the first one is finished.
// The orders are not in here: the page saves them in the browser's own storage.
const COPIES = ['sales-tracker', 'sales-tracker-2'], FILES = ['./', 'manifest.json', 'icon-192.png', 'icon-512.png'];

const version = reply => reply.headers.get('etag') ?? reply.headers.get('last-modified');

async function keep(request, reply) {
  const copies = await Promise.all(COPIES.map(async name => { const copy = await caches.open(name); return { copy, old: await copy.match(request, { ignoreSearch: true }) }; }));
  for (const { copy, old } of copies.sort((a, b) => !!a.old - !!b.old)) {           // a copy without the file comes first, because the other one may be the last
    if (!old || !version(old) || version(old) !== version(reply)) await copy.put(request, reply.clone());
  }
}

self.addEventListener('install', e => e.waitUntil(Promise.all(FILES.map(async file => {
  const reply = await fetch(file, { cache: 'no-cache' });
  if (!reply.ok) throw new Error(`${file} is not there`);
  await keep(new Request(file), reply);
})).then(() => self.skipWaiting())));
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));

self.addEventListener('fetch', e => {
  if (e.request.method !== 'GET' || !e.request.url.startsWith(self.registration.scope)) return;
  e.respondWith(answer(e));
});

async function answer(e) {
  const kept = await caches.match(e.request, { ignoreSearch: true });
  const fresh = fetch(e.request.url, { cache: 'no-cache' }).then(async reply => {
    if (reply.ok) await keep(e.request, reply);
    return reply.ok || !kept ? reply : kept;
  });
  if (!kept) return fresh;
  e.waitUntil(fresh.catch(() => {}));       // a slow reply still updates the copies for next time
  return Promise.race([fresh.catch(() => kept), new Promise(done => setTimeout(done, 3000, kept))]);
}
