/**
 * OrbiNMS Contextual In-App Micro-Help Drawer (Phase 6)
 * Opens live documentation sections inside a right slide-over Offcanvas without leaving current forms.
 */
(function (global) {
    'use strict';

    function ensureDrawer() {
        if (document.getElementById('orbiDocsOffcanvas')) return;
        const wrap = document.createElement('div');
        wrap.innerHTML = `
            <div class="offcanvas offcanvas-end" tabindex="-1" id="orbiDocsOffcanvas" aria-labelledby="orbiDocsOffcanvasLabel" style="width:min(520px, 94vw);">
                <div class="offcanvas-header border-bottom">
                    <div>
                        <h6 class="offcanvas-title fw-bold mb-0" id="orbiDocsOffcanvasLabel"><i class="bi bi-book text-primary me-2"></i>OrbiNMS Contextual Help</h6>
                        <small class="text-muted" id="orbiDocsOffcanvasBook"></small>
                    </div>
                    <button type="button" class="btn-close" data-bs-dismiss="offcanvas" aria-label="Close"></button>
                </div>
                <div class="offcanvas-body" id="orbiDocsOffcanvasBody">
                    <div class="small text-muted">Loading guide...</div>
                </div>
                <div class="offcanvas-footer p-3 border-top d-flex justify-content-between align-items-center bg-body-tertiary">
                    <span class="small text-muted">Powered by unified OrbiNMS Docs</span>
                    <a href="/portals/docs/index.html" target="_blank" rel="noopener" class="btn btn-primary btn-sm" id="orbiDocsOpenFullBtn">
                        Open Full Documentation <i class="bi bi-box-arrow-up-right ms-1"></i>
                    </a>
                </div>
            </div>`;
        document.body.appendChild(wrap.firstElementChild);
    }

    function ensureMarkdownScript(cb) {
        if (global.OrbiDocsMarkdown) {
            cb();
            return;
        }
        const head = document.head || document.documentElement;
        if (!document.getElementById('orbiDocsCssLink')) {
            const css = document.createElement('link');
            css.id = 'orbiDocsCssLink';
            css.rel = 'stylesheet';
            css.href = '/assets/css/docs-portal.css?v=1.0.0';
            head.appendChild(css);
        }
        let s = document.getElementById('orbiDocsMarkdownScript');
        if (!s) {
            s = document.createElement('script');
            s.id = 'orbiDocsMarkdownScript';
            s.src = '/assets/js/modules/docs-portal.js?v=1.0.0';
            head.appendChild(s);
        }
        s.addEventListener('load', cb, { once: true });
    }

    async function open(topicKey) {
        ensureDrawer();
        const el = document.getElementById('orbiDocsOffcanvas');
        const body = document.getElementById('orbiDocsOffcanvasBody');
        const titleEl = document.getElementById('orbiDocsOffcanvasLabel');
        const bookEl = document.getElementById('orbiDocsOffcanvasBook');
        const fullBtn = document.getElementById('orbiDocsOpenFullBtn');

        if (body) body.innerHTML = '<div class="small text-muted"><span class="spinner-border spinner-border-sm me-2"></span>Loading guide...</div>';
        if (el && typeof global.bootstrap !== 'undefined') {
            global.bootstrap.Offcanvas.getOrCreateInstance(el).show();
        }

        try {
            const res = await fetch(`/api/docs/context/${encodeURIComponent(topicKey || 'olt')}`);
            const data = await res.json();
            if (!res.ok || !data.success) throw new Error(data.error || 'Failed to load help topic');
            if (titleEl) titleEl.innerHTML = `<i class="bi bi-book text-primary me-2"></i>${data.title || 'Contextual Help'}`;
            if (bookEl) bookEl.textContent = data.book_title || '';
            if (fullBtn && data.full_doc_url) fullBtn.href = data.full_doc_url;

            ensureMarkdownScript(() => {
                if (body && global.OrbiDocsMarkdown) {
                    body.innerHTML = `<div class="docs-article border-0 p-0 shadow-none bg-transparent">${global.OrbiDocsMarkdown.render(data.markdown || '')}</div>`;
                    global.OrbiDocsMarkdown.bindCopyButtons(body);
                }
            });
        } catch (err) {
            if (body) body.innerHTML = `<div class="alert alert-danger small">${err.message}</div>`;
        }
    }

    // Auto-bind any [data-orbi-help="topic"] contextual buttons dynamically
    document.addEventListener('click', function (e) {
        const trigger = e.target && e.target.closest ? e.target.closest('[data-orbi-help]') : null;
        if (!trigger) return;
        e.preventDefault();
        open(trigger.getAttribute('data-orbi-help'));
    });

    global.OrbiDocsDrawer = { open };
})(window);
