/**
 * OrbiNMS Shared Safe Markdown Renderer + Standalone Documentation Center Controller
 */
(function (global) {
    'use strict';

    function escHtml(v) {
        return String(v == null ? '' : v)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function slugify(text) {
        return String(text || '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'section';
    }

    function formatInline(raw) {
        let s = escHtml(raw);
        s = s.replace(/`([^`]+)`/g, '<code>$1</code>');
        s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
        s = s.replace(/\*([^*]+)\*/g, '<em>$1</em>');
        s = s.replace(/\[([^\]]+)\]\(([^)]+)\)/g, '<a href="$2">$1</a>');
        return s;
    }

    function renderMarkdown(md) {
        const lines = String(md || '').split(/\r?\n/);
        const html = [];
        let inCode = false;
        let codeLang = '';
        let codeBuf = [];
        let listType = null;
        let tableRows = [];

        function flushList() {
            if (!listType) return;
            html.push(`</${listType}>`);
            listType = null;
        }

        function flushTable() {
            if (!tableRows.length) return;
            const header = tableRows[0];
            const body = tableRows.slice(2); // skip divider line
            html.push('<div class="table-responsive"><table><thead><tr>');
            header.forEach(cell => html.push(`<th>${formatInline(cell)}</th>`));
            html.push('</tr></thead><tbody>');
            body.forEach(row => {
                html.push('<tr>');
                row.forEach(cell => html.push(`<td>${formatInline(cell)}</td>`));
                html.push('</tr>');
            });
            html.push('</tbody></table></div>');
            tableRows = [];
        }

        lines.forEach((rawLine) => {
            const trimmed = rawLine.trim();

            if (trimmed.startsWith('```')) {
                flushList();
                flushTable();
                if (!inCode) {
                    inCode = true;
                    codeLang = trimmed.slice(3).trim() || 'cli';
                    codeBuf = [];
                } else {
                    const codeText = codeBuf.join('\n');
                    html.push(`
                        <div class="docs-code-block">
                            <div class="docs-code-bar">
                                <span class="text-uppercase fw-semibold">${escHtml(codeLang)}</span>
                                <button type="button" class="btn btn-outline-light btn-sm py-0 px-2 orbi-docs-copy" style="font-size:0.7rem;" data-copy="${escHtml(codeText)}"><i class="bi bi-clipboard me-1"></i>Copy</button>
                            </div>
                            <pre><code>${escHtml(codeText)}</code></pre>
                        </div>`);
                    inCode = false;
                    codeBuf = [];
                }
                return;
            }

            if (inCode) {
                codeBuf.push(rawLine);
                return;
            }

            if (trimmed.startsWith('|') && trimmed.endsWith('|')) {
                flushList();
                const cells = trimmed.slice(1, -1).split('|').map(c => c.trim());
                tableRows.push(cells);
                return;
            } else {
                flushTable();
            }

            if (!trimmed) {
                flushList();
                return;
            }

            if (trimmed.startsWith('# ')) {
                flushList();
                html.push(`<h1>${formatInline(trimmed.slice(2))}</h1>`);
                return;
            }
            if (trimmed.startsWith('## ')) {
                flushList();
                const t = trimmed.slice(3).trim();
                html.push(`<h2 id="${escHtml(slugify(t))}">${formatInline(t)}</h2>`);
                return;
            }
            if (trimmed.startsWith('### ')) {
                flushList();
                const t = trimmed.slice(4).trim();
                html.push(`<h3 id="${escHtml(slugify(t))}">${formatInline(t)}</h3>`);
                return;
            }
            if (trimmed.startsWith('> ')) {
                flushList();
                html.push(`<blockquote>${formatInline(trimmed.slice(2))}</blockquote>`);
                return;
            }

            const olMatch = trimmed.match(/^\d+\.\s+(.+)$/);
            if (olMatch) {
                if (listType !== 'ol') {
                    flushList();
                    listType = 'ol';
                    html.push('<ol>');
                }
                html.push(`<li>${formatInline(olMatch[1])}</li>`);
                return;
            }

            if (trimmed.startsWith('- ') || trimmed.startsWith('* ')) {
                if (listType !== 'ul') {
                    flushList();
                    listType = 'ul';
                    html.push('<ul>');
                }
                html.push(`<li>${formatInline(trimmed.slice(2))}</li>`);
                return;
            }

            flushList();
            html.push(`<p>${formatInline(trimmed)}</p>`);
        });

        flushList();
        flushTable();
        return html.join('\n');
    }

    function bindCopyButtons(root) {
        (root || document).querySelectorAll('.orbi-docs-copy').forEach(btn => {
            if (btn._copyBound) return;
            btn._copyBound = true;
            btn.addEventListener('click', () => {
                const txt = btn.getAttribute('data-copy') || '';
                navigator.clipboard?.writeText(txt);
                const orig = btn.innerHTML;
                btn.innerHTML = '<i class="bi bi-check2 me-1"></i>Copied';
                setTimeout(() => { btn.innerHTML = orig; }, 1400);
            });
        });
    }

    global.OrbiDocsMarkdown = { render: renderMarkdown, bindCopyButtons, escHtml };

    // Only boot standalone Docs Portal page UI when #docsArticleBody exists
    document.addEventListener('DOMContentLoaded', async function () {
        const articleBody = document.getElementById('docsArticleBody');
        if (!articleBody) return;

        const state = { books: [], currentSlug: 'getting-started' };

        function syncBackLink() {
            const backBtn = document.getElementById('docsBackPortalBtn');
            if (!backBtn) return;
            try {
                if (typeof auth !== 'undefined' && auth.isAuthenticated && auth.isAuthenticated()) {
                    const role = ((auth.currentUser && auth.currentUser.role) || '').toLowerCase();
                    backBtn.href = role === 'super_admin'
                        ? '/portals/command-center/index.html'
                        : '/portals/network/shell.html?page=dashboard.html';
                    backBtn.innerHTML = '<i class="bi bi-arrow-left me-1"></i>Back to Portal';
                } else {
                    backBtn.href = '/index.html';
                    backBtn.innerHTML = '<i class="bi bi-box-arrow-in-right me-1"></i>Sign In';
                }
            } catch (_) { }
        }

        function renderSidebar() {
            const tree = document.getElementById('docsBooksTree');
            if (!tree) return;
            const byCat = {};
            state.books.forEach(b => {
                const c = b.category || 'General';
                if (!byCat[c]) byCat[c] = [];
                byCat[c].push(b);
            });
            tree.innerHTML = Object.keys(byCat).map(cat => `
                <div class="mb-3">
                    <div class="text-uppercase fw-bold text-muted px-2 mb-1" style="font-size:0.68rem;letter-spacing:0.06em;">${escHtml(cat)}</div>
                    ${byCat[cat].map(b => {
                        const act = b.slug === state.currentSlug;
                        return `
                            <div class="mb-1">
                                <button type="button" class="docs-book-btn ${act ? 'is-active' : ''}" data-open-book="${escHtml(b.slug)}">
                                    <span>${escHtml(b.title)}</span>
                                    <i class="bi bi-chevron-${act ? 'down' : 'right'}" style="font-size:0.72rem;"></i>
                                </button>
                                ${act && b.sections ? `
                                    <div class="mt-1">
                                        ${b.sections.map(s => `<a href="#${escHtml(s.id)}" class="docs-section-link" data-anchor="${escHtml(s.id)}">${escHtml(s.title)}</a>`).join('')}
                                    </div>` : ''}
                            </div>`;
                    }).join('')}
                </div>
            `).join('');

            tree.querySelectorAll('[data-open-book]').forEach(btn => {
                btn.addEventListener('click', () => loadArticle(btn.getAttribute('data-open-book')));
            });
        }

        async function loadArticle(slug, anchor) {
            state.currentSlug = slug;
            renderSidebar();
            try {
                const res = await fetch(`/api/docs/article/${encodeURIComponent(slug)}`);
                const data = await res.json();
                if (!res.ok || !data.book) throw new Error(data.error || 'Failed to load guide');
                const book = data.book;

                const metaEl = document.getElementById('docsArticleMeta');
                if (metaEl) {
                    metaEl.innerHTML = `<span class="badge bg-primary-subtle text-primary">${escHtml(book.category)}</span> <span class="text-muted small ms-2">${escHtml(book.subtitle || '')}</span>`;
                }
                articleBody.innerHTML = renderMarkdown(book.markdown);
                bindCopyButtons(articleBody);

                // Right TOC rail
                const tocEl = document.getElementById('docsOnThisPage');
                if (tocEl) {
                    tocEl.innerHTML = (book.sections || []).map(s =>
                        `<a href="#${escHtml(s.id)}" class="docs-section-link">${escHtml(s.title)}</a>`
                    ).join('');
                }

                // Prev / Next footer + Phase 10 Helpfulness Vote
                const navFoot = document.getElementById('docsPrevNextBar');
                if (navFoot) {
                    navFoot.innerHTML = `
                        <div>
                            ${book.prev_book ? `<button type="button" class="btn btn-outline-secondary btn-sm" data-nav-slug="${escHtml(book.prev_book.slug)}"><i class="bi bi-arrow-left me-1"></i>${escHtml(book.prev_book.title)}</button>` : ''}
                        </div>
                        <div class="d-flex align-items-center gap-2" id="docsHelpfulBox">
                            <span class="small text-muted">Was this guide helpful?</span>
                            <button type="button" class="btn btn-outline-success btn-sm py-0 px-2" data-doc-vote="1"><i class="bi bi-hand-thumbs-up me-1"></i>Yes</button>
                            <button type="button" class="btn btn-outline-danger btn-sm py-0 px-2" data-doc-vote="0"><i class="bi bi-hand-thumbs-down me-1"></i>No</button>
                        </div>
                        <div>
                            ${book.next_book ? `<button type="button" class="btn btn-outline-primary btn-sm" data-nav-slug="${escHtml(book.next_book.slug)}">${escHtml(book.next_book.title)}<i class="bi bi-arrow-right ms-1"></i></button>` : ''}
                        </div>`;
                    navFoot.querySelectorAll('[data-nav-slug]').forEach(btn => {
                        btn.addEventListener('click', () => loadArticle(btn.getAttribute('data-nav-slug')));
                    });
                    navFoot.querySelectorAll('[data-doc-vote]').forEach(btn => {
                        btn.addEventListener('click', async () => {
                            const helpful = btn.getAttribute('data-doc-vote') === '1';
                            try {
                                await fetch('/api/docs/feedback', {
                                    method: 'POST',
                                    headers: { 'Content-Type': 'application/json' },
                                    body: JSON.stringify({ slug: book.slug, helpful })
                                });
                                const box = document.getElementById('docsHelpfulBox');
                                if (box) box.innerHTML = '<span class="small text-success fw-semibold"><i class="bi bi-check-circle me-1"></i>Thanks for your feedback!</span>';
                            } catch (_) { }
                        });
                    });
                }

                const nextUrl = `${window.location.pathname}?doc=${encodeURIComponent(slug)}${anchor ? '#' + anchor : ''}`;
                history.replaceState(null, '', nextUrl);
                if (anchor) {
                    setTimeout(() => document.getElementById(anchor)?.scrollIntoView({ behavior: 'smooth' }), 60);
                } else {
                    window.scrollTo({ top: 0, behavior: 'smooth' });
                }
            } catch (err) {
                articleBody.innerHTML = `<div class="alert alert-danger">${escHtml(err.message)}</div>`;
            }
        }

        // Instant Search
        const searchInp = document.getElementById('docsSearchInput');
        const searchBox = document.getElementById('docsSearchResults');
        let searchTimer = null;

        document.addEventListener('keydown', (e) => {
            if ((e.key === '/' && document.activeElement !== searchInp) || ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k')) {
                e.preventDefault();
                searchInp?.focus();
            }
        });

        searchInp?.addEventListener('input', () => {
            clearTimeout(searchTimer);
            const q = searchInp.value.trim();
            if (!q) {
                searchBox?.classList.add('d-none');
                return;
            }
            searchTimer = setTimeout(async () => {
                try {
                    const res = await fetch(`/api/docs/search?q=${encodeURIComponent(q)}&limit=10`);
                    const data = await res.json();
                    const rows = (data && data.results) || [];
                    if (!searchBox) return;
                    searchBox.innerHTML = rows.length
                        ? rows.map(r => `
                            <button type="button" class="btn w-100 text-start p-2 border-bottom rounded-0" data-hit-slug="${escHtml(r.slug || 'getting-started')}" data-hit-anchor="${escHtml(r.anchor || '')}">
                                <div class="d-flex justify-content-between align-items-center">
                                    <span class="fw-semibold small">${escHtml(r.title)}</span>
                                    <span class="badge bg-primary-subtle text-primary" style="font-size:0.68rem;">${escHtml(r.category)}</span>
                                </div>
                                <div class="text-muted text-truncate" style="font-size:0.75rem;">${escHtml(r.snippet)}</div>
                            </button>`).join('')
                        : '<div class="p-3 small text-muted text-center">No matching guides found.</div>';
                    searchBox.classList.remove('d-none');
                    searchBox.querySelectorAll('[data-hit-slug]').forEach(btn => {
                        btn.addEventListener('click', () => {
                            searchBox.classList.add('d-none');
                            loadArticle(btn.getAttribute('data-hit-slug'), btn.getAttribute('data-hit-anchor'));
                        });
                    });
                } catch (_) { }
            }, 180);
        });

        document.addEventListener('click', (e) => {
            if (searchBox && !e.target.closest('.docs-search-wrap')) {
                searchBox.classList.add('d-none');
            }
        });

        document.getElementById('docsMobileNavBtn')?.addEventListener('click', () => {
            document.querySelector('.docs-nav-col')?.classList.toggle('is-open');
        });

        // Theme toggle
        const tBtn = document.getElementById('docsThemeBtn');
        const tIcon = document.getElementById('docsThemeIcon');
        function syncThemeIcon() {
            const dark = document.documentElement.getAttribute('data-theme') === 'dark';
            if (tIcon) tIcon.className = dark ? 'bi bi-sun-fill' : 'bi bi-moon-stars';
        }
        syncThemeIcon();
        tBtn?.addEventListener('click', () => {
            const next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
            document.documentElement.setAttribute('data-theme', next);
            document.documentElement.setAttribute('data-bs-theme', next);
            localStorage.setItem('joitex_theme', next);
            localStorage.setItem('theme', next);
            syncThemeIcon();
        });

        syncBackLink();

        // Boot books index
        try {
            const res = await fetch('/api/docs/index');
            const idx = await res.json();
            state.books = (idx && idx.books) || [];
            const sp = new URLSearchParams(window.location.search);
            const initSlug = sp.get('doc') || (state.books[0] && state.books[0].slug) || 'getting-started';
            const initHash = (window.location.hash || '').replace(/^#/, '');
            await loadArticle(initSlug, initHash);
        } catch (err) {
            articleBody.innerHTML = `<div class="alert alert-danger">Failed to initialize Documentation Center: ${escHtml(err.message)}</div>`;
        }
    });
})(window);
