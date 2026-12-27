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

    function render(containerOrId, activeKey, oltId) {
        const host = typeof containerOrId === 'string'
            ? document.getElementById(containerOrId)
            : containerOrId;
        if (!host) return;
        const idVal = oltId !== undefined ? oltId : getRequestedOltId();
        host.className = 'orbi-subnav orbi-olt-subnav';
        host.setAttribute('aria-label', 'OLT Workspace Navigation');
        host.innerHTML = `
            <div class="orbi-subnav-tabs">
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
                if (typeof onSelect === 'function') await onSelect(nextId, obj, olts);
            };
        }

        const activeObj = olts.find((x) => String(x.id) === activeId) || olts[0];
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
        authHeaders,
        esc,
        formatBytes,
        formatRateMbps,
        formatDateTime,
        fmtDuration
    };
})(typeof window !== 'undefined' ? window : globalThis);
