/* ===========================================================================
   OrbiNMS - Progressive Web App Service Worker
   Network-First for HTML/API, Cache-First only for static assets (CSS/JS/images).
   =========================================================================== */

const CACHE_NAME = 'orbinms-v7';
const STATIC_ASSETS = [
  '/assets/vendor/bootstrap/css/bootstrap.min.css',
  '/assets/vendor/bootstrap/js/bootstrap.bundle.min.js',
  '/assets/vendor/bootstrap-icons/bootstrap-icons.min.css',
  '/assets/vendor/fonts/fonts.css',
  '/assets/vendor/chartjs/chart.min.js',
  '/assets/vendor/socketio/socket.io.min.js',
  '/assets/css/style.css',
  '/assets/css/dashboard.css',
  '/assets/js/common.js',
  '/assets/js/auth.js',
  '/assets/js/portal-selection.js',
  '/assets/js/components/api-client.js',
  '/assets/js/modules/routers.js',
  '/assets/js/modules/category-devices.js',
  '/assets/js/modules/workbench.js',
  '/assets/css/orbi-assistant.css',
  '/assets/js/modules/orbi-mascot-3d.js',
  '/assets/js/modules/orbi-assistant.js'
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

  // ── All Pages and Static Assets: Network-First with Cache Fallback ──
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
                '<!DOCTYPE html><html><head><meta charset="utf-8"><title>Network Offline - OrbiNMS</title><meta name="viewport" content="width=device-width, initial-scale=1"></head><body style="font-family:-apple-system,BlinkMacSystemFont,sans-serif;padding:40px 20px;text-align:center;background:#f8fafc;color:#1e293b;"><div style="max-width:520px;margin:40px auto;background:#fff;padding:32px;border-radius:12px;box-shadow:0 4px 12px rgba(0,0,0,0.06);border:1px solid #e2e8f0;"><h2 style="margin-top:0;color:#0f172a;">Backend Server Offline</h2><p style="color:#64748b;font-size:14px;line-height:1.6;">Could not connect to the OrbiNMS backend server. Please verify the Flask backend is actively running on port 5000 (<code>python run.py</code>) and reload.</p><button onclick="window.location.reload()" style="background:#000833;color:#fff;border:none;padding:8px 18px;border-radius:6px;cursor:pointer;font-size:13px;font-weight:600;">Retry Connection</button></div></body></html>',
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
