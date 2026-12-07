/**
 * OrbiNMS Shared API Client Component
 * Modular fetch wrapper with Bearer token, double-submit CSRF header, and uniform JSON error handling.
 */
(function (global) {
    if (global.OrbiApi) return;

    function getCsrfToken(url) {
        if (typeof global.getOrbiNmsCsrfToken === 'function') {
            return global.getOrbiNmsCsrfToken(url);
        }
        const m = (document.cookie || '').match(/(?:^|;\s*)csrf_access_token=([^;]+)/);
        return m ? decodeURIComponent(m[1]) : '';
    }

    async function request(url, options = {}) {
        const method = String(options.method || 'GET').toUpperCase();
        const headers = { ...(options.headers || {}) };

        if (global.auth && global.auth.token && !headers['Authorization']) {
            headers['Authorization'] = `Bearer ${global.auth.token}`;
        }
        if (options.body && typeof options.body === 'object' && !(options.body instanceof FormData)) {
            if (!headers['Content-Type']) headers['Content-Type'] = 'application/json';
        }
        if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(method) && !headers['X-CSRF-TOKEN']) {
            const csrf = getCsrfToken(url);
            if (csrf) headers['X-CSRF-TOKEN'] = csrf;
        }

        const body = (options.body && typeof options.body === 'object' && !(options.body instanceof FormData) && headers['Content-Type'] === 'application/json')
            ? JSON.stringify(options.body)
            : options.body;

        const resp = await fetch(url, { credentials: 'include', ...options, method, headers, body });
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) {
            throw new Error(data.error || data.message || `HTTP ${resp.status}`);
        }
        return data;
    }

    global.OrbiApi = {
        request,
        get: (url) => request(url, { method: 'GET' }),
        post: (url, body) => request(url, { method: 'POST', body }),
        put: (url, body) => request(url, { method: 'PUT', body }),
        del: (url) => request(url, { method: 'DELETE' }),
    };
})(typeof window !== 'undefined' ? window : globalThis);
