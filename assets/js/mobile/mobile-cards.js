/* ==========================================================================
   OrbiNMS Mobile Adaptive Card & Bottom-Sheet Controller (Phase M1)
   - Automatically transforms multi-column tables into stacked Obsidian mobile cards (<= 768px)
   - Provides native-feeling Bottom Action Sheets & Skeleton Loading Helpers
   - Zero emojis, zero external CDNs
   ========================================================================== */
(function (global) {
    'use strict';

    function triggerHaptic(kind) {
        try {
            if (global.Capacitor && global.Capacitor.Plugins && global.Capacitor.Plugins.Haptics) {
                global.Capacitor.Plugins.Haptics.impact({ style: kind === 'medium' ? 'MEDIUM' : 'LIGHT' });
            }
        } catch (_) { }
    }

    function enhanceSingleTable(table) {
        if (!table || table.classList.contains('no-mobile-cards') || table.classList.contains('keep-table-scroll')) {
            return;
        }
        // Keep sequence flow and small inline dialog tables in tabular mode
        if (table.closest('.orbi-iso-sequence-wrap') || table.closest('.modal-body')) {
            return;
        }

        const thead = table.querySelector('thead');
        const tbody = table.querySelector('tbody');
        if (!thead || !tbody) return;

        const headers = Array.from(thead.querySelectorAll('tr th')).map(function (th) {
            return (th.textContent || '').replace(/\s+/g, ' ').trim();
        });
        if (headers.length < 3) return;

        table.classList.add('orbi-mobile-card-table');

        const rows = tbody.querySelectorAll('tr');
        rows.forEach(function (tr) {
            const cells = Array.from(tr.children);
            if (cells.length === 1 && cells[0].hasAttribute('colspan')) {
                cells[0].setAttribute('data-cell-role', 'empty');
                return;
            }
            cells.forEach(function (td, idx) {
                if (td.tagName !== 'TD') return;
                const hdr = headers[idx] || '';
                if (hdr) td.setAttribute('data-label', hdr);
                const hdrLow = hdr.toLowerCase();
                if (idx === 0) {
                    td.setAttribute('data-cell-role', 'primary');
                } else if (
                    hdrLow === 'actions' ||
                    hdrLow === 'action' ||
                    (idx === cells.length - 1 && td.querySelector('button, a.btn'))
                ) {
                    td.setAttribute('data-cell-role', 'actions');
                }
            });
        });
    }

    function enhanceAllTables() {
        if (typeof document === 'undefined') return;
        document.querySelectorAll('.table-responsive table.table, main table.table, .content table.table, .content-wrapper table.table').forEach(enhanceSingleTable);
    }

    let observerTimer = null;
    function scheduleEnhance() {
        if (observerTimer) return;
        observerTimer = setTimeout(function () {
            observerTimer = null;
            enhanceAllTables();
        }, 60);
    }

    // Bottom Action Sheet helper for thumb-friendly mobile menus
    const OrbiMobileSheet = {
        _el: null,
        _backdrop: null,
        _escHandler: null,

        close: function () {
            if (this._backdrop) {
                this._backdrop.classList.remove('is-open');
            }
            if (this._el) {
                this._el.classList.remove('is-open');
                const sheetRef = this._el;
                const backRef = this._backdrop;
                setTimeout(function () {
                    if (sheetRef && sheetRef.parentNode) sheetRef.parentNode.removeChild(sheetRef);
                    if (backRef && backRef.parentNode) backRef.parentNode.removeChild(backRef);
                }, 220);
            }
            if (this._escHandler) {
                document.removeEventListener('keydown', this._escHandler);
                this._escHandler = null;
            }
            this._el = null;
            this._backdrop = null;
        },

        open: function (cfg) {
            cfg = cfg || {};
            this.close();
            triggerHaptic('light');

            const backdrop = document.createElement('div');
            backdrop.className = 'orbi-bottom-sheet-backdrop';

            const sheet = document.createElement('div');
            sheet.className = 'orbi-bottom-sheet';
            sheet.setAttribute('role', 'dialog');
            sheet.setAttribute('aria-modal', 'true');

            const headerHtml = `
                <div class="orbi-sheet-handle"></div>
                <div class="orbi-sheet-header">
                    <div>
                        <div class="orbi-sheet-title"></div>
                        ${cfg.subtitle ? '<div class="orbi-sheet-subtitle"></div>' : ''}
                    </div>
                    <button type="button" class="orbi-sheet-close" aria-label="Close"><i class="bi bi-x-lg"></i></button>
                </div>
                <div class="orbi-sheet-actions"></div>
            `;
            sheet.innerHTML = headerHtml;
            sheet.querySelector('.orbi-sheet-title').textContent = cfg.title || 'Actions';
            if (cfg.subtitle) {
                sheet.querySelector('.orbi-sheet-subtitle').textContent = cfg.subtitle;
            }

            const actionsWrap = sheet.querySelector('.orbi-sheet-actions');
            const self = this;
            (cfg.actions || []).forEach(function (act) {
                const btn = document.createElement('button');
                btn.type = 'button';
                const variantCls = act.variant ? ' orbi-sheet-btn-' + act.variant : '';
                btn.className = 'orbi-sheet-btn' + variantCls;
                if (act.icon) {
                    const ic = document.createElement('i');
                    ic.className = 'bi ' + act.icon;
                    btn.appendChild(ic);
                }
                const span = document.createElement('span');
                span.textContent = act.label || 'Action';
                btn.appendChild(span);
                btn.addEventListener('click', function () {
                    triggerHaptic('medium');
                    self.close();
                    if (typeof act.onClick === 'function') act.onClick();
                });
                actionsWrap.appendChild(btn);
            });

            backdrop.addEventListener('click', function () { self.close(); });
            sheet.querySelector('.orbi-sheet-close').addEventListener('click', function () { self.close(); });
            this._escHandler = function (ev) {
                if (ev.key === 'Escape') self.close();
            };
            document.addEventListener('keydown', this._escHandler);

            document.body.appendChild(backdrop);
            document.body.appendChild(sheet);
            this._backdrop = backdrop;
            this._el = sheet;

            requestAnimationFrame(function () {
                backdrop.classList.add('is-open');
                sheet.classList.add('is-open');
            });
        }
    };

    const OrbiMobileUI = {
        enhanceTables: enhanceAllTables,
        triggerHaptic: triggerHaptic,
        renderSkeletons: function (container, count) {
            if (!container) return;
            const n = Math.max(1, Math.min(12, count || 4));
            let html = '';
            for (let i = 0; i < n; i++) {
                html += `
                    <div class="orbi-skeleton-card">
                        <div class="orbi-skeleton-line" style="width:48%;height:14px;"></div>
                        <div class="orbi-skeleton-line" style="width:82%;height:11px;margin-top:8px;"></div>
                        <div class="orbi-skeleton-line" style="width:62%;height:11px;margin-top:6px;"></div>
                    </div>`;
            }
            container.innerHTML = html;
        },
        updateAlertBadge: function (count) {
            const badge = document.getElementById('orbiMobileAlertBadge');
            if (!badge) return;
            const num = parseInt(count, 10) || 0;
            if (num > 0) {
                badge.textContent = num > 99 ? '99+' : String(num);
                badge.classList.remove('d-none');
            } else {
                badge.classList.add('d-none');
            }
        }
    };

    global.OrbiMobileSheet = OrbiMobileSheet;
    global.OrbiMobileUI = OrbiMobileUI;

    function boot() {
        enhanceAllTables();
        if (typeof MutationObserver !== 'undefined' && document.body) {
            const obs = new MutationObserver(scheduleEnhance);
            obs.observe(document.body, { childList: true, subtree: true });
        }
    }

    if (typeof document !== 'undefined') {
        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', boot);
        } else {
            boot();
        }
    }
})(window);
