/**
 * OrbiNMS Global Command Palette (Ctrl+K / Alt+K)
 */
(function (global) {
    'use strict';

    const QUICK_ACTIONS = [
        { id: 'act-guided', label: 'Guided Add Device (5-Step Wizard)', desc: 'Add OLT, Switch, Router, Firewall, Server, or UPS with live test', icon: 'bi-magic', badge: 'Wizard' },
        { id: 'act-docs', label: 'Open Documentation Center', desc: 'Full searchable setup guides, ports & vendor CLI recipes', icon: 'bi-book', badge: 'Docs', href: '/portals/docs/index.html', external: true },
        { id: 'act-vault', label: 'Learn About Credential Vault', desc: 'Save reusable encrypted SNMP/SSH profiles', icon: 'bi-safe', badge: 'Help', helpTopic: 'credential_vault' }
    ];

    const NAV_TARGETS = [
        { label: 'NOC Dashboard', href: 'dashboard.html', icon: 'bi-speedometer2', group: 'Overview' },
        { label: 'Active Alerts & Mass LOS', href: 'alerts.html', icon: 'bi-bell', group: 'Overview' },
        { label: 'Downtime & Logs', href: 'downtime.html', icon: 'bi-exclamation-triangle', group: 'Overview' },
        { label: 'OLT Management', href: 'olt-details.html', icon: 'bi-hdd-network', group: 'Infrastructure' },
        { label: 'ONU Operations', href: 'onu-operations.html', icon: 'bi-sliders', group: 'Infrastructure' },
        { label: 'Managed Switches', href: 'switches.html', icon: 'bi-hdd-stack', group: 'Infrastructure' },
        { label: 'Multi-Vendor Routers', href: 'routers.html', icon: 'bi-signpost-split', group: 'Infrastructure' },
        { label: 'MikroTik CCR', href: 'mikrotik-ccr.html', icon: 'bi-router', group: 'Infrastructure' },
        { label: 'Firewalls & VPN', href: 'firewalls.html', icon: 'bi-shield-check', group: 'Infrastructure' },
        { label: 'Wireless & PtP Radios', href: 'wireless.html', icon: 'bi-wifi', group: 'Infrastructure' },
        { label: 'Infrastructure Servers', href: 'servers.html', icon: 'bi-server', group: 'Infrastructure' },
        { label: 'Power, UPS & PDUs', href: 'power-ups.html', icon: 'bi-lightning-charge', group: 'Infrastructure' },
        { label: 'Auto-Discovery & Subnet Scans', href: 'auto-discovery.html', icon: 'bi-radar', group: 'Tools' },
        { label: 'IPAM & Subnets', href: 'ip-management.html', icon: 'bi-diagram-3', group: 'Tools' },
        { label: 'GIS & Fiber Map', href: 'gis-map.html', icon: 'bi-geo-alt', group: 'Tools' },
        { label: 'Admin & Settings Hub', href: 'admin-hub.html', icon: 'bi-sliders2-vertical', group: 'System' }
    ];

    function esc(v) {
        return String(v == null ? '' : v)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    }

    function ensurePaletteCss() {
        if (!document.getElementById('orbiCmdPaletteCss')) {
            const link = document.createElement('link');
            link.id = 'orbiCmdPaletteCss';
            link.rel = 'stylesheet';
            link.href = '/assets/css/command-palette.css?v=1.0.0';
            document.head.appendChild(link);
        }
    }

    function ensurePaletteModal() {
        ensurePaletteCss();
        if (document.getElementById('orbiCmdPaletteModal')) return;
        const wrap = document.createElement('div');
        wrap.innerHTML = `
            <div class="modal fade" id="orbiCmdPaletteModal" tabindex="-1" aria-hidden="true">
                <div class="modal-dialog modal-dialog-centered modal-lg">
                    <div class="modal-content">
                        <div class="modal-header py-2 px-3">
                            <div class="input-group input-group-sm">
                                <span class="input-group-text border-0 bg-transparent"><i class="bi bi-search text-primary"></i></span>
                                <input type="search" class="form-control border-0 shadow-none" id="orbiCmdPaletteInput" placeholder="Type an action, portal page, vendor name, or question...">
                                <span class="badge bg-secondary-subtle text-secondary align-self-center">ESC</span>
                            </div>
                        </div>
                        <div class="modal-body p-2" id="orbiCmdPaletteResults" style="max-height:430px;overflow-y:auto;"></div>
                    </div>
                </div>
            </div>`;
        document.body.appendChild(wrap.firstElementChild);

        const inp = document.getElementById('orbiCmdPaletteInput');
        let timer = null;
        inp?.addEventListener('input', () => {
            clearTimeout(timer);
            timer = setTimeout(() => renderPalette(inp.value.trim()), 140);
        });
    }

    async function renderPalette(query) {
        const container = document.getElementById('orbiCmdPaletteResults');
        if (!container) return;
        const qLow = (query || '').toLowerCase();

        const actions = QUICK_ACTIONS.filter(a => !qLow || `${a.label} ${a.desc} ${a.badge}`.toLowerCase().includes(qLow));
        const pages = NAV_TARGETS.filter(p => !qLow || `${p.label} ${p.group} ${p.href}`.toLowerCase().includes(qLow));

        let docHits = [];
        let fleetHits = [];
        if (qLow.length >= 2) {
            const headers = {};
            try {
                if (global.auth && global.auth.token && global.auth.token !== 'null' && global.auth.token !== 'undefined') {
                    headers['Authorization'] = `Bearer ${global.auth.token}`;
                }
            } catch (_) { }
            const [docRes, fleetRes] = await Promise.allSettled([
                fetch(`/api/docs/search?q=${encodeURIComponent(query)}&limit=5`).then(r => r.ok ? r.json() : null),
                fetch(`/api/network/global-search?q=${encodeURIComponent(query)}`, { credentials: 'include', headers }).then(r => r.ok ? r.json() : null)
            ]);
            if (docRes.status === 'fulfilled' && docRes.value) docHits = docRes.value.results || [];
            if (fleetRes.status === 'fulfilled' && fleetRes.value) fleetHits = (fleetRes.value.results || []).slice(0, 6);
        }

        const chunks = [];
        if (fleetHits.length) {
            chunks.push('<div class="px-2 py-1 text-uppercase fw-bold text-muted" style="font-size:0.68rem;">Devices, IPs &amp; Subscribers</div>');
            fleetHits.forEach(f => {
                chunks.push(`
                    <button type="button" class="orbi-palette-row" data-pal-direct-url="${esc(f.url || '#')}">
                        <div class="d-flex align-items-center gap-2 min-w-0">
                            <i class="bi bi-hdd-network text-success"></i>
                            <div class="text-truncate">
                                <div class="fw-semibold">${esc(f.title || '')}</div>
                                <div class="text-muted text-truncate" style="font-size:0.74rem;">${esc(f.subtitle || '')}</div>
                            </div>
                        </div>
                        <span class="badge bg-success-subtle text-success">${esc(f.kind || 'fleet')}</span>
                    </button>`);
            });
        }
        if (actions.length) {
            chunks.push('<div class="px-2 py-1 text-uppercase fw-bold text-muted" style="font-size:0.68rem;">Quick Actions</div>');
            actions.forEach(a => {
                chunks.push(`
                    <button type="button" class="orbi-palette-row" data-pal-act="${esc(a.id)}">
                        <div class="d-flex align-items-center gap-2 min-w-0">
                            <i class="bi ${esc(a.icon)} text-primary"></i>
                            <div class="text-truncate">
                                <div class="fw-semibold">${esc(a.label)}</div>
                                <div class="text-muted text-truncate" style="font-size:0.74rem;">${esc(a.desc)}</div>
                            </div>
                        </div>
                        <span class="badge bg-primary-subtle text-primary">${esc(a.badge)}</span>
                    </button>`);
            });
        }

        if (docHits.length) {
            chunks.push('<div class="px-2 pt-2 pb-1 text-uppercase fw-bold text-muted" style="font-size:0.68rem;">Documentation Guides</div>');
            docHits.forEach(d => {
                chunks.push(`
                    <button type="button" class="orbi-palette-row" data-pal-doc-url="${esc(d.url)}">
                        <div class="d-flex align-items-center gap-2 min-w-0">
                            <i class="bi bi-file-earmark-text text-info"></i>
                            <div class="text-truncate">
                                <div class="fw-semibold">${esc(d.title)}</div>
                                <div class="text-muted text-truncate" style="font-size:0.74rem;">${esc(d.snippet)}</div>
                            </div>
                        </div>
                        <span class="badge bg-info-subtle text-info">${esc(d.category)}</span>
                    </button>`);
            });
        }

        if (pages.length) {
            chunks.push('<div class="px-2 pt-2 pb-1 text-uppercase fw-bold text-muted" style="font-size:0.68rem;">Navigate Workspace</div>');
            pages.slice(0, qLow ? 10 : 6).forEach(p => {
                chunks.push(`
                    <button type="button" class="orbi-palette-row" data-pal-href="${esc(p.href)}">
                        <div class="d-flex align-items-center gap-2">
                            <i class="bi ${esc(p.icon)}"></i>
                            <span class="fw-semibold">${esc(p.label)}</span>
                        </div>
                        <span class="text-muted" style="font-size:0.74rem;">${esc(p.group)}</span>
                    </button>`);
            });
        }

        container.innerHTML = chunks.length
            ? chunks.join('')
            : '<div class="p-4 text-center text-muted small">No matching actions, pages, or documentation guides.</div>';

        container.querySelectorAll('[data-pal-act]').forEach(btn => {
            btn.addEventListener('click', () => {
                const id = btn.getAttribute('data-pal-act');
                closePalette();
                if (id === 'act-guided') {
                    if (typeof global.openOrbiGuidedWizard === 'function') {
                        global.openOrbiGuidedWizard();
                    } else if (global.GuidedDeviceWizard) {
                        global.GuidedDeviceWizard.open();
                    }
                } else if (id === 'act-docs') {
                    window.open('/portals/docs/index.html', '_blank', 'noopener');
                } else if (id === 'act-vault') {
                    if (typeof global.openOrbiDocsDrawer === 'function') {
                        global.openOrbiDocsDrawer('credential_vault');
                    } else if (global.OrbiDocsDrawer) {
                        global.OrbiDocsDrawer.open('credential_vault');
                    }
                }
            });
        });

        container.querySelectorAll('[data-pal-direct-url]').forEach(btn => {
            btn.addEventListener('click', () => {
                const url = btn.getAttribute('data-pal-direct-url');
                closePalette();
                if (!url || url === '#') return;
                if (url.includes('/portals/docs/')) window.open(url, '_blank', 'noopener');
                else window.location.href = url;
            });
        });

        container.querySelectorAll('[data-pal-doc-url]').forEach(btn => {
            btn.addEventListener('click', () => {
                const url = btn.getAttribute('data-pal-doc-url');
                closePalette();
                window.open(url, '_blank', 'noopener');
            });
        });

        container.querySelectorAll('[data-pal-href]').forEach(btn => {
            btn.addEventListener('click', () => {
                const href = btn.getAttribute('data-pal-href');
                closePalette();
                const targetUrl = `/portals/network/${href}`;
                const curFile = (window.location.pathname || '').split('/').pop().toLowerCase();
                if (String(href || '').split('?')[0].toLowerCase() === curFile && !String(href || '').includes('?')) return;
                window.location.href = targetUrl;
            });
        });
    }

    function openPalette() {
        ensurePaletteModal();
        renderPalette('');
        const el = document.getElementById('orbiCmdPaletteModal');
        if (el && typeof global.bootstrap !== 'undefined') {
            global.bootstrap.Modal.getOrCreateInstance(el).show();
            setTimeout(() => document.getElementById('orbiCmdPaletteInput')?.focus(), 140);
        }
    }

    function closePalette() {
        const el = document.getElementById('orbiCmdPaletteModal');
        if (el && typeof global.bootstrap !== 'undefined') {
            global.bootstrap.Modal.getInstance(el)?.hide();
        }
    }

    document.addEventListener('keydown', function (e) {
        const keyLow = (e.key || '').toLowerCase();
        const isTrigger = (e.altKey && keyLow === 'k') || ((e.ctrlKey || e.metaKey) && keyLow === 'k');
        if (isTrigger) {
            e.preventDefault();
            openPalette();
        }
    });

    const quickApi = { open: openPalette, close: closePalette };
    global.OrbiQuickPalette = quickApi;
    if (global.OrbiCommandPalette && typeof global.OrbiCommandPalette === 'object') {
        global.OrbiCommandPalette.openQuick = openPalette;
    } else {
        global.OrbiCommandPalette = quickApi;
    }
})(window);
