auth.protectPage(['network', 'admin']);

let currentOltId = null;
let currentOltData = null;
let selectedPonId = null;
let activeOnuId = null;
let onuChart = null;
let oltsList = [];
let onusListCache = [];
let fleetOnusCache = [];

let currentFleetFilter = 'ALL';
let currentVendorFilter = '';
let oltFilterDrawer = null;

function isValidIpv4(ip) {
    if (!ip) return false;
    const parts = ip.trim().split('.');
    if (parts.length !== 4) return false;
    return parts.every(p => {
        const n = Number(p);
        return !isNaN(n) && n >= 0 && n <= 255 && String(n) === p;
    });
}

function togglePasswordVisibility(inputId, btn) {
    const el = document.getElementById(inputId);
    if (!el) return;
    const isPass = el.type === 'password';
    el.type = isPass ? 'text' : 'password';
    if (btn) {
        const icon = btn.querySelector('i');
        if (icon) icon.className = isPass ? 'bi bi-eye-slash' : 'bi bi-eye';
    }
}

function validateDeleteOltNameInput() {
    const input = document.getElementById('deleteOltConfirmInput');
    const btn = document.getElementById('btnConfirmDeleteOlt');
    const targetName = (document.getElementById('deleteOltName')?.textContent || '').trim();
    if (input && btn) {
        btn.disabled = input.value.trim() !== targetName;
    }
}

function getOltWebGuiUrl(olt) {
    if (!olt || !olt.ip_address) return '#';
    const host = olt.ip_address;
    const port = olt.management_port || olt.web_gui_port;
    const isHttp = (port == 80 || port == 8080 || port == 8888 || olt.web_protocol === 'http');
    const proto = isHttp ? 'http' : 'https';
    if (!port || port == 443 || port == 80 || port == 22) {
        return `${proto}://${host}/action/login.html`;
    } else {
        return `${proto}://${host}:${port}/action/login.html`;
    }
}

document.addEventListener('DOMContentLoaded', async () => {
    if (window.OrbiOltSubnav) OrbiOltSubnav.render('oltSubnavMount', 'fleet');
    const user = (typeof auth.getCurrentUser === 'function') ? auth.getCurrentUser() : (auth.currentUser || null);
    if (user) document.getElementById('userName').textContent = user.name || 'Network Admin';

    // Wire auto IP:port extraction for Add and Edit OLT modals
    const addForm = document.getElementById('addOLTForm');
    if (addForm) wireIpPortAutoSplit(addForm.querySelector('input[name="ip_address"]'), addForm.querySelector('input[name="management_port"]'), addForm.querySelector('input[name="snmp_port"]'));
    const editForm = document.getElementById('editOLTForm');
    if (editForm) wireIpPortAutoSplit(document.getElementById('editIp'), document.getElementById('editMgmtPort'), document.getElementById('editSnmpPort'));

    // Initialize Connected ONUs table controls (column visibility, page size, optional admin thresholds)
    if (typeof initOnuTableEnhancements === 'function') {
        initOnuTableEnhancements();
    }

    // Smooth Tab switch handler using Bootstrap native shown.bs.tab (Defect 472)
    document.querySelectorAll('#oltTab button[data-bs-toggle="tab"]').forEach(tabEl => {
        tabEl.addEventListener('shown.bs.tab', (event) => {
            if (tabEl.id === 'overview-tab') {
                loadHealthMetrics('24h');
                loadOltDowntimeHistory();
                checkOltMassOutage();
            } else if (tabEl.id === 'pons-tab') {
                if (typeof currentOnuMacMode !== 'undefined' && currentOnuMacMode === 'mac') {
                    if (typeof currentMacViewMode !== 'undefined' && currentMacViewMode === 'offline') {
                        loadOfflineMacTable();
                    } else {
                        loadActiveOltMacTable();
                    }
                } else {
                    loadPonAndOnus();
                }
            } else if (tabEl.id === 'sfps-tab') {
                loadSfpsTab();
            } else if (tabEl.id === 'interfaces-tab') {
                loadInterfaces();
            } else if (tabEl.id === 'alarms-tab') {
                loadAlarms();
                loadOltDowntimeHistory();
            }
        });
    });

    // Real-Time WebSocket Push Integration (Defect 473)
    try {
        if (typeof io !== 'undefined') {
            const socketUrl = window.__SOCKET_URL__ || window.API_BASE_URL || window.location.origin;
            const socket = (typeof initSocketIO === 'function') ?
                initSocketIO(() => console.log('OLT Real-Time WebSockets Connected')) :
                io(socketUrl, { transports: ['polling', 'websocket'], reconnection: true, timeout: 10000 });
            if (typeof initSocketIO !== 'function') {
                socket.on('connect', () => console.log('OLT Real-Time WebSockets Connected'));
                socket.on('connect_error', (err) => console.warn('Socket.IO notice:', err && err.message ? err.message : err));
            }
            socket.on('mass_outage_alert', (data) => {
                if (typeof Toast !== 'undefined' && Toast.error) {
                    Toast.error(`[MASS POWER OUTAGE] ${data.message || 'Multiple ONUs Power Cut detected!'}`);
                }
                checkOltMassOutage();
                loadOltDowntimeHistory();
                loadPonAndOnus();
            });
            socket.on('mass_outage_resolved', () => {
                checkOltMassOutage();
            });
            socket.on('olt_down_alert', (data) => {
                if (typeof Toast !== 'undefined' && Toast.error) {
                    Toast.error(`[OLT OFFLINE] ${data.olt_name || 'OLT'} went OFFLINE!`);
                }
                loadOltDowntimeHistory();
                refreshCurrentOLT();
            });
            socket.on('new_alarm', (alarm) => {
                if (typeof Toast !== 'undefined' && Toast.warning) {
                    Toast.warning(`[ALARM] ${alarm.severity ? alarm.severity.toUpperCase() : 'ALERT'}: ${alarm.message || ''}`);
                }
                loadAlarms();
            });
            socket.on('alarm_resolved', () => {
                loadAlarms();
            });
            socket.on('device_status_change', (data) => {
                loadDevicesDropdown();
                if (currentOltId && (!data || !data.olt_id || data.olt_id == currentOltId)) {
                    refreshCurrentOLT();
                }
            });
            socket.on('olt_status_changed', (data) => {
                if (currentOltId && (!data || !data.olt_id || data.olt_id == currentOltId)) {
                    refreshCurrentOLT();
                }
            });
            socket.on('olt_health_changed', (data) => {
                if (currentOltId && data && data.olt_id == currentOltId) {
                    if (document.getElementById('gaugeCpu') && data.cpu_usage != null) {
                        document.getElementById('gaugeCpu').textContent = `${data.cpu_usage}%`;
                        // Defect 474: Allow idle 0% display without forcing 2%
                        document.getElementById('barCpu').style.width = `${Math.min(100, Math.max(0, data.cpu_usage))}%`;
                    }
                    if (document.getElementById('gaugeMem') && data.memory_usage != null) {
                        document.getElementById('gaugeMem').textContent = `${data.memory_usage}%`;
                        document.getElementById('barMem').style.width = `${Math.min(100, Math.max(0, data.memory_usage))}%`;
                    }
                    if (document.getElementById('gaugeTemp') && data.temperature != null) {
                        document.getElementById('gaugeTemp').textContent = `${data.temperature}Â°C`;
                        // Defect 475: Scale temperature properly on a 0-100 range
                        document.getElementById('barTemp').style.width = `${Math.min(100, Math.max(0, data.temperature))}%`;
                    }
                    if (document.getElementById('gaugeLatency') && data.last_response_time_ms != null) {
                        document.getElementById('gaugeLatency').textContent = `${data.last_response_time_ms} ms`;
                    }
                    if (data.uptime_formatted || data.uptime_days != null) {
                        const upStr = (data.uptime_formatted && data.uptime_formatted !== '0s') ? data.uptime_formatted : (data.uptime_days ? `${data.uptime_days}d` : '--');
                        const elUp = document.getElementById('gaugeUptime');
                        if (elUp) elUp.textContent = upStr;
                        const elInfoUp = document.getElementById('infoUptime');
                        if (elInfoUp) elInfoUp.textContent = upStr;
                    }
                    loadHealthMetrics('24h');
                }
            });
            socket.on('pon_status_changed', (data) => {
                if (currentOltId && (!data || !data.olt_id || data.olt_id == currentOltId)) {
                    loadPonAndOnus();
                }
            });
            socket.on('onu_status_changed', (data) => {
                if (currentOltId && (!data || !data.olt_id || data.olt_id == currentOltId)) {
                    loadPonAndOnus();
                }
            });
            socket.on('customer_status_changed', (data) => {
                if (currentOltId && (!data || !data.olt_id || data.olt_id == currentOltId)) {
                    loadPonAndOnus();
                }
            });
        }
    } catch (sockErr) {
        console.warn('SocketIO init warning:', sockErr);
    }

    // Defect 487: Theme change updates Chart.js axis tick and grid colors
    window.addEventListener('themechanged', (e) => {
        const isDark = (e.detail && e.detail.theme === 'dark') || document.documentElement.getAttribute('data-theme') === 'dark';
        const tickColor = isDark ? '#94a3b8' : '#64748b';
        const gridColor = isDark ? 'rgba(255, 255, 255, 0.08)' : 'rgba(0, 0, 0, 0.06)';

        [_ponOpticalChartInstance, onuChart].forEach(ch => {
            if (ch && ch.options && ch.options.scales) {
                if (ch.options.scales.x) {
                    if (ch.options.scales.x.ticks) ch.options.scales.x.ticks.color = tickColor;
                    if (ch.options.scales.x.grid) ch.options.scales.x.grid.color = gridColor;
                }
                if (ch.options.scales.y) {
                    if (ch.options.scales.y.ticks) ch.options.scales.y.ticks.color = tickColor;
                    if (ch.options.scales.y.grid) ch.options.scales.y.grid.color = gridColor;
                }
                ch.update();
            }
        });
        if (window.OrbiOltCharts && window.OrbiOltCharts.updateTheme) {
            window.OrbiOltCharts.updateTheme(isDark);
        }
    });

    // Defect 491: Pause periodic background poll timers when browser tab is inactive
    let _tabHiddenPaused = false;
    document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'hidden') {
            if (_fleetPollTimer) {
                clearInterval(_fleetPollTimer);
                _fleetPollTimer = null;
                _tabHiddenPaused = true;
            }
        } else if (_tabHiddenPaused) {
            _tabHiddenPaused = false;
            loadDevicesDropdown();
        }
    });

    await loadDevicesDropdown();
});

function isEponDevice(o) {
    if (!o) return false;
    const dt = (o.device_type || '').toLowerCase();
    if (dt.includes('epon') || dt.includes('gepon')) return true;
    if (dt.includes('gpon')) return false;
    const name = (o.name || '').toUpperCase();
    if (name.includes('EPON') || name.includes('GEPON')) return true;
    if (name.includes('GPON')) return false;
    const model = (o.model || '').toUpperCase();
    if (model.includes('EPON') || model.includes('GEPON') || model.includes('1600D') || model.includes('FD1104') || model.includes('FD1208')) return true;
    return false;
}

let currentArchFilter = 'ALL'; // 'ALL', 'GPON', 'EPON'

function updateOltHeadingLabels(arch) {
    const badge = document.getElementById('archActiveViewBadge');
    if (badge) {
        if (arch === 'GPON') {
            badge.innerHTML = `<i class="bi bi-lightning-charge me-1 text-success"></i>Viewing: <strong>GPON Fleet Only</strong>`;
        } else if (arch === 'EPON') {
            badge.innerHTML = `<i class="bi bi-cpu me-1 text-info"></i>Viewing: <strong>EPON Fleet Only</strong>`;
        } else {
            badge.innerHTML = `<i class="bi bi-layers me-1 text-secondary"></i>Viewing: <strong>All Architectures</strong>`;
        }
    }

    const headingTitleEl = document.getElementById('fleetHeadingTitle');
    const headingSubtitleEl = document.getElementById('fleetHeadingSubtitle');
    if (headingTitleEl) {
        if (arch === 'GPON') {
            headingTitleEl.textContent = 'GPON Fleet Operations Center';
            if (headingSubtitleEl) headingSubtitleEl.textContent = 'GPON Optical Distribution Network & 2.488G / 1.244G Transceiver Infrastructure';
        } else if (arch === 'EPON') {
            headingTitleEl.textContent = 'EPON Fleet Operations Center';
            if (headingSubtitleEl) headingSubtitleEl.textContent = 'EPON 1.25G Symmetric Optical Network & CTC Telecom Chassis Infrastructure';
        } else {
            headingTitleEl.textContent = 'NOC Fleet Operations Center';
            if (headingSubtitleEl) headingSubtitleEl.textContent = 'Simultaneous Real-Time Telemetry & Optical Diagnostics Across All Fleet Chassis';
        }
    }
}

function setArchFilter(arch, btn) {
    currentArchFilter = arch;
    if (oltFilterDrawer) oltFilterDrawer.set('arch', arch, false);
    updateOltHeadingLabels(arch);
    renderFleetView(oltsList);
}

let _onuStatusChartInstance = null;
let _ponOpticalChartInstance = null;

function selectOltTab(tabName) {
    const t = String(tabName || 'overview').toLowerCase();
    const q = currentOltId ? ('?id=' + encodeURIComponent(currentOltId)) : '';
    if (t === 'pons' || t === 'onus') { window.location.href = 'olt-onus.html' + q; return; }
    if (t === 'mactable') { window.location.href = 'olt-macs.html' + q; return; }
    if (t === 'sfps' || t === 'interfaces') { window.location.href = 'olt-optics.html' + q; return; }
    if (t === 'alarms') { window.location.href = 'olt-tools.html' + q + '#alarmsSection'; return; }
}

function renderBreadcrumbOltSwitcher() {
    const dropdownList = document.getElementById('breadcrumbOltDropdownList');
    const activeLabel = document.getElementById('breadcrumbActiveOlt');
    const isFleetView = document.getElementById('oltFleetView')?.style.display !== 'none';

    // Defect 466 & 467: Strict ground truth, zero fake preview fleet data
    const listToRender = (oltsList && oltsList.length > 0) ? oltsList : [];

    if (isFleetView) {
        if (activeLabel) activeLabel.textContent = `Fleet Operations (${listToRender.length})`;
    } else {
        const activeOlt = listToRender.find(o => String(o.id) === String(currentOltId));
        if (activeLabel && activeOlt) {
            activeLabel.textContent = activeOlt.name;
        } else if (activeLabel) {
            activeLabel.textContent = currentOltId ? `OLT #${currentOltId}` : 'OLT Diagnostics';
        }
    }

    if (!dropdownList) return;

    if (!listToRender.length) {
        dropdownList.innerHTML = `
            <li class="px-3 py-2 text-muted small">
                <i class="bi bi-info-circle me-1"></i>No OLT devices configured
            </li>
        `;
        return;
    }

    let dropHtml = `
        <li class="px-2 py-1 border-bottom d-flex align-items-center justify-content-between">
            <span class="text-muted fw-bold text-uppercase" style="font-size: 0.60rem;">Switch OLT Chassis (${listToRender.length})</span>
            <button class="btn btn-xs btn-outline-primary py-0 px-1 rounded" onclick="showOltFleetView()" style="font-size: 0.62rem;">
                <i class="bi bi-grid-fill me-1"></i>Fleet View
            </button>
        </li>
    `;

    listToRender.forEach(o => {
        const isSelected = !isFleetView && String(currentOltId) === String(o.id);
        const isOnline = o.status === 'ONLINE' || o.status === 'PING_UNAVAILABLE';
        const isOffline = o.status === 'OFFLINE';
        const isWarn = o.status === 'WARNING' || o.status === 'DEGRADED' || o.status === 'MAINTENANCE';

        let dotColor = '#10b981';
        if (isOffline) dotColor = '#ef4444';
        else if (isWarn) dotColor = '#f59e0b';

        const archTag = isEponDevice(o) ? 'EPON' : 'GPON';
        const ipDisp = (o.management_port && o.management_port != 80 && o.management_port != 443) ? `${o.ip_address}:${o.management_port}` : ((o.snmp_port && o.snmp_port != 161) ? `${o.ip_address}:${o.snmp_port}` : o.ip_address);

        dropHtml += `
            <li>
                <button type="button" class="dropdown-item d-flex align-items-center justify-content-between py-1 px-2.5 ${isSelected ? 'active bg-primary text-white' : ''}" onclick="selectOlt('${o.id}')">
                    <div class="d-flex align-items-center gap-1.5 min-w-0">
                        <span class="rounded-circle flex-shrink-0" style="width: 6px; height: 6px; background: ${isSelected ? '#ffffff' : dotColor};"></span>
                        <strong class="text-truncate" style="font-size: 0.72rem;">${escapeHtml(o.name)}</strong>
                        <span class="badge ${isSelected ? 'bg-white text-dark' : 'bg-light text-secondary border'} py-0 px-1 font-monospace" style="font-size: 0.56rem;">${archTag}</span>
                    </div>
                    <span class="font-monospace ${isSelected ? 'text-white-50' : 'text-muted'} ms-2 flex-shrink-0" style="font-size: 0.64rem;">${escapeHtml(ipDisp)}</span>
                </button>
            </li>
        `;
    });

    dropHtml += `
        <li class="border-top mt-1 pt-1 px-2 pb-1 text-end">
            <button class="btn btn-xs btn-outline-success py-0 px-2 rounded w-100 d-inline-flex align-items-center justify-content-center gap-1" data-bs-toggle="modal" data-bs-target="#addOLTModal" style="font-size: 0.65rem;">
                <i class="bi bi-plus-lg"></i>Add New OLT
            </button>
        </li>
    `;

    dropdownList.innerHTML = dropHtml;
}

// Defect 489: Calculate offline duration formatted string
function calcOfflineDuration(lastSeenVal) {
    if (!lastSeenVal) return 'Unknown duration';
    const lastDate = new Date(lastSeenVal);
    if (isNaN(lastDate.getTime())) return 'Unknown duration';
    const now = new Date();
    const diffMs = Math.max(0, now.getTime() - lastDate.getTime());
    const diffMins = Math.floor(diffMs / 60000);
    if (diffMins < 1) return '< 1 min';
    if (diffMins < 60) return `${diffMins}m`;
    const diffHours = Math.floor(diffMins / 60);
    const remMins = diffMins % 60;
    if (diffHours < 24) return `${diffHours}h ${remMins}m`;
    const diffDays = Math.floor(diffHours / 24);
    const remHours = diffHours % 24;
    return `${diffDays}d ${remHours}h`;
}

function renderFleetCardsStrip() {
    renderBreadcrumbOltSwitcher();
    const strip = document.getElementById('multiOltCardsStrip');
    if (strip) strip.innerHTML = '';
}

function updateHeroKpiCards(olt) {
    if (!olt) return;

    const total = olt.total_onus != null ? olt.total_onus : ((olt.online_onus || 0) + (olt.offline_onus || 0) + (olt.los_onus || 0));
    const online = olt.online_onus != null ? olt.online_onus : 0;
    const offline = olt.offline_onus != null ? olt.offline_onus : 0;
    const los = olt.los_onus != null ? olt.los_onus : 0;

    const onlinePct = total > 0 ? ((online / total) * 100).toFixed(1) : '0';
    const offlinePct = total > 0 ? ((offline / total) * 100).toFixed(1) : '0';
    const losPct = total > 0 ? ((los / total) * 100).toFixed(1) : '0';

    const elTotal = document.getElementById('heroTotalOnus');
    if (elTotal) elTotal.textContent = total;
    const elOnline = document.getElementById('heroOnlineOnus');
    if (elOnline) elOnline.textContent = online;
    const elOnlinePct = document.getElementById('heroOnlinePct');
    if (elOnlinePct) elOnlinePct.textContent = `${onlinePct}%`;
    const elOffline = document.getElementById('heroOfflineOnus');
    if (elOffline) elOffline.textContent = offline;
    const elOfflinePct = document.getElementById('heroOfflinePct');
    if (elOfflinePct) elOfflinePct.textContent = `${offlinePct}%`;
    const elLos = document.getElementById('heroLosOnus');
    if (elLos) elLos.textContent = los;
    const elLosPct = document.getElementById('heroLosPct');
    if (elLosPct) elLosPct.textContent = `${losPct}%`;

    const latVal = olt.last_response_time_ms != null ? olt.last_response_time_ms : 0;
    const elLat = document.getElementById('heroLatency');
    if (elLat) elLat.textContent = `${latVal} ms`;

    const elLatBadge = document.getElementById('heroLatencyBadge');
    if (elLatBadge) {
        elLatBadge.className = 'd-none';
        elLatBadge.style.display = 'none';
    }

    const upVal = olt.uptime_formatted && olt.uptime_formatted !== '0s' ? olt.uptime_formatted : (olt.uptime_days ? `${olt.uptime_days}d` : '0s');
    const elUp = document.getElementById('heroUptime');
    if (elUp) elUp.textContent = upVal;

    const elModel = document.getElementById('heroModelName');
    if (elModel) {
        elModel.textContent = olt.model || (isEponDevice(olt) ? 'SYROTECH EPON 1U' : 'SYROTECH GPON 1U');
    }
    const elRackBrand = document.getElementById('rackHeaderBrand');
    if (elRackBrand) {
        elRackBrand.textContent = isEponDevice(olt) ? 'SYROTECH EPON 1U' : 'SYROTECH GPON 1U';
    }
    const elTitle = document.getElementById('oltTitle');
    if (elTitle) elTitle.textContent = olt.name || 'OLT Diagnostics';

    const isOnline = olt.status === 'ONLINE' || olt.status === 'PING_UNAVAILABLE';
    const isOffline = olt.status === 'OFFLINE';
    const statusText = isOnline ? 'ONLINE' : (isOffline ? 'OFFLINE' : (olt.status || 'UNKNOWN'));
    const statusPillClass = isOnline ? 'status-pill-success' : (isOffline ? 'status-pill-danger' : 'status-pill-warning');

    const elPill = document.getElementById('infoStatusPill');
    if (elPill) elPill.className = `status-pill ${statusPillClass}`;
    const elStatusText = document.getElementById('infoStatusText');
    if (elStatusText) elStatusText.textContent = statusText;

    // Defect 489: Display offline duration in status banner
    const durBadge = document.getElementById('infoOfflineDurationBadge');
    const durText = document.getElementById('infoOfflineDurationText');
    if (durBadge && durText) {
        if (isOffline) {
            durBadge.classList.remove('d-none');
            durBadge.style.display = 'inline-flex';
            durText.textContent = calcOfflineDuration(olt.last_seen || olt.last_poll_time || olt.updated_at);
        } else {
            durBadge.classList.add('d-none');
            durBadge.style.display = 'none';
        }
    }

    const elSnmp = document.getElementById('heroSnmpStatus');
    if (elSnmp) {
        elSnmp.className = 'd-none';
        elSnmp.style.display = 'none';
    }

    const elIcmp = document.getElementById('heroIcmpStatus');
    if (elIcmp) {
        elIcmp.className = 'd-none';
        elIcmp.style.display = 'none';
    }

    const cpuVal = isOnline ? olt.cpu_usage : 0;
    const memVal = isOnline ? olt.memory_usage : 0;
    const tempVal = (isOnline && olt.temperature != null && olt.temperature > 0 && olt.temperature < 85) ? olt.temperature : null;

    const elSysCpu = document.getElementById('sysResCpu');
    if (elSysCpu) elSysCpu.textContent = cpuVal != null ? `${cpuVal}%` : (isOnline ? '--%' : '0%');
    const elSysCpuBar = document.getElementById('sysResCpuBar');
    if (elSysCpuBar) elSysCpuBar.style.width = `${cpuVal || 0}%`;

    const elSysMem = document.getElementById('sysResMem');
    if (elSysMem) elSysMem.textContent = memVal != null ? `${memVal}%` : (isOnline ? '--%' : '0%');
    const elSysMemBar = document.getElementById('sysResMemBar');
    if (elSysMemBar) elSysMemBar.style.width = `${memVal || 0}%`;

    const elSysTemp = document.getElementById('sysResTemp');
    if (elSysTemp) elSysTemp.textContent = tempVal != null ? `${tempVal}Â°C` : (isOnline ? '--Â°C' : 'N/A');
    const elSysTempSub = document.getElementById('sysResTempSub');
    if (elSysTempSub) elSysTempSub.textContent = tempVal != null ? 'Normal range' : 'No sensor data';
}

function renderPonSummaryTable(data = {}) {
    const tbody = document.getElementById('tablePonSummaryBody');
    if (!tbody) return;

    const d = data || currentOltData || {};
    const rawPorts = (d.pons || d.ports || d.pon_ports) || (currentOltData && (currentOltData.pons || currentOltData.ports)) || [];
    const sortedPorts = [...rawPorts].sort((a, b) => {
        const aId = a.port_id != null ? Number(a.port_id) : 9999;
        const bId = b.port_id != null ? Number(b.port_id) : 9999;
        if (aId !== bId) return aId - bId;
        return (a.name || '').localeCompare(b.name || '', undefined, { numeric: true, sensitivity: 'base' });
    });
    const ponsToRender = (sortedPorts.length > 0) ? sortedPorts.map((p, i) => {
        const total = p.registered_onus || p.total_onus || (p.online_onus || 0);
        const online = Math.min(total, p.online_onus || 0);
        const los = Math.min(Math.max(0, total - online), (p.los_count != null ? p.los_count : (p.los_onus || 0)));
        const offline = p.offline_onus !== undefined ? Math.min(Math.max(0, total - online - los), p.offline_onus) : Math.max(0, total - online - los);
        const rxVal = p.avg_rx_power_dbm != null ? p.avg_rx_power_dbm : (p.rx_power_dbm != null ? p.rx_power_dbm : null);
        const txVal = p.tx_power_dbm != null ? p.tx_power_dbm : null;
        const status = (los > 0 || p.oper_status === 'warning') ? 'Warning' : (p.oper_status === 'down' ? 'Down' : 'Healthy');

        return {
            id: p.id || (i + 1),
            name: p.name || `GPON ${i + 1}`,
            status: status,
            total: total,
            online: online,
            offline: offline,
            los: los,
            rx: rxVal != null ? (typeof rxVal === 'number' ? Number(rxVal).toFixed(2) + ' dBm' : rxVal + ' dBm') : '--',
            tx: txVal != null ? (typeof txVal === 'number' ? Number(txVal).toFixed(1) + ' dBm' : txVal + ' dBm') : '--'
        };
    }) : [];

    if (ponsToRender.length === 0) {
        tbody.innerHTML = '<tr><td colspan="9" class="text-center text-muted py-3 font-monospace" style="font-size:0.80rem;">No PON ports detected</td></tr>';
        return;
    }

    tbody.innerHTML = ponsToRender.map(p => {
        const isHealthy = p.status === 'Healthy';
        const statusHtml = isHealthy
            ? `<span class="d-inline-flex align-items-center gap-1.5 text-emerald-600 fw-semibold" style="font-size:0.75rem;"><span class="badge-dot-legend" style="background:#10b981;"></span>Healthy</span>`
            : `<span class="d-inline-flex align-items-center gap-1.5 text-amber-600 fw-semibold" style="font-size:0.75rem;"><span class="badge-dot-legend" style="background:#f59e0b;"></span>Warning</span>`;

        const losHtml = (p.los > 0)
            ? `<span class="text-danger fw-bold font-mono-num" style="font-size:0.80rem;">${p.los}</span>`
            : `<span class="text-muted font-mono-num" style="font-size:0.80rem;">0</span>`;

        const rxNum = parseFloat(p.rx);
        const rxClass = (rxNum < -27) ? 'text-danger' : ((rxNum < -24) ? 'text-amber-600' : 'text-emerald-600');

        return `
            <tr>
                <td><strong class="text-dark font-monospace" style="font-size:0.80rem;">${escapeHtml(p.name)}</strong></td>
                <td>${statusHtml}</td>
                <td><span class="font-mono-num fw-bold text-dark" style="font-size:0.80rem;">${p.total}</span></td>
                <td><span class="font-mono-num fw-bold text-emerald-600" style="font-size:0.80rem;">${p.online}</span></td>
                <td><span class="font-mono-num text-muted" style="font-size:0.80rem;">${p.offline}</span></td>
                <td>${losHtml}</td>
                <td><span class="font-mono-num fw-bold ${rxClass}" style="font-size:0.80rem;">${p.rx}</span></td>
                <td><span class="font-mono-num text-dark" style="font-size:0.80rem;">+${p.tx}</span></td>
                <td class="text-center">
                    <button class="btn btn-sm btn-outline-secondary py-0.5 px-2 rounded-2" onclick="selectPonPortFromRack(${p.id})" title="View PON Details &amp; ONUs" style="font-size: 0.74rem;">
                        <i class="bi bi-eye me-1"></i>View
                    </button>
                </td>
            </tr>
        `;
    }).join('');
}

function renderRecentAlarmsTable(alarms) {
    const tbody = document.getElementById('tableRecentAlarmsBody');
    if (!tbody) return;

    if (!alarms || alarms.length === 0) {
        tbody.innerHTML = '<tr><td colspan="4" class="text-center py-3 text-muted small">No active alarms reported</td></tr>';
        return;
    }

    const list = alarms;

    tbody.innerHTML = list.map(a => {
        const sev = (a.severity || '').toLowerCase();
        const isCritical = sev === 'critical' || sev === 'fatal';
        const sevHtml = isCritical
            ? `<span class="status-pill status-pill-danger"><span class="status-dot"></span>Critical</span>`
            : `<span class="status-pill status-pill-warning"><span class="status-dot"></span>Warning</span>`;

        let timeStr = a.created_at_ist || a.time;
        if (!timeStr && a.created_at) {
            try {
                timeStr = new Date(a.created_at).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' });
            } catch (e) {
                timeStr = a.created_at.slice(0, 16).replace('T', ' ');
            }
        }
        if (!timeStr) timeStr = '-';

        return `
            <tr>
                <td><span class="text-muted font-mono-num" style="font-size:0.75rem;">${escapeHtml(timeStr)}</span></td>
                <td>${sevHtml}</td>
                <td><span class="text-dark fw-medium" style="font-size:0.78rem;">${escapeHtml(a.message || a.alarm_type || 'System Event')}</span></td>
                <td><span class="badge bg-light text-secondary border font-monospace" style="font-size:0.72rem;">${escapeHtml(a.source || a.olt_name || 'System')}</span></td>
            </tr>
        `;
    }).join('');
}

function renderOverviewCharts(data = {}) {
    const d = data || currentOltData || {};
    const online = d.online_onus != null ? d.online_onus : 0;
    const offline = d.offline_onus != null ? d.offline_onus : 0;
    const los = d.los_onus != null ? d.los_onus : 0;
    const total = (d.total_onus != null && d.total_onus > 0) ? d.total_onus : (online + offline + los);

    // 1. Update text, badges, and progress meters
    const elTotal = document.getElementById('donutTotalOnus');
    if (elTotal) elTotal.textContent = total;
    const elTotalBadge = document.getElementById('donutTotalBadge');
    if (elTotalBadge) elTotalBadge.textContent = `${total} ONUs`;

    const onPct = total > 0 ? ((online / total) * 100).toFixed(1) : '0.0';
    const offPct = total > 0 ? ((offline / total) * 100).toFixed(1) : '0.0';
    const losPct = total > 0 ? ((los / total) * 100).toFixed(1) : '0.0';

    const elOnl = document.getElementById('donutLegOnline');
    if (elOnl) elOnl.textContent = online;
    const elPctOn = document.getElementById('donutPctOnline');
    if (elPctOn) elPctOn.textContent = `${onPct}%`;
    const elBarOn = document.getElementById('donutBarOnline');
    if (elBarOn) elBarOn.style.width = `${onPct}%`;

    const elOff = document.getElementById('donutLegOffline');
    if (elOff) elOff.textContent = offline;
    const elPctOff = document.getElementById('donutPctOffline');
    if (elPctOff) elPctOff.textContent = `${offPct}%`;
    const elBarOff = document.getElementById('donutBarOffline');
    if (elBarOff) elBarOff.style.width = `${offPct}%`;

    const elLos = document.getElementById('donutLegLos');
    if (elLos) elLos.textContent = los;
    const elPctLos = document.getElementById('donutPctLos');
    if (elPctLos) elPctLos.textContent = `${losPct}%`;
    const elBarLos = document.getElementById('donutBarLos');
    if (elBarLos) elBarLos.style.width = `${losPct}%`;

    // 2. Sleek Donut Chart for ONU Status Distribution
    try {
        const pieEl = document.getElementById('onuStatusChart');
        if (pieEl && typeof Chart !== 'undefined') {
            const existingPie = Chart.getChart(pieEl);
            if (existingPie) existingPie.destroy();
            if (_onuStatusChartInstance) {
                try { _onuStatusChartInstance.destroy(); } catch (e) { }
                _onuStatusChartInstance = null;
            }

            const hasData = (online + offline + los) > 0;
            const chartData = hasData ? [online, offline, los] : [1];
            const chartColors = hasData ? ['#10b981', '#ef4444', '#f59e0b'] : ['#e2e8f0'];
            const chartHoverColors = hasData ? ['#059669', '#dc2626', '#d97706'] : ['#cbd5e1'];
            const chartLabels = hasData ? ['Online', 'Offline', 'LOS'] : ['No Data'];

            const ctx = pieEl.getContext('2d');
            _onuStatusChartInstance = new Chart(ctx, {
                type: 'doughnut',
                data: {
                    labels: chartLabels,
                    datasets: [{
                        data: chartData,
                        backgroundColor: chartColors,
                        hoverBackgroundColor: chartHoverColors,
                        borderWidth: hasData ? 2 : 0,
                        borderColor: '#ffffff',
                        hoverOffset: hasData ? 3 : 0,
                        cutout: '72%'
                    }]
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {
                        legend: { display: false },
                        tooltip: {
                            enabled: hasData,
                            backgroundColor: 'rgba(15, 23, 42, 0.9)',
                            titleFont: { size: 11, weight: '600' },
                            bodyFont: { size: 11, weight: '500' },
                            padding: 8,
                            cornerRadius: 6,
                            callbacks: {
                                label: function (context) {
                                    const val = context.raw || 0;
                                    const pct = total > 0 ? ((val / total) * 100).toFixed(1) : 0;
                                    return ` ${context.label}: ${val} (${pct}%)`;
                                }
                            }
                        }
                    }
                }
            });
        }
    } catch (errPie) {
        console.error('Error rendering Donut chart:', errPie);
    }

    // 3. Carrier-Grade PON Optical Power (RX) Vertical Bar Chart (Defects 468, 469, 470)
    try {
        const barEl = document.getElementById('ponOpticalChart');
        if (barEl && typeof Chart !== 'undefined') {
            const existingBar = Chart.getChart(barEl);
            if (existingBar) existingBar.destroy();
            if (_ponOpticalChartInstance) {
                try { _ponOpticalChartInstance.destroy(); } catch (e) { }
                _ponOpticalChartInstance = null;
            }
            const ctxBar = barEl.getContext('2d');

            // Defect 468: Zero fake default data fallback
            let labels = [];
            let powers = [];

            const activeDev = d || currentOltData || {};
            const isEpon = isEponDevice(activeDev);
            // Defect 470: Dynamic optical sensitivity threshold based on architecture (PX20+ vs Class B+)
            const warnLimit = isEpon ? -25.0 : -27.0;
            const warnLabel = isEpon ? '-25 dBm Warning Limit (PX20+)' : '-27 dBm Warning Limit (Class B+)';

            const chartPorts = (d.pons || d.ports || d.pon_ports) || (currentOltData && (currentOltData.pons || currentOltData.ports)) || [];
            const sortedChartPorts = [...chartPorts].sort((a, b) => {
                const aId = a.port_id != null ? Number(a.port_id) : 9999;
                const bId = b.port_id != null ? Number(b.port_id) : 9999;
                if (aId !== bId) return aId - bId;
                return (a.name || '').localeCompare(b.name || '', undefined, { numeric: true, sensitivity: 'base' });
            });
            if (sortedChartPorts && sortedChartPorts.length > 0) {
                sortedChartPorts.forEach((p, i) => {
                    const pName = p.name || (isEpon ? `EPON0/${i + 1}` : `GPON0/${i + 1}`);
                    const rawVal = p.avg_rx_power_dbm != null ? p.avg_rx_power_dbm : p.rx_power_dbm;
                    // Defect 469: Guard against null/NaN values breaking Chart.js
                    if (rawVal != null) {
                        const num = typeof rawVal === 'number' ? rawVal : parseFloat(rawVal);
                        if (!isNaN(num)) {
                            labels.push(pName);
                            powers.push(Number(num.toFixed(2)));
                        }
                    }
                });
            }

            // Create per-bar gradients based on optical signal health
            const bgGradients = powers.map(val => {
                const g = ctxBar.createLinearGradient(0, 0, 0, 140);
                if (val < warnLimit) {
                    g.addColorStop(0, '#f87171');
                    g.addColorStop(1, '#dc2626');
                } else if (val < (warnLimit + 3.0)) {
                    g.addColorStop(0, '#fbbf24');
                    g.addColorStop(1, '#d97706');
                } else {
                    g.addColorStop(0, '#34d399');
                    g.addColorStop(1, '#059669');
                }
                return g;
            });

            const borderColors = powers.map(val => {
                if (val < warnLimit) return '#b91c1c';
                if (val < (warnLimit + 3.0)) return '#b45309';
                return '#047857';
            });

            // Custom Plugin to draw exact dBm value on top of each bar & threshold line
            const opticalDecorationsPlugin = {
                id: 'opticalDecorationsPlugin',
                beforeDatasetsDraw(chart) {
                    const { ctx, chartArea, scales: { y } } = chart;
                    if (!y || !chartArea) return;
                    const yPos = y.getPixelForValue(warnLimit);
                    if (yPos >= chartArea.top && yPos <= chartArea.bottom) {
                        ctx.save();
                        ctx.beginPath();
                        ctx.strokeStyle = 'rgba(239, 68, 68, 0.40)';
                        ctx.lineWidth = 1;
                        ctx.setLineDash([3, 3]);
                        ctx.moveTo(chartArea.left, yPos);
                        ctx.lineTo(chartArea.right, yPos);
                        ctx.stroke();

                        ctx.fillStyle = '#ef4444';
                        ctx.font = '600 8.5px Plus Jakarta Sans, sans-serif';
                        ctx.textAlign = 'right';
                        ctx.textBaseline = 'bottom';
                        ctx.fillText(warnLabel, chartArea.right, yPos - 2);
                        ctx.restore();
                    }
                },
                afterDatasetsDraw(chart) {
                    const { ctx } = chart;
                    chart.data.datasets.forEach((dataset, i) => {
                        const meta = chart.getDatasetMeta(i);
                        meta.data.forEach((bar, index) => {
                            const val = dataset.data[index];
                            if (val == null) return;
                            const text = (typeof val === 'number') ? `${val.toFixed(1)} dBm` : `${val} dBm`;
                            ctx.save();
                            ctx.fillStyle = val < warnLimit ? '#dc2626' : (val < (warnLimit + 3.0) ? '#d97706' : '#047857');
                            ctx.font = '700 9.5px Plus Jakarta Sans, monospace';
                            ctx.textAlign = 'center';
                            ctx.textBaseline = 'bottom';
                            ctx.fillText(text, bar.x, bar.y - 3);
                            ctx.restore();
                        });
                    });
                }
            };

            _ponOpticalChartInstance = new Chart(ctxBar, {
                type: 'bar',
                data: {
                    labels: labels,
                    datasets: [{
                        label: 'RX Optical Power',
                        data: powers,
                        base: -32,
                        backgroundColor: bgGradients,
                        borderColor: borderColors,
                        borderWidth: 1,
                        borderRadius: { topLeft: 5, topRight: 5, bottomLeft: 0, bottomRight: 0 },
                        borderSkipped: false,
                        barPercentage: 0.48,
                        categoryPercentage: 0.65
                    }]
                },
                plugins: [opticalDecorationsPlugin],
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    layout: {
                        padding: { top: 16, bottom: 0, left: 0, right: 0 }
                    },
                    scales: {
                        y: {
                            min: -32,
                            max: -10,
                            ticks: {
                                stepSize: 5,
                                callback: function (value) { return value + ' dBm'; },
                                font: { size: 9.5, weight: '500' },
                                color: '#64748b'
                            },
                            grid: {
                                color: '#f1f5f9'
                            }
                        },
                        x: {
                            grid: { display: false },
                            ticks: {
                                font: { size: 10, weight: '600' },
                                color: '#1e293b'
                            }
                        }
                    },
                    plugins: {
                        legend: { display: false },
                        tooltip: {
                            backgroundColor: 'rgba(15, 23, 42, 0.9)',
                            titleFont: { size: 11, weight: '600' },
                            bodyFont: { size: 11, weight: '500' },
                            padding: 8,
                            cornerRadius: 6,
                            callbacks: {
                                label: function (context) {
                                    const val = context.raw;
                                    const health = val < warnLimit ? 'Critical Low Light' : (val < (warnLimit + 3.0) ? 'Marginal Warning' : 'Optimal Light');
                                    return ` RX Power: ${val} dBm (${health})`;
                                }
                            }
                        }
                    }
                }
            });
        }
        if (window.OrbiOltCharts && typeof window.OrbiOltCharts.renderPonLoadChart === 'function') {
            window.OrbiOltCharts.renderPonLoadChart(sortedChartPorts);
        }
    } catch (errBar) {
        console.error('Error rendering Bar chart:', errBar);
    }
}

async function loadDevicesDropdown(showSkeleton = false) {
    if (showSkeleton && window.OrbiSkeleton) {
        const gc = document.getElementById('fleetGridContainer');
        const tb = document.getElementById('fleetTableBody');
        if (gc) gc.innerHTML = `<div style="grid-column:1/-1;width:100%;">${OrbiSkeleton.cards(6)}</div>`;
        if (tb) tb.innerHTML = OrbiSkeleton.tableRows(8, 4);
    }
    try {
        const headers = {};
        if (auth.token && auth.token !== 'null' && auth.token !== 'undefined') {
            headers['Authorization'] = `Bearer ${auth.token}`;
        }
        const res = await fetch('/api/network/olts', { headers });
        if (!await auth.checkResponse(res)) return;

        const data = await res.json();
        oltsList = data.items || [];
        loadOltVendorOptions();
        const selector = document.getElementById('oltDeviceSelector');
        // Defect 493: Store previous dropdown selection
        const prevVal = selector ? selector.value : null;

        // Defect 467: Strict ground truth, never substitute PREVIEW_FLEET
        if (!oltsList.length) {
            if (selector) {
                selector.innerHTML = '<option value="">No OLT Devices Configured</option>';
            }
            renderFleetCardsStrip();
            renderFleetView([]);
            return;
        }

        if (selector) {
            const formatOltIp = o => (o.management_port && o.management_port != 80 && o.management_port != 443) ? `${o.ip_address}:${o.management_port}` : ((o.snmp_port && o.snmp_port != 161) ? `${o.ip_address}:${o.snmp_port}` : o.ip_address);
            const gponList = oltsList.filter(o => !isEponDevice(o));
            const eponList = oltsList.filter(o => isEponDevice(o));
            let opts = '';
            if (gponList.length) {
                opts += `<optgroup label="GPON OLTs (${gponList.length})">` +
                    gponList.map(o => `<option value="${o.id}">[GPON] ${escapeHtml(o.name)} (${escapeHtml(formatOltIp(o))})</option>`).join('') +
                    `</optgroup>`;
            }
            if (eponList.length) {
                opts += `<optgroup label="EPON OLTs (${eponList.length})">` +
                    eponList.map(o => `<option value="${o.id}">[EPON] ${escapeHtml(o.name)} (${escapeHtml(formatOltIp(o))})</option>`).join('') +
                    `</optgroup>`;
            }
            selector.innerHTML = opts || oltsList.map(o => `<option value="${o.id}">${escapeHtml(o.name)} (${escapeHtml(formatOltIp(o))})</option>`).join('');

            // Defect 493: Restore dropdown selection after refresh
            if (prevVal && oltsList.some(o => String(o.id) === String(prevVal))) {
                selector.value = prevVal;
            }
        }

        // Render Quick Switcher Strip and Dropdown
        renderFleetCardsStrip();

        // Check URL parameter for arch view
        const urlParams = new URLSearchParams(window.location.search);
        const queryArch = (urlParams.get('arch') || '').toUpperCase();
        if (queryArch === 'GPON' && currentArchFilter !== 'GPON') {
            currentArchFilter = 'GPON';
            if (oltFilterDrawer) oltFilterDrawer.set('arch', 'GPON', false);
        } else if (queryArch === 'EPON' && currentArchFilter !== 'EPON') {
            currentArchFilter = 'EPON';
            if (oltFilterDrawer) oltFilterDrawer.set('arch', 'EPON', false);
        }

        // Render Fleet Overview
        renderFleetView(oltsList);
        if (!fleetOnusCache.length) setTimeout(loadFleetOnusCache, 2000);

        // Check URL parameter for direct deep link
        const queryId = urlParams.get('id');
        const queryTab = urlParams.get('tab');

        if (queryId && oltsList.some(o => String(o.id) === String(queryId))) {
            selectOlt(queryId, false, queryTab);
            const queryOnuId = urlParams.get('onu_id');
            if (queryOnuId) openOnuModal(queryOnuId);
        } else if (currentOltId && oltsList.some(o => String(o.id) === String(currentOltId))) {
            // Preserve active OLT if user is currently inspecting one during background polling
            selectOlt(currentOltId, false, queryTab || 'overview');
        } else {
            // Default landing is the All OLTs fleet overview / catalog page
            showOltFleetView(false);
        }

    } catch (e) {
        console.error('Error loading OLT devices:', e);
    }
}

async function loadFleetOnusCache() {
    try {
        const headers = {};
        if (auth.token && auth.token !== 'null' && auth.token !== 'undefined') {
            headers['Authorization'] = `Bearer ${auth.token}`;
        }
        const res = await fetch('/api/network/onus?limit=1000', { headers });
        if (res.ok) {
            const data = await res.json();
            fleetOnusCache = data.items || [];
        }
    } catch (e) {
        console.warn('Fleet ONUs caching error:', e);
    }
}

function renderFleetView(list) {
    const totalAll = list.length;
    const gponCount = list.filter(o => !isEponDevice(o)).length;
    const eponCount = list.filter(o => isEponDevice(o)).length;

    const countAllEl = document.getElementById('countArchAll');
    if (countAllEl) countAllEl.textContent = totalAll;
    const countGponEl = document.getElementById('countArchGpon');
    if (countGponEl) countGponEl.textContent = gponCount;
    const countEponEl = document.getElementById('countArchEpon');
    if (countEponEl) countEponEl.textContent = eponCount;

    let activeList = list;
    if (currentArchFilter === 'GPON') {
        activeList = list.filter(o => !isEponDevice(o));
    } else if (currentArchFilter === 'EPON') {
        activeList = list.filter(o => isEponDevice(o));
    }

    const total = activeList.length;
    const online = activeList.filter(o => o.status === 'ONLINE' || o.status === 'PING_UNAVAILABLE').length;
    const offline = activeList.filter(o => o.status === 'OFFLINE' || o.status === 'DEGRADED').length;
    const totalOnus = activeList.reduce((sum, o) => sum + (o.online_onus || 0), 0);

    const elTotal = document.getElementById('fleetTotalOlts');
    if (elTotal) elTotal.textContent = total;
    const elOnline = document.getElementById('fleetOnlineOlts');
    if (elOnline) elOnline.textContent = online;
    const elOffline = document.getElementById('fleetOfflineOlts');
    if (elOffline) elOffline.textContent = offline;
    const elOnus = document.getElementById('fleetTotalOnus');
    if (elOnus) elOnus.textContent = totalOnus;

    document.querySelectorAll('.fleet-count-label').forEach(el => { el.textContent = total; });
    const headingCountEl = document.getElementById('fleetHeadingCount');
    if (headingCountEl) headingCountEl.textContent = total;

    // Update Telemetry HUD Micro-Progress Tracks
    const gponPct = totalAll > 0 ? Math.round((gponCount / totalAll) * 100) : 0;
    const eponPct = 100 - gponPct;
    const trkGpon = document.getElementById('trackArchGpon');
    const trkEpon = document.getElementById('trackArchEpon');
    if (trkGpon) trkGpon.style.width = `${gponPct}%`;
    if (trkEpon) trkEpon.style.width = `${eponPct}%`;

    const onPct = total > 0 ? Math.round((online / total) * 100) : 0;
    const offPct = 100 - onPct;
    const trkOn = document.getElementById('trackFleetOnline');
    const trkOff = document.getElementById('trackFleetOffline');
    if (trkOn) trkOn.style.width = `${onPct}%`;
    if (trkOff) trkOff.style.width = `${offPct}%`;

    const trkAtt = document.getElementById('trackAttentionBar');
    if (trkAtt) trkAtt.style.width = offline > 0 ? '100%' : '0%';

    // Dynamic Status Beacon & Attention KPI State
    const beacon = document.getElementById('fleetStatusBeacon');
    const beaconText = document.getElementById('fleetStatusBeaconText');
    const iconShield = document.getElementById('iconAttentionShield');
    const iconBox = document.getElementById('iconAttentionBox');
    if (elOffline) {
        elOffline.className = offline > 0 ? 'olt-hud-val text-danger' : 'olt-hud-val';
    }
    if (beacon && beaconText) {
        if (offline > 0) {
            beacon.className = 'status-beacon-pill danger';
            beaconText.textContent = `${offline} ATTENTION NEEDED`;
            if (iconShield) iconShield.className = 'bi bi-exclamation-triangle';
            if (iconBox) iconBox.className = 'olt-hud-icon-box is-danger';
        } else {
            beacon.className = 'status-beacon-pill active';
            beaconText.textContent = 'FLEET OPERATIONAL';
            if (iconShield) iconShield.className = 'bi bi-shield-check';
            if (iconBox) iconBox.className = 'olt-hud-icon-box';
        }
    }

    const metaArch = document.getElementById('fleetArchMeta');
    if (metaArch) metaArch.textContent = `${gponCount} GPON Â· ${eponCount} EPON`;
    const metaOnline = document.getElementById('fleetOnlineMeta');
    if (metaOnline) metaOnline.textContent = `${online} Active Â· ${offline} Down`;
    const metaOffline = document.getElementById('fleetOfflineMeta');
    if (metaOffline) metaOffline.textContent = offline > 0 ? `${offline} nodes require triage` : 'Zero degraded chassis';

    filterFleetGrid();
    renderFleetPillStrip();
    setFleetViewMode(fleetViewMode);
}

function renderFleetPillStrip() {
    renderBreadcrumbOltSwitcher();
    const strip = document.getElementById('multiOltPillStrip');
    if (!strip) return;
    const isFleetView = document.getElementById('oltFleetView')?.style.display !== 'none';
    const total = oltsList.length;

    let html = `
        <button class="multi-olt-pill ${isFleetView ? 'active' : ''}" onclick="showOltFleetView()" title="Show All ${total} OLTs in Fleet View">
            <i class="bi bi-grid-fill me-1"></i>All (${total})
        </button>
    `;

    oltsList.forEach(o => {
        const isOnline = o.status === 'ONLINE' || o.status === 'PING_UNAVAILABLE';
        const isDegraded = o.status === 'DEGRADED' || o.status === 'MAINTENANCE';
        const dotClass = isOnline ? 'online' : (isDegraded ? 'degraded' : 'offline');
        const isSelected = !isFleetView && String(currentOltId) === String(o.id);
        const archTag = isEponDevice(o) ? 'EPON' : 'GPON';

        const oDispIp = (o.management_port && o.management_port != 80 && o.management_port != 443) ? `${o.ip_address}:${o.management_port}` : ((o.snmp_port && o.snmp_port != 161) ? `${o.ip_address}:${o.snmp_port}` : o.ip_address);
        html += `
            <button class="multi-olt-pill ${isSelected ? 'active' : ''}" onclick="selectOlt(${o.id})" title="${escapeForAttr(o.name)} (${oDispIp}) [${archTag}] - ${o.status || 'UNKNOWN'}">
                <span class="pill-dot ${dotClass}"></span>
                <span class="pill-name">${escapeHtml(o.name)}</span>
                <span class="badge bg-light text-secondary border py-0 px-1 me-1" style="font-size:0.65rem;">${archTag}</span>
                <span class="pill-ip">${oDispIp}</span>
            </button>
        `;
    });

    strip.innerHTML = html;
}

let _fleetPollTimer = null;

async function triggerFleetPoll() {
    const btnFleet = document.getElementById('btnFleetPollAll');
    const btnQuick = document.getElementById('btnFleetPollQuick');
    const fleetCount = oltsList.length;

    if (btnFleet) {
        btnFleet.disabled = true;
        btnFleet.innerHTML = '<span class="spinner-border spinner-border-sm" style="width:14px;height:14px;"></span>';
    }
    if (btnQuick) {
        btnQuick.disabled = true;
    }

    // Mark all schedule rows as IN_PROGRESS immediately
    document.querySelectorAll('.schedule-row[data-olt-id]').forEach(el => {
        el.setAttribute('data-poll-status', 'IN_PROGRESS');
    });
    tickOltCountdowns();

    if (typeof Toast !== 'undefined' && Toast.info) {
        Toast.info(`Dispatching parallel telemetry poll across ${fleetCount} active OLTs...`, 3000);
    }

    // Capture pre-poll timestamps for each OLT to detect completion
    const prePollTimestamps = {};
    oltsList.forEach(o => {
        prePollTimestamps[o.id] = o.last_polled_at || '';
    });

    try {
        const res = await fetch('/api/network/olts/poll-fleet', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${auth.token}`
            }
        });
        const data = await res.json();
        if (res.ok || res.status === 202) {
            if (typeof Toast !== 'undefined' && Toast.success) {
                Toast.success(data.message || 'Parallel fleet poll initiated successfully.');
            }
            // Progressive polling: check every 2s until all dispatched OLTs complete or 30s elapse
            const dispatchedIds = new Set((data.devices || []).map(d => d.id));
            const maxAttempts = 15; // 15 x 2s = 30s max
            let attempts = 0;
            if (_fleetPollTimer) clearInterval(_fleetPollTimer);

            _fleetPollTimer = setInterval(async () => {
                attempts++;
                try {
                    await loadDevicesDropdown();
                    if (currentOltId && document.getElementById('oltDetailView')?.style.display !== 'none') {
                        await refreshCurrentOLT();
                    }
                    // Check if all dispatched OLTs have updated their last_polled_at
                    let allCompleted = true;
                    for (const did of dispatchedIds) {
                        const olt = oltsList.find(o => o.id === did);
                        if (olt && olt.last_polled_at === prePollTimestamps[did]) {
                            allCompleted = false;
                            break;
                        }
                    }
                    if (allCompleted || attempts >= maxAttempts) {
                        clearInterval(_fleetPollTimer);
                        _fleetPollTimer = null;
                        _restoreFleetButtons(fleetCount);
                        if (allCompleted && typeof Toast !== 'undefined' && Toast.success) {
                            Toast.success(`All ${dispatchedIds.size} OLTs have completed telemetry refresh.`);
                        }
                    }
                } catch (e) {
                    console.error('Progressive fleet poll refresh error:', e);
                    clearInterval(_fleetPollTimer);
                    _fleetPollTimer = null;
                    _restoreFleetButtons(fleetCount);
                }
            }, 2000);
        } else {
            if (typeof Toast !== 'undefined' && Toast.error) {
                Toast.error(data.error || 'Failed to dispatch fleet poll');
            }
            _restoreFleetButtons(fleetCount);
        }
    } catch (err) {
        console.error('Fleet poll error:', err);
        if (typeof Toast !== 'undefined' && Toast.error) {
            Toast.error('Network error during fleet poll');
        }
        _restoreFleetButtons(fleetCount);
    }
}

function _restoreFleetButtons(count) {
    const btnFleet = document.getElementById('btnFleetPollAll');
    const btnQuick = document.getElementById('btnFleetPollQuick');
    if (btnFleet) {
        btnFleet.disabled = false;
        btnFleet.innerHTML = '<i class="bi bi-arrow-repeat"></i>';
        btnFleet.title = `Sweep poll all (${count}) OLTs`;
    }
    if (btnQuick) {
        btnQuick.disabled = false;
    }
}

async function pollSingleOltFromCard(oltId, event) {
    if (event) event.stopPropagation();
    const btn = event?.currentTarget;
    const originalHtml = btn ? btn.innerHTML : '';
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm"></span>';
    }
    // Instantly transition schedule row to Phase 2 (Polling...)
    document.querySelectorAll(`.schedule-row[data-olt-id="${oltId}"]`).forEach(el => {
        el.setAttribute('data-poll-status', 'IN_PROGRESS');
    });
    tickOltCountdowns();

    if (typeof Toast !== 'undefined' && Toast.info) {
        Toast.info(`Dispatching telemetry poll for OLT #${oltId}...`, 2000);
    }
    try {
        const res = await fetch(`/api/network/olts/${oltId}/poll?sync=true`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${auth.token}`
            }
        });
        const data = await res.json();
        if (res.ok || res.status === 202) {
            if (typeof Toast !== 'undefined') {
                if (data.success === false) {
                    Toast.warning(data.message || `OLT #${oltId} is currently offline or unreachable.`);
                } else {
                    Toast.success(data.message || `OLT #${oltId} poll completed successfully.`);
                }
            }
            await loadDevicesDropdown();
        } else {
            if (typeof Toast !== 'undefined' && Toast.error) {
                Toast.error(data.error || data.message || 'Failed to poll OLT');
            }
        }
    } catch (e) {
        console.error(e);
        if (typeof Toast !== 'undefined' && Toast.error) {
            Toast.error('Network error during OLT poll');
        }
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = originalHtml || '<i class="bi bi-arrow-repeat"></i>';
        }
    }
}

let fleetViewMode = 'grid'; // 'grid' or 'list'

function setFleetViewMode(mode, btn) {
    fleetViewMode = mode;
    const btnGrid = document.getElementById('btnViewGrid');
    const btnList = document.getElementById('btnViewList');
    if (btnGrid) btnGrid.classList.toggle('active', mode === 'grid');
    if (btnList) btnList.classList.toggle('active', mode === 'list');

    const gridEl = document.getElementById('fleetGridContainer');
    const tableEl = document.getElementById('fleetTableContainer');
    if (gridEl) {
        if (mode === 'grid') {
            gridEl.style.display = 'grid';
            gridEl.classList.remove('d-none');
        } else {
            gridEl.style.display = 'none';
            gridEl.classList.add('d-none');
        }
    }
    if (tableEl) {
        if (mode === 'list') {
            tableEl.style.display = 'block';
            tableEl.classList.remove('d-none');
        } else {
            tableEl.style.display = 'none';
            tableEl.classList.add('d-none');
        }
    }

    filterFleetGrid();
}

function filterFleetGrid() {
    const query = (document.getElementById('subscriberGlobalSearch')?.value || '').trim().toLowerCase();
    const gridContainer = document.getElementById('fleetGridContainer');
    const tableBody = document.getElementById('fleetTableBody');
    if (!gridContainer || !tableBody) return;

    let filtered = oltsList.filter(o => {
        if (currentArchFilter === 'GPON' && isEponDevice(o)) return false;
        if (currentArchFilter === 'EPON' && !isEponDevice(o)) return false;
        if (currentVendorFilter && (!o.vendor || String(o.vendor).toLowerCase() !== currentVendorFilter.toLowerCase())) return false;

        const matchQuery = !query ||
            (o.name && o.name.toLowerCase().includes(query)) ||
            (o.ip_address && o.ip_address.toLowerCase().includes(query)) ||
            (o.vendor && o.vendor.toLowerCase().includes(query)) ||
            (o.model && o.model.toLowerCase().includes(query)) ||
            (o.location && o.location.toLowerCase().includes(query));

        let matchStatus = true;
        if (currentFleetFilter === 'ONLINE') {
            matchStatus = o.status === 'ONLINE' || o.status === 'PING_UNAVAILABLE';
        } else if (currentFleetFilter === 'DEGRADED') {
            matchStatus = o.status === 'DEGRADED' || o.status === 'MAINTENANCE';
        } else if (currentFleetFilter === 'OFFLINE') {
            matchStatus = o.status === 'OFFLINE';
        }

        return matchQuery && matchStatus;
    });

    if (!filtered.length) {
        const noOltsAtAll = oltsList.length === 0;
        if (noOltsAtAll) {
            gridContainer.innerHTML = `
                <div class="text-center p-5 bg-white rounded-3 border shadow-sm" style="grid-column: 1 / -1; width: 100%;">
                    <i class="bi bi-hdd-network text-primary fs-1 d-block mb-2"></i>
                    <h5 class="text-dark fw-bold mb-1">No OLTs Added Yet</h5>
                    <p class="text-muted small mb-3">Connect your first GPON or EPON OLT chassis to start polling PON ports, ONUs, and optical power levels.</p>
                    <div class="d-flex justify-content-center align-items-center gap-2 flex-wrap">
                        <button type="button" class="btn btn-primary btn-sm px-3 fw-semibold d-inline-flex align-items-center gap-1"
                            onclick="window.openOrbiGuidedWizard ? openOrbiGuidedWizard({ preselectCategory: 'gpon_olt', onManualFallback: () => bootstrap.Modal.getOrCreateInstance(document.getElementById('addOLTModal')).show() }) : bootstrap.Modal.getOrCreateInstance(document.getElementById('addOLTModal')).show()">
                            <i class="bi bi-magic"></i><span>Add 1st OLT (Guided Setup)</span>
                        </button>
                        <button type="button" class="btn btn-outline-secondary btn-sm px-3 fw-semibold d-inline-flex align-items-center gap-1"
                            data-bs-toggle="modal" data-bs-target="#addOLTModal">
                            <i class="bi bi-plus-lg"></i><span>Add 1st OLT</span>
                        </button>
                    </div>
                </div>`;
            tableBody.innerHTML = `<tr><td colspan="8" class="text-center p-4 text-muted">No OLTs added yet. <button type="button" class="btn btn-link btn-sm p-0 ms-1 fw-semibold" onclick="window.openOrbiGuidedWizard && openOrbiGuidedWizard({ preselectCategory: 'gpon_olt', onManualFallback: () => bootstrap.Modal.getOrCreateInstance(document.getElementById('addOLTModal')).show() })">Add 1st OLT (Guided)</button></td></tr>`;
        } else {
            gridContainer.innerHTML = `
                <div class="text-center p-5 bg-white rounded-3 border shadow-sm" style="grid-column: 1 / -1; width: 100%;">
                    <i class="bi bi-search text-muted fs-1 d-block mb-2"></i>
                    <h5 class="text-dark fw-bold mb-1">No OLTs matched your filter</h5>
                    <p class="text-muted small">Try searching with a different keyword or resetting architecture / status filters.</p>
                    <button class="btn btn-outline-secondary btn-sm" onclick="clearSubscriberSearch('subscriberGlobalSearch', 'subscriberSearchResults'); resetOltFleetFilters();">Reset Filters</button>
                </div>`;
            tableBody.innerHTML = `<tr><td colspan="8" class="text-center p-4 text-muted">No OLT devices matched your filter.</td></tr>`;
        }
        return;
    }

    // Render Card Grid View (Modern Cybernetic NOC Chassis Card)
    gridContainer.innerHTML = filtered.map(o => {
        const isOnline = o.status === 'ONLINE' || o.status === 'PING_UNAVAILABLE';
        const statusLabel = isOnline ? 'ONLINE' : (o.status || 'OFFLINE');
        const statusDotPulse = isOnline ? 'status-dot-pulse' : 'status-dot-pulse danger';
        const statusPillStyle = isOnline
            ? 'background:rgba(131,4,243,0.10); color:#8304f3; border:1px solid rgba(131,4,243,0.24);'
            : (o.status === 'MAINTENANCE'
                ? 'background:rgba(245,158,11,0.12); color:#b45309; border:1px solid rgba(245,158,11,0.28);'
                : 'background:rgba(239,68,68,0.10); color:#dc2626; border:1px solid rgba(239,68,68,0.25);');
        const cardStateClass = isOnline ? '' : (o.status === 'MAINTENANCE' ? 'card-degraded' : 'card-offline');

        const isEpon = isEponDevice(o);
        const archCardClass = isEpon ? 'epon-card' : 'gpon-card';
        const archBadge = isEpon
            ? '<span class="badge bg-info-subtle text-info border border-info-subtle fw-bold py-0.5 px-1.5" style="font-size:0.62rem; letter-spacing:0.03em;">EPON</span>'
            : '<span class="badge fw-bold py-0.5 px-1.5" style="font-size:0.62rem; letter-spacing:0.03em; background:#f8fafc; color:#475569; border:1px solid #cbd5e1;">GPON</span>';

        const latency = (o.last_response_time_ms && o.last_response_time_ms > 0) ? `${o.last_response_time_ms} ms` : (isOnline ? 'Active' : 'Down');

        const totalOnuCount = o.total_onus || 0;
        const onlineOnuCount = o.online_onus || 0;
        const onuPct = totalOnuCount > 0 ? Math.round((onlineOnuCount / totalOnuCount) * 100) : 0;

        const vendorClass = 'vendor-syrotech';
        const portSuffix = o.management_port && o.management_port != 80 && o.management_port != 443 ? `<span class="badge bg-light text-secondary border py-0 px-1 ms-1" style="font-size:0.6rem;">:${o.management_port}</span>` : '';

        return `
        <div class="olt-card ${archCardClass} ${cardStateClass}" style="cursor: pointer;" onclick="selectOlt(${o.id})" title="Select chassis: ${escapeForAttr(o.name)}">
            <!-- Row 1: Header (Chassis identity & status badges) -->
            <div class="d-flex justify-content-between align-items-start gap-2 mb-2.5">
                <div class="d-flex align-items-center gap-2 min-w-0">
                    <span class="olt-card-icon-badge"><i class="bi bi-hdd-network"></i></span>
                    <div class="min-w-0">
                        <div class="d-flex align-items-center gap-1.5">
                            <span class="fw-bold text-dark text-truncate" style="font-size: 0.94rem; letter-spacing: -0.01em;" title="${escapeHtml(o.name)}">${escapeHtml(o.name)}</span>
                        </div>
                        <div class="text-muted d-flex align-items-center gap-1" style="font-size: 0.70rem;">
                            <i class="bi bi-geo-alt"></i>
                            <span class="text-truncate" style="max-width: 170px;" title="${escapeHtml(o.location || 'Central NOC')}">${escapeHtml(o.location || 'Central NOC')}</span>
                        </div>
                    </div>
                </div>
                <div class="d-flex align-items-center gap-1 flex-shrink-0">
                    ${archBadge}
                    <span class="badge py-0.5 px-1.5 fw-semibold d-inline-flex align-items-center gap-1" style="font-size: 0.62rem; letter-spacing: 0.03em; ${statusPillStyle}">
                        <span class="${statusDotPulse}" style="width: 6px; height: 6px;"></span>${statusLabel}
                    </span>
                </div>
            </div>

            <!-- Row 2: Specs Strip (Monospace IP, Web GUI, Vendor, Protocol, Latency) -->
            <div class="olt-card-spec-bar mb-2.5">
                <a href="${getOltWebGuiUrl(o)}" target="_blank" rel="noopener noreferrer" class="text-decoration-none d-flex align-items-center flex-shrink-0" title="Launch Web GUI (${getOltWebGuiUrl(o)})" onclick="event.stopPropagation()">
                    <code class="fw-bold font-monospace" style="font-size: 0.76rem; color: #8304f3;">${o.ip_address}</code>${portSuffix}
                    <i class="bi bi-box-arrow-up-right text-muted ms-1" style="font-size: 0.62rem;"></i>
                </a>
                <div class="d-flex align-items-center gap-1 min-w-0 flex-wrap justify-content-end">
                    <span class="vendor-pill ${vendorClass} text-truncate" style="font-size: 0.60rem; padding: 1px 6px; max-width: 110px;" title="${escapeHtml(o.vendor || 'SyROtech')} ${o.model ? '(' + escapeHtml(o.model) + ')' : ''}">${escapeHtml(o.vendor || 'SyROtech')}${o.model ? ' ' + escapeHtml(o.model) : ''}</span>
                    ${renderSupportTierBadge(o)}
                    ${renderOltAccessBadges(o, true)}
                    <span class="badge py-0 px-1.5 fw-bold font-monospace" style="font-size: 0.62rem; ${isOnline ? 'background:rgba(131,4,243,0.10); color:#6904ca; border:1px solid rgba(131,4,243,0.20);' : 'background:rgba(239,68,68,0.10); color:#dc2626; border:1px solid rgba(239,68,68,0.22);'}">${latency}</span>
                </div>
            </div>

            <!-- Row 3: Subscriber Optics & Next Poll -->
            <div class="d-flex justify-content-between align-items-center mb-2.5" style="font-size: 0.72rem;">
                <div class="d-flex align-items-center gap-1.5 flex-grow-1 me-2">
                    <span class="text-muted fw-semibold">ONUs:</span>
                    <span class="fw-bold text-dark font-monospace">${onlineOnuCount}<span class="text-muted fw-normal">/${totalOnuCount}</span></span>
                    <div class="progress flex-grow-1 mx-1" style="height: 5px; border-radius: 999px; background: #e2e8f0; min-width: 44px;" title="${onuPct}% Online">
                        <div class="progress-bar" style="width: ${onuPct}%; background: ${isOnline ? 'linear-gradient(90deg, #8304f3 0%, #a855f7 100%)' : '#94a3b8'};"></div>
                    </div>
                    <span class="text-muted font-monospace" style="font-size: 0.66rem;">${onuPct}%</span>
                </div>
                <div class="schedule-row d-inline-flex align-items-center flex-shrink-0"
                     data-next-poll="${o.next_ping_poll || o.next_health_poll || ''}"
                     data-last-poll="${o.last_ping_poll || o.last_polled_at || ''}"
                     data-poll-status="${o.poll_status || ''}"
                     data-olt-id="${o.id}">
                    <span class="countdown-badge-wrapper"><span class="badge bg-light text-secondary border py-0.5 px-1.5 font-monospace" style="font-size: 0.62rem;"><i class="bi bi-stopwatch text-muted me-1"></i><span class="countdown-sec">--</span></span></span>
                </div>
            </div>

            <!-- Row 4: Action Footer (Quick Access Dock) -->
            <div class="d-flex justify-content-between align-items-center pt-2" style="border-top: 1px dashed rgba(226, 232, 240, 0.9);" onclick="event.stopPropagation()">
                <div class="d-flex gap-1.5 align-items-center">
                    <button class="btn btn-xs btn-outline-secondary d-inline-flex align-items-center gap-1" onclick="pollSingleOltFromCard(${o.id}, event)" style="font-size: 0.68rem; height: 24px; padding: 0 8px;" title="Poll Telemetry Now">
                        <i class="bi bi-arrow-repeat"></i><span>Poll</span>
                    </button>
                    <a href="${getOltWebGuiUrl(o)}" target="_blank" rel="noopener noreferrer" class="btn btn-xs btn-outline-secondary d-inline-flex align-items-center gap-1" style="font-size: 0.68rem; height: 24px; padding: 0 8px;" title="Open Web GUI (${getOltWebGuiUrl(o)})">
                        <i class="bi bi-box-arrow-up-right"></i><span>GUI</span>
                    </a>
                </div>
                <div class="d-flex gap-1.5 align-items-center">
                    <button class="btn btn-xs btn-primary d-inline-flex align-items-center gap-1" onclick="selectOlt(${o.id})" style="font-size: 0.68rem; height: 24px; padding: 0 11px; font-weight: 600; background: linear-gradient(135deg, #8304f3 0%, #6904ca 100%); border-color: #8304f3;" title="Inspect OLT Hardware & Diagnostics">
                        <span>Inspect</span><i class="bi bi-arrow-right"></i>
                    </button>
                    <div class="dropdown d-inline-block">
                        <button class="btn btn-xs btn-outline-secondary" type="button" data-bs-toggle="dropdown" aria-expanded="false" style="font-size: 0.66rem; height: 23px; width: 23px; padding: 0;" title="More Actions">
                            <i class="bi bi-three-dots-vertical"></i>
                        </button>
                        <ul class="dropdown-menu dropdown-menu-end shadow-sm border py-1" style="font-size: 0.74rem; min-width: 140px;">
                            <li><button type="button" class="dropdown-item py-1" onclick="selectOlt(${o.id}, true, 'interfaces')"><i class="bi bi-ethernet me-1.5 text-primary"></i>Interfaces</button></li>
                            <li><button type="button" class="dropdown-item py-1" onclick="selectOlt(${o.id}, true, 'sfps')"><i class="bi bi-plugin me-1.5 text-info"></i>SFP Optics</button></li>
                            <li><button type="button" class="dropdown-item py-1" onclick="openEditModalFor(${o.id})"><i class="bi bi-gear me-1.5 text-secondary"></i>Edit Settings</button></li>
                            <li><hr class="dropdown-divider my-1"></li>
                            <li><button type="button" class="dropdown-item py-1 text-danger" onclick="confirmDeleteOlt(${o.id}, '${escapeForAttr(o.name)}', event)"><i class="bi bi-trash me-1.5"></i>Delete OLT</button></li>
                        </ul>
                    </div>
                </div>
            </div>
        </div>`;
    }).join('');

    // Render Table List View
    tableBody.innerHTML = filtered.map(o => {
        const isOnline = o.status === 'ONLINE' || o.status === 'PING_UNAVAILABLE';
        const statusBadge = isOnline
            ? '<span class="badge d-inline-flex align-items-center gap-1" style="background:rgba(131,4,243,0.10); color:#8304f3; border:1px solid rgba(131,4,243,0.24);"><span class="status-dot-pulse" style="width:6px; height:6px;"></span>ONLINE</span>'
            : `<span class="badge bg-danger-subtle text-danger border border-danger d-inline-flex align-items-center gap-1"><span class="status-dot-pulse danger" style="width:6px; height:6px;"></span>${o.status || 'OFFLINE'}</span>`;
        const isEpon = isEponDevice(o);
        const archBadge = isEpon
            ? '<span class="badge bg-info-subtle text-info border border-info-subtle fw-bold">EPON</span>'
            : '<span class="badge fw-bold" style="background:#f8fafc; color:#475569; border:1px solid #cbd5e1;">GPON</span>';
        const vendorClass = 'vendor-syrotech';

        return `
        <tr style="cursor: pointer;" onclick="selectOlt(${o.id})">
            <td>${statusBadge}</td>
            <td>${archBadge}</td>
            <td>
                <strong class="text-dark">${escapeHtml(o.name)}</strong><br>
                <small class="text-muted"><i class="bi bi-geo-alt me-1"></i>${escapeHtml(o.location || 'Central NOC')}</small>
            </td>
            <td>
                <a href="${getOltWebGuiUrl(o)}" target="_blank" rel="noopener noreferrer" class="text-decoration-none" title="Open OLT Web Management Interface (${getOltWebGuiUrl(o)})" onclick="event.stopPropagation()">
                    <code class="text-primary fw-bold">${o.ip_address}</code>${o.management_port && o.management_port != 80 && o.management_port != 443 ? `<span class="badge bg-info-subtle text-info ms-1 fw-bold" style="font-size:0.7rem;">:${o.management_port}</span>` : ''}
                    <i class="bi bi-box-arrow-up-right text-muted small ms-0.5" style="font-size: 0.68rem;"></i>
                </a>
            </td>
            <td><span class="vendor-pill ${vendorClass}">${escapeHtml(o.vendor || 'SyROtech')}</span> ${renderSupportTierBadge(o)} <small class="text-muted">${escapeHtml(o.model || '')}</small><div class="d-flex align-items-center gap-1 mt-1">${renderOltAccessBadges(o, true)}</div></td>
            <td>
                <span class="badge bg-light text-dark border fw-bold">${o.online_onus || 0} / ${o.total_onus || 0} Online</span>
            </td>
            <td>
                <div class="schedule-row" data-next-poll="${o.next_ping_poll || o.next_health_poll || ''}" data-last-poll="${o.last_ping_poll || o.last_polled_at || ''}" data-poll-status="${o.poll_status || ''}" data-olt-id="${o.id}">
                    <span class="countdown-badge-wrapper">
                        <span class="badge bg-light text-dark border" style="font-size: 0.72rem;">
                            <i class="bi bi-clock me-1 text-secondary"></i><span class="countdown-sec">--</span>
                        </span>
                    </span>
                </div>
            </td>
            <td class="text-end" onclick="event.stopPropagation();">
                <div class="d-inline-flex align-items-center gap-1">
                    <a href="${getOltWebGuiUrl(o)}" target="_blank" rel="noopener noreferrer" class="btn btn-sm btn-outline-secondary" style="font-size: 0.72rem; padding: 2px 7px;" title="Open Web GUI (${getOltWebGuiUrl(o)})">
                        <i class="bi bi-box-arrow-up-right me-1"></i>GUI
                    </a>
                    <button class="btn btn-sm btn-outline-secondary" onclick="pollSingleOltFromCard(${o.id}, event)" style="font-size: 0.72rem; padding: 2px 7px;" title="Poll Telemetry Now">
                        <i class="bi bi-arrow-repeat me-1"></i>Poll
                    </button>
                    <button class="btn btn-sm btn-primary d-inline-flex align-items-center gap-1" onclick="selectOlt(${o.id})" style="font-size: 0.72rem; padding: 2px 9px; font-weight: 600;" title="Inspect OLT Management Dashboard">
                        <span>Inspect</span><i class="bi bi-arrow-right"></i>
                    </button>
                    <div class="dropdown d-inline-block">
                        <button class="btn btn-sm btn-outline-secondary" type="button" data-bs-toggle="dropdown" aria-expanded="false" style="font-size: 0.72rem; padding: 2px 6px;" title="More Actions">
                            <i class="bi bi-three-dots-vertical"></i>
                        </button>
                        <ul class="dropdown-menu dropdown-menu-end shadow-sm border py-1" style="font-size: 0.75rem; min-width: 145px;">

                            <li><button type="button" class="dropdown-item py-1" onclick="selectOlt(${o.id}, true, 'interfaces')"><i class="bi bi-ethernet me-1.5 text-primary"></i>Interfaces</button></li>
                            <li><button type="button" class="dropdown-item py-1" onclick="selectOlt(${o.id}, true, 'sfps')"><i class="bi bi-plugin me-1.5 text-info"></i>SFP Optics</button></li>
                            <li><button type="button" class="dropdown-item py-1" onclick="openEditModalFor(${o.id})"><i class="bi bi-gear me-1.5 text-secondary"></i>Edit Settings</button></li>
                            <li><hr class="dropdown-divider my-1"></li>
                            <li><button type="button" class="dropdown-item py-1 text-danger" onclick="confirmDeleteOlt(${o.id}, '${escapeForAttr(o.name)}', event)"><i class="bi bi-trash me-1.5"></i>Delete OLT</button></li>
                        </ul>
                    </div>
                </div>
            </td>
        </tr>`;
    }).join('');
    tickOltCountdowns();
}

function tickOltCountdowns() {
    const now = Date.now();
    document.querySelectorAll('.schedule-row').forEach(el => {
        const nextIso = el.getAttribute('data-next-poll');
        const lastIso = el.getAttribute('data-last-poll');
        const pollStatus = (el.getAttribute('data-poll-status') || '').toUpperCase();
        const wrapper = el.querySelector('.countdown-badge-wrapper');
        const secEl = el.querySelector('.countdown-sec');
        const labelEl = el.querySelector('.countdown-label');

        let diffSec = null;
        if (nextIso) {
            const target = new Date(nextIso.endsWith('Z') ? nextIso : nextIso + 'Z').getTime();
            if (!isNaN(target)) {
                diffSec = Math.round((target - now) / 1000);
            }
        }

        let lastAgoSec = null;
        if (lastIso) {
            const lastTarget = new Date(lastIso.endsWith('Z') ? lastIso : lastIso + 'Z').getTime();
            if (!isNaN(lastTarget)) {
                lastAgoSec = Math.max(0, Math.round((now - lastTarget) / 1000));
            }
        }

        const formatAgo = (sec) => {
            if (sec < 60) return `${sec}s ago`;
            if (sec < 3600) return `${Math.floor(sec / 60)}m ago`;
            return `${Math.floor(sec / 3600)}h ago`;
        };

        // Phase 2: In-Flight Polling (pollStatus is IN_PROGRESS, or due right now within 0 to -8s)
        if (pollStatus === 'IN_PROGRESS' || (diffSec !== null && diffSec <= 0 && diffSec >= -8)) {
            if (wrapper) {
                wrapper.innerHTML = `<span class="badge bg-warning-subtle text-warning-emphasis border border-warning px-2 py-0.5"><span class="spinner-border spinner-border-sm me-1" style="width: 0.65rem; height: 0.65rem; border-width: 0.15em;"></span>Polling...</span>`;
            } else if (secEl) {
                secEl.innerHTML = `<span class="spinner-border spinner-border-sm me-1" style="width: 0.65rem; height: 0.65rem;"></span>Polling...`;
            }
            if (labelEl) {
                labelEl.innerHTML = `<i class="bi bi-arrow-repeat me-1"></i>Sync Status:`;
            }
        }
        // Phase 1: Countdown (next_poll is in the future)
        else if (diffSec !== null && diffSec > 0) {
            const tooltip = lastAgoSec !== null ? `Last polled ${formatAgo(lastAgoSec)}` : `Next poll in ${diffSec}s`;
            if (wrapper) {
                wrapper.innerHTML = `<span class="badge bg-primary-subtle text-primary border" title="${tooltip}"><i class="bi bi-clock me-1 text-primary"></i><span class="countdown-sec">${diffSec}s</span></span>`;
            } else if (secEl) {
                secEl.textContent = `${diffSec}s`;
                secEl.className = 'countdown-sec text-primary fw-bold';
            }
            if (labelEl) {
                labelEl.innerHTML = `<i class="bi bi-broadcast me-1"></i>Next Poll / Ping:`;
            }
        }
        // Phase 3: Freshness / Completed / Overdue (diffSec < -8 or no next poll, but last poll exists)
        else if (lastAgoSec !== null) {
            const agoStr = formatAgo(lastAgoSec);
            if (wrapper) {
                wrapper.innerHTML = `<span class="badge bg-light text-secondary border" title="Last polled: ${lastIso}"><i class="bi bi-check2-circle text-success me-1"></i>Updated ${agoStr}</span>`;
            } else if (secEl) {
                secEl.textContent = `Updated ${agoStr}`;
                secEl.className = 'countdown-sec text-muted';
            }
            if (labelEl) {
                labelEl.innerHTML = `<i class="bi bi-check2-circle me-1 text-success"></i>Telemetry Status:`;
            }
        }
        // Fallback: Pending
        else {
            if (wrapper) {
                wrapper.innerHTML = `<span class="badge bg-light text-muted border">Pending</span>`;
            } else if (secEl) {
                secEl.textContent = 'Pending';
                secEl.className = 'countdown-sec text-muted';
            }
            if (labelEl) {
                labelEl.innerHTML = `<i class="bi bi-broadcast me-1"></i>Next Poll / Ping:`;
            }
        }
    });

    // Update Active OLT Hero Telemetry Strip Countdown
    const heroLastEl = document.getElementById('heroLastPoll');
    const heroNextEl = document.getElementById('heroNextPoll');
    const elHdrSched = document.getElementById('headerScheduleRow');
    if (elHdrSched && (heroLastEl || heroNextEl)) {
        const nextIso = elHdrSched.getAttribute('data-next-poll');
        const lastIso = elHdrSched.getAttribute('data-last-poll');
        const pollStatus = (elHdrSched.getAttribute('data-poll-status') || '').toUpperCase();

        if (pollStatus === 'IN_PROGRESS') {
            if (heroNextEl) heroNextEl.textContent = 'polling...';
        } else if (nextIso) {
            const target = new Date(nextIso.endsWith('Z') ? nextIso : nextIso + 'Z').getTime();
            if (!isNaN(target)) {
                const diffSec = Math.round((target - now) / 1000);
                if (diffSec > 0 && heroNextEl) heroNextEl.textContent = `in ${diffSec}s`;
                else if (heroNextEl) heroNextEl.textContent = 'due now';
            }
        }
        if (lastIso) {
            const lastTarget = new Date(lastIso.endsWith('Z') ? lastIso : lastIso + 'Z').getTime();
            if (!isNaN(lastTarget)) {
                const lastAgoSec = Math.max(0, Math.round((now - lastTarget) / 1000));
                const formatAgo = (sec) => {
                    if (sec < 60) return `${sec}s ago`;
                    if (sec < 3600) return `${Math.floor(sec / 60)}m ago`;
                    return `${Math.floor(sec / 3600)}h ago`;
                };
                if (heroLastEl) heroLastEl.textContent = formatAgo(lastAgoSec);
            }
        }
    }
}
setInterval(tickOltCountdowns, 1000);

async function quickPingOlt(oltId, event) {
    if (event) event.stopPropagation();
    const btn = event?.currentTarget;
    if (btn) btn.innerHTML = '<span class="spinner-border spinner-border-sm"></span>';
    try {
        const res = await fetch(`/api/network/olts/${oltId}/test`, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        const data = await res.json();
        if (data.success) {
            alert(`Ping Response for OLT #${oltId}:\nâ€¢ Status: ${data.status}\nâ€¢ Latency: ${data.latency_ms} ms\nâ€¢ Packet Loss: ${data.packet_loss}%`);
        } else {
            alert(`Ping Failed: ${data.message || 'Host unreachable'}`);
        }
    } catch (e) {
        alert(`Error executing ping check: ${e.message}`);
    } finally {
        if (btn) btn.innerHTML = '<i class="bi bi-broadcast"></i>';
    }
}

function setFleetFilter(status, btn) {
    currentFleetFilter = status;
    if (oltFilterDrawer) oltFilterDrawer.set('status', status, false);
    filterFleetGrid();
}

function resetOltFleetFilters() {
    currentFleetFilter = 'ALL';
    currentArchFilter = 'ALL';
    currentVendorFilter = '';
    if (oltFilterDrawer) oltFilterDrawer.reset(true);
    else renderFleetView(oltsList);
}

function showOltFleetView(pushUrl = true) {
    currentOltId = null;
    if (window.OrbiOltSubnav) {
        OrbiOltSubnav.setActiveOltId('');
        if (typeof OrbiOltSubnav.updateActiveOltContext === 'function') OrbiOltSubnav.updateActiveOltContext(null);
    }
    const subnavEl = document.getElementById('oltSubnavMount');
    if (subnavEl) subnavEl.style.display = 'none';
    currentOltData = null;
    const fleetView = document.getElementById('oltFleetView');
    const detailView = document.getElementById('oltDetailView');
    if (fleetView) fleetView.style.display = 'block';
    if (detailView) detailView.style.display = 'none';
    if (pushUrl) {
        const urlParams = new URLSearchParams(window.location.search);
        urlParams.delete('id');
        urlParams.delete('tab');
        urlParams.delete('onu_id');
        const newQuery = urlParams.toString();
        const newUrl = window.location.pathname + (newQuery ? `?${newQuery}` : '');
        window.history.pushState({}, '', newUrl);
    }
    window.scrollTo({ top: 0, behavior: 'smooth' });
    renderFleetPillStrip();
    renderBreadcrumbOltSwitcher();
    setFleetViewMode(fleetViewMode);
}

window.addEventListener('popstate', () => {
    const params = new URLSearchParams(window.location.search);
    const id = params.get('id');
    const tab = params.get('tab');
    if (id && oltsList && oltsList.some(o => String(o.id) === String(id))) {
        selectOlt(id, false, tab);
    } else {
        showOltFleetView(false);
    }
});

async function selectOlt(oltId, pushUrl = true, targetTab = null) {
    currentOltId = oltId;
    currentOltData = (typeof oltsList !== 'undefined' && Array.isArray(oltsList)) ? oltsList.find(o => String(o.id) === String(oltId)) : null;
    const subnavEl = document.getElementById('oltSubnavMount');
    if (subnavEl) subnavEl.style.display = '';
    if (window.OrbiOltSubnav) {
        OrbiOltSubnav.setActiveOltId(oltId);
        if (currentOltData && typeof OrbiOltSubnav.updateActiveOltContext === 'function') {
            OrbiOltSubnav.updateActiveOltContext(currentOltData);
        }
    }
    const _t = String(targetTab || '').toLowerCase();
    if (_t && _t !== 'overview') { selectOltTab(_t); return; }
    selectedPonId = null;
    renderFleetPillStrip();
    renderBreadcrumbOltSwitcher();

    const selector = document.getElementById('oltDeviceSelector');
    if (selector) selector.value = oltId;

    document.getElementById('oltFleetView').style.display = 'none';
    document.getElementById('oltDetailView').style.display = 'block';

    // Determine active tab (overview, interfaces, pons, alarms, downtime)
    const tabName = (targetTab || 'overview').toLowerCase();
    const isMacTab = tabName === 'mactable';
    const effectiveTab = isMacTab ? 'pons' : tabName;
    const tabBtnId = `${effectiveTab}-tab`;
    const tabPaneId = `tab-${effectiveTab}`;

    document.querySelectorAll('#oltTab .nav-link').forEach(btn => btn.classList.remove('active'));
    const targetTabBtn = document.getElementById(tabBtnId) || document.getElementById('overview-tab');
    if (targetTabBtn) targetTabBtn.classList.add('active');

    document.querySelectorAll('#oltTabContent .tab-pane').forEach(pane => {
        if (pane.id === tabPaneId || (!document.getElementById(tabPaneId) && pane.id === 'tab-overview')) {
            pane.classList.add('show', 'active');
        } else {
            pane.classList.remove('show', 'active');
        }
    });

    if (pushUrl) {
        const tabParam = tabName !== 'overview' ? `&tab=${tabName}` : '';
        window.history.pushState({}, '', `?id=${oltId}${tabParam}`);
    }

    window.scrollTo({ top: 0, behavior: 'smooth' });
    await refreshCurrentOLT();

    if (effectiveTab === 'interfaces') {
        loadInterfaces();
    } else if (effectiveTab === 'pons') {
        if (isMacTab) {
            if (typeof setOnuMacMode === 'function') setOnuMacMode('mac');
            await loadActiveOltMacTable();
        } else {
            if (typeof setOnuMacMode === 'function') setOnuMacMode('onu');
            loadPonAndOnus();
        }
    } else if (effectiveTab === 'sfps') {
        loadSfpsTab();
    }
}

function openEditModalFor(oltId) {
    currentOltId = oltId;
    const selector = document.getElementById('oltDeviceSelector');
    if (selector) selector.value = oltId;
    openEditModal();
}

async function onDeviceSelectChange() {
    const selector = document.getElementById('oltDeviceSelector');
    if (selector && selector.value) {
        await selectOlt(selector.value, true);
    }
}

async function refreshCurrentOLT() {
    if (!currentOltId) return;

    try {
        // 1. Fetch Consolidated OLT Snapshot
        let olt = null;
        const res = await fetch(`/api/network/olts/${currentOltId}/snapshot`, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (res.ok) {
            const snap = await res.json();
            const dev = snap.device || snap;
            olt = {
                ...dev,
                pons: snap.pons || snap.pon_ports || dev.pons || [],
                onus: snap.onus || dev.onus || [],
                interfaces: snap.interfaces || dev.interfaces || [],
                alarms: snap.alarms || dev.alarms || [],
                ...(snap.summary || {}),
                ...(snap.health || {})
            };
        } else {
            const fallbackRes = await fetch(`/api/network/olts/${currentOltId}`, {
                headers: { 'Authorization': `Bearer ${auth.token}` }
            });
            if (!fallbackRes.ok) return;
            olt = await fallbackRes.json();
        }

        currentOltData = olt;
        if (olt && typeof oltsList !== 'undefined' && Array.isArray(oltsList)) {
            const idx = oltsList.findIndex(o => String(o.id) === String(olt.id));
            if (idx >= 0) {
                oltsList[idx] = { ...oltsList[idx], ...olt };
            } else {
                oltsList.push(olt);
            }
            renderFleetPillStrip();
        }

        const displayIp = (olt.snmp_port && olt.snmp_port != 161) ? `${olt.ip_address}:${olt.snmp_port}` : olt.ip_address;
        const elOltTitle = document.getElementById('oltTitle');
        if (elOltTitle) elOltTitle.textContent = olt.name || 'OLT Diagnostics';
        const elSupportTier = document.getElementById('infoSupportTierBadge');
        if (elSupportTier) elSupportTier.innerHTML = renderSupportTierBadge(olt);
        const monSummary = getOltAccessSummary(olt);
        const userReadOnly = Boolean(window.OrbiOltSubnav && typeof OrbiOltSubnav.isCurrentUserReadOnly === 'function' && OrbiOltSubnav.isCurrentUserReadOnly());
        const elHeroMon = document.getElementById('heroMonitoringBadges');
        if (elHeroMon) {
            const upgradeLink = (monSummary.isReadOnly && !userReadOnly)
                ? `<button type="button" class="badge bg-warning-subtle text-warning-emphasis border border-warning" style="font-size:0.65rem;padding:2px 7px;cursor:pointer;" onclick="openEditModal()" title="Configure SNMP Write or SSH Access">Enable Write &rarr;</button>`
                : '';
            const roleBadge = userReadOnly
                ? `<span class="badge bg-warning-subtle text-warning-emphasis border border-warning" style="font-size:0.65rem;padding:2px 7px;" title="Your operator account is Read-Only"><i class="bi bi-person-lock me-1"></i>Role: Read-Only</span>`
                : '';
            elHeroMon.innerHTML = renderOltAccessBadges(olt, false) + upgradeLink + roleBadge;
        }
        if (window.OrbiOltSubnav && typeof OrbiOltSubnav.updateActiveOltContext === 'function') {
            OrbiOltSubnav.updateActiveOltContext(olt);
        }
        const sshBtn = document.getElementById('btnOltSshProvision');
        if (sshBtn) {
            sshBtn.classList.toggle('d-none', !monSummary.canSshCli || userReadOnly);
        }
        const rwLbl = document.getElementById('menuOltRwLabel');
        if (rwLbl) {
            rwLbl.textContent = monSummary.isReadOnly ? 'Configure Write / SSH Access' : 'SNMP RW & SSH Controls';
        }
        refreshWalkButtonState(olt);
        const elInfoIp = document.getElementById('infoIpAddress');
        if (elInfoIp) elInfoIp.textContent = displayIp;
        const linkIp = document.getElementById('linkIpAddress');
        if (linkIp) {
            linkIp.href = getOltWebGuiUrl(olt);
            linkIp.title = `Open OLT Web Management Interface (${getOltWebGuiUrl(olt)})`;
        }
        const btnGui = document.getElementById('btnOltWebGui');
        if (btnGui) {
            btnGui.href = getOltWebGuiUrl(olt);
            btnGui.title = `Open OLT Web Management Interface (${getOltWebGuiUrl(olt)})`;
        }

        const elSnmpVer = document.getElementById('infoSnmpVer');
        if (elSnmpVer) elSnmpVer.textContent = `${olt.snmp_version || 'v2c'} : ${olt.snmp_port || 161}`;

        // Update Architecture Badge & Visualizer Titles
        const isEpon = isEponDevice(olt);
        const infoArchBadgeEl = document.getElementById('infoArchBadge');
        if (infoArchBadgeEl) {
            infoArchBadgeEl.className = 'd-none';
            infoArchBadgeEl.style.display = 'none';
        }
        const rackChassisTag = document.querySelector('.chassis-rack-header .badge');
        if (rackChassisTag) {
            rackChassisTag.textContent = isEpon ? 'SyROtech EPON 1U' : 'SyROtech GPON 1U';
            rackChassisTag.className = isEpon ? 'badge bg-info text-white fw-bold text-uppercase' : 'badge bg-danger text-white fw-bold text-uppercase';
        }
        const rackPonTitleEl = document.getElementById('rackPonPortsTitle');
        if (rackPonTitleEl) {
            rackPonTitleEl.innerHTML = isEpon
                ? '<i class="bi bi-hdd-network text-info me-1"></i>EPON SFP Optical Ports (1.25G Symmetric)'
                : '<i class="bi bi-hdd-network text-emerald-400 me-1"></i>GPON SFP Optical Ports (2.488G / 1.244G)';
        }

        // Update 1U Physical Rack Chassis Header
        const rackChassisNameEl = document.getElementById('rackChassisName');
        if (rackChassisNameEl) rackChassisNameEl.textContent = olt.name || (isEpon ? 'SyROtech EPON OLT' : 'SyROtech GPON OLT');
        const rackChassisIpEl = document.getElementById('rackChassisIp');
        if (rackChassisIpEl) rackChassisIpEl.textContent = olt.ip_address;

        const isOnline = olt.status === 'ONLINE';
        const statusColor = isOnline ? 'success' : (olt.status === 'MAINTENANCE' ? 'warning' : 'danger');
        const statusLabel = olt.status || 'UNKNOWN';
        const elStatusBadge = document.getElementById('infoStatusBadge');
        if (elStatusBadge) elStatusBadge.innerHTML = `<span class="badge bg-${statusColor} text-uppercase fs-6">${statusLabel}</span>`;

        // Freshness indicator & Header Schedule Row
        const freshnessEl = document.getElementById('infoFreshness');
        if (freshnessEl) {
            if (isOnline) {
                freshnessEl.innerHTML = `<span class="badge bg-success-subtle text-success"><i class="bi bi-broadcast me-1"></i>Live</span>`;
            } else if (olt.is_stale) {
                freshnessEl.innerHTML = `<span class="badge bg-warning text-dark"><i class="bi bi-clock-history me-1"></i>STALE</span>`;
            } else {
                freshnessEl.innerHTML = ``;
            }
        }

        const elHdrSched = document.getElementById('headerScheduleRow');
        if (elHdrSched) {
            elHdrSched.setAttribute('data-next-poll', olt.next_ping_poll || olt.next_health_poll || '');
            elHdrSched.setAttribute('data-last-poll', olt.last_ping_poll || olt.last_polled_at || '');
            elHdrSched.setAttribute('data-poll-status', olt.poll_status || '');
            elHdrSched.setAttribute('data-olt-id', olt.id);
        }
        tickOltCountdowns();

        // 1U Rack Header & LEDs
        const elRackChassisName = document.getElementById('rackChassisName');
        if (elRackChassisName) elRackChassisName.textContent = olt.sys_name || (olt.capabilities && olt.capabilities.sys_name) || olt.name || 'GPON OLT';
        const elRackIp = document.getElementById('rackChassisIp');
        if (elRackIp) elRackIp.textContent = olt.ip_address || '0.0.0.0';

        // Dual Power Supplies
        const pwr1 = (olt.power1_status != null) ? olt.power1_status : (olt.capabilities ? olt.capabilities.power1_status : (isOnline ? 1 : 0));
        const pwr2 = (olt.power2_status != null) ? olt.power2_status : (olt.capabilities ? olt.capabilities.power2_status : 0);
        const elPwr1 = document.getElementById('rackLedPwr1');
        if (elPwr1) elPwr1.className = (isOnline && (pwr1 === 1 || pwr1 === '1')) ? 'chassis-led chassis-led-green' : (isOnline ? 'chassis-led chassis-led-red' : 'chassis-led chassis-led-dark');
        const elPwr2 = document.getElementById('rackLedPwr2');
        if (elPwr2) elPwr2.className = (isOnline && (pwr2 === 1 || pwr2 === '1')) ? 'chassis-led chassis-led-green' : (isOnline ? 'chassis-led chassis-led-red' : 'chassis-led chassis-led-dark');

        // Chassis SYS and FAN LEDs
        const elSysLed = document.getElementById('rackLedSys');
        if (elSysLed) elSysLed.className = isOnline ? 'chassis-led chassis-led-green' : 'chassis-led chassis-led-dark';
        const elFanLed = document.getElementById('rackLedFan');
        if (elFanLed) elFanLed.className = isOnline ? 'chassis-led chassis-led-green' : 'chassis-led chassis-led-dark';

        // Update Gauges with actual values (strictly zero/null if offline)
        const cpuVal = isOnline ? olt.cpu_usage : 0;
        const memVal = isOnline ? olt.memory_usage : 0;
        const tempVal = (isOnline && olt.temperature != null && olt.temperature > 0 && olt.temperature < 85) ? olt.temperature : null;
        const latVal = (isOnline && olt.last_response_time_ms != null) ? olt.last_response_time_ms : 0;
        const upVal = (isOnline && olt.uptime_formatted && olt.uptime_formatted !== '0s') ? olt.uptime_formatted : (isOnline && olt.uptime_days ? `${olt.uptime_days}d` : '0s');

        const elGaugeCpu = document.getElementById('gaugeCpu');
        if (elGaugeCpu) elGaugeCpu.textContent = cpuVal != null ? `${cpuVal}%` : (isOnline ? '--%' : '0%');
        const elBarCpu = document.getElementById('barCpu');
        if (elBarCpu) elBarCpu.style.width = `${cpuVal || 0}%`;
        const elGaugeMem = document.getElementById('gaugeMem');
        if (elGaugeMem) elGaugeMem.textContent = memVal != null ? `${memVal}%` : (isOnline ? '--%' : '0%');
        const elBarMem = document.getElementById('barMem');
        if (elBarMem) elBarMem.style.width = `${memVal || 0}%`;

        // Temperature: genuine ground truth or neutral placeholder
        const elGaugeTemp = document.getElementById('gaugeTemp');
        if (elGaugeTemp) elGaugeTemp.textContent = tempVal != null ? `${tempVal}Â°C` : (isOnline ? '--Â°C' : '--');
        const elBarTemp = document.getElementById('barTemp');
        if (elBarTemp) elBarTemp.style.width = tempVal != null ? `${Math.min(100, tempVal * 1.2)}%` : '0%';
        const elGaugeLatency = document.getElementById('gaugeLatency');
        if (elGaugeLatency) elGaugeLatency.textContent = `${latVal} ms`;

        // Running Time / Uptime
        const runningTimeStr = isOnline ? (olt.running_time || (olt.capabilities && olt.capabilities.running_time)) : null;
        let displayUp = isOnline ? upVal : '0s';
        if (runningTimeStr) {
            const m = runningTimeStr.match(/(\d+)\s*Days?\s*(\d+)\s*Hours?\s*(\d+)\s*Minutes?/i);
            if (m) {
                displayUp = `${m[1]}d ${m[2]}h ${m[3]}m`;
            }
        }
        const elGaugeUp = document.getElementById('gaugeUptime');
        if (elGaugeUp) elGaugeUp.textContent = displayUp;
        const elInfoUp = document.getElementById('infoUptime');
        if (elInfoUp) elInfoUp.textContent = displayUp;

        // Hardware Status Badge in Device Basic Information
        const devLiveInd = document.getElementById('devBasicLiveIndicator');
        if (devLiveInd) {
            if (isOnline) {
                devLiveInd.className = 'badge bg-success-subtle text-success border border-success px-2 py-1 fw-semibold font-monospace small';
                devLiveInd.innerHTML = '<span class="status-dot-pulse"></span>HARDWARE VERIFIED';
            } else {
                devLiveInd.className = 'badge bg-danger-subtle text-danger border border-danger px-2 py-1 fw-semibold font-monospace small';
                devLiveInd.innerHTML = '<i class="bi bi-x-circle me-1"></i>OFFLINE';
            }
        }

        // Populate Physical Device Basic Information Table (Hardware Ground Truth Only -- Rule 17)
        const elDevName = document.getElementById('devBasicSysName');
        if (elDevName) elDevName.textContent = olt.sys_name || (olt.capabilities && olt.capabilities.sys_name) || olt.name || '-';
        const elDevSerial = document.getElementById('devBasicSerial');
        if (elDevSerial) elDevSerial.textContent = olt.serial_number || (olt.capabilities && olt.capabilities.serial_number) || '-';
        const elDevHw = document.getElementById('devBasicHwVer');
        if (elDevHw) elDevHw.textContent = olt.hardware_version || (olt.capabilities && olt.capabilities.hardware_version) || '-';
        const elDevSw = document.getElementById('devBasicSwVer');
        if (elDevSw) elDevSw.textContent = olt.firmware_version || (olt.capabilities && olt.capabilities.firmware_version) || '-';
        const elDevMac = document.getElementById('devBasicMac');
        if (elDevMac) elDevMac.textContent = olt.mac_address || (olt.capabilities && olt.capabilities.mac_address) || '-';
        const elDevRunTime = document.getElementById('devBasicRunTime');
        if (elDevRunTime) elDevRunTime.textContent = isOnline ? (runningTimeStr || (olt.uptime_formatted && olt.uptime_formatted !== '0s' ? olt.uptime_formatted : '-')) : '-';
        const elDevTemp = document.getElementById('devBasicTemp');
        if (elDevTemp) elDevTemp.textContent = tempVal != null ? `${tempVal} Â°C` : '-';
        const elDevCpu = document.getElementById('devBasicCpu');
        if (elDevCpu) elDevCpu.textContent = cpuVal != null ? `CPU: ${cpuVal}%` : 'CPU: -';
        const elDevMem = document.getElementById('devBasicMem');
        if (elDevMem) elDevMem.textContent = memVal != null ? `RAM: ${memVal}%` : 'RAM: -';
        const elDevSysTime = document.getElementById('devBasicSysTime');
        if (elDevSysTime) elDevSysTime.textContent = new Date().toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' }) + ' IST';
        const elDevWebLink = document.getElementById('devBasicWebGuiLink');
        if (elDevWebLink) {
            elDevWebLink.href = getOltWebGuiUrl(olt);
            elDevWebLink.title = `Open OLT Web Management Interface (${getOltWebGuiUrl(olt)})`;
        }

        // Load Sub-Resources
        loadHealthMetrics('24h');
        loadPonAndOnus();
        loadInterfaces();
        loadActiveOltMacTable();
        loadOltDowntimeHistory();
        checkOltMassOutage();
        loadLldpNeighbors();
        loadAutoFindOnus();

        try { updateHeroKpiCards(olt); } catch (e) { console.error('updateHeroKpiCards error:', e); }
        try { renderOverviewCharts(olt); } catch (e) { console.error('renderOverviewCharts error:', e); }
        try { renderPonSummaryTable(olt); } catch (e) { console.error('renderPonSummaryTable error:', e); }
        try { renderRecentAlarmsTable(olt.alarms || olt.recent_alarms || []); } catch (e) { console.error('renderRecentAlarmsTable error:', e); }
        try { renderBreadcrumbOltSwitcher(); } catch (e) { console.error('renderBreadcrumbOltSwitcher error:', e); }

    } catch (e) {
        console.error('Error refreshing OLT details:', e);
    }
}

// =========================================================================
// Historical OLT Reachability & Downtime Log
// =========================================================================
async function loadOltDowntimeHistory() {
    if (!currentOltId) return;
    const tbody = document.getElementById('oltDowntimeTbody');
    const badge = document.getElementById('oltDowntimeCountBadge');
    if (tbody) {
        tbody.innerHTML = '<tr><td colspan="5" class="text-center py-3 text-muted"><div class="spinner-border spinner-border-sm text-primary me-2"></div>Loading downtime logs...</td></tr>';
    }

    try {
        const res = await fetch(`/api/network/olts/${currentOltId}/downtime-history`, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (!res.ok) {
            if (tbody) tbody.innerHTML = '<tr><td colspan="5" class="text-center py-3 text-muted">Failed to load downtime history.</td></tr>';
            return;
        }
        const data = await res.json();
        const items = data.items || [];
        if (badge) badge.textContent = `${items.length} records`;

        if (!items.length) {
            if (tbody) tbody.innerHTML = '<tr><td colspan="5" class="text-center py-3 text-muted"><i class="bi bi-check-circle text-success me-1"></i>No historical downtime recorded for this OLT. Operational record clean.</td></tr>';
            return;
        }

        if (tbody) {
            tbody.innerHTML = items.map(item => {
                const isOngoing = item.status === 'ongoing' || !item.resolved_at;
                const statusBadge = isOngoing
                    ? '<span class="status-pill status-pill-offline"><span class="status-dot"></span>OFFLINE</span>'
                    : '<span class="status-pill status-pill-online"><span class="status-dot"></span>RESOLVED</span>';

                const startDisplay = item.started_at_ist || (item.started_at ? new Date(item.started_at).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' }) : '-');
                const endDisplay = isOngoing ? '<span class="text-danger fw-semibold">Ongoing Incident</span>' : (item.resolved_at_ist || (item.resolved_at ? new Date(item.resolved_at).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' }) : '-'));
                const durDisplay = item.duration_formatted || (item.duration_seconds ? `${Math.floor(item.duration_seconds / 60)}m ${item.duration_seconds % 60}s` : (isOngoing ? '<span class="badge bg-danger text-white">Active</span>' : '-'));

                return `
                <tr>
                    <td>${statusBadge}</td>
                    <td><span class="font-monospace text-slate-800 small">${escapeHtml(startDisplay)}</span></td>
                    <td><span class="font-monospace text-slate-800 small">${endDisplay}</span></td>
                    <td><span class="badge bg-light text-dark border font-mono-num">${durDisplay}</span></td>
                    <td><span class="text-secondary small">${escapeHtml(item.cause || 'Reachability / SNMP Failure')}</span></td>
                </tr>
                `;
            }).join('');
        }
    } catch (err) {
        console.warn('Error loading OLT downtime history:', err);
        if (tbody) tbody.innerHTML = '<tr><td colspan="5" class="text-center py-3 text-danger"><i class="bi bi-exclamation-triangle me-1"></i>Network error loading downtime logs.</td></tr>';
    }
}

// =========================================================================
// Dedicated ONU Downtime History Modal & Log Engine
// =========================================================================
let currentOnuDowntimeTarget = { id: null, serial: '', name: '' };
let currentOnuDowntimeScope = 'single'; // 'single' | 'all'

function openOnuDowntimeModal(onuId, serial, name) {
    currentOnuDowntimeTarget = { id: onuId, serial: serial || '', name: name || '' };
    currentOnuDowntimeScope = 'single';

    const modalTitle = document.getElementById('onuDowntimeModalLabel');
    const modalSub = document.getElementById('onuDowntimeModalSub');
    if (modalTitle) modalTitle.textContent = `ONU Downtime Log: ${serial || name || onuId}`;
    if (modalSub) modalSub.textContent = `Physical Hardware Serial: ${serial || 'N/A'} | Index: ${onuId}`;

    const btnSingle = document.getElementById('btnScopeSelectedOnu');
    const btnAll = document.getElementById('btnScopeAllOnus');
    if (btnSingle) { btnSingle.classList.add('active', 'btn-primary'); btnSingle.classList.remove('btn-outline-primary', 'btn-outline-secondary'); }
    if (btnAll) { btnAll.classList.remove('active', 'btn-primary'); btnAll.classList.add('btn-outline-secondary'); }

    loadOnuDowntimeData();
    const modalEl = document.getElementById('onuDowntimeModal');
    if (modalEl) {
        const modal = bootstrap.Modal.getInstance(modalEl) || new bootstrap.Modal(modalEl);
        modal.show();
    }
}

function openOnuFleetDowntimeModal() {
    currentOnuDowntimeTarget = { id: null, serial: '', name: '' };
    currentOnuDowntimeScope = 'all';

    const modalTitle = document.getElementById('onuDowntimeModalLabel');
    const modalSub = document.getElementById('onuDowntimeModalSub');
    if (modalTitle) modalTitle.textContent = `All OLT ONUs Historical Downtime Fleet Log`;
    if (modalSub) modalSub.textContent = `Aggregated downtime and power outage logs across all connected ONUs on this OLT`;

    const btnSingle = document.getElementById('btnScopeSelectedOnu');
    const btnAll = document.getElementById('btnScopeAllOnus');
    if (btnSingle) { btnSingle.classList.remove('active', 'btn-primary'); btnSingle.classList.add('btn-outline-primary'); }
    if (btnAll) { btnAll.classList.add('active', 'btn-primary'); btnAll.classList.remove('btn-outline-secondary'); }

    loadOnuDowntimeData();
    const modalEl = document.getElementById('onuDowntimeModal');
    if (modalEl) {
        const modal = bootstrap.Modal.getInstance(modalEl) || new bootstrap.Modal(modalEl);
        modal.show();
    }
}

function switchOnuDowntimeScope(scope) {
    currentOnuDowntimeScope = scope;
    const btnSingle = document.getElementById('btnScopeSelectedOnu');
    const btnAll = document.getElementById('btnScopeAllOnus');
    if (scope === 'single') {
        if (btnSingle) { btnSingle.classList.add('active', 'btn-primary'); btnSingle.classList.remove('btn-outline-primary', 'btn-outline-secondary'); }
        if (btnAll) { btnAll.classList.remove('active', 'btn-primary'); btnAll.classList.add('btn-outline-secondary'); }
        if (!currentOnuDowntimeTarget.id && onusListCache && onusListCache.length > 0) {
            currentOnuDowntimeTarget.id = onusListCache[0].id || onusListCache[0].onu_index;
            currentOnuDowntimeTarget.serial = onusListCache[0].serial_number || onusListCache[0].info || '';
            currentOnuDowntimeTarget.name = onusListCache[0].descriptions || onusListCache[0].name || '';
        }
    } else {
        if (btnSingle) { btnSingle.classList.remove('active', 'btn-primary'); btnSingle.classList.add('btn-outline-primary'); }
        if (btnAll) { btnAll.classList.add('active', 'btn-primary'); btnAll.classList.remove('btn-outline-secondary'); }
    }
    loadOnuDowntimeData();
}

async function loadOnuDowntimeData() {
    const tbody = document.getElementById('onuDowntimeTbody');
    const summary = document.getElementById('onuDowntimeModalSummary');
    if (tbody) tbody.innerHTML = '<tr><td colspan="6" class="text-center py-4 text-muted"><div class="spinner-border spinner-border-sm text-primary me-2"></div>Loading historical ONU downtime logs...</td></tr>';

    try {
        let url;
        if (currentOnuDowntimeScope === 'single' && currentOnuDowntimeTarget.id) {
            url = `/api/network/onus/${currentOnuDowntimeTarget.id}/downtime-history`;
        } else {
            url = `/api/network/olts/${currentOltId}/onu-downtime-history`;
        }

        const res = await fetch(url, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (!res.ok) {
            if (tbody) tbody.innerHTML = '<tr><td colspan="6" class="text-center py-4 text-muted">Failed to load ONU downtime history.</td></tr>';
            return;
        }
        const data = await res.json();
        const items = data.items || [];
        if (summary) summary.textContent = `Total Recorded Outages: ${items.length}`;

        if (!items.length) {
            if (tbody) tbody.innerHTML = '<tr><td colspan="6" class="text-center py-4 text-muted"><i class="bi bi-check-circle text-success me-1"></i>No historical downtime recorded for this selection. Clean uptime record.</td></tr>';
            return;
        }

        if (tbody) {
            tbody.innerHTML = items.map(item => {
                const isOngoing = item.status === 'ongoing' || !item.resolved_at;
                const statusBadge = isOngoing
                    ? '<span class="status-pill status-pill-offline"><span class="status-dot"></span>OFFLINE</span>'
                    : '<span class="status-pill status-pill-online"><span class="status-dot"></span>RESOLVED</span>';

                const startDisplay = item.started_at_ist || (item.started_at ? new Date(item.started_at).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' }) : '-');
                const endDisplay = isOngoing ? '<span class="text-danger fw-semibold">Ongoing Outage</span>' : (item.resolved_at_ist || (item.resolved_at ? new Date(item.resolved_at).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' }) : '-'));
                const durDisplay = item.duration_formatted || (item.duration_seconds ? `${Math.floor(item.duration_seconds / 60)}m ${item.duration_seconds % 60}s` : (isOngoing ? '<span class="badge bg-danger text-white">Active</span>' : '-'));

                let causeBadge = item.cause || 'Offline / Signal Loss';
                if (causeBadge.toLowerCase().includes('dying gasp') || causeBadge.toLowerCase().includes('power')) {
                    causeBadge = `<span class="badge bg-danger-subtle text-danger border border-danger">${escapeHtml(item.cause)}</span>`;
                } else if (causeBadge.toLowerCase().includes('los') || causeBadge.toLowerCase().includes('fiber')) {
                    causeBadge = `<span class="badge bg-warning-subtle text-warning border border-warning">${escapeHtml(item.cause)}</span>`;
                } else {
                    causeBadge = `<span class="text-secondary small">${escapeHtml(item.cause)}</span>`;
                }

                return `
                <tr>
                    <td>${statusBadge}</td>
                    <td>
                        <div class="fw-bold small text-dark">${escapeHtml(item.onu_name || item.serial_number || '-')}</div>
                        <code class="text-primary font-monospace" style="font-size: 0.72rem;">${escapeHtml(item.serial_number || '-')}</code>
                    </td>
                    <td><span class="font-monospace text-slate-800 small">${escapeHtml(startDisplay)}</span></td>
                    <td><span class="font-monospace text-slate-800 small">${endDisplay}</span></td>
                    <td><span class="badge bg-light text-dark border font-mono-num">${durDisplay}</span></td>
                    <td>${causeBadge}</td>
                </tr>
                `;
            }).join('');
        }
    } catch (err) {
        console.warn('Error loading ONU downtime logs:', err);
        if (tbody) tbody.innerHTML = '<tr><td colspan="6" class="text-center py-4 text-danger"><i class="bi bi-exclamation-triangle me-1"></i>Network error loading ONU downtime records.</td></tr>';
    }
}

// =========================================================================
// MAC Table Mode Switcher & Offline MAC Historical Logging
// =========================================================================
let currentMacViewMode = 'active'; // 'active' | 'offline'

function setMacViewMode(mode) {
    currentMacViewMode = mode;
    const btnActive = document.getElementById('btnMacModeActive');
    const btnOffline = document.getElementById('btnMacModeOffline');
    const tableEl = document.getElementById('tablePonMac');
    const thead = tableEl ? tableEl.querySelector('thead') : null;

    if (mode === 'active') {
        if (btnActive) { btnActive.classList.add('active', 'btn-primary'); btnActive.classList.remove('btn-outline-primary', 'btn-outline-secondary'); }
        if (btnOffline) { btnOffline.classList.remove('active', 'btn-primary'); btnOffline.classList.add('btn-outline-secondary'); }
        if (thead) {
            thead.innerHTML = `
                <tr>
                    <th style="width: 55px;">Index</th>
                    <th style="width: 80px;">VLAN ID</th>
                    <th style="width: 125px;">Hardware MAC</th>
                    <th style="width: 110px;">Vendor OUI Name</th>
                    <th style="width: 75px;">Type</th>
                    <th style="width: 85px;">Chassis Slot</th>
                    <th style="width: 95px;">Physical PON Port</th>
                    <th style="width: 80px;">ONU Index</th>
                    <th style="width: 110px;">Gemport Index:Id</th>
                    <th>ONU Identifier / Hardware Name</th>
                    <th style="width: 95px;">Status</th>
                    <th style="width: 85px;" class="text-end">Action</th>
                </tr>
            `;
        }
        loadActiveOltMacTable();
    } else {
        if (btnActive) { btnActive.classList.remove('active', 'btn-primary'); btnActive.classList.add('btn-outline-secondary'); }
        if (btnOffline) { btnOffline.classList.add('active', 'btn-primary'); btnOffline.classList.remove('btn-outline-secondary'); }
        if (thead) {
            thead.innerHTML = `
                <tr>
                    <th style="width: 60px;">Index</th>
                    <th>MAC Address</th>
                    <th style="width: 90px;">VLAN</th>
                    <th style="width: 110px;">Pon:Onu</th>
                    <th style="width: 110px;">Status</th>
                    <th>Disconnected At (IST)</th>
                    <th>Reconnected At (IST)</th>
                    <th style="width: 110px;">Duration</th>
                    <th>Offline Reason / Cause</th>
                </tr>
            `;
        }
        loadOfflineMacTable();
    }
}

async function loadOfflineMacTable() {
    if (!currentOltId) return;
    const tbody = document.getElementById('macTableBody');
    const badge = document.getElementById('macTableCountBadge');
    if (tbody) tbody.innerHTML = '<tr><td colspan="9" class="text-center py-4 text-muted"><div class="spinner-border spinner-border-sm text-primary me-2"></div>Loading historical offline MAC records...</td></tr>';

    try {
        const ponFilter = (document.getElementById('macFilterPonId') || {}).value || 'all';
        const vlanFilter = (document.getElementById('macFilterVlan') || {}).value || 'all';
        const searchQ = (document.getElementById('macTableSearchInput') || {}).value || '';

        let url = `/api/network/olts/${currentOltId}/mac-offline-history?pon_id=${encodeURIComponent(ponFilter)}&vlan=${encodeURIComponent(vlanFilter)}`;
        if (searchQ) url += `&search=${encodeURIComponent(searchQ)}`;

        const res = await fetch(url, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (!res.ok) {
            if (tbody) tbody.innerHTML = '<tr><td colspan="9" class="text-center py-4 text-muted">Failed to load offline MAC logs.</td></tr>';
            return;
        }
        const data = await res.json();
        const items = data.items || [];
        if (badge) badge.textContent = `${items.length} Offline Logs`;

        if (!items.length) {
            if (tbody) tbody.innerHTML = '<tr><td colspan="9" class="text-center py-4 text-muted"><i class="bi bi-check-circle text-success me-1"></i>No historical offline MAC events recorded for this OLT.</td></tr>';
            return;
        }

        if (tbody) {
            tbody.innerHTML = items.map((item, idx) => {
                const isOffline = item.status === 'offline' || !item.restored_at;
                const statusBadge = isOffline
                    ? '<span class="status-pill status-pill-offline"><span class="status-dot"></span>OFFLINE</span>'
                    : '<span class="status-pill status-pill-online"><span class="status-dot"></span>RESTORED</span>';

                const offDisplay = item.offline_at_ist || (item.offline_at ? new Date(item.offline_at).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' }) : '-');
                const resDisplay = isOffline ? '<span class="text-danger fw-semibold">Currently Offline</span>' : (item.restored_at_ist || (item.restored_at ? new Date(item.restored_at).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' }) : '-'));
                const durDisplay = item.duration_formatted || (item.duration_seconds ? `${Math.floor(item.duration_seconds / 60)}m ${item.duration_seconds % 60}s` : (isOffline ? '<span class="badge bg-danger text-white">Active</span>' : '-'));
                const ponOnu = (item.pon_id && item.onu_index) ? `PON${item.pon_id}:${item.onu_index}` : (item.pon_id ? `PON${item.pon_id}` : '-');

                return `
                <tr>
                    <td><span class="text-muted font-mono-num small">${idx + 1}</span></td>
                    <td><strong class="font-monospace text-dark">${escapeHtml(item.mac_address)}</strong></td>
                    <td><span class="badge bg-light text-dark border font-mono-num">${item.vlan_id || '-'}</span></td>
                    <td><span class="badge bg-secondary-subtle text-secondary font-monospace">${ponOnu}</span></td>
                    <td>${statusBadge}</td>
                    <td><span class="font-monospace text-slate-800 small">${escapeHtml(offDisplay)}</span></td>
                    <td><span class="font-monospace text-slate-800 small">${resDisplay}</span></td>
                    <td><span class="badge bg-light text-dark border font-mono-num">${durDisplay}</span></td>
                    <td><span class="text-secondary small">${escapeHtml(item.reason || 'Unlearned from CAM')}</span></td>
                </tr>
                `;
            }).join('');
        }
    } catch (err) {
        console.warn('Error loading offline MAC history:', err);
        if (tbody) tbody.innerHTML = '<tr><td colspan="9" class="text-center py-4 text-danger"><i class="bi bi-exclamation-triangle me-1"></i>Network error loading offline MAC logs.</td></tr>';
    }
}

// =========================================================================
// Mass Outage & OLT Critical Incident Alert Banner
// =========================================================================
async function checkOltMassOutage() {
    if (!currentOltId) return;
    const bannerContainer = document.getElementById('oltMassOutageBannerContainer');
    if (!bannerContainer) return;

    try {
        const res = await fetch(`/api/network/active-outages`, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (!res.ok) return;
        const data = await res.json();
        const outages = data.active_outages || [];

        // Filter for current OLT incidents or Mass Power Outage
        const currentOutages = outages.filter(o => o.device_id == currentOltId || o.incident_type === 'MASS_POWER_OUTAGE');
        if (!currentOutages.length) {
            bannerContainer.innerHTML = '';
            return;
        }

        bannerContainer.innerHTML = currentOutages.map(outage => {
            const isMassPower = outage.incident_type === 'MASS_POWER_OUTAGE' || (outage.title && outage.title.toLowerCase().includes('mass power'));
            const badgeClass = isMassPower ? 'bg-danger' : 'bg-warning text-dark';
            const badgeLabel = isMassPower ? 'MASS POWER OUTAGE DETECTED' : 'CRITICAL OUTAGE';
            const iconClass = isMassPower ? 'bi-lightning-fill' : 'bi-exclamation-octagon-fill';

            return `
            <div class="alert alert-danger border-danger shadow-sm d-flex justify-content-between align-items-center flex-wrap gap-2 p-3 mb-0" style="border-width: 2px;">
                <div class="d-flex align-items-center gap-3">
                    <div class="p-2.5 rounded-3 bg-danger text-white">
                        <i class="bi ${iconClass} fs-4"></i>
                    </div>
                    <div>
                        <div class="d-flex align-items-center gap-2 mb-1">
                            <span class="badge ${badgeClass} fw-bold px-2 py-1" style="letter-spacing: 0.5px;">${badgeLabel}</span>
                            <span class="badge bg-dark text-white font-mono-num">${escapeHtml(outage.severity || 'CRITICAL')}</span>
                            <span class="badge bg-danger-subtle text-danger border border-danger-subtle font-mono-num fw-bold">
                                <i class="bi bi-people-fill me-1"></i>${outage.affected_count || 0} ONUs Impacted
                            </span>
                        </div>
                        <h6 class="fw-bold mb-1 text-danger-emphasis">${escapeHtml(outage.title)}</h6>
                        <p class="mb-0 text-slate-700 small">${escapeHtml(outage.description || '')}</p>
                    </div>
                </div>
                <div class="d-flex align-items-center gap-2">
                    <span class="badge bg-white text-danger border border-danger font-mono-num py-1.5 px-2.5">
                        <i class="bi bi-clock-history me-1"></i>${outage.started_at ? formatIstTime(outage.started_at) : 'Active'}
                    </span>
                </div>
            </div>
            `;
        }).join('');
    } catch (err) {
        console.warn('Error checking mass outage:', err);
    }
}

async function loadHealthMetrics(timeframe = '24h', btn = null) {
    if (!currentOltId) return;
    if (btn && btn.parentElement) {
        btn.parentElement.querySelectorAll('button').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
    }
    try {
        const res = await fetch(`/api/network/olts/${currentOltId}/health?timeframe=${timeframe}`, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (!res.ok) return;
        const data = await res.json();
        const history = data.history || [];
        if (window.OrbiOltCharts && typeof window.OrbiOltCharts.renderOltHealthCharts === 'function') {
            window.OrbiOltCharts.renderOltHealthCharts(history, timeframe);
        }

        if (data.current) {
            const isOnline = (data.current.status || '').toUpperCase() === 'ONLINE';
            const cpu = isOnline && (data.current.cpu_usage !== null && data.current.cpu_usage !== undefined) ? data.current.cpu_usage : (isOnline ? null : 0);
            const mem = isOnline && (data.current.memory_usage !== null && data.current.memory_usage !== undefined) ? data.current.memory_usage : (isOnline ? null : 0);
            const temp = isOnline && (data.current.temperature !== null && data.current.temperature !== undefined && data.current.temperature > 0 && data.current.temperature < 85) ? data.current.temperature : null;
            const lat = isOnline && (data.current.last_response_time_ms !== null && data.current.last_response_time_ms !== undefined) ? data.current.last_response_time_ms : (isOnline ? 0 : 0);
            const currentUp = isOnline ? (data.current.uptime_formatted || (data.current.uptime_days ? `${data.current.uptime_days}d` : null)) : '0s';

            const elCpu = document.getElementById('gaugeCpu');
            const elBarCpu = document.getElementById('barCpu');
            if (elCpu) elCpu.textContent = cpu !== null ? `${cpu}%` : (isOnline ? '--%' : '0%');
            if (elBarCpu) elBarCpu.style.width = `${cpu || 0}%`;

            const elMem = document.getElementById('gaugeMem');
            const elBarMem = document.getElementById('barMem');
            if (elMem) elMem.textContent = mem !== null ? `${mem}%` : (isOnline ? '--%' : '0%');
            if (elBarMem) elBarMem.style.width = `${mem || 0}%`;

            const elTemp = document.getElementById('gaugeTemp');
            const elBarTemp = document.getElementById('barTemp');
            if (elTemp) elTemp.textContent = temp !== null ? `${temp}Â°C` : (isOnline ? '--Â°C' : '--');
            if (elBarTemp) elBarTemp.style.width = temp !== null ? `${Math.min(100, temp * 1.2)}%` : '0%';

            const elLat = document.getElementById('gaugeLatency');
            if (elLat) elLat.textContent = lat !== null ? `${lat} ms` : (isOnline ? '-- ms' : '0 ms');

            if (currentUp) {
                const elU = document.getElementById('gaugeUptime');
                if (elU) elU.textContent = currentUp;
                const elI = document.getElementById('infoUptime');
                if (elI) elI.textContent = currentUp;
            }
        }
    } catch (e) { console.error('Error loading health metrics:', e); }
}

function onPortSelectChange() {
    const val = document.getElementById('onuPortSelect')?.value;
    selectedPonId = val ? parseInt(val) : null;
    loadPonAndOnus();
}

async function loadPonAndOnus() {
    if (!currentOltId) return;
    try {
        // 1. Fetch PON Ports
        let ports = (currentOltData && (currentOltData.ports || currentOltData.pons)) || [];
        const pRes = await fetch(`/api/network/olts/${currentOltId}/pons`, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (pRes.ok) {
            const pData = await pRes.json();
            ports = (pData.ports || []).sort((a, b) => {
                const aId = a.port_id != null ? Number(a.port_id) : 9999;
                const bId = b.port_id != null ? Number(b.port_id) : 9999;
                if (aId !== bId) return aId - bId;
                return (a.name || '').localeCompare(b.name || '', undefined, { numeric: true, sensitivity: 'base' });
            });
            if (currentOltData) {
                currentOltData.ports = ports;
                currentOltData.pons = ports;
            }
            const pMatrix = document.getElementById('ponPortsMatrix');
            if (pMatrix) {
                pMatrix.innerHTML = ports.map(p => {
                    const isUp = p.oper_status === 'up';
                    const regOnus = p.registered_onus || 0;
                    const onlOnus = Math.min(regOnus, p.online_onus || 0);
                    const onuPct = regOnus > 0 ? Math.round((onlOnus / regOnus) * 100) : 0;
                    const isSelected = selectedPonId === p.id;
                    const downClass = !isUp ? 'pon-down' : '';
                    const selectedClass = isSelected ? 'selected' : '';

                    return `
                    <div class="col-6 col-md-4 col-lg-3">
                        <div class="pon-port-box ${downClass} ${selectedClass}" onclick="selectPonPort(${p.id})" title="Click to filter by ${escapeForAttr(p.name)}">
                            <!-- Header: Port Name & Status Badge -->
                            <div class="d-flex justify-content-between align-items-center mb-1.5">
                                <div class="d-flex align-items-center gap-1.5">
                                    <span class="status-dot-pulse ${isUp ? '' : 'danger'}" style="width: 6px; height: 6px;"></span>
                                    <strong class="font-monospace text-dark" style="font-size: 0.82rem; letter-spacing: -0.01em;">${escapeHtml(p.name)}</strong>
                                </div>
                                <span class="badge ${isUp ? 'bg-success-subtle text-success border border-success' : 'bg-danger-subtle text-danger border border-danger'} py-0 px-1.5 font-monospace fw-semibold" style="font-size: 0.62rem;">
                                    ${isUp ? 'UP' : 'DOWN'}
                                </span>
                            </div>
                            <!-- Subscribers & Mini Progress Bar -->
                            <div class="d-flex justify-content-between align-items-center mb-1" style="font-size: 0.70rem;">
                                <span class="text-muted">ONUs: <strong class="text-dark font-monospace">${onlOnus}/${regOnus}</strong></span>
                                <span class="text-muted font-monospace">${onuPct}%</span>
                            </div>
                            <div class="progress mb-2" style="height: 3px; background: #e2e8f0; border-radius: 999px;">
                                <div class="progress-bar ${isUp ? 'bg-success' : 'bg-danger'}" style="width: ${onuPct}%;"></div>
                            </div>
                            <!-- Optical Metrics Grid -->
                            <div class="d-flex justify-content-between align-items-center pt-1 border-top" style="font-size: 0.67rem; border-color: rgba(226, 232, 240, 0.7) !important;">
                                <div class="font-monospace text-truncate pe-1">
                                    <span class="text-muted">Rx:</span> <strong class="text-dark">${p.avg_rx_power_dbm ? p.avg_rx_power_dbm + ' dBm' : '-'}</strong>
                                </div>
                                <div class="font-monospace text-truncate text-end flex-shrink-0">
... [truncated for diff preview]
                                    <span class="${p.lowest_rx_power_dbm && p.lowest_rx_power_dbm < -27 ? 'badge bg-danger-subtle text-danger border border-danger px-1 py-0' : 'text-muted'}">${p.lowest_rx_power_dbm ? p.lowest_rx_power_dbm + ' dBm' : (p.tx_power_dbm ? 'Tx: ' + p.tx_power_dbm : '-')}</span>
                                </div>
                            </div>
                        </div>
                    </div>`;
                }).join('');
            }

            // Detect if OLT is EPON or GPON
            const currentOltObj = currentOltData || ((typeof oltsList !== 'undefined' && Array.isArray(oltsList)) ? oltsList.find(o => String(o.id) === String(currentOltId)) : null);
            const isEponDevice = (currentOltObj && (
                (currentOltObj.device_type === 'epon_olt') ||
                (currentOltObj.name && currentOltObj.name.toUpperCase().includes('EPON')) ||
                (currentOltObj.model && currentOltObj.model.toUpperCase().includes('EPON'))
            )) || ports.some(p => p.name && p.name.toUpperCase().includes('EPON'));
            const ponTypeLabel = isEponDevice ? 'EPON' : 'GPON';

            // Update 1U Physical Rack Chassis Header
            const ponTitleEl = document.getElementById('rackPonPortsTitle');
            if (ponTitleEl) {
                ponTitleEl.innerHTML = `<i class="bi bi-hdd-network text-emerald-400 me-1"></i>${ponTypeLabel} SFP Optical Ports (${isEponDevice ? '1.25G / 1.25G PX20+' : '2.488G / 1.244G Class C++'})`;
            }

            // Dynamically Render 1U Physical Rack Chassis SFP Cages
            const rackPonRow = document.getElementById('rackPonPortsRow');
            if (rackPonRow && ports.length > 0) {
                rackPonRow.innerHTML = ports.map((p, idx) => {
                    const portIndex = p.port_id || (idx + 1);
                    const pLabel = p.name ? (p.name.includes('/') ? p.name.split('/').pop() : p.name.replace(/[^0-9]/g, '')) : portIndex;
                    const isOnline = (p.online_onus || 0) > 0 || p.oper_status === 'up';
                    const isFilterActive = selectedPonId === p.id;
                    const txTxt = p.tx_power_dbm ? `${p.tx_power_dbm} dBm` : '-- dBm';
                    const regOnus = p.registered_onus || 0;
                    const onlOnus = Math.min(regOnus, p.online_onus || 0);
                    return `
                        <div class="chassis-port-cage ${isFilterActive ? 'active-filter' : ''}" id="rackPon-${portIndex}" onclick="selectPonPortFromRack(${portIndex})" title="Click to filter ${p.name || (ponTypeLabel + ' ' + portIndex)} ONUs">
                            <div class="d-flex justify-content-between align-items-center mb-0.5">
                                <span class="badge bg-light text-dark border border-slate-300" style="font-size: 0.62rem; padding: 1.5px 5px; font-weight: 600; line-height: 1;">${ponTypeLabel} ${pLabel}</span>
                                <span class="chassis-led ${isOnline ? 'chassis-led-online' : 'chassis-led-dark'}"></span>
                            </div>
                            <div class="fw-bold text-dark font-monospace pon-count-text" style="font-size: 0.82rem; line-height: 1.15;" id="rackPonCount-${portIndex}">${onlOnus}/${regOnus}</div>
                            <div class="text-muted font-monospace pon-power-text" style="font-size: 0.68rem; line-height: 1.15;" id="rackPonTx-${portIndex}">${txTxt}</div>
                        </div>`;
                }).join('');
            } else if (rackPonRow) {
                rackPonRow.innerHTML = [1, 2, 3, 4].map(i => `
                    <div class="chassis-port-cage" id="rackPon-${i}" onclick="selectPonPortFromRack(${i})" title="Click to filter ${ponTypeLabel} ${i} ONUs">
                        <div class="d-flex justify-content-between align-items-center mb-0.5">
                            <span class="badge bg-light text-dark border border-slate-300" style="font-size: 0.62rem; padding: 1.5px 5px; font-weight: 600; line-height: 1;">${ponTypeLabel} ${i}</span>
                            <span class="chassis-led chassis-led-dark"></span>
                        </div>
                        <div class="fw-bold text-dark font-monospace pon-count-text" style="font-size: 0.82rem; line-height: 1.15;" id="rackPonCount-${i}">--/--</div>
                        <div class="text-muted font-monospace pon-power-text" style="font-size: 0.68rem; line-height: 1.15;" id="rackPonTx-${i}">-- dBm</div>
                    </div>
                `).join('');
            }

            // Update Device Basic Table PON span
            const devPonSpan = document.getElementById('devBasicPonSpan');
            if (devPonSpan) {
                devPonSpan.innerHTML = ports.length > 0 ? `<i class="bi bi-check-circle-fill me-1 text-success"></i>${ports.length}x ${ponTypeLabel} (SFP)` : `<i class="bi bi-slash-circle me-1"></i>0x ${ponTypeLabel}`;
            }

            // Populate Port ID select dropdown
            const portSelect = document.getElementById('onuPortSelect');
            if (portSelect) {
                portSelect.innerHTML = '<option value="">All PONs</option>' + ports.map(p => {
                    const regOnus = p.registered_onus || 0;
                    const onlOnus = Math.min(regOnus, p.online_onus || 0);
                    return `<option value="${p.id}" ${selectedPonId === p.id ? 'selected' : ''}>${p.name || ('PON ' + p.port_id)} (${onlOnus}/${regOnus})</option>`;
                }).join('');
            }

            try { renderPonSummaryTable({ ...currentOltData, ports: ports, pons: ports }); } catch (e) { console.error(e); }
            try { renderOverviewCharts({ ...currentOltData, ports: ports, pons: ports }); } catch (e) { console.error(e); }
        }

        // 2. Fetch all registered ONUs across the selected port or OLT fleet (up to 1000)
        let url = `/api/network/onus?olt_id=${currentOltId}&limit=1000`;
        if (selectedPonId) url += `&pon_id=${selectedPonId}`;

        let list = [];
        try {
            const oRes = await fetch(url, {
                headers: { 'Authorization': `Bearer ${auth.token}` }
            });
            if (oRes.ok) {
                const oData = await oRes.json();
                list = oData.items || oData.onus || (Array.isArray(oData) ? oData : []);
            }
        } catch (err) {
            console.warn('Primary ONU fetch error:', err);
        }

        // Fallback to direct OLT ONUs endpoint if items list is empty
        if (!list.length) {
            try {
                const directRes = await fetch(`/api/network/olts/${currentOltId}/onus`, {
                    headers: { 'Authorization': `Bearer ${auth.token}` }
                });
                if (directRes.ok) {
                    const directData = await directRes.json();
                    list = directData.onus || [];
                }
            } catch (dErr) {
                console.error('Direct ONUs fallback error:', dErr);
            }
        }

        onusListCache = list;
        filterOnusList(false);

        if (currentOltData) {
            let totalOnus = 0;
            let onlineOnus = 0;
            let offlineOnus = 0;
            let losOnus = 0;

            const heroDedup = new Map();
            (list || []).forEach(o => {
                const pNum = o.pon_num || o.pon_index || (o.pon_port_id ? o.pon_port_id : 1);
                const sn = (o.serial_number || '').trim().toUpperCase();
                const k = o.id ? `id_${o.id}` : (sn && sn.length >= 8 && !sn.startsWith('0000') ? `sn_${sn}` : `slot_${pNum}_${o.onu_index}`);
                if (!heroDedup.has(k)) {
                    heroDedup.set(k, o);
                }
            });
            const heroList = Array.from(heroDedup.values());

            // Synchronize port-level counts in ports array with hardware ground truth
            (ports || []).forEach(p => {
                const portOnus = heroList.filter(o => o.pon_port_id === p.id || o.pon_num === p.port_id || o.pon_index === p.port_id);
                const hwReg = (p.registered_onus != null && p.registered_onus > 0) ? p.registered_onus : 0;
                const hwOn = (p.online_onus != null && p.online_onus > 0) ? p.online_onus : 0;

                const pReg = Math.max(hwReg, portOnus.length);
                const listOnline = portOnus.filter(o => (o.status || '').toUpperCase() === 'ONLINE' || (o.status || '').toUpperCase() === 'UP').length;
                const pOn = Math.min(pReg, Math.max(hwOn, listOnline));
                const pLos = portOnus.length > 0 ? portOnus.filter(o => (o.status || '').toUpperCase() === 'LOS' || (o.status || '').toUpperCase() === 'DYING_GASP').length : (p.los_count || 0);
                const pOff = Math.max(0, pReg - pOn - pLos);
                p.registered_onus = pReg;
                p.online_onus = pOn;
                p.los_count = pLos;
                p.offline_onus = pOff;
            });

            if (selectedPonId) {
                // User selected a specific PON port
                const selPort = (ports || []).find(p => p.id === selectedPonId);
                const targetOnus = heroList.filter(o => o.pon_port_id === selectedPonId || (selPort && (o.pon_num === selPort.port_id || o.pon_index === selPort.port_id)));
                const pReg = selPort ? (selPort.registered_onus || 0) : 0;
                const pOn = selPort ? (selPort.online_onus || 0) : 0;
                totalOnus = Math.max(pReg, targetOnus.length);
                onlineOnus = Math.min(totalOnus, Math.max(pOn, targetOnus.filter(o => (o.status || '').toUpperCase() === 'ONLINE' || (o.status || '').toUpperCase() === 'UP').length));
                losOnus = Math.min(Math.max(0, totalOnus - onlineOnus), (selPort && selPort.los_count != null) ? selPort.los_count : targetOnus.filter(o => (o.status || '').toUpperCase() === 'LOS' || (o.status || '').toUpperCase() === 'DYING_GASP').length);
                offlineOnus = Math.max(0, totalOnus - onlineOnus - losOnus);
            } else {
                // "All PONs" view: compute authoritative aggregate from live ONUs and hardware port counters
                const portsTotal = (ports || []).reduce((acc, p) => acc + (p.registered_onus || 0), 0);
                const portsOnline = (ports || []).reduce((acc, p) => acc + (p.online_onus || 0), 0);
                const portsLos = (ports || []).reduce((acc, p) => acc + (p.los_count || 0), 0);

                totalOnus = Math.max(heroList.length, portsTotal, currentOltData?.total_onus || 0);
                onlineOnus = Math.min(totalOnus, Math.max(heroList.filter(o => (o.status || '').toUpperCase() === 'ONLINE' || (o.status || '').toUpperCase() === 'UP').length, portsOnline, currentOltData?.online_onus || 0));
                losOnus = Math.min(Math.max(0, totalOnus - onlineOnus), Math.max(heroList.filter(o => (o.status || '').toUpperCase() === 'LOS' || (o.status || '').toUpperCase() === 'DYING_GASP').length, portsLos, currentOltData?.los_onus || 0));
                offlineOnus = Math.max(0, totalOnus - onlineOnus - losOnus);
            }

            const enrichedOlt = {
                ...currentOltData,
                ports: ports,
                pons: ports,
                total_onus: totalOnus,
                online_onus: onlineOnus,
                offline_onus: offlineOnus,
                los_onus: losOnus
            };
            updateHeroKpiCards(enrichedOlt);
            renderOverviewCharts(enrichedOlt);
            renderPonSummaryTable(enrichedOlt);
        }
    } catch (e) { console.error('Error loading PON/ONU telemetry:', e); }
}

function selectPonPortFromRack(portNum) {
    if (!currentOltId) return;
    window.location.href = 'olt-onus.html?id=' + encodeURIComponent(currentOltId) + '&pon=' + encodeURIComponent(portNum);
}

let currentOnuMacMode = 'onu'; // 'onu', 'mac', or 'autofind'

function setOnuMacMode(mode) {
    currentOnuMacMode = mode === 'mac' ? 'mac' : (mode === 'autofind' ? 'autofind' : 'onu');
    const btnOnu = document.getElementById('btnModeOnuCentric');
    const btnMac = document.getElementById('btnModeMacForwarding');
    const btnAuto = document.getElementById('btnModeAutoFind');
    const containerOnu = document.getElementById('onuCentricViewContainer');
    const containerMac = document.getElementById('macForwardingViewContainer');
    const containerAuto = document.getElementById('autoFindViewContainer');
    const badge = document.getElementById('onuMacContextBadge');

    if (btnOnu) { btnOnu.classList.remove('btn-primary'); btnOnu.classList.add('btn-outline-secondary'); }
    if (btnMac) { btnMac.classList.remove('btn-primary'); btnMac.classList.add('btn-outline-secondary'); }
    if (btnAuto) { btnAuto.classList.remove('btn-primary'); btnAuto.classList.add('btn-outline-secondary'); }
    if (containerOnu) containerOnu.style.display = 'none';
    if (containerMac) containerMac.style.display = 'none';
    if (containerAuto) containerAuto.style.display = 'none';

    if (currentOnuMacMode === 'mac') {
        if (btnMac) { btnMac.classList.remove('btn-outline-secondary'); btnMac.classList.add('btn-primary'); }
        if (containerMac) containerMac.style.display = 'block';
        if (badge) badge.textContent = 'Mode: MAC Forwarding CAM';

        if (typeof currentMacViewMode !== 'undefined' && currentMacViewMode === 'offline') {
            loadOfflineMacTable();
        } else {
            loadActiveOltMacTable();
        }
    } else if (currentOnuMacMode === 'autofind') {
        if (btnAuto) { btnAuto.classList.remove('btn-outline-secondary'); btnAuto.classList.add('btn-primary'); }
        if (containerAuto) containerAuto.style.display = 'block';
        if (badge) badge.textContent = 'Mode: Pending Auto-Find Queue';
        loadAutoFindOnus();
    } else {
        if (btnOnu) { btnOnu.classList.remove('btn-outline-secondary'); btnOnu.classList.add('btn-primary'); }
        if (containerOnu) containerOnu.style.display = 'block';
        if (badge) badge.textContent = 'Mode: ONU-Centric Fleet';
    }
}

function viewOnuInMacCam(pNum, onuIndex, macAddr) {
    setOnuMacMode('mac');
    const searchInput = document.getElementById('macTableSearchInput');
    const ponSelect = document.getElementById('macFilterPonId');
    if (ponSelect && pNum) {
        const cleanPNum = String(pNum).replace(/[^0-9]/g, '');
        if (cleanPNum && Array.from(ponSelect.options).some(o => o.value == cleanPNum)) {
            ponSelect.value = cleanPNum;
        }
    }
    if (searchInput) {
        searchInput.value = macAddr || (onuIndex ? String(onuIndex) : '');
    }
    loadActiveOltMacTable();
    setTimeout(() => {
        const el = document.getElementById('macTableCard');
        if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 100);
}

function jumpToOnuInFleet(ponId, onuIndex, macAddr) {
    setOnuMacMode('onu');
    const searchInput = document.getElementById('onuSearchInput');
    const portSelect = document.getElementById('onuPortSelect');
    if (portSelect && ponId) {
        const cleanPNum = String(ponId).replace(/[^0-9]/g, '');
        if (cleanPNum && Array.from(portSelect.options).some(o => o.value == cleanPNum)) {
            portSelect.value = cleanPNum;
        }
    }
    if (searchInput) {
        searchInput.value = macAddr || (onuIndex ? `:${onuIndex}` : '');
    }
    filterOnusList();
    setTimeout(() => {
        const el = document.getElementById('onuCentricViewContainer');
        if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 100);
}

function formatTechCompactDateTime(isoStr) {
    if (!isoStr) return '-';
    try {
        const d = new Date(isoStr);
        if (isNaN(d.getTime())) return '-';
        return d.toLocaleString('en-IN', {
            timeZone: 'Asia/Kolkata',
            day: '2-digit',
            month: '2-digit',
            hour: '2-digit',
            minute: '2-digit',
            hour12: true
        });
    } catch {
        return '-';
    }
}

function formatCompactDuration(sec) {
    if (!sec || sec <= 0) return '0m';
    const s = Math.floor(sec);
    const d = Math.floor(s / 86400);
    const h = Math.floor((s % 86400) / 3600);
    const m = Math.floor((s % 3600) / 60);
    if (d > 0) return `${d}d ${h}h`;
    if (h > 0) return `${h}h ${m}m`;
    return `${m}m`;
}

function formatOnuTwoLineDateTime(isoStr) {
    if (!isoStr) return { date: '-', time: '' };
    try {
        const d = new Date(isoStr);
        if (isNaN(d.getTime())) return { date: '-', time: '' };
        const datePart = d.toLocaleDateString('en-IN', {
            timeZone: 'Asia/Kolkata',
            day: '2-digit',
            month: 'short'
        });
        const timePart = d.toLocaleTimeString('en-IN', {
            timeZone: 'Asia/Kolkata',
            hour: '2-digit',
            minute: '2-digit',
            hour12: true
        });
        return { date: datePart, time: timePart };
    } catch {
        return { date: '-', time: '' };
    }
}

function formatOnuTrafficRate(mbps) {
    const val = parseFloat(mbps);
    if (!isFinite(val) || val <= 0) return '0 K';
    if (val >= 1000) return `${(val / 1000).toFixed(2)}G`;
    if (val >= 100) return `${val.toFixed(0)}M`;
    if (val >= 1) return `${val.toFixed(1)}M`;
    return `${Math.max(1, Math.round(val * 1000))}K`;
}

function formatOnuBytes(bytes) {
    const b = Number(bytes || 0);
    if (!isFinite(b) || b <= 0) return '0 B';
    const units = ['B', 'KB', 'MB', 'GB', 'TB'];
    let idx = 0;
    let val = b;
    while (val >= 1024 && idx < units.length - 1) {
        val /= 1024;
        idx++;
    }
    return `${val >= 100 ? val.toFixed(0) : val.toFixed(1)} ${units[idx]}`;
}

const ONU_TABLE_COLUMNS = [
    { key: 'onu', label: 'ONU', locked: true, defaultVisible: true },
    { key: 'status', label: 'Status', locked: true, defaultVisible: true },
    { key: 'subscriber', label: 'Subscriber', locked: false, defaultVisible: true },
    { key: 'model', label: 'Model', locked: false, defaultVisible: false },
    { key: 'pon', label: 'PON', locked: false, defaultVisible: true },
    { key: 'serial', label: 'Serial', locked: false, defaultVisible: true },
    { key: 'mac', label: 'MAC Address', locked: false, defaultVisible: false },
    { key: 'vlan', label: 'VLAN', locked: false, defaultVisible: false },
    { key: 'traffic', label: 'Traffic (Rx/Tx)', locked: false, defaultVisible: false },
    { key: 'rx', label: 'Rx (dBm)', locked: false, defaultVisible: true },
    { key: 'tx', label: 'Tx (dBm)', locked: false, defaultVisible: false },
    { key: 'state_change', label: 'State Change', locked: false, defaultVisible: false },
    { key: 'last_seen', label: 'Last Seen', locked: false, defaultVisible: false },
    { key: 'actions', label: 'Actions', locked: true, defaultVisible: true }
];

const ONU_OPTICAL_VENDOR_PROFILES = {
    syrotech: { warnLow: -24.0, critLow: -27.0, warnHigh: -8.0, critHigh: -5.0, txWarnLow: 0.5, txCritLow: -1.0, txWarnHigh: 5.0, txCritHigh: 6.5 },
    huawei: { warnLow: -25.0, critLow: -28.0, warnHigh: -8.0, critHigh: -5.0, txWarnLow: 0.5, txCritLow: -1.0, txWarnHigh: 5.0, txCritHigh: 6.5 },
    zte: { warnLow: -25.0, critLow: -28.0, warnHigh: -8.0, critHigh: -5.0, txWarnLow: 0.5, txCritLow: -1.0, txWarnHigh: 5.0, txCritHigh: 6.5 },
    bdcom: { warnLow: -24.0, critLow: -27.0, warnHigh: -8.0, critHigh: -5.0, txWarnLow: 0.5, txCritLow: -1.0, txWarnHigh: 5.0, txCritHigh: 6.5 },
    vsol: { warnLow: -24.0, critLow: -27.0, warnHigh: -8.0, critHigh: -5.0, txWarnLow: 0.5, txCritLow: -1.0, txWarnHigh: 5.0, txCritHigh: 6.5 },
    default: { warnLow: -24.0, critLow: -27.0, warnHigh: -8.0, critHigh: -5.0, txWarnLow: 0.5, txCritLow: -1.0, txWarnHigh: 5.0, txCritHigh: 6.5 }
};

let configuredOpticalThresholds = null;
let opticalThresholdsLoaded = false;

const onuTableState = {
    page: 1,
    pageSize: (() => {
        try {
            const saved = localStorage.getItem('orbinms_onu_page_size_v1');
            if (saved === 'all') return 'all';
            const parsed = parseInt(saved, 10);
            return [15, 25, 50, 100].includes(parsed) ? parsed : 25;
        } catch { return 25; }
    })(),
    filteredOnus: [],
    visibleCols: (() => {
        const defaults = {};
        ONU_TABLE_COLUMNS.forEach(c => { defaults[c.key] = c.locked || c.defaultVisible !== false; });
        try {
            const saved = JSON.parse(localStorage.getItem('orbinms_onu_visible_cols_v4') || 'null');
            if (saved && typeof saved === 'object') {
                ONU_TABLE_COLUMNS.forEach(c => {
                    if (!c.locked && typeof saved[c.key] === 'boolean') {
                        defaults[c.key] = saved[c.key];
                    }
                });
            }
        } catch { /* use defaults */ }
        return defaults;
    })()
};

async function loadConfiguredOpticalThresholds() {
    if (opticalThresholdsLoaded) return;
    opticalThresholdsLoaded = true;
    try {
        const user = (typeof auth !== 'undefined' && typeof auth.getCurrentUser === 'function')
            ? auth.getCurrentUser()
            : (typeof auth !== 'undefined' ? auth.currentUser : null);
        const role = (user && user.role ? String(user.role).toLowerCase() : '');
        const perms = Array.isArray(user && user.permissions) ? user.permissions : [];
        if (role !== 'admin' && role !== 'superuser' && !perms.includes('all')) return;
        if (!auth || !auth.token) return;

        const res = await fetch('/api/admin/settings?category=thresholds', {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (!res.ok) return;
        const data = await res.json();
        if (data && data.settings) {
            configuredOpticalThresholds = data.settings;
            if (onuTableState.filteredOnus.length) {
                renderOnuCurrentPage();
            }
        }
    } catch { /* fallback cleanly to vendor/class defaults */ }
}

function getOnuOpticalThresholds(onu, oltData) {
    const vendorRaw = String((onu && (onu.vendor || onu.vendor_id)) || (oltData && (oltData.vendor || oltData.brand || oltData.model || oltData.name)) || '').toLowerCase();
    let vendorKey = 'default';
    for (const k of ['syrotech', 'huawei', 'zte', 'bdcom', 'vsol']) {
        if (vendorRaw.includes(k)) {
            vendorKey = k;
            break;
        }
    }
    const base = { ...(ONU_OPTICAL_VENDOR_PROFILES[vendorKey] || ONU_OPTICAL_VENDOR_PROFILES.default), label: vendorKey === 'default' ? 'Class B+' : vendorKey.toUpperCase() };

    const opticClass = String((onu && onu.optic_class) || (oltData && oltData.optic_class) || '').toUpperCase();
    if (opticClass.includes('C++')) {
        base.warnLow = -30.0;
        base.critLow = -32.0;
        base.label = `${base.label} C++`;
    } else if (opticClass.includes('C+')) {
        base.warnLow = -28.0;
        base.critLow = -30.0;
        base.label = `${base.label} C+`;
    }

    // Apply optional admin-configured Settings thresholds when customized away from factory defaults
    const cfg = (typeof window !== 'undefined' && window.ORBINMS_OPTICAL_THRESHOLDS) || configuredOpticalThresholds;
    if (cfg && typeof cfg === 'object') {
        const cfgLow = parseFloat(cfg.rxPowerLowDbm);
        const cfgCrit = parseFloat(cfg.rxPowerCriticalDbm);
        if (!isNaN(cfgCrit) && cfgCrit < 0 && cfgCrit !== -30) {
            base.critLow = cfgCrit;
        }
        if (!isNaN(cfgLow) && cfgLow < 0 && cfgLow !== -27) {
            base.warnLow = Math.max(cfgLow, base.critLow + 1.0);
        }
    }
    return base;
}

function classifyOnuRxPower(rxVal, thresholds) {
    if (rxVal <= -45.0 || rxVal >= 0.0) {
        return { cls: 'onu-opt-muted', text: 'No DDM', title: 'No valid optical DDM telemetry' };
    }
    const valStr = rxVal.toFixed(2);
    if (rxVal > thresholds.critHigh) {
        return { cls: 'onu-opt-critical', text: valStr, title: `${thresholds.label} | Overload (${valStr} dBm > ${thresholds.critHigh} dBm)` };
    }
    if (rxVal > thresholds.warnHigh) {
        return { cls: 'onu-opt-high', text: valStr, title: `${thresholds.label} | High Light (${valStr} dBm > ${thresholds.warnHigh} dBm)` };
    }
    if (rxVal < thresholds.critLow) {
        return { cls: 'onu-opt-critical', text: valStr, title: `${thresholds.label} | Critical Low (${valStr} dBm < ${thresholds.critLow} dBm)` };
    }
    if (rxVal < thresholds.warnLow) {
        return { cls: 'onu-opt-warning', text: valStr, title: `${thresholds.label} | Marginal (${valStr} dBm, ${thresholds.critLow} to ${thresholds.warnLow} dBm)` };
    }
    return { cls: 'onu-opt-optimal', text: valStr, title: `${thresholds.label} | Optimal (${valStr} dBm, ${thresholds.warnLow} to ${thresholds.warnHigh} dBm)` };
}

function classifyOnuTxPower(txVal, thresholds) {
    const sign = txVal > 0 ? '+' : '';
    const valStr = `${sign}${txVal.toFixed(2)}`;
    if (txVal < thresholds.txCritLow || txVal > thresholds.txCritHigh) {
        return { cls: 'onu-opt-critical', text: valStr, title: `${thresholds.label} | Critical TX (${valStr} dBm)` };
    }
    if (txVal < thresholds.txWarnLow || txVal > thresholds.txWarnHigh) {
        return { cls: 'onu-opt-warning', text: valStr, title: `${thresholds.label} | Marginal TX (${valStr} dBm)` };
    }
    return { cls: 'onu-opt-optimal', text: valStr, title: `${thresholds.label} | Optimal TX (${valStr} dBm)` };
}

function initOnuTableEnhancements() {
    const sizeSelect = document.getElementById('onuPageSizeSelect');
    if (sizeSelect) {
        sizeSelect.value = String(onuTableState.pageSize);
    }
    initOnuColumnVisibilityMenu();
    applyOnuColumnVisibility();
    loadConfiguredOpticalThresholds();
}

function initOnuColumnVisibilityMenu() {
    const menu = document.getElementById('onuColumnsMenu');
    if (!menu) return;
    const toggleable = ONU_TABLE_COLUMNS.filter(c => !c.locked);
    menu.innerHTML = `
        <div class="d-flex align-items-center justify-content-between pb-1.5 mb-1.5 border-bottom" style="font-size: 0.72rem; border-color: #e2e8f0 !important;">
            <span class="fw-semibold text-muted text-uppercase" style="letter-spacing: 0.04em;">Columns</span>
            <div class="d-inline-flex align-items-center gap-2">
                <button type="button" class="btn btn-link btn-sm p-0 text-decoration-none" style="font-size: 0.72rem;" onclick="setOnuColumnsPreset('essential')">Essential</button>
                <button type="button" class="btn btn-link btn-sm p-0 text-decoration-none" style="font-size: 0.72rem;" onclick="setOnuColumnsPreset('all')">All</button>
            </div>
        </div>
        ${toggleable.map(col => `
            <label>
                <input type="checkbox" class="form-check-input m-0" ${onuTableState.visibleCols[col.key] !== false ? 'checked' : ''} onchange="toggleOnuColumn('${col.key}', this.checked)">
                <span>${escapeHtml(col.label)}</span>
            </label>
        `).join('')}
    `;
}

function setOnuColumnsPreset(preset) {
    ONU_TABLE_COLUMNS.forEach(c => {
        onuTableState.visibleCols[c.key] = preset === 'all' ? true : (c.locked || c.defaultVisible !== false);
    });
    try {
        localStorage.setItem('orbinms_onu_visible_cols_v4', JSON.stringify(onuTableState.visibleCols));
    } catch { /* ignore storage errors */ }
    initOnuColumnVisibilityMenu();
    applyOnuColumnVisibility();
}

function toggleOnuColumn(colKey, isVisible) {
    onuTableState.visibleCols[colKey] = !!isVisible;
    try {
        localStorage.setItem('orbinms_onu_visible_cols_v4', JSON.stringify(onuTableState.visibleCols));
    } catch { /* ignore storage errors */ }
    applyOnuColumnVisibility();
}

function resetOnuColumns() {
    setOnuColumnsPreset('essential');
}

function applyOnuColumnVisibility() {
    const table = document.getElementById('onuMainTable');
    if (!table) return;
    ONU_TABLE_COLUMNS.forEach(c => {
        const visible = c.locked || onuTableState.visibleCols[c.key] !== false;
        table.querySelectorAll(`[data-col="${c.key}"]`).forEach(el => {
            el.classList.toggle('onu-col-hidden', !visible);
        });
    });
    const visibleCount = ONU_TABLE_COLUMNS.filter(c => c.locked || onuTableState.visibleCols[c.key] !== false).length;
    table.querySelectorAll('td.onu-empty-cell').forEach(td => {
        td.setAttribute('colspan', String(Math.max(1, visibleCount)));
    });
}

function changeOnuPageSize(rawSize) {
    onuTableState.pageSize = rawSize === 'all' ? 'all' : (parseInt(rawSize, 10) || 25);
    onuTableState.page = 1;
    try {
        localStorage.setItem('orbinms_onu_page_size_v1', String(onuTableState.pageSize));
    } catch { /* ignore storage errors */ }
    renderOnuCurrentPage();
}

function goToOnuPage(targetPage) {
    const total = onuTableState.filteredOnus.length;
    const size = onuTableState.pageSize === 'all' ? Math.max(1, total) : onuTableState.pageSize;
    const totalPages = Math.max(1, Math.ceil(total / size));
    onuTableState.page = Math.min(Math.max(1, targetPage), totalPages);
    renderOnuCurrentPage();
    const container = document.getElementById('onuTableContainer');
    if (container) container.scrollTop = 0;
}

function renderOnuPagination(total, startIdx, endIdx, totalPages) {
    const summaryEl = document.getElementById('onuPaginationSummary');
    const controlsEl = document.getElementById('onuPaginationControls');
    if (summaryEl) {
        summaryEl.textContent = total === 0
            ? 'Showing 0 of 0 ONUs'
            : `Showing ${startIdx + 1}â€“${endIdx} of ${total} ONUs`;
    }
    if (!controlsEl) return;

    if (totalPages <= 1 || onuTableState.pageSize === 'all') {
        controlsEl.innerHTML = '';
        return;
    }

    const cur = onuTableState.page;
    const pages = [];
    if (totalPages <= 7) {
        for (let i = 1; i <= totalPages; i++) pages.push(i);
    } else {
        pages.push(1);
        if (cur > 3) pages.push('...');
        for (let i = Math.max(2, cur - 1); i <= Math.min(totalPages - 1, cur + 1); i++) pages.push(i);
        if (cur < totalPages - 2) pages.push('...');
        pages.push(totalPages);
    }

    controlsEl.innerHTML = `
        <button type="button" class="onu-page-btn" ${cur <= 1 ? 'disabled' : ''} onclick="goToOnuPage(${cur - 1})" title="Previous page">
            <i class="bi bi-chevron-left"></i>
        </button>
        ${pages.map(p => p === '...'
        ? '<span class="px-1 text-muted">â€¦</span>'
        : `<button type="button" class="onu-page-btn ${p === cur ? 'active' : ''}" onclick="goToOnuPage(${p})">${p}</button>`
    ).join('')}
        <button type="button" class="onu-page-btn" ${cur >= totalPages ? 'disabled' : ''} onclick="goToOnuPage(${cur + 1})" title="Next page">
            <i class="bi bi-chevron-right"></i>
        </button>
    `;
}

function renderOnusTable(onus) {
    // Multi-dimensional client-side deduplication safeguard
    const dedupedMap = new Map();
    (onus || []).forEach(o => {
        const pNum = o.pon_num || o.pon_index || (o.pon_port_id ? o.pon_port_id : 1);
        const sn = (o.serial_number || '').trim().toUpperCase();
        const slotKey = `slot_${pNum}_${o.onu_index}`;
        const key = o.id ? `id_${o.id}` : (sn && sn.length >= 8 && !sn.startsWith('0000') ? `sn_${sn}` : slotKey);

        if (!dedupedMap.has(key)) {
            dedupedMap.set(key, o);
        } else {
            const existing = dedupedMap.get(key);
            const isNewOnline = (o.status || '').toUpperCase() === 'ONLINE';
            const isExistOnline = (existing.status || '').toUpperCase() === 'ONLINE';
            if (isNewOnline && !isExistOnline) {
                dedupedMap.set(key, o);
            } else if (o.rx_power_dbm !== null && existing.rx_power_dbm === null) {
                dedupedMap.set(key, o);
            }
        }
    });
    const dedupedOnus = Array.from(dedupedMap.values());

    const onlineCount = dedupedOnus.filter(o => (o.status || '').toUpperCase() === 'ONLINE' || (o.status || '').toUpperCase() === 'UP').length;
    const totalCount = dedupedOnus.length;
    const badge = document.getElementById('onuCountBadge');
    if (badge) {
        badge.textContent = `${onlineCount} / ${totalCount} online`;
    }

    onuTableState.filteredOnus = dedupedOnus;
    renderOnuCurrentPage();
}

function renderOnuCurrentPage() {
    const dedupedOnus = onuTableState.filteredOnus || [];
    const tbody = document.getElementById('onusTbody');
    if (!tbody) return;

    const totalCount = dedupedOnus.length;
    if (!totalCount) {
        const visibleCols = ONU_TABLE_COLUMNS.filter(c => c.locked || onuTableState.visibleCols[c.key] !== false).length;
        tbody.innerHTML = `<tr><td colspan="${visibleCols}" class="text-center p-4 text-muted onu-empty-cell">No ONUs matching the selected filters</td></tr>`;
        renderOnuPagination(0, 0, 0, 1);
        return;
    }

    const size = onuTableState.pageSize === 'all' ? totalCount : onuTableState.pageSize;
    const totalPages = Math.max(1, Math.ceil(totalCount / size));
    if (onuTableState.page > totalPages) {
        onuTableState.page = totalPages;
    }
    const startIdx = (onuTableState.page - 1) * size;
    const endIdx = Math.min(totalCount, startIdx + size);
    const pageItems = dedupedOnus.slice(startIdx, endIdx);

    tbody.innerHTML = pageItems.map(o => {
        const isOnline = (o.status || '').toUpperCase() === 'ONLINE' || (o.status || '').toUpperCase() === 'UP';
        const stateKey = isOnline ? 'ONLINE' : 'OFFLINE';
        const stateLabel = isOnline ? 'Online' : 'Offline';

        const pNum = o.pon_num || o.pon_index || (o.pon_port_id ? o.pon_port_id : 1);
        const isEpon = (o.pon_name && o.pon_name.toUpperCase().startsWith('EPON')) || (o.pon_port_name && o.pon_port_name.toUpperCase().startsWith('EPON')) || (o.name && o.name.toUpperCase().startsWith('EPON')) || (o.raw_name && o.raw_name.toUpperCase().startsWith('EPON'));
        const defPrefix = isEpon ? 'EPON0/' : 'GPON0/';

        const onuId = o.onu_id || ((o.raw_name && (o.raw_name.startsWith('GPON0/') || o.raw_name.startsWith('EPON0/'))) ? o.raw_name : `${defPrefix}${pNum}:${o.onu_index}`);

        let customDesc = '';
        const candDesc = (o.description || o.descriptions || o.customer_name || o.name || '').trim();
        const isGenericDesc = !candDesc || candDesc === onuId || candDesc.startsWith('GPON0/') || candDesc.startsWith('EPON0/') || candDesc.startsWith('ONU-') || ['default', 'standard terminal', 'unknown', 'none', 'null', '-', '--'].includes(candDesc.toLowerCase());
        if (!isGenericDesc) {
            customDesc = candDesc;
        }
        const descriptions = customDesc || onuId;

        let subscriberName = '-';
        let circuitId = '-';
        if (o.subscriber_name) {
            subscriberName = o.subscriber_name;
            circuitId = o.circuit_id || o.service_id || '-';
        } else if (customDesc) {
            const parts = customDesc.split(/\s*[-|\/]\s*/);
            if (parts.length > 1) {
                subscriberName = parts[0].trim() || customDesc;
                circuitId = parts.slice(1).join(' - ').trim() || '-';
            } else {
                subscriberName = customDesc;
                circuitId = o.circuit_id || o.service_id || '-';
            }
        } else {
            subscriberName = onuId;
            circuitId = o.circuit_id || o.service_id || '-';
        }

        const distHtml = (o.distance_m && o.distance_m > 0)
            ? `<div class="onu-sub-meta onu-mono" title="Optical Distance">${escapeHtml(String(o.distance_m))} m</div>`
            : '';

        const subTitle = circuitId !== '-' ? `${subscriberName} (${circuitId})` : subscriberName;
        const descHtml = customDesc
            ? `<span class="onu-subscriber-name" title="${escapeForAttr(subTitle)}">${escapeHtml(subscriberName)}</span>${distHtml}`
            : `<span class="onu-mono text-muted" title="${escapeForAttr(subTitle)}">${escapeHtml(subscriberName)}</span>${distHtml}`;

        const rawModel = (o.model || '').trim();
        const isGenericModel = !rawModel || ['unknown', 'UNKNOWN', 'GPON-ONU', 'EPON-ONU', '-', '--', 'null', 'none'].includes(rawModel);
        const model = !isGenericModel ? rawModel : '-';
        const modelHtml = model !== '-'
            ? `<span class="onu-chip" title="${escapeForAttr(model)}">${escapeHtml(model)}</span>`
            : '<span class="onu-mono text-muted">-</span>';

        const ponId = o.pon_id || `PON${pNum}`;
        const ponHtml = `<span class="onu-chip onu-mono">${escapeHtml(ponId)}</span>`;

        const info = o.info || o.serial_number || '-';
        const serialHtml = info !== '-'
            ? `<div class="d-inline-flex align-items-center gap-1">
                   <span class="onu-mono">${escapeHtml(info)}</span>
                   <button type="button" class="onu-copy-btn" onclick="event.stopPropagation(); copyMacToClipboard('${escapeForAttr(info)}')" title="Copy Serial Number" aria-label="Copy Serial Number"><i class="bi bi-copy" style="font-size: 0.70rem;"></i></button>
               </div>`
            : '<span class="onu-mono text-muted">-</span>';

        const learnedMacs = Array.isArray(o.learned_macs) ? o.learned_macs : (o.primary_mac ? [o.primary_mac] : (o.mac_address ? [o.mac_address] : []));
        const primaryMac = o.primary_mac || (learnedMacs.length > 0 ? learnedMacs[0] : (o.mac_address || null));
        const primaryVlan = (o.primary_vlan !== undefined && o.primary_vlan !== null) ? o.primary_vlan : (o.vlan_id || null);
        const macCount = o.learned_mac_count !== undefined ? o.learned_mac_count : learnedMacs.length;

        let learnedMacHtml = '<span class="onu-mono text-muted">-</span>';
        if (primaryMac) {
            const extraCount = Math.max(0, macCount - 1);
            const extraHtml = extraCount > 0
                ? `<span class="onu-chip onu-mono" title="${escapeForAttr(learnedMacs.join(', '))}">+${extraCount}</span>`
                : '';
            learnedMacHtml = `
                <div class="d-inline-flex align-items-center gap-1">
                    <span class="onu-mono">${escapeHtml(primaryMac)}</span>
                    <button type="button" class="onu-copy-btn" onclick="event.stopPropagation(); copyMacToClipboard('${escapeForAttr(primaryMac)}')" title="Copy MAC Address" aria-label="Copy MAC Address"><i class="bi bi-copy" style="font-size: 0.70rem;"></i></button>
                    ${extraHtml}
                    <button type="button" onclick="event.stopPropagation(); viewOnuInMacCam('${escapeForAttr(String(pNum))}', '${escapeForAttr(String(o.onu_index))}', '${escapeForAttr(primaryMac)}')" class="onu-cam-link border-0 bg-transparent p-0" title="View learned forwarding table entries for this ONU">CAM</button>
                </div>`;
        }

        const vlanHtml = (primaryVlan !== null && primaryVlan !== undefined)
            ? `<span class="onu-chip onu-mono" title="VLAN ${escapeForAttr(String(primaryVlan))}">${escapeHtml(String(primaryVlan))}</span>`
            : '<span class="onu-mono text-muted">-</span>';

        // Vendor-configurable optical power thresholds
        const thresholds = getOnuOpticalThresholds(o, currentOltData);
        let rxHtml = '';
        let txHtml = '';

        const effRx = (o.rx_power_dbm !== null && o.rx_power_dbm !== undefined) ? o.rx_power_dbm : o.olt_rx_power_dbm;
        if (effRx !== null && effRx !== undefined && !isNaN(parseFloat(effRx))) {
            const rxObj = classifyOnuRxPower(parseFloat(effRx), thresholds);
            rxHtml = `<span class="onu-opt-reading onu-mono ${rxObj.cls}" title="${escapeForAttr(rxObj.title)}"><span class="onu-opt-dot"></span>${escapeHtml(rxObj.text)}</span>`;
        } else if (!isOnline) {
            rxHtml = `<span class="onu-opt-reading onu-mono onu-opt-muted">Offline</span>`;
        } else {
            rxHtml = `<span class="onu-opt-reading onu-mono onu-opt-muted">No DDM</span>`;
        }

        if (o.tx_power_dbm !== null && o.tx_power_dbm !== undefined && !isNaN(parseFloat(o.tx_power_dbm))) {
            const txObj = classifyOnuTxPower(parseFloat(o.tx_power_dbm), thresholds);
            txHtml = `<span class="onu-opt-reading onu-mono ${txObj.cls}" title="${escapeForAttr(txObj.title)}"><span class="onu-opt-dot"></span>${escapeHtml(txObj.text)}</span>`;
        } else if (!isOnline) {
            txHtml = `<span class="onu-opt-reading onu-mono onu-opt-muted">Offline</span>`;
        } else {
            txHtml = `<span class="onu-opt-reading onu-mono onu-opt-muted">No DDM</span>`;
        }

        const showRawStatus = o.vendor_raw_status &&
            o.vendor_raw_status !== o.status &&
            o.vendor_raw_status !== stateLabel &&
            !(stateKey === 'OFFLINE' && (o.vendor_raw_status.toUpperCase() === 'ONLINE' || o.vendor_raw_status.toUpperCase() === 'UP'));
        const rawStatusHtml = showRawStatus
            ? `<div class="onu-sub-meta onu-mono text-truncate" style="max-width: 96px;" title="Vendor Status: ${escapeForAttr(o.vendor_raw_status)}">${escapeHtml(o.vendor_raw_status)}</div>`
            : '';

        const statusHtml = `
            <div>
                <span class="onu-status-badge ${isOnline ? 'is-online' : 'is-offline'}">
                    <span class="onu-status-dot"></span>${escapeHtml(stateLabel)}
                </span>
                ${rawStatusHtml}
            </div>`;

        let trendHtml = '';
        if (o.rx_power_trend && o.rx_power_trend !== 'STABLE' && o.rx_power_trend !== 'NO_DATA') {
            const isCrit = o.rx_power_trend === 'CRITICAL_DROP';
            const isDeg = o.rx_power_trend === 'DEGRADING';
            const trCls = isCrit ? 'text-danger' : (isDeg ? 'text-warning' : 'text-info');
            const dSign = (o.rx_power_delta_db && o.rx_power_delta_db > 0) ? '+' : '';
            trendHtml = `<span class="onu-trend-delta onu-mono ${trCls}" title="Optical Signal Trend: ${escapeForAttr(o.rx_power_trend)} (${dSign}${o.rx_power_delta_db || 0} dB)">${dSign}${o.rx_power_delta_db || 0}dB</span>`;
        }

        let stateChangeHtml = '';
        if (stateKey === 'ONLINE') {
            const uptimeStr = formatCompactDuration(o.uptime_seconds);
            const onTimeStr = formatTechCompactDateTime(o.last_online_at || o.last_status_change_at);
            stateChangeHtml = `
                <div class="d-flex flex-column">
                    <span class="onu-mono fw-semibold" style="color: #15803d;" title="Continuous Active Uptime">Up ${escapeHtml(uptimeStr)}</span>
                    ${(o.last_online_at || o.last_status_change_at) ? `<span class="onu-sub-meta onu-mono" title="Online Since (IST)">${escapeHtml(onTimeStr)}</span>` : ''}
                </div>`;
        } else {
            const offTimeStr = formatTechCompactDateTime(o.last_offline_at || o.last_status_change_at);
            stateChangeHtml = `
                <div class="d-flex flex-column">
                    <span class="onu-mono fw-semibold" style="color: #b91c1c;" title="Disconnected At (IST)">Off ${escapeHtml(offTimeStr)}</span>
                    ${o.last_online_at ? `<span class="onu-sub-meta onu-mono" title="Last Known Online (IST)">Prior: ${escapeHtml(formatTechCompactDateTime(o.last_online_at))}</span>` : ''}
                </div>`;
        }

        const seenParts = formatOnuTwoLineDateTime(o.last_seen_at || o.updated_at);
        const seenHtml = seenParts.time
            ? `<div class="d-flex flex-column" title="Last Polled / Telemetry Verified (IST)"><span class="onu-mono text-muted">${escapeHtml(seenParts.date)}</span><span class="onu-sub-meta onu-mono">${escapeHtml(seenParts.time)}</span></div>`
            : `<span class="onu-mono text-muted">${escapeHtml(seenParts.date)}</span>`;

        const rxBytesNum = Number(o.rx_bytes || 0);
        const txBytesNum = Number(o.tx_bytes || 0);
        const rxRateNum = Number(o.rx_rate_mbps || 0);
        const txRateNum = Number(o.tx_rate_mbps || 0);
        const trafficTip = `Downstream (Rx): ${rxRateNum.toFixed(2)} Mbps (${formatOnuBytes(rxBytesNum)}) | Upstream (Tx): ${txRateNum.toFixed(2)} Mbps (${formatOnuBytes(txBytesNum)})`;
        const trafficHtml = stateKey === 'ONLINE'
            ? `<div class="d-flex flex-column align-items-end" title="${escapeForAttr(trafficTip)}">
                    <span class="onu-mono fw-semibold" style="color: #0369a1; font-size: 11px; line-height: 1.2;">&#8595; ${escapeHtml(formatOnuTrafficRate(rxRateNum))}</span>
                    <span class="onu-sub-meta onu-mono" style="color: #64748b; line-height: 1.2;">&#8593; ${escapeHtml(formatOnuTrafficRate(txRateNum))}</span>
               </div>`
            : (rxBytesNum > 0 || txBytesNum > 0
                ? `<div class="d-flex flex-column align-items-end" title="${escapeForAttr(trafficTip)}"><span class="text-muted onu-mono" style="font-size: 11px;">Offline</span><span class="onu-sub-meta onu-mono">${escapeHtml(formatOnuBytes(rxBytesNum))}</span></div>`
                : `<span class="text-muted onu-mono" style="font-size: 11px;">-</span>`);

        return `
        <tr class="onu-row-click" onclick="openOnuModal(${o.id || o.onu_index})">
            <td data-col="onu"><span class="onu-mono onu-id-text">${escapeHtml(onuId)}</span></td>
            <td data-col="status">${statusHtml}</td>
            <td data-col="subscriber">${descHtml}</td>
            <td data-col="model">${modelHtml}</td>
            <td data-col="pon">${ponHtml}</td>
            <td data-col="serial">${serialHtml}</td>
            <td data-col="mac">${learnedMacHtml}</td>
            <td data-col="vlan">${vlanHtml}</td>
            <td data-col="traffic" class="text-end">${trafficHtml}</td>
            <td data-col="rx" class="text-end"><div class="d-inline-flex align-items-center justify-content-end">${rxHtml}${trendHtml}</div></td>
            <td data-col="tx" class="text-end">${txHtml}</td>
            <td data-col="state_change">${stateChangeHtml}</td>
            <td data-col="last_seen">${seenHtml}</td>
            <td data-col="actions" class="text-end sticky-actions-col">
                <div class="d-inline-flex align-items-center justify-content-end gap-1">
                    <button type="button" class="onu-action-btn" onclick="event.stopPropagation(); openOnuModal(${o.id || o.onu_index})" title="View Details &amp; Configuration" aria-label="View Details">
                        <i class="bi bi-sliders"></i>
                    </button>
                    <button type="button" class="onu-action-btn onu-action-icon" onclick="event.stopPropagation(); openOnuDowntimeModal(${o.id || o.onu_index}, '${escapeForAttr(info)}', '${escapeForAttr(descriptions)}')" title="Historical Downtime Log" aria-label="Historical Downtime Log">
                        <i class="bi bi-clock-history"></i>
                    </button>
                </div>
            </td>
        </tr>`;
    }).join('');

    applyOnuColumnVisibility();
    renderOnuPagination(totalCount, startIdx, endIdx, totalPages);

    if (typeof setupTableDragAndWheelScroll === 'function') {
        setupTableDragAndWheelScroll();
    }
}

let onuColumnFilters = {};

function matchOnuColumnFilter(val, q) {
    if (!q) return true;
    if (window.OrbiTableTools && typeof window.OrbiTableTools.matchesQuery === 'function') {
        return window.OrbiTableTools.matchesQuery(val, q);
    }
    return String(val || '').toLowerCase().includes(String(q).toLowerCase());
}

window.OrbiOnuColumnFilterHook = function (filterMap) {
    onuColumnFilters = filterMap || {};
    filterOnusList(true);
};

if (window.OrbiTableTools && typeof window.OrbiTableTools.bindExternalFilter === 'function') {
    window.OrbiTableTools.bindExternalFilter('onuMainTable', window.OrbiOnuColumnFilterHook);
}

function filterOnusList(resetPage = false) {
    if (resetPage) {
        onuTableState.page = 1;
    }
    const search = (document.getElementById('onuSearchInput')?.value || '').trim().toLowerCase();
    const status = (document.getElementById('onuStatusFilter')?.value || '').trim().toUpperCase();
    const cleanSearch = search.replace(/[:\-\. ]/g, '');
    const activeColFilters = Object.entries(onuColumnFilters || {}).filter(([, v]) => String(v || '').trim() !== '');

    const filtered = (onusListCache || []).filter(o => {
        const oStatus = (o.status || '').toUpperCase();
        const oSerial = (o.serial_number || o.info || '').toLowerCase();
        const oMac = (o.mac_address || '').toLowerCase();
        const oName = (o.name || o.descriptions || '').toLowerCase();
        const oCust = (o.customer_name || '').toLowerCase();
        const oModel = (o.model || '').toLowerCase();
        const oOnuId = (o.onu_id || '').toLowerCase();
        const oLearnedMacs = (Array.isArray(o.learned_macs) ? o.learned_macs.join(' ') : (o.primary_mac || '')).toLowerCase();

        const matchesMac = oMac.includes(search) || oLearnedMacs.includes(search) ||
            (cleanSearch.length >= 3 && (oMac.replace(/[:\-\. ]/g, '').includes(cleanSearch) || oLearnedMacs.replace(/[:\-\. ]/g, '').includes(cleanSearch)));

        const matchesSearch = !search || oSerial.includes(search) || matchesMac || oName.includes(search) || oCust.includes(search) || oModel.includes(search) || oOnuId.includes(search);

        let matchesStatus = true;
        if (status === 'ONLINE') {
            matchesStatus = (oStatus === 'ONLINE' || oStatus === 'UP');
        } else if (status === 'OFFLINE') {
            matchesStatus = (oStatus !== 'ONLINE' && oStatus !== 'UP');
        }
        if (!matchesSearch || !matchesStatus) return false;

        for (const [colKey, rawQ] of activeColFilters) {
            let fieldVal = '';
            switch (colKey) {
                case 'onu': fieldVal = o.onu_id || o.onu_index || ''; break;
                case 'status': fieldVal = `${o.status || ''} ${o.vendor_raw_status || ''}`; break;
                case 'subscriber': fieldVal = `${o.customer_name || ''} ${o.name || ''} ${o.descriptions || ''}`; break;
                case 'model': fieldVal = o.model || ''; break;
                case 'pon': fieldVal = o.pon_id || (o.pon_port_number ? `PON${o.pon_port_number}` : ''); break;
                case 'serial': fieldVal = o.info || o.serial_number || ''; break;
                case 'mac': fieldVal = `${o.mac_address || ''} ${o.primary_mac || ''} ${Array.isArray(o.learned_macs) ? o.learned_macs.join(' ') : ''}`; break;
                case 'vlan': fieldVal = (o.primary_vlan !== undefined && o.primary_vlan !== null) ? String(o.primary_vlan) : (o.vlan_id != null ? String(o.vlan_id) : ''); break;
                case 'traffic': fieldVal = `${o.rx_rate_mbps || o.rx_bytes || ''} ${o.tx_rate_mbps || o.tx_bytes || ''}`; break;
                case 'rx': {
                    const effRx = (o.rx_power_dbm !== null && o.rx_power_dbm !== undefined) ? o.rx_power_dbm : o.olt_rx_power_dbm;
                    fieldVal = effRx != null ? String(effRx) : '';
                    break;
                }
                case 'tx': fieldVal = o.tx_power_dbm != null ? String(o.tx_power_dbm) : ''; break;
                case 'state_change': fieldVal = `${formatTechCompactDateTime(o.last_online_at || o.last_offline_at || o.last_status_change_at)} ${o.last_down_reason || ''}`; break;
                case 'last_seen': fieldVal = `${formatTechCompactDateTime(o.last_seen_at || o.updated_at)}`; break;
                default: fieldVal = String(o[colKey] || '');
            }
            if (!matchOnuColumnFilter(fieldVal, rawQ)) return false;
        }
        return true;
    });

    renderOnusTable(filtered);
}

function resetOnuTableFilters() {
    const searchInput = document.getElementById('onuSearchInput');
    const statusSelect = document.getElementById('onuStatusFilter');
    if (searchInput) searchInput.value = '';
    if (statusSelect) statusSelect.value = '';
    onuColumnFilters = {};
    if (window.OrbiTableTools && typeof window.OrbiTableTools.clearExternalFilters === 'function') {
        window.OrbiTableTools.clearExternalFilters('onuMainTable');
    }
    onuTableState.page = 1;
    if (selectedPonId !== null) {
        clearPonFilter();
    } else {
        filterOnusList(true);
    }
}

function selectPonPort(ponId) {
    onuTableState.page = 1;
    if (selectedPonId === ponId) {
        selectedPonId = null;
    } else {
        selectedPonId = ponId;
    }
    loadPonAndOnus();
}

function clearPonFilter() {
    onuTableState.page = 1;
    selectedPonId = null;
    loadPonAndOnus();
}

function slideOnuTable(offset) {
    const container = document.getElementById('onuTableContainer');
    if (container) {
        container.scrollBy({ left: offset, behavior: 'smooth' });
    }
}

function goToOnuConfig(onuId, section = 'all') {
    let tabId = 'onuTabBasic';
    if (section === 'wan') tabId = 'onuTabWan';
    else if (section === 'wifi') tabId = 'onuTabWifi';
    else if (section === 'lan') tabId = 'onuTabLan';
    else if (section === 'dhcp') tabId = 'onuTabDhcp';
    else if (section === 'controls') tabId = 'onuTabControls';
    else if (section === 'speed') tabId = 'onuTabSpeed';

    if (onuId) {
        openOnuModal(onuId, tabId);
    } else if (onusListCache && onusListCache.length > 0) {
        openOnuModal(onusListCache[0].id || onusListCache[0].onu_index, tabId);
    }
}

function goToOnuWriteOps(onuId) {
    goToOnuConfig(onuId);
}

function setupTableDragAndWheelScroll() {
    const container = document.getElementById('onuTableContainer');
    if (!container || container.dataset.scrollInitialized === 'true') return;
    container.dataset.scrollInitialized = 'true';

    let isDown = false;
    let startX;
    let scrollLeft;

    container.addEventListener('mousedown', (e) => {
        if (e.target.closest('button') || e.target.closest('a') || e.target.closest('input') || e.target.closest('select') || e.target.closest('.sticky-actions-col')) return;
        isDown = true;
        container.classList.add('table-grabbing');
        startX = e.pageX - container.offsetLeft;
        scrollLeft = container.scrollLeft;
    });

    window.addEventListener('mouseup', () => {
        if (isDown) {
            isDown = false;
            container.classList.remove('table-grabbing');
        }
    });

    container.addEventListener('mouseleave', () => {
        if (isDown) {
            isDown = false;
            container.classList.remove('table-grabbing');
        }
    });

    container.addEventListener('mousemove', (e) => {
        if (!isDown) return;
        e.preventDefault();
        const x = e.pageX - container.offsetLeft;
        const walk = (x - startX) * 1.5;
        container.scrollLeft = scrollLeft - walk;
    });
}

// Defect 480: ONU Reboot confirmation phrase authorization
function openOnuRebootConfirmModal() {
    const input = document.getElementById('onuRebootConfirmInput');
    const btn = document.getElementById('btnConfirmOnuReboot');
    const nameEl = document.getElementById('rebootOnuTargetName');
    if (input) input.value = '';
    if (btn) btn.disabled = true;
    if (nameEl) nameEl.textContent = document.getElementById('drawerOnuTitle')?.textContent || document.getElementById('onuModalTitle')?.textContent || `ONU ID: ${activeOnuId}`;
    const modalEl = document.getElementById('onuRebootConfirmModal');
    if (modalEl && typeof bootstrap !== 'undefined') {
        const bsModal = bootstrap.Modal.getOrCreateInstance(modalEl);
        bsModal.show();
    }
}

function checkOnuRebootPhrase() {
    const input = document.getElementById('onuRebootConfirmInput');
    const btn = document.getElementById('btnConfirmOnuReboot');
    if (input && btn) {
        btn.disabled = input.value.trim() !== 'REBOOT';
    }
}

let isRebootingOnu = false;
async function executeOnuReboot() {
    if (isRebootingOnu) return;
    const input = document.getElementById('onuRebootConfirmInput');
    if (!input || input.value.trim() !== 'REBOOT' || !activeOnuId) return;
    isRebootingOnu = true;
    const btn = document.getElementById('btnConfirmOnuReboot');
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Rebooting...';
    }
    try {
        const res = await fetch(`/api/network/onus/${activeOnuId}/reboot`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${auth.token}`
            },
            body: JSON.stringify({ confirmation: 'REBOOT' })
        });
        const data = await res.json().catch(() => ({}));
        if (res.ok && data.success) {
            Toast.success(data.message || 'ONU reboot command acknowledged.');
            const modalEl = document.getElementById('onuRebootConfirmModal');
            if (modalEl) dismissModalSafely(modalEl);
        } else {
            Toast.error(data.error || data.message || 'Failed to issue ONU reboot command.');
        }
    } catch (err) {
        Toast.error('Network error requesting ONU reboot.');
    } finally {
        isRebootingOnu = false;
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-power me-1"></i>Authorize Reboot';
        }
    }
}

let currentActiveOnu = null;

// =====================================================================
// CATEGORY 1: SUBSCRIBER ONU REMOTE OPERATIONS & DRAWER
// =====================================================================

async function openOnuOperationsDrawer(onuId, targetTab = 'onuTabWan') {
    if (!onuId) return;
    openOnuModal(onuId, targetTab);
}


async function toggleOnuAdminState() {
    if (!activeOnuId) return;
    const btn = document.getElementById('btnOnuAdminToggle');
    const btnDrawer = document.getElementById('btnDrawerAdminToggle');
    const currentState = (btnDrawer ? btnDrawer.getAttribute('data-state') : (btn ? btn.getAttribute('data-state') : 'activated')) || 'activated';
    const nextAction = (currentState === 'deactivated') ? 'activate' : 'deactivate';
    const actionLabel = nextAction === 'activate' ? 'activate' : 'suspend';

    if (!confirm(`Are you sure you want to ${actionLabel} the data plane for this subscriber ONU?`)) {
        return;
    }

    if (btn) btn.disabled = true;
    if (btnDrawer) btnDrawer.disabled = true;
    try {
        const res = await fetch(`/api/network/onus/${activeOnuId}/admin-state`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${auth.token}`
            },
            body: JSON.stringify({ action: nextAction })
        });
        const data = await res.json().catch(() => ({}));
        if (res.ok) {
            if (typeof Toast !== 'undefined') Toast.success(data.message || `Subscriber data plane ${actionLabel}d successfully.`);
            const isNowDeactivated = (nextAction === 'deactivate');
            if (btn) {
                btn.setAttribute('data-state', isNowDeactivated ? 'deactivated' : 'activated');
                btn.className = isNowDeactivated ? 'btn btn-outline-success btn-sm d-inline-flex align-items-center gap-1' : 'btn btn-outline-warning btn-sm d-inline-flex align-items-center gap-1';
                const textAdmin = document.getElementById('onuAdminToggleText');
                const iconAdmin = document.getElementById('onuAdminToggleIcon');
                if (iconAdmin) iconAdmin.className = isNowDeactivated ? 'bi bi-play-circle' : 'bi bi-pause-circle';
                if (textAdmin) textAdmin.textContent = isNowDeactivated ? 'Activate Subscriber' : 'Suspend Subscriber';
            }
            if (btnDrawer) {
                btnDrawer.setAttribute('data-state', isNowDeactivated ? 'deactivated' : 'activated');
                btnDrawer.className = isNowDeactivated ? 'btn btn-outline-success btn-sm fw-semibold' : 'btn btn-outline-warning btn-sm fw-semibold';
                const textDrawer = document.getElementById('drawerAdminToggleText');
                const iconDrawer = document.getElementById('drawerAdminToggleIcon');
                if (iconDrawer) iconDrawer.className = isNowDeactivated ? 'bi bi-play-circle me-1' : 'bi bi-pause-circle me-1';
                if (textDrawer) textDrawer.textContent = isNowDeactivated ? 'Activate Subscriber' : 'Suspend Subscriber';
            }
            if (typeof loadPonAndOnus === 'function') loadPonAndOnus();
        } else {
            if (typeof Toast !== 'undefined') Toast.error(data.error || data.message || `Failed to ${actionLabel} subscriber data plane.`);
        }
    } catch (err) {
        if (typeof Toast !== 'undefined') Toast.error('Network error updating subscriber state.');
    } finally {
        if (btn) btn.disabled = false;
        if (btnDrawer) btnDrawer.disabled = false;
    }
}

async function toggleOnuCatv() {
    if (!activeOnuId) return;
    const btn = document.getElementById('btnOnuCatvToggle');
    const btnDrawer = document.getElementById('btnDrawerCatvToggle');
    const currentlyEnabled = btnDrawer ? (btnDrawer.getAttribute('data-enabled') === '1') : (btn ? (btn.getAttribute('data-enabled') === '1') : false);
    const targetEnable = !currentlyEnabled;

    if (btn) btn.disabled = true;
    if (btnDrawer) btnDrawer.disabled = true;
    const btnCard = document.getElementById('btnToggleCatvCard');
    if (btnCard) btnCard.disabled = true;

    try {
        const res = await fetch(`/api/network/onus/${activeOnuId}/catv`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${auth.token}`
            },
            body: JSON.stringify({ enable: targetEnable })
        });
        const data = await res.json().catch(() => ({}));
        if (res.ok) {
            if (typeof Toast !== 'undefined') Toast.success(data.message || `CATV receiver ${targetEnable ? 'enabled' : 'disabled'} successfully.`);
            if (btn) {
                btn.setAttribute('data-enabled', targetEnable ? '1' : '0');
                btn.className = targetEnable ? 'btn btn-success btn-sm d-inline-flex align-items-center gap-1' : 'btn btn-outline-secondary btn-sm d-inline-flex align-items-center gap-1';
                const textCatv = document.getElementById('onuCatvToggleText');
                if (textCatv) textCatv.textContent = targetEnable ? 'CATV: Active' : 'CATV: Off';
            }
            if (btnDrawer) {
                btnDrawer.setAttribute('data-enabled', targetEnable ? '1' : '0');
                btnDrawer.className = targetEnable ? 'btn btn-success btn-sm fw-semibold' : 'btn btn-outline-secondary btn-sm fw-semibold';
                const textDrawerCatv = document.getElementById('drawerCatvToggleText');
                if (textDrawerCatv) textDrawerCatv.textContent = targetEnable ? 'CATV: On' : 'CATV: Off';
            }
            const catvDisplay = document.getElementById('onuCatvStatusDisplay');
            if (catvDisplay) {
                if (targetEnable) {
                    catvDisplay.className = 'badge bg-success font-monospace fs-6 px-3 py-1';
                    catvDisplay.textContent = 'ACTIVE / OUTPUT ON';
                } else {
                    catvDisplay.className = 'badge bg-secondary font-monospace fs-6 px-3 py-1';
                    catvDisplay.textContent = 'DISABLED / MUTED';
                }
            }
        } else {
            if (typeof Toast !== 'undefined') Toast.error(data.error || data.message || 'Failed to toggle CATV RF output.');
        }
    } catch (err) {
        if (typeof Toast !== 'undefined') Toast.error('Network error toggling CATV.');
    } finally {
        if (btn) btn.disabled = false;
        if (btnDrawer) btnDrawer.disabled = false;
        if (btnCard) btnCard.disabled = false;
    }
}

function openOnuFactoryResetConfirmModal() {
    const input = document.getElementById('onuFactoryResetConfirmInput');
    const btn = document.getElementById('btnConfirmOnuFactoryReset');
    const nameEl = document.getElementById('factoryResetOnuTargetName');
    if (input) input.value = '';
    if (btn) btn.disabled = true;
    if (nameEl) nameEl.textContent = document.getElementById('drawerOnuTitle')?.textContent || document.getElementById('onuModalTitle')?.textContent || `ONU ID: ${activeOnuId}`;
    const modalEl = document.getElementById('onuFactoryResetConfirmModal');
    if (modalEl && typeof bootstrap !== 'undefined') {
        const bsModal = bootstrap.Modal.getOrCreateInstance(modalEl);
        bsModal.show();
    }
}

function checkOnuFactoryResetPhrase() {
    const input = document.getElementById('onuFactoryResetConfirmInput');
    const btn = document.getElementById('btnConfirmOnuFactoryReset');
    if (input && btn) {
        btn.disabled = input.value.trim() !== 'RESET';
    }
}

async function executeOnuFactoryReset() {
    const input = document.getElementById('onuFactoryResetConfirmInput');
    if (!input || input.value.trim() !== 'RESET' || !activeOnuId) return;
    const btn = document.getElementById('btnConfirmOnuFactoryReset');
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Resetting...';
    }
    try {
        const res = await fetch(`/api/network/onus/${activeOnuId}/factory-reset`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${auth.token}`
            },
            body: JSON.stringify({ confirmation: 'RESET' })
        });
        const data = await res.json().catch(() => ({}));
        if (res.ok) {
            if (typeof Toast !== 'undefined') Toast.success(data.message || 'ONU factory reset acknowledged.');
            const modalEl = document.getElementById('onuFactoryResetConfirmModal');
            if (modalEl) dismissModalSafely(modalEl);
        } else {
            if (typeof Toast !== 'undefined') Toast.error(data.error || data.message || 'Failed to factory reset ONU.');
        }
    } catch (err) {
        if (typeof Toast !== 'undefined') Toast.error('Network error requesting ONU factory reset.');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-arrow-counterclockwise me-1"></i>Authorize Factory Reset';
        }
    }
}

async function saveOnuLanSettings() {
    if (!activeOnuId) return;
    const portSelect = document.getElementById('onuLanPortSelect');
    const adminSelect = document.getElementById('onuLanAdminState');
    const modeSelect = document.getElementById('onuLanPortMode');
    const isolateSelect = document.getElementById('onuLanPortIsolate');
    const btn = document.getElementById('btnSaveLanPorts');

    const payload = {
        port_id: parseInt(portSelect?.value || '1'),
        admin_state: parseInt(adminSelect?.value || '1'),
        mode: parseInt(modeSelect?.value || '0'),
        isolate: parseInt(isolateSelect?.value || '2')
    };

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Applying...';
    }
    try {
        const res = await fetch(`/api/network/onus/${activeOnuId}/lan-ports`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${auth.token}`
            },
            body: JSON.stringify(payload)
        });
        const data = await res.json().catch(() => ({}));
        if (res.ok) {
            if (typeof Toast !== 'undefined') Toast.success(data.message || 'LAN port configuration applied.');
            fetchOnuLiveConfig(true);
        } else {
            if (typeof Toast !== 'undefined') Toast.error(data.error || data.message || 'Failed to apply LAN configuration.');
        }
    } catch (err) {
        if (typeof Toast !== 'undefined') Toast.error('Network error applying LAN settings.');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-check2-circle me-1"></i>Apply LAN Settings';
        }
    }
}

async function restartOnuLanAutoNeg() {
    if (!activeOnuId) return;
    const portSelect = document.getElementById('onuLanPortSelect');
    const btn = document.getElementById('btnRestartLanAutoNeg');
    const portId = parseInt(portSelect?.value || '1');

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Restarting...';
    }
    try {
        const res = await fetch(`/api/network/onus/${activeOnuId}/lan-ports`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${auth.token}`
            },
            body: JSON.stringify({ port_id: portId, restart_autoneg: true })
        });
        const data = await res.json().catch(() => ({}));
        if (res.ok) {
            if (typeof Toast !== 'undefined') Toast.success(data.message || `Auto-negotiation restarted on LAN ${portId}.`);
            fetchOnuLiveConfig(true);
        } else {
            if (typeof Toast !== 'undefined') Toast.error(data.error || data.message || 'Failed to restart auto-negotiation.');
        }
    } catch (err) {
        if (typeof Toast !== 'undefined') Toast.error('Network error restarting auto-negotiation.');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-arrow-repeat me-1"></i>Restart Auto-Neg';
        }
    }
}

function togglePasswordVisibility(inputId, btn) {
    const input = document.getElementById(inputId);
    if (!input) return;
    const isPass = input.type === 'password';
    input.type = isPass ? 'text' : 'password';
    if (btn) {
        btn.innerHTML = isPass ? '<i class="bi bi-eye-slash"></i>' : '<i class="bi bi-eye"></i>';
    }
}

let currentOnuLiveConfig = null;

function renderOnuLanStatusTable(lanPorts) {
    const tbody = document.getElementById('onuTabLanStatusTbody');
    if (!tbody) return;
    if (!lanPorts || !lanPorts.length) {
        tbody.innerHTML = '<tr><td colspan="7" class="text-center py-3 text-muted">No LAN ports reported by hardware.</td></tr>';
        return;
    }
    tbody.innerHTML = lanPorts.map(p => {
        const isUp = (p.link_status || '').toLowerCase() === 'up';
        const isEn = (p.admin_status || '').toLowerCase() === 'enable';
        const isLoop = (p.loop_status || '').toLowerCase() === 'enable';
        return `
            <tr>
                <td class="fw-bold text-dark">${escapeHtml(p.name || ('LAN' + p.port_id))}</td>
                <td><span class="badge bg-light text-dark border">${escapeHtml(p.speed_status || 'auto')}</span></td>
                <td><span class="badge bg-light text-muted border">${escapeHtml(p.speed_config || 'auto')}</span></td>
                <td>
                    <span class="badge bg-${isUp ? 'success' : 'danger'}-subtle text-${isUp ? 'success' : 'danger'} border border-${isUp ? 'success' : 'danger'}-subtle">
                        <i class="bi bi-circle-fill me-1" style="font-size: 0.5rem;"></i>${isUp ? 'up' : 'down'}
                    </span>
                </td>
                <td>
                    <span class="badge bg-${isEn ? 'success' : 'secondary'}-subtle text-${isEn ? 'success' : 'secondary'}">
                        ${isEn ? 'enable' : 'disable'}
                    </span>
                </td>
                <td>
                    <span class="badge bg-${isLoop ? 'warning' : 'secondary'}-subtle text-${isLoop ? 'warning' : 'secondary'}">
                        ${isLoop ? 'enable' : 'disable'}
                    </span>
                </td>
                <td class="font-monospace text-muted">${p.max_frame || 1632}</td>
            </tr>
        `;
    }).join('');
}

function onWanIndexChanged() {
    populateOnuWanForm();
}

function populateOnuWanForm() {
    if (!currentOnuLiveConfig) return;
    const wIdx = parseInt(document.getElementById('onuWanIndex')?.value || '1');
    const wList = currentOnuLiveConfig.wan_connections || [];
    const w = wList.find(x => x.index === wIdx) || wList[0] || {};

    const modeEl = document.getElementById('onuWanConnMode');
    if (modeEl && w.type) modeEl.value = (w.type === 'bridge' ? '2' : '1');
    const srvEl = document.getElementById('onuWanServiceType');
    if (srvEl && w.mode) srvEl.value = w.mode === 'tr069' ? 'tr069_internet' : (w.mode || 'internet');
    const vlanModeEl = document.getElementById('onuWanVlanMode');
    if (vlanModeEl && w.vlan_mode) vlanModeEl.value = (w.vlan_mode === 'disable' ? '0' : '1');
    const vlanEl = document.getElementById('onuWanVlanId');
    if (vlanEl && w.vlan_id !== undefined) vlanEl.value = w.vlan_id;
    const userEl = document.getElementById('onuWanPppoeUser');
    if (userEl && w.pppoe_username !== undefined) userEl.value = w.pppoe_username;
    const passEl = document.getElementById('onuWanPppoePass');
    if (passEl && w.pppoe_password !== undefined) passEl.value = w.pppoe_password;
    const mtuEl = document.getElementById('onuWanMtu');
    if (mtuEl && w.mtu !== undefined) mtuEl.value = w.mtu;
    const srvNameEl = document.getElementById('onuWanServiceName');
    if (srvNameEl && w.pppoe_server !== undefined) srvNameEl.value = w.pppoe_server;

    // Summary strip
    const summaryBadge = document.getElementById('onuWanActiveBadge');
    if (summaryBadge) {
        summaryBadge.textContent = `WAN ${wIdx}: ${(w.type || 'route').toUpperCase()}`;
    }
    const detailsText = document.getElementById('onuWanDetailsText');
    if (detailsText) {
        detailsText.textContent = `${(w.connect_mode || 'pppoe').toUpperCase()} | VLAN: ${w.vlan_id || 100} | MTU: ${w.mtu || 1492}`;
    }
    const ipBadge = document.getElementById('onuWanIpBadge');
    if (ipBadge) {
        ipBadge.textContent = w.ip_address ? `IP: ${w.ip_address}` : 'IP: Dynamic';
    }
}

function onWifiRadioChanged() {
    populateOnuWifiForm();
}

function populateOnuWifiForm() {
    if (!currentOnuLiveConfig) return;
    const rIndex = parseInt(document.getElementById('onuWifiRadio')?.value || '1');
    const swList = currentOnuLiveConfig.wifi_switches || [];
    const sidList = currentOnuLiveConfig.wifi_ssids || [];

    const sw = swList.find(x => x.radio_index === rIndex) || (rIndex === 1 ? swList[0] : swList[1]) || {};
    const sid = sidList.find(x => (x.radio_index === rIndex || x.ssid_index === rIndex)) || (rIndex === 1 ? sidList[0] : sidList[1]) || {};

    const swEl = document.getElementById('onuWifiSwitch');
    if (swEl && sw.status) swEl.value = (sw.status === 'enable' ? '1' : '0');
    const widthEl = document.getElementById('onuWifiWidth');
    if (widthEl && sw.channel_width) widthEl.value = sw.channel_width;
    const stdEl = document.getElementById('onuWifiStandard');
    if (stdEl && sw.standard) stdEl.value = sw.standard;
    const chEl = document.getElementById('onuWifiChannel');
    if (chEl && sw.channel !== undefined) chEl.value = sw.channel;

    const pwrEl = document.getElementById('onuWifiPowerRange');
    if (pwrEl && sw.power_dbm !== undefined) {
        pwrEl.value = sw.power_dbm;
        const badge = document.getElementById('onuWifiPowerBadge');
        if (badge) badge.textContent = sw.power_dbm + ' dBm';
    }

    const ssidEl = document.getElementById('onuWifiSsid');
    if (ssidEl && sid.name) ssidEl.value = sid.name;
    const passEl = document.getElementById('onuWifiPassword');
    if (passEl && sid.password !== undefined) passEl.value = sid.password;
    const hideEl = document.getElementById('onuWifiHide');
    if (hideEl && sid.hide) hideEl.value = (sid.hide === 'enable' ? '1' : '0');

    // Summary strip
    const activeBadge = document.getElementById('onuWifiActiveBadge');
    if (activeBadge) {
        activeBadge.textContent = rIndex === 1 ? '5 GHz Band (WIFI0)' : '2.4 GHz Band (WIFI1)';
    }
    const ssidDisplay = document.getElementById('onuWifiSsidDisplay');
    if (ssidDisplay) {
        ssidDisplay.textContent = sid.name ? `SSID: ${sid.name}` : 'SSID: Not Configured';
    }
}

function onLanPortSelectChange() {
    populateOnuLanForm();
}

function populateOnuLanForm() {
    if (!currentOnuLiveConfig) return;
    const pId = parseInt(document.getElementById('onuLanPortSelect')?.value || '1');
    const lpList = currentOnuLiveConfig.lan_ports || [];
    const lp = lpList.find(x => x.port_id === pId) || {};

    const adminEl = document.getElementById('onuLanAdminState');
    if (adminEl && lp.admin_status) {
        adminEl.value = (lp.admin_status === 'enable' ? '1' : '2');
    }
    const modeEl = document.getElementById('onuLanPortMode');
    if (modeEl && lp.speed_config) {
        if (lp.speed_config === '1000M Full') modeEl.value = '3';
        else if (lp.speed_config === '100M Full') modeEl.value = '1';
        else if (lp.speed_config === '100M Half') modeEl.value = '2';
        else modeEl.value = '0'; // Auto
    }
}

function populateOnuDhcpForm() {
    if (!currentOnuLiveConfig || !currentOnuLiveConfig.dhcp_server) return;
    const ds = currentOnuLiveConfig.dhcp_server;
    const enEl = document.getElementById('onuDhcpEnable');
    if (enEl && ds.enabled !== undefined) enEl.value = ds.enabled ? '1' : '0';
    const ipEl = document.getElementById('onuDhcpLanIp');
    if (ipEl && ds.lan_ip) ipEl.value = ds.lan_ip;
    const maskEl = document.getElementById('onuDhcpLanMask');
    if (maskEl && ds.lan_mask) maskEl.value = ds.lan_mask;
    const bEl = document.getElementById('onuDhcpBeginIp');
    if (bEl && ds.begin_ip) bEl.value = ds.begin_ip;
    const eEl = document.getElementById('onuDhcpEndIp');
    if (eEl && ds.end_ip) eEl.value = ds.end_ip;
    const lEl = document.getElementById('onuDhcpLease');
    if (lEl && ds.lease_time) lEl.value = ds.lease_time;
    const dns1El = document.getElementById('onuDhcpDns1');
    if (dns1El && ds.master_dns) dns1El.value = ds.master_dns;
    const dns2El = document.getElementById('onuDhcpDns2');
    if (dns2El && ds.slave_dns) dns2El.value = ds.slave_dns;

    // Summary strip
    const actBadge = document.getElementById('onuDhcpActiveBadge');
    if (actBadge) {
        actBadge.textContent = ds.enabled ? 'DHCP SERVER: ACTIVE' : 'DHCP SERVER: DISABLED';
        actBadge.className = ds.enabled ? 'badge bg-warning text-dark font-monospace' : 'badge bg-secondary font-monospace';
    }
    const subnetText = document.getElementById('onuDhcpSubnetText');
    if (subnetText) {
        subnetText.textContent = `Gateway: ${ds.lan_ip || '192.168.1.1'} (${ds.lan_mask || '255.255.255.0'})`;
    }
    const poolBadge = document.getElementById('onuDhcpPoolBadge');
    if (poolBadge) {
        poolBadge.textContent = `Pool: ${ds.begin_ip || '192.168.1.33'} - ${ds.end_ip || '192.168.1.254'}`;
    }
}

async function fetchOnuLiveConfig(silent = false) {
    if (!activeOnuId) return;
    const btn = document.getElementById('btnFetchLiveConfig');
    const statusEl = document.getElementById('onuLiveSyncStatus');
    if (btn && !silent) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Querying SNMP...';
    }
    if (statusEl) statusEl.textContent = 'Synchronizing OMCI/OAM state...';

    try {
        const res = await fetch(`/api/network/onus/${activeOnuId}/live-config`, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        const json = await res.json().catch(() => ({}));
        if (res.ok && json.success && json.data) {
            const d = json.data;
            currentOnuLiveConfig = d;
            if (statusEl) {
                statusEl.textContent = json.snmp_live ? 'Hardware Synchronized (IST)' : 'Database Registry Synced (IST)';
            }

            // 1. Render LAN Port Status Table (SyROtech Port Basic Status)
            renderOnuLanStatusTable(d.lan_ports);

            // 2. Populate WAN according to current selected WAN index
            populateOnuWanForm();

            // 3. Populate Wi-Fi according to current selected Radio
            populateOnuWifiForm();

            // 4. Populate LAN Controls according to current selected UNI port
            populateOnuLanForm();

            // 5. Populate DHCP Server
            populateOnuDhcpForm();

            // 6. Speed limits
            if (d.speed_limit) {
                const upEl = document.getElementById('onuSpeedUp');
                if (upEl && d.speed_limit.upstream_kbps !== undefined) upEl.value = d.speed_limit.upstream_kbps;
                const dnEl = document.getElementById('onuSpeedDown');
                if (dnEl && d.speed_limit.downstream_kbps !== undefined) dnEl.value = d.speed_limit.downstream_kbps;
            }

            if (!silent && typeof Toast !== 'undefined') Toast.success(json.message || 'Live ONT configuration retrieved.');
        } else {
            if (statusEl) statusEl.textContent = 'Hardware Unreachable or Read Error';
            if (!silent && typeof Toast !== 'undefined') Toast.warning(json.message || 'Could not fetch live settings.');
        }
    } catch (err) {
        if (statusEl) statusEl.textContent = 'SNMP Communication Error';
        if (!silent && typeof Toast !== 'undefined') Toast.error('Failed to communicate with OLT.');
    } finally {
        if (btn && !silent) {
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-arrow-repeat me-1"></i>Fetch Live';
        }
    }
}

async function saveOnuConfigToFlash() {
    if (!activeOnuId) return;
    const btn = document.getElementById('btnSaveConfigToFlash');
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Saving...';
    }
    try {
        const res = await fetch(`/api/network/onus/${activeOnuId}/misc`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${auth.token}`
            },
            body: JSON.stringify({ action: 'save_config' })
        });
        const data = await res.json().catch(() => ({}));
        if (res.ok && data.success) {
            if (typeof Toast !== 'undefined') Toast.success(data.message || 'Configuration committed to ONT non-volatile NVRAM flash.');
        } else {
            if (typeof Toast !== 'undefined') Toast.error(data.error || data.message || 'Failed to save configuration.');
        }
    } catch (err) {
        if (typeof Toast !== 'undefined') Toast.error('Network error saving configuration to flash.');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-floppy me-1"></i>Save to Flash';
        }
    }
}

async function saveOnuWifiSettings() {
    if (!activeOnuId) return;
    const radioSelect = document.getElementById('onuWifiRadio');
    const switchSelect = document.getElementById('onuWifiSwitch');
    const widthSelect = document.getElementById('onuWifiWidth');
    const stdSelect = document.getElementById('onuWifiStandard');
    const ssidInput = document.getElementById('onuWifiSsid');
    const passInput = document.getElementById('onuWifiPassword');
    const channelSelect = document.getElementById('onuWifiChannel');
    const hideSelect = document.getElementById('onuWifiHide');
    const powerRange = document.getElementById('onuWifiPowerRange');
    const btn = document.getElementById('btnSaveWifi');

    const rIdx = parseInt(radioSelect?.value || '1');
    const payload = {
        radio_index: rIdx,
        ssid_index: rIdx,
        enabled: switchSelect ? (switchSelect.value === '1') : true,
        standard: stdSelect?.value || '802.11ac',
        ssid: ssidInput ? ssidInput.value.trim() : '',
        password: passInput ? passInput.value.trim() : '',
        channel_width: widthSelect?.value || '80MHz',
        channel: parseInt(channelSelect?.value || '0'),
        hide_ssid: hideSelect ? (hideSelect.value === '1') : false,
        power: parseInt(powerRange?.value || '20')
    };

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Pushing...';
    }
    try {
        const res = await fetch(`/api/network/onus/${activeOnuId}/wifi`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${auth.token}`
            },
            body: JSON.stringify(payload)
        });
        const data = await res.json().catch(() => ({}));
        if (res.ok && data.success) {
            if (typeof Toast !== 'undefined') Toast.success(data.message || 'Wi-Fi configuration pushed to subscriber ONT.');
            fetchOnuLiveConfig(true);
        } else {
            if (typeof Toast !== 'undefined') Toast.error(data.error || data.message || 'Failed to push Wi-Fi configuration.');
        }
    } catch (err) {
        if (typeof Toast !== 'undefined') Toast.error('Network error pushing Wi-Fi settings.');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-wifi me-1"></i>Push Wi-Fi Config';
        }
    }
}

async function saveOnuWanSettings() {
    if (!activeOnuId) return;
    const wanIdxSelect = document.getElementById('onuWanIndex');
    const modeSelect = document.getElementById('onuWanConnMode');
    const serviceSelect = document.getElementById('onuWanServiceType');
    const vlanModeSelect = document.getElementById('onuWanVlanMode');
    const vlanIdInput = document.getElementById('onuWanVlanId');
    const userInput = document.getElementById('onuWanPppoeUser');
    const passInput = document.getElementById('onuWanPppoePass');
    const srvNameInput = document.getElementById('onuWanServiceName');
    const mtuInput = document.getElementById('onuWanMtu');
    const bindLan1 = document.getElementById('onuBindLan1')?.checked;
    const bindLan2 = document.getElementById('onuBindLan2')?.checked;
    const bindSsid1 = document.getElementById('onuBindSsid1')?.checked;
    const btn = document.getElementById('btnSaveWan');

    let bindLanMask = 0;
    if (bindLan1) bindLanMask |= 1;
    if (bindLan2) bindLanMask |= 2;
    let bindSsidMask = bindSsid1 ? 1 : 0;

    const payload = {
        wan_index: parseInt(wanIdxSelect?.value || '1'),
        conn_type: modeSelect?.value === '2' ? 'bridge' : 'route',
        mode: serviceSelect?.value || 'internet',
        vlan_mode: parseInt(vlanModeSelect?.value || '1'),
        vlan_id: parseInt(vlanIdInput?.value || '0'),
        pppoe_user: userInput ? userInput.value.trim() : '',
        pppoe_pass: passInput ? passInput.value : '',
        service_name: srvNameInput ? srvNameInput.value.trim() : '',
        mtu: parseInt(mtuInput?.value || '1492'),
        bind_lan: bindLanMask || 3,
        bind_ssid: bindSsidMask || 1
    };

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Committing...';
    }
    try {
        const res = await fetch(`/api/network/onus/${activeOnuId}/wan`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${auth.token}`
            },
            body: JSON.stringify(payload)
        });
        const data = await res.json().catch(() => ({}));
        if (res.ok && data.success) {
            if (typeof Toast !== 'undefined') Toast.success(data.message || 'WAN profile committed to subscriber ONT.');
            fetchOnuLiveConfig(true);
        } else {
            if (typeof Toast !== 'undefined') Toast.error(data.error || data.message || 'Failed to commit WAN profile.');
        }
    } catch (err) {
        if (typeof Toast !== 'undefined') Toast.error('Network error committing WAN settings.');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-check2-all me-1"></i>Commit WAN Profile';
        }
    }
}

async function saveOnuDhcpSettings() {
    if (!activeOnuId) return;
    const btn = document.getElementById('btnSaveDhcp');
    const payload = {
        enabled: document.getElementById('onuDhcpEnable')?.value === '1',
        lan_ip: document.getElementById('onuDhcpLanIp')?.value.trim() || '192.168.1.1',
        lan_mask: document.getElementById('onuDhcpLanMask')?.value.trim() || '255.255.255.0',
        lease_time: parseInt(document.getElementById('onuDhcpLease')?.value || '86400'),
        begin_ip: document.getElementById('onuDhcpBeginIp')?.value.trim() || '192.168.1.33',
        end_ip: document.getElementById('onuDhcpEndIp')?.value.trim() || '192.168.1.254',
        gateway: document.getElementById('onuDhcpLanIp')?.value.trim() || '192.168.1.1',
        master_dns: document.getElementById('onuDhcpDns1')?.value.trim() || '0.0.0.0',
        slave_dns: document.getElementById('onuDhcpDns2')?.value.trim() || '0.0.0.0'
    };

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Applying...';
    }
    try {
        const res = await fetch(`/api/network/onus/${activeOnuId}/dhcp`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${auth.token}`
            },
            body: JSON.stringify(payload)
        });
        const data = await res.json().catch(() => ({}));
        if (res.ok && data.success) {
            if (typeof Toast !== 'undefined') Toast.success(data.message || 'DHCP Server settings applied to ONT.');
            fetchOnuLiveConfig(true);
        } else {
            if (typeof Toast !== 'undefined') Toast.error(data.error || data.message || 'Failed to apply DHCP settings.');
        }
    } catch (err) {
        if (typeof Toast !== 'undefined') Toast.error('Network error applying DHCP settings.');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-check2-circle me-1"></i>Apply DHCP Settings';
        }
    }
}

async function saveOnuSpeedLimit() {
    if (!activeOnuId) return;
    const btn = document.getElementById('btnSaveSpeedLimit');
    const up = parseInt(document.getElementById('onuSpeedUp')?.value || '0');
    const down = parseInt(document.getElementById('onuSpeedDown')?.value || '0');

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Applying...';
    }
    try {
        const res = await fetch(`/api/network/onus/${activeOnuId}/misc`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${auth.token}`
            },
            body: JSON.stringify({ action: 'speed_limit', upstream_kbps: up, downstream_kbps: down })
        });
        const data = await res.json().catch(() => ({}));
        if (res.ok && data.success) {
            if (typeof Toast !== 'undefined') Toast.success(data.message || 'Rate limits enforced on ONT.');
        } else {
            if (typeof Toast !== 'undefined') Toast.error(data.error || data.message || 'Failed to enforce rate limits.');
        }
    } catch (err) {
        if (typeof Toast !== 'undefined') Toast.error('Network error enforcing rate limits.');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-speedometer me-1"></i>Apply Rate Limits';
        }
    }
}

async function saveOnuResetLock() {
    if (!activeOnuId) return;
    const btn = document.getElementById('btnSetResetLock');
    const locked = document.getElementById('onuResetLockSelect')?.value === '1';

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Updating...';
    }
    try {
        const res = await fetch(`/api/network/onus/${activeOnuId}/misc`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${auth.token}`
            },
            body: JSON.stringify({ action: 'lock_reset_button', locked: locked })
        });
        const data = await res.json().catch(() => ({}));
        if (res.ok && data.success) {
            if (typeof Toast !== 'undefined') Toast.success(data.message || `Physical reset button ${locked ? 'locked' : 'unlocked'}.`);
        } else {
            if (typeof Toast !== 'undefined') Toast.error(data.error || data.message || 'Failed to update reset button lock.');
        }
    } catch (err) {
        if (typeof Toast !== 'undefined') Toast.error('Network error updating reset button lock.');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-lock me-1"></i>Set Lock';
        }
    }
}

async function cleanOnuMacTable() {
    if (!activeOnuId) return;
    const btn = document.getElementById('btnCleanMacTable');
    if (!confirm('Are you sure you want to clean the ONT learned MAC forwarding table?')) return;

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Flushing...';
    }
    try {
        const res = await fetch(`/api/network/onus/${activeOnuId}/misc`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${auth.token}`
            },
            body: JSON.stringify({ action: 'clean_mac' })
        });
        const data = await res.json().catch(() => ({}));
        if (res.ok && data.success) {
            if (typeof Toast !== 'undefined') Toast.success(data.message || 'Learned MAC table cleaned on ONT.');
        } else {
            if (typeof Toast !== 'undefined') Toast.error(data.error || data.message || 'Failed to clean MAC table.');
        }
    } catch (err) {
        if (typeof Toast !== 'undefined') Toast.error('Network error cleaning MAC table.');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-trash3 me-1"></i>Clean MAC Table';
        }
    }
}

async function openOnuModal(onuId, targetTab = 'onuTabBasic') {
    activeOnuId = onuId;
    switchOnuModalTab(targetTab || 'onuTabBasic');
    try {
        const res = await fetch(`/api/network/onus/${onuId}`, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (!res.ok) return;
        const onu = await res.json();
        currentActiveOnu = onu;

        // Sync Remote Controls & Operations
        const btnAdmin = document.getElementById('btnOnuAdminToggle');
        const textAdmin = document.getElementById('onuAdminToggleText');
        const iconAdmin = document.getElementById('onuAdminToggleIcon');
        const isDeactivated = (onu.admin_state === 'deactivated' || onu.admin_state === 'suspended' || onu.status === 'DEACTIVATED' || onu.status === 'SUSPENDED');
        if (btnAdmin) {
            btnAdmin.setAttribute('data-state', isDeactivated ? 'deactivated' : 'activated');
            btnAdmin.className = isDeactivated ? 'btn btn-outline-success btn-sm d-inline-flex align-items-center gap-1' : 'btn btn-outline-warning btn-sm d-inline-flex align-items-center gap-1';
            if (iconAdmin) iconAdmin.className = isDeactivated ? 'bi bi-play-circle' : 'bi bi-pause-circle';
            if (textAdmin) textAdmin.textContent = isDeactivated ? 'Activate Subscriber' : 'Suspend Subscriber';
        }

        const btnCatv = document.getElementById('btnOnuCatvToggle');
        const textCatv = document.getElementById('onuCatvToggleText');
        const catvDisplay = document.getElementById('onuCatvStatusDisplay');
        const isCatvOn = onu.catv_enabled === true || onu.catv_status === 'enabled' || onu.catv_status === 1;
        if (btnCatv) {
            btnCatv.setAttribute('data-enabled', isCatvOn ? '1' : '0');
            btnCatv.className = isCatvOn ? 'btn btn-success btn-sm d-inline-flex align-items-center gap-1' : 'btn btn-outline-secondary btn-sm d-inline-flex align-items-center gap-1';
            if (textCatv) textCatv.textContent = isCatvOn ? 'CATV: Active' : 'CATV: Off';
        }
        if (catvDisplay) {
            if (isCatvOn) {
                catvDisplay.className = 'badge bg-success font-monospace fs-6 px-3 py-1';
                catvDisplay.textContent = 'ACTIVE / OUTPUT ON';
            } else {
                catvDisplay.className = 'badge bg-secondary font-monospace fs-6 px-3 py-1';
                catvDisplay.textContent = 'DISABLED / MUTED';
            }
        }

        // Pre-populate WAN & Wi-Fi forms if available
        const wanVlanInput = document.getElementById('onuWanVlanId');
        if (wanVlanInput && (onu.primary_vlan || onu.vlan_id)) {
            wanVlanInput.value = onu.primary_vlan || onu.vlan_id;
        }

        const pNum = onu.pon_num || onu.pon_index || (onu.pon_port_id ? onu.pon_port_id : 1);
        const isEpon = onu.is_epon || (onu.pon_port_name && onu.pon_port_name.toUpperCase().startsWith('EPON')) || (onu.name && onu.name.toUpperCase().startsWith('EPON')) || (onu.raw_name && onu.raw_name.toUpperCase().startsWith('EPON'));
        const defPrefix = isEpon ? 'EPON0/' : 'GPON0/';
        const onuIdTag = onu.onu_id || onu.onu_id_tag || ((onu.raw_name && (onu.raw_name.startsWith('GPON0/') || onu.raw_name.startsWith('EPON0/'))) ? onu.raw_name : (onu.name && (onu.name.startsWith('GPON0/') || onu.name.startsWith('EPON0/')) ? onu.name : `${defPrefix}${pNum}:${onu.onu_index}`));

        const setElText = (id, val) => {
            const el = document.getElementById(id);
            if (el) el.textContent = (val !== null && val !== undefined && val !== '') ? val : '-';
        };
        const setElHtml = (id, val) => {
            const el = document.getElementById(id);
            if (el) el.innerHTML = (val !== null && val !== undefined && val !== '') ? val : '-';
        };

        const rawM = (onu.model || '').trim();
        const isGenericM = !rawM || ['unknown', 'UNKNOWN', 'GPON-ONU', 'EPON-ONU', '-', '--', 'null', 'none', 'Unknown Model'].includes(rawM);
        const modelDisplay = !isGenericM ? rawM : (onu.vendor_id ? `${onu.vendor_id} ONT` : '-');
        setElHtml('onuModalTitle', `<i class="bi bi-hdd-network text-primary"></i>${escapeHtml(onu.name || 'ONU')} (${escapeHtml(modelDisplay)}) - ${escapeHtml(onuIdTag)}`);
        setElText('onuModalSubtitle', `Serial: ${onu.serial_number || '--'} | ${onu.olt_name || 'OLT'} / ${onu.pon_port_name || 'PON'}`);

        const isOnline = (onu.status || '').toUpperCase() === 'ONLINE' || (onu.status || '').toUpperCase() === 'UP';
        const statusColor = isOnline ? 'success' : 'danger';
        const badge = document.getElementById('onuModalStatusBadge');
        if (badge) {
            badge.className = `badge bg-${statusColor} text-uppercase`;
            badge.textContent = isOnline ? 'ONLINE' : 'OFFLINE';
        }

        const optBadge = document.getElementById('onuModalOptBadge');
        const effRx = (onu.rx_power_dbm !== null && onu.rx_power_dbm !== undefined) ? onu.rx_power_dbm : onu.olt_rx_power_dbm;
        if (effRx !== null && effRx !== undefined) {
            const optColor = onu.optical_health === 'critical' ? 'danger' : (onu.optical_health === 'warning' ? 'warning' : 'success');
            if (optBadge) {
                optBadge.className = `badge bg-${optColor}-subtle text-${optColor} border border-${optColor} font-monospace`;
                optBadge.textContent = `${(onu.optical_health || 'OPTIMAL').toUpperCase()} OPTICAL`;
            }
            setElText('onuRxPowerVal', `${effRx} dBm`);
        } else if (!isOnline) {
            if (optBadge) {
                optBadge.className = 'badge bg-light text-muted border font-monospace';
                optBadge.textContent = 'OFFLINE';
            }
            setElText('onuRxPowerVal', 'Offline');
        } else {
            if (optBadge) {
                optBadge.className = 'badge bg-secondary-subtle text-secondary border font-monospace';
                optBadge.textContent = 'NO DDM';
            }
            setElText('onuRxPowerVal', 'No DDM');
        }

        if (onu.tx_power_dbm !== null && onu.tx_power_dbm !== undefined) {
            setElText('onuTxPowerVal', `${onu.tx_power_dbm} dBm`);
        } else if (!isOnline) {
            setElText('onuTxPowerVal', 'Offline');
        } else {
            setElText('onuTxPowerVal', 'No DDM');
        }

        setElText('onuOltRxVal', (onu.olt_rx_power_dbm !== null && onu.olt_rx_power_dbm !== undefined) ? `${onu.olt_rx_power_dbm} dBm` : '-');
        setElText('onuDistanceVal', (onu.distance_m !== null && onu.distance_m !== undefined && onu.distance_m > 0) ? `${onu.distance_m} m` : '-');

        // Hardware specs
        setElText('onuHwVendor', onu.vendor_id || '-');
        setElText('onuHwModel', onu.model || '-');
        const fwVer = onu.firmware_version || onu.software_version || onu.hardware_version || '-';
        setElText('onuHwFirmware', fwVer);
        setElText('onuHwSerial', onu.serial_number || '-');
        const modalMac = onu.primary_mac || onu.mac_address || (Array.isArray(onu.learned_macs) && onu.learned_macs.length ? onu.learned_macs.join(', ') : '-');
        setElText('onuHwMac', modalMac);
        const modalVlan = onu.primary_vlan || onu.vlan_id || '-';
        setElText('onuHwVlan', modalVlan !== '-' ? `VLAN ${modalVlan}` : '-');

        setElText('onuHwTemp', (onu.temperature !== null && onu.temperature !== undefined) ? `${onu.temperature}Â°C` : '-');
        setElText('onuHwVolt', (onu.voltage !== null && onu.voltage !== undefined) ? `${onu.voltage} V` : '-');
        setElText('onuHwBias', (onu.bias_current !== null && onu.bias_current !== undefined) ? `${onu.bias_current} mA` : '-');

        const hwStatusEl = document.getElementById('onuHwStatus');
        if (hwStatusEl) {
            const st = isOnline ? 'ONLINE' : 'OFFLINE';
            const stCol = isOnline ? 'success' : 'secondary';
            hwStatusEl.innerHTML = `<span class="badge bg-${stCol}-subtle text-${stCol} border border-${stCol} font-monospace">${st}</span>`;
        }

        const hwAdminEl = document.getElementById('onuHwAdminState');
        if (hwAdminEl) {
            const adminSt = isDeactivated ? 'SUSPENDED' : 'ACTIVATED';
            const adminCol = isDeactivated ? 'warning' : 'success';
            hwAdminEl.innerHTML = `<span class="badge bg-${adminCol}-subtle text-${adminCol} border border-${adminCol} font-monospace">${adminSt}</span>`;
        }

        const hwUptimeEl = document.getElementById('onuHwUptime');
        if (hwUptimeEl) {
            if (onu.uptime_formatted) {
                hwUptimeEl.textContent = onu.uptime_formatted;
            } else if (onu.uptime_seconds && onu.uptime_seconds > 0) {
                const d = Math.floor(onu.uptime_seconds / 86400);
                const h = Math.floor((onu.uptime_seconds % 86400) / 3600);
                const m = Math.floor((onu.uptime_seconds % 3600) / 60);
                const s = Math.floor(onu.uptime_seconds % 60);
                hwUptimeEl.textContent = `${d > 0 ? d + 'd ' : ''}${h}h ${m}m ${s}s`;
            } else if (onu.uptime) {
                hwUptimeEl.textContent = onu.uptime;
            } else if (onu.status === 'ONLINE') {
                hwUptimeEl.textContent = 'Active (Online)';
            } else {
                hwUptimeEl.textContent = 'Offline';
            }
        }

        // Subsystem Loaders wrapped safely
        try { loadOnuOpticalChart('24h'); } catch (errChart) { console.warn('Optical chart loader skipped:', errChart); }
        try {
            if (window.OrbiOltCharts) {
                window.OrbiOltCharts.setTokenProvider(() => auth && auth.token);
                window.OrbiOltCharts.loadOnuTrafficCharts(onuId, '24h');
            }
        } catch (errTraffic) { console.warn('ONU traffic charts skipped:', errTraffic); }
        try { loadOnuEvents(onuId); } catch (errEvents) { console.warn('Events timeline loader skipped:', errEvents); }
        try { loadOnuDiagnostics(onuId); } catch (errDiag) { console.warn('Diagnostics loader skipped:', errDiag); }
        try { loadOnuAnalytics(onuId); } catch (errAnalytics) { console.warn('Analytics loader skipped:', errAnalytics); }
        try { fetchOnuLiveConfig(true); } catch (errLive) { console.warn('Live config fetch skipped:', errLive); }

        const onuModalEl = document.getElementById('onuDetailModal');
        if (onuModalEl && typeof bootstrap !== 'undefined') {
            if (!onuModalEl.dataset.chartResizeBound) {
                onuModalEl.dataset.chartResizeBound = '1';
                onuModalEl.addEventListener('shown.bs.modal', () => {
                    if (typeof Chart !== 'undefined' && typeof Chart.getChart === 'function') {
                        onuModalEl.querySelectorAll('canvas').forEach(cv => {
                            const ch = Chart.getChart(cv);
                            if (ch) ch.resize();
                        });
                    }
                });
            }
            bootstrap.Modal.getOrCreateInstance(onuModalEl).show();
        }
    } catch (e) { console.error('Error opening ONU modal:', e); }
}

function switchOnuModalTab(tabId) {
    if (!tabId) tabId = 'onuTabBasic';
    const cleanId = tabId.startsWith('#') ? tabId.substring(1) : tabId;
    const tabTrigger = document.querySelector(`#onuDetailTabs button[data-bs-target="#${cleanId}"]`);
    if (tabTrigger && typeof bootstrap !== 'undefined') {
        const tabInstance = bootstrap.Tab.getOrCreateInstance(tabTrigger);
        tabInstance.show();
        tabTrigger.scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'nearest' });
    }
}

async function loadOnuOpticalChart(timeframe = '24h') {
    if (!activeOnuId) return;
    try {
        const res = await fetch(`/api/network/onus/${activeOnuId}/optical-history?timeframe=${timeframe}`, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (!res.ok) return;
        const data = await res.json();
        const history = data.history || [];

        // Defect 496: Format optical history labels in Indian Standard Time (IST UTC+5:30)
        const labels = history.map(h => formatIstTime(h.created_at, { hour: '2-digit', minute: '2-digit' }));
        const rxPoints = history.map(h => h.rx_power_dbm);
        const txPoints = history.map(h => h.tx_power_dbm);

        const canvasEl = document.getElementById('onuOpticalChart');
        if (!canvasEl) return;
        // Defect 482: Safely destroy any active Chart.js instance on canvas before recreation
        const existingChart = Chart.getChart(canvasEl);
        if (existingChart) existingChart.destroy();
        if (onuChart) { onuChart.destroy(); onuChart = null; }

        const ctx = canvasEl.getContext('2d');
        onuChart = new Chart(ctx, {
            type: 'line',
            data: {
                labels: labels,
                datasets: [
                    {
                        label: 'Optical Rx Power (dBm)',
                        data: rxPoints,
                        borderColor: '#ef4444',
                        backgroundColor: 'rgba(239, 68, 68, 0.1)',
                        tension: 0.3,
                        fill: true
                    },
                    {
                        label: 'Optical Tx Power (dBm)',
                        data: txPoints,
                        borderColor: '#059669',
                        backgroundColor: 'transparent',
                        tension: 0.3
                    }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    y: {
                        suggestedMin: -35,
                        suggestedMax: 5,
                        title: { display: true, text: 'Optical Level (dBm)' }
                    }
                }
            }
        });
        if (window.OrbiOltCharts && window.OrbiOltCharts.renderOnuLaserHealthChart) {
            window.OrbiOltCharts.renderOnuLaserHealthChart(data);
        }
    } catch (e) { console.error(e); }
}

async function loadOnuEvents(onuId) {
    try {
        const res = await fetch(`/api/network/onus/${onuId}/events`, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (!res.ok) return;
        const events = await res.json();
        const tbody = document.getElementById('onuEventsTbody');

        if (!events.length) {
            tbody.innerHTML = '<tr><td colspan="5" class="text-center p-3 text-muted">No state changes or LOS events recorded.</td></tr>';
            return;
        }

        tbody.innerHTML = events.map(e => `
            <tr>
                <td>${formatDateTime(e.created_at)}</td>
                <td><span class="badge bg-${e.event_type === 'los' ? 'danger' : 'secondary'} text-uppercase">${e.event_type}</span></td>
                <td><code>${e.status_from || '-'} â†’ ${e.status_to || '-'}</code></td>
                <td>${e.reason}</td>
                <td><strong>${e.duration_seconds ? e.duration_seconds + 's' : '-'}</strong></td>
            </tr>
        `).join('');
    } catch (e) { console.error(e); }
}

async function loadOnuAnalytics(onuId) {
    if (!onuId) return;
    try {
        const res = await fetch(`/api/network/onus/${onuId}/analytics?lookback_days=7`, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (!res.ok) return;
        const data = await res.json();
        if (data.status !== 'SUCCESS') return;

        const opt = data.optical_summary || {};
        const avail = data.availability || {};
        const ops = data.operational_timestamps || {};

        // 1. Update Tab 1 Optical Gauges Metadata
        const deltaEl = document.getElementById('onuRxDeltaStrip');
        if (deltaEl) {
            if (opt.rx_power_delta_db != null) {
                const sign = opt.rx_power_delta_db > 0 ? '+' : '';
                deltaEl.textContent = `Delta: ${sign}${opt.rx_power_delta_db} dB`;
            } else {
                deltaEl.textContent = 'Delta: --';
            }
        }
        const trendEl = document.getElementById('onuRxTrendBadge');
        if (trendEl) {
            const trend = opt.rx_power_trend || 'STABLE';
            trendEl.textContent = trend;
            if (trend === 'CRITICAL_DROP') {
                trendEl.className = 'badge bg-danger text-white font-monospace px-1 py-0';
            } else if (trend === 'DEGRADING') {
                trendEl.className = 'badge bg-warning text-dark font-monospace px-1 py-0';
            } else if (trend === 'IMPROVING') {
                trendEl.className = 'badge bg-info text-dark font-monospace px-1 py-0';
            } else {
                trendEl.className = 'badge bg-secondary-subtle text-secondary border font-monospace px-1 py-0';
            }
        }
        const ageEl = document.getElementById('onuOpticalSampleAge');
        if (ageEl) {
            if (opt.optical_sample_age_seconds != null) {
                const ageSec = opt.optical_sample_age_seconds;
                if (ageSec < 60) ageEl.textContent = `${ageSec}s ago`;
                else if (ageSec < 3600) ageEl.textContent = `${Math.floor(ageSec / 60)}m ago`;
                else ageEl.textContent = `${Math.floor(ageSec / 3600)}h ago`;
            } else {
                ageEl.textContent = '-';
            }
        }
        const baselineEl = document.getElementById('onuOpticalBaseline');
        if (baselineEl) {
            baselineEl.textContent = opt.baseline_rx_dbm != null ? `Baseline: ${opt.baseline_rx_dbm} dBm` : 'Baseline: -- dBm';
        }

        // 2. Update Reliability, Status History & Service Mapping Card
        const vendorRawEl = document.getElementById('onuVendorRawStatus');
        if (vendorRawEl) vendorRawEl.textContent = data.vendor_raw_status || data.status || '-';

        const lastSeenEl = document.getElementById('onuLastSeenAt');
        if (lastSeenEl) lastSeenEl.textContent = ops.last_seen_at ? formatDateTime(ops.last_seen_at) : '-';

        const statusChangeEl = document.getElementById('onuLastStatusChange');
        if (statusChangeEl) statusChangeEl.textContent = ops.last_status_change_at ? formatDateTime(ops.last_status_change_at) : '-';

        const lastOnOffEl = document.getElementById('onuLastOnlineOffline');
        if (lastOnOffEl) {
            const onStr = ops.last_online_at ? formatDateTime(ops.last_online_at) : '-';
            const offStr = ops.last_offline_at ? formatDateTime(ops.last_offline_at) : '-';
            lastOnOffEl.innerHTML = `<span class="text-success">On: ${escapeHtml(onStr)}</span> | <span class="text-danger">Off: ${escapeHtml(offStr)}</span>`;
        }

        const downReasonEl = document.getElementById('onuLastDownReason');
        if (downReasonEl) {
            if (ops.last_down_reason) {
                downReasonEl.textContent = `${ops.last_down_reason} (${ops.reason_source || 'poll'})`;
            } else {
                downReasonEl.textContent = 'None reported';
            }
        }

        const regFailEl = document.getElementById('onuRegFailures');
        if (regFailEl) regFailEl.textContent = ops.registration_failure_count || 0;

        const rebootEl = document.getElementById('onuRebootHistory');
        if (rebootEl) {
            const rCnt = ops.reboot_count || 0;
            const rLast = ops.last_reboot_at ? ` (Last: ${formatDateTime(ops.last_reboot_at)})` : '';
            rebootEl.textContent = `${rCnt}${rLast}`;
        }

        const srvProfEl = document.getElementById('onuServiceProfileId');
        if (srvProfEl) srvProfEl.textContent = data.service_profile_id || '-';

        const custSrvEl = document.getElementById('onuCustServiceId');
        if (custSrvEl) {
            const cId = data.customer_id || '-';
            const sId = data.service_id || '-';
            custSrvEl.textContent = `${cId} / ${sId}`;
        }

        const mgmtEl = document.getElementById('onuManagementCap');
        if (mgmtEl) {
            mgmtEl.textContent = Array.isArray(data.management_capability) ? data.management_capability.join(', ') : 'reboot, optical, status';
        }

        // 3. Tab 7: Multi-Window Optical Degradation
        const detEl = document.getElementById('onuDeteriorationRateVal');
        if (detEl) {
            if (opt.deterioration_rate_db_per_day != null) {
                detEl.textContent = `Deterioration: ${opt.deterioration_rate_db_per_day} dB/day`;
            } else {
                detEl.textContent = 'Deterioration: Stable';
            }
        }
        const ranges = opt.ranges || {};
        const r24 = ranges['24h'] || {};
        const r7 = ranges['7d'] || {};
        const r30 = ranges['30d'] || {};

        const setOptRange = (prefix, r) => {
            const deltaNode = document.getElementById(`${prefix}Delta`);
            if (deltaNode) {
                if (r.delta_db != null) {
                    const sign = r.delta_db > 0 ? '+' : '';
                    deltaNode.textContent = `${sign}${r.delta_db} dB`;
                    deltaNode.className = r.delta_db <= -1.0 ? 'fw-bold font-monospace fs-6 text-danger' : (r.delta_db >= 1.0 ? 'fw-bold font-monospace fs-6 text-info' : 'fw-bold font-monospace fs-6 text-success');
                } else {
                    deltaNode.textContent = '-- dB';
                    deltaNode.className = 'fw-bold font-monospace fs-6 text-muted';
                }
            }
            const sampNode = document.getElementById(`${prefix}Samples`);
            if (sampNode) {
                sampNode.textContent = `${r.samples_count || 0} samples (${r.missing_samples || 0} missing)`;
            }
            const rngNode = document.getElementById(`${prefix}Range`);
            if (rngNode) {
                rngNode.textContent = `Min: ${r.min_rx_dbm != null ? r.min_rx_dbm : '--'} | Max: ${r.max_rx_dbm != null ? r.max_rx_dbm : '--'} dBm`;
            }
            const crossNode = document.getElementById(`${prefix}Crossings`);
            if (crossNode) {
                crossNode.textContent = `${r.warning_crossings_count || 0} warn / ${r.critical_crossings_count || 0} crit`;
            }
        };

        setOptRange('onuOpt24h', r24);
        setOptRange('onuOpt7d', r7);
        setOptRange('onuOpt30d', r30);

        // 4. Tab 8: Availability & Outage SLA Analytics
        const covBadge = document.getElementById('onuAvailCoverageBadge');
        if (covBadge) covBadge.textContent = `Coverage: ${avail.coverage_pct != null ? avail.coverage_pct : 100}%`;

        const availPctEl = document.getElementById('onuAvailPctVal');
        if (availPctEl) availPctEl.textContent = `${avail.availability_pct != null ? avail.availability_pct : 100}%`;

        const downSecEl = document.getElementById('onuTotalDowntimeVal');
        if (downSecEl) {
            const dMins = Math.round((avail.downtime_seconds || 0) / 60);
            downSecEl.textContent = `${dMins}m downtime`;
        }

        const outCntEl = document.getElementById('onuOutagesCountVal');
        if (outCntEl) outCntEl.textContent = avail.outages_count || 0;

        const repFailEl = document.getElementById('onuRepeatFailuresVal');
        if (repFailEl) repFailEl.textContent = `${avail.repeat_failures_count || 0} repeat flaps`;

        const mttrEl = document.getElementById('onuMttrMtbfVal');
        if (mttrEl) mttrEl.textContent = `${avail.mttr_minutes || 0}m / ${avail.mtbf_hours || 0}h`;

        const longOutEl = document.getElementById('onuLongestOutageVal');
        if (longOutEl) longOutEl.textContent = `${avail.longest_outage_minutes || 0}m`;

        const impactEl = document.getElementById('onuImpactMinutesVal');
        if (impactEl) impactEl.textContent = `${avail.customer_impact_minutes || 0} customer-mins`;

    } catch (err) {
        console.error("Error loading ONU analytics:", err);
    }
}

function updateRackUplinkVisualizer(ifaces) {
    const activeNames = [];
    const hasIfaces = ifaces && ifaces.length > 0;
    for (let i = 1; i <= 6; i++) {
        const geName = `GE${i}`;
        const match = hasIfaces ? ifaces.find(iface => {
            const n = (iface.name || '').toUpperCase();
            return n === geName || n === `GE0${i}` || n.includes(`${geName}:`) || n.includes(`${geName} `);
        }) : null;
        const cage = document.getElementById(`rackGe-${i}`);
        const led = document.getElementById(`rackGeLed-${i}`);
        const label = document.getElementById(`rackGeLabel-${i}`);
        if (match) {
            const isUp = (match.oper_status || '').toLowerCase() === 'up';
            if (isUp) {
                activeNames.push(`GE${i}`);
                if (cage) cage.className = 'chassis-rj45-cage active-uplink';
                if (led) led.className = 'chassis-led chassis-led-green';
                if (label) label.className = 'fw-bold text-success';
                if (cage) cage.title = `${match.name || geName} (${match.speed || '1000M Full'} - UP)`;
            } else {
                if (cage) cage.className = 'chassis-rj45-cage';
                if (led) led.className = 'chassis-led chassis-led-dark';
                if (label) label.className = 'text-muted';
                if (cage) cage.title = `${match.name || geName} (Operational DOWN)`;
            }
        } else {
            if (cage) cage.className = 'chassis-rj45-cage';
            if (led) led.className = 'chassis-led chassis-led-dark';
            if (label) label.className = 'text-muted';
            if (cage) cage.title = `${geName} (No Link / Offline)`;
        }
    }
    const txtEl = document.getElementById('rackUplinksActiveText');
    if (txtEl) {
        if (activeNames.length > 0) {
            txtEl.textContent = `Active Uplinks: ${activeNames.join(', ')} (${activeNames.length} Active)`;
        } else {
            txtEl.textContent = 'No Active Uplinks';
        }
    }
    const devUplinksEl = document.getElementById('devBasicUplinksSpan');
    if (devUplinksEl) {
        devUplinksEl.innerHTML = `<i class="bi bi-ethernet me-1"></i>${activeNames.length} Active Uplinks`;
    }
}

async function loadInterfaces() {
    if (!currentOltId) return;
    const tbody = document.getElementById('interfacesTbody');
    const hasRack = Boolean(document.getElementById('devBasicUplinksSpan'));
    if (!tbody && !hasRack) return;
    try {
        const res = await fetch(`/api/network/olts/${currentOltId}/interfaces`, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (res.ok) {
            const data = await res.json();
            const ifaces = data.interfaces || [];
            updateRackUplinkVisualizer(ifaces);
            if (!tbody) return;
            if (!ifaces.length) {
                tbody.innerHTML = `
                    <tr>
                        <td colspan="7" class="text-center py-4 text-muted">
                            <i class="bi bi-ethernet text-secondary fs-4 d-block mb-1"></i>
                            No interfaces discovered yet. Use the On-Demand Poll button to trigger interface discovery.
                            ${data.status === 'DISCOVERY_PENDING' ? '<br><small class="text-muted">Status: Interface discovery is pending or in progress.</small>' : ''}
                        </td>
                    </tr>`;
                return;
            }
            tbody.innerHTML = ifaces.map(i => `
                <tr>
                    <td><strong>${escapeHtml(i.name || '--')}</strong></td>
                    <td>${escapeHtml(i.if_type || '--')}</td>
                    <td>${i.speed_mbps != null ? i.speed_mbps + ' Mbps' : (i.speed || '--')}</td>
                    <td><span class="badge bg-${(i.oper_status || '').toLowerCase() === 'up' ? 'success' : 'danger'}">${escapeHtml(i.oper_status || 'unknown')}</span></td>
                    <td>${i.rx_bytes_sec != null ? (i.rx_bytes_sec / 1000000).toFixed(2) + ' MB/s' : '--'}</td>
                    <td>${i.tx_bytes_sec != null ? (i.tx_bytes_sec / 1000000).toFixed(2) + ' MB/s' : '--'}</td>
                    <td>${(i.rx_errors != null && i.tx_errors != null) ? (i.rx_errors + i.tx_errors) : '--'}</td>
                </tr>
            `).join('');
        } else if (tbody) {
            tbody.innerHTML = '<tr><td colspan="7" class="text-center py-4 text-danger"><i class="bi bi-exclamation-triangle me-1"></i>Failed to load interfaces.</td></tr>';
        }
    } catch (e) {
        console.error('Error loading interfaces:', e);
        if (tbody) {
            tbody.innerHTML = '<tr><td colspan="7" class="text-center py-4 text-danger"><i class="bi bi-exclamation-triangle me-1"></i>Network error loading interfaces.</td></tr>';
        }
    }
}

function focusMacTableTab() {
    const q = currentOltId ? ('?id=' + encodeURIComponent(currentOltId)) : '';
    window.location.href = 'olt-macs.html' + q;
}

async function loadAlarms() {
    if (!currentOltId) return;
    const tbody = document.getElementById('oltAlarmsTbody');
    const countBadge = document.getElementById('oltAlarmsCountBadge');
    if (!tbody) return;
    try {
        const res = await fetch(`/api/network/olts/${currentOltId}/alarms`, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (res.ok) {
            const alarms = await res.json();
            if (countBadge) countBadge.textContent = `${alarms.length} alarms`;
            renderRecentAlarmsTable(alarms);
            if (!alarms.length) {
                tbody.innerHTML = '<tr><td colspan="8" class="text-center p-4 text-muted"><i class="bi bi-check-circle text-primary fs-5 d-block mb-1"></i>No active alarms for this OLT.</td></tr>';
                return;
            }
            tbody.innerHTML = alarms.map(a => {
                const sev = (a.severity || 'info').toLowerCase();
                let sevBadgeClass = 'bg-secondary';
                if (sev === 'critical') sevBadgeClass = 'bg-danger text-white';
                else if (sev === 'major') sevBadgeClass = 'bg-warning text-dark';
                else if (sev === 'minor') sevBadgeClass = 'bg-info-subtle text-info border border-info';
                else sevBadgeClass = 'bg-light text-secondary border';

                const raisedAt = (a.created_at || a.raised_at) ? (typeof formatTechCompactDateTime === 'function' ? formatTechCompactDateTime(a.created_at || a.raised_at) : formatTime(a.created_at || a.raised_at)) : '-';
                const clearedAt = a.cleared_at ? (typeof formatTechCompactDateTime === 'function' ? formatTechCompactDateTime(a.cleared_at) : formatTime(a.cleared_at)) : '<span class="badge bg-danger-subtle text-danger border border-danger">Active</span>';
                const alarmCode = a.alarm_code || a.alarm_type || 'SYS_ALARM';
                const source = a.source || a.device_name || 'OLT';
                const msg = a.message || '-';

                return `
                <tr>
                    <td><code class="font-mono-num fw-bold text-dark px-1.5 py-0.5 rounded bg-slate-100 border border-slate-200" style="font-size: 0.74rem;">${escapeHtml(alarmCode)}</code></td>
                    <td><span class="badge ${sevBadgeClass} text-uppercase" style="font-size: 0.68rem;">${escapeHtml(a.severity || 'INFO')}</span></td>
                    <td><span class="badge bg-light text-secondary border font-monospace" style="font-size: 0.68rem;">${escapeHtml(source)}</span></td>
                    <td><span class="text-dark fw-medium" style="font-size: 0.78rem;">${escapeHtml(msg)}</span></td>
                    <td><span class="badge bg-secondary font-mono-num" style="font-size: 0.68rem;">${escapeHtml(String(a.count || 1))}</span></td>
                    <td><span class="font-mono-num text-muted" style="font-size: 0.70rem;">${escapeHtml(raisedAt)}</span></td>
                    <td><span class="font-mono-num text-muted" style="font-size: 0.70rem;">${clearedAt}</span></td>
                    <td class="text-end">
                        <button class="btn btn-xs btn-outline-success py-0.5 px-2 fw-semibold d-inline-flex align-items-center gap-1" style="font-size: 0.70rem;" onclick="ackAlarmItem(${a.id})" title="Acknowledge Alarm">
                            <i class="bi bi-check-lg"></i><span>Ack</span>
                        </button>
                    </td>
                </tr>
                `;
            }).join('');
        }
    } catch (e) { console.error(e); }
}

async function loadDowntimeAnalytics() {
    if (!currentOltId) return;
    const elPct = document.getElementById('downtimeAvailPct');
    if (!elPct) return;
    try {
        const res = await fetch(`/api/network/olts/${currentOltId}/downtime`, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (res.ok) {
            const dt = await res.json();
            elPct.textContent = `${dt.availability_percentage}%`;
            const elTotal = document.getElementById('downtimeTotal');
            if (elTotal) elTotal.textContent = dt.total_downtime_formatted || '0m';
            const elOutages = document.getElementById('downtimeOutages');
            if (elOutages) elOutages.textContent = dt.outages_count;
            const elMttr = document.getElementById('downtimeMttr');
            if (elMttr) elMttr.textContent = `${dt.average_outage_seconds}s`;

            const logs = dt.logs || [];
            const tbody = document.getElementById('downtimeLogsTbody');
            if (tbody) {
                if (!logs.length) {
                    tbody.innerHTML = `
                        <tr>
                            <td><span class="badge bg-success-subtle text-success border border-success">CONTINUOUS</span></td>
                            <td><span class="badge bg-success">100% OPERATIONAL</span></td>
                            <td><strong>Continuous Up</strong></td>
                            <td>Zero outages recorded in the last 30 days. Active SNMP telemetry verified.</td>
                            <td><span class="badge bg-success"><i class="bi bi-shield-check me-1"></i>Healthy</span></td>
                        </tr>
                    `;
                    return;
                }
                tbody.innerHTML = logs.map(l => `
                    <tr>
                        <td>${formatDateTime(l.started_at)}</td>
                        <td>${l.resolved_at ? formatDateTime(l.resolved_at) : '<span class="badge bg-danger">Ongoing</span>'}</td>
                        <td><strong>${l.duration_formatted || '-'}</strong></td>
                        <td>${l.cause}</td>
                        <td><span class="badge bg-${l.status === 'resolved' ? 'success' : 'danger'}">${l.status}</span></td>
                    </tr>
                `).join('');
            }
        }
    } catch (e) { console.error('Error loading downtime analytics:', e); }
}

// -------------------------------------------------------------
// Universal Minimal Subscriber & MAC Address Search Engine
// -------------------------------------------------------------
let subscriberSearchDebounce = null;

function copyMacSnippet(str, successMsg = 'MAC Address copied') {
    if (!str) return;
    if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(str).then(() => {
            if (typeof Toast !== 'undefined' && Toast.success) {
                Toast.success(successMsg);
            }
        }).catch(() => { });
    }
}

function handleSubscriberSearch(val, targetContainerId = 'subscriberSearchResults', inputId = 'subscriberGlobalSearch') {
    const query = (val || '').trim();
    const container = document.getElementById(targetContainerId);
    if (!container) return;

    const clearBtn = document.getElementById('subscriberSearchClearBtn');
    if (clearBtn) {
        if (query.length > 0) clearBtn.classList.remove('d-none');
        else clearBtn.classList.add('d-none');
    }

    if (subscriberSearchDebounce) clearTimeout(subscriberSearchDebounce);

    if (!query) {
        container.style.display = 'none';
        container.innerHTML = '';
        return;
    }

    container.style.display = 'block';
    container.innerHTML = `
        <div class="text-center py-2.5 text-muted small">
            <span class="spinner-border spinner-border-sm text-danger me-1.5" role="status"></span>
            Searching network database for <strong class="font-monospace text-dark">${escapeHtml(query)}</strong>...
        </div>
    `;

    subscriberSearchDebounce = setTimeout(() => {
        executeSubscriberSearch(query, targetContainerId, false, inputId);
    }, 250);
}

function triggerImmediateSubscriberSearch(inputId, containerId) {
    const el = document.getElementById(inputId);
    if (!el) return;
    const query = (el.value || '').trim();
    const container = document.getElementById(containerId);
    if (!container) return;

    if (subscriberSearchDebounce) clearTimeout(subscriberSearchDebounce);

    if (!query) {
        container.style.display = 'none';
        container.innerHTML = '';
        return;
    }

    container.style.display = 'block';
    container.innerHTML = `
        <div class="text-center py-2.5 text-muted small">
            <span class="spinner-border spinner-border-sm text-danger me-1.5" role="status"></span>
            Searching network database for <strong class="font-monospace text-dark">${escapeHtml(query)}</strong>...
        </div>
    `;
    executeSubscriberSearch(query, containerId, false, inputId);
}

async function triggerLiveHardwareScan(inputId, containerId) {
    const el = document.getElementById(inputId);
    const query = el ? (el.value || '').trim() : '';
    const container = document.getElementById(containerId);
    if (!container) return;

    container.style.display = 'block';
    container.innerHTML = `
        <div class="text-center py-3 text-muted small">
            <div class="spinner-border spinner-border-sm text-danger mb-1" role="status"></div>
            <div class="fw-semibold text-dark">Interrogating live OLT CAM forwarding tables via SNMP...</div>
            <small class="text-muted">Fetching latest learned MAC entries from reachable hardware</small>
        </div>
    `;

    await executeSubscriberSearch(query, containerId, true, inputId);
}

async function executeSubscriberSearch(query, targetContainerId, isLiveScan = false, inputId = null) {
    const container = document.getElementById(targetContainerId);
    if (!container) return;

    try {
        const headers = { 'Accept': 'application/json' };
        if (typeof auth !== 'undefined' && auth.token && auth.token !== 'null' && auth.token !== 'undefined' && auth.token !== '') {
            headers['Authorization'] = `Bearer ${auth.token}`;
        }

        // 1. Fetch from server backend
        let results = [];
        let liveScanned = false;
        try {
            const liveParam = isLiveScan ? '&live=true' : '';
            const res = await fetch(`/api/network/olts/search-subscriber?q=${encodeURIComponent(query)}${liveParam}`, { headers, credentials: 'include' });
            if (res.ok) {
                const data = await res.json();
                results = data.results || [];
                liveScanned = !!data.live_scanned;
            }
        } catch (fetchErr) {
            console.warn('Backend search error:', fetchErr);
        }

        // 2. Client-side in-memory search across onusListCache and oltsList if available
        const qLower = query.toLowerCase();
        const cleanQMac = qLower.replace(/[:\-\.\s]/g, '');
        const normQ = qLower.replace(/[_\-]/g, ' ');

        const candidatePool = (typeof onusListCache !== 'undefined' && Array.isArray(onusListCache) && onusListCache.length > 0)
            ? onusListCache
            : (typeof fleetOnusCache !== 'undefined' && Array.isArray(fleetOnusCache) ? fleetOnusCache : []);

        if (candidatePool.length > 0) {
            candidatePool.forEach(o => {
                const oOltId = o.olt_id || currentOltId;
                const activeOlt = (typeof currentOltData !== 'undefined' && currentOltData && String(currentOltData.id) === String(oOltId))
                    ? currentOltData
                    : ((typeof oltsList !== 'undefined' && Array.isArray(oltsList)) ? oltsList.find(x => String(x.id) === String(oOltId)) : null);

                const oName = (o.name || '').toLowerCase();
                const oCust = (o.customer_name || '').toLowerCase();
                const oSn = (o.serial_number || '').toLowerCase();
                const oMac = (o.mac_address || '').toLowerCase();
                const oIdx = String(o.onu_index || '');
                const pNum = String(o.pon_port_num || o.pon_id || (o.pon_port && o.pon_port.port_id) || 1);
                const tag1 = `${pNum}:${oIdx}`;
                const tag2 = `gpon0/${pNum}:${oIdx}`.toLowerCase();
                const tag3 = `epon0/${pNum}:${oIdx}`.toLowerCase();
                const normName = oName.replace(/[_\-]/g, ' ');

                const isMatch = oName.includes(qLower) ||
                    normName.includes(normQ) ||
                    oCust.includes(qLower) ||
                    oSn.includes(qLower) ||
                    (cleanQMac.length >= 2 && oSn.includes(cleanQMac)) ||
                    (cleanQMac.length >= 2 && oMac.replace(/[:\-\.\s]/g, '').includes(cleanQMac)) ||
                    tag1 === qLower ||
                    tag2 === qLower ||
                    tag3 === qLower ||
                    oIdx === qLower;

                if (isMatch) {
                    const exists = results.some(r => String(r.olt_id) === String(oOltId) && String(r.pon_num) === pNum && String(r.onu_index) === oIdx);
                    if (!exists) {
                        const isEpon = activeOlt && (activeOlt.device_type || '').toLowerCase().includes('epon');
                        const prefix = isEpon ? 'EPON0' : 'GPON0';
                        results.push({
                            olt_id: oOltId,
                            olt_name: activeOlt?.name || `OLT ${oOltId}`,
                            olt_ip: activeOlt?.ip_address || '',
                            olt_location: activeOlt?.location || '',
                            olt_status: activeOlt?.status || 'ONLINE',
                            pon_port_id: o.pon_port_id,
                            pon_name: o.pon_name || `PON ${pNum}`,
                            pon_num: parseInt(pNum),
                            onu_id: o.id,
                            onu_index: parseInt(oIdx),
                            onu_tag: `${prefix}/${pNum}:${oIdx}`,
                            customer_name: o.customer_name || o.name || `ONU ${oIdx}`,
                            customer_id: o.customer_id || '',
                            mac_address: o.mac_address || '',
                            serial_number: o.serial_number || '',
                            plan_name: o.plan_name || '',
                            status: o.status || 'ONLINE',
                            rx_power_dbm: o.rx_power_dbm,
                            rx_power_display: o.rx_power_dbm !== null && o.rx_power_dbm !== undefined ? `${o.rx_power_dbm.toFixed(2)} dBm` : '-- dBm',
                            tx_power_dbm: o.tx_power_dbm,
                            match_type: 'CACHE_MATCH',
                            source: 'cached_record'
                        });
                    }
                }
            });
        }

        if (!results.length) {
            const fallbackInputId = inputId || (targetContainerId.includes('Detail') ? 'subscriberDetailSearch' : 'subscriberGlobalSearch');
            container.innerHTML = `
                <div class="p-3 text-center text-muted small">
                    <i class="bi bi-search fs-4 d-block mb-1 text-secondary"></i>
                    <div>No hardware or subscriber found for <strong class="font-monospace text-dark">"${escapeHtml(query)}"</strong>.</div>
                    <div class="mt-2.5">
                        <button type="button" class="btn btn-outline-danger btn-sm px-3 fw-semibold" onclick="triggerLiveHardwareScan('${escapeForAttr(fallbackInputId)}', '${escapeForAttr(targetContainerId)}')">
                            <i class="bi bi-broadcast me-1"></i>Run Live SNMP Scan Across OLTs
                        </button>
                    </div>
                    <div class="text-secondary mt-2" style="font-size: 0.7rem;">
                        Supported formats:
                        <span class="badge bg-light text-dark border font-monospace">1c:ef:03:33:f8:cb</span>
                        <span class="badge bg-light text-dark border font-monospace">1cef0333f8cb</span>
                        <span class="badge bg-light text-dark border font-monospace">1:1</span>
                        <span class="badge bg-light text-dark border">Serial</span>
                    </div>
                </div>
            `;
            return;
        }

        const fallbackInputId = inputId || (targetContainerId.includes('Detail') ? 'subscriberDetailSearch' : 'subscriberGlobalSearch');
        container.innerHTML = `
            <div class="d-flex justify-content-between align-items-center px-2 py-1.5 mb-2 border-bottom" style="border-color: var(--border-color) !important;">
                <div class="d-flex align-items-center gap-2">
                    <span class="text-uppercase tracking-wider fw-bold text-secondary font-monospace" style="font-size: 0.7rem; letter-spacing: 0.04em;">
                        <i class="bi bi-search text-danger me-1"></i> ${results.length} MATCH${results.length > 1 ? 'ES' : ''} FOUND
                    </span>
                    ${liveScanned ? '<span class="badge bg-success-subtle text-success border border-success-subtle py-0.5 px-1.5 font-monospace" style="font-size: 0.65rem;"><i class="bi bi-broadcast me-1"></i>Live Polled</span>' : ''}
                </div>
                <div class="d-flex align-items-center gap-1.5">
                    <button type="button" class="btn btn-outline-danger btn-xs py-0.5 px-2 rounded-2 d-inline-flex align-items-center gap-1 fw-semibold" onclick="triggerLiveHardwareScan('${escapeForAttr(fallbackInputId)}', '${escapeForAttr(targetContainerId)}')" title="Poll physical OLT CAM table live via SNMP">
                        <i class="bi bi-arrow-repeat"></i> Live Rescan
                    </button>
                    <button type="button" class="btn btn-link btn-xs text-muted p-1 ms-1 d-inline-flex align-items-center" onclick="clearSubscriberSearch(null, '${escapeForAttr(targetContainerId)}')" title="Close Results (Esc)" style="line-height: 1;">
                        <i class="bi bi-x-lg" style="font-size: 0.75rem;"></i>
                    </button>
                </div>
            </div>
            <div class="d-flex flex-column gap-2">
                ${results.map(r => {
            let rxBadgeClass = 'bg-light text-muted border';
            if (r.rx_power_dbm !== null && r.rx_power_dbm !== undefined) {
                if (r.rx_power_dbm >= -24.0) rxBadgeClass = 'bg-success-subtle text-success border border-success-subtle fw-semibold';
                else if (r.rx_power_dbm >= -27.0) rxBadgeClass = 'bg-warning-subtle text-warning-emphasis border border-warning-subtle fw-semibold';
                else rxBadgeClass = 'bg-danger-subtle text-danger border border-danger-subtle fw-semibold';
            }
            const rxText = r.rx_power_display || (r.rx_power_dbm !== null && r.rx_power_dbm !== undefined ? `${r.rx_power_dbm.toFixed(2)} dBm` : '-- dBm');
            const isOnline = (r.status || '').toUpperCase() === 'ONLINE';

            return `
                    <div class="search-result-card d-flex flex-column gap-2">
                        <!-- 1. Header: Status, Name & Optical Signal -->
                        <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 pb-1.5 border-bottom" style="border-color: var(--border-color) !important;">
                            <div class="d-flex align-items-center gap-2 flex-wrap">
                                <span class="badge ${isOnline ? 'bg-success-subtle text-success border border-success-subtle' : 'bg-secondary-subtle text-secondary border'} font-monospace px-1.5 py-0.5" style="font-size: 0.66rem;">
                                    <i class="bi ${isOnline ? 'bi-circle-fill text-success' : 'bi-dash-circle text-secondary'} me-1" style="font-size: 0.45rem;"></i>${isOnline ? 'ONLINE' : 'OFFLINE'}
                                </span>
                                <span class="fw-bold font-monospace" style="font-size: 0.88rem; color: var(--text-primary);">
                                    ${escapeHtml(r.customer_name || 'Learned Hardware')}
                                </span>
                                ${r.match_type ? `
                                <span class="badge bg-light text-secondary border font-monospace py-0.5 px-1.5" style="font-size: 0.64rem;">
                                    ${escapeHtml(r.match_type)}
                                </span>` : ''}
                                ${r.customer_id ? `
                                <span class="badge bg-primary-subtle text-primary border border-primary-subtle font-monospace py-0.5 px-1.5" style="font-size: 0.65rem;">
                                    ${escapeHtml(r.customer_id)}
                                </span>` : ''}
                            </div>
                            <span class="badge ${rxBadgeClass} font-mono-num d-inline-flex align-items-center gap-1" style="font-size: 0.72rem;">
                                <i class="bi bi-reception-4"></i> Rx: ${rxText}
                            </span>
                        </div>

                        <!-- 2. Hardware & Network Identifiers (Clean Micro Strip) -->
                        <div class="search-result-identity-strip d-flex align-items-center flex-wrap gap-3" style="font-size: 0.77rem;">
                            ${r.mac_address ? `
                            <div class="d-flex align-items-center gap-1.5">
                                <i class="bi bi-ethernet text-danger"></i>
                                <span class="text-muted small">MAC:</span>
                                <span class="font-monospace fw-bold user-select-all" style="color: var(--text-primary);">${escapeHtml(r.mac_address)}</span>
                                <button type="button" class="btn btn-link btn-xs p-0 text-muted ms-1" onclick="copyMacSnippet('${escapeForAttr(r.mac_address)}', this)" title="Copy MAC Address">
                                    <i class="bi bi-copy" style="font-size: 0.72rem;"></i>
                                </button>
                            </div>` : ''}

                            ${r.serial_number ? `
                            <div class="d-flex align-items-center gap-1.5">
                                <i class="bi bi-upc-scan text-muted"></i>
                                <span class="text-muted small">SN:</span>
                                <span class="font-monospace text-secondary user-select-all">${escapeHtml(r.serial_number)}</span>
                                <button type="button" class="btn btn-link btn-xs p-0 text-muted ms-0.5" onclick="copyMacSnippet('${escapeForAttr(r.serial_number)}', this)" title="Copy Serial Number">
                                    <i class="bi bi-copy" style="font-size: 0.7rem;"></i>
                                </button>
                            </div>` : ''}

                            ${r.vlan_id ? `
                            <div class="d-flex align-items-center gap-1">
                                <i class="bi bi-layers text-muted"></i>
                                <span class="text-muted small">VLAN:</span>
                                <span class="font-monospace fw-semibold" style="color: var(--text-primary);">${r.vlan_id}</span>
                            </div>` : ''}

                            ${r.ip_address ? `
                            <div class="d-flex align-items-center gap-1">
                                <i class="bi bi-globe text-info"></i>
                                <span class="text-muted small">IP:</span>
                                <span class="font-monospace text-info-emphasis">${escapeHtml(r.ip_address)}</span>
                            </div>` : ''}
                        </div>

                        <!-- 3. Physical Network Topology -->
                        <div class="d-flex align-items-center justify-content-between flex-wrap gap-2 text-secondary" style="font-size: 0.75rem;">
                            <div class="d-flex align-items-center gap-1.5">
                                <i class="bi bi-hdd-network text-danger"></i>
                                <strong style="color: var(--text-primary);">${escapeHtml(r.olt_name)}</strong>
                                ${r.olt_ip ? `<span class="text-muted font-monospace small">(${escapeHtml(r.olt_ip)})</span>` : ''}
                            </div>
                            <div class="d-flex align-items-center gap-1.5">
                                <span class="text-muted small">${escapeHtml(r.pon_name || `PON ${r.pon_num}`)}</span>
                                <span class="badge bg-primary-subtle text-primary border border-primary-subtle font-monospace fw-bold px-2 py-0.5" style="font-size: 0.72rem;">
                                    <i class="bi bi-router me-1"></i>${escapeHtml(r.onu_tag || `GPON0/${r.pon_num}:${r.onu_index}`)}
                                </span>
                            </div>
                        </div>

                        <!-- 4. Action Bar -->
                        <div class="d-flex justify-content-between align-items-center pt-1.5 border-top" style="border-color: var(--border-color) !important;">
                            <div class="text-muted small font-monospace" style="font-size: 0.69rem;">
                                ${r.plan_name ? `<i class="bi bi-speedometer2 me-1"></i>${escapeHtml(r.plan_name)}` : '<span class="text-muted"><i class="bi bi-check2 text-success me-1"></i>Direct Optical Path</span>'}
                            </div>
                            <div class="d-flex align-items-center gap-2">
                                ${r.mac_address ? `
                                <button type="button" class="btn btn-outline-secondary btn-sm py-0.5 px-2.5 rounded-2 d-inline-flex align-items-center gap-1" style="font-size: 0.72rem;" onclick="viewSubscriberInMacTable(${r.olt_id}, '${escapeForAttr(r.mac_address)}')" title="Filter MAC in OLT CAM Table">
                                    <i class="bi bi-table"></i> MAC Table
                                </button>` : ''}
                                <button type="button" class="btn btn-danger btn-sm py-0.5 px-2.5 text-white fw-semibold rounded-2 d-inline-flex align-items-center gap-1.5 shadow-sm" style="font-size: 0.72rem; background-color: #dc2626; border-color: #dc2626;" onclick="selectSubscriberResult(${r.olt_id}, ${r.pon_num}, ${r.onu_id || 'null'}, ${r.onu_index})" title="Inspect OLT & Physical ONU Diagnostics">
                                    <i class="bi bi-box-arrow-in-right"></i> Inspect ONU
                                </button>
                            </div>
                        </div>
                    </div>
                    `;
        }).join('')}
            </div>
        `;
    } catch (e) {
        console.error('Subscriber search error:', e);
        container.innerHTML = '<div class="text-danger p-2 small"><i class="bi bi-exclamation-triangle me-1"></i>Network error during subscriber search.</div>';
    }
}

function clearSubscriberSearch(inputId = null, containerId = null) {
    if (inputId) {
        const el = document.getElementById(inputId);
        if (el) el.value = '';
    } else {
        const el1 = document.getElementById('subscriberGlobalSearch');
        if (el1) el1.value = '';
        const el2 = document.getElementById('subscriberDetailSearch');
        if (el2) el2.value = '';
    }

    const clearBtn = document.getElementById('subscriberSearchClearBtn');
    if (clearBtn) clearBtn.classList.add('d-none');

    if (containerId) {
        const c = document.getElementById(containerId);
        if (c) { c.style.display = 'none'; c.innerHTML = ''; }
    } else {
        const c1 = document.getElementById('subscriberSearchResults');
        if (c1) { c1.style.display = 'none'; c1.innerHTML = ''; }
        const c2 = document.getElementById('subscriberDetailSearchResults');
        if (c2) { c2.style.display = 'none'; c2.innerHTML = ''; }
    }
    if (typeof filterFleetGrid === 'function') filterFleetGrid();
}

function copyMacSnippet(mac, btnEl = null) {
    if (!mac || mac === '-') return;
    navigator.clipboard.writeText(mac).then(() => {
        if (btnEl) {
            const orig = btnEl.innerHTML;
            btnEl.innerHTML = '<i class="bi bi-check2 text-success"></i>';
            setTimeout(() => { btnEl.innerHTML = orig; }, 1500);
        }
    }).catch(e => {
        console.warn('Clipboard write failed:', e);
    });
}

// Dismiss MAC search dropdowns when clicking outside
document.addEventListener('click', (e) => {
    const w1 = document.getElementById('subscriberGlobalSearchWrapper');
    const r1 = document.getElementById('subscriberSearchResults');
    if (r1 && r1.style.display !== 'none') {
        if (!r1.contains(e.target) && (!w1 || !w1.contains(e.target))) {
            r1.style.display = 'none';
        }
    }

    const w2 = document.getElementById('subscriberDetailSearchWrapper');
    const r2 = document.getElementById('subscriberDetailSearchResults');
    if (r2 && r2.style.display !== 'none') {
        if (!r2.contains(e.target) && (!w2 || !w2.contains(e.target))) {
            r2.style.display = 'none';
        }
    }
});

// Dismiss on Escape
document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
        clearSubscriberSearch();
    }
});

async function selectSubscriberResult(oltId, ponNum, onuId, onuIndex) {
    clearSubscriberSearch();
    if (onuId) {
        window.location.href = 'onu-operations.html?id=' + encodeURIComponent(oltId) + '&onu_id=' + encodeURIComponent(onuId);
    } else {
        window.location.href = 'olt-onus.html?id=' + encodeURIComponent(oltId) + (ponNum ? '&pon=' + encodeURIComponent(ponNum) : '');
    }
}

async function viewSubscriberInMacTable(oltId, macAddr) {
    clearSubscriberSearch();
    window.location.href = 'olt-macs.html?id=' + encodeURIComponent(oltId) + '&mac=' + encodeURIComponent(macAddr || '');
}

// -------------------------------------------------------------
// PON MAC Address Table Engine
// -------------------------------------------------------------
let currentOltMacEntries = [];
let macSearchDebounce = null;

function debouncedMacSearch() {
    if (macSearchDebounce) clearTimeout(macSearchDebounce);
    macSearchDebounce = setTimeout(() => {
        loadActiveOltMacTable();
    }, 350);
}

function onMacFilterChange() {
    loadActiveOltMacTable();
}

async function loadActiveOltMacTable() {
    if (!currentOltId) return;
    const tbody = document.getElementById('macTableBody');
    if (tbody) {
        tbody.innerHTML = `
            <tr>
                <td colspan="12" class="text-center py-4 text-muted">
                    <div class="spinner-border spinner-border-sm text-danger me-2" role="status"></div>
                    Loading PON MAC address table from OLT...
                </td>
            </tr>
        `;
    }

    try {
        const ponFilter = (document.getElementById('macFilterPonId') || {}).value || 'all';
        const vlanFilter = (document.getElementById('macFilterVlan') || {}).value || 'all';
        const searchQ = (document.getElementById('macTableSearchInput') || {}).value || '';

        let url = `/api/network/olts/${currentOltId}/mac-table?pon_id=${encodeURIComponent(ponFilter)}&vlan=${encodeURIComponent(vlanFilter)}`;
        if (searchQ) url += `&q=${encodeURIComponent(searchQ)}`;

        const res = await fetch(url, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });

        if (res.ok) {
            const data = await res.json();
            currentOltMacEntries = data.entries || [];

            const badge = document.getElementById('macTableCountBadge');
            const searchVal = searchQ.trim();
            if (badge) {
                if (searchVal || ponFilter !== 'all' || vlanFilter !== 'all') {
                    badge.textContent = `${currentOltMacEntries.length} / ${data.total_macs || data.all_count || currentOltMacEntries.length} MACs`;
                } else {
                    badge.textContent = `${data.total_macs || currentOltMacEntries.length} MACs`;
                }
            }

            // Dynamically populate PON ID filter dropdown from server response
            const ponSelect = document.getElementById('macFilterPonId');
            if (ponSelect && data.pon_ids && data.pon_ids.length) {
                const currentPonVal = ponSelect.value;
                ponSelect.innerHTML = '<option value="all">ALL</option>' +
                    data.pon_ids.map(p => `<option value="${p}">PON ${p}</option>`).join('');
                ponSelect.value = currentPonVal || 'all';
            }

            // Dynamically populate VLAN filter dropdown from server response
            const vlanSelect = document.getElementById('macFilterVlan');
            if (vlanSelect && data.vlans && data.vlans.length) {
                const currentVal = vlanSelect.value;
                vlanSelect.innerHTML = '<option value="all">ALL</option>' +
                    data.vlans.map(v => `<option value="${v}">${v}</option>`).join('');
                vlanSelect.value = currentVal || 'all';
            }

            renderMacTableRows(currentOltMacEntries);
        } else {
            const errorMsg = res.status === 504 ? 'Gateway timeout loading PON MAC table. Device SNMP is unresponsive.' : 'Failed to load PON MAC table.';
            if (tbody) tbody.innerHTML = `
                <tr>
                    <td colspan="9" class="text-center py-4 text-secondary">
                        <i class="bi bi-exclamation-circle fs-4 d-block mb-2"></i>
                        <div class="fw-semibold mb-1">${escapeHtml(errorMsg)}</div>
                        <button class="btn btn-sm btn-outline-danger mt-2" onclick="loadActiveOltMacTable()">
                            <i class="bi bi-arrow-clockwise me-1"></i>Retry
                        </button>
                    </td>
                </tr>
            `;
        }
    } catch (err) {
        console.error('Error loading OLT MAC table:', err);
        if (tbody) tbody.innerHTML = `
            <tr>
                <td colspan="9" class="text-center py-4 text-danger">
                    <i class="bi bi-exclamation-triangle fs-4 d-block mb-2"></i>
                    <div class="fw-semibold mb-1">Network error loading PON MAC table.</div>
                    <button class="btn btn-sm btn-outline-danger mt-2" onclick="loadActiveOltMacTable()">
                        <i class="bi bi-arrow-clockwise me-1"></i>Retry
                    </button>
                </td>
            </tr>
        `;
    }
}

// Defect 477 & 494: MAC Table Client-Side Virtualized Pagination
let macTableCurrentPage = 1;
let macTablePageSize = 50;
let macTableActiveEntries = [];

function changeMacTablePageSize(newSize) {
    macTablePageSize = parseInt(newSize, 10) || 50;
    macTableCurrentPage = 1;
    renderMacTablePage();
}

function goToMacTablePage(page) {
    const totalPages = Math.ceil(macTableActiveEntries.length / macTablePageSize) || 1;
    if (page < 1 || page > totalPages) return;
    macTableCurrentPage = page;
    renderMacTablePage();
}

function updateMacPaginationControls(start, end, total, page, totalPages) {
    const infoEl = document.getElementById('macTablePaginationInfo');
    if (infoEl) {
        infoEl.textContent = total > 0 ? `Showing ${start} to ${end} of ${total} entries` : 'Showing 0 to 0 of 0 entries';
    }
    const navEl = document.getElementById('macTablePaginationControls');
    if (!navEl) return;
    if (total === 0 || totalPages <= 1) {
        navEl.innerHTML = '';
        return;
    }

    let html = `
        <li class="page-item ${page === 1 ? 'disabled' : ''}">
            <button class="page-link" onclick="goToMacTablePage(1)" title="First Page">&laquo;</button>
        </li>
        <li class="page-item ${page === 1 ? 'disabled' : ''}">
            <button class="page-link" onclick="goToMacTablePage(${page - 1})" title="Previous Page">&lsaquo;</button>
        </li>
    `;

    const maxVisibleButtons = 5;
    let startPage = Math.max(1, page - Math.floor(maxVisibleButtons / 2));
    let endPage = Math.min(totalPages, startPage + maxVisibleButtons - 1);
    if (endPage - startPage + 1 < maxVisibleButtons) {
        startPage = Math.max(1, endPage - maxVisibleButtons + 1);
    }

    for (let p = startPage; p <= endPage; p++) {
        html += `
            <li class="page-item ${p === page ? 'active' : ''}">
                <button class="page-link" onclick="goToMacTablePage(${p})">${p}</button>
            </li>
        `;
    }

    html += `
        <li class="page-item ${page === totalPages ? 'disabled' : ''}">
            <button class="page-link" onclick="goToMacTablePage(${page + 1})" title="Next Page">&rsaquo;</button>
        </li>
        <li class="page-item ${page === totalPages ? 'disabled' : ''}">
            <button class="page-link" onclick="goToMacTablePage(${totalPages})" title="Last Page">&raquo;</button>
        </li>
    `;
    navEl.innerHTML = html;
}

function resolveMacVendor(mac) {
    if (!mac) return '-';
    const clean = mac.replace(/[:-]/g, '').toUpperCase().slice(0, 6);
    const ouiMap = {
        '200BC7': 'TP-Link',
        '00E04C': 'Realtek',
        'E067B3': 'SyROtech',
        'B8A387': 'SyROtech',
        'F84ABF': 'D-Link',
        'BC2411': 'Netgear',
        'CC2DE0': 'Apple',
        '74ACB9': 'Ubiquiti',
        '488AD2': 'MikroTik',
        'B869F4': 'MikroTik',
        '000C29': 'VMware',
        '005056': 'VMware',
        'D46E0E': 'Huawei',
        '286ED4': 'ZTE'
    };
    return ouiMap[clean] || 'Standard Ethernet';
}

function renderMacTableRows(entries) {
    macTableActiveEntries = entries || [];
    macTableCurrentPage = 1;
    renderMacTablePage();
}

function renderMacTablePage() {
    const tbody = document.getElementById('macTableBody');
    if (!tbody) return;

    if (!macTableActiveEntries || !macTableActiveEntries.length) {
        tbody.innerHTML = `
            <tr>
                <td colspan="12" class="text-center py-4 text-muted">
                    <i class="bi bi-hdd-network text-secondary fs-4 d-block mb-2"></i>
                    <div class="fw-semibold">No learned MAC addresses found</div>
                    <div class="small text-muted mt-1 mb-3">No MAC records matching current filters. Click below to query live hardware via SNMP.</div>
                    <button class="btn btn-sm btn-outline-danger" onclick="refreshActiveOltMacTable()">
                        <i class="bi bi-arrow-clockwise me-1"></i>Refresh from Hardware
                    </button>
                </td>
            </tr>
        `;
        updateMacPaginationControls(0, 0, 0, 1, 1);
        return;
    }

    const total = macTableActiveEntries.length;
    const totalPages = Math.ceil(total / macTablePageSize) || 1;
    if (macTableCurrentPage > totalPages) macTableCurrentPage = totalPages;
    const startIndex = (macTableCurrentPage - 1) * macTablePageSize;
    const endIndex = Math.min(startIndex + macTablePageSize, total);
    const pageEntries = macTableActiveEntries.slice(startIndex, endIndex);

    updateMacPaginationControls(startIndex + 1, endIndex, total, macTableCurrentPage, totalPages);

    tbody.innerHTML = pageEntries.map((e, idx) => {
        const macUpper = (e.mac_address || '').toUpperCase();
        const statusUpper = (e.onu_status || '').toUpperCase();
        let statusBadge;
        if (statusUpper === 'ONLINE') {
            statusBadge = '<span class="status-pill status-pill-online"><span class="status-dot"></span>ONLINE</span>';
        } else if (statusUpper === 'OFFLINE') {
            statusBadge = '<span class="status-pill status-pill-offline"><span class="status-dot"></span>OFFLINE</span>';
        } else if (statusUpper === 'STALE' || (e.status || '').toUpperCase() === 'STALE') {
            statusBadge = '<span class="status-pill status-pill-warning"><span class="status-dot"></span>STALE</span>';
        } else {
            statusBadge = '<span class="status-pill status-pill-online"><span class="status-dot"></span>ACTIVE</span>';
        }

        // Flaw #175 & #176: Separate Chassis Slot, Physical PON Port, and discrete ONU Index
        const slotDisplay = e.chassis_slot || e.slot_id || 'Slot 0';
        const ponDisplay = e.pon_id ? `PON ${e.pon_id}` : (e.pon_name || '-');
        const onuIdxDisplay = (e.onu_index !== undefined && e.onu_index !== null) ? `${e.onu_index}` : '-';
        const vendorOui = resolveMacVendor(macUpper);

        let gemportDisplay = e.gemport_display;
        if (!gemportDisplay) {
            if (e.gemport_id != null) {
                gemportDisplay = `${e.gemport_index || 1}:${e.gemport_id}`;
            } else if (e.gemport_index) {
                gemportDisplay = `${e.gemport_index}:-`;
            } else {
                gemportDisplay = '-';
            }
        }

        const activeOlt = (typeof currentOltData !== 'undefined' && currentOltData) ? currentOltData : ((typeof oltsList !== 'undefined' && Array.isArray(oltsList)) ? oltsList.find(o => String(o.id) === String(currentOltId)) : null);
        const isEpon = activeOlt ? isEponDevice(activeOlt) : false;
        const displayName = e.onu_name || e.customer_name;
        const canonicalTag = (e.pon_id && e.onu_index) ? (isEpon ? `EPON0/${e.pon_id}:${e.onu_index}` : `GPON0${e.pon_id}ONU${e.onu_index}`) : '';
        const serviceLabel = e.service_id || canonicalTag;
        const showSubtitle = serviceLabel && serviceLabel !== displayName && !(displayName && displayName.includes(serviceLabel));

        return `
        <tr>
            <td class="text-muted small">${e.index || (startIndex + idx + 1)}</td>
            <td><span class="badge bg-secondary font-mono-num">${escapeHtml(String(e.vlan_id ?? '-'))}</span></td>
            <td>
                <div class="d-flex align-items-center gap-1.5">
                    <span class="font-mono-num fw-bold text-dark">${escapeHtml(macUpper)}</span>
                    <button class="btn btn-link btn-sm p-0 text-muted" onclick="copyMacToClipboard('${escapeForAttr(macUpper)}')" title="Copy MAC Address">
                        <i class="bi bi-clipboard"></i>
                    </button>
                </div>
            </td>
            <td><span class="badge bg-light text-secondary border font-monospace" style="font-size: 0.68rem;">${escapeHtml(vendorOui)}</span></td>
            <td><span class="badge bg-light text-dark border font-monospace" style="font-size: 0.68rem;">${escapeHtml(e.mac_type || 'Dynamic')}</span></td>
            <td><span class="badge bg-slate-100 text-slate-700 border font-monospace" style="font-size: 0.68rem;">${escapeHtml(slotDisplay)}</span></td>
            <td><span class="badge bg-secondary-subtle text-secondary font-mono-num" style="font-size: 0.68rem;">${escapeHtml(ponDisplay)}</span></td>
            <td><span class="badge bg-light text-primary border font-mono-num cursor-pointer" onclick="${e.onu_id ? `openOnuModal(${e.onu_id})` : ''}" title="View ONU" style="font-size: 0.68rem;">${escapeHtml(onuIdxDisplay)}</span></td>
            <td><span class="font-mono-num text-muted small">${escapeHtml(gemportDisplay)}</span></td>
            <td>
                ${displayName ? `
                <div>
                    <div class="fw-semibold text-dark font-monospace">${escapeHtml(displayName)}</div>
                    ${showSubtitle ? `<small class="text-muted font-mono-num">${escapeHtml(serviceLabel)}</small>` : ''}
                </div>
                ` : (serviceLabel ? `
                <div>
                    <div class="fw-semibold text-secondary font-monospace">${escapeHtml(serviceLabel)}</div>
                    <small class="text-muted font-italic">Dynamic Subscriber MAC</small>
                </div>
                ` : '<span class="text-muted small font-monospace font-italic">Unassigned Hardware</span>')}
            </td>
            <td>${statusBadge}</td>
            <td class="text-end">
                <div class="btn-group btn-group-sm">
                    ${e.onu_id ? `
                    <button class="btn btn-sm btn-outline-primary px-2 py-1" onclick="openOnuModal(${e.onu_id})" title="Inspect ONU Telemetry">
                        <i class="bi bi-speedometer2"></i>
                    </button>
                    ` : ''}
                    <button class="btn btn-sm btn-outline-secondary px-2 py-1" onclick="jumpToOnuInFleet('${escapeForAttr(String(e.pon_id || ''))}', '${escapeForAttr(String(e.onu_index || ''))}', '${escapeForAttr(macUpper)}')" title="View in ONU Fleet View">
                        <i class="bi bi-hdd-stack"></i>
                    </button>
                    <button class="btn btn-sm btn-outline-secondary px-2 py-1" onclick="copyMacToClipboard('${escapeForAttr(macUpper)}')" title="Copy MAC">
                        <i class="bi bi-clipboard"></i>
                    </button>
                </div>
            </td>
        </tr>
        `;
    }).join('');
}

function filterMacTable() {
    // Client-side filter over already-fetched entries for instant visual feedback
    const ponVal = (document.getElementById('macFilterPonId') || {}).value || 'all';
    const vlanVal = (document.getElementById('macFilterVlan') || {}).value || 'all';
    const searchVal = ((document.getElementById('macTableSearchInput') || {}).value || '').trim().toLowerCase();
    const cleanSearchVal = searchVal.replace(/[:\-\.\s]/g, '');

    let filtered = currentOltMacEntries.slice();

    if (ponVal !== 'all') {
        filtered = filtered.filter(e => String(e.pon_id) === String(ponVal));
    }
    if (vlanVal !== 'all') {
        filtered = filtered.filter(e => String(e.vlan_id) === String(vlanVal));
    }
    if (searchVal) {
        filtered = filtered.filter(e => {
            const rawMac = (e.mac_address || '').toLowerCase();
            const cleanMac = rawMac.replace(/[:\-\.\s]/g, '');
            const name = (e.customer_name || e.onu_name || '').toLowerCase();
            const custId = (e.customer_id || '').toLowerCase();
            const sn = (e.serial_number || '').toLowerCase();
            const vlan = String(e.vlan_id || '').toLowerCase();
            const ponOnu = String(e.pon_onu || '').toLowerCase();
            const serviceId = (e.service_id || '').toLowerCase();

            const matchesRaw = rawMac.includes(searchVal) ||
                name.includes(searchVal) ||
                custId.includes(searchVal) ||
                sn.includes(searchVal) ||
                vlan.includes(searchVal) ||
                ponOnu.includes(searchVal) ||
                serviceId.includes(searchVal) ||
                (e.gemport_display && String(e.gemport_display).toLowerCase().includes(searchVal));

            const matchesClean = cleanSearchVal.length >= 2 && (cleanMac.includes(cleanSearchVal) || sn.includes(cleanSearchVal));

            return matchesRaw || matchesClean;
        });
    }

    const badge = document.getElementById('macTableCountBadge');
    if (badge) {
        if (searchVal || ponVal !== 'all' || vlanVal !== 'all') {
            badge.textContent = `${filtered.length} / ${currentOltMacEntries.length} MACs`;
        } else {
            badge.textContent = `${currentOltMacEntries.length} MACs`;
        }
    }

    renderMacTableRows(filtered);
}

function clearMacTableFilters() {
    if (macSearchDebounce) clearTimeout(macSearchDebounce);
    const pSel = document.getElementById('macFilterPonId');
    if (pSel) pSel.value = 'all';
    const vSel = document.getElementById('macFilterVlan');
    if (vSel) vSel.value = 'all';
    const sInput = document.getElementById('macTableSearchInput');
    if (sInput) sInput.value = '';
    loadActiveOltMacTable();
}

async function refreshActiveOltMacTable() {
    if (!currentOltId) return;
    const btn = document.getElementById('btnRefreshMacTable');
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Polling...';
    }
    // Auto-timeout after 60 seconds to support high-density WAN hardware walks
    const controller = new AbortController();
    const timeoutId = setTimeout(() => {
        controller.abort(new DOMException('MAC table refresh request timed out after 60 seconds', 'TimeoutError'));
    }, 60000);
    try {
        const res = await fetch(`/api/network/olts/${currentOltId}/mac-table/refresh`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${auth.token}`
            },
            signal: controller.signal
        });
        const data = await res.json().catch(() => ({}));
        if (res.ok && data.success !== false) {
            if (typeof Toast !== 'undefined' && Toast.success) {
                Toast.success(data.message || `Refreshed ${data.count || 0} PON MAC entries from hardware`);
            }
        } else {
            if (typeof Toast !== 'undefined' && Toast.error) {
                Toast.error(data.error || data.message || 'Hardware MAC table refresh failed');
            }
        }
    } catch (e) {
        if (e.name === 'AbortError' || e.name === 'TimeoutError') {
            console.warn('[OLT MAC Table] Refresh timed out after 60s');
            if (typeof Toast !== 'undefined' && Toast.warning) {
                Toast.warning('MAC table refresh request timed out after 60 seconds. Device SNMP may be congested.');
            }
        } else {
            console.error('Refresh MAC table error:', e);
            if (typeof Toast !== 'undefined' && Toast.warning) {
                Toast.error('Hardware MAC table refresh failed: Network error');
            }
        }
    } finally {
        clearTimeout(timeoutId);
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-arrow-clockwise me-1"></i>Refresh';
        }
        await loadActiveOltMacTable();
    }
}

function copyMacToClipboard(mac) {
    navigator.clipboard.writeText(mac).then(() => {
        Toast.success(`Copied to clipboard: ${mac}`);
    }).catch(() => {
        Toast.info(`Copied: ${mac}`);
    });
}

// Defect 479: Export MAC table to CSV with formula injection sanitization and UTF-8 BOM Blob download
function exportMacTableCsv() {
    if (!currentOltMacEntries.length) {
        Toast.error('No MAC entries to export');
        return;
    }
    const headers = ['Index', 'VLAN ID', 'MAC Address', 'Type', 'Pon:Onu', 'Gemport', 'ONU Identifier / Hardware Name', 'Status'];

    function sanitizeCsvCell(val) {
        if (val == null) return '""';
        let str = String(val);
        // Spreadsheet formula injection protection: prefix with single quote
        if (/^[=\+\-@\t\r]/.test(str)) {
            str = "'" + str;
        }
        return `"${str.replace(/"/g, '""')}"`;
    }

    const rows = currentOltMacEntries.map((e, idx) => [
        e.index || (idx + 1),
        e.vlan_id != null ? e.vlan_id : '',
        (e.mac_address || '').toUpperCase(),
        e.mac_type || 'Dynamic',
        e.pon_onu || (e.pon_id && e.onu_index ? `${e.pon_id}:${e.onu_index}` : ''),
        e.gemport_display || '',
        e.onu_name || e.customer_name || e.service_id || '',
        e.onu_status || e.status || ''
    ]);

    const csvContent = '\uFEFF' + [
        headers.map(sanitizeCsvCell).join(','),
        ...rows.map(r => r.map(sanitizeCsvCell).join(','))
    ].join('\r\n');

    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.setAttribute('href', url);
    link.setAttribute('download', `olt_${currentOltId}_pon_mac_table_${new Date().toISOString().slice(0, 10)}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
    Toast.success('Exported MAC table to CSV');
}


async function triggerImmediatePoll() {
    if (!currentOltId) return;
    const btn = document.getElementById('btnPollNow');
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Polling...';
    }
    if (typeof Toast !== 'undefined' && Toast.info) {
        Toast.info('Refreshing OLT telemetry from hardware...', 2000);
    }
    // Auto-timeout after 90 seconds to accommodate enterprise multi-ONU WAN walks
    const controller = new AbortController();
    const timeoutId = setTimeout(() => {
        controller.abort(new DOMException('Polling request timed out after 90 seconds', 'TimeoutError'));
    }, 90000);
    try {
        const res = await fetch(`/api/network/olts/${currentOltId}/poll?sync=true`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${auth.token}`
            },
            signal: controller.signal
        });
        // Guard against non-JSON responses (504/502/503 gateway errors return HTML)
        const contentType = res.headers.get('content-type') || '';
        if (!contentType.includes('application/json')) {
            if (res.status === 504) {
                Toast.warning('OLT poll timed out. The device may be slow to respond. Try again or check SNMP connectivity.');
            } else if (res.status === 502 || res.status === 503) {
                Toast.error('Server temporarily unavailable. Please try again in a moment.');
            } else {
                Toast.error(`Unexpected server response (HTTP ${res.status}). Please try again.`);
            }
            return;
        }
        const data = await res.json();
        if (res.ok || res.status === 202) {
            if (typeof Toast !== 'undefined') {
                if (data.success === false) {
                    Toast.warning(data.message || 'Device is currently offline or unreachable.');
                } else {
                    Toast.success(data.message || 'Telemetry refreshed successfully.');
                }
            }
            await refreshCurrentOLT();
            await loadHealthMetrics('24h');
        } else {
            if (typeof Toast !== 'undefined' && Toast.error) {
                Toast.error(data.error || data.message || 'Failed to poll OLT');
            }
        }
    } catch (e) {
        if (e.name === 'AbortError' || e.name === 'TimeoutError') {
            console.warn('[OLT Telemetry] Polling request timed out after 90s');
            if (typeof Toast !== 'undefined' && Toast.warning) {
                Toast.warning('Polling request timed out after 90 seconds. Device SNMP may be slow or congested.');
            }
        } else {
            console.error('OLT telemetry polling error:', e);
            if (typeof Toast !== 'undefined' && Toast.error) {
                Toast.error('Network error during OLT poll');
            }
        }
    } finally {
        clearTimeout(timeoutId);
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-arrow-repeat me-1"></i>Poll Now';
        }
    }
}

async function triggerDiscovery() {
    if (!currentOltId) return;
    const btn = document.getElementById('btnDiscoverNow');
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1" role="status"></span>Discovering...';
    }
    if (typeof Toast !== 'undefined' && Toast.info) {
        Toast.info('Running structural discovery...', 2000);
    }
    // Auto-timeout after 90 seconds to accommodate full structural discovery across all ONUs
    const controller = new AbortController();
    const timeoutId = setTimeout(() => {
        controller.abort(new DOMException('Discovery request timed out after 90 seconds', 'TimeoutError'));
    }, 90000);
    try {
        const res = await fetch(`/api/network/olts/${currentOltId}/discover?sync=true`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${auth.token}`
            },
            signal: controller.signal
        });

        let data = null;
        const contentType = res.headers.get('content-type') || '';
        if (contentType.includes('application/json')) {
            try {
                data = await res.json();
            } catch (_) { }
        }

        if (res.ok && data && data.success !== false) {
            if (typeof Toast !== 'undefined' && Toast.success) {
                Toast.success(data.message || 'Discovery completed successfully.');
            }
            await refreshCurrentOLT();
        } else {
            const fallbackMsg = res.status === 504 ? 'Discovery timed out (Gateway Time-out)' : `Discovery failed (HTTP ${res.status})`;
            const errMsg = (data && (data.error || data.message)) || fallbackMsg;
            if (typeof Toast !== 'undefined' && Toast.error) {
                Toast.error(errMsg);
            }
        }
    } catch (e) {
        if (e.name === 'AbortError' || e.name === 'TimeoutError') {
            console.warn('[OLT Discovery] Discovery request timed out after 90s');
            if (typeof Toast !== 'undefined' && Toast.warning) {
                Toast.warning('Discovery request timed out after 90 seconds. Device SNMP may be congested.');
            }
        } else {
            console.error('Discovery execution error:', e);
            if (typeof Toast !== 'undefined' && Toast.error) {
                Toast.error('Network error during discovery');
            }
        }
    } finally {
        clearTimeout(timeoutId);
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-compass text-info"></i>Full Discovery';
        }
    }
}


function parseIpAndPort(inputVal) {
    if (!inputVal) return { ip: '', port: null };
    let val = String(inputVal).trim().replace(/^https?:\/\//i, '').replace(/\/+$/, '');
    const v6Match = val.match(/^\[([a-fA-F0-9:]+)\](?::(\d+))?$/);
    if (v6Match) {
        const p = v6Match[2] ? parseInt(v6Match[2]) : null;
        return { ip: v6Match[1], port: (!isNaN(p) && p >= 1 && p <= 65535) ? p : null };
    }
    if (val.indexOf(':') > -1 && val.split(':').length === 2) {
        const parts = val.split(':');
        const p = parseInt(parts[1]);
        if (!isNaN(p) && p >= 1 && p <= 65535) {
            return { ip: parts[0].trim(), port: p };
        }
    }
    return { ip: val, port: null };
}

function wireIpPortAutoSplit(ipInput, webPortInput, snmpPortInput) {
    if (!ipInput) return;
    const handler = () => {
        const parsed = parseIpAndPort(ipInput.value);
        if (parsed.port) {
            ipInput.value = parsed.ip;
            // If Web GUI port input exists, populate with parsed custom TCP port
            if (webPortInput && (!webPortInput.value || webPortInput.value === '80' || webPortInput.value === '22')) {
                webPortInput.value = parsed.port;
            }
            // Keep SNMP port as default 161 if not already filled (do not overwrite standard 161 with TCP port)
            if (snmpPortInput && !snmpPortInput.value) {
                snmpPortInput.value = '161';
            }
        }
    };
    ipInput.addEventListener('blur', handler);
    ipInput.addEventListener('change', handler);
}

// Defect 483: IPv4 address format validation
function isValidIpv4(ip) {
    if (!ip || typeof ip !== 'string') return false;
    const parts = ip.trim().split('.');
    if (parts.length !== 4) return false;
    return parts.every(p => {
        if (!/^\d+$/.test(p)) return false;
        const n = parseInt(p, 10);
        return n >= 0 && n <= 255 && (p === '0' || !p.startsWith('0'));
    });
}

async function handleAddOLT(e) {
    e.preventDefault();
    const form = e.target;
    const submitBtn = form.querySelector('button[type="submit"]');
    const originalBtnHtml = submitBtn ? submitBtn.innerHTML : '';

    const parsed = parseIpAndPort(form.ip_address.value);
    const cleanIp = parsed.ip || form.ip_address.value.trim();

    // Defect 483: Validate IPv4 address format before submission
    if (!isValidIpv4(cleanIp)) {
        Toast.error('Please enter a valid IPv4 address (e.g. 192.168.1.10)');
        const ipInput = form.querySelector('input[name="ip_address"]');
        if (ipInput) ipInput.focus();
        return;
    }

    if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1" role="status"></span> Connecting OLT...';
    }

    const rawMgmt = form.management_port && form.management_port.value ? form.management_port.value.trim() : '';
    const webPort = (rawMgmt && rawMgmt !== 'None' && rawMgmt !== '') ? parseInt(rawMgmt) : (parsed.port || null);
    const rawSnmp = form.snmp_port && form.snmp_port.value ? form.snmp_port.value.trim() : '';
    const snmpPort = rawSnmp ? parseInt(rawSnmp) : 161;

    const payload = {
        name: form.name.value.trim(),
        ip_address: cleanIp,
        management_port: webPort,
        snmp_port: snmpPort,
        snmp_community: form.snmp_community.value.trim(),
        snmp_version: form.snmp_version.value,
        location: form.location.value.trim(),
        device_type: form.device_type ? form.device_type.value : 'gpon_olt',
        vendor: form.vendor ? form.vendor.value : ''
    };

    try {
        const res = await fetch('/api/network/olts', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${auth.token}` },
            body: JSON.stringify(payload)
        });
        let data = {};
        try {
            data = await res.json();
        } catch (_) {
            data = { error: `Server error (${res.status} ${res.statusText || 'Internal Server Error'})` };
        }

        if (res.ok) {
            Toast.success(`OLT "${payload.name}" added successfully!`);
            const modalEl = document.getElementById('addOLTModal');
            if (modalEl) dismissModalSafely(modalEl);
            form.reset();
            await loadDevicesDropdown();
            if (data && data.id) {
                selectOlt(data.id);
            }
        } else if (res.status === 409 || (data.error && data.error.toLowerCase().includes('already exists'))) {
            Toast.warning(data.error || `OLT with IP ${payload.ip_address} is already registered.`);
            const modalEl = document.getElementById('addOLTModal');
            if (modalEl) dismissModalSafely(modalEl);
            form.reset();
            await loadDevicesDropdown();
            const targetId = data.existing_id || (data.olt && data.olt.id);
            if (targetId) {
                selectOlt(targetId);
            }
        } else {
            Toast.error(data.error || 'Failed to add OLT');
        }
    } catch (err) {
        console.error(err);
        Toast.error('Network request failed');
    } finally {
        if (submitBtn) {
            submitBtn.disabled = false;
            submitBtn.innerHTML = originalBtnHtml;
        }
    }
}

let _oltVendorProfilesLoaded = false;

function getOltAccessSummary(olt) {
    if (window.OrbiOltSubnav && typeof window.OrbiOltSubnav.getMonitoringSummary === 'function') {
        return window.OrbiOltSubnav.getMonitoringSummary(olt);
    }
    const proto = String((olt && olt.discovery_protocol) || 'SNMP').toUpperCase();
    const isIcmp = proto === 'ICMP' || (olt && olt.monitoring_mode === 'icmp_only');
    const writeEn = Boolean(olt && olt.write_privilege_enabled);
    const hasRw = Boolean(olt && olt.has_rw_community);
    const hasSsh = Boolean(olt && olt.has_ssh_password);
    return {
        isIcmpOnly: isIcmp,
        canSnmpWrite: !isIcmp && writeEn && (hasRw || String((olt && olt.snmp_version) || '').toLowerCase() === 'v3'),
        canSshCli: writeEn && hasSsh,
        isReadOnly: !(writeEn && (hasRw || hasSsh || String((olt && olt.snmp_version) || '').toLowerCase() === 'v3'))
    };
}

function renderOltAccessBadges(olt, compact = false) {
    if (window.OrbiOltSubnav && typeof window.OrbiOltSubnav.renderMonitoringBadges === 'function') {
        return window.OrbiOltSubnav.renderMonitoringBadges(olt, { compact });
    }
    const s = getOltAccessSummary(olt);
    const st = compact ? 'font-size:0.58rem;padding:1px 5px;' : 'font-size:0.68rem;padding:2px 7px;';
    const methodTxt = s.isIcmpOnly ? 'Ping Only' : `SNMP${String((olt && olt.snmp_version) || 'v2c').toLowerCase()}`;
    if (s.isIcmpOnly) {
        return `<span class="badge bg-secondary-subtle text-secondary border font-monospace" style="${st}">${methodTxt}</span>`;
    }
    const accTxt = s.canSshCli ? (s.canSnmpWrite ? 'SNMP Write + SSH' : 'SSH CLI') : (s.canSnmpWrite ? 'SNMP Write' : 'Read-Only');
    const accCls = s.isReadOnly ? 'bg-secondary-subtle text-secondary border' : 'bg-info-subtle text-info-emphasis border border-info-subtle';
    return `<span class="badge bg-light text-secondary border font-monospace" style="${st}">${methodTxt}</span><span class="badge ${accCls}" style="${st}">${accTxt}</span>`;
}

function renderSupportTierBadge(olt) {
    const tier = String((olt && olt.support_tier) || 'beta').toLowerCase();
    if (tier === 'verified') {
        return '<span class="support-tier-badge support-tier-verified" title="Verified on live hardware"><i class="bi bi-patch-check-fill"></i>Verified</span>';
    }
    return '<span class="support-tier-badge support-tier-beta" title="Beta MIB profile - submit one-time SNMP walk to verify"><i class="bi bi-lightning-charge"></i>Beta</span>';
}

async function loadOltVendorOptions() {
    if (_oltVendorProfilesLoaded) return;
    _oltVendorProfilesLoaded = true;
    const fallbackVendors = [
        { vendor: 'SyROtech', support_label: 'Beta' },
        { vendor: 'V-SOL', support_label: 'Verified' },
        { vendor: 'Huawei', support_label: 'Beta' },
        { vendor: 'ZTE', support_label: 'Beta' },
        { vendor: 'BDCOM', support_label: 'Beta' },
        { vendor: 'C-Data', support_label: 'Beta' },
        { vendor: 'Dasan', support_label: 'Beta' },
        { vendor: 'FiberHome', support_label: 'Beta' },
        { vendor: 'Nokia', support_label: 'Beta' },
        { vendor: 'Calix', support_label: 'Beta' },
        { vendor: 'DZS / Zhone', support_label: 'Beta' },
        { vendor: 'Raisecom', support_label: 'Beta' },
        { vendor: 'Ubiquiti UFiber', support_label: 'Beta' },
        { vendor: 'ZyXEL', support_label: 'Beta' },
    ];
    let oltVendors = fallbackVendors;
    try {
        const headers = {};
        if (auth.token && auth.token !== 'null' && auth.token !== 'undefined') {
            headers['Authorization'] = `Bearer ${auth.token}`;
        }
        const res = await fetch('/api/network/vendors/profiles', { headers });
        if (res.ok) {
            const data = await res.json();
            const list = (data.profiles || []).filter(p => String(p.family || '').toLowerCase() === 'olt');
            if (list.length) oltVendors = list;
        }
    } catch (_) {
        oltVendors = fallbackVendors;
    }
    ['addVendor', 'editVendor'].forEach(selId => {
        const sel = document.getElementById(selId);
        if (!sel) return;
        const prev = sel.value;
        sel.innerHTML = oltVendors.map(v =>
            `<option value="${escapeForAttr(v.vendor)}">${escapeHtml(v.vendor)} (${escapeHtml(v.support_label || 'Beta')})</option>`
        ).join('');
        if (prev && Array.from(sel.options).some(o => o.value === prev)) {
            sel.value = prev;
        }
    });
}

function refreshWalkButtonState(olt) {
    const btn = document.getElementById('btnOltWalkSubmit');
    if (!btn || !olt) return;
    const isVerified = String(olt.support_tier || 'beta').toLowerCase() === 'verified';
    if (isVerified && !olt.walk_submitted) {
        btn.className = 'd-none';
        return;
    }
    if (olt.walk_submitted) {
        btn.className = isVerified
            ? 'd-none'
            : 'btn btn-outline-success btn-sm rounded-2 fw-semibold bg-white border shadow-sm d-inline-flex align-items-center gap-1.5';
        btn.innerHTML = '<i class="bi bi-check-circle-fill"></i><span>Walk Sent</span>';
        btn.title = 'Vendor profile SNMP walk has been submitted for this OLT';
    } else {
        btn.className = 'btn btn-outline-warning btn-sm rounded-2 fw-semibold bg-white border shadow-sm d-inline-flex align-items-center gap-1.5';
        btn.innerHTML = '<i class="bi bi-file-earmark-arrow-up"></i><span>Submit Vendor Walk</span>';
        btn.title = 'Optional: share a read-only MIB walk to verify full ONU & optical metrics for this Beta OLT';
    }
}

async function openSnmpWalkModal() {
    const q = currentOltId ? ('?id=' + encodeURIComponent(currentOltId)) : '';
    window.location.href = 'olt-tools.html' + q + '#walk';
}

function escapeForAttr(str) {
    return (str || '').replace(/'/g, "\\'").replace(/"/g, '&quot;');
}

function syncEditModalModeFields() {
    const mode = document.getElementById('editMonitoringMode')?.value || 'snmp_ro';
    const ver = document.getElementById('editSnmpVersion')?.value || 'v2c';
    const isIcmp = mode === 'icmp_only';
    const isRw = mode === 'snmp_rw' || mode === 'snmp_cli';
    const isCli = mode === 'snmp_cli';

    document.getElementById('editSnmpSection')?.classList.toggle('d-none', isIcmp);
    document.getElementById('editRoCommWrap')?.classList.toggle('d-none', ver === 'v3');
    document.getElementById('editV3Fields')?.classList.toggle('d-none', ver !== 'v3');
    document.getElementById('editRwFields')?.classList.toggle('d-none', !isRw);
    document.getElementById('editSshSection')?.classList.toggle('d-none', !isCli);

    const wpChk = document.getElementById('editWritePrivilege');
    if (wpChk && !wpChk.dataset.userTouched) {
        wpChk.checked = isRw;
    }
    const hint = document.getElementById('editModeHintBadge');
    if (hint) {
        hint.textContent = mode === 'icmp_only' ? 'Availability Only'
            : mode === 'snmp_ro' ? 'Read-Only Telemetry'
            : mode === 'snmp_rw' ? 'SNMP Write Enabled'
            : 'SNMP + SSH Provisioning';
    }
}

function openEditModal(targetId = null) {
    const idToUse = targetId || currentOltId;
    const olt = oltsList.find(o => String(o.id) === String(idToUse));
    if (!olt) return;

    document.getElementById('editId').value = olt.id;
    document.getElementById('editName').value = olt.name;
    document.getElementById('editIp').value = olt.ip_address;
    const editMgmtEl = document.getElementById('editMgmtPort');
    const rawP = (olt.management_port !== null && olt.management_port !== undefined) ? olt.management_port : olt.web_gui_port;
    if (editMgmtEl) editMgmtEl.value = (rawP !== null && rawP !== undefined && rawP != 80 && rawP != 443) ? rawP : '';
    document.getElementById('editSnmpPort').value = olt.snmp_port || 161;
    document.getElementById('editSnmpVersion').value = olt.snmp_version || 'v2c';
    document.getElementById('editSnmpCommunity').value = '';
    document.getElementById('editSnmpRwCommunity').value = '';
    document.getElementById('editSnmpRwCommunity').placeholder = olt.has_rw_community ? 'Stored (leave blank to keep)' : 'Enter RW community';
    document.getElementById('editSshPort').value = olt.ssh_port || 22;
    document.getElementById('editSshUsername').value = olt.ssh_username || 'admin';
    document.getElementById('editSshPassword').value = '';
    document.getElementById('editSshPassword').placeholder = olt.has_ssh_password ? 'Stored (leave blank to keep)' : 'Enter SSH password';
    document.getElementById('editLoc').value = olt.location || '';

    const modeEl = document.getElementById('editMonitoringMode');
    const wpChk = document.getElementById('editWritePrivilege');
    if (wpChk) {
        delete wpChk.dataset.userTouched;
        wpChk.checked = Boolean(olt.write_privilege_enabled);
        wpChk.onchange = () => { wpChk.dataset.userTouched = '1'; };
    }
    if (modeEl) {
        const monSum = getOltAccessSummary(olt);
        modeEl.value = olt.monitoring_mode || (monSum.isIcmpOnly ? 'icmp_only' : (monSum.canSshCli ? 'snmp_cli' : (monSum.canSnmpWrite ? 'snmp_rw' : 'snmp_ro')));
    }

    const dtEl = document.getElementById('editDeviceType');
    if (dtEl) dtEl.value = olt.device_type || 'gpon_olt';
    const vnEl = document.getElementById('editVendor');
    if (vnEl) {
        const targetVendor = olt.vendor || 'SyROtech';
        if (!Array.from(vnEl.options).some(opt => opt.value === targetVendor)) {
            const opt = document.createElement('option');
            opt.value = targetVendor;
            opt.textContent = `${targetVendor} (Custom)`;
            vnEl.appendChild(opt);
        }
        vnEl.value = targetVendor;
    }
    const resBox = document.getElementById('editOltTestResult');
    if (resBox) { resBox.className = 'd-none'; resBox.innerHTML = ''; }
    syncEditModalModeFields();

    const editModalEl = document.getElementById('editOLTModal');
    if (editModalEl && typeof bootstrap !== 'undefined') {
        bootstrap.Modal.getOrCreateInstance(editModalEl).show();
    }
}

async function testEditOltConnection() {
    const btn = document.getElementById('btnTestEditOlt');
    const resBox = document.getElementById('editOltTestResult');
    const id = document.getElementById('editId')?.value;
    const ipRaw = document.getElementById('editIp')?.value || '';
    const parsed = parseIpAndPort(ipRaw);
    const cleanIp = parsed.ip || ipRaw.trim();
    if (!isValidIpv4(cleanIp)) {
        Toast.error('Enter a valid IPv4 address before testing.');
        return;
    }
    const prev = btn ? btn.innerHTML : '';
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Testing...';
    }
    try {
        const payload = {
            device_id: id ? Number(id) : null,
            ip_address: cleanIp,
            monitoring_mode: document.getElementById('editMonitoringMode')?.value || 'snmp_ro',
            snmp_version: document.getElementById('editSnmpVersion')?.value || 'v2c',
            snmp_port: Number(document.getElementById('editSnmpPort')?.value || 161),
            snmp_community: document.getElementById('editSnmpCommunity')?.value.trim() || '',
            snmp_rw_community: document.getElementById('editSnmpRwCommunity')?.value.trim() || '',
            v3_username: document.getElementById('editV3User')?.value.trim() || '',
            v3_auth_password: document.getElementById('editV3AuthPass')?.value || '',
            v3_priv_password: document.getElementById('editV3PrivPass')?.value || '',
            ssh_port: Number(document.getElementById('editSshPort')?.value || 22),
            ssh_username: document.getElementById('editSshUsername')?.value.trim() || '',
            ssh_password: document.getElementById('editSshPassword')?.value || '',
            selected_vendor: document.getElementById('editVendor')?.value || ''
        };
        const res = await fetch('/api/network/preflight-probe', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${auth.token}` },
            body: JSON.stringify(payload)
        });
        const d = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(d.error || 'Connection test failed');
        const diag = d.diagnosis || {};
        const cls = diag.severity === 'success' ? 'alert-success' : (diag.severity === 'warning' ? 'alert-warning' : 'alert-danger');
        const extraBadges = [
            `<span class="badge ${d.icmp_online ? 'bg-success' : 'bg-danger'}">Ping: ${d.icmp_online ? `${d.icmp_latency_ms || 0} ms` : 'Fail'}</span>`,
            d.monitoring_mode !== 'icmp_only' ? `<span class="badge ${d.snmp_online ? 'bg-success' : 'bg-danger'}">SNMP: ${d.snmp_online ? 'OK' : 'Fail'}</span>` : '',
            d.rw_checked ? `<span class="badge ${d.rw_ok ? 'bg-success' : 'bg-warning text-dark'}">RW: ${d.rw_ok ? 'OK' : 'Fail'}</span>` : '',
            d.ssh_checked ? `<span class="badge ${d.ssh_ok ? 'bg-success' : 'bg-warning text-dark'}">SSH: ${d.ssh_ok ? 'OK' : 'Fail'}</span>` : ''
        ].filter(Boolean).join(' ');
        if (resBox) {
            resBox.className = `alert ${cls} py-2 px-3 small mb-0`;
            resBox.innerHTML = `<div class="d-flex justify-content-between align-items-center flex-wrap gap-2 mb-1"><strong>${escapeHtml(diag.title || 'Test Complete')}</strong><div class="d-flex gap-1">${extraBadges}</div></div><div>${escapeHtml(diag.explanation || '')}</div>`;
        }
    } catch (err) {
        if (resBox) {
            resBox.className = 'alert alert-danger py-2 px-3 small mb-0';
            resBox.textContent = err.message;
        }
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = prev;
        }
    }
}

function openEditModalFor(targetId) {
    openEditModal(targetId);
}

async function handleEditOLT(e) {
    e.preventDefault();
    const form = e.target;
    const id = form.id.value;
    const parsed = parseIpAndPort(form.ip_address.value);
    const cleanIp = parsed.ip || form.ip_address.value.trim();

    // Defect 483: Validate IPv4 address format before submission
    if (!isValidIpv4(cleanIp)) {
        Toast.error('Please enter a valid IPv4 address (e.g. 192.168.1.10)');
        const ipInput = document.getElementById('editIp');
        if (ipInput) ipInput.focus();
        return;
    }

    const rawMgmt = form.management_port && form.management_port.value ? form.management_port.value.trim() : '';
    const webPort = (rawMgmt && rawMgmt !== 'None' && rawMgmt !== '') ? parseInt(rawMgmt) : (parsed.port || null);
    const rawSnmp = form.snmp_port && form.snmp_port.value ? form.snmp_port.value.trim() : '';
    const snmpPort = rawSnmp ? parseInt(rawSnmp) : 161;
    const monMode = form.monitoring_mode ? form.monitoring_mode.value : 'snmp_ro';
    const payload = {
        name: form.name.value.trim(),
        ip_address: cleanIp,
        management_port: webPort,
        snmp_port: snmpPort,
        snmp_version: form.snmp_version.value,
        location: form.location.value.trim(),
        device_type: form.device_type ? form.device_type.value : 'gpon_olt',
        monitoring_mode: monMode,
        write_privilege_enabled: monMode === 'icmp_only' ? false : (monMode === 'snmp_ro' ? false : Boolean(document.getElementById('editWritePrivilege')?.checked))
    };
    if (form.vendor !== undefined) {
        payload.vendor = form.vendor.value;
    }
    const comm = form.snmp_community.value.trim();
    if (comm) payload.snmp_community = comm;
    const rwComm = document.getElementById('editSnmpRwCommunity')?.value.trim();
    if (rwComm) payload.snmp_rw_community = rwComm;
    if (form.snmp_version.value === 'v3') {
        const v3u = document.getElementById('editV3User')?.value.trim();
        const v3a = document.getElementById('editV3AuthPass')?.value;
        const v3p = document.getElementById('editV3PrivPass')?.value;
        if (v3u) payload.v3_username = v3u;
        if (v3a) payload.v3_auth_password = v3a;
        if (v3p) payload.v3_priv_password = v3p;
    }
    if (monMode === 'snmp_cli') {
        const sshP = document.getElementById('editSshPort')?.value;
        const sshU = document.getElementById('editSshUsername')?.value.trim();
        const sshW = document.getElementById('editSshPassword')?.value;
        if (sshP) payload.ssh_port = parseInt(sshP, 10);
        if (sshU) payload.ssh_username = sshU;
        if (sshW) payload.ssh_password = sshW;
    }

    try {
        const res = await fetch(`/api/network/olts/${id}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${auth.token}` },
            body: JSON.stringify(payload)
        });
        let data = {};
        try {
            data = await res.json();
        } catch (_) {
            data = { error: `Server error (${res.status} ${res.statusText || 'Internal Server Error'})` };
        }

        if (res.ok) {
            Toast.success('OLT updated successfully');
            const idx = oltsList.findIndex(o => String(o.id) === String(id));
            if (idx >= 0 && data && data.id) {
                oltsList[idx] = { ...oltsList[idx], ...data };
            }
            const editModalEl = document.getElementById('editOLTModal');
            if (editModalEl) dismissModalSafely(editModalEl);
            if (String(currentOltId) === String(id) && document.getElementById('oltDetailView')?.style.display !== 'none') {
                await refreshCurrentOLT();
            } else {
                renderFleetView(oltsList);
            }
        } else {
            Toast.error(data.error || 'Failed to update OLT');
        }
    } catch (err) {
        console.error(err);
        Toast.error('Network request failed');
    }
}

let pendingDeleteOltId = null;

function confirmDeleteOlt(oltId, oltName, event) {
    if (event) event.stopPropagation();
    pendingDeleteOltId = oltId;
    const olt = oltsList.find(o => String(o.id) === String(oltId));

    const nameEl = document.getElementById('deleteOltName');
    const ipEl = document.getElementById('deleteOltIp');
    if (nameEl) nameEl.textContent = oltName || (olt ? olt.name : `OLT #${oltId}`);
    if (ipEl) ipEl.textContent = olt ? olt.ip_address : 'N/A';

    const modalEl = document.getElementById('deleteOLTModal');
    if (modalEl) {
        bootstrap.Modal.getOrCreateInstance(modalEl).show();
    }
}

function deleteActiveOLT() {
    if (!currentOltId) return;
    const olt = oltsList.find(o => String(o.id) === String(currentOltId));
    confirmDeleteOlt(currentOltId, olt ? olt.name : `OLT #${currentOltId}`);
}

function deleteFromEditModal() {
    const editId = document.getElementById('editId')?.value;
    if (!editId) return;
    const olt = oltsList.find(o => String(o.id) === String(editId));
    const editModalEl = document.getElementById('editOLTModal');
    if (editModalEl) dismissModalSafely(editModalEl);
    confirmDeleteOlt(editId, olt ? olt.name : `OLT #${editId}`);
}

async function executeDeleteOlt() {
    if (!pendingDeleteOltId) return;
    const btn = document.getElementById('btnConfirmDeleteOlt');
    const originalHtml = btn ? btn.innerHTML : '';
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Deleting OLT...';
    }

    try {
        const res = await fetch(`/api/network/olts/${pendingDeleteOltId}`, {
            method: 'DELETE',
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        const data = await res.json();
        if (res.ok) {
            Toast.success(data.message || 'OLT chassis deleted successfully!');
            const modalEl = document.getElementById('deleteOLTModal');
            if (modalEl) dismissModalSafely(modalEl);

            // If the currently inspected OLT was deleted, return to fleet catalog
            if (String(currentOltId) === String(pendingDeleteOltId)) {
                currentOltId = null;
                showOltFleetView();
            }
            const nameEl = document.getElementById('deleteOltName');
            const ipEl = document.getElementById('deleteOltIp');
            if (nameEl) nameEl.textContent = '-';
            if (ipEl) ipEl.textContent = '-';
            document.getElementById('editOLTForm')?.reset();
            await loadDevicesDropdown();
        } else {
            Toast.error(data.error || 'Failed to delete OLT');
        }
    } catch (e) {
        console.error('Delete OLT error:', e);
        Toast.error('Network error while deleting OLT');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = originalHtml;
        }
        pendingDeleteOltId = null;
    }
}

async function ackAlarmItem(alarmId) {
    try {
        const res = await fetch(`/api/network/alarms/${alarmId}/ack`, {
            method: 'POST',
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (res.ok) {
            Toast.success('Alarm acknowledged');
            loadAlarms();
        }
    } catch (e) { console.error(e); }
}

// =====================================================================
// PON SFP TRANSCEIVER OPTICS (DDM) & PORT PERFORMANCE HUD
// =====================================================================
let currentSfpsData = null;

function _formatBytes(bytes) {
    if (!bytes || bytes <= 0) return '0 B';
    const k = 1024;
    const sizes = ['B', 'KB', 'MB', 'GB', 'TB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i];
}

function setOpticsScope(scope, btnElement) {
    document.querySelectorAll('.optics-scope-btn').forEach(b => b.classList.remove('active'));
    if (btnElement) btnElement.classList.add('active');

    const cardPonSfp = document.getElementById('card-pon-sfp-ddm');
    const cardPonPerf = document.getElementById('card-pon-port-perf');
    const cardUplinkSfp = document.getElementById('card-uplink-sfp-ddm');
    const cardUplinkPerf = document.getElementById('card-uplink-port-perf');

    if (scope === 'all') {
        if (cardPonSfp) cardPonSfp.style.display = '';
        if (cardPonPerf) cardPonPerf.style.display = '';
        if (cardUplinkSfp) cardUplinkSfp.style.display = '';
        if (cardUplinkPerf) cardUplinkPerf.style.display = '';
    } else if (scope === 'pon') {
        if (cardPonSfp) cardPonSfp.style.display = '';
        if (cardPonPerf) cardPonPerf.style.display = '';
        if (cardUplinkSfp) cardUplinkSfp.style.display = 'none';
        if (cardUplinkPerf) cardUplinkPerf.style.display = 'none';
    } else if (scope === 'uplink') {
        if (cardPonSfp) cardPonSfp.style.display = 'none';
        if (cardPonPerf) cardPonPerf.style.display = 'none';
        if (cardUplinkSfp) cardUplinkSfp.style.display = '';
        if (cardUplinkPerf) cardUplinkPerf.style.display = '';
    }
}

function filterTableRows(inputElem, tbodyId) {
    const filter = (inputElem && inputElem.value ? inputElem.value : '').toLowerCase().trim();
    const tbody = document.getElementById(tbodyId);
    if (!tbody) return;
    const rows = tbody.getElementsByTagName('tr');
    for (let i = 0; i < rows.length; i++) {
        const row = rows[i];
        if (row.cells.length <= 1) continue;
        const text = row.textContent.toLowerCase();
        row.style.display = text.includes(filter) ? '' : 'none';
    }
}

function filterAllOpticsTables(query) {
    const q = (query || '').toLowerCase().trim();
    ['sfpTransceiverTbody', 'ponPortPerfTbody', 'uplinkSfpTransceiverTbody', 'uplinkPortPerfTbody'].forEach(tbodyId => {
        const tbody = document.getElementById(tbodyId);
        if (!tbody) return;
        const rows = tbody.getElementsByTagName('tr');
        for (let i = 0; i < rows.length; i++) {
            const row = rows[i];
            if (row.cells.length <= 1) continue;
            row.style.display = row.textContent.toLowerCase().includes(q) ? '' : 'none';
        }
    });
}

async function loadSfpsTab(forceRefresh = false) {
    if (!currentOltId) return;

    if (currentSfpsData && !forceRefresh) {
        return;
    }

    const tbodySfp = document.getElementById('sfpTransceiverTbody');
    const tbodyPerf = document.getElementById('ponPortPerfTbody');
    const tbodyUplinkSfp = document.getElementById('uplinkSfpTransceiverTbody');
    const tbodyUplinkPerf = document.getElementById('uplinkPortPerfTbody');
    const refreshIcon = document.getElementById('iconRefreshOptics');

    if (refreshIcon) refreshIcon.classList.add('spin-poll');

    if (tbodySfp) {
        tbodySfp.innerHTML = `
            <tr>
                <td colspan="10" class="text-center py-4 text-muted font-monospace">
                    <div class="d-inline-flex align-items-center gap-2">
                        <div class="spinner-border spinner-border-sm text-primary" role="status"></div>
                        <span>Interrogating PON SFP optical transceiver DDM diagnostics from hardware...</span>
                    </div>
                </td>
            </tr>
        `;
    }
    if (tbodyPerf) {
        tbodyPerf.innerHTML = `
            <tr>
                <td colspan="8" class="text-center py-4 text-muted font-monospace">
                    <div class="d-inline-flex align-items-center gap-2">
                        <div class="spinner-border spinner-border-sm text-primary" role="status"></div>
                        <span>Interrogating PON port link throughput & frame drop counters...</span>
                    </div>
                </td>
            </tr>
        `;
    }
    if (tbodyUplinkSfp) {
        tbodyUplinkSfp.innerHTML = `
            <tr>
                <td colspan="10" class="text-center py-4 text-muted font-monospace">
                    <div class="d-inline-flex align-items-center gap-2">
                        <div class="spinner-border spinner-border-sm text-primary" role="status"></div>
                        <span>Interrogating Uplink SFP+ optical transceiver telemetry...</span>
                    </div>
                </td>
            </tr>
        `;
    }
    if (tbodyUplinkPerf) {
        tbodyUplinkPerf.innerHTML = `
            <tr>
                <td colspan="7" class="text-center py-4 text-muted font-monospace">
                    <div class="d-inline-flex align-items-center gap-2">
                        <div class="spinner-border spinner-border-sm text-primary" role="status"></div>
                        <span>Interrogating Uplink port traffic throughput & CRC error telemetry...</span>
                    </div>
                </td>
            </tr>
        `;
    }

    try {
        const res = await fetch(`/api/network/olts/${currentOltId}/sfp-transceivers`, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (!res.ok) {
            throw new Error(`Server returned HTTP ${res.status}`);
        }
        const json = await res.json();
        if (json.status !== 'SUCCESS') {
            throw new Error(json.message || 'Failed to fetch SFP diagnostics');
        }

        currentSfpsData = json;
        renderSfpTransceiverTable(json.sfp_transceivers || []);
        renderPonPortPerfTable(json.pon_performance || []);
        try {
            if (window.OrbiOltCharts) {
                window.OrbiOltCharts.setTokenProvider(() => auth && auth.token);
                window.OrbiOltCharts.loadPonPerfCharts(currentOltId);
            }
        } catch (errPonCharts) { console.warn('PON perf chart loader skipped:', errPonCharts); }
        renderUplinkSfpTable(json.uplink_sfps || []);
        renderUplinkPortPerfTable(json.uplink_performance || []);

        const hudSfp = document.getElementById('hudSfpCount');
        if (hudSfp) hudSfp.textContent = (json.sfp_transceivers || []).length;
        const hudUplink = document.getElementById('hudUplinkCount');
        if (hudUplink) hudUplink.textContent = (json.uplink_sfps || []).length;

        if (forceRefresh && typeof Toast !== 'undefined' && Toast.success) {
            Toast.success('SFP optical DDM & uplink performance refreshed');
        }
    } catch (err) {
        console.error('[SFP Diagnostics Error]', err);
        if (tbodySfp) {
            tbodySfp.innerHTML = `
                <tr>
                    <td colspan="10" class="text-center py-4 text-danger">
                        <i class="bi bi-exclamation-triangle fs-4 d-block mb-2"></i>
                        <div class="fw-semibold mb-1">Unable to load SFP transceiver optical diagnostics</div>
                        <div class="small text-muted mb-3 font-monospace">${escapeHtml(err.message || 'Error communicating with OLT hardware')}</div>
                        <button class="btn btn-sm btn-outline-danger" onclick="loadSfpsTab(true)">
                            <i class="bi bi-arrow-clockwise me-1"></i>Retry Loading Optics
                        </button>
                    </td>
                </tr>
            `;
        }
        if (tbodyPerf) {
            tbodyPerf.innerHTML = `
                <tr>
                    <td colspan="8" class="text-center py-4 text-danger">
                        <i class="bi bi-exclamation-triangle fs-4 d-block mb-2"></i>
                        <div class="fw-semibold mb-1">Unable to load PON port performance statistics</div>
                        <div class="small text-muted mb-3 font-monospace">${escapeHtml(err.message || 'Error communicating with OLT hardware')}</div>
                        <button class="btn btn-sm btn-outline-danger" onclick="loadSfpsTab(true)">
                            <i class="bi bi-arrow-clockwise me-1"></i>Retry Loading Performance
                        </button>
                    </td>
                </tr>
            `;
        }
        if (tbodyUplinkSfp) {
            tbodyUplinkSfp.innerHTML = `
                <tr>
                    <td colspan="10" class="text-center py-4 text-muted font-monospace">
                        <div class="small text-muted">Uplink SFP+ diagnostics not responsive or unpopulated.</div>
                    </td>
                </tr>
            `;
        }
        if (tbodyUplinkPerf) {
            tbodyUplinkPerf.innerHTML = `
                <tr>
                    <td colspan="7" class="text-center py-4 text-muted font-monospace">
                        <div class="small text-muted">Uplink performance statistics not responsive.</div>
                    </td>
                </tr>
            `;
        }
    } finally {
        if (refreshIcon) refreshIcon.classList.remove('spin-poll');
    }
}

// Defect 490: SFP Transceiver Table clickable column sorting
let sfpSortColumn = 'port';
let sfpSortAsc = true;

function sortSfpTable(column) {
    if (!currentSfpsData || !currentSfpsData.sfp_transceivers) return;
    if (sfpSortColumn === column) {
        sfpSortAsc = !sfpSortAsc;
    } else {
        sfpSortColumn = column;
        sfpSortAsc = true;
    }

    // Update sort icons in table header
    ['port', 'vendor', 'tx_power', 'temperature', 'voltage', 'bias', 'active_onus'].forEach(col => {
        const icon = document.getElementById(`sort-icon-${col}`);
        if (icon) {
            if (col === column) {
                icon.className = sfpSortAsc ? 'bi bi-caret-up-fill text-primary ms-1' : 'bi bi-caret-down-fill text-primary ms-1';
            } else {
                icon.className = 'bi bi-chevron-expand small text-muted opacity-50 ms-1';
            }
        }
    });

    const sorted = [...currentSfpsData.sfp_transceivers].sort((a, b) => {
        let valA = a[column];
        let valB = b[column];

        if (column === 'port') {
            valA = a.pon_index ?? a.port_id ?? a.name ?? 0;
            valB = b.pon_index ?? b.port_id ?? b.name ?? 0;
        } else if (column === 'vendor') {
            valA = (a.vendor_name || a.vendor || '').toLowerCase();
            valB = (b.vendor_name || b.vendor || '').toLowerCase();
        } else if (column === 'tx_power') {
            valA = parseFloat(a.tx_power_dbm ?? a.tx_power ?? -999);
            valB = parseFloat(b.tx_power_dbm ?? b.tx_power ?? -999);
        } else if (column === 'temperature') {
            valA = parseFloat(a.temperature_c ?? a.temperature ?? -999);
            valB = parseFloat(b.temperature_c ?? b.temperature ?? -999);
        } else if (column === 'voltage') {
            valA = parseFloat(a.voltage_v ?? a.voltage ?? -999);
            valB = parseFloat(b.voltage_v ?? b.voltage ?? -999);
        } else if (column === 'bias') {
            valA = parseFloat(a.bias_current_ma ?? a.bias_current ?? -999);
            valB = parseFloat(b.bias_current_ma ?? b.bias_current ?? -999);
        } else if (column === 'active_onus') {
            valA = parseInt(a.active_onus ?? 0, 10);
            valB = parseInt(b.active_onus ?? 0, 10);
        }

        if (valA < valB) return sfpSortAsc ? -1 : 1;
        if (valA > valB) return sfpSortAsc ? 1 : -1;
        return 0;
    });

    renderSfpTransceiverTable(sorted);
}

function renderSfpTransceiverTable(sfps) {
    const badge = document.getElementById('sfpTableCountBadge');
    if (badge) badge.textContent = `${sfps.length} SFPs`;
    const hudSfp = document.getElementById('hudSfpCount');
    if (hudSfp) hudSfp.textContent = sfps.length;

    const tbody = document.getElementById('sfpTransceiverTbody');
    if (!tbody) return;

    if (!sfps.length) {
        tbody.innerHTML = '<tr><td colspan="10" class="text-center py-4 text-muted font-monospace">No SFP optical transceiver DDM records returned from OLT.</td></tr>';
        return;
    }

    const isEpon = (currentSfpsData && currentSfpsData.is_epon) ||
        (sfps.some(s => s.name && s.name.toUpperCase().startsWith('EPON'))) ||
        (typeof currentOltId !== 'undefined' && oltsList && oltsList.some(o => o.id == currentOltId && (o.device_type === 'epon_olt' || (o.name && o.name.toUpperCase().includes('EPON')))));

    tbody.innerHTML = sfps.map(s => {
        const portDisplay = s.name || (s.pon_index !== undefined ? `${isEpon ? 'EPON0/' : 'GPON0/'}${s.pon_index}` : (s.port_id !== undefined ? `PON ${s.port_id}` : (s.pon_port || s.port_index || '-')));

        // Tx Power styling
        const txDbmNum = (s.tx_power_dbm !== null && s.tx_power_dbm !== undefined) ? parseFloat(s.tx_power_dbm) : (s.tx_power ? parseFloat(s.tx_power) : null);
        let txBadge = '<span class="badge bg-light text-muted border font-mono-num">-</span>';
        if (txDbmNum !== null && !isNaN(txDbmNum)) {
            let txColorClass = 'text-success border-success-subtle bg-success-subtle';
            if (txDbmNum < 1.5 && txDbmNum >= 0) {
                txColorClass = 'text-warning border-warning-subtle bg-warning-subtle';
            } else if (txDbmNum < 0) {
                txColorClass = 'text-danger border-danger-subtle bg-danger-subtle';
            }
            txBadge = `<span class="badge ${txColorClass} border font-mono-num fw-bold">${txDbmNum.toFixed(2)} dBm</span>`;
        }

        // Temp styling
        const tempNum = (s.temperature_c !== null && s.temperature_c !== undefined) ? parseFloat(s.temperature_c) : (s.temperature ? parseFloat(s.temperature) : null);
        let tempBadge = '<span class="text-muted font-mono-num">-</span>';
        if (tempNum !== null && !isNaN(tempNum)) {
            let tempClass = 'text-success';
            if (tempNum >= 65) {
                tempClass = 'text-danger fw-bold';
            } else if (tempNum >= 55) {
                tempClass = 'text-warning fw-semibold';
            }
            tempBadge = `<span class="font-mono-num ${tempClass}">${tempNum.toFixed(1)}Â°C</span>`;
        }

        // Voltage & Bias styling
        const voltVal = (s.voltage_v !== null && s.voltage_v !== undefined) ? `${parseFloat(s.voltage_v).toFixed(2)} V` : (s.voltage ? `${s.voltage} V` : '-');
        const biasVal = (s.bias_current_ma !== null && s.bias_current_ma !== undefined) ? `${parseFloat(s.bias_current_ma).toFixed(1)} mA` : (s.bias_current ? `${s.bias_current} mA` : '-');

        // Active ONUs
        const activeCount = s.active_onus !== undefined ? s.active_onus : '-';
        const activeBadge = activeCount !== '-' ? `<span class="badge bg-primary-subtle text-primary border border-primary-subtle font-mono-num fw-bold px-2 py-1">${activeCount}</span>` : '<span class="text-muted font-mono-num">-</span>';

        const vendorDisplay = s.vendor_name || s.vendor || (isEpon ? 'SyROtech SFP PX20+' : 'SyROtech GPON SFP C++');
        const partDisplay = s.part_number || s.model || '-';
        const snDisplay = s.serial_number || s.sn || '-';

        return `
            <tr>
                <td>
                    <span class="badge bg-light text-dark border font-mono-num fw-bold px-2 py-1">${escapeHtml(String(portDisplay))}</span>
                </td>
                <td class="fw-semibold text-dark">${escapeHtml(vendorDisplay)}</td>
                <td class="font-mono-num text-muted small">${escapeHtml(partDisplay)}</td>
                <td><span class="badge bg-light text-dark border font-mono-num fw-bold">${escapeHtml(snDisplay)}</span></td>
                <td><span class="badge bg-light text-secondary border font-mono-num">${escapeHtml(s.wavelength || '1490nm')}</span></td>
                <td>${txBadge}</td>
                <td>${tempBadge}</td>
                <td class="font-mono-num text-secondary">${escapeHtml(voltVal)}</td>
                <td class="font-mono-num text-secondary">${escapeHtml(biasVal)}</td>
                <td class="text-end">${activeBadge}</td>
            </tr>
        `;
    }).join('');
}

function renderPonPortPerfTable(perfs) {
    const badge = document.getElementById('ponperfTableCountBadge');
    if (badge) badge.textContent = `${perfs.length} Ports`;

    const tbody = document.getElementById('ponPortPerfTbody');
    if (!tbody) return;

    if (!perfs.length) {
        tbody.innerHTML = '<tr><td colspan="8" class="text-center py-4 text-muted font-monospace"><i class="bi bi-inbox me-2 opacity-50"></i>No PON performance statistics returned from OLT.</td></tr>';
        return;
    }

    const isEpon = (currentSfpsData && currentSfpsData.is_epon) ||
        (perfs.some(p => p.name && p.name.toUpperCase().startsWith('EPON'))) ||
        (typeof currentOltId !== 'undefined' && oltsList && oltsList.some(o => o.id == currentOltId && (o.device_type === 'epon_olt' || (o.name && o.name.toUpperCase().includes('EPON')))));

    tbody.innerHTML = perfs.map(p => {
        const idx = p.pon_index !== undefined ? p.pon_index : (p.ponPerfIndex || p._index || '-');
        const portDisplay = p.name || `${isEpon ? 'EPON0/' : 'GPON0/'}${idx}`;
        const speedDisplay = p.link_speed || p.ponPerfSpeed || (isEpon ? '1.25G/1.25G' : '2.5G/1.25G');

        const txOct = Number(p.tx_octets || p.ponPerfTxOctets || 0);
        const rxOct = Number(p.rx_octets || p.ponPerfRxOctets || 0);
        const txDrops = Number(p.tx_drops || p.ponPerfTxDrop || 0);
        const rxDrops = Number(p.rx_drops || p.ponPerfRxDrop || 0);

        const dropBadgeTx = txDrops > 0 ?
            `<span class="badge bg-danger-subtle text-danger border border-danger-subtle font-mono-num fw-bold">${txDrops.toLocaleString()}</span>` :
            `<span class="badge bg-light text-muted border font-mono-num">0</span>`;
        const dropBadgeRx = rxDrops > 0 ?
            `<span class="badge bg-danger-subtle text-danger border border-danger-subtle font-mono-num fw-bold">${rxDrops.toLocaleString()}</span>` :
            `<span class="badge bg-light text-muted border font-mono-num">0</span>`;

        const txPkts = Number(p.tx_packets || p.ponPerfTxPkts || 0);
        const rxPkts = Number(p.rx_packets || p.ponPerfRxPkts || 0);

        return `
            <tr>
                <td>
                    <span class="badge bg-light text-dark border font-mono-num fw-bold px-2 py-1">${escapeHtml(String(portDisplay))}</span>
                </td>
                <td><span class="badge bg-light text-dark border font-mono-num">${escapeHtml(speedDisplay)}</span></td>
                <td>
                    <div class="font-mono-num fw-bold text-primary">${_formatBytes(txOct)}</div>
                    <div class="text-muted font-mono-num" style="font-size: 0.65rem;" title="Raw Octets">${txOct.toLocaleString()} B</div>
                </td>
                <td>
                    <div class="font-mono-num fw-bold text-success">${_formatBytes(rxOct)}</div>
                    <div class="text-muted font-mono-num" style="font-size: 0.65rem;" title="Raw Octets">${rxOct.toLocaleString()} B</div>
                </td>
                <td class="font-mono-num text-muted small">${txPkts.toLocaleString()}</td>
                <td class="font-mono-num text-muted small">${rxPkts.toLocaleString()}</td>
                <td>${dropBadgeTx}</td>
                <td>${dropBadgeRx}</td>
            </tr>
        `;
    }).join('');
}

// =====================================================================
// UPLINK SFP+ TRANSCEIVER OPTICS (DDM) & PERFORMANCE
// =====================================================================
function renderUplinkSfpTable(uplinkSfps) {
    const badge = document.getElementById('uplinkSfpTableCountBadge');
    if (badge) badge.textContent = `${uplinkSfps.length} SFP+`;
    const hudUplink = document.getElementById('hudUplinkCount');
    if (hudUplink) hudUplink.textContent = uplinkSfps.length;

    const tbody = document.getElementById('uplinkSfpTransceiverTbody');
    if (!tbody) return;

    if (!uplinkSfps.length) {
        tbody.innerHTML = '<tr><td colspan="10" class="text-center py-4 text-muted font-monospace"><i class="bi bi-inbox me-2 opacity-50"></i>No Uplink SFP+ transceiver records found or transceiver unpopulated.</td></tr>';
        return;
    }

    tbody.innerHTML = uplinkSfps.map(s => {
        const portDisplay = s.name || `Uplink ${s.port_index || 1}`;
        const vendorDisplay = s.vendor || 'SyROtech SFP+ 10G';
        const snDisplay = s.serial_number || '-';
        const wavelenDisplay = s.wavelength || '1310nm';
        const txPow = (s.tx_power_dbm !== null && s.tx_power_dbm !== undefined) ? `${s.tx_power_dbm} dBm` : '-';
        const rxPow = (s.rx_power_dbm !== null && s.rx_power_dbm !== undefined) ? s.rx_power_dbm : null;
        const temp = (s.temperature_c !== null && s.temperature_c !== undefined) ? `${s.temperature_c}Â°C` : '-';
        const volt = (s.voltage_v !== null && s.voltage_v !== undefined) ? `${s.voltage_v} V` : '-';
        const bias = (s.bias_current_ma !== null && s.bias_current_ma !== undefined) ? `${s.bias_current_ma} mA` : '-';

        let rxBadge = '<span class="badge bg-light text-muted border font-mono-num">-</span>';
        let trunkStatus = '<span class="status-pill status-pill-neutral"><span class="status-dot"></span>No Link</span>';

        if (rxPow !== null) {
            let rxColor = 'success';
            let pillCls = 'online';
            let statusText = 'Optimal';
            if (rxPow < -20.0) {
                rxColor = 'danger';
                pillCls = 'offline';
                statusText = 'Degraded';
            } else if (rxPow < -15.0) {
                rxColor = 'warning';
                pillCls = 'warning';
                statusText = 'Marginal';
            }
            rxBadge = `<span class="badge bg-${rxColor}-subtle text-${rxColor} border border-${rxColor}-subtle font-mono-num fw-bold">${rxPow} dBm</span>`;
            trunkStatus = `<span class="status-pill status-pill-${pillCls}"><span class="status-dot"></span>${statusText}</span>`;
        }

        return `
            <tr>
                <td>
                    <span class="badge bg-light text-primary border font-mono-num fw-bold px-2 py-1">${escapeHtml(String(portDisplay))}</span>
                </td>
                <td class="fw-semibold text-dark">${escapeHtml(vendorDisplay)}</td>
                <td class="font-mono-num fw-bold text-dark">${escapeHtml(snDisplay)}</td>
                <td><span class="badge bg-light text-dark border font-mono-num">${escapeHtml(wavelenDisplay)}</span></td>
                <td><span class="badge bg-success-subtle text-success border border-success-subtle font-mono-num fw-bold">${escapeHtml(String(txPow))}</span></td>
                <td>${rxBadge}</td>
                <td class="font-mono-num">${escapeHtml(String(temp))}</td>
                <td class="font-mono-num text-muted">${escapeHtml(String(volt))}</td>
                <td class="font-mono-num text-muted">${escapeHtml(String(bias))}</td>
                <td>${trunkStatus}</td>
            </tr>
        `;
    }).join('');
}

function renderUplinkPortPerfTable(perfs) {
    const badge = document.getElementById('uplinkPerfTableCountBadge');
    if (badge) badge.textContent = `${perfs.length} Uplinks`;

    const tbody = document.getElementById('uplinkPortPerfTbody');
    if (!tbody) return;

    if (!perfs.length) {
        tbody.innerHTML = '<tr><td colspan="7" class="text-center py-4 text-muted font-monospace"><i class="bi bi-inbox me-2 opacity-50"></i>No Uplink performance statistics returned from hardware.</td></tr>';
        return;
    }

    tbody.innerHTML = perfs.map(p => {
        const portDisplay = p.name || `Uplink ${p.port_index || 1}`;
        const downBytes = _formatBytes(p.down_bytes || 0);
        const upBytes = _formatBytes(p.up_bytes || 0);
        const crc = Number(p.crc_errors || 0);
        const drops = Number(p.dropped_packets || 0);
        const collisions = Number(p.collisions || 0);

        let crcBadge = `<span class="badge bg-light text-muted border font-mono-num">0 CRC</span>`;
        let integrityBadge = `<span class="status-pill status-pill-online"><span class="status-dot"></span>Clean</span>`;

        if (crc > 0) {
            crcBadge = `<span class="badge bg-danger text-white font-mono-num fw-bold">${crc.toLocaleString()} CRC</span>`;
            integrityBadge = `<span class="status-pill status-pill-offline"><span class="status-dot"></span>CRC Errors</span>`;
        } else if (drops > 0) {
            integrityBadge = `<span class="status-pill status-pill-warning"><span class="status-dot"></span>Drops</span>`;
        }

        const dropClass = drops > 0 ? 'text-danger fw-bold' : 'text-muted';
        const colClass = collisions > 0 ? 'text-warning fw-bold' : 'text-muted';

        return `
            <tr>
                <td>
                    <span class="badge bg-light text-primary border font-mono-num fw-bold px-2 py-1">${escapeHtml(String(portDisplay))}</span>
                </td>
                <td class="font-mono-num text-success fw-semibold">${downBytes}</td>
                <td class="font-mono-num text-primary fw-semibold">${upBytes}</td>
                <td>${crcBadge}</td>
                <td class="font-mono-num ${dropClass}">${drops.toLocaleString()}</td>
                <td class="font-mono-num ${colClass}">${collisions.toLocaleString()}</td>
                <td>${integrityBadge}</td>
            </tr>
        `;
    }).join('');
}

// =====================================================================
// UNREGISTERED / AUTO-FIND ONUS (PENDING PROVISIONING QUEUE)
// =====================================================================
let currentAutoFindList = [];

async function loadAutoFindOnus(forceRefresh = false) {
    if (!currentOltId) return;
    const tbody = document.getElementById('autoFindTbody');
    const badge = document.getElementById('autoFindCountBadge');
    const pillBadge = document.getElementById('autoFindPendingCountBadge');

    if (tbody && currentOnuMacMode === 'autofind') {
        tbody.innerHTML = `
            <tr>
                <td colspan="6" class="text-center py-4 text-muted">
                    <div class="spinner-border spinner-border-sm text-warning me-2" role="status"></div>
                    Scanning physical PON ports for unprovisioned / auto-find ONUs...
                </td>
            </tr>
        `;
    }

    try {
        const res = await fetch(`/api/network/olts/${currentOltId}/autofind-onus`, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        currentAutoFindList = data.autofind_onus || [];

        if (badge) badge.textContent = `${currentAutoFindList.length} Devices`;
        if (pillBadge) {
            if (currentAutoFindList.length > 0) {
                pillBadge.textContent = String(currentAutoFindList.length);
                pillBadge.style.display = 'inline-block';
            } else {
                pillBadge.style.display = 'none';
            }
        }

        if (tbody) {
            renderAutoFindTable(currentAutoFindList);
        }
        if (forceRefresh && typeof Toast !== 'undefined' && Toast.success) {
            Toast.success(`Auto-Find scan completed: ${currentAutoFindList.length} device(s) found`);
        }
    } catch (err) {
        console.warn('[AutoFind Error]', err);
        if (tbody && currentOnuMacMode === 'autofind') {
            tbody.innerHTML = `
                <tr>
                    <td colspan="6" class="text-center py-4 text-danger">
                        <i class="bi bi-exclamation-triangle fs-4 d-block mb-2"></i>
                        <div class="fw-semibold mb-1">Failed to query auto-find ONUs from OLT</div>
                        <div class="small text-muted mb-2">${escapeHtml(err.message || 'Error communicating with OLT')}</div>
                        <button class="btn btn-sm btn-outline-danger" onclick="loadAutoFindOnus(true)">
                            <i class="bi bi-arrow-clockwise me-1"></i>Retry Scan
                        </button>
                    </td>
                </tr>
            `;
        }
    }
}

function renderAutoFindTable(onus) {
    const tbody = document.getElementById('autoFindTbody');
    if (!tbody) return;

    if (!onus.length) {
        tbody.innerHTML = `
            <tr>
                <td colspan="6" class="text-center py-4 text-muted">
                    <i class="bi bi-check-circle text-success fs-3 d-block mb-1"></i>
                    All connected ONUs are currently authorized and registered. No unprovisioned devices in auto-find cache.
                </td>
            </tr>
        `;
        return;
    }

    tbody.innerHTML = onus.map(item => {
        const portName = item.pon_name || `PON0/${item.pon_port_num || 1}`;
        const sn = item.serial_number || item.mac_address || '-';
        const loid = item.loid || '-';
        const model = item.model || 'ONU Terminal';

        return `
            <tr>
                <td><span class="badge bg-light text-primary border font-mono-num fw-bold">${escapeHtml(portName)}</span></td>
                <td><span class="font-mono-num fw-bold text-dark">${escapeHtml(sn)}</span></td>
                <td><span class="font-mono-num text-muted small">${escapeHtml(loid)}</span></td>
                <td class="text-dark">${escapeHtml(model)}</td>
                <td><span class="status-pill status-pill-warning"><span class="status-dot"></span>Pending</span></td>
                <td class="text-end">
                    <button class="btn btn-xs btn-outline-secondary me-1" onclick="copyTextToClipboard('${escapeHtml(sn)}')">
                        <i class="bi bi-clipboard me-1"></i>Copy SN
                    </button>
                    <button class="btn btn-xs btn-primary" onclick="initiateOnboardAutoFind('${escapeHtml(sn)}', '${escapeHtml(portName)}')">
                        <i class="bi bi-plus-circle me-1"></i>Provision
                    </button>
                </td>
            </tr>
        `;
    }).join('');
}

function copyTextToClipboard(text) {
    if (!text || text === '-') return;
    navigator.clipboard.writeText(text).then(() => {
        if (typeof Toast !== 'undefined' && Toast.info) {
            Toast.info(`Copied to clipboard: ${text}`);
        }
    }).catch(() => { });
}

function initiateOnboardAutoFind(sn, portName) {
    const found = (currentAutoFindList || []).find(x => (x.serial_number === sn || x.mac_address === sn));
    const ponNum = found ? (found.pon_id || found.pon_index || found.pon_port_num) : null;
    const onuIndex = found ? (found.onu_id || found.onu_index) : null;
    openAutoFindAuthorizeModal(sn, portName, ponNum, onuIndex);
}

function openAutoFindAuthorizeModal(sn, portName, ponNum, onuIndex) {
    const portDisplay = document.getElementById('authOnuPortDisplay');
    const ponIdxInput = document.getElementById('authOnuPonIndex');
    const indexInput = document.getElementById('authOnuIndex');
    const serialInput = document.getElementById('authOnuSerial');

    let resolvedPon = ponNum;
    if (!resolvedPon && portName) {
        const match = portName.match(/(\d+)/);
        if (match) resolvedPon = parseInt(match[1]);
    }
    if (!resolvedPon) resolvedPon = 1;

    if (portDisplay) portDisplay.value = portName || `PON0/${resolvedPon}`;
    if (ponIdxInput) ponIdxInput.value = String(resolvedPon);
    if (indexInput) indexInput.value = onuIndex ? String(onuIndex) : '';
    if (serialInput) serialInput.value = sn || '';

    const modalEl = document.getElementById('autoFindAuthorizeModal');
    if (modalEl && typeof bootstrap !== 'undefined') {
        bootstrap.Modal.getOrCreateInstance(modalEl).show();
    }
}

async function executeOnuAuthorize() {
    if (!currentOltId) return;
    const ponIdxInput = document.getElementById('authOnuPonIndex');
    const indexInput = document.getElementById('authOnuIndex');
    const serialInput = document.getElementById('authOnuSerial');
    const modeSelect = document.getElementById('authOnuMode');
    const profileInput = document.getElementById('authOnuProfile');
    const btn = document.getElementById('btnSubmitOnuAuthorize');

    const sn = serialInput ? serialInput.value.trim() : '';
    if (!sn || sn === '-') {
        if (typeof Toast !== 'undefined') Toast.error('Valid serial number is required for authorization.');
        return;
    }

    const payload = {
        pon_id: parseInt(ponIdxInput?.value || '1'),
        onu_id: indexInput?.value ? parseInt(indexInput.value) : null,
        serial_number: sn,
        auth_mode: modeSelect?.value || 'sn',
        profile_name: profileInput?.value?.trim() || 'default'
    };

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Authorizing...';
    }
    try {
        const res = await fetch(`/api/network/olts/${currentOltId}/onus/authorize`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${auth.token}`
            },
            body: JSON.stringify(payload)
        });
        const data = await res.json().catch(() => ({}));
        if (res.ok) {
            if (typeof Toast !== 'undefined') Toast.success(data.message || `ONU ${payload.serial_number} authorized successfully.`);
            const modalEl = document.getElementById('autoFindAuthorizeModal');
            if (modalEl) dismissModalSafely(modalEl);
            loadAutoFindOnus(true);
            if (typeof loadPonAndOnus === 'function') loadPonAndOnus();
        } else {
            if (typeof Toast !== 'undefined') Toast.error(data.error || data.message || 'Failed to authorize ONU.');
        }
    } catch (err) {
        if (typeof Toast !== 'undefined') Toast.error('Network error authorizing ONU.');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-check-circle me-1"></i>Authorize &amp; Provision';
        }
    }
}

// =====================================================================
// UPSTREAM CORE TOPOLOGY AUTO-DISCOVERY (LLDP NEIGHBORS)
// =====================================================================
async function loadLldpNeighbors() {
    if (!currentOltId) return;
    const lldpSpan = document.getElementById('devBasicLldpSpan');
    try {
        const res = await fetch(`/api/network/olts/${currentOltId}/lldp-neighbors`, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (!res.ok) return;
        const data = await res.json();
        const neighbors = data.lldp_neighbors || [];

        if (lldpSpan) {
            if (neighbors.length > 0) {
                const n = neighbors[0];
                lldpSpan.innerHTML = `
                    <span class="badge bg-primary-subtle text-primary border border-primary font-monospace fw-bold me-2"><i class="bi bi-router me-1"></i>${escapeHtml(n.system_name || 'Core Router')}</span>
                    <span class="text-dark fw-semibold small me-2">Remote Port: <code>${escapeHtml(n.port_id || '-')}</code></span>
                    <span class="text-muted small me-2">Chassis MAC: <code>${escapeHtml(n.chassis_id || '-')}</code></span>
                    <span class="badge bg-light text-secondary border small">${escapeHtml(n.system_description || '')}</span>
                `;
            } else {
                lldpSpan.innerHTML = '<span class="text-muted small"><i class="bi bi-info-circle me-1"></i>No LLDP neighbor discovered on uplink ports</span>';
            }
        }
    } catch (err) {
        console.warn('[LLDP Error]', err);
        if (lldpSpan) {
            lldpSpan.innerHTML = '<span class="text-muted small"><i class="bi bi-dash-circle me-1"></i>LLDP query not responsive</span>';
        }
    }
}

// =====================================================================
// DEEP ONU DIAGNOSTICS (BER, FEC, LAN PORTS, CRC & FLAPS)
// =====================================================================
async function loadOnuDiagnostics(onuId) {
    if (!onuId) return;
    const berDn = document.getElementById('onuBerDownVal');
    const berUp = document.getElementById('onuBerUpVal');
    const fecEl = document.getElementById('onuFecStatusVal');
    const lanTbody = document.getElementById('onuLanPortsTbody');
    const crcDn = document.getElementById('onuCrcDownVal');
    const crcUp = document.getElementById('onuCrcUpVal');
    const dropDn = document.getElementById('onuDropsDownVal');
    const dropUp = document.getElementById('onuDropsUpVal');
    const flaps = document.getElementById('onuFlapsVal');

    if (berDn) berDn.textContent = 'Polling...';
    if (berUp) berUp.textContent = 'Polling...';
    if (fecEl) fecEl.textContent = 'Polling...';
    if (lanTbody) lanTbody.innerHTML = '<tr><td colspan="4" class="text-center py-3 text-muted"><div class="spinner-border spinner-border-sm text-primary me-2"></div>Polling customer premise LAN ports...</td></tr>';
    if (crcDn) crcDn.textContent = '-';
    if (crcUp) crcUp.textContent = '-';
    if (dropDn) dropDn.textContent = '-';
    if (dropUp) dropUp.textContent = '-';
    if (flaps) flaps.textContent = '-';

    try {
        const res = await fetch(`/api/network/onus/${onuId}/diagnostics`, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        const diag = data.diagnostics || {};

        // 1. BER & FEC
        if (berDn) berDn.textContent = (diag.ber_down !== null && diag.ber_down !== undefined) ? diag.ber_down : '0 (Optimal)';
        if (berUp) berUp.textContent = (diag.ber_up !== null && diag.ber_up !== undefined) ? diag.ber_up : '0 (Optimal)';
        if (fecEl) {
            const isFec = diag.fec_status === 'Enabled';
            fecEl.innerHTML = `<span class="badge bg-${isFec ? 'success' : 'secondary'}-subtle text-${isFec ? 'success' : 'secondary'} border font-monospace">${diag.fec_status || 'Disabled'}</span>`;
        }

        // 2. LAN Ports (Ports 1..4)
        if (lanTbody) {
            const ports = diag.lan_ports || [];
            if (!ports.length) {
                lanTbody.innerHTML = '<tr><td colspan="4" class="text-center py-2 text-muted small">No LAN port telemetry returned from subscriber ONU.</td></tr>';
            } else {
                lanTbody.innerHTML = ports.map(lp => {
                    const isUp = (lp.link_status || '').toLowerCase() === 'up';
                    const isLoop = Boolean(lp.loop_detected);
                    const linkBadge = `<span class="badge bg-${isUp ? 'success' : 'secondary'}-subtle text-${isUp ? 'success' : 'secondary'} border font-monospace">${isUp ? 'UP' : 'DOWN'}</span>`;
                    const loopBadge = isLoop ? `<span class="status-pill status-pill-offline"><span class="status-dot"></span>Loop</span>` : `<span class="status-pill status-pill-online"><span class="status-dot"></span>Normal</span>`;
                    return `
                        <tr>
                            <td><span class="badge bg-light text-primary border font-mono-num fw-bold">${escapeHtml(lp.name || `LAN${lp.port_id}`)}</span></td>
                            <td>${linkBadge}</td>
                            <td class="font-mono-num small text-dark">${escapeHtml(lp.speed || '--')}</td>
                            <td>${loopBadge}</td>
                        </tr>
                    `;
                }).join('');
            }
        }

        // 3. CRC, Drops, Flaps
        if (crcDn) {
            const v = Number(diag.crc_errors_down || 0);
            crcDn.textContent = v.toLocaleString();
            crcDn.className = v > 0 ? 'fw-bold my-1 font-mono-num text-danger' : 'fw-bold my-1 font-mono-num text-dark';
        }
        if (crcUp) {
            const v = Number(diag.crc_errors_up || 0);
            crcUp.textContent = v.toLocaleString();
            crcUp.className = v > 0 ? 'fw-bold my-1 font-mono-num text-danger' : 'fw-bold my-1 font-mono-num text-dark';
        }
        if (dropDn) dropDn.textContent = Number(diag.packet_drops_down || 0).toLocaleString();
        if (dropUp) dropUp.textContent = Number(diag.packet_drops_up || 0).toLocaleString();
        if (flaps) {
            const f = Number(diag.link_flaps || 0);
            flaps.innerHTML = f > 5 ? `<span class="text-danger fw-bold font-mono-num">${f} flaps (High Flap Rate)</span>` : `<span class="font-mono-num">${f} flaps</span>`;
        }

        // 4. Update Live Optical Readings if returned from hardware
        const effRx = (diag.rx_power_dbm !== null && diag.rx_power_dbm !== undefined) ? diag.rx_power_dbm : diag.olt_rx_power_dbm;
        if (effRx !== null && effRx !== undefined) {
            const optRxEl = document.getElementById('onuRxPowerVal');
            if (optRxEl) optRxEl.textContent = `${effRx} dBm`;
            const optBadge = document.getElementById('onuModalOptBadge');
            if (optBadge) {
                const rx = parseFloat(effRx);
                const optColor = (rx < -27.0 || rx > -5.0) ? 'danger' : ((rx < -24.0 || rx > -8.0) ? 'warning' : 'success');
                optBadge.className = `badge bg-${optColor}-subtle text-${optColor} border border-${optColor} font-monospace`;
                optBadge.textContent = `${optColor === 'danger' ? 'CRITICAL' : (optColor === 'warning' ? 'WARNING' : 'OPTIMAL')} OPTICAL`;
            }
        }
        if (diag.tx_power_dbm !== null && diag.tx_power_dbm !== undefined) {
            const optTxEl = document.getElementById('onuTxPowerVal');
            if (optTxEl) optTxEl.textContent = `${diag.tx_power_dbm} dBm`;
        }
        if (diag.olt_rx_power_dbm !== null && diag.olt_rx_power_dbm !== undefined) {
            const optOltRxEl = document.getElementById('onuOltRxVal');
            if (optOltRxEl) optOltRxEl.textContent = `${diag.olt_rx_power_dbm} dBm`;
        }
        if (diag.temperature !== null && diag.temperature !== undefined) {
            const tEl = document.getElementById('onuHwTemp');
            if (tEl) tEl.textContent = `${diag.temperature}Â°C`;
        }
        if (diag.voltage !== null && diag.voltage !== undefined) {
            const vEl = document.getElementById('onuHwVolt');
            if (vEl) vEl.textContent = `${diag.voltage} V`;
        }
        if (diag.distance_m !== null && diag.distance_m !== undefined && diag.distance_m > 0) {
            const dEl = document.getElementById('onuDistanceVal');
            if (dEl) dEl.textContent = `${diag.distance_m} m`;
        }
    } catch (e) {
        console.warn('[ONU Diagnostics Error]', e);
        if (berDn) berDn.textContent = '-';
        if (berUp) berUp.textContent = '-';
        if (fecEl) fecEl.textContent = '-';
        if (lanTbody) lanTbody.innerHTML = '<tr><td colspan="4" class="text-center py-2 text-muted small">Diagnostic query not responsive from device.</td></tr>';
    }
}

function openOltRwModal() {
    const q = currentOltId ? ('?id=' + encodeURIComponent(currentOltId)) : '';
    window.location.href = 'olt-tools.html' + q + '#rw';
}
function openOltSshModal() {
    const q = currentOltId ? ('?id=' + encodeURIComponent(currentOltId)) : '';
    window.location.href = 'olt-tools.html' + q + '#ssh';
}
