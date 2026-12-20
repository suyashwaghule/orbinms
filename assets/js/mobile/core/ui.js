/* ==========================================================================
   OrbiNMS Mobile - UI Kit (Toasts, Sheets, Confirm, Filters, Helpers)
   Zero Emojis. Bootstrap Icons only.
   ========================================================================== */
(function (global) {
    'use strict';
    const M = global.OrbiMobile = global.OrbiMobile || {};
    let toastTimer = null;
    let sheetOnClose = null;

    function esc(s) {
        return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    }

    function haptic(style = 'LIGHT') {
        try {
            if (global.Capacitor && global.Capacitor.Plugins && global.Capacitor.Plugins.Haptics) {
                global.Capacitor.Plugins.Haptics.impact({ style });
            }
        } catch (_) { }
    }

    function toast(msg, ms = 2300) {
        const el = document.getElementById('mToast');
        if (!el) return;
        el.textContent = msg;
        el.classList.remove('m-hidden');
        clearTimeout(toastTimer);
        toastTimer = setTimeout(() => el.classList.add('m-hidden'), ms);
    }

    async function copy(text, label = 'Copied') {
        const val = String(text ?? '');
        if (!val) return;
        try {
            await navigator.clipboard.writeText(val);
            toast(label);
            haptic('LIGHT');
        } catch (_) {
            const ta = document.createElement('textarea');
            ta.value = val;
            document.body.appendChild(ta);
            ta.select();
            document.execCommand('copy');
            ta.remove();
            toast(label);
        }
    }

    function share(title, text, url) {
        if (navigator.share) {
            navigator.share({ title, text, url }).catch(() => copy(`${text}${url ? ' ' + url : ''}`, 'Copied'));
        } else {
            copy(`${text}${url ? '\n' + url : ''}`, 'Copied to clipboard');
        }
    }

    function setOffline(show, text) {
        const bar = document.getElementById('mOfflineBar');
        if (!bar) return;
        bar.classList.toggle('m-hidden', !show);
        const t = document.getElementById('mOfflineText');
        if (t && text) t.textContent = text;
    }

    function isSheetOpen() {
        const s = document.getElementById('mSheet');
        return Boolean(s && !s.classList.contains('m-hidden'));
    }

    function openSheet(html, onReady, onClose) {
        const bd = document.getElementById('mSheetBackdrop');
        const sh = document.getElementById('mSheet');
        const body = document.getElementById('mSheetBody');
        if (!bd || !sh || !body) return;
        sheetOnClose = typeof onClose === 'function' ? onClose : null;
        body.innerHTML = html;
        bd.classList.remove('m-hidden');
        sh.classList.remove('m-hidden');
        haptic('LIGHT');
        if (typeof onReady === 'function') onReady(body);
    }

    function closeSheet() {
        const bd = document.getElementById('mSheetBackdrop');
        const sh = document.getElementById('mSheet');
        if (bd) bd.classList.add('m-hidden');
        if (sh) sh.classList.add('m-hidden');
        if (sheetOnClose) {
            const fn = sheetOnClose;
            sheetOnClose = null;
            fn();
        }
    }

    function confirmSheet({ title, message, confirmLabel = 'Confirm', danger = false }) {
        return new Promise((resolve) => {
            let done = false;
            const finish = (val) => {
                if (done) return;
                done = true;
                closeSheet();
                resolve(val);
            };
            openSheet(`
                <div style="font-size:16px;font-weight:700;margin-bottom:6px;">${esc(title)}</div>
                <div style="font-size:13.5px;color:var(--text-secondary);margin-bottom:18px;line-height:1.5;">${esc(message)}</div>
                <div style="display:flex;gap:10px;">
                    <button type="button" class="m-btn" style="flex:1;" id="mConfCancel">Cancel</button>
                    <button type="button" class="m-btn ${danger ? 'm-btn-danger' : 'm-btn-primary'}" style="flex:1;" id="mConfOk">${esc(confirmLabel)}</button>
                </div>
            `, (body) => {
                body.querySelector('#mConfCancel').addEventListener('click', () => finish(false));
                body.querySelector('#mConfOk').addEventListener('click', () => {
                    haptic('MEDIUM');
                    finish(true);
                });
            }, () => {
                if (!done) { done = true; resolve(false); }
            });
        });
    }

    function openFilterSheet({ title = 'Filters', sections = [], onApply, onReset }) {
        const draft = {};
        sections.forEach((sec) => { draft[sec.key] = sec.value || ''; });
        const html = `
            <div class="m-row" style="margin-bottom:12px;">
                <div style="font-size:16px;font-weight:700;">${esc(title)}</div>
                <button type="button" class="m-text-btn" id="mFsReset">Reset</button>
            </div>
            ${sections.map((sec) => `
                <div class="m-field">
                    <div class="m-label">${esc(sec.label)}</div>
                    <div class="m-chips" style="flex-wrap:wrap;overflow:visible;padding-bottom:0;" data-fs-key="${esc(sec.key)}">
                        ${sec.options.map((opt) => `
                            <button type="button" class="m-chip ${(draft[sec.key] === opt.value) ? 'is-active' : ''}" data-fs-val="${esc(opt.value)}">${esc(opt.label)}</button>
                        `).join('')}
                    </div>
                </div>
            `).join('')}
            <button type="button" class="m-btn m-btn-primary m-btn-block" id="mFsApply" style="margin-top:8px;">Apply Filters</button>
        `;
        openSheet(html, (body) => {
            body.querySelectorAll('[data-fs-key]').forEach((grp) => {
                const key = grp.dataset.fsKey;
                grp.querySelectorAll('[data-fs-val]').forEach((btn) => {
                    btn.addEventListener('click', () => {
                        grp.querySelectorAll('.m-chip').forEach((c) => c.classList.remove('is-active'));
                        btn.classList.add('is-active');
                        draft[key] = btn.dataset.fsVal;
                    });
                });
            });
            body.querySelector('#mFsReset').addEventListener('click', () => {
                closeSheet();
                if (typeof onReset === 'function') onReset();
            });
            body.querySelector('#mFsApply').addEventListener('click', () => {
                closeSheet();
                if (typeof onApply === 'function') onApply(draft);
            });
        });
    }

    function statusClass(status) {
        const s = String(status || '').toUpperCase();
        if (s === 'ONLINE' || s === 'UP' || s === 'OK' || s === 'ESTABLISHED' || s === 'FULL' || s === 'HEALTHY') return 'ok';
        if (s.includes('OFFLINE') || s.includes('DOWN') || s.includes('LOS') || s === 'CRITICAL' || s === 'FAILED' || s.includes('PING_UNAVAIL')) return 'err';
        if (s.includes('DEGRADED') || s.includes('WARN') || s === 'MAJOR' || s.includes('SNMP_UNAVAIL')) return 'warn';
        return 'info';
    }

    function rxClass(rxVal) {
        const n = parseFloat(rxVal);
        if (!isFinite(n) || n <= -45 || n >= 0) return '';
        if (n < -27 || n > -5) return 'err';
        if (n < -24 || n > -8) return 'warn';
        return 'ok';
    }

    function timeAgo(isoStr) {
        if (!isoStr) return '-';
        try {
            const d = new Date(isoStr);
            if (isNaN(d.getTime())) return String(isoStr).slice(0, 16);
            const diff = Math.floor((Date.now() - d.getTime()) / 1000);
            if (diff < 60) return `${Math.max(1, diff)}s ago`;
            if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
            if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
            return `${Math.floor(diff / 86400)}d ago`;
        } catch (_) {
            return String(isoStr);
        }
    }

    function fmtUptime(sec) {
        const s = Number(sec || 0);
        if (!isFinite(s) || s <= 0) return '-';
        const d = Math.floor(s / 86400);
        const h = Math.floor((s % 86400) / 3600);
        const m = Math.floor((s % 3600) / 60);
        if (d > 0) return `${d}d ${h}h`;
        if (h > 0) return `${h}h ${m}m`;
        return `${m}m`;
    }

    function skelList(n = 4) {
        return `<div class="m-card-list" aria-busy="true">${'<div class="m-skel"></div>'.repeat(n)}</div>`;
    }

    function skelHero() {
        return `<div class="m-skel m-skel-hero" aria-busy="true"></div>`;
    }

    function skelChart() {
        return `<div class="m-skel m-skel-chart" aria-busy="true"></div>`;
    }

    function skelBento(n = 4) {
        return `<div class="m-bento" aria-busy="true">${'<div class="m-skel m-skel-tile"></div>'.repeat(n)}</div>`;
    }

    function empty(icon, text, hint = '') {
        return `<div class="m-empty"><div class="m-empty-ico"><i class="bi ${esc(icon)}"></i></div><div class="m-empty-title">${esc(text)}</div>${hint ? `<div class="m-empty-hint">${esc(hint)}</div>` : ''}</div>`;
    }

    function errorState(msg, retryId = 'mRetryInlineBtn') {
        return `<div class="m-empty"><i class="bi bi-exclamation-circle" style="color:var(--err);"></i><div>${esc(msg || 'Could not load data')}</div><button type="button" class="m-btn m-btn-sm" id="${esc(retryId)}" style="margin-top:12px;">Retry</button></div>`;
    }

    function setTopbar({ title, subtitle = '', back = false, actions = [] }) {
        const titleEl = document.getElementById('mTopTitle');
        const subEl = document.getElementById('mTopSub');
        const backBtn = document.getElementById('mTopBack');
        const logo = document.getElementById('mTopLogo');
        const actWrap = document.getElementById('mTopActions');
        if (titleEl) titleEl.textContent = title || 'OrbiNMS';
        if (subEl) {
            subEl.textContent = subtitle || '';
            subEl.classList.toggle('m-hidden', !subtitle);
        }
        if (backBtn) backBtn.classList.toggle('m-hidden', !back);
        if (logo) logo.classList.toggle('m-hidden', back);
        if (actWrap) {
            actWrap.innerHTML = actions.map((a, idx) => `
                <button type="button" class="m-icon-btn" data-top-act="${idx}" aria-label="${esc(a.label || '')}" title="${esc(a.label || '')}">
                    <i class="bi ${esc(a.icon)}"></i>
                    ${a.dot ? '<span class="m-icon-dot"></span>' : ''}
                </button>
            `).join('');
            actWrap.querySelectorAll('[data-top-act]').forEach((btn) => {
                const idx = Number(btn.dataset.topAct);
                btn.addEventListener('click', () => {
                    haptic('LIGHT');
                    if (actions[idx] && typeof actions[idx].onClick === 'function') actions[idx].onClick();
                });
            });
        }
    }

    function setBottomNavActive(tabKey) {
        document.querySelectorAll('#mBottomNav .m-nav-item').forEach((btn) => {
            btn.classList.toggle('is-active', btn.dataset.nav === tabKey);
        });
    }

    function updateAlertBadge(count) {
        const el = document.getElementById('mNavAlertBadge');
        if (!el) return;
        const n = Number(count || 0);
        if (n > 0) {
            el.textContent = n > 99 ? '99+' : String(n);
            el.classList.remove('m-hidden');
        } else {
            el.classList.add('m-hidden');
        }
    }

    function applyTheme(theme) {
        const resolved = theme === 'system'
            ? (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')
            : (theme === 'light' ? 'light' : 'dark');
        document.documentElement.setAttribute('data-theme', resolved);
        const meta = document.querySelector('meta[name="theme-color"]');
        if (meta) meta.setAttribute('content', resolved === 'dark' ? '#0b0d12' : '#f3f4f7');
        try {
            if (global.Capacitor && global.Capacitor.Plugins && global.Capacitor.Plugins.StatusBar) {
                global.Capacitor.Plugins.StatusBar.setBackgroundColor({ color: resolved === 'dark' ? '#0b0d12' : '#f3f4f7' });
                global.Capacitor.Plugins.StatusBar.setStyle({ style: resolved === 'dark' ? 'DARK' : 'LIGHT' });
            }
        } catch (_) { }
        M.store.set({ theme: resolved });
    }

    function deviceDetailRoute(d) {
        const cat = String((d && (d.device_category || d.device_type)) || '').toLowerCase();
        const id = d && d.id;
        if (cat.includes('olt')) return `#/olts/${id}`;
        if (cat.includes('switch')) return `#/switches/${id}`;
        if (cat.includes('mikrotik') || cat.includes('ccr')) return `#/mikrotik/${id}`;
        if (cat.includes('router')) return `#/routers/${id}`;
        if (cat.includes('firewall')) return `#/firewalls/${id}`;
        if (cat.includes('wireless') || cat.includes('ap') || cat.includes('ptp')) return `#/wireless/${id}`;
        if (cat.includes('power') || cat.includes('ups')) return `#/power/${id}`;
        if (cat.includes('server')) return `#/servers/${id}`;
        return `#/devices/${id}`;
    }

    function deviceAvatarHtml(category) {
        const c = String(category || '').toLowerCase();
        let cls = 'm-avatar-rtr';
        let icon = 'bi-hdd-network';
        if (c.includes('olt') || c.includes('gpon') || c.includes('epon')) { cls = 'm-avatar-olt'; icon = 'bi-router'; }
        else if (c.includes('switch')) { cls = 'm-avatar-sw'; icon = 'bi-hdd-stack'; }
        else if (c.includes('firewall')) { cls = 'm-avatar-fw'; icon = 'bi-shield-check'; }
        else if (c.includes('wireless') || c.includes('ap') || c.includes('ptp')) { cls = 'm-avatar-wl'; icon = 'bi-wifi'; }
        else if (c.includes('power') || c.includes('ups')) { cls = 'm-avatar-pwr'; icon = 'bi-battery-charging'; }
        else if (c.includes('server')) { cls = 'm-avatar-srv'; icon = 'bi-server'; }
        else if (c.includes('mikrotik') || c.includes('router') || c.includes('ccr')) { cls = 'm-avatar-rtr'; icon = 'bi-signpost-split'; }
        return `<div class="m-avatar ${cls}"><i class="bi ${icon}"></i></div>`;
    }

    M.ui = {
        esc, haptic, toast, copy, share, setOffline,
        isSheetOpen, openSheet, closeSheet, confirmSheet, openFilterSheet,
        statusClass, rxClass, timeAgo, fmtUptime, skelList, skelHero, skelChart, skelBento, empty, errorState,
        setTopbar, setBottomNavActive, updateAlertBadge, applyTheme, deviceDetailRoute,
        deviceAvatarHtml
    };
})(window);
