// Кэш содержит только общедоступные статические файлы автономного экрана.
const CACHE = 'gupkamentor-offline-reader-v1'
const FILES = ['/offline.html','/offline-reader.css','/offline-reader.js','/offline-vault.js']
self.addEventListener('install', event => {
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(FILES)))
})
self.addEventListener('activate', event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(key => key.startsWith('gupkamentor-offline-reader-') && key !== CACHE).map(key => caches.delete(key)))))
})
self.addEventListener('fetch', event => {
  const request = event.request
  const url = new URL(request.url)
  if (request.method !== 'GET' || url.origin !== self.location.origin || (url.pathname === '/api' || url.pathname.startsWith('/api/'))) return
  if (FILES.includes(url.pathname) && !url.search) {
    event.respondWith(caches.open(CACHE).then(async cache => (await cache.match(url.pathname)) || fetch(request)))
    return
  }
  if (request.mode !== 'navigate') return
  event.respondWith(fetch(request).catch(async () => {
    const reader = await caches.match('/offline.html')
    return reader || new Response('Нет подключения. Подключитесь к сети и повторите попытку.',{headers:{'Content-Type':'text/plain; charset=utf-8','Cache-Control':'no-store'}})
  }))
})
