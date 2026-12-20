/* ==========================================================================
   OrbiNMS Mobile - Theme-Aware Chart.js Helpers (Vendored, Zero CDN)
   ========================================================================== */
(function (global) {
    'use strict';
    const M = global.OrbiMobile = global.OrbiMobile || {};
    const instances = new Set();

    function palette() {
        const cs = getComputedStyle(document.documentElement);
        const v = (k, fb) => (cs.getPropertyValue(k) || fb).trim();
        return {
            accent: v('--accent', '#8b5cf6'),
            ok: v('--ok', '#34d399'),
            warn: v('--warn', '#fbbf24'),
            err: v('--err', '#f87171'),
            info: v('--info', '#38bdf8'),
            text: v('--text-muted', '#767f90'),
            grid: v('--border-hairline', '#252a36')
        };
    }

    function destroyAll() {
        instances.forEach((c) => { try { c.destroy(); } catch (_) { } });
        instances.clear();
    }

    function donut(canvas, labels, data, colors) {
        if (!canvas || typeof Chart === 'undefined') return null;
        const chart = new Chart(canvas.getContext('2d'), {
            type: 'doughnut',
            data: { labels, datasets: [{ data, backgroundColor: colors, borderWidth: 0, hoverOffset: 3 }] },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: '72%',
                plugins: { legend: { display: false } }
            }
        });
        instances.add(chart);
        return chart;
    }

    function line(canvas, labels, datasets) {
        if (!canvas || typeof Chart === 'undefined') return null;
        const p = palette();
        const chart = new Chart(canvas.getContext('2d'), {
            type: 'line',
            data: { labels, datasets },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                interaction: { mode: 'index', intersect: false },
                plugins: {
                    legend: { labels: { color: p.text, boxWidth: 10, font: { size: 11 } } }
                },
                scales: {
                    x: { ticks: { color: p.text, maxTicksLimit: 6, font: { size: 10 } }, grid: { display: false } },
                    y: { ticks: { color: p.text, maxTicksLimit: 5, font: { size: 10 } }, grid: { color: p.grid } }
                }
            }
        });
        instances.add(chart);
        return chart;
    }

    M.charts = { palette, destroyAll, donut, line };
})(window);
