/* ==========================================================================
   OrbiNMS Mobile Screens - Phase 6: OLT Fleet, 7-Tab OLT Detail & ONU Detail
   - Zero Desktop Tables
   - Fleet: GPON/EPON filter + stacked Online/Offline/LOS progress bar
   - OLT Detail: Overview / PONs / ONUs / Optics / MACs / Auto-Find / Alarms & Logs
   - Rich ONU Filter & Sort Sheet (PON, Status, Rx Range, VLAN, Model, Sort)
   - ONU Detail: Optical gauge summary, Identity KV grid, Events, Share/Copy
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
                    <div class="m-search-wrap"><i class="bi bi-search"></i><input id="mOltQ" type="search" placeholder="Search OLT name, IP, vendor, site..."></div>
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
                const off = Math.max(0, tot - on);
                const onPct = tot > 0 ? Math.round((on / tot) * 100) : 0;
                const offPct = tot > 0 ? Math.max(0, 100 - onPct) : 0;
                const archLbl = String(o.device_type || 'GPON').toUpperCase();
                return `<div class="m-status-card st-${sc}" data-olt-id="${o.id}">
                    <div class="m-row">
                        <div class="m-card-title">${esc(o.name)}</div>
                        <span class="m-pill m-pill-${sc}">${esc(String(o.status || 'UNKNOWN').toUpperCase())}</span>
                    </div>
                    <div class="m-card-sub m-mono">${esc(o.ip_address)} · ${esc(archLbl)}${o.vendor ? ' · ' + esc(o.vendor) : ''}</div>
                    <div class="m-bar" style="margin-top:9px;">
                        <span class="ok" style="width:${onPct}%;"></span>
                        <span class="err" style="width:${offPct}%;"></span>
                    </div>
                    <div class="m-meta-strip">
                        <span>ONUs <strong>${on}/${tot}</strong></span>
                        <span>Offline <strong>${off}</strong></span>
                        <span>Latency <strong>${o.latency_ms ?? 0} ms</strong></span>
                        ${o.active_alarms_count > 0 ? `<span style="color:var(--err);">Alerts <strong>${o.active_alarms_count}</strong></span>` : ''}
                    </div>
                </div>`;
            }).join('')}</div>`;
            listEl.querySelectorAll('[data-olt-id]').forEach((el) => {
                el.addEventListener('click', () => M.router.navigate(`#/olts/${el.dataset.oltId}`));
            });
        }

        try {
            const cachedOlts = M.store.cacheGet('olt_fleet');
            if (cachedOlts && cachedOlts.length) { all = cachedOlts; draw(); }
            const res = await M.api.get('/api/mobile/devices?category=olt&per_page=50');
            all = res.devices || [];
            M.store.cacheSet('olt_fleet', all);
            draw();
        } catch (err) {
            if (!all.length) listEl.innerHTML = M.ui.errorState(err.message);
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
        let onuStateFilter = '';
        let onuRxFilter = '';
        let onuVlanFilter = '';
        let onuModelFilter = '';
        let onuSort = 'rx_worst';
        let overview = null;
        let onusCache = null;

        container.innerHTML = `
            <div class="m-screen">
                <div id="mOltHero">${M.ui.skelList(1)}</div>
                <div class="m-tabs" id="mOltTabs">
                    <button type="button" class="m-tab is-active" data-t="overview">Overview</button>
                    <button type="button" class="m-tab" data-t="pons">PONs</button>
                    <button type="button" class="m-tab" data-t="onus">ONUs</button>
                    <button type="button" class="m-tab" data-t="optics">Optics</button>
                    <button type="button" class="m-tab" data-t="macs">MACs</button>
                    <button type="button" class="m-tab" data-t="autofind">Auto-Find</button>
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
            if (t === 'autofind') drawAutoFind();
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
                        try { M.ui.toast('Polling OLT...'); await M.api.post(`/api/network/olts/${oltId}/poll`); M.ui.toast('Updated'); onusCache = null; loadOverview(); }
                        catch (e) { M.ui.toast(e.message || 'Poll failed'); }
                    } }
                ]
            });
            heroEl.innerHTML = `
                <div class="m-card" style="margin-bottom:12px;">
                    <div class="m-row" style="margin-bottom:10px;">
                        <div style="min-width:0;">
                            <div style="font-size:15px;font-weight:700;" class="m-truncate">${esc(o.vendor || 'OLT')} ${esc(o.model || '')}</div>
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
                        <div style="width:108px;height:108px;position:relative;"><canvas id="mOltDonut"></canvas></div>
                        <div style="flex:1;display:flex;flex-direction:column;gap:8px;font-size:13px;">
                            <div class="m-row"><span><span class="m-dot m-dot-ok" style="display:inline-block;margin-right:6px;"></span>Online</span><strong>${o.online_onus}</strong></div>
                            <div class="m-row"><span><span class="m-dot m-dot-err" style="display:inline-block;margin-right:6px;"></span>Offline</span><strong>${Math.max(0, o.offline_onus - o.los_onus)}</strong></div>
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
            bodyEl.querySelector('#mOltGoAll')?.addEventListener('click', () => { ponFilter = ''; onuStateFilter = ''; switchTab('onus'); });
            bodyEl.querySelector('#mOltGoOn')?.addEventListener('click', () => { ponFilter = ''; onuStateFilter = 'ONLINE'; switchTab('onus'); });
            bodyEl.querySelector('#mOltGoOff')?.addEventListener('click', () => { ponFilter = ''; onuStateFilter = 'OFFLINE'; switchTab('onus'); });
            bodyEl.querySelector('#mOltGoLos')?.addEventListener('click', () => { ponFilter = ''; onuStateFilter = 'LOS'; switchTab('onus'); });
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
                        ${p.lowest_rx_power_dbm != null ? `<span>Low <strong>${p.lowest_rx_power_dbm}</strong></span>` : ''}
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
                    <button type="button" class="m-filter-btn" id="mOnuFiltBtn"><i class="bi bi-sliders"></i></button>
                </div>
                <div class="m-chips" id="mOnuState">
                    <button type="button" class="m-chip ${!onuStateFilter ? 'is-active' : ''}" data-st="">All</button>
                    <button type="button" class="m-chip ${onuStateFilter === 'ONLINE' ? 'is-active' : ''}" data-st="ONLINE">Online</button>
                    <button type="button" class="m-chip ${onuStateFilter === 'OFFLINE' ? 'is-active' : ''}" data-st="OFFLINE">Offline</button>
                    <button type="button" class="m-chip ${onuStateFilter === 'LOS' ? 'is-active' : ''}" data-st="LOS">LOS</button>
                </div>
                <div id="mOnuSummary" class="m-muted m-num" style="font-size:11.5px;margin:0 2px 8px;"></div>
                <div id="mOnuList">${M.ui.skelList(4)}</div>
            `;
            const listEl = bodyEl.querySelector('#mOnuList');
            const sumEl = bodyEl.querySelector('#mOnuSummary');
            const filtBtn = bodyEl.querySelector('#mOnuFiltBtn');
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

            function syncFiltBtn() {
                filtBtn.classList.toggle('is-active', Boolean(ponFilter || onuRxFilter || onuVlanFilter || onuModelFilter || onuSort !== 'rx_worst'));
            }

            function paint() {
                const { esc, statusClass, rxClass } = M.ui;
                syncFiltBtn();
                const filtered = onusCache.filter((o) => {
                    const st = String(o.status || '').toUpperCase();
                    const pon = String(o.pon_id || o.pon_port_name || '');
                    const vlan = String(o.primary_vlan ?? o.vlan_id ?? '');
                    const model = String(o.model || '');
                    const rx = o.rx_power_dbm != null ? parseFloat(o.rx_power_dbm) : (o.olt_rx_power_dbm != null ? parseFloat(o.olt_rx_power_dbm) : NaN);

                    if (ponFilter && !pon.toLowerCase().replace(/\s+/g, '').includes(ponFilter.toLowerCase().replace(/\s+/g, ''))) {
                        if (!pon.toLowerCase().includes(ponFilter.toLowerCase())) return false;
                    }
                    if (onuStateFilter === 'ONLINE' && st !== 'ONLINE' && st !== 'UP') return false;
                    if (onuStateFilter === 'OFFLINE' && (st === 'ONLINE' || st === 'UP')) return false;
                    if (onuStateFilter === 'LOS' && !st.includes('LOS')) return false;
                    if (onuVlanFilter && vlan !== onuVlanFilter) return false;
                    if (onuModelFilter && model !== onuModelFilter) return false;
                    if (onuRxFilter === 'optimal' && (isNaN(rx) || rx < -24 || rx > -8)) return false;
                    if (onuRxFilter === 'marginal' && (isNaN(rx) || rx >= -24 || rx < -27)) return false;
                    if (onuRxFilter === 'critical' && (isNaN(rx) || (rx >= -27 && rx <= -5))) return false;
                    if (onuRxFilter === 'noddm' && !isNaN(rx) && rx > -45 && rx < 0) return false;
                    if (q) {
                        const hay = `${o.customer_name || ''} ${o.name || ''} ${o.serial_number || ''} ${o.mac_address || ''} ${o.onu_id || ''}`.toLowerCase();
                        if (!hay.includes(q)) return false;
                    }
                    return true;
                });

                filtered.sort((a, b) => {
                    const rxA = a.rx_power_dbm != null ? parseFloat(a.rx_power_dbm) : (a.olt_rx_power_dbm != null ? parseFloat(a.olt_rx_power_dbm) : 999);
                    const rxB = b.rx_power_dbm != null ? parseFloat(b.rx_power_dbm) : (b.olt_rx_power_dbm != null ? parseFloat(b.olt_rx_power_dbm) : 999);
                    if (onuSort === 'rx_worst') return rxA - rxB;
                    if (onuSort === 'name') return String(a.customer_name || a.name || '').localeCompare(String(b.customer_name || b.name || ''));
                    if (onuSort === 'status') return String(a.status || '').localeCompare(String(b.status || ''));
                    return (Number(a.onu_index) || 0) - (Number(b.onu_index) || 0);
                });

                sumEl.textContent = `${filtered.length} ONUs${ponFilter ? ' · ' + ponFilter : ''}${onuRxFilter ? ' · ' + onuRxFilter : ''}`;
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
                }).join('')}</div>${filtered.length > 60 ? `<div class="m-muted" style="text-align:center;font-size:12px;margin-top:10px;">Showing 60 of ${filtered.length} — narrow filters to view more</div>` : ''}`;

                listEl.querySelectorAll('[data-onu-id]').forEach((el) => {
                    el.addEventListener('click', () => M.router.navigate(`#/olts/${oltId}/onu/${el.dataset.onuId}`));
                });
            }

            bodyEl.querySelector('#mOnuQ').addEventListener('input', (e) => { q = e.target.value.trim().toLowerCase(); paint(); });
            bodyEl.querySelectorAll('#mOnuState .m-chip').forEach((c) => {
                c.addEventListener('click', () => {
                    bodyEl.querySelectorAll('#mOnuState .m-chip').forEach((x) => x.classList.remove('is-active'));
                    c.classList.add('is-active');
                    onuStateFilter = c.dataset.st;
                    paint();
                });
            });
            filtBtn.addEventListener('click', () => {
                const pons = (overview && overview.pons) || [];
                const vlans = Array.from(new Set(onusCache.map((o) => String(o.primary_vlan ?? o.vlan_id ?? '')).filter(Boolean))).sort().slice(0, 14);
                const models = Array.from(new Set(onusCache.map((o) => String(o.model || '').trim()).filter((m) => m && m !== '-'))).sort().slice(0, 12);
                const sections = [
                    { key: 'pon', label: 'PON Port', value: ponFilter, options: [{ value: '', label: 'All PONs' }].concat(pons.map((p) => ({ value: p.name, label: p.name }))) },
                    { key: 'rx', label: 'Optical Rx Range', value: onuRxFilter, options: [{ value: '', label: 'All' }, { value: 'optimal', label: 'Optimal' }, { value: 'marginal', label: 'Marginal (-24..-27)' }, { value: 'critical', label: 'Critical (<-27)' }, { value: 'noddm', label: 'No DDM' }] },
                    { key: 'sort', label: 'Sort', value: onuSort, options: [{ value: 'rx_worst', label: 'Rx Worst First' }, { value: 'id', label: 'ONU ID' }, { value: 'name', label: 'Name' }, { value: 'status', label: 'Status' }] }
                ];
                if (vlans.length) sections.push({ key: 'vlan', label: 'VLAN', value: onuVlanFilter, options: [{ value: '', label: 'All' }].concat(vlans.map((v) => ({ value: v, label: v }))) });
                if (models.length) sections.push({ key: 'model', label: 'Model', value: onuModelFilter, options: [{ value: '', label: 'All' }].concat(models.map((m) => ({ value: m, label: m }))) });

                M.ui.openFilterSheet({
                    title: 'Filter & Sort ONUs',
                    sections,
                    onApply: (d) => {
                        ponFilter = d.pon || '';
                        onuRxFilter = d.rx || '';
                        onuSort = d.sort || 'rx_worst';
                        onuVlanFilter = d.vlan || '';
                        onuModelFilter = d.model || '';
                        paint();
                    },
                    onReset: () => {
                        ponFilter = ''; onuRxFilter = ''; onuVlanFilter = ''; onuModelFilter = ''; onuSort = 'rx_worst';
                        paint();
                    }
                });
            });
            paint();
        }

        function drawOptics() {
            const pons = (overview && overview.pons) || [];
            if (!pons.length) { bodyEl.innerHTML = M.ui.empty('bi-activity', 'No optical DDM data'); return; }
            const { esc } = M.ui;
            bodyEl.innerHTML = `
                <div class="m-card" style="margin-bottom:12px;">
                    <div class="m-sec-title" style="margin-bottom:8px;">Per-PON Optical Levels (dBm)</div>
                    <div style="height:170px;position:relative;"><canvas id="mOpticsChart"></canvas></div>
                </div>
                <div class="m-card-list">${pons.map((p) => `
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
                        ${p.sfp_serial || p.sfp_part_number ? `<div class="m-card-sub m-mono" style="margin-top:8px;">${esc([p.sfp_part_number, p.sfp_serial].filter(Boolean).join(' · '))}</div>` : ''}
                    </div>
                `).join('')}</div>
            `;
            const pal = M.charts.palette();
            M.charts.line(
                bodyEl.querySelector('#mOpticsChart'),
                pons.map((p) => p.name),
                [
                    { label: 'Tx (dBm)', data: pons.map((p) => p.tx_power_dbm), borderColor: pal.accent, backgroundColor: 'transparent', tension: 0.3 },
                    { label: 'Avg Rx', data: pons.map((p) => p.avg_rx_power_dbm), borderColor: pal.ok, backgroundColor: 'transparent', tension: 0.3 },
                    { label: 'Lowest Rx', data: pons.map((p) => p.lowest_rx_power_dbm), borderColor: pal.warn, backgroundColor: 'transparent', tension: 0.3 }
                ]
            );
        }

        async function drawMacs() {
            bodyEl.innerHTML = `<div class="m-search-row"><div class="m-search-wrap"><i class="bi bi-search"></i><input id="mMacQ" type="search" placeholder="Search MAC, VLAN, PON..."></div></div><div id="mMacList">${M.ui.skelList(4)}</div>`;
            const listEl = bodyEl.querySelector('#mMacList');
            let rows = [];
            function paint(q = '') {
                const { esc } = M.ui;
                const filtered = rows.filter((m) => !q || `${m.mac_address || m.mac || ''} ${m.vlan || ''} ${m.pon_port || m.pon_id || ''} ${m.vendor || ''}`.toLowerCase().includes(q));
                if (!filtered.length) { listEl.innerHTML = M.ui.empty('bi-diagram-2', 'No learned MACs found'); return; }
                listEl.innerHTML = `<div class="m-card-list">${filtered.slice(0, 60).map((m) => `
                    <div class="m-card m-card-tight" data-mac="${esc(m.mac_address || m.mac || '')}">
                        <div class="m-row">
                            <div class="m-card-title m-mono">${esc(m.mac_address || m.mac || '-')}</div>
                            ${m.vlan ? `<span class="m-pill">VLAN ${esc(m.vlan)}</span>` : ''}
                        </div>
                        <div class="m-card-sub">${esc(m.pon_port || m.pon_id || '')}${m.onu_index != null ? ' · ONU ' + m.onu_index : ''}${m.vendor ? ' · ' + esc(m.vendor) : ''}</div>
                    </div>
                `).join('')}</div>`;
                listEl.querySelectorAll('[data-mac]').forEach((el) => el.addEventListener('click', () => M.ui.copy(el.dataset.mac, 'MAC copied')));
            }
            try {
                const res = await M.api.get(`/api/network/olts/${oltId}/mac-table`);
                rows = res.entries || res.mac_table || res.macs || [];
                paint('');
            } catch (e) { listEl.innerHTML = M.ui.errorState(e.message); }
            bodyEl.querySelector('#mMacQ').addEventListener('input', (e) => paint(e.target.value.trim().toLowerCase()));
        }

        async function drawAutoFind() {
            bodyEl.innerHTML = `
                <div class="m-row" style="margin-bottom:10px;">
                    <span class="m-sec-title">Pending Auto-Find ONUs</span>
                    <button type="button" class="m-btn m-btn-sm" id="mAfScanBtn"><i class="bi bi-arrow-clockwise"></i>Scan</button>
                </div>
                <div id="mAfList">${M.ui.skelList(2)}</div>
            `;
            const listEl = bodyEl.querySelector('#mAfList');
            async function scan() {
                listEl.innerHTML = M.ui.skelList(2);
                try {
                    const res = await M.api.get(`/api/network/olts/${oltId}/autofind`);
                    const items = res.autofind_onus || res.items || [];
                    if (!items.length) { listEl.innerHTML = M.ui.empty('bi-inbox', 'No unregistered ONUs detected'); return; }
                    const { esc } = M.ui;
                    listEl.innerHTML = `<div class="m-card-list">${items.map((x) => `
                        <div class="m-card m-card-tight" data-sn="${esc(x.serial_number || x.mac_address || '')}">
                            <div class="m-row">
                                <div class="m-card-title m-mono">${esc(x.serial_number || x.mac_address || 'Unknown')}</div>
                                <span class="m-pill m-pill-warn">${esc(x.pon_port || x.pon_id || 'PON')}</span>
                            </div>
                            <div class="m-card-sub">${esc([x.model, x.loid, x.state].filter(Boolean).join(' · ') || 'Awaiting authorization')}</div>
                        </div>
                    `).join('')}</div>`;
                    listEl.querySelectorAll('[data-sn]').forEach((el) => el.addEventListener('click', () => M.ui.copy(el.dataset.sn, 'Serial copied')));
                } catch (e) { listEl.innerHTML = M.ui.errorState(e.message); }
            }
            bodyEl.querySelector('#mAfScanBtn').addEventListener('click', scan);
            scan();
        }

        async function drawAlarms() {
            const alarms = (overview && overview.alarms) || [];
            const { esc, statusClass, timeAgo, fmtUptime } = M.ui;
            let html = `<div class="m-sec-title" style="margin:0 2px 8px;">Active Alarms (${alarms.length})</div>`;
            html += alarms.length ? `<div class="m-card-list">${alarms.map((a) => {
                const sc = statusClass(a.severity);
                return `<div class="m-status-card st-${sc}" data-oa="${a.id}">
                    <div class="m-row"><div class="m-card-title">${esc(a.source || 'Alarm')}</div><span class="m-pill m-pill-${sc}">${esc(String(a.severity).toUpperCase())}</span></div>
                    <div class="m-card-body-text">${esc(a.message)}</div>
                    <div class="m-card-sub m-mono" style="margin-top:6px;">${esc(timeAgo(a.created_at))}</div>
                </div>`;
            }).join('')}</div>` : M.ui.empty('bi-check-circle', 'No active alarms on this OLT');

            html += `<div class="m-sec-title" style="margin:16px 2px 8px;">Downtime History</div><div id="mOltDtList">${M.ui.skelList(2)}</div>`;
            bodyEl.innerHTML = html;
            bodyEl.querySelectorAll('[data-oa]').forEach((el) => {
                el.addEventListener('click', () => {
                    const a = alarms.find((x) => x.id === Number(el.dataset.oa));
                    if (a && M.screens.alerts) M.screens.alerts.openAlertSheet(a, loadOverview);
                });
            });

            try {
                const res = await M.api.get(`/api/network/olts/${oltId}/downtime`);
                const logs = res.logs || res.downtime || res.history || [];
                const dtEl = bodyEl.querySelector('#mOltDtList');
                if (dtEl) {
                    dtEl.innerHTML = logs.length ? `<div class="m-card-list">${logs.slice(0, 15).map((l) => {
                        const lc = statusClass(l.status === 'OPEN' ? 'CRITICAL' : 'OK');
                        return `<div class="m-status-card st-${lc}">
                            <div class="m-row"><div class="m-card-title">${esc(l.cause || 'Reachability event')}</div><span class="m-pill m-pill-${lc}">${esc(l.status || '-')}</span></div>
                            <div class="m-meta-strip"><span>${timeAgo(l.started_at)}</span>${l.duration_seconds ? `<span>Duration <strong>${fmtUptime(l.duration_seconds)}</strong></span>` : ''}</div>
                        </div>`;
                    }).join('')}</div>` : M.ui.empty('bi-clock-history', 'No downtime events logged');
                }
            } catch (_) {
                const dtEl = bodyEl.querySelector('#mOltDtList');
                if (dtEl) dtEl.innerHTML = '';
            }
        }

        async function loadOverview() {
            const ck = `olt_ov_${oltId}`;
            const cachedOv = M.store.cacheGet(ck);
            if (cachedOv && !overview) {
                overview = cachedOv;
                drawHero();
                switchTab(activeTab);
            }
            try {
                overview = await M.api.get(`/api/mobile/olts/${oltId}/overview`);
                M.store.cacheSet(ck, overview);
                drawHero();
                switchTab(activeTab);
            } catch (e) {
                if (!overview) bodyEl.innerHTML = M.ui.errorState(e.message);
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
            const summaryTxt = `ONU: ${title}\nStatus: ${o.status}\nPON: ${o.pon_id || '-'}\nSerial: ${o.serial_number || '-'}\nRx: ${effRx != null ? effRx + ' dBm' : 'No DDM'}`;

            M.ui.setTopbar({
                title,
                subtitle: o.serial_number || '',
                back: true,
                actions: [
                    { icon: 'bi-share', label: 'Share', onClick: () => M.ui.share(title, summaryTxt) },
                    ...(o.serial_number ? [{ icon: 'bi-copy', label: 'Copy SN', onClick: () => M.ui.copy(o.serial_number, 'Serial copied') }] : [])
                ]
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
                                <div class="m-kv"><div class="m-kv-k">Firmware</div><div class="m-kv-v m-mono" style="font-size:12px;">${esc(o.firmware_version || '-')}</div></div>
                                <div class="m-kv"><div class="m-kv-k">MAC</div><div class="m-kv-v m-mono" style="font-size:12px;">${esc(o.mac_address || '-')}</div></div>
                                <div class="m-kv"><div class="m-kv-k">Uptime</div><div class="m-kv-v">${fmtUptime(o.uptime_seconds)}</div></div>
                                <div class="m-kv"><div class="m-kv-k">Last Seen</div><div class="m-kv-v">${timeAgo(o.last_seen_at || o.updated_at)}</div></div>
                                <div class="m-kv"><div class="m-kv-k">Temp / Volt</div><div class="m-kv-v">${o.temperature != null ? o.temperature + 'C' : '-'} / ${o.voltage != null ? o.voltage + 'V' : '-'}</div></div>
                                <div class="m-kv"><div class="m-kv-k">Bias</div><div class="m-kv-v">${o.bias_current != null ? o.bias_current + ' mA' : '-'}</div></div>
                                <div class="m-kv"><div class="m-kv-k">Down Reason</div><div class="m-kv-v">${esc(o.last_down_reason || o.offline_reason || '-')}</div></div>
                            </div>
                        </div>
                    </div>

                    <div style="display:flex;gap:8px;">
                        <button type="button" class="m-btn m-btn-sm" style="flex:1;" id="mOnuCopySn"><i class="bi bi-copy"></i>Copy Serial</button>
                        <button type="button" class="m-btn m-btn-sm" style="flex:1;" id="mOnuCopyMac"><i class="bi bi-copy"></i>Copy MAC</button>
                        <button type="button" class="m-btn m-btn-primary m-btn-sm" style="flex:1;" id="mOnuShare"><i class="bi bi-share"></i>Share</button>
                    </div>
                </div>
            `;
            container.querySelector('.m-acc-head')?.addEventListener('click', (e) => e.currentTarget.parentElement.classList.toggle('is-open'));
            container.querySelector('#mOnuCopySn')?.addEventListener('click', () => M.ui.copy(o.serial_number || '', 'Serial copied'));
            container.querySelector('#mOnuCopyMac')?.addEventListener('click', () => M.ui.copy(o.mac_address || '', 'MAC copied'));
            container.querySelector('#mOnuShare')?.addEventListener('click', () => M.ui.share(title, summaryTxt));
        } catch (err) {
            container.innerHTML = `<div class="m-screen">${M.ui.errorState(err.message)}</div>`;
        }
    }

    M.screens = M.screens || {};
    M.screens.olt = { renderOltFleet, renderOltDetail, renderOnuDetail };
})(window);
