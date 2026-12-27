/**
 * OrbiNMS Unified 5-Step Guided Device Setup Wizard
 * Reduces onboarding friction across OLTs, Switches, Routers, Firewalls, Wireless, Power/UPS, and Servers.
 */
(function (global) {
    'use strict';

    const DEVICE_CATEGORIES = [
        {
            id: 'gpon_olt',
            category: 'olt',
            title: 'OLT Chassis (FTTH Hub)',
            desc: 'GPON / EPON OLT serving fiber PON ports & subscriber ONUs.',
            icon: 'bi-hdd-network',
            guideKey: 'olt',
            defaultPort: 80
        },
        {
            id: 'router',
            category: 'router',
            title: 'Router / BGP / Edge',
            desc: 'Cisco, Juniper, Huawei, Arista, Nokia, or VyOS core/edge router.',
            icon: 'bi-signpost-split',
            guideKey: 'router',
            defaultPort: 22
        },
        {
            id: 'mikrotik_ccr',
            category: 'router',
            title: 'MikroTik CCR / RouterOS',
            desc: 'Cloud Core Router with CPU, PSU, PPPoE & SFP optical stats.',
            icon: 'bi-router',
            guideKey: 'mikrotik',
            defaultPort: 8291
        },
        {
            id: 'switch',
            category: 'switch',
            title: 'Managed Switch',
            desc: 'L2/L3 aggregation or access switch, VLANs, ports & PoE.',
            icon: 'bi-hdd-stack',
            guideKey: 'switch',
            defaultPort: 22
        },
        {
            id: 'firewall',
            category: 'firewall',
            title: 'Firewall / VPN',
            desc: 'FortiGate, Palo Alto, Check Point, pfSense, or Sophos UTM.',
            icon: 'bi-shield-check',
            guideKey: 'firewall',
            defaultPort: 443
        },
        {
            id: 'wireless',
            category: 'wireless',
            title: 'Wireless AP / PtP Radio',
            desc: 'Ubiquiti UniFi/AirMAX, Cambium, MikroTik backhaul or WLC.',
            icon: 'bi-wifi',
            guideKey: 'wireless',
            defaultPort: 443
        },
        {
            id: 'server',
            category: 'server',
            title: 'Server / RADIUS / NAS',
            desc: 'Linux, Windows, Proxmox, ESXi, Synology or QNAP host metrics.',
            icon: 'bi-server',
            guideKey: 'server',
            defaultPort: 22
        },
        {
            id: 'power_ups',
            category: 'power',
            title: 'Power / UPS / Rack PDU',
            desc: 'APC, Eaton, Vertiv or CyberPower battery, load & runtime.',
            icon: 'bi-lightning-charge',
            guideKey: 'power',
            defaultPort: 443
        },
        {
            id: 'auto',
            category: 'auto',
            title: 'Not Sure? Auto-Detect by IP',
            desc: 'OrbiNMS probes SNMP on the target IP and identifies its brand & role.',
            icon: 'bi-radar',
            guideKey: 'discovery',
            defaultPort: 22
        }
    ];

    const MONITORING_MODES = [
        {
            id: 'icmp_only',
            title: 'Ping Only (Availability)',
            badge: 'Fastest',
            badgeCls: 'bg-secondary-subtle text-secondary',
            desc: 'Checks whether the IP is online/offline and measures latency ms.',
            credsNote: 'Zero device passwords or SNMP setup needed.'
        },
        {
            id: 'snmp_ro',
            title: 'SNMP Read-Only (Recommended)',
            badge: 'Recommended',
            badgeCls: 'bg-success-subtle text-success',
            desc: 'Collects CPU, RAM, temperature, port throughput, optics dBm, and ONUs safely.',
            credsNote: 'Requires only a Read-Only SNMP community (or SNMPv3 read user).'
        },
        {
            id: 'snmp_rw',
            title: 'SNMP Read + Write (Control)',
            badge: 'Remote Control',
            badgeCls: 'bg-primary-subtle text-primary',
            desc: 'Everything in Read-Only plus remote port shut/no-shut, PoE toggle, and ONU reboot.',
            credsNote: 'Requires Read-Only + Read-Write communities. Every change is audit-logged.'
        },
        {
            id: 'snmp_cli',
            title: 'SNMP + CLI / SSH (Full Automation)',
            badge: 'Advanced',
            badgeCls: 'bg-info-subtle text-info',
            desc: 'Combines full SNMP telemetry with SSH CLI provisioning and config snapshots.',
            credsNote: 'Requires SNMP credentials plus device SSH username/password.'
        }
    ];

    const PAGE_DEFAULT_TYPE = {
        'olt-details.html': 'gpon_olt',
        'switches.html': 'switch',
        'routers.html': 'router',
        'mikrotik-ccr.html': 'mikrotik_ccr',
        'firewalls.html': 'firewall',
        'wireless.html': 'wireless',
        'power-ups.html': 'power_ups',
        'servers.html': 'server'
    };

    const state = {
        step: 1,
        deviceType: 'gpon_olt',
        vendor: 'SyROtech',
        vendorQuery: '',
        monitoringMode: 'snmp_ro',
        ipAddress: '',
        deviceName: '',
        site: '',
        location: '',
        snmpPort: 161,
        managementPort: '',
        snmpVersion: 'v2c',
        snmpCommunity: 'public',
        snmpRwCommunity: '',
        v3Username: '',
        v3SecLevel: 'authPriv',
        v3AuthProto: 'SHA256',
        v3AuthPassword: '',
        v3PrivProto: 'AES128',
        v3PrivPassword: '',
        sshPort: 22,
        sshUsername: '',
        sshPassword: '',
        credentialProfileId: '',
        overrideProfile: false,
        saveAsProfile: false,
        profileName: '',
        oltArch: 'gpon_olt',
        vendorProfiles: [],
        credentialProfiles: [],
        probeResult: null,
        saveResult: null,
        onManualFallback: null,
        manualLabel: 'Quick Manual Form'
    };

    function esc(v) {
        return String(v == null ? '' : v)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function authHeaders(extra) {
        const hdrs = new Headers(extra || {});
        try {
            if (typeof auth !== 'undefined' && auth.token && auth.token !== 'null' && auth.token !== 'undefined' && !hdrs.has('Authorization')) {
                hdrs.set('Authorization', `Bearer ${auth.token}`);
            }
        } catch (_) { }
        return hdrs;
    }

    async function apiJson(url, opts) {
        const o = Object.assign({ credentials: 'include' }, opts || {});
        o.headers = authHeaders(o.headers);
        if (o.body && !o.headers.has('Content-Type')) {
            o.headers.set('Content-Type', 'application/json');
        }
        const res = await fetch(url, o);
        const ct = res.headers.get('content-type') || '';
        const data = ct.includes('application/json') ? await res.json() : {};
        if (!res.ok) {
            throw new Error(data.error || data.message || `Request failed (${res.status})`);
        }
        return data;
    }

    function detectPageDefaultType() {
        const fn = (window.location.pathname || '').split('/').pop().toLowerCase();
        return PAGE_DEFAULT_TYPE[fn] || 'gpon_olt';
    }

    function getCategoryMeta(typeId) {
        return DEVICE_CATEGORIES.find(c => c.id === typeId) || DEVICE_CATEGORIES[0];
    }

    function ensureModal() {
        if (!document.getElementById('orbiGuidedWizardCss')) {
            const css = document.createElement('link');
            css.id = 'orbiGuidedWizardCss';
            css.rel = 'stylesheet';
            css.href = '/assets/css/guided-wizard.css?v=1.0.2';
            document.head.appendChild(css);
        }
        if (!global.OrbiDeviceGuide && !document.getElementById('orbiDeviceGuideScript')) {
            const dg = document.createElement('script');
            dg.id = 'orbiDeviceGuideScript';
            dg.src = '/assets/js/modules/device-guide.js?v=1.0.1';
            document.head.appendChild(dg);
        }
        if (document.getElementById('orbiGuidedDeviceModal')) return;
        const wrap = document.createElement('div');
        wrap.innerHTML = `
            <div class="modal fade" id="orbiGuidedDeviceModal" tabindex="-1" aria-labelledby="orbiGuidedWizardTitle" aria-hidden="true" style="z-index:1090;">
                <div class="modal-dialog modal-xl modal-dialog-centered modal-dialog-scrollable">
                    <div class="modal-content">
                        <div class="modal-header">
                            <div class="d-flex align-items-center gap-2">
                                <span class="orbi-wiz-icon"><i class="bi bi-magic"></i></span>
                                <div>
                                    <h5 class="modal-title fw-bold mb-0" id="orbiGuidedWizardTitle">Guided Add Device Wizard</h5>
                                    <small class="text-muted">Step-by-step setup with live connectivity test &amp; vendor configuration guide</small>
                                </div>
                            </div>
                            <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
                        </div>
                        <div class="modal-body">
                            <div class="orbi-wiz-steps" id="orbiWizStepBar"></div>
                            <div class="alert alert-danger d-none py-2 small mb-3" id="orbiWizError"></div>
                            <div id="orbiWizBody"></div>
                        </div>
                        <div class="modal-footer d-flex justify-content-between flex-wrap gap-2" id="orbiWizFooter"></div>
                    </div>
                </div>
            </div>`;
        document.body.appendChild(wrap.firstElementChild);
    }

    function showError(msg) {
        const el = document.getElementById('orbiWizError');
        if (!el) return;
        if (!msg) {
            el.classList.add('d-none');
            el.textContent = '';
            return;
        }
        el.textContent = msg;
        el.classList.remove('d-none');
    }

    function renderStepBar() {
        const labels = [
            'Device Type',
            'Brand & Tier',
            'Monitoring Mode',
            'Creds & Test',
            'Save & Monitor'
        ];
        const bar = document.getElementById('orbiWizStepBar');
        if (!bar) return;
        bar.innerHTML = labels.map((lbl, idx) => {
            const num = idx + 1;
            const cls = num === state.step ? 'is-active' : (num < state.step ? 'is-done' : '');
            const icon = num < state.step ? '<i class="bi bi-check-lg"></i>' : num;
            return `<button type="button" class="orbi-wiz-step-pill ${cls}" data-wiz-jump="${num}"><span class="orbi-wiz-num">${icon}</span><span>${esc(lbl)}</span></button>`;
        }).join('');

        bar.querySelectorAll('[data-wiz-jump]').forEach(btn => {
            btn.addEventListener('click', () => {
                const target = Number(btn.getAttribute('data-wiz-jump'));
                if (target < state.step && !state.saveResult) {
                    state.step = target;
                    renderCurrentStep();
                }
            });
        });
    }

    function getFilteredVendors() {
        const catMeta = getCategoryMeta(state.deviceType);
        const targetFamily = catMeta.category;
        const q = (state.vendorQuery || '').trim().toLowerCase();
        const profiles = state.vendorProfiles || [];
        const matched = profiles.filter(p => {
            const familyMatch = targetFamily === 'auto'
                || (p.family || '').toLowerCase() === targetFamily
                || (p.device_types || []).some(dt => dt.toLowerCase().includes(targetFamily));
            if (!familyMatch) return false;
            if (!q) return true;
            return (`${p.vendor || ''} ${p.key || ''} ${(p.models || []).join(' ')}`).toLowerCase().includes(q);
        });
        return matched;
    }

    function renderVendorGuideSidebar() {
        const catMeta = getCategoryMeta(state.deviceType);
        const guideKey = catMeta.guideKey || 'olt';
        const g = (global.OrbiDeviceGuide && global.OrbiDeviceGuide.GUIDES && global.OrbiDeviceGuide.GUIDES[guideKey]) || null;
        const vLow = (state.vendor || '').toLowerCase();

        let matchedBlock = null;
        if (g && Array.isArray(g.deviceConfig)) {
            matchedBlock = g.deviceConfig.find(dc => (dc.vendor || '').toLowerCase().includes(vLow) || vLow.split(' ')[0] && (dc.vendor || '').toLowerCase().includes(vLow.split(' ')[0]))
                || g.deviceConfig[0];
        }

        const serverHost = window.location.hostname || '<ORBINMS_IP>';
        const cliRaw = (matchedBlock && matchedBlock.cli)
            ? matchedBlock.cli.replace(/103\.153\.167\.202/g, serverHost)
            : `# Test SNMP from OrbiNMS\nsnmpget -v2c -c ${state.snmpCommunity || 'public'} ${state.ipAddress || '<DEVICE_IP>'} 1.3.6.1.2.1.1.1.0`;

        return `
            <div class="orbi-wiz-guide-box h-100">
                <div class="d-flex justify-content-between align-items-center mb-2">
                    <span class="fw-bold text-primary"><i class="bi bi-book me-1"></i>How to Prepare ${esc(state.vendor || catMeta.title)}</span>
                    ${matchedBlock ? `<button type="button" class="btn btn-outline-secondary btn-sm py-0 px-2" id="wizCopyCliBtn"><i class="bi bi-clipboard me-1"></i>Copy CLI</button>` : ''}
                </div>
                ${state.monitoringMode === 'icmp_only'
                    ? `<p class="text-muted mb-2">Ping Only mode does not require SNMP or SSH credentials. Just ensure your router/firewall allows ICMP Echo Requests from <code>${esc(serverHost)}</code>.</p>`
                    : `
                        ${matchedBlock ? `
                            <div class="mb-2"><span class="fw-semibold">Where in Device UI / CLI:</span> <span class="text-muted">${esc(matchedBlock.where)}</span></div>
                            <ol class="ps-3 mb-2">
                                ${(matchedBlock.steps || []).map(s => `<li class="mb-1">${esc(s)}</li>`).join('')}
                            </ol>
                        ` : `<p class="text-muted mb-2">Enable SNMP v2c/v3 on the device and allow UDP port <strong>${esc(state.snmpPort)}</strong> from <code>${esc(serverHost)}</code>.</p>`}
                        <pre class="orbi-wiz-cli mb-2" id="wizCliSnippet">${esc(cliRaw)}</pre>
                    `}
                <div class="p-2 rounded border bg-body-tertiary small mt-2">
                    <strong>Firewall Ports Checklist:</strong>
                    <div class="text-muted">UDP/<strong>${esc(state.snmpPort)}</strong> (SNMP Poll) &bull; UDP/<strong>162</strong> (Traps) &bull; ICMP (Ping)${state.monitoringMode === 'snmp_cli' ? ` &bull; TCP/<strong>${esc(state.sshPort)}</strong> (SSH)` : ''}</div>
                </div>
            </div>`;
    }

    function renderStep1(bodyEl, footEl) {
        bodyEl.innerHTML = `
            <div class="mb-2">
                <h6 class="fw-bold mb-1">Step 1: What kind of device are you adding?</h6>
                <p class="small text-muted mb-3">Pick the device role so OrbiNMS configures the right telemetry, optical parsers, and portal view automatically.</p>
            </div>
            <div class="row g-2">
                ${DEVICE_CATEGORIES.map(c => `
                    <div class="col-md-4 col-sm-6">
                        <div class="orbi-wiz-card ${state.deviceType === c.id ? 'is-selected' : ''}" data-pick-type="${esc(c.id)}">
                            <div class="d-flex align-items-center gap-2">
                                <span class="orbi-wiz-icon"><i class="bi ${esc(c.icon)}"></i></span>
                                <div class="fw-bold small">${esc(c.title)}</div>
                            </div>
                            <div class="text-muted" style="font-size:0.76rem;">${esc(c.desc)}</div>
                        </div>
                    </div>
                `).join('')}
            </div>`;

        bodyEl.querySelectorAll('[data-pick-type]').forEach(card => {
            card.addEventListener('click', () => {
                const chosen = card.getAttribute('data-pick-type');
                state.deviceType = chosen;
                if (chosen === 'mikrotik_ccr') state.vendor = 'MikroTik';
                else if (chosen === 'gpon_olt') { state.vendor = 'SyROtech'; state.oltArch = 'gpon_olt'; }
                else if (chosen === 'auto') state.vendor = 'Auto-Detect';
                else {
                    const filtered = getFilteredVendors();
                    state.vendor = (filtered[0] && filtered[0].vendor) || 'Generic';
                }
                renderStep1(bodyEl, footEl);
            });
        });

        footEl.innerHTML = `
            <div class="d-flex align-items-center gap-2 flex-wrap">
                ${typeof state.onManualFallback === 'function' ? `<button type="button" class="btn btn-link btn-sm p-0 text-decoration-none" id="wizManualFallbackBtn"><i class="bi bi-ui-checks me-1"></i>${esc(state.manualLabel || 'Quick Manual Form')}</button>` : '<small class="text-muted">Choose <strong>Auto-Detect</strong> if unsure of brand.</small>'}
            </div>
            <div class="d-flex gap-2">
                <button type="button" class="btn btn-secondary btn-sm" data-bs-dismiss="modal">Cancel</button>
                <button type="button" class="btn btn-primary btn-sm px-3" id="wizNext1">Next: Choose Brand <i class="bi bi-arrow-right ms-1"></i></button>
            </div>`;
        document.getElementById('wizManualFallbackBtn')?.addEventListener('click', () => {
            const modalEl = document.getElementById('orbiGuidedDeviceModal');
            if (modalEl && typeof global.bootstrap !== 'undefined' && global.bootstrap.Modal) {
                global.bootstrap.Modal.getInstance(modalEl)?.hide();
            }
            if (typeof state.onManualFallback === 'function') state.onManualFallback();
        });
        document.getElementById('wizNext1')?.addEventListener('click', () => {
            state.step = state.deviceType === 'auto' ? 3 : 2;
            renderCurrentStep();
        });
    }

    function renderStep2(bodyEl, footEl) {
        const vendors = getFilteredVendors();
        const isSelectedBeta = vendors.some(v => v.vendor === state.vendor && v.support_tier === 'beta');
        bodyEl.innerHTML = `
            <div class="d-flex flex-wrap justify-content-between align-items-center gap-2 mb-3">
                <div>
                    <h6 class="fw-bold mb-1">Step 2: Select Device Brand / Vendor</h6>
                    <p class="small text-muted mb-0"><strong>Verified</strong> brands include tested telemetry profiles. <strong>Beta</strong> brands support core health + 1-click SNMP walk onboarding.</p>
                </div>
                <input type="search" class="form-control form-control-sm" id="wizVendorSearch" value="${esc(state.vendorQuery)}" placeholder="Search vendor or model..." style="width:220px;">
            </div>
            ${isSelectedBeta ? `
                <div class="alert alert-warning py-2 small mb-3">
                    <i class="bi bi-info-circle me-1"></i><strong>Beta Profile Selected (${esc(state.vendor)}):</strong> Availability, system health, and interface polling work immediately. When your OLT connects, OrbiNMS automatically submits one sanitized SNMP walk to help verify full vendor-specific ONUs.
                </div>` : ''}
            <div class="row g-2 mb-3">
                ${vendors.map(v => {
                    const isVer = v.support_tier === 'verified';
                    return `
                        <div class="col-md-4 col-sm-6">
                            <div class="orbi-wiz-card ${state.vendor === v.vendor ? 'is-selected' : ''}" data-pick-vendor="${esc(v.vendor)}">
                                <div class="d-flex justify-content-between align-items-center gap-2">
                                    <span class="fw-bold small">${esc(v.vendor)}</span>
                                    <span class="badge ${isVer ? 'bg-success-subtle text-success border border-success-subtle' : 'bg-warning-subtle text-warning border border-warning-subtle'}">${esc(v.support_label || (isVer ? 'Verified' : 'Beta'))}</span>
                                </div>
                                <div class="text-muted text-truncate" style="font-size:0.74rem;">${esc((v.models || []).slice(0, 3).join(', ') || v.description || 'Standard SNMP profile')}</div>
                            </div>
                        </div>`;
                }).join('')}
                <div class="col-md-4 col-sm-6">
                    <div class="orbi-wiz-card ${state.vendor === 'Generic' ? 'is-selected' : ''}" data-pick-vendor="Generic">
                        <div class="d-flex justify-content-between align-items-center gap-2">
                            <span class="fw-bold small">Other / Generic RFC</span>
                            <span class="badge bg-secondary-subtle text-secondary">Generic</span>
                        </div>
                        <div class="text-muted" style="font-size:0.74rem;">Standard RFC MIB-II, IF-MIB &amp; ICMP monitoring</div>
                    </div>
                </div>
            </div>`;

        document.getElementById('wizVendorSearch')?.addEventListener('input', (e) => {
            state.vendorQuery = e.target.value;
            renderStep2(bodyEl, footEl);
            const inp = document.getElementById('wizVendorSearch');
            if (inp) { inp.focus(); inp.setSelectionRange(inp.value.length, inp.value.length); }
        });

        bodyEl.querySelectorAll('[data-pick-vendor]').forEach(card => {
            card.addEventListener('click', () => {
                state.vendor = card.getAttribute('data-pick-vendor');
                renderStep2(bodyEl, footEl);
            });
        });

        footEl.innerHTML = `
            <button type="button" class="btn btn-outline-secondary btn-sm" id="wizBack2"><i class="bi bi-arrow-left me-1"></i>Back</button>
            <button type="button" class="btn btn-primary btn-sm px-3" id="wizNext2">Next: Monitoring Mode <i class="bi bi-arrow-right ms-1"></i></button>`;
        document.getElementById('wizBack2')?.addEventListener('click', () => { state.step = 1; renderCurrentStep(); });
        document.getElementById('wizNext2')?.addEventListener('click', () => { state.step = 3; renderCurrentStep(); });
    }

    function renderStep3(bodyEl, footEl) {
        bodyEl.innerHTML = `
            <div class="mb-3 d-flex justify-content-between align-items-start gap-2 flex-wrap">
                <div>
                    <h6 class="fw-bold mb-1">Step 3: Choose How OrbiNMS Should Monitor This Device</h6>
                    <p class="small text-muted mb-0">Start with <strong>SNMP Read-Only</strong> if unsure &mdash; you can always add Read-Write or SSH permissions later.</p>
                </div>
                <button type="button" class="btn btn-outline-secondary btn-sm py-0 px-2" data-orbi-help="monitoring_modes"><i class="bi bi-question-circle me-1"></i>Compare Modes</button>
            </div>
            <div class="row g-2">
                ${MONITORING_MODES.map(m => `
                    <div class="col-md-6">
                        <div class="orbi-wiz-card ${state.monitoringMode === m.id ? 'is-selected' : ''}" data-pick-mode="${esc(m.id)}">
                            <div class="d-flex justify-content-between align-items-center gap-2">
                                <span class="fw-bold small">${esc(m.title)}</span>
                                <span class="badge ${m.badgeCls}">${esc(m.badge)}</span>
                            </div>
                            <div class="small text-body-secondary">${esc(m.desc)}</div>
                            <div class="text-muted mt-auto pt-1" style="font-size:0.74rem;"><i class="bi bi-key me-1"></i>${esc(m.credsNote)}</div>
                        </div>
                    </div>
                `).join('')}
            </div>`;

        bodyEl.querySelectorAll('[data-pick-mode]').forEach(card => {
            card.addEventListener('click', () => {
                state.monitoringMode = card.getAttribute('data-pick-mode');
                renderStep3(bodyEl, footEl);
            });
        });

        footEl.innerHTML = `
            <button type="button" class="btn btn-outline-secondary btn-sm" id="wizBack3"><i class="bi bi-arrow-left me-1"></i>Back</button>
            <button type="button" class="btn btn-primary btn-sm px-3" id="wizNext3">Next: IP &amp; Credentials <i class="bi bi-arrow-right ms-1"></i></button>`;
        document.getElementById('wizBack3')?.addEventListener('click', () => {
            state.step = state.deviceType === 'auto' ? 1 : 2;
            renderCurrentStep();
        });
        document.getElementById('wizNext3')?.addEventListener('click', () => { state.step = 4; renderCurrentStep(); });
    }

    function syncStep4InputsFromDom() {
        const g = id => document.getElementById(id);
        if (g('wizIpInput')) state.ipAddress = g('wizIpInput').value.trim();
        if (g('wizNameInput')) state.deviceName = g('wizNameInput').value.trim();
        if (g('wizSiteInput')) state.site = g('wizSiteInput').value.trim();
        if (g('wizLocationInput')) state.location = g('wizLocationInput').value.trim();
        if (g('wizSnmpPort')) state.snmpPort = Number(g('wizSnmpPort').value || 161);
        if (g('wizMgmtPort')) state.managementPort = g('wizMgmtPort').value.trim();
        if (g('wizSnmpVer')) state.snmpVersion = g('wizSnmpVer').value;
        if (g('wizSnmpRo')) state.snmpCommunity = g('wizSnmpRo').value;
        if (g('wizSnmpRw')) state.snmpRwCommunity = g('wizSnmpRw').value;
        if (g('wizV3User')) state.v3Username = g('wizV3User').value.trim();
        if (g('wizV3Sec')) state.v3SecLevel = g('wizV3Sec').value;
        if (g('wizV3AuthProto')) state.v3AuthProto = g('wizV3AuthProto').value;
        if (g('wizV3AuthPass')) state.v3AuthPassword = g('wizV3AuthPass').value;
        if (g('wizV3PrivProto')) state.v3PrivProto = g('wizV3PrivProto').value;
        if (g('wizV3PrivPass')) state.v3PrivPassword = g('wizV3PrivPass').value;
        if (g('wizSshPort')) state.sshPort = Number(g('wizSshPort').value || 22);
        if (g('wizSshUser')) state.sshUsername = g('wizSshUser').value.trim();
        if (g('wizSshPass')) state.sshPassword = g('wizSshPass').value;
        if (g('wizSaveProfileChk')) state.saveAsProfile = g('wizSaveProfileChk').checked;
        if (g('wizProfileName')) state.profileName = g('wizProfileName').value.trim();
        if (g('wizOltArch')) state.oltArch = g('wizOltArch').value;
    }

    function renderProbeResultBox() {
        const p = state.probeResult;
        if (!p) return '';
        const diag = p.diagnosis || {};
        const cls = diag.severity === 'success' ? 'alert-success' : (diag.severity === 'warning' ? 'alert-warning' : 'alert-danger');
        const det = p.detected || {};
        const sup = p.support_status;
        const mismatch = p.auto_detected_mismatch;

        return `
            <div class="alert ${cls} py-2 px-3 small mt-3 mb-0">
                <div class="d-flex justify-content-between align-items-start gap-2 mb-1">
                    <strong>${esc(diag.title || 'Preflight Check Result')}</strong>
                    <div class="d-flex gap-1">
                        <span class="badge ${p.icmp_online ? 'bg-success' : 'bg-danger'}">Ping: ${p.icmp_online ? `${p.icmp_latency_ms || 0} ms` : 'Fail'}</span>
                        ${p.monitoring_mode !== 'icmp_only' ? `<span class="badge ${p.snmp_online ? 'bg-success' : 'bg-danger'}">SNMP: ${p.snmp_online ? 'OK' : 'Fail'}</span>` : ''}
                    </div>
                </div>
                <div class="mb-1">${esc(diag.explanation || '')}</div>
                ${p.snmp_online ? `
                    <div class="p-2 rounded bg-body-tertiary border mt-1 mb-1">
                        <div><strong>Detected:</strong> ${esc(det.vendor || 'Generic')} (${esc(det.category || '-')}) ${sup ? `<span class="badge ms-1 ${sup.support_tier === 'verified' ? 'bg-success' : 'bg-warning text-dark'}">${esc(sup.support_label)}</span>` : ''}</div>
                        ${det.sys_name ? `<div><strong>sysName:</strong> <code>${esc(det.sys_name)}</code></div>` : ''}
                        ${det.sys_descr ? `<div class="text-muted text-truncate"><strong>sysDescr:</strong> ${esc(det.sys_descr)}</div>` : ''}
                    </div>
                ` : ''}
                ${mismatch ? `
                    <div class="mt-1">
                        <button type="button" class="btn btn-sm btn-outline-primary py-0 px-2" id="wizApplyDetectedBtn">
                            <i class="bi bi-magic me-1"></i>Use Detected (${esc(mismatch.detected_vendor)} / ${esc(mismatch.detected_device_type || mismatch.detected_category)})
                        </button>
                    </div>
                ` : ''}
                ${Array.isArray(diag.steps) && diag.steps.length && diag.severity !== 'success' ? `
                    <ul class="mb-0 ps-3 mt-1">
                        ${diag.steps.map(s => `<li>${esc(s)}</li>`).join('')}
                    </ul>
                ` : ''}
            </div>`;
    }

    function renderStep4(bodyEl, footEl) {
        const isPing = state.monitoringMode === 'icmp_only';
        const isRw = state.monitoringMode === 'snmp_rw' || state.monitoringMode === 'snmp_cli';
        const isCli = state.monitoringMode === 'snmp_cli';
        const isOlt = getCategoryMeta(state.deviceType).category === 'olt';
        const useSaved = Boolean(state.credentialProfileId) && !state.overrideProfile;
        const selectedProf = (state.credentialProfiles || []).find(p => String(p.id) === String(state.credentialProfileId));

        bodyEl.innerHTML = `
            <div class="row g-3">
                <div class="col-lg-7">
                    <h6 class="fw-bold mb-2">Step 4: Connection &amp; Credentials</h6>
                    <div class="row g-2 mb-2">
                        <div class="col-md-6">
                            <label class="form-label small fw-semibold mb-1">Management IP Address <span class="text-danger">*</span></label>
                            <input type="text" class="form-control form-control-sm" id="wizIpInput" value="${esc(state.ipAddress)}" placeholder="e.g. 103.153.167.66 or 10.0.0.5:8080">
                        </div>
                        <div class="col-md-6">
                            <label class="form-label small fw-semibold mb-1">Device Name</label>
                            <input type="text" class="form-control form-control-sm" id="wizNameInput" value="${esc(state.deviceName)}" placeholder="Auto-filled from SNMP sysName if blank">
                        </div>
                    </div>

                    ${!isPing ? `
                        <div class="p-2 rounded border bg-body-tertiary mb-2">
                            <div class="d-flex justify-content-between align-items-center mb-1">
                                <label class="form-label small fw-semibold mb-0"><i class="bi bi-safe me-1 text-primary"></i>Credential Profile (Vault) <button type="button" class="btn btn-link btn-sm p-0 ms-1 text-muted" data-orbi-help="credential_vault" title="What is Credential Vault?"><i class="bi bi-question-circle"></i></button></label>
                                <span class="text-muted" style="font-size:0.72rem;">Reuse saved ISP secrets without re-typing</span>
                            </div>
                            <select class="form-select form-select-sm" id="wizProfileSelect">
                                <option value="">-- Enter Credentials Manually --</option>
                                ${(state.credentialProfiles || []).map(p => {
                                    const flags = [p.snmp_version.toUpperCase(), p.has_rw_community ? '+RW' : '', p.has_ssh_password ? '+SSH' : ''].filter(Boolean).join(' ');
                                    return `<option value="${esc(p.id)}" ${String(state.credentialProfileId) === String(p.id) ? 'selected' : ''}>${esc(p.name)} (${esc(flags)})</option>`;
                                }).join('')}
                            </select>
                            ${useSaved && selectedProf ? `
                                <div class="d-flex justify-content-between align-items-center mt-2 small text-success">
                                    <span><i class="bi bi-lock-fill me-1"></i>Using encrypted vault credentials from <strong>${esc(selectedProf.name)}</strong></span>
                                    <button type="button" class="btn btn-link btn-sm p-0" id="wizOverrideProfBtn">Enter manually instead</button>
                                </div>
                            ` : ''}
                        </div>

                        ${!useSaved ? `
                            <div class="row g-2 mb-2">
                                <div class="col-md-4">
                                    <label class="form-label small fw-semibold mb-1">SNMP Version</label>
                                    <select class="form-select form-select-sm" id="wizSnmpVer">
                                        <option value="v2c" ${state.snmpVersion === 'v2c' ? 'selected' : ''}>SNMPv2c (Standard)</option>
                                        <option value="v1" ${state.snmpVersion === 'v1' ? 'selected' : ''}>SNMPv1 (Legacy)</option>
                                        <option value="v3" ${state.snmpVersion === 'v3' ? 'selected' : ''}>SNMPv3 (Encrypted)</option>
                                    </select>
                                </div>
                                ${state.snmpVersion !== 'v3' ? `
                                    <div class="col-md-${isRw ? '4' : '8'}">
                                        <label class="form-label small fw-semibold mb-1">Read-Only Community <span class="text-danger">*</span></label>
                                        <input type="text" class="form-control form-control-sm" id="wizSnmpRo" value="${esc(state.snmpCommunity)}" placeholder="e.g. space or public">
                                    </div>
                                    ${isRw ? `
                                        <div class="col-md-4">
                                            <label class="form-label small fw-semibold mb-1">Read-Write Community</label>
                                            <input type="password" class="form-control form-control-sm" id="wizSnmpRw" value="${esc(state.snmpRwCommunity)}" placeholder="RW secret">
                                        </div>
                                    ` : ''}
                                ` : `
                                    <div class="col-md-4">
                                        <label class="form-label small fw-semibold mb-1">SNMPv3 Username</label>
                                        <input type="text" class="form-control form-control-sm" id="wizV3User" value="${esc(state.v3Username)}">
                                    </div>
                                    <div class="col-md-4">
                                        <label class="form-label small fw-semibold mb-1">Security Level</label>
                                        <select class="form-select form-select-sm" id="wizV3Sec">
                                            <option value="authPriv" ${state.v3SecLevel === 'authPriv' ? 'selected' : ''}>authPriv</option>
                                            <option value="authNoPriv" ${state.v3SecLevel === 'authNoPriv' ? 'selected' : ''}>authNoPriv</option>
                                            <option value="noAuthNoPriv" ${state.v3SecLevel === 'noAuthNoPriv' ? 'selected' : ''}>noAuthNoPriv</option>
                                        </select>
                                    </div>
                                    <div class="col-md-3">
                                        <label class="form-label small fw-semibold mb-1">Auth Algo</label>
                                        <select class="form-select form-select-sm" id="wizV3AuthProto">
                                            <option value="SHA256" ${state.v3AuthProto === 'SHA256' ? 'selected' : ''}>SHA256</option>
                                            <option value="SHA" ${state.v3AuthProto === 'SHA' ? 'selected' : ''}>SHA</option>
                                            <option value="MD5" ${state.v3AuthProto === 'MD5' ? 'selected' : ''}>MD5</option>
                                        </select>
                                    </div>
                                    <div class="col-md-3">
                                        <label class="form-label small fw-semibold mb-1">Auth Pass</label>
                                        <input type="password" class="form-control form-control-sm" id="wizV3AuthPass" value="${esc(state.v3AuthPassword)}">
                                    </div>
                                    <div class="col-md-3">
                                        <label class="form-label small fw-semibold mb-1">Priv Algo</label>
                                        <select class="form-select form-select-sm" id="wizV3PrivProto">
                                            <option value="AES128" ${state.v3PrivProto === 'AES128' ? 'selected' : ''}>AES128</option>
                                            <option value="AES" ${state.v3PrivProto === 'AES' ? 'selected' : ''}>AES</option>
                                            <option value="DES" ${state.v3PrivProto === 'DES' ? 'selected' : ''}>DES</option>
                                        </select>
                                    </div>
                                    <div class="col-md-3">
                                        <label class="form-label small fw-semibold mb-1">Priv Pass</label>
                                        <input type="password" class="form-control form-control-sm" id="wizV3PrivPass" value="${esc(state.v3PrivPassword)}">
                                    </div>
                                `}
                            </div>
                            ${isCli ? `
                                <div class="row g-2 mb-2">
                                    <div class="col-md-3">
                                        <label class="form-label small fw-semibold mb-1">SSH Port</label>
                                        <input type="number" class="form-control form-control-sm" id="wizSshPort" value="${esc(state.sshPort)}">
                                    </div>
                                    <div class="col-md-4">
                                        <label class="form-label small fw-semibold mb-1">SSH Username</label>
                                        <input type="text" class="form-control form-control-sm" id="wizSshUser" value="${esc(state.sshUsername)}" placeholder="admin">
                                    </div>
                                    <div class="col-md-5">
                                        <label class="form-label small fw-semibold mb-1">SSH Password</label>
                                        <input type="password" class="form-control form-control-sm" id="wizSshPass" value="${esc(state.sshPassword)}">
                                    </div>
                                </div>
                            ` : ''}
                            <div class="form-check form-switch small mb-2">
                                <input class="form-check-input" type="checkbox" id="wizSaveProfileChk" ${state.saveAsProfile ? 'checked' : ''}>
                                <label class="form-check-label" for="wizSaveProfileChk">Save these credentials as a reusable profile for future devices</label>
                            </div>
                            ${state.saveAsProfile ? `
                                <div class="mb-2">
                                    <input type="text" class="form-control form-control-sm" id="wizProfileName" value="${esc(state.profileName)}" placeholder="Profile name (e.g. Core POP SNMPv2c)">
                                </div>
                            ` : ''}
                        ` : ''}
                    ` : ''}

                    <details class="small mb-3">
                        <summary class="fw-semibold text-muted" style="cursor:pointer;">Optional: POP / Site &amp; Custom NAT Ports <button type="button" class="btn btn-link btn-sm p-0 ms-1 text-muted" data-orbi-help="ports_firewall" title="View Firewall &amp; Port Reference"><i class="bi bi-question-circle"></i></button></summary>
                        <div class="row g-2 pt-2">
                            <div class="col-md-4">
                                <label class="form-label small mb-1">Site / POP</label>
                                <input type="text" class="form-control form-control-sm" id="wizSiteInput" value="${esc(state.site)}" placeholder="e.g. Main POP">
                            </div>
                            <div class="col-md-4">
                                <label class="form-label small mb-1">SNMP UDP Port</label>
                                <input type="number" class="form-control form-control-sm" id="wizSnmpPort" value="${esc(state.snmpPort)}">
                            </div>
                            <div class="col-md-4">
                                <label class="form-label small mb-1">Web GUI / NAT Port</label>
                                <input type="number" class="form-control form-control-sm" id="wizMgmtPort" value="${esc(state.managementPort)}" placeholder="Default">
                            </div>
                            ${isOlt ? `
                                <div class="col-md-6">
                                    <label class="form-label small mb-1">OLT Technology</label>
                                    <select class="form-select form-select-sm" id="wizOltArch">
                                        <option value="gpon_olt" ${state.oltArch === 'gpon_olt' ? 'selected' : ''}>GPON (ITU-T G.984)</option>
                                        <option value="epon_olt" ${state.oltArch === 'epon_olt' ? 'selected' : ''}>EPON (IEEE 802.3ah)</option>
                                    </select>
                                </div>
                            ` : ''}
                            <div class="col-md-${isOlt ? '6' : '12'}">
                                <label class="form-label small mb-1">Physical Location</label>
                                <input type="text" class="form-control form-control-sm" id="wizLocationInput" value="${esc(state.location)}" placeholder="Rack / Address">
                            </div>
                        </div>
                    </details>

                    <div class="d-flex flex-wrap gap-2 align-items-center">
                        <button type="button" class="btn btn-outline-primary btn-sm fw-semibold" id="wizRunProbeBtn">
                            <i class="bi bi-activity me-1"></i>Test Connection &amp; Auto-Detect
                        </button>
                        <small class="text-muted">Recommended before saving so any ACL/community typo is caught immediately.</small>
                    </div>
                    <div id="wizProbeOutput">${renderProbeResultBox()}</div>
                </div>
                <div class="col-lg-5">${renderVendorGuideSidebar()}</div>
            </div>`;

        document.getElementById('wizProfileSelect')?.addEventListener('change', (e) => {
            syncStep4InputsFromDom();
            state.credentialProfileId = e.target.value;
            state.overrideProfile = false;
            renderStep4(bodyEl, footEl);
        });
        document.getElementById('wizOverrideProfBtn')?.addEventListener('click', () => {
            state.overrideProfile = true;
            state.credentialProfileId = '';
            renderStep4(bodyEl, footEl);
        });
        document.getElementById('wizSnmpVer')?.addEventListener('change', () => {
            syncStep4InputsFromDom();
            renderStep4(bodyEl, footEl);
        });
        document.getElementById('wizSaveProfileChk')?.addEventListener('change', () => {
            syncStep4InputsFromDom();
            renderStep4(bodyEl, footEl);
        });
        document.getElementById('wizCopyCliBtn')?.addEventListener('click', function () {
            const txt = document.getElementById('wizCliSnippet')?.textContent || '';
            navigator.clipboard?.writeText(txt);
            const prev = this.innerHTML;
            this.innerHTML = '<i class="bi bi-check2 me-1"></i>Copied';
            setTimeout(() => { this.innerHTML = prev; }, 1400);
        });

        document.getElementById('wizRunProbeBtn')?.addEventListener('click', async function () {
            syncStep4InputsFromDom();
            showError('');
            if (!state.ipAddress) {
                showError('Enter the Management IP Address first to test connectivity.');
                return;
            }
            const btn = this;
            const prev = btn.innerHTML;
            btn.disabled = true;
            btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Testing Live...';
            try {
                const payload = buildWizardPayload();
                payload.selected_vendor = state.vendor;
                payload.selected_device_type = state.deviceType;
                const res = await apiJson('/api/network/preflight-probe', { method: 'POST', body: JSON.stringify(payload) });
                state.probeResult = res;
                if (res.detected && res.detected.sys_name && !state.deviceName) {
                    state.deviceName = res.detected.sys_name;
                    const nEl = document.getElementById('wizNameInput');
                    if (nEl) nEl.value = state.deviceName;
                }
                if (state.deviceType === 'auto' && res.detected && res.detected.device_type) {
                    state.deviceType = res.detected.device_type;
                    if (res.detected.vendor) state.vendor = res.detected.vendor;
                }
                renderStep4(bodyEl, footEl);
            } catch (err) {
                showError(err.message);
                btn.disabled = false;
                btn.innerHTML = prev;
            }
        });

        document.getElementById('wizApplyDetectedBtn')?.addEventListener('click', () => {
            const m = state.probeResult && state.probeResult.auto_detected_mismatch;
            if (!m) return;
            if (m.detected_vendor) state.vendor = m.detected_vendor;
            if (m.detected_device_type) state.deviceType = m.detected_device_type;
            if (m.detected_category === 'olt') state.oltArch = m.detected_device_type || 'gpon_olt';
            state.probeResult.auto_detected_mismatch = null;
            renderStep4(bodyEl, footEl);
        });

        footEl.innerHTML = `
            <button type="button" class="btn btn-outline-secondary btn-sm" id="wizBack4"><i class="bi bi-arrow-left me-1"></i>Back</button>
            <button type="button" class="btn btn-primary btn-sm px-3" id="wizNext4">Next: Review &amp; Save <i class="bi bi-arrow-right ms-1"></i></button>`;
        document.getElementById('wizBack4')?.addEventListener('click', () => {
            syncStep4InputsFromDom();
            state.step = 3;
            renderCurrentStep();
        });
        document.getElementById('wizNext4')?.addEventListener('click', () => {
            syncStep4InputsFromDom();
            showError('');
            if (!state.ipAddress) {
                showError('Management IP Address is required.');
                return;
            }
            if (state.saveAsProfile && !state.profileName) {
                showError('Enter a Profile Name or uncheck "Save these credentials as a reusable profile".');
                return;
            }
            state.step = 5;
            renderCurrentStep();
        });
    }

    function buildWizardPayload() {
        const effType = state.deviceType === 'gpon_olt' ? state.oltArch : (state.deviceType === 'auto' ? 'olt' : state.deviceType);
        return {
            name: state.deviceName || '',
            ip_address: state.ipAddress,
            device_type: effType,
            vendor: state.vendor === 'Auto-Detect' ? 'Generic' : state.vendor,
            monitoring_mode: state.monitoringMode,
            credential_profile_id: (!state.overrideProfile && state.credentialProfileId) ? Number(state.credentialProfileId) : null,
            snmp_version: state.snmpVersion,
            snmp_port: state.snmpPort || 161,
            management_port: state.managementPort ? Number(state.managementPort) : null,
            snmp_community: state.snmpCommunity,
            snmp_rw_community: state.snmpRwCommunity,
            v3_username: state.v3Username,
            v3_sec_level: state.v3SecLevel,
            v3_auth_proto: state.v3AuthProto,
            v3_auth_password: state.v3AuthPassword,
            v3_priv_proto: state.v3PrivProto,
            v3_priv_password: state.v3PrivPassword,
            ssh_port: state.sshPort || 22,
            ssh_username: state.sshUsername,
            ssh_password: state.sshPassword,
            save_as_profile: state.saveAsProfile,
            profile_name: state.profileName,
            site: state.site,
            location: state.location
        };
    }

    function renderStep5(bodyEl, footEl) {
        if (state.saveResult) {
            const dev = state.saveResult.device || {};
            const pUrl = state.saveResult.portal_url || '/portals/network/olt-details.html';
            bodyEl.innerHTML = `
                <div class="text-center py-3">
                    <div class="orbi-wiz-icon mx-auto mb-2" style="width:52px;height:52px;font-size:1.5rem;background:rgba(16,185,129,0.14);color:#059669;">
                        <i class="bi bi-check-circle-fill"></i>
                    </div>
                    <h5 class="fw-bold mb-1">${esc(dev.name || 'Device')} Added Successfully</h5>
                    <p class="small text-muted mb-3">Status: <strong>${esc(dev.status || 'UNKNOWN')}</strong> &bull; Vendor: <strong>${esc(dev.vendor || state.vendor)}</strong> (${esc((state.saveResult.support_status && state.saveResult.support_status.support_label) || 'Ready')})</p>
                    <div class="orbi-wiz-guide-box text-start mx-auto" style="max-width:620px;">
                        <h6 class="fw-bold small mb-2">What happens automatically next:</h6>
                        <ul class="small mb-0 ps-3">
                            <li><strong>15 seconds:</strong> Background ICMP availability &amp; latency check starts.</li>
                            <li><strong>30-60 seconds:</strong> First SNMP health, interfaces, and optical/ONU metrics populate graphs.</li>
                            ${dev.device_category === 'olt' ? '<li><strong>OLT Walk Onboarding:</strong> If SNMP is reachable, OrbiNMS automatically sends one sanitized SNMP walk to Orbi Command Center.</li>' : ''}
                        </ul>
                    </div>
                </div>`;
            footEl.innerHTML = `
                <button type="button" class="btn btn-outline-secondary btn-sm" id="wizAddAnotherBtn">Add Another Device</button>
                <a href="${esc(pUrl)}" class="btn btn-primary btn-sm px-3" id="wizGoPageBtn">Open Device Page <i class="bi bi-box-arrow-up-right ms-1"></i></a>`;
            document.getElementById('wizAddAnotherBtn')?.addEventListener('click', () => {
                open({ preselectCategory: state.deviceType });
            });
            document.getElementById('wizGoPageBtn')?.addEventListener('click', (e) => {
                if (window.location.pathname.toLowerCase().endsWith(pUrl.toLowerCase())) {
                    e.preventDefault();
                    bootstrap.Modal.getInstance(document.getElementById('orbiGuidedDeviceModal'))?.hide();
                    window.location.reload();
                }
            });
            return;
        }

        const modeObj = MONITORING_MODES.find(m => m.id === state.monitoringMode) || MONITORING_MODES[1];
        const catObj = getCategoryMeta(state.deviceType);
        const selProf = (state.credentialProfiles || []).find(p => String(p.id) === String(state.credentialProfileId));

        bodyEl.innerHTML = `
            <h6 class="fw-bold mb-2">Step 5: Confirm &amp; Start Monitoring</h6>
            <div class="orbi-wiz-guide-box mb-3">
                <div class="row g-2 small">
                    <div class="col-md-6"><strong>Device Category:</strong> ${esc(catObj.title)}</div>
                    <div class="col-md-6"><strong>Vendor:</strong> ${esc(state.vendor)}</div>
                    <div class="col-md-6"><strong>Management IP:</strong> <code>${esc(state.ipAddress)}</code></div>
                    <div class="col-md-6"><strong>Device Name:</strong> ${esc(state.deviceName || '(Auto-generated)')}</div>
                    <div class="col-md-6"><strong>Monitoring Mode:</strong> ${esc(modeObj.title)}</div>
                    <div class="col-md-6"><strong>Credentials:</strong> ${selProf && !state.overrideProfile ? `Saved Profile (${esc(selProf.name)})` : (state.monitoringMode === 'icmp_only' ? 'None (Ping Only)' : `Manual (${esc(state.snmpVersion.toUpperCase())})`)}</div>
                    ${state.saveAsProfile ? `<div class="col-12 text-success"><i class="bi bi-safe me-1"></i>Will also save new reusable profile: <strong>${esc(state.profileName)}</strong></div>` : ''}
                </div>
            </div>
            ${renderProbeResultBox() || '<div class="alert alert-info py-2 small mb-0"><i class="bi bi-info-circle me-1"></i>Tip: If you did not run Preflight Test in Step 4, OrbiNMS will run an initial connectivity probe while saving.</div>'}`;

        footEl.innerHTML = `
            <button type="button" class="btn btn-outline-secondary btn-sm" id="wizBack5"><i class="bi bi-arrow-left me-1"></i>Back</button>
            <button type="button" class="btn btn-success btn-sm px-4 fw-semibold" id="wizSaveBtn"><i class="bi bi-check2-circle me-1"></i>Save &amp; Start Monitoring</button>`;
        document.getElementById('wizBack5')?.addEventListener('click', () => { state.step = 4; renderCurrentStep(); });
        document.getElementById('wizSaveBtn')?.addEventListener('click', async function () {
            showError('');
            const btn = this;
            const prev = btn.innerHTML;
            btn.disabled = true;
            btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Saving &amp; Connecting...';
            try {
                const res = await apiJson('/api/network/guided-devices', {
                    method: 'POST',
                    body: JSON.stringify(buildWizardPayload())
                });
                state.saveResult = res;
                renderStep5(bodyEl, footEl);
                try {
                    window.dispatchEvent(new CustomEvent('orbi:guided-device-created', { detail: res }));
                } catch (_) { }
            } catch (err) {
                showError(err.message);
                btn.disabled = false;
                btn.innerHTML = prev;
            }
        });
    }

    function renderCurrentStep() {
        showError('');
        renderStepBar();
        const bodyEl = document.getElementById('orbiWizBody');
        const footEl = document.getElementById('orbiWizFooter');
        if (!bodyEl || !footEl) return;
        if (state.step === 1) renderStep1(bodyEl, footEl);
        else if (state.step === 2) renderStep2(bodyEl, footEl);
        else if (state.step === 3) renderStep3(bodyEl, footEl);
        else if (state.step === 4) renderStep4(bodyEl, footEl);
        else renderStep5(bodyEl, footEl);
    }

    async function loadMeta() {
        try {
            const [vRes, cRes] = await Promise.all([
                apiJson('/api/network/vendors/profiles'),
                apiJson('/api/network/credential-profiles')
            ]);
            state.vendorProfiles = (vRes && vRes.profiles) || [];
            state.credentialProfiles = (cRes && cRes.profiles) || [];
        } catch (_) { }
    }

    async function open(opts) {
        ensureModal();
        const options = opts || {};
        state.step = options.startStep || 1;
        state.deviceType = options.preselectCategory || detectPageDefaultType();
        state.vendorQuery = '';
        state.monitoringMode = 'snmp_ro';
        state.ipAddress = '';
        state.deviceName = '';
        state.site = '';
        state.location = '';
        state.snmpPort = 161;
        state.managementPort = '';
        state.snmpVersion = 'v2c';
        state.snmpCommunity = 'public';
        state.snmpRwCommunity = '';
        state.credentialProfileId = '';
        state.overrideProfile = false;
        state.saveAsProfile = false;
        state.profileName = '';
        state.probeResult = null;
        state.saveResult = null;
        state.onManualFallback = typeof options.onManualFallback === 'function' ? options.onManualFallback : null;
        state.manualLabel = options.manualLabel || 'Quick Manual Form';

        if (state.deviceType === 'mikrotik_ccr') state.vendor = 'MikroTik';
        else if (state.deviceType === 'gpon_olt') { state.vendor = 'SyROtech'; state.oltArch = 'gpon_olt'; }
        else state.vendor = 'Generic';

        renderCurrentStep();
        const modalEl = document.getElementById('orbiGuidedDeviceModal');
        if (modalEl) {
            if (typeof global.bootstrap !== 'undefined' && global.bootstrap.Modal) {
                global.bootstrap.Modal.getOrCreateInstance(modalEl).show();
            } else {
                modalEl.style.display = 'block';
                modalEl.classList.add('show');
                modalEl.removeAttribute('aria-hidden');
            }
        }
        await loadMeta();
        if (state.step === 2 || state.step === 4) {
            renderCurrentStep();
        }
    }

    async function openVaultManager() {
        ensureModal();
        if (!document.getElementById('orbiVaultManagerModal')) {
            const w = document.createElement('div');
            w.innerHTML = `
                <div class="modal fade" id="orbiVaultManagerModal" tabindex="-1" aria-hidden="true" style="z-index:1092;">
                    <div class="modal-dialog modal-lg modal-dialog-centered modal-dialog-scrollable">
                        <div class="modal-content">
                            <div class="modal-header">
                                <div class="d-flex align-items-center gap-2">
                                    <span class="orbi-wiz-icon"><i class="bi bi-safe"></i></span>
                                    <div>
                                        <h6 class="modal-title fw-bold mb-0">Credential Vault Profiles</h6>
                                        <small class="text-muted">Save encrypted SNMP &amp; SSH credentials once, reuse across all devices.</small>
                                    </div>
                                </div>
                                <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
                            </div>
                            <div class="modal-body">
                                <div class="alert alert-danger d-none py-2 small mb-2" id="vaultErrBox"></div>
                                <form id="vaultCreateForm" class="p-3 rounded-3 border bg-body-tertiary mb-3">
                                    <div class="fw-semibold small mb-2">New Credential Profile</div>
                                    <div class="row g-2 mb-2">
                                        <div class="col-md-4"><input type="text" class="form-control form-control-sm" id="vmName" required placeholder="Profile name (e.g. Core POP v2c)"></div>
                                        <div class="col-md-3">
                                            <select class="form-select form-select-sm" id="vmVer">
                                                <option value="v2c">SNMPv2c</option>
                                                <option value="v1">SNMPv1</option>
                                                <option value="v3">SNMPv3</option>
                                            </select>
                                        </div>
                                        <div class="col-md-3"><input type="text" class="form-control form-control-sm" id="vmRo" placeholder="RO Community (public)"></div>
                                        <div class="col-md-2"><input type="password" class="form-control form-control-sm" id="vmRw" placeholder="RW (opt)"></div>
                                    </div>
                                    <div class="d-flex justify-content-between align-items-center">
                                        <span class="text-muted" style="font-size:0.72rem;">Secrets are encrypted at rest and never returned in plaintext.</span>
                                        <button type="submit" class="btn btn-primary btn-sm px-3"><i class="bi bi-plus-lg me-1"></i>Save Profile</button>
                                    </div>
                                </form>
                                <div id="vaultListWrap" class="small text-muted">Loading saved profiles...</div>
                            </div>
                        </div>
                    </div>
                </div>`;
            document.body.appendChild(w.firstElementChild);
            document.getElementById('vaultCreateForm')?.addEventListener('submit', async (e) => {
                e.preventDefault();
                const errEl = document.getElementById('vaultErrBox');
                if (errEl) errEl.classList.add('d-none');
                try {
                    await apiJson('/api/network/credential-profiles', {
                        method: 'POST',
                        body: JSON.stringify({
                            name: document.getElementById('vmName').value.trim(),
                            snmp_version: document.getElementById('vmVer').value,
                            community: document.getElementById('vmRo').value.trim() || 'public',
                            rw_community: document.getElementById('vmRw').value.trim() || ''
                        })
                    });
                    e.target.reset();
                    await refreshVaultList();
                    try { window.dispatchEvent(new CustomEvent('orbi:guided-device-created')); } catch (_) { }
                } catch (err) {
                    if (errEl) { errEl.textContent = err.message; errEl.classList.remove('d-none'); }
                }
            });
        }
        async function refreshVaultList() {
            const box = document.getElementById('vaultListWrap');
            if (!box) return;
            try {
                const res = await apiJson('/api/network/credential-profiles');
                const items = (res && res.profiles) || [];
                state.credentialProfiles = items;
                box.innerHTML = items.length ? `
                    <div class="list-group list-group-flush border rounded-3">
                        ${items.map(p => `
                            <div class="list-group-item d-flex justify-content-between align-items-center py-2">
                                <div>
                                    <div class="fw-semibold">${esc(p.name)}</div>
                                    <div class="text-muted" style="font-size:0.73rem;">${esc((p.snmp_version || 'v2c').toUpperCase())}${p.has_rw_community ? ' &bull; RW Stored' : ''}${p.has_ssh_password ? ' &bull; SSH Stored' : ''}</div>
                                </div>
                                <button type="button" class="btn btn-outline-danger btn-sm py-0 px-2" data-vault-del="${esc(p.id)}" title="Delete profile"><i class="bi bi-trash"></i></button>
                            </div>
                        `).join('')}
                    </div>` : '<div class="p-3 text-center border rounded-3 text-muted">No profiles saved yet. Create one above.</div>';
                box.querySelectorAll('[data-vault-del]').forEach(b => {
                    b.addEventListener('click', async () => {
                        await apiJson(`/api/network/credential-profiles/${b.getAttribute('data-vault-del')}`, { method: 'DELETE' });
                        await refreshVaultList();
                        try { window.dispatchEvent(new CustomEvent('orbi:guided-device-created')); } catch (_) { }
                    });
                });
            } catch (err) {
                box.innerHTML = `<div class="text-danger">${esc(err.message)}</div>`;
            }
        }
        const mEl = document.getElementById('orbiVaultManagerModal');
        if (mEl && typeof global.bootstrap !== 'undefined' && global.bootstrap.Modal) {
            global.bootstrap.Modal.getOrCreateInstance(mEl).show();
        }
        await refreshVaultList();
    }

    global.GuidedDeviceWizard = { open, openVaultManager, state };
})(window);
