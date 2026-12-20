/* ==========================================================================
   OrbiNMS Mobile Screens - Phase 7: Network Infrastructure Suite
   Switches, Routers, MikroTik CCR, Firewalls, Wireless, Power/UPS, Servers,
   and Leased Lines — all card-based, zero desktop tables.
   ========================================================================== */
(function (global) {
    'use strict';
    const M = global.OrbiMobile = global.OrbiMobile || {};

    function formatRate(bps) {
        const mbps = (Number(bps || 0) * 8) / 1e6;
        if (mbps >= 1000) return `${(mbps / 1000).toFixed(2)} G`;
        if (mbps >= 1) return `${mbps.toFixed(1)} M`;
        return `${Math.round(mbps * 1000)} K`;
    }

    function pctCls(v) {
        const n = Number(v || 0);
        if (n >= 90) return 'err';
        if (n >= 75) return 'warn';
        return 'ok';
    }

    async function renderDeviceDetail({ container, params, path }) {
        const devId = params.id;
        const kind = (path.split('/')[1] || 'devices').toLowerCase();
        M.ui.setTopbar({ title: 'Device', back: true });
        container.innerHTML = `<div class="m-screen">${M.ui.skelHero()}${M.ui.skelChart()}${M.ui.skelList(2)}</div>`;

        let data;
        try {
            data = await M.api.get(`/api/mobile/devices/${devId}`);
        } catch (err) {
            container.innerHTML = `<div class="m-screen">${M.ui.errorState(err.message)}</div>`;
            return;
        }

        const d = data.device || {};
        const ifaces = data.interfaces || [];
        const alarms = data.alarms || [];
        const downtime = data.downtime || [];
        const { esc, statusClass, fmtUptime, timeAgo } = M.ui;
        const sc = statusClass(d.status);
        const canRw = Boolean(d.write_privilege_enabled) && M.store.can('network:write');

        const actions = [{ icon: 'bi-copy', label: 'Copy IP', onClick: () => M.ui.copy(d.ip_address, 'IP copied') }];
        if (kind === 'servers') {
            actions.push({
                icon: 'bi-arrow-repeat', label: 'Poll',
                onClick: async () => {
                    try { M.ui.toast('Polling server...'); await M.api.post(`/api/network/servers/${devId}/poll`); M.ui.toast('Polled'); M.router.refresh(); }
                    catch (e) { M.ui.toast(e.message || 'Poll failed'); }
                }
            });
        } else {
            actions.push({ icon: 'bi-arrow-repeat', label: 'Refresh', onClick: () => M.router.refresh() });
        }

        M.ui.setTopbar({ title: d.name, subtitle: d.ip_address, back: true, actions });

        const tabs = [
            { id: 'overview', label: 'Overview' },
            { id: 'ports', label: `Ports (${ifaces.length})` }
        ];
        if (kind === 'switches') tabs.push({ id: 'vlans', label: 'VLANs' }, { id: 'poe', label: 'PoE' });
        if (kind === 'servers') tabs.push({ id: 'health', label: 'Diagnostics' });
        if (['routers', 'mikrotik', 'firewalls', 'wireless', 'switches', 'power'].includes(kind)) {
            tabs.push({ id: 'audit', label: 'RW Audit' });
        }
        tabs.push({ id: 'alarms', label: `Alarms (${alarms.length})` }, { id: 'logs', label: 'Logs' });

        const cpuPct = Math.min(100, Math.round(Number(d.cpu_usage || 0)));
        const memPct = Math.min(100, Math.round(Number(d.memory_usage || 0)));
        const tempVal = d.temperature != null ? Number(d.temperature) : null;
        const cpuCol = cpuPct >= 85 ? 'var(--err)' : (cpuPct >= 65 ? 'var(--warn)' : 'var(--accent)');
        const memCol = memPct >= 85 ? 'var(--err)' : (memPct >= 70 ? 'var(--warn)' : 'var(--info)');
        const tempCol = tempVal != null && tempVal >= 65 ? 'var(--err)' : (tempVal != null && tempVal >= 52 ? 'var(--warn)' : 'var(--ok)');

        container.innerHTML = `
            <div class="m-screen">
                <div class="m-bento-hero" style="margin-bottom:12px;">
                    <div class="m-row" style="margin-bottom:12px;">
                        <div class="m-row-start" style="min-width:0;flex:1;">
                            ${M.ui.deviceAvatarHtml(d.device_category || d.device_type || kind)}
                            <div style="min-width:0;">
                                <div style="font-size:15.5px;font-weight:800;" class="m-truncate">${esc(d.vendor || d.device_category || 'Device')} ${esc(d.model || '')}</div>
                                <div class="m-card-sub m-mono">${esc(d.ip_address)}${d.site ? ' · ' + esc(d.site) : ''}</div>
                            </div>
                        </div>
                        <span class="m-pill m-pill-${sc}">${esc(d.status)}</span>
                    </div>
                    <div class="m-bento-3" style="margin-bottom:10px;align-items:center;">
                        ${M.charts.miniGaugeSvg(cpuPct, 'CPU', cpuCol)}
                        ${M.charts.miniGaugeSvg(memPct, 'Memory', memCol)}
                        ${tempVal != null ? M.charts.miniGaugeSvg(Math.min(100, tempVal), 'Temp', tempCol, `${tempVal}C`) : M.charts.miniGaugeSvg(Math.min(100, Number(d.packet_loss || 0)), 'Loss', d.packet_loss > 0 ? 'var(--err)' : 'var(--ok)', `${d.packet_loss}%`)}
                    </div>
                    <div class="m-stat-strip">
                        <div class="m-stat-cell"><div class="m-stat-k">Latency</div><div class="m-stat-v">${d.latency_ms} ms</div></div>
                        <div class="m-stat-cell"><div class="m-stat-k">Loss</div><div class="m-stat-v">${d.packet_loss}%</div></div>
                        <div class="m-stat-cell"><div class="m-stat-k">Uptime</div><div class="m-stat-v">${fmtUptime(d.uptime_seconds)}</div></div>
                    </div>
                </div>
                <div class="m-tabs" id="mDevTabs">
                    ${tabs.map((t, i) => `<button type="button" class="m-tab ${i === 0 ? 'is-active' : ''}" data-t="${t.id}">${t.label}</button>`).join('')}
                </div>
                <div id="mDevBody"></div>
            </div>
        `;

        const bodyEl = container.querySelector('#mDevBody');

        async function drawTab(t) {
            container.querySelectorAll('#mDevTabs .m-tab').forEach((b) => b.classList.toggle('is-active', b.dataset.t === t));
            if (t === 'overview') {
                let mType = 'cpu';
                let mHours = '24';
                bodyEl.innerHTML = `
                    <div class="m-chart-card">
                        <div class="m-chart-head">
                            <div>
                                <div class="m-chart-title">Metric History</div>
                                <div class="m-chart-sub">Bucketed telemetry rollup</div>
                            </div>
                        </div>
                        <div class="m-row" style="margin-bottom:8px;gap:8px;flex-wrap:wrap;">
                            <div class="m-chips" id="mRollupType" style="padding-bottom:0;">
                                <button type="button" class="m-chip is-active" data-mt="cpu">CPU</button>
                                <button type="button" class="m-chip" data-mt="memory">Memory</button>
                                <button type="button" class="m-chip" data-mt="latency">Latency</button>
                            </div>
                            <div class="m-tf-pills" id="mRollupHours">
                                <button type="button" class="m-tf-pill" data-hrs="1">1H</button>
                                <button type="button" class="m-tf-pill" data-hrs="6">6H</button>
                                <button type="button" class="m-tf-pill is-active" data-hrs="24">24H</button>
                                <button type="button" class="m-tf-pill" data-hrs="168">7D</button>
                            </div>
                        </div>
                        <div id="mRollupWrap" class="m-chart-box"><canvas id="mRollupChart"></canvas></div>
                    </div>
                    <div class="m-bento-card">
                        <div class="m-sec-title" style="margin-bottom:8px;">Specifications</div>
                        <div class="m-kv-grid">
                            <div class="m-kv"><div class="m-kv-k">Category</div><div class="m-kv-v">${esc(d.device_category || d.device_type || '-')}</div></div>
                            <div class="m-kv"><div class="m-kv-k">Role</div><div class="m-kv-v">${esc(d.role || '-')}</div></div>
                            <div class="m-kv"><div class="m-kv-k">Serial</div><div class="m-kv-v m-mono" style="font-size:12px;">${esc(d.serial_number || '-')}</div></div>
                            <div class="m-kv"><div class="m-kv-k">OS / Platform</div><div class="m-kv-v">${esc(d.os_platform || '-')}</div></div>
                            <div class="m-kv"><div class="m-kv-k">SNMP RW</div><div class="m-kv-v">${d.write_privilege_enabled ? 'Enabled' : 'Read-Only'}</div></div>
                            <div class="m-kv"><div class="m-kv-k">Last Poll</div><div class="m-kv-v">${timeAgo(d.last_polled_at)}</div></div>
                            ${d.cpu_specs ? `<div class="m-kv"><div class="m-kv-k">CPU Spec</div><div class="m-kv-v">${esc(d.cpu_specs)}</div></div>` : ''}
                            ${d.ram_specs ? `<div class="m-kv"><div class="m-kv-k">RAM Spec</div><div class="m-kv-v">${esc(d.ram_specs)}</div></div>` : ''}
                            ${d.disk_specs ? `<div class="m-kv"><div class="m-kv-k">Disk Spec</div><div class="m-kv-v">${esc(d.disk_specs)}</div></div>` : ''}
                            ${d.total_ports ? `<div class="m-kv"><div class="m-kv-k">Total Ports</div><div class="m-kv-v">${d.total_ports}</div></div>` : ''}
                        </div>
                    </div>
                `;
                async function loadRollup() {
                    const wrap = bodyEl.querySelector('#mRollupWrap');
                    if (!wrap) return;
                    const bucket = mHours === '168' ? 60 : (mHours === '24' ? 15 : 5);
                    try {
                        const res = await M.api.get(`/api/network/devices/${devId}/metrics/rollup?metric_type=${mType}&hours=${mHours}&bucket_minutes=${bucket}`);
                        const pts = res.series || res.points || res.buckets || res.data || [];
                        if (!pts.length) {
                            wrap.innerHTML = `<div class="m-empty" style="padding:28px 10px;"><i class="bi bi-graph-up"></i>No ${mType} history samples yet</div>`;
                            return;
                        }
                        wrap.innerHTML = `<canvas id="mRollupChart"></canvas>`;
                        const pal = M.charts.palette();
                        const col = mType === 'cpu' ? pal.accent : (mType === 'memory' ? pal.info : pal.ok);
                        const lbl = mType === 'cpu' ? 'CPU %' : (mType === 'memory' ? 'Memory %' : 'Latency (ms)');
                        const labels = pts.map((x) => M.charts.fmtTsLabel(x.bucket || x.ts || x.created_at, mHours === '168' ? '7d' : '24h'));
                        M.charts.areaChart(wrap.querySelector('#mRollupChart'), labels, [
                            { label: lbl, data: pts.map((x) => x.avg ?? x.avg_value ?? x.value ?? 0), color: col },
                            ...(pts[0] && (pts[0].max != null || pts[0].max_value != null)
                                ? [{ label: 'Max', data: pts.map((x) => x.max ?? x.max_value ?? null), color: pal.warn, fill: false, dash: [4, 4], width: 1.4 }]
                                : [])
                        ]);
                    } catch (_) {
                        wrap.innerHTML = `<div class="m-empty" style="padding:24px 10px;"><i class="bi bi-info-circle"></i>Metric rollup unavailable</div>`;
                    }
                }
                bodyEl.querySelectorAll('#mRollupType .m-chip').forEach((b) => b.addEventListener('click', () => {
                    bodyEl.querySelectorAll('#mRollupType .m-chip').forEach((x) => x.classList.remove('is-active'));
                    b.classList.add('is-active');
                    mType = b.dataset.mt;
                    loadRollup();
                }));
                bodyEl.querySelectorAll('#mRollupHours .m-tf-pill').forEach((b) => b.addEventListener('click', () => {
                    bodyEl.querySelectorAll('#mRollupHours .m-tf-pill').forEach((x) => x.classList.remove('is-active'));
                    b.classList.add('is-active');
                    mHours = b.dataset.hrs;
                    loadRollup();
                }));
                loadRollup();
            } else if (t === 'ports') {
                if (!ifaces.length) { bodyEl.innerHTML = M.ui.empty('bi-ethernet', 'No interfaces discovered'); return; }
                let pf = 'all';
                let pq = '';
                bodyEl.innerHTML = `
                    <div class="m-search-row">
                        <div class="m-search-wrap"><i class="bi bi-search"></i><input id="mIfQ" type="search" placeholder="Search port name..."></div>
                    </div>
                    <div class="m-chips" id="mIfFilter">
                        <button type="button" class="m-chip is-active" data-f="all">All (${ifaces.length})</button>
                        <button type="button" class="m-chip" data-f="up">Up</button>
                        <button type="button" class="m-chip" data-f="down">Down</button>
                        <button type="button" class="m-chip" data-f="err">Errors</button>
                    </div>
                    <div id="mIfList"></div>
                `;
                const ifList = bodyEl.querySelector('#mIfList');
                function paintPorts() {
                    const list = ifaces.filter((i) => {
                        const op = String(i.oper_status || '').toUpperCase();
                        if (pf === 'up' && op !== 'UP') return false;
                        if (pf === 'down' && op === 'UP') return false;
                        if (pf === 'err' && !(i.rx_errors || i.tx_errors)) return false;
                        if (pq && !String(i.name || '').toLowerCase().includes(pq)) return false;
                        return true;
                    });
                    if (!list.length) { ifList.innerHTML = M.ui.empty('bi-ethernet', 'No matching interfaces'); return; }
                    ifList.innerHTML = `<div class="m-card-list">${list.map((i) => {
                        const isc = statusClass(i.oper_status);
                        const errs = Number(i.rx_errors || 0) + Number(i.tx_errors || 0);
                        return `<div class="m-bento-card" data-if-idx="${i.if_index}" style="border-left:3px solid var(--${isc === 'ok' ? 'ok' : (isc === 'err' ? 'err' : 'warn')});">
                            <div class="m-row">
                                <div class="m-card-title m-mono">${esc(i.name)}</div>
                                <div class="m-row-start" style="gap:6px;">
                                    ${errs > 0 ? `<span class="m-pill m-pill-err">ERR ${errs}</span>` : ''}
                                    <span class="m-pill m-pill-${isc}">${esc(i.oper_status || 'UNK')}</span>
                                </div>
                            </div>
                            <div class="m-row" style="margin-top:8px;flex-wrap:wrap;gap:6px;">
                                <div class="m-row-start" style="gap:6px;">
                                    <span class="m-pill m-pill-ok m-num"><i class="bi bi-arrow-down-short"></i>${formatRate(i.rx_bytes_sec)}</span>
                                    <span class="m-pill m-pill-info m-num"><i class="bi bi-arrow-up-short"></i>${formatRate(i.tx_bytes_sec)}</span>
                                </div>
                                <div class="m-row-start m-muted" style="gap:6px;font-size:11px;">
                                    ${i.speed_mbps ? `<span class="m-muted m-mono">${i.speed_mbps}M</span>` : ''}
                                    ${i.rx_power_dbm != null ? `<span class="m-pill m-pill-${M.ui.rxClass(i.rx_power_dbm) || 'info'} m-num">${i.rx_power_dbm} dBm</span>` : ''}
                                </div>
                            </div>
                        </div>`;
                    }).join('')}</div>`;
                    ifList.querySelectorAll('[data-if-idx]').forEach((el) => {
                        el.addEventListener('click', () => {
                            const iface = ifaces.find((x) => String(x.if_index) === el.dataset.ifIdx);
                            if (!iface) return;
                            const isUp = String(iface.admin_status || iface.oper_status).toUpperCase() === 'UP';
                            const nextState = isUp ? 'down' : 'up';
                            const rwEndpoint = kind === 'switches'
                                ? `/api/network/switches/${devId}/ports/${iface.if_index}/admin`
                                : (kind === 'servers' ? `/api/network/servers/${devId}/interfaces/${iface.if_index}/admin` : '');
                            M.ui.openSheet(`
                                <div class="m-row" style="margin-bottom:10px;">
                                    <div style="font-size:16px;font-weight:700;" class="m-mono">${esc(iface.name)}</div>
                                    <span class="m-pill m-pill-${statusClass(iface.oper_status)}">${esc(iface.oper_status || 'UNK')}</span>
                                </div>
                                <div class="m-kv-grid" style="margin-bottom:14px;">
                                    <div class="m-kv"><div class="m-kv-k">ifIndex</div><div class="m-kv-v">${iface.if_index}</div></div>
                                    <div class="m-kv"><div class="m-kv-k">Admin</div><div class="m-kv-v">${esc(iface.admin_status || '-')}</div></div>
                                    <div class="m-kv"><div class="m-kv-k">Rx / Tx Rate</div><div class="m-kv-v">${formatRate(iface.rx_bytes_sec)} / ${formatRate(iface.tx_bytes_sec)}</div></div>
                                    <div class="m-kv"><div class="m-kv-k">Errors</div><div class="m-kv-v">${iface.rx_errors} / ${iface.tx_errors}</div></div>
                                </div>
                                ${canRw && rwEndpoint ? `<button type="button" class="m-btn ${isUp ? 'm-btn-danger' : 'm-btn-primary'} m-btn-block" id="mPortToggleBtn">Set Admin ${nextState.toUpperCase()}</button>` : '<div class="m-muted" style="font-size:12px;text-align:center;">Read-only view</div>'}
                            `, (sb) => {
                                sb.querySelector('#mPortToggleBtn')?.addEventListener('click', async () => {
                                    M.ui.closeSheet();
                                    const ok = await M.ui.confirmSheet({
                                        title: `Set ${iface.name} ${nextState.toUpperCase()}?`,
                                        message: 'This executes an audited SNMP SET write command on the device.',
                                        confirmLabel: `Set ${nextState.toUpperCase()}`,
                                        danger: nextState === 'down'
                                    });
                                    if (!ok) return;
                                    try {
                                        await M.api.post(rwEndpoint, { state: nextState, admin_status: nextState });
                                        M.ui.toast(`Port set ${nextState.toUpperCase()}`);
                                        M.router.refresh();
                                    } catch (e) { M.ui.toast(e.message || 'SNMP write failed'); }
                                });
                            });
                        });
                    });
                }
                bodyEl.querySelector('#mIfQ').addEventListener('input', (e) => { pq = e.target.value.trim().toLowerCase(); paintPorts(); });
                bodyEl.querySelectorAll('#mIfFilter .m-chip').forEach((c) => c.addEventListener('click', () => {
                    bodyEl.querySelectorAll('#mIfFilter .m-chip').forEach((x) => x.classList.remove('is-active'));
                    c.classList.add('is-active');
                    pf = c.dataset.f;
                    paintPorts();
                }));
                paintPorts();
            } else if (t === 'vlans') {
                bodyEl.innerHTML = M.ui.skelList(3);
                try {
                    const res = await M.api.get(`/api/network/switches/${devId}/vlans`);
                    const vlans = res.vlans || [];
                    bodyEl.innerHTML = vlans.length ? `<div class="m-card-list">${vlans.map((v) => `
                        <div class="m-card m-card-tight"><div class="m-row"><strong class="m-mono">VLAN ${esc(v.vlan_id ?? v.id)}</strong><span class="m-muted">${esc(v.name || '-')}</span></div></div>
                    `).join('')}</div>` : M.ui.empty('bi-layers', 'No VLANs found');
                } catch (e) { bodyEl.innerHTML = M.ui.errorState(e.message); }
            } else if (t === 'poe') {
                bodyEl.innerHTML = M.ui.skelList(3);
                try {
                    const res = await M.api.get(`/api/network/switches/${devId}/poe`);
                    const ports = res.ports || res.poe_ports || [];
                    bodyEl.innerHTML = ports.length ? `<div class="m-card-list">${ports.map((p) => `
                        <div class="m-card m-card-tight"><div class="m-row"><strong class="m-mono">${esc(p.port_key || p.name || '-')}</strong><span class="m-pill">${esc(p.detection_status || p.admin_state || '-')}</span></div></div>
                    `).join('')}</div>` : M.ui.empty('bi-lightning-charge', 'No PoE ports available');
                } catch (e) { bodyEl.innerHTML = M.ui.errorState(e.message); }
            } else if (t === 'health') {
                bodyEl.innerHTML = M.ui.skelList(3);
                try {
                    const res = await M.api.get(`/api/network/servers/${devId}/diagnostics`);
                    const vols = res.volumes || res.disks || [];
                    const drives = res.drives || res.storage_arrays || [];
                    let html = '';
                    if (vols.length) {
                        const avgPct = Math.round(vols.reduce((a, v) => a + Math.min(100, Number(v.usage_pct || v.percent || 0)), 0) / vols.length);
                        html += `<div class="m-chart-card"><div class="m-row" style="gap:16px;align-items:center;"><div style="width:86px;height:86px;position:relative;flex-shrink:0;"><canvas id="mSrvDiskDonut"></canvas><div class="m-ring-label" style="font-size:15px;">${avgPct}%</div></div><div style="flex:1;"><div class="m-chart-title">Storage Utilization</div><div class="m-chart-sub">${vols.length} volume${vols.length === 1 ? '' : 's'} monitored</div></div></div></div>`;
                        html += `<div class="m-sec-title" style="margin:0 2px 8px;">Volumes</div><div class="m-card-list" style="margin-bottom:12px;">${vols.map((v) => {
                            const pct = Math.min(100, Math.round(Number(v.usage_pct || v.percent || 0)));
                            const cls = pctCls(pct);
                            return `<div class="m-bento-card">
                                <div class="m-row"><strong>${esc(v.name || v.mount || 'Volume')}</strong><span class="m-pill m-pill-${cls}">${pct}%</span></div>
                                <div class="m-bar" style="height:6px;margin-top:8px;"><span style="width:${pct}%;background:var(--${cls});"></span></div>
                            </div>`;
                        }).join('')}</div>`;
                    }
                    if (drives.length) {
                        html += `<div class="m-sec-title" style="margin:0 2px 8px;">Drives / Arrays</div><div class="m-card-list">${drives.map((dr) => `
                            <div class="m-bento-card"><div class="m-row"><strong>${esc(dr.name || 'Drive')}</strong><span class="m-pill m-pill-${statusClass(dr.status)}">${esc(dr.status || 'OK')}</span></div>${dr.temp_c != null ? `<div class="m-card-sub">Temp: ${dr.temp_c} C</div>` : ''}</div>
                        `).join('')}</div>`;
                    }
                    bodyEl.innerHTML = html || M.ui.empty('bi-hdd', 'No disk volume telemetry');
                    if (vols.length) {
                        const avgPct = Math.round(vols.reduce((a, v) => a + Math.min(100, Number(v.usage_pct || v.percent || 0)), 0) / vols.length);
                        const pal = M.charts.palette();
                        M.charts.donut(bodyEl.querySelector('#mSrvDiskDonut'), ['Used', 'Free'], [avgPct, Math.max(0, 100 - avgPct)], [avgPct >= 85 ? pal.err : pal.accent, pal.grid]);
                    }
                } catch (e) { bodyEl.innerHTML = M.ui.errorState(e.message); }
            } else if (t === 'audit') {
                bodyEl.innerHTML = M.ui.skelList(3);
                try {
                    const res = await M.api.get(`/api/network/write-audit-logs?device_id=${devId}&limit=25`);
                    const logs = res.logs || [];
                    bodyEl.innerHTML = logs.length ? `<div class="m-card-list">${logs.map((l) => `
                        <div class="m-status-card st-${statusClass(l.status)}">
                            <div class="m-row"><div class="m-card-title">${esc(l.operation || l.oid || 'RW Op')}</div><span class="m-pill">${esc(l.status || '-')}</span></div>
                            <div class="m-card-sub">${esc(l.operator || '-')} · ${timeAgo(l.created_at)}</div>
                            ${l.old_value || l.new_value ? `<div class="m-card-body-text m-mono" style="font-size:11.5px;">${esc(l.old_value || '')} -> ${esc(l.new_value || '')}</div>` : ''}
                        </div>
                    `).join('')}</div>` : M.ui.empty('bi-shield-check', 'No write audit logs for this device');
                } catch (e) { bodyEl.innerHTML = M.ui.errorState(e.message); }
            } else if (t === 'alarms') {
                bodyEl.innerHTML = alarms.length ? `<div class="m-card-list">${alarms.map((a) => {
                    const ac = statusClass(a.severity);
                    return `<div class="m-status-card st-${ac}" data-da="${a.id}">
                        <div class="m-row"><div class="m-card-title">${esc(a.source || 'Alert')}</div><span class="m-pill m-pill-${ac}">${esc(String(a.severity).toUpperCase())}</span></div>
                        <div class="m-card-body-text">${esc(a.message)}</div>
                    </div>`;
                }).join('')}</div>` : M.ui.empty('bi-check-circle', 'No active alarms');
                bodyEl.querySelectorAll('[data-da]').forEach((el) => el.addEventListener('click', () => {
                    const a = alarms.find((x) => x.id === Number(el.dataset.da));
                    if (a && M.screens.alerts) M.screens.alerts.openAlertSheet(a, () => M.router.refresh());
                }));
            } else if (t === 'logs') {
                bodyEl.innerHTML = downtime.length ? `<div class="m-card-list">${downtime.map((l) => {
                    const lc = statusClass(l.status === 'OPEN' ? 'CRITICAL' : 'OK');
                    return `<div class="m-status-card st-${lc}">
                        <div class="m-row"><div class="m-card-title">${esc(l.cause || 'State change')}</div><span class="m-pill m-pill-${lc}">${esc(l.status)}</span></div>
                        <div class="m-meta-strip"><span>${timeAgo(l.started_at)}</span>${l.duration_seconds ? `<span>Duration <strong>${fmtUptime(l.duration_seconds)}</strong></span>` : ''}</div>
                    </div>`;
                }).join('')}</div>` : M.ui.empty('bi-clock-history', 'No downtime logs');
            }
        }

        container.querySelectorAll('#mDevTabs .m-tab').forEach((b) => b.addEventListener('click', () => drawTab(b.dataset.t)));
        drawTab('overview');
        return () => M.charts.destroyAll();
    }

    async function renderLeasedLines({ container }) {
        M.ui.setTopbar({
            title: 'Leased Lines',
            back: true,
            actions: [
                {
                    icon: 'bi-broadcast', label: 'Ping All',
                    onClick: async () => {
                        try { M.ui.toast('Pinging circuits...'); await M.api.post('/api/network/leased-lines/ping-all'); M.ui.toast('Ping complete'); M.router.refresh(); }
                        catch (e) { M.ui.toast(e.message || 'Ping failed'); }
                    }
                },
                { icon: 'bi-arrow-clockwise', label: 'Refresh', onClick: () => M.router.refresh() }
            ]
        });
        container.innerHTML = `
            <div class="m-screen">
                <div id="mLlSummary" class="m-bento-3" style="margin-bottom:10px;"></div>
                <div class="m-search-row"><div class="m-search-wrap"><i class="bi bi-search"></i><input id="mLlQ" type="search" placeholder="Circuit ID, customer, provider..."></div></div>
                <div class="m-chips" id="mLlSt">
                    <button type="button" class="m-chip is-active" data-st="">All</button>
                    <button type="button" class="m-chip" data-st="UP">Up</button>
                    <button type="button" class="m-chip" data-st="DOWN">Down</button>
                </div>
                <div id="mLlList">${M.ui.skelList(4)}</div>
            </div>
        `;
        let rows = [];
        let stFilt = '';
        let q = '';
        const listEl = container.querySelector('#mLlList');

        function paint() {
            const { esc, statusClass } = M.ui;
            const list = rows.filter((c) => {
                const st = String(c.status || '').toUpperCase();
                if (stFilt === 'UP' && st !== 'UP' && st !== 'ONLINE') return false;
                if (stFilt === 'DOWN' && (st === 'UP' || st === 'ONLINE')) return false;
                if (q && !`${c.circuit_id || ''} ${c.name || ''} ${c.customer_name || c.customer || ''} ${c.provider || ''} ${c.ptp_ip || ''}`.toLowerCase().includes(q)) return false;
                return true;
            });
            const upCnt = rows.filter((c) => ['UP', 'ONLINE'].includes(String(c.status || '').toUpperCase())).length;
            const downCnt = Math.max(0, rows.length - upCnt);
            const sumEl = container.querySelector('#mLlSummary');
            if (sumEl) {
                sumEl.innerHTML = `
                    <div class="m-bento-card" style="padding:10px;text-align:center;"><div class="m-kpi-label" style="justify-content:center;">Circuits</div><div class="m-num" style="font-size:18px;font-weight:800;">${rows.length}</div></div>
                    <div class="m-bento-card" style="padding:10px;text-align:center;"><div class="m-kpi-label" style="justify-content:center;color:var(--ok);">Up</div><div class="m-num" style="font-size:18px;font-weight:800;color:var(--ok);">${upCnt}</div></div>
                    <div class="m-bento-card" style="padding:10px;text-align:center;"><div class="m-kpi-label" style="justify-content:center;color:var(--err);">Down</div><div class="m-num" style="font-size:18px;font-weight:800;color:${downCnt > 0 ? 'var(--err)' : 'var(--text-primary)'};">${downCnt}</div></div>`;
            }
            if (!list.length) { listEl.innerHTML = M.ui.empty('bi-broadcast-pin', 'No leased line circuits'); return; }
            listEl.innerHTML = `<div class="m-card-list">${list.map((c) => {
                const sc = statusClass(c.status);
                return `<div class="m-bento-card" data-ll-id="${c.id}" style="border-left:3px solid var(--${sc});">
                    <div class="m-row">
                        <div class="m-card-title">${esc(c.circuit_id || c.name || 'Circuit')}</div>
                        <span class="m-pill m-pill-${sc}">${esc(String(c.status || 'UNKNOWN').toUpperCase())}</span>
                    </div>
                    <div class="m-card-sub">${esc(c.customer_name || c.customer || '')}${c.provider ? ' · ' + esc(c.provider) : ''}</div>
                    <div class="m-meta-strip">
                        ${c.bandwidth ? `<span>BW <strong>${esc(c.bandwidth)}</strong></span>` : ''}
                        <span>Loss <strong>${c.packet_loss ?? c.loss ?? 0}%</strong></span>
                        ${c.ptp_ip || c.ip_address ? `<span class="m-mono">${esc(c.ptp_ip || c.ip_address)}</span>` : ''}
                    </div>
                </div>`;
            }).join('')}</div>`;
            listEl.querySelectorAll('[data-ll-id]').forEach((el) => {
                el.addEventListener('click', () => {
                    const c = rows.find((x) => String(x.id) === el.dataset.llId);
                    if (!c) return;
                    const ip = c.ptp_ip || c.ip_address || '';
                    M.ui.openSheet(`
                        <div class="m-row" style="margin-bottom:10px;">
                            <div style="font-size:16px;font-weight:700;">${esc(c.circuit_id || c.name)}</div>
                            <span class="m-pill m-pill-${statusClass(c.status)}">${esc(String(c.status || '').toUpperCase())}</span>
                        </div>
                        <div class="m-kv-grid" style="margin-bottom:14px;">
                            <div class="m-kv"><div class="m-kv-k">Customer</div><div class="m-kv-v">${esc(c.customer_name || c.customer || '-')}</div></div>
                            <div class="m-kv"><div class="m-kv-k">Provider</div><div class="m-kv-v">${esc(c.provider || '-')}</div></div>
                            <div class="m-kv"><div class="m-kv-k">Bandwidth</div><div class="m-kv-v">${esc(c.bandwidth || '-')}</div></div>
                            <div class="m-kv"><div class="m-kv-k">PTP IP</div><div class="m-kv-v m-mono" style="font-size:12px;">${esc(ip || '-')}</div></div>
                        </div>
                        <div style="display:flex;gap:8px;">
                            ${ip ? `<button type="button" class="m-btn m-btn-sm" style="flex:1;" id="mLlCopy">Copy IP</button>` : ''}
                            <button type="button" class="m-btn m-btn-primary m-btn-sm" style="flex:1;" id="mLlPoll">Poll Circuit</button>
                        </div>
                    `, (sb) => {
                        sb.querySelector('#mLlCopy')?.addEventListener('click', () => M.ui.copy(ip, 'IP copied'));
                        sb.querySelector('#mLlPoll')?.addEventListener('click', async () => {
                            try { await M.api.post(`/api/network/leased-lines/${c.id}/poll`); M.ui.toast('Circuit polled'); M.ui.closeSheet(); M.router.refresh(); }
                            catch (e) { M.ui.toast(e.message || 'Poll failed'); }
                        });
                    });
                });
            });
        }

        try {
            const res = await M.api.get('/api/network/leased-lines');
            rows = res.leased_lines || res.circuits || res.items || [];
            paint();
        } catch (e) { listEl.innerHTML = M.ui.errorState(e.message); }

        container.querySelector('#mLlQ').addEventListener('input', (e) => { q = e.target.value.trim().toLowerCase(); paint(); });
        container.querySelectorAll('#mLlSt .m-chip').forEach((c) => c.addEventListener('click', () => {
            container.querySelectorAll('#mLlSt .m-chip').forEach((x) => x.classList.remove('is-active'));
            c.classList.add('is-active');
            stFilt = c.dataset.st;
            paint();
        }));
    }

    M.screens = M.screens || {};
    M.screens.infra = { renderDeviceDetail, renderLeasedLines };
})(window);
