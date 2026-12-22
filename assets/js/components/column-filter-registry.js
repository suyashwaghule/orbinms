/* ==========================================================================
   OrbiNMS Declarative ColumnFilter Registry
   1. Reads per-module configs from window.ColumnFilterConfigs and attaches
      window.ColumnFilter.attachDomTable() to matching tables on DOMContentLoaded.
   2. Automatically infers domain-typed column filters for any dynamically
      injected or unconfigured data table (e.g. routers.js / category-devices.js
      Table views, modal tables) so EVERY data column has its filter icon.
   3. Watches tab/modal reveals and DOM mutations with debounced re-scanning.
   ========================================================================== */
(function (global) {
    'use strict';

    if (global.ColumnFilterRegistry) return;

    const controllers = new Map();
    const SKIP_COL_RE = /^(\s*|#|actions?|rw ops?|rw control|management controls)$/i;

    function currentPageName() {
        const path = (global.location && global.location.pathname) ? global.location.pathname : '';
        const parts = path.split('/').filter(Boolean);
        return parts.length ? parts[parts.length - 1].toLowerCase() : '';
    }

    function matchesPage(entry, pageName) {
        if (!entry || !entry.page) return true;
        if (Array.isArray(entry.page)) {
            return entry.page.some((p) => String(p).toLowerCase() === pageName);
        }
        return String(entry.page).toLowerCase() === pageName;
    }

    function buildKey(entry, idx) {
        return [entry.tableSelector || '', entry.tbodySelector || '', idx].join('|');
    }

    function inferColumnType(headerText) {
        const h = String(headerText || '').replace(/\s+/g, ' ').trim().toLowerCase();
        if (!h || SKIP_COL_RE.test(h)) return null;
        if (/\b(ip|cidr|gateway|nas address|peer ip|neighbor|router id|ptp ip|client ip|host)\b/.test(h)) return { type: 'ip' };
        if (/\b(mac|serial|oid|sysobjectid)\b/.test(h)) return { type: 'mac' };
        if (/\b(dbm|optics|rx \(dbm\)|tx \(dbm\))\b/.test(h)) return { type: 'optical' };
        if (/\b(bandwidth|speed|tx rate|rx rate|rate \(|traffic|throughput|p95)\b/.test(h)) return { type: 'bandwidth' };
        if (/\b(size|volume|storage|used \/ total)\b/.test(h)) return { type: 'size' };
        if (/\b(sla|loss)\b/.test(h)) return { type: 'percent', presetGroup: h.includes('sla') ? 'sla' : 'loss' };
        if (/\b(cpu|usage|util)\b/.test(h)) return { type: 'percent', presetGroup: h.includes('cpu') ? 'cpu' : 'utilization' };
        if (/\b(temp|temperature)\b/.test(h)) return { type: 'temp' };
        if (/\b(latency)\b/.test(h)) return { type: 'latency' };
        if (/\b(duration|uptime|next poll|repeat interval)\b/.test(h)) return { type: 'duration' };
        if (/\b(http)\b/.test(h)) return { type: 'http' };
        if (/\b(vlan)\b/.test(h)) return { type: 'vlan' };
        if (/\b(2fa|authorized|notified|broadcast|isolation|auto-neg|loop|send)\b/.test(h)) return { type: 'boolean' };
        if (/\b(date|time|timestamp|started|restored|resolved|raised|cleared|created|paired|last active|last seen|last discovered|state change|captured|heartbeat|discovered|start|end)\b/.test(h)) return { type: 'date' };
        if (/\b(count|ports?|onus|los|online|offline|total|capacity|used|free|allocated|sub-pools|errors?|drops?|collisions?|pkts|packets|frame|mtu|port|slot|idx|ifindex|rev|vrid|priority|channel|workers|scans|code|id|remote as|bias|voltage|wavelength|power|down \(m\)|excused \(m\))\b/.test(h)) return { type: 'number' };
        if (/\b(status|state|type|severity|vendor|role|mode|pon|site|protocol|tier|source|channel|event|cause|standard|duplex|admin|oper|link|snmp|availability|method|outcome|level|provisioning|provider|platform|os|family|purpose|model|syntax|access|actor|module|action|operator|operation|trigger|op|security|width|radio|app|trap|backend|tenant|parent pool|sub-pool|pool)\b/.test(h)) return { type: 'enum' };
        return { type: 'text' };
    }

    function autoInferColumns(tableEl) {
        const thead = tableEl.querySelector('thead');
        if (!thead) return [];
        const rows = thead.querySelectorAll('tr');
        if (!rows.length) return [];
        const ths = Array.from(rows[rows.length - 1].querySelectorAll('th'));
        const cols = [];
        ths.forEach((th, idx) => {
            if (th.querySelector('input[type="checkbox"]') && !th.textContent.trim()) return;
            const rawLabel = (th.querySelector('.col-filter-th-label') ? th.querySelector('.col-filter-th-label').textContent : th.textContent) || '';
            const label = rawLabel.replace(/\s+/g, ' ').trim();
            const inferred = inferColumnType(label);
            if (!inferred) return;
            const key = 'auto_' + idx + '_' + label.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
            cols.push({
                key,
                colIndex: idx,
                label,
                type: inferred.type,
                presetGroup: inferred.presetGroup
            });
        });
        return cols;
    }

    function attachConfiguredTables() {
        if (!global.ColumnFilter || typeof global.ColumnFilter.attachDomTable !== 'function') return;
        const pageName = currentPageName();
        const groups = Array.isArray(global.ColumnFilterConfigs) ? global.ColumnFilterConfigs : [];

        // Pass 1: Explicit domain-configured tables
        groups.forEach((group) => {
            const list = (group && Array.isArray(group.tables)) ? group.tables : [];
            list.forEach((entry, idx) => {
                if (!matchesPage(entry, pageName)) return;
                const key = (group.id || 'mod') + ':' + buildKey(entry, idx);
                if (controllers.has(key)) return;

                let tableEl = entry.tableSelector ? document.querySelector(entry.tableSelector) : null;
                let tbodyEl = entry.tbodySelector ? document.querySelector(entry.tbodySelector) : null;
                if (!tableEl && tbodyEl) tableEl = tbodyEl.closest('table');
                if (!tableEl) return;
                if (tableEl.hasAttribute('data-no-column-filter') || tableEl.classList.contains('no-column-filter')) return;

                const ctrl = global.ColumnFilter.attachDomTable({
                    tableEl,
                    tbodyEl,
                    tableSelector: entry.tableSelector,
                    tbodySelector: entry.tbodySelector,
                    chipsContainerId: entry.chipsContainerId,
                    observeHeaders: Boolean(entry.observeHeaders),
                    timeZone: entry.timeZone || 'Asia/Kolkata',
                    columns: entry.columns || []
                });
                if (ctrl) controllers.set(key, ctrl);
            });
        });

        // Pass 2: Catch any unconfigured or dynamically created tables (e.g. routers.js / category-devices.js Table view)
        document.querySelectorAll('table').forEach((tableEl, idx) => {
            if (tableEl._columnFilterCtrl) return;
            if (tableEl.hasAttribute('data-no-column-filter') || tableEl.classList.contains('no-column-filter')) return;
            if (tableEl.closest('.orbi-iso-sequence-wrap')) return;
            if (!tableEl.querySelector('thead') || !tableEl.querySelector('tbody')) return;
            const cols = autoInferColumns(tableEl);
            if (!cols.length) return;
            const ctrl = global.ColumnFilter.attachDomTable({
                tableEl,
                timeZone: 'Asia/Kolkata',
                columns: cols
            });
            if (ctrl) controllers.set('auto:' + idx + ':' + (tableEl.id || Math.random().toString(36).slice(2, 7)), ctrl);
        });
    }

    let scanTimer = null;
    function scheduleScan() {
        if (scanTimer) clearTimeout(scanTimer);
        scanTimer = setTimeout(attachConfiguredTables, 80);
    }

    function init() {
        attachConfiguredTables();
        document.addEventListener('shown.bs.tab', () => setTimeout(attachConfiguredTables, 60));
        document.addEventListener('shown.bs.modal', () => setTimeout(attachConfiguredTables, 60));

        if (document.body && typeof MutationObserver !== 'undefined') {
            const obs = new MutationObserver((muts) => {
                for (let i = 0; i < muts.length; i++) {
                    const added = muts[i].addedNodes;
                    for (let j = 0; j < added.length; j++) {
                        const n = added[j];
                        if (n.nodeType === 1 && (n.tagName === 'TABLE' || (n.querySelector && n.querySelector('table')))) {
                            scheduleScan();
                            return;
                        }
                    }
                }
            });
            obs.observe(document.body, { childList: true, subtree: true });
        }
    }

    global.ColumnFilterRegistry = {
        init,
        scan: attachConfiguredTables,
        inferColumnType,
        getController: (key) => controllers.get(key) || null,
        getAllControllers: () => Array.from(controllers.values())
    };

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})(window);
