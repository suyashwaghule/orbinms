/**
 * OrbiNMS OLT/PON & ONU Telemetry Charts (Chart.js)
 * Modular chart renderers for:
 *   ONU: Live Speed + Peak Overlay, Packet Rate (PPS + Peak), Data Usage (Hourly/Daily/Monthly), Laser Health (Temp/Voltage/Bias)
 *   PON: Live Speed + Max + % Utilization, Data Usage & Packet Mix, CRC Errors / Drops / Collisions
 */
(function (global) {
    'use strict';

    const state = {
        charts: {},
        onuTimeframe: '24h',
        onuOpticalTimeframe: '24h',
        onuUsageGranularity: 'hourly',
        ponTimeframe: '24h',
        ponIndex: 'all',
        lastOltId: null,
        lastOnuId: null,
        tokenProvider: null
    };

    function getAuthToken() {
        if (typeof state.tokenProvider === 'function') {
            try {
                const t = state.tokenProvider();
                if (t) return t;
            } catch (_) { /* ignore */ }
        }
        if (global.auth && global.auth.token) return global.auth.token;
        try {
            const raw = localStorage.getItem('orbinms_auth') || localStorage.getItem('auth');
            if (raw) {
                const parsed = JSON.parse(raw);
                if (parsed && parsed.token) return parsed.token;
            }
        } catch (_) { /* ignore */ }
        return localStorage.getItem('token') || '';
    }

    function isDarkTheme() {
        return document.documentElement.getAttribute('data-theme') === 'dark' ||
            document.body.classList.contains('dark-theme');
    }

    function themeColors() {
        const dark = isDarkTheme();
        return {
            tick: dark ? '#94a3b8' : '#64748b',
            grid: dark ? 'rgba(148, 163, 184, 0.14)' : 'rgba(100, 116, 139, 0.14)',
            legend: dark ? '#cbd5e1' : '#334155',
            tooltipBg: dark ? '#0f172a' : '#1e293b'
        };
    }

    function formatIstTimestamp(isoStr, timeframe) {
        if (!isoStr) return '';
        try {
            const normalized = /([zZ]|[+-]\d{2}:\d{2})$/.test(isoStr) ? isoStr : `${isoStr}Z`;
            const dt = new Date(normalized);
            if (Number.isNaN(dt.getTime())) return String(isoStr);
            const showDate = timeframe === '7d' || timeframe === '30d';
            return new Intl.DateTimeFormat('en-IN', {
                timeZone: 'Asia/Kolkata',
                month: showDate ? 'short' : undefined,
                day: showDate ? '2-digit' : undefined,
                hour: '2-digit',
                minute: '2-digit',
                hour12: false
            }).format(dt);
        } catch (_) {
            return String(isoStr);
        }
    }

    function formatNumber(val, digits = 2) {
        if (val === null || val === undefined || Number.isNaN(Number(val))) return '--';
        return Number(val).toFixed(digits);
    }

    function formatCompactInt(val) {
        if (val === null || val === undefined || Number.isNaN(Number(val))) return '--';
        const num = Number(val);
        if (Math.abs(num) >= 1e9) return `${(num / 1e9).toFixed(2)}B`;
        if (Math.abs(num) >= 1e6) return `${(num / 1e6).toFixed(2)}M`;
        if (Math.abs(num) >= 1e3) return `${(num / 1e3).toFixed(1)}K`;
        return String(Math.round(num));
    }

    function formatRateMbps(val) {
        if (val === null || val === undefined || Number.isNaN(Number(val))) return '--';
        const num = Number(val);
        if (Math.abs(num) >= 1000) return `${(num / 1000).toFixed(2)} Gbps`;
        if (Math.abs(num) >= 100) return `${num.toFixed(1)} Mbps`;
        return `${num.toFixed(2)} Mbps`;
    }

    function formatRateTick(val) {
        const num = Number(val);
        if (!Number.isFinite(num)) return '';
        if (num >= 1000) {
            const g = num / 1000;
            return `${Number.isInteger(g) ? g.toFixed(0) : g.toFixed(1)}G`;
        }
        return `${Math.round(num)}M`;
    }

    function formatVolumeMb(val) {
        const num = Number(val);
        if (!Number.isFinite(num)) return '--';
        if (Math.abs(num) >= 1024) return `${(num / 1024).toFixed(2)} GB`;
        return `${num.toFixed(1)} MB`;
    }

    function formatVolumeTick(val) {
        const num = Number(val);
        if (!Number.isFinite(num)) return '';
        if (num >= 1024) {
            const g = num / 1024;
            return `${g >= 10 ? Math.round(g) : g.toFixed(1)} GB`;
        }
        return `${Math.round(num)} MB`;
    }

    function setEmptyState(canvasId, message) {
        const canvas = document.getElementById(canvasId);
        if (!canvas || !canvas.parentElement) return;
        const container = canvas.parentElement;
        let overlay = container.querySelector('.orbi-chart-empty');
        if (!message) {
            if (overlay) overlay.style.display = 'none';
            return;
        }
        if (!overlay) {
            overlay = document.createElement('div');
            overlay.className = 'orbi-chart-empty';
            overlay.style.cssText = [
                'position:absolute', 'inset:0', 'display:flex', 'align-items:center',
                'justify-content:center', 'text-align:center', 'padding:1rem',
                'pointer-events:none', 'font-size:0.78rem', 'color:#64748b',
                'font-weight:500', 'background:transparent'
            ].join(';');
            container.appendChild(overlay);
        }
        overlay.textContent = message;
        overlay.style.display = 'flex';
    }

    function destroyChart(key) {
        if (state.charts[key]) {
            try {
                state.charts[key].destroy();
            } catch (_) { /* ignore */ }
            delete state.charts[key];
        }
    }

    function createOrUpdateChart(key, canvasId, config) {
        if (typeof global.Chart === 'undefined') return null;
        const canvas = document.getElementById(canvasId);
        if (!canvas) return null;
        destroyChart(key);
        const ctx = canvas.getContext('2d');
        state.charts[key] = new global.Chart(ctx, config);
        return state.charts[key];
    }

    function setActiveButtons(groupSelector, attrName, activeValue) {
        const group = document.querySelector(groupSelector);
        if (!group) return;
        group.querySelectorAll('button').forEach((btn) => {
            const val = btn.getAttribute(attrName);
            if (val === activeValue) {
                btn.classList.add('active', 'btn-primary');
                btn.classList.remove('btn-outline-secondary');
            } else {
                btn.classList.remove('active', 'btn-primary');
                btn.classList.add('btn-outline-secondary');
            }
        });
    }

    function buildBaseLineOptions(yTitle, extraScales = {}, extraPlugins = {}) {
        const colors = themeColors();
        return {
            responsive: true,
            maintainAspectRatio: false,
            interaction: { mode: 'index', intersect: false },
            plugins: Object.assign({
                legend: {
                    position: 'top',
                    align: 'start',
                    labels: {
                        color: colors.legend,
                        usePointStyle: false,
                        boxWidth: 12,
                        boxHeight: 3,
                        padding: 14,
                        font: { size: 11, weight: '500' }
                    }
                },
                tooltip: {
                    backgroundColor: colors.tooltipBg,
                    padding: 10,
                    cornerRadius: 8,
                    boxPadding: 4,
                    titleFont: { size: 11, weight: '600' },
                    bodyFont: { size: 11 }
                }
            }, extraPlugins),
            scales: Object.assign({
                x: {
                    ticks: { color: colors.tick, maxRotation: 0, autoSkip: true, maxTicksLimit: 8, font: { size: 10 } },
                    grid: { display: false, drawBorder: false }
                },
                y: {
                    beginAtZero: true,
                    grace: '8%',
                    title: { display: Boolean(yTitle), text: yTitle || '', color: colors.tick, font: { size: 10 } },
                    ticks: { color: colors.tick, maxTicksLimit: 6, font: { size: 10 } },
                    grid: { color: colors.grid, drawBorder: false }
                }
            }, extraScales)
        };
    }

    function updateOnuKpis(current, usage) {
        const elDown = document.getElementById('onuKpiDownMbps');
        const elUp = document.getElementById('onuKpiUpMbps');
        const elPeak = document.getElementById('onuKpiPeakMbps');
        const elPps = document.getElementById('onuKpiPps');
        const elUsage = document.getElementById('onuKpiTotalUsage');
        if (elDown) elDown.textContent = `${formatNumber(current?.rx_rate_mbps ?? 0, 2)} Mbps`;
        if (elUp) elUp.textContent = `${formatNumber(current?.tx_rate_mbps ?? 0, 2)} Mbps`;
        if (elPeak) {
            elPeak.textContent = `${formatNumber(current?.rx_peak_mbps ?? 0, 2)} / ${formatNumber(current?.tx_peak_mbps ?? 0, 2)} Mbps`;
        }
        if (elPps) {
            elPps.textContent = `${formatCompactInt(current?.rx_pps ?? 0)} / ${formatCompactInt(current?.tx_pps ?? 0)} pps`;
        }
        if (elUsage) {
            const totalGb = (usage || []).reduce((acc, row) => acc + Number(row.total_gb || 0), 0);
            const totalMb = (usage || []).reduce((acc, row) => acc + Number(row.rx_mb || 0) + Number(row.tx_mb || 0), 0);
            elUsage.textContent = totalGb >= 0.1 ? `${totalGb.toFixed(2)} GB` : `${totalMb.toFixed(1)} MB`;
        }
    }

    function renderOnuSpeedChart(history, timeframe) {
        if (!history || history.length === 0) {
            destroyChart('onuSpeed');
            setEmptyState('onuSpeedChart', 'No ONU speed samples recorded for this timeframe yet.');
            return;
        }
        setEmptyState('onuSpeedChart', null);
        const labels = history.map((h) => formatIstTimestamp(h.created_at, timeframe));
        const opts = buildBaseLineOptions('Throughput');
        opts.scales.y.ticks.callback = (v) => formatRateTick(v);
        opts.plugins.tooltip.callbacks = {
            label: (ctx) => `${ctx.dataset.label}: ${formatRateMbps(ctx.parsed.y)}`
        };
        const ptR = history.length <= 16 ? 3 : 0;
        createOrUpdateChart('onuSpeed', 'onuSpeedChart', {
            type: 'line',
            data: {
                labels,
                datasets: [
                    {
                        label: 'Download',
                        data: history.map((h) => h.rx_rate_mbps ?? 0),
                        borderColor: '#8304f3',
                        backgroundColor: 'rgba(131, 4, 243, 0.14)',
                        fill: true,
                        cubicInterpolationMode: 'monotone',
                        tension: 0.15,
                        borderWidth: 2,
                        pointRadius: ptR,
                        pointHoverRadius: 5
                    },
                    {
                        label: 'Upload',
                        data: history.map((h) => h.tx_rate_mbps ?? 0),
                        borderColor: '#10b981',
                        backgroundColor: 'rgba(16, 185, 129, 0.12)',
                        fill: true,
                        cubicInterpolationMode: 'monotone',
                        tension: 0.15,
                        borderWidth: 2,
                        pointRadius: ptR,
                        pointHoverRadius: 5
                    },
                    {
                        label: 'Peak Down',
                        data: history.map((h) => h.rx_peak_mbps ?? null),
                        borderColor: '#f59e0b',
                        borderDash: [5, 4],
                        fill: false,
                        cubicInterpolationMode: 'monotone',
                        tension: 0.12,
                        borderWidth: 1.4,
                        pointRadius: 0,
                        pointHoverRadius: 4
                    },
                    {
                        label: 'Peak Up',
                        data: history.map((h) => h.tx_peak_mbps ?? null),
                        borderColor: '#8b5cf6',
                        borderDash: [5, 4],
                        fill: false,
                        cubicInterpolationMode: 'monotone',
                        tension: 0.12,
                        borderWidth: 1.4,
                        pointRadius: 0,
                        pointHoverRadius: 4
                    }
                ]
            },
            options: opts
        });
    }

    function renderOnuPpsChart(history, timeframe) {
        if (!history || history.length === 0) {
            destroyChart('onuPps');
            setEmptyState('onuPpsChart', 'No ONU packet rate (PPS) samples recorded yet.');
            return;
        }
        setEmptyState('onuPpsChart', null);
        const labels = history.map((h) => formatIstTimestamp(h.created_at, timeframe));
        const opts = buildBaseLineOptions('Packets / sec');
        opts.scales.y.ticks.callback = (v) => formatCompactInt(v);
        opts.plugins.tooltip.callbacks = {
            label: (ctx) => `${ctx.dataset.label}: ${formatCompactInt(ctx.parsed.y)} pps`
        };
        const ptR = history.length <= 16 ? 3 : 0;
        createOrUpdateChart('onuPps', 'onuPpsChart', {
            type: 'line',
            data: {
                labels,
                datasets: [
                    {
                        label: 'Rx PPS',
                        data: history.map((h) => h.rx_pps ?? 0),
                        borderColor: '#8304f3',
                        backgroundColor: 'rgba(131, 4, 243, 0.12)',
                        fill: true,
                        cubicInterpolationMode: 'monotone',
                        tension: 0.15,
                        borderWidth: 2,
                        pointRadius: ptR,
                        pointHoverRadius: 5
                    },
                    {
                        label: 'Tx PPS',
                        data: history.map((h) => h.tx_pps ?? 0),
                        borderColor: '#14b8a6',
                        backgroundColor: 'rgba(20, 184, 166, 0.10)',
                        fill: true,
                        cubicInterpolationMode: 'monotone',
                        tension: 0.15,
                        borderWidth: 2,
                        pointRadius: ptR,
                        pointHoverRadius: 5
                    },
                    {
                        label: 'Peak Rx PPS',
                        data: history.map((h) => h.rx_peak_pps ?? null),
                        borderColor: '#f97316',
                        borderDash: [4, 4],
                        fill: false,
                        cubicInterpolationMode: 'monotone',
                        tension: 0.12,
                        borderWidth: 1.4,
                        pointRadius: 0
                    },
                    {
                        label: 'Peak Tx PPS',
                        data: history.map((h) => h.tx_peak_pps ?? null),
                        borderColor: '#ec4899',
                        borderDash: [4, 4],
                        fill: false,
                        cubicInterpolationMode: 'monotone',
                        tension: 0.12,
                        borderWidth: 1.4,
                        pointRadius: 0
                    }
                ]
            },
            options: opts
        });
    }

    function renderOnuUsageChart(usage) {
        if (!usage || usage.length === 0) {
            destroyChart('onuUsage');
            setEmptyState('onuUsageChart', 'No accumulated data usage buckets available yet.');
            return;
        }
        setEmptyState('onuUsageChart', null);
        const maxGb = Math.max(...usage.map((u) => Number(u.total_gb || 0)), 0);
        const useMb = maxGb < 0.05;
        const unit = useMb ? 'MB' : 'GB';
        const rxSeries = usage.map((u) => Number(useMb ? (u.rx_mb || 0) : (u.rx_gb || 0)));
        const txSeries = usage.map((u) => Number(useMb ? (u.tx_mb || 0) : (u.tx_gb || 0)));

        const opts = buildBaseLineOptions(unit);
        opts.scales.x.stacked = true;
        opts.scales.y.stacked = true;
        opts.plugins.tooltip.callbacks = {
            label: (ctx) => `${ctx.dataset.label}: ${Number(ctx.parsed.y || 0).toFixed(useMb ? 1 : 2)} ${unit}`
        };

        createOrUpdateChart('onuUsage', 'onuUsageChart', {
            type: 'bar',
            data: {
                labels: usage.map((u) => u.label),
                datasets: [
                    {
                        label: `Download (${unit})`,
                        data: rxSeries,
                        backgroundColor: 'rgba(2, 132, 199, 0.82)',
                        borderRadius: 4,
                        maxBarThickness: 28
                    },
                    {
                        label: `Upload (${unit})`,
                        data: txSeries,
                        backgroundColor: 'rgba(16, 185, 129, 0.82)',
                        borderRadius: 4,
                        maxBarThickness: 28
                    }
                ]
            },
            options: opts
        });
    }

    function renderOnuLaserHealthChart(opticalPayload) {
        const history = opticalPayload?.history || [];
        const hasValues = history.some(
            (h) => h.temperature !== null && h.temperature !== undefined ||
                h.voltage !== null && h.voltage !== undefined ||
                h.bias_current !== null && h.bias_current !== undefined
        );
        if (!history.length || !hasValues) {
            destroyChart('onuLaserHealth');
            setEmptyState('onuLaserHealthChart', 'No ONU transceiver Temp / Voltage / Bias samples recorded yet.');
            return;
        }
        setEmptyState('onuLaserHealthChart', null);
        const tf = opticalPayload?.timeframe || state.onuTimeframe;
        const labels = history.map((h) => formatIstTimestamp(h.created_at, tf));
        const colors = themeColors();
        const opts = buildBaseLineOptions('Temp (C) / Bias (mA)', {
            yVoltage: {
                type: 'linear',
                position: 'right',
                beginAtZero: false,
                suggestedMin: 3.1,
                suggestedMax: 3.5,
                title: { display: true, text: 'Voltage (V)', color: colors.tick, font: { size: 10 } },
                ticks: { color: colors.tick, maxTicksLimit: 5, font: { size: 10 }, callback: (v) => `${Number(v).toFixed(2)}V` },
                grid: { drawOnChartArea: false }
            }
        });
        opts.scales.y.beginAtZero = false;
        opts.scales.y.grace = '15%';
        opts.plugins.tooltip.callbacks = {
            label: (ctx) => {
                const v = ctx.parsed.y;
                if (v === null || v === undefined) return '';
                if (ctx.datasetIndex === 0) return `${ctx.dataset.label}: ${Number(v).toFixed(1)} °C`;
                if (ctx.datasetIndex === 1) return `${ctx.dataset.label}: ${Number(v).toFixed(1)} mA`;
                return `${ctx.dataset.label}: ${Number(v).toFixed(3)} V`;
            }
        };

        createOrUpdateChart('onuLaserHealth', 'onuLaserHealthChart', {
            type: 'line',
            data: {
                labels,
                datasets: [
                    {
                        label: 'Laser Temp (C)',
                        data: history.map((h) => h.temperature ?? null),
                        borderColor: '#ef4444',
                        backgroundColor: 'rgba(239, 68, 68, 0.1)',
                        fill: false,
                        tension: 0.25,
                        borderWidth: 2,
                        yAxisID: 'y',
                        pointRadius: history.length > 40 ? 0 : 2
                    },
                    {
                        label: 'Tx Bias (mA)',
                        data: history.map((h) => h.bias_current ?? null),
                        borderColor: '#8b5cf6',
                        backgroundColor: 'rgba(139, 92, 246, 0.1)',
                        fill: false,
                        tension: 0.25,
                        borderWidth: 2,
                        yAxisID: 'y',
                        pointRadius: history.length > 40 ? 0 : 2
                    },
                    {
                        label: 'Supply Voltage (V)',
                        data: history.map((h) => h.voltage ?? null),
                        borderColor: '#6d28d9',
                        backgroundColor: 'rgba(109, 40, 217, 0.1)',
                        fill: false,
                        tension: 0.25,
                        borderWidth: 2,
                        yAxisID: 'yVoltage',
                        pointRadius: history.length > 40 ? 0 : 2
                    }
                ]
            },
            options: opts
        });
    }

    async function loadOnuTrafficCharts(onuId, timeframe, granularity) {
        const targetId = onuId || state.lastOnuId || global.activeOnuId;
        if (!targetId) return;
        state.lastOnuId = targetId;
        if (timeframe) state.onuTimeframe = timeframe;
        if (granularity) state.onuUsageGranularity = granularity;

        setActiveButtons('#onuTrafficTimeframeGroup', 'data-tf', state.onuTimeframe);
        setActiveButtons('#onuUsageGranularityGroup', 'data-gran', state.onuUsageGranularity);

        const token = getAuthToken();
        try {
            const url = `/api/network/onus/${targetId}/traffic-history?timeframe=${encodeURIComponent(state.onuTimeframe)}&granularity=${encodeURIComponent(state.onuUsageGranularity)}`;
            const res = await fetch(url, {
                headers: token ? { 'Authorization': `Bearer ${token}` } : {}
            });
            if (!res.ok) return;
            const data = await res.json();
            updateOnuKpis(data.current || {}, data.usage || []);
            renderOnuSpeedChart(data.history || [], state.onuTimeframe);
            renderOnuPpsChart(data.history || [], state.onuTimeframe);
            renderOnuUsageChart(data.usage || []);
        } catch (err) {
            console.warn('ONU traffic chart load failed:', err);
        }
    }

    function populatePonSelector(ports, currentSelection) {
        const select = document.getElementById('ponChartPortSelect');
        if (!select) return;
        const desired = currentSelection || state.ponIndex || 'all';
        const existingOptions = Array.from(select.options).map((o) => o.value);
        const targetValues = ['all'].concat((ports || []).map((p) => String(p.pon_index)));
        if (JSON.stringify(existingOptions) !== JSON.stringify(targetValues)) {
            select.innerHTML = '<option value="all">All PON Ports (Aggregate)</option>';
            (ports || []).forEach((p) => {
                const opt = document.createElement('option');
                opt.value = String(p.pon_index);
                opt.textContent = p.name || `PON ${p.pon_index}`;
                select.appendChild(opt);
            });
        }
        select.value = targetValues.includes(String(desired)) ? String(desired) : 'all';
    }

    function updatePonChartKpis(history, totals) {
        const latest = history && history.length ? history[history.length - 1] : null;
        const elSpeed = document.getElementById('ponKpiLiveSpeed');
        const elUtil = document.getElementById('ponKpiUtil');
        const elData = document.getElementById('ponKpiTotalData');
        const elErr = document.getElementById('ponKpiErrors');
        if (elSpeed) {
            elSpeed.textContent = latest
                ? `${formatNumber(latest.down_speed_mbps, 2)} / ${formatNumber(latest.up_speed_mbps, 2)} Mbps`
                : '0.00 / 0.00 Mbps';
        }
        if (elUtil) {
            elUtil.textContent = latest
                ? `${formatNumber(latest.down_util_pct, 1)}% / ${formatNumber(latest.up_util_pct, 1)}%`
                : '0.0% / 0.0%';
        }
        if (elData) {
            const totalGb = Number(totals?.down_gb || 0) + Number(totals?.up_gb || 0);
            elData.textContent = `${totalGb.toFixed(2)} GB (D:${Number(totals?.down_gb || 0).toFixed(2)} / U:${Number(totals?.up_gb || 0).toFixed(2)})`;
        }
        if (elErr) {
            const crc = Number(totals?.crc_errors || 0);
            const drops = Number(totals?.drops || 0);
            const col = Number(totals?.collisions || 0);
            elErr.textContent = `CRC ${formatCompactInt(crc)} | Drops ${formatCompactInt(drops)} | Col ${formatCompactInt(col)}`;
        }
    }

    function renderPonSpeedUtilChart(history, timeframe) {
        if (!history || history.length === 0) {
            destroyChart('ponSpeedUtil');
            setEmptyState('ponSpeedUtilChart', 'No PON speed & utilization samples recorded yet.');
            return;
        }
        setEmptyState('ponSpeedUtilChart', null);
        const labels = history.map((h) => formatIstTimestamp(h.created_at, timeframe));
        const colors = themeColors();
        const ptR = history.length <= 16 ? 3 : 0;
        const opts = buildBaseLineOptions('Throughput', {
            yUtil: {
                type: 'linear',
                position: 'right',
                beginAtZero: true,
                suggestedMax: 100,
                title: { display: true, text: 'Utilization (%)', color: colors.tick, font: { size: 10 } },
                ticks: { color: colors.tick, maxTicksLimit: 6, font: { size: 10 }, callback: (v) => `${Math.round(v)}%` },
                grid: { drawOnChartArea: false }
            }
        });
        opts.scales.y.ticks.callback = (v) => formatRateTick(v);
        opts.plugins.tooltip.callbacks = {
            label: (ctx) => {
                const v = ctx.parsed.y;
                if (v === null || v === undefined) return '';
                if (ctx.dataset.yAxisID === 'yUtil') return `${ctx.dataset.label}: ${Number(v).toFixed(1)}%`;
                return `${ctx.dataset.label}: ${formatRateMbps(v)}`;
            }
        };

        createOrUpdateChart('ponSpeedUtil', 'ponSpeedUtilChart', {
            type: 'line',
            data: {
                labels,
                datasets: [
                    {
                        label: 'Downstream',
                        data: history.map((h) => h.down_speed_mbps ?? 0),
                        borderColor: '#8304f3',
                        backgroundColor: 'rgba(131, 4, 243, 0.10)',
                        fill: true,
                        cubicInterpolationMode: 'monotone',
                        tension: 0.08,
                        borderWidth: 2,
                        yAxisID: 'y',
                        pointRadius: ptR,
                        pointHoverRadius: 5,
                        order: 2
                    },
                    {
                        label: 'Upstream',
                        data: history.map((h) => h.up_speed_mbps ?? 0),
                        borderColor: '#10b981',
                        backgroundColor: 'rgba(16, 185, 129, 0.08)',
                        fill: true,
                        cubicInterpolationMode: 'monotone',
                        tension: 0.08,
                        borderWidth: 2,
                        yAxisID: 'y',
                        pointRadius: ptR,
                        pointHoverRadius: 5,
                        order: 2
                    },
                    {
                        label: 'Down Max Burst',
                        data: history.map((h) => h.down_max_mbps ?? null),
                        borderColor: '#f59e0b',
                        borderDash: [5, 4],
                        fill: false,
                        cubicInterpolationMode: 'monotone',
                        tension: 0.08,
                        borderWidth: 1.4,
                        yAxisID: 'y',
                        pointRadius: 0,
                        pointHoverRadius: 4,
                        order: 3
                    },
                    {
                        label: 'Up Max Burst',
                        data: history.map((h) => h.up_max_mbps ?? null),
                        borderColor: '#8b5cf6',
                        borderDash: [5, 4],
                        fill: false,
                        cubicInterpolationMode: 'monotone',
                        tension: 0.08,
                        borderWidth: 1.4,
                        yAxisID: 'y',
                        pointRadius: 0,
                        pointHoverRadius: 4,
                        order: 3
                    },
                    {
                        label: 'Down Util (%)',
                        data: history.map((h) => h.down_util_pct ?? 0),
                        borderColor: '#e11d48',
                        borderDash: [2, 3],
                        fill: false,
                        cubicInterpolationMode: 'monotone',
                        tension: 0.08,
                        borderWidth: 1.5,
                        yAxisID: 'yUtil',
                        pointRadius: 0,
                        pointHoverRadius: 4,
                        order: 1
                    },
                    {
                        label: 'Up Util (%)',
                        data: history.map((h) => h.up_util_pct ?? 0),
                        borderColor: '#14b8a6',
                        borderDash: [2, 3],
                        fill: false,
                        cubicInterpolationMode: 'monotone',
                        tension: 0.08,
                        borderWidth: 1.5,
                        yAxisID: 'yUtil',
                        pointRadius: 0,
                        pointHoverRadius: 4,
                        order: 1
                    }
                ]
            },
            options: opts
        });
    }

    function renderPonUsageMixChart(history, timeframe) {
        if (!history || history.length === 0) {
            destroyChart('ponUsageMix');
            setEmptyState('ponUsageMixChart', 'No PON data volume & packet mix intervals recorded yet.');
            return;
        }
        setEmptyState('ponUsageMixChart', null);
        const labels = history.map((h) => formatIstTimestamp(h.created_at, timeframe));
        const colors = themeColors();
        const ptR = history.length <= 16 ? 2.5 : 0;
        const opts = buildBaseLineOptions('Interval Data', {
            yPkts: {
                type: 'linear',
                position: 'right',
                beginAtZero: true,
                title: { display: true, text: 'Packets (Interval)', color: colors.tick, font: { size: 10 } },
                ticks: { color: colors.tick, maxTicksLimit: 6, font: { size: 10 }, callback: (v) => formatCompactInt(v) },
                grid: { drawOnChartArea: false }
            }
        });
        opts.scales.y.ticks.callback = (v) => formatVolumeTick(v);
        opts.plugins.tooltip.callbacks = {
            label: (ctx) => {
                const v = ctx.parsed.y;
                if (v === null || v === undefined) return '';
                if (ctx.dataset.yAxisID === 'yPkts') return `${ctx.dataset.label}: ${formatCompactInt(v)} pkts`;
                return `${ctx.dataset.label}: ${formatVolumeMb(v)}`;
            }
        };

        createOrUpdateChart('ponUsageMix', 'ponUsageMixChart', {
            type: 'bar',
            data: {
                labels,
                datasets: [
                    {
                        type: 'bar',
                        label: 'Down Data',
                        data: history.map((h) => h.down_mb ?? 0),
                        backgroundColor: 'rgba(131, 4, 243, 0.72)',
                        yAxisID: 'y',
                        borderRadius: 4,
                        maxBarThickness: 24,
                        order: 2
                    },
                    {
                        type: 'bar',
                        label: 'Up Data',
                        data: history.map((h) => h.up_mb ?? 0),
                        backgroundColor: 'rgba(16, 185, 129, 0.68)',
                        yAxisID: 'y',
                        borderRadius: 4,
                        maxBarThickness: 24,
                        order: 2
                    },
                    {
                        type: 'line',
                        label: 'Unicast Pkts',
                        data: history.map((h) => h.unicast_pkts ?? 0),
                        borderColor: '#a855f7',
                        fill: false,
                        cubicInterpolationMode: 'monotone',
                        tension: 0.08,
                        borderWidth: 1.8,
                        yAxisID: 'yPkts',
                        pointRadius: ptR,
                        pointHoverRadius: 4,
                        order: 1
                    },
                    {
                        type: 'line',
                        label: 'Broadcast Pkts',
                        data: history.map((h) => h.broadcast_pkts ?? 0),
                        borderColor: '#f59e0b',
                        fill: false,
                        cubicInterpolationMode: 'monotone',
                        tension: 0.08,
                        borderWidth: 1.8,
                        yAxisID: 'yPkts',
                        pointRadius: ptR,
                        pointHoverRadius: 4,
                        order: 1
                    },
                    {
                        type: 'line',
                        label: 'Multicast Pkts',
                        data: history.map((h) => h.multicast_pkts ?? 0),
                        borderColor: '#ec4899',
                        fill: false,
                        cubicInterpolationMode: 'monotone',
                        tension: 0.08,
                        borderWidth: 1.8,
                        yAxisID: 'yPkts',
                        pointRadius: ptR,
                        pointHoverRadius: 4,
                        order: 1
                    }
                ]
            },
            options: opts
        });
    }

    function renderPonErrorHealthChart(history, timeframe) {
        if (!history || history.length === 0) {
            destroyChart('ponErrorHealth');
            setEmptyState('ponErrorHealthChart', 'No PON CRC errors, drops, or collisions samples recorded yet.');
            return;
        }
        setEmptyState('ponErrorHealthChart', null);
        const labels = history.map((h) => formatIstTimestamp(h.created_at, timeframe));
        const opts = buildBaseLineOptions('Error / Drop Count');
        opts.scales.y.suggestedMax = 5;
        opts.scales.y.ticks.precision = 0;
        const ptR = history.length <= 16 ? 3 : 0;
        createOrUpdateChart('ponErrorHealth', 'ponErrorHealthChart', {
            type: 'line',
            data: {
                labels,
                datasets: [
                    {
                        label: 'CRC Errors',
                        data: history.map((h) => h.crc_errors ?? 0),
                        borderColor: '#ef4444',
                        backgroundColor: 'rgba(239, 68, 68, 0.12)',
                        fill: true,
                        tension: 0,
                        borderWidth: 2,
                        pointRadius: ptR,
                        pointHoverRadius: 5
                    },
                    {
                        label: 'Drops / Discards',
                        data: history.map((h) => h.drops ?? 0),
                        borderColor: '#f59e0b',
                        backgroundColor: 'rgba(245, 158, 11, 0.12)',
                        fill: true,
                        tension: 0,
                        borderWidth: 2,
                        pointRadius: ptR,
                        pointHoverRadius: 5
                    },
                    {
                        label: 'Collisions',
                        data: history.map((h) => h.collisions ?? 0),
                        borderColor: '#8b5cf6',
                        backgroundColor: 'rgba(139, 92, 246, 0.12)',
                        fill: true,
                        tension: 0,
                        borderWidth: 2,
                        pointRadius: ptR,
                        pointHoverRadius: 5
                    }
                ]
            },
            options: opts
        });
    }

    async function loadPonPerfCharts(oltId, options) {
        const targetOltId = oltId || state.lastOltId || global.currentOltId;
        if (!targetOltId) return;
        state.lastOltId = targetOltId;

        const opts = options || {};
        if (opts.timeframe) state.ponTimeframe = opts.timeframe;
        if (opts.ponIndex !== undefined && opts.ponIndex !== null) state.ponIndex = String(opts.ponIndex);
        const refresh = Boolean(opts.refresh);

        setActiveButtons('#ponPerfTimeframeGroup', 'data-tf', state.ponTimeframe);

        const token = getAuthToken();
        try {
            const url = `/api/network/olts/${targetOltId}/pon-performance-history?timeframe=${encodeURIComponent(state.ponTimeframe)}&pon_index=${encodeURIComponent(state.ponIndex)}&refresh=${refresh ? 'true' : 'false'}`;
            const res = await fetch(url, {
                headers: token ? { 'Authorization': `Bearer ${token}` } : {}
            });
            if (!res.ok) return;
            const data = await res.json();
            populatePonSelector(data.ports || [], data.pon_index || state.ponIndex);
            updatePonChartKpis(data.history || [], data.totals || {});
            renderPonSpeedUtilChart(data.history || [], state.ponTimeframe);
            renderPonUsageMixChart(data.history || [], state.ponTimeframe);
            renderPonErrorHealthChart(data.history || [], state.ponTimeframe);
        } catch (err) {
            console.warn('PON performance chart load failed:', err);
        }
    }

    function updateTheme() {
        const colors = themeColors();
        Object.values(state.charts).forEach((chart) => {
            if (!chart || !chart.options) return;
            if (chart.options.plugins?.legend?.labels) {
                chart.options.plugins.legend.labels.color = colors.legend;
            }
            if (chart.options.plugins?.tooltip) {
                chart.options.plugins.tooltip.backgroundColor = colors.tooltipBg;
            }
            if (chart.options.scales) {
                Object.values(chart.options.scales).forEach((scale) => {
                    if (scale.ticks) scale.ticks.color = colors.tick;
                    if (scale.title) scale.title.color = colors.tick;
                    if (scale.grid && scale.grid.color !== undefined) scale.grid.color = colors.grid;
                });
            }
            try {
                chart.update('none');
            } catch (_) { /* ignore */ }
        });
    }

    function setTokenProvider(fn) {
        state.tokenProvider = fn;
    }

    function renderOnuOpticalChart(opticalPayload, warnLimit = -27) {
        const history = opticalPayload?.history || [];
        const hasValues = history.some(
            (h) => h.rx_power_dbm !== null && h.rx_power_dbm !== undefined ||
                h.tx_power_dbm !== null && h.tx_power_dbm !== undefined ||
                h.olt_rx_power_dbm !== null && h.olt_rx_power_dbm !== undefined
        );
        if (!history.length || !hasValues) {
            destroyChart('onuOptical');
            setEmptyState('onuOpticalChart', 'No ONU optical Rx / Tx power samples recorded for this timeframe yet.');
            return;
        }
        setEmptyState('onuOpticalChart', null);
        const tf = opticalPayload?.timeframe || state.onuOpticalTimeframe;
        const labels = history.map((h) => formatIstTimestamp(h.created_at, tf));
        const opts = buildBaseLineOptions('Optical Power (dBm)');
        opts.scales.y.beginAtZero = false;
        opts.scales.y.suggestedMin = -35;
        opts.scales.y.suggestedMax = 5;
        opts.scales.y.ticks.callback = (v) => `${Number(v).toFixed(0)} dBm`;
        opts.plugins.tooltip.callbacks = {
            label: (ctx) => ctx.parsed.y !== null && ctx.parsed.y !== undefined
                ? `${ctx.dataset.label}: ${Number(ctx.parsed.y).toFixed(2)} dBm`
                : ''
        };
        const ptR = history.length <= 20 ? 2.5 : 0;
        const datasets = [
            {
                label: 'ONU Rx Power (dBm)',
                data: history.map((h) => h.rx_power_dbm ?? null),
                borderColor: '#ef4444',
                backgroundColor: 'rgba(239, 68, 68, 0.12)',
                fill: true,
                tension: 0.25,
                borderWidth: 2,
                pointRadius: ptR,
                pointHoverRadius: 5
            },
            {
                label: 'ONU Tx Power (dBm)',
                data: history.map((h) => h.tx_power_dbm ?? null),
                borderColor: '#10b981',
                backgroundColor: 'transparent',
                fill: false,
                tension: 0.25,
                borderWidth: 2,
                pointRadius: ptR,
                pointHoverRadius: 5
            },
            {
                label: `Warning Limit (${warnLimit} dBm)`,
                data: history.map(() => warnLimit),
                borderColor: 'rgba(245, 158, 11, 0.65)',
                borderDash: [5, 5],
                fill: false,
                borderWidth: 1.3,
                pointRadius: 0
            }
        ];
        if (history.some((h) => h.olt_rx_power_dbm !== null && h.olt_rx_power_dbm !== undefined)) {
            datasets.splice(2, 0, {
                label: 'OLT Rx Power (dBm)',
                data: history.map((h) => h.olt_rx_power_dbm ?? null),
                borderColor: '#8304f3',
                backgroundColor: 'transparent',
                fill: false,
                tension: 0.25,
                borderWidth: 1.8,
                pointRadius: ptR,
                pointHoverRadius: 5
            });
        }
        createOrUpdateChart('onuOptical', 'onuOpticalChart', {
            type: 'line',
            data: { labels, datasets },
            options: opts
        });
    }

    async function loadOnuOpticalChart(onuId, timeframe) {
        const targetId = onuId || state.lastOnuId || global.activeOnuId;
        if (!targetId) return null;
        state.lastOnuId = targetId;
        if (timeframe) state.onuOpticalTimeframe = timeframe;
        setActiveButtons('#onuOpticalTimeframeGroup', 'data-tf', state.onuOpticalTimeframe);
        const token = getAuthToken();
        try {
            const url = `/api/network/onus/${encodeURIComponent(targetId)}/optical-history?timeframe=${encodeURIComponent(state.onuOpticalTimeframe)}`;
            const res = await fetch(url, {
                headers: token ? { 'Authorization': `Bearer ${token}` } : {},
                credentials: 'include'
            });
            if (!res.ok) return null;
            const data = await res.json();
            const isEpon = String(data?.current?.pon_name || '').toUpperCase().startsWith('EPON');
            renderOnuOpticalChart(data, isEpon ? -25 : -27);
            renderOnuLaserHealthChart(data);
            return data;
        } catch (err) {
            console.warn('ONU optical history chart load failed:', err);
            return null;
        }
    }

    function renderOltHealthCharts(history, timeframe = '24h') {
        const rows = Array.isArray(history) ? history : [];
        if (!rows.length) {
            destroyChart('oltCpuMem');
            destroyChart('oltTempLatency');
            setEmptyState('oltCpuMemChart', 'No OLT CPU/Memory history recorded for this timeframe yet.');
            setEmptyState('oltTempLatencyChart', 'No OLT Temperature/Latency history recorded for this timeframe yet.');
            return;
        }
        setEmptyState('oltCpuMemChart', null);
        setEmptyState('oltTempLatencyChart', null);

        const labels = rows.map((h) => formatIstTimestamp(h.created_at, timeframe));
        const ptR = rows.length <= 20 ? 2.5 : 0;

        const optsCpu = buildBaseLineOptions('Usage (%)');
        optsCpu.scales.y.suggestedMax = 100;
        optsCpu.scales.y.ticks.callback = (v) => `${Math.round(v)}%`;
        optsCpu.plugins.tooltip.callbacks = {
            label: (ctx) => ctx.parsed.y != null ? `${ctx.dataset.label}: ${Number(ctx.parsed.y).toFixed(1)}%` : ''
        };
        createOrUpdateChart('oltCpuMem', 'oltCpuMemChart', {
            type: 'line',
            data: {
                labels,
                datasets: [
                    {
                        label: 'CPU Load (%)',
                        data: rows.map((h) => h.cpu_usage ?? null),
                        borderColor: '#8304f3',
                        backgroundColor: 'rgba(131, 4, 243, 0.14)',
                        fill: true,
                        tension: 0.25,
                        borderWidth: 2,
                        pointRadius: ptR,
                        pointHoverRadius: 5
                    },
                    {
                        label: 'Memory Usage (%)',
                        data: rows.map((h) => h.memory_usage ?? null),
                        borderColor: '#0ea5e9',
                        backgroundColor: 'rgba(14, 165, 233, 0.10)',
                        fill: true,
                        tension: 0.25,
                        borderWidth: 2,
                        pointRadius: ptR,
                        pointHoverRadius: 5
                    }
                ]
            },
            options: optsCpu
        });

        const colors = themeColors();
        const optsTemp = buildBaseLineOptions('Temp (C)', {
            yLatency: {
                type: 'linear',
                position: 'right',
                beginAtZero: true,
                grace: '15%',
                title: { display: true, text: 'Latency (ms)', color: colors.tick, font: { size: 10 } },
                ticks: { color: colors.tick, maxTicksLimit: 5, font: { size: 10 }, callback: (v) => `${Math.round(v)}ms` },
                grid: { drawOnChartArea: false }
            }
        });
        optsTemp.scales.y.ticks.callback = (v) => `${Math.round(v)}C`;
        optsTemp.plugins.tooltip.callbacks = {
            label: (ctx) => {
                const v = ctx.parsed.y;
                if (v == null) return '';
                return ctx.datasetIndex === 0
                    ? `${ctx.dataset.label}: ${Number(v).toFixed(1)} C`
                    : `${ctx.dataset.label}: ${Number(v).toFixed(2)} ms`;
            }
        };
        createOrUpdateChart('oltTempLatency', 'oltTempLatencyChart', {
            type: 'line',
            data: {
                labels,
                datasets: [
                    {
                        label: 'Chassis Temp (C)',
                        data: rows.map((h) => (h.temperature != null && h.temperature > 0 && h.temperature < 100) ? h.temperature : null),
                        borderColor: '#f59e0b',
                        backgroundColor: 'rgba(245, 158, 11, 0.10)',
                        fill: false,
                        tension: 0.25,
                        borderWidth: 2,
                        yAxisID: 'y',
                        pointRadius: ptR,
                        pointHoverRadius: 5
                    },
                    {
                        label: 'ICMP Latency (ms)',
                        data: rows.map((h) => h.response_time_ms ?? null),
                        borderColor: '#10b981',
                        backgroundColor: 'rgba(16, 185, 129, 0.10)',
                        fill: false,
                        tension: 0.25,
                        borderWidth: 2,
                        yAxisID: 'yLatency',
                        pointRadius: ptR,
                        pointHoverRadius: 5
                    }
                ]
            },
            options: optsTemp
        });
    }

    function renderPonLoadChart(ports) {
        const list = Array.isArray(ports) ? ports : [];
        if (!list.length) {
            destroyChart('oltPonLoad');
            setEmptyState('oltPonLoadChart', 'No PON ports discovered yet.');
            return;
        }
        setEmptyState('oltPonLoadChart', null);
        const labels = list.map((p, idx) => p.name || `PON ${p.port_id || idx + 1}`);
        const onlineData = list.map((p) => Number(p.online_onus ?? p.active_onus ?? 0));
        const offlineData = list.map((p) => {
            const reg = Number(p.registered_onus ?? p.total_onus ?? 0);
            const onl = Number(p.online_onus ?? p.active_onus ?? 0);
            return Math.max(0, reg - onl);
        });
        const opts = buildBaseLineOptions('ONUs');
        opts.scales.x.stacked = true;
        opts.scales.y.stacked = true;
        createOrUpdateChart('oltPonLoad', 'oltPonLoadChart', {
            type: 'bar',
            data: {
                labels,
                datasets: [
                    {
                        label: 'Online ONUs',
                        data: onlineData,
                        backgroundColor: 'rgba(16, 185, 129, 0.85)',
                        borderRadius: 4,
                        maxBarThickness: 28
                    },
                    {
                        label: 'Offline / LOS ONUs',
                        data: offlineData,
                        backgroundColor: 'rgba(239, 68, 68, 0.72)',
                        borderRadius: 4,
                        maxBarThickness: 28
                    }
                ]
            },
            options: opts
        });
    }

    function renderPonSfpBarChart(sfps) {
        const list = Array.isArray(sfps) ? sfps : [];
        if (!list.length) {
            destroyChart('ponSfpBar');
            setEmptyState('ponSfpBarChart', 'No PON SFP optical DDM readings returned.');
            return;
        }
        setEmptyState('ponSfpBarChart', null);
        const labels = list.map((s, idx) => s.name || `PON0/${s.pon_index || idx + 1}`);
        const colors = themeColors();
        const opts = buildBaseLineOptions('Tx (dBm) / Bias (mA)', {
            yTemp: {
                type: 'linear',
                position: 'right',
                beginAtZero: true,
                grace: '15%',
                title: { display: true, text: 'Temp (C)', color: colors.tick, font: { size: 10 } },
                ticks: { color: colors.tick, maxTicksLimit: 5, font: { size: 10 }, callback: (v) => `${Math.round(v)}C` },
                grid: { drawOnChartArea: false }
            }
        });
        createOrUpdateChart('ponSfpBar', 'ponSfpBarChart', {
            type: 'bar',
            data: {
                labels,
                datasets: [
                    {
                        label: 'SFP Tx Power (dBm)',
                        data: list.map((s) => s.tx_power_dbm ?? null),
                        backgroundColor: 'rgba(131, 4, 243, 0.82)',
                        borderRadius: 4,
                        yAxisID: 'y',
                        maxBarThickness: 24
                    },
                    {
                        label: 'Bias Current (mA)',
                        data: list.map((s) => s.bias_current_ma ?? null),
                        backgroundColor: 'rgba(14, 165, 233, 0.78)',
                        borderRadius: 4,
                        yAxisID: 'y',
                        maxBarThickness: 24
                    },
                    {
                        label: 'Temperature (C)',
                        data: list.map((s) => s.temperature_c ?? null),
                        type: 'line',
                        borderColor: '#f59e0b',
                        backgroundColor: '#f59e0b',
                        borderWidth: 2,
                        tension: 0.2,
                        yAxisID: 'yTemp'
                    }
                ]
            },
            options: opts
        });
    }

    global.OrbiOltCharts = {
        renderOnuOpticalChart,
        loadOnuOpticalChart,
        loadOnuTrafficCharts,
        renderOnuLaserHealthChart,
        loadPonPerfCharts,
        renderOltHealthCharts,
        renderPonLoadChart,
        renderPonSfpBarChart,
        updateTheme,
        setTokenProvider
    };
})(window);
