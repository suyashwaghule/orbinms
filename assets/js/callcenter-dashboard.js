/* ========================================
   Call Center Dashboard JavaScript
   ======================================== */

// Protect page - only callcenter can access
auth.protectPage(['callcenter']);

// Update user info in header
// Initial event listener merged with the one below to avoid redundancy

async function loadDashboardStats() {
    try {
        const token = auth.token;
        const response = await fetch('/api/callcenter/stats', {
            headers: { 'Authorization': `Bearer ${token}` }
        });
        
        if (response.status === 401) {
            auth.logout();
            return;
        }

        const stats = await response.json();

        // Update KPI values
        const kpiValues = document.querySelectorAll('.kpi-value');
        if (kpiValues.length >= 4) {
            kpiValues[0].textContent = stats.today || 0;
            kpiValues[1].textContent = stats.pending || 0;
            kpiValues[2].textContent = stats.forwarded || 0;
            kpiValues[3].textContent = stats.closed || 0;
        }

        if (stats.chart_data) {
            initInquiriesChart(stats.chart_data);
        }
    } catch (err) {
        console.error("Stats load failed", err);
    }
}

async function loadRecentInquiries() {
    if (!document.getElementById('inquiriesChart')) return;
    try {
        const token = auth.token;
        const response = await fetch('/api/callcenter/inquiries?limit=5', {
            headers: { 'Authorization': `Bearer ${token}` }
        });
        
        if (response.status === 401) {
            auth.logout();
            return;
        }

        const inquiries = await response.json();
        if (!Array.isArray(inquiries)) {
            renderInquiriesTable([]);
            return;
        }
        renderInquiriesTable(inquiries);
    } catch (err) {
        console.error("Inquiries load failed", err);
        renderInquiriesTable([]);
    }
}

function getStatusPill(status) {
    const map = {
        'pending': 'status-pill-warning',
        'forwarded': 'status-pill-info',
        'in_progress': 'status-pill-info',
        'closed': 'status-pill-success',
        'draft': 'status-pill-neutral'
    };
    const pillClass = map[status] || 'status-pill-neutral';
    return `<span class="status-pill ${pillClass}"><span class="status-dot"></span>${status}</span>`;
}

function renderInquiriesTable(inquiries) {
    const tbody = document.getElementById('recentInquiriesBody') || document.querySelector('#tableRecentInquiries tbody') || document.querySelector('table tbody');
    if (!tbody) return;

    if (!Array.isArray(inquiries) || inquiries.length === 0) {
        tbody.innerHTML = '<tr><td colspan="7" class="text-center p-3 text-muted">No recent inquiries</td></tr>';
        return;
    }

    tbody.innerHTML = inquiries.slice(0, 5).map(inq => `
        <tr>
            <td><span class="badge bg-light text-dark border font-mono-num">${inq.inquiry_number}</span></td>
            <td>
                <div class="fw-semibold text-slate-900">${inq.customer_name}</div>
                <small class="text-muted">${inq.email || ''}</small>
                ${inq.created_by_name ? `
                <div class="mt-0.5">
                    <span class="badge bg-light text-secondary border font-mono-num" style="font-size: 0.65rem;" title="Logged by ${escapeHtml(inq.created_by_name)}">
                        <i class="bi bi-person me-1"></i>${escapeHtml(inq.created_by_name)}
                    </span>
                </div>` : ''}
            </td>
            <td class="font-mono-num text-slate-600">${inq.phone}</td>
            <td><span class="status-pill status-pill-neutral">${inq.service_type}</span></td>
            <td>${getStatusPill(inq.status)}</td>
            <td><small class="text-muted font-mono-num">${new Date(inq.created_at).toLocaleDateString()}</small></td>
            <td>
                <div class="btn-group btn-group-sm">
                    <button class="btn btn-outline-secondary" onclick="viewInquiry('${inq.inquiry_number}')" title="View Details">
                        <i class="bi bi-eye text-slate-600"></i>
                    </button>
                    ${inq.status === 'pending' ? `
                    <button class="btn btn-outline-secondary" onclick="forwardInquiry('${inq.inquiry_number}')" title="Forward to Sales">
                        <i class="bi bi-arrow-right text-teal-600"></i>
                    </button>` : ''}
                </div>
            </td>
        </tr>
    `).join('');
}

// Update user info in header
// Update user info in header
document.addEventListener('DOMContentLoaded', function () {
    const user = auth.getCurrentUser();
    if (user) {
        const userNameEl = document.getElementById('userName');
        if (userNameEl) userNameEl.textContent = user.name;

        const avatarEl = document.querySelector('.user-avatar');
        if (avatarEl) {
            const initials = user.name.split(' ').map(n => n[0]).join('').toUpperCase();
            avatarEl.textContent = initials;
        }
    }

    // Initialize
    // initInquiriesChart will be called by loadDashboardStats when data is ready, or called here with empty data
    initInquiriesChart();
    loadDashboardStats();
    loadRecentInquiries();
    loadTodayRosterWidget();
    loadActiveNetworkAlerts();
    loadScheduledCallbacks('due_today');
    loadDueCallbackAlerts();
    initCallCenterWebSockets();
    setInterval(loadActiveNetworkAlerts, 20000);
    setInterval(loadDueCallbackAlerts, 30000);
});

// Active Network Outages & Mass Power Outage Live Alerts
let ccSocket = null;

function toggleNetworkAlertsCollapse() {
    const body = document.getElementById('networkAlertsBody');
    const icon = document.getElementById('iconToggleNetworkAlerts');
    const text = document.getElementById('textToggleNetworkAlerts');
    if (!body) return;
    const isNowCollapsed = body.style.display !== 'none';
    body.style.display = isNowCollapsed ? 'none' : 'block';
    localStorage.setItem('cc_alerts_collapsed', isNowCollapsed ? 'true' : 'false');
    if (icon) icon.className = isNowCollapsed ? 'bi bi-chevron-down me-1' : 'bi bi-chevron-up me-1';
    if (text) text.textContent = isNowCollapsed ? 'Expand' : 'Collapse';
}
window.toggleNetworkAlertsCollapse = toggleNetworkAlertsCollapse;

async function loadActiveNetworkAlerts() {
    const container = document.getElementById('liveNetworkOutageAlertContainer');
    if (!container) return;

    try {
        const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : '';
        const res = await fetch('/api/callcenter/network/alerts', {
            headers: {
                'Authorization': `Bearer ${token}`,
                'Accept': 'application/json'
            }
        });
        if (!res.ok) {
            container.style.display = 'none';
            return;
        }

        const data = await res.json();
        const massOutages = data.mass_outages || [];
        const oltOutages = data.olt_outages || [];
        const allOutages = [...massOutages, ...oltOutages];

        const isDashboard = window.location.pathname.includes('dashboard.html') || window.location.pathname.endsWith('/callcenter/') || !window.location.pathname.includes('status-board');

        if (allOutages.length === 0) {
            if (isDashboard) {
                container.style.display = 'block';
                container.innerHTML = `
                <div class="card border border-success-subtle shadow-sm rounded-3 p-2.5 bg-white cc-network-card mb-3">
                    <div class="d-flex align-items-center justify-content-between gap-2">
                        <div class="d-flex align-items-center gap-2">
                            <span class="status-dot-pulse"></span>
                            <div>
                                <div class="fw-bold text-success fs-8 d-flex align-items-center gap-1.5">
                                    <span>Grid &amp; Distribution Normal</span>
                                    <span class="badge bg-success-subtle text-success border border-success-subtle py-0 px-1 font-mono-num" style="font-size: 0.65rem;">0 OUTAGES</span>
                                </div>
                                <div class="text-muted" style="font-size: 0.72rem; line-height: 1.2;">Zero mass outages or fiber cuts detected on subscriber PON networks.</div>
                            </div>
                        </div>
                        <a href="network.html" class="btn btn-xs btn-outline-secondary py-1 px-2 fw-semibold text-nowrap" style="font-size: 0.72rem;">
                            <i class="bi bi-broadcast me-1 text-success"></i>NOC Live
                        </a>
                    </div>
                </div>
                `;
            } else {
                container.style.display = 'none';
                container.innerHTML = '';
            }
            return;
        }

        const totalAffected = allOutages.reduce((sum, o) => sum + (parseInt(o.affected_count) || 0), 0);

        container.style.display = 'block';
        container.innerHTML = `
        <div class="card border border-danger shadow-sm rounded-3 overflow-hidden bg-white mb-3">
            <!-- Header -->
            <div class="card-header bg-danger text-white py-2 px-3 d-flex justify-content-between align-items-center flex-wrap gap-1">
                <div class="d-flex align-items-center gap-1.5">
                    <span class="spinner-grow spinner-grow-sm text-light" role="status" style="width: 0.75rem; height: 0.75rem;"></span>
                    <i class="bi bi-lightning-charge-fill fs-6"></i>
                    <span class="fw-bold fs-7 text-uppercase" style="letter-spacing: 0.5px;">Mass Outage Window</span>
                </div>
                <div class="d-flex align-items-center gap-1">
                    <span class="badge bg-white text-danger fw-bold py-0.5 px-2 font-mono-num fs-9">
                        ${allOutages.length} Active • ${totalAffected} Affected
                    </span>
                    <a href="network.html" class="btn btn-xs btn-outline-light py-0 px-1.5" title="Open NOC Diagnostics">
                        <i class="bi bi-broadcast"></i>
                    </a>
                </div>
            </div>

            <!-- Guidance Advisory Strip -->
            <div class="bg-danger-subtle text-danger px-2.5 py-1.5 border-bottom border-danger-subtle fs-9 d-flex align-items-start gap-1.5">
                <i class="bi bi-headset mt-0.5 flex-shrink-0"></i>
                <div style="line-height: 1.35;">
                    <strong>Call Center Advisory:</strong> Simultaneous Dying Gasp / Power Cut. Advise callers that utility power restoration is underway.
                </div>
            </div>

            <!-- Scrollable Incident Small Window -->
            <div class="mass-outage-feed-scroll p-2 d-flex flex-column gap-2" style="max-height: 480px; overflow-y: auto;">
                ${allOutages.map(outage => {
                    const isMassPower = outage.alert_type === 'MASS_POWER_OUTAGE' || (outage.title && outage.title.includes('MASS POWER'));
                    const iconClass = isMassPower ? 'bi-lightning-charge-fill text-danger' : 'bi-exclamation-triangle-fill text-warning';
                    const badgeClass = isMassPower ? 'bg-danger text-white' : 'bg-warning text-dark';
                    const badgeText = isMassPower ? 'MASS POWER' : 'INFRASTRUCTURE';
                    const timeStr = outage.started_at ? new Date(outage.started_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '-';

                    return `
                    <div class="border border-danger-subtle bg-danger-subtle bg-opacity-25 rounded-2 p-2 shadow-xs">
                        <div class="d-flex align-items-center justify-content-between flex-wrap gap-1 mb-1">
                            <div class="d-flex align-items-center gap-1">
                                <span class="badge ${badgeClass} fs-9 py-0.5 px-1.5 font-monospace fw-bold">${badgeText}</span>
                                ${outage.incident_number ? `<span class="badge bg-light text-muted border font-monospace fs-9 py-0.5 px-1.5">${escapeHtml(outage.incident_number)}</span>` : ''}
                            </div>
                            <span class="badge bg-danger text-white fs-9 py-0.5 px-1.5 fw-bold font-mono-num">
                                <i class="bi bi-people-fill me-1"></i>${outage.affected_count || 0} Affected
                            </span>
                        </div>

                        <div class="fw-bold text-dark fs-8 mb-1" style="line-height: 1.35;">
                            <i class="bi ${iconClass} me-1"></i>${escapeHtml(outage.title || 'Outage Incident')}
                        </div>

                        <div class="text-muted fs-9 mb-1.5" style="line-height: 1.3;">
                            ${escapeHtml(outage.description || 'Multiple ONUs reported simultaneous Dying Gasp / Power Cut.')}
                        </div>

                        <div class="d-flex align-items-center justify-content-between pt-1 border-top border-danger-subtle fs-9 text-muted">
                            <span class="text-truncate" style="max-width: 160px;" title="${escapeHtml(outage.device_name || 'Core Network')}">
                                <i class="bi bi-hdd-network me-1"></i>${escapeHtml(outage.device_name || 'Core')}
                            </span>
                            <span>
                                <i class="bi bi-clock me-1"></i>${timeStr}
                            </span>
                            <a href="network.html" class="btn btn-xs btn-outline-danger py-0 px-1.5 fw-semibold" style="font-size: 0.68rem;">
                                Investigate <i class="bi bi-arrow-right"></i>
                            </a>
                        </div>
                    </div>
                    `;
                }).join('')}
            </div>

            <!-- Telemetry Footer -->
            <div class="card-footer bg-light py-1 px-2.5 text-muted fs-9 d-flex align-items-center justify-content-between border-top">
                <span><i class="bi bi-broadcast me-1 text-danger"></i>Live Telemetry Stream</span>
                <span>Auto-sync 20s</span>
            </div>
        </div>
        `;

    } catch (err) {
        console.warn('Failed to load active network alerts:', err);
    }
}

function initCallCenterWebSockets() {
    try {
        if (ccSocket && (ccSocket.connected || ccSocket.active)) {
            return;
        }

        if (typeof window.initSocketIO === 'function') {
            ccSocket = window.initSocketIO(() => console.log('Call Center live sockets connected'));
        } else if (typeof io !== 'undefined') {
            ccSocket = io(window.location.origin, {
                transports: ['polling', 'websocket'],
                reconnection: true,
                reconnectionAttempts: 5,
                reconnectionDelay: 3000,
                reconnectionDelayMax: 10000,
                timeout: 10000
            });
        }

        if (!ccSocket) return;

        // Idempotent event bindings (off then on)
        ccSocket.off('connect');
        ccSocket.on('connect', () => console.log('Call Center live sockets connected'));

        ccSocket.off('connect_error');
        ccSocket.on('connect_error', (err) => {
            console.warn('Call Center Socket.IO notice (will retry):', err && err.message ? err.message : err);
        });

        ccSocket.off('mass_outage_alert');
        ccSocket.on('mass_outage_alert', (data) => {
            console.log('Mass Outage Alert Received:', data);
            if (typeof Toast !== 'undefined' && Toast.error) {
                Toast.error(`[MASS OUTAGE ALERT] ${data.message || 'Multiple ONUs Power Cut detected!'}`);
            }
            loadActiveNetworkAlerts();
        });

        ccSocket.off('mass_outage_resolved');
        ccSocket.on('mass_outage_resolved', () => {
            loadActiveNetworkAlerts();
        });

        ccSocket.off('olt_down_alert');
        ccSocket.on('olt_down_alert', (data) => {
            if (typeof Toast !== 'undefined' && Toast.error) {
                Toast.error(`[OLT DOWN] OLT '${data.olt_name}' went OFFLINE!`);
            }
            loadActiveNetworkAlerts();
        });

        ccSocket.off('new_alarm');
        ccSocket.on('new_alarm', () => {
            loadActiveNetworkAlerts();
        });

        ccSocket.off('alarm_resolved');
        ccSocket.on('alarm_resolved', () => {
            loadActiveNetworkAlerts();
        });

        ccSocket.off('callback_scheduled');
        ccSocket.on('callback_scheduled', (data) => {
            if (typeof Toast !== 'undefined' && Toast.info) {
                const cust = data && data.customer_name ? data.customer_name : 'Customer';
                const timeStr = data && data.scheduled_formatted ? data.scheduled_formatted : 'scheduled time';
                Toast.info(`[CALLBACK SCHEDULED] ${cust} for ${timeStr}`);
            }
            loadScheduledCallbacks();
            loadDueCallbackAlerts();
            loadDashboardStats();
        });

        ccSocket.off('callback_rescheduled');
        ccSocket.on('callback_rescheduled', () => {
            loadScheduledCallbacks();
            loadDueCallbackAlerts();
        });

        ccSocket.off('callback_completed');
        ccSocket.on('callback_completed', () => {
            loadScheduledCallbacks();
            loadDueCallbackAlerts();
            loadDashboardStats();
        });
    } catch (e) {
        console.warn('Call Center Socket.IO initialization warning:', e);
    }
}

function initInquiriesChart(data) {
    const ctx = document.getElementById('inquiriesChart');
    if (!ctx) return;

    if (window.inquiriesChartInstance) {
        if (data) {
            window.inquiriesChartInstance.data.labels = data.labels;
            window.inquiriesChartInstance.data.datasets[0].data = data.data;
            window.inquiriesChartInstance.update();
        }
        return;
    }

    const labels = data?.labels || ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
    const chartData = data?.data || [0, 0, 0, 0, 0, 0, 0];

    window.inquiriesChartInstance = new Chart(ctx, {
        type: 'line',
        data: {
            labels: labels,
            datasets: [{
                label: 'Inquiries',
                data: chartData,
                borderColor: '#0d9488',
                backgroundColor: 'rgba(13, 148, 136, 0.1)',
                tension: 0.4,
                fill: true
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            animation: false,
            plugins: {
                legend: { display: false }
            },
            scales: {
                y: {
                    beginAtZero: true,
                    grid: { display: true, borderDash: [2, 2] }
                },
                x: {
                    grid: { display: false }
                }
            }
        }
    });
}

// View inquiry details (updated to use inquiry_number)
async function viewInquiry(inquiryNum) {
    try {
        const token = auth.token;
        const response = await fetch(`/api/callcenter/inquiries/num/${inquiryNum}`, {
            headers: { 'Authorization': `Bearer ${token}` }
        });
        const inq = await response.json();

        const modalHtml = `
            <div class="modal fade" id="inquiryModal" tabindex="-1">
                <div class="modal-dialog modal-lg">
                    <div class="modal-content">
                        <div class="modal-header">
                            <h5 class="modal-title">Inquiry Details - ${inq.inquiry_number}</h5>
                            <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
                        </div>
                        <div class="modal-body">
                            <div class="row g-3">
                                <div class="col-md-6">
                                    <label class="form-label fw-semibold">Customer Name</label>
                                    <p>${inq.customer_name}</p>
                                </div>
                                <div class="col-md-6">
                                    <label class="form-label fw-semibold">Phone</label>
                                    <p>${inq.phone}</p>
                                </div>
                                <div class="col-md-6">
                                    <label class="form-label fw-semibold">Email</label>
                                    <p>${inq.email || '-'}</p>
                                </div>
                                <div class="col-md-6">
                                    <label class="form-label fw-semibold text-slate-700">Service Type</label>
                                    <p><span class="status-pill status-pill-neutral">${inq.service_type}</span></p>
                                </div>
                                <div class="col-12">
                                    <label class="form-label fw-semibold text-slate-700">Address</label>
                                    <p class="text-slate-800">${inq.address}, ${inq.city} - ${inq.pincode}</p>
                                </div>
                                <div class="col-12">
                                    <label class="form-label fw-semibold text-slate-700">Notes</label>
                                    <p class="text-muted">${inq.notes || 'No notes recorded'}</p>
                                </div>
                                <div class="col-md-6">
                                    <label class="form-label fw-semibold text-slate-700">Status</label>
                                    <p>${getStatusPill(inq.status)}</p>
                                </div>
                                <div class="col-md-6">
                                    <label class="form-label fw-semibold">Created</label>
                                    <p>${new Date(inq.created_at).toLocaleString()}</p>
                                </div>
                                ${inq.has_scheduled_callback ? `
                                <div class="col-12">
                                    <div class="alert alert-warning border border-warning-subtle d-flex align-items-center justify-content-between p-2.5 mb-0">
                                        <div>
                                            <div class="fw-bold text-dark"><i class="bi bi-clock-history me-1 text-danger"></i>Scheduled Callback: ${inq.callback_formatted || inq.callback_time}</div>
                                            <div class="small text-muted mt-0.5">${escapeHtml(inq.callback_notes || '')}</div>
                                        </div>
                                        <span class="badge bg-warning text-dark">Active Callback Window</span>
                                    </div>
                                </div>` : ''}
                            </div>
                        </div>
                        <div class="modal-footer">
                            <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Close</button>
                            <button type="button" class="btn btn-outline-danger" onclick="bootstrap.Modal.getInstance(document.getElementById('inquiryModal'))?.hide(); openScheduleCallbackModal(${inq.id}, '${escapeHtml(inq.inquiry_number)}', '${escapeHtml(inq.customer_name)}', '${escapeHtml(inq.phone)}')">
                                <i class="bi bi-clock-history me-1"></i>Schedule Callback
                            </button>
                            ${inq.status === 'pending' ? `
                            <button type="button" class="btn btn-success" onclick="forwardInquiry('${inq.inquiry_number}')">
                                <i class="bi bi-arrow-right me-2"></i>Forward to Sales
                            </button>` : ''}
                        </div>
                    </div>
                </div>
            </div>
        `;

        document.getElementById('inquiryModal')?.remove();
        document.body.insertAdjacentHTML('beforeend', modalHtml);
        const modal = new bootstrap.Modal(document.getElementById('inquiryModal'));
        modal.show();

    } catch (err) {
        console.error("View failed", err);
        Toast.error("Could not load inquiry details");
    }
}

// Forward inquiry to sales
async function forwardInquiry(inquiryNum) {
    Modal.confirm(
        'Forward Inquiry',
        `Are you sure you want to forward inquiry ${inquiryNum} to the Sales team?`,
        async () => {
            bootstrap.Modal.getInstance(document.getElementById('inquiryModal'))?.hide();
            Toast.info('Forwarding inquiry...', 2000);

            try {
                const token = auth.token;
                const response = await fetch(`/api/callcenter/inquiries/num/${inquiryNum}/status`, {
                    method: 'PUT',
                    headers: {
                        'Content-Type': 'application/json',
                        'Authorization': `Bearer ${token}`
                    },
                    body: JSON.stringify({ status: 'forwarded' })
                });

                if (response.ok) {
                    Toast.success(`Inquiry ${inquiryNum} forwarded successfully!`);
                    if (typeof loadDashboardStats === 'function') loadDashboardStats();
                    if (typeof loadRecentInquiries === 'function') loadRecentInquiries();
                    if (typeof loadBoardData === 'function') loadBoardData();
                    if (typeof loadInquiries === 'function') loadInquiries();
                }
            } catch (err) {
                Toast.error("Forwarding failed");
            }
        }
    );
}

// Quick create inquiry
function quickCreateInquiry() {
    window.location.href = 'create-inquiry.html';
}

// Live Staff & Engineer Roster Today Widget
async function loadTodayRosterWidget() {
    const listOffice = document.getElementById('widgetListOffice');
    const listField = document.getElementById('widgetListField');
    if (!listOffice && !listField) return;

    try {
        const token = auth.token;
        const res = await fetch('/api/callcenter/roster/today-summary', {
            headers: { 'Authorization': `Bearer ${token}` }
        });
        if (!res.ok) return;

        const data = await res.json();
        if (!data.success) return;

        // Update counts
        const cntOffice = document.getElementById('widgetCountOffice');
        const cntField = document.getElementById('widgetCountField');
        const cntLeave = document.getElementById('widgetCountLeave');
        if (cntOffice) cntOffice.textContent = data.counts.in_office || 0;
        if (cntField) cntField.textContent = data.counts.field_duty || 0;
        if (cntLeave) cntLeave.textContent = (data.counts.on_leave || 0) + (data.counts.weekly_off || 0);

        // Render In Office List
        if (listOffice) {
            if (!data.in_office || data.in_office.length === 0) {
                listOffice.innerHTML = '<span class="text-muted fst-italic py-1">No staff members scheduled in office today</span>';
            } else {
                listOffice.innerHTML = data.in_office.slice(0, 6).map(s => {
                    const phoneHtml = s.phone
                        ? `<a href="tel:${s.phone}" class="text-success text-decoration-none ms-auto fw-semibold"><i class="bi bi-telephone me-1"></i>${s.phone}</a>`
                        : '';
                    return `
                        <div class="d-flex align-items-center justify-content-between p-1.5 rounded bg-light border border-light-subtle">
                            <div class="d-flex align-items-center gap-1.5">
                                <span class="badge bg-success-subtle text-success p-1"><i class="bi bi-person-check"></i></span>
                                <div>
                                    <div class="fw-semibold text-dark">${s.name}</div>
                                    <small class="text-muted">${s.department || 'Operations'} • ${s.shift || 'General'}</small>
                                </div>
                            </div>
                            ${phoneHtml}
                        </div>
                    `;
                }).join('');
                if (data.in_office.length > 6) {
                    listOffice.innerHTML += `<a href="roster.html" class="small text-danger fw-semibold mt-1 d-inline-block">+ ${data.in_office.length - 6} more in office &rarr;</a>`;
                }
            }
        }

        // Render On Field List
        if (listField) {
            if (!data.field_duty || data.field_duty.length === 0) {
                listField.innerHTML = '<span class="text-muted fst-italic py-1">No engineers on field operations today</span>';
            } else {
                listField.innerHTML = data.field_duty.slice(0, 6).map(s => {
                    const phoneHtml = s.phone
                        ? `<a href="tel:${s.phone}" class="text-primary text-decoration-none ms-auto fw-semibold"><i class="bi bi-telephone me-1"></i>${s.phone}</a>`
                        : '';
                    return `
                        <div class="d-flex align-items-center justify-content-between p-1.5 rounded bg-light border border-light-subtle">
                            <div class="d-flex align-items-center gap-1.5">
                                <span class="badge bg-primary-subtle text-primary p-1"><i class="bi bi-tools"></i></span>
                                <div>
                                    <div class="fw-semibold text-dark">${s.name}</div>
                                    <small class="text-muted">${s.designation || 'Field Tech'} • ${s.notes || s.shift || 'Field'}</small>
                                </div>
                            </div>
                            ${phoneHtml}
                        </div>
                    `;
                }).join('');
                if (data.field_duty.length > 6) {
                    listField.innerHTML += `<a href="roster.html" class="small text-danger fw-semibold mt-1 d-inline-block">+ ${data.field_duty.length - 6} more on field &rarr;</a>`;
                }
            }
        }
    } catch (err) {
        console.warn('Failed to load today roster widget:', err);
    }
}

/* ==========================================================================
   Scheduled Customer Callbacks & Follow-up Window Operations
   ========================================================================== */

let currentCallbackFilter = 'due_today';
let cachedCallbacks = [];

function formatDateTimeLocal(d = new Date()) {
    const pad = (n) => String(n).padStart(2, '0');
    const year = d.getFullYear();
    const month = pad(d.getMonth() + 1);
    const day = pad(d.getDate());
    const hours = pad(d.getHours());
    const minutes = pad(d.getMinutes());
    return `${year}-${month}-${day}T${hours}:${minutes}`;
}

async function loadScheduledCallbacks(filterType = currentCallbackFilter) {
    const tbody = document.getElementById('callbackTableBody');
    if (!tbody) return;

    const priorityEl = document.getElementById('cbPriorityFilter') || document.getElementById('callbackPriorityFilter');
    const priority = priorityEl ? priorityEl.value : '';

    const searchEl = document.getElementById('cbSearchInput') || document.getElementById('callbackSearchInput');
    const search = searchEl ? searchEl.value.trim() : '';

    try {
        const token = auth.token;
        const params = new URLSearchParams();
        if (filterType) params.set('filter', filterType);
        if (priority && priority !== 'all') params.set('priority', priority);
        if (search) params.set('search', search);

        const res = await fetch(`/api/callcenter/callbacks?${params.toString()}`, {
            headers: { 'Authorization': `Bearer ${token}` }
        });
        if (res.status === 401) {
            auth.logout();
            return;
        }
        if (!res.ok) {
            tbody.innerHTML = '<tr><td colspan="7" class="text-center p-3 text-muted">Failed to load callbacks</td></tr>';
            return;
        }

        const data = await res.json();
        cachedCallbacks = data.callbacks || [];

        // Update count badges
        const summary = data.summary || {};
        const countDueTodayEl = document.getElementById('countDueToday');
        const countUpcomingEl = document.getElementById('countUpcoming');
        const countAllEl = document.getElementById('countAllCallbacks');
        const countCallbacksTabBadge = document.getElementById('countCallbacksTabBadge');

        if (countDueTodayEl) countDueTodayEl.textContent = summary.due_now_count || summary.today_count || 0;
        if (countUpcomingEl) countUpcomingEl.textContent = summary.upcoming_count || 0;
        if (countAllEl) countAllEl.textContent = summary.total_scheduled || 0;
        if (countCallbacksTabBadge) countCallbacksTabBadge.textContent = summary.due_now_count || summary.today_count || summary.total_scheduled || 0;

        // Update KPI metrics if present on dedicated page
        const kpiDueEl = document.getElementById('kpiDueCount');
        const kpiTodayEl = document.getElementById('kpiTodayCount');
        const kpiUpcomingEl = document.getElementById('kpiUpcomingCount');
        const kpiCompletedEl = document.getElementById('kpiCompletedCount');
        if (kpiDueEl) kpiDueEl.textContent = summary.due_now_count || 0;
        if (kpiTodayEl) kpiTodayEl.textContent = summary.today_count || 0;
        if (kpiUpcomingEl) kpiUpcomingEl.textContent = summary.upcoming_count || 0;
        if (kpiCompletedEl) kpiCompletedEl.textContent = summary.completed_today_count || 0;

        renderCallbacksTable(cachedCallbacks);
    } catch (err) {
        console.error("Callbacks load failed", err);
        if (tbody) tbody.innerHTML = '<tr><td colspan="7" class="text-center p-3 text-muted">Error loading scheduled callbacks</td></tr>';
    }
}

function filterCallbacks(filterType, btnEl) {
    currentCallbackFilter = filterType;
    const btnGroup = document.getElementById('callbackFilterGroup');
    if (btnGroup) {
        btnGroup.querySelectorAll('button').forEach(btn => btn.classList.remove('active'));
    }
    if (btnEl) {
        btnEl.classList.add('active');
    } else {
        const activeBtn = document.querySelector(`#callbackFilterGroup button[data-filter="${filterType}"]`);
        if (activeBtn) activeBtn.classList.add('active');
    }
    loadScheduledCallbacks(filterType);
}

function renderCallbacksTable(callbacks) {
    const tbody = document.getElementById('callbackTableBody');
    if (!tbody) return;

    if (!Array.isArray(callbacks) || callbacks.length === 0) {
        tbody.innerHTML = `
            <tr>
                <td colspan="7" class="text-center p-4 text-muted">
                    <i class="bi bi-calendar2-check text-muted fs-4 d-block mb-1"></i>
                    No callbacks found for this filter.
                </td>
            </tr>
        `;
        return;
    }

    tbody.innerHTML = callbacks.map(cb => {
        let badgeTime = '';
        if (cb.status === 'completed') {
            badgeTime = `<span class="badge bg-success-subtle text-success border border-success-subtle px-1.5 py-0.5"><i class="bi bi-check2-all me-1"></i>Completed</span>`;
        } else if (cb.time_status === 'OVERDUE') {
            badgeTime = `<span class="badge bg-danger text-white px-1.5 py-0.5"><i class="bi bi-exclamation-triangle-fill me-1"></i>Overdue (${Math.abs(cb.diff_minutes || 0)}m)</span>`;
        } else if (cb.time_status === 'DUE_NOW') {
            badgeTime = `<span class="badge bg-danger-subtle text-danger border border-danger-subtle px-1.5 py-0.5 fw-bold"><i class="bi bi-bell-fill me-1"></i>Due Now</span>`;
        } else if (cb.time_status === 'UPCOMING') {
            badgeTime = `<span class="badge bg-light text-muted border px-1.5 py-0.5"><i class="bi bi-clock me-1"></i>In ${cb.diff_minutes || 0}m</span>`;
        } else {
            badgeTime = `<span class="badge bg-light text-muted border px-1.5 py-0.5">${cb.scheduled_time_only || ''}</span>`;
        }

        const isPriorityUrgent = cb.priority === 'urgent';
        const priorityBadge = isPriorityUrgent
            ? `<span class="badge bg-danger-subtle text-danger border border-danger-subtle">Urgent</span>`
            : `<span class="badge bg-light text-muted border">Normal</span>`;

        let statusBadge = '';
        if (cb.status === 'scheduled') {
            statusBadge = `<span class="badge bg-primary-subtle text-primary border border-primary-subtle">Scheduled</span>`;
        } else if (cb.status === 'completed') {
            statusBadge = `<span class="badge bg-success-subtle text-success border border-success-subtle">Completed</span>`;
        } else if (cb.status === 'rescheduled') {
            statusBadge = `<span class="badge bg-warning-subtle text-warning-emphasis border border-warning-subtle">Rescheduled</span>`;
        } else {
            statusBadge = `<span class="badge bg-secondary-subtle text-secondary">${cb.status}</span>`;
        }

        const inquiryLink = cb.inquiry_number ? `
            <a href="javascript:void(0)" onclick="viewInquiry('${cb.inquiry_number}')" class="text-decoration-none small text-muted d-block font-mono-num">
                <i class="bi bi-link-45deg"></i>${escapeHtml(cb.inquiry_number)}
            </a>
        ` : '';

        return `
            <tr class="${cb.is_overdue ? 'table-danger-subtle' : ''}">
                <td>
                    <div class="fw-semibold text-slate-900 font-mono-num">${cb.scheduled_formatted || '-'}</div>
                    <div class="mt-1">${badgeTime}</div>
                </td>
                <td>
                    <div class="fw-bold text-slate-900">${escapeHtml(cb.customer_name)}</div>
                    ${inquiryLink}
                    ${cb.agent_name ? `
                    <div class="mt-0.5">
                        <span class="badge bg-light text-secondary border font-mono-num" style="font-size: 0.65rem;" title="Assigned Agent">
                            <i class="bi bi-person me-1"></i>${escapeHtml(cb.agent_name)}
                        </span>
                    </div>` : ''}
                </td>
                <td>
                    <a href="tel:${escapeHtml(cb.phone)}" class="font-mono-num fw-semibold text-primary text-decoration-none">
                        <i class="bi bi-telephone-outbound me-1"></i>${escapeHtml(cb.phone)}
                    </a>
                </td>
                <td>
                    <div class="fw-semibold text-slate-800">${escapeHtml(cb.reason || 'Customer Busy')}</div>
                    ${cb.notes ? `<small class="text-muted d-block text-truncate" style="max-width: 280px;" title="${escapeHtml(cb.notes)}">${escapeHtml(cb.notes)}</small>` : ''}
                    ${cb.outcome_notes ? `<div class="small text-success mt-1"><i class="bi bi-check2 me-1"></i>Outcome: ${escapeHtml(cb.outcome_notes)}</div>` : ''}
                </td>
                <td>${priorityBadge}</td>
                <td>${statusBadge}</td>
                <td class="text-end pe-3">
                    <div class="btn-group btn-group-sm">
                        <a href="tel:${escapeHtml(cb.phone)}" class="btn btn-outline-success" title="Call Customer">
                            <i class="bi bi-telephone-fill"></i>
                        </a>
                        ${cb.status !== 'completed' ? `
                            <button type="button" class="btn btn-outline-primary" onclick="openCompleteCallbackModal(${cb.id})" title="Log Outcome / Mark Complete">
                                <i class="bi bi-check2"></i>
                            </button>
                            <button type="button" class="btn btn-outline-warning" onclick="openRescheduleModal(${cb.id})" title="Reschedule Window">
                                <i class="bi bi-clock-history"></i>
                            </button>
                        ` : ''}
                        <button type="button" class="btn btn-outline-secondary" onclick="openEditCallbackModal(${cb.id})" title="Edit Callback (Rule 13)">
                            <i class="bi bi-pencil"></i>
                        </button>
                        <button type="button" class="btn btn-outline-danger" onclick="cancelCallback(${cb.id})" title="Cancel/Delete Callback (Rule 13)">
                            <i class="bi bi-trash"></i>
                        </button>
                        ${cb.inquiry_number ? `
                            <button type="button" class="btn btn-outline-secondary" onclick="viewInquiry('${cb.inquiry_number}')" title="View Inquiry Details">
                                <i class="bi bi-file-earmark-text"></i>
                            </button>
                        ` : ''}
                    </div>
                </td>
            </tr>
        `;
    }).join('');
}

async function loadDueCallbackAlerts() {
    const container = document.getElementById('dueCallbackAlertContainer');
    if (!container) return;

    try {
        const token = auth.token;
        const res = await fetch('/api/callcenter/callbacks?filter=due', {
            headers: { 'Authorization': `Bearer ${token}` }
        });
        if (!res.ok) {
            container.style.display = 'none';
            return;
        }

        const data = await res.json();
        const dueCallbacks = data.callbacks || [];

        if (dueCallbacks.length === 0) {
            container.style.display = 'none';
            container.innerHTML = '';
            return;
        }

        container.style.display = 'block';
        container.innerHTML = `
            <div class="card border border-danger shadow-sm rounded-3 overflow-hidden" style="background: #ffffff;">
                <div class="card-header bg-danger text-white py-2 px-3 d-flex justify-content-between align-items-center flex-wrap gap-2">
                    <div class="d-flex align-items-center gap-2">
                        <i class="bi bi-bell-fill fs-5"></i>
                        <span class="fw-bold fs-7" style="letter-spacing: 0.5px;">SCHEDULED CUSTOMER CALLBACKS DUE NOW (${dueCallbacks.length} PENDING)</span>
                    </div>
                    <span class="badge bg-white text-danger fw-bold font-mono-num px-2 py-1">Action Required</span>
                </div>
                <div class="card-body p-2" style="max-height: 220px; overflow-y: auto;">
                    <div class="d-flex flex-column gap-2">
                        ${dueCallbacks.map(cb => {
                            const isOverdue = cb.is_overdue || cb.time_status === 'OVERDUE';
                            const badge = isOverdue
                                ? `<span class="badge bg-danger text-white py-1 px-2"><i class="bi bi-exclamation-triangle-fill me-1"></i>OVERDUE (${Math.abs(cb.diff_minutes || 0)}m late)</span>`
                                : `<span class="badge bg-warning text-dark py-1 px-2 fw-bold"><i class="bi bi-clock-fill me-1"></i>DUE NOW</span>`;

                            return `
                                <div class="p-2.5 rounded-2 border ${isOverdue ? 'border-danger bg-danger-subtle' : 'border-warning bg-warning-subtle'} d-flex flex-wrap justify-content-between align-items-center gap-2">
                                    <div class="d-flex align-items-center gap-2.5">
                                        <span class="p-2 rounded bg-white border fs-5 text-danger">
                                            <i class="bi bi-telephone-outbound-fill"></i>
                                        </span>
                                        <div>
                                            <div class="d-flex align-items-center gap-2 flex-wrap">
                                                <span class="fw-bold text-dark fs-7">${escapeHtml(cb.customer_name)}</span>
                                                <a href="tel:${escapeHtml(cb.phone)}" class="badge bg-white text-dark border font-mono-num text-decoration-none">
                                                    <i class="bi bi-telephone me-1 text-success"></i>${escapeHtml(cb.phone)}
                                                </a>
                                                ${cb.inquiry_number ? `<span class="badge bg-white text-muted border font-mono-num"><i class="bi bi-link-45deg"></i>${escapeHtml(cb.inquiry_number)}</span>` : ''}
                                                ${badge}
                                            </div>
                                            <div class="small text-secondary mt-0.5">
                                                <strong>Reason:</strong> ${escapeHtml(cb.reason || 'Customer Busy')}
                                                ${cb.notes ? `<span class="ms-1 text-dark">&bull; <em>"${escapeHtml(cb.notes)}"</em></span>` : ''}
                                                <span class="ms-2 text-muted font-mono-num"><i class="bi bi-clock me-1"></i>Window: ${cb.scheduled_formatted || '-'}</span>
                                            </div>
                                        </div>
                                    </div>
                                    <div class="d-flex align-items-center gap-1.5 ms-auto">
                                        <a href="tel:${escapeHtml(cb.phone)}" class="btn btn-sm btn-success py-1 px-2.5 fw-semibold">
                                            <i class="bi bi-telephone-fill me-1"></i>Call Now
                                        </a>
                                        <button type="button" class="btn btn-sm btn-outline-primary py-1 px-2 fw-semibold" onclick="openCompleteCallbackModal(${cb.id})">
                                            <i class="bi bi-check2 me-1"></i>Log Outcome
                                        </button>
                                        <button type="button" class="btn btn-sm btn-outline-secondary py-1 px-2 fw-semibold" onclick="openRescheduleModal(${cb.id})">
                                            <i class="bi bi-clock-history me-1"></i>Reschedule
                                        </button>
                                    </div>
                                </div>
                            `;
                        }).join('')}
                    </div>
                </div>
            </div>
        `;
    } catch (err) {
        console.warn('Failed to load due callback alerts:', err);
    }
}

async function openScheduleCallbackModal(inquiryId, inqNum, custName, phone) {
    const modalEl = document.getElementById('scheduleCallbackModal');
    if (!modalEl) return;

    // Reset form
    const form = document.getElementById('scheduleCallbackForm');
    if (form) form.reset();

    // Default time now + 30 mins
    const defaultTime = new Date();
    defaultTime.setMinutes(defaultTime.getMinutes() + 30);
    const timeInput = document.getElementById('cbScheduledTime');
    if (timeInput) timeInput.value = formatDateTimeLocal(defaultTime);

    const idInput = document.getElementById('cbInquiryId');
    const nameInput = document.getElementById('cbCustomerName');
    const phoneInput = document.getElementById('cbPhone');
    const reasonInput = document.getElementById('cbReason');
    const selectEl = document.getElementById('cbInquirySelect');

    if (reasonInput) reasonInput.value = 'Customer Busy';

    if (inquiryId) {
        if (idInput) idInput.value = inquiryId;
        if (nameInput) nameInput.value = custName || '';
        if (phoneInput) phoneInput.value = phone || '';
    } else {
        if (idInput) idInput.value = '';
        if (nameInput) nameInput.value = '';
        if (phoneInput) phoneInput.value = '';
    }

    // Populate recent inquiries into dropdown
    if (selectEl) {
        selectEl.innerHTML = '<option value="">-- Direct Customer Callback / Select Inquiry --</option>';
        try {
            const token = auth.token;
            const res = await fetch('/api/callcenter/inquiries?limit=30', {
                headers: { 'Authorization': `Bearer ${token}` }
            });
            if (res.ok) {
                const list = await res.json();
                if (Array.isArray(list)) {
                    list.forEach(item => {
                        const opt = document.createElement('option');
                        opt.value = item.id;
                        opt.dataset.inquiryNumber = item.inquiry_number;
                        opt.dataset.customerName = item.customer_name;
                        opt.dataset.phone = item.phone;
                        opt.textContent = `${item.inquiry_number} - ${item.customer_name} (${item.phone})`;
                        if (inquiryId && String(item.id) === String(inquiryId)) {
                            opt.selected = true;
                        }
                        selectEl.appendChild(opt);
                    });
                }
            }
        } catch (e) {
            console.warn('Could not populate inquiry select', e);
        }
    }

    const modal = new bootstrap.Modal(modalEl);
    modal.show();
}

function onInquirySelectChange(selectEl) {
    const selectedOpt = selectEl.options[selectEl.selectedIndex];
    const idInput = document.getElementById('cbInquiryId');
    const nameInput = document.getElementById('cbCustomerName');
    const phoneInput = document.getElementById('cbPhone');

    if (selectedOpt && selectedOpt.value) {
        if (idInput) idInput.value = selectedOpt.value;
        if (nameInput) nameInput.value = selectedOpt.dataset.customerName || '';
        if (phoneInput) phoneInput.value = selectedOpt.dataset.phone || '';
    } else {
        if (idInput) idInput.value = '';
    }
}

function setCallbackPresetMins(mins) {
    const d = new Date();
    d.setMinutes(d.getMinutes() + mins);
    const el = document.getElementById('cbScheduledTime');
    if (el) el.value = formatDateTimeLocal(d);
}

function setCallbackPresetTime(hour, min) {
    const d = new Date();
    d.setHours(hour, min, 0, 0);
    const el = document.getElementById('cbScheduledTime');
    if (el) el.value = formatDateTimeLocal(d);
}

function setCallbackPresetTomorrow(hour, min) {
    const d = new Date();
    d.setDate(d.getDate() + 1);
    d.setHours(hour, min, 0, 0);
    const el = document.getElementById('cbScheduledTime');
    if (el) el.value = formatDateTimeLocal(d);
}

function setCallbackReason(reason) {
    const el = document.getElementById('cbReason');
    if (el) el.value = reason;
}

async function handleScheduleCallbackSubmit(event) {
    event.preventDefault();
    const token = auth.token;
    const inquiryId = document.getElementById('cbInquiryId')?.value || null;
    const customerName = document.getElementById('cbCustomerName')?.value;
    const phone = document.getElementById('cbPhone')?.value;
    const scheduledTime = document.getElementById('cbScheduledTime')?.value;
    const reason = document.getElementById('cbReason')?.value || 'Customer Busy';
    const notes = document.getElementById('cbNotes')?.value || '';
    const priority = document.getElementById('cbPriority')?.value || 'normal';

    if (!customerName || !phone || !scheduledTime) {
        Toast.error('Please enter customer name, phone, and scheduled time');
        return;
    }

    try {
        const res = await fetch('/api/callcenter/callbacks', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${token}`
            },
            body: JSON.stringify({
                inquiry_id: inquiryId ? parseInt(inquiryId) : null,
                customer_name: customerName,
                phone: phone,
                scheduled_time: scheduledTime,
                reason: reason,
                notes: notes,
                priority: priority
            })
        });

        const data = await res.json();
        if (!res.ok || !data.success) {
            Toast.error(data.error || 'Failed to schedule callback');
            return;
        }

        Toast.success('Customer callback scheduled successfully');
        const modalEl = document.getElementById('scheduleCallbackModal');
        if (modalEl) bootstrap.Modal.getInstance(modalEl)?.hide();

        loadScheduledCallbacks();
        loadDueCallbackAlerts();
        loadDashboardStats();
        if (typeof loadInquiries === 'function') loadInquiries();
    } catch (err) {
        console.error('Error scheduling callback:', err);
        Toast.error('Failed to schedule callback');
    }
}

function openCompleteCallbackModal(cbId) {
    const cb = cachedCallbacks.find(c => c.id === cbId);
    const modalEl = document.getElementById('completeCallbackModal');
    if (!modalEl) return;

    document.getElementById('completeCbId').value = cbId;
    document.getElementById('completeOutcomeNotes').value = '';
    document.getElementById('completeInquiryStatus').value = '';

    const summaryEl = document.getElementById('completeCustomerSummary');
    if (summaryEl) {
        if (cb) {
            summaryEl.innerHTML = `
                <div><strong>Customer:</strong> ${escapeHtml(cb.customer_name)} &bull; <strong>Phone:</strong> ${escapeHtml(cb.phone)}</div>
                <div class="text-muted mt-0.5"><strong>Reason:</strong> ${escapeHtml(cb.reason || 'Customer Busy')} &bull; <strong>Scheduled:</strong> ${cb.scheduled_formatted || '-'}</div>
            `;
        } else {
            summaryEl.innerHTML = `<div>Completing Callback #${escapeHtml(String(cbId))}</div>`;
        }
    }

    const modal = new bootstrap.Modal(modalEl);
    modal.show();
}

async function handleCompleteCallbackSubmit(event) {
    event.preventDefault();
    const token = auth.token;
    const cbId = document.getElementById('completeCbId')?.value;
    const outcomeNotes = document.getElementById('completeOutcomeNotes')?.value;
    const updateInquiryStatus = document.getElementById('completeInquiryStatus')?.value;

    if (!outcomeNotes) {
        Toast.error('Please enter outcome notes from the call discussion');
        return;
    }

    try {
        const res = await fetch(`/api/callcenter/callbacks/${cbId}/complete`, {
            method: 'PUT',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${token}`
            },
            body: JSON.stringify({
                outcome_notes: outcomeNotes,
                update_inquiry_status: updateInquiryStatus || null
            })
        });

        const data = await res.json();
        if (!res.ok || !data.success) {
            Toast.error(data.error || 'Failed to complete callback');
            return;
        }

        Toast.success('Callback marked completed and outcome logged');
        const modalEl = document.getElementById('completeCallbackModal');
        if (modalEl) bootstrap.Modal.getInstance(modalEl)?.hide();

        loadScheduledCallbacks();
        loadDueCallbackAlerts();
        loadDashboardStats();
        if (typeof loadInquiries === 'function') loadInquiries();
    } catch (err) {
        console.error('Error completing callback:', err);
        Toast.error('Failed to mark callback completed');
    }
}

function openRescheduleModal(cbId) {
    const cb = cachedCallbacks.find(c => c.id === cbId);
    const modalEl = document.getElementById('rescheduleCallbackModal');
    if (!modalEl) return;

    document.getElementById('rescheduleCbId').value = cbId;
    const subtitleEl = document.getElementById('rescheduleModalSubtitle');
    if (subtitleEl && cb) {
        subtitleEl.textContent = `Rescheduling callback for ${cb.customer_name} (${cb.phone})`;
    }

    // Default time now + 30 mins
    const d = new Date();
    d.setMinutes(d.getMinutes() + 30);
    const timeEl = document.getElementById('rescheduleTime');
    if (timeEl) timeEl.value = formatDateTimeLocal(d);

    const reasonEl = document.getElementById('rescheduleReason');
    if (reasonEl) reasonEl.value = 'Customer still busy / Requested different time';

    const notesEl = document.getElementById('rescheduleNotes');
    if (notesEl) notesEl.value = '';

    const modal = new bootstrap.Modal(modalEl);
    modal.show();
}

function setReschedulePresetMins(mins) {
    const d = new Date();
    d.setMinutes(d.getMinutes() + mins);
    const el = document.getElementById('rescheduleTime');
    if (el) el.value = formatDateTimeLocal(d);
}

function setReschedulePresetTomorrow(hour, min) {
    const d = new Date();
    d.setDate(d.getDate() + 1);
    d.setHours(hour, min, 0, 0);
    const el = document.getElementById('rescheduleTime');
    if (el) el.value = formatDateTimeLocal(d);
}

async function handleRescheduleCallbackSubmit(event) {
    event.preventDefault();
    const token = auth.token;
    const cbId = document.getElementById('rescheduleCbId')?.value;
    const newTime = document.getElementById('rescheduleTime')?.value;
    const reason = document.getElementById('rescheduleReason')?.value;
    const notes = document.getElementById('rescheduleNotes')?.value;

    if (!newTime) {
        Toast.error('Please specify a new callback date & time');
        return;
    }

    try {
        const res = await fetch(`/api/callcenter/callbacks/${cbId}/reschedule`, {
            method: 'PUT',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${token}`
            },
            body: JSON.stringify({
                scheduled_time: newTime,
                reason: reason,
                notes: notes
            })
        });

        const data = await res.json();
        if (!res.ok || !data.success) {
            Toast.error(data.error || 'Failed to reschedule callback');
            return;
        }

        Toast.success('Callback window rescheduled successfully');
        const modalEl = document.getElementById('rescheduleCallbackModal');
        if (modalEl) bootstrap.Modal.getInstance(modalEl)?.hide();

        loadScheduledCallbacks();
        loadDueCallbackAlerts();
        if (typeof loadInquiries === 'function') loadInquiries();
    } catch (err) {
        console.error('Error rescheduling callback:', err);
        Toast.error('Failed to reschedule callback');
    }
}

async function cancelCallback(cbId) {
    Modal.confirm(
        'Cancel Scheduled Callback',
        'Are you sure you want to cancel this scheduled customer callback window?',
        async () => {
            try {
                const token = auth.token;
                const res = await fetch(`/api/callcenter/callbacks/${cbId}`, {
                    method: 'DELETE',
                    headers: { 'Authorization': `Bearer ${token}` }
                });
                const data = await res.json();
                if (!res.ok || !data.success) {
                    Toast.error(data.error || 'Failed to cancel callback');
                    return;
                }
                Toast.success('Callback cancelled');
                loadScheduledCallbacks();
                loadDueCallbackAlerts();
            } catch (err) {
                Toast.error('Failed to cancel callback');
            }
        }
    );
}

function openEditCallbackModal(cbId) {
    const cb = cachedCallbacks.find(c => c.id === cbId);
    const modalEl = document.getElementById('editCallbackModal');
    if (!modalEl) return;

    document.getElementById('editCbId').value = cbId;
    if (cb) {
        if (document.getElementById('editCbCustomerName')) document.getElementById('editCbCustomerName').value = cb.customer_name || '';
        if (document.getElementById('editCbPhone')) document.getElementById('editCbPhone').value = cb.phone || '';
        if (document.getElementById('editCbScheduledTime') && cb.scheduled_time) {
            const dt = new Date(cb.scheduled_time);
            document.getElementById('editCbScheduledTime').value = formatDateTimeLocal(dt);
        }
        if (document.getElementById('editCbReason')) document.getElementById('editCbReason').value = cb.reason || 'Customer Busy';
        if (document.getElementById('editCbNotes')) document.getElementById('editCbNotes').value = cb.notes || '';
        if (document.getElementById('editCbPriority')) document.getElementById('editCbPriority').value = cb.priority || 'normal';
        if (document.getElementById('editCbStatus')) document.getElementById('editCbStatus').value = cb.status || 'scheduled';
    }

    const modal = new bootstrap.Modal(modalEl);
    modal.show();
}

async function handleEditCallbackSubmit(event) {
    event.preventDefault();
    const token = auth.token;
    const cbId = document.getElementById('editCbId')?.value;
    const customer_name = document.getElementById('editCbCustomerName')?.value;
    const phone = document.getElementById('editCbPhone')?.value;
    const scheduled_time = document.getElementById('editCbScheduledTime')?.value;
    const reason = document.getElementById('editCbReason')?.value;
    const notes = document.getElementById('editCbNotes')?.value;
    const priority = document.getElementById('editCbPriority')?.value;
    const status = document.getElementById('editCbStatus')?.value;

    try {
        const res = await fetch(`/api/callcenter/callbacks/${cbId}`, {
            method: 'PUT',
            headers: {
                'Content-Type': 'application/json',
                'Authorization': `Bearer ${token}`
            },
            body: JSON.stringify({
                customer_name,
                phone,
                scheduled_time,
                reason,
                notes,
                priority,
                status
            })
        });

        const data = await res.json();
        if (!res.ok || !data.success) {
            Toast.error(data.error || 'Failed to update callback');
            return;
        }

        Toast.success('Callback record updated successfully');
        const modalEl = document.getElementById('editCallbackModal');
        if (modalEl) bootstrap.Modal.getInstance(modalEl)?.hide();

        loadScheduledCallbacks();
        loadDueCallbackAlerts();
        if (typeof loadInquiries === 'function') loadInquiries();
    } catch (err) {
        console.error('Error updating callback:', err);
        Toast.error('Failed to update callback');
    }
}

function openScheduleCallbackFromInquiry(inquiryId, inqNum, custName, phone) {
    openScheduleCallbackModal(inquiryId, inqNum, custName, phone);
}

// Window object exports
window.filterCallbacks = filterCallbacks;
window.loadScheduledCallbacks = loadScheduledCallbacks;
window.loadDueCallbackAlerts = loadDueCallbackAlerts;
window.openScheduleCallbackModal = openScheduleCallbackModal;
window.onInquirySelectChange = onInquirySelectChange;
window.setCallbackPresetMins = setCallbackPresetMins;
window.setCallbackPresetTime = setCallbackPresetTime;
window.setCallbackPresetTomorrow = setCallbackPresetTomorrow;
window.setCallbackReason = setCallbackReason;
window.handleScheduleCallbackSubmit = handleScheduleCallbackSubmit;
window.openCompleteCallbackModal = openCompleteCallbackModal;
window.handleCompleteCallbackSubmit = handleCompleteCallbackSubmit;
window.openRescheduleModal = openRescheduleModal;
window.setReschedulePresetMins = setReschedulePresetMins;
window.setReschedulePresetTomorrow = setReschedulePresetTomorrow;
window.handleRescheduleCallbackSubmit = handleRescheduleCallbackSubmit;
window.openEditCallbackModal = openEditCallbackModal;
window.handleEditCallbackSubmit = handleEditCallbackSubmit;
window.cancelCallback = cancelCallback;
window.openScheduleCallbackFromInquiry = openScheduleCallbackFromInquiry;


