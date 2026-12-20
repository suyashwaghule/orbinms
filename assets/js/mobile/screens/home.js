/* ==========================================================================
   OrbiNMS Mobile Screens - Home Dashboard (#/home) & Global Search (#/search)
   ========================================================================== */
(function (global) {
    'use strict';
    const M = global.OrbiMobile = global.OrbiMobile || {};

    async function renderHome({ container }) {
        const { esc, setTopbar, ui } = { esc: M.ui.esc, setTopbar: M.ui.setTopbar, ui: M.ui };
        setTopbar({
            title: 'OrbiNMS',
            subtitle: M.store.state.user ? M.store.state.user.name || M.store.state.user.email : '',
            actions: [
                { icon: 'bi-search', label: 'Search', onClick: () => M.router.navigate('/search') },
                { icon: M.store.state.theme === 'dark' ? 'bi-sun' : 'bi-moon', label: 'Theme', onClick: () => {
                    const next = M.store.state.theme === 'dark' ? 'light' : 'dark';
                    try { localStorage.setItem(M.auth.KEYS.THEME, next); } catch (_) { }
                    ui.applyTheme(next);
                    renderHome({ container });
                } },
                { icon: 'bi-arrow-clockwise', label: 'Refresh', onClick: () => renderHome({ container }) }
            ]
        });

        const cached = M.store.cacheGet('bootstrap');
        container.innerHTML = `<div class="m-screen" id="mHomeRoot">${cached ? buildHomeHtml(cached) : ui.skelList(4)}</div>`;
        if (cached) bindHomeEvents(container.querySelector('#mHomeRoot'), cached);

        try {
            const data = await M.api.get('/api/mobile/bootstrap');
            M.store.cacheSet('bootstrap', data);
            M.store.set({ bootstrap: data, unreadAlerts: (data.fleet && data.fleet.active_alerts) || 0 });
            ui.updateAlertBadge((data.fleet && data.fleet.active_alerts) || 0);
            const root = container.querySelector('#mHomeRoot');
            if (root) {
                root.innerHTML = buildHomeHtml(data);
                bindHomeEvents(root, data);
            }
        } catch (err) {
            if (!cached) {
                const root = container.querySelector('#mHomeRoot');
                if (root) {
                    root.innerHTML = ui.errorState(err.message);
                    root.querySelector('#mRetryInlineBtn')?.addEventListener('click', () => renderHome({ container }));
                }
            }
        }
    }

    function buildHomeHtml(data) {
        const { esc, timeAgo, statusClass } = M.ui;
        const f = data.fleet || {};
        const total = Number(f.total_devices || 0);
        const online = Number(f.online_devices || 0);
        const pct = total > 0 ? Math.round((online / total) * 100) : 0;
        const circ = 2 * Math.PI * 30;
        const off = circ - (pct / 100) * circ;
        const ringColor = pct >= 95 ? 'var(--ok)' : (pct >= 80 ? 'var(--warn)' : 'var(--err)');
        const alerts = (data.recent_alerts || []).slice(0, 5);

        return `
            <div class="m-hero">
                <div class="m-ring">
                    <svg viewBox="0 0 74 74">
                        <circle cx="37" cy="37" r="30" fill="none" stroke="var(--bg-subtle)" stroke-width="6"></circle>
                        <circle cx="37" cy="37" r="30" fill="none" stroke="${ringColor}" stroke-width="6" stroke-linecap="round"
                            stroke-dasharray="${circ.toFixed(1)}" stroke-dashoffset="${off.toFixed(1)}"></circle>
                    </svg>
                    <div class="m-ring-label">${pct}%</div>
                </div>
                <div style="flex:1;min-width:0;">
                    <div class="m-sec-title" style="margin:0;">Fleet Availability</div>
                    <div style="font-size:20px;font-weight:700;margin:2px 0;" class="m-num">${online} / ${total} online</div>
                    <div class="m-muted" style="font-size:12.5px;">${f.active_alerts || 0} active alerts · ${f.critical_alerts || 0} critical</div>
                </div>
            </div>

            <div class="m-kpi-grid">
                <div class="m-kpi-tile" data-jump="#/devices?status=ONLINE">
                    <div class="m-kpi-label"><span>Online</span><span class="m-dot m-dot-ok"></span></div>
                    <div class="m-kpi-val">${online}</div>
                </div>
                <div class="m-kpi-tile" data-jump="#/devices?status=OFFLINE">
                    <div class="m-kpi-label"><span>Offline</span><span class="m-dot m-dot-err"></span></div>
                    <div class="m-kpi-val">${f.offline_devices || 0}</div>
                </div>
                <div class="m-kpi-tile" data-jump="#/devices?status=DEGRADED">
                    <div class="m-kpi-label"><span>Degraded</span><span class="m-dot m-dot-warn"></span></div>
                    <div class="m-kpi-val">${f.degraded_devices || 0}</div>
                </div>
                <div class="m-kpi-tile" data-jump="#/alerts?severity=critical">
                    <div class="m-kpi-label"><span>Critical</span><span class="m-dot m-dot-err"></span></div>
                    <div class="m-kpi-val">${f.critical_alerts || 0}</div>
                </div>
            </div>

            <div class="m-sec-head"><span class="m-sec-title">Modules</span></div>
            <div class="m-quick-grid">
                <button type="button" class="m-quick-tile" data-jump="#/olts"><i class="bi bi-hdd-network"></i><span>OLTs</span></button>
                <button type="button" class="m-quick-tile" data-jump="#/devices?category=switch"><i class="bi bi-hdd-stack"></i><span>Switches</span></button>
                <button type="button" class="m-quick-tile" data-jump="#/devices?category=router"><i class="bi bi-signpost-split"></i><span>Routers</span></button>
                <button type="button" class="m-quick-tile" data-jump="#/ipam"><i class="bi bi-diagram-3"></i><span>IPAM</span></button>
                <button type="button" class="m-quick-tile" data-jump="#/discovery"><i class="bi bi-radar"></i><span>Discovery</span></button>
                <button type="button" class="m-quick-tile" data-jump="#/services"><i class="bi bi-cpu"></i><span>Services</span></button>
                <button type="button" class="m-quick-tile" data-jump="#/workbench"><i class="bi bi-tools"></i><span>Workbench</span></button>
                <button type="button" class="m-quick-tile" data-jump="#/assistant"><i class="bi bi-chat-square-text"></i><span>Orbi AI</span></button>
            </div>

            <div class="m-sec-head">
                <span class="m-sec-title">Recent Alerts</span>
                <button type="button" class="m-text-btn" data-jump="#/alerts">View all</button>
            </div>
            <div class="m-card-list">
                ${alerts.length ? alerts.map((a) => {
                    const sc = statusClass(a.severity);
                    return `
                    <div class="m-status-card st-${sc}" data-alert-open="${a.id}">
                        <div class="m-row">
                            <div class="m-card-title">${esc(a.olt_name || a.source || 'Alert')}</div>
                            <span class="m-pill m-pill-${sc}">${esc(String(a.severity || 'info').toUpperCase())}</span>
                        </div>
                        <div class="m-card-body-text">${esc(a.message || a.alarm_type || '-')}</div>
                        <div class="m-card-sub m-mono" style="margin-top:6px;">${esc(timeAgo(a.created_at))}${a.is_acknowledged ? ' · ACK' : ''}</div>
                    </div>`;
                }).join('') : M.ui.empty('bi-check-circle', 'All clear — no active alerts')}
            </div>
        `;
    }

    function bindHomeEvents(root, data) {
        root.querySelectorAll('[data-jump]').forEach((el) => {
            el.addEventListener('click', () => M.router.navigate(el.dataset.jump));
        });
        root.querySelectorAll('[data-alert-open]').forEach((el) => {
            el.addEventListener('click', () => {
                const a = (data.recent_alerts || []).find((x) => x.id === Number(el.dataset.alertOpen));
                if (a && M.screens.alerts) M.screens.alerts.openAlertSheet(a, () => M.router.refresh());
            });
        });
    }

    async function renderSearch({ container, query }) {
        M.ui.setTopbar({ title: 'Search', back: true });
        const initQ = query.q || '';
        container.innerHTML = `
            <div class="m-screen">
                <div class="m-search-row">
                    <div class="m-search-wrap">
                        <i class="bi bi-search"></i>
                        <input id="mGsInput" type="search" placeholder="Device, IP, ONU serial, MAC, alert..." value="${M.ui.esc(initQ)}" autofocus>
                    </div>
                </div>
                <div id="mGsResults">${M.ui.empty('bi-search', 'Type at least 2 characters to search')}</div>
            </div>
        `;

        const inp = container.querySelector('#mGsInput');
        const out = container.querySelector('#mGsResults');
        let timer = null;

        async function run(q) {
            const val = q.trim();
            if (val.length < 2) {
                out.innerHTML = M.ui.empty('bi-search', 'Type at least 2 characters to search');
                return;
            }
            out.innerHTML = M.ui.skelList(3);
            try {
                const res = await M.api.get(`/api/mobile/search?q=${encodeURIComponent(val)}`);
                const devs = res.devices || [];
                const onus = res.onus || [];
                const alerts = res.alerts || [];
                if (!devs.length && !onus.length && !alerts.length) {
                    out.innerHTML = M.ui.empty('bi-inbox', `No matches for "${val}"`);
                    return;
                }
                const { esc, statusClass, rxClass, deviceDetailRoute } = M.ui;
                let html = '';
                if (devs.length) {
                    html += `<div class="m-sec-head"><span class="m-sec-title">Devices (${devs.length})</span></div><div class="m-card-list">`;
                    html += devs.map((d) => {
                        const sc = statusClass(d.status);
                        return `<div class="m-status-card st-${sc}" data-go="${deviceDetailRoute(d)}">
                            <div class="m-row"><div class="m-card-title">${esc(d.name)}</div><span class="m-pill m-pill-${sc}">${esc(d.status)}</span></div>
                            <div class="m-card-sub m-mono">${esc(d.ip_address)}${d.site ? ' · ' + esc(d.site) : ''}</div>
                        </div>`;
                    }).join('') + '</div>';
                }
                if (onus.length) {
                    html += `<div class="m-sec-head"><span class="m-sec-title">ONUs (${onus.length})</span></div><div class="m-card-list">`;
                    html += onus.map((o) => {
                        const sc = statusClass(o.status);
                        const rc = o.rx_power_dbm != null ? rxClass(o.rx_power_dbm) : '';
                        return `<div class="m-status-card st-${sc}" data-go="#/olts/${o.olt_id}/onu/${o.id}">
                            <div class="m-row"><div class="m-card-title">${esc(o.name)}</div>${o.rx_power_dbm != null ? `<span class="m-pill m-pill-${rc}">${o.rx_power_dbm} dBm</span>` : `<span class="m-pill m-pill-${sc}">${esc(o.status)}</span>`}</div>
                            <div class="m-card-sub m-mono">${esc(o.serial_number || '-')}</div>
                        </div>`;
                    }).join('') + '</div>';
                }
                if (alerts.length) {
                    html += `<div class="m-sec-head"><span class="m-sec-title">Alerts (${alerts.length})</span></div><div class="m-card-list">`;
                    html += alerts.map((a) => {
                        const sc = statusClass(a.severity);
                        return `<div class="m-status-card st-${sc}" data-go="#/olts/${a.olt_id}">
                            <div class="m-row"><div class="m-card-title">${esc(a.source || 'Alert')}</div><span class="m-pill m-pill-${sc}">${esc(String(a.severity).toUpperCase())}</span></div>
                            <div class="m-card-body-text">${esc(a.message)}</div>
                        </div>`;
                    }).join('') + '</div>';
                }
                out.innerHTML = html;
                out.querySelectorAll('[data-go]').forEach((el) => el.addEventListener('click', () => M.router.navigate(el.dataset.go)));
            } catch (e) {
                out.innerHTML = M.ui.errorState(e.message);
            }
        }

        inp.addEventListener('input', () => {
            clearTimeout(timer);
            timer = setTimeout(() => run(inp.value), 240);
        });
        if (initQ.length >= 2) run(initQ);
    }

    M.screens = M.screens || {};
    M.screens.home = { renderHome, renderSearch };
})(window);
