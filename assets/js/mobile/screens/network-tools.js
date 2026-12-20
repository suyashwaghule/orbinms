/* ==========================================================================
   OrbiNMS Mobile Screens - IPAM (#/ipam), Auto-Discovery (#/discovery),
   and GIS Fiber Map (#/map, vendored Leaflet with subtle Light/Dark theme)
   ========================================================================== */
(function (global) {
    'use strict';
    const M = global.OrbiMobile = global.OrbiMobile || {};

    async function renderIpam({ container }) {
        M.ui.setTopbar({ title: 'IPAM & Subnets', back: true, actions: [{ icon: 'bi-arrow-clockwise', label: 'Refresh', onClick: () => M.router.refresh() }] });
        container.innerHTML = `<div class="m-screen">${M.ui.skelList(4)}</div>`;
        try {
            const res = await M.api.get('/api/network/ipam/pools');
            const pools = res.pools || res.items || [];
            if (!pools.length) { container.innerHTML = `<div class="m-screen">${M.ui.empty('bi-diagram-3', 'No IP pools configured')}</div>`; return; }
            const { esc } = M.ui;
            container.innerHTML = `<div class="m-screen"><div class="m-card-list">${pools.map((p) => {
                const cap = Number(p.total_ips || p.capacity || 0);
                const used = Number(p.used_ips || p.used || 0);
                const pct = cap > 0 ? Math.min(100, Math.round((used / cap) * 100)) : Math.round(Number(p.usage_pct || 0));
                const cls = pct >= 90 ? 'err' : (pct >= 75 ? 'warn' : 'ok');
                return `<div class="m-status-card st-${cls}" data-pool-id="${p.id}">
                    <div class="m-row">
                        <div class="m-card-title">${esc(p.name || 'Pool')}</div>
                        <span class="m-pill m-pill-${cls} m-num">${pct}%</span>
                    </div>
                    <div class="m-card-sub m-mono">${esc(p.cidr || p.network || '')}${p.gateway ? ' · GW ' + esc(p.gateway) : ''}</div>
                    <div class="m-bar" style="margin-top:9px;"><span class="${cls}" style="width:${pct}%;"></span></div>
                    <div class="m-meta-strip">
                        <span>Used <strong>${used}</strong></span>
                        <span>Free <strong>${Math.max(0, cap - used)}</strong></span>
                        <span>Type <strong>${esc(p.pool_type || p.type || '-')}</strong></span>
                    </div>
                </div>`;
            }).join('')}</div></div>`;
            container.querySelectorAll('[data-pool-id]').forEach((el) => el.addEventListener('click', () => M.router.navigate(`#/ipam/pool/${el.dataset.poolId}`)));
        } catch (e) {
            container.innerHTML = `<div class="m-screen">${M.ui.errorState(e.message)}</div>`;
        }
    }

    async function renderIpamPool({ container, params }) {
        M.ui.setTopbar({ title: 'Pool IPs', back: true });
        container.innerHTML = `<div class="m-screen">${M.ui.skelList(4)}</div>`;
        try {
            const res = await M.api.get(`/api/network/ipam/pools/${params.id}/ips`);
            const ips = res.ips || res.allocations || [];
            if (!ips.length) { container.innerHTML = `<div class="m-screen">${M.ui.empty('bi-hdd', 'No IP records in this pool')}</div>`; return; }
            const { esc, statusClass } = M.ui;
            container.innerHTML = `<div class="m-screen"><div class="m-card-list">${ips.slice(0, 80).map((ip) => {
                const st = String(ip.status || 'FREE').toUpperCase();
                const sc = st === 'USED' || st === 'ALLOCATED' ? 'accent' : (st === 'RESERVED' ? 'warn' : 'ok');
                return `<div class="m-status-card st-${sc}" data-ip="${esc(ip.ip_address || '')}">
                    <div class="m-row">
                        <div class="m-card-title m-mono">${esc(ip.ip_address)}</div>
                        <span class="m-pill m-pill-${sc}">${esc(st)}</span>
                    </div>
                    <div class="m-card-sub">${esc(ip.customer_name || ip.assigned_to || ip.device_name || ip.notes || '-')}</div>
                </div>`;
            }).join('')}</div></div>`;
            container.querySelectorAll('[data-ip]').forEach((el) => el.addEventListener('click', () => M.ui.copy(el.dataset.ip, 'IP copied')));
        } catch (e) {
            container.innerHTML = `<div class="m-screen">${M.ui.errorState(e.message)}</div>`;
        }
    }

    async function renderDiscovery({ container }) {
        M.ui.setTopbar({ title: 'Auto Discovery', back: true });
        container.innerHTML = `
            <div class="m-screen">
                <div class="m-tabs" id="mDiscTabs">
                    <button type="button" class="m-tab is-active" data-t="devices">Discovered</button>
                    <button type="button" class="m-tab" data-t="jobs">Jobs</button>
                    <button type="button" class="m-tab" data-t="scopes">Scopes</button>
                </div>
                <div id="mDiscBody">${M.ui.skelList(4)}</div>
            </div>
        `;
        const body = container.querySelector('#mDiscBody');

        async function loadTab(t) {
            container.querySelectorAll('#mDiscTabs .m-tab').forEach((b) => b.classList.toggle('is-active', b.dataset.t === t));
            body.innerHTML = M.ui.skelList(3);
            const { esc, statusClass } = M.ui;
            try {
                if (t === 'devices') {
                    const res = await M.api.get('/api/auto-discovery/devices?per_page=40');
                    const rows = res.devices || res.items || [];
                    body.innerHTML = rows.length ? `<div class="m-card-list">${rows.map((d) => {
                        const sc = statusClass(d.availability || d.status);
                        return `<div class="m-status-card st-${sc}">
                            <div class="m-row"><div class="m-card-title">${esc(d.name || d.hostname || d.ip_address)}</div><span class="m-pill">${esc(d.device_type || 'Unknown')}</span></div>
                            <div class="m-card-sub m-mono">${esc(d.ip_address || '-')}${d.vendor ? ' · ' + esc(d.vendor) : ''}</div>
                        </div>`;
                    }).join('')}</div>` : M.ui.empty('bi-radar', 'No discovered devices yet');
                } else if (t === 'jobs') {
                    const res = await M.api.get('/api/auto-discovery/jobs');
                    const rows = res.jobs || [];
                    body.innerHTML = rows.length ? `<div class="m-card-list">${rows.map((j) => `
                        <div class="m-card m-card-tight">
                            <div class="m-row"><strong>${esc(j.name || 'Job')}</strong><span class="m-pill">${esc(j.status || '-')}</span></div>
                            <div class="m-card-sub m-mono">${esc(j.targets || j.cidr || '-')}</div>
                        </div>
                    `).join('')}</div>` : M.ui.empty('bi-list-task', 'No discovery jobs');
                } else {
                    const res = await M.api.get('/api/auto-discovery/scopes');
                    const rows = res.scopes || [];
                    body.innerHTML = rows.length ? `<div class="m-card-list">${rows.map((s) => `
                        <div class="m-card m-card-tight">
                            <div class="m-row"><strong class="m-mono">${esc(s.cidr || s.name)}</strong><span class="m-pill">${s.authorized ? 'Authorized' : 'Pending'}</span></div>
                        </div>
                    `).join('')}</div>` : M.ui.empty('bi-shield', 'No scopes configured');
                }
            } catch (e) {
                body.innerHTML = M.ui.errorState(e.message);
            }
        }

        container.querySelectorAll('#mDiscTabs .m-tab').forEach((b) => b.addEventListener('click', () => loadTab(b.dataset.t)));
        loadTab('devices');
    }

    async function renderMap({ container }) {
        M.ui.setTopbar({
            title: 'GIS Map',
            actions: [{ icon: 'bi-arrow-clockwise', label: 'Reload', onClick: () => M.router.refresh() }]
        });
        container.innerHTML = `
            <div class="m-screen m-screen-flush">
                <div class="m-map-wrap">
                    <div class="m-map-overlay-top">
                        <button type="button" class="m-chip is-active" data-layer="devices">Devices</button>
                        <button type="button" class="m-chip" data-layer="routes">Fiber Routes</button>
                    </div>
                    <div id="mLeafletCanvas" class="m-map-canvas"></div>
                    <button type="button" class="m-map-fab" id="mMapGpsBtn" aria-label="Locate Me"><i class="bi bi-crosshair"></i></button>
                </div>
            </div>
        `;

        if (typeof L === 'undefined') {
            container.querySelector('#mLeafletCanvas').innerHTML = M.ui.empty('bi-geo-alt', 'Map library unavailable');
            return;
        }

        const map = L.map('mLeafletCanvas', { zoomControl: false }).setView([18.5204, 73.8567], 11);
        L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
            maxZoom: 19,
            attribution: ''
        }).addTo(map);

        const devLayer = L.layerGroup().addTo(map);
        const routeLayer = L.layerGroup();

        try {
            const devRes = await M.api.get('/api/network/gis/devices');
            const devs = (devRes.devices || devRes.items || []).filter((d) => d.latitude && d.longitude);
            const bounds = [];
            devs.forEach((d) => {
                const lat = Number(d.latitude);
                const lng = Number(d.longitude);
                if (!isFinite(lat) || !isFinite(lng)) return;
                bounds.push([lat, lng]);
                const st = M.ui.statusClass(d.status);
                const col = st === 'ok' ? '#10b981' : (st === 'err' ? '#ef4444' : '#f59e0b');
                const marker = L.circleMarker([lat, lng], {
                    radius: 8, color: '#fff', weight: 2, fillColor: col, fillOpacity: 0.92
                }).addTo(devLayer);
                marker.on('click', () => {
                    M.ui.openSheet(`
                        <div class="m-row" style="margin-bottom:8px;">
                            <div>
                                <div style="font-size:16px;font-weight:700;">${M.ui.esc(d.name)}</div>
                                <div class="m-card-sub m-mono">${M.ui.esc(d.ip_address || '')}</div>
                            </div>
                            <span class="m-pill m-pill-${st}">${M.ui.esc(String(d.status || '').toUpperCase())}</span>
                        </div>
                        <div style="display:flex;gap:8px;margin-top:12px;">
                            <a class="m-btn m-btn-sm" style="flex:1;" href="https://maps.google.com/?q=${lat},${lng}" target="_blank" rel="noopener"><i class="bi bi-compass"></i>Directions</a>
                            <button type="button" class="m-btn m-btn-primary m-btn-sm" style="flex:1;" id="mMapOpenDev">Open Detail</button>
                        </div>
                    `, (b) => b.querySelector('#mMapOpenDev')?.addEventListener('click', () => {
                        M.ui.closeSheet();
                        M.router.navigate(M.ui.deviceDetailRoute(d));
                    }));
                });
            });
            if (bounds.length) map.fitBounds(bounds, { padding: [30, 30], maxZoom: 15 });
        } catch (_) {
            M.ui.toast('Could not load map pins');
        }

        container.querySelectorAll('[data-layer]').forEach((btn) => {
            btn.addEventListener('click', async () => {
                btn.classList.toggle('is-active');
                const on = btn.classList.contains('is-active');
                if (btn.dataset.layer === 'devices') {
                    if (on) devLayer.addTo(map); else map.removeLayer(devLayer);
                } else {
                    if (on) {
                        routeLayer.addTo(map);
                        if (!routeLayer.getLayers().length) {
                            const r = await M.api.get('/api/network/gis/fiber-routes').catch(() => ({ routes: [] }));
                            (r.routes || r.fiber_routes || []).forEach((rt) => {
                                const pts = rt.coordinates || rt.path || [];
                                if (Array.isArray(pts) && pts.length >= 2) {
                                    L.polyline(pts, { color: rt.color || '#8b5cf6', weight: 3 }).addTo(routeLayer);
                                }
                            });
                        }
                    } else map.removeLayer(routeLayer);
                }
            });
        });

        container.querySelector('#mMapGpsBtn').addEventListener('click', async () => {
            try {
                if (global.OrbiFieldGps && global.OrbiFieldGps.getCurrentPosition) {
                    const pos = await global.OrbiFieldGps.getCurrentPosition();
                    if (pos && pos.coords) {
                        map.setView([pos.coords.latitude, pos.coords.longitude], 15);
                        L.circleMarker([pos.coords.latitude, pos.coords.longitude], { radius: 7, color: '#fff', weight: 2, fillColor: '#0284c7', fillOpacity: 1 }).addTo(map);
                        return;
                    }
                }
                if (navigator.geolocation) {
                    navigator.geolocation.getCurrentPosition((pos) => {
                        map.setView([pos.coords.latitude, pos.coords.longitude], 15);
                        L.circleMarker([pos.coords.latitude, pos.coords.longitude], { radius: 7, color: '#fff', weight: 2, fillColor: '#0284c7', fillOpacity: 1 }).addTo(map);
                    }, () => M.ui.toast('Location permission denied'));
                }
            } catch (_) {
                M.ui.toast('GPS unavailable');
            }
        });

        return () => { try { map.remove(); } catch (_) { } };
    }

    M.screens = M.screens || {};
    M.screens.tools = { renderIpam, renderIpamPool, renderDiscovery, renderMap };
})(window);
