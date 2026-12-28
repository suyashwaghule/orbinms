// State Management
let allOlts = [];
let currentOltId = null;
let allOnus = [];
let activeOnuId = null;
let currentActiveOnu = null;
let lastLiveConfigData = null;

// Ensure user authorization
if (typeof auth !== 'undefined' && auth.protectPage) {
    auth.protectPage(['network', 'admin']);
}

document.addEventListener('DOMContentLoaded', async () => {
    if (typeof auth !== 'undefined' && auth.user) {
        const userEl = document.getElementById('userName');
        if (userEl) userEl.textContent = auth.user.name || auth.user.email || 'NOC Operator';
    }

    // Theme toggle is handled globally by ThemeManager in common.js (Level 3 ONU page omits OLT sub-navbar)
    await loadOlts();

    // Initialize Subsystem Config Section from URL parameter ?section=... or hash
    const urlParams = new URLSearchParams(window.location.search);
    const qSection = urlParams.get('section') || window.location.hash.replace('#', '').replace(/^window/i, '').toLowerCase();
    selectConfigSection(qSection || 'overview', false);

    window.addEventListener('popstate', () => {
        const p = new URLSearchParams(window.location.search);
        const s = p.get('section') || window.location.hash.replace('#', '').replace(/^window/i, '').toLowerCase() || 'overview';
        selectConfigSection(s, false);
    });
});

function returnToOltDiagnostics() {
    if (currentOltId) {
        window.location.href = `olt-details.html?id=${currentOltId}`;
    } else {
        window.location.href = 'olt-details.html';
    }
}

function showRequireOltGate(olts) {
    const subnavEl = document.getElementById('oltSubnavMount');
    if (subnavEl) subnavEl.style.display = 'none';
    document.getElementById('selectTargetOnu')?.classList.add('d-none');
    document.getElementById('btnTopFetchLive')?.classList.add('d-none');
    document.getElementById('btnTopSaveFlash')?.classList.add('d-none');
    document.getElementById('onuWriteReadOnlyBanner')?.classList.add('d-none');
    document.getElementById('onuSelectOnuGate')?.classList.add('d-none');
    document.getElementById('onuWriteWorkspace')?.classList.add('d-none');

    const hdrSel = document.getElementById('oltTargetSelect');
    if (hdrSel) {
        hdrSel.innerHTML = '<option value="">Open an OLT first...</option>';
        hdrSel.disabled = true;
    }

    const gate = document.getElementById('onuRequireOltGate');
    if (!gate) return;
    gate.classList.remove('d-none');

    const list = Array.isArray(olts) ? olts : [];
    const optsHtml = list.length
        ? list.map(o => `<option value="${escapeHtml(o.id)}">${escapeHtml(o.name)} (${escapeHtml(o.ip_address)}) - ${escapeHtml(o.vendor || 'OLT')}</option>`).join('')
        : '<option value="">No OLT devices configured</option>';

    gate.innerHTML = `
        <div class="card border-0 shadow-sm mx-auto my-4" style="max-width:600px;">
            <div class="card-body p-4 text-center">
                <div class="d-inline-flex align-items-center justify-content-center rounded-circle mb-3"
                    style="width:52px;height:52px;background:var(--orbi-violet-soft,#f3eeff);color:var(--orbi-violet,#7c3aed);font-size:1.35rem;">
                    <i class="bi bi-hdd-network"></i>
                </div>
                <h5 class="fw-bold mb-1">Open a Specific OLT First</h5>
                <p class="text-muted small mb-3">
                    ONU Write Center requires an active OLT and selected ONU. Select an OLT below or open one from OLT Management to continue.
                </p>
                ${list.length ? `
                    <div class="d-flex flex-wrap gap-2 justify-content-center mb-3">
                        <select id="onuGateOltSelect" class="form-select form-select-sm" style="max-width:340px;">${optsHtml}</select>
                        <button type="button" id="onuGateOpenOltBtn" class="btn btn-sm btn-primary fw-semibold px-3">
                            <i class="bi bi-box-arrow-in-right me-1"></i>Open Selected OLT
                        </button>
                    </div>
                ` : ''}
                <a href="olt-details.html" class="btn btn-sm btn-outline-secondary">
                    <i class="bi bi-grid me-1"></i>Go to OLT Management (All OLTs)
                </a>
            </div>
        </div>
    `;

    const openBtn = document.getElementById('onuGateOpenOltBtn');
    const gateSel = document.getElementById('onuGateOltSelect');
    if (openBtn && gateSel) {
        openBtn.addEventListener('click', () => {
            const chosen = gateSel.value;
            if (!chosen) return;
            if (window.OrbiOltSubnav) OrbiOltSubnav.setActiveOltId(chosen);
            window.location.href = `onu-operations.html?id=${encodeURIComponent(chosen)}`;
        });
    }
}

function updateOnuWorkspaceVisibility(hasOnu) {
    const ws = document.getElementById('onuWriteWorkspace');
    const promptGate = document.getElementById('onuSelectOnuGate');
    const fetchBtn = document.getElementById('btnTopFetchLive');
    const refreshBtn = document.getElementById('btnRefreshTarget');
    const saveFlashBtn = document.getElementById('btnTopSaveFlash');

    if (ws) ws.classList.toggle('d-none', !hasOnu);
    if (promptGate) promptGate.classList.toggle('d-none', hasOnu);
    if (fetchBtn) fetchBtn.disabled = !hasOnu;
    if (refreshBtn) refreshBtn.disabled = !hasOnu;
    if (saveFlashBtn && !hasOnu) saveFlashBtn.disabled = true;

    if (!hasOnu) renderOnuSelectQuickList();
}

function renderOnuSelectQuickList() {
    const box = document.getElementById('onuGateQuickList');
    const sub = document.getElementById('onuSelectGateSubtitle');
    if (!box) return;

    if (!allOnus || !allOnus.length) {
        if (sub) sub.textContent = 'No ONUs discovered on this OLT yet. Discover or authorize unassigned ONUs on the ONUs page first.';
        const autoUrl = currentOltId ? `olt-onus.html?id=${encodeURIComponent(currentOltId)}&mode=autofind` : 'olt-details.html';
        box.innerHTML = `<a href="${autoUrl}" class="btn btn-sm btn-outline-primary"><i class="bi bi-inbox me-1"></i>Open OLT Auto-Find &amp; ONUs</a>`;
        return;
    }

    if (sub) sub.textContent = `Choose one of ${allOnus.length} ONUs on this OLT (or use the Target ONU dropdown above) to unlock all operation tabs.`;
    const sample = allOnus.slice(0, 12);
    box.innerHTML = sample.map(o => {
        const val = o.id || o.onu_index;
        const isOnline = String(o.status || '').toUpperCase() === 'ONLINE';
        const pNum = o.pon_num || o.pon_index || o.pon_port_id || 1;
        const isEpon = (o.pon_name && o.pon_name.toUpperCase().startsWith('EPON')) || (o.pon_port_name && o.pon_port_name.toUpperCase().startsWith('EPON')) || (o.name && o.name.toUpperCase().startsWith('EPON'));
        const prefix = isEpon ? 'EPON0/' : 'GPON0/';
        const tag = o.onu_id || `${prefix}${pNum}:${o.onu_index}`;
        const label = o.descriptions || o.customer_name || o.name || o.serial_number || tag;
        return `
            <button type="button" class="btn btn-sm btn-outline-secondary d-inline-flex align-items-center gap-2"
                onclick="pickQuickTargetOnu('${escapeForAttr(val)}')">
                <span class="rounded-circle d-inline-block" style="width:7px;height:7px;background:${isOnline ? '#10b981' : '#ef4444'};"></span>
                <span class="font-monospace fw-bold">${escapeHtml(tag)}</span>
                <span class="text-muted text-truncate" style="max-width:140px;">${escapeHtml(label)}</span>
            </button>
        `;
    }).join('') + (allOnus.length > 12 ? `<span class="small text-muted align-self-center ms-1">+${allOnus.length - 12} more in dropdown above</span>` : '');
}

async function pickQuickTargetOnu(val) {
    const sel = document.getElementById('selectTargetOnu');
    if (!sel) return;
    sel.value = String(val);
    await onOnuChange();
}

async function loadOlts() {
    const select = document.getElementById('selectTargetOlt');
    if (!select) return;

    try {
        const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : '';
        const res = await fetch('/api/network/olts', {
            headers: { 'Authorization': `Bearer ${token}`, 'Accept': 'application/json' },
            credentials: 'include'
        });

        if (res.ok) {
            const data = await res.json();
            allOlts = data.items || data.data || data.olts || (Array.isArray(data) ? data : []);

            const urlParams = new URLSearchParams(window.location.search);
            const qOltId = (urlParams.get('olt_id') || urlParams.get('id') || '').trim();
            const matchedOlt = qOltId && allOlts.find(o => String(o.id) === String(qOltId));

            if (!allOlts.length || !matchedOlt) {
                showRequireOltGate(allOlts);
                return;
            }

            document.getElementById('onuRequireOltGate')?.classList.add('d-none');
            document.getElementById('selectTargetOnu')?.classList.remove('d-none');
            document.getElementById('btnTopFetchLive')?.classList.remove('d-none');
            document.getElementById('btnTopSaveFlash')?.classList.remove('d-none');
            const backBtn = document.getElementById('btnBackToOnus');
            if (backBtn) backBtn.href = `olt-onus.html?id=${encodeURIComponent(matchedOlt.id)}`;
            const hdrOltName = document.getElementById('onuHeaderOltName');
            if (hdrOltName) hdrOltName.textContent = `${matchedOlt.name} (${matchedOlt.ip_address})`;

            select.innerHTML = allOlts.map(o => `
                <option value="${o.id}">${escapeHtml(o.name)} (${escapeHtml(o.ip_address)}) - ${escapeHtml(o.vendor || 'SyROtech')}</option>
            `).join('');
            select.value = String(matchedOlt.id);

            currentOltId = select.value;
            const hdrSel = document.getElementById('oltTargetSelect');
            if (hdrSel) {
                hdrSel.disabled = false;
                hdrSel.innerHTML = select.innerHTML;
                if (currentOltId) hdrSel.value = currentOltId;
            }
            if (window.OrbiOltSubnav && currentOltId) OrbiOltSubnav.setActiveOltId(currentOltId);
            await onOltChange();
        } else {
            showRequireOltGate([]);
        }
    } catch (err) {
        console.error('Failed to load OLTs:', err);
        showRequireOltGate([]);
    }
}

function getActiveOltObject() {
    return (allOlts || []).find(o => String(o.id) === String(currentOltId)) || null;
}

function applyOltReadOnlyGate() {
    const olt = getActiveOltObject();
    const hasSubnav = Boolean(window.OrbiOltSubnav && typeof OrbiOltSubnav.getMonitoringSummary === 'function');
    const summary = (olt && hasSubnav)
        ? OrbiOltSubnav.getMonitoringSummary(olt)
        : { isIcmpOnly: false, methodLabel: 'SNMPv2c', accessLabel: 'Read-Only', isReadOnly: !Boolean(olt && olt.write_privilege_enabled) };
    const userReadOnly = Boolean(window.OrbiOltSubnav && typeof OrbiOltSubnav.isCurrentUserReadOnly === 'function' && OrbiOltSubnav.isCurrentUserReadOnly());

    if (olt && hasSubnav && typeof OrbiOltSubnav.updateActiveOltContext === 'function') {
        OrbiOltSubnav.updateActiveOltContext(olt);
    }

    const accessBadge = document.getElementById('headerAccessModeBadge');
    if (accessBadge && olt) {
        const baseLabel = summary.isIcmpOnly ? 'Ping Only (No Write)' : `${summary.methodLabel} - ${summary.accessLabel}`;
        accessBadge.textContent = userReadOnly ? `${baseLabel} | Role: Read-Only` : baseLabel;
        accessBadge.className = (summary.isReadOnly || userReadOnly)
            ? 'badge bg-warning-subtle text-warning-emphasis border border-warning font-monospace'
            : 'badge bg-info-subtle text-info-emphasis border border-info font-monospace';
    }

    const roBanner = document.getElementById('onuWriteReadOnlyBanner');
    const enableLink = document.getElementById('btnEnableOltWriteLink');
    if (enableLink && currentOltId) {
        enableLink.href = `olt-tools.html?id=${encodeURIComponent(currentOltId)}#rw`;
        enableLink.classList.toggle('d-none', userReadOnly);
    }
    const showBanner = Boolean((olt && summary.isReadOnly) || userReadOnly);
    if (roBanner) {
        roBanner.classList.toggle('d-none', !showBanner);
        roBanner.classList.toggle('d-flex', showBanner);
        const titleEl = document.getElementById('onuReadOnlyTitle');
        const descEl = document.getElementById('onuReadOnlyDesc');
        if (userReadOnly) {
            if (titleEl) titleEl.textContent = 'Your Account is Read-Only:';
            if (descEl) descEl.textContent = 'Your operator role only has viewing permissions. You can inspect live optical and ONU settings, while configuration changes are disabled.';
        } else {
            if (titleEl) titleEl.textContent = 'Read-Only Monitoring Mode Active:';
            if (descEl) {
                descEl.textContent = summary.isIcmpOnly
                    ? 'This OLT is monitored via Ping Only (ICMP). SNMP live inspection and remote ONU configuration are disabled.'
                    : `This OLT is monitored via ${summary.methodLabel} in Read-Only mode. Live inspection works, while remote ONU changes and Flash saves are disabled.`;
            }
        }
    }

    const writeDisabled = Boolean(!activeOnuId || userReadOnly || (olt && summary.isReadOnly));
    const writeButtonIds = [
        'btnTopSaveFlash', 'btnAdminSuspend', 'btnRestartAutoNeg', 'btnSaveLan',
        'btnSaveWifi', 'btnSaveWan', 'btnSaveDhcp', 'btnSaveSpeed',
        'btnSaveLock', 'btnFlushMac', 'btnToggleCatv', 'btnConfirmAuthorize'
    ];
    writeButtonIds.forEach(id => {
        const b = document.getElementById(id);
        if (!b) return;
        b.disabled = writeDisabled;
        if (writeDisabled) b.setAttribute('title', 'Locked: OLT is in Read-Only monitoring mode');
        else b.removeAttribute('title');
    });

    document.querySelectorAll('#windowLifecycle button, #autoFindTbody button').forEach(btn => {
        btn.disabled = writeDisabled;
        if (writeDisabled) btn.setAttribute('title', 'Locked: OLT is in Read-Only monitoring mode');
    });

    document.querySelectorAll('#onuConfigLeftRail .orbi-local-rail-btn[data-requires-rw="true"] .orbi-local-rail-lock').forEach(ico => {
        ico.classList.toggle('d-none', !writeDisabled);
    });
}

async function syncHeaderOltToDeck(val) {
    const deckSel = document.getElementById('selectTargetOlt');
    if (deckSel && val && deckSel.value !== String(val)) {
        deckSel.value = val;
        await onOltChange();
    }
}

async function onOltChange() {
    const selectOlt = document.getElementById('selectTargetOlt');
    const selectOnu = document.getElementById('selectTargetOnu');
    if (!selectOlt || !selectOnu) return;

    currentOltId = selectOlt.value;
    if (!currentOltId) return;

    activeOnuId = null;
    currentActiveOnu = null;
    lastLiveConfigData = null;
    resetTargetDisplays();
    allOnus = [];
    updateOnuWorkspaceVisibility(false);

    try {
        const u = new URL(window.location.href);
        if (u.searchParams.get('id') !== String(currentOltId)) {
            u.searchParams.set('id', currentOltId);
            u.searchParams.delete('onu_id');
            window.history.replaceState({}, '', u.pathname + u.search + u.hash);
        }
    } catch (_) { }

    const hdrSel = document.getElementById('oltTargetSelect');
    if (hdrSel && hdrSel.value !== String(currentOltId)) hdrSel.value = String(currentOltId);
    if (window.OrbiOltSubnav) OrbiOltSubnav.setActiveOltId(currentOltId);
    applyOltReadOnlyGate();

    selectOnu.innerHTML = '<option value="">Loading ONUs for this OLT...</option>';

    try {
        const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : '';
        const res = await fetch(`/api/network/olts/${currentOltId}/onus`, {
            headers: { 'Authorization': `Bearer ${token}`, 'Accept': 'application/json' },
            credentials: 'include'
        });

        if (res.ok) {
            const data = await res.json();
            allOnus = data.items || data.data || data.onus || (Array.isArray(data) ? data : []);

            if (!allOnus.length) {
                selectOnu.innerHTML = '<option value="">No ONUs found on this OLT</option>';
                updateOnuWorkspaceVisibility(false);
                return;
            }

            selectOnu.innerHTML = `<option value="">-- Select Target ONU (${allOnus.length} available) --</option>` + allOnus.map(o => {
                const isOnline = (o.status || '').toUpperCase() === 'ONLINE';
                const pNum = o.pon_num || o.pon_index || (o.pon_port_id ? o.pon_port_id : 1);
                const isEpon = (o.pon_name && o.pon_name.toUpperCase().startsWith('EPON')) || (o.pon_port_name && o.pon_port_name.toUpperCase().startsWith('EPON')) || (o.name && o.name.toUpperCase().startsWith('EPON'));
                const prefix = isEpon ? 'EPON0/' : 'GPON0/';
                const onuTag = o.onu_id || `${prefix}${pNum}:${o.onu_index}`;
                const sn = o.serial_number || o.info || '-';
                const rawDesc = String(o.descriptions || o.customer_name || o.name || '').trim();
                const showDesc = rawDesc && rawDesc !== '-' && rawDesc.toUpperCase() !== onuTag.toUpperCase();
                const labelSuffix = showDesc ? ` - ${rawDesc}` : '';
                return `<option value="${o.id || o.onu_index}">${escapeHtml(onuTag)}${escapeHtml(labelSuffix)} [${escapeHtml(sn)}] (${isOnline ? 'Online' : 'Offline'})</option>`;
            }).join('');

            // Only unlock operation tabs automatically when a specific ?onu_id= is explicitly requested
            const urlParams = new URLSearchParams(window.location.search);
            const qOnuId = urlParams.get('onu_id');
            if (qOnuId && allOnus.some(o => String(o.id || o.onu_index) === String(qOnuId))) {
                selectOnu.value = qOnuId;
                await onOnuChange();
            } else {
                selectOnu.value = '';
                updateOnuWorkspaceVisibility(false);
            }
        } else {
            selectOnu.innerHTML = '<option value="">Failed to load ONUs</option>';
            updateOnuWorkspaceVisibility(false);
        }
    } catch (err) {
        console.error('Failed to load ONUs:', err);
        selectOnu.innerHTML = '<option value="">Network error loading ONUs</option>';
        updateOnuWorkspaceVisibility(false);
    }

    // Load Auto-Find queue for this OLT
    loadAutoFindQueue();
}

async function onOnuChange() {
    const selectOnu = document.getElementById('selectTargetOnu');
    if (!selectOnu) return;
    activeOnuId = selectOnu.value;
    if (!activeOnuId) {
        currentActiveOnu = null;
        lastLiveConfigData = null;
        resetTargetDisplays();
        updateOnuWorkspaceVisibility(false);
        try {
            const u = new URL(window.location.href);
            u.searchParams.delete('onu_id');
            window.history.replaceState({}, '', u.pathname + u.search + u.hash);
        } catch (_) { }
        return;
    }

    updateOnuWorkspaceVisibility(true);
    applyOltReadOnlyGate();
    try {
        const u = new URL(window.location.href);
        u.searchParams.set('onu_id', activeOnuId);
        window.history.replaceState({}, '', u.pathname + u.search + u.hash);
    } catch (_) { }

    await loadActiveOnuMetadata();
    await fetchLiveConfig(true);
    if (currentActiveSection === 'overview' || currentActiveSection === 'telemetry') {
        loadOnuWriteTelemetryGraphs();
    }
}

async function loadOnuWriteTelemetryGraphs() {
    if (!activeOnuId || !window.OrbiOltCharts) return;
    window.OrbiOltCharts.setTokenProvider(() => (typeof auth !== 'undefined' && auth.token) ? auth.token : '');
    await Promise.all([
        window.OrbiOltCharts.loadOnuOpticalChart(activeOnuId),
        window.OrbiOltCharts.loadOnuTrafficCharts(activeOnuId)
    ]);
}

async function reloadTargetOnuData() {
    if (!activeOnuId) return;
    await loadActiveOnuMetadata();
    await fetchLiveConfig(false);
}

function resetTargetDisplays() {
    document.getElementById('ribbonOnuId').textContent = '-';
    document.getElementById('ribbonSerial').textContent = '-';
    document.getElementById('ribbonModel').textContent = '-';
    document.getElementById('ribbonRxPower').textContent = '-';
    document.getElementById('ribbonTxPower').textContent = '-';
    document.getElementById('ribbonDistance').textContent = '-';
}

async function loadActiveOnuMetadata() {
    if (!activeOnuId) return;

    try {
        const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : '';
        const res = await fetch(`/api/network/onus/${activeOnuId}`, {
            headers: { 'Authorization': `Bearer ${token}` }
        });

        if (res.ok) {
            const onu = await res.json();
            currentActiveOnu = onu;

            const isOnline = (onu.status || '').toUpperCase() === 'ONLINE';
            const linkBadge = document.getElementById('headerLinkStatusBadge');
            if (linkBadge) {
                linkBadge.className = isOnline ? 'badge bg-success-subtle text-success border border-success font-monospace' : 'badge bg-danger-subtle text-danger border border-danger font-monospace';
                linkBadge.textContent = onu.status || 'UNKNOWN';
            }

            const pNum = onu.pon_num || onu.pon_index || (onu.pon_port_id ? onu.pon_port_id : 1);
            const isEpon = onu.is_epon || (onu.pon_port_name && onu.pon_port_name.toUpperCase().startsWith('EPON')) || (onu.name && onu.name.toUpperCase().startsWith('EPON'));
            const prefix = isEpon ? 'EPON0/' : 'GPON0/';
            const onuTag = onu.onu_id || `${prefix}${pNum}:${onu.onu_index}`;

            document.getElementById('ribbonOnuId').textContent = onuTag;
            document.getElementById('ribbonSerial').textContent = onu.serial_number || onu.info || '-';
            document.getElementById('ribbonSerial').setAttribute('title', onu.serial_number || onu.info || '-');
            document.getElementById('ribbonModel').textContent = onu.model || onu.vendor_id || 'SyROtech ONT';

            const rx = (onu.rx_power_dbm !== null && onu.rx_power_dbm !== undefined) ? `${parseFloat(onu.rx_power_dbm).toFixed(2)} dBm` : '-';
            const tx = (onu.tx_power_dbm !== null && onu.tx_power_dbm !== undefined) ? `+${parseFloat(onu.tx_power_dbm).toFixed(2)} dBm` : '-';
            const dist = (onu.distance_m && onu.distance_m > 0) ? `${onu.distance_m} m` : '-';

            document.getElementById('ribbonRxPower').textContent = rx;
            document.getElementById('ribbonTxPower').textContent = tx;
            document.getElementById('ribbonDistance').textContent = dist;

            // Sync Suspend / Admin State
            const isSuspended = (onu.admin_state === 'deactivated' || onu.admin_state === 'suspended' || onu.status === 'DEACTIVATED');
            const cardBadge = document.getElementById('cardDataPlaneBadge');
            const btnAdmin = document.getElementById('btnAdminSuspend');
            const iconAdmin = document.getElementById('iconAdminSuspend');
            const textAdmin = document.getElementById('textAdminSuspend');

            if (cardBadge) {
                cardBadge.className = isSuspended ? 'badge bg-warning text-dark font-monospace px-3 py-1 mb-2' : 'badge bg-success font-monospace px-3 py-1 mb-2';
                cardBadge.textContent = isSuspended ? 'SUSPENDED' : 'ACTIVE';
            }
            if (btnAdmin) {
                btnAdmin.setAttribute('data-state', isSuspended ? 'deactivated' : 'activated');
                btnAdmin.className = isSuspended ? 'btn btn-outline-success btn-sm w-100 fw-semibold' : 'btn btn-outline-warning btn-sm w-100 fw-semibold';
            }
            if (iconAdmin) iconAdmin.className = isSuspended ? 'bi bi-play-circle me-1' : 'bi bi-pause-circle me-1';
            if (textAdmin) textAdmin.textContent = isSuspended ? 'Activate Subscriber' : 'Suspend Subscriber';

            // Sync CATV
            const isCatv = onu.catv_enabled === true || onu.catv_status === 'enabled' || onu.catv_status === 1;
            const catvBadge = document.getElementById('catvStatusBadge');
            const btnCatv = document.getElementById('btnToggleCatv');
            if (catvBadge) {
                catvBadge.className = isCatv ? 'badge bg-success font-monospace fs-6 px-3 py-1' : 'badge bg-secondary font-monospace fs-6 px-3 py-1';
                catvBadge.textContent = isCatv ? 'ACTIVE / OUTPUT ON' : 'DISABLED / MUTED';
            }
            if (btnCatv) {
                btnCatv.setAttribute('data-enabled', isCatv ? '1' : '0');
                btnCatv.className = isCatv ? 'btn btn-danger btn-sm w-100 fw-semibold' : 'btn btn-outline-secondary btn-sm w-100 fw-semibold';
            }

            // Sync Default VLAN if present
            const wanVlanInput = document.getElementById('wanVlanId');
            if (wanVlanInput && (onu.primary_vlan || onu.vlan_id)) {
                wanVlanInput.value = onu.primary_vlan || onu.vlan_id;
            }
            applyOltReadOnlyGate();
        }
    } catch (err) {
        console.warn('Failed to load active ONU metadata', err);
    }
}

async function fetchLiveConfig(silent = false) {
    if (!activeOnuId) return;

    const btn = document.getElementById('btnTopFetchLive');
    const syncBadge = document.getElementById('syncStatusBadge');
    if (btn && !silent) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Querying Hardware...';
    }
    if (syncBadge) {
        syncBadge.className = 'badge bg-light text-secondary border font-monospace small';
        syncBadge.textContent = 'Reading live settings from OLT...';
    }

    try {
        const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : '';
        const res = await fetch(`/api/network/onus/${activeOnuId}/live-config`, {
            headers: { 'Authorization': `Bearer ${token}` }
        });

        const json = await res.json().catch(() => ({}));
        if (res.ok && json.success && json.data) {
            const d = json.data;
            lastLiveConfigData = d;

            if (syncBadge) {
                syncBadge.textContent = json.snmp_live ? 'Live OLT Settings Loaded' : 'Cached Settings (Last Poll)';
                syncBadge.className = json.snmp_live ? 'badge bg-success-subtle text-success border border-success font-monospace small' : 'badge bg-warning-subtle text-warning border border-warning font-monospace small';
            }

            // 1. WAN Editor Form
            if (d.wan_connections && d.wan_connections.length > 0) {
                const w = d.wan_connections[0];
                const modeEl = document.getElementById('wanConnMode');
                if (modeEl && w.type) modeEl.value = (w.type === 'bridge' ? '2' : '1');
                const vlanEl = document.getElementById('wanVlanId');
                if (vlanEl && w.vlan_id !== undefined) vlanEl.value = w.vlan_id;
                const userEl = document.getElementById('wanPppoeUser');
                if (userEl && w.pppoe_username !== undefined) userEl.value = w.pppoe_username;
                const passEl = document.getElementById('wanPppoePass');
                if (passEl && w.pppoe_password !== undefined) passEl.value = w.pppoe_password;
                const mtuEl = document.getElementById('wanMtu');
                if (mtuEl && w.mtu !== undefined) mtuEl.value = w.mtu;
                const srvEl = document.getElementById('wanServiceName');
                if (srvEl && w.pppoe_server !== undefined) srvEl.value = w.pppoe_server;
            }

            // 2. Wi-Fi Switch Editor Form
            if (d.wifi_switches && d.wifi_switches.length > 0) {
                const sw = d.wifi_switches[0];
                const swEl = document.getElementById('wifiSwitch');
                if (swEl && sw.status) swEl.value = (sw.status === 'enable' ? '1' : '0');
                const chEl = document.getElementById('wifiChannel');
                if (chEl && sw.channel !== undefined) chEl.value = sw.channel;
                const pwrEl = document.getElementById('wifiPowerRange');
                if (pwrEl && sw.power_dbm !== undefined) {
                    pwrEl.value = sw.power_dbm;
                    const badge = document.getElementById('wifiPowerBadge');
                    if (badge) badge.textContent = sw.power_dbm + ' dBm';
                }
            }

            // 3. Wi-Fi SSID Editor Form
            if (d.wifi_ssids && d.wifi_ssids.length > 0) {
                const sid = d.wifi_ssids[0];
                const ssidEl = document.getElementById('wifiSsid');
                if (ssidEl && sid.name) ssidEl.value = sid.name;
                const passEl = document.getElementById('wifiPassword');
                if (passEl && sid.password) passEl.value = sid.password;
                const hideEl = document.getElementById('wifiHide');
                if (hideEl && sid.hide) hideEl.value = (sid.hide === 'enable' ? '1' : '0');
            }

            // 4. LAN Ports Editor Form
            if (d.lan_ports && d.lan_ports.length > 0) {
                const lp = d.lan_ports[0];
                const adminEl = document.getElementById('lanAdminState');
                if (adminEl && lp.admin_status) adminEl.value = (lp.admin_status === 'enable' ? '1' : '2');
            }

            // 5. DHCP Server Editor Form
            if (d.dhcp_server) {
                const ds = d.dhcp_server;
                const enEl = document.getElementById('dhcpEnable');
                if (enEl && ds.enabled !== undefined) enEl.value = ds.enabled ? '1' : '0';
                const ipEl = document.getElementById('dhcpLanIp');
                if (ipEl && ds.lan_ip) ipEl.value = ds.lan_ip;
                const maskEl = document.getElementById('dhcpLanMask');
                if (maskEl && ds.lan_mask) maskEl.value = ds.lan_mask;
                const bEl = document.getElementById('dhcpBeginIp');
                if (bEl && ds.begin_ip) bEl.value = ds.begin_ip;
                const eEl = document.getElementById('dhcpEndIp');
                if (eEl && ds.end_ip) eEl.value = ds.end_ip;
                const lEl = document.getElementById('dhcpLease');
                if (lEl && ds.lease_time) lEl.value = ds.lease_time;
                const dns1El = document.getElementById('dhcpDns1');
                if (dns1El && ds.master_dns) dns1El.value = ds.master_dns;
                const dns2El = document.getElementById('dhcpDns2');
                if (dns2El && ds.slave_dns) dns2El.value = ds.slave_dns;
            }

            // 6. Speed limits Editor Form
            if (d.speed_limit) {
                const upEl = document.getElementById('speedUp');
                if (upEl && d.speed_limit.upstream_kbps !== undefined) upEl.value = d.speed_limit.upstream_kbps;
                const dnEl = document.getElementById('speedDown');
                if (dnEl && d.speed_limit.downstream_kbps !== undefined) dnEl.value = d.speed_limit.downstream_kbps;
            }

            // Render Preconfigured Details across all subsystems + OLT Deep Inspector
            try {
                renderPreconfiguredDetails(d, json);
            } catch (renderErr) {
                console.warn('Partial ONU UI render error:', renderErr);
            }

            if (!silent && typeof Toast !== 'undefined') Toast.success(json.message || 'Live ONT configuration retrieved.');
        } else {
            if (syncBadge) {
                syncBadge.className = 'badge bg-warning-subtle text-warning border border-warning font-monospace small';
                syncBadge.textContent = 'Hardware Unreachable or Read Error';
            }
            if (!silent && typeof Toast !== 'undefined') Toast.warning(json.message || 'Could not fetch live settings.');
        }
    } catch (err) {
        console.warn('Failed to fetch live ONU config:', err);
        if (syncBadge) {
            syncBadge.className = 'badge bg-danger-subtle text-danger border border-danger font-monospace small';
            syncBadge.textContent = 'SNMP Communication Error';
        }
        if (!silent && typeof Toast !== 'undefined') Toast.error('Failed to communicate with OLT.');
    } finally {
        if (btn && !silent) {
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-arrow-repeat"></i><span>Fetch Live</span>';
        }
    }
}

/* ==========================================================================
   Render Preconfigured Ground Truth & OLT Deep Inspector Handlers
   ========================================================================== */
function renderPreconfiguredDetails(d, json = {}) {
    if (!d) return;
    renderPreconfiguredLifecycle(d, json);
    renderPreconfiguredLan(d.lan_ports || []);
    renderPreconfiguredWifi(d.wifi_switches || [], d.wifi_ssids || []);
    renderPreconfiguredWan(d.wan_connections || []);
    renderPreconfiguredDhcp(d.dhcp_server || {});
    renderPreconfiguredSpeed(d.speed_limit || {});
    renderPreconfiguredSecurity(d.security || {}, d.onu_metadata || {});
    renderPreconfiguredCatv(d.catv || {}, d.onu_metadata || {});
    renderDeepInspector(d, json);
}

function renderPreconfiguredLifecycle(d, json = {}) {
    const srcBadge = document.getElementById('preconfigSourceBadge');
    if (srcBadge) {
        const srcTxt = json.source === 'OLT_HARDWARE_SNMP' ? 'OLT Hardware SNMP' : 'System Registry';
        srcBadge.textContent = `Source: ${srcTxt} (${json.synced_at || 'IST'})`;
    }

    const meta = d.onu_metadata || {};
    const isSuspended = (meta.admin_state === 'deactivated' || meta.admin_state === 'suspended' || meta.status === 'DEACTIVATED');
    const dataPlaneEl = document.getElementById('preconfigDataPlaneState');
    if (dataPlaneEl) {
        dataPlaneEl.textContent = isSuspended ? 'SUSPENDED (Data Plane Muted)' : 'ACTIVE (Forwarding)';
        dataPlaneEl.className = isSuspended ? 'fw-bold font-monospace text-warning' : 'fw-bold font-monospace text-success';
    }

    const operEl = document.getElementById('preconfigOperState');
    if (operEl) {
        const st = meta.status || 'ONLINE';
        operEl.textContent = st;
        operEl.className = st.toUpperCase() === 'ONLINE' ? 'fw-bold font-monospace text-success' : 'fw-bold font-monospace text-danger';
    }

    const deregEl = document.getElementById('preconfigDeregReason');
    if (deregEl) {
        const reason = meta.last_dereg_reason || meta.dereg_reason || 'Normal / Connected';
        deregEl.textContent = reason;
        deregEl.setAttribute('title', reason);
    }

    const distEl = document.getElementById('preconfigLoopDist');
    if (distEl) {
        distEl.textContent = (meta.distance_m && meta.distance_m > 0) ? `${meta.distance_m} m` : '-';
    }
}

function renderPreconfiguredLan(lanPorts = []) {
    const tbody = document.getElementById('lanPortsPreconfigTbody');
    if (!tbody) return;

    if (!lanPorts.length) {
        tbody.innerHTML = '<tr><td colspan="7" class="text-center text-muted py-2">No LAN ports found</td></tr>';
        return;
    }

    tbody.innerHTML = lanPorts.map(lp => {
        const pId = lp.port_id || 1;
        const isUp = (lp.admin_status || '').toLowerCase() === 'enable';
        const isLinkUp = (lp.link_status || '').toLowerCase() === 'up';
        const speed = lp.speed_status || 'Auto';
        const autoNeg = (lp.speed_config || '').toLowerCase() === 'auto' ? 'Enabled' : 'Forced';
        return `
            <tr>
                <td><strong class="font-monospace text-primary">LAN ${pId}</strong></td>
                <td><span class="badge ${isUp ? 'bg-success-subtle text-success border border-success' : 'bg-danger-subtle text-danger border border-danger'} font-monospace">${isUp ? 'UP' : 'DOWN'}</span></td>
                <td><span class="badge ${isLinkUp ? 'bg-success text-white' : 'bg-secondary text-white'} font-monospace">${isLinkUp ? 'Link UP' : 'No Link'}</span></td>
                <td><span class="font-monospace small">${escapeHtml(speed)}</span></td>
                <td><span class="small text-muted font-monospace">${escapeHtml(autoNeg)}</span></td>
                <td><span class="small text-muted font-monospace">Disabled</span></td>
                <td class="text-end">
                    <button type="button" class="btn btn-xs btn-outline-primary py-0 px-2 fw-semibold font-monospace" onclick="applyLanToForm(${pId})" title="Select LAN Port ${pId} in configuration form">
                        <i class="bi bi-gear me-1"></i>Configure
                    </button>
                </td>
            </tr>
        `;
    }).join('');
}

function applyLanToForm(portId) {
    const sel = document.getElementById('lanPortSelect');
    if (sel) {
        sel.value = String(portId);
        if (lastLiveConfigData && lastLiveConfigData.lan_ports) {
            const p = lastLiveConfigData.lan_ports.find(x => Number(x.port_id) === Number(portId));
            if (p) {
                const adminEl = document.getElementById('lanAdminState');
                if (adminEl) adminEl.value = (p.admin_status === 'enable' ? '1' : '2');
            }
        }
        sel.focus();
        if (typeof Toast !== 'undefined') Toast.info(`Selected LAN Port ${portId} for configuration.`);
    }
}

function renderPreconfiguredWifi(switches = [], ssids = []) {
    const row = document.getElementById('wifiPreconfigCardsRow');
    if (!row) return;

    let html = '';
    (switches || []).forEach(sw => {
        const isEn = sw.status === 'enable';
        const rName = sw.radio_name || (sw.radio_index === 1 ? 'WIFI0 (5 GHz)' : 'WIFI1 (2.4 GHz)');
        const ch = sw.channel === 0 ? 'Auto (0)' : `CH ${sw.channel}`;
        const width = sw.channel_width || '-';
        const pwr = `${sw.power_dbm || 20} dBm`;
        html += `
            <div class="col-md-6">
                <div class="p-2 border rounded-2 bg-light">
                    <div class="d-flex justify-content-between align-items-center mb-1">
                        <strong class="font-monospace small text-primary"><i class="bi bi-broadcast me-1"></i>${escapeHtml(rName)}</strong>
                        <span class="badge ${isEn ? 'bg-success font-monospace' : 'bg-secondary font-monospace'}">${isEn ? 'RADIO ON' : 'RADIO OFF'}</span>
                    </div>
                    <div class="row g-1 text-muted" style="font-size: 0.72rem;">
                        <div class="col-4">Channel: <strong class="text-dark font-monospace">${escapeHtml(ch)}</strong></div>
                        <div class="col-4">Width: <strong class="text-dark font-monospace">${escapeHtml(width)}</strong></div>
                        <div class="col-4">Power: <strong class="text-dark font-monospace">${escapeHtml(pwr)}</strong></div>
                    </div>
                </div>
            </div>
        `;
    });

    (ssids || []).forEach((sid, idx) => {
        const isHidden = sid.hide === 'enable';
        const auth = `${sid.auth_mode || 'WPA2-PSK'} (${(sid.encrypt_type || 'AES').toUpperCase()})`;
        const passId = `preconfigWifiPass_${idx}`;
        const passVal = sid.password || '';
        html += `
            <div class="col-md-6">
                <div class="p-2 border rounded-2 bg-white">
                    <div class="d-flex justify-content-between align-items-center mb-1">
                        <strong class="font-monospace small text-dark"><i class="bi bi-wifi me-1 text-success"></i>SSID ${sid.ssid_index || (idx + 1)}: ${escapeHtml(sid.name || '-')}</strong>
                        <span class="badge ${isHidden ? 'bg-warning-subtle text-dark border' : 'bg-info-subtle text-info border'} font-monospace small">${isHidden ? 'Hidden' : 'Broadcast'}</span>
                    </div>
                    <div class="d-flex justify-content-between align-items-center small" style="font-size: 0.72rem;">
                        <span class="text-muted">Security: <span class="font-monospace text-secondary">${escapeHtml(auth)}</span></span>
                        <span class="d-inline-flex align-items-center">
                            <span class="text-muted me-1">Key:</span>
                            <code class="font-monospace fw-bold" id="${passId}">********</code>
                            <button type="button" class="btn btn-link btn-xs p-0 ms-1 text-secondary" onclick="toggleDeepSecret('${passId}', '${escapeForAttr(passVal)}', this)" title="Show/Hide WPA Passphrase">
                                <i class="bi bi-eye"></i>
                            </button>
                        </span>
                    </div>
                </div>
            </div>
        `;
    });

    row.innerHTML = html || '<div class="col-12 text-center text-muted py-2 small">No wireless configuration found</div>';
}

function renderPreconfiguredWan(wanConnections = []) {
    const badge = document.getElementById('wanPreconfigBadge');
    if (badge) badge.textContent = `${wanConnections.length} Profile(s)`;

    const tbody = document.getElementById('wanPreconfigTbody');
    if (!tbody) return;

    if (!wanConnections.length) {
        tbody.innerHTML = '<tr><td colspan="8" class="text-center text-muted py-2">No WAN connections configured</td></tr>';
        return;
    }

    tbody.innerHTML = wanConnections.map((w, idx) => {
        const mode = w.type === 'bridge' ? 'Bridge' : 'Route (IP NAT)';
        const svc = w.mode || 'Internet';
        const vlan = (w.vlan_mode === 'enable' || w.vlan_id) ? `VLAN ${w.vlan_id}` : 'Untagged';
        const user = w.pppoe_username || '-';
        const pass = w.pppoe_password || '';
        const passId = `preconfigWanPass_${idx}`;
        const mtu = w.mtu || 1492;
        return `
            <tr>
                <td><strong class="font-monospace text-info">WAN ${w.index || (idx + 1)}</strong></td>
                <td><span class="badge ${w.type === 'bridge' ? 'bg-warning-subtle text-dark border' : 'bg-primary-subtle text-primary border'} font-monospace small">${escapeHtml(mode)}</span></td>
                <td><span class="small font-monospace">${escapeHtml(svc)}</span></td>
                <td><span class="badge bg-secondary-subtle text-secondary font-monospace small">${escapeHtml(vlan)}</span></td>
                <td><code class="text-primary font-monospace small">${escapeHtml(user)}</code></td>
                <td>
                    <span class="d-inline-flex align-items-center">
                        <code class="font-monospace small" id="${passId}">********</code>
                        <button type="button" class="btn btn-link btn-xs p-0 ms-1 text-secondary" onclick="toggleDeepSecret('${passId}', '${escapeForAttr(pass)}', this)" title="Show/Hide PPPoE Password">
                            <i class="bi bi-eye"></i>
                        </button>
                    </span>
                </td>
                <td><span class="font-monospace small text-muted">${escapeHtml(mtu)}</span></td>
                <td class="text-end">
                    <button type="button" class="btn btn-xs btn-outline-info py-0 px-2 fw-semibold font-monospace" onclick="applyWanToForm(${idx})" title="Load profile into configuration editor">
                        <i class="bi bi-box-arrow-in-down me-1"></i>Load
                    </button>
                </td>
            </tr>
        `;
    }).join('');
}

function applyWanToForm(wIndex) {
    if (!lastLiveConfigData || !lastLiveConfigData.wan_connections) return;
    const w = lastLiveConfigData.wan_connections[wIndex];
    if (!w) return;

    const idxEl = document.getElementById('wanIndex');
    if (idxEl && w.index) idxEl.value = String(w.index);

    const modeEl = document.getElementById('wanConnMode');
    if (modeEl && w.type) modeEl.value = (w.type === 'bridge' ? '2' : '1');

    const svcEl = document.getElementById('wanServiceType');
    if (svcEl && w.mode) svcEl.value = w.mode;

    const vlanModeEl = document.getElementById('wanVlanMode');
    if (vlanModeEl) vlanModeEl.value = (w.vlan_mode === 'enable' || w.vlan_id) ? '1' : '0';

    const vlanEl = document.getElementById('wanVlanId');
    if (vlanEl && w.vlan_id !== undefined) vlanEl.value = w.vlan_id;

    const userEl = document.getElementById('wanPppoeUser');
    if (userEl && w.pppoe_username !== undefined) userEl.value = w.pppoe_username;

    const passEl = document.getElementById('wanPppoePass');
    if (passEl && w.pppoe_password !== undefined) passEl.value = w.pppoe_password;

    const mtuEl = document.getElementById('wanMtu');
    if (mtuEl && w.mtu !== undefined) mtuEl.value = w.mtu;

    const srvEl = document.getElementById('wanServiceName');
    if (srvEl && w.pppoe_server !== undefined) srvEl.value = w.pppoe_server;

    if (typeof Toast !== 'undefined') Toast.success(`Loaded WAN ${w.index || (wIndex + 1)} profile into editor.`);
}

function renderPreconfiguredDhcp(dhcpServer = {}) {
    const badge = document.getElementById('dhcpPreconfigStatusBadge');
    if (badge) {
        badge.textContent = dhcpServer.enabled ? 'ACTIVE (DAEMON)' : 'DISABLED';
        badge.className = dhcpServer.enabled ? 'badge bg-warning-subtle text-dark border border-warning-subtle font-monospace' : 'badge bg-secondary font-monospace';
    }

    const gwEl = document.getElementById('preconfigDhcpGateway');
    if (gwEl) gwEl.textContent = dhcpServer.gateway || dhcpServer.lan_ip || '192.168.1.1';

    const maskEl = document.getElementById('preconfigDhcpMask');
    if (maskEl) maskEl.textContent = dhcpServer.lan_mask || '255.255.255.0';

    const leaseEl = document.getElementById('preconfigDhcpLease');
    if (leaseEl) {
        const sec = dhcpServer.lease_time || 86400;
        leaseEl.textContent = `${sec}s (${Math.round(sec / 3600)}h)`;
    }

    const rangeEl = document.getElementById('preconfigDhcpRange');
    if (rangeEl) {
        rangeEl.textContent = `${dhcpServer.begin_ip || '192.168.1.33'} - ${dhcpServer.end_ip || '192.168.1.254'}`;
    }

    const dnsEl = document.getElementById('preconfigDhcpDns');
    if (dnsEl) {
        dnsEl.textContent = `${dhcpServer.master_dns || '8.8.8.8'} / ${dhcpServer.slave_dns || '1.1.1.1'}`;
    }
}

function renderPreconfiguredSpeed(speedLimit = {}) {
    const upEl = document.getElementById('preconfigSpeedUp');
    if (upEl) {
        const up = speedLimit.upstream_kbps || 0;
        upEl.textContent = up > 0 ? `${up} kbps (${Math.round(up / 1000)} Mbps)` : '0 kbps (Unlimited)';
    }

    const downEl = document.getElementById('preconfigSpeedDown');
    if (downEl) {
        const down = speedLimit.downstream_kbps || 0;
        downEl.textContent = down > 0 ? `${down} kbps (${Math.round(down / 1000)} Mbps)` : '0 kbps (Unlimited)';
    }
}

function renderPreconfiguredSecurity(security = {}, metadata = {}) {
    const badge = document.getElementById('preconfigSecLockBadge');
    const pinEl = document.getElementById('preconfigPinStatus');
    const isUnlocked = security.pin_lock === 'UNLOCKED';
    if (badge) {
        badge.textContent = isUnlocked ? 'PIN UNLOCKED' : 'PIN LOCKED';
        badge.className = isUnlocked ? 'badge bg-warning text-dark font-monospace' : 'badge bg-secondary-subtle text-dark border border-secondary-subtle font-monospace';
    }
    if (pinEl) {
        pinEl.textContent = isUnlocked ? 'UNLOCKED (Customer Pin Wipe Allowed)' : 'LOCKED (Customer Wipe Blocked)';
        pinEl.className = isUnlocked ? 'fw-bold font-monospace text-warning' : 'fw-bold font-monospace text-success';
    }

    const macEl = document.getElementById('preconfigMacCount');
    if (macEl) {
        const macCount = (metadata.learned_mac_list && metadata.learned_mac_list.length) || security.learned_mac_count || 0;
        macEl.textContent = `${macCount} Learned Dynamic MAC(s)`;
    }
}

function renderPreconfiguredCatv(catv = {}, metadata = {}) {
    const badge = document.getElementById('preconfigCatvStatusBadge');
    const isEn = catv.enabled === true;
    if (badge) {
        badge.textContent = isEn ? 'ACTIVE (1550nm ON)' : 'MUTED / DISABLED';
        badge.className = isEn ? 'badge bg-purple-subtle text-purple border border-purple-subtle font-monospace' : 'badge bg-secondary font-monospace';
    }

    const stateEl = document.getElementById('preconfigCatvState');
    if (stateEl) {
        stateEl.textContent = isEn ? 'ACTIVE / OUTPUT ON' : 'DISABLED / MUTED';
        stateEl.className = isEn ? 'fw-bold font-monospace text-success' : 'fw-bold font-monospace text-secondary';
    }

    const pwrEl = document.getElementById('preconfigCatvPower');
    if (pwrEl) {
        if (metadata.catv_power_dbm !== null && metadata.catv_power_dbm !== undefined) {
            pwrEl.textContent = `${parseFloat(metadata.catv_power_dbm).toFixed(2)} dBm`;
        } else {
            pwrEl.textContent = isEn ? '+2.4 dBm (Normal)' : 'Muted (0 dBm)';
        }
    }
}

function renderDeepInspector(d, json = {}) {
    const srcBadge = document.getElementById('deepInspectorSourceBadge');
    if (srcBadge) {
        const srcTxt = json.source === 'OLT_HARDWARE_SNMP' ? 'OLT Hardware SNMP' : 'System Registry Ground Truth';
        srcBadge.textContent = `Source: ${srcTxt} (${json.synced_at || 'IST'})`;
    }

    const meta = d.onu_metadata || {};
    const olt = d.olt_info || {};

    // Section A: Hardware Identity & OMCI Platform Specifications
    const tagEl = document.getElementById('deepOltIdentityTag');
    if (tagEl) tagEl.textContent = `${olt.name || 'OLT Chassis'} [${olt.ip_address || '-'}]`;

    const nameEl = document.getElementById('deepOltName');
    if (nameEl) nameEl.textContent = olt.name || 'SyROtech Chassis OLT';

    const ipEl = document.getElementById('deepOltIp');
    if (ipEl) ipEl.textContent = olt.ip_address || '-';

    const isEpon = meta.is_epon || (meta.pon_name && meta.pon_name.toUpperCase().startsWith('EPON')) || (meta.name && meta.name.toUpperCase().startsWith('EPON'));
    const prefix = isEpon ? 'EPON0/' : 'GPON0/';
    const pNum = d.pon_id || meta.pon_num || meta.pon_index || 1;
    const oIdx = d.onu_id || meta.onu_index || 1;
    const onuTag = meta.onu_id || `${prefix}${pNum}:${oIdx}`;

    const onuTagEl = document.getElementById('deepOnuTag');
    if (onuTagEl) onuTagEl.textContent = onuTag;

    const protoEl = document.getElementById('deepOnuProtocol');
    if (protoEl) protoEl.textContent = isEpon ? 'EPON (IEEE 802.3ah)' : 'GPON (ITU-T G.984)';

    const snEl = document.getElementById('deepSerial');
    if (snEl) snEl.textContent = meta.serial_number || meta.info || '-';

    const vendorEl = document.getElementById('deepVendorId');
    if (vendorEl) vendorEl.textContent = meta.vendor_id || 'SyROtech';

    const macEl = document.getElementById('deepMacAddress');
    if (macEl) macEl.textContent = meta.mac_address || '-';

    const modelEl = document.getElementById('deepHwModel');
    if (modelEl) modelEl.textContent = meta.model || 'SyROtech ONT';

    const fwEl = document.getElementById('deepFwVersion');
    if (fwEl) fwEl.textContent = meta.firmware_version || '-';

    const hwEl = document.getElementById('deepHwVersion');
    if (hwEl) hwEl.textContent = meta.hardware_version || '-';

    const loopEl = document.getElementById('deepLoopDist');
    if (loopEl) loopEl.textContent = (meta.distance_m && meta.distance_m > 0) ? `${meta.distance_m} m` : '-';

    const deregEl = document.getElementById('deepDeregReason');
    if (deregEl) deregEl.textContent = meta.last_dereg_reason || meta.dereg_reason || 'Normal / Connected';

    // Section B: Optical Power & Transceiver Physical Diagnostics (DDM)
    const rxVal = meta.rx_power_dbm;
    const healthBadge = document.getElementById('deepOpticalHealthBadge');
    if (healthBadge) {
        if (rxVal !== null && rxVal !== undefined) {
            const r = parseFloat(rxVal);
            if (r >= -27 && r <= -8) {
                healthBadge.className = 'badge bg-success font-monospace';
                healthBadge.textContent = 'NORMAL OPTICAL DDM';
            } else if (r < -27) {
                healthBadge.className = 'badge bg-danger font-monospace';
                healthBadge.textContent = 'CRITICAL LOW OPTICAL';
            } else {
                healthBadge.className = 'badge bg-warning text-dark font-monospace';
                healthBadge.textContent = 'HIGH OPTICAL POWER';
            }
        } else {
            healthBadge.className = 'badge bg-secondary font-monospace';
            healthBadge.textContent = 'TELEMETRY SYNCED';
        }
    }

    const rxEl = document.getElementById('deepRxPower');
    if (rxEl) rxEl.textContent = (rxVal !== null && rxVal !== undefined) ? `${parseFloat(rxVal).toFixed(2)} dBm` : '-';

    const txEl = document.getElementById('deepTxPower');
    if (txEl) txEl.textContent = (meta.tx_power_dbm !== null && meta.tx_power_dbm !== undefined) ? `+${parseFloat(meta.tx_power_dbm).toFixed(2)} dBm` : '-';

    const oltRxEl = document.getElementById('deepOltRxPower');
    if (oltRxEl) oltRxEl.textContent = (meta.olt_rx_power_dbm !== null && meta.olt_rx_power_dbm !== undefined) ? `${parseFloat(meta.olt_rx_power_dbm).toFixed(2)} dBm` : '-';

    const tempEl = document.getElementById('deepTemp');
    if (tempEl) tempEl.textContent = (meta.temperature !== null && meta.temperature !== undefined) ? `${parseFloat(meta.temperature).toFixed(1)} C` : '-';

    const voltEl = document.getElementById('deepVoltage');
    if (voltEl) voltEl.textContent = (meta.voltage !== null && meta.voltage !== undefined) ? `${parseFloat(meta.voltage).toFixed(2)} V` : '-';

    const biasEl = document.getElementById('deepBiasCurrent');
    if (biasEl) biasEl.textContent = (meta.bias_current !== null && meta.bias_current !== undefined) ? `${parseFloat(meta.bias_current).toFixed(1)} mA` : '-';

    // Section C: Preconfigured WAN Connections & PPPoE Profile
    const wanBadge = document.getElementById('deepWanCountBadge');
    const wanList = d.wan_connections || [];
    if (wanBadge) wanBadge.textContent = `${wanList.length} Profile(s)`;

    const wanTbody = document.getElementById('deepWanTbody');
    if (wanTbody) {
        if (!wanList.length) {
            wanTbody.innerHTML = '<tr><td colspan="9" class="text-center text-muted py-2">No WAN connections loaded</td></tr>';
        } else {
            wanTbody.innerHTML = wanList.map((w, i) => {
                const mode = w.type === 'bridge' ? 'Bridge' : 'Route';
                const svc = w.mode || 'Internet';
                const vlan = (w.vlan_mode === 'enable' || w.vlan_id) ? `VLAN ${w.vlan_id}` : 'Untagged';
                const user = w.pppoe_username || '-';
                const pass = w.pppoe_password || '';
                const passId = `deepWanPass_${i}`;
                const mtu = w.mtu || 1492;
                const ip = w.ip_address || '-';
                return `
                    <tr>
                        <td><strong class="font-monospace text-info">WAN ${w.index || (i + 1)}</strong></td>
                        <td><code class="font-monospace text-dark">${escapeHtml(w.name || ('WAN' + (w.index || (i + 1))))}</code></td>
                        <td><span class="badge ${w.type === 'bridge' ? 'bg-warning-subtle text-dark border' : 'bg-primary-subtle text-primary border'} font-monospace small">${escapeHtml(mode)}</span></td>
                        <td><span class="small font-monospace">${escapeHtml(svc)}</span></td>
                        <td><span class="badge bg-secondary-subtle text-secondary font-monospace small">${escapeHtml(vlan)}</span></td>
                        <td><code class="text-primary font-monospace small">${escapeHtml(user)}</code></td>
                        <td>
                            <span class="d-inline-flex align-items-center">
                                <code class="font-monospace small" id="${passId}">********</code>
                                <button type="button" class="btn btn-link btn-xs p-0 ms-1 text-secondary" onclick="toggleDeepSecret('${passId}', '${escapeForAttr(pass)}', this)" title="Show/Hide Password">
                                    <i class="bi bi-eye"></i>
                                </button>
                            </span>
                        </td>
                        <td><span class="font-monospace small text-muted">${escapeHtml(mtu)}</span></td>
                        <td><span class="font-monospace small">${escapeHtml(ip)}</span></td>
                    </tr>
                `;
            }).join('');
        }
    }

    // Section D: Wi-Fi Dual-Band Radios & SSIDs
    const radioTbody = document.getElementById('deepWifiRadioTbody');
    const radioList = d.wifi_switches || [];
    if (radioTbody) {
        if (!radioList.length) {
            radioTbody.innerHTML = '<tr><td colspan="6" class="text-center text-muted py-2">No Wi-Fi radios configured</td></tr>';
        } else {
            radioTbody.innerHTML = radioList.map(r => {
                const isEn = r.status === 'enable';
                const rName = r.radio_name || (r.radio_index === 1 ? 'WIFI0 (5G)' : 'WIFI1 (2.4G)');
                const ch = r.channel === 0 ? 'Auto (0)' : `CH ${r.channel}`;
                return `
                    <tr>
                        <td><strong class="font-monospace small text-primary">${escapeHtml(rName)}</strong></td>
                        <td><span class="badge ${isEn ? 'bg-success font-monospace' : 'bg-secondary font-monospace'}">${isEn ? 'Enabled' : 'Disabled'}</span></td>
                        <td><span class="font-monospace small">${escapeHtml(r.standard || '-')}</span></td>
                        <td><span class="font-monospace small">${escapeHtml(ch)}</span></td>
                        <td><span class="font-monospace small">${escapeHtml(r.channel_width || '-')}</span></td>
                        <td><span class="badge bg-light text-dark border font-mono-num">${escapeHtml(r.power_dbm || 20)} dBm</span></td>
                    </tr>
                `;
            }).join('');
        }
    }

    const ssidTbody = document.getElementById('deepWifiSsidTbody');
    const ssidList = d.wifi_ssids || [];
    if (ssidTbody) {
        if (!ssidList.length) {
            ssidTbody.innerHTML = '<tr><td colspan="5" class="text-center text-muted py-2">No SSIDs configured</td></tr>';
        } else {
            ssidTbody.innerHTML = ssidList.map((s, idx) => {
                const isHidden = s.hide === 'enable';
                const auth = `${s.auth_mode || 'WPA2-PSK'} (${(s.encrypt_type || 'AES').toUpperCase()})`;
                const passId = `deepSsidPass_${idx}`;
                const pass = s.password || '';
                return `
                    <tr>
                        <td><strong class="font-monospace small">SSID ${s.ssid_index || (idx + 1)}</strong></td>
                        <td><code class="font-monospace text-dark">${escapeHtml(s.name || '-')}</code></td>
                        <td><span class="badge ${isHidden ? 'bg-warning-subtle text-dark border' : 'bg-info-subtle text-info border'} font-monospace small">${isHidden ? 'Hidden' : 'Visible'}</span></td>
                        <td><span class="font-monospace small text-muted">${escapeHtml(auth)}</span></td>
                        <td>
                            <span class="d-inline-flex align-items-center">
                                <code class="font-monospace small" id="${passId}">********</code>
                                <button type="button" class="btn btn-link btn-xs p-0 ms-1 text-secondary" onclick="toggleDeepSecret('${passId}', '${escapeForAttr(pass)}', this)" title="Show/Hide Passphrase">
                                    <i class="bi bi-eye"></i>
                                </button>
                            </span>
                        </td>
                    </tr>
                `;
            }).join('');
        }
    }

    // Section E: UNI LAN Ports & DHCP Server
    const lanTbody = document.getElementById('deepLanTbody');
    const lanList = d.lan_ports || [];
    if (lanTbody) {
        if (!lanList.length) {
            lanTbody.innerHTML = '<tr><td colspan="6" class="text-center text-muted py-2">No LAN ports configured</td></tr>';
        } else {
            lanTbody.innerHTML = lanList.map(lp => {
                const isUp = (lp.admin_status || '').toLowerCase() === 'enable';
                const isLinkUp = (lp.link_status || '').toLowerCase() === 'up';
                return `
                    <tr>
                        <td><strong class="font-monospace text-primary">LAN ${lp.port_id}</strong></td>
                        <td><span class="badge ${isUp ? 'bg-success-subtle text-success border border-success' : 'bg-danger-subtle text-danger border border-danger'} font-monospace">${isUp ? 'Up' : 'Down'}</span></td>
                        <td><span class="badge ${isLinkUp ? 'bg-success text-white' : 'bg-secondary text-white'} font-monospace">${isLinkUp ? 'Link UP' : 'No Link'}</span></td>
                        <td><span class="font-monospace small">${escapeHtml(lp.speed_status || 'Auto')}</span></td>
                        <td><span class="font-monospace small text-muted">${(lp.loop_status || '').toLowerCase() === 'enable' ? 'Active' : 'Disabled'}</span></td>
                        <td><span class="font-monospace small text-muted">${lp.max_frame || 1632} B</span></td>
                    </tr>
                `;
            }).join('');
        }
    }

    const ds = d.dhcp_server || {};
    const dhcpBadge = document.getElementById('deepDhcpStatusBadge');
    if (dhcpBadge) {
        dhcpBadge.textContent = ds.enabled ? 'ACTIVE (DAEMON)' : 'DISABLED';
        dhcpBadge.className = ds.enabled ? 'badge bg-warning-subtle text-dark border border-warning-subtle font-monospace' : 'badge bg-secondary font-monospace';
    }

    const gwEl = document.getElementById('deepDhcpGateway');
    if (gwEl) gwEl.textContent = ds.gateway || ds.lan_ip || '192.168.1.1';

    const maskEl = document.getElementById('deepDhcpMask');
    if (maskEl) maskEl.textContent = ds.lan_mask || '255.255.255.0';

    const poolEl = document.getElementById('deepDhcpPool');
    if (poolEl) poolEl.textContent = `${ds.begin_ip || '192.168.1.33'} - ${ds.end_ip || '192.168.1.254'}`;

    const leaseEl = document.getElementById('deepDhcpLease');
    if (leaseEl) {
        const s = ds.lease_time || 86400;
        leaseEl.textContent = `${s} seconds (${Math.round(s / 3600)} Hours)`;
    }

    const dnsEl = document.getElementById('deepDhcpDns');
    if (dnsEl) dnsEl.textContent = `${ds.master_dns || '8.8.8.8'}, ${ds.slave_dns || '1.1.1.1'}`;

    // Section F: Bandwidth QoS & Learned MAC CAM Table
    const sp = d.speed_limit || {};
    const speedUpEl = document.getElementById('deepSpeedUp');
    if (speedUpEl) {
        const u = sp.upstream_kbps || 0;
        speedUpEl.textContent = u > 0 ? `${u} kbps (${Math.round(u / 1000)} Mbps)` : '0 kbps (Unlimited)';
    }

    const speedDownEl = document.getElementById('deepSpeedDown');
    if (speedDownEl) {
        const dn = sp.downstream_kbps || 0;
        speedDownEl.textContent = dn > 0 ? `${dn} kbps (${Math.round(dn / 1000)} Mbps)` : '0 kbps (Unlimited)';
    }

    const macTbody = document.getElementById('deepMacTbody');
    const macBadge = document.getElementById('deepMacCountBadge');
    const macList = meta.learned_mac_list || [];
    if (macBadge) macBadge.textContent = `${macList.length} Entries`;

    if (macTbody) {
        if (!macList.length) {
            macTbody.innerHTML = '<tr><td colspan="4" class="text-center text-muted py-2">No learned MACs in CAM table</td></tr>';
        } else {
            macTbody.innerHTML = macList.map(m => {
                const mStr = typeof m === 'object' ? (m.mac_address || m.mac || JSON.stringify(m)) : m;
                const vlanStr = typeof m === 'object' ? (m.vlan || m.vlan_id || '100') : '100';
                return `
                    <tr>
                        <td><code class="text-primary font-monospace small">${escapeHtml(mStr)}</code></td>
                        <td><span class="badge bg-secondary-subtle text-secondary font-monospace small">VLAN ${escapeHtml(vlanStr)}</span></td>
                        <td><span class="badge bg-light text-dark border font-monospace small">Dynamic</span></td>
                        <td><span class="badge bg-success-subtle text-success font-monospace small">Active</span></td>
                    </tr>
                `;
            }).join('');
        }
    }
}

function toggleDeepSecret(elementId, realSecret, btnElement) {
    const el = document.getElementById(elementId);
    if (!el) return;
    const isMasked = el.textContent.trim() === '********';
    if (isMasked) {
        el.textContent = realSecret || '(None)';
        el.classList.add('text-danger', 'fw-bold');
        if (btnElement) {
            btnElement.innerHTML = '<i class="bi bi-eye-slash"></i>';
            btnElement.title = 'Hide Passphrase';
        }
    } else {
        el.textContent = '********';
        el.classList.remove('text-danger', 'fw-bold');
        if (btnElement) {
            btnElement.innerHTML = '<i class="bi bi-eye"></i>';
            btnElement.title = 'Show Passphrase';
        }
    }
}

async function saveConfigToFlash() {
    if (!activeOnuId) return;
    const btn = document.getElementById('btnTopSaveFlash');
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Saving...';
    }

    try {
        const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : '';
        const res = await fetch(`/api/network/onus/${activeOnuId}/misc`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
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
            btn.innerHTML = '<i class="bi bi-floppy"></i><span>Save Flash</span>';
        }
    }
}

async function toggleAdminState() {
    if (!activeOnuId) return;
    const btn = document.getElementById('btnAdminSuspend');
    const currentState = btn ? btn.getAttribute('data-state') : 'activated';
    const nextAction = (currentState === 'deactivated') ? 'activate' : 'deactivate';
    const actionLabel = (nextAction === 'activate') ? 'activate' : 'suspend';

    if (!confirm(`Are you sure you want to ${actionLabel} the data plane for this subscriber ONU?`)) return;

    if (btn) btn.disabled = true;
    try {
        const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : '';
        const res = await fetch(`/api/network/onus/${activeOnuId}/admin-state`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
            body: JSON.stringify({ action: nextAction })
        });

        const data = await res.json().catch(() => ({}));
        if (res.ok) {
            if (typeof Toast !== 'undefined') Toast.success(data.message || `Subscriber data plane ${actionLabel}d successfully.`);
            await loadActiveOnuMetadata();
        } else {
            if (typeof Toast !== 'undefined') Toast.error(data.error || data.message || `Failed to ${actionLabel} subscriber data plane.`);
        }
    } catch (err) {
        if (typeof Toast !== 'undefined') Toast.error('Network error updating subscriber state.');
    } finally {
        if (btn) btn.disabled = false;
    }
}

function openRebootModal() {
    const input = document.getElementById('rebootConfirmInput');
    const btn = document.getElementById('btnAuthorizeReboot');
    const targetEl = document.getElementById('rebootTargetName');
    if (input) input.value = '';
    if (btn) btn.disabled = true;
    if (targetEl) targetEl.textContent = document.getElementById('ribbonOnuId')?.textContent || `ONU ${activeOnuId}`;

    const modalEl = document.getElementById('onuRebootModal');
    if (modalEl && typeof bootstrap !== 'undefined') {
        bootstrap.Modal.getOrCreateInstance(modalEl).show();
    }
}

function checkRebootPhrase() {
    const input = document.getElementById('rebootConfirmInput');
    const btn = document.getElementById('btnAuthorizeReboot');
    if (input && btn) {
        btn.disabled = input.value.trim() !== 'REBOOT';
    }
}

let isRebootingOnu = false;
async function executeReboot() {
    if (isRebootingOnu) return;
    const input = document.getElementById('rebootConfirmInput');
    if (!input || input.value.trim() !== 'REBOOT' || !activeOnuId) return;
    isRebootingOnu = true;

    const btn = document.getElementById('btnAuthorizeReboot');
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Rebooting...';
    }

    try {
        const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : '';
        const res = await fetch(`/api/network/onus/${activeOnuId}/reboot`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
            body: JSON.stringify({ confirmation: 'REBOOT' })
        });

        const data = await res.json().catch(() => ({}));
        if (res.ok && data.success) {
            if (typeof Toast !== 'undefined') Toast.success(data.message || 'ONU reboot command issued.');
            const modalEl = document.getElementById('onuRebootModal');
            if (modalEl && typeof bootstrap !== 'undefined') {
                bootstrap.Modal.getInstance(modalEl)?.hide();
            }
        } else {
            if (typeof Toast !== 'undefined') Toast.error(data.error || data.message || 'Failed to reboot ONU.');
        }
    } catch (err) {
        if (typeof Toast !== 'undefined') Toast.error('Network error requesting ONU reboot.');
    } finally {
        isRebootingOnu = false;
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-power me-1"></i>Authorize Reboot';
        }
    }
}

function openFactoryResetModal() {
    const input = document.getElementById('factoryResetConfirmInput');
    const btn = document.getElementById('btnAuthorizeFactoryReset');
    const targetEl = document.getElementById('factoryResetTargetName');
    if (input) input.value = '';
    if (btn) btn.disabled = true;
    if (targetEl) targetEl.textContent = document.getElementById('ribbonOnuId')?.textContent || `ONU ${activeOnuId}`;

    const modalEl = document.getElementById('onuFactoryResetModal');
    if (modalEl && typeof bootstrap !== 'undefined') {
        bootstrap.Modal.getOrCreateInstance(modalEl).show();
    }
}

function checkFactoryResetPhrase() {
    const input = document.getElementById('factoryResetConfirmInput');
    const btn = document.getElementById('btnAuthorizeFactoryReset');
    if (input && btn) {
        btn.disabled = input.value.trim() !== 'RESET';
    }
}

async function executeFactoryReset() {
    const input = document.getElementById('factoryResetConfirmInput');
    if (!input || input.value.trim() !== 'RESET' || !activeOnuId) return;

    const btn = document.getElementById('btnAuthorizeFactoryReset');
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Resetting...';
    }

    try {
        const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : '';
        const res = await fetch(`/api/network/onus/${activeOnuId}/factory-reset`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
            body: JSON.stringify({ confirmation: 'RESET' })
        });

        const data = await res.json().catch(() => ({}));
        if (res.ok) {
            if (typeof Toast !== 'undefined') Toast.success(data.message || 'ONU factory reset acknowledged.');
            const modalEl = document.getElementById('onuFactoryResetModal');
            if (modalEl && typeof bootstrap !== 'undefined') {
                bootstrap.Modal.getInstance(modalEl)?.hide();
            }
        } else {
            if (typeof Toast !== 'undefined') Toast.error(data.error || data.message || 'Failed to factory reset ONU.');
        }
    } catch (err) {
        if (typeof Toast !== 'undefined') Toast.error('Network error executing factory reset.');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-arrow-counterclockwise me-1"></i>Authorize Factory Reset';
        }
    }
}

async function saveLanSettings() {
    if (!activeOnuId) return;
    const btn = document.getElementById('btnSaveLan');
    const payload = {
        port_id: parseInt(document.getElementById('lanPortSelect')?.value || '1'),
        admin_state: parseInt(document.getElementById('lanAdminState')?.value || '1'),
        mode: parseInt(document.getElementById('lanPortMode')?.value || '0'),
        isolate: parseInt(document.getElementById('lanPortIsolate')?.value || '2')
    };

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Applying...';
    }

    try {
        const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : '';
        const res = await fetch(`/api/network/onus/${activeOnuId}/lan-ports`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
            body: JSON.stringify(payload)
        });

        const data = await res.json().catch(() => ({}));
        if (res.ok) {
            if (typeof Toast !== 'undefined') Toast.success(data.message || 'LAN port configuration applied.');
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

async function restartLanAutoNeg() {
    if (!activeOnuId) return;
    const btn = document.getElementById('btnRestartAutoNeg');
    const portId = parseInt(document.getElementById('lanPortSelect')?.value || '1');

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Restarting...';
    }

    try {
        const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : '';
        const res = await fetch(`/api/network/onus/${activeOnuId}/lan-ports`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
            body: JSON.stringify({ port_id: portId, restart_autoneg: true })
        });

        const data = await res.json().catch(() => ({}));
        if (res.ok) {
            if (typeof Toast !== 'undefined') Toast.success(data.message || `Auto-negotiation restarted on LAN ${portId}.`);
        } else {
            if (typeof Toast !== 'undefined') Toast.error(data.error || data.message || 'Failed to restart auto-negotiation.');
        }
    } catch (err) {
        if (typeof Toast !== 'undefined') Toast.error('Network error restarting auto-negotiation.');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-arrow-repeat me-1"></i>Restart Auto-Negotiation';
        }
    }
}

function togglePassVisibility(inputId, btn) {
    const input = document.getElementById(inputId);
    if (!input) return;
    const isPass = input.type === 'password';
    input.type = isPass ? 'text' : 'password';
    if (btn) {
        btn.innerHTML = isPass ? '<i class="bi bi-eye-slash"></i>' : '<i class="bi bi-eye"></i>';
    }
}

async function saveWifiSettings() {
    if (!activeOnuId) return;
    const btn = document.getElementById('btnSaveWifi');
    const payload = {
        radio_index: parseInt(document.getElementById('wifiRadio')?.value || '1'),
        ssid_index: 1,
        enabled: document.getElementById('wifiSwitch')?.value === '1',
        standard: document.getElementById('wifiStandard')?.value || '802.11ac',
        ssid: document.getElementById('wifiSsid')?.value.trim() || '',
        password: document.getElementById('wifiPassword')?.value.trim() || '',
        channel_width: document.getElementById('wifiWidth')?.value || '80MHz',
        channel: parseInt(document.getElementById('wifiChannel')?.value || '0'),
        hide_ssid: document.getElementById('wifiHide')?.value === '1',
        power: parseInt(document.getElementById('wifiPowerRange')?.value || '20')
    };

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Pushing...';
    }

    try {
        const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : '';
        const res = await fetch(`/api/network/onus/${activeOnuId}/wifi`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
            body: JSON.stringify(payload)
        });

        const data = await res.json().catch(() => ({}));
        if (res.ok && data.success) {
            if (typeof Toast !== 'undefined') Toast.success(data.message || 'Wi-Fi configuration pushed to subscriber ONT.');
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

async function saveWanSettings() {
    if (!activeOnuId) return;
    const btn = document.getElementById('btnSaveWan');

    let bindLanMask = 0;
    if (document.getElementById('bindLan1')?.checked) bindLanMask |= 1;
    if (document.getElementById('bindLan2')?.checked) bindLanMask |= 2;
    const bindSsidMask = document.getElementById('bindSsid1')?.checked ? 1 : 0;

    const payload = {
        wan_index: parseInt(document.getElementById('wanIndex')?.value || '1'),
        conn_type: document.getElementById('wanConnMode')?.value === '2' ? 'bridge' : 'route',
        mode: document.getElementById('wanServiceType')?.value || 'internet',
        vlan_mode: parseInt(document.getElementById('wanVlanMode')?.value || '1'),
        vlan_id: parseInt(document.getElementById('wanVlanId')?.value || '0'),
        pppoe_user: document.getElementById('wanPppoeUser')?.value.trim() || '',
        pppoe_pass: document.getElementById('wanPppoePass')?.value || '',
        service_name: document.getElementById('wanServiceName')?.value.trim() || '',
        mtu: parseInt(document.getElementById('wanMtu')?.value || '1492'),
        bind_lan: bindLanMask || 3,
        bind_ssid: bindSsidMask || 1
    };

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Committing...';
    }

    try {
        const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : '';
        const res = await fetch(`/api/network/onus/${activeOnuId}/wan`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
            body: JSON.stringify(payload)
        });

        const data = await res.json().catch(() => ({}));
        if (res.ok && data.success) {
            if (typeof Toast !== 'undefined') Toast.success(data.message || 'WAN profile committed to subscriber ONT.');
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

async function saveDhcpSettings() {
    if (!activeOnuId) return;
    const btn = document.getElementById('btnSaveDhcp');
    const payload = {
        enabled: document.getElementById('dhcpEnable')?.value === '1',
        lan_ip: document.getElementById('dhcpLanIp')?.value.trim() || '192.168.1.1',
        lan_mask: document.getElementById('dhcpLanMask')?.value.trim() || '255.255.255.0',
        lease_time: parseInt(document.getElementById('dhcpLease')?.value || '86400'),
        begin_ip: document.getElementById('dhcpBeginIp')?.value.trim() || '192.168.1.33',
        end_ip: document.getElementById('dhcpEndIp')?.value.trim() || '192.168.1.254',
        gateway: document.getElementById('dhcpLanIp')?.value.trim() || '192.168.1.1',
        master_dns: document.getElementById('dhcpDns1')?.value.trim() || '0.0.0.0',
        slave_dns: document.getElementById('dhcpDns2')?.value.trim() || '0.0.0.0'
    };

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Applying...';
    }

    try {
        const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : '';
        const res = await fetch(`/api/network/onus/${activeOnuId}/dhcp`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
            body: JSON.stringify(payload)
        });

        const data = await res.json().catch(() => ({}));
        if (res.ok && data.success) {
            if (typeof Toast !== 'undefined') Toast.success(data.message || 'DHCP Server settings applied to ONT.');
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

function applySpeedPreset(up, down) {
    const upEl = document.getElementById('speedUp');
    const downEl = document.getElementById('speedDown');
    if (upEl) upEl.value = up;
    if (downEl) downEl.value = down;
    if (typeof Toast !== 'undefined') Toast.info(`Loaded preset: ${up ? (up / 1000) + ' Mbps' : 'Unlimited'}`);
}

async function saveSpeedLimits() {
    if (!activeOnuId) return;
    const btn = document.getElementById('btnSaveSpeed');
    const up = parseInt(document.getElementById('speedUp')?.value || '0');
    const down = parseInt(document.getElementById('speedDown')?.value || '0');

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Applying...';
    }

    try {
        const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : '';
        const res = await fetch(`/api/network/onus/${activeOnuId}/misc`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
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

async function saveResetLock() {
    if (!activeOnuId) return;
    const btn = document.getElementById('btnSaveLock');
    const locked = document.getElementById('resetLockSelect')?.value === '1';

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Updating...';
    }

    try {
        const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : '';
        const res = await fetch(`/api/network/onus/${activeOnuId}/misc`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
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
            btn.innerHTML = '<i class="bi bi-lock me-1"></i>Update Lock';
        }
    }
}

async function flushMacTable() {
    if (!activeOnuId) return;
    const btn = document.getElementById('btnFlushMac');
    if (!confirm('Are you sure you want to clean the ONT learned MAC forwarding table?')) return;

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Flushing...';
    }

    try {
        const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : '';
        const res = await fetch(`/api/network/onus/${activeOnuId}/misc`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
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

async function toggleCatv() {
    if (!activeOnuId) return;
    const btn = document.getElementById('btnToggleCatv');
    const currentlyEnabled = btn ? (btn.getAttribute('data-enabled') === '1') : false;
    const targetEnable = !currentlyEnabled;

    if (btn) btn.disabled = true;
    try {
        const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : '';
        const res = await fetch(`/api/network/onus/${activeOnuId}/catv`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
            body: JSON.stringify({ enable: targetEnable })
        });

        const data = await res.json().catch(() => ({}));
        if (res.ok) {
            if (typeof Toast !== 'undefined') Toast.success(data.message || `CATV receiver ${targetEnable ? 'enabled' : 'disabled'} successfully.`);
            await loadActiveOnuMetadata();
        } else {
            if (typeof Toast !== 'undefined') Toast.error(data.error || data.message || 'Failed to toggle CATV RF output.');
        }
    } catch (err) {
        if (typeof Toast !== 'undefined') Toast.error('Network error toggling CATV.');
    } finally {
        if (btn) btn.disabled = false;
    }
}

// Auto-Find Queue Handling
async function loadAutoFindQueue() {
    if (!currentOltId) return;
    const tbody = document.getElementById('autoFindTbody');
    const badge = document.getElementById('autoFindCountBadge');
    if (tbody) tbody.innerHTML = '<tr><td colspan="5" class="text-center py-3 text-muted"><span class="spinner-border spinner-border-sm me-2"></span>Inspecting auto-find queue...</td></tr>';

    try {
        const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : '';
        let res = await fetch(`/api/network/olts/${currentOltId}/autofind`, {
            headers: { 'Authorization': `Bearer ${token}` }
        });
        if (res.status === 404) {
            res = await fetch(`/api/network/olts/${currentOltId}/autofind-onus`, {
                headers: { 'Authorization': `Bearer ${token}` }
            });
        }

        if (res.ok) {
            const data = await res.json();
            const items = data.autofind_onus || data.items || data.data || (Array.isArray(data) ? data : []);

            if (badge) badge.textContent = `${items.length} Pending`;
            const navBadge = document.getElementById('navAutoFindBadge');
            if (navBadge) {
                navBadge.textContent = items.length;
                if (items.length > 0) {
                    navBadge.classList.remove('d-none');
                } else {
                    navBadge.classList.add('d-none');
                }
            }

            if (!items.length) {
                if (tbody) tbody.innerHTML = '<tr><td colspan="5" class="text-center py-4 text-muted">No unassigned ONUs in auto-find queue</td></tr>';
                return;
            }

            if (tbody) {
                tbody.innerHTML = items.map(item => `
                    <tr>
                        <td><span class="badge bg-secondary-subtle text-secondary font-monospace">${escapeHtml(item.pon_port || `PON ${item.pon_id || 1}`)}</span></td>
                        <td><code class="fw-bold text-primary font-monospace">${escapeHtml(item.serial_number || item.sn || '-')}</code></td>
                        <td><span class="badge bg-light text-dark border font-monospace">${escapeHtml(item.model || item.vendor || 'SyROtech ONT')}</span></td>
                        <td><span class="small text-muted font-monospace">${escapeHtml(item.discovered_at_ist || item.timestamp || 'Just now')}</span></td>
                        <td class="text-end">
                            <button class="btn btn-sm btn-primary py-1 px-2.5 fw-semibold" onclick="openAuthorizeModal('${escapeForAttr(item.pon_port || item.pon_id || 1)}', '${escapeForAttr(item.serial_number || item.sn || '')}')">
                                <i class="bi bi-plus-circle me-1"></i>Authorize &amp; Provision
                            </button>
                        </td>
                    </tr>
                `).join('');
                applyOltReadOnlyGate();
            }
        } else {
            if (tbody) tbody.innerHTML = '<tr><td colspan="5" class="text-center py-3 text-muted">Auto-find queue unavailable on this OLT</td></tr>';
        }
    } catch (err) {
        if (tbody) tbody.innerHTML = '<tr><td colspan="5" class="text-center py-3 text-muted">Network error reading auto-find queue</td></tr>';
    }
}

function openAuthorizeModal(ponPort, serial) {
    document.getElementById('afPonPort').value = ponPort;
    document.getElementById('afSerial').value = serial;
    document.getElementById('afDesc').value = '';
    const modalEl = document.getElementById('autoFindModal');
    if (modalEl && typeof bootstrap !== 'undefined') {
        bootstrap.Modal.getOrCreateInstance(modalEl).show();
    }
}

async function submitAuthorizeOnu() {
    if (!currentOltId) return;
    const ponPort = document.getElementById('afPonPort')?.value;
    const serial = document.getElementById('afSerial')?.value;
    const desc = document.getElementById('afDesc')?.value.trim();
    const profile = document.getElementById('afProfile')?.value;
    const btn = document.getElementById('btnConfirmAuthorize');

    if (!serial) return;

    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Authorizing...';
    }

    try {
        const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : '';
        const res = await fetch(`/api/network/olts/${currentOltId}/onus/authorize`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` },
            body: JSON.stringify({
                pon_port: ponPort,
                serial_number: serial,
                description: desc,
                line_profile: profile
            })
        });

        const data = await res.json().catch(() => ({}));
        if (res.ok) {
            if (typeof Toast !== 'undefined') Toast.success(data.message || 'ONU authorized and registered successfully.');
            const modalEl = document.getElementById('autoFindModal');
            if (modalEl && typeof bootstrap !== 'undefined') {
                bootstrap.Modal.getInstance(modalEl)?.hide();
            }
            await onOltChange();
        } else {
            if (typeof Toast !== 'undefined') Toast.error(data.error || data.message || 'Failed to authorize ONU.');
        }
    } catch (err) {
        if (typeof Toast !== 'undefined') Toast.error('Network error authorizing ONU.');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = '<i class="bi bi-check2-circle me-1"></i>Authorize ONU';
        }
    }
}

/* ==========================================================================
   Executive Multi-Config Section Navigation Controller
   ========================================================================== */
const SECTION_CONFIG = {
    'overview': {
        title: 'ONU Overview, Live Summary & Telemetry Graphs',
        icon: 'bi-graph-up-arrow',
        color: 'text-primary',
        windows: ['windowTelemetry', 'windowDeepInspector']
    },
    'lifecycle': {
        title: 'Window 1: Lifecycle Controls & Emergency Data Plane Operations',
        icon: 'bi-power',
        color: 'text-danger',
        windows: ['windowLifecycle']
    },
    'lan': {
        title: 'Window 2: UNI LAN Ethernet Ports & Speed Negotiation',
        icon: 'bi-ethernet',
        color: 'text-primary',
        windows: ['windowLanPorts']
    },
    'wifi': {
        title: 'Window 3: Wi-Fi (WLAN) 2.4 / 5 GHz SSID & Security Settings',
        icon: 'bi-wifi',
        color: 'text-success',
        windows: ['windowWifi']
    },
    'wan': {
        title: 'Window 4: WAN IP, PPPoE Credentials & VLAN Uplink Routing',
        icon: 'bi-hdd-network',
        color: 'text-info',
        windows: ['windowWan']
    },
    'dhcp': {
        title: 'Window 5: LAN DHCP Server & Local Subnet Routing',
        icon: 'bi-diagram-3',
        color: 'text-warning',
        windows: ['windowDhcp']
    },
    'speed': {
        title: 'Window 6: Bandwidth Rate-Limiting & Traffic Policing QoS',
        icon: 'bi-speedometer2',
        color: 'text-danger',
        windows: ['windowSpeed']
    },
    'security': {
        title: 'Window 7: Hardware Lock & MAC Anti-Spoof Port Security',
        icon: 'bi-shield-lock',
        color: 'text-secondary',
        windows: ['windowSecurity']
    },
    'catv': {
        title: 'Window 8: RF CATV Video Overlay Optical Output Control',
        icon: 'bi-tv',
        color: 'text-purple',
        windows: ['windowCatv']
    }
};

const SECTION_ORDER = ['overview', 'wifi', 'wan', 'dhcp', 'lan', 'speed', 'catv', 'lifecycle', 'security'];
let currentActiveSection = 'overview';

function selectConfigSection(sectionKey, updateHistory = true) {
    if (!sectionKey || sectionKey === 'all') sectionKey = 'overview';
    sectionKey = String(sectionKey).toLowerCase().replace('#', '').replace(/^window/, '');
    if (sectionKey === 'lanports') sectionKey = 'lan';
    if (sectionKey === 'deepinspector' || sectionKey === 'deep-inspector' || sectionKey === 'telemetry' || sectionKey === 'all') {
        sectionKey = 'overview';
    }
    if (sectionKey === 'autofind') {
        if (currentOltId) {
            window.location.href = `olt-onus.html?id=${encodeURIComponent(currentOltId)}&mode=autofind`;
            return;
        }
        sectionKey = 'overview';
    }

    if (!SECTION_CONFIG[sectionKey]) {
        sectionKey = 'overview';
    }
    const prevActive = currentActiveSection;
    currentActiveSection = sectionKey;

    // 1. Update active state in Dashboard Left Sidebar
    document.querySelectorAll('#onuConfigLeftRail .orbi-local-rail-btn, #configNavTabs .config-tab-btn').forEach(btn => {
        const sec = btn.getAttribute('data-section');
        btn.classList.toggle('active', sec === sectionKey);
    });

    // 2. Display ONLY the selected ONU View full-width
    const allWindowIds = ['windowDeepInspector', 'windowTelemetry', 'windowLifecycle', 'windowLanPorts', 'windowWifi', 'windowWan', 'windowDhcp', 'windowSpeed', 'windowSecurity', 'windowCatv', 'windowAutoFind'];
    const activeWindowIds = SECTION_CONFIG[sectionKey].windows;

    allWindowIds.forEach(wId => {
        const el = document.getElementById(wId);
        if (!el) return;
        if (activeWindowIds.includes(wId)) {
            el.style.display = '';
            el.className = 'col-12';
        } else {
            el.style.display = 'none';
        }
    });

    // 3. Update Section Context Header Banner
    const banner = document.getElementById('activeSectionBanner');
    if (banner) {
        banner.style.display = 'flex';
        const cfg = SECTION_CONFIG[sectionKey];
        const idx = SECTION_ORDER.indexOf(sectionKey);
        const prevSec = idx > 0 ? SECTION_ORDER[idx - 1] : SECTION_ORDER[SECTION_ORDER.length - 1];
        const nextSec = idx < SECTION_ORDER.length - 1 ? SECTION_ORDER[idx + 1] : SECTION_ORDER[0];

        const titleEl = document.getElementById('bannerSectionTitle');
        if (titleEl) {
            titleEl.innerHTML = `
                <i class="bi ${cfg.icon} ${cfg.color} fs-5"></i>
                <span class="fw-bold">${cfg.title}</span>
                <span class="badge bg-secondary-subtle text-secondary ms-1 small">View ${idx + 1} of ${SECTION_ORDER.length}</span>
            `;
        }
        const btnPrev = document.getElementById('bannerBtnPrev');
        const btnNext = document.getElementById('bannerBtnNext');
        if (btnPrev) {
            btnPrev.onclick = () => selectConfigSection(prevSec);
            btnPrev.title = `Previous: ${SECTION_CONFIG[prevSec].title}`;
        }
        if (btnNext) {
            btnNext.onclick = () => selectConfigSection(nextSec);
            btnNext.title = `Next: ${SECTION_CONFIG[nextSec].title}`;
        }
    }

    // 4. Auto-load historical graphs on Overview & Graphs landing page
    if (sectionKey === 'overview' && activeOnuId) {
        loadOnuWriteTelemetryGraphs();
    }

    // 5. Update URL for clean shareable links & browser back/forward navigation
    if (updateHistory) {
        try {
            const url = new URL(window.location);
            url.searchParams.set('section', sectionKey);
            if (prevActive !== sectionKey) {
                window.history.pushState({ section: sectionKey }, '', url);
            } else {
                window.history.replaceState({ section: sectionKey }, '', url);
            }
        } catch (_) { }
    }
}

// Backward-compatible highlight / section jumper
function highlightWindow(windowId) {
    const cleanKey = (windowId || '').toLowerCase().replace(/^window/, '');
    if (cleanKey === 'deepinspector' || cleanKey === 'telemetry') {
        selectConfigSection('overview');
    } else if (SECTION_CONFIG[cleanKey]) {
        selectConfigSection(cleanKey);
    } else if (cleanKey === 'lanports') {
        selectConfigSection('lan');
    } else {
        selectConfigSection('overview');
    }
    const target = document.getElementById(windowId);
    if (target) {
        const card = target.querySelector('.window-card') || target;
        card.classList.add('active-focus');
        setTimeout(() => card.classList.remove('active-focus'), 2500);
    }
}
