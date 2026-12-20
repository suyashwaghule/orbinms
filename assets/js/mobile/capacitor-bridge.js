/* ==========================================================================
   OrbiNMS Capacitor Native Bridge (Phase M2 + M3)
   - Initializes window.ORBINMS_API_BASE before auth.js loads
   - Implements window.OrbiNativeSecureStore over SecureStorage/Preferences
   - Manages Android StatusBar, SplashScreen, Hardware Back Button, Network Banner
   - Phase M3: FCM Push Registration & Deep-Links, Biometric Unlock & Lock Guard,
     Camera QR/Barcode ONT/MAC Scanner, and GIS Field Technician GPS Locator
   - Zero emojis, zero external CDNs
   ========================================================================== */
(function (global) {
    'use strict';

    var DEFAULT_SERVER_URL = 'https://orbi.shyamsundarwaghule.online';
    var SERVER_URL_STORAGE_KEY = 'orbinms_server_url';
    var RT_KEY = 'orbinms_secure_rt_v1';
    var FCM_TOK_KEY = 'orbinms_fcm_token_v1';
    var BIO_ENABLED_KEY = 'orbinms_biometric_lock_v1';

    function isNativeCapacitor() {
        try {
            return Boolean(
                global.Capacitor &&
                (typeof global.Capacitor.isNativePlatform === 'function'
                    ? global.Capacitor.isNativePlatform()
                    : global.Capacitor.platform && global.Capacitor.platform !== 'web')
            );
        } catch (_) {
            return false;
        }
    }

    function normalizeServerUrl(raw) {
        var val = String(raw || '').trim().replace(/\/+$/, '');
        if (!val) return DEFAULT_SERVER_URL;
        if (!/^https?:\/\//i.test(val)) {
            val = 'https://' + val;
        }
        return val;
    }

    function getConfiguredServerUrl() {
        try {
            var saved = localStorage.getItem(SERVER_URL_STORAGE_KEY);
            if (saved && saved.trim()) return normalizeServerUrl(saved);
        } catch (_) { }
        return DEFAULT_SERVER_URL;
    }

    function setConfiguredServerUrl(nextUrl) {
        var clean = normalizeServerUrl(nextUrl);
        try {
            localStorage.setItem(SERVER_URL_STORAGE_KEY, clean);
        } catch (_) { }
        global.ORBINMS_API_BASE = clean;
        return clean;
    }

    // Initialize API base synchronously BEFORE auth.js / common.js execute
    if (isNativeCapacitor()) {
        global.ORBINMS_API_BASE = getConfiguredServerUrl();
        try {
            var curPath = (global.location && global.location.pathname) || '';
            if (curPath === '/' || curPath === '/index.html') {
                global.location.replace('/portals/mobile/index.html' + (global.location.search || ''));
            }
        } catch (_) { }
    }

    function getPlugin(name) {
        try {
            return (global.Capacitor && global.Capacitor.Plugins && global.Capacitor.Plugins[name]) || null;
        } catch (_) {
            return null;
        }
    }

    function apiEndpoint(path) {
        var base = global.ORBINMS_API_BASE ? String(global.ORBINMS_API_BASE).replace(/\/+$/, '') : '';
        if (!path || /^https?:\/\//i.test(path)) return path;
        return base ? (base + (path.startsWith('/') ? path : '/' + path)) : path;
    }

    // Native Token Store Contract consumed by assets/js/auth.js
    global.OrbiNativeSecureStore = {
        setRefreshToken: async function (token) {
            if (!token) return;
            var SecureStorage = getPlugin('SecureStoragePlugin') || getPlugin('SecureStorage');
            if (SecureStorage && typeof SecureStorage.set === 'function') {
                try {
                    await SecureStorage.set({ key: RT_KEY, value: String(token) });
                    return;
                } catch (_) { }
            }
            var Prefs = getPlugin('Preferences');
            if (Prefs && typeof Prefs.set === 'function') {
                await Prefs.set({ key: RT_KEY, value: String(token) });
                return;
            }
            try { localStorage.setItem(RT_KEY, String(token)); } catch (_) { }
        },
        getRefreshToken: async function () {
            var SecureStorage = getPlugin('SecureStoragePlugin') || getPlugin('SecureStorage');
            if (SecureStorage && typeof SecureStorage.get === 'function') {
                try {
                    var sr = await SecureStorage.get({ key: RT_KEY });
                    if (sr && sr.value) return sr.value;
                } catch (_) { }
            }
            var Prefs = getPlugin('Preferences');
            if (Prefs && typeof Prefs.get === 'function') {
                try {
                    var pr = await Prefs.get({ key: RT_KEY });
                    if (pr && pr.value) return pr.value;
                } catch (_) { }
            }
            try { return localStorage.getItem(RT_KEY) || null; } catch (_) { return null; }
        },
        clear: async function () {
            var SecureStorage = getPlugin('SecureStoragePlugin') || getPlugin('SecureStorage');
            if (SecureStorage && typeof SecureStorage.remove === 'function') {
                try { await SecureStorage.remove({ key: RT_KEY }); } catch (_) { }
            }
            var Prefs = getPlugin('Preferences');
            if (Prefs && typeof Prefs.remove === 'function') {
                try { await Prefs.remove({ key: RT_KEY }); } catch (_) { }
            }
            try { localStorage.removeItem(RT_KEY); } catch (_) { }
        }
    };

    // ----------------------------------------------------------------------
    // Deep-Link Router (pushNotificationActionPerformed + orbinms:// URLs)
    // ----------------------------------------------------------------------
    function routeDeepLinkTarget(targetPage, referenceId) {
        var page = String(targetPage || 'alerts.html').trim().replace(/^\/+/, '');
        if (!page.includes('/')) {
            page = 'portals/network/' + page;
        }
        var dest = (typeof global.getNavigationPath === 'function')
            ? global.getNavigationPath(page)
            : '/' + page;
        if (referenceId) {
            dest += (dest.includes('?') ? '&' : '?') + 'ref=' + encodeURIComponent(String(referenceId));
        }
        if (global.location.href !== dest) {
            global.location.href = dest;
        }
    }

    // ----------------------------------------------------------------------
    // FCM Push Notification Registration & Channels
    // ----------------------------------------------------------------------
    var _pushInitialized = false;
    async function initPushNotifications() {
        if (_pushInitialized || !isNativeCapacitor()) return;
        if (!global.auth || typeof global.auth.isAuthenticated !== 'function' || !global.auth.isAuthenticated()) return;

        var Push = getPlugin('PushNotifications');
        if (!Push) return;
        _pushInitialized = true;

        try {
            if (typeof Push.createChannel === 'function') {
                await Push.createChannel({
                    id: 'orbi_critical',
                    name: 'Critical Outage Alerts',
                    description: 'PON Mass LOS, OLT Offline, and Core Outages',
                    importance: 5,
                    visibility: 1,
                    sound: 'default',
                    vibration: true
                }).catch(function () { });
                await Push.createChannel({
                    id: 'orbi_warning',
                    name: 'Warning & Optical Drift Alerts',
                    description: 'Warning thresholds, CPU/temp, and optical slope alerts',
                    importance: 3,
                    visibility: 1
                }).catch(function () { });
            }

            if (typeof Push.addListener === 'function') {
                Push.addListener('registration', async function (tokenObj) {
                    var fcmTok = tokenObj && tokenObj.value ? String(tokenObj.value).trim() : '';
                    if (!fcmTok) return;
                    try { localStorage.setItem(FCM_TOK_KEY, fcmTok); } catch (_) { }
                    try {
                        await fetch(apiEndpoint('/api/mobile/push/register'), {
                            method: 'POST',
                            credentials: 'include',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({
                                device_token: fcmTok,
                                platform: 'android',
                                device_name: 'OrbiNMS Android Field App',
                                app_version: '1.0.0',
                                min_severity: 'WARNING'
                            })
                        });
                    } catch (_) { }
                });

                Push.addListener('registrationError', function (err) {
                    console.warn('[Push] FCM registration notice (check google-services.json):', err);
                });

                Push.addListener('pushNotificationReceived', function (notif) {
                    var title = (notif && notif.title) || 'OrbiNMS Alert';
                    var body = (notif && notif.body) || '';
                    if (global.Toast && typeof global.Toast.error === 'function') {
                        global.Toast.error(title + (body ? ': ' + body : ''));
                    }
                    if (global.NotificationInbox && typeof global.NotificationInbox.fetchUnreadCount === 'function') {
                        global.NotificationInbox.fetchUnreadCount();
                    }
                });

                Push.addListener('pushNotificationActionPerformed', function (action) {
                    var data = (action && action.notification && action.notification.data) || {};
                    routeDeepLinkTarget(data.target_page || 'alerts.html', data.reference_id || '');
                });
            }

            var perm = await Push.checkPermissions();
            if (perm && perm.receive !== 'granted') {
                perm = await Push.requestPermissions();
            }
            if (perm && perm.receive === 'granted' && typeof Push.register === 'function') {
                await Push.register();
            }
        } catch (err) {
            console.warn('[Push] Init deferred:', err);
        }
    }

    async function unregisterPushToken() {
        var fcmTok = '';
        try { fcmTok = localStorage.getItem(FCM_TOK_KEY) || ''; } catch (_) { }
        if (!fcmTok) return;
        try {
            await fetch(apiEndpoint('/api/mobile/push/unregister'), {
                method: 'POST',
                credentials: 'include',
                skipAuthRefresh: true,
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ device_token: fcmTok })
            });
            localStorage.removeItem(FCM_TOK_KEY);
        } catch (_) { }
    }

    // ----------------------------------------------------------------------
    // Biometric App Lock & RW Confirmation Guard
    // ----------------------------------------------------------------------
    var OrbiBiometric = {
        isEnabled: function () {
            try { return localStorage.getItem(BIO_ENABLED_KEY) === '1'; } catch (_) { return false; }
        },
        setEnabled: function (flag) {
            try { localStorage.setItem(BIO_ENABLED_KEY, flag ? '1' : '0'); } catch (_) { }
        },
        isAvailable: async function () {
            var Bio = getPlugin('NativeBiometric');
            if (!Bio || typeof Bio.isAvailable !== 'function') return false;
            try {
                var res = await Bio.isAvailable();
                return Boolean(res && res.isAvailable);
            } catch (_) { return false; }
        },
        verify: async function (reason) {
            var Bio = getPlugin('NativeBiometric');
            if (!Bio || typeof Bio.verifyIdentity !== 'function') return true;
            try {
                await Bio.verifyIdentity({
                    reason: reason || 'Verify fingerprint or face to unlock OrbiNMS NOC',
                    title: 'OrbiNMS Security Lock',
                    subtitle: 'Biometric operator authentication',
                    maxAttempts: 3
                });
                return true;
            } catch (_) {
                return false;
            }
        },
        promptIfEnabled: async function (reason) {
            if (!this.isEnabled()) return true;
            var avail = await this.isAvailable();
            if (!avail) return true;
            return this.verify(reason);
        },
        showLockOverlay: function () {
            if (typeof document === 'undefined' || document.getElementById('orbiBioLockOverlay')) return;
            var overlay = document.createElement('div');
            overlay.id = 'orbiBioLockOverlay';
            overlay.style.cssText = [
                'position:fixed', 'inset:0', 'z-index:1200', 'background:#05070e',
                'display:flex', 'flex-direction:column', 'align-items:center', 'justify-content:center',
                'gap:14px', 'padding:24px', 'color:#f8fafc', 'text-align:center'
            ].join(';');
            overlay.innerHTML = [
                '<img src="/assets/images/orbinms-icon.png" alt="OrbiNMS" style="width:68px;height:68px;border-radius:16px;box-shadow:0 8px 28px rgba(131,4,243,0.45);">',
                '<h4 style="margin:6px 0 0;font-weight:800;">OrbiNMS Locked</h4>',
                '<p style="margin:0;color:#8e92b2;font-size:13px;">Verify fingerprint or face to resume your NOC session</p>',
                '<button type="button" id="orbiBioUnlockBtn" class="btn btn-primary px-4 py-2 mt-2" style="min-height:46px;border-radius:10px;">Unlock OrbiNMS</button>'
            ].join('');
            document.body.appendChild(overlay);
            var self = this;
            async function attempt() {
                var ok = await self.verify('Unlock OrbiNMS NOC session');
                if (ok && overlay.parentNode) overlay.parentNode.removeChild(overlay);
            }
            document.getElementById('orbiBioUnlockBtn').addEventListener('click', attempt);
            attempt();
        }
    };

    // ----------------------------------------------------------------------
    // Camera ML Kit Barcode / QR Scanner for ONT Serial & MAC Lookups
    // ----------------------------------------------------------------------
    var OrbiBarcodeScanner = {
        isSupported: function () {
            if (isNativeCapacitor() && getPlugin('BarcodeScanner')) return true;
            try { return global.location.search.indexOf('scan_demo=1') !== -1; } catch (_) { return false; }
        },
        scanToInput: async function (inputEl, onResult) {
            var Scanner = getPlugin('BarcodeScanner');
            if (!Scanner || typeof Scanner.scan !== 'function') {
                if (global.Toast && typeof global.Toast.info === 'function') {
                    global.Toast.info('Barcode camera scanner is active inside the OrbiNMS Android app.');
                }
                return null;
            }
            try {
                if (typeof Scanner.requestPermissions === 'function') {
                    var p = await Scanner.requestPermissions();
                    if (p && p.camera && p.camera !== 'granted' && p.camera !== 'limited') {
                        if (global.Toast && typeof global.Toast.warning === 'function') {
                            global.Toast.warning('Camera permission required to scan ONT barcodes.');
                        }
                        return null;
                    }
                }
                var res = await Scanner.scan();
                var raw = res && res.barcodes && res.barcodes[0] ? (res.barcodes[0].rawValue || res.barcodes[0].displayValue || '') : '';
                if (!raw) return null;
                if (inputEl) {
                    inputEl.value = raw.trim();
                    inputEl.dispatchEvent(new Event('input', { bubbles: true }));
                    inputEl.dispatchEvent(new Event('change', { bubbles: true }));
                    inputEl.focus();
                }
                if (typeof onResult === 'function') onResult(raw.trim());
                return raw.trim();
            } catch (err) {
                console.warn('[BarcodeScanner] Cancelled or error:', err);
                return null;
            }
        },
        attachButtons: function () {
            if (!this.isSupported() || typeof document === 'undefined') return;
            var targets = ['dashboardMacSearchInput', 'topoSearch', 'devSearch', 'onuSearch', 'searchInput', 'searchMacInput'];
            var self = this;
            targets.forEach(function (id) {
                var inp = document.getElementById(id);
                if (!inp || inp.dataset.orbiScanAttached) return;
                inp.dataset.orbiScanAttached = '1';
                var btn = document.createElement('button');
                btn.type = 'button';
                btn.className = 'btn btn-outline-primary btn-sm orbi-scan-trigger-btn';
                btn.title = 'Scan ONT Serial / MAC Barcode';
                btn.style.cssText = 'min-height:36px;display:inline-flex;align-items:center;gap:4px;flex-shrink:0;';
                btn.innerHTML = '<i class="bi bi-qr-code-scan"></i>';
                btn.addEventListener('click', function () { self.scanToInput(inp); });
                if (inp.parentElement && inp.parentElement.classList.contains('input-group')) {
                    inp.parentElement.appendChild(btn);
                } else if (inp.parentElement) {
                    inp.parentElement.insertBefore(btn, inp.nextSibling);
                }
            });
        }
    };

    // ----------------------------------------------------------------------
    // Field Technician GPS Locator (@capacitor/geolocation + Leaflet GIS Hook)
    // ----------------------------------------------------------------------
    var _techPinMarker = null;
    var _techAccCircle = null;
    var OrbiFieldGps = {
        getCurrentPosition: async function () {
            var Geo = getPlugin('Geolocation');
            if (Geo && typeof Geo.getCurrentPosition === 'function') {
                if (typeof Geo.requestPermissions === 'function') {
                    await Geo.requestPermissions();
                }
                var pos = await Geo.getCurrentPosition({ enableHighAccuracy: true, timeout: 10000 });
                return {
                    lat: pos.coords.latitude,
                    lng: pos.coords.longitude,
                    accuracy: pos.coords.accuracy || 25
                };
            }
            if (global.navigator && global.navigator.geolocation) {
                return new Promise(function (resolve, reject) {
                    global.navigator.geolocation.getCurrentPosition(function (pos) {
                        resolve({
                            lat: pos.coords.latitude,
                            lng: pos.coords.longitude,
                            accuracy: pos.coords.accuracy || 25
                        });
                    }, reject, { enableHighAccuracy: true, timeout: 10000 });
                });
            }
            throw new Error('Geolocation unavailable on this device.');
        },
        locateOnGisMap: async function () {
            try {
                var loc = await this.getCurrentPosition();
                var map = global.__orbiGisMap || global.map;
                if (map && global.L) {
                    if (_techPinMarker) map.removeLayer(_techPinMarker);
                    if (_techAccCircle) map.removeLayer(_techAccCircle);
                    _techAccCircle = global.L.circle([loc.lat, loc.lng], {
                        radius: Math.min(200, loc.accuracy || 25),
                        color: '#8304f3',
                        fillColor: '#a855f7',
                        fillOpacity: 0.16,
                        weight: 1.5
                    }).addTo(map);
                    _techPinMarker = global.L.circleMarker([loc.lat, loc.lng], {
                        radius: 8,
                        color: '#ffffff',
                        weight: 2.5,
                        fillColor: '#8304f3',
                        fillOpacity: 1
                    }).addTo(map);
                    var navUri = 'geo:' + loc.lat + ',' + loc.lng + '?q=' + loc.lat + ',' + loc.lng + '(Field+Technician)';
                    _techPinMarker.bindPopup(
                        '<div style="font-size:12px;"><strong>Technician Location</strong><br>' +
                        'Lat: ' + loc.lat.toFixed(5) + ', Lng: ' + loc.lng.toFixed(5) + '<br>' +
                        '<a href="' + navUri + '" style="color:#8304f3;font-weight:700;">Open in Maps</a></div>'
                    ).openPopup();
                    map.setView([loc.lat, loc.lng], Math.max(map.getZoom(), 15));
                }
                if (global.Toast && typeof global.Toast.success === 'function') {
                    global.Toast.success('GPS pinned (' + loc.lat.toFixed(4) + ', ' + loc.lng.toFixed(4) + ')');
                }
                return loc;
            } catch (err) {
                if (global.Toast && typeof global.Toast.warning === 'function') {
                    global.Toast.warning(err && err.message ? err.message : 'Unable to fetch GPS location.');
                }
                return null;
            }
        }
    };

    function installOfflineBanner() {
        if (typeof document === 'undefined' || document.getElementById('orbiNativeNetBanner')) return;
        var banner = document.createElement('div');
        banner.id = 'orbiNativeNetBanner';
        banner.style.cssText = [
            'position:fixed', 'top:0', 'left:0', 'right:0', 'z-index:1100',
            'display:none', 'align-items:center', 'justify-content:center', 'gap:8px',
            'padding:7px 14px', 'font-size:12px', 'font-weight:700',
            'background:#1a0b2e', 'color:#f3e8ff', 'border-bottom:1px solid #8304f3',
            'box-shadow:0 4px 16px rgba(0,0,0,0.45)'
        ].join(';');
        banner.innerHTML = '<i class="bi bi-wifi-off"></i><span>Network offline - Waiting to reconnect...</span>';
        document.body.appendChild(banner);

        function setOfflineState(isOffline) {
            banner.style.display = isOffline ? 'flex' : 'none';
        }

        var Network = getPlugin('Network');
        if (Network && typeof Network.getStatus === 'function') {
            Network.getStatus().then(function (st) {
                setOfflineState(st && st.connected === false);
            }).catch(function () { });
            if (typeof Network.addListener === 'function') {
                Network.addListener('networkStatusChange', function (st) {
                    var offline = Boolean(st && st.connected === false);
                    setOfflineState(offline);
                    if (!offline && typeof global.OrbiRefreshPage === 'function') {
                        try { global.OrbiRefreshPage(); } catch (_) { }
                    }
                });
            }
        } else {
            global.addEventListener('offline', function () { setOfflineState(true); });
            global.addEventListener('online', function () { setOfflineState(false); });
        }
    }

    function installAppLifecycleListeners() {
        var AppPlugin = getPlugin('App');
        if (!AppPlugin || typeof AppPlugin.addListener !== 'function') return;

        var lastBackTs = 0;
        AppPlugin.addListener('backButton', function (info) {
            try {
                if (global.OrbiMobileSheet && global.OrbiMobileSheet._el) {
                    global.OrbiMobileSheet.close();
                    return;
                }
                var openModal = document.querySelector('.modal.show');
                if (openModal && global.bootstrap && global.bootstrap.Modal) {
                    var inst = global.bootstrap.Modal.getInstance(openModal);
                    if (inst) { inst.hide(); return; }
                }
                var sidebar = document.querySelector('.sidebar.show');
                if (sidebar) {
                    sidebar.classList.remove('show');
                    var ov = document.querySelector('.sidebar-overlay.show');
                    if (ov) ov.classList.remove('show');
                    return;
                }
                var orbiPopup = document.getElementById('orbiPopupPanel');
                if (orbiPopup && orbiPopup.classList.contains('open')) {
                    var closeBtn = document.getElementById('orbiCloseBtn');
                    if (closeBtn) closeBtn.click();
                    else orbiPopup.classList.remove('open');
                    return;
                }

                var path = ((global.location && global.location.pathname) || '').toLowerCase();
                var isRootScreen = path === '/' || path.endsWith('/index.html') || path.endsWith('/dashboard.html');
                if (!isRootScreen && info && info.canGoBack && global.history.length > 1) {
                    global.history.back();
                    return;
                }

                var now = Date.now();
                if (now - lastBackTs < 2000) {
                    if (typeof AppPlugin.exitApp === 'function') AppPlugin.exitApp();
                } else {
                    lastBackTs = now;
                    if (global.Toast && typeof global.Toast.info === 'function') {
                        global.Toast.info('Press back again to exit OrbiNMS');
                    }
                }
            } catch (_) {
                if (info && info.canGoBack) global.history.back();
            }
        });

        AppPlugin.addListener('appUrlOpen', function (ev) {
            if (!ev || !ev.url) return;
            try {
                var clean = String(ev.url).replace(/^orbinms:\/\//i, '').replace(/^\/+/, '');
                if (!clean) return;
                var parts = clean.split('?');
                var pageName = parts[0].endsWith('.html') ? parts[0] : (parts[0] + '.html');
                routeDeepLinkTarget(pageName, '');
            } catch (_) { }
        });

        var wasBackgrounded = false;
        AppPlugin.addListener('appStateChange', function (st) {
            if (!st) return;
            if (!st.isActive) {
                wasBackgrounded = true;
            } else if (wasBackgrounded) {
                wasBackgrounded = false;
                if (OrbiBiometric.isEnabled() && global.auth && global.auth.isAuthenticated && global.auth.isAuthenticated()) {
                    OrbiBiometric.showLockOverlay();
                }
            }
        });
    }

    function installMobileServerSwitcherOnLogin() {
        if (!document.body || !document.body.classList.contains('login-body')) return;
        var allowSwitcher = isNativeCapacitor() || (global.location && global.location.search && global.location.search.indexOf('mobile_cfg=1') !== -1);
        if (!allowSwitcher || document.getElementById('orbiMobileServerPill')) return;

        var topbarRight = document.querySelector('.topbar-right');
        if (!topbarRight) return;

        var pill = document.createElement('button');
        pill.id = 'orbiMobileServerPill';
        pill.type = 'button';
        pill.className = 'theme-toggle-3d';
        pill.title = 'Configure OrbiNMS Server Endpoint';
        var curHost = getConfiguredServerUrl().replace(/^https?:\/\//i, '');
        pill.innerHTML = '<i class="bi bi-hdd-network" style="color:#a855f7;flex-shrink:0;"></i><span style="max-width:98px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;display:inline-block;">' + curHost + '</span>';
        pill.addEventListener('click', function () {
            var current = getConfiguredServerUrl();
            var next = global.prompt('Enter OrbiNMS Server URL (HTTPS recommended):', current);
            if (next && next.trim()) {
                var saved = setConfiguredServerUrl(next);
                pill.querySelector('span').textContent = saved.replace(/^https?:\/\//i, '');
                if (global.Toast && typeof global.Toast.success === 'function') {
                    global.Toast.success('Server updated to ' + saved);
                }
            }
        });
        topbarRight.insertBefore(pill, topbarRight.firstChild);
    }

    async function configureNativeChrome() {
        if (!isNativeCapacitor()) return;
        var StatusBar = getPlugin('StatusBar');
        if (StatusBar) {
            try {
                if (typeof StatusBar.setOverlaysWebView === 'function') {
                    await StatusBar.setOverlaysWebView({ overlay: false });
                }
                if (typeof StatusBar.setBackgroundColor === 'function') {
                    await StatusBar.setBackgroundColor({ color: '#05070e' });
                }
                if (typeof StatusBar.setStyle === 'function') {
                    await StatusBar.setStyle({ style: 'DARK' });
                }
            } catch (_) { }
        }
        var SplashScreen = getPlugin('SplashScreen');
        if (SplashScreen && typeof SplashScreen.hide === 'function') {
            setTimeout(function () {
                try { SplashScreen.hide(); } catch (_) { }
            }, 180);
        }
    }

    global.OrbiBiometric = OrbiBiometric;
    global.OrbiBarcodeScanner = OrbiBarcodeScanner;
    global.OrbiFieldGps = OrbiFieldGps;
    global.OrbiCapacitorBridge = {
        isNative: isNativeCapacitor,
        getServerUrl: getConfiguredServerUrl,
        setServerUrl: setConfiguredServerUrl,
        unregisterPush: unregisterPushToken,
        routeDeepLink: routeDeepLinkTarget
    };

    function attachBiometricQuickAction() {
        if (!isNativeCapacitor()) return;
        setTimeout(function () {
            var menu = document.getElementById('quickFabMenu');
            if (!menu || document.getElementById('orbiBioToggleItem')) return;
            var btn = document.createElement('button');
            btn.type = 'button';
            btn.id = 'orbiBioToggleItem';
            btn.className = 'quick-fab-item quick-fab-item-switch';
            btn.setAttribute('role', 'menuitem');
            function syncLabel() {
                var on = OrbiBiometric.isEnabled();
                btn.innerHTML = '<i class="bi ' + (on ? 'bi-fingerprint' : 'bi-shield-lock') + '"></i><span>Biometric Lock: ' + (on ? 'ON' : 'OFF') + '</span>';
            }
            syncLabel();
            btn.addEventListener('click', async function (e) {
                e.stopPropagation();
                var avail = await OrbiBiometric.isAvailable();
                if (!avail) {
                    if (global.Toast && global.Toast.warning) global.Toast.warning('Biometric hardware is not enrolled on this device.');
                    return;
                }
                var nextState = !OrbiBiometric.isEnabled();
                if (nextState) {
                    var ok = await OrbiBiometric.verify('Confirm fingerprint to enable Biometric Lock');
                    if (!ok) return;
                }
                OrbiBiometric.setEnabled(nextState);
                syncLabel();
                if (global.Toast && global.Toast.success) {
                    global.Toast.success('Biometric app lock ' + (nextState ? 'enabled' : 'disabled'));
                }
            });
            menu.insertBefore(btn, menu.lastElementChild || null);
        }, 450);
    }

    function onReady() {
        configureNativeChrome();
        installOfflineBanner();
        installAppLifecycleListeners();
        installMobileServerSwitcherOnLogin();
        OrbiBarcodeScanner.attachButtons();
        attachBiometricQuickAction();
        initPushNotifications();
        if (isNativeCapacitor() && OrbiBiometric.isEnabled() && global.auth && global.auth.isAuthenticated && global.auth.isAuthenticated()) {
            OrbiBiometric.showLockOverlay();
        }
    }

    if (typeof document !== 'undefined') {
        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', onReady);
        } else {
            onReady();
        }
    }
})(window);
