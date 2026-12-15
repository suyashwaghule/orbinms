/* ==========================================================================
   OrbiNMS Mobile Pull-to-Refresh Touch Gesture (Phase M1)
   - Zero external dependencies, zero emojis
   - Skips canvas/map/modal scroll zones cleanly
   ========================================================================== */
(function (global) {
    'use strict';

    const THRESHOLD_PX = 68;
    const MAX_PULL_PX = 104;

    function shouldSkipTarget(el) {
        if (!el || typeof el.closest !== 'function') return true;
        if (el.closest('#cyTopology, #puneGisMap, .leaflet-container, .modal, .orbi-popup-panel, .orbi-bottom-sheet, .table-responsive')) {
            return true;
        }
        // Respect any scrolled inner overflow container
        let cur = el;
        while (cur && cur !== document.body && cur !== document.documentElement) {
            if (cur.scrollTop > 2) return true;
            cur = cur.parentElement;
        }
        return false;
    }

    function initPullToRefresh() {
        if (typeof document === 'undefined' || document.getElementById('orbiPtrPill')) return;
        const p = ((global.location && global.location.pathname) || '').toLowerCase();
        if (!p.includes('/portals/')) return;

        const pill = document.createElement('div');
        pill.id = 'orbiPtrPill';
        pill.className = 'orbi-ptr-pill';
        pill.setAttribute('aria-hidden', 'true');
        pill.innerHTML = '<i class="bi bi-arrow-clockwise" id="orbiPtrIcon"></i><span id="orbiPtrText">Pull to sync</span>';
        document.body.appendChild(pill);

        const iconEl = document.getElementById('orbiPtrIcon');
        const textEl = document.getElementById('orbiPtrText');

        let tracking = false;
        let startY = 0;
        let pullDist = 0;
        let armed = false;

        document.addEventListener('touchstart', function (ev) {
            if (global.innerWidth > 991 || !ev.touches || ev.touches.length !== 1) return;
            if ((global.scrollY || document.documentElement.scrollTop || 0) > 2) return;
            if (shouldSkipTarget(ev.target)) return;
            tracking = true;
            startY = ev.touches[0].clientY;
            pullDist = 0;
            armed = false;
        }, { passive: true });

        document.addEventListener('touchmove', function (ev) {
            if (!tracking || !ev.touches || ev.touches.length !== 1) return;
            const dy = ev.touches[0].clientY - startY;
            if (dy <= 6) {
                pill.classList.remove('is-visible', 'is-armed');
                return;
            }
            if ((global.scrollY || document.documentElement.scrollTop || 0) > 2) {
                tracking = false;
                pill.classList.remove('is-visible', 'is-armed');
                return;
            }
            pullDist = Math.min(MAX_PULL_PX, dy * 0.52);
            pill.style.transform = 'translateX(-50%) translateY(' + Math.round(pullDist) + 'px)';
            pill.classList.add('is-visible');

            const nextArmed = pullDist >= THRESHOLD_PX;
            if (nextArmed !== armed) {
                armed = nextArmed;
                pill.classList.toggle('is-armed', armed);
                textEl.textContent = armed ? 'Release to refresh' : 'Pull to sync';
                if (armed && global.OrbiMobileUI && global.OrbiMobileUI.triggerHaptic) {
                    global.OrbiMobileUI.triggerHaptic('light');
                }
            }
        }, { passive: true });

        function finishTouch() {
            if (!tracking) return;
            tracking = false;
            if (!armed) {
                pill.style.transform = '';
                pill.classList.remove('is-visible', 'is-armed');
                return;
            }
            pill.classList.add('is-refreshing');
            textEl.textContent = 'Syncing...';
            iconEl.classList.add('orbi-spin');

            const done = function () {
                setTimeout(function () {
                    pill.style.transform = '';
                    pill.classList.remove('is-visible', 'is-armed', 'is-refreshing');
                    iconEl.classList.remove('orbi-spin');
                }, 420);
            };

            try {
                if (typeof global.OrbiRefreshPage === 'function') {
                    Promise.resolve(global.OrbiRefreshPage()).finally(done);
                    return;
                }
                const refreshBtn = document.querySelector('[onclick*="loadOverview"], [onclick*="loadAlerts"], [onclick*="refresh"]');
                if (refreshBtn && typeof refreshBtn.click === 'function') {
                    refreshBtn.click();
                    done();
                    return;
                }
            } catch (_) { }
            global.location.reload();
        }

        document.addEventListener('touchend', finishTouch, { passive: true });
        document.addEventListener('touchcancel', finishTouch, { passive: true });
    }

    if (typeof document !== 'undefined') {
        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', initPullToRefresh);
        } else {
            initPullToRefresh();
        }
    }
})(window);
