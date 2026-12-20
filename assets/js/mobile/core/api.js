/* ==========================================================================
   OrbiNMS Mobile - Unified API Client (Persistent Refresh Token)
   Single-flight refresh on 401; never logs user out on network errors.
   ========================================================================== */
(function (global) {
    'use strict';
    const M = global.OrbiMobile = global.OrbiMobile || {};
    let refreshPromise = null;
    let routeAbortCtrl = new AbortController();

    function resetRouteAbort() {
        try { routeAbortCtrl.abort(); } catch (_) { }
        routeAbortCtrl = new AbortController();
    }

    function normalizeUrl(raw) {
        let v = String(raw || '').trim().replace(/\/+$/, '');
        if (!v) return M.auth.detectServer();
        if (!/^https?:\/\//i.test(v)) v = 'https://' + v;
        return v;
    }

    function buildUrl(path) {
        if (/^https?:\/\//i.test(path)) return path;
        const base = normalizeUrl(M.store.state.serverUrl);
        return base + (path.startsWith('/') ? path : '/' + path);
    }

    async function refreshAccess() {
        const dt = M.store.state.deviceToken;
        if (!dt) return false;
        if (refreshPromise) return refreshPromise;
        refreshPromise = (async () => {
            try {
                const res = await fetch(buildUrl('/api/mobile/auth/refresh'), {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ device_refresh_token: dt })
                });
                const data = await res.json().catch(() => ({}));
                if (res.ok && data.success && data.access_token) {
                    M.store.set({
                        accessToken: data.access_token,
                        user: data.user || M.store.state.user,
                        device: data.device || M.store.state.device,
                        online: true
                    });
                    M.auth.persistMeta();
                    M.ui.setOffline(false);
                    return true;
                }
                if (res.status === 401 || res.status === 403 || data.reauth_required) {
                    await M.auth.clearLocalSession();
                    M.auth.showActivation(data.error || 'Session revoked. Enter a new activation code.');
                    return false;
                }
                M.ui.setOffline(true, 'Server temporarily unavailable');
                return false;
            } catch (_) {
                M.store.set({ online: false });
                M.ui.setOffline(true, 'Offline mode');
                return false;
            } finally {
                refreshPromise = null;
            }
        })();
        return refreshPromise;
    }

    async function request(path, options = {}, retried = false) {
        if (!M.store.state.accessToken && M.store.state.deviceToken) {
            await refreshAccess();
        }
        const ctrl = new AbortController();
        const timeoutMs = options.timeoutMs || 16000;
        const timer = setTimeout(() => ctrl.abort(), timeoutMs);
        const routeSig = routeAbortCtrl ? routeAbortCtrl.signal : null;
        const onRouteAbort = () => ctrl.abort();
        if (routeSig && !options.signal && !options.ignoreRouteAbort) {
            if (routeSig.aborted) ctrl.abort();
            else routeSig.addEventListener('abort', onRouteAbort, { once: true });
        }
        const headers = Object.assign({ 'Content-Type': 'application/json' }, options.headers || {});
        if (M.store.state.accessToken) headers['Authorization'] = `Bearer ${M.store.state.accessToken}`;

        try {
            const res = await fetch(buildUrl(path), Object.assign({}, options, {
                headers,
                signal: options.signal || ctrl.signal
            }));
            clearTimeout(timer);
            if (routeSig) routeSig.removeEventListener('abort', onRouteAbort);
            if (res.status === 401 && !retried && M.store.state.deviceToken) {
                const ok = await refreshAccess();
                if (ok) return request(path, options, true);
            }
            M.ui.setOffline(false);
            return res;
        } catch (err) {
            clearTimeout(timer);
            if (routeSig) routeSig.removeEventListener('abort', onRouteAbort);
            if (err && err.name !== 'AbortError') {
                M.ui.setOffline(true, 'Offline mode');
            }
            throw err;
        }
    }

    async function json(path, options = {}) {
        const res = await request(path, options);
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
            const msg = data.error || data.message || `HTTP ${res.status}`;
            const e = new Error(msg);
            e.status = res.status;
            e.data = data;
            throw e;
        }
        return data;
    }

    M.api = {
        buildUrl,
        normalizeUrl,
        refreshAccess,
        resetRouteAbort,
        request,
        get: (path, opts) => json(path, Object.assign({ method: 'GET' }, opts)),
        post: (path, body, opts) => json(path, Object.assign({ method: 'POST', body: JSON.stringify(body || {}) }, opts)),
        put: (path, body, opts) => json(path, Object.assign({ method: 'PUT', body: JSON.stringify(body || {}) }, opts)),
        del: (path, opts) => json(path, Object.assign({ method: 'DELETE' }, opts))
    };
})(window);
