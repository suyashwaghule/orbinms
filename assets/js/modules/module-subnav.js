/**
 * OrbiNMS Shared Module Secondary Sub-Nav Helper (Two-Tier Context Header + Split-Action Rail)
 * Approach 3 + Approach 4 across:
 *   - switches  : switches.html | switch-ports.html | switch-macs.html
 *   - ipam      : ip-management.html | ipam-subpools.html | ipam-lookup.html
 *   - discovery : auto-discovery.html | discovery-queue.html | discovery-scanner.html
 *   - gis       : gis-map.html | gis-assets.html | gis-diagnostics.html
 */
(function (global) {
    'use strict';

    const MODULES = {
        ipam: {
            title: 'IPAM & Subnets',
            icon: 'bi-diagram-3',
            homeHref: 'ip-management.html',
            label: 'IPAM & Subnets Navigation',
            docHref: '/portals/docs/index.html?doc=auto-discovery-and-gis',
            docLabel: 'IPAM Guide',
            scopeLabel: 'Subnet & IP Pool Scope',
            tabs: [
                { key: 'pools', href: 'ip-management.html', icon: 'bi-diagram-3', label: 'IP Pools & CIDRs' },
                { key: 'subpools', href: 'ipam-subpools.html', icon: 'bi-grid-1x2', label: 'Sub-Pools & Allocations' },
                { key: 'lookup', href: 'ipam-lookup.html', icon: 'bi-search', label: 'Subscriber / Host Lookup' }
            ]
        },
        discovery: {
            title: 'Auto Discovery',
            icon: 'bi-radar',
            homeHref: 'auto-discovery.html',
            label: 'Auto Discovery Navigation',
            docHref: '/portals/docs/index.html?doc=auto-discovery-and-gis',
            docLabel: 'Discovery Guide',
            scopeLabel: 'Topology & CIDR Scan Scope',
            tabs: [
                { key: 'topology', href: 'auto-discovery.html', icon: 'bi-diagram-3', label: 'Topology Graph' },
                { key: 'queue', href: 'discovery-queue.html', icon: 'bi-hdd-stack', label: 'Discovered Queue' },
                { key: 'scanner', href: 'discovery-scanner.html', icon: 'bi-radar', label: 'Scanner & Profiles' }
            ]
        },
        gis: {
            title: 'GIS & Fiber Map',
            icon: 'bi-geo-alt',
            homeHref: 'gis-map.html',
            label: 'GIS & Fiber Map Navigation',
            docHref: '/portals/docs/index.html?doc=auto-discovery-and-gis',
            docLabel: 'Fiber GIS Guide',
            scopeLabel: 'Fiber Plant & Route Scope',
            tabs: [
                { key: 'map', href: 'gis-map.html', icon: 'bi-map', label: 'Live Fiber Map' },
                { key: 'assets', href: 'gis-assets.html', icon: 'bi-diagram-2', label: 'Splitters & Plant Assets' },
                { key: 'diagnostics', href: 'gis-diagnostics.html', icon: 'bi-scissors', label: 'Break Diagnostics & KML' }
            ]
        },
        switches: {
            title: 'Switches',
            icon: 'bi-hdd-stack',
            homeHref: 'switches.html',
            label: 'Managed Switches Navigation',
            docHref: '/portals/docs/index.html?doc=vendor-setup-guides',
            docLabel: 'Switch SNMP Guide',
            tabs: [
                { key: 'fleet', href: 'switches.html', icon: 'bi-hdd-stack', label: 'Switch Fleet' },
                { key: 'ports', href: 'switch-ports.html', icon: 'bi-ethernet', label: 'Ports, PoE & VLANs' },
                { key: 'macs', href: 'switch-macs.html', icon: 'bi-diagram-3', label: 'MAC & Diagnostics' }
            ]
        }
    };

    const SWITCH_KEY = 'orbi_active_switch_id';
    let _switchesCache = [];
    let _activeSwitchObj = null;
    let _swSelectEl = null;
    let _swOnSelect = null;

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

    function isCurrentUserReadOnly() {
        try {
            const u = (global.auth && typeof global.auth.getCurrentUser === 'function')
                ? global.auth.getCurrentUser()
                : (global.auth && global.auth.currentUser);
            if (!u) return false;
            const role = String(u.role || '').toLowerCase().trim();
            return ['viewer', 'readonly', 'read_only', 'auditor', 'guest'].includes(role);
        } catch (_) { return false; }
    }

    function getActiveSwitchId() {
        try {
            const sp = new URLSearchParams(global.location.search || '');
            const q = sp.get('id') || sp.get('switch_id');
            if (q && /^\d+$/.test(q.trim())) {
                setActiveSwitchId(q.trim());
                return q.trim();
            }
            const st = sessionStorage.getItem(SWITCH_KEY) || localStorage.getItem(SWITCH_KEY);
            return (st && /^\d+$/.test(st)) ? st : '';
        } catch (_) { return ''; }
    }

    function setActiveSwitchId(id) {
        const val = id ? String(id).trim() : '';
        try {
            if (val) {
                sessionStorage.setItem(SWITCH_KEY, val);
                localStorage.setItem(SWITCH_KEY, val);
            } else {
                sessionStorage.removeItem(SWITCH_KEY);
                localStorage.removeItem(SWITCH_KEY);
            }
        } catch (_) { }
        syncSwitchLinks(val);
        const ctxSel = document.getElementById('swCtxDeviceSelect');
        if (ctxSel && Array.from(ctxSel.options).some(o => o.value === val)) {
            ctxSel.value = val;
        }
        if (val && _switchesCache.length) {
            const match = _switchesCache.find(s => String(s.id) === val) || null;
            updateSwitchContextMeta(match);
        }
    }

    function syncSwitchLinks(idVal) {
        const id = idVal !== undefined ? idVal : getActiveSwitchId();
        document.querySelectorAll('.orbi-module-subnav[data-module="switches"] [data-subnav-tab]').forEach((a) => {
            const base = a.getAttribute('data-base-href') || a.getAttribute('href').split('?')[0];
            a.setAttribute('href', (id && base !== 'switches.html') ? `${base}?id=${encodeURIComponent(id)}` : base);
        });
        const portBtn = document.getElementById('swCtxWriteBtn');
        if (portBtn) {
            portBtn.setAttribute('href', id ? `switch-ports.html?id=${encodeURIComponent(id)}` : 'switch-ports.html');
        }
    }

    function updateSwitchContextMeta(swObj) {
        _activeSwitchObj = swObj || null;
        const metaEl = document.getElementById('swCtxMeta');
        const userRo = isCurrentUserReadOnly();
        if (!metaEl) return;

        if (!swObj) {
            const total = _switchesCache.length;
            const online = _switchesCache.filter(s => String(s.status || '').toUpperCase() === 'ONLINE').length;
            const fleetTxt = total ? `${online}/${total} ONLINE` : 'SWITCH FLEET';
            metaEl.innerHTML = `
                <span class="orbi-ctx-pill status-fleet"><span class="orbi-ctx-dot"></span><span>${esc(fleetTxt)}</span></span>
                <span class="orbi-ctx-pill ${userRo ? 'lock-ro' : 'proto'}"><i class="bi ${userRo ? 'bi-lock-fill' : 'bi-layers'}"></i><span>${userRo ? 'Role Read-Only' : 'Fleet Scope'}</span></span>
            `;
            return;
        }

        const st = String(swObj.status || 'UNKNOWN').toUpperCase();
        const stCls = st === 'ONLINE' ? 'status-online' : (st === 'DEGRADED' || st === 'MAINTENANCE' ? 'status-degraded' : 'status-offline');
        const lat = swObj.latency_ms != null ? ` · ${Math.round(Number(swObj.latency_ms))} ms`
            : (swObj.last_response_time_ms != null ? ` · ${Math.round(Number(swObj.last_response_time_ms))} ms` : '');
        const snmpVer = String(swObj.snmp_version || 'v2c').toLowerCase();
        const isIcmp = String(swObj.discovery_protocol || '').toUpperCase() === 'ICMP' || swObj.monitoring_mode === 'icmp_only';
        const protoLabel = isIcmp ? 'Ping Only' : `SNMP${snmpVer}`;
        const hasRw = Boolean(swObj.write_privilege_enabled || swObj.has_rw_community) && !isIcmp;
        const isLocked = userRo || !hasRw;
        const lockText = userRo ? 'Role Read-Only' : (hasRw ? 'SNMP Write' : 'Read-Only');

        metaEl.innerHTML = `
            <span class="orbi-ctx-pill ${stCls}"><span class="orbi-ctx-dot"></span><span>${esc(st)}${esc(lat)}</span></span>
            <span class="orbi-ctx-pill proto"><i class="bi ${isIcmp ? 'bi-broadcast' : 'bi-activity'}"></i><span>${esc(protoLabel)}</span></span>
            <span class="orbi-ctx-pill ${isLocked ? 'lock-ro' : 'lock-rw'}"><i class="bi ${isLocked ? 'bi-lock-fill' : 'bi-shield-check'}"></i><span>${esc(lockText)}</span></span>
        `;

        const writeBtn = document.getElementById('swCtxWriteBtn');
        if (writeBtn) {
            writeBtn.classList.toggle('orbi-ctx-btn-ro', isLocked);
            writeBtn.classList.toggle('orbi-ctx-btn-primary', !isLocked);
            writeBtn.innerHTML = isLocked
                ? '<i class="bi bi-lock-fill"></i><span>Ports (RO)</span>'
                : '<i class="bi bi-ethernet"></i><span>Port RW &amp; PoE</span>';
        }
    }

    function populateSwitchCtxSelect(list, activeId, includeFleet) {
        const sel = document.getElementById('swCtxDeviceSelect');
        if (!sel) return;
        const optAll = includeFleet ? `<option value="">All Switches (${list.length} Fleet)</option>` : '';
        sel.innerHTML = optAll + (list.length
            ? list.map(s => `<option value="${esc(s.id)}">${esc(s.name)} (${esc(s.ip_address)}) [${esc(String(s.status || 'UNKNOWN').toUpperCase())}]</option>`).join('')
            : '<option value="">No switches configured</option>');
        if (activeId && Array.from(sel.options).some(o => o.value === String(activeId))) {
            sel.value = String(activeId);
        } else if (includeFleet) {
            sel.value = '';
        }
    }

    async function ensureSwitchesLoaded(isFleet) {
        if (!_switchesCache.length) {
            try {
                const res = await fetch('/api/network/switches', { headers: authHeaders(), credentials: 'include' });
                if (res.ok) {
                    const data = await res.json();
                    _switchesCache = Array.isArray(data) ? data : (data.switches || data.items || []);
                }
            } catch (_) { }
        }
        const activeId = getActiveSwitchId();
        populateSwitchCtxSelect(_switchesCache, activeId, isFleet);
        const match = activeId ? (_switchesCache.find(s => String(s.id) === String(activeId)) || null) : null;
        updateSwitchContextMeta(match);
    }

    async function handleSwitchPollClick(btn) {
        const origHtml = btn.innerHTML;
        const activeId = (_activeSwitchObj && _activeSwitchObj.id) ? String(_activeSwitchObj.id) : getActiveSwitchId();
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm" style="width:12px;height:12px;"></span><span>Polling...</span>';
        try {
            if (!activeId && typeof global.triggerAutoPingSwitches === 'function') {
                await global.triggerAutoPingSwitches(false);
            } else if (activeId) {
                const res = await fetch(`/api/network/switches/${encodeURIComponent(activeId)}/poll?sync=true`, {
                    method: 'POST',
                    headers: authHeaders(),
                    credentials: 'include'
                });
                const data = await res.json().catch(() => ({}));
                if (res.ok) {
                    if (global.Toast && typeof global.Toast.success === 'function') {
                        global.Toast.success(`Polled ${(_activeSwitchObj && _activeSwitchObj.name) || 'Switch #' + activeId}`);
                    }
                    if (_swOnSelect && _activeSwitchObj) {
                        await _swOnSelect(activeId, _activeSwitchObj, _switchesCache);
                    } else if (typeof global.loadSwitches === 'function') {
                        await global.loadSwitches();
                    }
                } else if (global.Toast && typeof global.Toast.error === 'function') {
                    global.Toast.error(data.error || 'Switch poll failed');
                }
            }
        } catch (err) {
            if (global.Toast && typeof global.Toast.error === 'function') {
                global.Toast.error('Poll error: ' + (err && err.message ? err.message : 'Network failure'));
            }
        } finally {
            btn.disabled = false;
            btn.innerHTML = origHtml;
        }
    }

    function render(mountOrId, moduleKey, activeKey) {
        const mod = MODULES[moduleKey];
        const host = typeof mountOrId === 'string' ? document.getElementById(mountOrId) : mountOrId;
        if (!mod || !host) return;

        const isSwitches = moduleKey === 'switches';
        const swId = isSwitches ? getActiveSwitchId() : '';
        const activeTabObj = mod.tabs.find(t => t.key === activeKey) || mod.tabs[0];

        host.className = 'orbi-ctx-subnav orbi-module-subnav';
        host.setAttribute('data-module', moduleKey);
        host.setAttribute('aria-label', mod.label);

        const deviceNodeHtml = isSwitches
            ? `<div class="orbi-ctx-device-wrap"><select id="swCtxDeviceSelect" class="form-select form-select-sm orbi-ctx-device-select" aria-label="Switch Active Switch"><option value="">Loading switches...</option></select></div>`
            : `<span class="orbi-ctx-device-static"><i class="bi ${esc(activeTabObj.icon)}"></i><span>${esc(activeTabObj.label)}</span></span>`;

        const metaHtml = isSwitches
            ? `<div class="orbi-ctx-meta" id="swCtxMeta"><span class="orbi-ctx-pill status-fleet"><span class="orbi-ctx-dot"></span><span>Loading...</span></span></div>`
            : `<div class="orbi-ctx-meta"><span class="orbi-ctx-pill status-fleet"><span class="orbi-ctx-dot"></span><span>${esc(mod.scopeLabel || 'Active Scope')}</span></span></div>`;

        const actionsHtml = isSwitches
            ? `
                <button type="button" class="orbi-ctx-btn" id="swCtxPollBtn" title="Poll active switch or fleet">
                    <i class="bi bi-arrow-repeat"></i><span>Poll Now</span>
                </button>
                <a href="${esc(swId ? `switch-ports.html?id=${encodeURIComponent(swId)}` : 'switch-ports.html')}" class="orbi-ctx-btn orbi-ctx-btn-primary" id="swCtxWriteBtn" title="Manage switch ports, PoE & VLANs">
                    <i class="bi bi-ethernet"></i><span>Port RW &amp; PoE</span>
                </a>
                <a href="${esc(mod.docHref)}" target="_blank" rel="noopener" class="orbi-ctx-btn orbi-subnav-doc-link" title="${esc(mod.docLabel)}">
                    <i class="bi bi-book"></i><span class="d-none d-xl-inline">Guide</span>
                </a>`
            : `
                <a href="${esc(mod.docHref)}" target="_blank" rel="noopener" class="orbi-ctx-btn orbi-subnav-doc-link">
                    <i class="bi bi-book"></i><span>${esc(mod.docLabel)}</span>
                </a>`;

        host.innerHTML = `
            <div class="orbi-ctx-tier-top">
                <div class="orbi-ctx-crumb">
                    <button type="button" class="orbi-ctx-allapps" data-ctx-allapps="1" title="Open All Apps Launcher (Alt+A)">
                        <i class="bi bi-grid-3x3-gap-fill"></i><span>All Apps</span>
                    </button>
                    <i class="bi bi-chevron-right orbi-ctx-sep" aria-hidden="true"></i>
                    <a href="${esc(mod.homeHref)}" class="orbi-ctx-category">
                        <i class="bi ${esc(mod.icon)}"></i><span>${esc(mod.title)}</span>
                    </a>
                    <i class="bi bi-chevron-right orbi-ctx-sep" aria-hidden="true"></i>
                    ${deviceNodeHtml}
                </div>
                ${metaHtml}
            </div>
            <div class="orbi-ctx-tier-rail">
                <div class="orbi-ctx-tabs orbi-subnav-tabs">
                    ${mod.tabs.map((t) => {
                        const href = (isSwitches && swId && t.href !== 'switches.html') ? `${t.href}?id=${encodeURIComponent(swId)}` : t.href;
                        return `<a href="${esc(href)}" data-subnav-tab="${esc(t.key)}" data-base-href="${esc(t.href)}" class="orbi-ctx-tab${t.key === activeKey ? ' active' : ''}">
                            <i class="bi ${esc(t.icon)}"></i><span>${esc(t.label)}</span>
                        </a>`;
                    }).join('')}
                </div>
                <div class="orbi-ctx-actions orbi-subnav-meta">
                    ${actionsHtml}
                </div>
            </div>
        `;

        host.querySelector('[data-ctx-allapps="1"]')?.addEventListener('click', () => {
            const launcherBtn = document.getElementById('orbiAppLauncherBtn');
            if (launcherBtn) launcherBtn.click();
        });

        if (isSwitches) {
            document.getElementById('swCtxDeviceSelect')?.addEventListener('change', (ev) => {
                const nextId = ev.target.value;
                if (_swSelectEl && _swOnSelect) {
                    _swSelectEl.value = nextId;
                    _swSelectEl.dispatchEvent(new Event('change'));
                    return;
                }
                setActiveSwitchId(nextId);
                if (nextId && activeKey === 'fleet' && typeof global.openSwitchInterfacesModal === 'function') {
                    const obj = _switchesCache.find(s => String(s.id) === String(nextId));
                    global.openSwitchInterfacesModal(Number(nextId), obj ? obj.name : '');
                }
            });
            const pollBtn = document.getElementById('swCtxPollBtn');
            if (pollBtn) pollBtn.addEventListener('click', () => handleSwitchPollClick(pollBtn));
            if (!_swSelectEl) ensureSwitchesLoaded(activeKey === 'fleet');
        }
    }

    async function initSwitchSelector(selectEl, onSelect) {
        const el = typeof selectEl === 'string' ? document.getElementById(selectEl) : selectEl;
        _swSelectEl = el || null;
        _swOnSelect = onSelect || null;

        let list = [];
        try {
            const res = await fetch('/api/network/switches', { headers: authHeaders(), credentials: 'include' });
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            const data = await res.json();
            list = Array.isArray(data) ? data : (data.switches || data.items || []);
            _switchesCache = list;
        } catch (err) {
            if (el) el.innerHTML = `<option value="">Error loading switches (${esc(err.message)})</option>`;
            populateSwitchCtxSelect([], '', false);
            return { switches: [], activeId: '' };
        }
        if (!list.length) {
            if (el) el.innerHTML = '<option value="">No switches configured</option>';
            populateSwitchCtxSelect([], '', false);
            updateSwitchContextMeta(null);
            return { switches: [], activeId: '' };
        }
        const req = getActiveSwitchId();
        const hit = req && list.find((s) => String(s.id) === String(req));
        const activeId = hit ? String(hit.id) : String(list[0].id);
        setActiveSwitchId(activeId);
        populateSwitchCtxSelect(list, activeId, false);

        if (el) {
            el.innerHTML = list.map((s) => `<option value="${esc(s.id)}">${esc(s.name)} (${esc(s.ip_address)}) — ${esc(s.vendor || 'Switch')} [${esc((s.status || 'UNKNOWN').toUpperCase())}]</option>`).join('');
            el.value = activeId;
            el.onchange = async () => {
                const nextId = el.value;
                setActiveSwitchId(nextId);
                try {
                    const u = new URL(global.location.href);
                    u.searchParams.set('id', nextId);
                    global.history.replaceState({}, '', u.pathname + u.search + u.hash);
                } catch (_) { }
                const obj = list.find((x) => String(x.id) === String(nextId)) || null;
                updateSwitchContextMeta(obj);
                if (typeof onSelect === 'function') await onSelect(nextId, obj, list);
            };
        }
        const activeObj = list.find((x) => String(x.id) === activeId) || list[0];
        updateSwitchContextMeta(activeObj);
        if (typeof onSelect === 'function') await onSelect(activeId, activeObj, list);
        return { switches: list, activeId };
    }

    global.OrbiModuleSubnav = {
        render,
        esc,
        authHeaders,
        getActiveSwitchId,
        setActiveSwitchId,
        initSwitchSelector,
        updateSwitchContextMeta
    };
})(typeof window !== 'undefined' ? window : globalThis);
