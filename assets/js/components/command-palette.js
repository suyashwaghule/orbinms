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
                #${MODAL_ID} { position: fixed; inset: 0; background: rgba(15,23,42,0.58); z-index: 9999; display: none; align-items: flex-start; justify-content: center; padding-top: 10vh; backdrop-filter: blur(4px); }
                #${MODAL_ID}.open { display: flex; }
                .orbi-cmd-box { width: min(640px, 92vw); background: var(--bg-primary, #fff); color: var(--text-primary, #0f172a); border-radius: 14px; border: 1px solid var(--border-color, #cbd5e1); box-shadow: 0 24px 60px rgba(0,0,0,0.35); overflow: hidden; }
                .orbi-cmd-input-wrap { display: flex; align-items: center; gap: 10px; padding: 14px 16px; border-bottom: 1px solid var(--border-color, #e2e8f0); }
                .orbi-cmd-input { flex: 1; border: none; outline: none; background: transparent; color: inherit; font-size: 15px; }
                .orbi-cmd-list { max-height: 360px; overflow-y: auto; padding: 6px; }
                .orbi-cmd-item { display: flex; justify-content: space-between; align-items: center; padding: 10px 12px; border-radius: 8px; cursor: pointer; text-decoration: none; color: inherit; }
                .orbi-cmd-item:hover, .orbi-cmd-item.active { background: rgba(79,70,229,0.1); }
                .orbi-cmd-badge { font-size: 11px; text-transform: uppercase; padding: 2px 7px; border-radius: 999px; background: rgba(100,116,139,0.14); }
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
            const trimmed = (q || '').trim();
            if (!trimmed) {
                this.items = [
                    { kind: 'page', title: 'NOC Dashboard', subtitle: 'Fleet overview & alarms', url: '/portals/network/dashboard.html' },
                    { kind: 'page', title: 'Operations Workbench', subtitle: 'Vendors, ZTP ONU, Maintenance, Config Diff, Traps & Syslog', url: '/portals/network/workbench.html' },
                    { kind: 'page', title: 'OLT Management', subtitle: 'PON & ONU fleet console', url: '/portals/network/olt-details.html' },
                    { kind: 'page', title: 'IPAM & Subnets', subtitle: 'IP pools & allocations', url: '/portals/network/ip-management.html' },
                    { kind: 'page', title: 'System Settings', subtitle: 'Users, RBAC, Gateways, Backups', url: '/portals/network/settings.html' }
                ];
                this.activeIdx = 0;
                this.render();
                return;
            }
            try {
                const headers = {};
                if (global.auth && global.auth.token) headers['Authorization'] = `Bearer ${global.auth.token}`;
                const resp = await fetch(`/api/network/global-search?q=${encodeURIComponent(trimmed)}`, { credentials: 'include', headers });
                const data = await resp.json().catch(() => ({}));
                this.items = Array.isArray(data.results) ? data.results : [];
                this.activeIdx = 0;
                this.render();
            } catch (e) {
                document.getElementById('orbiCmdList').innerHTML = '<div class="text-danger small p-3">Search failed. Check authentication.</div>';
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
