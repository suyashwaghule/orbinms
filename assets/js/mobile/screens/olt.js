/* ==========================================================================
   OrbiNMS Mobile Screens - v3 Flagship OLT Analytics & Full ONU Graph Suite
   - Zero Desktop Tables
   - OLT Overview: Radial mini gauges, Donut, Per-PON Perf Chart, Uplink Perf
   - ONU List: Micro optical signal bars, trend deltas, distance chips
   - ONU Detail: Hero Rx Gauge, Optical History w/ thresholds, Laser Health,
     Traffic Speed/PPS/Peak + Hourly/Daily/Monthly GB Usage bars, Downtime Timeline
   - MACs Tab: Learned + Offline History toggle
   ========================================================================== */
(function (global) {
    'use strict';
    const M = global.OrbiMobile = global.OrbiMobile || {};

    function trendBadgeHtml(trend, deltaDb) {
        const t = String(trend || '').toUpperCase();
        const d = deltaDb != null && isFinite(Number(deltaDb)) ? Number(deltaDb) : null;
        if (t === 'CRITICAL_DROP') return `<span class="m-delta m-delta-down"><i class="bi bi-arrow-down-right"></i>${d != null ? d.toFixed(1) + ' dB' : 'Drop'}</span>`;
        if (t === 'DEGRADING') return `<span class="m-delta m-delta-down"><i class="bi bi-graph-down"></i>${d != null ? d.toFixed(1) + ' dB' : 'Drift'}</span>`;
        if (t === 'IMPROVING') return `<span class="m-delta m-delta-up"><i class="bi bi-arrow-up-right"></i>${d != null ? '+' + Math.abs(d).toFixed(1) + ' dB' : 'Better'}</span>`;
        return '';
    }

    function microRxBarHtml(dbm) {
        const n = parseFloat(dbm);
        if (!isFinite(n) || n <= -45 || n >= 0) return '';
        const pct = Math.max(4, Math.min(96, ((n - (-32)) / (-4 - (-32))) * 100));
        const col = n < -27 || n > -5 ? 'var(--err)' : (n < -24 || n > -8 ? 'var(--warn)' : 'var(--ok)');
        return `<div class="m-bar" style="height:4px;margin-top:6px;"><span style="width:${pct.toFixed(1)}%;background:${col};"></span></div>`;
    }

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
            const { esc, statusClass, deviceAvatarHtml } = M.ui;
            const filtered = all.filter((o) => {
                if (arch && !String(o.device_type || o.technology || '').toLowerCase().includes(arch)) return false;
                if (q) {
                    const hay = `${o.name || ''} ${o.ip_address || ''} ${o.vendor || ''} ${o.site || ''}`.toLowerCase();
                    if (!hay.includes(q)) return false;
                }
                return true;
            });
            if (!filtered.length) { listEl.innerHTML = M.ui.empty('bi-router', 'No OLTs found'); return; }
            listEl.innerHTML = `<div class="m-card-list">${filtered.map((o) => {
                const sc = statusClass(o.status);
                const tot = Number(o.total_onus || 0);
                const on = Number(o.online_onus || 0);
                const off = Math.max(0, tot - on);
                const onPct = tot > 0 ? Math.round((on / tot) * 100) : 0;
                const offPct = tot > 0 ? Math.max(0, 100 - onPct) : 0;
                const archLbl = String(o.device_type || 'GPON').toUpperCase();
                return `<div class="m-bento-card" data-olt-id="${o.id}">
                    <div class="m-row" style="align-items:flex-start;">
                        <div class="m-row-start" style="min-width:0;flex:1;">
                            ${deviceAvatarHtml('olt')}
                            <div style="min-width:0;flex:1;">
                                <div class="m-card-title">${esc(o.name)}</div>
                                <div class="m-card-sub m-mono">${esc(o.ip_address)} · ${esc(archLbl)}${o.vendor ? ' · ' + esc(o.vendor) : ''}</div>
                            </div>
                        </div>
                        <span class="m-pill m-pill-${sc}">${esc(String(o.status || 'UNKNOWN').toUpperCase())}</span>
                    </div>
                    <div class="m-bar" style="height:6px;margin-top:10px;">
                        <span style="width:${onPct}%;background:var(--ok);"></span>
                        <span style="width:${offPct}%;background:var(--err);"></span>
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
                <div id="mOltHero">${M.ui.skelHero()}</div>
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
            const { esc, statusClass, fmtUptime, deviceAvatarHtml } = M.ui;
            const sc = statusClass(o.status);
            const cpu = Number(o.cpu_usage || 0);
            const mem = Number(o.memory_usage || 0);
            const temp = o.temperature != null ? Number(o.temperature) : null;
            const cpuCol = cpu >= 85 ? 'var(--err)' : (cpu >= 65 ? 'var(--warn)' : 'var(--accent)');
            const memCol = mem >= 85 ? 'var(--err)' : (mem >= 70 ? 'var(--warn)' : 'var(--info)');
            const tempCol = temp != null && temp >= 65 ? 'var(--err)' : (temp != null && temp >= 52 ? 'var(--warn)' : 'var(--ok)');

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
                <div class="m-bento-hero" style="margin-bottom:12px;">
                    <div class="m-row" style="margin-bottom:12px;">
                        <div class="m-row-start" style="min-width:0;flex:1;">
                            ${deviceAvatarHtml('olt')}
                            <div style="min-width:0;">
                                <div style="font-size:15.5px;font-weight:800;" class="m-truncate">${esc(o.vendor || 'OLT')} ${esc(o.model || '')}</div>
                                <div class="m-card-sub m-mono">${esc(o.ip_address)}${o.site ? ' · ' + esc(o.site) : ''}</div>
                            </div>
                        </div>
                        <span class="m-pill m-pill-${sc}">${esc(o.status)}</span>
                    </div>
                    <div class="m-bento-3" style="margin-bottom:10px;align-items:center;">
                        ${M.charts.miniGaugeSvg(cpu, 'CPU', cpuCol)}
                        ${M.charts.miniGaugeSvg(mem, 'Memory', memCol)}
                        ${temp != null ? M.charts.miniGaugeSvg(Math.min(100, temp), 'Temp', tempCol, `${temp}C`) : M.charts.miniGaugeSvg(0, 'Latency', 'var(--ok)', `${o.latency_ms}ms`)}
                    </div>
                    <div class="m-stat-strip">
                        <div class="m-stat-cell"><div class="m-stat-k">Latency</div><div class="m-stat-v">${o.latency_ms} ms</div></div>
                        <div class="m-stat-cell"><div class="m-stat-k">Uptime</div><div class="m-stat-v">${fmtUptime(o.uptime_seconds)}</div></div>
                        <div class="m-stat-cell"><div class="m-stat-k">Last Poll</div><div class="m-stat-v">${M.ui.timeAgo(o.last_polled_at)}</div></div>
                    </div>
                </div>
            `;
        }

        function drawOverview() {
            if (!overview) return;
            const o = overview.olt;
            const p = M.charts.palette();
            let ponTf = '24h';
            let ponMode = 'speed';

            bodyEl.innerHTML = `
                <div class="m-bento" style="margin-bottom:12px;">
                    <div class="m-bento-card" id="mOltGoAll"><div class="m-kpi-label"><span>Total ONUs</span></div><div class="m-kpi-val">${o.total_onus}</div></div>
                    <div class="m-bento-card" id="mOltGoOn"><div class="m-kpi-label"><span>Online</span><span class="m-dot m-dot-ok"></span></div><div class="m-kpi-val" style="color:var(--ok);">${o.online_onus}</div></div>
                    <div class="m-bento-card" id="mOltGoOff"><div class="m-kpi-label"><span>Offline</span><span class="m-dot m-dot-err"></span></div><div class="m-kpi-val" style="color:${o.offline_onus > 0 ? 'var(--err)' : 'var(--text-primary)'};">${o.offline_onus}</div></div>
                    <div class="m-bento-card" id="mOltGoLos"><div class="m-kpi-label"><span>LOS</span><span class="m-dot m-dot-warn"></span></div><div class="m-kpi-val" style="color:${o.los_onus > 0 ? 'var(--warn)' : 'var(--text-primary)'};">${o.los_onus}</div></div>
                </div>

                <div class="m-chart-card">
                    <div class="m-chart-head">
                        <div>
                            <div class="m-chart-title">ONU Distribution</div>
                            <div class="m-chart-sub">Real-time operational state</div>
                        </div>
                    </div>
                    <div style="display:flex;align-items:center;gap:18px;">
                        <div style="width:112px;height:112px;position:relative;flex-shrink:0;">
                            <canvas id="mOltDonut"></canvas>
                            <div class="m-ring-label" style="font-size:16px;">${o.total_onus}</div>
                        </div>
                        <div style="flex:1;display:flex;flex-direction:column;gap:8px;font-size:13px;">
                            <div class="m-row"><span><span class="m-dot m-dot-ok" style="display:inline-block;margin-right:6px;"></span>Online</span><strong class="m-num">${o.online_onus}</strong></div>
                            <div class="m-row"><span><span class="m-dot m-dot-err" style="display:inline-block;margin-right:6px;"></span>Offline</span><strong class="m-num">${Math.max(0, o.offline_onus - o.los_onus)}</strong></div>
                            <div class="m-row"><span><span class="m-dot m-dot-warn" style="display:inline-block;margin-right:6px;"></span>LOS</span><strong class="m-num">${o.los_onus}</strong></div>
                        </div>
                    </div>
                </div>

                <div class="m-chart-card" id="mOltOptDistCard">
                    <div class="m-chart-head">
                        <div>
                            <div class="m-chart-title">Optical Health Distribution</div>
                            <div class="m-chart-sub" id="mOltOptDistSub">Tap a band to filter ONUs</div>
                        </div>
                    </div>
                    <div id="mOltOptDistBody" class="m-muted" style="font-size:12px;">Analyzing optical levels...</div>
                </div>

                <div class="m-chart-card">
                    <div class="m-chart-head">
                        <div>
                            <div class="m-chart-title">Per-PON Performance</div>
                            <div class="m-chart-sub">Aggregate throughput, utilization &amp; errors</div>
                        </div>
                        ${M.charts.timeframePillsHtml(ponTf, ['1h', '6h', '24h', '7d'])}
                    </div>
                    <div class="m-chips" id="mPonMetricMode" style="margin-bottom:8px;padding-bottom:0;">
                        <button type="button" class="m-chip is-active" data-pm="speed">Speed (Mbps)</button>
                        <button type="button" class="m-chip" data-pm="util">Util (%)</button>
                        <button type="button" class="m-chip" data-pm="err">Errors</button>
                    </div>
                    <div id="mPonPerfWrap" class="m-chart-box"><canvas id="mPonPerfChart"></canvas></div>
                </div>

                <div class="m-chart-card" id="mUplinkCard">
                    <div class="m-chart-head">
                        <div>
                            <div class="m-chart-title">Uplink Interfaces</div>
                            <div class="m-chart-sub">Live throughput &amp; CRC health</div>
                        </div>
                    </div>
                    <div id="mUplinkBody" class="m-muted" style="font-size:12.5px;">Loading uplinks...</div>
                </div>

                <div class="m-bento-card">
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

            async function loadPonPerf() {
                const wrap = bodyEl.querySelector('#mPonPerfWrap');
                if (!wrap) return;
                try {
                    const res = await M.api.get(`/api/network/olts/${oltId}/pon-performance-history?timeframe=${ponTf}`);
                    const hist = res.history || res.timeline || [];
                    if (!hist.length) {
                        wrap.innerHTML = `<div class="m-empty" style="padding:28px 10px;"><i class="bi bi-graph-up"></i>No PON performance samples yet</div>`;
                        return;
                    }
                    wrap.innerHTML = `<canvas id="mPonPerfChart"></canvas>`;
                    const cv = wrap.querySelector('#mPonPerfChart');
                    const labels = hist.map((x) => M.charts.fmtTsLabel(x.created_at, ponTf));
                    if (ponMode === 'speed') {
                        M.charts.areaChart(cv, labels, [
                            { label: 'Down Mbps', data: hist.map((x) => x.down_speed_mbps || 0), color: p.accent },
                            { label: 'Up Mbps', data: hist.map((x) => x.up_speed_mbps || 0), color: p.info }
                        ]);
                    } else if (ponMode === 'util') {
                        M.charts.areaChart(cv, labels, [
                            { label: 'Down %', data: hist.map((x) => x.down_util_pct || 0), color: p.warn },
                            { label: 'Up %', data: hist.map((x) => x.up_util_pct || 0), color: p.ok }
                        ], { yMin: 0, yMax: 100 });
                    } else {
                        M.charts.barChart(cv, labels, [
                            { label: 'CRC', data: hist.map((x) => x.crc_errors || 0), color: p.err },
                            { label: 'Drops', data: hist.map((x) => x.drops || 0), color: p.warn }
                        ], { stacked: true });
                    }
                } catch (_) {
                    wrap.innerHTML = `<div class="m-empty" style="padding:24px 10px;"><i class="bi bi-info-circle"></i>PON history unavailable</div>`;
                }
            }

            async function loadUplinks() {
                const ub = bodyEl.querySelector('#mUplinkBody');
                if (!ub) return;
                try {
                    const res = await M.api.get(`/api/network/olts/${oltId}/uplink-performance`);
                    const items = res.uplink_performance || [];
                    if (!items.length) {
                        ub.innerHTML = '<div class="m-muted" style="font-size:12px;">No uplink telemetry reported by this OLT.</div>';
                        return;
                    }
                    ub.innerHTML = items.slice(0, 6).map((u) => `
                        <div class="m-row" style="padding:8px 0;border-bottom:1px solid var(--border-hairline);">
                            <div>
                                <div class="m-mono" style="font-size:12.5px;font-weight:700;">${M.ui.esc(u.port_name || u.name || u.interface || 'Uplink')}</div>
                                <div class="m-muted" style="font-size:11px;">CRC: ${u.crc_errors ?? 0} · Drops: ${u.drops ?? 0}</div>
                            </div>
                            <div style="text-align:right;font-size:12px;" class="m-num">
                                <div style="color:var(--ok);">Rx ${u.rx_rate_mbps ?? u.in_mbps ?? 0}M</div>
                                <div style="color:var(--info);">Tx ${u.tx_rate_mbps ?? u.out_mbps ?? 0}M</div>
                            </div>
                        </div>`).join('');
                } catch (_) {
                    ub.innerHTML = '<div class="m-muted" style="font-size:12px;">Uplink performance unavailable.</div>';
                }
            }

            bodyEl.querySelectorAll('.m-tf-pill').forEach((btn) => btn.addEventListener('click', () => {
                bodyEl.querySelectorAll('.m-tf-pill').forEach((x) => x.classList.remove('is-active'));
                btn.classList.add('is-active');
                ponTf = btn.dataset.tf;
                loadPonPerf();
            }));
            bodyEl.querySelectorAll('#mPonMetricMode .m-chip').forEach((btn) => btn.addEventListener('click', () => {
                bodyEl.querySelectorAll('#mPonMetricMode .m-chip').forEach((x) => x.classList.remove('is-active'));
                btn.classList.add('is-active');
                ponMode = btn.dataset.pm;
                loadPonPerf();
            }));
            async function loadOptDist() {
                const body = bodyEl.querySelector('#mOltOptDistBody');
                if (!body) return;
                try {
                    if (!onusCache) {
                        const res = await M.api.get(`/api/network/olts/${oltId}/onus`);
                        const arr = res.onus || res.items || res || [];
                        onusCache = Array.isArray(arr) ? arr : [];
                    }
                    let opt = 0, marg = 0, crit = 0, noddm = 0;
                    onusCache.forEach((x) => {
                        const rx = x.rx_power_dbm != null ? parseFloat(x.rx_power_dbm) : (x.olt_rx_power_dbm != null ? parseFloat(x.olt_rx_power_dbm) : NaN);
                        if (!isFinite(rx) || rx <= -45 || rx >= 0) noddm++;
                        else if (rx < -27 || rx > -5) crit++;
                        else if (rx < -24 || rx > -8) marg++;
                        else opt++;
                    });
                    const tot = Math.max(1, opt + marg + crit + noddm);
                    body.innerHTML = `
                        <div class="m-bar" style="height:10px;border-radius:99px;margin-bottom:10px;">
                            <span style="width:${((opt / tot) * 100).toFixed(1)}%;background:var(--ok);"></span>
                            <span style="width:${((marg / tot) * 100).toFixed(1)}%;background:var(--warn);"></span>
                            <span style="width:${((crit / tot) * 100).toFixed(1)}%;background:var(--err);"></span>
                            <span style="width:${((noddm / tot) * 100).toFixed(1)}%;background:var(--text-muted);opacity:0.45;"></span>
                        </div>
                        <div class="m-bento" style="grid-template-columns:repeat(4,minmax(0,1fr));gap:6px;margin-bottom:0;">
                            <button type="button" class="m-bento-card" data-rx-jump="optimal" style="padding:7px 4px;text-align:center;background:var(--ok-bg);border-color:transparent;"><div style="font-size:10px;font-weight:700;color:var(--ok);">OPT</div><div class="m-num" style="font-size:15px;font-weight:800;color:var(--ok);">${opt}</div></button>
                            <button type="button" class="m-bento-card" data-rx-jump="marginal" style="padding:7px 4px;text-align:center;background:var(--warn-bg);border-color:transparent;"><div style="font-size:10px;font-weight:700;color:var(--warn);">WARN</div><div class="m-num" style="font-size:15px;font-weight:800;color:var(--warn);">${marg}</div></button>
                            <button type="button" class="m-bento-card" data-rx-jump="critical" style="padding:7px 4px;text-align:center;background:var(--err-bg);border-color:transparent;"><div style="font-size:10px;font-weight:700;color:var(--err);">CRIT</div><div class="m-num" style="font-size:15px;font-weight:800;color:var(--err);">${crit}</div></button>
                            <button type="button" class="m-bento-card" data-rx-jump="noddm" style="padding:7px 4px;text-align:center;background:var(--bg-subtle);border-color:transparent;"><div style="font-size:10px;font-weight:700;" class="m-muted">N/A</div><div class="m-num" style="font-size:15px;font-weight:800;">${noddm}</div></button>
                        </div>`;
                    body.querySelectorAll('[data-rx-jump]').forEach((b) => b.addEventListener('click', () => {
                        ponFilter = '';
                        onuStateFilter = '';
                        onuRxFilter = b.dataset.rxJump;
                        switchTab('onus');
                    }));
                } catch (_) {
                    body.innerHTML = '<div class="m-muted" style="font-size:12px;">Optical summary unavailable.</div>';
                }
            }

            loadOptDist();
            loadPonPerf();
            loadUplinks();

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
                return `<div class="m-bento-card" data-pon-name="${esc(p.name)}" style="border-left:3px solid var(--${sc === 'ok' ? 'ok' : (sc === 'err' ? 'err' : 'warn')});">
                    <div class="m-row">
                        <div class="m-card-title m-mono">${esc(p.name)}</div>
                        <span class="m-pill m-pill-${sc}">${esc(p.oper_status)}</span>
                    </div>
                    <div class="m-bar" style="height:6px;margin:9px 0 0;"><span style="width:${pct}%;background:var(--ok);"></span></div>
                    <div class="m-stat-strip" style="margin-top:10px;padding-top:8px;">
                        <div class="m-stat-cell"><div class="m-stat-k">Online</div><div class="m-stat-v">${p.online_onus}/${p.registered_onus}</div></div>
                        <div class="m-stat-cell"><div class="m-stat-k">LOS</div><div class="m-stat-v" style="color:${p.los_count > 0 ? 'var(--err)' : 'inherit'};">${p.los_count}</div></div>
                        <div class="m-stat-cell"><div class="m-stat-k">Avg Rx</div><div class="m-stat-v">${p.avg_rx_power_dbm != null ? p.avg_rx_power_dbm + ' dBm' : '-'}</div></div>
                    </div>
                    <div class="m-meta-strip">
                        <span>Tx <strong>${p.tx_power_dbm != null ? p.tx_power_dbm + ' dBm' : '-'}</strong></span>
                        ${p.lowest_rx_power_dbm != null ? `<span>Lowest <strong>${p.lowest_rx_power_dbm} dBm</strong></span>` : ''}
                        ${p.temperature_c != null ? `<span>Temp <strong>${p.temperature_c}C</strong></span>` : ''}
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

                sumEl.textContent = `${filtered.length} ONUs${ponFilter ? ' · ' + ponFilter : ''}${onuRxFilter ? ' · ' + onuRxFilter : ''} · Tap for optical & traffic graphs`;
                if (!filtered.length) { listEl.innerHTML = M.ui.empty('bi-router', 'No ONUs match filters'); return; }
                listEl.innerHTML = `<div class="m-card-list">${filtered.slice(0, 60).map((o) => {
                    const sc = statusClass(o.status);
                    const effRx = o.rx_power_dbm != null ? o.rx_power_dbm : o.olt_rx_power_dbm;
                    const rc = effRx != null ? rxClass(effRx) : '';
                    const sub = o.customer_name || o.name || o.onu_id || `ONU ${o.onu_index}`;
                    const tBadge = trendBadgeHtml(o.rx_power_trend, o.rx_power_delta_db);
                    return `<div class="m-bento-card" data-onu-id="${o.id || o.onu_index}" style="border-left:3px solid var(--${sc === 'ok' ? 'ok' : (sc === 'err' ? 'err' : 'warn')});">
                        <div class="m-row">
                            <div class="m-card-title" style="flex:1;">${esc(sub)}</div>
                            ${effRx != null ? `<span class="m-pill m-pill-${rc || 'info'} m-num">${Number(effRx).toFixed(2)} dBm</span>` : `<span class="m-pill m-pill-${sc}">${esc(String(o.status || '').toUpperCase())}</span>`}
                            <i class="bi bi-chevron-right m-muted" style="font-size:12px;"></i>
                        </div>
                        <div class="m-card-sub m-mono">${esc(o.pon_id || '')} · ${esc(o.serial_number || o.info || '-')}${o.distance_m ? ` · ${o.distance_m}m` : ''}</div>
                        ${effRx != null ? microRxBarHtml(effRx) : ''}
                        ${tBadge ? `<div style="margin-top:6px;">${tBadge}</div>` : ''}
                    </div>`;
                }).join('')}</div>${filtered.length > 60 ? `<div class="m-muted" style="text-align:center;font-size:12px;margin-top:10px;">Showing 60 of ${filtered.length} - narrow filters to view more</div>` : ''}`;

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
            let optMode = 'pon';
            const pons = (overview && overview.pons) || [];
            const { esc } = M.ui;

            bodyEl.innerHTML = `
                <div class="m-chips" id="mOptSourceTabs" style="margin-bottom:10px;">
                    <button type="button" class="m-chip is-active" data-os="pon">PON SFPs (${pons.length})</button>
                    <button type="button" class="m-chip" data-os="uplink">Uplink SFPs</button>
                </div>
                <div id="mOptSourceBody"></div>
            `;
            const outEl = bodyEl.querySelector('#mOptSourceBody');

            function sfpCardHtml(p, title) {
                const temp = p.temperature_c != null ? Number(p.temperature_c) : null;
                const volt = p.voltage_v != null ? Number(p.voltage_v) : null;
                const bias = p.bias_current_ma != null ? Number(p.bias_current_ma) : null;
                const tPct = temp != null ? Math.max(4, Math.min(100, (temp / 85) * 100)) : 0;
                const vPct = volt != null ? Math.max(4, Math.min(100, ((volt - 2.8) / 0.8) * 100)) : 0;
                const bPct = bias != null ? Math.max(4, Math.min(100, (bias / 90) * 100)) : 0;
                const tCol = temp != null && temp >= 65 ? 'var(--err)' : (temp != null && temp >= 52 ? 'var(--warn)' : 'var(--ok)');
                return `
                    <div class="m-bento-card">
                        <div class="m-row" style="margin-bottom:8px;">
                            <div class="m-card-title m-mono">${esc(title)}</div>
                            <span class="m-pill">${esc(p.sfp_vendor || p.vendor || p.wavelength || 'SFP')}</span>
                        </div>
                        <div class="m-stat-strip" style="margin-bottom:8px;">
                            <div class="m-stat-cell"><div class="m-stat-k">Tx dBm</div><div class="m-stat-v" style="color:var(--accent);">${p.tx_power_dbm != null ? p.tx_power_dbm : '-'}</div></div>
                            <div class="m-stat-cell"><div class="m-stat-k">Rx dBm</div><div class="m-stat-v" style="color:var(--ok);">${p.avg_rx_power_dbm ?? p.rx_power_dbm ?? '-'}</div></div>
                            <div class="m-stat-cell"><div class="m-stat-k">Low Rx</div><div class="m-stat-v" style="color:var(--warn);">${p.lowest_rx_power_dbm != null ? p.lowest_rx_power_dbm : '-'}</div></div>
                        </div>
                        <div style="display:flex;flex-direction:column;gap:6px;">
                            ${temp != null ? `<div><div class="m-row" style="font-size:11px;margin-bottom:2px;"><span class="m-muted">Temp</span><strong class="m-num">${temp} C</strong></div><div class="m-bar" style="height:4px;"><span style="width:${tPct.toFixed(0)}%;background:${tCol};"></span></div></div>` : ''}
                            ${volt != null ? `<div><div class="m-row" style="font-size:11px;margin-bottom:2px;"><span class="m-muted">Voltage</span><strong class="m-num">${volt} V</strong></div><div class="m-bar" style="height:4px;"><span style="width:${vPct.toFixed(0)}%;background:var(--info);"></span></div></div>` : ''}
                            ${bias != null ? `<div><div class="m-row" style="font-size:11px;margin-bottom:2px;"><span class="m-muted">Laser Bias</span><strong class="m-num">${bias} mA</strong></div><div class="m-bar" style="height:4px;"><span style="width:${bPct.toFixed(0)}%;background:var(--accent);"></span></div></div>` : ''}
                        </div>
                        ${p.sfp_serial || p.sfp_part_number ? `<div class="m-card-sub m-mono" style="margin-top:8px;">${esc([p.sfp_part_number, p.sfp_serial].filter(Boolean).join(' · '))}</div>` : ''}
                    </div>`;
            }

            async function paintOptics() {
                const pal = M.charts.palette();
                if (optMode === 'pon') {
                    if (!pons.length) { outEl.innerHTML = M.ui.empty('bi-activity', 'No optical DDM data'); return; }
                    outEl.innerHTML = `
                        <div class="m-chart-card">
                            <div class="m-chart-head">
                                <div>
                                    <div class="m-chart-title">Per-PON Optical Levels (dBm)</div>
                                    <div class="m-chart-sub">Tx, average Rx, and weakest subscriber Rx</div>
                                </div>
                            </div>
                            <div class="m-chart-box"><canvas id="mOpticsChart"></canvas></div>
                        </div>
                        <div class="m-card-list">${pons.map((p) => sfpCardHtml(p, p.name)).join('')}</div>
                    `;
                    M.charts.barChart(
                        outEl.querySelector('#mOpticsChart'),
                        pons.map((p) => p.name),
                        [
                            { label: 'Tx (dBm)', data: pons.map((p) => p.tx_power_dbm), color: pal.accent },
                            { label: 'Avg Rx', data: pons.map((p) => p.avg_rx_power_dbm), color: pal.ok },
                            { label: 'Lowest Rx', data: pons.map((p) => p.lowest_rx_power_dbm), color: pal.warn }
                        ]
                    );
                } else {
                    outEl.innerHTML = M.ui.skelList(2);
                    try {
                        const res = await M.api.get(`/api/network/olts/${oltId}/uplink-optics`);
                        const sfps = res.uplink_sfps || [];
                        if (!sfps.length) {
                            outEl.innerHTML = M.ui.empty('bi-ethernet', 'No uplink SFP+ DDM transceivers reported');
                            return;
                        }
                        outEl.innerHTML = `<div class="m-card-list">${sfps.map((s) => sfpCardHtml({
                            tx_power_dbm: s.tx_power_dbm ?? s.tx_power,
                            rx_power_dbm: s.rx_power_dbm ?? s.rx_power,
                            temperature_c: s.temperature_c ?? s.temperature,
                            voltage_v: s.voltage_v ?? s.voltage,
                            bias_current_ma: s.bias_current_ma ?? s.bias_current,
                            sfp_vendor: s.vendor || s.sfp_vendor,
                            sfp_serial: s.serial_number || s.sfp_serial,
                            sfp_part_number: s.part_number || s.sfp_part_number,
                            wavelength: s.wavelength
                        }, s.port_name || s.name || s.interface || 'Uplink SFP+')).join('')}</div>`;
                    } catch (_) {
                        outEl.innerHTML = M.ui.empty('bi-info-circle', 'Uplink optical telemetry unavailable');
                    }
                }
            }

            bodyEl.querySelectorAll('#mOptSourceTabs .m-chip').forEach((b) => b.addEventListener('click', () => {
                bodyEl.querySelectorAll('#mOptSourceTabs .m-chip').forEach((x) => x.classList.remove('is-active'));
                b.classList.add('is-active');
                optMode = b.dataset.os;
                paintOptics();
            }));
            paintOptics();
        }

        async function drawMacs() {
            let mode = 'learned';
            bodyEl.innerHTML = `
                <div class="m-chips" id="mMacMode" style="margin-bottom:8px;">
                    <button type="button" class="m-chip is-active" data-mm="learned">Learned MACs</button>
                    <button type="button" class="m-chip" data-mm="offline">Offline History</button>
                </div>
                <div class="m-search-row"><div class="m-search-wrap"><i class="bi bi-search"></i><input id="mMacQ" type="search" placeholder="Search MAC, VLAN, PON..."></div></div>
                <div id="mMacList">${M.ui.skelList(4)}</div>
            `;
            const listEl = bodyEl.querySelector('#mMacList');
            let rows = [];
            let q = '';

            function paint() {
                const { esc, timeAgo } = M.ui;
                const filtered = rows.filter((m) => !q || `${m.mac_address || m.mac || ''} ${m.vlan || ''} ${m.pon_port || m.pon_id || ''} ${m.vendor || ''}`.toLowerCase().includes(q));
                if (!filtered.length) { listEl.innerHTML = M.ui.empty('bi-diagram-2', mode === 'offline' ? 'No offline MAC history' : 'No learned MACs found'); return; }
                listEl.innerHTML = `<div class="m-card-list">${filtered.slice(0, 60).map((m) => `
                    <div class="m-bento-card" data-mac="${esc(m.mac_address || m.mac || '')}">
                        <div class="m-row">
                            <div class="m-card-title m-mono">${esc(m.mac_address || m.mac || '-')}</div>
                            ${mode === 'offline'
                                ? `<span class="m-pill m-pill-err">${esc(String(m.status || 'OFFLINE').toUpperCase())}</span>`
                                : (m.vlan ? `<span class="m-pill">VLAN ${esc(m.vlan)}</span>` : '')}
                        </div>
                        <div class="m-card-sub">${esc(m.pon_port || m.pon_id || '')}${m.onu_index != null ? ' · ONU ' + m.onu_index : ''}${m.vendor ? ' · ' + esc(m.vendor) : ''}${m.offline_at ? ' · ' + esc(timeAgo(m.offline_at)) : ''}</div>
                    </div>
                `).join('')}</div>`;
                listEl.querySelectorAll('[data-mac]').forEach((el) => el.addEventListener('click', () => M.ui.copy(el.dataset.mac, 'MAC copied')));
            }

            async function load() {
                listEl.innerHTML = M.ui.skelList(3);
                try {
                    if (mode === 'offline') {
                        const res = await M.api.get(`/api/network/olts/${oltId}/mac-offline-history?per_page=50`);
                        rows = res.items || [];
                    } else {
                        const res = await M.api.get(`/api/network/olts/${oltId}/mac-table`);
                        rows = res.entries || res.mac_table || res.macs || [];
                    }
                    paint();
                } catch (e) { listEl.innerHTML = M.ui.errorState(e.message); }
            }

            bodyEl.querySelectorAll('#mMacMode .m-chip').forEach((c) => c.addEventListener('click', () => {
                bodyEl.querySelectorAll('#mMacMode .m-chip').forEach((x) => x.classList.remove('is-active'));
                c.classList.add('is-active');
                mode = c.dataset.mm;
                load();
            }));
            bodyEl.querySelector('#mMacQ').addEventListener('input', (e) => { q = e.target.value.trim().toLowerCase(); paint(); });
            load();
        }

        async function drawAutoFind() {
            bodyEl.innerHTML = `
                <div class="m-row" style="margin-bottom:10px;">
                    <span class="m-sec-title" style="margin:0;">Pending Auto-Find ONUs</span>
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
                        <div class="m-bento-card" data-sn="${esc(x.serial_number || x.mac_address || '')}">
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
                return `<div class="m-bento-card" data-oa="${a.id}" style="border-left:3px solid var(--${sc === 'err' ? 'err' : (sc === 'warn' ? 'warn' : 'info')});">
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
                const res = await M.api.get(`/api/network/olts/${oltId}/downtime-history?per_page=15`);
                const logs = res.items || res.logs || res.downtime || [];
                const dtEl = bodyEl.querySelector('#mOltDtList');
                if (dtEl) {
                    dtEl.innerHTML = logs.length ? `<div class="m-card-list">${logs.slice(0, 15).map((l) => {
                        const lc = statusClass(l.status === 'OPEN' || l.status === 'ongoing' ? 'CRITICAL' : 'OK');
                        return `<div class="m-bento-card" style="border-left:3px solid var(--${lc === 'err' ? 'err' : 'ok'});">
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

    // ----------------------------------------------------------------------
    // FLAGSHIP ONU DETAIL SCREEN (Optical, Laser Health, Traffic, GB Usage, Downtime)
    // ----------------------------------------------------------------------
    async function renderOnuDetail({ container, params }) {
        const { id: oltId, onuId } = params;
        M.ui.setTopbar({ title: 'ONU Detail', back: true });
        container.innerHTML = `<div class="m-screen">${M.ui.skelHero()}${M.ui.skelChart()}${M.ui.skelChart()}</div>`;

        let o = null;
        let activeOutage = null;
        try {
            const summ = await M.api.get(`/api/mobile/onus/${onuId}/summary`);
            o = summ.onu;
            activeOutage = summ.active_outage;
        } catch (_) {
            try {
                const res = await M.api.get(`/api/network/olts/${oltId}/onus`);
                const list = res.onus || res.items || res || [];
                o = list.find((x) => String(x.id) === String(onuId) || String(x.onu_index) === String(onuId));
            } catch (err) {
                container.innerHTML = `<div class="m-screen">${M.ui.errorState(err.message)}</div>`;
                return;
            }
        }
        if (!o) { container.innerHTML = `<div class="m-screen">${M.ui.empty('bi-router', 'ONU not found')}</div>`; return; }

        const { esc, statusClass, rxClass, fmtUptime, timeAgo } = M.ui;
        const sc = statusClass(o.status);
        const effRx = o.rx_power_dbm != null ? o.rx_power_dbm : o.olt_rx_power_dbm;
        const rc = effRx != null ? rxClass(effRx) : '';
        const title = o.customer_name || o.name || `ONU ${o.onu_index}`;
        const ponLabel = o.pon_name || o.pon_id || '';
        const summaryTxt = `ONU: ${title}\nStatus: ${o.status}\nPON: ${ponLabel || '-'}\nSerial: ${o.serial_number || '-'}\nRx: ${effRx != null ? effRx + ' dBm' : 'No DDM'}`;
        const realOnuId = o.id || onuId;

        M.ui.setTopbar({
            title,
            subtitle: o.serial_number || '',
            back: true,
            actions: [
                { icon: 'bi-share', label: 'Share', onClick: () => M.ui.share(title, summaryTxt) },
                ...(o.serial_number ? [{ icon: 'bi-copy', label: 'Copy SN', onClick: () => M.ui.copy(o.serial_number, 'Serial copied') }] : [])
            ]
        });

        let optTf = '24h';
        let laserMetric = 'temperature';
        let trTf = '24h';
        let trMode = 'speed';
        let gbGran = 'hourly';

        container.innerHTML = `
            <div class="m-screen">
                <!-- 1. Hero Optical Signal Card -->
                <div class="m-bento-hero" style="margin-bottom:12px;">
                    <div class="m-row" style="margin-bottom:8px;">
                        <div style="min-width:0;flex:1;">
                            <div style="font-size:17px;font-weight:800;letter-spacing:-0.015em;" class="m-truncate">${esc(title)}</div>
                            <div class="m-card-sub m-mono">${esc(ponLabel)}${ponLabel && o.serial_number ? ' · ' : ''}${esc(o.serial_number || '-')}</div>
                        </div>
                        <span class="m-pill m-pill-${sc}">${esc(String(o.status || '').toUpperCase())}</span>
                    </div>

                    <div class="m-row" style="align-items:baseline;margin-top:8px;">
                        <div>
                            <div class="m-muted" style="font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:0.05em;">RX Optical Power</div>
                            <div class="m-num" style="font-size:32px;font-weight:800;letter-spacing:-0.03em;color:var(--${rc || 'text-primary'});line-height:1.15;">
                                ${effRx != null ? `${Number(effRx).toFixed(2)} <span style="font-size:15px;font-weight:600;">dBm</span>` : 'No DDM'}
                            </div>
                        </div>
                        ${trendBadgeHtml(o.rx_power_trend, o.rx_power_delta_db)}
                    </div>

                    ${M.charts.signalMeterHtml(effRx)}

                    <div class="m-stat-strip">
                        <div class="m-stat-cell"><div class="m-stat-k">Tx Power</div><div class="m-stat-v">${o.tx_power_dbm != null ? o.tx_power_dbm + ' dBm' : '-'}</div></div>
                        <div class="m-stat-cell"><div class="m-stat-k">Distance</div><div class="m-stat-v">${o.distance_m != null ? o.distance_m + ' m' : '-'}</div></div>
                        <div class="m-stat-cell"><div class="m-stat-k">Uptime</div><div class="m-stat-v">${fmtUptime(o.uptime_seconds)}</div></div>
                    </div>
                    ${activeOutage && activeOutage.is_ongoing ? `<div class="m-pill m-pill-err" style="margin-top:10px;width:100%;justify-content:center;padding:6px 10px;">Active Outage: ${esc(activeOutage.cause || 'Offline')} · ${timeAgo(activeOutage.started_at)}</div>` : ''}
                </div>

                <!-- 2. Optical Power History Graph -->
                <div class="m-chart-card">
                    <div class="m-chart-head">
                        <div>
                            <div class="m-chart-title">Optical Power History</div>
                            <div class="m-chart-sub">Rx / Tx / OLT Rx with -24 &amp; -27 dBm thresholds</div>
                        </div>
                    </div>
                    <div style="margin-bottom:8px;">${M.charts.timeframePillsHtml(optTf, ['1h', '6h', '24h', '7d', '30d'])}</div>
                    <div id="mOnuOptWrap" class="m-chart-box"><canvas id="mOnuOptChart"></canvas></div>
                    <div id="mOnuOptStats" class="m-stat-strip m-hidden"></div>
                </div>

                <!-- 3. Laser Health Graph (Shown if DDM laser data exists) -->
                <div class="m-chart-card m-hidden" id="mOnuLaserCard">
                    <div class="m-chart-head">
                        <div>
                            <div class="m-chart-title">Transceiver Laser Health</div>
                            <div class="m-chart-sub">DDM module diagnostics</div>
                        </div>
                    </div>
                    <div class="m-chips" id="mOnuLaserTabs" style="margin-bottom:8px;padding-bottom:0;">
                        <button type="button" class="m-chip is-active" data-lm="temperature">Temp (C)</button>
                        <button type="button" class="m-chip" data-lm="voltage">Voltage (V)</button>
                        <button type="button" class="m-chip" data-lm="bias_current">Bias (mA)</button>
                    </div>
                    <div class="m-chart-box m-chart-box-sm"><canvas id="mOnuLaserChart"></canvas></div>
                </div>

                <!-- 4. Live Traffic Speed / PPS Graph -->
                <div class="m-chart-card">
                    <div class="m-chart-head">
                        <div>
                            <div class="m-chart-title">Traffic Throughput</div>
                            <div class="m-chart-sub">Live &amp; peak subscriber rates</div>
                        </div>
                    </div>
                    <div class="m-bento-3" style="margin-bottom:10px;">
                        <div style="padding:8px;border-radius:10px;background:var(--bg-subtle);text-align:center;">
                            <div class="m-stat-k">Live Rx</div>
                            <div class="m-stat-v" style="color:var(--ok);">${Number(o.rx_rate_mbps || 0).toFixed(2)}M</div>
                        </div>
                        <div style="padding:8px;border-radius:10px;background:var(--bg-subtle);text-align:center;">
                            <div class="m-stat-k">Live Tx</div>
                            <div class="m-stat-v" style="color:var(--info);">${Number(o.tx_rate_mbps || 0).toFixed(2)}M</div>
                        </div>
                        <div style="padding:8px;border-radius:10px;background:var(--bg-subtle);text-align:center;">
                            <div class="m-stat-k">Peak Rx</div>
                            <div class="m-stat-v">${Number(o.rx_peak_mbps || 0).toFixed(2)}M</div>
                        </div>
                    </div>
                    <div class="m-row" style="margin-bottom:8px;gap:8px;flex-wrap:wrap;">
                        <div class="m-chips" id="mOnuTrMode" style="padding-bottom:0;">
                            <button type="button" class="m-chip is-active" data-tm="speed">Mbps</button>
                            <button type="button" class="m-chip" data-tm="pps">PPS</button>
                        </div>
                        <div id="mOnuTrTf">${M.charts.timeframePillsHtml(trTf, ['1h', '6h', '24h', '7d'])}</div>
                    </div>
                    <div id="mOnuTrWrap" class="m-chart-box"><canvas id="mOnuTrChart"></canvas></div>
                </div>

                <!-- 5. Data Usage (GB) Bar Chart -->
                <div class="m-chart-card">
                    <div class="m-chart-head">
                        <div>
                            <div class="m-chart-title">Data Usage (GB)</div>
                            <div class="m-chart-sub">Download vs upload consumption</div>
                        </div>
                    </div>
                    <div class="m-chips" id="mOnuGbGran" style="margin-bottom:8px;padding-bottom:0;">
                        <button type="button" class="m-chip is-active" data-gg="hourly">Hourly</button>
                        <button type="button" class="m-chip" data-gg="daily">Daily</button>
                        <button type="button" class="m-chip" data-gg="monthly">Monthly</button>
                    </div>
                    <div id="mOnuGbWrap" class="m-chart-box m-chart-box-sm"><canvas id="mOnuGbChart"></canvas></div>
                </div>

                <!-- 6. Downtime Timeline -->
                <div class="m-chart-card">
                    <div class="m-chart-head">
                        <div>
                            <div class="m-chart-title">Downtime Timeline</div>
                            <div class="m-chart-sub" id="mOnuDtSub">Recent outage history</div>
                        </div>
                    </div>
                    <div id="mOnuDtBody">${M.ui.skelList(2)}</div>
                </div>

                <!-- 7. Expandable Identity & Service Accordions -->
                <div class="m-accordion is-open" style="margin-bottom:10px;">
                    <button type="button" class="m-acc-head"><span>Identity &amp; Hardware</span><i class="bi bi-chevron-down"></i></button>
                    <div class="m-acc-body">
                        <div class="m-kv-grid">
                            <div class="m-kv"><div class="m-kv-k">Model</div><div class="m-kv-v">${esc(o.model || '-')}</div></div>
                            <div class="m-kv"><div class="m-kv-k">VLAN</div><div class="m-kv-v">${esc(o.primary_vlan ?? o.vlan_id ?? '-')}</div></div>
                            <div class="m-kv"><div class="m-kv-k">Firmware</div><div class="m-kv-v m-mono" style="font-size:12px;">${esc(o.firmware_version || '-')}</div></div>
                            <div class="m-kv"><div class="m-kv-k">Hardware</div><div class="m-kv-v m-mono" style="font-size:12px;">${esc(o.hardware_version || '-')}</div></div>
                            <div class="m-kv"><div class="m-kv-k">MAC</div><div class="m-kv-v m-mono" style="font-size:12px;">${esc(o.mac_address || '-')}</div></div>
                            <div class="m-kv"><div class="m-kv-k">Last Seen</div><div class="m-kv-v">${timeAgo(o.last_seen_at || o.last_online_at || o.updated_at)}</div></div>
                            <div class="m-kv"><div class="m-kv-k">Reboots</div><div class="m-kv-v">${o.reboot_count ?? 0}</div></div>
                            <div class="m-kv"><div class="m-kv-k">Reg Fails</div><div class="m-kv-v">${o.registration_failure_count ?? 0}</div></div>
                        </div>
                    </div>
                </div>

                <div class="m-accordion" style="margin-bottom:14px;">
                    <button type="button" class="m-acc-head"><span>Service &amp; Customer Info</span><i class="bi bi-chevron-down"></i></button>
                    <div class="m-acc-body">
                        <div class="m-kv-grid">
                            <div class="m-kv"><div class="m-kv-k">Plan</div><div class="m-kv-v">${esc(o.plan_name || '-')}</div></div>
                            <div class="m-kv"><div class="m-kv-k">Service ID</div><div class="m-kv-v m-mono" style="font-size:12px;">${esc(o.service_id || '-')}</div></div>
                            <div class="m-kv"><div class="m-kv-k">Router IP</div><div class="m-kv-v m-mono" style="font-size:12px;">${esc(o.router_ip || '-')}</div></div>
                            <div class="m-kv"><div class="m-kv-k">Router MAC</div><div class="m-kv-v m-mono" style="font-size:12px;">${esc(o.router_mac || '-')}</div></div>
                            <div class="m-kv"><div class="m-kv-k">Availability</div><div class="m-kv-v">${o.availability_pct != null ? o.availability_pct + '%' : '-'}</div></div>
                            <div class="m-kv"><div class="m-kv-k">Down Reason</div><div class="m-kv-v">${esc(o.last_down_reason || o.offline_reason || '-')}</div></div>
                        </div>
                    </div>
                </div>

                <div style="display:flex;gap:8px;">
                    <button type="button" class="m-btn m-btn-sm" style="flex:1;" id="mOnuCopySn"><i class="bi bi-copy"></i>Serial</button>
                    <button type="button" class="m-btn m-btn-sm" style="flex:1;" id="mOnuCopyMac"><i class="bi bi-copy"></i>MAC</button>
                    <button type="button" class="m-btn m-btn-primary m-btn-sm" style="flex:1;" id="mOnuShare"><i class="bi bi-share"></i>Share</button>
                </div>
            </div>
        `;

        container.querySelectorAll('.m-acc-head').forEach((h) => h.addEventListener('click', () => h.parentElement.classList.toggle('is-open')));
        container.querySelector('#mOnuCopySn')?.addEventListener('click', () => M.ui.copy(o.serial_number || '', 'Serial copied'));
        container.querySelector('#mOnuCopyMac')?.addEventListener('click', () => M.ui.copy(o.mac_address || '', 'MAC copied'));
        container.querySelector('#mOnuShare')?.addEventListener('click', () => M.ui.share(title, summaryTxt));

        const pal = M.charts.palette();
        let lastOptHistory = [];

        function drawLaserChart() {
            const card = container.querySelector('#mOnuLaserCard');
            const cv = container.querySelector('#mOnuLaserChart');
            if (!card || !cv || !lastOptHistory.length) return;
            const labels = lastOptHistory.map((x) => M.charts.fmtTsLabel(x.created_at, optTf));
            const color = laserMetric === 'temperature' ? pal.warn : (laserMetric === 'voltage' ? pal.info : pal.accent);
            const label = laserMetric === 'temperature' ? 'Temp (C)' : (laserMetric === 'voltage' ? 'Voltage (V)' : 'Bias (mA)');
            M.charts.areaChart(cv, labels, [{ label, data: lastOptHistory.map((x) => x[laserMetric]), color }]);
        }

        async function loadOpticalHistory() {
            const wrap = container.querySelector('#mOnuOptWrap');
            const statsEl = container.querySelector('#mOnuOptStats');
            const laserCard = container.querySelector('#mOnuLaserCard');
            try {
                const res = await M.api.get(`/api/network/onus/${realOnuId}/optical-history?timeframe=${optTf}`);
                const hist = res.history || [];
                lastOptHistory = hist;
                if (!hist.length) {
                    wrap.innerHTML = `<div class="m-empty" style="padding:28px 10px;"><i class="bi bi-activity"></i>No optical history samples for ${optTf.toUpperCase()}</div>`;
                    statsEl.classList.add('m-hidden');
                    laserCard.classList.add('m-hidden');
                    return;
                }
                wrap.innerHTML = `<canvas id="mOnuOptChart"></canvas>`;
                const labels = hist.map((x) => M.charts.fmtTsLabel(x.created_at, optTf));
                const rxVals = hist.map((x) => x.rx_power_dbm);
                const validRx = rxVals.map(Number).filter((n) => isFinite(n));
                if (validRx.length) {
                    const mn = Math.min(...validRx).toFixed(2);
                    const mx = Math.max(...validRx).toFixed(2);
                    const avg = (validRx.reduce((a, b) => a + b, 0) / validRx.length).toFixed(2);
                    statsEl.classList.remove('m-hidden');
                    statsEl.innerHTML = `
                        <div class="m-stat-cell"><div class="m-stat-k">Min Rx</div><div class="m-stat-v" style="color:var(--warn);">${mn} dBm</div></div>
                        <div class="m-stat-cell"><div class="m-stat-k">Avg Rx</div><div class="m-stat-v">${avg} dBm</div></div>
                        <div class="m-stat-cell"><div class="m-stat-k">Max Rx</div><div class="m-stat-v" style="color:var(--ok);">${mx} dBm</div></div>`;
                }
                M.charts.areaChart(wrap.querySelector('#mOnuOptChart'), labels, [
                    { label: 'Rx (dBm)', data: rxVals, color: pal.accent, fillAlpha: 0.16 },
                    { label: 'OLT Rx', data: hist.map((x) => x.olt_rx_power_dbm), color: pal.ok, fill: false },
                    { label: 'Tx', data: hist.map((x) => x.tx_power_dbm), color: pal.info, fill: false },
                    { label: 'Warn (-24)', data: labels.map(() => -24), color: pal.warn, fill: false, dash: [4, 4], width: 1 },
                    { label: 'Crit (-27)', data: labels.map(() => -27), color: pal.err, fill: false, dash: [4, 4], width: 1 }
                ]);
                if (res.has_laser_health) {
                    laserCard.classList.remove('m-hidden');
                    drawLaserChart();
                } else {
                    laserCard.classList.add('m-hidden');
                }
            } catch (_) {
                wrap.innerHTML = `<div class="m-empty" style="padding:24px 10px;"><i class="bi bi-info-circle"></i>Optical history unavailable</div>`;
            }
        }

        async function loadTrafficHistory() {
            const trWrap = container.querySelector('#mOnuTrWrap');
            const gbWrap = container.querySelector('#mOnuGbWrap');
            try {
                const res = await M.api.get(`/api/network/onus/${realOnuId}/traffic-history?timeframe=${trTf}&granularity=${gbGran}`);
                const hist = res.history || [];
                const usage = res.usage || [];
                if (!hist.length) {
                    trWrap.innerHTML = `<div class="m-empty" style="padding:28px 10px;"><i class="bi bi-speedometer2"></i>No traffic samples for ${trTf.toUpperCase()}</div>`;
                } else {
                    trWrap.innerHTML = `<canvas id="mOnuTrChart"></canvas>`;
                    const labels = hist.map((x) => M.charts.fmtTsLabel(x.created_at, trTf));
                    if (trMode === 'speed') {
                        M.charts.areaChart(trWrap.querySelector('#mOnuTrChart'), labels, [
                            { label: 'Rx Mbps', data: hist.map((x) => x.rx_rate_mbps || 0), color: pal.ok },
                            { label: 'Tx Mbps', data: hist.map((x) => x.tx_rate_mbps || 0), color: pal.info },
                            { label: 'Peak Rx', data: hist.map((x) => x.rx_peak_mbps || 0), color: pal.accent, fill: false, dash: [4, 4], width: 1.5 }
                        ]);
                    } else {
                        M.charts.areaChart(trWrap.querySelector('#mOnuTrChart'), labels, [
                            { label: 'Rx PPS', data: hist.map((x) => x.rx_pps || 0), color: pal.ok },
                            { label: 'Tx PPS', data: hist.map((x) => x.tx_pps || 0), color: pal.info }
                        ]);
                    }
                }
                if (!usage.length) {
                    gbWrap.innerHTML = `<div class="m-empty" style="padding:24px 10px;"><i class="bi bi-bar-chart"></i>No usage buckets yet</div>`;
                } else {
                    gbWrap.innerHTML = `<canvas id="mOnuGbChart"></canvas>`;
                    const slice = usage.slice(-14);
                    M.charts.barChart(gbWrap.querySelector('#mOnuGbChart'), slice.map((u) => u.label), [
                        { label: 'Rx GB', data: slice.map((u) => u.rx_gb || 0), color: pal.ok },
                        { label: 'Tx GB', data: slice.map((u) => u.tx_gb || 0), color: pal.info }
                    ], { stacked: true, xTicks: 5 });
                }
            } catch (_) {
                trWrap.innerHTML = `<div class="m-empty" style="padding:24px 10px;"><i class="bi bi-info-circle"></i>Traffic history unavailable</div>`;
                gbWrap.innerHTML = `<div class="m-empty" style="padding:24px 10px;"><i class="bi bi-info-circle"></i>Usage data unavailable</div>`;
            }
        }

        async function loadDowntime() {
            const dtBody = container.querySelector('#mOnuDtBody');
            const dtSub = container.querySelector('#mOnuDtSub');
            try {
                const res = await M.api.get(`/api/network/onus/${realOnuId}/downtime-history?per_page=10`);
                const logs = res.logs || [];
                if (dtSub) dtSub.textContent = `${res.outages_count || 0} outages · Total ${fmtUptime(res.total_downtime_seconds || 0)}`;
                if (!logs.length) {
                    dtBody.innerHTML = '<div class="m-muted" style="font-size:12.5px;padding:6px 0;">Zero outages recorded for this ONU.</div>';
                    return;
                }
                const maxD = Math.max(...logs.map((l) => Number(l.duration_seconds || 0)), 1);
                dtBody.innerHTML = logs.map((l) => {
                    const ongoing = String(l.status || '').toLowerCase() === 'ongoing';
                    const dur = Number(l.duration_seconds || 0);
                    const pct = dur > 0 ? Math.max(8, Math.round((dur / maxD) * 100)) : (ongoing ? 100 : 8);
                    return `
                        <div style="padding:8px 0;border-bottom:1px solid var(--border-hairline);">
                            <div class="m-row">
                                <span style="font-size:12.5px;font-weight:700;">${esc(l.cause || (ongoing ? 'Active Outage' : 'Offline Event'))}</span>
                                <span class="m-pill m-pill-${ongoing ? 'err' : 'ok'}">${esc(ongoing ? 'ONGOING' : fmtUptime(dur))}</span>
                            </div>
                            <div class="m-bar" style="height:4px;margin:6px 0;"><span style="width:${pct}%;background:var(--${ongoing ? 'err' : 'warn'});"></span></div>
                            <div class="m-muted m-mono" style="font-size:11px;">${esc(timeAgo(l.started_at))}</div>
                        </div>`;
                }).join('');
            } catch (_) {
                dtBody.innerHTML = '<div class="m-muted" style="font-size:12.5px;">Downtime logs unavailable.</div>';
            }
        }

        // Bind timeframe & mode switches
        container.querySelectorAll('.m-chart-card')[0]?.querySelectorAll('.m-tf-pill').forEach((b) => {
            b.addEventListener('click', () => {
                b.parentElement.querySelectorAll('.m-tf-pill').forEach((x) => x.classList.remove('is-active'));
                b.classList.add('is-active');
                optTf = b.dataset.tf;
                loadOpticalHistory();
            });
        });
        container.querySelectorAll('#mOnuLaserTabs .m-chip').forEach((b) => {
            b.addEventListener('click', () => {
                container.querySelectorAll('#mOnuLaserTabs .m-chip').forEach((x) => x.classList.remove('is-active'));
                b.classList.add('is-active');
                laserMetric = b.dataset.lm;
                drawLaserChart();
            });
        });
        container.querySelectorAll('#mOnuTrTf .m-tf-pill').forEach((b) => {
            b.addEventListener('click', () => {
                b.parentElement.querySelectorAll('.m-tf-pill').forEach((x) => x.classList.remove('is-active'));
                b.classList.add('is-active');
                trTf = b.dataset.tf;
                loadTrafficHistory();
            });
        });
        container.querySelectorAll('#mOnuTrMode .m-chip').forEach((b) => {
            b.addEventListener('click', () => {
                container.querySelectorAll('#mOnuTrMode .m-chip').forEach((x) => x.classList.remove('is-active'));
                b.classList.add('is-active');
                trMode = b.dataset.tm;
                loadTrafficHistory();
            });
        });
        container.querySelectorAll('#mOnuGbGran .m-chip').forEach((b) => {
            b.addEventListener('click', () => {
                container.querySelectorAll('#mOnuGbGran .m-chip').forEach((x) => x.classList.remove('is-active'));
                b.classList.add('is-active');
                gbGran = b.dataset.gg;
                loadTrafficHistory();
            });
        });

        loadOpticalHistory();
        loadTrafficHistory();
        loadDowntime();
        return () => M.charts.destroyAll();
    }

    M.screens = M.screens || {};
    M.screens.olt = { renderOltFleet, renderOltDetail, renderOnuDetail };
})(window);
