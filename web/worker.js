self.addEventListener('install', event => {
  event.waitUntil(caches.open(cacheName).then(cache => cache.addAll(files)).then(() => self.skipWaiting()))
})

self.addEventListener('activate', event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys
    .filter(key => key.startsWith('clinic-flow-') && key !== cacheName)
    .map(key => caches.delete(key)))).then(() => self.clients.claim()))
})

self.addEventListener('fetch', event => {
  const url = new URL(event.request.url)
  if (event.request.method !== 'GET' || url.origin !== self.location.origin) return
  const path = url.pathname === '/' ? '/index.html' : url.pathname
  if (path === '/index.html') {
    // Always check for a new build on navigation. Keep the offline shell as a fallback.
    event.respondWith(fetch(event.request, { cache: 'no-cache' }).catch(async () => {
      const cache = await caches.open(cacheName)
      return (await cache.match(path)) ?? Response.error()
    }))
    return
  }
  if (!files.includes(path)) return
  event.respondWith(caches.open(cacheName).then(async cache =>
    (await cache.match(path)) ?? fetch(event.request)))
})
