self.addEventListener('install', event => {
  event.waitUntil(caches.open(cacheName).then(cache => cache.addAll(files)))
})

self.addEventListener('activate', event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys
    .filter(key => key.startsWith('clinic-flow-') && key !== cacheName)
    .map(key => caches.delete(key)))))
})

self.addEventListener('fetch', event => {
  const url = new URL(event.request.url)
  if (event.request.method !== 'GET' || url.origin !== self.location.origin) return
  const path = url.pathname === '/' ? '/index.html' : url.pathname
  if (!files.includes(path)) return
  event.respondWith(caches.open(cacheName).then(async cache =>
    (await cache.match(path)) ?? fetch(event.request)))
})
