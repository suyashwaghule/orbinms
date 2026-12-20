/* ==========================================================================
   OrbiNMS Mobile Screens - Devices (#/devices), Alerts (#/alerts), Downtime (#/downtime)
   ========================================================================== */
(function (global) {
    'use strict';
    const M = global.OrbiMobile = global.OrbiMobile || {};

    function deviceCardHtml(d) {
        const { esc, statusClass, deviceAvatarHtml } = M.ui;
        const sc = statusClass(d.status);
        const stLabel = String(d.status || 'UNKNOWN').replace(/_/g, ' ');
        const lat = Number(d.latency_ms || 0);
        const latCls = lat <= 15 ? 'ok' : (lat <= 60 ? 'warn' : 'err');
        const cpu = Math.max(0, Math.min(100, Number(d.cpu_usage || 0)));
        const mem = Math.max(0, Math.min(100, Number(d.memory_usage || 0)));
        const cpuCol = cpu >= 85 ? 'var(--err)' : (cpu >= 65 ? 'var(--warn)' : 'var(--accent)');
        const memCol = mem >= 85 ? 'var(--err)' : (mem >= 70 ? 'var(--warn)' : 'var(--info)');
        const onuPct = d.total_onus > 0 ? Math.round((Number(d.online_onus || 0) / Number(d.total_onus)) * 100) : 0;

        return `
            <div class="m-bento-card" data-dev-id="${d.id}">
                <div class="m-row" style="align-items:flex-start;">
                    <div class="m-row-start" style="min-width:0;flex:1;">
                        ${deviceAvatarHtml(d.device_category || d.device_type)}
                        <div style="min-width:0;flex:1;">
                            <div class="m-card-title">${esc(d.name)}</div>
                            <div class="m-card-sub m-mono">${esc(d.ip_address)}${d.site ? ' · ' + esc(d.site) : ''}</div>
                        </div>
                    </div>
                    <span class="m-pill m-pill-${sc}">${esc(stLabel)}</span>
                </div>
                <div class="m-stat-strip" style="margin-top:10px;padding-top:8px;">
                    <div class="m-stat-cell">
                        <div class="m-stat-k">Latency</div>
                        <div class="m-stat-v" style="color:var(--${latCls});">${lat} ms</div>
                    </div>
                    <div class="m-stat-cell">
                        <div class="m-stat-k">CPU ${cpu}%</div>
                        <div class="m-bar" style="height:4px;margin-top:5px;"><span style="width:${cpu}%;background:${cpuCol};"></span></div>
                    </div>
                    <div class="m-stat-cell">
                        <div class="m-stat-k">RAM ${mem}%</div>
                        <div class="m-bar" style="height:4px;margin-top:5px;"><span style="width:${mem}%;background:${memCol};"></span></div>
                    </div>
                </div>
                ${(d.total_onus > 0 || d.active_alarms_count > 0 || d.vendor) ? `
                <div class="m-row" style="margin-top:8px;gap:8px;">
                    ${d.total_onus > 0 ? `<div style="flex:1;min-width:0;display:flex;align-items:center;gap:6px;"><span class="m-muted m-num" style="font-size:11px;white-space:nowrap;">ONUs ${d.online_onus}/${d.total_onus}</span><div class="m-bar" style="height:4px;flex:1;"><span style="width:${onuPct}%;background:var(--ok);"></span></div></div>` : `<span class="m-muted" style="font-size:11px;">${esc(d.vendor || d.device_type || '')}</span>`}
                    ${d.active_alarms_count > 0 ? `<span class="m-pill m-pill-err">${d.active_alarms_count} alert${d.active_alarms_count === 1 ? '' : 's'}</span>` : ''}
                </div>` : ''}
            </div>`;
    }

    async function renderDevices({ container, query }) {
        const filter = {
            category: query.category || '',
            status: query.status || '',
            vendor: query.vendor || '',
            site: query.site || '',
            hasAlerts: query.has_alerts === 'true',
            sort: query.sort || 'status',
            q: query.q || '',
            page: 1,
            total: 0,
            items: [],
            hasMore: false
        };
        let facets = { vendors: [], sites: [] };
        let inflightCtrl = null;

        const cats = [
            ['', 'All'], ['olt', 'OLT'], ['switch', 'Switch'], ['router', 'Router'],
            ['mikrotik', 'MikroTik'], ['firewall', 'Firewall'], ['wireless', 'Wireless'],
            ['power', 'Power/UPS'], ['server', 'Server']
        ];

        function activeFilterCount() {
            let n = 0;
            if (filter.status) n++;
            if (filter.vendor) n++;
            if (filter.site) n++;
            if (filter.hasAlerts) n++;
            if (filter.sort && filter.sort !== 'status') n++;
            return n;
        }

        function openFilters() {
            const sections = [
                {
                    key: 'status', label: 'Status', value: filter.status,
                    options: [
                        { value: '', label: 'All' }, { value: 'ONLINE', label: 'Online' },
                        { value: 'OFFLINE', label: 'Offline' }, { value: 'DEGRADED', label: 'Degraded' }
                    ]
                },
                {
                    key: 'sort', label: 'Sort By', value: filter.sort,
                    options: [
                        { value: 'status', label: 'Status' }, { value: 'name', label: 'Name' },
                        { value: 'latency', label: 'Latency' }, { value: 'cpu', label: 'CPU' },
                        { value: 'alerts', label: 'Alerts' }
                    ]
                },
                {
                    key: 'hasAlerts', label: 'Incidents', value: filter.hasAlerts ? 'true' : '',
                    options: [
                        { value: '', label: 'All Devices' }, { value: 'true', label: 'With Alerts Only' }
                    ]
                }
            ];
            if (facets.vendors.length) {
                sections.push({
                    key: 'vendor', label: 'Vendor', value: filter.vendor,
                    options: [{ value: '', label: 'All' }].concat(facets.vendors.map((v) => ({ value: v, label: v })))
                });
            }
            if (facets.sites.length) {
                sections.push({
                    key: 'site', label: 'Site', value: filter.site,
                    options: [{ value: '', label: 'All' }].concat(facets.sites.map((s) => ({ value: s, label: s })))
                });
            }

            M.ui.openFilterSheet({
                title: 'Filter & Sort',
                sections,
                onApply: (draft) => {
                    filter.status = draft.status || '';
                    filter.sort = draft.sort || 'status';
                    filter.hasAlerts = draft.hasAlerts === 'true';
                    filter.vendor = draft.vendor || '';
                    filter.site = draft.site || '';
                    syncChrome();
                    load(true);
                },
                onReset: () => {
                    filter.status = '';
                    filter.vendor = '';
                    filter.site = '';
                    filter.hasAlerts = false;
                    filter.sort = 'status';
                    syncChrome();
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
                <div id="mDevFleetStrip" class="m-bento-3" style="margin-bottom:10px;"></div>
                <div class="m-search-row">
                    <div class="m-search-wrap">
                        <i class="bi bi-search"></i>
                        <input id="mDevSearch" type="search" placeholder="Name, IP, vendor, site..." value="${M.ui.esc(filter.q)}">
                    </div>
                    <button type="button" class="m-filter-btn" id="mDevFilterBtn" aria-label="Filter">
                        <i class="bi bi-sliders"></i>
                        <span id="mDevFilterCount" class="m-hidden" style="font-size:11px;font-weight:700;"></span>
                    </button>
                </div>
                <div class="m-chips" id="mDevCatChips">
                    ${cats.map(([v, l]) => `<button type="button" class="m-chip ${filter.category === v ? 'is-active' : ''}" data-cat="${v}">${l}</button>`).join('')}
                </div>
                <div id="mDevActiveBar" class="m-hidden" style="margin-bottom:8px;"></div>
                <div id="mDevSummary" class="m-muted m-num" style="font-size:11.5px;margin:0 2px 8px;"></div>
                <div id="mDevList">${M.ui.skelList(5)}</div>
                <button type="button" id="mDevMore" class="m-btn m-btn-sm m-btn-block m-hidden" style="margin-top:12px;">Load More</button>
            </div>
        `;

        const listEl = container.querySelector('#mDevList');
        const moreBtn = container.querySelector('#mDevMore');
        const filterBtn = container.querySelector('#mDevFilterBtn');
        const filterCnt = container.querySelector('#mDevFilterCount');
        const activeBar = container.querySelector('#mDevActiveBar');
        const summaryEl = container.querySelector('#mDevSummary');
        const fleetStrip = container.querySelector('#mDevFleetStrip');

        const cachedBoot = M.store.cacheGet('bootstrap');
        if (fleetStrip && cachedBoot && cachedBoot.fleet) {
            const bf = cachedBoot.fleet;
            fleetStrip.innerHTML = `
                <div class="m-bento-card" data-fs-st="" style="padding:10px;text-align:center;">
                    <div class="m-kpi-label" style="justify-content:center;">Total</div>
                    <div class="m-num" style="font-size:18px;font-weight:800;">${bf.total_devices || 0}</div>
                </div>
                <div class="m-bento-card" data-fs-st="ONLINE" style="padding:10px;text-align:center;">
                    <div class="m-kpi-label" style="justify-content:center;color:var(--ok);">Online</div>
                    <div class="m-num" style="font-size:18px;font-weight:800;color:var(--ok);">${bf.online_devices || 0}</div>
                </div>
                <div class="m-bento-card" data-fs-st="OFFLINE" style="padding:10px;text-align:center;">
                    <div class="m-kpi-label" style="justify-content:center;color:var(--err);">Offline</div>
                    <div class="m-num" style="font-size:18px;font-weight:800;color:${(bf.offline_devices || 0) > 0 ? 'var(--err)' : 'var(--text-primary)'};">${bf.offline_devices || 0}</div>
                </div>`;
            fleetStrip.querySelectorAll('[data-fs-st]').forEach((t) => t.addEventListener('click', () => {
                filter.status = t.dataset.fsSt;
                syncChrome();
                load(true);
            }));
        }

        function syncChrome() {
            container.querySelectorAll('#mDevCatChips .m-chip').forEach((c) => {
                c.classList.toggle('is-active', c.dataset.cat === filter.category);
            });
            const cnt = activeFilterCount();
            filterBtn.classList.toggle('is-active', cnt > 0);
            filterCnt.textContent = cnt > 0 ? String(cnt) : '';
            filterCnt.classList.toggle('m-hidden', cnt === 0);

            const pills = [];
            if (filter.status) pills.push(['status', filter.status]);
            if (filter.vendor) pills.push(['vendor', filter.vendor]);
            if (filter.site) pills.push(['site', filter.site]);
            if (filter.hasAlerts) pills.push(['hasAlerts', 'Alerts only']);
            if (filter.sort && filter.sort !== 'status') pills.push(['sort', `Sort: ${filter.sort}`]);

            if (!pills.length) {
                activeBar.classList.add('m-hidden');
                activeBar.innerHTML = '';
            } else {
                activeBar.classList.remove('m-hidden');
                activeBar.innerHTML = `<div class="m-chips" style="padding-bottom:0;">
                    ${pills.map(([k, lbl]) => `<button type="button" class="m-chip is-active" data-rm="${k}">${M.ui.esc(lbl)} &times;</button>`).join('')}
                    <button type="button" class="m-text-btn" id="mDevClearAll" style="padding:0 6px;flex-shrink:0;">Clear</button>
                </div>`;
                activeBar.querySelectorAll('[data-rm]').forEach((b) => b.addEventListener('click', () => {
                    const k = b.dataset.rm;
                    if (k === 'hasAlerts') filter.hasAlerts = false;
                    else if (k === 'sort') filter.sort = 'status';
                    else filter[k] = '';
                    syncChrome();
                    load(true);
                }));
                activeBar.querySelector('#mDevClearAll')?.addEventListener('click', () => {
                    filter.status = ''; filter.vendor = ''; filter.site = ''; filter.hasAlerts = false; filter.sort = 'status';
                    syncChrome();
                    load(true);
                });
            }
        }

        async function load(reset = true) {
            if (inflightCtrl) { try { inflightCtrl.abort(); } catch (_) { } inflightCtrl = null; }
            if (reset) {
                filter.page = 1;
                filter.items = [];
                listEl.innerHTML = M.ui.skelList(4);
            }
            const qs = new URLSearchParams({ page: String(filter.page), per_page: '20' });
            if (filter.category) qs.set('category', filter.category);
            if (filter.status) qs.set('status', filter.status);
            if (filter.vendor) qs.set('vendor', filter.vendor);
            if (filter.site) qs.set('site', filter.site);
            if (filter.hasAlerts) qs.set('has_alerts', 'true');
            if (filter.sort && filter.sort !== 'status') qs.set('sort', filter.sort);
            if (filter.q) qs.set('q', filter.q);

            inflightCtrl = new AbortController();
            const isDefaultFirst = reset && !filter.category && !filter.status && !filter.vendor && !filter.site && !filter.hasAlerts && filter.sort === 'status' && !filter.q;
            const cachedDevs = isDefaultFirst ? M.store.cacheGet('devices_default') : null;
            if (cachedDevs && cachedDevs.devices && cachedDevs.devices.length) {
                if (cachedDevs.facets) facets = cachedDevs.facets;
                filter.items = cachedDevs.devices;
                summaryEl.textContent = `Cached · ${cachedDevs.devices.length} devices`;
                listEl.innerHTML = `<div class="m-card-list">${filter.items.map(deviceCardHtml).join('')}</div>`;
                listEl.querySelectorAll('[data-dev-id]').forEach((el) => el.addEventListener('click', () => {
                    const dev = filter.items.find((x) => x.id === Number(el.dataset.devId));
                    if (dev) M.router.navigate(M.ui.deviceDetailRoute(dev));
                }));
            }
            try {
                const res = await M.api.get(`/api/mobile/devices?${qs.toString()}`, { signal: inflightCtrl.signal });
                if (isDefaultFirst) M.store.cacheSet('devices_default', res);
                if (res.facets) facets = res.facets;
                const chunk = res.devices || [];
                filter.items = reset ? chunk : filter.items.concat(chunk);
                filter.total = Number((res.pagination && res.pagination.total) || filter.items.length);
                filter.hasMore = Boolean(res.pagination && res.pagination.has_more);
                summaryEl.textContent = filter.total ? `Showing ${filter.items.length} of ${filter.total} devices` : '';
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
                if (err && err.name === 'AbortError') return;
                summaryEl.textContent = '';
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
                syncChrome();
                load(true);
            });
        });
        filterBtn.addEventListener('click', openFilters);
        moreBtn.addEventListener('click', () => { filter.page++; load(false); });
        syncChrome();
        load(true);
    }

    function openAlertSheet(a, onChanged) {
        const { esc, statusClass, timeAgo } = M.ui;
        const sc = statusClass(a.severity);
        const shareText = `[${String(a.severity || 'INFO').toUpperCase()}] ${a.olt_name || a.source || 'Alert'}\n${a.message || a.alarm_type || ''}\nSource: ${a.source || '-'}`;
        M.ui.openSheet(`
            <div class="m-row" style="margin-bottom:8px;">
                <div style="font-size:16px;font-weight:700;">${esc(a.olt_name || a.source || 'Alert')}</div>
                <span class="m-pill m-pill-${sc}">${esc(String(a.severity || 'info').toUpperCase())}</span>
            </div>
            <div style="font-size:13.5px;color:var(--text-secondary);line-height:1.5;margin-bottom:14px;">${esc(a.message || a.alarm_type || '-')}</div>
            <div class="m-kv-grid" style="margin-bottom:14px;">
                <div class="m-kv"><div class="m-kv-k">Source</div><div class="m-kv-v">${esc(a.source || '-')}</div></div>
                <div class="m-kv"><div class="m-kv-k">Age</div><div class="m-kv-v m-mono" style="font-size:12px;">${esc(timeAgo(a.created_at))}</div></div>
            </div>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
                <button type="button" class="m-btn m-btn-sm" id="mAsShare" aria-label="Share"><i class="bi bi-share"></i></button>
                ${a.olt_id ? `<button type="button" class="m-btn m-btn-sm" style="flex:1;" id="mAsOpenDev">Open Device</button>` : ''}
                ${a.is_acknowledged || a.is_resolved
                    ? `<button type="button" class="m-btn m-btn-sm" style="flex:1;" disabled>${a.is_resolved ? 'Resolved' : 'Acknowledged'}</button>`
                    : `<button type="button" class="m-btn m-btn-primary m-btn-sm" style="flex:1;" id="mAsAck">Acknowledge</button>`}
            </div>
        `, (body) => {
            body.querySelector('#mAsShare')?.addEventListener('click', () => M.ui.share('OrbiNMS Alert', shareText));
            body.querySelector('#mAsOpenDev')?.addEventListener('click', () => {
                M.ui.closeSheet();
                M.router.navigate(`#/olts/${a.olt_id}`);
            });
            body.querySelector('#mAsAck')?.addEventListener('click', async (e) => {
                e.target.disabled = true;
                try {
                    await M.api.post(`/api/mobile/alerts/${a.id}/ack`);
                    M.ui.haptic('MEDIUM');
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

    function dateGroupLabel(isoStr) {
        if (!isoStr) return 'Earlier';
        const d = new Date(isoStr);
        if (isNaN(d.getTime())) return 'Earlier';
        const today = new Date();
        today.setHours(0, 0, 0, 0);
        const target = new Date(d);
        target.setHours(0, 0, 0, 0);
        const diffDays = Math.round((today - target) / 86400000);
        if (diffDays === 0) return 'Today';
        if (diffDays === 1) return 'Yesterday';
        return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: target.getFullYear() !== today.getFullYear() ? 'numeric' : undefined });
    }

    async function renderAlerts({ container, query }) {
        const filter = { severity: query.severity || '', ackState: '', resolved: false, q: '', page: 1, items: [], hasMore: false };
        let selectMode = false;
        const selectedIds = new Set();

        function updateHeader() {
            M.ui.setTopbar({
                title: selectMode ? `${selectedIds.size} selected` : 'Alerts',
                actions: [
                    { icon: selectMode ? 'bi-x-lg' : 'bi-check2-square', label: selectMode ? 'Cancel Select' : 'Select', onClick: () => {
                        selectMode = !selectMode;
                        if (!selectMode) selectedIds.clear();
                        updateHeader();
                        paint();
                    } },
                    { icon: 'bi-clock-history', label: 'Downtime', onClick: () => M.router.navigate('/downtime') },
                    { icon: 'bi-arrow-clockwise', label: 'Refresh', onClick: () => load(true) }
                ]
            });
        }

        updateHeader();

        container.innerHTML = `
            <div class="m-screen">
                <div class="m-kpi-grid" style="grid-template-columns:repeat(3,minmax(0,1fr));margin-bottom:10px;" id="mAlertSummaryStrip">
                    <div class="m-kpi-tile" data-sum-sev="critical" style="padding:10px;">
                        <div class="m-kpi-label"><span>Critical</span><span class="m-dot m-dot-err"></span></div>
                        <div class="m-kpi-val" id="mAlCritCnt" style="font-size:18px;">0</div>
                    </div>
                    <div class="m-kpi-tile" data-sum-sev="warning" style="padding:10px;">
                        <div class="m-kpi-label"><span>Warning</span><span class="m-dot m-dot-warn"></span></div>
                        <div class="m-kpi-val" id="mAlWarnCnt" style="font-size:18px;">0</div>
                    </div>
                    <div class="m-kpi-tile" data-sum-ack="unack" style="padding:10px;">
                        <div class="m-kpi-label"><span>Unacked</span><span class="m-dot m-dot-accent"></span></div>
                        <div class="m-kpi-val" id="mAlUnackCnt" style="font-size:18px;">0</div>
                    </div>
                </div>
                <div class="m-chart-card" id="mAlertChartCard" style="margin-bottom:10px;">
                    <div class="m-chart-head">
                        <div>
                            <div class="m-chart-title">Alert Analytics</div>
                            <div class="m-chart-sub">Severity mix &amp; 24h event activity</div>
                        </div>
                        <button type="button" class="m-text-btn" id="mAlertChartToggle">Hide</button>
                    </div>
                    <div id="mAlertChartBody" class="m-row" style="gap:10px;align-items:center;">
                        <div style="width:94px;height:94px;flex-shrink:0;position:relative;">
                            <canvas id="mAlertSevDonut"></canvas>
                        </div>
                        <div style="flex:1;min-width:0;height:94px;position:relative;">
                            <canvas id="mAlertSpikeBars"></canvas>
                        </div>
                    </div>
                </div>
                <div class="m-search-row">
                    <div class="m-search-wrap"><i class="bi bi-search"></i><input id="mAlertSearch" type="search" placeholder="Filter alerts by device or message..."></div>
                </div>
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
                <div id="mBulkAckBar" class="m-chat-bar m-hidden" style="justify-content:space-between;align-items:center;">
                    <button type="button" class="m-btn m-btn-sm" id="mBulkSelAll">Select All</button>
                    <button type="button" class="m-btn m-btn-primary m-btn-sm" id="mBulkAckGo">Acknowledge (0)</button>
                </div>
            </div>
        `;

        const listEl = container.querySelector('#mAlertList');
        const moreBtn = container.querySelector('#mAlertMore');
        const bulkBar = container.querySelector('#mBulkAckBar');
        const bulkGoBtn = container.querySelector('#mBulkAckGo');

        container.querySelector('#mAlertChartToggle')?.addEventListener('click', (e) => {
            const b = container.querySelector('#mAlertChartBody');
            const hidden = b.classList.toggle('m-hidden');
            e.target.textContent = hidden ? 'Show' : 'Hide';
        });

        async function loadAlertAnalytics() {
            try {
                const an = await M.api.get('/api/mobile/analytics/home');
                const sev = an.severity_counts || {};
                const dCv = container.querySelector('#mAlertSevDonut');
                const bCv = container.querySelector('#mAlertSpikeBars');
                const p = M.charts.palette();
                if (dCv) {
                    const c = Number(sev.critical || 0);
                    const w = Number(sev.warning || 0) + Number(sev.major || 0) + Number(sev.minor || 0);
                    const i = Number(sev.info || 0);
                    M.charts.donut(dCv, ['Critical', 'Warning', 'Info'], [c, w, i], [p.err, p.warn, p.info]);
                }
                if (bCv && an.alert_spikes_24h) {
                    M.charts.barChart(bCv, an.alert_spikes_24h.labels || [], [{
                        label: 'Alerts', data: an.alert_spikes_24h.counts || [], color: p.accent
                    }], { legend: false, xTicks: 4 });
                }
            } catch (_) { }
        }
        loadAlertAnalytics();

        function syncCounts() {
            const crit = filter.items.filter((a) => String(a.severity).toLowerCase() === 'critical').length;
            const warn = filter.items.filter((a) => ['warning', 'major', 'minor'].includes(String(a.severity).toLowerCase())).length;
            const unack = filter.items.filter((a) => !a.is_acknowledged && !a.is_resolved).length;
            container.querySelector('#mAlCritCnt').textContent = String(crit);
            container.querySelector('#mAlWarnCnt').textContent = String(warn);
            container.querySelector('#mAlUnackCnt').textContent = String(unack);
        }

        function paint() {
            syncCounts();
            bulkBar.classList.toggle('m-hidden', !selectMode);
            bulkGoBtn.textContent = `Acknowledge (${selectedIds.size})`;
            bulkGoBtn.disabled = selectedIds.size === 0;

            const q = filter.q.toLowerCase();
            const visible = filter.items.filter((a) => {
                if (filter.ackState === 'unack' && (a.is_acknowledged || a.is_resolved)) return false;
                if (q && !`${a.olt_name || ''} ${a.source || ''} ${a.message || ''} ${a.alarm_type || ''}`.toLowerCase().includes(q)) return false;
                return true;
            });

            if (!visible.length) {
                listEl.innerHTML = M.ui.empty('bi-check-circle', 'No alerts found');
                return;
            }
            const { esc, statusClass, timeAgo } = M.ui;
            listEl.innerHTML = `<div class="m-card-list" style="${selectMode ? 'padding-bottom:60px;' : ''}">${visible.map((a) => {
                const sc = statusClass(a.severity);
                const canAck = !a.is_acknowledged && !a.is_resolved;
                const checked = selectedIds.has(a.id);
                return `<div class="m-status-card st-${sc}" data-aid="${a.id}">
                    <div class="m-row">
                        <div class="m-row-start" style="flex:1;">
                            ${selectMode && canAck ? `<input type="checkbox" ${checked ? 'checked' : ''} data-sel-id="${a.id}" style="width:18px;height:18px;accent-color:var(--accent);flex-shrink:0;">` : ''}
                            <div class="m-card-title">${esc(a.olt_name || a.source || 'Alert')}</div>
                        </div>
                        <span class="m-pill m-pill-${sc}">${esc(String(a.severity || 'info').toUpperCase())}</span>
                    </div>
                    <div class="m-card-body-text">${esc(a.message || a.alarm_type || '-')}</div>
                    <div class="m-row" style="margin-top:8px;">
                        <span class="m-muted m-mono" style="font-size:11.5px;">${esc(timeAgo(a.created_at))}${a.is_resolved ? ' · Resolved' : ''}</span>
                        ${a.is_acknowledged
                            ? '<span class="m-pill m-pill-ok">ACK</span>'
                            : (!selectMode && canAck
                                ? `<button type="button" class="m-btn m-btn-sm" style="min-height:28px;padding:0 10px;font-size:11.5px;" data-inline-ack="${a.id}">Ack</button>`
                                : '')}
                    </div>
                </div>`;
            }).join('')}</div>`;

            listEl.querySelectorAll('[data-inline-ack]').forEach((btn) => {
                btn.addEventListener('click', async (e) => {
                    e.stopPropagation();
                    btn.disabled = true;
                    try {
                        await M.api.post(`/api/mobile/alerts/${btn.dataset.inlineAck}/ack`);
                        M.ui.haptic('MEDIUM');
                        M.ui.toast('Alert acknowledged');
                        load(true);
                    } catch (err) {
                        M.ui.toast(err.message || 'Ack failed');
                        btn.disabled = false;
                    }
                });
            });
            listEl.querySelectorAll('[data-aid]').forEach((el) => {
                el.addEventListener('click', () => {
                    const id = Number(el.dataset.aid);
                    const a = filter.items.find((x) => x.id === id);
                    if (!a) return;
                    if (selectMode && !a.is_acknowledged && !a.is_resolved) {
                        if (selectedIds.has(id)) selectedIds.delete(id); else selectedIds.add(id);
                        updateHeader();
                        paint();
                        return;
                    }
                    openAlertSheet(a, () => load(true));
                });
            });
        }

        async function load(reset = true) {
            if (reset) { filter.page = 1; filter.items = []; selectedIds.clear(); listEl.innerHTML = M.ui.skelList(4); }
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
                paint();
                moreBtn.classList.toggle('m-hidden', !filter.hasMore);
            } catch (err) {
                listEl.innerHTML = M.ui.errorState(err.message);
                listEl.querySelector('#mRetryInlineBtn')?.addEventListener('click', () => load(true));
            }
        }

        container.querySelector('#mAlertSearch').addEventListener('input', (e) => { filter.q = e.target.value.trim(); paint(); });
        container.querySelectorAll('#mAlertSev .m-chip').forEach((ch) => {
            ch.addEventListener('click', () => {
                container.querySelectorAll('#mAlertSev .m-chip').forEach((x) => x.classList.remove('is-active'));
                ch.classList.add('is-active');
                filter.severity = ch.dataset.sev;
                filter.ackState = '';
                load(true);
            });
        });
        container.querySelectorAll('[data-sum-sev]').forEach((tile) => tile.addEventListener('click', () => {
            filter.severity = filter.severity === tile.dataset.sumSev ? '' : tile.dataset.sumSev;
            filter.ackState = '';
            container.querySelectorAll('#mAlertSev .m-chip').forEach((x) => x.classList.toggle('is-active', x.dataset.sev === filter.severity));
            load(true);
        }));
        container.querySelector('[data-sum-ack="unack"]').addEventListener('click', () => {
            filter.ackState = filter.ackState === 'unack' ? '' : 'unack';
            paint();
        });
        container.querySelector('#mAlertResChk').addEventListener('change', (e) => {
            filter.resolved = e.target.checked;
            load(true);
        });
        container.querySelector('#mBulkSelAll').addEventListener('click', () => {
            filter.items.forEach((a) => { if (!a.is_acknowledged && !a.is_resolved) selectedIds.add(a.id); });
            updateHeader();
            paint();
        });
        bulkGoBtn.addEventListener('click', async () => {
            if (!selectedIds.size) return;
            bulkGoBtn.disabled = true;
            let ok = 0;
            for (const id of Array.from(selectedIds)) {
                try { await M.api.post(`/api/mobile/alerts/${id}/ack`); ok++; } catch (_) { }
            }
            M.ui.haptic('MEDIUM');
            M.ui.toast(`Acknowledged ${ok} alerts`);
            selectMode = false;
            selectedIds.clear();
            updateHeader();
            load(true);
        });
        moreBtn.addEventListener('click', () => { filter.page++; load(false); });
        load(true);
    }

    async function renderDowntime({ container }) {
        M.ui.setTopbar({ title: 'Downtime Logs', back: true, actions: [{ icon: 'bi-arrow-clockwise', label: 'Refresh', onClick: () => M.router.refresh() }] });
        container.innerHTML = `
            <div class="m-screen">
                <div id="mDtSummary" class="m-bento-3" style="margin-bottom:10px;"></div>
                <div class="m-search-row"><div class="m-search-wrap"><i class="bi bi-search"></i><input id="mDtQ" type="search" placeholder="Search device or cause..."></div></div>
                <div class="m-chips" id="mDtFilt">
                    <button type="button" class="m-chip is-active" data-st="">All</button>
                    <button type="button" class="m-chip" data-st="OPEN">Open</button>
                    <button type="button" class="m-chip" data-st="RESOLVED">Resolved</button>
                </div>
                <div id="mDtList">${M.ui.skelList(4)}</div>
            </div>
        `;
        const listEl = container.querySelector('#mDtList');
        let rows = [];
        let stFilt = '';
        let q = '';

        function paint() {
            const { esc, statusClass, fmtUptime, timeAgo } = M.ui;
            const filtered = rows.filter((r) => {
                const st = String(r.status || (r.is_resolved ? 'RESOLVED' : 'OPEN')).toUpperCase();
                if (stFilt === 'OPEN' && st !== 'OPEN' && st !== 'DOWN') return false;
                if (stFilt === 'RESOLVED' && (st === 'OPEN' || st === 'DOWN')) return false;
                if (q && !`${r.device_name || r.olt_name || r.source || ''} ${r.cause || r.description || r.message || ''}`.toLowerCase().includes(q)) return false;
                return true;
            });
            if (!filtered.length) { listEl.innerHTML = M.ui.empty('bi-clock-history', 'No downtime events found'); return; }

            const openCnt = filtered.filter((r) => ['OPEN', 'DOWN', 'ONGOING'].includes(String(r.status || '').toUpperCase())).length;
            const durs = filtered.map((r) => Number(r.duration_seconds || 0)).filter((n) => n > 0);
            const avgDur = durs.length ? Math.round(durs.reduce((a, b) => a + b, 0) / durs.length) : 0;
            const maxDur = durs.length ? Math.max(...durs) : 1;
            const sumEl = container.querySelector('#mDtSummary');
            if (sumEl) {
                sumEl.innerHTML = `
                    <div class="m-bento-card" style="padding:10px;text-align:center;"><div class="m-kpi-label" style="justify-content:center;">Events</div><div class="m-num" style="font-size:18px;font-weight:800;">${filtered.length}</div></div>
                    <div class="m-bento-card" style="padding:10px;text-align:center;"><div class="m-kpi-label" style="justify-content:center;color:var(--err);">Open</div><div class="m-num" style="font-size:18px;font-weight:800;color:${openCnt > 0 ? 'var(--err)' : 'var(--ok)'};">${openCnt}</div></div>
                    <div class="m-bento-card" style="padding:10px;text-align:center;"><div class="m-kpi-label" style="justify-content:center;">Avg MTTR</div><div class="m-num" style="font-size:16px;font-weight:800;">${avgDur ? fmtUptime(avgDur) : '-'}</div></div>`;
            }

            const groups = new Map();
            filtered.forEach((r) => {
                const grp = dateGroupLabel(r.started_at || r.created_at);
                if (!groups.has(grp)) groups.set(grp, []);
                groups.get(grp).push(r);
            });

            let html = '';
            groups.forEach((items, label) => {
                html += `<div class="m-sec-head"><span class="m-sec-title">${esc(label)}</span></div><div class="m-card-list">`;
                html += items.map((r) => {
                    const st = String(r.status || (r.is_resolved ? 'RESOLVED' : 'OPEN')).toUpperCase();
                    const sc = statusClass(st === 'OPEN' || st === 'DOWN' || st === 'ONGOING' ? 'CRITICAL' : 'OK');
                    const dSec = Number(r.duration_seconds || 0);
                    const pct = dSec > 0 ? Math.max(6, Math.round((dSec / maxDur) * 100)) : 0;
                    return `<div class="m-bento-card" style="border-left:3px solid var(--${sc === 'err' ? 'err' : 'ok'});">
                        <div class="m-row">
                            <div class="m-card-title">${esc(r.device_name || r.olt_name || r.source || 'Incident')}</div>
                            <span class="m-pill m-pill-${sc}">${esc(st)}</span>
                        </div>
                        <div class="m-card-body-text">${esc(r.cause || r.description || r.message || '-')}</div>
                        ${dSec > 0 ? `<div class="m-bar" style="height:5px;margin-top:8px;"><span style="width:${pct}%;background:var(--${sc === 'err' ? 'err' : 'accent'});"></span></div>` : ''}
                        <div class="m-meta-strip">
                            <span class="m-mono">${esc(timeAgo(r.started_at || r.created_at))}</span>
                            ${dSec > 0 ? `<span>Duration <strong>${fmtUptime(dSec)}</strong></span>` : ''}
                        </div>
                    </div>`;
                }).join('') + '</div>';
            });
            listEl.innerHTML = html;
        }

        try {
            const res = await M.api.get('/api/network/downtime?limit=50').catch(() => M.api.get('/api/mobile/alerts?include_resolved=true&per_page=40'));
            rows = res.logs || res.downtime || res.incidents || res.alerts || [];
            paint();
        } catch (err) {
            listEl.innerHTML = M.ui.errorState(err.message);
        }

        container.querySelector('#mDtQ').addEventListener('input', (e) => { q = e.target.value.trim().toLowerCase(); paint(); });
        container.querySelectorAll('#mDtFilt .m-chip').forEach((c) => c.addEventListener('click', () => {
            container.querySelectorAll('#mDtFilt .m-chip').forEach((x) => x.classList.remove('is-active'));
            c.classList.add('is-active');
            stFilt = c.dataset.st;
            paint();
        }));
    }

    M.screens = M.screens || {};
    M.screens.devices = { renderDevices, deviceCardHtml };
    M.screens.alerts = { renderAlerts, openAlertSheet };
    M.screens.downtime = { renderDowntime };
})(window);
