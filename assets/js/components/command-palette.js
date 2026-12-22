/**
 * OrbiNMS Global Command Palette (Cmd+K / Ctrl+K)
 * Searches tenant-scoped Devices, ONUs, IP Allocations, and Portal Modules.
 */
(function (global) {
    if (global.OrbiCommandPalette) return;

    const MODAL_ID = 'orbiCommandPaletteOverlay';

    function esc(str) {
        return String(str ?? '').replace(/[&<>"']/g, s => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[s]));
    }

    const Palette = {
        isOpen: false,
        activeIdx: 0,
        items: [],
        timer: null,

        ensureDom() {
            if (document.getElementById(MODAL_ID)) return;
            const style = document.createElement('style');
            style.textContent = `
                #${MODAL_ID} { position: fixed; inset: 0; background: rgba(15,23,42,0.48); z-index: 9999; display: none; align-items: flex-start; justify-content: center; padding-top: 10vh; backdrop-filter: blur(6px); }
                #${MODAL_ID}.open { display: flex; }
                .orbi-cmd-box { width: min(640px, 92vw); background: var(--orbi-card, var(--bg-primary, #fff)); color: var(--orbi-ink, var(--text-primary, #111827)); border-radius: 16px; border: 1px solid var(--orbi-border-strong, var(--border-color, #d7cff0)); box-shadow: 0 24px 64px rgba(76,29,149,0.22); overflow: hidden; }
                .orbi-cmd-input-wrap { display: flex; align-items: center; gap: 10px; padding: 14px 16px; border-bottom: 1px solid var(--orbi-border, var(--border-color, #eae6f7)); }
                .orbi-cmd-input-wrap > i { color: var(--orbi-violet, #7c3aed); font-size: 1rem; }
                .orbi-cmd-input { flex: 1; border: none; outline: none; background: transparent; color: inherit; font-size: 0.92rem; }
                .orbi-cmd-list { max-height: 380px; overflow-y: auto; padding: 6px; }
                .orbi-cmd-item { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 9px 12px; border-radius: 10px; cursor: pointer; text-decoration: none; color: inherit; border: 1px solid transparent; transition: background 120ms ease, border-color 120ms ease; }
                .orbi-cmd-item:hover, .orbi-cmd-item.active { background: var(--orbi-violet-soft, #f3eeff); border-color: var(--orbi-violet-border, rgba(124,58,237,0.22)); color: var(--orbi-violet, #7c3aed); }
                .orbi-cmd-badge { font-size: 0.64rem; font-weight: 700; letter-spacing: 0.04em; text-transform: uppercase; padding: 2px 8px; border-radius: 999px; background: var(--orbi-card-alt, #f8f7fd); border: 1px solid var(--orbi-border, #eae6f7); color: var(--orbi-ink-3, #6b7280); flex-shrink: 0; }
                .orbi-cmd-hint { padding: 8px 14px; border-top: 1px solid var(--orbi-border, #eae6f7); font-size: 0.7rem; color: var(--orbi-ink-3, #6b7280); display: flex; justify-content: space-between; background: var(--orbi-card-alt, #f8f7fd); }
            `;
            document.head.appendChild(style);

            const wrap = document.createElement('div');
            wrap.id = MODAL_ID;
            wrap.innerHTML = `
                <div class="orbi-cmd-box" role="dialog" aria-modal="true" aria-label="Global Command Search">
                    <div class="orbi-cmd-input-wrap">
                        <i class="bi bi-search text-primary"></i>
                        <input id="orbiCmdInput" class="orbi-cmd-input" type="text" placeholder="Search devices, IPs, ONU serials, or pages... (Esc to close)" autocomplete="off">
                        <span class="badge bg-secondary-subtle text-secondary small">Cmd/Ctrl + K</span>
                    </div>
                    <div id="orbiCmdList" class="orbi-cmd-list">
                        <div class="text-center text-muted small py-3">Type to search OrbiNMS fleet...</div>
                    </div>
                    <div class="orbi-cmd-hint">
                        <span>Arrow keys to navigate, Enter to open, Esc to close</span>
                        <span>[ toggle sidebar, G then D/O/U/A/M/I/S</span>
                    </div>
                </div>
            `;
            wrap.addEventListener('click', (e) => {
                if (e.target === wrap) this.close();
            });
            document.body.appendChild(wrap);

            const inp = document.getElementById('orbiCmdInput');
            inp.addEventListener('input', () => {
                clearTimeout(this.timer);
                this.timer = setTimeout(() => this.search(inp.value), 160);
            });
            inp.addEventListener('keydown', (e) => {
                if (e.key === 'Escape') { this.close(); return; }
                if (e.key === 'ArrowDown') {
                    e.preventDefault();
                    this.activeIdx = Math.min(this.items.length - 1, this.activeIdx + 1);
                    this.render();
                } else if (e.key === 'ArrowUp') {
                    e.preventDefault();
                    this.activeIdx = Math.max(0, this.activeIdx - 1);
                    this.render();
                } else if (e.key === 'Enter' && this.items[this.activeIdx]) {
                    e.preventDefault();
                    window.location.href = this.items[this.activeIdx].url;
                }
            });
        },

        open() {
            this.ensureDom();
            this.isOpen = true;
            document.getElementById(MODAL_ID).classList.add('open');
            const inp = document.getElementById('orbiCmdInput');
            inp.value = '';
            inp.focus();
            this.search('');
        },

        close() {
            this.isOpen = false;
            const el = document.getElementById(MODAL_ID);
            if (el) el.classList.remove('open');
        },

        async search(q) {
            const allPages = [
                { kind: 'page', title: 'NOC Dashboard', subtitle: 'Overview - Fleet KPIs & alarms', url: '/portals/network/dashboard.html' },
                { kind: 'page', title: 'Active Alerts', subtitle: 'Overview - Critical & warning alarms', url: '/portals/network/alerts.html' },
                { kind: 'page', title: 'Downtime & Logs', subtitle: 'Overview - Outage history & logs', url: '/portals/network/downtime.html' },
                { kind: 'page', title: 'OLT Management', subtitle: 'Access & FTTH - PON & ONU fleet console', url: '/portals/network/olt-details.html' },
                { kind: 'page', title: 'ONU Operations', subtitle: 'Access & FTTH - Subscriber optical & bulk ops', url: '/portals/network/onu-operations.html' },
                { kind: 'page', title: 'Wireless & PtP', subtitle: 'Access & FTTH - Radios & backhaul links', url: '/portals/network/wireless.html' },
                { kind: 'page', title: 'Leased Lines', subtitle: 'Access & FTTH - Enterprise circuits & SLA', url: '/portals/network/leased-lines.html' },
                { kind: 'page', title: 'Switches', subtitle: 'Core & Infra - L2/L3 switch fleet & PoE', url: '/portals/network/switches.html' },
                { kind: 'page', title: 'Routers', subtitle: 'Core & Infra - Core & edge routing', url: '/portals/network/routers.html' },
                { kind: 'page', title: 'MikroTik CCR', subtitle: 'Core & Infra - RouterOS CCR fleet', url: '/portals/network/mikrotik-ccr.html' },
                { kind: 'page', title: 'Firewalls & VPN', subtitle: 'Core & Infra - Security appliances', url: '/portals/network/firewalls.html' },
                { kind: 'page', title: 'Servers', subtitle: 'Core & Infra - Compute & storage hosts', url: '/portals/network/servers.html' },
                { kind: 'page', title: 'Power & UPS', subtitle: 'Core & Infra - UPS, PDU & battery telemetry', url: '/portals/network/power-ups.html' },
                { kind: 'page', title: 'GIS & Fiber Map', subtitle: 'Topology & IP - Fiber routes & junctions', url: '/portals/network/gis-map.html' },
                { kind: 'page', title: 'Auto Discovery', subtitle: 'Topology & IP - Subnet scans & import queue', url: '/portals/network/auto-discovery.html' },
                { kind: 'page', title: 'IPAM & Subnets', subtitle: 'Topology & IP - IP pools & allocations', url: '/portals/network/ip-management.html' },
                { kind: 'page', title: 'External Services', subtitle: 'Platform - Cloud & transit endpoints', url: '/portals/network/services.html' },
                { kind: 'page', title: 'Settings & Ops', subtitle: 'Platform - Unified rules, ops, mobile & admin hub', url: '/portals/network/settings.html' },
                { kind: 'section', title: 'Alert Rules & Delivery Logs', subtitle: 'Settings & Ops - Event triggers & logs', url: '/portals/network/settings.html#alerts' },
                { kind: 'section', title: 'Channels & Gateways', subtitle: 'Settings & Ops - Telegram, WhatsApp & SMTP', url: '/portals/network/settings.html#channels' },
                { kind: 'section', title: 'Thresholds & Maintenance', subtitle: 'Settings & Ops - Alarm limits & RCA', url: '/portals/network/settings.html#thresholds' },
                { kind: 'section', title: 'Vendors & ZTP', subtitle: 'Settings & Ops - Vendor profiles, ONU ZTP & RADIUS', url: '/portals/network/settings.html#vendors' },
                { kind: 'section', title: 'Backups & Logs', subtitle: 'Settings & Ops - SSH config diffs, traps & syslog', url: '/portals/network/settings.html#backups-logs' },
                { kind: 'section', title: 'Ops Tools (MIB & SLA)', subtitle: 'Settings & Ops - MIB RW console, probes & PDF', url: '/portals/network/settings.html#tools' },
                { kind: 'section', title: 'Mobile App Pairing & APK', subtitle: 'Settings & Ops - QR pairing & paired devices', url: '/portals/network/settings.html#mobile' },
                { kind: 'section', title: 'Team & Roles (RBAC)', subtitle: 'Settings & Ops - Operators & permissions', url: '/portals/network/settings.html#team' },
                { kind: 'section', title: 'Integrations & API Keys', subtitle: 'Settings & Ops - SSO, ITSM & API tokens', url: '/portals/network/settings.html#integrations' },
                { kind: 'section', title: 'Audit Logs', subtitle: 'Settings & Ops - Admin & system audit trail', url: '/portals/network/settings.html#audit' },
                { kind: 'section', title: 'General, Brand & DB Backups', subtitle: 'Settings & Ops - Colours, pollers & backups', url: '/portals/network/settings.html#system' }
            ];
            const trimmed = (q || '').trim();
            if (!trimmed) {
                this.items = allPages.slice(0, 12);
                this.activeIdx = 0;
                this.render();
                return;
            }
            const low = trimmed.toLowerCase();
            const matchedPages = allPages.filter(p =>
                p.title.toLowerCase().includes(low) || p.subtitle.toLowerCase().includes(low)
            );
            try {
                const headers = {};
                if (global.auth && global.auth.token) headers['Authorization'] = `Bearer ${global.auth.token}`;
                const resp = await fetch(`/api/network/global-search?q=${encodeURIComponent(trimmed)}`, { credentials: 'include', headers });
                const data = await resp.json().catch(() => ({}));
                const apiItems = Array.isArray(data.results) ? data.results : [];
                const seen = new Set(apiItems.map(i => i.url));
                this.items = [...apiItems, ...matchedPages.filter(p => !seen.has(p.url))];
                this.activeIdx = 0;
                this.render();
            } catch (e) {
                this.items = matchedPages;
                this.activeIdx = 0;
                this.render();
            }
        },

        render() {
            const list = document.getElementById('orbiCmdList');
            if (!this.items.length) {
                list.innerHTML = '<div class="text-center text-muted small py-3">No matching devices, ONUs, IPs, or pages.</div>';
                return;
            }
            list.innerHTML = this.items.map((it, idx) => `
                <a href="${esc(it.url)}" class="orbi-cmd-item ${idx === this.activeIdx ? 'active' : ''}">
                    <div>
                        <div class="fw-semibold small">${esc(it.title)}</div>
                        <div class="text-muted" style="font-size:0.75rem;">${esc(it.subtitle || '')}</div>
                    </div>
                    <span class="orbi-cmd-badge">${esc(it.kind)}</span>
                </a>
            `).join('');
        },

        init() {
            document.addEventListener('keydown', (e) => {
                if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
                    e.preventDefault();
                    if (this.isOpen) this.close();
                    else this.open();
                }
            });
        }
    };

    Palette.init();
    global.OrbiCommandPalette = Palette;
})(typeof window !== 'undefined' ? window : globalThis);
