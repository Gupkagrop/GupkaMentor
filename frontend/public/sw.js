// Рабочие данные, ключи и API никогда не попадают в кэш.
self.addEventListener('fetch', event => {
  const request = event.request
  const url = new URL(request.url)
  if (request.mode !== 'navigate' || request.method !== 'GET' ||
      url.origin !== self.location.origin || url.pathname.startsWith('/api/')) return
  event.respondWith(fetch(request).catch(() => new Response(
    '<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>GupkaMentor · Нет сети</title><main style="font:18px system-ui;max-width:28em;margin:15vh auto;padding:24px"><h1>Нет подключения</h1><p>Проверьте сеть и повторите загрузку страницы.</p><button style="font:inherit;padding:12px 20px" onclick="location.reload()">Попробовать снова</button></main></html>',
    {headers:{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store'}}
  )))
})
