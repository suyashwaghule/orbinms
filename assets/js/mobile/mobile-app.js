/* ==========================================================================
   OrbiNMS Dedicated Mobile App Controller
   - Persistent never-logged-out device refresh token session (revoked ONLY
     on explicit Log Out or web revocation)
   - First-time QR scan or random activation code login
   - Card-based views for Home, Devices, Alerts, Scan, Settings
   - Push notification registration & preferences, biometric lock, haptics
   - Same backend, same /api/mobile/* API, same database
   - Strict Zero Emojis, Zero External CDNs
   ========================================================================== */
(function (global) {
    'use strict';

    const KEYS = {
        DEVICE_TOKEN: 'orbi_mobile_device_rt_v1',
        SERVER_URL: 'orbinms_server_url',
        USER: 'orbi_mobile_user_v1',
        DEVICE: 'orbi_mobile_device_v1',
        PUSH_SEV: 'orbi_mobile_push_sev_v1',
        THEME: 'joitex_theme'
    };

    const state = {
        serverUrl: '',
        accessToken: null,
        deviceToken: null,
        user: null,
        device: null,
        activeTab: 'home',
        devices: [],
        devicesPage: 1,
        devicesHasMore: false,
        devCat: '',
        devStatus: '',
        devQuery: '',
        alerts: [],
        alertsPage: 1,
        alertsHasMore: false,
        alertSev: '',
        alertResolved: false,
        refreshPromise: null,
        searchTimer: null
    };

    const $ = (id) => document.getElementById(id);
    const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

    function detectDefaultServer() {
        try {
            const saved = localStorage.getItem(KEYS.SERVER_URL);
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

    function normalizeServerUrl(raw) {
        let v = String(raw || '').trim().replace(/\/+$/, '');
        if (!v) return detectDefaultServer();
        if (!/^https?:\/\//i.test(v)) v = 'https://' + v;
        return v;
    }

    function apiUrl(path) {
        return `${state.serverUrl}${path.startsWith('/') ? path : '/' + path}`;
    }

    async function storeDeviceToken(tok) {
        state.deviceToken = tok || null;
        try {
            if (global.OrbiNativeSecureStore && typeof global.OrbiNativeSecureStore.setRefreshToken === 'function') {
                if (tok) await global.OrbiNativeSecureStore.setRefreshToken(tok);
                else if (global.OrbiNativeSecureStore.clear) await global.OrbiNativeSecureStore.clear();
            }
        } catch (_) { }
        try {
            if (tok) localStorage.setItem(KEYS.DEVICE_TOKEN, tok);
            else localStorage.removeItem(KEYS.DEVICE_TOKEN);
        } catch (_) { }
    }

    async function readDeviceToken() {
        try {
            if (global.OrbiNativeSecureStore && typeof global.OrbiNativeSecureStore.getRefreshToken === 'function') {
                const t = await global.OrbiNativeSecureStore.getRefreshToken();
                if (t && t.startsWith('orbi_md_')) return t;
            }
        } catch (_) { }
        try {
            return localStorage.getItem(KEYS.DEVICE_TOKEN) || null;
        } catch (_) {
            return null;
        }
    }

    function saveMeta() {
        try {
            localStorage.setItem(KEYS.SERVER_URL, state.serverUrl);
            if (state.user) localStorage.setItem(KEYS.USER, JSON.stringify(state.user));
            else localStorage.removeItem(KEYS.USER);
            if (state.device) localStorage.setItem(KEYS.DEVICE, JSON.stringify(state.device));
            else localStorage.removeItem(KEYS.DEVICE);
        } catch (_) { }
    }

    function toast(msg) {
        const el = $('mToast');
        if (!el) return;
        el.textContent = msg;
        el.classList.remove('m-hidden');
        clearTimeout(toast._t);
        toast._t = setTimeout(() => el.classList.add('m-hidden'), 2400);
    }

    function haptic() {
        try {
            if (global.Capacitor && global.Capacitor.Plugins && global.Capacitor.Plugins.Haptics) {
                global.Capacitor.Plugins.Haptics.impact({ style: 'LIGHT' });
            }
        } catch (_) { }
    }

    function showOffline(show, text) {
        const bar = $('mOfflineBar');
        if (!bar) return;
        bar.classList.toggle('m-hidden', !show);
        if (text && $('mOfflineText')) $('mOfflineText').textContent = text;
    }

    function showPairingScreen(errorMsg) {
        $('mAuthScreen').classList.remove('m-hidden');
        $('mAppShell').classList.add('m-hidden');
        $('mServerInput').value = state.serverUrl;
        const err = $('mAuthError');
        if (errorMsg) {
            err.textContent = errorMsg;
            err.classList.remove('m-hidden');
        } else {
            err.classList.add('m-hidden');
        }
    }

    function showAppShell() {
        $('mAuthScreen').classList.add('m-hidden');
        $('mAppShell').classList.remove('m-hidden');
        renderProfile();
    }

    // Silent persistent session refresh (single-flight)
    async function refreshAccessToken() {
        if (!state.deviceToken) return false;
        if (state.refreshPromise) return state.refreshPromise;

        state.refreshPromise = (async () => {
            try {
                const res = await fetch(apiUrl('/api/mobile/auth/refresh'), {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ device_refresh_token: state.deviceToken })
                });
                const data = await res.json().catch(() => ({}));
                if (res.ok && data.success && data.access_token) {
                    state.accessToken = data.access_token;
                    if (data.user) state.user = data.user;
                    if (data.device) state.device = data.device;
                    saveMeta();
                    showOffline(false);
                    return true;
                }
                if (res.status === 401 || res.status === 403 || data.reauth_required) {
                    // Explicitly revoked by admin or logged out elsewhere
                    await storeDeviceToken(null);
                    state.accessToken = null;
                    state.user = null;
                    state.device = null;
                    saveMeta();
                    showPairingScreen(data.error || 'Session revoked. Scan QR or enter code to activate again.');
                    return false;
                }
                showOffline(true, 'Server unavailable. Retrying...');
                return false;
            } catch (_) {
                showOffline(true, 'Offline mode. Stay signed in active.');
                return false;
            } finally {
                state.refreshPromise = null;
            }
        })();

        return state.refreshPromise;
    }

    async function apiFetch(path, options = {}, retried = false) {
        if (!state.accessToken && state.deviceToken) {
            await refreshAccessToken();
        }
        const headers = Object.assign({ 'Content-Type': 'application/json' }, options.headers || {});
        if (state.accessToken) headers['Authorization'] = `Bearer ${state.accessToken}`;

        const res = await fetch(apiUrl(path), Object.assign({}, options, { headers }));
        if (res.status === 401 && !retried && state.deviceToken) {
            const ok = await refreshAccessToken();
            if (ok) return apiFetch(path, options, true);
        }
        return res;
    }

    // Parse QR payload: supports orbinms://pair?server=...&code=..., JSON, or raw code
    function parsePairingPayload(raw) {
        const txt = String(raw || '').trim();
        if (!txt) return { code: '', server: '' };
        if (/^orbinms:\/\//i.test(txt)) {
            try {
                const u = new URL(txt);
                return { code: u.searchParams.get('code') || '', server: u.searchParams.get('server') || '' };
            } catch (_) { }
        }
        if (txt.startsWith('{')) {
            try {
                const obj = JSON.parse(txt);
                return { code: obj.code || '', server: obj.server || '' };
            } catch (_) { }
        }
        return { code: txt, server: '' };
    }

    function guessDeviceName() {
        const ua = navigator.userAgent || '';
        if (/android/i.test(ua)) {
            const m = ua.match(/Android\s+[\d.]+;\s*([^;)]+)/i);
            return m ? m[1].trim() : 'Android Phone';
        }
        if (/iphone/i.test(ua)) return 'iPhone';
        if (/ipad/i.test(ua)) return 'iPad';
        return 'Mobile Web';
    }

    async function activateWithCode(rawCode, rawServer) {
        const err = $('mAuthError');
        err.classList.add('m-hidden');
        const code = String(rawCode || '').trim();
        if (!code) {
            err.textContent = 'Enter the activation code shown on the web app.';
            err.classList.remove('m-hidden');
            return;
        }
        state.serverUrl = normalizeServerUrl(rawServer || $('mServerInput').value);
        global.ORBINMS_API_BASE = state.serverUrl;
        const btn = $('mBtnActivate');
        const orig = btn.innerHTML;
        btn.disabled = true;
        btn.textContent = 'Activating...';

        try {
            const res = await fetch(apiUrl('/api/mobile/pairing/exchange'), {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    code,
                    platform: /android/i.test(navigator.userAgent) ? 'android' : (/iphone|ipad/i.test(navigator.userAgent) ? 'ios' : 'web'),
                    device_name: ($('mDeviceNameInput').value || '').trim() || guessDeviceName(),
                    device_model: guessDeviceName(),
                    app_version: '1.0.0'
                })
            });
            const data = await res.json().catch(() => ({}));
            if (!res.ok || !data.success || !data.device_refresh_token) {
                err.textContent = data.error || 'Activation failed. Check code and server URL.';
                err.classList.remove('m-hidden');
                return;
            }
            if (data.server_url) state.serverUrl = normalizeServerUrl(data.server_url);
            global.ORBINMS_API_BASE = state.serverUrl;
            state.accessToken = data.access_token;
            state.user = data.user;
            state.device = data.device;
            await storeDeviceToken(data.device_refresh_token);
            saveMeta();
            haptic();
            toast('Device activated');
            showAppShell();
            switchTab('home');
            await loadBootstrap();
        } catch (_) {
            err.textContent = 'Could not reach server. Verify URL and internet.';
            err.classList.remove('m-hidden');
        } finally {
            btn.disabled = false;
            btn.innerHTML = orig;
        }
    }

    async function scanPairingQr() {
        haptic();
        if (global.OrbiBarcodeScanner && typeof global.OrbiBarcodeScanner.scan === 'function') {
            try {
                const raw = await global.OrbiBarcodeScanner.scan();
                if (!raw) return;
                const parsed = parsePairingPayload(raw);
                if (parsed.server) $('mServerInput').value = parsed.server;
                if (parsed.code) $('mCodeInput').value = parsed.code;
                await activateWithCode(parsed.code || raw, parsed.server);
                return;
            } catch (_) { }
        }
        toast('Camera scanner unavailable here. Enter code below.');
        $('mCodeInput').focus();
    }

    // ---------- Data Loaders ----------
    async function loadBootstrap() {
        try {
            const res = await apiFetch('/api/mobile/bootstrap');
            if (!res.ok) return;
            const data = await res.json();
            if (!data.success) return;
            showOffline(false);

            const f = data.fleet || {};
            const total = Number(f.total_devices || 0);
            const online = Number(f.online_devices || 0);
            const pct = total > 0 ? Math.round((online / total) * 100) : 0;

            $('mRingPct').textContent = `${pct}%`;
            const circ = 2 * Math.PI * 32;
            const offset = circ - (pct / 100) * circ;
            const prog = $('mRingArc');
            prog.setAttribute('stroke-dasharray', String(circ));
            prog.setAttribute('stroke-dashoffset', String(offset));
            prog.setAttribute('stroke', pct >= 95 ? '#10b981' : (pct >= 80 ? '#f59e0b' : '#ef4444'));

            $('mHeroCounts').textContent = `${online} / ${total} Online`;
            $('mHeroSub').textContent = `${f.active_alerts || 0} active alerts · ${f.critical_alerts || 0} critical`;

            $('mKpiOnline').textContent = String(online);
            $('mKpiOffline').textContent = String(f.offline_devices || 0);
            $('mKpiDegraded').textContent = String(f.degraded_devices || 0);
            $('mKpiCritical').textContent = String(f.critical_alerts || 0);

            const badge = $('mAlertsNavBadge');
            const alertCnt = Number(f.active_alerts || 0);
            if (alertCnt > 0) {
                badge.textContent = alertCnt > 99 ? '99+' : String(alertCnt);
                badge.classList.remove('m-hidden');
            } else {
                badge.classList.add('m-hidden');
            }

            renderAlertCards($('mHomeAlertsList'), (data.recent_alerts || []).slice(0, 5), true);
        } catch (_) {
            showOffline(true, 'Offline — showing cached view');
        }
    }

    async function loadDevices(reset = true) {
        if (reset) {
            state.devicesPage = 1;
            state.devices = [];
            $('mDevicesList').innerHTML = '<div class="m-empty">Loading devices...</div>';
        }
        const params = new URLSearchParams({ page: String(state.devicesPage), per_page: '20' });
        if (state.devCat) params.set('category', state.devCat);
        if (state.devStatus) params.set('status', state.devStatus);
        if (state.devQuery) params.set('q', state.devQuery);

        try {
            const res = await apiFetch(`/api/mobile/devices?${params.toString()}`);
            const data = await res.json();
            if (!res.ok || !data.success) return;
            state.devices = reset ? (data.devices || []) : state.devices.concat(data.devices || []);
            state.devicesHasMore = Boolean(data.pagination && data.pagination.has_more);
            renderDeviceCards($('mDevicesList'), state.devices);
            $('mDevicesMoreBtn').classList.toggle('m-hidden', !state.devicesHasMore);
        } catch (_) {
            showOffline(true, 'Could not load devices');
        }
    }

    async function loadAlerts(reset = true) {
        if (reset) {
            state.alertsPage = 1;
            state.alerts = [];
            $('mAlertsList').innerHTML = '<div class="m-empty">Loading alerts...</div>';
        }
        const params = new URLSearchParams({
            page: String(state.alertsPage),
            per_page: '20',
            include_resolved: state.alertResolved ? 'true' : 'false'
        });
        if (state.alertSev) params.set('severity', state.alertSev);

        try {
            const res = await apiFetch(`/api/mobile/alerts?${params.toString()}`);
            const data = await res.json();
            if (!res.ok || !data.success) return;
            state.alerts = reset ? (data.alerts || []) : state.alerts.concat(data.alerts || []);
            state.alertsHasMore = Boolean(data.pagination && data.pagination.has_more);
            renderAlertCards($('mAlertsList'), state.alerts, false);
            $('mAlertsMoreBtn').classList.toggle('m-hidden', !state.alertsHasMore);
        } catch (_) {
            showOffline(true, 'Could not load alerts');
        }
    }

    // ---------- Card Renderers (Zero Tables!) ----------
    function renderDeviceCards(container, list) {
        if (!list.length) {
            container.innerHTML = '<div class="m-empty"><i class="bi bi-hdd-network"></i>No devices found</div>';
            return;
        }
        container.innerHTML = list.map((d) => {
            const st = String(d.status || 'UNKNOWN').toUpperCase();
            const isOnline = st === 'ONLINE';
            const isOffline = st.includes('OFFLINE') || st.includes('PING_UNAVAIL');
            const stripe = isOnline ? 'is-online' : (isOffline ? 'is-offline' : 'is-degraded');
            const pill = isOnline ? 'm-pill-ok' : (isOffline ? 'm-pill-err' : 'm-pill-warn');
            const onuMeta = d.total_onus > 0 ? `<span class="m-meta-stat">ONUs <strong>${d.online_onus}/${d.total_onus}</strong></span>` : '';
            const alarmMeta = d.active_alarms_count > 0 ? `<span class="m-meta-stat" style="color:var(--m-err);">Alerts <strong>${d.active_alarms_count}</strong></span>` : '';
            return `
                <div class="m-item-card ${stripe}" data-device-id="${d.id}">
                    <div class="m-card-row">
                        <div class="m-card-title">${esc(d.name)}</div>
                        <span class="m-pill ${pill}">${esc(st.replace('_', ' '))}</span>
                    </div>
                    <div class="m-card-sub m-mono">${esc(d.ip_address)}${d.site ? ` · ${esc(d.site)}` : ''}</div>
                    <div class="m-meta-row">
                        <span class="m-meta-stat">Latency <strong>${d.latency_ms} ms</strong></span>
                        <span class="m-meta-stat">CPU <strong>${d.cpu_usage}%</strong></span>
                        ${onuMeta}
                        ${alarmMeta}
                    </div>
                </div>`;
        }).join('');

        container.querySelectorAll('[data-device-id]').forEach((el) => {
            el.addEventListener('click', () => {
                const id = Number(el.dataset.deviceId);
                const dev = list.find((x) => x.id === id);
                if (dev) openDeviceSheet(dev);
            });
        });
    }

    function renderAlertCards(container, list, compact) {
        if (!list.length) {
            container.innerHTML = '<div class="m-empty"><i class="bi bi-check-circle"></i>No active alerts</div>';
            return;
        }
        container.innerHTML = list.map((a) => {
            const sev = String(a.severity || 'INFO').toUpperCase();
            const stripe = sev === 'CRITICAL' ? 'is-critical' : (sev === 'WARNING' || sev === 'MAJOR' ? 'is-warning' : '');
            const pill = sev === 'CRITICAL' ? 'm-pill-err' : (sev === 'WARNING' || sev === 'MAJOR' ? 'm-pill-warn' : 'm-pill-accent');
            return `
                <div class="m-item-card ${stripe}" data-alert-id="${a.id}">
                    <div class="m-card-row">
                        <div class="m-card-title">${esc(a.olt_name || a.source || 'Network Alert')}</div>
                        <span class="m-pill ${pill}">${esc(sev)}</span>
                    </div>
                    <div class="m-card-sub">${esc(a.message || a.alarm_type || '-')}</div>
                    ${compact ? '' : `
                    <div class="m-meta-row">
                        <span class="m-meta-stat m-mono">${esc(a.created_at || '')}</span>
                        ${a.is_acknowledged ? '<span class="m-pill m-pill-ok">ACK</span>' : ''}
                    </div>`}
                </div>`;
        }).join('');

        container.querySelectorAll('[data-alert-id]').forEach((el) => {
            el.addEventListener('click', () => {
                const id = Number(el.dataset.alertId);
                const alert = list.find((x) => x.id === id);
                if (alert) openAlertSheet(alert);
            });
        });
    }

    // ---------- Slide-Up Bottom Sheets ----------
    function openSheet(html) {
        $('mSheetBody').innerHTML = html;
        $('mSheetBackdrop').classList.remove('m-hidden');
        $('mSheet').classList.remove('m-hidden');
        haptic();
    }

    function closeSheet() {
        $('mSheetBackdrop').classList.add('m-hidden');
        $('mSheet').classList.add('m-hidden');
    }

    function openDeviceSheet(d) {
        const st = String(d.status || 'UNKNOWN').toUpperCase();
        const fullPage = String(d.device_category || d.device_type || '').toLowerCase().includes('olt')
            ? `../network/olt-details.html?id=${d.id}`
            : `../network/dashboard.html`;
        openSheet(`
            <div class="m-card-row">
                <div>
                    <div style="font-size:1.1rem;font-weight:800;">${esc(d.name)}</div>
                    <div class="m-mono" style="font-size:0.78rem;color:var(--m-muted);">${esc(d.ip_address)}</div>
                </div>
                <span class="m-pill ${st === 'ONLINE' ? 'm-pill-ok' : 'm-pill-err'}">${esc(st)}</span>
            </div>
            <div class="m-kv-grid">
                <div class="m-kv-box"><div class="m-kv-k">Type</div><div class="m-kv-v">${esc(d.device_category || d.device_type || '-')}</div></div>
                <div class="m-kv-box"><div class="m-kv-k">Latency</div><div class="m-kv-v">${d.latency_ms} ms</div></div>
                <div class="m-kv-box"><div class="m-kv-k">CPU / RAM</div><div class="m-kv-v">${d.cpu_usage}% / ${d.memory_usage}%</div></div>
                <div class="m-kv-box"><div class="m-kv-k">Vendor / Model</div><div class="m-kv-v">${esc([d.vendor, d.model].filter(Boolean).join(' ') || '-')}</div></div>
                ${d.total_onus > 0 ? `<div class="m-kv-box"><div class="m-kv-k">ONUs Online</div><div class="m-kv-v">${d.online_onus} / ${d.total_onus}</div></div>` : ''}
                <div class="m-kv-box"><div class="m-kv-k">Site</div><div class="m-kv-v">${esc(d.site || '-')}</div></div>
            </div>
            <div style="display:flex;gap:8px;">
                <button class="m-btn m-btn-sm" style="flex:1;" id="mCopyIpBtn"><i class="bi bi-copy"></i>Copy IP</button>
                <a class="m-btn m-btn-primary m-btn-sm" style="flex:1;" href="${fullPage}"><i class="bi bi-box-arrow-up-right"></i>Full View</a>
            </div>
        `);
        $('mCopyIpBtn').addEventListener('click', () => {
            navigator.clipboard?.writeText(d.ip_address).then(() => toast('IP copied')).catch(() => toast(d.ip_address));
        });
    }

    function openAlertSheet(a) {
        const sev = String(a.severity || 'INFO').toUpperCase();
        openSheet(`
            <div class="m-card-row">
                <div style="font-size:1.05rem;font-weight:800;">${esc(a.olt_name || 'Alert')}</div>
                <span class="m-pill ${sev === 'CRITICAL' ? 'm-pill-err' : 'm-pill-warn'}">${esc(sev)}</span>
            </div>
            <div style="margin-top:8px;font-size:0.88rem;line-height:1.5;">${esc(a.message || '-')}</div>
            <div class="m-kv-grid">
                <div class="m-kv-box"><div class="m-kv-k">Source</div><div class="m-kv-v">${esc(a.source || '-')}</div></div>
                <div class="m-kv-box"><div class="m-kv-k">Time</div><div class="m-kv-v m-mono" style="font-size:0.78rem;">${esc(a.created_at || '-')}</div></div>
            </div>
            <div style="display:flex;gap:8px;">
                ${a.is_acknowledged
                    ? '<button class="m-btn m-btn-sm m-btn-block" disabled><i class="bi bi-check2-circle"></i>Acknowledged</button>'
                    : `<button class="m-btn m-btn-primary m-btn-sm m-btn-block" id="mAckBtn"><i class="bi bi-check2"></i>Acknowledge Alert</button>`}
            </div>
        `);
        const ackBtn = $('mAckBtn');
        if (ackBtn) {
            ackBtn.addEventListener('click', async () => {
                ackBtn.disabled = true;
                try {
                    const res = await apiFetch(`/api/mobile/alerts/${a.id}/ack`, { method: 'POST' });
                    if (res.ok) {
                        toast('Alert acknowledged');
                        closeSheet();
                        loadBootstrap();
                        if (state.activeTab === 'alerts') loadAlerts(true);
                    } else {
                        toast('Failed to acknowledge');
                        ackBtn.disabled = false;
                    }
                } catch (_) {
                    toast('Network error');
                    ackBtn.disabled = false;
                }
            });
        }
    }

    function openLogoutSheet() {
        openSheet(`
            <div style="font-size:1.08rem;font-weight:800;margin-bottom:6px;">Log Out?</div>
            <div style="font-size:0.84rem;color:var(--m-muted);margin-bottom:16px;">
                This disconnects this phone from your OrbiNMS account. You will need to scan a QR code or enter a code from the web app to sign in again.
            </div>
            <div style="display:flex;gap:8px;">
                <button class="m-btn m-btn-sm" style="flex:1;" id="mCancelLogout">Cancel</button>
                <button class="m-btn m-btn-danger m-btn-sm" style="flex:1;" id="mConfirmLogout"><i class="bi bi-box-arrow-right"></i>Log Out</button>
            </div>
        `);
        $('mCancelLogout').addEventListener('click', closeSheet);
        $('mConfirmLogout').addEventListener('click', performLogout);
    }

    async function performLogout() {
        closeSheet();
        const tok = state.deviceToken;
        try {
            await fetch(apiUrl('/api/mobile/auth/logout'), {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ device_refresh_token: tok || '' })
            });
        } catch (_) { }
        await storeDeviceToken(null);
        state.accessToken = null;
        state.user = null;
        state.device = null;
        saveMeta();
        toast('Logged out');
        showPairingScreen('');
    }

    // ---------- Scan / Lookup ----------
    async function runScanLookup(query) {
        const q = String(query || '').trim();
        if (!q) return;
        $('mScanInput').value = q;
        $('mScanResults').innerHTML = '<div class="m-empty">Searching...</div>';
        try {
            const res = await apiFetch(`/api/mobile/devices?q=${encodeURIComponent(q)}&per_page=10`);
            const data = await res.json();
            renderDeviceCards($('mScanResults'), (data && data.devices) || []);
        } catch (_) {
            $('mScanResults').innerHTML = '<div class="m-empty">Search unavailable offline</div>';
        }
    }

    // ---------- Settings / Profile ----------
    function renderProfile() {
        const u = state.user || {};
        const d = state.device || {};
        $('mProfileName').textContent = u.name || u.email || 'Operator';
        $('mProfileEmail').textContent = `${u.email || '-'} · ${String(u.role || 'viewer').toUpperCase()}`;
        $('mProfileDevice').textContent = d.device_name || 'Activated Device';
        $('mProfileServer').textContent = state.serverUrl;
        const bioToggle = $('mBioToggle');
        if (bioToggle) bioToggle.checked = localStorage.getItem('orbinms_biometric_lock_v1') === '1';
        const pushSev = $('mPushSevSelect');
        if (pushSev) pushSev.value = localStorage.getItem(KEYS.PUSH_SEV) || 'CRITICAL';
    }

    function applyTheme(theme) {
        document.documentElement.setAttribute('data-theme', theme);
        try { localStorage.setItem(KEYS.THEME, theme); } catch (_) { }
        const tgl = $('mThemeToggle');
        if (tgl) tgl.checked = theme === 'dark';
    }

    async function sendTestPush() {
        try {
            const res = await apiFetch('/api/mobile/push/test', { method: 'POST', body: JSON.stringify({}) });
            const data = await res.json();
            toast(data.message || (data.success ? 'Test push sent' : 'Push not configured'));
        } catch (_) {
            toast('Could not send test push');
        }
    }

    // ---------- Tab Switcher ----------
    function switchTab(tab) {
        state.activeTab = tab;
        document.querySelectorAll('.m-view').forEach((v) => v.classList.add('m-hidden'));
        const target = $(`mView-${tab}`);
        if (target) target.classList.remove('m-hidden');
        document.querySelectorAll('.m-nav-btn').forEach((b) => b.classList.toggle('is-active', b.dataset.tab === tab));
        haptic();
        if (tab === 'home') loadBootstrap();
        if (tab === 'devices' && !state.devices.length) loadDevices(true);
        if (tab === 'alerts') loadAlerts(true);
        if (tab === 'settings') renderProfile();
    }

    function bindEvents() {
        $('mBtnScanPair').addEventListener('click', scanPairingQr);
        $('mBtnActivate').addEventListener('click', () => activateWithCode($('mCodeInput').value, $('mServerInput').value));
        $('mCodeInput').addEventListener('keydown', (e) => {
            if (e.key === 'Enter') activateWithCode($('mCodeInput').value, $('mServerInput').value);
        });

        $('mRefreshBtn').addEventListener('click', () => {
            haptic();
            if (state.activeTab === 'home') loadBootstrap();
            if (state.activeTab === 'devices') loadDevices(true);
            if (state.activeTab === 'alerts') loadAlerts(true);
            toast('Refreshed');
        });
        $('mRetryBtn').addEventListener('click', () => {
            refreshAccessToken().then((ok) => { if (ok) loadBootstrap(); });
        });

        document.querySelectorAll('.m-nav-btn').forEach((btn) => {
            btn.addEventListener('click', () => switchTab(btn.dataset.tab));
        });

        // KPI shortcuts
        $('mKpiCardOnline').addEventListener('click', () => { state.devStatus = 'ONLINE'; switchTab('devices'); loadDevices(true); });
        $('mKpiCardOffline').addEventListener('click', () => { state.devStatus = 'OFFLINE'; switchTab('devices'); loadDevices(true); });
        $('mKpiCardDegraded').addEventListener('click', () => { state.devStatus = 'DEGRADED'; switchTab('devices'); loadDevices(true); });
        $('mKpiCardCritical').addEventListener('click', () => { state.alertSev = 'critical'; switchTab('alerts'); });

        // Quick actions
        $('mQuickScan').addEventListener('click', () => switchTab('scan'));
        $('mQuickAlerts').addEventListener('click', () => switchTab('alerts'));
        $('mQuickPush').addEventListener('click', sendTestPush);
        $('mSeeAllAlerts').addEventListener('click', () => switchTab('alerts'));

        // Device filters
        $('mDevSearch').addEventListener('input', (e) => {
            clearTimeout(state.searchTimer);
            state.searchTimer = setTimeout(() => {
                state.devQuery = e.target.value.trim();
                loadDevices(true);
            }, 220);
        });
        document.querySelectorAll('#mDevCatChips .m-chip').forEach((ch) => {
            ch.addEventListener('click', () => {
                document.querySelectorAll('#mDevCatChips .m-chip').forEach((x) => x.classList.remove('is-active'));
                ch.classList.add('is-active');
                state.devCat = ch.dataset.val || '';
                loadDevices(true);
            });
        });
        document.querySelectorAll('#mDevStatusChips .m-chip').forEach((ch) => {
            ch.addEventListener('click', () => {
                document.querySelectorAll('#mDevStatusChips .m-chip').forEach((x) => x.classList.remove('is-active'));
                ch.classList.add('is-active');
                state.devStatus = ch.dataset.val || '';
                loadDevices(true);
            });
        });
        $('mDevicesMoreBtn').addEventListener('click', () => { state.devicesPage++; loadDevices(false); });

        // Alert filters
        document.querySelectorAll('#mAlertSevChips .m-chip').forEach((ch) => {
            ch.addEventListener('click', () => {
                document.querySelectorAll('#mAlertSevChips .m-chip').forEach((x) => x.classList.remove('is-active'));
                ch.classList.add('is-active');
                state.alertSev = ch.dataset.val || '';
                loadAlerts(true);
            });
        });
        $('mAlertResolvedToggle').addEventListener('change', (e) => {
            state.alertResolved = e.target.checked;
            loadAlerts(true);
        });
        $('mAlertsMoreBtn').addEventListener('click', () => { state.alertsPage++; loadAlerts(false); });

        // Scan tab
        $('mBtnOpenScanner').addEventListener('click', async () => {
            if (global.OrbiBarcodeScanner && typeof global.OrbiBarcodeScanner.scan === 'function') {
                const raw = await global.OrbiBarcodeScanner.scan().catch(() => null);
                if (raw) runScanLookup(raw);
            } else {
                toast('Use search box below on web preview');
                $('mScanInput').focus();
            }
        });
        $('mBtnScanSearch').addEventListener('click', () => runScanLookup($('mScanInput').value));
        $('mScanInput').addEventListener('keydown', (e) => { if (e.key === 'Enter') runScanLookup($('mScanInput').value); });

        // Settings
        $('mThemeToggle').addEventListener('change', (e) => applyTheme(e.target.checked ? 'dark' : 'light'));
        $('mBioToggle').addEventListener('change', (e) => {
            try { localStorage.setItem('orbinms_biometric_lock_v1', e.target.checked ? '1' : '0'); } catch (_) { }
            toast(e.target.checked ? 'Biometric lock enabled' : 'Biometric lock disabled');
        });
        $('mPushSevSelect').addEventListener('change', (e) => {
            try { localStorage.setItem(KEYS.PUSH_SEV, e.target.value); } catch (_) { }
            toast(`Push filter: ${e.target.value}`);
        });
        $('mBtnTestPush').addEventListener('click', sendTestPush);
        $('mBtnLogout').addEventListener('click', openLogoutSheet);

        $('mSheetBackdrop').addEventListener('click', closeSheet);
    }

    async function init() {
        state.serverUrl = detectDefaultServer();
        applyTheme((localStorage.getItem(KEYS.THEME) || 'dark'));
        bindEvents();

        // Handle deep-link activation: orbinms://pair?server=...&code=... or ?code=...
        const urlParams = new URLSearchParams(location.search);
        const deepCode = urlParams.get('code');
        const deepServer = urlParams.get('server');

        // Restore cached user/device so app opens instantaneously without logging out
        try {
            state.user = JSON.parse(localStorage.getItem(KEYS.USER) || 'null');
            state.device = JSON.parse(localStorage.getItem(KEYS.DEVICE) || 'null');
        } catch (_) { }

        state.deviceToken = await readDeviceToken();
        if (state.deviceToken) {
            showAppShell();
            switchTab('home');
            await refreshAccessToken();
            await loadBootstrap();
            return;
        }

        if (deepServer) $('mServerInput').value = deepServer;
        if (deepCode) $('mCodeInput').value = deepCode;
        showPairingScreen('');
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})(window);
