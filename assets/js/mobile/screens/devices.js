/* ==========================================================================
   OrbiNMS Mobile Screens - Devices (#/devices), Alerts (#/alerts), Downtime (#/downtime)
   ========================================================================== */
(function (global) {
    'use strict';
    const M = global.OrbiMobile = global.OrbiMobile || {};

    function deviceCardHtml(d) {
        const { esc, statusClass } = M.ui;
        const sc = statusClass(d.status);
        const stLabel = String(d.status || 'UNKNOWN').replace(/_/g, ' ');
        const stats = [`<span>Latency <strong>${d.latency_ms} ms</strong></span>`, `<span>CPU <strong>${d.cpu_usage}%</strong></span>`];
        if (d.total_onus > 0) stats.push(`<span>ONUs <strong>${d.online_onus}/${d.total_onus}</strong></span>`);
        if (d.active_alarms_count > 0) stats.push(`<span style="color:var(--err);">Alerts <strong>${d.active_alarms_count}</strong></span>`);
        return `
            <div class="m-status-card st-${sc}" data-dev-id="${d.id}">
                <div class="m-row">
                    <div class="m-card-title">${esc(d.name)}</div>
                    <span class="m-pill m-pill-${sc}">${esc(stLabel)}</span>
                </div>
                <div class="m-card-sub m-mono">${esc(d.ip_address)}${d.site ? ' · ' + esc(d.site) : ''}${d.vendor ? ' · ' + esc(d.vendor) : ''}</div>
                <div class="m-meta-strip">${stats.join('')}</div>
            </div>`;
    }

    async function renderDevices({ container, query }) {
        const filter = {
            category: query.category || '',
            status: query.status || '',
            q: query.q || '',
            page: 1,
            items: [],
            hasMore: false
        };

        const cats = [
            ['', 'All'], ['olt', 'OLT'], ['switch', 'Switch'], ['router', 'Router'],
            ['mikrotik', 'MikroTik'], ['firewall', 'Firewall'], ['wireless', 'Wireless'],
            ['power', 'Power'], ['server', 'Server']
        ];

        function openFilters() {
            M.ui.openFilterSheet({
                title: 'Filter Devices',
                sections: [
                    {
                        key: 'status', label: 'Status', value: filter.status,
                        options: [
                            { value: '', label: 'All' }, { value: 'ONLINE', label: 'Online' },
                            { value: 'OFFLINE', label: 'Offline' }, { value: 'DEGRADED', label: 'Degraded' }
                        ]
                    },
                    {
                        key: 'category', label: 'Category', value: filter.category,
                        options: cats.map(([v, l]) => ({ value: v, label: l }))
                    }
                ],
                onApply: (draft) => {
                    filter.status = draft.status;
                    filter.category = draft.category;
                    syncChips();
                    load(true);
                },
                onReset: () => {
                    filter.status = '';
                    filter.category = '';
                    syncChips();
                    load(true);
                }
            });
        }

        M.ui.setTopbar({
            title: 'Devices',
            actions: [
                { icon: 'bi-search', label: 'Global Search', onClick: () => M.router.navigate('/search') },
                { icon: 'bi-arrow-clockwise', label: 'Refresh', onClick: () => load(true) }
            ]
        });

        container.innerHTML = `
            <div class="m-screen">
                <div class="m-search-row">
                    <div class="m-search-wrap">
                        <i class="bi bi-search"></i>
                        <input id="mDevSearch" type="search" placeholder="Filter by name or IP..." value="${M.ui.esc(filter.q)}">
                    </div>
                    <button type="button" class="m-filter-btn ${filter.status ? 'is-active' : ''}" id="mDevFilterBtn" aria-label="Filter">
                        <i class="bi bi-sliders"></i>
                    </button>
                </div>
                <div class="m-chips" id="mDevCatChips">
                    ${cats.map(([v, l]) => `<button type="button" class="m-chip ${filter.category === v ? 'is-active' : ''}" data-cat="${v}">${l}</button>`).join('')}
                </div>
                <div id="mDevList">${M.ui.skelList(5)}</div>
                <button type="button" id="mDevMore" class="m-btn m-btn-sm m-btn-block m-hidden" style="margin-top:12px;">Load More</button>
            </div>
        `;

        const listEl = container.querySelector('#mDevList');
        const moreBtn = container.querySelector('#mDevMore');
        const filterBtn = container.querySelector('#mDevFilterBtn');

        function syncChips() {
            container.querySelectorAll('#mDevCatChips .m-chip').forEach((c) => {
                c.classList.toggle('is-active', c.dataset.cat === filter.category);
            });
            filterBtn.classList.toggle('is-active', Boolean(filter.status));
        }

        async function load(reset = true) {
            if (reset) {
                filter.page = 1;
                filter.items = [];
                listEl.innerHTML = M.ui.skelList(4);
            }
            const qs = new URLSearchParams({ page: String(filter.page), per_page: '20' });
            if (filter.category) qs.set('category', filter.category);
            if (filter.status) qs.set('status', filter.status);
            if (filter.q) qs.set('q', filter.q);
            try {
                const res = await M.api.get(`/api/mobile/devices?${qs.toString()}`);
                const chunk = res.devices || [];
                filter.items = reset ? chunk : filter.items.concat(chunk);
                filter.hasMore = Boolean(res.pagination && res.pagination.has_more);
                if (!filter.items.length) {
                    listEl.innerHTML = M.ui.empty('bi-hdd-network', 'No matching devices');
                } else {
                    listEl.innerHTML = `<div class="m-card-list">${filter.items.map(deviceCardHtml).join('')}</div>`;
                    listEl.querySelectorAll('[data-dev-id]').forEach((el) => {
                        el.addEventListener('click', () => {
                            const dev = filter.items.find((x) => x.id === Number(el.dataset.devId));
                            if (dev) M.router.navigate(M.ui.deviceDetailRoute(dev));
                        });
                    });
                }
                moreBtn.classList.toggle('m-hidden', !filter.hasMore);
            } catch (err) {
                listEl.innerHTML = M.ui.errorState(err.message);
                listEl.querySelector('#mRetryInlineBtn')?.addEventListener('click', () => load(true));
            }
        }

        let t = null;
        container.querySelector('#mDevSearch').addEventListener('input', (e) => {
            clearTimeout(t);
            t = setTimeout(() => { filter.q = e.target.value.trim(); load(true); }, 220);
        });
        container.querySelectorAll('#mDevCatChips .m-chip').forEach((ch) => {
            ch.addEventListener('click', () => {
                filter.category = ch.dataset.cat;
                syncChips();
                load(true);
            });
        });
        filterBtn.addEventListener('click', openFilters);
        moreBtn.addEventListener('click', () => { filter.page++; load(false); });
        load(true);
    }

    function openAlertSheet(a, onChanged) {
        const { esc, statusClass, timeAgo } = M.ui;
        const sc = statusClass(a.severity);
        M.ui.openSheet(`
            <div class="m-row" style="margin-bottom:8px;">
                <div style="font-size:16px;font-weight:700;">${esc(a.olt_name || a.source || 'Alert')}</div>
                <span class="m-pill m-pill-${sc}">${esc(String(a.severity || 'info').toUpperCase())}</span>
            </div>
            <div style="font-size:13.5px;color:var(--text-secondary);line-height:1.5;margin-bottom:14px;">${esc(a.message || a.alarm_type || '-')}</div>
            <div class="m-kv-grid" style="margin-bottom:14px;">
                <div class="m-kv"><div class="m-kv-k">Source</div><div class="m-kv-v">${esc(a.source || '-')}</div></div>
                <div class="m-kv"><div class="m-kv-k">Time</div><div class="m-kv-v m-mono" style="font-size:12px;">${esc(timeAgo(a.created_at))}</div></div>
            </div>
            <div style="display:flex;gap:8px;">
                ${a.olt_id ? `<button type="button" class="m-btn m-btn-sm" style="flex:1;" id="mAsOpenDev">Open Device</button>` : ''}
                ${a.is_acknowledged || a.is_resolved
                    ? `<button type="button" class="m-btn m-btn-sm" style="flex:1;" disabled>${a.is_resolved ? 'Resolved' : 'Acknowledged'}</button>`
                    : `<button type="button" class="m-btn m-btn-primary m-btn-sm" style="flex:1;" id="mAsAck">Acknowledge</button>`}
            </div>
        `, (body) => {
            body.querySelector('#mAsOpenDev')?.addEventListener('click', () => {
                M.ui.closeSheet();
                M.router.navigate(`#/olts/${a.olt_id}`);
            });
            body.querySelector('#mAsAck')?.addEventListener('click', async (e) => {
                e.target.disabled = true;
                try {
                    await M.api.post(`/api/mobile/alerts/${a.id}/ack`);
                    M.ui.toast('Alert acknowledged');
                    M.ui.closeSheet();
                    if (typeof onChanged === 'function') onChanged();
                } catch (err) {
                    M.ui.toast(err.message || 'Ack failed');
                    e.target.disabled = false;
                }
            });
        });
    }

    async function renderAlerts({ container, query }) {
        const filter = { severity: query.severity || '', resolved: false, page: 1, items: [], hasMore: false };
        M.ui.setTopbar({
            title: 'Alerts',
            actions: [
                { icon: 'bi-clock-history', label: 'Downtime', onClick: () => M.router.navigate('/downtime') },
                { icon: 'bi-arrow-clockwise', label: 'Refresh', onClick: () => load(true) }
            ]
        });

        container.innerHTML = `
            <div class="m-screen">
                <div class="m-row" style="margin-bottom:8px;">
                    <div class="m-chips" id="mAlertSev" style="padding-bottom:0;">
                        <button type="button" class="m-chip ${!filter.severity ? 'is-active' : ''}" data-sev="">All</button>
                        <button type="button" class="m-chip ${filter.severity === 'critical' ? 'is-active' : ''}" data-sev="critical">Critical</button>
                        <button type="button" class="m-chip ${filter.severity === 'warning' ? 'is-active' : ''}" data-sev="warning">Warning</button>
                    </div>
                    <label style="display:inline-flex;align-items:center;gap:6px;font-size:12.5px;color:var(--text-secondary);flex-shrink:0;">
                        <input type="checkbox" id="mAlertResChk">Resolved
                    </label>
                </div>
                <div id="mAlertList">${M.ui.skelList(4)}</div>
                <button type="button" id="mAlertMore" class="m-btn m-btn-sm m-btn-block m-hidden" style="margin-top:12px;">Load More</button>
            </div>
        `;

        const listEl = container.querySelector('#mAlertList');
        const moreBtn = container.querySelector('#mAlertMore');

        async function load(reset = true) {
            if (reset) { filter.page = 1; filter.items = []; listEl.innerHTML = M.ui.skelList(4); }
            const qs = new URLSearchParams({
                page: String(filter.page), per_page: '20',
                include_resolved: filter.resolved ? 'true' : 'false'
            });
            if (filter.severity) qs.set('severity', filter.severity);
            try {
                const res = await M.api.get(`/api/mobile/alerts?${qs.toString()}`);
                const chunk = res.alerts || [];
                filter.items = reset ? chunk : filter.items.concat(chunk);
                filter.hasMore = Boolean(res.pagination && res.pagination.has_more);
                if (!filter.resolved && !filter.severity) {
                    M.ui.updateAlertBadge((res.pagination && res.pagination.total) || 0);
                }
                if (!filter.items.length) {
                    listEl.innerHTML = M.ui.empty('bi-check-circle', 'No alerts found');
                } else {
                    const { esc, statusClass, timeAgo } = M.ui;
                    listEl.innerHTML = `<div class="m-card-list">${filter.items.map((a) => {
                        const sc = statusClass(a.severity);
                        return `<div class="m-status-card st-${sc}" data-aid="${a.id}">
                            <div class="m-row">
                                <div class="m-card-title">${esc(a.olt_name || a.source || 'Alert')}</div>
                                <span class="m-pill m-pill-${sc}">${esc(String(a.severity || 'info').toUpperCase())}</span>
                            </div>
                            <div class="m-card-body-text">${esc(a.message || a.alarm_type || '-')}</div>
                            <div class="m-meta-strip">
                                <span class="m-mono">${esc(timeAgo(a.created_at))}</span>
                                ${a.is_acknowledged ? '<span class="m-pill m-pill-ok">ACK</span>' : ''}
                                ${a.is_resolved ? '<span class="m-pill">Resolved</span>' : ''}
                            </div>
                        </div>`;
                    }).join('')}</div>`;
                    listEl.querySelectorAll('[data-aid]').forEach((el) => {
                        el.addEventListener('click', () => {
                            const a = filter.items.find((x) => x.id === Number(el.dataset.aid));
                            if (a) openAlertSheet(a, () => load(true));
                        });
                    });
                }
                moreBtn.classList.toggle('m-hidden', !filter.hasMore);
            } catch (err) {
                listEl.innerHTML = M.ui.errorState(err.message);
                listEl.querySelector('#mRetryInlineBtn')?.addEventListener('click', () => load(true));
            }
        }

        container.querySelectorAll('#mAlertSev .m-chip').forEach((ch) => {
            ch.addEventListener('click', () => {
                container.querySelectorAll('#mAlertSev .m-chip').forEach((x) => x.classList.remove('is-active'));
                ch.classList.add('is-active');
                filter.severity = ch.dataset.sev;
                load(true);
            });
        });
        container.querySelector('#mAlertResChk').addEventListener('change', (e) => {
            filter.resolved = e.target.checked;
            load(true);
        });
        moreBtn.addEventListener('click', () => { filter.page++; load(false); });
        load(true);
    }

    async function renderDowntime({ container }) {
        M.ui.setTopbar({ title: 'Downtime Logs', back: true, actions: [{ icon: 'bi-arrow-clockwise', label: 'Refresh', onClick: () => M.router.refresh() }] });
        container.innerHTML = `<div class="m-screen">${M.ui.skelList(4)}</div>`;
        try {
            const res = await M.api.get('/api/network/downtime?limit=40').catch(() => M.api.get('/api/mobile/alerts?include_resolved=true&per_page=30'));
            const rows = res.logs || res.downtime || res.incidents || res.alerts || [];
            if (!rows.length) {
                container.innerHTML = `<div class="m-screen">${M.ui.empty('bi-clock-history', 'No downtime events recorded')}</div>`;
                return;
            }
            const { esc, statusClass, fmtUptime, timeAgo } = M.ui;
            container.innerHTML = `<div class="m-screen"><div class="m-card-list">${rows.map((r) => {
                const st = r.status || (r.is_resolved ? 'RESOLVED' : 'OPEN');
                const sc = statusClass(st === 'OPEN' || st === 'DOWN' ? 'CRITICAL' : 'OK');
                return `<div class="m-status-card st-${sc}">
                    <div class="m-row">
                        <div class="m-card-title">${esc(r.device_name || r.olt_name || r.source || 'Incident')}</div>
                        <span class="m-pill m-pill-${sc}">${esc(st)}</span>
                    </div>
                    <div class="m-card-body-text">${esc(r.cause || r.description || r.message || '-')}</div>
                    <div class="m-meta-strip">
                        <span class="m-mono">${esc(timeAgo(r.started_at || r.created_at))}</span>
                        ${r.duration_seconds ? `<span>Duration <strong>${fmtUptime(r.duration_seconds)}</strong></span>` : ''}
                    </div>
                </div>`;
            }).join('')}</div></div>`;
        } catch (err) {
            container.innerHTML = `<div class="m-screen">${M.ui.errorState(err.message)}</div>`;
        }
    }

    M.screens = M.screens || {};
    M.screens.devices = { renderDevices, deviceCardHtml };
    M.screens.alerts = { renderAlerts, openAlertSheet };
    M.screens.downtime = { renderDowntime };
})(window);
