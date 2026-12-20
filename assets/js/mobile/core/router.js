/* ==========================================================================
   OrbiNMS Mobile - Lightweight Hash Router
   Supports parameterized routes (#/olts/:id/onu/:onuId) & Android back stack
   ========================================================================== */
(function (global) {
    'use strict';
    const M = global.OrbiMobile = global.OrbiMobile || {};
    const routes = [];
    const historyStack = [];
    let currentCleanup = null;

    function compile(pattern) {
        const keys = [];
        const src = '^' + pattern.replace(/:([a-zA-Z0-9_]+)/g, (_, k) => {
            keys.push(k);
            return '([^/]+)';
        }) + '$';
        return { regex: new RegExp(src), keys };
    }

    function register(pattern, handler, opts = {}) {
        const { regex, keys } = compile(pattern);
        routes.push({ pattern, regex, keys, handler, nav: opts.nav || null });
    }

    function parseHash() {
        const raw = (location.hash || '#/home').replace(/^#/, '');
        const [pathPart, qs] = raw.split('?');
        const path = pathPart.startsWith('/') ? pathPart : '/' + pathPart;
        const query = {};
        if (qs) {
            new URLSearchParams(qs).forEach((v, k) => { query[k] = v; });
        }
        return { path, query, full: '#' + path + (qs ? '?' + qs : '') };
    }

    async function render() {
        if (!M.store.state.deviceToken) return;
        const container = document.getElementById('mViewRoot');
        if (!container) return;

        const { path, query, full } = parseHash();
        if (M.ui.isSheetOpen()) M.ui.closeSheet();

        let matched = null;
        let params = {};
        for (const r of routes) {
            const m = path.match(r.regex);
            if (m) {
                matched = r;
                r.keys.forEach((k, i) => { params[k] = decodeURIComponent(m[i + 1]); });
                break;
            }
        }
        if (!matched) {
            navigate('/home', { replace: true });
            return;
        }

        if (typeof currentCleanup === 'function') {
            try { currentCleanup(); } catch (_) { }
            currentCleanup = null;
        }
        if (M.charts && typeof M.charts.destroyAll === 'function') {
            try { M.charts.destroyAll(); } catch (_) { }
        }
        if (M.api && typeof M.api.resetRouteAbort === 'function') {
            M.api.resetRouteAbort();
        }

        if (historyStack[historyStack.length - 1] !== full) {
            historyStack.push(full);
            if (historyStack.length > 30) historyStack.shift();
        }

        if (matched.nav) M.ui.setBottomNavActive(matched.nav);
        container.innerHTML = '';
        window.scrollTo(0, 0);

        try {
            const res = await matched.handler({ container, params, query, path });
            if (typeof res === 'function') currentCleanup = res;
        } catch (err) {
            container.innerHTML = `<div class="m-screen">${M.ui.errorState(err && err.message ? err.message : 'Screen failed to load')}</div>`;
            const rb = container.querySelector('#mRetryInlineBtn');
            if (rb) rb.addEventListener('click', () => render());
        }
    }

    function navigate(path, opts = {}) {
        const hash = path.startsWith('#') ? path : '#' + (path.startsWith('/') ? path : '/' + path);
        if (opts.replace) {
            history.replaceState(null, '', hash);
            render();
        } else if (location.hash === hash) {
            render();
        } else {
            location.hash = hash;
        }
    }

    function back() {
        if (M.ui.isSheetOpen()) {
            M.ui.closeSheet();
            return true;
        }
        if (historyStack.length > 1) {
            historyStack.pop();
            const prev = historyStack.pop();
            location.hash = prev;
            return true;
        }
        const { path } = parseHash();
        if (path !== '/home') {
            navigate('/home', { replace: true });
            return true;
        }
        return false;
    }

    function start() {
        window.addEventListener('hashchange', render);
        if (!location.hash) history.replaceState(null, '', '#/home');
        render();
    }

    M.router = { register, navigate, back, refresh: render, start, parseHash };
})(window);
