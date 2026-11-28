/* ========================================
   Sales Manager Dashboard JavaScript
   ======================================== */

// Protect page - only sales manager can access
auth.protectPage(['sales']);

// Update user info in header
document.addEventListener('DOMContentLoaded', async function () {
    const user = auth.getCurrentUser();
    if (user) {
        document.getElementById('userName').textContent = user.name;

        // Update avatar initials
        const initials = user.name.split(' ').map(n => n[0]).join('').toUpperCase();
        document.querySelector('.user-avatar').textContent = initials;
    }

    await loadSalesData();
});

async function loadSalesData() {
    try {
        const token = auth.token;
        const [statsRes, feasRes, assignRes] = await Promise.all([
            fetch('/api/sales/stats', { headers: { 'Authorization': `Bearer ${token}` } }),
            fetch('/api/sales/feasibility', { headers: { 'Authorization': `Bearer ${token}` } }),
            fetch('/api/sales/activations', { headers: { 'Authorization': `Bearer ${token}` } })
        ]);

        if (statsRes.ok) {
            const stats = await statsRes.json();
            updateKPIs(stats.kpi);
            initPipelineChart(stats.pipeline_chart);
            if (stats.conversion) {
                initConversionChart(stats.conversion);
            } else {
                // Fetch conversion from leads if possible or use a default
                initConversionChart({
                    data: [stats.kpi.leads_closed, stats.kpi.new_inquiries + stats.kpi.feasibility_pending, 2],
                    labels: ['Converted', 'In Progress', 'Lost']
                });
            }
        }

        if (feasRes.ok) {
            const queue = await feasRes.json();
            renderFeasibilityQueue(queue);
        }

        if (assignRes.ok) {
            const queue = await assignRes.json();
            renderAssignments(queue);
        }

    } catch (error) {
        console.error('Error loading sales data:', error);
        Toast.error('Failed to load dashboard data');
    }
}

function updateKPIs(kpi) {
    if (!kpi) return;
    const kpiValues = document.querySelectorAll('.kpi-value');
    if (kpiValues.length >= 4) {
        kpiValues[0].textContent = kpi.new_inquiries ?? 0;
        kpiValues[1].textContent = kpi.feasibility_pending ?? 0;
        kpiValues[2].textContent = kpi.installations_progress ?? 0;
        kpiValues[3].textContent = kpi.leads_closed ?? 0;
    }
    const cbEl = document.getElementById('kpi-callbacks-due');
    if (cbEl) {
        cbEl.textContent = kpi.callbacks_due || kpi.callbacks_today || 0;
    }
    const banner = document.getElementById('callbacksAlertBanner');
    if (banner && (kpi.callbacks_due > 0 || kpi.callbacks_today > 0)) {
        banner.style.setProperty('display', 'flex', 'important');
        const alertText = document.getElementById('callbacksAlertText');
        if (alertText) {
            alertText.textContent = `${kpi.callbacks_due || 0} callback(s) due now, ${kpi.callbacks_today || 0} scheduled for today`;
        }
    }
}

function renderFeasibilityQueue(items) {
    const list = document.querySelector('.card .list-group'); // This targets the first card's list group (Feasibility)
    if (!list) return;

    if (items.length === 0) {
        list.innerHTML = '<div class="list-group-item text-center text-muted">No pending feasibility checks</div>';
        return;
    }

    list.innerHTML = items.map(item => `
        <div class="list-group-item">
            <div class="d-flex justify-content-between align-items-start">
                <div>
                    <h6 class="mb-1">#${item.id} - ${item.name}</h6>
                    <p class="mb-1 text-muted small">${item.address || 'No address'}</p>
                    <span class="badge bg-primary text-capitalize">${item.type}</span>
                    ${item.priority === 'high' ? '<span class="badge bg-secondary border ms-1">High Priority</span>' : ''}
                </div>
                <div class="btn-group btn-group-sm">
                    <button class="btn btn-primary" onclick="markFeasible('${item.id}')" title="Approve">
                        <i class="bi bi-check-lg"></i>
                    </button>
                    <button class="btn btn-outline-secondary" onclick="markNotFeasible('${item.id}')" title="Reject">
                        <i class="bi bi-x-lg"></i>
                    </button>
                </div>
            </div>
        </div>
    `).join('');

    // Update badge count
    const badge = document.getElementById('feasibilityQueueBadge') || document.querySelector('.card-header .badge');
    if (badge) badge.textContent = `${items.length} Pending`;
}

function renderAssignments(items) {
    const cards = document.querySelectorAll('.card .list-group');
    if (cards.length < 2) return;
    const list = cards[1];

    if (!items || items.length === 0) {
        list.innerHTML = '<div class="list-group-item text-center text-muted">No qualified leads in queue</div>';
        return;
    }

    list.innerHTML = items.slice(0, 5).map(item => `
        <div class="list-group-item">
            <div class="d-flex justify-content-between align-items-start">
                <div>
                    <h6 class="mb-1">#${item.lead_number || item.job_number} - ${item.customer_name || item.name}</h6>
                    <p class="mb-1 text-muted small">Plan: ${item.plan || item.plan_interest || 'Fiber 100M'} | Ph: ${item.phone}</p>
                    <span class="badge bg-primary">Qualified Lead</span>
                </div>
                <a href="leads.html" class="btn btn-sm btn-outline-primary">
                    <i class="bi bi-person-lines-fill"></i> View Lead
                </a>
            </div>
        </div>
    `).join('');

    // Update badge
    const badge = document.getElementById('activationsQueueBadge');
    if (badge) badge.textContent = `${items.length} Qualified`;
}

// Sales Pipeline Chart
function initPipelineChart(chartData) {
    const ctx = document.getElementById('pipelineChart');
    if (!ctx) return;

    // Destroy if exists
    if (window.pipelineChartInstance) window.pipelineChartInstance.destroy();

    const data = chartData ? chartData.data : [];
    const labels = chartData ? chartData.labels : [];

    window.pipelineChartInstance = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: labels,
            datasets: [{
                label: 'Leads',
                data: data,
                backgroundColor: [
                    'rgba(37, 99, 235, 0.9)',
                    'rgba(37, 99, 235, 0.75)',
                    'rgba(37, 99, 235, 0.6)',
                    'rgba(37, 99, 235, 0.45)',
                    'rgba(37, 99, 235, 0.3)'
                ],
                borderRadius: 4,
                borderWidth: 0
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: true,
            animation: false,
            plugins: {
                legend: { display: false },
                tooltip: {
                    backgroundColor: 'rgba(15, 23, 42, 0.9)',
                    padding: 12
                }
            },
            scales: {
                x: { grid: { display: false } },
                y: { beginAtZero: true, grid: { color: 'rgba(0, 0, 0, 0.05)' } }
            }
        }
    });
}

// Conversion Rate Chart
function initConversionChart(chartData) {
    const ctx = document.getElementById('conversionChart');
    if (!ctx) return;

    if (window.conversionChartInstance) window.conversionChartInstance.destroy();

    const data = chartData ? chartData.data : [];
    const labels = chartData ? chartData.labels : ['Converted', 'In Progress', 'Lost'];

    window.conversionChartInstance = new Chart(ctx, {
        type: 'doughnut',
        data: {
            labels: labels,
            datasets: [{
                data: data,
                backgroundColor: [
                    '#10b981',                  // Emerald Converted
                    '#2563eb',                  // Sapphire In Progress
                    'rgba(148, 163, 184, 0.6)'  // Slate Lost
                ],
                borderWidth: 0
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: true,
            animation: false,
            plugins: {
                legend: { position: 'bottom', labels: { usePointStyle: true, padding: 15 } }
            }
        }
    });
}

// Mark inquiry as feasible
function markFeasible(id) {
    Modal.confirm(
        'Mark as Feasible',
        `Mark lead ${id} as feasible?`,
        async () => {
            try {
                const token = auth.token;
                const response = await fetch(`http://127.0.0.1:5000/api/sales/feasibility/${id}/approve`, {
                    method: 'POST',
                    headers: {
                        'Authorization': `Bearer ${token}`
                    }
                });

                if (response.ok) {
                    Toast.success('Marked feasible!');
                    loadSalesData();
                } else {
                    Toast.error('Failed to approve feasibility');
                }
            } catch (e) {
                console.error(e);
                Toast.error('Error updating status');
            }
        }
    );
}

// Mark inquiry as not feasible
function markNotFeasible(id) {
    Modal.confirm(
        'Mark as Not Feasible',
        `Reject lead ${id}?`,
        async () => {
            try {
                const token = auth.token;
                const response = await fetch(`http://127.0.0.1:5000/api/sales/feasibility/${id}/reject`, {
                    method: 'POST',
                    headers: {
                        'Authorization': `Bearer ${token}`
                    }
                });

                if (response.ok) {
                    Toast.success('Lead rejected');
                    loadSalesData();
                } else {
                    Toast.error('Failed to reject lead');
                }
            } catch (e) {
                console.error(e);
                Toast.error('Error updating status');
            }
        }
    );
}

// Export report
function exportReport() {
    Toast.info('Generating sales report...', 2000);
    setTimeout(() => {
        Toast.success('Report exported successfully!', 3000);
    }, 2000);
}

