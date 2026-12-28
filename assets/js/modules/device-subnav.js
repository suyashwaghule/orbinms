/**
 * OrbiNMS Unified Device Sub-Nav Controller
 * Implements Approach 3 (Two-Tier Context Header) + Approach 4 (Split-Action Rail)
 * across all single-page infrastructure categories:
 *   - routers.html       (Routers)
 *   - firewalls.html     (Firewalls & VPN)
 *   - wireless.html      (Wireless & PtP)
 *   - power-ups.html     (Power & UPS)
 *   - mikrotik-ccr.html  (MikroTik CCR)
 *   - servers.html       (Servers)
 *   - leased-lines.html  (Leased Lines)
 */
(function (global) {
    'use strict';

    const CONFIGS = {
        'routers.html': {
            key: 'routers',
            title: 'Routers',
            singular: 'Router',
            icon: 'bi-signpost-split',
            slug: 'routers',
            apiList: '/api/network/routers',
            storageKey: 'orbi_active_router_id',
            inspectorModalId: 'routerInspectorModal',
            docHref: '/portals/docs/index.html?doc=vendor-setup-guides',
            docLabel: 'Router Guide',
            tabs: [
                { key: 'fleet', icon: 'bi-signpost-split', label: 'Router Fleet', type: 'fleet' },
                { key: 'ifaces', icon: 'bi-ethernet', label: 'Interfaces & Optics', type: 'inspector', target: '#tab-ifaces' },
                { key: 'bgp', icon: 'bi-globe2', label: 'BGP Peers', type: 'inspector', target: '#tab-bgp' },
                { key: 'ospf', icon: 'bi-diagram-2', label: 'OSPF & VRRP', type: 'inspector', target: '#tab-ospf-vrrp' },
                { key: 'health', icon: 'bi-cpu', label: 'Hardware Health', type: 'inspector', target: '#tab-health' },
                { key: 'audit', icon: 'bi-clock-history', label: 'RW Audit Log', type: 'inspector', target: '#tab-audit' }
            ]
        },
        'firewalls.html': {
            key: 'firewalls',
            title: 'Firewalls & VPN',
            singular: 'Firewall',
            icon: 'bi-shield-check',
            slug: 'firewalls',
            apiList: '/api/network/firewalls',
            storageKey: 'orbi_active_firewall_id',
            inspectorModalId: 'catInspectorModal',
            docHref: '/portals/docs/index.html?doc=vendor-setup-guides',
            docLabel: 'Firewall Guide',
            tabs: [
                { key: 'fleet', icon: 'bi-shield-check', label: 'Firewall Fleet', type: 'fleet' },
                { key: 'specialty', icon: 'bi-lock', label: 'Sessions, HA & VPN', type: 'inspector', target: '#tab-specialty' },
                { key: 'ifaces', icon: 'bi-ethernet', label: 'Interfaces RO/RW', type: 'inspector', target: '#tab-ifaces' },
                { key: 'health', icon: 'bi-cpu', label: 'Hardware Health', type: 'inspector', target: '#tab-health' },
                { key: 'audit', icon: 'bi-clock-history', label: 'RW Audit Log', type: 'inspector', target: '#tab-audit' }
            ]
        },
        'wireless.html': {
            key: 'wireless',
            title: 'Wireless & PtP',
            singular: 'Radio / AP',
            icon: 'bi-wifi',
            slug: 'wireless',
            apiList: '/api/network/wireless',
            storageKey: 'orbi_active_wireless_id',
            inspectorModalId: 'catInspectorModal',
            docHref: '/portals/docs/index.html?doc=vendor-setup-guides',
            docLabel: 'Wireless Guide',
            tabs: [
                { key: 'fleet', icon: 'bi-wifi', label: 'Radios & APs', type: 'fleet' },
                { key: 'specialty', icon: 'bi-broadcast', label: 'RF Signal & Clients', type: 'inspector', target: '#tab-specialty' },
                { key: 'ifaces', icon: 'bi-ethernet', label: 'Interfaces RO/RW', type: 'inspector', target: '#tab-ifaces' },
                { key: 'health', icon: 'bi-cpu', label: 'Hardware Health', type: 'inspector', target: '#tab-health' },
                { key: 'audit', icon: 'bi-clock-history', label: 'RW Audit Log', type: 'inspector', target: '#tab-audit' }
            ]
        },
        'power-ups.html': {
            key: 'power',
            title: 'Power & UPS',
            singular: 'UPS / PDU',
            icon: 'bi-lightning-charge',
            slug: 'power-ups',
            apiList: '/api/network/power-ups',
            storageKey: 'orbi_active_power_id',
            inspectorModalId: 'catInspectorModal',
            docHref: '/portals/docs/index.html?doc=vendor-setup-guides',
            docLabel: 'Power & UPS Guide',
            tabs: [
                { key: 'fleet', icon: 'bi-lightning-charge', label: 'Power Fleet', type: 'fleet' },
                { key: 'specialty', icon: 'bi-battery-charging', label: 'Battery, Load & Outlets', type: 'inspector', target: '#tab-specialty' },
                { key: 'ifaces', icon: 'bi-ethernet', label: 'Interfaces RO/RW', type: 'inspector', target: '#tab-ifaces' },
                { key: 'health', icon: 'bi-cpu', label: 'Hardware Health', type: 'inspector', target: '#tab-health' },
                { key: 'audit', icon: 'bi-clock-history', label: 'RW Audit Log', type: 'inspector', target: '#tab-audit' }
            ]
        },
        'mikrotik-ccr.html': {
            key: 'mikrotik',
            title: 'MikroTik CCR',
            singular: 'CCR Router',
            icon: 'bi-router',
            slug: 'mikrotik-ccr',
            apiList: '/api/network/mikrotik-ccr',
            storageKey: 'orbi_active_ccr_id',
            docHref: '/portals/docs/index.html?doc=mikrotik-and-servers',
            docLabel: 'MikroTik Guide',
            tabs: [
                { key: 'fleet', icon: 'bi-router', label: 'CCR Overview', type: 'ccr_filter', status: '', view: 'grid' },
                { key: 'online', icon: 'bi-check2-circle', label: 'Online Routers', type: 'ccr_filter', status: 'ONLINE', view: 'grid' },
                { key: 'attention', icon: 'bi-exclamation-triangle', label: 'Down / Attention', type: 'ccr_filter', status: 'NON_ONLINE', view: 'grid' },
                { key: 'table', icon: 'bi-table', label: 'Carrier Table', type: 'ccr_filter', status: '', view: 'table' }
            ]
        },
        'servers.html': {
            key: 'servers',
            title: 'Servers',
            singular: 'Server',
            icon: 'bi-server',
            slug: 'servers',
            apiList: '/api/network/servers',
            storageKey: 'orbi_active_server_id',
            inspectorModalId: 'serverSnmpModal',
            docHref: '/portals/docs/index.html?doc=mikrotik-and-servers',
            docLabel: 'Servers Guide',
            tabs: [
                { key: 'fleet', icon: 'bi-server', label: 'Server Fleet', type: 'srv_filter', status: '', role: '', view: 'grid' },
                { key: 'snmp', icon: 'bi-cpu', label: 'SNMP & Resources', type: 'srv_inspect' },
                { key: 'radius', icon: 'bi-shield-lock', label: 'RADIUS & AAA', type: 'srv_filter', status: '', role: 'RADIUS', view: 'grid' },
                { key: 'attention', icon: 'bi-exclamation-octagon', label: 'Down / Attention', type: 'srv_filter', status: 'NON_ONLINE', role: '', view: 'grid' },
                { key: 'table', icon: 'bi-table', label: 'Compact Table', type: 'srv_filter', status: '', role: '', view: 'table' }
            ]
        },
        'leased-lines.html': {
            key: 'leased',
            title: 'Leased Lines',
            singular: 'Circuit',
            icon: 'bi-broadcast-pin',
            slug: 'leased-lines',
            apiList: '/api/network/leased-lines',
            storageKey: 'orbi_active_leased_id',
            docHref: '/portals/docs/index.html?doc=network-operations-guide',
            docLabel: 'Leased Line Guide',
            tabs: [
                { key: 'fleet', icon: 'bi-broadcast-pin', label: 'All Circuits', type: 'line_filter', status: '', view: 'grid' },
                { key: 'online', icon: 'bi-check2-circle', label: 'Online SLA', type: 'line_filter', status: 'ONLINE', view: 'grid' },
                { key: 'attention', icon: 'bi-exclamation-triangle', label: 'Down / Packet Loss', type: 'line_filter', status: 'OFFLINE', view: 'grid' },
                { key: 'table', icon: 'bi-table', label: 'SLA Table View', type: 'line_filter', status: '', view: 'table' }
            ]
        }
    };

    let _cfg = null;
    let _devices = [];
    let _activeId = '';
    let _activeTabKey = 'fleet';
    let _rendered = false;

    function esc(v) {
        return String(v == null ? '' : v)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function authHeaders(extra) {
        const h = Object.assign({ 'Accept': 'application/json' }, extra || {});
        if (global.auth && global.auth.token && global.auth.token !== 'null') {
            h['Authorization'] = 'Bearer ' + global.auth.token;
        }
        return h;
    }

    function detectConfig() {
        const file = ((global.location && global.location.pathname) || '').split('/').pop().toLowerCase();
        return CONFIGS[file] || null;
    }

    function isCurrentUserReadOnly() {
        try {
            const u = (global.auth && typeof global.auth.getCurrentUser === 'function')
                ? global.auth.getCurrentUser()
                : (global.auth && global.auth.currentUser);
            if (!u) return false;
            const role = String(u.role || '').toLowerCase().trim();
            if (['viewer', 'readonly', 'read_only', 'auditor', 'guest'].includes(role)) return true;
            if (Array.isArray(u.permissions) && u.permissions.length > 0) {
                const canWrite = u.permissions.some(p => {
                    const s = String(p || '').toLowerCase();
                    return s === '*' || s === 'admin' || s === 'network:write' || s === 'network:*';
                });
                return !canWrite;
            }
            return false;
        } catch (_) { return false; }
    }

    function getDeviceById(id) {
        if (!id) return null;
        return _devices.find(d => String(d.id) === String(id)) || null;
    }

    function readStoredId(cfg) {
        try {
            const sp = new URLSearchParams(global.location.search || '');
            const q = sp.get('id') || sp.get('inspect');
            if (q && /^\d+$/.test(q.trim())) return q.trim();
            const s = sessionStorage.getItem(cfg.storageKey) || localStorage.getItem(cfg.storageKey);
            return (s && /^\d+$/.test(s)) ? s : '';
        } catch (_) { return ''; }
    }

    function saveStoredId(cfg, val) {
        try {
            if (val) {
                sessionStorage.setItem(cfg.storageKey, String(val));
                localStorage.setItem(cfg.storageKey, String(val));
            } else {
                sessionStorage.removeItem(cfg.storageKey);
                localStorage.removeItem(cfg.storageKey);
            }
        } catch (_) { }
    }

    function getMonitoringMeta(dev) {
        if (!dev) return null;
        const mp = dev.monitoring_profile || {};
        const proto = String(dev.discovery_protocol || mp.discovery_protocol || 'SNMP').toUpperCase();
        const isIcmp = proto === 'ICMP' || dev.monitoring_mode === 'icmp_only' || mp.mode === 'icmp_only' || _cfg?.key === 'leased';
        const ver = String(dev.snmp_version || 'v2c').toLowerCase().replace(/^snmp/i, '');
        const methodLabel = dev.monitoring_method_label || mp.method_label || (isIcmp ? (_cfg?.key === 'leased' ? 'ICMP + SLA' : 'Ping Only') : `SNMP${ver}`);
        const writeEnabled = Boolean(dev.write_privilege_enabled || dev.has_rw_community);
        const userRo = isCurrentUserReadOnly();
        const isLocked = userRo || isIcmp || !writeEnabled;
        const lockLabel = userRo ? 'Role Read-Only' : (!writeEnabled || isIcmp ? 'Read-Only' : 'SNMP Write');

        const stRaw = String(dev.status || 'UNKNOWN').toUpperCase();
        const stCls = stRaw === 'ONLINE' ? 'status-online' : (stRaw === 'DEGRADED' || stRaw === 'MAINTENANCE' ? 'status-degraded' : 'status-offline');
        const latVal = dev.latency_ms != null ? dev.latency_ms : dev.last_response_time_ms;
        const latTxt = latVal != null && isFinite(Number(latVal)) ? ` · ${Math.round(Number(latVal))} ms` : '';

        return { isIcmp, methodLabel, isLocked, lockLabel, stRaw, stCls, latTxt };
    }

    function updateContextHeader() {
        if (!_cfg || !_rendered) return;
        const dev = getDeviceById(_activeId);
        const sel = document.getElementById('devCtxDeviceSelect');
        if (sel) {
            const curVal = _activeId ? String(_activeId) : '';
            if (sel.value !== curVal && Array.from(sel.options).some(o => o.value === curVal)) {
                sel.value = curVal;
            }
        }

        const metaEl = document.getElementById('devCtxMeta');
        const writeBtn = document.getElementById('devCtxActionBtn');
        const userRo = isCurrentUserReadOnly();

        if (metaEl) {
            if (!dev) {
                const total = _devices.length;
                const online = _devices.filter(d => String(d.status || '').toUpperCase() === 'ONLINE').length;
                const fleetTxt = total ? `${online}/${total} ONLINE` : 'FLEET SCOPE';
                metaEl.innerHTML = `
                    <span class="orbi-ctx-pill status-fleet"><span class="orbi-ctx-dot"></span><span>${esc(fleetTxt)}</span></span>
                    <span class="orbi-ctx-pill ${userRo ? 'lock-ro' : 'proto'}"><i class="bi ${userRo ? 'bi-lock-fill' : 'bi-layers'}"></i><span>${userRo ? 'Role Read-Only' : 'Fleet View'}</span></span>
                `;
            } else {
                const m = getMonitoringMeta(dev);
                metaEl.innerHTML = `
                    <span class="orbi-ctx-pill ${m.stCls}"><span class="orbi-ctx-dot"></span><span>${esc(m.stRaw)}${esc(m.latTxt)}</span></span>
                    <span class="orbi-ctx-pill proto"><i class="bi ${m.isIcmp ? 'bi-broadcast' : 'bi-activity'}"></i><span>${esc(m.methodLabel)}</span></span>
                    <span class="orbi-ctx-pill ${m.isLocked ? 'lock-ro' : 'lock-rw'}" title="${m.isLocked ? 'Read-Only mode' : 'SNMP Write privilege enabled'}"><i class="bi ${m.isLocked ? 'bi-lock-fill' : 'bi-shield-check'}"></i><span>${esc(m.lockLabel)}</span></span>
                `;
            }
        }

        if (writeBtn) {
            const m = dev ? getMonitoringMeta(dev) : null;
            const locked = userRo || (m ? m.isLocked : false);
            if (_cfg.inspectorModalId) {
                writeBtn.classList.toggle('orbi-ctx-btn-ro', Boolean(dev && locked));
                writeBtn.classList.toggle('orbi-ctx-btn-primary', !(dev && locked));
                if (_cfg.key === 'servers') {
                    writeBtn.innerHTML = '<i class="bi bi-cpu"></i><span>SNMP Inspect</span>';
                    writeBtn.title = 'Open live SNMP diagnostics for active server';
                } else {
                    writeBtn.innerHTML = (dev && locked)
                        ? '<i class="bi bi-lock-fill"></i><span>Inspect (RO)</span>'
                        : '<i class="bi bi-sliders"></i><span>RW Diagnostics</span>';
                    writeBtn.title = (dev && locked)
                        ? 'Open live diagnostics inspector (Read-Only mode)'
                        : 'Open RW control & live diagnostics inspector';
                }
            } else {
                writeBtn.classList.add('orbi-ctx-btn-primary');
                writeBtn.classList.remove('orbi-ctx-btn-ro');
                writeBtn.innerHTML = dev
                    ? `<i class="bi bi-pencil-square"></i><span>Edit ${esc(_cfg.singular)}</span>`
                    : `<i class="bi bi-plus-lg"></i><span>Add ${esc(_cfg.singular)}</span>`;
            }
        }
    }

    function populateSelect() {
        const sel = document.getElementById('devCtxDeviceSelect');
        if (!sel || !_cfg) return;
        const optAll = `<option value="">All ${esc(_cfg.title)} (${_devices.length} Fleet)</option>`;
        sel.innerHTML = optAll + _devices.map(d => {
            const labelName = d.name || d.circuit_id || `${_cfg.singular} #${d.id}`;
            const ip = d.ip_address || d.ptp_ip || '';
            const st = String(d.status || 'UNKNOWN').toUpperCase();
            return `<option value="${esc(d.id)}">${esc(labelName)}${ip ? ' (' + esc(ip) + ')' : ''} [${esc(st)}]</option>`;
        }).join('');

        if (_activeId && !_devices.some(d => String(d.id) === String(_activeId))) {
            _activeId = '';
            saveStoredId(_cfg, '');
        }
        sel.value = _activeId || '';
    }

    function setActiveTabUI(tabKey) {
        _activeTabKey = tabKey;
        document.querySelectorAll('.orbi-device-subnav [data-ctx-tab]').forEach(btn => {
            btn.classList.toggle('active', btn.getAttribute('data-ctx-tab') === tabKey);
        });
    }

    function pickDefaultDeviceId() {
        if (_activeId && getDeviceById(_activeId)) return _activeId;
        if (!_devices.length) return '';
        const online = _devices.find(d => String(d.status || '').toUpperCase() === 'ONLINE') || _devices[0];
        if (online) {
            setActiveId(String(online.id));
            return String(online.id);
        }
        return '';
    }

    function notifyMissingDevice() {
        if (global.Toast && typeof global.Toast.info === 'function') {
            global.Toast.info(`Add a ${_cfg.singular} first to open live diagnostics.`);
        }
    }

    function activateBootstrapTab(modalId, targetSelector) {
        if (!targetSelector) return;
        const runSwitch = () => {
            const modalEl = document.getElementById(modalId);
            if (!modalEl) return;
            const tabBtn = modalEl.querySelector(`[data-bs-target="${targetSelector}"]`);
            if (tabBtn && global.bootstrap && global.bootstrap.Tab) {
                global.bootstrap.Tab.getOrCreateInstance(tabBtn).show();
            } else if (tabBtn) {
                tabBtn.click();
            }
        };
        setTimeout(runSwitch, 60);
    }

    async function handleTabClick(tab) {
        if (!tab || !_cfg) return;
        setActiveTabUI(tab.key);

        if (tab.type === 'fleet') {
            if (_cfg.inspectorModalId) {
                const modalEl = document.getElementById(_cfg.inspectorModalId);
                if (modalEl && global.bootstrap && global.bootstrap.Modal) {
                    const inst = global.bootstrap.Modal.getInstance(modalEl);
                    if (inst) inst.hide();
                }
            }
            if (_cfg.key === 'routers' && global.OrbiRouters && typeof global.OrbiRouters.resetFilters === 'function') {
                global.OrbiRouters.resetFilters();
            } else if (global.OrbiCategoryDevices && typeof global.OrbiCategoryDevices.resetFilters === 'function') {
                global.OrbiCategoryDevices.resetFilters();
            }
            return;
        }

        if (tab.type === 'inspector') {
            const idStr = pickDefaultDeviceId();
            if (!idStr) { notifyMissingDevice(); setActiveTabUI('fleet'); return; }
            const numId = Number(idStr);
            if (_cfg.key === 'routers' && global.OrbiRouters && typeof global.OrbiRouters.openInspector === 'function') {
                global.OrbiRouters.openInspector(numId);
                activateBootstrapTab(_cfg.inspectorModalId, tab.target);
            } else if (global.OrbiCategoryDevices && typeof global.OrbiCategoryDevices.openInspector === 'function') {
                global.OrbiCategoryDevices.openInspector(numId);
                activateBootstrapTab(_cfg.inspectorModalId, tab.target);
            }
            return;
        }

        if (tab.type === 'srv_inspect') {
            const idStr = pickDefaultDeviceId();
            if (!idStr) { notifyMissingDevice(); setActiveTabUI('fleet'); return; }
            if (typeof global.inspectServer === 'function') {
                await global.inspectServer(Number(idStr));
            }
            return;
        }

        if (tab.type === 'ccr_filter') {
            if (typeof global.setCCRView === 'function' && tab.view) global.setCCRView(tab.view);
            if (global.ccrFilterDrawer && typeof global.ccrFilterDrawer.set === 'function') {
                global.ccrFilterDrawer.set('status', tab.status || '', true);
            } else if (typeof global.filterCCRs === 'function') {
                if (typeof global.ccrFilterState === 'object' && global.ccrFilterState) {
                    global.ccrFilterState.status = tab.status || '';
                }
                global.filterCCRs();
            }
            return;
        }

        if (tab.type === 'srv_filter') {
            if (typeof global.setServerView === 'function' && tab.view) global.setServerView(tab.view);
            if (global.serverFilterDrawer && typeof global.serverFilterDrawer.set === 'function') {
                global.serverFilterDrawer.set('status', tab.status || '', true);
                if (tab.role !== undefined) global.serverFilterDrawer.set('role', tab.role || '', true);
            } else if (typeof global.filterServers === 'function') {
                if (typeof global.serverFilterState === 'object' && global.serverFilterState) {
                    global.serverFilterState.status = tab.status || '';
                    global.serverFilterState.role = tab.role || '';
                }
                global.filterServers();
            }
            return;
        }

        if (tab.type === 'line_filter') {
            if (typeof global.setLineView === 'function' && tab.view) global.setLineView(tab.view);
            const sf = document.getElementById('lineStatusFilter');
            if (sf) sf.value = tab.status || '';
            if (typeof global.filterLines === 'function') global.filterLines();
        }
    }

    async function handlePollClick(btn) {
        if (!_cfg) return;
        const origHtml = btn.innerHTML;
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm" style="width:12px;height:12px;"></span><span>Polling...</span>';
        try {
            if (!_activeId) {
                if (_cfg.key === 'routers') document.getElementById('btn-ping-all')?.click();
                else if (['firewalls', 'wireless', 'power'].includes(_cfg.key)) document.getElementById('btn-ping-all')?.click();
                else if (_cfg.key === 'mikrotik' && typeof global.pingAllCCRs === 'function') await global.pingAllCCRs();
                else if (_cfg.key === 'servers' && typeof global.pingAllServers === 'function') await global.pingAllServers();
                else if (_cfg.key === 'leased' && typeof global.pingAllLines === 'function') await global.pingAllLines();
                return;
            }

            const idNum = Number(_activeId);
            if (_cfg.key === 'routers') {
                const res = await fetch(`/api/network/routers/${idNum}/poll`, { method: 'POST', headers: authHeaders({ 'Content-Type': 'application/json' }), body: '{}' });
                if (res.ok && global.OrbiRouters && typeof global.OrbiRouters.refresh === 'function') await global.OrbiRouters.refresh();
                if (global.Toast) global.Toast.success(`Polled ${getDeviceById(_activeId)?.name || 'Router #' + idNum}`);
            } else if (['firewalls', 'wireless', 'power'].includes(_cfg.key)) {
                const res = await fetch(`/api/network/${_cfg.slug}/${idNum}/poll`, { method: 'POST', headers: authHeaders({ 'Content-Type': 'application/json' }), body: '{}' });
                if (res.ok && global.OrbiCategoryDevices && typeof global.OrbiCategoryDevices.refresh === 'function') await global.OrbiCategoryDevices.refresh();
                if (global.Toast) global.Toast.success(`Polled ${getDeviceById(_activeId)?.name || _cfg.singular + ' #' + idNum}`);
            } else if (_cfg.key === 'mikrotik' && typeof global.pingSingleCCR === 'function') {
                await global.pingSingleCCR(idNum);
            } else if (_cfg.key === 'servers' && typeof global.pingSingleServer === 'function') {
                await global.pingSingleServer(idNum);
            } else if (_cfg.key === 'leased' && typeof global.pingSingleLine === 'function') {
                await global.pingSingleLine(idNum);
            }
        } catch (err) {
            if (global.Toast) global.Toast.error('Poll error: ' + (err && err.message ? err.message : 'Request failed'));
        } finally {
            btn.disabled = false;
            btn.innerHTML = origHtml;
        }
    }

    async function handlePrimaryActionClick() {
        if (!_cfg) return;
        if (_cfg.inspectorModalId) {
            const idStr = pickDefaultDeviceId();
            if (!idStr) {
                if (_cfg.key === 'routers' && global.OrbiRouters) global.OrbiRouters.openCreateModal();
                else if (global.OrbiCategoryDevices) global.OrbiCategoryDevices.openCreateModal();
                else if (_cfg.key === 'servers' && typeof global.openAddServerModal === 'function') global.openAddServerModal();
                return;
            }
            const numId = Number(idStr);
            if (_cfg.key === 'routers' && global.OrbiRouters) {
                setActiveTabUI('ifaces');
                global.OrbiRouters.openInspector(numId);
                activateBootstrapTab(_cfg.inspectorModalId, '#tab-ifaces');
            } else if (global.OrbiCategoryDevices) {
                const targetTab = _cfg.key === 'power' ? '#tab-specialty' : '#tab-ifaces';
                setActiveTabUI(_cfg.key === 'power' ? 'specialty' : 'ifaces');
                global.OrbiCategoryDevices.openInspector(numId);
                activateBootstrapTab(_cfg.inspectorModalId, targetTab);
            } else if (_cfg.key === 'servers' && typeof global.inspectServer === 'function') {
                setActiveTabUI('snmp');
                await global.inspectServer(numId);
            }
            return;
        }

        if (_activeId) {
            const numId = Number(_activeId);
            if (_cfg.key === 'mikrotik' && typeof global.editCCR === 'function') return global.editCCR(numId);
            if (_cfg.key === 'leased' && typeof global.editLine === 'function') return global.editLine(numId);
        } else {
            if (_cfg.key === 'mikrotik' && typeof global.openAddCCRModal === 'function') return global.openAddCCRModal();
            if (_cfg.key === 'leased' && typeof global.openAddLeasedLineModal === 'function') return global.openAddLeasedLineModal();
        }
    }

    function ensureMount() {
        let mount = document.getElementById('deviceSubnavMount');
        if (!mount) {
            const mainEl = document.querySelector('.main-content > main, main.content');
            if (!mainEl) return null;
            mount = document.createElement('nav');
            mount.id = 'deviceSubnavMount';
            mainEl.insertBefore(mount, mainEl.firstChild);
        }
        return mount;
    }

    function render(mountOrId) {
        _cfg = detectConfig();
        if (!_cfg) return;
        const host = mountOrId
            ? (typeof mountOrId === 'string' ? document.getElementById(mountOrId) : mountOrId)
            : ensureMount();
        if (!host) return;

        if (!_activeId) _activeId = readStoredId(_cfg);

        host.className = 'orbi-ctx-subnav orbi-device-subnav';
        host.setAttribute('data-device-category', _cfg.key);
        host.setAttribute('aria-label', `${_cfg.title} Context Navigation`);

        host.innerHTML = `
            <div class="orbi-ctx-tier-top">
                <div class="orbi-ctx-crumb">
                    <button type="button" class="orbi-ctx-allapps" data-ctx-allapps="1" title="Open All Apps Launcher (Alt+A)">
                        <i class="bi bi-grid-3x3-gap-fill"></i><span>All Apps</span>
                    </button>
                    <i class="bi bi-chevron-right orbi-ctx-sep" aria-hidden="true"></i>
                    <button type="button" class="orbi-ctx-category" data-ctx-fleet="1" title="Show All ${_cfg.title}">
                        <i class="bi ${esc(_cfg.icon)}"></i><span>${esc(_cfg.title)}</span>
                    </button>
                    <i class="bi bi-chevron-right orbi-ctx-sep" aria-hidden="true"></i>
                    <div class="orbi-ctx-device-wrap">
                        <select id="devCtxDeviceSelect" class="form-select form-select-sm orbi-ctx-device-select" aria-label="Select Active ${esc(_cfg.singular)}">
                            <option value="">All ${esc(_cfg.title)} (Loading...)</option>
                        </select>
                    </div>
                </div>
                <div class="orbi-ctx-meta" id="devCtxMeta">
                    <span class="orbi-ctx-pill status-fleet"><span class="orbi-ctx-dot"></span><span>Loading...</span></span>
                </div>
            </div>
            <div class="orbi-ctx-tier-rail">
                <div class="orbi-ctx-tabs orbi-subnav-tabs">
                    ${_cfg.tabs.map((t) => `
                        <button type="button" class="orbi-ctx-tab${t.key === _activeTabKey ? ' active' : ''}" data-ctx-tab="${esc(t.key)}">
                            <i class="bi ${esc(t.icon)}"></i>
                            <span>${esc(t.label)}</span>
                        </button>
                    `).join('')}
                </div>
                <div class="orbi-ctx-actions orbi-subnav-meta">
                    <button type="button" class="orbi-ctx-btn" id="devCtxPollBtn" title="Run live poll/ping on active ${_cfg.singular.toLowerCase()} or fleet">
                        <i class="bi bi-arrow-repeat"></i><span>Poll Now</span>
                    </button>
                    <button type="button" class="orbi-ctx-btn orbi-ctx-btn-primary" id="devCtxActionBtn">
                        <i class="bi bi-sliders"></i><span>Diagnostics</span>
                    </button>
                    <a href="${esc(_cfg.docHref)}" target="_blank" rel="noopener" class="orbi-ctx-btn orbi-subnav-doc-link" title="${esc(_cfg.docLabel)}">
                        <i class="bi bi-book"></i><span class="d-none d-xl-inline">Guide</span>
                    </a>
                </div>
            </div>
        `;

        _rendered = true;

        host.querySelector('[data-ctx-allapps="1"]')?.addEventListener('click', () => {
            document.getElementById('orbiAppLauncherBtn')?.click();
        });

        host.querySelector('[data-ctx-fleet="1"]')?.addEventListener('click', () => {
            setActiveId('');
            const fleetTab = _cfg.tabs[0];
            if (fleetTab) handleTabClick(fleetTab);
        });

        document.getElementById('devCtxDeviceSelect')?.addEventListener('change', (ev) => {
            setActiveId(ev.target.value);
            if (ev.target.value && _cfg.inspectorModalId && _activeTabKey !== 'fleet') {
                const activeTabObj = _cfg.tabs.find(t => t.key === _activeTabKey);
                if (activeTabObj) handleTabClick(activeTabObj);
            }
        });

        host.querySelectorAll('[data-ctx-tab]').forEach(btn => {
            btn.addEventListener('click', () => {
                const k = btn.getAttribute('data-ctx-tab');
                const tabObj = _cfg.tabs.find(t => t.key === k);
                if (tabObj) handleTabClick(tabObj);
            });
        });

        const pollBtn = document.getElementById('devCtxPollBtn');
        if (pollBtn) pollBtn.addEventListener('click', () => handlePollClick(pollBtn));

        const actBtn = document.getElementById('devCtxActionBtn');
        if (actBtn) actBtn.addEventListener('click', handlePrimaryActionClick);

        if (_cfg.inspectorModalId) {
            const modalEl = document.getElementById(_cfg.inspectorModalId);
            if (modalEl) {
                modalEl.addEventListener('hidden.bs.modal', () => setActiveTabUI('fleet'));
                modalEl.querySelectorAll('[data-bs-toggle="tab"]').forEach(el => {
                    el.addEventListener('shown.bs.tab', () => {
                        const target = el.getAttribute('data-bs-target');
                        const match = _cfg.tabs.find(t => t.target === target);
                        if (match) setActiveTabUI(match.key);
                    });
                });
            }
        }

        if (_devices.length) {
            populateSelect();
            updateContextHeader();
        }
    }

    function setDevices(list, activeId) {
        if (!_cfg) _cfg = detectConfig();
        if (!_cfg) return;
        if (!_rendered) render();
        _devices = Array.isArray(list) ? list : [];
        if (activeId !== undefined) {
            _activeId = activeId ? String(activeId) : '';
            saveStoredId(_cfg, _activeId);
        }
        populateSelect();
        updateContextHeader();
    }

    function setActiveId(id) {
        if (!_cfg) _cfg = detectConfig();
        if (!_cfg) return;
        _activeId = id ? String(id) : '';
        saveStoredId(_cfg, _activeId);
        updateContextHeader();
    }

    async function fallbackFetchIfEmpty() {
        if (!_cfg || _devices.length) return;
        try {
            const res = await fetch(_cfg.apiList, { headers: authHeaders(), credentials: 'include' });
            if (!res.ok) return;
            const data = await res.json();
            const list = Array.isArray(data) ? data : (data.items || data.routers || data.servers || data.devices || data.lines || []);
            if (Array.isArray(list) && !_devices.length) {
                setDevices(list);
            }
        } catch (_) { }
    }

    function init() {
        _cfg = detectConfig();
        if (!_cfg) return;
        render();
        // Give page controller first shot to call setDevices(list); fallback if standalone page didn't push list within 900ms
        setTimeout(fallbackFetchIfEmpty, 900);
    }

    global.OrbiDeviceSubnav = {
        init,
        render,
        setDevices,
        setActiveId,
        updateContextHeader
    };

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})(typeof window !== 'undefined' ? window : globalThis);
