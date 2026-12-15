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

    function resolveUrl(url) {
        const base = (global && global.ORBINMS_API_BASE) ? String(global.ORBINMS_API_BASE).replace(/\/+$/, '') : '';
        if (!url || /^https?:\/\//i.test(url) || !base) return url;
        return base + (url.startsWith('/') ? url : '/' + url);
    }

    async function request(url, options = {}) {
        const targetUrl = resolveUrl(url);
        const method = String(options.method || 'GET').toUpperCase();
        const headers = { ...(options.headers || {}) };

        if (global.auth && global.auth.token && !headers['Authorization']) {
            headers['Authorization'] = `Bearer ${global.auth.token}`;
        }
        if (options.body && typeof options.body === 'object' && !(options.body instanceof FormData)) {
            if (!headers['Content-Type']) headers['Content-Type'] = 'application/json';
        }
        if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(method) && !headers['X-CSRF-TOKEN']) {
            const csrf = getCsrfToken(targetUrl);
            if (csrf) headers['X-CSRF-TOKEN'] = csrf;
        }

        const body = (options.body && typeof options.body === 'object' && !(options.body instanceof FormData) && headers['Content-Type'] === 'application/json')
            ? JSON.stringify(options.body)
            : options.body;

        let resp = await fetch(targetUrl, { credentials: 'include', ...options, method, headers, body });
        if (resp.status === 401 && !options._authRetried && !options.skipAuthRefresh && global.auth && typeof global.auth.refreshSession === 'function') {
            const newTok = await global.auth.refreshSession();
            if (newTok) {
                const retryHeaders = { ...headers, Authorization: `Bearer ${newTok}` };
                const refreshedCsrf = getCsrfToken(targetUrl);
                if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(method) && refreshedCsrf) {
                    retryHeaders['X-CSRF-TOKEN'] = refreshedCsrf;
                }
                resp = await fetch(targetUrl, { credentials: 'include', ...options, method, headers: retryHeaders, body, _authRetried: true });
            }
        }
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
