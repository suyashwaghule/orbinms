auth.protectPage(['network']);

let poolsCache = [];
let allSubPools = [];
let allOlts = [];
let allSwitches = [];
let allMikrotikCCR = [];
let allServers = [];

let activeSubPoolHostData = null;
let currentSpHostFilter = 'ALL';
let pendingDeleteSubPoolId = null;

let activeParentPoolHostData = null;
let currentPpHostFilter = 'ALL';

let selectedSpHostIps = new Set();
let activeAssignIpsList = [];

let allAvailableIPs = [];
let filteredAvailableIPs = [];
let availableCurrentPage = 1;
let availablePageSize = 50;

document.addEventListener('DOMContentLoaded', async function () {
    if (window.OrbiModuleSubnav) OrbiModuleSubnav.render('ipamSubnavMount', 'ipam', 'pools');
    const user = auth.getCurrentUser();
    if (user) {
        document.getElementById('userName').textContent = user.name;
        const initials = user.name.split(' ').map(n => n[0]).join('').toUpperCase();
        const _av = document.querySelector('.user-avatar'); if (_av) { _av.textContent = initials; _av.setAttribute('aria-label', initials + ' - Account Menu'); }
    }

    initViewPreferences();

    await loadIPPools();
    await loadSubPools();
    await loadAllocations();
    await loadAvailableIPs();
    await loadCustomers();
    await loadDevicesForAssignment();

    // Reload available IPs when user clicks the tab
    const availTab = document.getElementById('available-tab');
    if (availTab) {
        availTab.addEventListener('shown.bs.tab', () => {
            loadAvailableIPs();
        });
    }

    // Real-Time WebSocket Push Integration
    try {
        const socket = (typeof initSocketIO === 'function')
            ? initSocketIO(() => console.log('[WebSockets] IPAM Real-Time Connected'))
            : (typeof io !== 'undefined' ? io(window.location.origin, {
                transports: ['polling', 'websocket'],
                reconnection: true,
                reconnectionAttempts: 5,
                reconnectionDelay: 3000,
                timeout: 10000
            }) : null);
        if (socket) {
            socket.on('connect', () => console.log('[WebSockets] IPAM Real-Time Connected'));
            socket.on('connect_error', (err) => console.warn('IPAM Socket.IO notice (will retry):', err && err.message ? err.message : err));
            socket.on('new_alarm', () => { loadIPPools(); loadSubPools(); loadAllocations(); });
            socket.on('alarm_resolved', () => { loadIPPools(); loadSubPools(); loadAllocations(); });
        }
    } catch (sockErr) {
        console.warn('SocketIO init warning:', sockErr);
    }

    document.getElementById('addPoolForm')?.addEventListener('submit', handleAddPool);
    document.getElementById('editPoolForm')?.addEventListener('submit', handleEditPool);
    document.getElementById('allocateIPForm')?.addEventListener('submit', handleAllocateIP);
    document.getElementById('subPoolForm')?.addEventListener('submit', handleSaveSubPool);
    document.getElementById('assignSubPoolIpForm')?.addEventListener('submit', handleSaveSubPoolIpAssignment);
});

// -------------------------------------------------------------------------
// View Preferences (Grid vs Table)
// -------------------------------------------------------------------------
function initViewPreferences() {
    const savedPoolView = localStorage.getItem('ipam_pool_view') || 'grid';
    setPoolView(savedPoolView);

    const savedSpView = localStorage.getItem('ipam_subpool_view') || 'grid';
    setSubPoolView(savedSpView);
}

function setPoolView(view) {
    const gridEl = document.getElementById('poolsContainer');
    const tableEl = document.getElementById('poolsTableWrap');
    const btnGrid = document.getElementById('btnPoolViewGrid');
    const btnTable = document.getElementById('btnPoolViewTable');
    if (view === 'table') {
        if (gridEl) gridEl.style.display = 'none';
        if (tableEl) tableEl.style.display = 'block';
        if (btnGrid) btnGrid.classList.remove('active');
        if (btnTable) btnTable.classList.add('active');
        localStorage.setItem('ipam_pool_view', 'table');
    } else {
        if (gridEl) gridEl.style.display = '';
        if (tableEl) tableEl.style.display = 'none';
        if (btnGrid) btnGrid.classList.add('active');
        if (btnTable) btnTable.classList.remove('active');
        localStorage.setItem('ipam_pool_view', 'grid');
    }
}

function setSubPoolView(view) {
    const gridEl = document.getElementById('subPoolsGridWrap');
    const tableEl = document.getElementById('subPoolsTableWrap');
    const btnGrid = document.getElementById('btnSpViewGrid');
    const btnTable = document.getElementById('btnSpViewTable');
    if (view === 'table') {
        if (gridEl) gridEl.style.display = 'none';
        if (tableEl) tableEl.style.display = 'block';
        if (btnGrid) btnGrid.classList.remove('active');
        if (btnTable) btnTable.classList.add('active');
        localStorage.setItem('ipam_subpool_view', 'table');
    } else {
        if (gridEl) gridEl.style.display = '';
        if (tableEl) tableEl.style.display = 'none';
        if (btnGrid) btnGrid.classList.add('active');
        if (btnTable) btnTable.classList.remove('active');
        localStorage.setItem('ipam_subpool_view', 'grid');
    }
}

// -------------------------------------------------------------------------
// Device Catalog Integration (OLT / Switch / MikroTik CCR / Server)
// -------------------------------------------------------------------------
function extractDeviceList(data) {
    if (!data) return [];
    if (Array.isArray(data)) return data;
    if (Array.isArray(data.items)) return data.items;
    if (Array.isArray(data.data)) return data.data;
    return [];
}

async function loadDevicesForAssignment() {
    try {
        const [resOlts, resSwitches, resMikrotik, resServers] = await Promise.all([
            fetch('/api/network/olts?limit=1000', { headers: { 'Authorization': `Bearer ${auth.token}` } }).catch(() => null),
            fetch('/api/network/switches', { headers: { 'Authorization': `Bearer ${auth.token}` } }).catch(() => null),
            fetch('/api/network/mikrotik-ccr', { headers: { 'Authorization': `Bearer ${auth.token}` } }).catch(() => null),
            fetch('/api/network/servers', { headers: { 'Authorization': `Bearer ${auth.token}` } }).catch(() => null)
        ]);

        if (resOlts && resOlts.ok) allOlts = extractDeviceList(await resOlts.json());
        if (resSwitches && resSwitches.ok) allSwitches = extractDeviceList(await resSwitches.json());
        if (resMikrotik && resMikrotik.ok) allMikrotikCCR = extractDeviceList(await resMikrotik.json());
        if (resServers && resServers.ok) allServers = extractDeviceList(await resServers.json());

        populateDeviceDropdowns();
    } catch (e) {
        console.error('Error loading devices for IPAM assignment:', e);
    }
}

function populateDeviceDropdowns() {
    const oltSelect = document.getElementById('asOltSelect');
    if (oltSelect) {
        const olts = extractDeviceList(allOlts);
        if (olts.length === 0) {
            oltSelect.innerHTML = '<option value="">-- No registered OLTs found (Type custom name) --</option>';
        } else {
            oltSelect.innerHTML = '<option value="">-- Choose OLT from system (' + olts.length + ' available) --</option>' +
                olts.map(o => `<option value="${o.id}" data-name="${escapeForAttr(o.name)}" data-ip="${escapeForAttr(o.ip_address || '')}">${escapeHtml(o.name)} (${escapeHtml(o.ip_address || 'No IP')}) - ${escapeHtml(o.model || 'OLT')}</option>`).join('');
        }
    }

    const swSelect = document.getElementById('asSwitchSelect');
    if (swSelect) {
        const switches = extractDeviceList(allSwitches);
        if (switches.length === 0) {
            swSelect.innerHTML = '<option value="">-- No registered Switches found (Type custom name) --</option>';
        } else {
            swSelect.innerHTML = '<option value="">-- Choose Switch from system (' + switches.length + ' available) --</option>' +
                switches.map(s => `<option value="${s.id}" data-name="${escapeForAttr(s.name)}" data-ip="${escapeForAttr(s.ip_address || '')}">${escapeHtml(s.name)} (${escapeHtml(s.ip_address || 'No IP')}) - ${escapeHtml(s.model || s.role || 'Switch')}</option>`).join('');
        }
    }

    const ccrSelect = document.getElementById('asMikrotikSelect');
    if (ccrSelect) {
        const ccrs = extractDeviceList(allMikrotikCCR);
        if (ccrs.length === 0) {
            ccrSelect.innerHTML = '<option value="">-- No registered MikroTik CCRs found (Type custom name) --</option>';
        } else {
            ccrSelect.innerHTML = '<option value="">-- Choose MikroTik CCR from system (' + ccrs.length + ' available) --</option>' +
                ccrs.map(c => `<option value="${c.id}" data-name="${escapeForAttr(c.name)}" data-ip="${escapeForAttr(c.ip_address || '')}">${escapeHtml(c.name)} (${escapeHtml(c.ip_address || 'No IP')}) - ${escapeHtml(c.model || 'CCR')}</option>`).join('');
        }
    }

    const srvSelect = document.getElementById('asServerSelect');
    if (srvSelect) {
        const srvs = extractDeviceList(allServers);
        if (srvs.length === 0) {
            srvSelect.innerHTML = '<option value="">-- No registered Servers found (Type custom name) --</option>';
        } else {
            srvSelect.innerHTML = '<option value="">-- Choose Server from system (' + srvs.length + ' available) --</option>' +
                srvs.map(srv => `<option value="${srv.id}" data-name="${escapeForAttr(srv.name)}" data-ip="${escapeForAttr(srv.ip_address || '')}">${escapeHtml(srv.name)} (${escapeHtml(srv.ip_address || 'No IP')}) - ${escapeHtml(srv.role || 'Server')}</option>`).join('');
        }
    }
}

function toggleCustomDeviceMode(targetType) {
    let boxId = '', textId = '', selectId = '', inputId = '';
    if (targetType === 'Switch') { boxId = 'asCustomSwitchBox'; textId = 'asSwitchToggleText'; selectId = 'asSwitchSelect'; inputId = 'asCustomSwitchInput'; }
    else if (targetType === 'MikroTik CCR') { boxId = 'asCustomMikrotikBox'; textId = 'asMikrotikToggleText'; selectId = 'asMikrotikSelect'; inputId = 'asCustomMikrotikInput'; }
    else if (targetType === 'OLT') { boxId = 'asCustomOltBox'; textId = 'asOltToggleText'; selectId = 'asOltSelect'; inputId = 'asCustomOltInput'; }
    else if (targetType === 'Server') { boxId = 'asCustomServerBox'; textId = 'asServerToggleText'; selectId = 'asServerSelect'; inputId = 'asCustomServerInput'; }

    const box = document.getElementById(boxId);
    const toggleText = document.getElementById(textId);
    const selectEl = document.getElementById(selectId);
    const inputEl = document.getElementById(inputId);

    if (!box) return;
    const isCustomVisible = box.style.display !== 'none';
    if (isCustomVisible) {
        box.style.display = 'none';
        if (selectEl) selectEl.style.display = 'block';
        if (toggleText) toggleText.textContent = 'Type Custom Name';
        if (selectEl && selectEl.selectedIndex > 0) {
            const opt = selectEl.options[selectEl.selectedIndex];
            const name = opt.getAttribute('data-name') || opt.text.split('(')[0].trim();
            if (document.getElementById('asIpAssignedTo')) document.getElementById('asIpAssignedTo').value = name;
        } else {
            if (document.getElementById('asIpAssignedTo')) document.getElementById('asIpAssignedTo').value = '';
        }
    } else {
        box.style.display = 'block';
        if (selectEl) { selectEl.style.display = 'none'; selectEl.selectedIndex = 0; }
        if (toggleText) toggleText.textContent = 'Choose from List';
        if (inputEl) {
            inputEl.focus();
            if (document.getElementById('asIpAssignedTo')) document.getElementById('asIpAssignedTo').value = inputEl.value.trim();
        }
    }
}

function onCustomDeviceInputChanged(targetType) {
    let inputId = '';
    if (targetType === 'Switch') inputId = 'asCustomSwitchInput';
    else if (targetType === 'MikroTik CCR') inputId = 'asCustomMikrotikInput';
    else if (targetType === 'OLT') inputId = 'asCustomOltInput';
    else if (targetType === 'Server') inputId = 'asCustomServerInput';

    const inputEl = document.getElementById(inputId);
    const assignedToEl = document.getElementById('asIpAssignedTo');
    if (inputEl && assignedToEl) {
        assignedToEl.value = inputEl.value.trim();
    }
    const devTypeSelect = document.getElementById('asIpDeviceType');
    if (devTypeSelect) devTypeSelect.value = targetType;
}

function selectAssignTargetType(type) {
    const hiddenInp = document.getElementById('asSelectedTargetType');
    if (hiddenInp) hiddenInp.value = type;

    document.querySelectorAll('.as-target-btn').forEach(btn => {
        if (btn.getAttribute('data-target') === type) {
            btn.classList.add('active', 'btn-primary');
            btn.classList.remove('btn-outline-primary');
        } else {
            btn.classList.remove('active', 'btn-primary');
            btn.classList.add('btn-outline-primary');
        }
    });

    const swWrap = document.getElementById('asSwitchWrap');
    const ccrWrap = document.getElementById('asMikrotikWrap');
    const oltWrap = document.getElementById('asOltWrap');
    const srvWrap = document.getElementById('asServerWrap');
    const devTypeSelect = document.getElementById('asIpDeviceType');

    if (swWrap) swWrap.style.display = (type === 'Switch') ? 'block' : 'none';
    if (ccrWrap) ccrWrap.style.display = (type === 'MikroTik CCR') ? 'block' : 'none';
    if (oltWrap) oltWrap.style.display = (type === 'OLT') ? 'block' : 'none';
    if (srvWrap) srvWrap.style.display = (type === 'Server') ? 'block' : 'none';

    if (devTypeSelect) {
        devTypeSelect.value = (type === 'OLT' || type === 'Switch' || type === 'MikroTik CCR' || type === 'Server') ? type : 'Switch';
    }

    // Sync asIpAssignedTo with active dropdown or custom input
    let activeSelect = null;
    let activeInput = null;
    let customBox = null;

    if (type === 'Switch') {
        activeSelect = document.getElementById('asSwitchSelect');
        activeInput = document.getElementById('asCustomSwitchInput');
        customBox = document.getElementById('asCustomSwitchBox');
    } else if (type === 'MikroTik CCR') {
        activeSelect = document.getElementById('asMikrotikSelect');
        activeInput = document.getElementById('asCustomMikrotikInput');
        customBox = document.getElementById('asCustomMikrotikBox');
    } else if (type === 'OLT') {
        activeSelect = document.getElementById('asOltSelect');
        activeInput = document.getElementById('asCustomOltInput');
        customBox = document.getElementById('asCustomOltBox');
    } else if (type === 'Server') {
        activeSelect = document.getElementById('asServerSelect');
        activeInput = document.getElementById('asCustomServerInput');
        customBox = document.getElementById('asCustomServerBox');
    }

    const assignedToEl = document.getElementById('asIpAssignedTo');
    if (customBox && customBox.style.display !== 'none' && activeInput) {
        if (assignedToEl) assignedToEl.value = activeInput.value.trim();
    } else if (activeSelect && activeSelect.selectedIndex > 0) {
        const opt = activeSelect.options[activeSelect.selectedIndex];
        const name = opt.getAttribute('data-name') || opt.text.split('(')[0].trim();
        if (assignedToEl) assignedToEl.value = name;
    } else if (assignedToEl) {
        assignedToEl.value = '';
    }
}

function onOltSelected() {
    const sel = document.getElementById('asOltSelect');
    const opt = sel ? sel.options[sel.selectedIndex] : null;
    const assignedToEl = document.getElementById('asIpAssignedTo');
    if (opt && opt.value) {
        const name = opt.getAttribute('data-name') || opt.text.split('(')[0].trim();
        if (assignedToEl) assignedToEl.value = name;
        const devTypeSelect = document.getElementById('asIpDeviceType');
        if (devTypeSelect) devTypeSelect.value = 'OLT';
        if (document.getElementById('asCustomOltInput')) document.getElementById('asCustomOltInput').value = '';
    } else if (assignedToEl) {
        assignedToEl.value = '';
    }
}

function onSwitchSelected() {
    const sel = document.getElementById('asSwitchSelect');
    const opt = sel ? sel.options[sel.selectedIndex] : null;
    const assignedToEl = document.getElementById('asIpAssignedTo');
    if (opt && opt.value) {
        const name = opt.getAttribute('data-name') || opt.text.split('(')[0].trim();
        if (assignedToEl) assignedToEl.value = name;
        const devTypeSelect = document.getElementById('asIpDeviceType');
        if (devTypeSelect) devTypeSelect.value = 'Switch';
        if (document.getElementById('asCustomSwitchInput')) document.getElementById('asCustomSwitchInput').value = '';
    } else if (assignedToEl) {
        assignedToEl.value = '';
    }
}

function onMikrotikSelected() {
    const sel = document.getElementById('asMikrotikSelect');
    const opt = sel ? sel.options[sel.selectedIndex] : null;
    const assignedToEl = document.getElementById('asIpAssignedTo');
    if (opt && opt.value) {
        const name = opt.getAttribute('data-name') || opt.text.split('(')[0].trim();
        if (assignedToEl) assignedToEl.value = name;
        const devTypeSelect = document.getElementById('asIpDeviceType');
        if (devTypeSelect) devTypeSelect.value = 'MikroTik CCR';
        if (document.getElementById('asCustomMikrotikInput')) document.getElementById('asCustomMikrotikInput').value = '';
    } else if (assignedToEl) {
        assignedToEl.value = '';
    }
}

function onServerSelected() {
    const sel = document.getElementById('asServerSelect');
    const opt = sel ? sel.options[sel.selectedIndex] : null;
    const assignedToEl = document.getElementById('asIpAssignedTo');
    if (opt && opt.value) {
        const name = opt.getAttribute('data-name') || opt.text.split('(')[0].trim();
        if (assignedToEl) assignedToEl.value = name;
        const devTypeSelect = document.getElementById('asIpDeviceType');
        if (devTypeSelect) devTypeSelect.value = 'Server';
        if (document.getElementById('asCustomServerInput')) document.getElementById('asCustomServerInput').value = '';
    } else if (assignedToEl) {
        assignedToEl.value = '';
    }
}

function onCustomerInputChanged() {
    const inp = document.getElementById('asCustomerInput');
    if (inp && inp.value) {
        document.getElementById('asIpAssignedTo').value = inp.value;
    }
}

async function loadCustomers() {
    try {
        const res = await fetch('/api/network/ipam/allocations', {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (!res.ok) return;
        const payload = await res.json();
        const list = Array.isArray(payload) ? payload : (payload.allocations || []);
        const seen = new Set();
        const options = [];
        list.forEach(a => {
            const label = (a.customer_name || a.assigned_to || '').trim();
            if (label && !seen.has(label.toLowerCase())) {
                seen.add(label.toLowerCase());
                options.push(`<option value="${escapeForAttr(label)}">`);
            }
        });
        const datalist = document.getElementById('customerOptions');
        if (datalist) {
            datalist.innerHTML = options.join('');
        }
    } catch (e) {
        console.error('Failed to load IPAM customer suggestions', e);
    }
}

// -------------------------------------------------------------------------
// IP Pools (Parent Pools) Controllers
// -------------------------------------------------------------------------
async function loadIPPools() {
    try {
        const token = auth.token;
        const res = await fetch('/api/network/ipam/pools', {
            headers: { 'Authorization': `Bearer ${token}` }
        });
        const pools = await res.json();
        poolsCache = pools || [];

        // Update summary KPI counters
        let totalIPs = 0, usedIPs = 0;
        pools.forEach(p => {
            totalIPs += (p.total_ips || 0);
            usedIPs += (p.used_ips || 0);
        });

        const elPools = document.getElementById('statTotalPools');
        const elTotal = document.getElementById('statTotalIps');
        const elUsed = document.getElementById('statAllocatedIps');
        const elAvail = document.getElementById('statAvailableIps');
        const poolBadge = document.getElementById('poolCountBadge');

        if (elPools) elPools.textContent = pools.length;
        if (elTotal) elTotal.textContent = totalIPs.toLocaleString();
        if (elUsed) elUsed.textContent = usedIPs.toLocaleString();
        if (elAvail) elAvail.textContent = (totalIPs - usedIPs).toLocaleString();
        if (poolBadge) poolBadge.textContent = `${pools.length} Pools`;

        // 1. Render Compact Pools Grid Cards
        const container = document.getElementById('poolsContainer');
        if (container) {
            if (!pools.length) {
                container.innerHTML = `<div class="col-12 text-center p-4 bg-white rounded border text-muted">No IP pools configured yet. Click "Add Pool" above to create one.</div>`;
            } else {
                container.innerHTML = pools.map(p => {
                    const total = p.total_ips || 0;
                    const used = p.used_ips || 0;
                    const available = Math.max(0, total - used);
                    const usage = total > 0 ? Math.round((used / total) * 100) : 0;
                    
                    let statusColor = 'success';
                    if (usage > 80) statusColor = 'danger';
                    else if (usage > 50) statusColor = 'warning';

                    const poolType = (p.pool_type || 'public').toLowerCase();
                    const poolClass = poolType === 'public' ? 'pool-public' : (poolType === 'private' ? 'pool-private' : 'pool-management');
                    const pillClass = poolType === 'public' ? 'pill-public' : (poolType === 'private' ? 'pill-private' : 'pill-management');

                    return `
                    <div class="col-12 col-md-6 col-xl-3">
                        <div class="ip-pool-mini-card ${poolClass} h-100" onclick="inspectParentPoolIps(${p.id})">
                            <div class="d-flex justify-content-between align-items-start mb-1.5">
                                <div class="text-truncate me-1">
                                    <strong class="text-dark d-block text-truncate" style="font-size: 0.85rem;" title="${escapeHtml(p.name)}">${escapeHtml(p.name)}</strong>
                                    <code class="text-muted" style="font-size: 0.72rem;">${p.cidr}</code>
                                </div>
                                <div class="d-flex align-items-center gap-1 flex-shrink-0">
                                    <span class="pool-type-pill ${pillClass}">${poolType}</span>
                                    <button class="btn-card-action text-primary" onclick="event.stopPropagation(); openCreateSubPoolModal(${p.id})" title="Create Sub-pool"><i class="bi bi-diagram-3"></i></button>
                                    <button class="btn-card-action" onclick="event.stopPropagation(); editPool(${p.id})" title="Edit"><i class="bi bi-pencil"></i></button>
                                    <button class="btn-card-action text-danger" onclick="event.stopPropagation(); deletePool(${p.id})" title="Delete"><i class="bi bi-trash"></i></button>
                                </div>
                            </div>

                            <div class="d-flex justify-content-between align-items-center mt-2 pt-1 border-top" style="font-size: 0.72rem;">
                                <div>
                                    <span class="text-muted">Total:</span> <strong class="text-dark">${total}</strong>
                                </div>
                                <div>
                                    <span class="text-muted">Used:</span> <strong class="text-success">${used}</strong>
                                </div>
                                <div>
                                    <span class="text-muted">Sub-Pools:</span> <strong class="text-primary">${p.sub_pools_count || 0}</strong>
                                </div>
                            </div>

                            <div class="progress mt-1.5" style="height: 4px; background: #f1f5f9; border-radius: 2px;">
                                <div class="progress-bar bg-${statusColor}" style="width: ${usage}%;"></div>
                            </div>
                            <div class="d-flex justify-content-between align-items-center mt-1" style="font-size: 0.68rem;">
                                <span class="text-muted">${usage}% utilized</span>
                                <span class="text-primary fw-semibold" style="cursor: pointer;"><i class="bi bi-search me-1"></i>All IPs (${total}) &rarr;</span>
                            </div>
                        </div>
                    </div>`;
                }).join('');
            }
        }

        // 2. Render IP Pools Table View
        const tableBody = document.getElementById('poolsTableBody');
        if (tableBody) {
            if (!pools.length) {
                tableBody.innerHTML = `<tr><td colspan="10" class="text-center p-4 text-muted">No IP pools configured yet.</td></tr>`;
            } else {
                tableBody.innerHTML = pools.map(p => {
                    const total = p.total_ips || 0;
                    const used = p.used_ips || 0;
                    const available = Math.max(0, total - used);
                    const usage = total > 0 ? Math.round((used / total) * 100) : 0;
                    let barColor = 'success';
                    if (usage > 80) barColor = 'danger';
                    else if (usage > 50) barColor = 'warning';

                    const poolType = (p.pool_type || 'public').toLowerCase();
                    const pillClass = poolType === 'public' ? 'pill-public' : (poolType === 'private' ? 'pill-private' : 'pill-management');

                    return `
                    <tr>
                        <td>
                            <strong class="text-dark d-block">${escapeHtml(p.name)}</strong>
                            <small class="text-muted">${escapeHtml(p.description || 'No description')}</small>
                        </td>
                        <td><code class="fw-bold fs-6 text-primary">${p.cidr}</code></td>
                        <td><code>${p.gateway || '-'}</code></td>
                        <td><span class="pool-type-pill ${pillClass}">${poolType}</span></td>
                        <td><span class="badge bg-primary-subtle text-primary border">${p.sub_pools_count || 0} sub-pools</span></td>
                        <td><span class="fw-bold text-dark font-monospace">${total.toLocaleString()}</span></td>
                        <td><span class="fw-bold text-success font-monospace">${used.toLocaleString()}</span></td>
                        <td><span class="fw-bold text-primary font-monospace">${available.toLocaleString()}</span></td>
                        <td>
                            <div class="d-flex justify-content-between align-items-center small mb-1">
                                <span class="text-muted">${usage}%</span>
                            </div>
                            <div class="progress" style="height: 5px;">
                                <div class="progress-bar bg-${barColor}" style="width: ${usage}%;"></div>
                            </div>
                        </td>
                        <td class="text-end pe-4">
                            <button class="btn btn-sm btn-outline-primary py-0.5 px-2 me-1" onclick="inspectParentPoolIps(${p.id})" title="Inspect All IPs in this Parent Pool">
                                <i class="bi bi-diagram-3 me-1"></i>All IPs
                            </button>
                            <button class="btn btn-sm btn-outline-success py-0.5 px-2 me-1" onclick="openCreateSubPoolModal(${p.id})" title="Create Sub-Pool">
                                <i class="bi bi-plus-lg"></i>
                            </button>
                            <button class="btn btn-sm btn-outline-secondary py-0.5 px-2 me-1" onclick="editPool(${p.id})" title="Edit Pool">
                                <i class="bi bi-pencil"></i>
                            </button>
                            <button class="btn btn-sm btn-outline-danger py-0.5 px-2" onclick="deletePool(${p.id})" title="Delete Pool">
                                <i class="bi bi-trash"></i>
                            </button>
                        </td>
                    </tr>`;
                }).join('');
            }
        }

        // 3. Populate modal dropdowns
        const poolSelect = document.getElementById('modalPoolSelect');
        if (poolSelect) {
            poolSelect.innerHTML = '<option value="">Choose IP pool</option>' +
                pools.map(p => `<option value="${p.id}">${p.name} (${p.total_ips - p.used_ips} available)</option>`).join('');
        }

        const spFilterSelect = document.getElementById('subPoolParentFilter');
        if (spFilterSelect) {
            const cur = spFilterSelect.value;
            spFilterSelect.innerHTML = '<option value="">All Parent Pools</option>' +
                pools.map(p => `<option value="${p.id}">${p.name} (${p.cidr})</option>`).join('');
            spFilterSelect.value = cur;
        }
        const spModalSelect = document.getElementById('spModalPoolSelect');
        if (spModalSelect) {
            const cur = spModalSelect.value;
            spModalSelect.innerHTML = '<option value="">Select Parent Pool</option>' +
                pools.map(p => `<option value="${p.id}">${p.name} (${p.cidr})</option>`).join('');
            spModalSelect.value = cur;
        }

    } catch (e) { console.error(e); }
}

async function handleAddPool(e) {
    e.preventDefault();
    const formData = new FormData(e.target);
    const data = Object.fromEntries(formData.entries());

    try {
        const res = await fetch('/api/network/ipam/pools', {
            method: 'POST',
            headers: {
                'Authorization': `Bearer ${auth.token}`,
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(data)
        });
        if (res.ok) {
            Toast.success('IP Pool added');
            bootstrap.Modal.getInstance(document.getElementById('addPoolModal')).hide();
            e.target.reset();
            await loadIPPools();
            await loadSubPools();
        } else {
            const err = await res.json();
            Toast.error(err.error || 'Failed to add pool');
        }
    } catch (e) { console.error(e); }
}

async function editPool(id) {
    try {
        const res = await fetch(`/api/network/ipam/pools/${id}`, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (res.ok) {
            const pool = await res.json();
            document.getElementById('editPoolId').value = pool.id;
            document.getElementById('editPoolName').value = pool.name;
            document.getElementById('editPoolCidr').value = pool.cidr;
            document.getElementById('editPoolGateway').value = pool.gateway || '';
            document.getElementById('editPoolType').value = pool.pool_type || 'public';
            document.getElementById('editPoolDesc').value = pool.description || '';

            const modal = new bootstrap.Modal(document.getElementById('editPoolModal'));
            modal.show();
        }
    } catch (e) { console.error(e); }
}

async function handleEditPool(e) {
    e.preventDefault();
    const formData = new FormData(e.target);
    const data = Object.fromEntries(formData.entries());
    const id = data.id;

    try {
        const res = await fetch(`/api/network/ipam/pools/${id}`, {
            method: 'PUT',
            headers: {
                'Authorization': `Bearer ${auth.token}`,
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(data)
        });
        if (res.ok) {
            Toast.success('Pool updated');
            bootstrap.Modal.getInstance(document.getElementById('editPoolModal')).hide();
            await loadIPPools();
        } else {
            Toast.error('Failed to update pool');
        }
    } catch (e) { console.error(e); }
}

async function deletePool(id) {
    if (confirm('Are you sure you want to delete this pool? All carved sub-pools and allocations will be affected.')) {
        try {
            const res = await fetch(`/api/network/ipam/pools/${id}`, {
                method: 'DELETE',
                headers: { 'Authorization': `Bearer ${auth.token}` }
            });
            if (res.ok) {
                Toast.success('Pool deleted');
                await loadIPPools();
                await loadSubPools();
            } else {
                const err = await res.json();
                Toast.error(err.error || 'Failed to delete');
            }
        } catch (e) { console.error(e); }
    }
}

function viewPool(id) {
    let pool = poolsCache.find(p => String(p.id) === String(id));
    if (!pool) {
        fetch(`/api/network/ipam/pools/${id}`, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        }).then(r => r.json()).then(p => {
            renderPoolModal(p);
        }).catch(err => console.error(err));
        return;
    }
    renderPoolModal(pool);
}

function renderPoolModal(pool) {
    if (!pool) return;
    document.getElementById('vPoolName').textContent = pool.name;
    document.getElementById('vPoolCidr').textContent = pool.cidr;
    document.getElementById('vPoolGateway').textContent = pool.gateway || 'Not Defined';
    document.getElementById('vPoolType').textContent = (pool.pool_type || pool.type || 'public').toUpperCase();
    document.getElementById('vPoolTotal').textContent = (pool.total_ips || 0).toLocaleString();
    document.getElementById('vPoolUsed').textContent = (pool.used_ips || 0).toLocaleString();
    const freeIps = Math.max(0, (pool.total_ips || 0) - (pool.used_ips || 0));
    document.getElementById('vPoolFree').textContent = freeIps.toLocaleString();
    const util = pool.total_ips > 0 ? Math.round((pool.used_ips / pool.total_ips) * 100) : 0;
    document.getElementById('vPoolUtil').textContent = `${util}%`;
    const bar = document.getElementById('vPoolBar');
    if (bar) bar.style.width = `${util}%`;
    document.getElementById('vPoolDesc').textContent = pool.description || 'No description provided';

    new bootstrap.Modal(document.getElementById('viewPoolModal')).show();
}

// -------------------------------------------------------------------------
// Parent Pool All Host IPs Diagnostics (Modal: parentPoolHostModal)
// -------------------------------------------------------------------------
async function inspectParentPoolIps(poolId) {
    try {
        const res = await fetch(`/api/network/ipam/pools/${poolId}/ips`, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (!res.ok) {
            const err = await res.json();
            Toast.error(err.error || 'Failed to load parent pool host IPs');
            return;
        }

        activeParentPoolHostData = await res.json();
        const pool = activeParentPoolHostData.pool;

        document.getElementById('ppHostModalTitle').textContent = `${pool.name} - All Host IPs`;
        const badge = document.getElementById('ppHostModalTypeBadge');
        if (badge) badge.textContent = (pool.pool_type || 'PUBLIC').toUpperCase();
        document.getElementById('ppHostModalSubtitle').textContent = `Subnet CIDR: ${pool.cidr} | Gateway: ${pool.gateway || 'None'}`;

        document.getElementById('ppHostStatTotal').textContent = activeParentPoolHostData.total_hosts || 0;
        document.getElementById('ppHostStatSubPools').textContent = activeParentPoolHostData.in_sub_pools || 0;
        document.getElementById('ppHostStatDirect').textContent = activeParentPoolHostData.direct_allocated || 0;
        document.getElementById('ppHostStatAvailable').textContent = activeParentPoolHostData.available_hosts || 0;

        const totalH = activeParentPoolHostData.total_hosts || 1;
        const usedH = (activeParentPoolHostData.in_sub_pools || 0) + (activeParentPoolHostData.direct_allocated || 0);
        const utilPct = Math.round((usedH / totalH) * 100);
        const bar = document.getElementById('ppHostStatBar');
        if (bar) bar.style.width = `${utilPct}%`;

        // Populate sub-pool select inside parent host modal
        const spSelect = document.getElementById('ppHostSubPoolSelect');
        if (spSelect) {
            const subPoolMap = {};
            (activeParentPoolHostData.ips || []).forEach(ip => {
                if (ip.sub_pool_id && ip.sub_pool_name) {
                    subPoolMap[ip.sub_pool_id] = ip.sub_pool_name;
                }
            });
            spSelect.innerHTML = '<option value="">All Sub-Pools</option>' +
                Object.entries(subPoolMap).map(([id, name]) => `<option value="${id}">${escapeHtml(name)}</option>`).join('');
        }

        currentPpHostFilter = 'ALL';
        document.getElementById('ppHostSearchInput').value = '';
        document.querySelectorAll('#ppFilterAll, #ppFilterSubPool, #ppFilterDirect, #ppFilterFree').forEach(b => b.classList.remove('active'));
        document.getElementById('ppFilterAll')?.classList.add('active');

        filterParentPoolHostTable();

        bootstrap.Modal.getOrCreateInstance(document.getElementById('parentPoolHostModal')).show();
    } catch (e) {
        console.error('inspectParentPoolIps error:', e);
        Toast.error('Network error loading parent pool IPs');
    }
}

function setPpHostFilter(mode, btn) {
    currentPpHostFilter = mode;
    document.querySelectorAll('#ppFilterAll, #ppFilterSubPool, #ppFilterDirect, #ppFilterFree').forEach(b => b.classList.remove('active'));
    if (btn) btn.classList.add('active');
    filterParentPoolHostTable();
}

function filterParentPoolHostTable() {
    if (!activeParentPoolHostData || !activeParentPoolHostData.ips) return;
    const query = (document.getElementById('ppHostSearchInput')?.value || '').trim().toLowerCase();
    const spFilter = document.getElementById('ppHostSubPoolSelect')?.value;
    const tbody = document.getElementById('ppHostTbody');
    if (!tbody) return;

    let filtered = activeParentPoolHostData.ips.filter(item => {
        let matchMode = true;
        if (currentPpHostFilter === 'SUBPOOL') {
            matchMode = item.in_sub_pool || item.status === 'sub_pool' || item.status === 'sub_pool_allocated';
        } else if (currentPpHostFilter === 'DIRECT') {
            matchMode = item.status === 'direct_allocated' || item.status === 'active';
        } else if (currentPpHostFilter === 'FREE') {
            matchMode = item.status === 'available';
        }

        const matchSp = !spFilter || String(item.sub_pool_id) === String(spFilter);

        const matchQuery = !query ||
            (item.ip_address && item.ip_address.toLowerCase().includes(query)) ||
            (item.sub_pool_name && item.sub_pool_name.toLowerCase().includes(query)) ||
            (item.sub_pool_purpose && item.sub_pool_purpose.toLowerCase().includes(query)) ||
            (item.assigned_to && item.assigned_to.toLowerCase().includes(query)) ||
            (item.customer_name && item.customer_name.toLowerCase().includes(query)) ||
            (item.device_type && item.device_type.toLowerCase().includes(query)) ||
            (item.description && item.description.toLowerCase().includes(query));

        return matchMode && matchSp && matchQuery;
    });

    if (!filtered.length) {
        tbody.innerHTML = `<tr><td colspan="7" class="text-center p-4 text-muted">No host addresses matched your filter.</td></tr>`;
        return;
    }

    tbody.innerHTML = filtered.map(ip => {
        let statusBadge = '';
        if (ip.in_sub_pool || ip.status === 'sub_pool' || ip.status === 'sub_pool_allocated') {
            statusBadge = `<span class="badge bg-purple-subtle text-purple border fw-semibold">In Sub-Pool</span>`;
        } else if (ip.status === 'direct_allocated' || ip.status === 'active') {
            statusBadge = `<span class="badge bg-primary-subtle text-primary border fw-semibold">Direct Allocated</span>`;
        } else if (ip.is_gateway || ip.status === 'gateway') {
            statusBadge = `<span class="badge bg-secondary-subtle text-secondary border border-secondary fw-semibold">Gateway</span>`;
        } else {
            statusBadge = `<span class="badge bg-success-subtle text-success border fw-semibold">Available Free</span>`;
        }

        const subPoolHtml = ip.sub_pool_name ?
            `<div><strong class="text-dark">${escapeHtml(ip.sub_pool_name)}</strong><span class="d-block small text-muted">${getPurposePillHtml(ip.sub_pool_purpose)}</span></div>` :
            `<span class="text-muted">-</span>`;

        const targetHtml = (ip.assigned_to || ip.customer_name) ?
            `<strong class="text-dark">${escapeHtml(ip.assigned_to || ip.customer_name)}</strong>` :
            (ip.sub_pool_name ? `<span class="text-muted small fst-italic">Carved in Subnet (${ip.sub_pool_cidr || ''})</span>` : `<span class="text-muted fst-italic">Unassigned</span>`);

        const deviceTypeBadge = ip.device_type ?
            `<span class="badge bg-light text-dark border">${escapeHtml(ip.device_type)}</span>` :
            `<span class="text-muted">-</span>`;

        let actionBtn = '';
        if (ip.sub_pool_id) {
            actionBtn = `<button class="btn btn-sm btn-outline-primary py-0.5 px-2" onclick="inspectSubPoolHostsFromParent(${ip.sub_pool_id})"><i class="bi bi-diagram-3 me-1"></i>Open Sub-Pool</button>`;
        } else if (ip.status === 'direct_allocated' || ip.status === 'active') {
            actionBtn = `<button class="btn btn-sm btn-outline-secondary py-0.5 px-2" onclick="releaseIP(${ip.allocation_id || 0}, '${ip.ip_address}')"><i class="bi bi-x-circle me-1"></i>Release</button>`;
        } else if (!ip.is_gateway) {
            actionBtn = `<button class="btn btn-sm btn-outline-success py-0.5 px-2" onclick="assignAvailableIP('${ip.ip_address}', '${activeParentPoolHostData.pool.id}')"><i class="bi bi-plus-circle me-1"></i>Allocate</button>`;
        }

        return `
        <tr class="${ip.status === 'sub_pool' ? 'table-purple-subtle' : (ip.status === 'direct_allocated' ? 'table-primary-subtle' : '')}">
            <td><code class="fw-bold fs-6 text-dark">${ip.ip_address}</code></td>
            <td>${statusBadge}</td>
            <td>${subPoolHtml}</td>
            <td>${targetHtml}</td>
            <td>${deviceTypeBadge}</td>
            <td><small class="text-muted">${escapeHtml(ip.description || '-')}</small></td>
            <td class="text-end pe-4">${actionBtn}</td>
        </tr>`;
    }).join('');
}

function inspectSubPoolHostsFromParent(subPoolId) {
    bootstrap.Modal.getInstance(document.getElementById('parentPoolHostModal'))?.hide();
    inspectSubPoolHosts(subPoolId);
}

// -------------------------------------------------------------------------
// Sub-Pools Controllers (Grid & Table Views)
// -------------------------------------------------------------------------
function escapeHtml(str) {
    if (!str) return '';
    return String(str).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function escapeForAttr(str) {
    if (!str) return '';
    return String(str).replace(/'/g, "\\'").replace(/"/g, '&quot;');
}

function getPurposePillHtml(purpose) {
    const p = (purpose || 'General').toLowerCase();
    let cls = 'purpose-custom';
    let icon = 'bi-tag';
    if (p.includes('customer') || p.includes('broadband') || p.includes('static')) {
        cls = 'purpose-broadband';
        icon = 'bi-person';
    } else if (p.includes('mgmt') || p.includes('management') || p.includes('olt') || p.includes('switch')) {
        cls = 'purpose-mgmt';
        icon = 'bi-hdd-network';
    } else if (p.includes('server') || p.includes('hosting')) {
        cls = 'purpose-servers';
        icon = 'bi-server';
    } else if (p.includes('nat')) {
        cls = 'purpose-nat';
        icon = 'bi-diagram-2';
    } else if (p.includes('infra') || p.includes('device') || p.includes('router') || p.includes('core')) {
        cls = 'purpose-infra';
        icon = 'bi-hdd-stack';
    } else if (p.includes('voip') || p.includes('voice') || p.includes('sip')) {
        cls = 'purpose-voip';
        icon = 'bi-telephone';
    } else if (p.includes('cctv') || p.includes('security') || p.includes('camera')) {
        cls = 'purpose-cctv';
        icon = 'bi-camera-video';
    }
    return `<span class="purpose-pill ${cls}"><i class="bi ${icon}"></i>${escapeHtml(purpose || 'General')}</span>`;
}

async function loadSubPools() {
    try {
        const res = await fetch('/api/network/ipam/sub-pools', {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (res.ok) {
            allSubPools = await res.json();
            filterSubPools();
        }
    } catch (e) {
        console.error('Failed to load sub-pools:', e);
    }
}

function renderSubPools(list) {
    const container = document.getElementById('subPoolsContainer');
    const tableBody = document.getElementById('subPoolsTableBody');

    // Render Card Grid View
    if (container) {
        if (!list.length) {
            container.innerHTML = `
                <div class="col-12 text-center p-5 bg-white rounded-3 border shadow-sm">
                    <i class="bi bi-diagram-3 fs-1 text-muted d-block mb-2"></i>
                    <h5 class="fw-bold text-dark mb-1">No Sub-Pools Found</h5>
                    <p class="text-muted small">Select a parent pool to allocate a subnet.</p>
                    <button class="btn btn-sm btn-primary mt-2" onclick="openCreateSubPoolModal()">
                        <i class="bi bi-plus-circle me-1"></i>Create First Sub-Pool
                    </button>
                </div>`;
        } else {
            container.innerHTML = list.map(sp => {
                const total = sp.total_ips || 0;
                const usable = sp.usable_ips !== undefined ? sp.usable_ips : total;
                const used = sp.used_ips || 0;
                const available = sp.available_ips !== undefined ? sp.available_ips : Math.max(0, usable - used);
                const util = sp.utilization !== undefined ? sp.utilization : (usable > 0 ? Math.round((used / usable) * 100) : 0);
                let barColor = 'primary';
                if (util > 80) barColor = 'danger';
                else if (util > 50) barColor = 'warning';

                return `
                <div class="col-12 col-md-6 col-xl-4">
                    <div class="subpool-card h-100">
                        <div class="d-flex justify-content-between align-items-start mb-2">
                            <div class="text-truncate me-2">
                                <h6 class="fw-bold text-dark mb-0 text-truncate" title="${escapeHtml(sp.name)}">${escapeHtml(sp.name)}</h6>
                                <small class="text-muted"><i class="bi bi-diagram-2 me-1"></i>${escapeHtml(sp.pool_name || 'Pool #' + sp.pool_id)}</small>
                            </div>
                            <div class="flex-shrink-0">${getPurposePillHtml(sp.purpose)}</div>
                        </div>

                        <div class="bg-light rounded p-2.5 my-2 border">
                            <div class="d-flex justify-content-between align-items-center mb-1">
                                <small class="text-muted fw-semibold">Subnet CIDR:</small>
                                <div>
                                    <code class="fw-bold text-dark fs-6">${sp.cidr}</code>
                                    <span class="badge bg-light text-secondary border font-monospace ms-1" style="font-size: 0.68rem;">${total} IPs (${usable} Usable)</span>
                                </div>
                            </div>
                            <div class="d-flex justify-content-between align-items-center mb-1">
                                <small class="text-muted fw-semibold">Usable Range:</small>
                                <span class="font-monospace text-primary" style="font-size: 0.72rem;">${sp.first_usable || '-'} - ${sp.last_usable || '-'}</span>
                            </div>
                            <div class="d-flex justify-content-between align-items-center mb-1">
                                <small class="text-muted fw-semibold">Gateway:</small>
                                <code class="text-primary">${sp.gateway || 'None'}</code>
                            </div>
                            <div class="d-flex justify-content-between align-items-center">
                                <small class="text-muted fw-semibold">VLAN Tag:</small>
                                <span class="badge bg-secondary-subtle text-secondary">${sp.vlan_id ? 'VLAN ' + sp.vlan_id : 'Untagged'}</span>
                            </div>
                        </div>

                        <!-- Utilization meter -->
                        <div class="mb-3">
                            <div class="d-flex justify-content-between align-items-center small mb-1" style="font-size: 0.75rem;">
                                <span class="text-muted fw-semibold">Host IP Allocation:</span>
                                <strong>${used} / ${usable} Usable Used <span class="text-muted">(${util}%)</span></strong>
                            </div>
                            <div class="progress" style="height: 5px; border-radius: 3px; background: #e2e8f0;">
                                <div class="progress-bar bg-${barColor}" style="width: ${util}%;"></div>
                            </div>
                        </div>

                        ${sp.description ? `<p class="small text-muted mb-3 text-truncate" title="${escapeHtml(sp.description)}"><i class="bi bi-info-circle me-1"></i>${escapeHtml(sp.description)}</p>` : ''}

                        <!-- Actions -->
                        <div class="d-flex justify-content-between align-items-center pt-2 border-top">
                            <button class="btn btn-sm btn-outline-primary px-2.5" onclick="inspectSubPoolHosts(${sp.id})" title="Inspect and assign individual host IPs">
                                <i class="bi bi-hdd-network me-1"></i>Inspect & Assign IPs
                            </button>
                            <div class="d-flex gap-1">
                                <button class="btn btn-sm btn-outline-secondary" onclick="editSubPool(${sp.id})" title="Edit Sub-pool">
                                    <i class="bi bi-pencil"></i>
                                </button>
                                <button class="btn btn-sm btn-outline-danger" onclick="confirmDeleteSubPool(${sp.id}, '${escapeForAttr(sp.name)}', '${sp.cidr}')" title="Delete Sub-pool">
                                    <i class="bi bi-trash"></i>
                                </button>
                            </div>
                        </div>
                    </div>
                </div>`;
            }).join('');
        }
    }

    // Render Table View
    if (tableBody) {
        if (!list.length) {
            tableBody.innerHTML = `<tr><td colspan="10" class="text-center p-4 text-muted">No sub-pools match current filters.</td></tr>`;
        } else {
            tableBody.innerHTML = list.map(sp => {
                const total = sp.total_ips || 0;
                const used = sp.used_ips || 0;
                const util = sp.utilization || (total > 0 ? Math.round((used / total) * 100) : 0);
                let barColor = 'primary';
                if (util > 80) barColor = 'danger';
                else if (util > 50) barColor = 'warning';

                return `
                <tr>
                    <td><strong class="text-dark">${escapeHtml(sp.name)}</strong></td>
                    <td><span class="text-muted">${escapeHtml(sp.pool_name || 'Pool #' + sp.pool_id)}</span></td>
                    <td><code class="fw-bold text-dark fs-6">${sp.cidr}</code></td>
                    <td>${getPurposePillHtml(sp.purpose)}</td>
                    <td><code>${sp.gateway || '-'}</code></td>
                    <td><span class="badge bg-secondary-subtle text-secondary">${sp.vlan_id ? 'VLAN ' + sp.vlan_id : 'Untagged'}</span></td>
                    <td><strong class="text-dark font-monospace">${used} / ${total}</strong></td>
                    <td>
                        <div class="d-flex justify-content-between align-items-center small mb-1">
                            <span class="text-muted">${util}%</span>
                        </div>
                        <div class="progress" style="height: 5px;">
                            <div class="progress-bar bg-${barColor}" style="width: ${util}%;"></div>
                        </div>
                    </td>
                    <td><small class="text-muted text-truncate d-inline-block" style="max-width: 150px;">${escapeHtml(sp.description || '-')}</small></td>
                    <td class="text-end pe-4">
                        <button class="btn btn-sm btn-outline-primary py-0.5 px-2 me-1" onclick="inspectSubPoolHosts(${sp.id})" title="Inspect & Assign IPs">
                            <i class="bi bi-hdd-network me-1"></i>Inspect IPs
                        </button>
                        <button class="btn btn-sm btn-outline-secondary py-0.5 px-2 me-1" onclick="editSubPool(${sp.id})" title="Edit Sub-pool">
                            <i class="bi bi-pencil"></i>
                        </button>
                        <button class="btn btn-sm btn-outline-danger py-0.5 px-2" onclick="confirmDeleteSubPool(${sp.id}, '${escapeForAttr(sp.name)}', '${sp.cidr}')" title="Delete Sub-pool">
                            <i class="bi bi-trash"></i>
                        </button>
                    </td>
                </tr>`;
            }).join('');
        }
    }
}

function filterSubPools() {
    const query = (document.getElementById('subPoolSearchInput')?.value || '').trim().toLowerCase();
    const poolFilter = document.getElementById('subPoolParentFilter')?.value;
    const purposeFilter = document.getElementById('subPoolPurposeFilter')?.value;

    let filtered = allSubPools.filter(sp => {
        const matchPool = !poolFilter || String(sp.pool_id) === String(poolFilter);
        const matchPurpose = !purposeFilter ||
            (purposeFilter === 'Other' ?
                !["1. Customer Broadband / Static", "2. Management / OLTs / Switches", "Customer Broadband / Static", "Management / OLTs / Switches", "Servers / Hosting", "Network Infrastructure", "NAT", "Customer Broadband", "VoIP / Voice", "Management / OLTs", "CCTV / Security", "Office LAN"].includes(sp.purpose) :
                sp.purpose === purposeFilter || (sp.purpose && sp.purpose.includes(purposeFilter)));

        const matchQuery = !query ||
            (sp.name && sp.name.toLowerCase().includes(query)) ||
            (sp.cidr && sp.cidr.toLowerCase().includes(query)) ||
            (sp.purpose && sp.purpose.toLowerCase().includes(query)) ||
            (sp.pool_name && sp.pool_name.toLowerCase().includes(query)) ||
            (sp.gateway && sp.gateway.toLowerCase().includes(query)) ||
            (sp.description && sp.description.toLowerCase().includes(query));

        return matchPool && matchPurpose && matchQuery;
    });

    renderSubPools(filtered);
}

function resetSubPoolFilters() {
    if (document.getElementById('subPoolSearchInput')) document.getElementById('subPoolSearchInput').value = '';
    if (document.getElementById('subPoolParentFilter')) document.getElementById('subPoolParentFilter').value = '';
    if (document.getElementById('subPoolPurposeFilter')) document.getElementById('subPoolPurposeFilter').value = '';
    filterSubPools();
}

function openCreateSubPoolModal(parentPoolId = null) {
    document.getElementById('spModalId').value = '';
    document.getElementById('spModalTitle').innerHTML = '<i class="bi bi-diagram-3 me-2"></i>Create Sub-Pool';
    document.getElementById('spModalName').value = '';
    document.getElementById('spModalCidr').value = '';
    document.getElementById('spModalVlan').value = '';
    document.getElementById('spModalGateway').value = '';
    document.getElementById('spModalDesc').value = '';
    document.getElementById('spModalPurposeSelect').value = '2. Management / OLTs / Switches';
    const select = document.getElementById('spModalPoolSelect');
    if (parentPoolId && select) {
        select.value = parentPoolId;
    }
    onSpParentPoolChange();

    const modal = bootstrap.Modal.getOrCreateInstance(document.getElementById('subPoolModal'));
    modal.show();
}

function onSpParentPoolChange() {
    const poolId = document.getElementById('spModalPoolSelect')?.value;
    const hint = document.getElementById('spParentCidrHint');
    if (!hint) return;
    const pool = (poolsCache || []).find(p => String(p.id) === String(poolId));
    if (pool) {
        hint.innerHTML = `<span class="text-primary fw-semibold">Parent Pool CIDR: ${pool.cidr}</span> (Subnet must be a valid slice inside this block)`;
    } else {
        hint.textContent = '';
    }
}

async function handleSaveSubPool(e) {
    e.preventDefault();
    const id = document.getElementById('spModalId')?.value;
    const poolId = document.getElementById('spModalPoolSelect')?.value;
    const name = document.getElementById('spModalName')?.value.trim();
    const cidr = document.getElementById('spModalCidr')?.value.trim();
    const vlanId = document.getElementById('spModalVlan')?.value;
    const gateway = document.getElementById('spModalGateway')?.value.trim();
    const desc = document.getElementById('spModalDesc')?.value.trim();
    const purpose = document.getElementById('spModalPurposeSelect')?.value || '2. Management / OLTs / Switches';

    const payload = {
        pool_id: parseInt(poolId),
        name: name,
        cidr: cidr,
        purpose: purpose,
        vlan_id: vlanId ? parseInt(vlanId) : null,
        gateway: gateway,
        description: desc
    };

    const btn = document.getElementById('btnSaveSubPool');
    const origHtml = btn ? btn.innerHTML : '';
    if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Saving...'; }

    try {
        const url = id ? `/api/network/ipam/sub-pools/${id}` : '/api/network/ipam/sub-pools';
        const method = id ? 'PUT' : 'POST';

        const res = await fetch(url, {
            method: method,
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${auth.token}` },
            body: JSON.stringify(payload)
        });
        const data = await res.json();
        if (res.ok) {
            Toast.success(id ? 'Sub-pool updated successfully' : `Sub-pool "${name}" created successfully!`);
            bootstrap.Modal.getInstance(document.getElementById('subPoolModal'))?.hide();
            await loadSubPools();
            await loadIPPools();
        } else {
            Toast.error(data.error || 'Failed to save sub-pool');
        }
    } catch (err) {
        console.error('Save sub-pool error:', err);
        Toast.error('Network error saving sub-pool');
    } finally {
        if (btn) { btn.disabled = false; btn.innerHTML = origHtml; }
    }
}

async function editSubPool(id) {
    try {
        const res = await fetch(`/api/network/ipam/sub-pools/${id}`, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (res.ok) {
            const sp = await res.json();
            document.getElementById('spModalId').value = sp.id;
            document.getElementById('spModalTitle').innerHTML = '<i class="bi bi-pencil me-2"></i>Edit Sub-Pool';
            document.getElementById('spModalPoolSelect').value = sp.pool_id;
            document.getElementById('spModalName').value = sp.name;
            document.getElementById('spModalCidr').value = sp.cidr;
            document.getElementById('spModalVlan').value = sp.vlan_id || '';
            document.getElementById('spModalGateway').value = sp.gateway || '';
            document.getElementById('spModalDesc').value = sp.description || '';

            const purposeSelect = document.getElementById('spModalPurposeSelect');
            if (sp.purpose) {
                purposeSelect.value = sp.purpose;
                if (!purposeSelect.value) {
                    const p = (sp.purpose || '').toLowerCase();
                    if (p.includes('customer') || p.includes('broadband') || p.includes('static')) {
                        purposeSelect.value = "Customer Broadband / Static";
                    } else if (p.includes('nat')) {
                        purposeSelect.value = "NAT";
                    } else {
                        purposeSelect.value = "Management / OLTs / Switches";
                    }
                }
            }
            onSpParentPoolChange();

            bootstrap.Modal.getOrCreateInstance(document.getElementById('subPoolModal')).show();
        }
    } catch (e) { console.error(e); }
}

function confirmDeleteSubPool(id, name, cidr) {
    pendingDeleteSubPoolId = id;
    document.getElementById('delSpName').textContent = name;
    document.getElementById('delSpCidr').textContent = cidr;
    bootstrap.Modal.getOrCreateInstance(document.getElementById('deleteSubPoolModal')).show();
}

async function executeDeleteSubPool() {
    if (!pendingDeleteSubPoolId) return;
    const btn = document.getElementById('btnConfirmDeleteSubPool');
    const origHtml = btn ? btn.innerHTML : '';
    if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Deleting...'; }

    try {
        const res = await fetch(`/api/network/ipam/sub-pools/${pendingDeleteSubPoolId}`, {
            method: 'DELETE',
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        const data = await res.json();
        if (res.ok) {
            Toast.success(data.message || 'Sub-pool deleted successfully');
            bootstrap.Modal.getInstance(document.getElementById('deleteSubPoolModal'))?.hide();
            await loadSubPools();
            await loadIPPools();
        } else {
            Toast.error(data.error || 'Failed to delete sub-pool');
        }
    } catch (e) {
        console.error('Delete sub-pool error:', e);
        Toast.error('Network error deleting sub-pool');
    } finally {
        if (btn) { btn.disabled = false; btn.innerHTML = origHtml; }
        pendingDeleteSubPoolId = null;
    }
}

// -------------------------------------------------------------------------
// Sub-Pool Host Manager & Batch Multi-IP Assignment
// -------------------------------------------------------------------------
let spHostCurrentPage = 1;
let spHostPageSize = 50;

function changeSpHostPage(page) {
    spHostCurrentPage = page;
    filterSubPoolHostTable();
}

function changeSpHostPageSize(size) {
    spHostPageSize = size === 'all' ? 'all' : parseInt(size, 10);
    spHostCurrentPage = 1;
    filterSubPoolHostTable();
}

function renderSpHostPaginationUl(totalPages) {
    const ulEl = document.getElementById('spHostPaginationUl');
    if (!ulEl) return;
    if (spHostPageSize === 'all' || totalPages <= 1) {
        ulEl.innerHTML = '';
        return;
    }

    let paginationHtml = '';
    paginationHtml += `
        <li class="page-item ${spHostCurrentPage === 1 ? 'disabled' : ''}">
            <button type="button" class="page-link py-0.5 px-2" onclick="changeSpHostPage(1)" title="First Page" ${spHostCurrentPage === 1 ? 'disabled' : ''}>
                <i class="bi bi-chevron-double-left"></i>
            </button>
        </li>
        <li class="page-item ${spHostCurrentPage === 1 ? 'disabled' : ''}">
            <button type="button" class="page-link py-0.5 px-2" onclick="changeSpHostPage(${spHostCurrentPage - 1})" ${spHostCurrentPage === 1 ? 'disabled' : ''}>
                Previous
            </button>
        </li>
    `;

    let startPage = Math.max(1, spHostCurrentPage - 2);
    let endPage = Math.min(totalPages, startPage + 4);
    if (endPage - startPage < 4) {
        startPage = Math.max(1, endPage - 4);
    }

    if (startPage > 1) {
        paginationHtml += `<li class="page-item disabled"><span class="page-link py-0.5 px-2">...</span></li>`;
    }

    for (let p = startPage; p <= endPage; p++) {
        paginationHtml += `
            <li class="page-item ${p === spHostCurrentPage ? 'active' : ''}">
                <button type="button" class="page-link py-0.5 px-2" onclick="changeSpHostPage(${p})">${p}</button>
            </li>
        `;
    }

    if (endPage < totalPages) {
        paginationHtml += `<li class="page-item disabled"><span class="page-link py-0.5 px-2">...</span></li>`;
    }

    paginationHtml += `
        <li class="page-item ${spHostCurrentPage === totalPages ? 'disabled' : ''}">
            <button type="button" class="page-link py-0.5 px-2" onclick="changeSpHostPage(${spHostCurrentPage + 1})" ${spHostCurrentPage === totalPages ? 'disabled' : ''}>
                Next
            </button>
        </li>
        <li class="page-item ${spHostCurrentPage === totalPages ? 'disabled' : ''}">
            <button type="button" class="page-link py-0.5 px-2" onclick="changeSpHostPage(${totalPages})" title="Last Page" ${spHostCurrentPage === totalPages ? 'disabled' : ''}>
                <i class="bi bi-chevron-double-right"></i>
            </button>
        </li>
    `;

    ulEl.innerHTML = paginationHtml;
}

async function inspectSubPoolHosts(id) {
    try {
        const res = await fetch(`/api/network/ipam/sub-pools/${id}/ips`, {
            headers: { 'Authorization': `Bearer ${auth.token}` }
        });
        if (!res.ok) {
            const err = await res.json();
            Toast.error(err.error || 'Failed to load sub-pool hosts');
            return;
        }
        activeSubPoolHostData = await res.json();
        const sp = activeSubPoolHostData.sub_pool;

        document.getElementById('spHostModalTitle').textContent = sp.name;
        const purposeContainer = document.getElementById('spHostModalPurposeBadge');
        if (purposeContainer) {
            purposeContainer.outerHTML = getPurposePillHtml(sp.purpose);
        }
        document.getElementById('spHostModalSubtitle').textContent = `Subnet: ${sp.cidr} | Parent Pool: ${sp.pool_name} (${sp.parent_cidr}) | Gateway: ${sp.gateway || 'None'}`;

        const subDetails = activeSubPoolHostData.subnet_details || {};
        const totalAddrs = activeSubPoolHostData.total_addresses || sp.total_ips || 0;
        const usableHosts = activeSubPoolHostData.usable_hosts !== undefined ? activeSubPoolHostData.usable_hosts : (sp.usable_ips || totalAddrs);
        const assignedHosts = activeSubPoolHostData.assigned_hosts || sp.used_ips || 0;
        const availableHosts = activeSubPoolHostData.available_hosts !== undefined ? activeSubPoolHostData.available_hosts : Math.max(0, usableHosts - assignedHosts);

        document.getElementById('spSubnetCidrMask').textContent = `${sp.cidr} (${subDetails.netmask || sp.netmask || ''})`;
        document.getElementById('spSubnetNetAddr').textContent = subDetails.network_address || sp.network_address || '-';
        document.getElementById('spSubnetBcastAddr').textContent = subDetails.broadcast_address || sp.broadcast_address || (sp.prefixlen >= 31 ? 'None (RFC 3021)' : '-');
        document.getElementById('spSubnetUsableRange').textContent = `${subDetails.first_usable || sp.first_usable || '-'} - ${subDetails.last_usable || sp.last_usable || '-'}`;

        document.getElementById('spHostStatTotal').textContent = totalAddrs;
        document.getElementById('spHostStatUsableHosts').textContent = `${usableHosts} Usable Hosts`;
        document.getElementById('spHostStatAssigned').textContent = assignedHosts;
        document.getElementById('spHostStatAvailable').textContent = availableHosts;

        const util = usableHosts > 0 ? Math.round((assignedHosts / usableHosts) * 100) : 0;
        document.getElementById('spHostStatUtil').textContent = `${util}%`;
        const bar = document.getElementById('spHostStatBar');
        if (bar) bar.style.width = `${util}%`;

        document.getElementById('asIpSubPoolId').value = sp.id;
        document.getElementById('asIpSubPoolName').textContent = `${sp.name} (${sp.cidr})`;

        clearSpHostSelection();

        // Dynamically adjust table headers based on purpose
        const isCustomer = (sp.purpose || '').toLowerCase().includes('customer') || (sp.purpose || '').toLowerCase().includes('broadband');
        const headerRow = document.getElementById('spHostHeaderRow');
        if (headerRow) {
            if (isCustomer) {
                headerRow.innerHTML = `
                    <th style="width: 40px;" class="ps-3">
                        <input type="checkbox" class="form-check-input" id="thSelectAllSpHosts" onchange="toggleSelectAllSpHosts(this)" title="Select All">
                    </th>
                    <th style="width: 140px;">IP Address</th>
                    <th style="width: 110px;">Status</th>
                    <th>Customer & Phone</th>
                    <th style="width: 120px;">IP Amount</th>
                    <th style="width: 140px;">Validity</th>
                    <th>Plan / Remarks</th>
                    <th class="text-end pe-4" style="width: 160px;">Actions</th>
                `;
            } else {
                headerRow.innerHTML = `
                    <th style="width: 40px;" class="ps-3">
                        <input type="checkbox" class="form-check-input" id="thSelectAllSpHosts" onchange="toggleSelectAllSpHosts(this)" title="Select All">
                    </th>
                    <th style="width: 140px;">IP Address</th>
                    <th style="width: 110px;">Status</th>
                    <th>Assigned Device</th>
                    <th style="width: 130px;">Device Type</th>
                    <th>Interface / Task / Notes</th>
                    <th class="text-end pe-4" style="width: 160px;">Actions</th>
                `;
            }
        }

        currentSpHostFilter = 'ALL';
        spHostCurrentPage = 1;
        if (document.getElementById('spHostPageSizeSelect')) {
            document.getElementById('spHostPageSizeSelect').value = '50';
            spHostPageSize = 50;
        }
        document.getElementById('spHostSearchInput').value = '';
        document.querySelectorAll('#spHostFilterAll, #spHostFilterAssigned, #spHostFilterReserved, #spHostFilterAvailable').forEach(b => b.classList.remove('active'));
        document.getElementById('spHostFilterAll')?.classList.add('active');

        filterSubPoolHostTable();

        const modalEl = document.getElementById('subPoolHostModal');
        bootstrap.Modal.getOrCreateInstance(modalEl).show();
    } catch (e) {
        console.error('Error inspecting sub-pool hosts:', e);
        Toast.error('Network error loading host IPs');
    }
}

function filterSubPoolHostTable() {
    if (!activeSubPoolHostData || !activeSubPoolHostData.ips) return;
    const query = (document.getElementById('spHostSearchInput')?.value || '').trim().toLowerCase();
    const tbody = document.getElementById('spHostTbody');
    if (!tbody) return;

    const sp = activeSubPoolHostData.sub_pool;
    const isCustomer = (sp?.purpose || '').toLowerCase().includes('customer') || (sp?.purpose || '').toLowerCase().includes('broadband');

    let filtered = activeSubPoolHostData.ips.filter(item => {
        let matchFilter = true;
        if (currentSpHostFilter === 'ASSIGNED') {
            matchFilter = item.status === 'active' || item.status === 'assigned';
        } else if (currentSpHostFilter === 'RESERVED') {
            matchFilter = item.status === 'reserved';
        } else if (currentSpHostFilter === 'AVAILABLE') {
            matchFilter = item.status === 'available';
        }

        const matchQuery = !query ||
            (item.ip_address && item.ip_address.toLowerCase().includes(query)) ||
            (item.assigned_to && item.assigned_to.toLowerCase().includes(query)) ||
            (item.customer_name && item.customer_name.toLowerCase().includes(query)) ||
            (item.device_type && item.device_type.toLowerCase().includes(query)) ||
            (item.expiry_date && item.expiry_date.toLowerCase().includes(query)) ||
            (item.description && item.description.toLowerCase().includes(query));

        return matchFilter && matchQuery;
    });

    const colSpan = isCustomer ? 8 : 7;
    const paginationInfo = document.getElementById('spHostPaginationInfo');
    const ulEl = document.getElementById('spHostPaginationUl');

    if (!filtered.length) {
        tbody.innerHTML = `<tr><td colspan="${colSpan}" class="text-center p-4 text-muted">No host addresses matched your filter.</td></tr>`;
        if (paginationInfo) paginationInfo.textContent = 'Showing 0 hosts';
        if (ulEl) ulEl.innerHTML = '';
        return;
    }

    const isAll = spHostPageSize === 'all';
    const pageSize = isAll ? filtered.length : parseInt(spHostPageSize, 10);
    const totalPages = Math.ceil(filtered.length / pageSize) || 1;
    if (spHostCurrentPage > totalPages) spHostCurrentPage = totalPages;
    if (spHostCurrentPage < 1) spHostCurrentPage = 1;

    const startIdx = (spHostCurrentPage - 1) * pageSize;
    const endIdx = isAll ? filtered.length : Math.min(startIdx + pageSize, filtered.length);
    const pageItems = filtered.slice(startIdx, endIdx);

    if (paginationInfo) {
        paginationInfo.innerHTML = `Showing <strong>${startIdx + 1}</strong> to <strong>${endIdx}</strong> of <strong>${filtered.length}</strong> hosts`;
    }
    renderSpHostPaginationUl(totalPages);

    tbody.innerHTML = pageItems.map(ip => {
        const isAssigned = (ip.status === 'active' || ip.status === 'assigned');
        const isReserved = (ip.status === 'reserved');
        const isGw = Boolean(ip.is_gateway || ip.status === 'gateway');
        const isAvailable = (ip.status === 'available');
        const isNetwork = Boolean(ip.is_network);
        const isBroadcast = Boolean(ip.is_broadcast);
        const isChecked = selectedSpHostIps.has(ip.ip_address);

        let statusBadge = `<span class="badge bg-success-subtle text-success border border-success fw-semibold font-monospace" style="font-size: 0.68rem;">Available</span>`;
        if (isAssigned) {
            statusBadge = `<span class="badge bg-primary-subtle text-primary border border-primary fw-semibold font-monospace" style="font-size: 0.68rem;">Assigned</span>`;
        } else if (isReserved) {
            statusBadge = `<span class="badge bg-warning-subtle text-warning-emphasis border border-warning fw-semibold font-monospace" style="font-size: 0.68rem;">Reserved</span>`;
        } else if (isGw) {
            statusBadge = `<span class="badge bg-secondary-subtle text-secondary border border-secondary fw-semibold font-monospace" style="font-size: 0.68rem;">Gateway</span>`;
        } else {
            if (isNetwork) {
                statusBadge = `<span class="badge bg-success-subtle text-success border border-success fw-semibold font-monospace" style="font-size: 0.68rem;">Available</span> <span class="badge bg-light text-primary border font-monospace ms-0.5" style="font-size: 0.62rem;">Net ID</span>`;
            } else if (isBroadcast) {
                statusBadge = `<span class="badge bg-success-subtle text-success border border-success fw-semibold font-monospace" style="font-size: 0.68rem;">Available</span> <span class="badge bg-light text-secondary border font-monospace ms-0.5" style="font-size: 0.62rem;">Broadcast</span>`;
            }
        }

        let actionHtml = '';
        if (isAssigned || isReserved) {
            const currentStatus = isReserved ? 'reserved' : 'active';
            actionHtml = `
                <div class="d-flex justify-content-end gap-1">
                    <button class="btn btn-sm btn-outline-primary py-0.5 px-2" onclick="openEditIpModal('${ip.ip_address}', '${escapeForAttr(ip.assigned_to || ip.customer_name)}', '${escapeForAttr(ip.device_type)}', '${escapeForAttr(ip.description)}', ${Number(ip.amount || 0)}, '${escapeForAttr(ip.validity_date || ip.expiry_date || '')}', '${escapeForAttr(ip.customer_phone || '')}', '${escapeForAttr(ip.ccr_name || ip.nas_address || '')}', '${currentStatus}')" title="Edit Assignment / Reservation">
                        <i class="bi bi-pencil me-1"></i>Edit
                    </button>
                    <button class="btn btn-sm btn-outline-danger py-0.5 px-2" onclick="confirmReleaseIp('${ip.ip_address}')" title="Release IP back to Available">
                        <i class="bi bi-x-circle me-1"></i>Release
                    </button>
                </div>`;
        } else if (isGw) {
            actionHtml = `<span class="badge bg-light text-muted border">Protected Gateway</span>`;
        } else {
            const defPurpose = isNetwork ? 'Network ID' : (isBroadcast ? 'Broadcast' : '');
            actionHtml = `
                <div class="d-flex justify-content-end gap-1">
                    <button class="btn btn-sm btn-primary py-0.5 px-2 fw-semibold" onclick="openAssignIpModal('${ip.ip_address}')" title="Assign IP">
                        <i class="bi bi-plus-circle me-1"></i>Assign
                    </button>
                    <button class="btn btn-sm btn-outline-warning py-0.5 px-2 fw-semibold" onclick="openReserveIpModal('${ip.ip_address}', '${defPurpose}')" title="Reserve IP">
                        <i class="bi bi-bookmark me-1"></i>Reserve
                    </button>
                </div>`;
        }

        const checkboxHtml = isGw ?
            `<input type="checkbox" class="form-check-input" disabled title="Gateway is protected">` :
            `<input type="checkbox" class="form-check-input sp-host-cb" value="${ip.ip_address}" ${isChecked ? 'checked' : ''} onchange="onSpHostCheckboxChange(this)">`;

        if (isCustomer) {
            const phoneHtml = (isAssigned && ip.customer_phone) ?
                `<div class="font-monospace text-muted small"><i class="bi bi-telephone me-1 text-secondary"></i>${escapeHtml(ip.customer_phone)}</div>` : '';
            const ccrBadge = (isAssigned && (ip.ccr_name || ip.nas_address)) ?
                `<div class="mt-1"><span class="badge bg-secondary-subtle text-secondary border font-monospace" style="font-size: 0.72rem;"><i class="bi bi-router me-1"></i>${escapeHtml(ip.ccr_name || ip.nas_address)}</span></div>` : '';
            let custName = `<span class="text-muted fst-italic">Available (Unassigned)</span>`;
            if (isReserved) {
                custName = `<div><div class="fw-bold text-warning-emphasis fs-6"><i class="bi bi-bookmark-fill me-1 text-warning"></i>${escapeHtml(ip.assigned_to || 'Reserved')}</div><small class="text-muted">Reserved Host</small></div>`;
            } else if (isGw) {
                custName = `<div class="text-secondary fw-semibold font-monospace small"><i class="bi bi-hdd-network me-1"></i>Default Subnet Gateway</div>`;
            } else if (isAssigned) {
                custName = `<div><div class="fw-bold text-dark fs-6"><i class="bi bi-person me-1 text-primary"></i>${escapeHtml(ip.assigned_to || ip.customer_name || 'Customer')}</div>${phoneHtml}${ccrBadge}</div>`;
            }

            const amountHtml = isAssigned ?
                `<span class="badge bg-success-subtle text-success border border-success font-monospace fw-bold fs-6">ÃƒÆ’Ã†â€™Ãƒâ€šÃ‚Â¢ÃƒÆ’Ã‚Â¢ÃƒÂ¢Ã¢â‚¬Å¡Ã‚Â¬Ãƒâ€¦Ã‚Â¡ÃƒÆ’Ã¢â‚¬Å¡Ãƒâ€šÃ‚Â¹${Number(ip.amount || 0).toFixed(2)}</span>` :
                `<span class="text-muted">-</span>`;

            let expiryHtml = `<span class="text-muted">-</span>`;
            const vDate = ip.validity_date || ip.expiry_date;
            if (isAssigned && vDate) {
                const days = ip.days_remaining !== undefined && ip.days_remaining !== null ?
                    ip.days_remaining :
                    Math.round((new Date(vDate) - new Date().setHours(0,0,0,0)) / (1000 * 60 * 60 * 24));
                const isExpired = days < 0;
                const daysLabel = isExpired ? `Expired (${Math.abs(days)}d ago)` : `${days}d remaining`;
                expiryHtml = isExpired ?
                    `<div><span class="badge bg-danger-subtle text-danger border border-danger"><i class="bi bi-exclamation-triangle me-1"></i>${escapeHtml(vDate)}</span><div class="text-danger small font-monospace mt-0.5" style="font-size: 0.72rem;">${daysLabel}</div></div>` :
                    `<div><span class="badge bg-success-subtle text-success border border-success"><i class="bi bi-calendar-check me-1"></i>${escapeHtml(vDate)}</span><div class="text-success small font-monospace mt-0.5" style="font-size: 0.72rem;">${daysLabel}</div></div>`;
            }

            return `
            <tr class="${isAssigned ? 'table-primary-subtle' : (isReserved ? 'table-warning-subtle' : '')}">
                <td class="ps-3">${checkboxHtml}</td>
                <td><code class="fw-bold fs-6 text-dark">${ip.ip_address}</code></td>
                <td>${statusBadge}</td>
                <td>${custName}</td>
                <td>${amountHtml}</td>
                <td>${expiryHtml}</td>
                <td><small class="text-muted">${escapeHtml(ip.description || '-')}</small></td>
                <td class="text-end pe-4">${actionHtml}</td>
            </tr>`;
        } else {
            let targetName = `<span class="text-muted fst-italic">Unassigned (Free)</span>`;
            if (isReserved) {
                targetName = `<div class="fw-bold text-warning-emphasis fs-6"><i class="bi bi-bookmark-fill me-1 text-warning"></i>${escapeHtml(ip.assigned_to || 'Reserved')}</div>`;
            } else if (isGw) {
                targetName = `<div class="fw-semibold text-secondary">Default Subnet Gateway</div>`;
            } else if (isAssigned) {
                targetName = `<div class="fw-bold text-dark fs-6">${escapeHtml(ip.assigned_to || 'Assigned')}</div>`;
            }

            let devIcon = 'bi-hdd-stack';
            if (ip.device_type === 'OLT') devIcon = 'bi-hdd-network';
            else if (ip.device_type === 'Server') devIcon = 'bi-server';
            else if (ip.device_type === 'MikroTik CCR' || ip.device_type === 'MikroTik' || ip.device_type === 'Router') devIcon = 'bi-router';
            else if (ip.device_type === 'Reserved') devIcon = 'bi-bookmark';
            else if (ip.device_type === 'Network ID') devIcon = 'bi-diagram-3';
            else if (ip.device_type === 'Broadcast') devIcon = 'bi-broadcast';

            const devTypePill = ip.device_type ?
                `<span class="badge bg-light text-dark border"><i class="bi ${devIcon} me-1"></i>${escapeHtml(ip.device_type)}</span>` :
                `<span class="text-muted">-</span>`;

            return `
            <tr class="${isAssigned ? 'table-primary-subtle' : (isReserved ? 'table-warning-subtle' : '')}">
                <td class="ps-3">${checkboxHtml}</td>
                <td><code class="fw-bold fs-6 text-dark">${ip.ip_address}</code></td>
                <td>${statusBadge}</td>
                <td>${targetName}</td>
                <td>${devTypePill}</td>
                <td><small class="text-muted">${escapeHtml(ip.description || '-')}</small></td>
                <td class="text-end pe-4">${actionHtml}</td>
            </tr>`;
        }
    }).join('');
}

function setSpHostFilter(mode, btn) {
    currentSpHostFilter = mode;
    spHostCurrentPage = 1;
    document.querySelectorAll('#spHostFilterAll, #spHostFilterAssigned, #spHostFilterReserved, #spHostFilterAvailable').forEach(b => b.classList.remove('active'));
    if (btn) btn.classList.add('active');
    filterSubPoolHostTable();
}

// Multi-IP Checkbox Selection Handlers
function toggleSelectAllSpHosts(masterCheckbox) {
    const checkboxes = document.querySelectorAll('.sp-host-cb');
    checkboxes.forEach(cb => {
        cb.checked = masterCheckbox.checked;
        if (masterCheckbox.checked) {
            selectedSpHostIps.add(cb.value);
        } else {
            selectedSpHostIps.delete(cb.value);
        }
    });
    updateSpHostBatchToolbar();
}

function onSpHostCheckboxChange(cb) {
    if (cb.checked) {
        selectedSpHostIps.add(cb.value);
    } else {
        selectedSpHostIps.delete(cb.value);
    }
    const master = document.getElementById('thSelectAllSpHosts');
    const allCbs = document.querySelectorAll('.sp-host-cb');
    if (master) {
        master.checked = (allCbs.length > 0 && selectedSpHostIps.size === allCbs.length);
        master.indeterminate = (selectedSpHostIps.size > 0 && selectedSpHostIps.size < allCbs.length);
    }
    updateSpHostBatchToolbar();
}

function clearSpHostSelection() {
    selectedSpHostIps.clear();
    const master = document.getElementById('thSelectAllSpHosts');
    if (master) { master.checked = false; master.indeterminate = false; }
    document.querySelectorAll('.sp-host-cb').forEach(cb => cb.checked = false);
    updateSpHostBatchToolbar();
}

function updateSpHostBatchToolbar() {
    const toolbar = document.getElementById('spHostBatchToolbar');
    const badge = document.getElementById('spSelectedCountBadge');
    const summary = document.getElementById('spSelectedSummary');
    if (!toolbar) return;

    if (selectedSpHostIps.size > 0) {
        toolbar.style.display = 'flex';
        if (badge) badge.textContent = `${selectedSpHostIps.size} selected`;
        if (summary) {
            const arr = Array.from(selectedSpHostIps);
            if (arr.length <= 4) {
                summary.textContent = arr.join(', ');
            } else {
                summary.textContent = `${arr.slice(0, 3).join(', ')} +${arr.length - 3} more`;
            }
        }
    } else {
        toolbar.style.display = 'none';
    }
}

// -------------------------------------------------------------------------
// Single & Multi-IP Assign Dialog Logic & Customer CCR/Validity Handlers
// -------------------------------------------------------------------------
function toggleCustCustomCcr(isCustom) {
    const selectBox = document.getElementById('asCustCcrSelectBox');
    const customBox = document.getElementById('asCustCustomCcrBox');
    if (isCustom) {
        if (selectBox) selectBox.style.display = 'none';
        if (customBox) customBox.style.display = 'block';
    } else {
        if (selectBox) selectBox.style.display = 'block';
        if (customBox) customBox.style.display = 'none';
    }
}

function populateCustCcrDropdown(selectedVal = '') {
    const selectEl = document.getElementById('asCustCcrSelect');
    if (!selectEl) return;
    selectEl.innerHTML = '<option value="">-- Select MikroTik CCR Router --</option>';

    const ccrs = extractDeviceList(allMikrotikCCR);
    let matched = false;

    ccrs.forEach(d => {
        const name = d.name || d.device_name || d.hostname || d.ip_address || 'MikroTik CCR';
        const ip = d.ip_address || d.ip || '';
        const display = ip ? `${name} (${ip})` : name;
        const opt = document.createElement('option');
        opt.value = name;
        opt.textContent = display;
        opt.setAttribute('data-ip', ip);
        if (selectedVal && (name.toLowerCase() === selectedVal.toLowerCase() || ip === selectedVal)) {
            opt.selected = true;
            matched = true;
        }
        selectEl.appendChild(opt);
    });

    const toggle = document.getElementById('asCustCustomCcrToggle');
    const customInput = document.getElementById('asCustCustomCcrInput');

    if (selectedVal && !matched) {
        if (toggle) toggle.checked = true;
        toggleCustCustomCcr(true);
        if (customInput) customInput.value = selectedVal;
    } else {
        if (toggle) toggle.checked = false;
        toggleCustCustomCcr(false);
        if (customInput) customInput.value = '';
    }
}

function setCustomerValidityPreset(months) {
    const dateInput = document.getElementById('asCustExpiryDate');
    const badge = document.getElementById('asCustValidityDaysBadge');
    const notice = document.getElementById('asCustValidityDayNotice');
    const btnGroup = document.getElementById('custValidityPresetGroup');

    if (btnGroup) {
        btnGroup.querySelectorAll('button').forEach(b => b.classList.remove('active'));
    }

    if (months === 'custom') {
        document.getElementById('btnPresetCustom')?.classList.add('active');
        onCustExpiryDateChange();
        return;
    }

    const btnId = `btnPreset${months}M`;
    document.getElementById(btnId)?.classList.add('active');

    const now = new Date();
    const future = new Date(now.getFullYear(), now.getMonth() + parseInt(months, 10), now.getDate());
    const yyyy = future.getFullYear();
    const mm = String(future.getMonth() + 1).padStart(2, '0');
    const dd = String(future.getDate()).padStart(2, '0');
    const dateStr = `${yyyy}-${mm}-${dd}`;

    if (dateInput) dateInput.value = dateStr;

    const diffTime = future.getTime() - new Date().setHours(0, 0, 0, 0);
    const diffDays = Math.max(1, Math.round(diffTime / (1000 * 60 * 60 * 24)));

    if (badge) {
        badge.className = 'badge bg-primary-subtle text-primary border border-primary font-mono-num fw-bold';
        badge.innerHTML = `<i class="bi bi-calendar-check me-1"></i>${diffDays} Days (${months} Months)`;
    }
    if (notice) {
        notice.textContent = `Preset: ${months} Months applied (${diffDays} days validity). Expires on ${dateStr}.`;
    }
}

function onCustExpiryDateChange() {
    const dateInput = document.getElementById('asCustExpiryDate');
    const badge = document.getElementById('asCustValidityDaysBadge');
    const notice = document.getElementById('asCustValidityDayNotice');
    const btnGroup = document.getElementById('custValidityPresetGroup');

    const val = dateInput?.value;
    if (!val) {
        if (badge) {
            badge.className = 'badge bg-light text-muted border font-mono-num';
            badge.innerHTML = '<i class="bi bi-dash-circle me-1"></i>No Validity Set';
        }
        if (notice) notice.textContent = 'Pick 3, 6, 12 months or custom expiration date.';
        return;
    }

    const target = new Date(val);
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    target.setHours(0, 0, 0, 0);

    const diffDays = Math.round((target - today) / (1000 * 60 * 60 * 24));

    if (diffDays >= 0) {
        if (badge) {
            badge.className = 'badge bg-success-subtle text-success border border-success font-mono-num fw-bold';
            badge.innerHTML = `<i class="bi bi-clock me-1"></i>${diffDays} Days Remaining`;
        }
        if (notice) notice.textContent = `Valid for ${diffDays} days from today (Expires on ${val}).`;
    } else {
        if (badge) {
            badge.className = 'badge bg-danger-subtle text-danger border border-danger font-mono-num fw-bold';
            badge.innerHTML = `<i class="bi bi-exclamation-triangle me-1"></i>Expired (${Math.abs(diffDays)}d ago)`;
        }
        if (notice) notice.textContent = `Expired ${Math.abs(diffDays)} days ago on ${val}.`;
    }

    // Check if roughly matches preset buttons
    if (btnGroup) {
        btnGroup.querySelectorAll('button').forEach(b => b.classList.remove('active'));
        if (diffDays >= 85 && diffDays <= 95) {
            document.getElementById('btnPreset3M')?.classList.add('active');
        } else if (diffDays >= 175 && diffDays <= 185) {
            document.getElementById('btnPreset6M')?.classList.add('active');
        } else if (diffDays >= 360 && diffDays <= 370) {
            document.getElementById('btnPreset12M')?.classList.add('active');
        } else {
            document.getElementById('btnPresetCustom')?.classList.add('active');
        }
    }
}

function openAssignIpModal(ipAddress) {
    activeAssignIpsList = [ipAddress];
    showAssignIpModal();
}

function openBatchAssignIpModal() {
    if (selectedSpHostIps.size === 0) {
        Toast.warning('Please select at least one IP address to assign.');
        return;
    }
    activeAssignIpsList = Array.from(selectedSpHostIps);
    showAssignIpModal();
}

function showAssignIpModal() {
    if (allOlts.length === 0 && allSwitches.length === 0 && allMikrotikCCR.length === 0 && allServers.length === 0) {
        loadDevicesForAssignment();
    }

    const wrap = document.getElementById('asIpDisplayWrap');
    if (wrap) {
        if (activeAssignIpsList.length === 1) {
            wrap.innerHTML = `<span class="badge bg-primary fs-6 px-3 py-1.5">${escapeHtml(activeAssignIpsList[0])}</span>`;
            document.getElementById('asIpModalTitle').textContent = `Assign Sub-Pool Host IP (${activeAssignIpsList[0]})`;
        } else {
            wrap.innerHTML = activeAssignIpsList.map(ip => `<span class="badge bg-primary-subtle text-primary border border-primary me-1 mb-1 font-monospace">${escapeHtml(ip)}</span>`).join('');
            document.getElementById('asIpModalTitle').textContent = `Batch Assign ${activeAssignIpsList.length} Host IPs`;
        }
    }

    const sp = activeSubPoolHostData?.sub_pool;
    const isCustomer = (sp?.purpose || '').toLowerCase().includes('customer') || (sp?.purpose || '').toLowerCase().includes('broadband');

    const mgmtSec = document.getElementById('asManagementSection');
    const custSec = document.getElementById('asCustomerSection');
    const modalIcon = document.getElementById('asIpModalIcon');

    if (isCustomer) {
        if (mgmtSec) mgmtSec.style.display = 'none';
        if (custSec) custSec.style.display = 'block';
        if (modalIcon) modalIcon.className = 'bi bi-person-badge me-2';

        // Reset customer fields
        if (document.getElementById('asCustNameInput')) document.getElementById('asCustNameInput').value = '';
        if (document.getElementById('asCustPhoneInput')) document.getElementById('asCustPhoneInput').value = '';
        if (document.getElementById('asCustAmount')) document.getElementById('asCustAmount').value = '';
        if (document.getElementById('asCustTaskName')) document.getElementById('asCustTaskName').value = '';
        if (document.getElementById('asCustStatus')) document.getElementById('asCustStatus').value = 'active';
        if (document.getElementById('asCustStatusSelect')) document.getElementById('asCustStatusSelect').value = 'active';
        if (document.getElementById('asCustDescription')) document.getElementById('asCustDescription').value = '';

        populateCustCcrDropdown();
        setCustomerValidityPreset(3);
    } else {
        if (mgmtSec) mgmtSec.style.display = 'block';
        if (custSec) custSec.style.display = 'none';
        if (modalIcon) modalIcon.className = 'bi bi-hdd-network me-2';

        // Reset custom inputs and show select dropdowns
        ['Switch', 'MikroTik CCR', 'OLT', 'Server'].forEach(type => {
            let boxId = '', textId = '', selectId = '', inputId = '';
            if (type === 'Switch') { boxId = 'asCustomSwitchBox'; textId = 'asSwitchToggleText'; selectId = 'asSwitchSelect'; inputId = 'asCustomSwitchInput'; }
            else if (type === 'MikroTik CCR') { boxId = 'asCustomMikrotikBox'; textId = 'asMikrotikToggleText'; selectId = 'asMikrotikSelect'; inputId = 'asCustomMikrotikInput'; }
            else if (type === 'OLT') { boxId = 'asCustomOltBox'; textId = 'asOltToggleText'; selectId = 'asOltSelect'; inputId = 'asCustomOltInput'; }
            else if (type === 'Server') { boxId = 'asCustomServerBox'; textId = 'asServerToggleText'; selectId = 'asServerSelect'; inputId = 'asCustomServerInput'; }

            const box = document.getElementById(boxId);
            const toggleText = document.getElementById(textId);
            const selectEl = document.getElementById(selectId);
            const inputEl = document.getElementById(inputId);

            if (box) box.style.display = 'none';
            if (selectEl) selectEl.style.display = 'block';
            if (toggleText) toggleText.textContent = 'Type Custom Name';
            if (inputEl) inputEl.value = '';
        });

        // Reset management fields
        if (document.getElementById('asIpAssignedTo')) document.getElementById('asIpAssignedTo').value = '';
        if (document.getElementById('asIpTaskName')) document.getElementById('asIpTaskName').value = '';
        if (document.getElementById('asIpTaskNameInput')) document.getElementById('asIpTaskNameInput').value = '';
        if (document.getElementById('asIpDescription')) document.getElementById('asIpDescription').value = '';
        if (document.getElementById('asIpStatus')) document.getElementById('asIpStatus').value = 'active';
        if (document.getElementById('asIpStatusSelect')) document.getElementById('asIpStatusSelect').value = 'active';

        if (document.getElementById('asSwitchSelect')) document.getElementById('asSwitchSelect').selectedIndex = 0;
        if (document.getElementById('asMikrotikSelect')) document.getElementById('asMikrotikSelect').selectedIndex = 0;
        if (document.getElementById('asOltSelect')) document.getElementById('asOltSelect').selectedIndex = 0;
        if (document.getElementById('asServerSelect')) document.getElementById('asServerSelect').selectedIndex = 0;

        let target = 'Switch';
        const p = (sp?.purpose || '').toLowerCase();
        if (p.includes('olt')) target = 'OLT';
        else if (p.includes('server')) target = 'Server';
        else if (p.includes('mikrotik') || p.includes('ccr') || p.includes('router')) target = 'MikroTik CCR';
        selectAssignTargetType(target);
    }

    bootstrap.Modal.getOrCreateInstance(document.getElementById('assignSubPoolIpModal')).show();
}

function openEditIpModal(ipAddress, assignedTo, deviceType, desc, amount, expiryDate, customerPhone, ccrName, status = 'active') {
    if (allOlts.length === 0 && allSwitches.length === 0 && allMikrotikCCR.length === 0 && allServers.length === 0) {
        loadDevicesForAssignment();
    }

    activeAssignIpsList = [ipAddress];
    const wrap = document.getElementById('asIpDisplayWrap');
    if (wrap) wrap.innerHTML = `<span class="badge bg-primary fs-6 px-3 py-1.5">${escapeHtml(ipAddress)}</span>`;
    document.getElementById('asIpModalTitle').textContent = `Edit IP Assignment (${ipAddress})`;

    const sp = activeSubPoolHostData?.sub_pool;
    const isCustomer = (sp?.purpose || '').toLowerCase().includes('customer') || (sp?.purpose || '').toLowerCase().includes('broadband');

    const mgmtSec = document.getElementById('asManagementSection');
    const custSec = document.getElementById('asCustomerSection');
    const modalIcon = document.getElementById('asIpModalIcon');

    if (isCustomer) {
        if (mgmtSec) mgmtSec.style.display = 'none';
        if (custSec) custSec.style.display = 'block';
        if (modalIcon) modalIcon.className = 'bi bi-person-badge me-2';

        if (document.getElementById('asCustNameInput')) document.getElementById('asCustNameInput').value = assignedTo || '';
        if (document.getElementById('asCustPhoneInput')) document.getElementById('asCustPhoneInput').value = customerPhone || '';
        if (document.getElementById('asCustAmount')) document.getElementById('asCustAmount').value = (amount !== undefined && amount !== null && amount !== 0) ? amount : '';
        if (document.getElementById('asCustTaskName')) document.getElementById('asCustTaskName').value = '';
        if (document.getElementById('asCustStatus')) document.getElementById('asCustStatus').value = status || 'active';
        if (document.getElementById('asCustStatusSelect')) document.getElementById('asCustStatusSelect').value = status || 'active';
        if (document.getElementById('asCustDescription')) document.getElementById('asCustDescription').value = desc || '';

        populateCustCcrDropdown(ccrName || '');

        if (expiryDate) {
            if (document.getElementById('asCustExpiryDate')) document.getElementById('asCustExpiryDate').value = String(expiryDate).substring(0, 10);
            onCustExpiryDateChange();
        } else {
            setCustomerValidityPreset(3);
        }
    } else {
        if (mgmtSec) mgmtSec.style.display = 'block';
        if (custSec) custSec.style.display = 'none';
        if (modalIcon) modalIcon.className = 'bi bi-hdd-network me-2';

        // Reset custom inputs first
        ['Switch', 'MikroTik CCR', 'OLT', 'Server'].forEach(type => {
            let boxId = '', textId = '', selectId = '', inputId = '';
            if (type === 'Switch') { boxId = 'asCustomSwitchBox'; textId = 'asSwitchToggleText'; selectId = 'asSwitchSelect'; inputId = 'asCustomSwitchInput'; }
            else if (type === 'MikroTik CCR') { boxId = 'asCustomMikrotikBox'; textId = 'asMikrotikToggleText'; selectId = 'asMikrotikSelect'; inputId = 'asCustomMikrotikInput'; }
            else if (type === 'OLT') { boxId = 'asCustomOltBox'; textId = 'asOltToggleText'; selectId = 'asOltSelect'; inputId = 'asCustomOltInput'; }
            else if (type === 'Server') { boxId = 'asCustomServerBox'; textId = 'asServerToggleText'; selectId = 'asServerSelect'; inputId = 'asCustomServerInput'; }

            const box = document.getElementById(boxId);
            const toggleText = document.getElementById(textId);
            const selectEl = document.getElementById(selectId);
            const inputEl = document.getElementById(inputId);

            if (box) box.style.display = 'none';
            if (selectEl) selectEl.style.display = 'block';
            if (toggleText) toggleText.textContent = 'Type Custom Name';
            if (inputEl) inputEl.value = '';
        });

        if (document.getElementById('asIpAssignedTo')) document.getElementById('asIpAssignedTo').value = assignedTo || '';
        if (document.getElementById('asIpDeviceType')) document.getElementById('asIpDeviceType').value = (deviceType === 'Switch' || deviceType === 'OLT' || deviceType === 'Server' || deviceType === 'MikroTik CCR') ? deviceType : 'Switch';
        if (document.getElementById('asIpStatus')) document.getElementById('asIpStatus').value = status || 'active';
        if (document.getElementById('asIpStatusSelect')) document.getElementById('asIpStatusSelect').value = status || 'active';
        if (document.getElementById('asIpDescription')) document.getElementById('asIpDescription').value = desc || '';
        if (document.getElementById('asIpTaskName')) document.getElementById('asIpTaskName').value = '';
        if (document.getElementById('asIpTaskNameInput')) document.getElementById('asIpTaskNameInput').value = '';

        const dt = (deviceType || '').toLowerCase();
        let currentTarget = 'Switch';
        if (dt === 'olt') currentTarget = 'OLT';
        else if (dt === 'server') currentTarget = 'Server';
        else if (dt.includes('mikrotik') || dt.includes('ccr') || dt === 'router') currentTarget = 'MikroTik CCR';
        else currentTarget = 'Switch';

        selectAssignTargetType(currentTarget);

        let targetSelect = null;
        let customBoxId = '', toggleTextId = '', customInputId = '';
        if (currentTarget === 'Switch') {
            targetSelect = document.getElementById('asSwitchSelect');
            customBoxId = 'asCustomSwitchBox';
            toggleTextId = 'asSwitchToggleText';
            customInputId = 'asCustomSwitchInput';
        } else if (currentTarget === 'MikroTik CCR') {
            targetSelect = document.getElementById('asMikrotikSelect');
            customBoxId = 'asCustomMikrotikBox';
            toggleTextId = 'asMikrotikToggleText';
            customInputId = 'asCustomMikrotikInput';
        } else if (currentTarget === 'OLT') {
            targetSelect = document.getElementById('asOltSelect');
            customBoxId = 'asCustomOltBox';
            toggleTextId = 'asOltToggleText';
            customInputId = 'asCustomOltInput';
        } else if (currentTarget === 'Server') {
            targetSelect = document.getElementById('asServerSelect');
            customBoxId = 'asCustomServerBox';
            toggleTextId = 'asServerToggleText';
            customInputId = 'asCustomServerInput';
        }

        if (assignedTo) {
            let matched = false;
            if (targetSelect) {
                for (let i = 0; i < targetSelect.options.length; i++) {
                    const opt = targetSelect.options[i];
                    if (opt.getAttribute('data-name') === assignedTo || opt.text.startsWith(assignedTo)) {
                        targetSelect.selectedIndex = i;
                        matched = true;
                        break;
                    }
                }
            }
            if (!matched) {
                // Switch to custom mode and set custom input value
                const box = document.getElementById(customBoxId);
                const toggleText = document.getElementById(toggleTextId);
                const inputEl = document.getElementById(customInputId);
                if (box) box.style.display = 'block';
                if (targetSelect) { targetSelect.style.display = 'none'; targetSelect.selectedIndex = 0; }
                if (toggleText) toggleText.textContent = 'Choose from List';
                if (inputEl) inputEl.value = assignedTo;
            }
        }
    }

    bootstrap.Modal.getOrCreateInstance(document.getElementById('assignSubPoolIpModal')).show();
}

async function handleSaveSubPoolIpAssignment(e) {
    e.preventDefault();
    const subPoolId = document.getElementById('asIpSubPoolId')?.value;
    const sp = activeSubPoolHostData?.sub_pool;
    const isCustomer = (sp?.purpose || '').toLowerCase().includes('customer') || (sp?.purpose || '').toLowerCase().includes('broadband');

    let assignedTo = '';
    let customerPhone = '';
    let ccrName = '';
    let deviceType = '';
    let taskName = '';
    let status = 'active';
    let description = '';
    let amount = 0.0;
    let expiryDate = null;

    if (isCustomer) {
        assignedTo = document.getElementById('asCustNameInput')?.value.trim();
        customerPhone = document.getElementById('asCustPhoneInput')?.value.trim() || '';
        if (!assignedTo) {
            Toast.error('Please enter customer name');
            return;
        }

        const isCustomCcr = document.getElementById('asCustCustomCcrToggle')?.checked;
        if (isCustomCcr) {
            ccrName = (document.getElementById('asCustCustomCcrInput')?.value || '').trim();
        } else {
            ccrName = (document.getElementById('asCustCcrSelect')?.value || '').trim();
        }

        if (!ccrName) {
            Toast.error('Please select or specify a MikroTik CCR Router');
            return;
        }

        deviceType = 'Customer';
        taskName = '';
        status = document.getElementById('asCustStatusSelect')?.value || document.getElementById('asCustStatus')?.value || 'active';
        description = document.getElementById('asCustDescription')?.value.trim();

        const amtVal = document.getElementById('asCustAmount')?.value;
        amount = amtVal ? parseFloat(amtVal) : 0.0;
        expiryDate = document.getElementById('asCustExpiryDate')?.value || null;
    } else {
        const targetType = document.getElementById('asSelectedTargetType')?.value || 'Switch';

        let isCustom = false;
        let customInput = null;
        let activeSelect = null;

        if (targetType === 'Switch') {
            isCustom = document.getElementById('asCustomSwitchBox')?.style.display !== 'none';
            customInput = document.getElementById('asCustomSwitchInput');
            activeSelect = document.getElementById('asSwitchSelect');
        } else if (targetType === 'MikroTik CCR') {
            isCustom = document.getElementById('asCustomMikrotikBox')?.style.display !== 'none';
            customInput = document.getElementById('asCustomMikrotikInput');
            activeSelect = document.getElementById('asMikrotikSelect');
        } else if (targetType === 'OLT') {
            isCustom = document.getElementById('asCustomOltBox')?.style.display !== 'none';
            customInput = document.getElementById('asCustomOltInput');
            activeSelect = document.getElementById('asOltSelect');
        } else if (targetType === 'Server') {
            isCustom = document.getElementById('asCustomServerBox')?.style.display !== 'none';
            customInput = document.getElementById('asCustomServerInput');
            activeSelect = document.getElementById('asServerSelect');
        }

        if (isCustom && customInput && customInput.value.trim()) {
            assignedTo = customInput.value.trim();
        } else if (activeSelect && activeSelect.selectedIndex > 0) {
            const opt = activeSelect.options[activeSelect.selectedIndex];
            assignedTo = opt.getAttribute('data-name') || opt.text.split('(')[0].trim();
        } else {
            assignedTo = document.getElementById('asIpAssignedTo')?.value.trim();
        }

        if (!assignedTo) {
            Toast.error(`Please choose or type a ${targetType} device name`);
            return;
        }

        if (targetType === 'MikroTik CCR') {
            ccrName = assignedTo;
        }

        deviceType = targetType;
        const devTypeElem = document.getElementById('asIpDeviceType');
        if (devTypeElem) devTypeElem.value = deviceType;
        taskName = '';
        status = document.getElementById('asIpStatusSelect')?.value || document.getElementById('asIpStatus')?.value || 'active';
        description = document.getElementById('asIpDescription')?.value.trim();
        amount = 0.0;
        expiryDate = null;
    }

    if (!subPoolId || !activeAssignIpsList || activeAssignIpsList.length === 0) {
        Toast.error('No IP addresses selected for assignment');
        return;
    }

    const btn = document.getElementById('btnSaveSubPoolIp');
    const origHtml = btn ? btn.innerHTML : '';
    if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Saving...'; }

    try {
        const res = await fetch(`/api/network/ipam/sub-pools/${subPoolId}/batch-assign-ips`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${auth.token}` },
            body: JSON.stringify({
                ip_addresses: activeAssignIpsList,
                assigned_to: assignedTo,
                customer_phone: customerPhone,
                ccr_name: ccrName,
                nas_address: ccrName,
                task_name: taskName,
                device_type: deviceType,
                status: status,
                description: description,
                amount: amount,
                validity_date: expiryDate,
                expiry_date: expiryDate
            })
        });
        const data = await res.json();
        if (res.ok) {
            Toast.success(data.message || `Successfully assigned ${activeAssignIpsList.length} IP(s) to "${assignedTo}"`);
            bootstrap.Modal.getInstance(document.getElementById('assignSubPoolIpModal'))?.hide();
            clearSpHostSelection();
            await inspectSubPoolHosts(subPoolId);
            await loadSubPools();
            await loadIPPools();
            await loadAllocations();
            await loadAvailableIPs();
        } else {
            Toast.error(data.error || 'Failed to assign IPs');
        }
    } catch (err) {
        console.error('Save IP assignment error:', err);
        Toast.error('Network error saving IP assignment');
    } finally {
        if (btn) { btn.disabled = false; btn.innerHTML = origHtml; }
    }
}

async function executeBatchReleaseSelected() {
    const subPoolId = document.getElementById('asIpSubPoolId')?.value;
    if (!subPoolId || selectedSpHostIps.size === 0) {
        Toast.warning('Please select at least one IP to release.');
        return;
    }

    const ipsToRelease = Array.from(selectedSpHostIps);
    if (confirm(`Are you sure you want to release ${ipsToRelease.length} selected IP address(es) back to available?`)) {
        try {
            const res = await fetch(`/api/network/ipam/sub-pools/${subPoolId}/batch-release-ips`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${auth.token}` },
                body: JSON.stringify({ ip_addresses: ipsToRelease })
            });
            const data = await res.json();
            if (res.ok) {
                Toast.success(data.message || `Released ${ipsToRelease.length} IP(s) successfully.`);
                clearSpHostSelection();
                await inspectSubPoolHosts(subPoolId);
                await loadSubPools();
                await loadIPPools();
                await loadAllocations();
                await loadAvailableIPs();
            } else {
                Toast.error(data.error || 'Failed to release IPs');
            }
        } catch (e) {
            console.error('Batch release error:', e);
            Toast.error('Network error releasing IPs');
        }
    }
}

async function confirmReleaseIp(ipAddress) {
    const subPoolId = document.getElementById('asIpSubPoolId')?.value;
    if (!subPoolId || !ipAddress) return;

    if (confirm(`Are you sure you want to release IP ${ipAddress} back to available?`)) {
        try {
            const res = await fetch(`/api/network/ipam/sub-pools/${subPoolId}/release-ip/${ipAddress}`, {
                method: 'POST',
                headers: { 'Authorization': `Bearer ${auth.token}` }
            });
            const data = await res.json();
            if (res.ok) {
                Toast.success(data.message || `IP ${ipAddress} released.`);
                await inspectSubPoolHosts(subPoolId);
                await loadSubPools();
                await loadIPPools();
                await loadAllocations();
                await loadAvailableIPs();
            } else {
                Toast.error(data.error || 'Failed to release IP');
            }
        } catch (e) {
            console.error('Release IP error:', e);
            Toast.error('Network error releasing IP');
        }
    }
}

// Sub-Pool Host IP Reservation Handlers (Single or Batch)
let activeReserveIpsList = [];

function openReserveIpModal(ipAddress, defaultPurpose = '') {
    activeReserveIpsList = [ipAddress];
    showReserveIpModal(defaultPurpose);
}

function openBatchReserveIpModal() {
    if (selectedSpHostIps.size === 0) {
        Toast.warning('Please select at least one IP address to reserve.');
        return;
    }
    activeReserveIpsList = Array.from(selectedSpHostIps);
    showReserveIpModal('');
}

function showReserveIpModal(defaultPurpose = '') {
    const wrap = document.getElementById('resIpDisplayWrap');
    if (wrap) {
        wrap.innerHTML = activeReserveIpsList.map(ip => `<span class="badge bg-warning-subtle text-warning-emphasis border border-warning me-1 mb-1 font-monospace fs-6">${escapeHtml(ip)}</span>`).join('');
    }
    const titleEl = document.getElementById('resModalTitle');
    if (titleEl) {
        titleEl.textContent = activeReserveIpsList.length === 1 ? `Reserve Sub-Pool Host IP (${activeReserveIpsList[0]})` : `Reserve ${activeReserveIpsList.length} Selected Host IPs`;
    }

    const subPoolId = document.getElementById('asIpSubPoolId')?.value;
    if (document.getElementById('resSubPoolId')) document.getElementById('resSubPoolId').value = subPoolId || '';

    const inputEl = document.getElementById('resAssignedToInput');
    if (inputEl) {
        inputEl.value = defaultPurpose || 'Reserved';
    }
    const descEl = document.getElementById('resDescriptionInput');
    if (descEl) {
        descEl.value = defaultPurpose ? `Reserved as ${defaultPurpose} for subnet` : '';
    }

    bootstrap.Modal.getOrCreateInstance(document.getElementById('reserveSubPoolIpModal')).show();
}

function setReservationPreset(val) {
    const inputEl = document.getElementById('resAssignedToInput');
    if (inputEl) inputEl.value = val;
    const descEl = document.getElementById('resDescriptionInput');
    if (descEl && !descEl.value.trim()) {
        descEl.value = `Reserved as ${val}`;
    }
}

async function handleConfirmReserveIp(e) {
    e.preventDefault();
    const subPoolId = document.getElementById('resSubPoolId')?.value;
    const assignedTo = (document.getElementById('resAssignedToInput')?.value || '').trim();
    const description = (document.getElementById('resDescriptionInput')?.value || '').trim();

    if (!subPoolId || !activeReserveIpsList || activeReserveIpsList.length === 0) {
        Toast.error('No IP addresses selected for reservation');
        return;
    }
    if (!assignedTo) {
        Toast.error('Please enter reservation purpose / target');
        return;
    }

    let devType = 'Reserved';
    const lower = assignedTo.toLowerCase();
    if (lower.includes('network') || lower.includes('net id') || lower.includes('base')) {
        devType = 'Network ID';
    } else if (lower.includes('broadcast')) {
        devType = 'Broadcast';
    } else if (lower.includes('gateway') || lower.includes('router')) {
        devType = 'Gateway';
    }

    const btn = document.getElementById('btnConfirmReserveIp');
    const origHtml = btn ? btn.innerHTML : '';
    if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Reserving...'; }

    try {
        const res = await fetch(`/api/network/ipam/sub-pools/${subPoolId}/batch-assign-ips`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${auth.token}` },
            body: JSON.stringify({
                ip_addresses: activeReserveIpsList,
                assigned_to: assignedTo,
                device_type: devType,
                status: 'reserved',
                description: description,
                amount: 0.0
            })
        });
        const data = await res.json();
        if (res.ok) {
            Toast.success(data.message || `Successfully reserved ${activeReserveIpsList.length} IP(s)`);
            bootstrap.Modal.getInstance(document.getElementById('reserveSubPoolIpModal'))?.hide();
            clearSpHostSelection();
            await inspectSubPoolHosts(subPoolId);
            await loadSubPools();
            await loadIPPools();
            await loadAllocations();
            await loadAvailableIPs();
        } else {
            Toast.error(data.error || 'Failed to reserve IPs');
        }
    } catch (err) {
        console.error('Reservation error:', err);
        Toast.error('Network error saving reservation');
    } finally {
        if (btn) { btn.disabled = false; btn.innerHTML = origHtml; }
    }
}

// -------------------------------------------------------------------------
// Direct Allocation & Available IPs Tabs
// -------------------------------------------------------------------------
async function loadAllocations() {
    try {
        const token = auth.token;
        const res = await fetch('/api/network/ipam/allocations', {
            headers: { 'Authorization': `Bearer ${token}` }
        });
        const allocs = await res.json();

        const tbody = document.getElementById('allocationsTbody');
        if (tbody) {
            if (!allocs || allocs.length === 0) {
                tbody.innerHTML = '<tr><td colspan="8" class="text-center p-4 text-muted">No allocations found</td></tr>';
                return;
            }
            tbody.innerHTML = allocs.map(a => `
                <tr>
                    <td><code class="fw-bold fs-6 text-dark">${a.ip_address}</code></td>
                    <td>${a.pool_name || 'Pool ' + a.pool_id}</td>
                    <td><strong>${escapeHtml(a.customer_name || 'N/A')}</strong></td>
                    <td><code>${a.nas_address || '-'}</code></td>
                    <td>${escapeHtml(a.description || '-')}</td>
                    <td>${formatDate(a.assigned_at)}</td>
                    <td><span class="badge bg-${a.status === 'active' ? 'success' : 'secondary'}">${a.status}</span></td>
                    <td class="text-end pe-4">
                        <button class="btn btn-sm btn-outline-danger py-0.5 px-2" onclick="releaseIP(${a.id}, '${a.ip_address}')" title="Release IP">
                            <i class="bi bi-trash me-1"></i>Release
                        </button>
                    </td>
                </tr>
            `).join('');
        }
    } catch (e) { console.error(e); }
}

// -------------------------------------------------------------------------
// Available IPs Tab with Paginated Table (50 per page default)
// -------------------------------------------------------------------------
async function loadAvailableIPs() {
    const tbody = document.getElementById('availableIpsTbody');
    if (tbody && (!allAvailableIPs || allAvailableIPs.length === 0)) {
        tbody.innerHTML = '<tr><td colspan="6" class="text-center p-4 text-muted"><span class="spinner-border spinner-border-sm me-2"></span>Loading available IPs across all pools...</td></tr>';
    }
    try {
        const token = auth.token;
        const res = await fetch('/api/network/ipam/available-ips?limit=50000', {
            headers: { 'Authorization': `Bearer ${token}` }
        });
        const availableList = await res.json();
        allAvailableIPs = Array.isArray(availableList) ? availableList : [];

        populateAvailablePoolFilter();
        filterAvailableIPs(true);
    } catch (e) {
        console.error('Failed to load available IPs', e);
        if (tbody) {
            tbody.innerHTML = '<tr><td colspan="6" class="text-center p-4 text-danger"><i class="bi bi-exclamation-triangle me-1"></i>Failed to load available IPs. Please refresh.</td></tr>';
        }
    }
}

function populateAvailablePoolFilter() {
    const select = document.getElementById('availPoolFilter');
    if (!select) return;
    const currentVal = select.value;

    const poolMap = new Map();
    if (poolsCache && poolsCache.length > 0) {
        poolsCache.forEach(p => poolMap.set(String(p.id), { id: p.id, name: p.name, cidr: p.cidr }));
    }
    allAvailableIPs.forEach(item => {
        if (item.pool_id && !poolMap.has(String(item.pool_id))) {
            poolMap.set(String(item.pool_id), { id: item.pool_id, name: item.pool_name || ('Pool #' + item.pool_id), cidr: item.cidr || '' });
        }
    });

    let optionsHtml = '<option value="">All IP Pools</option>';
    poolMap.forEach((pool, id) => {
        optionsHtml += `<option value="${id}">${escapeHtml(pool.name)} (${pool.cidr || ''})</option>`;
    });
    select.innerHTML = optionsHtml;
    if (currentVal && poolMap.has(String(currentVal))) {
        select.value = currentVal;
    }
}

function filterAvailableIPs(resetPage = false) {
    const query = (document.getElementById('availSearchInput')?.value || '').trim().toLowerCase();
    const poolFilter = document.getElementById('availPoolFilter')?.value || '';
    const typeFilter = (document.getElementById('availTypeFilter')?.value || '').toLowerCase();

    filteredAvailableIPs = allAvailableIPs.filter(item => {
        const matchPool = !poolFilter || String(item.pool_id) === String(poolFilter);
        const matchType = !typeFilter || (item.pool_type && item.pool_type.toLowerCase() === typeFilter);
        const matchQuery = !query ||
            (item.ip_address && item.ip_address.toLowerCase().includes(query)) ||
            (item.pool_name && item.pool_name.toLowerCase().includes(query)) ||
            (item.cidr && item.cidr.toLowerCase().includes(query)) ||
            (item.pool_type && item.pool_type.toLowerCase().includes(query));

        return matchPool && matchType && matchQuery;
    });

    if (resetPage) {
        availableCurrentPage = 1;
    } else {
        const totalPages = Math.ceil(filteredAvailableIPs.length / availablePageSize) || 1;
        if (availableCurrentPage > totalPages) availableCurrentPage = totalPages;
    }

    renderAvailableIPsTable();
}

function renderAvailableIPsTable() {
    const tbody = document.getElementById('availableIpsTbody');
    const infoEl = document.getElementById('availPaginationInfo');
    if (!tbody) return;

    const total = filteredAvailableIPs.length;
    if (total === 0) {
        tbody.innerHTML = '<tr><td colspan="6" class="text-center p-4 text-muted"><i class="bi bi-info-circle me-1"></i>No available IPs match the selected filters.</td></tr>';
        if (infoEl) infoEl.textContent = 'Showing 0 of 0 available IPs';
        renderAvailablePaginationUl(0);
        return;
    }

    const totalPages = Math.ceil(total / availablePageSize);
    if (availableCurrentPage < 1) availableCurrentPage = 1;
    if (availableCurrentPage > totalPages) availableCurrentPage = totalPages;

    const startIndex = (availableCurrentPage - 1) * availablePageSize;
    const endIndex = Math.min(startIndex + availablePageSize, total);
    const pageItems = filteredAvailableIPs.slice(startIndex, endIndex);

    tbody.innerHTML = pageItems.map(ip => {
        const poolType = (ip.pool_type || 'public').toLowerCase();
        const badgeColor = poolType === 'public' ? 'primary' : (poolType === 'private' ? 'secondary' : 'info');

        return `
        <tr>
            <td><code class="fs-6 fw-bold text-dark font-monospace">${ip.ip_address}</code></td>
            <td><strong>${escapeHtml(ip.pool_name || ('Pool #' + ip.pool_id))}</strong></td>
            <td><span class="badge bg-${badgeColor}-subtle text-${badgeColor} border border-${badgeColor} text-capitalize">${poolType}</span></td>
            <td><code class="text-muted">${ip.cidr || '-'}</code></td>
            <td><span class="badge bg-success-subtle text-success border border-success"><i class="bi bi-check-circle me-1"></i>Available</span></td>
            <td class="text-end pe-3">
                <button class="btn btn-sm btn-outline-primary py-0.5 px-2.5" onclick="assignAvailableIP('${ip.ip_address}', '${ip.pool_id}')" title="Allocate this IP">
                    <i class="bi bi-person-plus me-1"></i>Assign IP
                </button>
            </td>
        </tr>`;
    }).join('');

    if (infoEl) {
        infoEl.innerHTML = `Showing <strong>${(startIndex + 1).toLocaleString()}</strong> to <strong>${endIndex.toLocaleString()}</strong> of <strong>${total.toLocaleString()}</strong> available IPs`;
    }

    renderAvailablePaginationUl(totalPages);
}

function changeAvailablePage(page) {
    const totalPages = Math.ceil(filteredAvailableIPs.length / availablePageSize) || 1;
    if (page < 1 || page > totalPages) return;
    availableCurrentPage = page;
    renderAvailableIPsTable();
}

function changeAvailablePageSize(size) {
    if (size === 'all') {
        availablePageSize = 999999;
    } else {
        availablePageSize = parseInt(size, 10) || 50;
    }
    availableCurrentPage = 1;
    renderAvailableIPsTable();
}

function renderAvailablePaginationUl(totalPages) {
    const ul = document.getElementById('availPaginationUl');
    if (!ul) return;
    if (totalPages <= 1) {
        ul.innerHTML = '';
        return;
    }

    let html = '';
    const prevDisabled = (availableCurrentPage === 1) ? 'disabled' : '';
    html += `<li class="page-item ${prevDisabled}">
        <button class="page-link py-1 px-2.5 text-xs" onclick="changeAvailablePage(${availableCurrentPage - 1})" aria-label="Previous">
            <i class="bi bi-chevron-left me-1"></i>Prev
        </button>
    </li>`;

    let startPage = Math.max(1, availableCurrentPage - 2);
    let endPage = Math.min(totalPages, startPage + 4);
    if (endPage - startPage < 4) {
        startPage = Math.max(1, endPage - 4);
    }

    if (startPage > 1) {
        html += `<li class="page-item"><button class="page-link py-1 px-2 text-xs" onclick="changeAvailablePage(1)">1</button></li>`;
        if (startPage > 2) {
            html += `<li class="page-item disabled"><span class="page-link py-1 px-1 text-xs">...</span></li>`;
        }
    }

    for (let p = startPage; p <= endPage; p++) {
        const active = (p === availableCurrentPage) ? 'active fw-bold' : '';
        html += `<li class="page-item ${active}"><button class="page-link py-1 px-2.5 text-xs" onclick="changeAvailablePage(${p})">${p}</button></li>`;
    }

    if (endPage < totalPages) {
        if (endPage < totalPages - 1) {
            html += `<li class="page-item disabled"><span class="page-link py-1 px-1 text-xs">...</span></li>`;
        }
        html += `<li class="page-item"><button class="page-link py-1 px-2 text-xs" onclick="changeAvailablePage(${totalPages})">${totalPages}</button></li>`;
    }

    const nextDisabled = (availableCurrentPage === totalPages) ? 'disabled' : '';
    html += `<li class="page-item ${nextDisabled}">
        <button class="page-link py-1 px-2.5 text-xs" onclick="changeAvailablePage(${availableCurrentPage + 1})" aria-label="Next">
            Next<i class="bi bi-chevron-right ms-1"></i>
        </button>
    </li>`;

    ul.innerHTML = html;
}

function assignAvailableIP(ipAddress, poolId) {
    const modalPoolSelect = document.getElementById('modalPoolSelect');
    if (modalPoolSelect) modalPoolSelect.value = poolId;

    const modeManual = document.getElementById('modeManual');
    if (modeManual) {
        modeManual.checked = true;
        toggleIPInput(modeManual);
    }

    const ipInput = document.querySelector('#manualIPField input[name="ip_address"]');
    if (ipInput) ipInput.value = ipAddress;

    const modal = bootstrap.Modal.getOrCreateInstance(document.getElementById('allocateIPModal'));
    modal.show();
}

function openAllocateModal() {
    const modal = bootstrap.Modal.getOrCreateInstance(document.getElementById('allocateIPModal'));
    modal.show();
}

async function handleAllocateIP(e) {
    e.preventDefault();
    const formData = new FormData(e.target);
    const data = Object.fromEntries(formData.entries());
    if (data.allocation_mode === 'auto' || !data.ip_address) {
        delete data.ip_address;
    }

    try {
        const res = await fetch('/api/network/ipam/allocations', {
            method: 'POST',
            headers: {
                'Authorization': `Bearer ${auth.token}`,
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(data)
        });
        if (res.ok) {
            Toast.success('IP Allocated successfully');
            bootstrap.Modal.getInstance(document.getElementById('allocateIPModal')).hide();
            e.target.reset();
            await loadAllocations();
            await loadAvailableIPs();
            await loadIPPools();
        } else {
            const err = await res.json();
            Toast.error(err.error || 'Failed to allocate');
        }
    } catch (e) { console.error(e); }
}

async function releaseIP(id, ip) {
    Modal.confirm('Release IP', `Are you sure you want to release ${ip}?`, async () => {
        try {
            const res = await fetch(`/api/network/ipam/allocations/${id}`, {
                method: 'DELETE',
                headers: { 'Authorization': `Bearer ${auth.token}` }
            });
            if (res.ok) {
                Toast.success('IP released');
                await loadAllocations();
                await loadAvailableIPs();
                await loadIPPools();
                if (activeParentPoolHostData && activeParentPoolHostData.pool) {
                    await inspectParentPoolIps(activeParentPoolHostData.pool.id);
                }
            }
        } catch (e) { console.error(e); }
    });
}

function toggleIPInput(elem) {
    const manualField = document.getElementById('manualIPField');
    if (manualField) {
        manualField.style.display = (elem.value === 'manual') ? 'block' : 'none';
        const input = manualField.querySelector('input');
        if (elem.value === 'manual' && input) input.focus();
    }
}
