/**
 * OrbiNMS Settings & Ops Unified Hub Orchestrator
 * Manages 5-group / 11-section left rail, hash routing, per-section RBAC,
 * segmented sub-panes, and lazy module initialization.
 */
(function (global) {
    const SECTIONS = [
        { id: 'alerts', group: 'Alerts & Messaging', label: 'Alert Rules & Logs', icon: 'bi-bell', perm: 'network:notifications:read' },
        { id: 'channels', group: 'Alerts & Messaging', label: 'Channels & Gateways', icon: 'bi-send', perm: 'admin:settings:read' },
        { id: 'thresholds', group: 'Operations', label: 'Thresholds & Maint.', icon: 'bi-sliders2', perm: 'network:read' },
        { id: 'vendors', group: 'Operations', label: 'Vendors & ZTP', icon: 'bi-cpu', perm: 'network:read' },
        { id: 'backups-logs', group: 'Operations', label: 'Backups & Logs', icon: 'bi-terminal', perm: 'network:read' },
        { id: 'tools', group: 'Operations', label: 'Ops Tools', icon: 'bi-tools', perm: 'network:read' },
        { id: 'mobile', group: 'Mobile App', label: 'Pairing & APK', icon: 'bi-phone', perm: 'network:read' },
        { id: 'team', group: 'Access & Security', label: 'Team & Roles', icon: 'bi-people', perm: 'admin:settings:read' },
        { id: 'integrations', group: 'Access & Security', label: 'Integrations & API', icon: 'bi-plug', perm: 'admin:settings:read' },
        { id: 'audit', group: 'Access & Security', label: 'Audit Logs', icon: 'bi-journal-check', perm: 'admin:settings:read' },
        { id: 'system', group: 'System', label: 'General & Health', icon: 'bi-gear', perm: 'admin:settings:read' }
    ];

    const ALIAS_MAP = {
        alerting: { section: 'channels' },
        gateways: { section: 'channels' },
        notifications: { section: 'alerts', sub: 'rules' },
        'delivery-logs': { section: 'alerts', sub: 'logs' },
        logs: { section: 'alerts', sub: 'logs' },
        maint: { section: 'thresholds', sub: 'maint' },
        maintenance: { section: 'thresholds', sub: 'maint' },
        ztp: { section: 'vendors', sub: 'ztp' },
        workbench: { section: 'vendors', sub: 'vendors' },
        configs: { section: 'backups-logs', sub: 'configs' },
        telemetry: { section: 'backups-logs', sub: 'telemetry' },
        traps: { section: 'backups-logs', sub: 'telemetry' },
        syslog: { section: 'backups-logs', sub: 'telemetry' },
        mib: { section: 'tools', sub: 'mib' },
        ecosystem: { section: 'tools', sub: 'probes' },
        probes: { section: 'tools', sub: 'probes' },
        sla: { section: 'tools', sub: 'sla' },
        'mobile-app': { section: 'mobile' },
        users: { section: 'team', sub: 'users' },
        operators: { section: 'team', sub: 'users' },
        roles: { section: 'team', sub: 'roles' },
        rbac: { section: 'team', sub: 'roles' },
        sso: { section: 'integrations', sub: 'sso' },
        itsm: { section: 'integrations', sub: 'itsm' },
        apikeys: { section: 'integrations', sub: 'itsm' },
        colors: { section: 'system', sub: 'brand' },
        brand: { section: 'system', sub: 'brand' },
        pollers: { section: 'system', sub: 'pollers' },
        backups: { section: 'system', sub: 'backups' },
        'db-backups': { section: 'system', sub: 'backups' },
        general: { section: 'system', sub: 'general' }
    };

    const Hub = {
        activeSection: null,
        initedFlags: {
            notif: false,
            workbench: false,
            mobile: false,
            settings: false,
            mib: false,
            fleet: false
        },

        isAdminUser() {
            try {
                const u = global.auth && global.auth.getCurrentUser ? global.auth.getCurrentUser() : null;
                if (!u) return false;
                const role = String(u.role || '').toLowerCase();
                return ['admin', 'superadmin', 'superuser', 'owner', 'manager'].includes(role) || Boolean(u.is_superuser);
            } catch (_) {
                return false;
            }
        },

        canView(sec) {
            if (this.isAdminUser()) return true;
            if (!sec.perm || sec.perm === 'network:read') {
                return !global.auth || !global.auth.hasPermission || global.auth.hasPermission('network:read');
            }
            if (global.auth && typeof global.auth.hasPermission === 'function') {
                return Boolean(global.auth.hasPermission(sec.perm));
            }
            return sec.perm !== 'admin:settings:read';
        },

        allowedSections() {
            return SECTIONS.filter(s => this.canView(s));
        },

        init() {
            if (global.auth && typeof global.auth.protectPage === 'function') {
                global.auth.protectPage(['network', 'admin']);
            }
            this.buildNav();
            this.bindEvents();
            const initial = this.parseTarget();
            this.activate(initial.section, initial.sub, false);
        },

        parseTarget() {
            const rawHash = (window.location.hash || '').replace(/^#/, '').trim().toLowerCase();
            const qs = new URLSearchParams(window.location.search || '');
            const qTab = (qs.get('tab') || '').trim().toLowerCase();
            const key = rawHash || qTab;
            if (key) {
                const [base, subPart] = key.split(':');
                if (SECTIONS.some(s => s.id === base)) {
                    return { section: base, sub: subPart || qs.get('sub') || '' };
                }
                if (ALIAS_MAP[base]) {
                    return { section: ALIAS_MAP[base].section, sub: subPart || ALIAS_MAP[base].sub || '' };
                }
            }
            const allowed = this.allowedSections();
            return { section: (allowed[0] && allowed[0].id) || 'mobile', sub: '' };
        },

        buildNav() {
            const navEl = document.getElementById('orbiHubNavList');
            const selEl = document.getElementById('orbiHubMobileSelect');
            const allowed = this.allowedSections();
            if (!navEl) return;

            const groups = [];
            const gMap = {};
            allowed.forEach(sec => {
                if (!gMap[sec.group]) {
                    gMap[sec.group] = { name: sec.group, items: [] };
                    groups.push(gMap[sec.group]);
                }
                gMap[sec.group].items.push(sec);
            });

            navEl.innerHTML = groups.map(g => `
                <div class="orbi-hub-group" data-hub-group="${g.name}">
                    <div class="orbi-hub-group-label">${g.name}</div>
                    ${g.items.map(s => `
                        <button type="button" class="orbi-hub-link" data-hub-section="${s.id}" data-hub-label="${s.label.toLowerCase()} ${g.name.toLowerCase()}">
                            <i class="bi ${s.icon}"></i>
                            <span>${s.label}</span>
                        </button>
                    `).join('')}
                </div>
            `).join('');

            if (selEl) {
                selEl.innerHTML = groups.map(g => `
                    <optgroup label="${g.name}">
                        ${g.items.map(s => `<option value="${s.id}">${s.label}</option>`).join('')}
                    </optgroup>
                `).join('');
            }
        },

        bindEvents() {
            const navEl = document.getElementById('orbiHubNavList');
            if (navEl) {
                navEl.addEventListener('click', (e) => {
                    const btn = e.target.closest('[data-hub-section]');
                    if (!btn) return;
                    this.activate(btn.getAttribute('data-hub-section'), '', true);
                });
            }

            const selEl = document.getElementById('orbiHubMobileSelect');
            if (selEl) {
                selEl.addEventListener('change', () => {
                    this.activate(selEl.value, '', true);
                });
            }

            const filterInput = document.getElementById('orbiHubFilter');
            if (filterInput) {
                filterInput.addEventListener('input', () => {
                    const q = filterInput.value.trim().toLowerCase();
                    document.querySelectorAll('.orbi-hub-group').forEach(g => {
                        let any = false;
                        g.querySelectorAll('[data-hub-section]').forEach(btn => {
                            const match = !q || (btn.getAttribute('data-hub-label') || '').includes(q);
                            btn.style.display = match ? '' : 'none';
                            if (match) any = true;
                        });
                        g.style.display = any ? '' : 'none';
                    });
                });
            }

            document.addEventListener('click', (e) => {
                const pill = e.target.closest('[data-hub-pill]');
                if (!pill) return;
                const parent = pill.closest('.orbi-hub-section');
                if (!parent) return;
                const secId = parent.getAttribute('data-section-pane');
                const subId = pill.getAttribute('data-hub-pill');
                this.activateSub(secId, subId);
            });

            window.addEventListener('hashchange', () => {
                const t = this.parseTarget();
                this.activate(t.section, t.sub, false);
            });
        },

        activate(sectionId, subId, updateHash) {
            const allowed = this.allowedSections();
            let target = allowed.find(s => s.id === sectionId);
            if (!target) target = allowed[0];
            if (!target) return;

            this.activeSection = target.id;
            document.querySelectorAll('[data-section-pane]').forEach(p => {
                p.classList.toggle('is-active', p.getAttribute('data-section-pane') === target.id);
            });
            document.querySelectorAll('[data-hub-section]').forEach(b => {
                b.classList.toggle('is-active', b.getAttribute('data-hub-section') === target.id);
            });
            const selEl = document.getElementById('orbiHubMobileSelect');
            if (selEl) selEl.value = target.id;

            const headTitle = document.getElementById('orbiHubPageTitle');
            if (headTitle) headTitle.textContent = `Settings & Ops / ${target.label}`;

            if (updateHash) {
                const nextHash = subId ? `#${target.id}:${subId}` : `#${target.id}`;
                if (window.location.hash !== nextHash) {
                    history.replaceState(null, '', nextHash);
                }
            }

            this.ensureModuleLoaded(target.id);
            if (subId) {
                this.activateSub(target.id, subId);
            } else {
                const activePill = document.querySelector(`[data-section-pane="${target.id}"] [data-hub-pill].is-active`);
                if (activePill) this.onSubActivated(target.id, activePill.getAttribute('data-hub-pill'));
            }
        },

        activateSub(sectionId, subId) {
            const pane = document.querySelector(`[data-section-pane="${sectionId}"]`);
            if (!pane) return;
            pane.querySelectorAll('[data-hub-pill]').forEach(b => {
                b.classList.toggle('is-active', b.getAttribute('data-hub-pill') === subId);
            });
            pane.querySelectorAll('[data-hub-subpane]').forEach(sp => {
                sp.classList.toggle('is-active', sp.getAttribute('data-hub-subpane') === subId);
            });
            this.onSubActivated(sectionId, subId);
        },

        onSubActivated(sectionId, subId) {
            if (sectionId === 'alerts' && subId === 'logs') {
                if (global.NotificationPolicyManager && typeof global.NotificationPolicyManager.loadLogs === 'function') {
                    global.NotificationPolicyManager.loadLogs();
                }
            }
            if (sectionId === 'tools' && subId === 'mib') {
                if (!this.initedFlags.mib && global.OrbiWorkbench && typeof global.OrbiWorkbench.initMibExplorer === 'function') {
                    this.initedFlags.mib = true;
                    global.OrbiWorkbench.initMibExplorer();
                }
            }
            if (sectionId === 'tools' && subId === 'probes') {
                if (!this.initedFlags.fleet && global.OrbiFleetPanel && typeof global.OrbiFleetPanel.loadSummary === 'function') {
                    this.initedFlags.fleet = true;
                    global.OrbiFleetPanel.loadSummary();
                }
            }
            if (sectionId === 'team' && subId === 'users' && global.AdminConsole) global.AdminConsole.loadUsers();
            if (sectionId === 'team' && subId === 'roles' && global.AdminConsole) global.AdminConsole.loadRoles();
            if (sectionId === 'integrations' && subId === 'sso' && global.AdminConsole) global.AdminConsole.loadSsoLogs();
            if (sectionId === 'system' && subId === 'backups' && global.AdminConsole) global.AdminConsole.loadBackups();
            if (sectionId === 'system' && subId === 'pollers' && global.OrbiWorkbench) global.OrbiWorkbench.loadPollers();
        },

        ensureModuleLoaded(sectionId) {
            if (sectionId === 'alerts') {
                if (!this.initedFlags.notif && global.NotificationPolicyManager && typeof global.NotificationPolicyManager.init === 'function') {
                    this.initedFlags.notif = true;
                    global.NotificationPolicyManager.init({
                        portal: 'network',
                        portalName: 'Network NOC',
                        category: 'NETWORK',
                        allowAllCategories: false,
                        themeBtnClass: 'btn-primary',
                        pageFilters: [
                            { key: 'NET_OLT_DOWN', label: 'OLT Outages', icon: 'bi-exclamation-octagon' },
                            { key: 'NET_OLT_RECOVERED', label: 'OLT Restored', icon: 'bi-check2-circle' },
                            { key: 'NET_SWITCH_DOWN', label: 'Switch Outages', icon: 'bi-hdd-stack' },
                            { key: 'NET_SWITCH_RECOVERED', label: 'Switch Restored', icon: 'bi-hdd' }
                        ],
                        defaultPages: [
                            { path: 'network/olt-details', label: 'OLT Chassis Fleet (olt-details.html)' },
                            { path: 'network/switches', label: 'Distribution Switches (switches.html)' },
                            { path: 'network/ip-management', label: 'IPAM & Subnets (ip-management.html)' },
                            { path: 'network/downtime', label: 'Downtime & Incident Logs (downtime.html)' },
                            { path: 'network/alerts', label: 'Active Alerts (alerts.html)' }
                        ]
                    });
                }
            }

            if (['thresholds', 'vendors', 'backups-logs', 'tools', 'integrations', 'system'].includes(sectionId)) {
                if (!this.initedFlags.workbench && global.OrbiWorkbench && typeof global.OrbiWorkbench.init === 'function') {
                    this.initedFlags.workbench = true;
                    global.OrbiWorkbench.init();
                }
            }

            if (sectionId === 'mobile') {
                if (!this.initedFlags.mobile && global.OrbiMobileAppHub && typeof global.OrbiMobileAppHub.init === 'function') {
                    this.initedFlags.mobile = true;
                    global.OrbiMobileAppHub.init();
                }
            }

            if (['channels', 'thresholds', 'team', 'integrations', 'audit', 'system'].includes(sectionId)) {
                if (!this.initedFlags.settings && global.AdminConsole && typeof global.AdminConsole.init === 'function') {
                    this.initedFlags.settings = true;
                    global.AdminConsole.init();
                }
                if (sectionId === 'audit' && global.AdminConsole) global.AdminConsole.loadAuditLogs();
                if (sectionId === 'team' && global.AdminConsole) { global.AdminConsole.loadUsers(); global.AdminConsole.loadRoles(); }
                if (sectionId === 'integrations' && global.AdminConsole) global.AdminConsole.loadSsoLogs();
                if (sectionId === 'system' && global.AdminConsole) global.AdminConsole.loadBackups();
            }
        },

        refreshCurrent() {
            const sec = this.activeSection;
            if (sec === 'alerts' && global.NotificationPolicyManager) {
                if (typeof global.NotificationPolicyManager.loadRules === 'function') global.NotificationPolicyManager.loadRules();
                if (typeof global.NotificationPolicyManager.loadLogs === 'function') global.NotificationPolicyManager.loadLogs();
                return;
            }
            if (sec === 'mobile' && global.OrbiMobileAppHub) {
                global.OrbiMobileAppHub.loadPairedDevices();
                return;
            }
            if (['vendors', 'backups-logs', 'tools'].includes(sec) && global.OrbiWorkbench) {
                global.OrbiWorkbench.init();
                return;
            }
            if (global.AdminConsole) {
                if (sec === 'audit') return global.AdminConsole.loadAuditLogs();
                if (sec === 'team') { global.AdminConsole.loadUsers(); return global.AdminConsole.loadRoles(); }
                if (sec === 'integrations') return global.AdminConsole.loadSsoLogs();
                if (sec === 'system') return global.AdminConsole.loadBackups();
                return global.AdminConsole.loadSettings();
            }
        }
    };

    global.OrbiSettingsHub = Hub;
    document.addEventListener('DOMContentLoaded', () => Hub.init());
})(typeof window !== 'undefined' ? window : globalThis);
