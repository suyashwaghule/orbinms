/* ==========================================================================
   OrbiNMS Mobile - Core Store & Stale-While-Revalidate Cache
   ========================================================================== */
(function (global) {
    'use strict';
    const M = global.OrbiMobile = global.OrbiMobile || {};
    const CACHE_PREFIX = 'orbi_m_cache_v2:';

    const state = {
        serverUrl: '',
        accessToken: null,
        deviceToken: null,
        user: null,
        device: null,
        theme: 'dark',
        unreadAlerts: 0,
        online: navigator.onLine !== false,
        bootstrap: null
    };

    const listeners = new Map();

    M.store = {
        get state() { return state; },
        on(key, fn) {
            if (!listeners.has(key)) listeners.set(key, new Set());
            listeners.get(key).add(fn);
            return () => listeners.get(key).delete(fn);
        },
        emit(key, val) {
            const set = listeners.get(key);
            if (!set) return;
            set.forEach((fn) => {
                try { fn(val, state); } catch (e) { console.error(e); }
            });
        },
        set(patch) {
            Object.assign(state, patch);
            Object.keys(patch).forEach((k) => this.emit(k, state[k]));
        },
        cacheSet(key, data) {
            try {
                localStorage.setItem(CACHE_PREFIX + key, JSON.stringify({ ts: Date.now(), data }));
            } catch (_) { }
        },
        cacheGet(key, maxAgeMs = 15 * 60 * 1000) {
            try {
                const raw = localStorage.getItem(CACHE_PREFIX + key);
                if (!raw) return null;
                const parsed = JSON.parse(raw);
                if (!parsed || (maxAgeMs && Date.now() - parsed.ts > maxAgeMs)) return null;
                return parsed.data;
            } catch (_) {
                return null;
            }
        },
        cacheClear() {
            try {
                const del = [];
                for (let i = 0; i < localStorage.length; i++) {
                    const k = localStorage.key(i);
                    if (k && k.startsWith(CACHE_PREFIX)) del.push(k);
                }
                del.forEach((k) => localStorage.removeItem(k));
            } catch (_) { }
        },
        can(perm) {
            const u = state.user;
            if (!u) return false;
            const role = String(u.role || '').toLowerCase();
            if (role === 'admin' || role === 'superadmin' || role === 'superuser') return true;
            const perms = Array.isArray(u.permissions) ? u.permissions : [];
            if (perms.includes('*') || perms.includes('all')) return true;
            return perms.includes(perm);
        },
        isAdmin() {
            const role = String((state.user && state.user.role) || '').toLowerCase();
            return role === 'admin' || role === 'superadmin' || role === 'superuser';
        }
    };
})(window);
