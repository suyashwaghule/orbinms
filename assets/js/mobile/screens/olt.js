/* ==========================================================================
   OrbiNMS Mobile Screens - Full OLT Fleet, 7-Tab OLT Detail & ONU Detail
   Zero Desktop Tables. Clean cards, gauges, chips & expandable facts.
   ========================================================================== */
(function (global) {
    'use strict';
    const M = global.OrbiMobile = global.OrbiMobile || {};

    async function renderOltFleet({ container }) {
        M.ui.setTopbar({
            title: 'OLT Fleet',
            back: true,
            actions: [{ icon: 'bi-arrow-clockwise', label: 'Refresh', onClick: () => M.router.refresh() }]
        });
        container.innerHTML = `
            <div class="m-screen">
                <div class="m-search-row">
                    <div class="m-search-wrap"><i class="bi bi-search"></i><input id="mOltQ" type="search" placeholder="Search OLT name or IP..."></div>
                </div>
                <div class="m-chips" id="mOltArch">
                    <button type="button" class="m-chip is-active" data-arch="">All</button>
                    <button type="button" class="m-chip" data-arch="gpon">GPON</button>
                    <button type="button" class="m-chip" data-arch="epon">EPON</button>
                </div>
                <div id="mOltList">${M.ui.skelList(4)}</div>
            </div>
        `;
        let all = [];
        let arch = '';
        let q = '';
        const listEl = container.querySelector('#mOltList');

        function draw() {
            const { esc, statusClass } = M.ui;
            const filtered = all.filter((o) => {
                if (arch && !String(o.device_type || o.technology || '').toLowerCase().includes(arch)) return false;
                if (q) {
                    const hay = `${o.name || ''} ${o.ip_address || ''} ${o.vendor || ''} ${o.site || ''}`.toLowerCase();
                    if (!hay.includes(q)) return false;
                }
                return true;
            });
            if (!filtered.length) { listEl.innerHTML = M.ui.empty('bi-hdd-network', 'No OLTs found'); return; }
            listEl.innerHTML = `<div class="m-card-list">${filtered.map((o) => {
                const sc = statusClass(o.status);
                const tot = Number(o.total_onus || 0);
                const on = Number(o.online_onus || 0);
                const pct = tot > 0 ? Math.round((on / tot) * 100) : 0;
                return `<div class="m-status-card st-${sc}" data-olt-id="${o.id}">
                    <div class="m-row">
                        <div class="m-card-title">${esc(o.name)}</div>
                        <span class="m-pill m-pill-${sc}">${esc(String(o.status || 'UNKNOWN').toUpperCase())}</span>
                    </div>
                    <div class="m-card-sub m-mono">${esc(o.ip_address)}${o.vendor ? ' · ' + esc(o.vendor) : ''}</div>
                    <div class="m-bar" style="margin-top:9px;"><span class="ok" style="width:${pct}%;"></span></div>
                    <div class="m-meta-strip">
                        <span>ONUs <strong>${on}/${tot}</strong></span>
                        <span>Latency <strong>${o.latency_ms ?? o.last_response_time_ms ?? 0} ms</strong></span>
                    </div>
                </div>`;
            }).join('')}</div>`;
            listEl.querySelectorAll('[data-olt-id]').forEach((el) => {
                el.addEventListener('click', () => M.router.navigate(`#/olts/${el.dataset.oltId}`));
            });
        }

        try {
            const res = await M.api.get('/api/mobile/devices?category=olt&per_page=50');
            all = res.devices || [];
            draw();
        } catch (err) {
            listEl.innerHTML = M.ui.errorState(err.message);
        }

        container.querySelector('#mOltQ').addEventListener('input', (e) => { q = e.target.value.trim().toLowerCase(); draw(); });
        container.querySelectorAll('#mOltArch .m-chip').forEach((c) => {
            c.addEventListener('click', () => {
                container.querySelectorAll('#mOltArch .m-chip').forEach((x) => x.classList.remove('is-active'));
                c.classList.add('is-active');
                arch = c.dataset.arch;
                draw();
            });
        });
    }

    async function renderOltDetail({ container, params }) {
        const oltId = params.id;
        let activeTab = 'overview';
        let ponFilter = '';
        let overview = null;
        let onusCache = null;

        M.ui.setTopbar({
            title: 'OLT',
            back: true,
            actions: [
                { icon: 'bi-arrow-repeat', label: 'Poll Now', onClick: async () => {
                    try {
                        M.ui.toast('Polling OLT...');
                        await M.api.post(`/api/network/olts/${oltId}/poll`);
                        M.ui.toast('Poll complete');
                        loadOverview();
                    } catch (e) { M.ui.toast(e.message || 'Poll failed'); }
                } }
            ]
        });

        container.innerHTML = `
            <div class="m-screen">
                <div id="mOltHero">${M.ui.skelList(1)}</div>
                <div class="m-tabs" id="mOltTabs">
                    <button type="button" class="m-tab is-active" data-t="overview">Overview</button>
                    <button type="button" class="m-tab" data-t="pons">PONs</button>
                    <button type="button" class="m-tab" data-t="onus">ONUs</button>
                    <button type="button" class="m-tab" data-t="optics">Optics</button>
                    <button type="button" class="m-tab" data-t="macs">MACs</button>
                    <button type="button" class="m-tab" data-t="alarms">Alarms</button>
                </div>
                <div id="mOltBody">${M.ui.skelList(3)}</div>
            </div>
        `;

        const heroEl = container.querySelector('#mOltHero');
        const bodyEl = container.querySelector('#mOltBody');

        function switchTab(t) {
            activeTab = t;
            container.querySelectorAll('#mOltTabs .m-tab').forEach((b) => b.classList.toggle('is-active', b.dataset.t === t));
            M.charts.destroyAll();
            if (t === 'overview') drawOverview();
            if (t === 'pons') drawPons();
            if (t === 'onus') drawOnus();
            if (t === 'optics') drawOptics();
            if (t === 'macs') drawMacs();
            if (t === 'alarms') drawAlarms();
        }

        function drawHero() {
            if (!overview) return;
            const o = overview.olt;
            const { esc, statusClass, fmtUptime } = M.ui;
            const sc = statusClass(o.status);
            M.ui.setTopbar({
                title: o.name,
                subtitle: o.ip_address,
                back: true,
                actions: [
                    { icon: 'bi-copy', label: 'Copy IP', onClick: () => M.ui.copy(o.ip_address, 'IP copied') },
                    { icon: 'bi-arrow-repeat', label: 'Poll', onClick: async () => {
                        try { M.ui.toast('Polling...'); await M.api.post(`/api/network/olts/${oltId}/poll`); M.ui.toast('Updated'); loadOverview(); }
                        catch (e) { M.ui.toast(e.message); }
                    } }
                ]
            });
            heroEl.innerHTML = `
                <div class="m-card" style="margin-bottom:12px;">
                    <div class="m-row" style="margin-bottom:10px;">
                        <div>
                            <div style="font-size:15px;font-weight:700;">${esc(o.vendor || 'OLT')} ${esc(o.model || '')}</div>
                            <div class="m-card-sub m-mono">${esc(o.ip_address)}${o.site ? ' · ' + esc(o.site) : ''}</div>
                        </div>
                        <span class="m-pill m-pill-${sc}">${esc(o.status)}</span>
                    </div>
                    <div class="m-kv-grid">
                        <div class="m-kv"><div class="m-kv-k">Latency</div><div class="m-kv-v">${o.latency_ms} ms</div></div>
                        <div class="m-kv"><div class="m-kv-k">Uptime</div><div class="m-kv-v">${fmtUptime(o.uptime_seconds)}</div></div>
                        <div class="m-kv"><div class="m-kv-k">CPU / RAM</div><div class="m-kv-v">${o.cpu_usage}% / ${o.memory_usage}%</div></div>
                        <div class="m-kv"><div class="m-kv-k">Temp</div><div class="m-kv-v">${o.temperature != null ? o.temperature + ' C' : '-'}</div></div>
                    </div>
                </div>
            `;
        }

        function drawOverview() {
            if (!overview) return;
            const o = overview.olt;
            const p = M.charts.palette();
            bodyEl.innerHTML = `
                <div class="m-kpi-grid">
                    <div class="m-kpi-tile" id="mOltGoAll"><div class="m-kpi-label"><span>Total ONUs</span></div><div class="m-kpi-val">${o.total_onus}</div></div>
                    <div class="m-kpi-tile" id="mOltGoOn"><div class="m-kpi-label"><span>Online</span><span class="m-dot m-dot-ok"></span></div><div class="m-kpi-val">${o.online_onus}</div></div>
                    <div class="m-kpi-tile" id="mOltGoOff"><div class="m-kpi-label"><span>Offline</span><span class="m-dot m-dot-err"></span></div><div class="m-kpi-val">${o.offline_onus}</div></div>
                    <div class="m-kpi-tile" id="mOltGoLos"><div class="m-kpi-label"><span>LOS</span><span class="m-dot m-dot-warn"></span></div><div class="m-kpi-val">${o.los_onus}</div></div>
                </div>
                <div class="m-card" style="margin-bottom:12px;">
                    <div class="m-sec-title" style="margin-bottom:10px;">ONU Distribution</div>
                    <div style="display:flex;align-items:center;gap:18px;">
                        <div style="width:110px;height:110px;position:relative;"><canvas id="mOltDonut"></canvas></div>
                        <div style="flex:1;display:flex;flex-direction:column;gap:8px;font-size:13px;">
                            <div class="m-row"><span><span class="m-dot m-dot-ok" style="display:inline-block;margin-right:6px;"></span>Online</span><strong>${o.online_onus}</strong></div>
                            <div class="m-row"><span><span class="m-dot m-dot-err" style="display:inline-block;margin-right:6px;"></span>Offline</span><strong>${o.offline_onus}</strong></div>
                            <div class="m-row"><span><span class="m-dot m-dot-warn" style="display:inline-block;margin-right:6px;"></span>LOS</span><strong>${o.los_onus}</strong></div>
                        </div>
                    </div>
                </div>
                <div class="m-card">
                    <div class="m-sec-title" style="margin-bottom:8px;">Hardware Info</div>
                    <div class="m-kv-grid">
                        <div class="m-kv"><div class="m-kv-k">Serial</div><div class="m-kv-v m-mono" style="font-size:12px;">${M.ui.esc(o.serial_number || '-')}</div></div>
                        <div class="m-kv"><div class="m-kv-k">Platform</div><div class="m-kv-v">${M.ui.esc(o.os_platform || o.device_type || '-')}</div></div>
                        <div class="m-kv"><div class="m-kv-k">PON Ports</div><div class="m-kv-v">${(overview.pons || []).length}</div></div>
                        <div class="m-kv"><div class="m-kv-k">Last Poll</div><div class="m-kv-v">${M.ui.timeAgo(o.last_polled_at)}</div></div>
                    </div>
                </div>
            `;
            M.charts.donut(
                bodyEl.querySelector('#mOltDonut'),
                ['Online', 'Offline', 'LOS'],
                [o.online_onus, Math.max(0, o.offline_onus - o.los_onus), o.los_onus],
                [p.ok, p.err, p.warn]
            );
            bodyEl.querySelector('#mOltGoAll')?.addEventListener('click', () => { ponFilter = ''; switchTab('onus'); });
            bodyEl.querySelector('#mOltGoOn')?.addEventListener('click', () => { ponFilter = ''; switchTab('onus'); });
            bodyEl.querySelector('#mOltGoOff')?.addEventListener('click', () => { ponFilter = ''; switchTab('onus'); });
            bodyEl.querySelector('#mOltGoLos')?.addEventListener('click', () => { ponFilter = ''; switchTab('onus'); });
        }

        function drawPons() {
            const pons = (overview && overview.pons) || [];
            if (!pons.length) { bodyEl.innerHTML = M.ui.empty('bi-bezier2', 'No PON ports discovered'); return; }
            const { esc, statusClass } = M.ui;
            bodyEl.innerHTML = `<div class="m-card-list">${pons.map((p) => {
                const sc = statusClass(p.oper_status);
                const pct = p.registered_onus > 0 ? Math.round((p.online_onus / p.registered_onus) * 100) : 0;
                return `<div class="m-status-card st-${sc}" data-pon-name="${esc(p.name)}">
                    <div class="m-row">
                        <div class="m-card-title m-mono">${esc(p.name)}</div>
                        <span class="m-pill m-pill-${sc}">${esc(p.oper_status)}</span>
                    </div>
                    <div class="m-bar" style="margin:9px 0 0;"><span class="ok" style="width:${pct}%;"></span></div>
                    <div class="m-meta-strip">
                        <span>Online <strong>${p.online_onus}/${p.registered_onus}</strong></span>
                        <span>LOS <strong>${p.los_count}</strong></span>
                        <span>Tx <strong>${p.tx_power_dbm != null ? p.tx_power_dbm + ' dBm' : '-'}</strong></span>
                        <span>Avg Rx <strong>${p.avg_rx_power_dbm != null ? p.avg_rx_power_dbm + ' dBm' : '-'}</strong></span>
                    </div>
                </div>`;
            }).join('')}</div>`;
            bodyEl.querySelectorAll('[data-pon-name]').forEach((el) => {
                el.addEventListener('click', () => { ponFilter = el.dataset.ponName; switchTab('onus'); });
            });
        }

        async function drawOnus() {
            bodyEl.innerHTML = `
                <div class="m-search-row">
                    <div class="m-search-wrap"><i class="bi bi-search"></i><input id="mOnuQ" type="search" placeholder="Name, serial, MAC, ONU ID..."></div>
                    <button type="button" class="m-filter-btn ${ponFilter ? 'is-active' : ''}" id="mOnuFiltBtn"><i class="bi bi-sliders"></i></button>
                </div>
                <div class="m-chips" id="mOnuState">
                    <button type="button" class="m-chip is-active" data-st="">All</button>
                    <button type="button" class="m-chip" data-st="ONLINE">Online</button>
                    <button type="button" class="m-chip" data-st="OFFLINE">Offline</button>
                    <button type="button" class="m-chip" data-st="LOW">Low Rx (&lt;-25)</button>
                </div>
                <div id="mOnuList">${M.ui.skelList(4)}</div>
            `;
            const listEl = bodyEl.querySelector('#mOnuList');
            let stFilt = '';
            let q = '';

            if (!onusCache) {
                try {
                    const res = await M.api.get(`/api/network/olts/${oltId}/onus`);
                    onusCache = res.onus || res.items || res || [];
                    if (!Array.isArray(onusCache)) onusCache = [];
                } catch (e) {
                    listEl.innerHTML = M.ui.errorState(e.message);
                    return;
                }
            }

            function paint() {
                const { esc, statusClass, rxClass } = M.ui;
                const filtered = onusCache.filter((o) => {
                    const st = String(o.status || '').toUpperCase();
                    const pon = String(o.pon_id || o.pon_port_name || '');
                    const rx = o.rx_power_dbm != null ? parseFloat(o.rx_power_dbm) : (o.olt_rx_power_dbm != null ? parseFloat(o.olt_rx_power_dbm) : NaN);
                    if (ponFilter && !pon.toLowerCase().includes(ponFilter.toLowerCase().replace(/\s+/g, ''))) {
                        if (!pon.toLowerCase().includes(ponFilter.toLowerCase())) return false;
                    }
                    if (stFilt === 'ONLINE' && st !== 'ONLINE' && st !== 'UP') return false;
                    if (stFilt === 'OFFLINE' && (st === 'ONLINE' || st === 'UP')) return false;
                    if (stFilt === 'LOW' && (isNaN(rx) || rx >= -25)) return false;
                    if (q) {
                        const hay = `${o.customer_name || ''} ${o.name || ''} ${o.serial_number || ''} ${o.mac_address || ''} ${o.onu_id || ''}`.toLowerCase();
                        if (!hay.includes(q)) return false;
                    }
                    return true;
                });

                if (!filtered.length) { listEl.innerHTML = M.ui.empty('bi-router', 'No ONUs match filters'); return; }
                listEl.innerHTML = `<div class="m-card-list">${filtered.slice(0, 60).map((o) => {
                    const sc = statusClass(o.status);
                    const effRx = o.rx_power_dbm != null ? o.rx_power_dbm : o.olt_rx_power_dbm;
                    const rc = effRx != null ? rxClass(effRx) : '';
                    const sub = o.customer_name || o.name || o.onu_id || `ONU ${o.onu_index}`;
                    return `<div class="m-status-card st-${sc}" data-onu-id="${o.id || o.onu_index}">
                        <div class="m-row">
                            <div class="m-card-title">${esc(sub)}</div>
                            ${effRx != null ? `<span class="m-pill m-pill-${rc || 'info'} m-num">${Number(effRx).toFixed(2)} dBm</span>` : `<span class="m-pill m-pill-${sc}">${esc(String(o.status || '').toUpperCase())}</span>`}
                        </div>
                        <div class="m-card-sub m-mono">${esc(o.pon_id || '')} · ${esc(o.serial_number || o.info || '-')}</div>
                    </div>`;
                }).join('')}</div>${filtered.length > 60 ? `<div class="m-muted" style="text-align:center;font-size:12px;margin-top:10px;">Showing 60 of ${filtered.length} — narrow search to see more</div>` : ''}`;

                listEl.querySelectorAll('[data-onu-id]').forEach((el) => {
                    el.addEventListener('click', () => M.router.navigate(`#/olts/${oltId}/onu/${el.dataset.onuId}`));
                });
            }

            bodyEl.querySelector('#mOnuQ').addEventListener('input', (e) => { q = e.target.value.trim().toLowerCase(); paint(); });
            bodyEl.querySelectorAll('#mOnuState .m-chip').forEach((c) => {
                c.addEventListener('click', () => {
                    bodyEl.querySelectorAll('#mOnuState .m-chip').forEach((x) => x.classList.remove('is-active'));
                    c.classList.add('is-active');
                    stFilt = c.dataset.st;
                    paint();
                });
            });
            bodyEl.querySelector('#mOnuFiltBtn').addEventListener('click', () => {
                const pons = (overview && overview.pons) || [];
                M.ui.openFilterSheet({
                    title: 'Filter by PON Port',
                    sections: [{
                        key: 'pon', label: 'PON Port', value: ponFilter,
                        options: [{ value: '', label: 'All PONs' }].concat(pons.map((p) => ({ value: p.name, label: p.name })))
                    }],
                    onApply: (d) => { ponFilter = d.pon; bodyEl.querySelector('#mOnuFiltBtn').classList.toggle('is-active', Boolean(ponFilter)); paint(); },
                    onReset: () => { ponFilter = ''; bodyEl.querySelector('#mOnuFiltBtn').classList.remove('is-active'); paint(); }
                });
            });
            paint();
        }

        function drawOptics() {
            const pons = (overview && overview.pons) || [];
            if (!pons.length) { bodyEl.innerHTML = M.ui.empty('bi-activity', 'No optical DDM data'); return; }
            const { esc } = M.ui;
            bodyEl.innerHTML = `<div class="m-card-list">${pons.map((p) => `
                <div class="m-card m-card-tight">
                    <div class="m-row" style="margin-bottom:8px;">
                        <div class="m-card-title m-mono">${esc(p.name)}</div>
                        <span class="m-pill">${esc(p.sfp_vendor || p.wavelength || 'SFP')}</span>
                    </div>
                    <div class="m-kv-grid">
                        <div class="m-kv"><div class="m-kv-k">Tx Power</div><div class="m-kv-v">${p.tx_power_dbm != null ? p.tx_power_dbm + ' dBm' : '-'}</div></div>
                        <div class="m-kv"><div class="m-kv-k">Temp</div><div class="m-kv-v">${p.temperature_c != null ? p.temperature_c + ' C' : '-'}</div></div>
                        <div class="m-kv"><div class="m-kv-k">Voltage</div><div class="m-kv-v">${p.voltage_v != null ? p.voltage_v + ' V' : '-'}</div></div>
                        <div class="m-kv"><div class="m-kv-k">Bias</div><div class="m-kv-v">${p.bias_current_ma != null ? p.bias_current_ma + ' mA' : '-'}</div></div>
                    </div>
                    ${p.sfp_serial ? `<div class="m-card-sub m-mono" style="margin-top:8px;">SN: ${esc(p.sfp_serial)}</div>` : ''}
                </div>
            `).join('')}</div>`;
        }

        async function drawMacs() {
            bodyEl.innerHTML = M.ui.skelList(4);
            try {
                const res = await M.api.get(`/api/network/olts/${oltId}/mac-table`);
                const rows = res.entries || res.mac_table || res.macs || [];
                if (!rows.length) { bodyEl.innerHTML = M.ui.empty('bi-diagram-2', 'No learned MACs cached'); return; }
                const { esc } = M.ui;
                bodyEl.innerHTML = `<div class="m-card-list">${rows.slice(0, 60).map((m) => `
                    <div class="m-card m-card-tight" data-mac="${esc(m.mac_address || m.mac || '')}">
                        <div class="m-row">
                            <div class="m-card-title m-mono">${esc(m.mac_address || m.mac || '-')}</div>
                            ${m.vlan ? `<span class="m-pill">VLAN ${esc(m.vlan)}</span>` : ''}
                        </div>
                        <div class="m-card-sub">${esc(m.pon_port || m.pon_id || '')}${m.onu_index != null ? ' · ONU ' + m.onu_index : ''}${m.vendor ? ' · ' + esc(m.vendor) : ''}</div>
                    </div>
                `).join('')}</div>`;
                bodyEl.querySelectorAll('[data-mac]').forEach((el) => el.addEventListener('click', () => M.ui.copy(el.dataset.mac, 'MAC copied')));
            } catch (e) {
                bodyEl.innerHTML = M.ui.errorState(e.message);
            }
        }

        function drawAlarms() {
            const alarms = (overview && overview.alarms) || [];
            if (!alarms.length) { bodyEl.innerHTML = M.ui.empty('bi-check-circle', 'No active alarms on this OLT'); return; }
            const { esc, statusClass, timeAgo } = M.ui;
            bodyEl.innerHTML = `<div class="m-card-list">${alarms.map((a) => {
                const sc = statusClass(a.severity);
                return `<div class="m-status-card st-${sc}" data-oa="${a.id}">
                    <div class="m-row"><div class="m-card-title">${esc(a.source || 'Alarm')}</div><span class="m-pill m-pill-${sc}">${esc(String(a.severity).toUpperCase())}</span></div>
                    <div class="m-card-body-text">${esc(a.message)}</div>
                    <div class="m-card-sub m-mono" style="margin-top:6px;">${esc(timeAgo(a.created_at))}</div>
                </div>`;
            }).join('')}</div>`;
            bodyEl.querySelectorAll('[data-oa]').forEach((el) => {
                el.addEventListener('click', () => {
                    const a = alarms.find((x) => x.id === Number(el.dataset.oa));
                    if (a && M.screens.alerts) M.screens.alerts.openAlertSheet(a, loadOverview);
                });
            });
        }

        async function loadOverview() {
            try {
                overview = await M.api.get(`/api/mobile/olts/${oltId}/overview`);
                drawHero();
                switchTab(activeTab);
            } catch (e) {
                bodyEl.innerHTML = M.ui.errorState(e.message);
            }
        }

        container.querySelectorAll('#mOltTabs .m-tab').forEach((b) => b.addEventListener('click', () => switchTab(b.dataset.t)));
        loadOverview();
        return () => M.charts.destroyAll();
    }

    async function renderOnuDetail({ container, params }) {
        const { id: oltId, onuId } = params;
        M.ui.setTopbar({ title: 'ONU Detail', back: true });
        container.innerHTML = `<div class="m-screen">${M.ui.skelList(3)}</div>`;
        try {
            const res = await M.api.get(`/api/network/olts/${oltId}/onus`);
            const list = res.onus || res.items || res || [];
            const o = list.find((x) => String(x.id) === String(onuId) || String(x.onu_index) === String(onuId));
            if (!o) { container.innerHTML = `<div class="m-screen">${M.ui.empty('bi-router', 'ONU not found')}</div>`; return; }

            const { esc, statusClass, rxClass, fmtUptime, timeAgo } = M.ui;
            const sc = statusClass(o.status);
            const effRx = o.rx_power_dbm != null ? o.rx_power_dbm : o.olt_rx_power_dbm;
            const rc = effRx != null ? rxClass(effRx) : '';
            const title = o.customer_name || o.name || `ONU ${o.onu_index}`;

            M.ui.setTopbar({
                title,
                subtitle: o.serial_number || '',
                back: true,
                actions: o.serial_number ? [{ icon: 'bi-copy', label: 'Copy SN', onClick: () => M.ui.copy(o.serial_number, 'Serial copied') }] : []
            });

            container.innerHTML = `
                <div class="m-screen">
                    <div class="m-card" style="margin-bottom:12px;">
                        <div class="m-row" style="margin-bottom:12px;">
                            <div>
                                <div style="font-size:16px;font-weight:700;">${esc(title)}</div>
                                <div class="m-card-sub m-mono">${esc(o.pon_id || '')} · ${esc(o.serial_number || '-')}</div>
                            </div>
                            <span class="m-pill m-pill-${sc}">${esc(String(o.status || '').toUpperCase())}</span>
                        </div>
                        <div class="m-kv-grid">
                            <div class="m-kv"><div class="m-kv-k">Rx Power</div><div class="m-kv-v" style="color:var(--${rc || 'text-primary'});">${effRx != null ? effRx + ' dBm' : 'No DDM'}</div></div>
                            <div class="m-kv"><div class="m-kv-k">Tx Power</div><div class="m-kv-v">${o.tx_power_dbm != null ? o.tx_power_dbm + ' dBm' : '-'}</div></div>
                            <div class="m-kv"><div class="m-kv-k">Distance</div><div class="m-kv-v">${o.distance_m ? o.distance_m + ' m' : '-'}</div></div>
                            <div class="m-kv"><div class="m-kv-k">VLAN</div><div class="m-kv-v">${esc(o.primary_vlan ?? o.vlan_id ?? '-')}</div></div>
                        </div>
                    </div>

                    <div class="m-accordion is-open" style="margin-bottom:12px;">
                        <button type="button" class="m-acc-head"><span>Identity &amp; Telemetry</span><i class="bi bi-chevron-down"></i></button>
                        <div class="m-acc-body">
                            <div class="m-kv-grid">
                                <div class="m-kv"><div class="m-kv-k">Model</div><div class="m-kv-v">${esc(o.model || '-')}</div></div>
                                <div class="m-kv"><div class="m-kv-k">MAC</div><div class="m-kv-v m-mono" style="font-size:12px;">${esc(o.mac_address || '-')}</div></div>
                                <div class="m-kv"><div class="m-kv-k">Uptime</div><div class="m-kv-v">${fmtUptime(o.uptime_seconds)}</div></div>
                                <div class="m-kv"><div class="m-kv-k">Last Seen</div><div class="m-kv-v">${timeAgo(o.last_seen_at || o.updated_at)}</div></div>
                                <div class="m-kv"><div class="m-kv-k">Temp / Volt</div><div class="m-kv-v">${o.temperature != null ? o.temperature + 'C' : '-'} / ${o.voltage != null ? o.voltage + 'V' : '-'}</div></div>
                                <div class="m-kv"><div class="m-kv-k">Down Reason</div><div class="m-kv-v">${esc(o.last_down_reason || o.offline_reason || '-')}</div></div>
                            </div>
                        </div>
                    </div>

                    <div style="display:flex;gap:8px;">
                        <button type="button" class="m-btn m-btn-sm" style="flex:1;" id="mOnuCopySn"><i class="bi bi-copy"></i>Copy Serial</button>
                        <button type="button" class="m-btn m-btn-sm" style="flex:1;" id="mOnuCopyMac"><i class="bi bi-copy"></i>Copy MAC</button>
                    </div>
                </div>
            `;
            container.querySelector('.m-acc-head')?.addEventListener('click', (e) => e.currentTarget.parentElement.classList.toggle('is-open'));
            container.querySelector('#mOnuCopySn')?.addEventListener('click', () => M.ui.copy(o.serial_number || '', 'Serial copied'));
            container.querySelector('#mOnuCopyMac')?.addEventListener('click', () => M.ui.copy(o.mac_address || '', 'MAC copied'));
        } catch (err) {
            container.innerHTML = `<div class="m-screen">${M.ui.errorState(err.message)}</div>`;
        }
    }

    M.screens = M.screens || {};
    M.screens.olt = { renderOltFleet, renderOltDetail, renderOnuDetail };
})(window);
