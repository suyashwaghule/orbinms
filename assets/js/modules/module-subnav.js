/**
 * OrbiNMS Shared Module Secondary Sub-Nav Helper (2-Navbar System)
 * Used across multi-workflow modules:
 *   - ipam      : ip-management.html | ipam-subpools.html | ipam-lookup.html
 *   - discovery : auto-discovery.html | discovery-queue.html | discovery-scanner.html
 *   - gis       : gis-map.html | gis-assets.html | gis-diagnostics.html
 *   - switches  : switches.html | switch-ports.html | switch-macs.html
 */
(function (global) {
    'use strict';

    const MODULES = {
        ipam: {
            label: 'IPAM & Subnets Navigation',
            docHref: '/portals/docs/index.html?doc=auto-discovery-and-gis',
            docLabel: 'IPAM Guide',
            tabs: [
                { key: 'pools', href: 'ip-management.html', icon: 'bi-diagram-3', label: 'IP Pools & CIDRs' },
                { key: 'subpools', href: 'ipam-subpools.html', icon: 'bi-grid-1x2', label: 'Sub-Pools & Allocations' },
                { key: 'lookup', href: 'ipam-lookup.html', icon: 'bi-search', label: 'Subscriber / Host Lookup' }
            ]
        },
        discovery: {
            label: 'Auto Discovery Navigation',
            docHref: '/portals/docs/index.html?doc=auto-discovery-and-gis',
            docLabel: 'Discovery Guide',
            tabs: [
                { key: 'topology', href: 'auto-discovery.html', icon: 'bi-diagram-3', label: 'Topology Graph' },
                { key: 'queue', href: 'discovery-queue.html', icon: 'bi-hdd-stack', label: 'Discovered Queue' },
                { key: 'scanner', href: 'discovery-scanner.html', icon: 'bi-radar', label: 'Scanner & Profiles' }
            ]
        },
        gis: {
            label: 'GIS & Fiber Map Navigation',
            docHref: '/portals/docs/index.html?doc=auto-discovery-and-gis',
            docLabel: 'Fiber GIS Guide',
            tabs: [
                { key: 'map', href: 'gis-map.html', icon: 'bi-map', label: 'Live Fiber Map' },
                { key: 'assets', href: 'gis-assets.html', icon: 'bi-diagram-2', label: 'Splitters & Plant Assets' },
                { key: 'diagnostics', href: 'gis-diagnostics.html', icon: 'bi-scissors', label: 'Break Diagnostics & KML' }
            ]
        },
        switches: {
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
    }

    function syncSwitchLinks(idVal) {
        const id = idVal !== undefined ? idVal : getActiveSwitchId();
        document.querySelectorAll('.orbi-module-subnav[data-module="switches"] [data-subnav-tab]').forEach((a) => {
            const base = a.getAttribute('data-base-href') || a.getAttribute('href').split('?')[0];
            a.setAttribute('href', (id && base !== 'switches.html') ? `${base}?id=${encodeURIComponent(id)}` : base);
        });
    }

    function render(mountOrId, moduleKey, activeKey) {
        const mod = MODULES[moduleKey];
        const host = typeof mountOrId === 'string' ? document.getElementById(mountOrId) : mountOrId;
        if (!mod || !host) return;
        const swId = moduleKey === 'switches' ? getActiveSwitchId() : '';
        host.className = 'orbi-subnav orbi-module-subnav';
        host.setAttribute('data-module', moduleKey);
        host.setAttribute('aria-label', mod.label);
        host.innerHTML = `
            <div class="orbi-subnav-tabs">
                ${mod.tabs.map((t) => {
                    const href = (swId && t.href !== 'switches.html') ? `${t.href}?id=${encodeURIComponent(swId)}` : t.href;
                    return `<a href="${esc(href)}" data-subnav-tab="${esc(t.key)}" data-base-href="${esc(t.href)}" class="orbi-subnav-link${t.key === activeKey ? ' active' : ''}">
                        <i class="bi ${esc(t.icon)}"></i><span>${esc(t.label)}</span>
                    </a>`;
                }).join('')}
            </div>
            <div class="orbi-subnav-meta">
                <a href="${esc(mod.docHref)}" target="_blank" rel="noopener" class="orbi-subnav-doc-link">
                    <i class="bi bi-book"></i><span>${esc(mod.docLabel)}</span>
                </a>
            </div>
        `;
    }

    async function initSwitchSelector(selectEl, onSelect) {
        const el = typeof selectEl === 'string' ? document.getElementById(selectEl) : selectEl;
        let list = [];
        try {
            const res = await fetch('/api/network/switches', { headers: authHeaders(), credentials: 'include' });
            if (!res.ok) throw new Error(`HTTP ${res.status}`);
            const data = await res.json();
            list = Array.isArray(data) ? data : (data.switches || data.items || []);
        } catch (err) {
            if (el) el.innerHTML = `<option value="">Error loading switches (${esc(err.message)})</option>`;
            return { switches: [], activeId: '' };
        }
        if (!list.length) {
            if (el) el.innerHTML = '<option value="">No switches configured</option>';
            return { switches: [], activeId: '' };
        }
        const req = getActiveSwitchId();
        const hit = req && list.find((s) => String(s.id) === String(req));
        const activeId = hit ? String(hit.id) : String(list[0].id);
        setActiveSwitchId(activeId);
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
                if (typeof onSelect === 'function') await onSelect(nextId, obj, list);
            };
        }
        const activeObj = list.find((x) => String(x.id) === activeId) || list[0];
        if (typeof onSelect === 'function') await onSelect(activeId, activeObj, list);
        return { switches: list, activeId };
    }

    global.OrbiModuleSubnav = {
        render,
        esc,
        authHeaders,
        getActiveSwitchId,
        setActiveSwitchId,
        initSwitchSelector
    };
})(typeof window !== 'undefined' ? window : globalThis);
