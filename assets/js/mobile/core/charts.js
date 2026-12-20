/* ==========================================================================
   OrbiNMS Mobile - v3 Chart, Sparkline, Signal Meter & Radial Gauge Engine
   100% vendored Chart.js + lightweight inline SVG helpers (zero CDNs)
   ========================================================================== */
(function (global) {
    'use strict';
    const M = global.OrbiMobile = global.OrbiMobile || {};
    const instances = new Set();

    function palette() {
        const cs = getComputedStyle(document.documentElement);
        const v = (k, fb) => (cs.getPropertyValue(k) || fb).trim();
        return {
            accent: v('--accent', '#9061f9'),
            ok: v('--ok', '#34d399'),
            warn: v('--warn', '#fbbf24'),
            err: v('--err', '#f87171'),
            info: v('--info', '#38bdf8'),
            text: v('--text-muted', '#727d91'),
            grid: v('--border-hairline', '#232836')
        };
    }

    function destroyAll() {
        instances.forEach((c) => { try { c.destroy(); } catch (_) { } });
        instances.clear();
    }

    function destroyEl(canvas) {
        if (!canvas) return;
        const existing = typeof Chart !== 'undefined' && Chart.getChart ? Chart.getChart(canvas) : null;
        if (existing) {
            instances.delete(existing);
            try { existing.destroy(); } catch (_) { }
        }
    }

    function hexToRgba(color, alpha) {
        const c = String(color || '').trim();
        if (c.startsWith('#')) {
            const hex = c.slice(1);
            const full = hex.length === 3 ? hex.split('').map((x) => x + x).join('') : hex;
            const n = parseInt(full, 16);
            if (!isNaN(n)) return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${alpha})`;
        }
        return c;
    }

    // Ultra-lightweight inline SVG sparkline for KPI/list cards (zero canvas cost)
    function sparklineSvg(values, color = '#9061f9', h = 26) {
        const nums = (Array.isArray(values) ? values : []).map(Number).filter((n) => isFinite(n));
        if (nums.length < 2) return '';
        const w = 120;
        const min = Math.min(...nums);
        const max = Math.max(...nums);
        const span = max - min || 1;
        const pts = nums.map((n, i) => {
            const x = ((i / (nums.length - 1)) * w).toFixed(1);
            const y = (h - 3 - ((n - min) / span) * (h - 6)).toFixed(1);
            return `${x},${y}`;
        });
        const areaPts = `0,${h} ${pts.join(' ')} ${w},${h}`;
        return `<svg class="m-spark" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none">
            <polygon points="${areaPts}" fill="${hexToRgba(color, 0.14)}"></polygon>
            <polyline points="${pts.join(' ')}" fill="none" stroke="${color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"></polyline>
        </svg>`;
    }

    // Visual horizontal Optical Rx Signal Quality Gauge (-32 to -4 dBm)
    function signalMeterHtml(dbmVal) {
        const n = parseFloat(dbmVal);
        if (!isFinite(n) || n <= -45 || n >= 0) {
            return `<div class="m-muted" style="font-size:11.5px;margin-top:6px;">No optical DDM telemetry</div>`;
        }
        const min = -32;
        const max = -4;
        const pct = Math.max(2, Math.min(98, ((n - min) / (max - min)) * 100));
        return `
            <div class="m-sig-meter">
                <span class="m-sig-thumb" style="left:${pct.toFixed(1)}%;"></span>
            </div>
            <div class="m-sig-scale"><span>-32</span><span>-27</span><span>-20</span><span>-12</span><span>-4 dBm</span></div>
        `;
    }

    // Thin circular SVG mini-gauge (for CPU / RAM / Temp / SLA)
    function miniGaugeSvg(pct, label, color, displayText) {
        const val = Math.max(0, Math.min(100, Number(pct || 0)));
        const r = 22;
        const c = 2 * Math.PI * r;
        const off = c - (val / 100) * c;
        return `
            <div class="m-mini-gauge">
                <div class="m-mini-gauge-ring">
                    <svg viewBox="0 0 56 56">
                        <circle cx="28" cy="28" r="${r}" fill="none" stroke="var(--bg-subtle)" stroke-width="5"></circle>
                        <circle cx="28" cy="28" r="${r}" fill="none" stroke="${color}" stroke-width="5" stroke-linecap="round"
                            stroke-dasharray="${c.toFixed(1)}" stroke-dashoffset="${off.toFixed(1)}"></circle>
                    </svg>
                    <div class="m-mini-gauge-val">${displayText != null ? displayText : Math.round(val) + '%'}</div>
                </div>
                <div class="m-mini-gauge-lbl">${label}</div>
            </div>`;
    }

    function donut(canvas, labels, data, colors) {
        if (!canvas || typeof Chart === 'undefined') return null;
        destroyEl(canvas);
        const chart = new Chart(canvas.getContext('2d'), {
            type: 'doughnut',
            data: { labels, datasets: [{ data, backgroundColor: colors, borderWidth: 0, hoverOffset: 4 }] },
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

    function areaChart(canvas, labels, series, opts = {}) {
        if (!canvas || typeof Chart === 'undefined') return null;
        destroyEl(canvas);
        const p = palette();
        const datasets = series.map((s) => ({
            label: s.label,
            data: s.data,
            borderColor: s.color || p.accent,
            backgroundColor: s.fill === false ? 'transparent' : hexToRgba(s.color || p.accent, s.fillAlpha || 0.14),
            fill: s.fill !== false,
            borderWidth: s.width || 2,
            borderDash: s.dash || [],
            pointRadius: (s.data && s.data.length <= 20) ? 2 : 0,
            pointHoverRadius: 4,
            tension: 0.34,
            spanGaps: true
        }));
        const chart = new Chart(canvas.getContext('2d'), {
            type: 'line',
            data: { labels, datasets },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                interaction: { mode: 'index', intersect: false },
                plugins: {
                    legend: {
                        display: opts.legend !== false,
                        position: 'bottom',
                        labels: { color: p.text, boxWidth: 10, padding: 10, font: { size: 11 } }
                    },
                    tooltip: { enabled: true }
                },
                scales: {
                    x: {
                        ticks: { color: p.text, maxTicksLimit: opts.xTicks || 5, font: { size: 10 } },
                        grid: { display: false }
                    },
                    y: {
                        suggestedMin: opts.yMin,
                        suggestedMax: opts.yMax,
                        ticks: { color: p.text, maxTicksLimit: 5, font: { size: 10 } },
                        grid: { color: p.grid }
                    }
                }
            }
        });
        instances.add(chart);
        return chart;
    }

    function barChart(canvas, labels, series, opts = {}) {
        if (!canvas || typeof Chart === 'undefined') return null;
        destroyEl(canvas);
        const p = palette();
        const datasets = series.map((s) => ({
            label: s.label,
            data: s.data,
            backgroundColor: s.color || p.accent,
            borderRadius: 5,
            maxBarThickness: 22
        }));
        const chart = new Chart(canvas.getContext('2d'), {
            type: 'bar',
            data: { labels, datasets },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                interaction: { mode: 'index', intersect: false },
                plugins: {
                    legend: {
                        display: opts.legend !== false && series.length > 1,
                        position: 'bottom',
                        labels: { color: p.text, boxWidth: 10, padding: 8, font: { size: 11 } }
                    }
                },
                scales: {
                    x: {
                        stacked: Boolean(opts.stacked),
                        ticks: { color: p.text, maxTicksLimit: opts.xTicks || 6, font: { size: 10 } },
                        grid: { display: false }
                    },
                    y: {
                        stacked: Boolean(opts.stacked),
                        beginAtZero: true,
                        ticks: { color: p.text, maxTicksLimit: 4, font: { size: 10 } },
                        grid: { color: p.grid }
                    }
                }
            }
        });
        instances.add(chart);
        return chart;
    }

    function line(canvas, labels, datasets) {
        return areaChart(canvas, labels, datasets.map((d) => ({
            label: d.label,
            data: d.data,
            color: d.borderColor || palette().accent,
            fill: false
        })));
    }

    function timeframePillsHtml(activeTf, tfs = ['1h', '6h', '24h', '7d', '30d']) {
        return `<div class="m-tf-pills">${tfs.map((tf) => `<button type="button" class="m-tf-pill ${tf === activeTf ? 'is-active' : ''}" data-tf="${tf}">${tf.toUpperCase()}</button>`).join('')}</div>`;
    }

    function fmtTsLabel(isoStr, tf) {
        if (!isoStr) return '';
        const d = new Date(isoStr);
        if (isNaN(d.getTime())) return String(isoStr).slice(11, 16);
        if (tf === '7d' || tf === '30d') {
            return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
        }
        return d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit', hour12: false });
    }

    M.charts = {
        palette, destroyAll, destroyEl,
        sparklineSvg, signalMeterHtml, miniGaugeSvg,
        donut, areaChart, barChart, line,
        timeframePillsHtml, fmtTsLabel
    };
})(window);
