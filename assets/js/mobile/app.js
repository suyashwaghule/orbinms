/* ==========================================================================
   OrbiNMS Mobile SPA Entrypoint & Route Registration
   ========================================================================== */
(function (global) {
    'use strict';
    const M = global.OrbiMobile = global.OrbiMobile || {};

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

        // Capacitor Android hardware back button support
        try {
            const CapApp = global.Capacitor && global.Capacitor.Plugins && global.Capacitor.Plugins.App;
            if (CapApp && typeof CapApp.addListener === 'function') {
                CapApp.addListener('backButton', () => {
                    if (!M.router.back() && typeof CapApp.exitApp === 'function') {
                        CapApp.exitApp();
                    }
                });
            }
        } catch (_) { }
    }

    function init() {
        registerRoutes();
        bindChrome();
        M.auth.bootstrap();
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})(window);
