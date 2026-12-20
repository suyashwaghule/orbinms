/* ==========================================================================
   OrbiNMS Mobile - Persistent Authentication (Native ML Kit QR + Code)
   Stays signed in until explicit Log Out or web revocation.
   ========================================================================== */
(function (global) {
    'use strict';
    const M = global.OrbiMobile = global.OrbiMobile || {};
    const KEYS = {
        RT: 'orbi_mobile_device_rt_v1',
        SERVER: 'orbinms_server_url',
        USER: 'orbi_mobile_user_v1',
        DEVICE: 'orbi_mobile_device_v1',
        THEME: 'orbi_mobile_theme_v2'
    };

    function detectServer() {
        try {
            const saved = localStorage.getItem(KEYS.SERVER);
            if (saved && /^https?:\/\//i.test(saved)) return saved.replace(/\/+$/, '');
        } catch (_) { }
        if (global.ORBINMS_API_BASE) return String(global.ORBINMS_API_BASE).replace(/\/+$/, '');
        if (location.protocol === 'http:' || location.protocol === 'https:') {
            if (!location.hostname.includes('localhost') || location.port === '5004' || location.port === '5000') {
                return location.origin.replace(/\/+$/, '');
            }
        }
        return 'https://orbi.shyamsundarwaghule.online';
    }

    function guessDeviceName() {
        const ua = navigator.userAgent || '';
        if (/android/i.test(ua)) {
            const m = ua.match(/Android\s+[\d.]+;\s*([^;)]+)/i);
            return m ? m[1].trim() : 'Android Phone';
        }
        if (/iphone/i.test(ua)) return 'iPhone';
        if (/ipad/i.test(ua)) return 'iPad';
        return 'Mobile Device';
    }

    async function saveDeviceToken(tok) {
        M.store.set({ deviceToken: tok || null });
        try {
            if (global.OrbiNativeSecureStore) {
                if (tok && global.OrbiNativeSecureStore.setRefreshToken) {
                    await global.OrbiNativeSecureStore.setRefreshToken(tok);
                } else if (!tok && global.OrbiNativeSecureStore.clear) {
                    await global.OrbiNativeSecureStore.clear();
                }
            }
        } catch (_) { }
        try {
            if (tok) localStorage.setItem(KEYS.RT, tok);
            else localStorage.removeItem(KEYS.RT);
        } catch (_) { }
    }

    async function readDeviceToken() {
        try {
            if (global.OrbiNativeSecureStore && global.OrbiNativeSecureStore.getRefreshToken) {
                const t = await global.OrbiNativeSecureStore.getRefreshToken();
                if (t && t.startsWith('orbi_md_')) return t;
            }
        } catch (_) { }
        try {
            return localStorage.getItem(KEYS.RT) || null;
        } catch (_) {
            return null;
        }
    }

    function persistMeta() {
        try {
            const st = M.store.state;
            if (st.serverUrl) localStorage.setItem(KEYS.SERVER, st.serverUrl);
            if (st.user) localStorage.setItem(KEYS.USER, JSON.stringify(st.user));
            else localStorage.removeItem(KEYS.USER);
            if (st.device) localStorage.setItem(KEYS.DEVICE, JSON.stringify(st.device));
            else localStorage.removeItem(KEYS.DEVICE);
        } catch (_) { }
    }

    async function clearLocalSession() {
        await saveDeviceToken(null);
        M.store.set({ accessToken: null, user: null, device: null, bootstrap: null });
        M.store.cacheClear();
        persistMeta();
    }

    function showActivation(errorMsg = '') {
        const authEl = document.getElementById('mAuthScreen');
        const appEl = document.getElementById('mAppShell');
        if (authEl) authEl.classList.remove('m-hidden');
        if (appEl) appEl.classList.add('m-hidden');
        const srv = document.getElementById('mActServer');
        if (srv) srv.value = M.store.state.serverUrl || detectServer();
        const name = document.getElementById('mActDeviceName');
        if (name && !name.value) name.value = guessDeviceName();
        const err = document.getElementById('mActError');
        if (err) {
            err.textContent = errorMsg;
            err.classList.toggle('m-hidden', !errorMsg);
        }
    }

    function showApp() {
        document.getElementById('mAuthScreen')?.classList.add('m-hidden');
        document.getElementById('mAppShell')?.classList.remove('m-hidden');
    }

    function formatCodeInput(raw) {
        const clean = String(raw || '').toUpperCase().replace(/[^A-Z0-9]/g, '').slice(0, 12);
        const parts = [];
        if (clean.length > 0) parts.push(clean.slice(0, 4));
        if (clean.length > 4) parts.push(clean.slice(4, 8));
        if (clean.length > 8) parts.push(clean.slice(8, 12));
        return parts.join('-');
    }

    async function activate() {
        const codeEl = document.getElementById('mActCode');
        const srvEl = document.getElementById('mActServer');
        const devEl = document.getElementById('mActDeviceName');
        const errEl = document.getElementById('mActError');
        const btn = document.getElementById('mActSubmit');

        const code = (codeEl && codeEl.value || '').trim();
        if (!code) {
            errEl.textContent = 'Enter the activation code from the web portal.';
            errEl.classList.remove('m-hidden');
            return;
        }
        const serverUrl = M.api.normalizeUrl(srvEl && srvEl.value);
        M.store.set({ serverUrl });
        global.ORBINMS_API_BASE = serverUrl;
        errEl.classList.add('m-hidden');

        btn.disabled = true;
        btn.textContent = 'Activating...';
        try {
            const res = await fetch(`${serverUrl}/api/mobile/pairing/exchange`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    code,
                    platform: /android/i.test(navigator.userAgent) ? 'android' : (/iphone|ipad/i.test(navigator.userAgent) ? 'ios' : 'web'),
                    device_name: (devEl && devEl.value || '').trim() || guessDeviceName(),
                    device_model: guessDeviceName(),
                    app_version: '3.0.0'
                })
            });
            const data = await res.json().catch(() => ({}));
            if (!res.ok || !data.success || !data.device_refresh_token) {
                errEl.textContent = data.error || 'Invalid or expired activation code.';
                errEl.classList.remove('m-hidden');
                return;
            }
            const nextServer = data.server_url ? M.api.normalizeUrl(data.server_url) : serverUrl;
            global.ORBINMS_API_BASE = nextServer;
            M.store.set({
                serverUrl: nextServer,
                accessToken: data.access_token,
                user: data.user,
                device: data.device
            });
            await saveDeviceToken(data.device_refresh_token);
            persistMeta();
            M.ui.haptic('MEDIUM');
            M.ui.toast('Device activated');
            showApp();
            M.router.start();
        } catch (_) {
            errEl.textContent = 'Cannot reach server. Check Server URL and internet.';
            errEl.classList.remove('m-hidden');
        } finally {
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-shield-check"></i><span>Activate with Code</span>';
        }
    }

    function parseQrPayload(raw) {
        const txt = String(raw || '').trim();
        if (!txt) return null;
        if (/^orbinms:\/\/pair/i.test(txt)) {
            try {
                const u = new URL(txt.replace(/^orbinms:\/\//i, 'https://'));
                const server = u.searchParams.get('server') || '';
                const code = u.searchParams.get('code') || '';
                if (code) return { server, code };
            } catch (_) { }
        }
        if (txt.startsWith('{') && txt.endsWith('}')) {
            try {
                const obj = JSON.parse(txt);
                const code = obj.code || obj.pairing_code || '';
                const server = obj.server || obj.server_url || '';
                if (code) return { server, code };
            } catch (_) { }
        }
        return { server: '', code: txt };
    }

    async function scanQrAndActivate() {
        const errEl = document.getElementById('mActError');
        const scanBtn = document.getElementById('mActScanQr');
        if (errEl) errEl.classList.add('m-hidden');

        if (!global.OrbiQrScanner || typeof global.OrbiQrScanner.scan !== 'function') {
            const msg = 'QR scanner requires the OrbiNMS Android app. Enter the code manually below.';
            if (errEl) { errEl.textContent = msg; errEl.classList.remove('m-hidden'); }
            return;
        }
        if (scanBtn) {
            scanBtn.disabled = true;
            scanBtn.innerHTML = '<i class="bi bi-camera"></i><span>Opening Scanner...</span>';
        }
        try {
            const raw = await global.OrbiQrScanner.scan();
            if (!raw) return;
            const parsed = parseQrPayload(raw);
            if (!parsed || !parsed.code) {
                if (errEl) { errEl.textContent = 'Scanned QR does not contain a valid OrbiNMS pairing code.'; errEl.classList.remove('m-hidden'); }
                return;
            }
            const codeEl = document.getElementById('mActCode');
            const srvEl = document.getElementById('mActServer');
            if (codeEl) codeEl.value = formatCodeInput(parsed.code);
            if (srvEl && parsed.server && /^https?:\/\//i.test(parsed.server)) {
                srvEl.value = M.api.normalizeUrl(parsed.server);
            }
            await activate();
        } catch (err) {
            const msg = (err && err.message) ? err.message : 'Unable to scan QR code. Enter the code manually below.';
            if (errEl) { errEl.textContent = msg; errEl.classList.remove('m-hidden'); }
        } finally {
            if (scanBtn) {
                scanBtn.disabled = false;
                scanBtn.innerHTML = '<i class="bi bi-qr-code-scan"></i><span>Scan QR Code</span>';
            }
        }
    }

    async function logout() {
        const ok = await M.ui.confirmSheet({
            title: 'Log Out?',
            message: 'This disconnects your phone from OrbiNMS. You will need a new activation code from the web portal to sign in again.',
            confirmLabel: 'Log Out',
            danger: true
        });
        if (!ok) return;
        const dt = M.store.state.deviceToken;
        try {
            await fetch(`${M.store.state.serverUrl}/api/mobile/auth/logout`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ device_refresh_token: dt || '' })
            });
        } catch (_) { }
        await clearLocalSession();
        showActivation('');
        M.ui.toast('Logged out');
    }

    function bindActivationForm() {
        const codeEl = document.getElementById('mActCode');
        if (codeEl) {
            codeEl.addEventListener('input', () => {
                const pos = formatCodeInput(codeEl.value);
                if (codeEl.value !== pos) codeEl.value = pos;
            });
            codeEl.addEventListener('keydown', (e) => { if (e.key === 'Enter') activate(); });
        }
        document.getElementById('mActPaste')?.addEventListener('click', async () => {
            try {
                const txt = await navigator.clipboard.readText();
                if (txt && codeEl) codeEl.value = formatCodeInput(txt);
            } catch (_) {
                M.ui.toast('Paste directly into the code field');
            }
        });
        document.getElementById('mActScanQr')?.addEventListener('click', scanQrAndActivate);
        document.getElementById('mActSubmit')?.addEventListener('click', activate);
    }

    async function bootstrap() {
        M.store.set({ serverUrl: detectServer() });
        const savedTheme = (() => {
            try { return localStorage.getItem(KEYS.THEME) || 'dark'; } catch (_) { return 'dark'; }
        })();
        M.ui.applyTheme(savedTheme);
        bindActivationForm();

        try {
            const u = JSON.parse(localStorage.getItem(KEYS.USER) || 'null');
            const d = JSON.parse(localStorage.getItem(KEYS.DEVICE) || 'null');
            if (u) M.store.set({ user: u });
            if (d) M.store.set({ device: d });
        } catch (_) { }

        const rt = await readDeviceToken();
        if (rt) {
            M.store.set({ deviceToken: rt });
            global.ORBINMS_API_BASE = M.store.state.serverUrl;
            showApp();
            M.router.start();
            // Silent background refresh — NEVER logs out on offline network drop
            M.api.refreshAccess();
            return;
        }
        showActivation('');
    }

    M.auth = { detectServer, persistMeta, clearLocalSession, showActivation, showApp, logout, bootstrap, KEYS };
})(window);
