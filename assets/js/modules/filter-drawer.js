/**
 * OrbiNMS Reusable Clickable KPIs + Slide-Over Right Filter Drawer
 * Replaces large button toolbars & per-column <th> filter dropdowns.
 */
(function (global) {
    'use strict';

    function esc(v) {
        return String(v == null ? '' : v)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function mount(config) {
        const cfg = config || {};
        const mountEl = typeof cfg.mount === 'string' ? document.querySelector(cfg.mount) : cfg.mount;
        if (!mountEl) return null;

        const state = Object.assign({}, cfg.initialState || {});
        const groups = Array.isArray(cfg.groups) ? cfg.groups : [];
        const kpis = Array.isArray(cfg.kpis) ? cfg.kpis : [];
        const drawerId = cfg.id || ('orbiFilterDrawer_' + Math.random().toString(36).slice(2, 7));

        mountEl.classList.add('orbi-filter-bar');
        mountEl.innerHTML = `
            <button type="button" class="orbi-filter-trigger" data-role="trigger">
                <i class="bi bi-funnel"></i>
                <span>Filters</span>
                <span class="orbi-filter-badge d-none" data-role="badge">0</span>
            </button>
            <div class="orbi-filter-chips" data-role="chips"></div>
        `;

        const triggerBtn = mountEl.querySelector('[data-role="trigger"]');
        const badgeEl = mountEl.querySelector('[data-role="badge"]');
        const chipsEl = mountEl.querySelector('[data-role="chips"]');

        let backdrop = document.getElementById(drawerId);
        if (backdrop) backdrop.remove();
        backdrop = document.createElement('div');
        backdrop.id = drawerId;
        backdrop.className = 'orbi-filter-drawer-backdrop';
        backdrop.innerHTML = `
            <div class="orbi-filter-drawer" role="dialog" aria-modal="true" aria-label="${esc(cfg.title || 'Filter Options')}">
                <div class="orbi-filter-drawer-head">
                    <div class="d-flex align-items-center gap-2">
                        <i class="bi bi-funnel text-primary"></i>
                        <strong class="small">${esc(cfg.title || 'Filters')}</strong>
                    </div>
                    <button type="button" class="btn btn-sm btn-link text-muted p-0" data-role="close" aria-label="Close">
                        <i class="bi bi-x-lg"></i>
                    </button>
                </div>
                <div class="orbi-filter-drawer-body" data-role="body"></div>
                <div class="orbi-filter-drawer-foot">
                    <button type="button" class="btn btn-sm btn-outline-secondary" data-role="reset">Reset All</button>
                    <button type="button" class="btn btn-sm btn-primary px-3" data-role="done">Apply</button>
                </div>
            </div>
        `;
        document.body.appendChild(backdrop);

        const bodyEl = backdrop.querySelector('[data-role="body"]');

        function resolveOptions(g) {
            if (typeof g.getOptions === 'function') return g.getOptions(state) || [];
            return g.options || [];
        }

        function isEmptyVal(v) {
            return v === '' || v === null || v === undefined || v === false || String(v).toUpperCase() === 'ALL';
        }

        function activeEntries() {
            const out = [];
            groups.forEach((g) => {
                const v = state[g.key];
                if (isEmptyVal(v)) return;
                if (g.type === 'toggle') {
                    if (v) out.push({ key: g.key, label: g.chipLabel || g.label, display: g.toggleText || 'Enabled' });
                } else {
                    const opts = resolveOptions(g);
                    const hit = opts.find((o) => String(o.value) === String(v));
                    out.push({ key: g.key, label: g.label, display: hit ? hit.label : String(v) });
                }
            });
            return out;
        }

        function renderDrawerBody() {
            bodyEl.innerHTML = groups.map((g) => {
                if (g.type === 'search') {
                    return `<div>
                        <div class="orbi-filter-group-label">${esc(g.label)}</div>
                        <input type="search" class="form-control form-control-sm" data-drawer-search="${esc(g.key)}" value="${esc(state[g.key] || '')}" placeholder="${esc(g.placeholder || 'Search...')}">
                    </div>`;
                }
                if (g.type === 'toggle') {
                    const act = Boolean(state[g.key]);
                    return `<div>
                        <div class="orbi-filter-group-label">${esc(g.label)}</div>
                        <button type="button" class="orbi-filter-opt-btn${act ? ' is-active' : ''}" data-filter-toggle="${esc(g.key)}">
                            <span>${esc(g.toggleText || g.label)}</span>
                            <i class="bi ${act ? 'bi-check-circle-fill' : 'bi-circle'}"></i>
                        </button>
                    </div>`;
                }
                const opts = resolveOptions(g);
                const cur = state[g.key];
                return `<div>
                    <div class="orbi-filter-group-label">${esc(g.label)}</div>
                    <div class="orbi-filter-option-list">
                        ${opts.map((o) => {
                            const act = isEmptyVal(cur) ? isEmptyVal(o.value) : String(cur) === String(o.value);
                            return `<button type="button" class="orbi-filter-opt-btn${act ? ' is-active' : ''}" data-filter-key="${esc(g.key)}" data-filter-val="${esc(o.value)}">
                                <span>${esc(o.label)}</span>
                                ${act ? '<i class="bi bi-check2"></i>' : ''}
                            </button>`;
                        }).join('')}
                    </div>
                </div>`;
            }).join('');

            bodyEl.querySelectorAll('[data-filter-key]').forEach((btn) => {
                btn.addEventListener('click', () => {
                    const k = btn.getAttribute('data-filter-key');
                    const v = btn.getAttribute('data-filter-val');
                    state[k] = v;
                    syncAndNotify(k);
                });
            });
            bodyEl.querySelectorAll('[data-filter-toggle]').forEach((btn) => {
                btn.addEventListener('click', () => {
                    const k = btn.getAttribute('data-filter-toggle');
                    state[k] = !state[k];
                    syncAndNotify(k);
                });
            });
            bodyEl.querySelectorAll('[data-drawer-search]').forEach((inp) => {
                inp.addEventListener('input', () => {
                    const k = inp.getAttribute('data-drawer-search');
                    state[k] = inp.value;
                    syncUi();
                    if (typeof cfg.onChange === 'function') cfg.onChange(Object.assign({}, state), k);
                });
            });
        }

        function syncKpis() {
            kpis.forEach((k) => {
                const el = typeof k.el === 'string' ? document.querySelector(k.el) : k.el;
                if (!el) return;
                if (!k.bound) {
                    k.bound = true;
                    el.classList.add('orbi-kpi-clickable');
                    if (k.title) el.setAttribute('title', k.title);
                    el.addEventListener('click', () => {
                        if (k.resetAll) {
                            reset(false);
                        } else if (k.toggle) {
                            state[k.key] = !state[k.key];
                            syncAndNotify(k.key);
                        } else {
                            const cur = String(state[k.key] ?? '').toUpperCase();
                            const target = String(k.value ?? '').toUpperCase();
                            state[k.key] = (cur === target) ? (k.defaultValue !== undefined ? k.defaultValue : '') : k.value;
                            syncAndNotify(k.key);
                        }
                    });
                }
                let isAct = false;
                if (!k.resetAll) {
                    if (k.toggle) isAct = Boolean(state[k.key]);
                    else isAct = !isEmptyVal(state[k.key]) && String(state[k.key]).toUpperCase() === String(k.value).toUpperCase();
                } else {
                    isAct = activeEntries().length === 0;
                }
                el.classList.toggle('is-filter-active', isAct);
            });
        }

        function syncUi() {
            const entries = activeEntries();
            if (badgeEl) {
                badgeEl.textContent = String(entries.length);
                badgeEl.classList.toggle('d-none', entries.length === 0);
            }
            if (triggerBtn) triggerBtn.classList.toggle('has-filters', entries.length > 0);
            if (chipsEl) {
                chipsEl.innerHTML = entries.map((e) => `
                    <span class="orbi-filter-chip">
                        <span>${esc(e.label)}: ${esc(e.display)}</span>
                        <button type="button" data-clear-key="${esc(e.key)}" aria-label="Remove filter"><i class="bi bi-x"></i></button>
                    </span>
                `).join('');
                chipsEl.querySelectorAll('[data-clear-key]').forEach((b) => {
                    b.addEventListener('click', () => {
                        const k = b.getAttribute('data-clear-key');
                        const g = groups.find((x) => x.key === k);
                        state[k] = (g && g.defaultValue !== undefined) ? g.defaultValue : ((g && g.type === 'toggle') ? false : '');
                        syncAndNotify(k);
                    });
                });
            }
            syncKpis();
            if (backdrop.classList.contains('is-open')) renderDrawerBody();
        }

        function syncAndNotify(changedKey) {
            syncUi();
            if (typeof cfg.onChange === 'function') cfg.onChange(Object.assign({}, state), changedKey);
        }

        function open() {
            renderDrawerBody();
            backdrop.classList.add('is-open');
        }

        function close() {
            backdrop.classList.remove('is-open');
        }

        function reset(notify = true) {
            groups.forEach((g) => {
                state[g.key] = g.defaultValue !== undefined ? g.defaultValue : (g.type === 'toggle' ? false : '');
            });
            syncUi();
            if (notify && typeof cfg.onChange === 'function') cfg.onChange(Object.assign({}, state), '*');
        }

        triggerBtn.addEventListener('click', open);
        backdrop.querySelector('[data-role="close"]').addEventListener('click', close);
        backdrop.querySelector('[data-role="done"]').addEventListener('click', close);
        backdrop.querySelector('[data-role="reset"]').addEventListener('click', () => reset(true));
        backdrop.addEventListener('click', (e) => { if (e.target === backdrop) close(); });
        document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && backdrop.classList.contains('is-open')) close(); });

        syncUi();

        return {
            state,
            open,
            close,
            reset,
            syncUi,
            set(key, val, notify = false) {
                state[key] = val;
                if (notify) syncAndNotify(key); else syncUi();
            }
        };
    }

    global.OrbiFilterDrawer = { mount };
})(typeof window !== 'undefined' ? window : globalThis);
