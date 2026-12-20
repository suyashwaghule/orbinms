/* ==========================================================================
   OrbiNMS Mobile Screens - Category Device Details & Leased Lines
   Switches, Routers, MikroTik, Firewalls, Wireless, Power/UPS, Servers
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

    async function renderDeviceDetail({ container, params, path }) {
        const devId = params.id;
        const kind = (path.split('/')[1] || 'devices').toLowerCase();
        M.ui.setTopbar({ title: 'Device', back: true });
        container.innerHTML = `<div class="m-screen">${M.ui.skelList(3)}</div>`;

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

        M.ui.setTopbar({
            title: d.name,
            subtitle: d.ip_address,
            back: true,
            actions: [
                { icon: 'bi-copy', label: 'Copy IP', onClick: () => M.ui.copy(d.ip_address, 'IP copied') },
                { icon: 'bi-arrow-repeat', label: 'Refresh', onClick: () => M.router.refresh() }
            ]
        });

        const tabs = [
            { id: 'overview', label: 'Overview' },
            { id: 'ports', label: `Ports (${ifaces.length})` }
        ];
        if (kind === 'switches') tabs.push({ id: 'vlans', label: 'VLANs' }, { id: 'poe', label: 'PoE' });
        if (kind === 'servers') tabs.push({ id: 'health', label: 'Diagnostics' });
        tabs.push({ id: 'alarms', label: `Alarms (${alarms.length})` }, { id: 'logs', label: 'Logs' });

        container.innerHTML = `
            <div class="m-screen">
                <div class="m-card" style="margin-bottom:12px;">
                    <div class="m-row" style="margin-bottom:10px;">
                        <div style="min-width:0;">
                            <div style="font-size:15.5px;font-weight:700;" class="m-truncate">${esc(d.vendor || d.device_category || 'Device')} ${esc(d.model || '')}</div>
                            <div class="m-card-sub m-mono">${esc(d.ip_address)}${d.site ? ' · ' + esc(d.site) : ''}</div>
                        </div>
                        <span class="m-pill m-pill-${sc}">${esc(d.status)}</span>
                    </div>
                    <div class="m-kv-grid">
                        <div class="m-kv"><div class="m-kv-k">Latency</div><div class="m-kv-v">${d.latency_ms} ms</div></div>
                        <div class="m-kv"><div class="m-kv-k">Loss</div><div class="m-kv-v">${d.packet_loss}%</div></div>
                        <div class="m-kv"><div class="m-kv-k">CPU / RAM</div><div class="m-kv-v">${d.cpu_usage}% / ${d.memory_usage}%</div></div>
                        <div class="m-kv"><div class="m-kv-k">Uptime</div><div class="m-kv-v">${fmtUptime(d.uptime_seconds)}</div></div>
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
                bodyEl.innerHTML = `
                    <div class="m-card">
                        <div class="m-sec-title" style="margin-bottom:8px;">Specifications</div>
                        <div class="m-kv-grid">
                            <div class="m-kv"><div class="m-kv-k">Category</div><div class="m-kv-v">${esc(d.device_category || d.device_type || '-')}</div></div>
                            <div class="m-kv"><div class="m-kv-k">Role</div><div class="m-kv-v">${esc(d.role || '-')}</div></div>
                            <div class="m-kv"><div class="m-kv-k">Serial</div><div class="m-kv-v m-mono" style="font-size:12px;">${esc(d.serial_number || '-')}</div></div>
                            <div class="m-kv"><div class="m-kv-k">OS / Platform</div><div class="m-kv-v">${esc(d.os_platform || '-')}</div></div>
                            <div class="m-kv"><div class="m-kv-k">Temp</div><div class="m-kv-v">${d.temperature != null ? d.temperature + ' C' : '-'}</div></div>
                            <div class="m-kv"><div class="m-kv-k">Last Poll</div><div class="m-kv-v">${timeAgo(d.last_polled_at)}</div></div>
                            ${d.cpu_specs ? `<div class="m-kv"><div class="m-kv-k">CPU Spec</div><div class="m-kv-v">${esc(d.cpu_specs)}</div></div>` : ''}
                            ${d.ram_specs ? `<div class="m-kv"><div class="m-kv-k">RAM Spec</div><div class="m-kv-v">${esc(d.ram_specs)}</div></div>` : ''}
                        </div>
                    </div>
                `;
            } else if (t === 'ports') {
                if (!ifaces.length) { bodyEl.innerHTML = M.ui.empty('bi-ethernet', 'No interfaces discovered'); return; }
                bodyEl.innerHTML = `<div class="m-card-list">${ifaces.map((i) => {
                    const isc = statusClass(i.oper_status);
                    return `<div class="m-status-card st-${isc}">
                        <div class="m-row">
                            <div class="m-card-title m-mono">${esc(i.name)}</div>
                            <span class="m-pill m-pill-${isc}">${esc(i.oper_status || 'UNK')}</span>
                        </div>
                        <div class="m-meta-strip">
                            <span>Speed <strong>${i.speed_mbps ? i.speed_mbps + 'M' : '-'}</strong></span>
                            <span>Rx <strong>${formatRate(i.rx_bytes_sec)}</strong></span>
                            <span>Tx <strong>${formatRate(i.tx_bytes_sec)}</strong></span>
                            ${(i.rx_errors || i.tx_errors) ? `<span style="color:var(--err);">Err <strong>${i.rx_errors + i.tx_errors}</strong></span>` : ''}
                            ${i.rx_power_dbm != null ? `<span>Rx <strong>${i.rx_power_dbm} dBm</strong></span>` : ''}
                        </div>
                    </div>`;
                }).join('')}</div>`;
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
                    bodyEl.innerHTML = vols.length ? `<div class="m-card-list">${vols.map((v) => {
                        const pct = Math.min(100, Math.round(Number(v.usage_pct || v.percent || 0)));
                        const cls = pct >= 90 ? 'err' : (pct >= 75 ? 'warn' : 'ok');
                        return `<div class="m-card m-card-tight">
                            <div class="m-row"><strong>${esc(v.name || v.mount || 'Volume')}</strong><span class="m-pill m-pill-${cls}">${pct}%</span></div>
                            <div class="m-bar" style="margin-top:8px;"><span class="${cls}" style="width:${pct}%;"></span></div>
                        </div>`;
                    }).join('')}</div>` : M.ui.empty('bi-hdd', 'No disk volume telemetry');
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
    }

    async function renderLeasedLines({ container }) {
        M.ui.setTopbar({ title: 'Leased Lines', back: true, actions: [{ icon: 'bi-arrow-clockwise', label: 'Refresh', onClick: () => M.router.refresh() }] });
        container.innerHTML = `<div class="m-screen">${M.ui.skelList(4)}</div>`;
        try {
            const res = await M.api.get('/api/network/leased-lines').catch(() => M.api.get('/api/mobile/devices?category=leased&per_page=50'));
            const rows = res.leased_lines || res.circuits || res.devices || [];
            if (!rows.length) { container.innerHTML = `<div class="m-screen">${M.ui.empty('bi-broadcast-pin', 'No leased line circuits')}</div>`; return; }
            const { esc, statusClass } = M.ui;
            container.innerHTML = `<div class="m-screen"><div class="m-card-list">${rows.map((c) => {
                const sc = statusClass(c.status);
                return `<div class="m-status-card st-${sc}">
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
            }).join('')}</div></div>`;
        } catch (e) {
            container.innerHTML = `<div class="m-screen">${M.ui.errorState(e.message)}</div>`;
        }
    }

    M.screens = M.screens || {};
    M.screens.infra = { renderDeviceDetail, renderLeasedLines };
})(window);
