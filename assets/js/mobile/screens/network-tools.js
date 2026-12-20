/* ==========================================================================
   OrbiNMS Mobile Screens - Phase 9: IPAM (#/ipam), Auto-Discovery (#/discovery),
   and GIS Fiber Map (#/map, vendored Leaflet with subtle Light/Dark theme)
   ========================================================================== */
(function (global) {
    'use strict';
    const M = global.OrbiMobile = global.OrbiMobile || {};

    async function renderIpam({ container }) {
        M.ui.setTopbar({ title: 'IPAM & Subnets', back: true, actions: [{ icon: 'bi-arrow-clockwise', label: 'Refresh', onClick: () => M.router.refresh() }] });
        container.innerHTML = `
            <div class="m-screen">
                <div id="mIpamSummary" class="m-chart-card m-hidden" style="margin-bottom:10px;">
                    <div class="m-row" style="gap:16px;align-items:center;">
                        <div style="width:90px;height:90px;position:relative;flex-shrink:0;">
                            <canvas id="mIpamDonut"></canvas>
                            <div class="m-ring-label" id="mIpamPctLbl" style="font-size:15px;">0%</div>
                        </div>
                        <div style="flex:1;">
                            <div class="m-chart-title" style="margin-bottom:4px;">Global IP Capacity</div>
                            <div class="m-muted m-num" id="mIpamMeta" style="font-size:12px;">-</div>
                        </div>
                    </div>
                </div>
                <div class="m-search-row"><div class="m-search-wrap"><i class="bi bi-search"></i><input id="mPoolQ" type="search" placeholder="Search pool name, CIDR, type..."></div></div>
                <div id="mPoolList">${M.ui.skelList(4)}</div>
            </div>
        `;
        const listEl = container.querySelector('#mPoolList');
        let pools = [];
        function paintSummary() {
            const box = container.querySelector('#mIpamSummary');
            const totCap = pools.reduce((a, p) => a + Number(p.total_ips || p.capacity || 0), 0);
            const totUsed = pools.reduce((a, p) => a + Number(p.used_ips || p.used || 0), 0);
            if (!box || totCap <= 0) return;
            box.classList.remove('m-hidden');
            const pct = Math.min(100, Math.round((totUsed / totCap) * 100));
            const pctEl = container.querySelector('#mIpamPctLbl');
            const metaEl = container.querySelector('#mIpamMeta');
            if (pctEl) pctEl.textContent = `${pct}%`;
            if (metaEl) metaEl.textContent = `${totUsed} used · ${Math.max(0, totCap - totUsed)} free · ${pools.length} pools`;
            const pal = M.charts.palette();
            M.charts.donut(container.querySelector('#mIpamDonut'), ['Used', 'Free'], [totUsed, Math.max(0, totCap - totUsed)], [pct >= 85 ? pal.err : pal.accent, pal.grid]);
        }
        function paint(q = '') {
            const { esc } = M.ui;
            const list = pools.filter((p) => !q || `${p.name || ''} ${p.cidr || p.network || ''} ${p.pool_type || p.type || ''}`.toLowerCase().includes(q));
            if (!list.length) { listEl.innerHTML = M.ui.empty('bi-diagram-3', 'No IP pools found'); return; }
            listEl.innerHTML = `<div class="m-card-list">${list.map((p) => {
                const cap = Number(p.total_ips || p.capacity || 0);
                const used = Number(p.used_ips || p.used || 0);
                const pct = cap > 0 ? Math.min(100, Math.round((used / cap) * 100)) : Math.round(Number(p.usage_pct || 0));
                const cls = pct >= 90 ? 'err' : (pct >= 75 ? 'warn' : 'ok');
                return `<div class="m-bento-card" data-pool-id="${p.id}" style="border-left:3px solid var(--${cls});">
                    <div class="m-row">
                        <div class="m-card-title">${esc(p.name || 'Pool')}</div>
                        <span class="m-pill m-pill-${cls} m-num">${pct}%</span>
                    </div>
                    <div class="m-card-sub m-mono">${esc(p.cidr || p.network || '')}${p.gateway ? ' · GW ' + esc(p.gateway) : ''}</div>
                    <div class="m-bar" style="height:6px;margin-top:9px;"><span style="width:${pct}%;background:var(--${cls});"></span></div>
                    <div class="m-meta-strip">
                        <span>Used <strong>${used}</strong></span>
                        <span>Free <strong>${Math.max(0, cap - used)}</strong></span>
                        <span>Type <strong>${esc(p.pool_type || p.type || '-')}</strong></span>
                    </div>
                </div>`;
            }).join('')}</div>`;
            listEl.querySelectorAll('[data-pool-id]').forEach((el) => el.addEventListener('click', () => M.router.navigate(`#/ipam/pool/${el.dataset.poolId}`)));
        }
        try {
            const res = await M.api.get('/api/network/ipam/pools');
            pools = res.pools || res.items || [];
            paintSummary();
            paint('');
        } catch (e) { listEl.innerHTML = M.ui.errorState(e.message); }
        container.querySelector('#mPoolQ').addEventListener('input', (e) => paint(e.target.value.trim().toLowerCase()));
        return () => M.charts.destroyAll();
    }

    async function renderIpamPool({ container, params }) {
        M.ui.setTopbar({ title: 'Pool Detail', back: true });
        container.innerHTML = `
            <div class="m-screen">
                <div class="m-tabs" id="mIpamTabs">
                    <button type="button" class="m-tab is-active" data-t="ips">IP Allocations</button>
                    <button type="button" class="m-tab" data-t="subs">Sub-Pools</button>
                </div>
                <div id="mIpamBody">${M.ui.skelList(4)}</div>
            </div>
        `;
        const body = container.querySelector('#mIpamBody');

        async function loadTab(t) {
            container.querySelectorAll('#mIpamTabs .m-tab').forEach((b) => b.classList.toggle('is-active', b.dataset.t === t));
            body.innerHTML = M.ui.skelList(3);
            const { esc } = M.ui;
            try {
                if (t === 'subs') {
                    const res = await M.api.get('/api/network/ipam/sub-pools');
                    const all = res.sub_pools || res.items || [];
                    const subs = all.filter((s) => String(s.parent_pool_id || s.pool_id) === String(params.id));
                    body.innerHTML = subs.length ? `<div class="m-card-list">${subs.map((s) => {
                        const pct = Math.min(100, Math.round(Number(s.usage_pct || 0)));
                        const cls = pct >= 90 ? 'err' : (pct >= 75 ? 'warn' : 'ok');
                        return `<div class="m-status-card st-${cls}">
                            <div class="m-row"><div class="m-card-title">${esc(s.name || 'Sub-Pool')}</div><span class="m-pill m-pill-${cls}">${pct}%</span></div>
                            <div class="m-card-sub m-mono">${esc(s.cidr || '')}${s.vlan ? ' · VLAN ' + esc(s.vlan) : ''}</div>
                            <div class="m-bar" style="margin-top:8px;"><span class="${cls}" style="width:${pct}%;"></span></div>
                        </div>`;
                    }).join('')}</div>` : M.ui.empty('bi-diagram-2', 'No sub-pools carved in this pool');
                } else {
                    const res = await M.api.get(`/api/network/ipam/pools/${params.id}/ips`);
                    const ips = res.ips || res.allocations || [];
                    body.innerHTML = `
                        <div class="m-search-row">
                            <div class="m-search-wrap"><i class="bi bi-search"></i><input id="mIpQ" type="search" placeholder="Search IP, customer, device..."></div>
                            <button type="button" class="m-filter-btn" id="mIpViewToggle" title="Toggle Grid/List"><i class="bi bi-grid-3x3-gap"></i></button>
                        </div>
                        <div class="m-chips" id="mIpSt">
                            <button type="button" class="m-chip is-active" data-st="">All</button>
                            <button type="button" class="m-chip" data-st="FREE">Free</button>
                            <button type="button" class="m-chip" data-st="USED">Used</button>
                            <button type="button" class="m-chip" data-st="RESERVED">Reserved</button>
                        </div>
                        <div id="mIpList"></div>
                    `;
                    const ipListEl = body.querySelector('#mIpList');
                    const toggleBtn = body.querySelector('#mIpViewToggle');
                    let stFilt = '';
                    let q = '';
                    let gridMode = true;
                    function openIpSheet(ip) {
                        M.ui.openSheet(`
                            <div class="m-row" style="margin-bottom:10px;">
                                <div style="font-size:17px;font-weight:700;" class="m-mono">${esc(ip.ip_address)}</div>
                                <span class="m-pill">${esc(String(ip.status || 'FREE').toUpperCase())}</span>
                            </div>
                            <div class="m-kv-grid" style="margin-bottom:14px;">
                                <div class="m-kv"><div class="m-kv-k">Assigned To</div><div class="m-kv-v">${esc(ip.customer_name || ip.assigned_to || ip.device_name || '-')}</div></div>
                                <div class="m-kv"><div class="m-kv-k">Type</div><div class="m-kv-v">${esc(ip.type || ip.allocation_type || '-')}</div></div>
                            </div>
                            ${ip.notes ? `<div class="m-muted" style="font-size:13px;margin-bottom:14px;">${esc(ip.notes)}</div>` : ''}
                            <button type="button" class="m-btn m-btn-primary m-btn-block" id="mIpCopyBtn"><i class="bi bi-copy"></i>Copy IP</button>
                        `, (sb) => sb.querySelector('#mIpCopyBtn').addEventListener('click', () => M.ui.copy(ip.ip_address, 'IP copied')));
                    }
                    function paintIps() {
                        const list = ips.filter((ip) => {
                            const st = String(ip.status || 'FREE').toUpperCase();
                            if (stFilt === 'USED' && st !== 'USED' && st !== 'ALLOCATED') return false;
                            if (stFilt === 'FREE' && st !== 'FREE' && st !== 'AVAILABLE') return false;
                            if (stFilt === 'RESERVED' && st !== 'RESERVED') return false;
                            if (q && !`${ip.ip_address || ''} ${ip.customer_name || ''} ${ip.assigned_to || ''} ${ip.device_name || ''} ${ip.notes || ''}`.toLowerCase().includes(q)) return false;
                            return true;
                        });
                        if (!list.length) { ipListEl.innerHTML = M.ui.empty('bi-hdd', 'No matching IP records'); return; }
                        if (gridMode) {
                            ipListEl.innerHTML = `<div class="m-ip-grid">${list.slice(0, 128).map((ip, idx) => {
                                const st = String(ip.status || 'FREE').toUpperCase();
                                const tCls = (st === 'USED' || st === 'ALLOCATED') ? 'used' : (st === 'RESERVED' ? 'reserved' : 'free');
                                const lastOctet = String(ip.ip_address || '').split('.').pop();
                                return `<button type="button" class="m-ip-tile ${tCls}" data-ip-idx="${idx}" title="${esc(ip.ip_address)}">.${esc(lastOctet)}</button>`;
                            }).join('')}</div>`;
                        } else {
                            ipListEl.innerHTML = `<div class="m-card-list">${list.slice(0, 80).map((ip, idx) => {
                                const st = String(ip.status || 'FREE').toUpperCase();
                                const sc = st === 'USED' || st === 'ALLOCATED' ? 'accent' : (st === 'RESERVED' ? 'warn' : 'ok');
                                return `<div class="m-bento-card" data-ip-idx="${idx}" style="border-left:3px solid var(--${sc});">
                                    <div class="m-row">
                                        <div class="m-card-title m-mono">${esc(ip.ip_address)}</div>
                                        <span class="m-pill m-pill-${sc}">${esc(st)}</span>
                                    </div>
                                    <div class="m-card-sub">${esc(ip.customer_name || ip.assigned_to || ip.device_name || ip.notes || '-')}</div>
                                </div>`;
                            }).join('')}</div>`;
                        }
                        ipListEl.querySelectorAll('[data-ip-idx]').forEach((el) => el.addEventListener('click', () => {
                            const ip = list[Number(el.dataset.ipIdx)];
                            if (ip) openIpSheet(ip);
                        }));
                    }
                    toggleBtn.addEventListener('click', () => {
                        gridMode = !gridMode;
                        toggleBtn.innerHTML = `<i class="bi ${gridMode ? 'bi-grid-3x3-gap' : 'bi-list-ul'}"></i>`;
                        paintIps();
                    });
                    body.querySelector('#mIpQ').addEventListener('input', (e) => { q = e.target.value.trim().toLowerCase(); paintIps(); });
                    body.querySelectorAll('#mIpSt .m-chip').forEach((c) => c.addEventListener('click', () => {
                        body.querySelectorAll('#mIpSt .m-chip').forEach((x) => x.classList.remove('is-active'));
                        c.classList.add('is-active');
                        stFilt = c.dataset.st;
                        paintIps();
                    }));
                    paintIps();
                }
            } catch (e) { body.innerHTML = M.ui.errorState(e.message); }
        }

        container.querySelectorAll('#mIpamTabs .m-tab').forEach((b) => b.addEventListener('click', () => loadTab(b.dataset.t)));
        loadTab('ips');
    }

    async function renderDiscovery({ container }) {
        M.ui.setTopbar({ title: 'Auto Discovery', back: true });
        container.innerHTML = `
            <div class="m-screen">
                <div id="mDiscSummary" class="m-bento-3" style="margin-bottom:10px;"></div>
                <div class="m-tabs" id="mDiscTabs">
                    <button type="button" class="m-tab is-active" data-t="devices">Discovered</button>
                    <button type="button" class="m-tab" data-t="jobs">Jobs</button>
                    <button type="button" class="m-tab" data-t="scopes">Scopes</button>
                    <button type="button" class="m-tab" data-t="topo">Topology</button>
                </div>
                <div id="mDiscBody">${M.ui.skelList(4)}</div>
            </div>
        `;
        const body = container.querySelector('#mDiscBody');
        const discSum = container.querySelector('#mDiscSummary');
        async function loadDiscSummary() {
            if (!discSum) return;
            try {
                const [dv, jb, sc] = await Promise.all([
                    M.api.get('/api/auto-discovery/devices?per_page=1').catch(() => ({})),
                    M.api.get('/api/auto-discovery/jobs').catch(() => ({})),
                    M.api.get('/api/auto-discovery/scopes').catch(() => ({}))
                ]);
                const devTot = (dv.pagination && dv.pagination.total) || (dv.devices || dv.items || []).length || 0;
                const jobsTot = (jb.jobs || []).length || 0;
                const authTot = (sc.scopes || []).filter((x) => x.authorized).length;
                discSum.innerHTML = `
                    <div class="m-bento-card" style="padding:10px;text-align:center;"><div class="m-kpi-label" style="justify-content:center;">Nodes</div><div class="m-num" style="font-size:18px;font-weight:800;">${devTot}</div></div>
                    <div class="m-bento-card" style="padding:10px;text-align:center;"><div class="m-kpi-label" style="justify-content:center;color:var(--ok);">Scopes</div><div class="m-num" style="font-size:18px;font-weight:800;color:var(--ok);">${authTot}</div></div>
                    <div class="m-bento-card" style="padding:10px;text-align:center;"><div class="m-kpi-label" style="justify-content:center;">Jobs</div><div class="m-num" style="font-size:18px;font-weight:800;">${jobsTot}</div></div>`;
            } catch (_) { }
        }
        loadDiscSummary();

        async function loadTab(t) {
            container.querySelectorAll('#mDiscTabs .m-tab').forEach((b) => b.classList.toggle('is-active', b.dataset.t === t));
            body.innerHTML = M.ui.skelList(3);
            const { esc, statusClass } = M.ui;
            try {
                if (t === 'devices') {
                    const res = await M.api.get('/api/auto-discovery/devices?per_page=50');
                    const rows = res.devices || res.items || [];
                    body.innerHTML = rows.length ? `<div class="m-card-list">${rows.map((d, idx) => {
                        const sc = statusClass(d.availability || d.status);
                        return `<div class="m-status-card st-${sc}" data-di="${idx}">
                            <div class="m-row"><div class="m-card-title">${esc(d.name || d.hostname || d.ip_address)}</div><span class="m-pill">${esc(d.device_type || 'Unknown')}</span></div>
                            <div class="m-card-sub m-mono">${esc(d.ip_address || '-')}${d.vendor ? ' · ' + esc(d.vendor) : ''}</div>
                        </div>`;
                    }).join('')}</div>` : M.ui.empty('bi-radar', 'No discovered devices yet');
                    body.querySelectorAll('[data-di]').forEach((el) => el.addEventListener('click', () => {
                        const d = rows[Number(el.dataset.di)];
                        if (!d) return;
                        M.ui.openSheet(`
                            <div style="font-size:16px;font-weight:700;margin-bottom:4px;">${esc(d.name || d.hostname || d.ip_address)}</div>
                            <div class="m-card-sub m-mono" style="margin-bottom:12px;">${esc(d.ip_address || '')}</div>
                            <div class="m-kv-grid">
                                <div class="m-kv"><div class="m-kv-k">Vendor</div><div class="m-kv-v">${esc(d.vendor || '-')}</div></div>
                                <div class="m-kv"><div class="m-kv-k">Model</div><div class="m-kv-v">${esc(d.model || '-')}</div></div>
                                <div class="m-kv"><div class="m-kv-k">MAC</div><div class="m-kv-v m-mono" style="font-size:11.5px;">${esc(d.mac_address || '-')}</div></div>
                                <div class="m-kv"><div class="m-kv-k">SNMP</div><div class="m-kv-v">${esc(d.snmp_status || d.snmp_version || '-')}</div></div>
                            </div>
                        `);
                    }));
                } else if (t === 'jobs') {
                    const res = await M.api.get('/api/auto-discovery/jobs');
                    const rows = res.jobs || [];
                    body.innerHTML = rows.length ? `<div class="m-card-list">${rows.map((j) => `
                        <div class="m-card m-card-tight">
                            <div class="m-row"><strong>${esc(j.name || 'Job')}</strong><span class="m-pill">${esc(j.status || '-')}</span></div>
                            <div class="m-card-sub m-mono">${esc(j.targets || j.cidr || '-')}</div>
                        </div>
                    `).join('')}</div>` : M.ui.empty('bi-list-task', 'No discovery jobs');
                } else if (t === 'scopes') {
                    const res = await M.api.get('/api/auto-discovery/scopes');
                    const rows = res.scopes || [];
                    body.innerHTML = rows.length ? `<div class="m-card-list">${rows.map((s) => `
                        <div class="m-card m-card-tight">
                            <div class="m-row"><strong class="m-mono">${esc(s.cidr || s.name)}</strong><span class="m-pill">${s.authorized ? 'Authorized' : 'Pending'}</span></div>
                        </div>
                    `).join('')}</div>` : M.ui.empty('bi-shield', 'No scopes configured');
                } else {
                    const res = await M.api.get('/api/auto-discovery/topology?include_monitored=true');
                    const nodes = res.nodes || [];
                    const edges = res.edges || res.links || [];
                    if (!nodes.length) { body.innerHTML = M.ui.empty('bi-diagram-3', 'No topology links discovered'); return; }
                    const adj = new Map();
                    edges.forEach((e) => {
                        const s = String(e.source || e.from || '');
                        const tg = String(e.target || e.to || '');
                        if (!adj.has(s)) adj.set(s, []);
                        if (!adj.has(tg)) adj.set(tg, []);
                        adj.get(s).push({ id: tg, proto: e.protocol || e.type || '' });
                        adj.get(tg).push({ id: s, proto: e.protocol || e.type || '' });
                    });
                    const nodeMap = new Map(nodes.map((n) => [String(n.id), n]));
                    body.innerHTML = `<div class="m-card-list">${nodes.slice(0, 50).map((n) => {
                        const nbrs = adj.get(String(n.id)) || [];
                        const protos = Array.from(new Set(nbrs.map((x) => String(x.proto || '').toUpperCase()).filter(Boolean))).slice(0, 3);
                        return `<div class="m-bento-card" data-tn="${esc(n.id)}" style="border-left:3px solid var(--${statusClass(n.status)});">
                            <div class="m-row">
                                <div class="m-row-start" style="min-width:0;flex:1;">
                                    ${M.ui.deviceAvatarHtml(n.device_type || n.category)}
                                    <div style="min-width:0;">
                                        <div class="m-card-title">${esc(n.label || n.name || n.id)}</div>
                                        <div class="m-card-sub m-mono">${esc(n.ip_address || n.ip || n.device_type || '')}</div>
                                    </div>
                                </div>
                                <span class="m-pill">${nbrs.length} links</span>
                            </div>
                            ${protos.length ? `<div style="display:flex;gap:4px;margin-top:8px;flex-wrap:wrap;">${protos.map((pr) => `<span class="m-pill m-pill-info" style="font-size:10px;">${esc(pr)}</span>`).join('')}</div>` : ''}
                        </div>`;
                    }).join('')}</div>`;
                    body.querySelectorAll('[data-tn]').forEach((el) => el.addEventListener('click', () => {
                        const nid = el.dataset.tn;
                        const n = nodeMap.get(nid) || {};
                        const nbrs = adj.get(nid) || [];
                        M.ui.openSheet(`
                            <div style="font-size:16px;font-weight:700;margin-bottom:4px;">${esc(n.label || n.name || nid)}</div>
                            <div class="m-card-sub m-mono" style="margin-bottom:12px;">${esc(n.ip_address || n.ip || '')}</div>
                            <div class="m-sec-title" style="margin-bottom:8px;">Neighbors (${nbrs.length})</div>
                            ${nbrs.length ? `<div class="m-card-list">${nbrs.map((nb) => {
                                const peer = nodeMap.get(nb.id) || {};
                                return `<div class="m-card m-card-tight"><div class="m-row"><strong>${esc(peer.label || peer.name || nb.id)}</strong><span class="m-pill">${esc(nb.proto || 'LINK')}</span></div></div>`;
                            }).join('')}</div>` : M.ui.empty('bi-link', 'No linked neighbors')}
                        `);
                    }));
                }
            } catch (e) { body.innerHTML = M.ui.errorState(e.message); }
        }

        container.querySelectorAll('#mDiscTabs .m-tab').forEach((b) => b.addEventListener('click', () => loadTab(b.dataset.t)));
        loadTab('devices');
    }

    async function renderMap({ container }) {
        M.ui.setTopbar({
            title: 'GIS Map',
            actions: [
                { icon: 'bi-search', label: 'Find Pin', onClick: () => openPinSearch() },
                { icon: 'bi-arrow-clockwise', label: 'Reload', onClick: () => M.router.refresh() }
            ]
        });
        container.innerHTML = `
            <div class="m-screen m-screen-flush">
                <div class="m-map-wrap">
                    <div class="m-map-overlay-top">
                        <button type="button" class="m-chip is-active" data-layer="devices">Devices</button>
                        <button type="button" class="m-chip" data-layer="routes">Fiber Routes</button>
                        <button type="button" class="m-chip" data-layer="junctions">Junctions</button>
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
        L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19, attribution: '' }).addTo(map);

        const devLayer = L.layerGroup().addTo(map);
        const routeLayer = L.layerGroup();
        const juncLayer = L.layerGroup();
        let allPins = [];

        function openPinSearch() {
            M.ui.openSheet(`
                <div style="font-size:16px;font-weight:700;margin-bottom:10px;">Jump to Device</div>
                <div class="m-search-wrap" style="margin-bottom:10px;"><i class="bi bi-search"></i><input id="mPinQ" type="search" placeholder="Name or IP..."></div>
                <div id="mPinList" class="m-card-list"></div>
            `, (sb) => {
                const inp = sb.querySelector('#mPinQ');
                const out = sb.querySelector('#mPinList');
                function draw(q = '') {
                    const hits = allPins.filter((d) => !q || `${d.name || ''} ${d.ip_address || ''}`.toLowerCase().includes(q)).slice(0, 15);
                    out.innerHTML = hits.map((d, i) => `<div class="m-card m-card-tight" data-pi="${i}"><strong>${M.ui.esc(d.name)}</strong><div class="m-card-sub m-mono">${M.ui.esc(d.ip_address || '')}</div></div>`).join('');
                    out.querySelectorAll('[data-pi]').forEach((el) => el.addEventListener('click', () => {
                        const d = hits[Number(el.dataset.pi)];
                        M.ui.closeSheet();
                        map.setView([Number(d.latitude), Number(d.longitude)], 16);
                    }));
                }
                inp.addEventListener('input', () => draw(inp.value.trim().toLowerCase()));
                draw('');
            });
        }

        try {
            const devRes = await M.api.get('/api/network/gis/devices');
            allPins = (devRes.devices || devRes.items || []).filter((d) => d.latitude && d.longitude);
            const bounds = [];
            allPins.forEach((d) => {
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
                        <div class="m-row" style="margin-bottom:10px;gap:10px;">
                            <div class="m-row-start" style="min-width:0;flex:1;">
                                ${M.ui.deviceAvatarHtml(d.device_category || d.device_type)}
                                <div style="min-width:0;">
                                    <div style="font-size:16px;font-weight:800;" class="m-truncate">${M.ui.esc(d.name)}</div>
                                    <div class="m-card-sub m-mono">${M.ui.esc(d.ip_address || '')}${d.site ? ' · ' + M.ui.esc(d.site) : ''}</div>
                                </div>
                            </div>
                            <span class="m-pill m-pill-${st}">${M.ui.esc(String(d.status || '').toUpperCase())}</span>
                        </div>
                        <div class="m-stat-strip" style="margin-bottom:12px;">
                            <div class="m-stat-cell"><div class="m-stat-k">Latency</div><div class="m-stat-v">${d.latency_ms ?? d.last_response_time_ms ?? '-'} ms</div></div>
                            <div class="m-stat-cell"><div class="m-stat-k">CPU</div><div class="m-stat-v">${d.cpu_usage != null ? d.cpu_usage + '%' : '-'}</div></div>
                            <div class="m-stat-cell"><div class="m-stat-k">Alarms</div><div class="m-stat-v" style="color:${(d.active_alarms_count || 0) > 0 ? 'var(--err)' : 'inherit'};">${d.active_alarms_count || 0}</div></div>
                        </div>
                        <div style="display:flex;gap:8px;">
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
                const lyr = btn.dataset.layer;
                if (lyr === 'devices') {
                    if (on) devLayer.addTo(map); else map.removeLayer(devLayer);
                } else if (lyr === 'routes') {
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
                } else if (lyr === 'junctions') {
                    if (on) {
                        juncLayer.addTo(map);
                        if (!juncLayer.getLayers().length) {
                            const r = await M.api.get('/api/network/gis/fiber-junctions').catch(() => ({ junctions: [] }));
                            (r.junctions || r.fiber_junctions || []).forEach((j) => {
                                const lat = Number(j.latitude);
                                const lng = Number(j.longitude);
                                if (isFinite(lat) && isFinite(lng)) {
                                    L.circleMarker([lat, lng], { radius: 6, color: '#fff', weight: 1.5, fillColor: '#8b5cf6', fillOpacity: 0.9 })
                                        .bindTooltip(j.name || 'Junction').addTo(juncLayer);
                                }
                            });
                        }
                    } else map.removeLayer(juncLayer);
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
