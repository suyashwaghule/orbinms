/* ==========================================================================
   OrbiNMS Universal Table Tools
   - Per-column inline filter row inside <thead> (uses <td> so mobile-cards.js
     header parsing is unaffected)
   - Smart filter controls: <select> for categorical columns, <input> with
     substring / MAC-normalized / numeric (<, >, <=, >=, =, a..b) operators
   - Column visibility toggle popover persisted in localStorage
   - Essential default-hidden columns registry for wide OLT & portal tables
   - External dataset filter hook for paginated tables (e.g. onuMainTable)
   - Strict Zero Emojis, Zero External CDNs
   ========================================================================== */
(function (global) {
    'use strict';

    if (global.OrbiTableTools) return;

    const STYLE_TAG_ID = 'orbi-table-tools-dynamic-cols';
    const STORAGE_PREFIX = 'orbi_tbl_cols_v1:';
    const FILTER_OPEN_PREFIX = 'orbi_tbl_fopen_v1:';

    // 0-based column indices hidden by default to keep tables minimal & scannable.
    // Users can reveal any column in 1 click via the "Columns" button.
    // Note: #onuMainTable manages its own column visibility via ONU_TABLE_COLUMNS.
    const DEFAULT_HIDDEN_BY_TBODY = {
        // OLT Management (olt-details.html)
        fleetTableBody: [4, 6],                 // Hide: Vendor/Model, Next Poll
        tablePonSummaryBody: [2, 5, 7],         // Hide: Total ONUs, LOS, TX (dBm)
        macTableBody: [0, 3, 4, 5, 8],          // Hide: #, Vendor, Type, Slot, GEM Port
        sfpTransceiverTbody: [2, 3, 4, 7, 8],   // Hide: Part No, Serial, Wavelength, Voltage, Bias
        uplinkSfpTransceiverTbody: [1, 2, 3, 7, 8], // Hide: Vendor, Serial, Wavelength, Voltage, Bias
        ponPortPerfTbody: [4, 5, 6],            // Hide: Tx Pkts, Rx Pkts, Tx Drops
        uplinkPortPerfTbody: [4, 5],            // Hide: Drops, Collisions
        oltAlarmsTbody: [0, 4, 6],              // Hide: Code, Count, Cleared
        // Auto-Discovery (auto-discovery.html)
        discoveredDevicesBody: [3, 4, 5, 9, 10],
        // ONU Operations legacy fallback
        deepWanTbody: [1, 3, 6, 7],             // Hide: Name, Service, Password, MTU
        wanPreconfigTbody: [5, 6, 7]            // Hide: Password, MTU, Load
    };

    // Fallback defaults keyed by header signature for tables without unique tbody IDs
    const DEFAULT_HIDDEN_BY_HEADERS = [
        {
            match: ['pool name', 'cidr', 'gateway', 'type', 'sub-pools', 'capacity', 'used', 'free', 'usage'],
            hide: [2, 4, 5, 7] // Keep: Pool Name, CIDR, Type, Used, Usage, Actions
        },
        {
            match: ['sub-pool', 'parent pool', 'cidr', 'purpose', 'gateway', 'vlan', 'allocated', 'usage'],
            hide: [1, 3, 4, 8] // Keep: Sub-Pool, CIDR, VLAN, Allocated, Usage, Actions
        },
        {
            match: ['switch', 'ip address', 'vendor / model', 'role', 'ports', 'cpu / temp', 'site', 'status'],
            hide: [2, 3, 5, 8] // Keep: Switch, IP, Ports, Site, Status, Actions
        },
        {
            match: ['port', 'description', 'status', 'speed', 'rx (dbm)', 'tx (dbm)', 'errors', 'rate (rx/tx)'],
            hide: [1, 6, 8] // Keep: Port, Status, Speed, Rx, Tx, Rate, RW Ops
        },
        {
            match: ['circuit id', 'customer', 'provider', 'bandwidth', 'ptp ip', 'route', 'status', 'loss'],
            hide: [2, 4, 5, 8] // Keep: Circuit ID, Customer, Bandwidth, Status, Loss, Actions
        },
        {
            match: ['router', 'ip address', 'model / os', 'role', 'ports', 'site', 'status', 'next poll'],
            hide: [2, 3, 4, 7] // Keep: Router, IP, Site, Status, Actions
        },
        {
            match: ['server', 'ip address', 'role', 'os', 'specs', 'site', 'status', 'next poll'],
            hide: [3, 4, 7] // Keep: Server, IP, Role, Site, Status, Actions
        },
        {
            match: ['id', 'severity', 'description', 'device', 'started', 'resolved', 'duration', 'status'],
            hide: [0, 5] // Keep: Severity, Description, Device, Started, Duration, Status, Actions
        },
        {
            match: ['device name', 'ip address', 'mac address', 'vendor', 'model', 'device type', 'snmp', 'availability'],
            hide: [3, 4, 5, 9, 10] // Keep: [], Device, IP, Type, SNMP, Availability, Actions
        }
    ];

    const CATEGORICAL_HEADER_RE = /\b(status|state|type|severity|vendor|role|mode|pon|vlan|site|protocol|tier|source|channel|event|cause|broadcast|standard|duplex|admin|link|loop|isolation|snmp|availability|method|authorized|2fa|notified|outcome|level|provision)\b/i;
    const SKIP_FILTER_HEADER_RE = /^(\s*|#|actions?|rw ops?|rw control|management controls)$/i;
    const LOCKED_HEADER_RE = /^(\s*|actions?|rw ops?|rw control)$/i;

    const instances = new Map();
    let seqId = 1;
    let openMenu = null;
    let dynamicStyleEl = null;

    function normText(s) {
        return String(s || '').replace(/\s+/g, ' ').trim();
    }

    function compactHex(s) {
        return String(s || '').toLowerCase().replace(/[:\-\.\s]/g, '');
    }

    function parseNum(s) {
        const cleaned = String(s || '').replace(/,/g, '');
        const m = cleaned.match(/-?\d+(?:\.\d+)?/);
        return m ? parseFloat(m[0]) : NaN;
    }

    function ensureDynamicStyleEl() {
        if (dynamicStyleEl && dynamicStyleEl.isConnected) return dynamicStyleEl;
        dynamicStyleEl = document.getElementById(STYLE_TAG_ID);
        if (!dynamicStyleEl) {
            dynamicStyleEl = document.createElement('style');
            dynamicStyleEl.id = STYLE_TAG_ID;
            (document.head || document.documentElement).appendChild(dynamicStyleEl);
        }
        return dynamicStyleEl;
    }

    function rebuildAllColumnStyles() {
        const rules = [];
        instances.forEach((inst) => {
            if (inst.externalCols) return;
            const sel = `table[data-orbi-tbl="${inst.uid}"]`;
            inst.hiddenCols.forEach((colIdx) => {
                const n = colIdx + 1;
                // Hide header th, filter td, and body td (but NEVER single-cell colspan empty/loading rows)
                rules.push(`${sel} > thead > tr > :nth-child(${n}) { display: none !important; }`);
                rules.push(`${sel} > tbody > tr > td:nth-child(${n}):not([colspan]) { display: none !important; }`);
            });
        });
        ensureDynamicStyleEl().textContent = rules.join('\n');
    }

    function getHeaderCells(table) {
        const thead = table.querySelector('thead');
        if (!thead) return [];
        const rows = Array.from(thead.querySelectorAll('tr')).filter((r) => !r.classList.contains('orbi-col-filter-row'));
        if (!rows.length) return [];
        // Use the last header row (most specific column labels)
        return Array.from(rows[rows.length - 1].querySelectorAll('th'));
    }

    function getDefaultHidden(table, headers, tbody) {
        const hidden = new Set();
        headers.forEach((th, idx) => {
            if (th.hasAttribute('data-default-hidden') || th.classList.contains('orbi-col-extra')) {
                hidden.add(idx);
            }
        });
        const tbodyId = tbody && tbody.id;
        if (tbodyId && DEFAULT_HIDDEN_BY_TBODY[tbodyId]) {
            DEFAULT_HIDDEN_BY_TBODY[tbodyId].forEach((i) => {
                if (i < headers.length) hidden.add(i);
            });
            return hidden;
        }
        const tableId = table.id;
        if (tableId && DEFAULT_HIDDEN_BY_TBODY[tableId]) {
            DEFAULT_HIDDEN_BY_TBODY[tableId].forEach((i) => {
                if (i < headers.length) hidden.add(i);
            });
            return hidden;
        }
        const lowHeaders = headers.map((th) => normText(th.textContent).toLowerCase());
        for (const spec of DEFAULT_HIDDEN_BY_HEADERS) {
            const matched = spec.match.every((tok) => lowHeaders.includes(tok));
            if (matched) {
                spec.hide.forEach((i) => {
                    if (i < headers.length) hidden.add(i);
                });
                break;
            }
        }
        return hidden;
    }

    function buildTableKey(table, tbody, headers) {
        const page = (global.location && global.location.pathname || '').toLowerCase().replace(/[^a-z0-9]/g, '_');
        const idPart = table.id || (tbody && tbody.id) || headers.slice(0, 4).map((th) => normText(th.textContent).toLowerCase().replace(/[^a-z0-9]/g, '')).join('_');
        return `${page}:${idPart}`;
    }

    function loadHiddenSet(key, defaultHidden) {
        try {
            const raw = localStorage.getItem(STORAGE_PREFIX + key);
            if (!raw) return new Set(defaultHidden);
            const arr = JSON.parse(raw);
            if (Array.isArray(arr)) return new Set(arr.filter((x) => typeof x === 'number'));
        } catch (_) { }
        return new Set(defaultHidden);
    }

    function saveHiddenSet(key, hiddenSet) {
        try {
            localStorage.setItem(STORAGE_PREFIX + key, JSON.stringify(Array.from(hiddenSet)));
        } catch (_) { }
    }

    function matchesQuery(cellText, query) {
        const q = String(query || '').trim();
        if (!q) return true;
        const text = normText(cellText);
        const lowText = text.toLowerCase();
        const lowQ = q.toLowerCase();

        // Numeric range: e.g. "-28..-22" or "10..100"
        const rangeMatch = q.match(/^\s*(-?\d+(?:\.\d+)?)\s*\.\.\s*(-?\d+(?:\.\d+)?)\s*$/);
        if (rangeMatch) {
            const n = parseNum(text);
            if (isNaN(n)) return false;
            const lo = parseFloat(rangeMatch[1]);
            const hi = parseFloat(rangeMatch[2]);
            return n >= Math.min(lo, hi) && n <= Math.max(lo, hi);
        }

        // Numeric comparison: <, <=, >, >=, =, !=
        const opMatch = q.match(/^\s*(<=|>=|!=|<|>|=)\s*(-?\d+(?:\.\d+)?)\s*$/);
        if (opMatch) {
            const n = parseNum(text);
            if (isNaN(n)) return false;
            const target = parseFloat(opMatch[2]);
            switch (opMatch[1]) {
                case '<': return n < target;
                case '<=': return n <= target;
                case '>': return n > target;
                case '>=': return n >= target;
                case '=': return n === target;
                case '!=': return n !== target;
            }
        }

        if (lowText.includes(lowQ)) return true;

        // Separator-stripped matching for MAC addresses & serial numbers
        const cQ = compactHex(q);
        if (cQ.length >= 3 && compactHex(text).includes(cQ)) return true;

        return false;
    }

    function matchesExactSelect(cellText, selected) {
        if (!selected) return true;
        const text = normText(cellText).toLowerCase();
        const sel = String(selected).toLowerCase();
        return text === sel || text.includes(sel);
    }

    function shouldSkipTable(table) {
        if (!table || table.dataset.orbiTblEnhanced === '1') return true;
        if (table.hasAttribute('data-no-table-tools') || table.classList.contains('no-table-tools')) return true;
        if (table.closest('.orbi-iso-sequence-wrap')) return true;
        const thead = table.querySelector('thead');
        const tbody = table.querySelector('tbody');
        if (!thead || !tbody) return true;
        const headers = getHeaderCells(table);
        if (headers.length < 3) return true;
        // Skip tiny key-value/spec tables inside modals unless explicitly opted in
        if (table.closest('.modal') && !table.hasAttribute('data-enable-table-tools') && headers.length < 4) return true;
        return false;
    }

    function getDataRows(tbody) {
        return Array.from(tbody.querySelectorAll('tr')).filter((tr) => {
            if (tr.classList.contains('orbi-filter-empty-row')) return false;
            const cells = tr.children;
            if (cells.length === 1 && cells[0].hasAttribute('colspan')) return false;
            return cells.length > 1;
        });
    }

    function findHeaderHost(table) {
        const card = table.closest('.card, .overview-panel-card, .optics-hud-card');
        if (!card) return null;
        const header = card.querySelector(':scope > .card-header, :scope > .optics-hud-header');
        return header || null;
    }

    function createControlsBar(inst) {
        const bar = document.createElement('div');
        bar.className = 'orbi-tbl-bar-inline';
        bar.setAttribute('data-orbi-tbl-controls', inst.uid);

        const countEl = document.createElement('span');
        countEl.className = 'orbi-tbl-count';
        countEl.style.display = 'none';
        bar.appendChild(countEl);
        inst.countEl = countEl;

        const filterBtn = document.createElement('button');
        filterBtn.type = 'button';
        filterBtn.className = 'orbi-tbl-btn';
        filterBtn.title = 'Toggle column filters';
        filterBtn.innerHTML = '<i class="bi bi-funnel"></i><span>Filter</span>';
        filterBtn.addEventListener('click', () => toggleFilterRow(inst));
        bar.appendChild(filterBtn);
        inst.filterBtn = filterBtn;

        if (!inst.externalCols) {
            const colWrap = document.createElement('div');
            colWrap.className = 'orbi-col-wrap';

            const colBtn = document.createElement('button');
            colBtn.type = 'button';
            colBtn.className = 'orbi-tbl-btn';
            colBtn.title = 'Show or hide columns';
            colBtn.innerHTML = '<i class="bi bi-layout-three-columns"></i><span>Columns</span>';
            colBtn.addEventListener('click', (e) => {
                e.stopPropagation();
                toggleColumnMenu(inst, colBtn);
            });
            colWrap.appendChild(colBtn);
            bar.appendChild(colWrap);
            inst.colBtn = colBtn;
        }

        const resetBtn = document.createElement('button');
        resetBtn.type = 'button';
        resetBtn.className = 'orbi-tbl-btn orbi-tbl-btn-reset';
        resetBtn.title = 'Clear column filters';
        resetBtn.style.display = 'none';
        resetBtn.innerHTML = '<i class="bi bi-x-lg"></i><span>Reset</span>';
        resetBtn.addEventListener('click', () => clearFilters(inst));
        bar.appendChild(resetBtn);
        inst.resetBtn = resetBtn;

        // Place neatly inside existing card header right side if space allows; otherwise slim bar above table
        const host = findHeaderHost(inst.table);
        if (host && inst.table.id !== 'onuMainTable') {
            const rightGroup = host.querySelector(':scope > .d-flex:last-child, :scope > div:last-child');
            if (rightGroup && rightGroup !== host.firstElementChild) {
                rightGroup.appendChild(bar);
                return;
            }
            const wrapper = document.createElement('div');
            wrapper.className = 'd-flex align-items-center gap-1 flex-wrap';
            wrapper.appendChild(bar);
            host.appendChild(wrapper);
            return;
        }

        if (inst.table.id === 'onuMainTable') {
            // onuMainTable already has its own rich toolbar; tuck Filter/Reset right into the toolbar
            const toolbar = document.querySelector('.onu-fleet-toolbar');
            if (toolbar) {
                const rightCluster = toolbar.querySelector(':scope > div:last-child');
                if (rightCluster) {
                    rightCluster.insertBefore(bar, rightCluster.firstChild);
                    return;
                }
            }
        }

        const outerBar = document.createElement('div');
        outerBar.className = 'orbi-tbl-bar';
        outerBar.appendChild(bar);
        const resp = inst.table.closest('.table-responsive');
        if (resp && resp.parentNode) {
            resp.parentNode.insertBefore(outerBar, resp);
        } else if (inst.table.parentNode) {
            inst.table.parentNode.insertBefore(outerBar, inst.table);
        }
    }

    function toggleFilterRow(inst, forceState) {
        const nextOpen = typeof forceState === 'boolean' ? forceState : inst.table.classList.contains('orbi-filters-collapsed');
        inst.table.classList.toggle('orbi-filters-collapsed', !nextOpen);
        inst.filtersOpen = nextOpen;
        updateControlsUI(inst);
        try {
            localStorage.setItem(FILTER_OPEN_PREFIX + inst.key, nextOpen ? '1' : '0');
        } catch (_) { }
    }

    function updateControlsUI(inst) {
        const activeCount = Object.values(inst.filters).filter((v) => String(v || '').trim() !== '').length;
        if (inst.filterBtn) {
            inst.filterBtn.classList.toggle('is-active', inst.filtersOpen || activeCount > 0);
            inst.filterBtn.innerHTML = activeCount > 0
                ? `<i class="bi bi-funnel-fill"></i><span>Filter</span><span class="orbi-tbl-btn-badge">${activeCount}</span>`
                : `<i class="bi bi-funnel"></i><span>Filter</span>`;
        }
        if (inst.resetBtn) {
            inst.resetBtn.style.display = activeCount > 0 ? 'inline-flex' : 'none';
        }
        if (inst.colBtn && !inst.externalCols) {
            const visibleCount = inst.headers.length - inst.hiddenCols.size;
            const hasHidden = inst.hiddenCols.size > 0;
            inst.colBtn.classList.toggle('is-active', hasHidden);
            inst.colBtn.title = `Columns (${visibleCount}/${inst.headers.length} shown)`;
        }
    }

    function closeColumnMenu() {
        if (openMenu) {
            openMenu.remove();
            openMenu = null;
        }
    }

    function toggleColumnMenu(inst, anchorBtn) {
        if (openMenu && openMenu.dataset.forUid === inst.uid) {
            closeColumnMenu();
            return;
        }
        closeColumnMenu();

        const menu = document.createElement('div');
        menu.className = 'orbi-col-menu is-open';
        menu.dataset.forUid = inst.uid;

        const head = document.createElement('div');
        head.className = 'orbi-col-menu-head';
        head.innerHTML = '<span>Columns</span>';
        const actions = document.createElement('div');
        actions.className = 'orbi-col-menu-actions';

        if (inst.defaultHidden.size > 0) {
            const essBtn = document.createElement('button');
            essBtn.type = 'button';
            essBtn.className = 'orbi-col-menu-link';
            essBtn.textContent = 'Essential';
            essBtn.addEventListener('click', () => {
                inst.hiddenCols = new Set(inst.defaultHidden);
                saveHiddenSet(inst.key, inst.hiddenCols);
                rebuildAllColumnStyles();
                syncMenuCheckboxes(menu, inst);
                updateControlsUI(inst);
            });
            actions.appendChild(essBtn);
        }

        const allBtn = document.createElement('button');
        allBtn.type = 'button';
        allBtn.className = 'orbi-col-menu-link';
        allBtn.textContent = 'All';
        allBtn.addEventListener('click', () => {
            inst.hiddenCols.clear();
            saveHiddenSet(inst.key, inst.hiddenCols);
            rebuildAllColumnStyles();
            syncMenuCheckboxes(menu, inst);
            updateControlsUI(inst);
        });
        actions.appendChild(allBtn);
        head.appendChild(actions);
        menu.appendChild(head);

        inst.headers.forEach((th, idx) => {
            const label = normText(th.textContent) || `Col ${idx + 1}`;
            const locked = LOCKED_HEADER_RE.test(label) || idx === 0;
            const row = document.createElement('label');
            row.className = 'orbi-col-item' + (locked ? ' is-locked' : '');

            const cb = document.createElement('input');
            cb.type = 'checkbox';
            cb.dataset.colIdx = String(idx);
            cb.checked = !inst.hiddenCols.has(idx);
            cb.disabled = locked;
            cb.addEventListener('change', () => {
                if (cb.checked) {
                    inst.hiddenCols.delete(idx);
                } else {
                    inst.hiddenCols.add(idx);
                }
                saveHiddenSet(inst.key, inst.hiddenCols);
                rebuildAllColumnStyles();
                updateControlsUI(inst);
            });

            const span = document.createElement('span');
            span.textContent = label;
            row.appendChild(cb);
            row.appendChild(span);
            menu.appendChild(row);
        });

        menu.addEventListener('click', (e) => e.stopPropagation());
        document.body.appendChild(menu);

        // Position near anchor button within viewport
        const rect = anchorBtn.getBoundingClientRect();
        const menuW = Math.max(210, menu.offsetWidth || 210);
        let left = rect.right - menuW;
        if (left < 8) left = 8;
        if (left + menuW > window.innerWidth - 8) left = window.innerWidth - menuW - 8;
        let top = rect.bottom + 6;
        if (top + 320 > window.innerHeight && rect.top > 240) {
            top = Math.max(8, rect.top - Math.min(320, menu.offsetHeight || 260) - 6);
        }
        menu.style.left = `${left}px`;
        menu.style.top = `${top}px`;

        openMenu = menu;
    }

    function syncMenuCheckboxes(menu, inst) {
        menu.querySelectorAll('input[type="checkbox"][data-col-idx]').forEach((cb) => {
            const idx = parseInt(cb.dataset.colIdx, 10);
            cb.checked = !inst.hiddenCols.has(idx);
        });
    }

    function collectDistinctValues(tbody, colIdx) {
        const vals = new Map();
        const rows = getDataRows(tbody);
        for (const tr of rows) {
            const td = tr.children[colIdx];
            if (!td) continue;
            const raw = normText(td.textContent);
            if (!raw || raw === '-' || raw === '--' || raw === 'N/A') continue;
            const key = raw.toLowerCase();
            if (!vals.has(key)) vals.set(key, raw);
            if (vals.size > 16) return null;
        }
        return Array.from(vals.values()).sort((a, b) => a.localeCompare(b, undefined, { numeric: true, sensitivity: 'base' }));
    }

    function buildFilterRow(inst) {
        const thead = inst.table.querySelector('thead');
        if (!thead) return;
        const old = thead.querySelector('tr.orbi-col-filter-row');
        if (old) old.remove();

        const tr = document.createElement('tr');
        tr.className = 'orbi-col-filter-row';

        inst.filterControls = [];

        inst.headers.forEach((th, idx) => {
            const td = document.createElement('td');
            const label = normText(th.textContent);
            const dataCol = th.getAttribute('data-col');
            if (dataCol) td.setAttribute('data-col', dataCol);

            if (SKIP_FILTER_HEADER_RE.test(label) || th.querySelector('input[type="checkbox"]')) {
                inst.filterControls.push(null);
                tr.appendChild(td);
                return;
            }

            const isCatHeader = CATEGORICAL_HEADER_RE.test(label);
            const curVal = inst.filters[idx] || '';

            if (isCatHeader && !inst.externalFilter && !inst.externalCols) {
                const sel = document.createElement('select');
                sel.className = 'orbi-col-filter-select' + (curVal ? ' is-active' : '');
                sel.setAttribute('aria-label', `Filter ${label}`);
                sel.dataset.colIdx = String(idx);
                populateSelectOptions(sel, collectDistinctValues(inst.tbody, idx) || [], curVal);
                sel.addEventListener('change', () => {
                    inst.filters[idx] = sel.value;
                    sel.classList.toggle('is-active', !!sel.value);
                    applyFilters(inst);
                });
                td.appendChild(sel);
                inst.filterControls.push({ el: sel, type: 'select', idx, label });
            } else {
                const inp = document.createElement('input');
                inp.type = 'search';
                inp.className = 'orbi-col-filter-input' + (curVal ? ' is-active' : '');
                inp.placeholder = isCatHeader ? 'All...' : (/(rx|tx|dbm|temp|volt|bias|loss|latency|usage|cpu|mem|duration|speed)/i.test(label) ? 'e.g. <-25' : 'Filter...');
                inp.value = curVal;
                inp.setAttribute('aria-label', `Filter ${label}`);
                inp.title = `Filter ${label} (supports text, <, >, <=, >=, =, a..b)`;
                inp.dataset.colIdx = String(idx);
                inp.addEventListener('input', () => {
                    inst.filters[idx] = inp.value;
                    inp.classList.toggle('is-active', !!inp.value.trim());
                    applyFilters(inst);
                });
                // Prevent header click/sort bubbling
                inp.addEventListener('click', (e) => e.stopPropagation());
                td.appendChild(inp);
                inst.filterControls.push({ el: inp, type: 'text', idx, label });
            }

            tr.appendChild(td);
        });

        thead.appendChild(tr);
        inst.filterRow = tr;
    }

    function populateSelectOptions(sel, options, selected) {
        const prev = selected != null ? selected : sel.value;
        const optHtml = ['<option value="">All</option>'];
        options.forEach((v) => {
            const safe = v.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
            const selAttr = prev && prev.toLowerCase() === v.toLowerCase() ? ' selected' : '';
            optHtml.push(`<option value="${safe}"${selAttr}>${safe}</option>`);
        });
        if (prev && !options.some((v) => v.toLowerCase() === prev.toLowerCase())) {
            const safe = prev.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
            optHtml.push(`<option value="${safe}" selected>${safe}</option>`);
        }
        sel.innerHTML = optHtml.join('');
    }

    function refreshSelectOptions(inst) {
        if (!inst.filterControls || inst.externalFilter) return;
        inst.filterControls.forEach((ctrl) => {
            if (!ctrl || ctrl.type !== 'select') return;
            const vals = collectDistinctValues(inst.tbody, ctrl.idx);
            if (vals) {
                populateSelectOptions(ctrl.el, vals, inst.filters[ctrl.idx] || '');
            }
        });
    }

    function applyFilters(inst) {
        updateControlsUI(inst);

        // External hook (used by paginated onuMainTable so filtering searches ALL pages)
        if (inst.externalFilter && typeof inst.externalFilter === 'function') {
            const mapped = {};
            Object.keys(inst.filters).forEach((idxStr) => {
                const val = String(inst.filters[idxStr] || '').trim();
                if (!val) return;
                const idx = parseInt(idxStr, 10);
                const th = inst.headers[idx];
                const colKey = (th && th.getAttribute('data-col')) || String(idx);
                mapped[colKey] = val;
            });
            inst.externalFilter(mapped);
            return;
        }

        const rows = getDataRows(inst.tbody);
        const activeFilters = Object.entries(inst.filters).filter(([, v]) => String(v || '').trim() !== '');
        let visibleCount = 0;

        rows.forEach((tr) => {
            let show = true;
            for (const [idxStr, val] of activeFilters) {
                const idx = parseInt(idxStr, 10);
                const td = tr.children[idx];
                const cellText = td ? td.textContent : '';
                const ctrl = inst.filterControls[idx];
                const ok = ctrl && ctrl.type === 'select'
                    ? matchesExactSelect(cellText, val)
                    : matchesQuery(cellText, val);
                if (!ok) {
                    show = false;
                    break;
                }
            }
            tr.classList.toggle('orbi-row-filtered-out', !show);
            if (show) visibleCount++;
        });

        // Empty filter notice row
        const oldEmpty = inst.tbody.querySelector('tr.orbi-filter-empty-row');
        if (activeFilters.length > 0 && rows.length > 0 && visibleCount === 0) {
            if (!oldEmpty) {
                const er = document.createElement('tr');
                er.className = 'orbi-filter-empty-row';
                const td = document.createElement('td');
                td.colSpan = Math.max(1, inst.headers.length);
                td.innerHTML = 'No rows match active column filters.<button type="button">Reset</button>';
                td.querySelector('button').addEventListener('click', () => clearFilters(inst));
                er.appendChild(td);
                inst.tbody.appendChild(er);
            }
        } else if (oldEmpty) {
            oldEmpty.remove();
        }

        if (inst.countEl) {
            if (activeFilters.length > 0 && rows.length > 0) {
                inst.countEl.textContent = `${visibleCount} / ${rows.length}`;
                inst.countEl.classList.add('is-filtered');
                inst.countEl.style.display = 'inline-flex';
            } else {
                inst.countEl.style.display = 'none';
            }
        }
    }

    function clearFilters(inst) {
        inst.filters = {};
        if (inst.filterControls) {
            inst.filterControls.forEach((ctrl) => {
                if (!ctrl) return;
                ctrl.el.value = '';
                ctrl.el.classList.remove('is-active');
            });
        }
        applyFilters(inst);
    }

    function syncOnuHiddenCells(inst) {
        // Keep #onuMainTable filter row cells in sync with olt-details.html's column visibility toggle
        if (!inst.filterRow || inst.table.id !== 'onuMainTable') return;
        inst.headers.forEach((th, idx) => {
            const td = inst.filterRow.children[idx];
            if (!td) return;
            td.classList.toggle('onu-col-hidden', th.classList.contains('onu-col-hidden'));
        });
    }

    function enhanceTable(table) {
        if (shouldSkipTable(table)) return;
        const tbody = table.querySelector('tbody');
        const headers = getHeaderCells(table);
        if (!tbody || headers.length < 3) return;

        const uid = `t${seqId++}`;
        const key = buildTableKey(table, tbody, headers);
        const isOnuMain = table.id === 'onuMainTable';
        const defaultHidden = isOnuMain ? new Set() : getDefaultHidden(table, headers, tbody);
        const hiddenCols = isOnuMain ? new Set() : loadHiddenSet(key, defaultHidden);

        // Open filter row by default on primary tables (>= 5 cols) unless user explicitly closed it
        let savedOpen = null;
        try {
            savedOpen = localStorage.getItem(FILTER_OPEN_PREFIX + key);
        } catch (_) { }
        const filtersOpen = savedOpen !== null ? savedOpen === '1' : headers.length >= 5;

        const inst = {
            uid,
            key,
            table,
            tbody,
            headers,
            defaultHidden,
            hiddenCols,
            externalCols: isOnuMain,
            externalFilter: isOnuMain && typeof global.OrbiOnuColumnFilterHook === 'function' ? global.OrbiOnuColumnFilterHook : null,
            filters: {},
            filterControls: [],
            filterRow: null,
            filtersOpen
        };

        table.dataset.orbiTbl = uid;
        table.dataset.orbiTblEnhanced = '1';
        if (!filtersOpen) {
            table.classList.add('orbi-filters-collapsed');
        }

        instances.set(uid, inst);

        buildFilterRow(inst);
        createControlsBar(inst);
        updateControlsUI(inst);
        rebuildAllColumnStyles();

        if (isOnuMain) {
            syncOnuHiddenCells(inst);
            // Observe th class changes from applyOnuColumnVisibility()
            const thObs = new MutationObserver(() => syncOnuHiddenCells(inst));
            headers.forEach((th) => thObs.observe(th, { attributes: true, attributeFilter: ['class'] }));
        }

        // Keep select options & filters live as AJAX/WebSocket updates tbody
        let debounceTimer = null;
        const obs = new MutationObserver(() => {
            if (debounceTimer) clearTimeout(debounceTimer);
            debounceTimer = setTimeout(() => {
                if (inst.externalFilter) {
                    syncOnuHiddenCells(inst);
                    return;
                }
                refreshSelectOptions(inst);
                const hasActive = Object.values(inst.filters).some((v) => String(v || '').trim() !== '');
                if (hasActive) applyFilters(inst);
            }, 80);
        });
        obs.observe(tbody, { childList: true });
    }

    function scanAll(root) {
        const scope = root && root.querySelectorAll ? root : document;
        scope.querySelectorAll('table').forEach(enhanceTable);
    }

    function bindExternalFilter(tableId, fn) {
        instances.forEach((inst) => {
            if (inst.table.id === tableId) {
                inst.externalFilter = fn;
            }
        });
    }

    function clearExternalFilters(tableId) {
        instances.forEach((inst) => {
            if (inst.table.id === tableId) {
                clearFilters(inst);
            }
        });
    }

    function init() {
        scanAll(document);

        // Close column popover on outside click / Escape
        document.addEventListener('click', () => closeColumnMenu());
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape') closeColumnMenu();
        });

        // Re-scan when Bootstrap tabs/modals reveal new tables
        document.addEventListener('shown.bs.tab', () => setTimeout(() => scanAll(document), 60));
        document.addEventListener('shown.bs.modal', (e) => setTimeout(() => scanAll(e.target || document), 60));

        // Watch for dynamically injected tables
        let scanTimer = null;
        const domObs = new MutationObserver((muts) => {
            let needsScan = false;
            for (const m of muts) {
                for (const n of m.addedNodes) {
                    if (n.nodeType === 1 && (n.tagName === 'TABLE' || (n.querySelector && n.querySelector('table')))) {
                        needsScan = true;
                        break;
                    }
                }
                if (needsScan) break;
            }
            if (needsScan) {
                if (scanTimer) clearTimeout(scanTimer);
                scanTimer = setTimeout(() => scanAll(document), 120);
            }
        });
        if (document.body) {
            domObs.observe(document.body, { childList: true, subtree: true });
        }
    }

    global.OrbiTableTools = {
        init,
        scanAll,
        enhanceTable,
        bindExternalFilter,
        clearExternalFilters,
        matchesQuery,
        version: '1.0.0'
    };

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})(window);
