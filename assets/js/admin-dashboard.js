/* ========================================
   Admin Dashboard JavaScript
   ======================================== */

// Protect page - only admin can access
auth.protectPage(['admin']);

// Update user info in header
// Initial event listener removed to avoid redundancy with inline script in dashboard.html

// Leads by Stage Chart
// Leads by Stage Chart
function initLeadsChart(chartData) {
    const ctx = document.getElementById('leadsChart');
    if (!ctx) return;

    if (window.leadsChartInstance) window.leadsChartInstance.destroy();

    const labels = chartData?.labels || ['No Data'];
    const indigoShades = [
        'rgba(79, 70, 229, 0.90)',
        'rgba(79, 70, 229, 0.65)',
        'rgba(79, 70, 229, 0.40)',
        'rgba(79, 70, 229, 0.20)'
    ];

    const styledDatasets = (chartData?.datasets || [{
        label: 'Inquiries',
        data: [0, 0, 0, 0, 0, 0, 0]
    }]).map((ds, idx) => ({
        ...ds,
        backgroundColor: indigoShades[idx % indigoShades.length],
        borderRadius: 4
    }));

    window.leadsChartInstance = new Chart(ctx, {
        type: 'bar',
        data: {
            labels: labels,
            datasets: styledDatasets
        },
        options: {
            responsive: true,
            maintainAspectRatio: true,
            animation: false,
            plugins: {
                legend: {
                    position: 'bottom',
                    labels: {
                        usePointStyle: true,
                        boxWidth: 8,
                        padding: 12,
                        font: { size: 11, family: "'Inter', sans-serif" }
                    }
                },
                tooltip: {
                    backgroundColor: 'rgba(15, 23, 42, 0.9)',
                    padding: 10,
                    cornerRadius: 6
                }
            },
            scales: {
                x: {
                    grid: { display: false },
                    ticks: { font: { size: 11 } }
                },
                y: {
                    beginAtZero: true,
                    grid: { color: 'rgba(226, 232, 240, 0.6)' },
                    ticks: { font: { size: 11 } }
                }
            }
        }
    });
}

// OLT Status Chart
function initOLTChart(chartData) {
    const ctx = document.getElementById('oltChart');
    if (!ctx) return;

    if (window.oltChartInstance) window.oltChartInstance.destroy();

    const labels = chartData?.labels || ['Online', 'Offline', 'Maintenance'];
    const data = chartData?.data || [1, 0, 0];
    const bgColors = chartData?.colors || [
        'rgba(79, 70, 229, 0.90)',
        'rgba(79, 70, 229, 0.45)',
        'rgba(148, 163, 184, 0.50)'
    ];

    window.oltChartInstance = new Chart(ctx, {
        type: 'doughnut',
        data: {
            labels: labels,
            datasets: [{
                data: data,
                backgroundColor: bgColors,
                borderWidth: 1,
                borderColor: '#ffffff'
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: true,
            animation: false,
            plugins: {
                legend: {
                    position: 'bottom',
                    labels: {
                        usePointStyle: true,
                        padding: 15
                    }
                }
            }
        }
    });
}

// Simulate real-time updates


// Export data functionality
function exportData(type) {
    Toast.info(`Exporting ${type} data...`, 2000);

    // Simulate export delay
    setTimeout(() => {
        Toast.success(`${type} data exported successfully!`, 3000);
    }, 1500);
}

// Quick actions
function createUser() {
    window.location.href = 'users.html?action=create';
}

function addPlan() {
    window.location.href = 'plans.html?action=create';
}

function addOLT() {
    window.location.href = 'olts.html?action=create';
}

// Refresh dashboard data
function refreshDashboard() {
    Toast.info('Refreshing dashboard...', 2000);

    // Simulate API call
    setTimeout(() => {
        Toast.success('Dashboard updated!', 2000);

        // Animate KPI cards
        document.querySelectorAll('.kpi-card').forEach((card, index) => {
            setTimeout(() => {
                card.style.animation = 'none';
                setTimeout(() => {
                    card.style.animation = 'pulse 0.5s ease';
                }, 10);
            }, index * 100);
        });
    }, 1000);
}

// Add pulse animation
if (!document.getElementById('pulse-anim-style')) {
    const pulseStyle = document.createElement('style');
    pulseStyle.id = 'pulse-anim-style';
    pulseStyle.textContent = `
        @keyframes pulse {
            0%, 100% { transform: scale(1); }
            50% { transform: scale(1.05); }
        }
    `;
    document.head.appendChild(pulseStyle);
}
