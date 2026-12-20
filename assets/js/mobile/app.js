/* ==========================================================================
   OrbiNMS Mobile SPA Entrypoint & Phase 12 Native Features
   - Route registration & Android hardware back stack
   - Pull-to-refresh gesture (skipped on #/map)
   - Biometric auto-lock grace timer on resume
   - Push notification deep-link router (#/alerts, #/olts/:id)
   - Battery-friendly foreground alert badge sync (pauses in background)
   - Live OS Light/Dark theme listener when set to 'system'
   ========================================================================== */
(function (global) {
    'use strict';
    const M = global.OrbiMobile = global.OrbiMobile || {};
    let lastHiddenAt = 0;
    let badgeTimer = null;

    function registerRoutes() {
        M.router.register('/home', M.screens.home.renderHome, { nav: 'home' });
        M.router.register('/search', M.screens.home.renderSearch, { nav: 'home' });

        M.router.register('/devices', M.screens.devices.renderDevices, { nav: 'devices' });
        M.router.register('/devices/:id', M.screens.infra.renderDeviceDetail, { nav: 'devices' });

        M.router.register('/alerts', M.screens.alerts.renderAlerts, { nav: 'alerts' });
        M.router.register('/downtime', M.screens.downtime.renderDowntime, { nav: 'alerts' });

        M.router.register('/olts', M.screens.olt.renderOltFleet, { nav: 'devices' });
        M.router.register('/olts/:id', M.screens.olt.renderOltDetail, { nav: 'devices' });
        M.router.register('/olts/:id/onu/:onuId', M.screens.olt.renderOnuDetail, { nav: 'devices' });

        M.router.register('/switches/:id', M.screens.infra.renderDeviceDetail, { nav: 'devices' });
        M.router.register('/routers/:id', M.screens.infra.renderDeviceDetail, { nav: 'devices' });
        M.router.register('/mikrotik/:id', M.screens.infra.renderDeviceDetail, { nav: 'devices' });
        M.router.register('/firewalls/:id', M.screens.infra.renderDeviceDetail, { nav: 'devices' });
        M.router.register('/wireless/:id', M.screens.infra.renderDeviceDetail, { nav: 'devices' });
        M.router.register('/power/:id', M.screens.infra.renderDeviceDetail, { nav: 'devices' });
        M.router.register('/servers/:id', M.screens.infra.renderDeviceDetail, { nav: 'devices' });
        M.router.register('/leased-lines', M.screens.infra.renderLeasedLines, { nav: 'more' });

        M.router.register('/ipam', M.screens.tools.renderIpam, { nav: 'more' });
        M.router.register('/ipam/pool/:id', M.screens.tools.renderIpamPool, { nav: 'more' });
        M.router.register('/discovery', M.screens.tools.renderDiscovery, { nav: 'more' });
        M.router.register('/map', M.screens.tools.renderMap, { nav: 'map' });

        M.router.register('/more', M.screens.ops.renderMore, { nav: 'more' });
        M.router.register('/services', M.screens.ops.renderServices, { nav: 'more' });
        M.router.register('/notifications', M.screens.ops.renderNotifications, { nav: 'more' });
        M.router.register('/workbench', M.screens.ops.renderWorkbench, { nav: 'more' });
        M.router.register('/assistant', M.screens.ops.renderAssistant, { nav: 'more' });
        M.router.register('/settings', M.screens.ops.renderSettings, { nav: 'more' });
    }

    function installPullToRefresh() {
        const pill = document.createElement('div');
        pill.className = 'm-ptr';
        pill.innerHTML = '<i class="bi bi-arrow-down"></i><span>Pull to refresh</span>';
        document.body.appendChild(pill);

        let startY = 0;
        let pulling = false;
        let armed = false;

        document.addEventListener('touchstart', (e) => {
            if (!M.store.state.deviceToken) return;
            if (M.ui.isSheetOpen()) return;
            if ((location.hash || '').startsWith('#/map')) return;
            if (window.scrollY > 4) return;
            startY = e.touches[0].clientY;
            pulling = true;
            armed = false;
        }, { passive: true });

        document.addEventListener('touchmove', (e) => {
            if (!pulling) return;
            const dy = e.touches[0].clientY - startY;
            if (dy <= 10 || window.scrollY > 4) {
                pill.classList.remove('is-visible', 'is-armed');
                return;
            }
            const dist = Math.min(72, dy * 0.55);
            pill.style.transform = `translate(-50%, ${dist}px)`;
            pill.classList.add('is-visible');
            if (dist >= 46 && !armed) {
                armed = true;
                pill.classList.add('is-armed');
                pill.innerHTML = '<i class="bi bi-arrow-clockwise"></i><span>Release to refresh</span>';
                M.ui.haptic('LIGHT');
            } else if (dist < 46 && armed) {
                armed = false;
                pill.classList.remove('is-armed');
                pill.innerHTML = '<i class="bi bi-arrow-down"></i><span>Pull to refresh</span>';
            }
        }, { passive: true });

        document.addEventListener('touchend', () => {
            if (!pulling) return;
            pulling = false;
            pill.style.transform = 'translate(-50%, 0)';
            pill.classList.remove('is-visible', 'is-armed');
            if (armed) {
                armed = false;
                M.ui.haptic('MEDIUM');
                M.router.refresh();
                M.ui.toast('Refreshed', 1200);
            }
        }, { passive: true });
    }

    function checkBiometricOnResume() {
        try {
            if (!M.store.state.deviceToken) return;
            if (localStorage.getItem('orbinms_biometric_lock_v1') !== '1') return;
            const graceRaw = localStorage.getItem('orbi_bio_grace_v1') || 'immediate';
            const graceMs = graceRaw === 'immediate' ? 0 : (parseInt(graceRaw, 10) || 0) * 1000;
            if (lastHiddenAt > 0 && Date.now() - lastHiddenAt >= graceMs) {
                if (global.OrbiBiometric && typeof global.OrbiBiometric.showLockOverlay === 'function') {
                    global.OrbiBiometric.showLockOverlay();
                }
            }
        } catch (_) { }
    }

    async function syncAlertBadge() {
        if (document.hidden || !M.store.state.deviceToken || !navigator.onLine) return;
        try {
            const res = await M.api.get('/api/mobile/bootstrap');
            if (res && res.fleet) {
                M.ui.updateAlertBadge(res.fleet.active_alerts || 0);
            }
        } catch (_) { }
    }

    function startBadgePolling() {
        stopBadgePolling();
        badgeTimer = setInterval(syncAlertBadge, 60000);
    }

    function stopBadgePolling() {
        if (badgeTimer) { clearInterval(badgeTimer); badgeTimer = null; }
    }

    // Push notification deep-link router (keeps everything inside SPA — zero desktop HTML!)
    global.OrbiMobileDeepLink = function (target) {
        const raw = String(target || '').toLowerCase();
        if (!M.store.state.deviceToken) return;
        if (raw.includes('olt')) {
            const m = String(target).match(/id=(\d+)/);
            M.router.navigate(m ? `/olts/${m[1]}` : '/olts');
        } else if (raw.includes('alert')) {
            M.router.navigate('/alerts');
        } else if (raw.includes('downtime')) {
            M.router.navigate('/downtime');
        } else if (raw.includes('map') || raw.includes('gis')) {
            M.router.navigate('/map');
        } else {
            M.router.navigate('/home');
        }
    };

    function bindChrome() {
        document.getElementById('mTopBack')?.addEventListener('click', () => {
            M.ui.haptic('LIGHT');
            M.router.back();
        });
        document.getElementById('mSheetBackdrop')?.addEventListener('click', () => M.ui.closeSheet());
        document.getElementById('mOfflineRetry')?.addEventListener('click', () => {
            M.api.refreshAccess().then((ok) => { if (ok) M.router.refresh(); });
        });
        document.querySelectorAll('#mBottomNav .m-nav-item').forEach((btn) => {
            btn.addEventListener('click', () => {
                const nav = btn.dataset.nav;
                const map = { home: '/home', devices: '/devices', alerts: '/alerts', map: '/map', more: '/more' };
                const target = map[nav] || '/home';
                if (btn.classList.contains('is-active') && location.hash === '#' + target) {
                    window.scrollTo({ top: 0, behavior: 'smooth' });
                } else {
                    M.ui.haptic('LIGHT');
                    M.router.navigate(target);
                }
            });
        });

        window.addEventListener('online', () => { M.ui.setOffline(false); M.router.refresh(); });
        window.addEventListener('offline', () => M.ui.setOffline(true, 'Offline mode'));

        // Live OS theme follow when preference === 'system'
        if (window.matchMedia) {
            window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
                try {
                    if ((localStorage.getItem(M.auth.KEYS.THEME) || 'dark') === 'system') {
                        M.ui.applyTheme('system');
                    }
                } catch (_) { }
            });
        }

        // Pause background badge polling & apply biometric grace lock on resume
        document.addEventListener('visibilitychange', () => {
            if (document.hidden) {
                lastHiddenAt = Date.now();
                stopBadgePolling();
            } else {
                checkBiometricOnResume();
                startBadgePolling();
                syncAlertBadge();
            }
        });

        // Capacitor Android hardware back button & app state lifecycle
        try {
            const CapApp = global.Capacitor && global.Capacitor.Plugins && global.Capacitor.Plugins.App;
            if (CapApp && typeof CapApp.addListener === 'function') {
                CapApp.addListener('backButton', () => {
                    if (!M.router.back() && typeof CapApp.exitApp === 'function') {
                        CapApp.exitApp();
                    }
                });
                CapApp.addListener('appStateChange', (s) => {
                    if (!s.isActive) { lastHiddenAt = Date.now(); stopBadgePolling(); }
                    else { checkBiometricOnResume(); startBadgePolling(); }
                });
            }
        } catch (_) { }

        installPullToRefresh();
    }

    function init() {
        registerRoutes();
        bindChrome();
        M.auth.bootstrap();
        startBadgePolling();
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})(window);
