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

    function buildBaseLineOptions(yTitle, extraScales = {}) {
        const colors = themeColors();
        return {
            responsive: true,
            maintainAspectRatio: false,
            interaction: { mode: 'index', intersect: false },
            plugins: {
                legend: {
                    position: 'top',
                    labels: {
                        color: colors.legend,
                        usePointStyle: true,
                        boxWidth: 8,
                        font: { size: 11 }
                    }
                },
                tooltip: {
                    backgroundColor: colors.tooltipBg,
                    titleFont: { size: 11 },
                    bodyFont: { size: 11 }
                }
            },
            scales: Object.assign({
                x: {
                    ticks: { color: colors.tick, maxRotation: 0, autoSkip: true, maxTicksLimit: 8, font: { size: 10 } },
                    grid: { color: colors.grid, drawBorder: false }
                },
                y: {
                    beginAtZero: true,
                    title: { display: Boolean(yTitle), text: yTitle || '', color: colors.tick, font: { size: 10 } },
                    ticks: { color: colors.tick, font: { size: 10 } },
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
        createOrUpdateChart('onuSpeed', 'onuSpeedChart', {
            type: 'line',
            data: {
                labels,
                datasets: [
                    {
                        label: 'Download (Mbps)',
                        data: history.map((h) => h.rx_rate_mbps ?? 0),
                        borderColor: '#0284c7',
                        backgroundColor: 'rgba(2, 132, 199, 0.14)',
                        fill: true,
                        tension: 0.28,
                        borderWidth: 2,
                        pointRadius: history.length > 40 ? 0 : 2
                    },
                    {
                        label: 'Upload (Mbps)',
                        data: history.map((h) => h.tx_rate_mbps ?? 0),
                        borderColor: '#10b981',
                        backgroundColor: 'rgba(16, 185, 129, 0.12)',
                        fill: true,
                        tension: 0.28,
                        borderWidth: 2,
                        pointRadius: history.length > 40 ? 0 : 2
                    },
                    {
                        label: 'Peak Down Burst (Mbps)',
                        data: history.map((h) => h.rx_peak_mbps ?? null),
                        borderColor: '#f59e0b',
                        borderDash: [5, 4],
                        fill: false,
                        tension: 0.22,
                        borderWidth: 1.6,
                        pointRadius: 0
                    },
                    {
                        label: 'Peak Up Burst (Mbps)',
                        data: history.map((h) => h.tx_peak_mbps ?? null),
                        borderColor: '#8b5cf6',
                        borderDash: [5, 4],
                        fill: false,
                        tension: 0.22,
                        borderWidth: 1.6,
                        pointRadius: 0
                    }
                ]
            },
            options: buildBaseLineOptions('Mbps')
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
        createOrUpdateChart('onuPps', 'onuPpsChart', {
            type: 'line',
            data: {
                labels,
                datasets: [
                    {
                        label: 'Rx PPS',
                        data: history.map((h) => h.rx_pps ?? 0),
                        borderColor: '#2563eb',
                        backgroundColor: 'rgba(37, 99, 235, 0.12)',
                        fill: true,
                        tension: 0.25,
                        borderWidth: 2,
                        pointRadius: history.length > 40 ? 0 : 2
                    },
                    {
                        label: 'Tx PPS',
                        data: history.map((h) => h.tx_pps ?? 0),
                        borderColor: '#14b8a6',
                        backgroundColor: 'rgba(20, 184, 166, 0.10)',
                        fill: true,
                        tension: 0.25,
                        borderWidth: 2,
                        pointRadius: history.length > 40 ? 0 : 2
                    },
                    {
                        label: 'Peak Rx PPS',
                        data: history.map((h) => h.rx_peak_pps ?? null),
                        borderColor: '#f97316',
                        borderDash: [4, 4],
                        fill: false,
                        tension: 0.2,
                        borderWidth: 1.5,
                        pointRadius: 0
                    },
                    {
                        label: 'Peak Tx PPS',
                        data: history.map((h) => h.tx_peak_pps ?? null),
                        borderColor: '#ec4899',
                        borderDash: [4, 4],
                        fill: false,
                        tension: 0.2,
                        borderWidth: 1.5,
                        pointRadius: 0
                    }
                ]
            },
            options: buildBaseLineOptions('Packets / sec')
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

        createOrUpdateChart('onuUsage', 'onuUsageChart', {
            type: 'bar',
            data: {
                labels: usage.map((u) => u.label),
                datasets: [
                    {
                        label: `Download (${unit})`,
                        data: rxSeries,
                        backgroundColor: 'rgba(2, 132, 199, 0.82)',
                        borderRadius: 3
                    },
                    {
                        label: `Upload (${unit})`,
                        data: txSeries,
                        backgroundColor: 'rgba(16, 185, 129, 0.82)',
                        borderRadius: 3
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
                title: { display: true, text: 'Voltage (V)', color: colors.tick, font: { size: 10 } },
                ticks: { color: colors.tick, font: { size: 10 } },
                grid: { drawOnChartArea: false }
            }
        });
        opts.scales.y.beginAtZero = false;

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
                        borderColor: '#0ea5e9',
                        backgroundColor: 'rgba(14, 165, 233, 0.1)',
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
        const opts = buildBaseLineOptions('Throughput (Mbps)', {
            yUtil: {
                type: 'linear',
                position: 'right',
                beginAtZero: true,
                suggestedMax: 100,
                title: { display: true, text: 'Utilization (%)', color: colors.tick, font: { size: 10 } },
                ticks: { color: colors.tick, font: { size: 10 } },
                grid: { drawOnChartArea: false }
            }
        });

        createOrUpdateChart('ponSpeedUtil', 'ponSpeedUtilChart', {
            type: 'line',
            data: {
                labels,
                datasets: [
                    {
                        label: 'Downstream (Mbps)',
                        data: history.map((h) => h.down_speed_mbps ?? 0),
                        borderColor: '#0284c7',
                        backgroundColor: 'rgba(2, 132, 199, 0.14)',
                        fill: true,
                        tension: 0.25,
                        borderWidth: 2,
                        yAxisID: 'y',
                        pointRadius: history.length > 40 ? 0 : 2
                    },
                    {
                        label: 'Upstream (Mbps)',
                        data: history.map((h) => h.up_speed_mbps ?? 0),
                        borderColor: '#10b981',
                        backgroundColor: 'rgba(16, 185, 129, 0.12)',
                        fill: true,
                        tension: 0.25,
                        borderWidth: 2,
                        yAxisID: 'y',
                        pointRadius: history.length > 40 ? 0 : 2
                    },
                    {
                        label: 'Down Max Burst (Mbps)',
                        data: history.map((h) => h.down_max_mbps ?? null),
                        borderColor: '#f59e0b',
                        borderDash: [5, 4],
                        fill: false,
                        tension: 0.2,
                        borderWidth: 1.5,
                        yAxisID: 'y',
                        pointRadius: 0
                    },
                    {
                        label: 'Up Max Burst (Mbps)',
                        data: history.map((h) => h.up_max_mbps ?? null),
                        borderColor: '#8b5cf6',
                        borderDash: [5, 4],
                        fill: false,
                        tension: 0.2,
                        borderWidth: 1.5,
                        yAxisID: 'y',
                        pointRadius: 0
                    },
                    {
                        label: 'Down Util (%)',
                        data: history.map((h) => h.down_util_pct ?? 0),
                        borderColor: '#e11d48',
                        borderDash: [2, 3],
                        fill: false,
                        tension: 0.2,
                        borderWidth: 1.6,
                        yAxisID: 'yUtil',
                        pointRadius: 0
                    },
                    {
                        label: 'Up Util (%)',
                        data: history.map((h) => h.up_util_pct ?? 0),
                        borderColor: '#14b8a6',
                        borderDash: [2, 3],
                        fill: false,
                        tension: 0.2,
                        borderWidth: 1.6,
                        yAxisID: 'yUtil',
                        pointRadius: 0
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
        const opts = buildBaseLineOptions('Interval Data (MB)', {
            yPkts: {
                type: 'linear',
                position: 'right',
                beginAtZero: true,
                title: { display: true, text: 'Packets (Interval)', color: colors.tick, font: { size: 10 } },
                ticks: { color: colors.tick, font: { size: 10 } },
                grid: { drawOnChartArea: false }
            }
        });

        createOrUpdateChart('ponUsageMix', 'ponUsageMixChart', {
            type: 'bar',
            data: {
                labels,
                datasets: [
                    {
                        type: 'bar',
                        label: 'Down Data (MB)',
                        data: history.map((h) => h.down_mb ?? 0),
                        backgroundColor: 'rgba(2, 132, 199, 0.72)',
                        yAxisID: 'y',
                        borderRadius: 2
                    },
                    {
                        type: 'bar',
                        label: 'Up Data (MB)',
                        data: history.map((h) => h.up_mb ?? 0),
                        backgroundColor: 'rgba(16, 185, 129, 0.72)',
                        yAxisID: 'y',
                        borderRadius: 2
                    },
                    {
                        type: 'line',
                        label: 'Unicast Pkts',
                        data: history.map((h) => h.unicast_pkts ?? 0),
                        borderColor: '#6366f1',
                        fill: false,
                        tension: 0.2,
                        borderWidth: 1.8,
                        yAxisID: 'yPkts',
                        pointRadius: 0
                    },
                    {
                        type: 'line',
                        label: 'Broadcast Pkts',
                        data: history.map((h) => h.broadcast_pkts ?? 0),
                        borderColor: '#f59e0b',
                        fill: false,
                        tension: 0.2,
                        borderWidth: 1.8,
                        yAxisID: 'yPkts',
                        pointRadius: 0
                    },
                    {
                        type: 'line',
                        label: 'Multicast Pkts',
                        data: history.map((h) => h.multicast_pkts ?? 0),
                        borderColor: '#ec4899',
                        fill: false,
                        tension: 0.2,
                        borderWidth: 1.8,
                        yAxisID: 'yPkts',
                        pointRadius: 0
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
        createOrUpdateChart('ponErrorHealth', 'ponErrorHealthChart', {
            type: 'line',
            data: {
                labels,
                datasets: [
                    {
                        label: 'CRC Errors',
                        data: history.map((h) => h.crc_errors ?? 0),
                        borderColor: '#ef4444',
                        backgroundColor: 'rgba(239, 68, 68, 0.14)',
                        fill: true,
                        tension: 0.2,
                        borderWidth: 2,
                        pointRadius: history.length > 40 ? 0 : 2
                    },
                    {
                        label: 'Drops / Discards',
                        data: history.map((h) => h.drops ?? 0),
                        borderColor: '#f59e0b',
                        backgroundColor: 'rgba(245, 158, 11, 0.14)',
                        fill: true,
                        tension: 0.2,
                        borderWidth: 2,
                        pointRadius: history.length > 40 ? 0 : 2
                    },
                    {
                        label: 'Collisions',
                        data: history.map((h) => h.collisions ?? 0),
                        borderColor: '#8b5cf6',
                        backgroundColor: 'rgba(139, 92, 246, 0.14)',
                        fill: true,
                        tension: 0.2,
                        borderWidth: 2,
                        pointRadius: history.length > 40 ? 0 : 2
                    }
                ]
            },
            options: buildBaseLineOptions('Error / Drop Delta')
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

    global.OrbiOltCharts = {
        loadOnuTrafficCharts,
        renderOnuLaserHealthChart,
        loadPonPerfCharts,
        updateTheme,
        setTokenProvider
    };
})(window);
