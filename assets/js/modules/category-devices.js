/**
 * OrbiNMS Shared Category Devices Controller (Phase 3: Firewalls, Wireless/PtP, Power/UPS)
 * Parameterized by window.ORBI_CATEGORY_CONFIG on each portal page.
 */
(function (global) {
    'use strict';

    const state = {
        cfg: null,
        items: [],
        viewMode: 'grid',
        activeDeviceId: null,
        editModal: null,
        inspectorModal: null,
        filters: { status: '', vendor: '', rw: false },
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
        const container = document.getElementById('catToastContainer');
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

    function statusBadge(status) {
        const st = String(status || 'unknown').toLowerCase();
        const cls = st === 'online' ? 'bg-success' : st === 'degraded' ? 'bg-warning text-dark' : 'bg-danger';
        return `<span class="badge ${cls}">${esc(st.toUpperCase())}</span>`;
    }

    function supportTierBadge(d) {
        const isVerified = String(d?.support_tier || 'verified').toLowerCase() === 'verified';
        return isVerified
            ? '<span class="badge bg-success-subtle text-success border border-success-subtle ms-1" style="font-size:0.65rem;"><i class="bi bi-patch-check-fill me-1"></i>Verified</span>'
            : '<span class="badge bg-warning-subtle text-warning-emphasis border border-warning-subtle ms-1" style="font-size:0.65rem;"><i class="bi bi-lightning-charge me-1"></i>Beta</span>';
    }

    function monitoringMethodBadge(d) {
        const mp = d?.monitoring_profile || {};
        const isIcmp = String(d?.discovery_protocol || mp.discovery_protocol || 'SNMP').toUpperCase() === 'ICMP' || d?.monitoring_mode === 'icmp_only';
        const label = d?.monitoring_method_label || mp.method_label || (isIcmp ? 'Ping Only' : `SNMP${String(d?.snmp_version || 'v2c').toLowerCase()}`);
        return `<span class="badge bg-light text-secondary border font-monospace" style="font-size:0.68rem;" title="${isIcmp ? 'ICMP Ping availability only' : `Monitored via ${esc(label)}`}">${esc(label)}</span>`;
    }

    function formatUptime(sec) {
        const s = Number(sec);
        if (!Number.isFinite(s) || s <= 0) return '-';
        const d = Math.floor(s / 86400);
        const h = Math.floor((s % 86400) / 3600);
        const m = Math.floor((s % 3600) / 60);
        return d > 0 ? `${d}d ${h}h` : `${h}h ${m}m`;
    }

    function updateKpis(items) {
        const total = items.length;
        const online = items.filter((d) => String(d.status).toLowerCase() === 'online').length;
        const offline = total - online;
        const rw = items.filter((d) => Boolean(d.write_privilege_enabled)).length;
        document.getElementById('kpi-total').textContent = total;
        document.getElementById('kpi-online').textContent = online;
        document.getElementById('kpi-offline').textContent = offline;
        document.getElementById('kpi-rw').textContent = rw;
    }

    function getFilteredItems() {
        const q = (document.getElementById('filter-search')?.value || '').trim().toLowerCase();
        const vendor = String(state.filters.vendor || '').trim().toLowerCase();
        const status = String(state.filters.status || '').trim().toLowerCase();
        const rwOnly = Boolean(state.filters.rw);
        return state.items.filter((d) => {
            if (vendor && String(d.vendor || '').toLowerCase() !== vendor) return false;
            if (rwOnly && !d.write_privilege_enabled) return false;
            if (status) {
                const st = String(d.status || '').toLowerCase();
                if (status === 'non_online') {
                    if (st === 'online') return false;
                } else if (st !== status) {
                    return false;
                }
            }
            if (q) {
                const hay = [d.name, d.ip_address, d.vendor, d.model, d.site, d.role]
                    .map((v) => String(v || '').toLowerCase())
                    .join(' ');
                if (!hay.includes(q)) return false;
            }
            return true;
        });
    }

    function renderList() {
        const container = document.getElementById('cat-devices-container');
        if (!container || !state.cfg) return;
        const items = getFilteredItems();

        if (!items.length) {
            const noDevs = !state.items || state.items.length === 0;
            const p = (window.location.pathname || '').toLowerCase();
            const wizCat = p.includes('firewall') ? 'firewall' : (p.includes('wireless') ? 'wireless' : (p.includes('power') ? 'power_ups' : 'switch'));
            container.innerHTML = noDevs ? `
                <div class="noc-empty-card text-center py-5">
                    <i class="bi ${esc(state.cfg.icon || 'bi-hdd-network')} fs-1 text-primary d-block mb-2"></i>
                    <h5 class="fw-bold mb-1">No ${esc(state.cfg.pluralLabel)} Added Yet</h5>
                    <p class="text-secondary small mb-3">Connect your first ${esc(state.cfg.singularLabel)} to monitor availability, SNMP metrics, and alerts.</p>
                    <div class="d-flex justify-content-center align-items-center gap-2 flex-wrap">
                        <button type="button" class="btn btn-sm btn-primary px-3 fw-semibold" onclick="window.openOrbiGuidedWizard ? openOrbiGuidedWizard({ preselectCategory: '${wizCat}', onManualFallback: OrbiCategoryDevices.openCreateModal }) : OrbiCategoryDevices.openCreateModal()">
                            <i class="bi bi-magic me-1"></i>Add 1st ${esc(state.cfg.singularLabel)} (Guided Setup)
                        </button>
                        <button type="button" class="btn btn-sm btn-outline-secondary px-3 fw-semibold" onclick="OrbiCategoryDevices.openCreateModal()">
                            <i class="bi bi-plus-lg me-1"></i>Add 1st ${esc(state.cfg.singularLabel)}
                        </button>
                    </div>
                </div>` : `
                <div class="noc-empty-card text-center py-5">
                    <i class="bi ${esc(state.cfg.icon || 'bi-hdd-network')} fs-1 text-secondary d-block mb-2"></i>
                    <p class="text-secondary mb-3">No ${esc(state.cfg.pluralLabel)} matched your filters.</p>
                    <button type="button" class="btn btn-sm btn-outline-secondary" onclick="OrbiCategoryDevices.resetFilters();">Reset Filters</button>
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
                            ${items.map((d) => `
                                <tr>
                                    <td>
                                        <div class="fw-semibold">${esc(d.name)}</div>
                                        <small class="text-secondary">${esc(d.site || d.location || '-')}</small>
                                    </td>
                                    <td class="mono">${esc(d.ip_address)}</td>
                                    <td>${esc(d.vendor || '-')} ${supportTierBadge(d)} <small class="text-secondary">${esc(d.model || '')}</small></td>
                                    <td><span class="badge bg-secondary bg-opacity-50">${esc(d.role || state.cfg.defaultRole)}</span></td>
                                    <td>${d.cpu_usage != null ? `${d.cpu_usage}%` : '-'} / ${d.memory_usage != null ? `${d.memory_usage}%` : '-'} / ${d.temperature != null ? `${d.temperature}C` : '-'}</td>
                                    <td>${statusBadge(d.status)}</td>
                                    <td><div class="d-flex align-items-center gap-1 flex-wrap">${monitoringMethodBadge(d)}${String(d.discovery_protocol || '').toUpperCase() === 'ICMP' ? '' : (d.write_privilege_enabled ? '<span class="badge bg-info text-dark">RW</span>' : '<span class="badge bg-secondary">RO</span>')}</div></td>
                                    <td class="text-end">
                                        <div class="btn-group btn-group-sm">
                                            <button class="btn btn-outline-primary" onclick="OrbiCategoryDevices.openInspector(${d.id})" title="Diagnostics"><i class="bi bi-sliders"></i></button>
                                            <button class="btn btn-outline-info" onclick="OrbiCategoryDevices.pingOne(${d.id})" title="Ping"><i class="bi bi-broadcast"></i></button>
                                            <button class="btn btn-outline-secondary" onclick="OrbiCategoryDevices.openEditModal(${d.id})" title="Edit"><i class="bi bi-pencil"></i></button>
                                            <button class="btn btn-outline-danger" onclick="OrbiCategoryDevices.deleteOne(${d.id})" title="Delete"><i class="bi bi-trash"></i></button>
                                        </div>
                                    </td>
                                </tr>
                            `).join('')}
                        </tbody>
                    </table>
                </div>`;
            return;
        }

        container.innerHTML = `<div class="cat-grid">${items.map((d) => `
            <div class="cat-card">
                <div class="d-flex justify-content-between align-items-start gap-2">
                    <div>
                        <div class="fw-semibold fs-6">${esc(d.name)}</div>
                        <div class="small text-secondary mono">${esc(d.ip_address)}</div>
                    </div>
                    <div class="d-flex flex-column align-items-end gap-1">
                        ${statusBadge(d.status)}
                        <div class="d-flex align-items-center gap-1">
                            ${monitoringMethodBadge(d)}
                            ${String(d.discovery_protocol || '').toUpperCase() === 'ICMP' ? '' : `<span class="badge ${d.write_privilege_enabled ? 'bg-info text-dark' : 'bg-secondary bg-opacity-50'}">${d.write_privilege_enabled ? 'RW Enabled' : 'Read-Only'}</span>`}
                        </div>
                    </div>
                </div>
                <div class="small text-secondary mt-2">
                    ${esc(d.vendor || state.cfg.defaultVendor)} ${supportTierBadge(d)} ${d.model ? '&middot; ' + esc(d.model) : ''}
                </div>
                <div class="cat-metric-row">
                    <div class="cat-metric-item"><small>CPU / Load</small><span>${d.cpu_usage != null ? `${d.cpu_usage}%` : '-'}</span></div>
                    <div class="cat-metric-item"><small>Temp</small><span>${d.temperature != null ? `${d.temperature}C` : '-'}</span></div>
                    <div class="cat-metric-item"><small>Uptime</small><span>${formatUptime(d.uptime_seconds)}</span></div>
                </div>
                <div class="d-flex justify-content-between align-items-center pt-1">
                    <span class="badge bg-secondary bg-opacity-50">${esc(d.role || state.cfg.defaultRole)}</span>
                    <div class="btn-group btn-group-sm">
                        <button class="btn btn-outline-primary" onclick="OrbiCategoryDevices.openInspector(${d.id})">Inspect</button>
                        <button class="btn btn-outline-info" onclick="OrbiCategoryDevices.pingOne(${d.id})" title="Ping"><i class="bi bi-broadcast"></i></button>
                        <button class="btn btn-outline-secondary" onclick="OrbiCategoryDevices.openEditModal(${d.id})" title="Edit"><i class="bi bi-pencil"></i></button>
                        <button class="btn btn-outline-danger" onclick="OrbiCategoryDevices.deleteOne(${d.id})" title="Delete"><i class="bi bi-trash"></i></button>
                    </div>
                </div>
            </div>
        `).join('')}</div>`;
    }

    function showLoadingSkeleton() {
        const container = document.getElementById('cat-devices-container');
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
                    container.innerHTML = OrbiSkeleton.cards(6, 'cat-grid');
                }
            }
        }
    }

    async function loadList(showSkeleton = true) {
        if (showSkeleton) showLoadingSkeleton();
        try {
            const list = await OrbiApi.get(`/api/network/${state.cfg.slug}`);
            state.items = Array.isArray(list) ? list : [];
            updateKpis(state.items);
            if (state.filterDrawer) state.filterDrawer.syncUi();
            renderList();
            if (window.OrbiDeviceSubnav) window.OrbiDeviceSubnav.setDevices(state.items);
        } catch (err) {
            showToast(`Failed to load ${state.cfg.pluralLabel}: ${err.message}`, 'danger');
        } finally {
            if (window.OrbiSkeleton) {
                OrbiSkeleton.setKpiLoading(['#kpi-total', '#kpi-online', '#kpi-offline', '#kpi-rw'], false);
            }
        }
    }

    function openCreateModal() {
        document.getElementById('catDeviceForm')?.reset();
        document.getElementById('dev-id').value = '';
        document.getElementById('dev-snmp-port').value = '161';
        document.getElementById('dev-mgmt-port').value = String(state.cfg.defaultMgmtPort || 443);
        document.getElementById('dev-ro-comm').value = 'public';
        document.getElementById('catModalTitle').textContent = `Add ${state.cfg.singularLabel}`;
        state.editModal?.show();
    }

    function openEditModal(id) {
        const d = state.items.find((x) => x.id === id);
        if (!d) return;
        document.getElementById('dev-id').value = String(d.id);
        document.getElementById('dev-name').value = d.name || '';
        document.getElementById('dev-ip').value = d.ip_address || '';
        document.getElementById('dev-vendor').value = d.vendor || '';
        document.getElementById('dev-model').value = d.model || '';
        document.getElementById('dev-os').value = d.os_platform || '';
        document.getElementById('dev-role').value = d.role || state.cfg.defaultRole || '';
        document.getElementById('dev-site').value = d.site || '';
        document.getElementById('dev-location').value = d.location || '';
        document.getElementById('dev-snmp-ver').value = d.snmp_version || 'v2c';
        document.getElementById('dev-snmp-port').value = d.snmp_port || 161;
        document.getElementById('dev-mgmt-port').value = d.management_port || state.cfg.defaultMgmtPort || 443;
        document.getElementById('dev-ro-comm').value = d.snmp_community || 'public';
        document.getElementById('dev-rw-comm').value = '';
        document.getElementById('dev-rw-enabled').checked = Boolean(d.write_privilege_enabled);
        document.getElementById('dev-desc').value = d.description || '';
        document.getElementById('catModalTitle').textContent = `Edit ${state.cfg.singularLabel}: ${d.name}`;
        state.editModal?.show();
    }

    async function saveOne() {
        const id = document.getElementById('dev-id').value;
        const payload = {
            name: document.getElementById('dev-name').value.trim(),
            ip_address: document.getElementById('dev-ip').value.trim(),
            vendor: document.getElementById('dev-vendor').value.trim(),
            model: document.getElementById('dev-model').value.trim(),
            os_platform: document.getElementById('dev-os').value.trim(),
            role: document.getElementById('dev-role').value.trim(),
            site: document.getElementById('dev-site').value.trim(),
            location: document.getElementById('dev-location').value.trim(),
            snmp_version: document.getElementById('dev-snmp-ver').value,
            snmp_port: Number(document.getElementById('dev-snmp-port').value || 161),
            management_port: Number(document.getElementById('dev-mgmt-port').value || 443),
            snmp_community: document.getElementById('dev-ro-comm').value.trim() || 'public',
            write_privilege_enabled: document.getElementById('dev-rw-enabled').checked,
            description: document.getElementById('dev-desc').value.trim(),
        };
        const rwComm = document.getElementById('dev-rw-comm').value.trim();
        if (rwComm) payload.snmp_rw_community = rwComm;

        if (!payload.name || !payload.ip_address) {
            showToast('Device name and IP address are required.', 'warning');
            return;
        }
        try {
            if (id) {
                await OrbiApi.put(`/api/network/${state.cfg.slug}/${id}`, payload);
                showToast(`${state.cfg.singularLabel} updated.`, 'success');
            } else {
                await OrbiApi.post(`/api/network/${state.cfg.slug}`, payload);
                showToast(`${state.cfg.singularLabel} created.`, 'success');
            }
            state.editModal?.hide();
            await loadList();
        } catch (err) {
            showToast(`Save failed: ${err.message}`, 'danger');
        }
    }

    async function deleteOne(id) {
        const d = state.items.find((x) => x.id === id);
        if (!confirm(`Delete ${state.cfg.singularLabel} ${d ? d.name : id}?`)) return;
        try {
            await OrbiApi.del(`/api/network/${state.cfg.slug}/${id}`);
            showToast(`${state.cfg.singularLabel} deleted.`, 'success');
            await loadList();
        } catch (err) {
            showToast(`Delete failed: ${err.message}`, 'danger');
        }
    }

    async function pingOne(id) {
        try {
            const res = await OrbiApi.post(`/api/network/${state.cfg.slug}/${id}/ping`, {});
            const st = res.device?.status || 'unknown';
            showToast(`Ping: ${st.toUpperCase()}`, st === 'online' ? 'success' : 'warning');
            await loadList();
        } catch (err) {
            showToast(`Ping failed: ${err.message}`, 'danger');
        }
    }

    async function pingAll() {
        showLoadingSkeleton();
        try {
            const res = await OrbiApi.post(`/api/network/${state.cfg.slug}/ping-all`, {});
            showToast(`Pinged ${res.total} (${res.online} online, ${res.offline} offline)`, 'info');
            await loadList(false);
        } catch (err) {
            showToast(`Ping-all failed: ${err.message}`, 'danger');
            renderList();
        } finally {
            if (window.OrbiSkeleton) {
                OrbiSkeleton.setKpiLoading(['#kpi-total', '#kpi-online', '#kpi-offline', '#kpi-rw'], false);
            }
        }
    }

    async function pollOne(id) {
        try {
            showToast('Polling SNMP telemetry...', 'info');
            const res = await OrbiApi.post(`/api/network/${state.cfg.slug}/${id}/poll`, {});
            showToast(`Polled ${res.interfaces_count || 0} interfaces.`, 'success');
            await loadList();
            if (state.activeDeviceId === id) {
                await loadDiagnostics(id);
            }
        } catch (err) {
            showToast(`Poll failed: ${err.message}`, 'danger');
        }
    }

    function renderSpecialtyTab(device, diag) {
        const pane = document.getElementById('inspector-specialty-body');
        if (!pane) return;
        const kind = state.cfg.kind;
        const rwEnabled = Boolean(device?.write_privilege_enabled);

        if (kind === 'firewall') {
            const sec = diag.security || {};
            const tunnels = diag.vpn_tunnels || [];
            pane.innerHTML = `
                <div class="row g-3 mb-3">
                    <div class="col-md-3"><div class="cat-metric-row d-block"><div class="cat-metric-item"><small>Vendor Family</small><span>${esc(sec.vendor_family || '-')}</span></div></div></div>
                    <div class="col-md-3"><div class="cat-metric-row d-block"><div class="cat-metric-item"><small>Active Sessions</small><span>${esc(sec.active_sessions ?? 0)}</span></div></div></div>
                    <div class="col-md-3"><div class="cat-metric-row d-block"><div class="cat-metric-item"><small>HA Mode / State</small><span>${esc(sec.ha_mode || '-')}</span></div></div></div>
                    <div class="col-md-3"><div class="cat-metric-row d-block"><div class="cat-metric-item"><small>VPN Tunnels Up</small><span>${esc(sec.vpn_tunnels_up ?? 0)} / ${esc(sec.vpn_tunnels_total ?? 0)}</span></div></div></div>
                </div>
                <div class="table-responsive">
                    <table class="table table-sm table-dark-noc align-middle">
                        <thead><tr><th>Tunnel Index</th><th>Phase-2 Name</th><th>Status</th><th>MIB</th></tr></thead>
                        <tbody>
                            ${tunnels.length ? tunnels.map((t) => `
                                <tr>
                                    <td class="mono">${esc(t.index)}</td>
                                    <td>${esc(t.name)}</td>
                                    <td><span class="badge ${t.status === 'up' ? 'bg-success' : 'bg-danger'}">${esc(t.status)}</span></td>
                                    <td class="small text-secondary">${esc(t.source)}</td>
                                </tr>`).join('') : '<tr><td colspan="4" class="text-center text-secondary">No IPSec VPN tunnels reported.</td></tr>'}
                        </tbody>
                    </table>
                </div>`;
            return;
        }

        if (kind === 'wireless') {
            const ws = diag.wireless_summary || {};
            const radios = diag.radios || [];
            pane.innerHTML = `
                <div class="row g-3 mb-3">
                    <div class="col-md-3"><div class="cat-metric-row d-block"><div class="cat-metric-item"><small>Active Radios / VAPs</small><span>${esc(ws.radio_count ?? radios.length)}</span></div></div></div>
                    <div class="col-md-3"><div class="cat-metric-row d-block"><div class="cat-metric-item"><small>Connected Clients</small><span>${esc(ws.total_clients ?? 0)}</span></div></div></div>
                    <div class="col-md-3"><div class="cat-metric-row d-block"><div class="cat-metric-item"><small>Avg RSSI Signal</small><span>${ws.avg_signal_dbm != null ? `${ws.avg_signal_dbm} dBm` : '-'}</span></div></div></div>
                    <div class="col-md-3"><div class="cat-metric-row d-block"><div class="cat-metric-item"><small>SSIDs</small><span>${esc((ws.ssids || []).join(', ') || '-')}</span></div></div></div>
                </div>
                <div class="table-responsive">
                    <table class="table table-sm table-dark-noc align-middle">
                        <thead><tr><th>Radio / VAP</th><th>SSID</th><th>Band / Freq</th><th>Signal / Noise</th><th>Tx / Rx</th><th>Clients / CCQ</th></tr></thead>
                        <tbody>
                            ${radios.length ? radios.map((r) => `
                                <tr>
                                    <td class="mono">${esc(r.radio_id)}</td>
                                    <td class="fw-semibold">${esc(r.ssid || '-')}</td>
                                    <td>${esc(r.band || '-')} ${r.frequency_mhz ? `(${r.frequency_mhz} MHz)` : ''}</td>
                                    <td class="mono">${r.signal_dbm != null ? `${r.signal_dbm}dBm` : '-'} / ${r.noise_floor_dbm != null ? `${r.noise_floor_dbm}dBm` : '-'}</td>
                                    <td>${r.tx_rate_mbps != null ? `${r.tx_rate_mbps}M` : '-'} / ${r.rx_rate_mbps != null ? `${r.rx_rate_mbps}M` : '-'}</td>
                                    <td>${esc(r.clients ?? 0)} ${r.ccq_pct != null ? `(${r.ccq_pct}% CCQ)` : ''}</td>
                                </tr>`).join('') : '<tr><td colspan="6" class="text-center text-secondary">No wireless radios/VAPs reported.</td></tr>'}
                        </tbody>
                    </table>
                </div>`;
            return;
        }

        if (kind === 'power') {
            const pwr = diag.power || {};
            const outlets = diag.outlets || [];
            pane.innerHTML = `
                <div class="row g-3 mb-3">
                    <div class="col-md-3"><div class="cat-metric-row d-block"><div class="cat-metric-item"><small>Battery Charge</small><span>${pwr.battery_charge_pct != null ? `${pwr.battery_charge_pct}%` : '-'} (${esc(pwr.battery_status || '-')})</span></div></div></div>
                    <div class="col-md-3"><div class="cat-metric-row d-block"><div class="cat-metric-item"><small>Output Load / Source</small><span>${pwr.output_load_pct != null ? `${pwr.output_load_pct}%` : '-'} &middot; ${esc(pwr.output_source || '-')}</span></div></div></div>
                    <div class="col-md-3"><div class="cat-metric-row d-block"><div class="cat-metric-item"><small>Input Voltage / Freq</small><span>${pwr.input_voltage_v != null ? `${pwr.input_voltage_v} V` : '-'} / ${pwr.input_freq_hz != null ? `${pwr.input_freq_hz} Hz` : '-'}</span></div></div></div>
                    <div class="col-md-3"><div class="cat-metric-row d-block"><div class="cat-metric-item"><small>Runtime / Temp</small><span>${pwr.estimated_minutes_remaining != null ? `${pwr.estimated_minutes_remaining}m` : '-'} / ${pwr.battery_temp_c != null ? `${pwr.battery_temp_c}C` : '-'}</span></div></div></div>
                </div>
                <div class="table-responsive">
                    <table class="table table-sm table-dark-noc align-middle">
                        <thead><tr><th>Outlet</th><th>Name</th><th>State</th><th>Control OID</th><th class="text-end">RW Switch</th></tr></thead>
                        <tbody>
                            ${outlets.length ? outlets.map((o) => `
                                <tr>
                                    <td class="mono">${esc(o.outlet_key)}</td>
                                    <td>${esc(o.name)}</td>
                                    <td><span class="badge ${o.state === 'on' ? 'bg-success' : 'bg-secondary'}">${esc(o.state)}</span></td>
                                    <td class="mono small text-secondary">${esc(o.control_oid)}</td>
                                    <td class="text-end">
                                        <div class="btn-group btn-group-sm">
                                            <button class="btn btn-outline-success" ${rwEnabled ? '' : 'disabled'} onclick="OrbiCategoryDevices.controlOutlet(${device.id}, '${esc(o.outlet_key)}', 'on', '${esc(o.control_oid)}')">On</button>
                                            <button class="btn btn-outline-danger" ${rwEnabled ? '' : 'disabled'} onclick="OrbiCategoryDevices.controlOutlet(${device.id}, '${esc(o.outlet_key)}', 'off', '${esc(o.control_oid)}')">Off</button>
                                            <button class="btn btn-outline-warning" ${rwEnabled ? '' : 'disabled'} onclick="OrbiCategoryDevices.controlOutlet(${device.id}, '${esc(o.outlet_key)}', 'reboot', '${esc(o.control_oid)}')">Reboot</button>
                                        </div>
                                    </td>
                                </tr>`).join('') : '<tr><td colspan="5" class="text-center text-secondary">No switched PDU outlets discovered.</td></tr>'}
                        </tbody>
                    </table>
                </div>`;
        }
    }

    function renderDiagnostics(device, diag) {
        renderSpecialtyTab(device, diag);

        const ifaces = diag.interfaces || [];
        const rwEnabled = Boolean(device?.write_privilege_enabled);
        const ifBody = document.getElementById('inspector-ifaces-body');
        if (ifBody) {
            ifBody.innerHTML = ifaces.length ? ifaces.map((ifc) => {
                const adminUp = String(ifc.admin_status || '').toLowerCase() === 'up';
                const operUp = String(ifc.oper_status || '').toLowerCase() === 'up';
                const nextAdmin = adminUp ? 'down' : 'up';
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
                        <td class="small">${ifc.rx_rate_mbps != null ? `${ifc.rx_rate_mbps}M` : '-'} / ${ifc.tx_rate_mbps != null ? `${ifc.tx_rate_mbps}M` : '-'}</td>
                        <td class="text-end">
                            <div class="btn-group btn-group-sm">
                                <button class="btn ${adminUp ? 'btn-outline-warning' : 'btn-outline-success'}" ${rwEnabled ? '' : 'disabled'}
                                    onclick="OrbiCategoryDevices.toggleIfAdmin(${device.id}, ${ifc.if_index}, '${nextAdmin}')">
                                    ${adminUp ? 'Shut' : 'No Shut'}
                                </button>
                                <button class="btn btn-outline-secondary" ${rwEnabled ? '' : 'disabled'}
                                    onclick="OrbiCategoryDevices.editIfAlias(${device.id}, ${ifc.if_index}, '${esc(ifc.alias || '')}')">
                                    Alias
                                </button>
                            </div>
                        </td>
                    </tr>`;
            }).join('') : '<tr><td colspan="6" class="text-center text-secondary">No interfaces returned.</td></tr>';
        }

        const sys = diag.system || {};
        const h = diag.health || {};
        const healthBody = document.getElementById('inspector-health-body');
        if (healthBody) {
            healthBody.innerHTML = `
                <div class="col-md-6">
                    <div class="p-3 rounded cat-health-panel">
                        <h6 class="text-primary">System Identity</h6>
                        <div class="small mb-1"><strong>sysName:</strong> ${esc(sys.sys_name || '-')}</div>
                        <div class="small mb-1"><strong>Vendor:</strong> ${esc(sys.vendor || device?.vendor || '-')}</div>
                        <div class="small"><strong>Description:</strong> ${esc(sys.sys_descr || '-')}</div>
                    </div>
                </div>
                <div class="col-md-6">
                    <div class="p-3 rounded cat-health-panel">
                        <h6 class="text-primary">Hardware Metrics</h6>
                        <div class="small mb-1"><strong>CPU / Load:</strong> ${h.cpu_usage ?? h.load_pct ?? '-'}%</div>
                        <div class="small mb-1"><strong>Memory:</strong> ${h.memory_usage ?? '-'}%</div>
                        <div class="small mb-1"><strong>Temperature:</strong> ${h.temperature ?? '-'} C</div>
                        <div class="small"><strong>Uptime:</strong> ${formatUptime(sys.uptime_seconds)}</div>
                    </div>
                </div>`;
        }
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
                </tr>`).join('') : '<tr><td colspan="6" class="text-center text-secondary">No RW audit entries for this device.</td></tr>';
        } catch (err) {
            tbody.innerHTML = `<tr><td colspan="6" class="text-danger">${esc(err.message)}</td></tr>`;
        }
    }

    async function loadDiagnostics(id) {
        const dev = state.items.find((d) => d.id === id);
        if (dev) {
            document.getElementById('inspectorTitle').textContent = `${dev.name} (${dev.vendor || state.cfg.singularLabel})`;
            document.getElementById('inspectorSubtitle').textContent = `${dev.ip_address} | SNMP ${dev.snmp_version || 'v2c'} | RW: ${dev.write_privilege_enabled ? 'ENABLED' : 'READ-ONLY'}`;
        }
        try {
            const res = await OrbiApi.get(`/api/network/${state.cfg.slug}/${id}/diagnostics`);
            renderDiagnostics(dev, res.diagnostics || {});
            await loadAuditLog(id);
        } catch (err) {
            showToast(`Diagnostics error: ${err.message}`, 'danger');
        }
    }

    async function openInspector(id) {
        state.activeDeviceId = id;
        if (window.OrbiDeviceSubnav) window.OrbiDeviceSubnav.setActiveId(id);
        state.inspectorModal?.show();
        await loadDiagnostics(id);
    }

    async function toggleIfAdmin(deviceId, ifIndex, newAdmin) {
        const dryRun = Boolean(document.getElementById('inspector-dry-run')?.checked);
        if (!dryRun && !confirm(`Set interface ${ifIndex} admin status to ${newAdmin.toUpperCase()}?`)) return;
        try {
            const res = await OrbiApi.post(`/api/network/${state.cfg.slug}/${deviceId}/interfaces/${ifIndex}/admin`, {
                admin_status: newAdmin,
                dry_run: dryRun,
            });
            showToast(res.dry_run ? `Dry-run OK (${res.oid})` : `Interface ${ifIndex} -> ${newAdmin}`, 'success');
            await loadDiagnostics(deviceId);
        } catch (err) {
            showToast(`RW Admin failed: ${err.message}`, 'danger');
        }
    }

    async function editIfAlias(deviceId, ifIndex, currentAlias) {
        const dryRun = Boolean(document.getElementById('inspector-dry-run')?.checked);
        const alias = prompt(`Enter new ifAlias for ifIndex ${ifIndex}:`, currentAlias || '');
        if (alias === null) return;
        try {
            const res = await OrbiApi.post(`/api/network/${state.cfg.slug}/${deviceId}/interfaces/${ifIndex}/alias`, {
                alias,
                dry_run: dryRun,
            });
            showToast(res.dry_run ? `Dry-run OK (${res.oid})` : `Updated alias on ifIndex ${ifIndex}`, 'success');
            await loadDiagnostics(deviceId);
        } catch (err) {
            showToast(`RW Alias failed: ${err.message}`, 'danger');
        }
    }

    async function controlOutlet(deviceId, outletKey, action, controlOid) {
        const dryRun = Boolean(document.getElementById('inspector-dry-run')?.checked);
        if (!dryRun && !confirm(`Execute PDU outlet ${outletKey} -> ${action.toUpperCase()}?`)) return;
        try {
            const res = await OrbiApi.post(`/api/network/power-ups/${deviceId}/outlets/${outletKey}/control`, {
                action,
                control_oid: controlOid,
                dry_run: dryRun,
            });
            showToast(res.dry_run ? `Dry-run OK (${res.oid})` : `Outlet ${outletKey} -> ${action}`, 'success');
            await loadDiagnostics(deviceId);
        } catch (err) {
            showToast(`Outlet RW failed: ${err.message}`, 'danger');
        }
    }

    function bindEvents() {
        document.getElementById('btn-add-device')?.addEventListener('click', () => {
            const p = (window.location.pathname || '').toLowerCase();
            const wizCat = p.includes('firewall') ? 'firewall' : (p.includes('wireless') ? 'wireless' : (p.includes('power') ? 'power_ups' : 'switch'));
            if (typeof window.openOrbiGuidedWizard === 'function') {
                window.openOrbiGuidedWizard({ preselectCategory: wizCat, onManualFallback: openCreateModal });
            } else {
                openCreateModal();
            }
        });
        document.getElementById('btn-save-device')?.addEventListener('click', saveOne);
        document.getElementById('btn-ping-all')?.addEventListener('click', pingAll);
        document.getElementById('btn-inspector-poll')?.addEventListener('click', () => {
            if (state.activeDeviceId) pollOne(state.activeDeviceId);
        });

        ['filter-search', 'filter-vendor', 'filter-status'].forEach((id) => {
            document.getElementById(id)?.addEventListener('input', renderList);
            document.getElementById(id)?.addEventListener('change', renderList);
        });

        document.getElementById('view-grid-btn')?.addEventListener('click', () => {
            state.viewMode = 'grid';
            document.getElementById('view-grid-btn')?.classList.add('active');
            document.getElementById('view-table-btn')?.classList.remove('active');
            renderList();
        });
        document.getElementById('view-table-btn')?.addEventListener('click', () => {
            state.viewMode = 'table';
            document.getElementById('view-table-btn')?.classList.add('active');
            document.getElementById('view-grid-btn')?.classList.remove('active');
            renderList();
        });
    }

    function resetFilters() {
        const searchEl = document.getElementById('filter-search');
        if (searchEl) searchEl.value = '';
        if (state.filterDrawer) {
            state.filterDrawer.reset(true);
        } else {
            state.filters = { status: '', vendor: '', rw: false };
            renderList();
        }
    }

    function init() {
        state.cfg = global.ORBI_CATEGORY_CONFIG || null;
        if (!state.cfg) return;
        if (global.auth && typeof global.auth.protectPage === 'function') {
            if (!global.auth.protectPage(['network', 'admin'])) return;
        }
        state.editModal = new bootstrap.Modal(document.getElementById('catDeviceModal'));
        state.inspectorModal = new bootstrap.Modal(document.getElementById('catInspectorModal'));
        if (global.OrbiFilterDrawer) {
            state.filterDrawer = global.OrbiFilterDrawer.mount({
                id: 'catFilterDrawer',
                mount: '#catFilterMount',
                title: `Filter ${state.cfg.singularLabel || 'Devices'}`,
                initialState: { status: '', vendor: '', rw: false },
                kpis: [
                    { el: document.getElementById('kpi-total')?.closest('.noc-kpi-card'), resetAll: true, title: `Show all ${state.cfg.pluralLabel || 'devices'}` },
                    { el: document.getElementById('kpi-online')?.closest('.noc-kpi-card'), key: 'status', value: 'online', title: 'Click to filter Online' },
                    { el: document.getElementById('kpi-offline')?.closest('.noc-kpi-card'), key: 'status', value: 'non_online', title: 'Click to filter Offline / Degraded' },
                    { el: document.getElementById('kpi-rw')?.closest('.noc-kpi-card'), key: 'rw', toggle: true, title: 'Click to filter RW Control Enabled' }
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
                            const vendors = Array.from(new Set((state.items || []).map((d) => d.vendor).filter(Boolean))).sort();
                            return [{ value: '', label: 'All Vendors' }, ...vendors.map((v) => ({ value: v, label: v }))];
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
                    state.filters = { status: st.status || '', vendor: st.vendor || '', rw: Boolean(st.rw) };
                    renderList();
                }
            });
        }
        bindEvents();
        loadList();
    }

    global.OrbiCategoryDevices = {
        openCreateModal,
        openEditModal,
        deleteOne,
        pingOne,
        openInspector,
        toggleIfAdmin,
        editIfAlias,
        controlOutlet,
        resetFilters,
        refresh: () => loadList(false),
    };

    document.addEventListener('DOMContentLoaded', init);
})(window);
