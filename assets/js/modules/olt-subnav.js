/**
 * OrbiNMS Shared OLT Workspace Sub-Navigation & State Sync
 * Connects the standalone OLT sub-pages:
 *   1. olt-details.html   (OLT Fleet & Overview)
 *   2. olt-onus.html      (ONUs, Autofind & MACs)
 *   3. olt-optics.html    (PON, Optics & Uplinks)
 *   4. onu-operations.html(ONU Write Center)
 *   5. olt-tools.html     (Alarms & OLT Tools)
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

    function getRequestedOltId() {
        try {
            const sp = new URLSearchParams(global.location.search || '');
            const q = sp.get('id') || sp.get('olt_id');
            if (q && /^\d+$/.test(String(q).trim())) {
                setActiveOltId(q.trim());
                return q.trim();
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

    function updateActiveOltContext(oltObj) {
        const host = document.querySelector('.orbi-olt-subnav');
        if (!host) return;
        const s = getMonitoringSummary(oltObj);

        const metaEl = host.querySelector('.orbi-subnav-meta');
        if (metaEl) {
            let pillWrap = metaEl.querySelector('#oltSubnavModeBadges');
            if (!pillWrap) {
                pillWrap = document.createElement('span');
                pillWrap.id = 'oltSubnavModeBadges';
                pillWrap.className = 'd-inline-flex align-items-center gap-1 me-2';
                metaEl.insertBefore(pillWrap, metaEl.firstChild);
            }
            pillWrap.innerHTML = oltObj ? renderMonitoringBadges(oltObj, { compact: false }) : '';
        }

        const userReadOnly = isCurrentUserReadOnly();
        const writeTab = host.querySelector('[data-olt-tab="write"]');
        if (writeTab) {
            let lockIcon = writeTab.querySelector('.orbi-write-lock-badge');
            if ((oltObj && s.isReadOnly) || userReadOnly) {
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
    }

    function render(containerOrId, activeKey, oltId) {
        const host = typeof containerOrId === 'string'
            ? document.getElementById(containerOrId)
            : containerOrId;
        if (!host) return;
        const idVal = oltId !== undefined ? oltId : getRequestedOltId();
        host.className = 'orbi-subnav orbi-olt-subnav';
        host.setAttribute('aria-label', 'OLT Workspace Navigation');
        const backAllHtml = activeKey !== 'fleet'
            ? `<a href="olt-details.html" class="orbi-subnav-link" title="Back to All OLTs Fleet Catalog"><i class="bi bi-grid-3x2-gap"></i><span>All OLTs</span></a>`
            : '';
        host.innerHTML = `
            <div class="orbi-subnav-tabs">
                ${backAllHtml}
                ${OLT_TABS.map((t) => `
                    <a href="${esc(buildTabUrl(t.href, idVal))}" data-olt-tab="${esc(t.key)}" data-base-href="${esc(t.href)}" class="orbi-subnav-link${t.key === activeKey ? ' active' : ''}">
                        <i class="bi ${esc(t.icon)}"></i>
                        <span>${esc(t.label)}</span>
                    </a>
                `).join('')}
            </div>
            <div class="orbi-subnav-meta">
                <a href="/portals/docs/index.html?doc=ftth-olt-onu-operations" target="_blank" rel="noopener" class="orbi-subnav-doc-link">
                    <i class="bi bi-book"></i><span>OLT Walk &amp; MIB Guide</span>
                </a>
            </div>
        `;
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

    async function initStandaloneOltSelector(selectEl, onSelect) {
        const el = typeof selectEl === 'string' ? document.getElementById(selectEl) : selectEl;
        let olts = [];
        try {
            olts = await loadOltList();
        } catch (err) {
            if (el) el.innerHTML = `<option value="">Error loading OLTs (${esc(err.message)})</option>`;
            return { olts: [], activeId: '' };
        }
        if (!olts.length) {
            if (el) el.innerHTML = '<option value="">No OLT devices configured — add an OLT first</option>';
            return { olts: [], activeId: '' };
        }

        const requested = getRequestedOltId();
        const match = requested && olts.find((o) => String(o.id) === String(requested));
        const activeId = match ? String(match.id) : String(olts[0].id);
        setActiveOltId(activeId);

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
