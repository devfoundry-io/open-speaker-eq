/**
 * Service Worker de Open Speaker EQ.
 * Garantiza funcionamiento 100% offline tras la primera carga y mantiene
 * actualizados HTML, CSS, JS, íconos y speakers.json en GitHub Pages.
 */

const CACHE_NAME = 'openspeaker-eq-v2.1.3';
const CACHE_REVISION = 'fdroid1';
const ACTIVE_CACHE = `${CACHE_NAME}-${CACHE_REVISION}`;

const CORE_ASSETS = [
  './',
  './index.html',
  './manifest.json',
  './css/styles.css',
  './js/eqCalculator.js',
  './js/psychoBassWorklet.js',
  './js/autoEqParser.js',
  './js/audioEngine.js',
  './js/micCalibrator.js',
  './js/desktopBridge.js',
  './js/app.js',
  './js/privacy-consent.js',
  './js/android-foss.js',
  './icons/favicon.ico',
  './icons/favicon-32.png',
  './icons/apple-touch-icon.png',
  './icons/icon-192.png',
  './icons/icon-512.png',
  './icons/icon-maskable-512.png',
  './data/speakers.json'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(ACTIVE_CACHE)
      .then((cache) =>
        Promise.allSettled(
          CORE_ASSETS.map((url) =>
            fetch(new Request(url, { cache: 'reload' }))
              .then((res) => (res && res.ok ? cache.put(url, res) : null))
              .catch(() => cache.add(url).catch(() => null))
          )
        )
      )
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(keys.filter((key) => key !== ACTIVE_CACHE).map((key) => caches.delete(key)))
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener('message', (event) => {
  if (event.data && event.data.type === 'SKIP_WAITING') {
    self.skipWaiting();
  }
});

function isViteOrApiPath(pathname) {
  return (
    pathname.startsWith('/api/') ||
    pathname.startsWith('/src/') ||
    pathname.startsWith('/@') ||
    pathname.startsWith('/node_modules/')
  );
}

self.addEventListener('fetch', (event) => {
  if (event.request.method !== 'GET') {
    return;
  }

  const requestUrl = new URL(event.request.url);
  if (
    requestUrl.origin !== self.location.origin ||
    isViteOrApiPath(requestUrl.pathname) ||
    requestUrl.pathname.includes('/fdroid/') ||
    /\/fdroid$/.test(requestUrl.pathname)
  ) {
    return;
  }

  const isHtmlOrManifestOrCatalog =
    event.request.mode === 'navigate' ||
    requestUrl.pathname.endsWith('/') ||
    requestUrl.pathname.endsWith('.html') ||
    requestUrl.pathname.endsWith('manifest.json') ||
    requestUrl.pathname.endsWith('speakers.json');

  // Network-First con respaldo offline: asegura que cada nuevo despliegue en GitHub Pages
  // llegue de inmediato sin quedar atrapado en un HTML o catálogo viejo.
  if (isHtmlOrManifestOrCatalog) {
    event.respondWith(
      fetch(event.request)
        .then((networkResponse) => {
          if (networkResponse && networkResponse.ok) {
            const copy = networkResponse.clone();
            event.waitUntil(caches.open(ACTIVE_CACHE).then((cache) => cache.put(event.request, copy)));
          }
          return networkResponse;
        })
        .catch(async () => {
          const cached = await caches.match(event.request);
          if (cached) return cached;
          if (event.request.mode === 'navigate') {
            return (await caches.match('./index.html')) || (await caches.match('./'));
          }
          return Response.error();
        })
    );
    return;
  }

  // Stale-While-Revalidate para CSS, JS e íconos: arranque instantáneo + actualización automática.
  event.respondWith(
    caches.match(event.request).then((cachedResponse) => {
      const networkFetch = fetch(event.request)
        .then((networkResponse) => {
          if (networkResponse && networkResponse.ok) {
            const copy = networkResponse.clone();
            event.waitUntil(caches.open(ACTIVE_CACHE).then((cache) => cache.put(event.request, copy)));
          }
          return networkResponse;
        })
        .catch(() => cachedResponse);

      if (cachedResponse) {
        event.waitUntil(networkFetch.catch(() => null));
        return cachedResponse;
      }
      return networkFetch;
    })
  );
});
