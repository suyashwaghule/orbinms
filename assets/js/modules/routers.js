/**
 * OrbiNMS Multi-Vendor Routers Controller
 * Manages CRUD, live SNMP polling, BGP/OSPF/VRRP/DOM diagnostics, and guarded SNMP RW ops.
 */
(function (global) {
    'use strict';

    const state = {
        routers: [],
        viewMode: 'grid',
        activeRouterId: null,
        routerModal: null,
        inspectorModal: null,
        filters: { status: '', vendor: '', role: '', rw: false },
        filterDrawer: null,
    };

    function esc(value) {
        if (value === null || value === undefined) return '';
        return String(value)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function showToast(message, variant = 'info') {
        const container = document.getElementById('routerToastContainer');
        if (!container) return;
        const bg = {
            success: 'text-bg-success',
            danger: 'text-bg-danger',
            warning: 'text-bg-warning',
            info: 'text-bg-dark border border-info',
        }[variant] || 'text-bg-dark';

        const el = document.createElement('div');
        el.className = `toast align-items-center ${bg} mb-2`;
        el.setAttribute('role', 'alert');
        el.innerHTML = `
            <div class="d-flex">
                <div class="toast-body">${esc(message)}</div>
                <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button>
            </div>`;
        container.appendChild(el);
        const toast = new bootstrap.Toast(el, { delay: 3800 });
        toast.show();
        el.addEventListener('hidden.bs.toast', () => el.remove());
    }

    function formatBps(bps) {
        const n = Number(bps);
        if (!Number.isFinite(n) || n <= 0) return '-';
        if (n >= 1e9) return `${(n / 1e9).toFixed(2)} Gbps`;
        if (n >= 1e6) return `${(n / 1e6).toFixed(1)} Mbps`;
        if (n >= 1e3) return `${(n / 1e3).toFixed(1)} Kbps`;
        return `${Math.round(n)} bps`;
    }

    function formatUptime(sec) {
        const s = Number(sec);
        if (!Number.isFinite(s) || s <= 0) return '-';
        const d = Math.floor(s / 86400);
        const h = Math.floor((s % 86400) / 3600);
        const m = Math.floor((s % 3600) / 60);
        return d > 0 ? `${d}d ${h}h` : `${h}h ${m}m`;
    }

    function statusBadge(status) {
        const st = String(status || 'unknown').toLowerCase();
        const cls = st === 'online' ? 'bg-success' : st === 'degraded' ? 'bg-warning text-dark' : 'bg-danger';
        return `<span class="badge ${cls}">${esc(st.toUpperCase())}</span>`;
    }

    function supportTierBadge(r) {
        const isVerified = String(r?.support_tier || 'verified').toLowerCase() === 'verified';
        return isVerified
            ? '<span class="badge bg-success-subtle text-success border border-success-subtle ms-1" style="font-size:0.65rem;"><i class="bi bi-patch-check-fill me-1"></i>Verified</span>'
            : '<span class="badge bg-warning-subtle text-warning-emphasis border border-warning-subtle ms-1" style="font-size:0.65rem;"><i class="bi bi-lightning-charge me-1"></i>Beta</span>';
    }

    function monitoringMethodBadge(r) {
        const mp = r?.monitoring_profile || {};
        const isIcmp = String(r?.discovery_protocol || mp.discovery_protocol || 'SNMP').toUpperCase() === 'ICMP' || r?.monitoring_mode === 'icmp_only';
        const label = r?.monitoring_method_label || mp.method_label || (isIcmp ? 'Ping Only' : `SNMP${String(r?.snmp_version || 'v2c').toLowerCase()}`);
        return `<span class="badge bg-light text-secondary border font-monospace" style="font-size:0.68rem;" title="${isIcmp ? 'ICMP Ping availability only' : `Monitored via ${esc(label)}`}">${esc(label)}</span>`;
    }

    function updateKpis(routers) {
        const total = routers.length;
        const online = routers.filter((r) => String(r.status).toLowerCase() === 'online').length;
        const offline = total - online;
        const rw = routers.filter((r) => Boolean(r.write_privilege_enabled)).length;
        document.getElementById('kpi-total').textContent = total;
        document.getElementById('kpi-online').textContent = online;
        document.getElementById('kpi-offline').textContent = offline;
        document.getElementById('kpi-rw').textContent = rw;
    }

    function getFilteredRouters() {
        const q = (document.getElementById('filter-search')?.value || '').trim().toLowerCase();
        const vendor = String(state.filters.vendor || '').trim().toLowerCase();
        const role = String(state.filters.role || '').trim().toLowerCase();
        const status = String(state.filters.status || '').trim().toLowerCase();
        const rwOnly = Boolean(state.filters.rw);

        return state.routers.filter((r) => {
            if (vendor && String(r.vendor || '').toLowerCase() !== vendor) return false;
            if (role && String(r.role || '').toLowerCase() !== role) return false;
            if (rwOnly && !r.write_privilege_enabled) return false;
            if (status) {
                const st = String(r.status || '').toLowerCase();
                if (status === 'non_online') {
                    if (st === 'online') return false;
                } else if (st !== status) {
                    return false;
                }
            }
            if (q) {
                const hay = [r.name, r.ip_address, r.vendor, r.model, r.site, r.location, r.os_platform]
                    .map((v) => String(v || '').toLowerCase())
                    .join(' ');
                if (!hay.includes(q)) return false;
            }
            return true;
        });
    }

    function renderRouters() {
        const container = document.getElementById('routers-container');
        if (!container) return;
        const items = getFilteredRouters();

        if (!items.length) {
            const noDevs = !state.routers || state.routers.length === 0;
            container.innerHTML = noDevs ? `
                <div class="noc-empty-card text-center py-5">
                    <i class="bi bi-signpost-split fs-1 text-primary d-block mb-2"></i>
                    <h5 class="fw-bold mb-1">No Routers Added Yet</h5>
                    <p class="text-secondary small mb-3">Add your first BGP, core, or edge router to monitor interfaces, CPU/memory, and SNMP telemetry.</p>
                    <div class="d-flex justify-content-center align-items-center gap-2 flex-wrap">
                        <button type="button" class="btn btn-sm btn-primary px-3 fw-semibold" onclick="window.openOrbiGuidedWizard ? openOrbiGuidedWizard({ preselectCategory: 'router', onManualFallback: OrbiRouters.openCreateModal }) : OrbiRouters.openCreateModal()">
                            <i class="bi bi-magic me-1"></i>Add 1st Router (Guided Setup)
                        </button>
                        <button type="button" class="btn btn-sm btn-outline-secondary px-3 fw-semibold" onclick="OrbiRouters.openCreateModal()">
                            <i class="bi bi-plus-lg me-1"></i>Add 1st Router
                        </button>
                    </div>
                </div>` : `
                <div class="noc-empty-card text-center py-5">
                    <i class="bi bi-router fs-1 text-secondary d-block mb-2"></i>
                    <p class="text-secondary mb-3">No routers matched your filters.</p>
                    <button type="button" class="btn btn-sm btn-outline-secondary" onclick="OrbiRouters.resetFilters();">Reset Filters</button>
                </div>`;
            return;
        }

        if (state.viewMode === 'table') {
            container.innerHTML = `
                <div class="table-responsive">
                    <table class="table table-hover table-dark-noc align-middle">
                        <thead>
                            <tr>
                                <th>Name</th>
                                <th>IP Address</th>
                                <th>Vendor / Model</th>
                                <th>Role</th>
                                <th>CPU / Mem / Temp</th>
                                <th>Status</th>
                                <th>RW</th>
                                <th class="text-end">Actions</th>
                            </tr>
                        </thead>
                        <tbody>
                            ${items.map((r) => `
                                <tr>
                                    <td>
                                        <div class="fw-semibold">${esc(r.name)}</div>
                                        <small class="text-secondary">${esc(r.site || r.location || '-')}</small>
                                    </td>
                                    <td class="mono">${esc(r.ip_address)}</td>
                                    <td>${esc(r.vendor || '-')} ${supportTierBadge(r)} <small class="text-secondary">${esc(r.model || '')}</small></td>
                                    <td><span class="badge bg-secondary bg-opacity-50">${esc(r.role || 'router')}</span></td>
                                    <td>${r.cpu_usage != null ? `${r.cpu_usage}%` : '-'} / ${r.memory_usage != null ? `${r.memory_usage}%` : '-'} / ${r.temperature != null ? `${r.temperature}C` : '-'}</td>
                                    <td>${statusBadge(r.status)}</td>
                                    <td><div class="d-flex align-items-center gap-1 flex-wrap">${monitoringMethodBadge(r)}${String(r.discovery_protocol || '').toUpperCase() === 'ICMP' ? '' : (r.write_privilege_enabled ? '<span class="badge bg-info text-dark">RW</span>' : '<span class="badge bg-secondary">RO</span>')}</div></td>
                                    <td class="text-end">
                                        <div class="btn-group btn-group-sm">
                                            <button class="btn btn-outline-primary" onclick="OrbiRouters.openInspector(${r.id})" title="Diagnostics"><i class="bi bi-sliders"></i></button>
                                            <button class="btn btn-outline-info" onclick="OrbiRouters.pingRouter(${r.id})" title="Ping"><i class="bi bi-broadcast"></i></button>
                                            <button class="btn btn-outline-secondary" onclick="OrbiRouters.openEditModal(${r.id})" title="Edit"><i class="bi bi-pencil"></i></button>
                                            <button class="btn btn-outline-danger" onclick="OrbiRouters.deleteRouter(${r.id})" title="Delete"><i class="bi bi-trash"></i></button>
                                        </div>
                                    </td>
                                </tr>
                            `).join('')}
                        </tbody>
                    </table>
                </div>`;
            return;
        }

        container.innerHTML = `<div class="router-grid">${items.map((r) => `
            <div class="router-card">
                <div class="d-flex justify-content-between align-items-start gap-2">
                    <div>
                        <div class="fw-semibold fs-6">${esc(r.name)}</div>
                        <div class="small text-secondary mono">${esc(r.ip_address)}</div>
                    </div>
                    <div class="d-flex flex-column align-items-end gap-1">
                        ${statusBadge(r.status)}
                        <div class="d-flex align-items-center gap-1">
                            ${monitoringMethodBadge(r)}
                            ${String(r.discovery_protocol || '').toUpperCase() === 'ICMP' ? '' : `<span class="badge ${r.write_privilege_enabled ? 'bg-info text-dark' : 'bg-secondary bg-opacity-50'}">${r.write_privilege_enabled ? 'RW Enabled' : 'Read-Only'}</span>`}
                        </div>
                    </div>
                </div>
                <div class="small text-secondary mt-2">
                    ${esc(r.vendor || 'Generic')} ${supportTierBadge(r)} ${r.model ? '&middot; ' + esc(r.model) : ''} ${r.os_platform ? '(' + esc(r.os_platform) + ')' : ''}
                </div>
                <div class="router-metric-row">
                    <div class="router-metric-item">
                        <small>CPU</small>
                        <span>${r.cpu_usage != null ? `${r.cpu_usage}%` : '-'}</span>
                    </div>
                    <div class="router-metric-item">
                        <small>Memory</small>
                        <span>${r.memory_usage != null ? `${r.memory_usage}%` : '-'}</span>
                    </div>
                    <div class="router-metric-item">
                        <small>Uptime</small>
                        <span>${formatUptime(r.uptime_seconds)}</span>
                    </div>
                </div>
                <div class="d-flex justify-content-between align-items-center pt-1">
                    <span class="badge bg-secondary bg-opacity-50">${esc(r.role || 'core')}</span>
                    <div class="btn-group btn-group-sm">
                        <button class="btn btn-outline-primary" onclick="OrbiRouters.openInspector(${r.id})">Inspect</button>
                        <button class="btn btn-outline-info" onclick="OrbiRouters.pingRouter(${r.id})" title="Ping"><i class="bi bi-broadcast"></i></button>
                        <button class="btn btn-outline-secondary" onclick="OrbiRouters.openEditModal(${r.id})" title="Edit"><i class="bi bi-pencil"></i></button>
                        <button class="btn btn-outline-danger" onclick="OrbiRouters.deleteRouter(${r.id})" title="Delete"><i class="bi bi-trash"></i></button>
                    </div>
                </div>
            </div>
        `).join('')}</div>`;
    }

    function showLoadingSkeleton() {
        const container = document.getElementById('routers-container');
        if (window.OrbiSkeleton) {
            OrbiSkeleton.setKpiLoading(['#kpi-total', '#kpi-online', '#kpi-offline', '#kpi-rw'], true);
            if (container) {
                if (state.viewMode === 'table') {
                    container.innerHTML = `
                        <div class="table-responsive">
                            <table class="table table-hover table-dark-noc align-middle">
                                <thead><tr><th>Name</th><th>IP Address</th><th>Vendor / Model</th><th>Role</th><th>CPU / Mem / Temp</th><th>Status</th><th>RW</th><th class="text-end">Actions</th></tr></thead>
                                <tbody>${OrbiSkeleton.tableRows(8, 5)}</tbody>
                            </table>
                        </div>`;
                } else {
                    container.innerHTML = OrbiSkeleton.cards(6, 'router-grid');
                }
            }
        }
    }

    async function loadRouters(showSkeleton = true) {
        if (showSkeleton) showLoadingSkeleton();
        try {
            const list = await OrbiApi.get('/api/network/routers');
            state.routers = Array.isArray(list) ? list : [];
            updateKpis(state.routers);
            if (state.filterDrawer) state.filterDrawer.syncUi();
            renderRouters();
            if (window.OrbiDeviceSubnav) window.OrbiDeviceSubnav.setDevices(state.routers);
        } catch (err) {
            showToast(`Failed to load routers: ${err.message}`, 'danger');
        } finally {
            if (window.OrbiSkeleton) {
                OrbiSkeleton.setKpiLoading(['#kpi-total', '#kpi-online', '#kpi-offline', '#kpi-rw'], false);
            }
        }
    }

    function openCreateModal() {
        document.getElementById('routerForm')?.reset();
        document.getElementById('router-id').value = '';
        document.getElementById('router-snmp-port').value = '161';
        document.getElementById('router-mgmt-port').value = '22';
        document.getElementById('router-ro-comm').value = 'public';
        document.getElementById('routerModalTitle').textContent = 'Add Multi-Vendor Router';
        state.routerModal?.show();
    }

    function openEditModal(id) {
        const r = state.routers.find((item) => item.id === id);
        if (!r) return;
        document.getElementById('router-id').value = String(r.id);
        document.getElementById('router-name').value = r.name || '';
        document.getElementById('router-ip').value = r.ip_address || '';
        document.getElementById('router-vendor').value = r.vendor || '';
        document.getElementById('router-model').value = r.model || '';
        document.getElementById('router-os').value = r.os_platform || '';
        document.getElementById('router-role').value = r.role || 'core';
        document.getElementById('router-site').value = r.site || '';
        document.getElementById('router-location').value = r.location || '';
        document.getElementById('router-snmp-ver').value = r.snmp_version || 'v2c';
        document.getElementById('router-snmp-port').value = r.snmp_port || 161;
        document.getElementById('router-mgmt-port').value = r.management_port || 22;
        document.getElementById('router-ro-comm').value = r.snmp_community || 'public';
        document.getElementById('router-rw-comm').value = '';
        document.getElementById('router-rw-enabled').checked = Boolean(r.write_privilege_enabled);
        document.getElementById('router-desc').value = r.description || '';
        document.getElementById('routerModalTitle').textContent = `Edit Router: ${r.name}`;
        state.routerModal?.show();
    }

    async function saveRouter() {
        const id = document.getElementById('router-id').value;
        const payload = {
            name: document.getElementById('router-name').value.trim(),
            ip_address: document.getElementById('router-ip').value.trim(),
            vendor: document.getElementById('router-vendor').value.trim(),
            model: document.getElementById('router-model').value.trim(),
            os_platform: document.getElementById('router-os').value.trim(),
            role: document.getElementById('router-role').value,
            site: document.getElementById('router-site').value.trim(),
            location: document.getElementById('router-location').value.trim(),
            snmp_version: document.getElementById('router-snmp-ver').value,
            snmp_port: Number(document.getElementById('router-snmp-port').value || 161),
            management_port: Number(document.getElementById('router-mgmt-port').value || 22),
            snmp_community: document.getElementById('router-ro-comm').value.trim() || 'public',
            write_privilege_enabled: document.getElementById('router-rw-enabled').checked,
            description: document.getElementById('router-desc').value.trim(),
        };
        const rwComm = document.getElementById('router-rw-comm').value.trim();
        if (rwComm) payload.snmp_rw_community = rwComm;

        if (!payload.name || !payload.ip_address) {
            showToast('Router name and IP address are required.', 'warning');
            return;
        }

        try {
            if (id) {
                await OrbiApi.put(`/api/network/routers/${id}`, payload);
                showToast('Router updated.', 'success');
            } else {
                await OrbiApi.post('/api/network/routers', payload);
                showToast('Router added.', 'success');
            }
            state.routerModal?.hide();
            await loadRouters();
        } catch (err) {
            showToast(`Save failed: ${err.message}`, 'danger');
        }
    }

    async function deleteRouter(id) {
        const r = state.routers.find((x) => x.id === id);
        if (!confirm(`Delete router ${r ? r.name : id}?`)) return;
        try {
            await OrbiApi.del(`/api/network/routers/${id}`);
            showToast('Router deleted.', 'success');
            await loadRouters();
        } catch (err) {
            showToast(`Delete failed: ${err.message}`, 'danger');
        }
    }

    async function pingRouter(id) {
        try {
            const res = await OrbiApi.post(`/api/network/routers/${id}/ping`, {});
            const st = res.device?.status || 'unknown';
            showToast(`Ping complete: ${st.toUpperCase()}`, st === 'online' ? 'success' : 'warning');
            await loadRouters();
        } catch (err) {
            showToast(`Ping failed: ${err.message}`, 'danger');
        }
    }

    async function pingAll() {
        showLoadingSkeleton();
        try {
            const res = await OrbiApi.post('/api/network/routers/ping-all', {});
            showToast(`Pinged ${res.total} routers (${res.online} online, ${res.offline} offline)`, 'info');
            await loadRouters(false);
        } catch (err) {
            showToast(`Ping all failed: ${err.message}`, 'danger');
            renderRouters();
        } finally {
            if (window.OrbiSkeleton) {
                OrbiSkeleton.setKpiLoading(['#kpi-total', '#kpi-online', '#kpi-offline', '#kpi-rw'], false);
            }
        }
    }

    async function pollRouter(id) {
        try {
            showToast('Running live SNMP poll...', 'info');
            const res = await OrbiApi.post(`/api/network/routers/${id}/poll`, {});
            showToast(`Polled ${res.interfaces_count || 0} interfaces.`, 'success');
            await loadRouters();
            if (state.activeRouterId === id) {
                await loadDiagnostics(id);
            }
        } catch (err) {
            showToast(`Poll failed: ${err.message}`, 'danger');
        }
    }

    function renderDiagnostics(router, diag) {
        const ifaces = diag.interfaces || [];
        const ps = diag.port_summary || {};
        document.getElementById('iface-summary-bar').textContent =
            `Total Ports: ${ps.total_ports ?? ifaces.length} | Up: ${ps.up_ports ?? 0} | Down: ${ps.down_ports ?? 0} | Admin Down: ${ps.admin_disabled ?? 0} | Optics: ${ps.optical_transceivers_installed ?? 0}`;

        const rwEnabled = Boolean(router?.write_privilege_enabled);
        const ifacesBody = document.getElementById('inspector-ifaces-body');
        ifacesBody.innerHTML = ifaces.length ? ifaces.map((ifc) => {
            const adminUp = String(ifc.admin_status || '').toLowerCase() === 'up';
            const operUp = String(ifc.oper_status || '').toLowerCase() === 'up';
            const nextAdmin = adminUp ? 'down' : 'up';
            const optics = (ifc.tx_power != null || ifc.rx_power != null)
                ? `${ifc.tx_power != null ? `${ifc.tx_power}dBm` : '-'} / ${ifc.rx_power != null ? `${ifc.rx_power}dBm` : '-'}`
                : '-';
            const rateStr = `${ifc.rx_rate_mbps != null ? `${ifc.rx_rate_mbps}M` : '-'} / ${ifc.tx_rate_mbps != null ? `${ifc.tx_rate_mbps}M` : '-'}`;
            return `
                <tr>
                    <td class="mono">${esc(ifc.if_index)}</td>
                    <td>
                        <div class="fw-semibold">${esc(ifc.name || `if-${ifc.if_index}`)}</div>
                        <small class="text-secondary">${esc(ifc.alias || ifc.mac_address || '-')}</small>
                    </td>
                    <td>
                        <span class="badge ${adminUp ? 'bg-info text-dark' : 'bg-secondary'}">${esc(ifc.admin_status || '-')}</span>
                        <span class="badge ${operUp ? 'bg-success' : 'bg-danger'}">${esc(ifc.oper_status || '-')}</span>
                    </td>
                    <td>${ifc.speed_mbps ? `${ifc.speed_mbps}M` : '-'}</td>
                    <td class="small">${esc(rateStr)}</td>
                    <td class="small mono">${esc(optics)}</td>
                    <td class="text-end">
                        <div class="btn-group btn-group-sm">
                            <button class="btn ${adminUp ? 'btn-outline-warning' : 'btn-outline-success'}" ${rwEnabled ? '' : 'disabled'}
                                onclick="OrbiRouters.toggleInterfaceAdmin(${router.id}, ${ifc.if_index}, '${nextAdmin}')">
                                ${adminUp ? 'Shut' : 'No Shut'}
                            </button>
                            <button class="btn btn-outline-secondary" ${rwEnabled ? '' : 'disabled'}
                                onclick="OrbiRouters.editInterfaceAlias(${router.id}, ${ifc.if_index}, '${esc(ifc.alias || '')}')">
                                Alias
                            </button>
                        </div>
                    </td>
                </tr>`;
        }).join('') : '<tr><td colspan="7" class="text-center text-secondary">No interface telemetry returned.</td></tr>';

        const bgpPeers = diag.bgp_peers || [];
        document.getElementById('inspector-bgp-body').innerHTML = bgpPeers.length ? bgpPeers.map((p) => `
            <tr>
                <td class="mono">${esc(p.peer_ip)}</td>
                <td>AS${esc(p.remote_as)}</td>
                <td><span class="badge ${p.state === 'established' ? 'bg-success' : 'bg-warning text-dark'}">${esc(p.state)}</span></td>
                <td>${esc(p.state_code || '-')}</td>
                <td>${formatUptime(p.established_seconds)}</td>
                <td class="small">${esc(p.in_updates ?? '-')} / ${esc(p.out_updates ?? '-')}</td>
            </tr>`).join('') : '<tr><td colspan="6" class="text-center text-secondary">No BGP4-MIB peers reported.</td></tr>';

        const ospf = diag.ospf_neighbors || [];
        document.getElementById('inspector-ospf-body').innerHTML = ospf.length ? ospf.map((n) => `
            <tr>
                <td class="mono">${esc(n.neighbor_ip)}</td>
                <td class="mono">${esc(n.router_id)}</td>
                <td><span class="badge ${n.state === 'full' ? 'bg-success' : 'bg-info text-dark'}">${esc(n.state)}</span></td>
                <td>${esc(n.state_code || '-')}</td>
            </tr>`).join('') : '<tr><td colspan="4" class="text-center text-secondary">No OSPF-MIB neighbors reported.</td></tr>';

        const vrrp = diag.vrrp_groups || [];
        document.getElementById('inspector-vrrp-body').innerHTML = vrrp.length ? vrrp.map((v) => `
            <tr>
                <td>${esc(v.vrid)}</td>
                <td class="mono">${esc(v.if_index ?? v.name ?? '-')}</td>
                <td class="mono">${esc(v.master_ip || v.virtual_ip || '-')}</td>
                <td><span class="badge ${v.state === 'master' ? 'bg-success' : 'bg-secondary'}">${esc(v.state)}</span></td>
                <td>${esc(v.priority)}</td>
            </tr>`).join('') : '<tr><td colspan="5" class="text-center text-secondary">No VRRP groups reported.</td></tr>';

        const sys = diag.system || {};
        const h = diag.health || {};
        const fp = diag.fingerprint || {};
        document.getElementById('inspector-health-body').innerHTML = `
            <div class="col-md-6">
                <div class="p-3 rounded cat-health-panel">
                    <h6 class="text-primary">System Identity</h6>
                    <div class="small mb-1"><strong>sysName:</strong> ${esc(sys.sys_name || '-')}</div>
                    <div class="small mb-1"><strong>sysObjectID:</strong> <span class="mono">${esc(fp.sys_object_id || sys.sys_object_id || '-')}</span></div>
                    <div class="small mb-1"><strong>Vendor / OS:</strong> ${esc(sys.vendor || fp.vendor || '-')} (${esc(sys.os_family || fp.os_family || '-')})</div>
                    <div class="small"><strong>Description:</strong> ${esc(sys.sys_descr || '-')}</div>
                </div>
            </div>
            <div class="col-md-6">
                <div class="p-3 rounded cat-health-panel">
                    <h6 class="text-primary">Telemetry &amp; Routing Summary</h6>
                    <div class="small mb-1"><strong>CPU / Memory:</strong> ${h.cpu_usage ?? '-'}% / ${h.memory_usage ?? '-'}%</div>
                    <div class="small mb-1"><strong>Temperature / Voltage:</strong> ${h.temperature ?? '-'} C / ${h.voltage_v ?? '-'} V</div>
                    <div class="small mb-1"><strong>Uptime:</strong> ${formatUptime(sys.uptime_seconds)}</div>
                    <div class="small"><strong>BGP Established / OSPF Full:</strong> ${diag.routing_summary?.bgp_established ?? 0}/${diag.routing_summary?.bgp_total ?? 0} &middot; ${diag.routing_summary?.ospf_full ?? 0}/${diag.routing_summary?.ospf_total ?? 0}</div>
                </div>
            </div>`;
    }

    async function loadAuditLog(deviceId) {
        const tbody = document.getElementById('inspector-audit-body');
        if (!tbody) return;
        try {
            const data = await OrbiApi.get(`/api/network/write-audit-logs?device_id=${deviceId}&limit=30`);
            const items = data.items || [];
            tbody.innerHTML = items.length ? items.map((a) => `
                <tr>
                    <td class="small">${esc(a.created_at || '-')}</td>
                    <td>${esc(a.user_name || '-')}</td>
                    <td class="mono small">${esc(a.operation)}</td>
                    <td class="mono small">${esc(a.mib_symbol || a.target_oid)}</td>
                    <td class="small">${esc(a.old_value ?? '-')} -&gt; ${esc(a.new_value ?? '-')}</td>
                    <td><span class="badge ${a.status === 'success' ? 'bg-success' : a.status === 'dry_run' ? 'bg-warning text-dark' : 'bg-danger'}">${esc(a.status)}</span></td>
                </tr>`).join('') : '<tr><td colspan="6" class="text-center text-secondary">No RW audit entries for this router.</td></tr>';
        } catch (err) {
            tbody.innerHTML = `<tr><td colspan="6" class="text-danger">${esc(err.message)}</td></tr>`;
        }
    }

    async function loadDiagnostics(id) {
        const router = state.routers.find((r) => r.id === id);
        if (router) {
            document.getElementById('inspectorTitle').textContent = `${router.name} (${router.vendor || 'Router'})`;
            document.getElementById('inspectorSubtitle').textContent = `${router.ip_address} | SNMP ${router.snmp_version || 'v2c'} | RW: ${router.write_privilege_enabled ? 'ENABLED' : 'READ-ONLY'}`;
        }
        try {
            const res = await OrbiApi.get(`/api/network/routers/${id}/diagnostics`);
            renderDiagnostics(router, res.diagnostics || {});
            await loadAuditLog(id);
        } catch (err) {
            showToast(`Diagnostics error: ${err.message}`, 'danger');
        }
    }

    async function openInspector(id) {
        state.activeRouterId = id;
        if (window.OrbiDeviceSubnav) window.OrbiDeviceSubnav.setActiveId(id);
        state.inspectorModal?.show();
        await loadDiagnostics(id);
    }

    async function toggleInterfaceAdmin(routerId, ifIndex, newAdmin) {
        const dryRun = Boolean(document.getElementById('inspector-dry-run')?.checked);
        if (!dryRun && !confirm(`Set interface ${ifIndex} admin status to ${newAdmin.toUpperCase()}?`)) return;
        try {
            const res = await OrbiApi.post(`/api/network/routers/${routerId}/interfaces/${ifIndex}/admin`, {
                admin_status: newAdmin,
                dry_run: dryRun,
            });
            showToast(res.dry_run ? `Dry-run validated (${res.oid})` : `Interface ${ifIndex} set to ${newAdmin}`, 'success');
            await loadDiagnostics(routerId);
        } catch (err) {
            showToast(`RW Admin failed: ${err.message}`, 'danger');
        }
    }

    async function editInterfaceAlias(routerId, ifIndex, currentAlias) {
        const dryRun = Boolean(document.getElementById('inspector-dry-run')?.checked);
        const alias = prompt(`Enter new ifAlias for ifIndex ${ifIndex}:`, currentAlias || '');
        if (alias === null) return;
        try {
            const res = await OrbiApi.post(`/api/network/routers/${routerId}/interfaces/${ifIndex}/alias`, {
                alias,
                dry_run: dryRun,
            });
            showToast(res.dry_run ? `Dry-run validated (${res.oid})` : `Updated alias on ifIndex ${ifIndex}`, 'success');
            await loadDiagnostics(routerId);
        } catch (err) {
            showToast(`RW Alias failed: ${err.message}`, 'danger');
        }
    }

    function bindEvents() {
        document.getElementById('btn-add-router')?.addEventListener('click', () => {
            if (typeof window.openOrbiGuidedWizard === 'function') {
                window.openOrbiGuidedWizard({ preselectCategory: 'router', onManualFallback: openCreateModal });
            } else {
                openCreateModal();
            }
        });
        document.getElementById('btn-save-router')?.addEventListener('click', saveRouter);
        document.getElementById('btn-ping-all')?.addEventListener('click', pingAll);
        document.getElementById('btn-inspector-poll')?.addEventListener('click', () => {
            if (state.activeRouterId) pollRouter(state.activeRouterId);
        });

        ['filter-search', 'filter-vendor', 'filter-role', 'filter-status'].forEach((id) => {
            document.getElementById(id)?.addEventListener('input', renderRouters);
            document.getElementById(id)?.addEventListener('change', renderRouters);
        });

        document.getElementById('view-grid-btn')?.addEventListener('click', () => {
            state.viewMode = 'grid';
            document.getElementById('view-grid-btn')?.classList.add('active');
            document.getElementById('view-table-btn')?.classList.remove('active');
            renderRouters();
        });
        document.getElementById('view-table-btn')?.addEventListener('click', () => {
            state.viewMode = 'table';
            document.getElementById('view-table-btn')?.classList.add('active');
            document.getElementById('view-grid-btn')?.classList.remove('active');
            renderRouters();
        });
    }

    function resetFilters() {
        const searchEl = document.getElementById('filter-search');
        if (searchEl) searchEl.value = '';
        if (state.filterDrawer) {
            state.filterDrawer.reset(true);
        } else {
            state.filters = { status: '', vendor: '', role: '', rw: false };
            renderRouters();
        }
    }

    function init() {
        if (global.auth && typeof global.auth.protectPage === 'function') {
            if (!global.auth.protectPage(['network', 'admin'])) return;
        }
        state.routerModal = new bootstrap.Modal(document.getElementById('routerModal'));
        state.inspectorModal = new bootstrap.Modal(document.getElementById('routerInspectorModal'));
        if (global.OrbiFilterDrawer) {
            state.filterDrawer = global.OrbiFilterDrawer.mount({
                id: 'routerFilterDrawer',
                mount: '#routerFilterMount',
                title: 'Filter Routers',
                initialState: { status: '', vendor: '', role: '', rw: false },
                kpis: [
                    { el: document.getElementById('kpi-total')?.closest('.noc-kpi-card'), resetAll: true, title: 'Show all routers' },
                    { el: document.getElementById('kpi-online')?.closest('.noc-kpi-card'), key: 'status', value: 'online', title: 'Click to filter Online routers' },
                    { el: document.getElementById('kpi-offline')?.closest('.noc-kpi-card'), key: 'status', value: 'non_online', title: 'Click to filter Offline / Degraded routers' },
                    { el: document.getElementById('kpi-rw')?.closest('.noc-kpi-card'), key: 'rw', toggle: true, title: 'Click to filter RW-enabled routers' }
                ],
                groups: [
                    {
                        key: 'status',
                        label: 'Status',
                        options: [
                            { value: '', label: 'All Statuses' },
                            { value: 'online', label: 'Online' },
                            { value: 'non_online', label: 'Offline / Degraded' },
                            { value: 'degraded', label: 'Degraded' },
                            { value: 'offline', label: 'Offline' }
                        ]
                    },
                    {
                        key: 'vendor',
                        label: 'Vendor',
                        getOptions: () => {
                            const vendors = Array.from(new Set((state.routers || []).map((r) => r.vendor).filter(Boolean))).sort();
                            return [{ value: '', label: 'All Vendors' }, ...vendors.map((v) => ({ value: v, label: v }))];
                        }
                    },
                    {
                        key: 'role',
                        label: 'Router Role',
                        getOptions: () => {
                            const roles = Array.from(new Set((state.routers || []).map((r) => r.role).filter(Boolean))).sort();
                            return [{ value: '', label: 'All Roles' }, ...roles.map((r) => ({ value: r, label: r }))];
                        }
                    },
                    {
                        key: 'rw',
                        label: 'SNMP Write Control',
                        chipLabel: 'RW',
                        type: 'toggle',
                        toggleText: 'RW Control Enabled Only'
                    }
                ],
                onChange: (st) => {
                    state.filters = { status: st.status || '', vendor: st.vendor || '', role: st.role || '', rw: Boolean(st.rw) };
                    renderRouters();
                }
            });
        }
        bindEvents();
        loadRouters();

        const params = new URLSearchParams(global.location.search);
        const inspectId = Number(params.get('inspect'));
        if (Number.isFinite(inspectId) && inspectId > 0) {
            setTimeout(() => openInspector(inspectId), 350);
        }
    }

    global.OrbiRouters = {
        openCreateModal,
        openEditModal,
        deleteRouter,
        pingRouter,
        openInspector,
        toggleInterfaceAdmin,
        editInterfaceAlias,
        resetFilters,
        refresh: () => loadRouters(false),
    };

    document.addEventListener('DOMContentLoaded', init);
})(window);
