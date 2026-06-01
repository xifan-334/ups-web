/* ========================================
   UPS 销售管理系统 — Service Worker v1
   Supports: offline fallback, cache-first
   for static assets, network-first for API
   ======================================== */

const CACHE_NAME = 'ups-web-v1';

// Assets to pre-cache on install (from CDN + local static)
const PRECACHE_URLS = [
  '/',
  '/login',
  '/static/style.css',
  'https://cdn.bootcdn.net/ajax/libs/twitter-bootstrap/5.3.3/css/bootstrap.min.css',
  'https://cdn.bootcdn.net/ajax/libs/bootstrap-icons/1.11.3/font/bootstrap-icons.css',
  'https://cdn.bootcdn.net/ajax/libs/twitter-bootstrap/5.3.3/js/bootstrap.bundle.min.js'
];

/* ---- Install: pre-cache critical assets ---- */
self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => {
      return cache.addAll(PRECACHE_URLS);
    }).then(() => {
      return self.skipWaiting();
    })
  );
});

/* ---- Activate: clean old caches, take control ---- */
self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) => {
      return Promise.all(
        keys
          .filter((key) => key !== CACHE_NAME)
          .map((key) => caches.delete(key))
      );
    }).then(() => {
      return self.clients.claim();
    })
  );
});

/* ---- Helper: is this a navigation request? ---- */
function isNavigation(req) {
  return req.mode === 'navigate';
}

/* ---- Helper: is this a static asset (cache-first)? ---- */
function isStaticAsset(url) {
  const staticPatterns = [
    '/static/',           // local CSS, JS, fonts, icons
    'cdn.bootcdn.net',    // Bootstrap CDN
    'cdn.jsdelivr.net',   // fallback CDN
  ];
  return staticPatterns.some((pat) => url.includes(pat));
}

/* ---- Helper: is this an API request (network-only)? ---- */
function isApiRequest(url) {
  return url.startsWith(self.location.origin + '/api/');
}

/* ---- Fetch: smart strategy per request type ---- */
self.addEventListener('fetch', (event) => {
  const { request } = event;
  const url = request.url;

  // Navigation requests: network-first with offline fallback
  if (isNavigation(request)) {
    event.respondWith(
      fetch(request)
        .catch(() => caches.match('/'))
    );
    return;
  }

  // API requests: network-only (no stale data)
  if (isApiRequest(url)) {
    event.respondWith(
      fetch(request).catch(() => {
        return new Response(
          JSON.stringify({ error: '离线模式 — 无法连接到服务器' }),
          { status: 503, headers: { 'Content-Type': 'application/json' } }
        );
      })
    );
    return;
  }

  // Static assets: cache-first, update cache in background
  if (isStaticAsset(url)) {
    event.respondWith(
      caches.match(request).then((cached) => {
        if (cached) {
          // Background refresh
          fetch(request).then((response) => {
            if (response.ok) {
              caches.open(CACHE_NAME).then((cache) => {
                cache.put(request, response);
              });
            }
          }).catch(() => {});
          return cached;
        }
        return fetch(request).then((response) => {
          if (response.ok) {
            const clone = response.clone();
            caches.open(CACHE_NAME).then((cache) => {
              cache.put(request, clone);
            });
          }
          return response;
        });
      })
    );
    return;
  }

  // Everything else: network-first
  event.respondWith(
    fetch(request).catch(() => {
      return caches.match(request);
    })
  );
});
