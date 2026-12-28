/* ===========================================================================
   OrbiNMS - Progressive Web App Service Worker
   Network-First for HTML/API, Cache-First only for static assets (CSS/JS/images).
   =========================================================================== */

const CACHE_NAME = 'orbinms-v75';
const STATIC_ASSETS = [
  '/assets/vendor/bootstrap/css/bootstrap.min.css',
  '/assets/vendor/bootstrap/js/bootstrap.bundle.min.js',
  '/assets/vendor/bootstrap-icons/bootstrap-icons.min.css',
  '/assets/vendor/fonts/fonts.css',
  '/assets/vendor/chartjs/chart.min.js',
  '/assets/vendor/leaflet/leaflet.css',
  '/assets/vendor/leaflet/leaflet.js',
  '/assets/vendor/socketio/socket.io.min.js',
  '/assets/css/tokens.css',
  '/assets/css/style.css',
  '/assets/css/dashboard.css',
  '/assets/css/orbi-theme.css',
  '/assets/css/olt-shared.css',
  '/assets/css/column-filter.css',
  '/assets/css/table-tools.css',
  '/assets/js/common.js',
  '/assets/js/auth.js',
  '/assets/js/portal-selection.js',
  '/assets/js/components/api-client.js',
  '/assets/js/components/column-filter.js',
  '/assets/js/components/column-filter-configs/network-fleet.js',
  '/assets/js/components/column-filter-configs/operations.js',
  '/assets/js/components/column-filter-configs/admin-workbench.js',
  '/assets/js/components/column-filter-registry.js',
  '/assets/js/components/table-tools.js',
  '/assets/js/modules/routers.js',
  '/assets/js/modules/category-devices.js',
  '/assets/js/modules/workbench.js',
  '/assets/js/modules/isometric-topology.js',
  '/assets/js/modules/olt-subnav.js',
  '/assets/js/modules/module-subnav.js',
  '/assets/js/modules/device-subnav.js',
  '/assets/js/modules/filter-drawer.js',
  '/assets/js/modules/device-guide.js',
  '/assets/css/orbi-assistant.css',
  '/assets/images/orbinms-icon-64.png',
  '/assets/images/joitex-icon-64.png',
  '/assets/js/modules/orbi-mascot-3d.js',
  '/assets/js/modules/orbi-assistant.js',
  '/assets/js/pages/olt-details.js',
  '/assets/js/pages/gis-map.js',
  '/assets/js/pages/ip-management.js',
  '/assets/js/pages/onu-operations.js'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => {
      return cache.addAll(STATIC_ASSETS);
    })
  );
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) => {
      return Promise.all(
        keys.map((key) => {
          if (key !== CACHE_NAME) {
            return caches.delete(key);
          }
        })
      );
    })
  );
  self.clients.claim();
});

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);

  // Skip non-GET requests entirely
  if (event.request.method !== 'GET') return;

  // ── API Requests: Network-First with offline fallback ──
  if (url.pathname.startsWith('/api/')) {
    event.respondWith(
      fetch(event.request).catch(() => {
        return new Response(
          JSON.stringify({
            success: false,
            message: 'Offline mode active. Backend server is unreachable or offline.'
          }),
          {
            status: 503,
            statusText: 'Service Unavailable',
            headers: { 'Content-Type': 'application/json' }
          }
        );
      })
    );
    return;
  }

  const isStaticAsset = /\.(?:css|js|woff2?|ttf|eot|png|jpe?g|svg|ico|webp|gif)$/i.test(url.pathname);

  // ── Static Assets (CSS/JS/Fonts/Images): Stale-While-Revalidate for instant 0ms loads ──
  if (isStaticAsset) {
    event.respondWith(
      caches.match(event.request).then((cachedResponse) => {
        const networkPromise = fetch(event.request)
          .then((networkResponse) => {
            if (networkResponse && networkResponse.status === 200) {
              const copy = networkResponse.clone();
              caches.open(CACHE_NAME).then((cache) => cache.put(event.request, copy));
            }
            return networkResponse;
          })
          .catch(() => cachedResponse);
        return cachedResponse || networkPromise;
      })
    );
    return;
  }

  // ── HTML Pages: Network-First with Cache Fallback ──
  event.respondWith(
    fetch(event.request)
      .then((networkResponse) => {
        if (networkResponse && networkResponse.status === 200) {
          const responseToCache = networkResponse.clone();
          caches.open(CACHE_NAME).then((cache) => {
            cache.put(event.request, responseToCache);
          });
        }
        return networkResponse;
      })
      .catch(() => {
        // Try matching the exact request first, then fallback ignoring search query parameters
        return caches.match(event.request, { ignoreSearch: true }).then((cachedResponse) => {
          if (cachedResponse) return cachedResponse;

          const acceptHeader = event.request.headers.get('Accept') || '';
          const isHtml = event.request.mode === 'navigate' ||
            acceptHeader.includes('text/html') ||
            url.pathname.endsWith('.html');

          if (isHtml) {
            return caches.match(url.pathname).then((pageMatch) => {
              if (pageMatch) return pageMatch;
              return new Response(
                '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Connection Offline - OrbiNMS</title><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="theme-color" content="#8304f3"></head><body style="margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;font-family:-apple-system,BlinkMacSystemFont,Segoe UI,sans-serif;padding:24px;background:#05070e;color:#f8fafc;"><div style="max-width:440px;width:100%;background:#0a0c16;padding:28px 24px;border-radius:14px;border:1px solid #262044;box-shadow:0 18px 44px rgba(0,0,0,0.65);text-align:center;"><div style="display:inline-flex;align-items:center;gap:8px;padding:4px 12px;border-radius:999px;background:rgba(131,4,243,0.16);border:1px solid rgba(168,85,247,0.38);color:#d8b4fe;font-size:11px;font-weight:700;letter-spacing:0.1em;text-transform:uppercase;margin-bottom:14px;">OrbiNMS Offline Mode</div><h2 style="margin:0 0 10px 0;font-size:20px;color:#f8fafc;">Network Unreachable</h2><p style="margin:0 0 20px 0;color:#9b97b8;font-size:13.5px;line-height:1.55;">Unable to reach the OrbiNMS server. Check mobile data/Wi-Fi connectivity or backend availability and tap retry.</p><button onclick="window.location.reload()" style="background:linear-gradient(135deg,#8304f3,#6d04d0);color:#fff;border:1px solid #a855f7;padding:11px 22px;border-radius:8px;cursor:pointer;font-size:14px;font-weight:700;min-height:44px;width:100%;">Retry Connection</button></div></body></html>',
                {
                  status: 200,
                  headers: { 'Content-Type': 'text/html; charset=utf-8' }
                }
              );
            });
          }

          // Fallback for non-HTML resources
          return new Response('Resource temporarily unavailable while offline', {
            status: 408,
            statusText: 'Request Timeout'
          });
        });
      })
  );
});
