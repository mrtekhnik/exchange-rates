// Офлайн-кэш «Курсы».
// ВАЖНО: при каждом обновлении приложения увеличивать VERSION вместе с APP_VERSION в index.html —
// по этому изменению телефон узнаёт, что вышла новая версия, и показывает кнопку «Обновить».
// Удаляются только свои старые кэши (kursy-*): на домене mrtekhnik.github.io живут и другие приложения.
// Данные курсов (raw.githubusercontent.com) сервис-воркер не трогает — их кэширует само приложение в IndexedDB.
const VERSION='1.14';
const CACHE = 'kursy-' + VERSION;
const FILES = ['./', './index.html', './manifest.webmanifest', './icon-192.png', './icon-512.png', './icon-maskable.png'];

const OFFLINE_PAGE = '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Курсы</title>'
  + '<body style="margin:0;font-family:sans-serif;background:#F2F4F7;color:#22303F;display:flex;align-items:center;justify-content:center;height:100vh;text-align:center">'
  + '<div style="padding:24px"><h2>Нет сети</h2><p>Сохранённая копия приложения не найдена.<br>Подключитесь к интернету и нажмите «Повторить».</p>'
  + '<button onclick="location.reload()" style="font-size:18px;padding:12px 24px;border:0;border-radius:10px;background:#3E4E6B;color:#fff">Повторить</button></div>';

self.addEventListener('install', e => {
  // Новая версия скачивается целиком и ждёт, пока пользователь нажмёт «Обновить».
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(FILES.map(f => new Request(f, {cache: 'reload'})))));
});
self.addEventListener('message', e => {
  if (e.data === 'SKIP_WAITING') self.skipWaiting();
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(k => k.startsWith('kursy-') && k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET' || new URL(req.url).origin !== location.origin) return;
  const nav = req.mode === 'navigate';
  e.respondWith((async () => {
    try {
      const cache = await caches.open(CACHE);
      let hit = await cache.match(nav ? './index.html' : req, {ignoreSearch: true});
      if (!hit) hit = await caches.match(nav ? new URL('./index.html', self.registration.scope).href : req, {ignoreSearch: true});
      if (hit) return hit;
      return await fetch(req);
    } catch (_) {
      if (!nav) return new Response('', {status: 503});
      return new Response(OFFLINE_PAGE, {status: 503, headers: {'Content-Type': 'text/html; charset=utf-8'}});
    }
  })());
});
