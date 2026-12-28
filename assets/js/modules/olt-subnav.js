/**
 * OrbiNMS Shared OLT Workspace Sub-Navigation & Two-Tier Context Header
 * Approach 3 (Two-Tier Context Header) + Approach 4 (Split-Action Rail)
 * Connects:
 *   1. olt-details.html    (OLT Fleet & Overview)
 *   2. olt-onus.html       (ONUs & Autofind)
 *   3. olt-macs.html       (MACs)
 *   4. olt-optics.html     (PON, Optics & Uplinks)
 *   5. onu-operations.html (ONU Write Center)
 *   6. olt-tools.html      (Alarms & OLT Tools)
 */
(function (global) {
    'use strict';

    const STORAGE_KEY = 'orbi_active_olt_id';

    const OLT_TABS = [
        { key: 'fleet', href: 'olt-details.html', icon: 'bi-hdd-network', label: 'Fleet & Overview' },
        { key: 'onus', href: 'olt-onus.html', icon: 'bi-people', label: 'ONUs' },
        { key: 'macs', href: 'olt-macs.html', icon: 'bi-diagram-3', label: 'MACs' },
        { key: 'optics', href: 'olt-optics.html', icon: 'bi-activity', label: 'PON, Optics & Uplinks' },
        { key: 'write', href: 'onu-operations.html', icon: 'bi-sliders', label: 'ONU Write Center' },
        { key: 'tools', href: 'olt-tools.html', icon: 'bi-tools', label: 'Alarms & OLT Tools' }
    ];

    let _cachedOlts = [];
    let _activeOltObj = null;
    let _standaloneSelectEl = null;
    let _standaloneOnSelect = null;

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

    function getExplicitUrlOltId() {
        try {
            const sp = new URLSearchParams(global.location.search || '');
            const q = sp.get('id') || sp.get('olt_id');
            return (q && /^\d+$/.test(String(q).trim())) ? String(q).trim() : '';
        } catch (_) {
            return '';
        }
    }

    function getRequestedOltId() {
        try {
            const q = getExplicitUrlOltId();
            if (q) {
                setActiveOltId(q);
                return q;
            }
            const stored = sessionStorage.getItem(STORAGE_KEY) || localStorage.getItem(STORAGE_KEY);
            return (stored && /^\d+$/.test(stored)) ? stored : '';
        } catch (_) {
            return '';
        }
    }

    function setActiveOltId(oltId) {
        const val = oltId ? String(oltId).trim() : '';
        try {
            if (val) {
                sessionStorage.setItem(STORAGE_KEY, val);
                localStorage.setItem(STORAGE_KEY, val);
            } else {
                sessionStorage.removeItem(STORAGE_KEY);
                localStorage.removeItem(STORAGE_KEY);
            }
        } catch (_) { }
        syncLinks(val);
        syncCtxSelect(val);
    }

    function buildTabUrl(baseHref, oltId) {
        if (!oltId) return baseHref;
        return `${baseHref}?id=${encodeURIComponent(oltId)}`;
    }

    function syncLinks(oltId) {
        const idVal = oltId !== undefined ? oltId : getRequestedOltId();
        document.querySelectorAll('.orbi-olt-subnav [data-olt-tab]').forEach((a) => {
            const base = a.getAttribute('data-base-href') || a.getAttribute('href').split('?')[0];
            a.setAttribute('href', buildTabUrl(base, idVal));
        });
        const writeBtn = document.getElementById('oltCtxWriteBtn');
        if (writeBtn && writeBtn.tagName === 'A') {
            writeBtn.setAttribute('href', buildTabUrl('onu-operations.html', idVal));
        }
    }

    function syncCtxSelect(oltId) {
        const ctxSel = document.getElementById('oltCtxDeviceSelect');
        if (ctxSel && oltId !== undefined) {
            const nextVal = oltId ? String(oltId) : '';
            if (ctxSel.value !== nextVal && Array.from(ctxSel.options).some(o => o.value === nextVal)) {
                ctxSel.value = nextVal;
            }
        }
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
        } catch (_) {
            return false;
        }
    }

    function getMonitoringSummary(dev) {
        const d = dev || {};
        const mp = d.monitoring_profile || {};
        const proto = String(d.discovery_protocol || mp.discovery_protocol || 'SNMP').toUpperCase();
        const isIcmpOnly = proto === 'ICMP' || d.monitoring_mode === 'icmp_only' || mp.mode === 'icmp_only';
        const snmpVer = String(d.snmp_version || 'v2c').toUpperCase().replace(/^SNMP/i, '');
        const methodLabel = d.monitoring_method_label || mp.method_label || (isIcmpOnly ? 'Ping Only' : `SNMP${snmpVer.toLowerCase()}`);

        const caps = mp.capabilities || {};
        const writeEnabled = Boolean(d.write_privilege_enabled);
        const canSnmpWrite = typeof caps.snmp_rw === 'boolean'
            ? caps.snmp_rw
            : (!isIcmpOnly && writeEnabled && (Boolean(d.has_rw_community) || snmpVer.toLowerCase() === 'v3'));
        const sshConfigured = typeof caps.ssh_configured === 'boolean'
            ? caps.ssh_configured
            : Boolean(d.has_ssh_password);
        const canSshCli = typeof caps.ssh_cli === 'boolean'
            ? caps.ssh_cli
            : (writeEnabled && sshConfigured);

        let accessLevel = d.access_level || mp.access_level;
        let accessLabel = d.access_level_label || mp.access_label;
        if (!accessLevel) {
            if (isIcmpOnly) accessLevel = 'icmp_only';
            else if (canSnmpWrite && canSshCli) accessLevel = 'snmp_rw_and_ssh';
            else if (canSshCli) accessLevel = 'ssh_cli';
            else if (canSnmpWrite) accessLevel = 'snmp_rw';
            else accessLevel = 'read_only';
        }
        if (!accessLabel) {
            accessLabel = accessLevel === 'icmp_only' ? 'Ping Only'
                : accessLevel === 'snmp_rw_and_ssh' ? 'SNMP Write + SSH'
                : accessLevel === 'ssh_cli' ? 'SSH CLI'
                : accessLevel === 'snmp_rw' ? 'SNMP Write'
                : 'Read-Only';
        }

        const isReadOnly = typeof d.is_read_only === 'boolean'
            ? d.is_read_only
            : !(canSnmpWrite || canSshCli);

        return {
            isIcmpOnly,
            snmpVer,
            snmpPort: d.snmp_port || 161,
            methodLabel,
            accessLevel,
            accessLabel,
            isReadOnly,
            canSnmpWrite,
            canSshCli,
            sshConfigured
        };
    }

    function renderMonitoringBadges(dev, opts) {
        const s = getMonitoringSummary(dev);
        const compact = Boolean(opts && opts.compact);
        const sizeStyle = compact ? 'font-size:0.60rem;padding:1px 5px;' : 'font-size:0.68rem;padding:2px 7px;';
        const methodTitle = s.isIcmpOnly
            ? 'Monitored via ICMP Ping availability only (no SNMP metrics)'
            : `Monitored via ${s.methodLabel} on UDP port ${s.snmpPort}`;
        const methodCls = s.isIcmpOnly
            ? 'bg-secondary-subtle text-secondary border'
            : 'bg-light text-secondary border';
        const methodIcon = s.isIcmpOnly ? 'bi-broadcast' : 'bi-activity';

        let accessHtml = '';
        if (!s.isIcmpOnly) {
            const accessCls = s.isReadOnly
                ? 'bg-secondary-subtle text-secondary border'
                : (s.canSshCli ? 'bg-primary-subtle text-primary border border-primary-subtle' : 'bg-info-subtle text-info-emphasis border border-info-subtle');
            const accessIcon = s.isReadOnly ? 'bi-eye' : (s.canSshCli ? 'bi-terminal' : 'bi-sliders');
            const accessTitle = s.isReadOnly
                ? 'Read-Only monitoring: configuration writes and SSH provisioning are disabled'
                : `Write access enabled: ${s.accessLabel}`;
            accessHtml = `<span class="badge ${accessCls} d-inline-flex align-items-center gap-1 fw-semibold" style="${sizeStyle}" title="${esc(accessTitle)}"><i class="bi ${accessIcon}"></i><span>${esc(s.accessLabel)}</span></span>`;
        }

        return `<span class="badge ${methodCls} font-monospace d-inline-flex align-items-center gap-1" style="${sizeStyle}" title="${esc(methodTitle)}"><i class="bi ${methodIcon}"></i><span>${esc(s.methodLabel)}</span></span>${accessHtml}`;
    }

    function renderContextMeta(oltObj) {
        const metaEl = document.getElementById('oltSubnavModeBadges');
        const userReadOnly = isCurrentUserReadOnly();

        if (!metaEl) return;

        if (!oltObj) {
            const total = _cachedOlts.length;
            const online = _cachedOlts.filter(o => String(o.status || '').toUpperCase() === 'ONLINE').length;
            const fleetLabel = total ? `${online}/${total} ONLINE` : 'FLEET CATALOG';
            const rolePill = userReadOnly
                ? '<span class="orbi-ctx-pill lock-ro" title="Operator role is Read-Only"><i class="bi bi-lock-fill"></i><span>Role Read-Only</span></span>'
                : '<span class="orbi-ctx-pill proto" title="Select an OLT to inspect RW/SSH capabilities"><i class="bi bi-layers"></i><span>Fleet Scope</span></span>';
            metaEl.innerHTML = `
                <span class="orbi-ctx-pill status-fleet"><span class="orbi-ctx-dot"></span><span>${esc(fleetLabel)}</span></span>
                ${rolePill}
            `;
            return;
        }

        const s = getMonitoringSummary(oltObj);
        const stRaw = String(oltObj.status || 'UNKNOWN').toUpperCase();
        const stCls = stRaw === 'ONLINE' ? 'status-online' : (stRaw === 'DEGRADED' || stRaw === 'MAINTENANCE' ? 'status-degraded' : 'status-offline');
        const lat = oltObj.last_response_time_ms != null && isFinite(Number(oltObj.last_response_time_ms))
            ? ` · ${Math.round(Number(oltObj.last_response_time_ms))} ms`
            : '';

        const lockRo = s.isReadOnly || userReadOnly;
        const lockLabel = userReadOnly ? 'Role Read-Only' : (s.isReadOnly ? 'Read-Only' : s.accessLabel);
        const lockTitle = userReadOnly
            ? 'Your operator account is Read-Only — ONU writes are disabled'
            : (s.isReadOnly ? 'Device write privilege is disabled — Read-Only mode' : `Write capability unlocked (${s.accessLabel})`);

        metaEl.innerHTML = `
            <span class="orbi-ctx-pill ${stCls}" title="Reachability state"><span class="orbi-ctx-dot"></span><span>${esc(stRaw)}${esc(lat)}</span></span>
            <span class="orbi-ctx-pill proto" title="Polling protocol"><i class="bi ${s.isIcmpOnly ? 'bi-broadcast' : 'bi-activity'}"></i><span>${esc(s.methodLabel)}</span></span>
            <span class="orbi-ctx-pill ${lockRo ? 'lock-ro' : 'lock-rw'}" title="${esc(lockTitle)}"><i class="bi ${lockRo ? 'bi-lock-fill' : 'bi-shield-check'}"></i><span>${esc(lockLabel)}</span></span>
        `;
    }

    function updateWriteControls(oltObj) {
        const host = document.querySelector('.orbi-olt-subnav');
        if (!host) return;
        const s = getMonitoringSummary(oltObj);
        const userReadOnly = isCurrentUserReadOnly();
        const isLocked = Boolean((oltObj && s.isReadOnly) || userReadOnly);

        const writeTab = host.querySelector('[data-olt-tab="write"]');
        if (writeTab) {
            let lockIcon = writeTab.querySelector('.orbi-write-lock-badge');
            if (isLocked) {
                if (!lockIcon) {
                    lockIcon = document.createElement('span');
                    lockIcon.className = 'orbi-write-lock-badge badge bg-secondary-subtle text-secondary border ms-1';
                    lockIcon.style.cssText = 'font-size:0.58rem;padding:1px 4px;';
                    lockIcon.textContent = 'RO';
                    writeTab.appendChild(lockIcon);
                }
                writeTab.title = userReadOnly
                    ? 'Your operator role is Read-Only — remote ONU configuration changes are disabled'
                    : 'This OLT is in Read-Only mode — write controls are locked until RW/SSH is enabled';
            } else if (lockIcon) {
                lockIcon.remove();
                writeTab.removeAttribute('title');
            }
        }

        const writeBtn = document.getElementById('oltCtxWriteBtn');
        if (writeBtn) {
            const idVal = (oltObj && oltObj.id) ? String(oltObj.id) : getRequestedOltId();
            writeBtn.setAttribute('href', buildTabUrl('onu-operations.html', idVal));
            writeBtn.classList.toggle('orbi-ctx-btn-ro', isLocked);
            writeBtn.classList.toggle('orbi-ctx-btn-primary', !isLocked);
            writeBtn.innerHTML = isLocked
                ? '<i class="bi bi-lock-fill"></i><span>Write Locked (RO)</span>'
                : '<i class="bi bi-sliders"></i><span>Provision / Write</span>';
            writeBtn.title = isLocked
                ? 'Read-Only mode — open Write Center in inspect/read-only view'
                : 'Open ONU Write Center for active OLT';
        }
    }

    function updateActiveOltContext(oltObj) {
        _activeOltObj = oltObj || null;
        const host = document.getElementById('oltSubnavMount') || document.querySelector('.orbi-olt-subnav');
        if (host) {
            host.style.display = _activeOltObj ? '' : 'none';
        }
        if (oltObj && oltObj.id) {
            syncCtxSelect(String(oltObj.id));
        } else {
            syncCtxSelect('');
        }
        renderContextMeta(oltObj);
        updateWriteControls(oltObj);
    }

    function populateCtxDeviceSelect(olts, activeId, includeAllOption) {
        const ctxSel = document.getElementById('oltCtxDeviceSelect');
        if (!ctxSel) return;
        const list = Array.isArray(olts) ? olts : [];
        const optAll = includeAllOption
            ? `<option value="">All OLTs (${list.length} Fleet)</option>`
            : '';
        ctxSel.innerHTML = optAll + (list.length
            ? list.map((o) => {
                const st = String(o.status || 'UNKNOWN').toUpperCase();
                return `<option value="${esc(o.id)}">${esc(o.name)} (${esc(o.ip_address)}) [${esc(st)}]</option>`;
            }).join('')
            : '<option value="">No OLTs configured</option>');

        const targetVal = activeId ? String(activeId) : (includeAllOption ? '' : (list[0] ? String(list[0].id) : ''));
        if (targetVal && Array.from(ctxSel.options).some(o => o.value === targetVal)) {
            ctxSel.value = targetVal;
        } else if (includeAllOption) {
            ctxSel.value = '';
        }
    }

    async function handleCtxSelectChange(nextId) {
        if (_standaloneSelectEl && _standaloneOnSelect) {
            _standaloneSelectEl.value = nextId;
            _standaloneSelectEl.dispatchEvent(new Event('change'));
            return;
        }
        if (typeof global.selectOlt === 'function' && typeof global.showOltFleetView === 'function') {
            if (!nextId) {
                global.showOltFleetView(true);
            } else {
                await global.selectOlt(nextId, true);
            }
            return;
        }
        setActiveOltId(nextId);
        const obj = _cachedOlts.find((x) => String(x.id) === String(nextId)) || null;
        updateActiveOltContext(obj);
    }

    async function handleCtxPollClick(btn) {
        const origHtml = btn.innerHTML;
        const activeId = (_activeOltObj && _activeOltObj.id) ? String(_activeOltObj.id) : getRequestedOltId();

        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm" style="width:12px;height:12px;"></span><span>Polling...</span>';
        try {
            if (!activeId && typeof global.triggerFleetPoll === 'function') {
                await global.triggerFleetPoll();
            } else if (activeId) {
                const res = await fetch(`/api/network/olts/${encodeURIComponent(activeId)}/poll?sync=true`, {
                    method: 'POST',
                    headers: authHeaders(),
                    credentials: 'include'
                });
                const data = await res.json().catch(() => ({}));
                if (res.ok) {
                    if (global.Toast && typeof global.Toast.success === 'function') {
                        global.Toast.success(`Polled ${(_activeOltObj && _activeOltObj.name) || 'OLT #' + activeId}`);
                    }
                    if (typeof global.refreshCurrentOLT === 'function') await global.refreshCurrentOLT();
                    else if (typeof global.refreshCurrentMode === 'function') await global.refreshCurrentMode();
                    else if (_standaloneOnSelect && _activeOltObj) await _standaloneOnSelect(activeId, _activeOltObj, _cachedOlts);
                } else if (global.Toast && typeof global.Toast.error === 'function') {
                    global.Toast.error(data.error || 'Live poll failed');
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

    async function ensureOltsLoaded(activeKey) {
        if (_cachedOlts.length) {
            const curId = activeKey === 'fleet' ? getRequestedOltId() : getRequestedOltId();
            populateCtxDeviceSelect(_cachedOlts, curId, activeKey === 'fleet');
            const obj = curId ? (_cachedOlts.find(o => String(o.id) === String(curId)) || null) : null;
            updateActiveOltContext(obj);
            return;
        }
        try {
            const olts = await loadOltList();
            _cachedOlts = olts;
            const curId = getRequestedOltId();
            populateCtxDeviceSelect(olts, curId, activeKey === 'fleet');
            const obj = curId ? (olts.find(o => String(o.id) === String(curId)) || null) : null;
            updateActiveOltContext(obj);
        } catch (_) {
            renderContextMeta(null);
        }
    }

    function render(containerOrId, activeKey, oltId) {
        const host = typeof containerOrId === 'string'
            ? document.getElementById(containerOrId)
            : containerOrId;
        if (!host) return;
        const idVal = oltId !== undefined ? oltId : getExplicitUrlOltId();
        host.className = 'orbi-ctx-subnav orbi-olt-subnav';
        host.setAttribute('aria-label', 'OLT Workspace Navigation');
        host.style.display = idVal ? '' : 'none';
        const isFleetPage = activeKey === 'fleet';

        host.innerHTML = `
            <div class="orbi-ctx-tier-top">
                <div class="orbi-ctx-crumb">
                    <button type="button" class="orbi-ctx-allapps" data-ctx-allapps="1" title="Open All Apps Launcher (Alt+A)">
                        <i class="bi bi-grid-3x3-gap-fill"></i><span>All Apps</span>
                    </button>
                    <i class="bi bi-chevron-right orbi-ctx-sep" aria-hidden="true"></i>
                    <a href="olt-details.html" class="orbi-ctx-category" data-ctx-fleet="1" title="OLT Management Fleet">
                        <i class="bi bi-hdd-network"></i><span>OLT Management</span>
                    </a>
                    <i class="bi bi-chevron-right orbi-ctx-sep" aria-hidden="true"></i>
                    <div class="orbi-ctx-device-wrap">
                        <select id="oltCtxDeviceSelect" class="form-select form-select-sm orbi-ctx-device-select" aria-label="Switch Active OLT">
                            <option value="">${isFleetPage ? 'All OLTs (Fleet)' : 'Loading OLTs...'}</option>
                        </select>
                    </div>
                </div>
                <div class="orbi-ctx-meta" id="oltSubnavModeBadges">
                    <span class="orbi-ctx-pill status-fleet"><span class="orbi-ctx-dot"></span><span>Loading context...</span></span>
                </div>
            </div>
            <div class="orbi-ctx-tier-rail">
                <div class="orbi-ctx-tabs orbi-subnav-tabs">
                    ${OLT_TABS.map((t) => `
                        <a href="${esc(buildTabUrl(t.href, idVal))}" data-olt-tab="${esc(t.key)}" data-base-href="${esc(t.href)}" class="orbi-ctx-tab${t.key === activeKey ? ' active' : ''}">
                            <i class="bi ${esc(t.icon)}"></i>
                            <span>${esc(t.label)}</span>
                        </a>
                    `).join('')}
                </div>
                <div class="orbi-ctx-actions orbi-subnav-meta">
                    <button type="button" class="orbi-ctx-btn" id="oltCtxPollBtn" title="Run live SNMP poll on active OLT or fleet">
                        <i class="bi bi-arrow-repeat"></i><span>Poll Now</span>
                    </button>
                    <a href="${esc(buildTabUrl('onu-operations.html', idVal))}" class="orbi-ctx-btn orbi-ctx-btn-primary" id="oltCtxWriteBtn" title="Open ONU Write Center">
                        <i class="bi bi-sliders"></i><span>Provision / Write</span>
                    </a>
                    <a href="/portals/docs/index.html?doc=ftth-olt-onu-operations" target="_blank" rel="noopener" class="orbi-ctx-btn orbi-subnav-doc-link" title="OLT Walk & MIB Guide">
                        <i class="bi bi-book"></i><span class="d-none d-xl-inline">Guide</span>
                    </a>
                </div>
            </div>
        `;

        host.querySelector('[data-ctx-allapps="1"]')?.addEventListener('click', () => {
            const launcherBtn = document.getElementById('orbiAppLauncherBtn');
            if (launcherBtn) launcherBtn.click();
        });

        host.querySelector('[data-ctx-fleet="1"]')?.addEventListener('click', (ev) => {
            if (typeof global.showOltFleetView === 'function' && (global.location.pathname || '').toLowerCase().includes('olt-details')) {
                ev.preventDefault();
                global.showOltFleetView(true);
            }
        });

        document.getElementById('oltCtxDeviceSelect')?.addEventListener('change', (ev) => {
            handleCtxSelectChange(ev.target.value);
        });

        const pollBtn = document.getElementById('oltCtxPollBtn');
        if (pollBtn) {
            pollBtn.addEventListener('click', () => handleCtxPollClick(pollBtn));
        }

        // Populate breadcrumb device selector asynchronously
        if (!_standaloneSelectEl) {
            ensureOltsLoaded(activeKey);
        }
        updateWriteControls(_activeOltObj);
    }

    async function loadOltList() {
        const res = await fetch('/api/network/olts', {
            headers: authHeaders(),
            credentials: 'include'
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        return data.items || data.data || data.olts || (Array.isArray(data) ? data : []);
    }

    function renderRequireOltGate(olts, el) {
        const mainContent = document.querySelector('main.content');
        if (!mainContent) return;
        Array.from(mainContent.children).forEach((child) => {
            if (child.id !== 'oltSubnavMount' && child.id !== 'orbiRequireOltGate') {
                child.style.display = 'none';
            }
        });
        updateActiveOltContext(null);
        if (el) {
            el.innerHTML = '<option value="">Select an OLT first...</option>';
            el.disabled = true;
        }
        let gate = document.getElementById('orbiRequireOltGate');
        if (!gate) {
            gate = document.createElement('div');
            gate.id = 'orbiRequireOltGate';
            mainContent.appendChild(gate);
        }
        gate.style.display = '';
        const list = Array.isArray(olts) ? olts : [];
        const optsHtml = list.length
            ? list.map((o) => `<option value="${esc(o.id)}">${esc(o.name)} (${esc(o.ip_address)}) [${esc(String(o.status || 'UNKNOWN').toUpperCase())}]</option>`).join('')
            : '<option value="">No OLT devices configured</option>';

        gate.innerHTML = `
            <div class="card border-0 shadow-sm mx-auto my-4" style="max-width:580px;">
                <div class="card-body p-4 text-center">
                    <div class="d-inline-flex align-items-center justify-content-center rounded-circle mb-3" style="width:52px;height:52px;background:var(--orbi-violet-soft,#f3eeff);color:var(--orbi-violet,#7c3aed);font-size:1.35rem;">
                        <i class="bi bi-hdd-network"></i>
                    </div>
                    <h5 class="fw-bold mb-1">Open a Specific OLT First</h5>
                    <p class="text-muted small mb-3">
                        This workspace is strictly scoped to an individual OLT. Select an OLT device below or open one from OLT Management to view telemetry, ONUs, alarms, or tools.
                    </p>
                    ${list.length ? `
                        <div class="d-flex flex-wrap gap-2 justify-content-center mb-3">
                            <select id="orbiGateOltSelect" class="form-select form-select-sm" style="max-width:340px;">${optsHtml}</select>
                            <button type="button" id="orbiGateOpenOltBtn" class="btn btn-sm btn-primary fw-semibold px-3">
                                <i class="bi bi-box-arrow-in-right me-1"></i>Open Selected OLT
                            </button>
                        </div>
                    ` : ''}
                    <a href="olt-details.html" class="btn btn-sm btn-outline-secondary">
                        <i class="bi bi-grid me-1"></i>Go to OLT Management (All OLTs)
                    </a>
                </div>
            </div>
        `;
        const openBtn = document.getElementById('orbiGateOpenOltBtn');
        const gateSel = document.getElementById('orbiGateOltSelect');
        if (openBtn && gateSel) {
            openBtn.addEventListener('click', () => {
                const chosen = gateSel.value;
                if (!chosen) return;
                setActiveOltId(chosen);
                try {
                    const u = new URL(global.location.href);
                    u.searchParams.set('id', chosen);
                    global.location.href = u.pathname + u.search + u.hash;
                } catch (_) {
                    global.location.href = `${global.location.pathname}?id=${encodeURIComponent(chosen)}`;
                }
            });
        }
    }

    async function initStandaloneOltSelector(selectEl, onSelect) {
        const el = typeof selectEl === 'string' ? document.getElementById(selectEl) : selectEl;
        _standaloneSelectEl = el || null;
        _standaloneOnSelect = onSelect || null;

        let olts = [];
        try {
            olts = await loadOltList();
            _cachedOlts = olts;
        } catch (err) {
            if (el) el.innerHTML = `<option value="">Error loading OLTs (${esc(err.message)})</option>`;
            populateCtxDeviceSelect([], '', false);
            updateActiveOltContext(null);
            return { olts: [], activeId: '' };
        }
        if (!olts.length) {
            if (el) el.innerHTML = '<option value="">No OLT devices configured — add an OLT first</option>';
            populateCtxDeviceSelect([], '', false);
            renderRequireOltGate([], el);
            return { olts: [], activeId: '', gated: true };
        }

        const requested = getExplicitUrlOltId();
        const match = requested && olts.find((o) => String(o.id) === String(requested));
        if (!match) {
            populateCtxDeviceSelect(olts, '', false);
            renderRequireOltGate(olts, el);
            return { olts, activeId: '', gated: true };
        }
        const activeId = String(match.id);
        setActiveOltId(activeId);

        populateCtxDeviceSelect(olts, activeId, false);

        if (el) {
            el.innerHTML = olts.map((o) => {
                const st = String(o.status || 'UNKNOWN').toUpperCase();
                return `<option value="${esc(o.id)}">${esc(o.name)} (${esc(o.ip_address)}) — ${esc(o.vendor || 'OLT')} [${esc(st)}]</option>`;
            }).join('');
            el.value = activeId;
            el.onchange = async () => {
                const nextId = el.value;
                setActiveOltId(nextId);
                try {
                    const u = new URL(global.location.href);
                    u.searchParams.set('id', nextId);
                    global.history.replaceState({}, '', u.pathname + u.search + u.hash);
                } catch (_) { }
                const obj = olts.find((x) => String(x.id) === String(nextId)) || null;
                updateActiveOltContext(obj);
                if (typeof onSelect === 'function') await onSelect(nextId, obj, olts);
            };
        }

        const activeObj = olts.find((x) => String(x.id) === activeId) || olts[0];
        updateActiveOltContext(activeObj);
        if (typeof onSelect === 'function') await onSelect(activeId, activeObj, olts);
        return { olts, activeId };
    }

    function formatBytes(bytes) {
        const n = Number(bytes || 0);
        if (!isFinite(n) || n <= 0) return '0 B';
        const units = ['B', 'KB', 'MB', 'GB', 'TB'];
        const i = Math.min(units.length - 1, Math.floor(Math.log(n) / Math.log(1024)));
        return `${(n / Math.pow(1024, i)).toFixed(i === 0 ? 0 : 2)} ${units[i]}`;
    }

    function formatRateMbps(mbps) {
        const v = Number(mbps || 0);
        if (!isFinite(v) || v <= 0) return '0 Kbps';
        if (v >= 1000) return `${(v / 1000).toFixed(2)} Gbps`;
        if (v >= 1) return `${v.toFixed(2)} Mbps`;
        return `${Math.round(v * 1000)} Kbps`;
    }

    function formatDateTime(iso) {
        if (!iso) return '--';
        try {
            const d = new Date(iso);
            if (isNaN(d.getTime())) return String(iso);
            return d.toLocaleString(undefined, { month: 'short', day: '2-digit', hour: '2-digit', minute: '2-digit' });
        } catch (_) { return String(iso); }
    }

    function fmtDuration(sec) {
        const s = Math.max(0, parseInt(sec || 0, 10));
        if (!s) return '0s';
        const d = Math.floor(s / 86400);
        const h = Math.floor((s % 86400) / 3600);
        const m = Math.floor((s % 3600) / 60);
        if (d > 0) return `${d}d ${h}h`;
        if (h > 0) return `${h}h ${m}m`;
        if (m > 0) return `${m}m ${s % 60}s`;
        return `${s}s`;
    }

    global.OrbiOltSubnav = {
        render,
        syncLinks,
        getExplicitUrlOltId,
        getRequestedOltId,
        setActiveOltId,
        initStandaloneOltSelector,
        isCurrentUserReadOnly,
        getMonitoringSummary,
        renderMonitoringBadges,
        updateActiveOltContext,
        authHeaders,
        esc,
        formatBytes,
        formatRateMbps,
        formatDateTime,
        fmtDuration
    };
})(typeof window !== 'undefined' ? window : globalThis);
