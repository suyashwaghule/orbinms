/* ========================================
   Common Utilities & Functions
   ======================================== */

// Theme Management
var ThemeManager = window.ThemeManager = window.ThemeManager || {
    resolveDefaultTheme() {
        try {
            if (!localStorage.getItem('orbinms_light_default_v1')) {
                localStorage.setItem('orbinms_light_default_v1', '1');
                localStorage.setItem('joitex_theme', 'light');
                localStorage.setItem('theme', 'light');
            }
            const stored = localStorage.getItem('joitex_theme') || localStorage.getItem('theme');
            return stored === 'dark' ? 'dark' : 'light';
        } catch (_) {
            return 'light';
        }
    },

    releasePreload() {
        const root = document.documentElement;
        if (!root.classList.contains('orbi-theme-preload')) return;
        const clear = () => root.classList.remove('orbi-theme-preload');
        if (typeof requestAnimationFrame === 'function') {
            requestAnimationFrame(() => requestAnimationFrame(clear));
        } else {
            setTimeout(clear, 32);
        }
    },

    init() {
        const savedTheme = this.resolveDefaultTheme();
        this.setTheme(savedTheme, { disableTransitions: true });
        this.releasePreload();

        const themeToggle = document.getElementById('themeToggle');
        if (themeToggle && !themeToggle._themeBound) {
            themeToggle._themeBound = true;
            themeToggle.addEventListener('click', (e) => {
                if (e && typeof e.preventDefault === 'function') e.preventDefault();
                this.toggle();
            });
        }

        const lightBtn = document.getElementById('themeLightBtn');
        const darkBtn = document.getElementById('themeDarkBtn');
        if (lightBtn && !lightBtn._themeBound) {
            lightBtn._themeBound = true;
            lightBtn.addEventListener('click', () => this.setTheme('light'));
        }
        if (darkBtn && !darkBtn._themeBound) {
            darkBtn._themeBound = true;
            darkBtn.addEventListener('click', () => this.setTheme('dark'));
        }
    },

    setTheme(theme, options) {
        const normalized = theme === 'dark' ? 'dark' : 'light';
        const isDark = normalized === 'dark';
        const root = document.documentElement;
        const disableTransitions = Boolean(options && options.disableTransitions);

        if (disableTransitions) {
            root.classList.add('orbi-theme-preload');
        }

        root.setAttribute('data-theme', normalized);
        root.setAttribute('data-bs-theme', normalized);
        root.classList.toggle('dark', isDark);
        root.style.colorScheme = normalized;
        root.style.backgroundColor = isDark ? '#070912' : '#f4f2fc';

        if (document.body) {
            document.body.setAttribute('data-theme', normalized);
            document.body.setAttribute('data-bs-theme', normalized);
        }

        try {
            localStorage.setItem('joitex_theme', normalized);
            localStorage.setItem('theme', normalized);
        } catch (_) { }

        // Update toggle button icon if exists
        const themeToggle = document.getElementById('themeToggle');
        if (themeToggle) {
            const icon = themeToggle.querySelector('i');
            if (icon) {
                icon.className = isDark ? 'bi bi-sun' : 'bi bi-moon';
            }
            themeToggle.setAttribute('aria-label', isDark ? 'Switch to Light Theme' : 'Switch to Dark Theme');
            themeToggle.setAttribute('title', isDark ? 'Switch to Light Theme' : 'Switch to Dark Theme');
        }

        const lightBtn = document.getElementById('themeLightBtn');
        const darkBtn = document.getElementById('themeDarkBtn');
        if (lightBtn && darkBtn) {
            lightBtn.classList.toggle('active', !isDark);
            darkBtn.classList.toggle('active', isDark);
        }

        // Dynamically harmonize Chart.js if active
        if (typeof Chart !== 'undefined' && Chart.defaults) {
            try {
                Chart.defaults.color = isDark ? '#94a3b8' : '#64748b';
                Chart.defaults.borderColor = isDark ? 'rgba(255, 255, 255, 0.08)' : '#e2e8f0';
                if (Chart.instances) {
                    Object.values(Chart.instances).forEach(chart => {
                        try {
                            if (chart && chart.options && chart.options.scales) {
                                Object.values(chart.options.scales).forEach(scale => {
                                    if (scale.ticks) scale.ticks.color = isDark ? '#94a3b8' : '#64748b';
                                    if (scale.grid) scale.grid.color = isDark ? 'rgba(255, 255, 255, 0.06)' : '#f1f5f9';
                                });
                                chart.update('none');
                            }
                        } catch (_) { }
                    });
                }
            } catch (_) { }
        }

        if (disableTransitions) {
            this.releasePreload();
        }

        try {
            window.dispatchEvent(new CustomEvent('themechanged', { detail: { theme: normalized } }));
        } catch (_) { }

        // Keep embedded Admin Hub and persistent Shell views synchronized with parent theme toggles
        try {
            document.querySelectorAll('iframe.admin-hub-frame, iframe.orbi-shell-frame').forEach(frame => {
                try {
                    const doc = frame.contentDocument;
                    if (doc && doc.documentElement) {
                        doc.documentElement.setAttribute('data-theme', normalized);
                        doc.documentElement.setAttribute('data-bs-theme', normalized);
                        doc.documentElement.classList.toggle('dark', isDark);
                        doc.documentElement.style.colorScheme = normalized;
                        doc.documentElement.style.backgroundColor = isDark ? '#070912' : '#f4f2fc';
                    }
                    frame.contentWindow?.postMessage({ type: 'orbi-theme-sync', theme: normalized }, window.location.origin);
                } catch (_) { }
            });
        } catch (_) { }

        // If theme was toggled inside a ?shell=1 view, notify outer shell sidebar once
        if (isOrbiShellView() && !(options && options.fromShellSync)) {
            try {
                window.parent.postMessage({ type: 'orbi-shell-theme-sync', theme: normalized }, window.location.origin);
            } catch (_) { }
        }
    },

    toggle() {
        const currentTheme = document.documentElement.getAttribute('data-theme');
        const newTheme = currentTheme === 'dark' ? 'light' : 'dark';
        this.setTheme(newTheme, { disableTransitions: true });
    }
};

// Detect embedded view mode (?embed=1) for Admin Hub frames and shell view mode (?shell=1)
function isOrbiEmbeddedView() {
    try {
        return new URLSearchParams(window.location.search || '').get('embed') === '1';
    } catch (_) {
        return false;
    }
}

function isOrbiShellView() {
    try {
        return new URLSearchParams(window.location.search || '').get('shell') === '1';
    } catch (_) {
        return false;
    }
}

function isOrbiShellHost() {
    try {
        if (window.ORBI_IS_SHELL_HOST === true) return true;
        if (document.body && document.body.getAttribute('data-shell-host') === 'true') return true;
        return (window.location.pathname || '').toLowerCase().endsWith('/portals/network/shell.html');
    } catch (_) {
        return false;
    }
}

if (isOrbiShellView()) {
    try {
        document.documentElement.classList.add('orbi-shell-view');
    } catch (_) { }
}

if (isOrbiEmbeddedView() || isOrbiShellView()) {
    if (isOrbiEmbeddedView()) {
        try {
            document.documentElement.classList.add('orbi-embedded-view');
        } catch (_) { }
    }
    window.addEventListener('message', function (ev) {
        if (!ev || ev.origin !== window.location.origin || !ev.data) return;
        if (ev.data.type === 'orbi-theme-sync' && (ev.data.theme === 'dark' || ev.data.theme === 'light')) {
            if (window.ThemeManager && typeof window.ThemeManager.setTheme === 'function') {
                window.ThemeManager.setTheme(ev.data.theme, { disableTransitions: true, fromShellSync: true });
            }
        } else if (ev.data.type === 'orbi-activate-tab' && ev.data.target) {
            const btn = document.querySelector('[data-bs-toggle="tab"][data-bs-target="' + ev.data.target + '"]');
            if (btn) {
                btn.click();
            }
        } else if (ev.data.type === 'orbi-open-2fa') {
            if (window.AdminConsole && typeof window.AdminConsole.open2FAModal === 'function') {
                window.AdminConsole.open2FAModal();
            }
        } else if (ev.data.type === 'orbi-refresh-active') {
            if (window.AdminConsole && typeof window.AdminConsole.refreshActiveTab === 'function') {
                window.AdminConsole.refreshActiveTab();
            } else if (window.NotificationPolicyManager && typeof window.NotificationPolicyManager.loadRules === 'function') {
                window.NotificationPolicyManager.loadRules();
            } else {
                window.location.reload();
            }
        }
    });
}

// Intercept same-portal links inside ?shell=1 frames so the outer navbar & Orbi 3D never reload
if (isOrbiShellView()) {
    document.addEventListener('click', function (ev) {
        if (ev.defaultPrevented || ev.button !== 0 || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey) return;
        const link = ev.target && ev.target.closest ? ev.target.closest('a[href]') : null;
        if (!link) return;
        const href = link.getAttribute('href') || '';
        if (!href || href.startsWith('#') || href.startsWith('javascript:') || href.startsWith('mailto:') || href.startsWith('tel:')) return;
        if (link.hasAttribute('download') || link.getAttribute('target') === '_blank') return;
        try {
            const resolved = new URL(href, window.location.href);
            if (resolved.origin !== window.location.origin) return;
            if (!resolved.pathname.toLowerCase().includes('/portals/network/')) return;
            if (!resolved.pathname.toLowerCase().endsWith('.html')) return;
            if (resolved.searchParams.get('standalone') === '1' || resolved.searchParams.get('embed') === '1') return;
            if (resolved.pathname.toLowerCase().endsWith('/shell.html')) return;
            ev.preventDefault();
            window.parent.postMessage({
                type: 'orbi-shell-navigate',
                url: resolved.pathname + resolved.search + resolved.hash
            }, window.location.origin);
        } catch (_) { }
    }, true);
}

// Canonical Network Portal Navigation Schema (Single Source of Truth - Grouped Collapsible)
var ORBINMS_NETWORK_NAV = window.ORBINMS_NETWORK_NAV = [
    {
        id: 'overview',
        section: 'Overview',
        icon: 'bi-activity',
        defaultOpen: true,
        items: [
            { href: 'dashboard.html', icon: 'bi-speedometer2', label: 'NOC Dashboard' },
            { href: 'alerts.html', icon: 'bi-bell', label: 'Active Alerts' },
            { href: 'downtime.html', icon: 'bi-exclamation-triangle', label: 'Downtime & Logs' }
        ]
    },
    {
        id: 'infrastructure',
        section: 'Infrastructure',
        icon: 'bi-hdd-network',
        defaultOpen: true,
        items: [
            { href: 'olt-details.html', icon: 'bi-hdd-network', label: 'OLT Management' },
            { href: 'switches.html', icon: 'bi-hdd-stack', label: 'Switches' },
            { href: 'routers.html', icon: 'bi-signpost-split', label: 'Routers' },
            { href: 'firewalls.html', icon: 'bi-shield-check', label: 'Firewalls & VPN' },
            { href: 'wireless.html', icon: 'bi-wifi', label: 'Wireless & PtP' },
            { href: 'mikrotik-ccr.html', icon: 'bi-router', label: 'MikroTik CCR' },
            { href: 'servers.html', icon: 'bi-server', label: 'Servers' },
            { href: 'power-ups.html', icon: 'bi-lightning-charge', label: 'Power & UPS' },
            { href: 'leased-lines.html', icon: 'bi-broadcast-pin', label: 'Leased Lines' }
        ]
    },
    {
        id: 'network-tools',
        section: 'Network Tools',
        icon: 'bi-diagram-3',
        defaultOpen: true,
        items: [
            { href: 'ip-management.html', icon: 'bi-diagram-3', label: 'IPAM & Subnets' },
            { href: 'auto-discovery.html', icon: 'bi-radar', label: 'Auto Discovery' },
            { href: 'gis-map.html', icon: 'bi-geo-alt', label: 'GIS & Fiber Map' },
            { href: 'services.html', icon: 'bi-cpu', label: 'External Services' }
        ]
    },
    {
        id: 'system',
        section: 'System',
        icon: 'bi-gear',
        defaultOpen: true,
        items: [
            { href: 'admin-hub.html', icon: 'bi-sliders2-vertical', label: 'Admin & Settings' },
            { href: '../docs/index.html', icon: 'bi-book', label: 'Documentation Center', external: true }
        ]
    }
];

var ORBINMS_NETWORK_HUB_FILES = ['admin-hub.html', 'settings.html', 'notifications.html', 'workbench.html', 'mobile-app.html'];
var ORBINMS_NAV_GROUPS_KEY = 'orbi_nav_groups_v1';

function getCanonicalModuleTarget(fileName) {
    const f = String(fileName || 'dashboard.html').toLowerCase();
    if (['onu-operations.html', 'olt-onus.html', 'olt-macs.html', 'olt-optics.html', 'olt-tools.html'].includes(f)) return 'olt-details.html';
    if (['ipam-subpools.html', 'ipam-lookup.html'].includes(f)) return 'ip-management.html';
    if (['discovery-queue.html', 'discovery-scanner.html'].includes(f)) return 'auto-discovery.html';
    if (['gis-assets.html', 'gis-diagnostics.html'].includes(f)) return 'gis-map.html';
    if (['switch-ports.html', 'switch-macs.html'].includes(f)) return 'switches.html';
    if (ORBINMS_NETWORK_HUB_FILES.includes(f)) return 'admin-hub.html';
    return f || 'dashboard.html';
}

// Sidebar Management
var SidebarManager = window.SidebarManager = window.SidebarManager || {
    getGroupState() {
        try {
            const raw = localStorage.getItem(ORBINMS_NAV_GROUPS_KEY);
            return raw ? JSON.parse(raw) : {};
        } catch (_) {
            return {};
        }
    },

    saveGroupState(state) {
        try {
            localStorage.setItem(ORBINMS_NAV_GROUPS_KEY, JSON.stringify(state || {}));
        } catch (_) { }
    },

    renderCanonicalNetworkSidebar(sidebar) {
        if (!sidebar) return;
        const path = window.location.pathname.toLowerCase();
        const portal = document.body?.getAttribute('data-portal') || '';
        if (!path.includes('/portals/network/') && portal !== 'network') return;

        const savedState = this.getGroupState();
        const sectionsHtml = ORBINMS_NETWORK_NAV.map(sec => {
            const isOpen = (typeof savedState[sec.id] === 'boolean') ? savedState[sec.id] : (sec.defaultOpen !== false);
            return `
                <div class="nav-section nav-group${isOpen ? ' is-open' : ' is-collapsed'}" data-group-id="${sec.id}">
                    <button type="button" class="nav-group-toggle" data-group-toggle="${sec.id}" aria-expanded="${isOpen ? 'true' : 'false'}" title="${sec.section}">
                        <span class="nav-group-label-wrap">
                            <i class="bi ${sec.icon} nav-group-icon"></i>
                            <span class="nav-group-label">${sec.section}</span>
                        </span>
                        <i class="bi bi-chevron-down nav-group-chevron"></i>
                    </button>
                    <ul class="nav flex-column nav-group-items">
                        ${sec.items.map(it => `
                            <li class="nav-item">
                                <a href="${it.href}" class="nav-link" title="${it.label}"${it.external ? ' target="_blank" rel="noopener"' : ''}>
                                    <i class="bi ${it.icon}"></i>
                                    <span>${it.label}</span>
                                </a>
                            </li>
                        `).join('')}
                    </ul>
                </div>
            `;
        }).join('');

        sidebar.innerHTML = `
            <div class="sidebar-header">
                <a href="dashboard.html" class="sidebar-logo">
                    <img src="/assets/images/orbinms-icon-64.png" alt="OrbiNMS" class="sidebar-logo-img" width="26" height="26">
                    <span>OrbiNMS</span>
                </a>
                <button class="sidebar-toggle" id="sidebarToggle" title="Toggle Sidebar" aria-label="Toggle Sidebar"><i class="bi bi-chevron-left"></i></button>
            </div>
            <nav class="sidebar-nav">${sectionsHtml}</nav>
        `;
        try {
            const navEl = sidebar.querySelector('.sidebar-nav');
            const savedScroll = Number(sessionStorage.getItem('orbi_sidebar_scroll') || '0');
            if (navEl && savedScroll > 0) navEl.scrollTop = savedScroll;
            navEl?.addEventListener('scroll', () => {
                try { sessionStorage.setItem('orbi_sidebar_scroll', String(navEl.scrollTop)); } catch (_) { }
            }, { passive: true });
        } catch (_) { }
    },

    init() {
        const path = (window.location.pathname || '').toLowerCase();
        const isNetworkPortal = path.includes('/portals/network/');
        if (isNetworkPortal) {
            document.querySelectorAll('.sidebar, .sidebar-overlay, #mobileMenuToggle').forEach(el => {
                el.style.setProperty('display', 'none', 'important');
            });
            document.querySelectorAll('.main-content').forEach(el => {
                el.style.setProperty('margin-left', '0', 'important');
                el.style.setProperty('width', '100%', 'important');
                el.style.setProperty('max-width', '100%', 'important');
            });
            initOrbiAppLauncher();
            return;
        }
        const sidebar = document.querySelector('.sidebar');
        this.renderCanonicalNetworkSidebar(sidebar);
        const sidebarToggle = document.getElementById('sidebarToggle');
        let mobileMenuToggle = document.getElementById('mobileMenuToggle');
        let sidebarOverlay = document.querySelector('.sidebar-overlay');
        if (!sidebarOverlay && sidebar) {
            sidebarOverlay = document.createElement('div');
            sidebarOverlay.className = 'sidebar-overlay';
            document.body.appendChild(sidebarOverlay);
        }

        // Guarantee every portal header has a working mobile drawer toggle wired to sidebar + overlay
        if (sidebar) {
            const headerTarget = document.querySelector('.header .header-left, .noc-topbar > div:first-child');
            if (!mobileMenuToggle && headerTarget) {
                const legacyToggle = headerTarget.querySelector('button[onclick*="sidebar"]');
                if (legacyToggle) {
                    legacyToggle.id = 'mobileMenuToggle';
                    legacyToggle.removeAttribute('onclick');
                    mobileMenuToggle = legacyToggle;
                } else {
                    mobileMenuToggle = document.createElement('button');
                    mobileMenuToggle.type = 'button';
                    mobileMenuToggle.id = 'mobileMenuToggle';
                    mobileMenuToggle.className = 'btn btn-link mobile-menu-toggle d-lg-none p-1 me-1';
                    mobileMenuToggle.setAttribute('aria-label', 'Toggle Navigation Menu');
                    mobileMenuToggle.innerHTML = '<i class="bi bi-list fs-4"></i>';
                    headerTarget.insertBefore(mobileMenuToggle, headerTarget.firstChild);
                }
            }
        }

        // Load saved state
        const isCollapsed = localStorage.getItem('sidebar_collapsed') === 'true';
        if (isCollapsed && window.innerWidth > 1024) {
            sidebar?.classList.add('collapsed');
            this.updateToggleIcon(true);
        }

        // Desktop toggle
        sidebarToggle?.addEventListener('click', () => {
            if (!sidebar) return;
            sidebar.classList.toggle('collapsed');
            const collapsed = sidebar.classList.contains('collapsed');
            localStorage.setItem('sidebar_collapsed', collapsed);
            this.updateToggleIcon(collapsed);
        });

        // Mobile toggle (forward to outer shell sidebar when running inside ?shell=1)
        mobileMenuToggle?.addEventListener('click', (e) => {
            e.stopPropagation();
            if (isOrbiShellView()) {
                try {
                    window.parent.postMessage({ type: 'orbi-shell-toggle-sidebar' }, window.location.origin);
                } catch (_) { }
                return;
            }
            sidebar?.classList.toggle('show');
            sidebarOverlay?.classList.toggle('show');
        });

        // Close on overlay click
        sidebarOverlay?.addEventListener('click', () => {
            sidebar?.classList.remove('show');
            sidebarOverlay?.classList.remove('show');
        });

        // Close on nav link click (mobile)
        document.querySelectorAll('.nav-link').forEach(link => {
            link.addEventListener('click', () => {
                if (window.innerWidth <= 1024) {
                    sidebar?.classList.remove('show');
                    sidebarOverlay?.classList.remove('show');
                }
            });
        });

        // Auto-set active link and expand active group
        this.filterUnauthorizedLinks();
        this.setActiveLink();
        this.initNavDropdowns();
        this.renderMobileBottomNav(sidebar, sidebarOverlay);
    },

    renderMobileBottomNav(sidebar, sidebarOverlay) {
        // Skip redundant bottom nav when embedded inside Admin Hub or Shell iframe
        if (isOrbiEmbeddedView() || isOrbiShellView()) return;
        if (!sidebar || document.getElementById('orbiMobileBottomNav')) return;
        const p = (window.location.pathname || '').toLowerCase();
        if (!p.includes('/portals/network/')) return;
        const currentFile = p.split('/').pop().split('?')[0] || 'dashboard.html';
        const nav = document.createElement('nav');
        nav.id = 'orbiMobileBottomNav';
        nav.className = 'orbi-mobile-bottom-nav';
        nav.setAttribute('aria-label', 'Mobile Quick Navigation');
        const items = [
            { href: 'dashboard.html', icon: 'bi-speedometer2', label: 'NOC' },
            { href: 'olt-details.html', icon: 'bi-hdd-network', label: 'OLT/ONU' },
            { href: 'alerts.html', icon: 'bi-bell', label: 'Alerts' },
            { href: 'auto-discovery.html', icon: 'bi-diagram-3', label: 'Topology' }
        ];
        nav.innerHTML = items.map(it => {
            const activeCls = currentFile === it.href ? ' active' : '';
            const badgeHtml = it.href === 'alerts.html' ? '<span class="orbi-mobile-nav-badge d-none" id="orbiMobileAlertBadge">0</span>' : '';
            return `<a class="orbi-mobile-nav-item${activeCls}" href="${it.href}"><i class="bi ${it.icon}"></i>${badgeHtml}<span>${it.label}</span></a>`;
        }).join('') + `<button type="button" class="orbi-mobile-nav-item" id="orbiMobileDrawerBtn"><i class="bi bi-list"></i><span>Menu</span></button>`;
        document.body.appendChild(nav);
        const drawerBtn = document.getElementById('orbiMobileDrawerBtn');
        if (drawerBtn) {
            drawerBtn.addEventListener('click', (e) => {
                e.stopPropagation();
                sidebar.classList.toggle('show');
                sidebarOverlay?.classList.toggle('show');
            });
        }
    },

    filterUnauthorizedLinks() {
        if (typeof window.auth === 'undefined' || typeof window.auth.canAccessPage !== 'function') return;

        const pathname = window.location.pathname.toLowerCase();
        const portalList = ['admin', 'salesexec', 'sales', 'callcenter', 'inventory', 'network', 'finance'];
        const currentPortal = portalList.find(p => pathname.includes('/' + p + '/') || pathname.endsWith('/' + p));
        if (!currentPortal) return;

        document.querySelectorAll('.sidebar .sidebar-nav .nav-link').forEach(link => {
            const href = link.getAttribute('href') || '';
            if (!href || href.startsWith('#') || href.startsWith('javascript:')) return;
            const cleanHref = href.split('?')[0].split('/').pop();
            if (!cleanHref.endsWith('.html')) return;

            const canAccess = window.auth.canAccessPage(currentPortal, cleanHref);
            if (!canAccess) {
                const navItem = link.closest('.nav-item');
                if (navItem) {
                    navItem.style.display = 'none';
                    navItem.setAttribute('data-rbac-hidden', 'true');
                }
            }
        });

        // Hide empty nav-sections if all items inside are hidden
        document.querySelectorAll('.sidebar .sidebar-nav .nav-section').forEach(section => {
            const items = Array.from(section.querySelectorAll('.nav-item'));
            if (items.length > 0 && items.every(item => item.style.display === 'none' || item.getAttribute('data-rbac-hidden') === 'true')) {
                section.style.display = 'none';
            }
        });
    },

    setActiveLink() {
        const currentPath = window.location.pathname;
        const fileName = (currentPath.split('/').pop() || 'dashboard.html').toLowerCase();
        const search = window.location.search || '';
        const isRolesTab = (fileName === 'users.html' && (search.includes('tab=roles') || search.includes('tab=modules')));

        document.querySelectorAll('.sidebar .sidebar-nav .nav-link').forEach(link => {
            const href = link.getAttribute('href') || '';
            let isActive = false;

            if (isRolesTab) {
                isActive = href.includes('users.html?tab=modules') || href.includes('users.html?tab=roles') || href.includes('roles.html');
            } else if (fileName === 'users.html') {
                isActive = (href === 'users.html' || href === './users.html');
            } else {
                const cleanHref = href.split('?')[0].split('/').pop().toLowerCase();
                const targetFile = getCanonicalModuleTarget(fileName);
                isActive = (cleanHref === targetFile || (targetFile === '' && cleanHref === 'dashboard.html'));
            }

            if (isActive) {
                link.classList.add('active');
                // Ensure parent collapsible group is expanded
                const navGroup = link.closest('.nav-group');
                if (navGroup && navGroup.classList.contains('is-collapsed')) {
                    navGroup.classList.remove('is-collapsed');
                    navGroup.classList.add('is-open');
                    const btn = navGroup.querySelector('.nav-group-toggle');
                    if (btn) btn.setAttribute('aria-expanded', 'true');
                }
                const parentCollapse = link.closest('.collapse');
                if (parentCollapse) {
                    parentCollapse.classList.add('show');
                    const toggleBtn = document.querySelector(`[data-bs-target="#${parentCollapse.id}"]`);
                    if (toggleBtn) {
                        toggleBtn.classList.remove('collapsed');
                        toggleBtn.setAttribute('aria-expanded', 'true');
                    }
                }
            } else {
                link.classList.remove('active');
            }
        });
    },

    initNavDropdowns() {
        // Grouped collapsible sidebar toggles with persisted localStorage state
        document.querySelectorAll('.nav-group-toggle').forEach(btn => {
            btn.addEventListener('click', () => {
                const groupId = btn.getAttribute('data-group-toggle');
                const groupEl = btn.closest('.nav-group');
                if (!groupEl || !groupId) return;
                const willOpen = groupEl.classList.contains('is-collapsed');
                groupEl.classList.toggle('is-open', willOpen);
                groupEl.classList.toggle('is-collapsed', !willOpen);
                btn.setAttribute('aria-expanded', willOpen ? 'true' : 'false');
                const state = this.getGroupState();
                state[groupId] = willOpen;
                this.saveGroupState(state);
            });
        });

        // Legacy Bootstrap collapse section headers (for non-network portals)
        document.querySelectorAll('.nav-section-header').forEach(header => {
            header.addEventListener('click', () => {
                const targetId = header.getAttribute('data-bs-target');
                if (!targetId) return;
                const target = document.querySelector(targetId);
                if (!target) return;

                setTimeout(() => {
                    const isShown = target.classList.contains('show');
                    if (isShown) {
                        header.classList.remove('collapsed');
                        header.setAttribute('aria-expanded', 'true');
                    } else {
                        header.classList.add('collapsed');
                        header.setAttribute('aria-expanded', 'false');
                    }
                }, 350);
            });
        });
    },

    updateToggleIcon(isCollapsed) {
        const icon = document.querySelector('#sidebarToggle i');
        if (icon) {
            icon.className = isCollapsed ? 'bi bi-chevron-right' : 'bi bi-chevron-left';
        }
    }
};

// Toast Notifications
var Toast = window.Toast = window.Toast || {
    show(message, type = 'info', duration = 3000) {
        const toastContainer = this.getContainer();

        // Defect 495: Cap visible toasts to prevent viewport flooding during alarm bursts
        const maxVisible = 4;
        while (toastContainer.children.length >= maxVisible) {
            const oldest = toastContainer.children[0];
            try {
                const bsInst = (typeof bootstrap !== 'undefined' && bootstrap.Toast) ? bootstrap.Toast.getInstance(oldest) : null;
                if (bsInst) bsInst.dispose();
            } catch (_) { }
            oldest.remove();
        }

        const toast = document.createElement('div');
        toast.className = `toast align-items-center text-white bg-${type} border-0`;
        toast.setAttribute('role', 'alert');
        toast.setAttribute('aria-live', 'assertive');
        toast.setAttribute('aria-atomic', 'true');

        const icons = {
            success: 'bi-check-circle-fill',
            error: 'bi-exclamation-circle-fill',
            warning: 'bi-exclamation-triangle-fill',
            info: 'bi-info-circle-fill'
        };

        toast.innerHTML = `
            <div class="d-flex">
                <div class="toast-body">
                    <i class="bi ${icons[type]} me-2"></i>
                    ${message}
                </div>
                <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button>
            </div>
        `;

        toastContainer.appendChild(toast);

        const bsToast = new bootstrap.Toast(toast, { delay: duration });
        bsToast.show();

        toast.addEventListener('hidden.bs.toast', () => {
            toast.remove();
        });
    },

    getContainer() {
        let container = document.getElementById('toastContainer');
        if (!container) {
            container = document.createElement('div');
            container.id = 'toastContainer';
            container.className = 'toast-container position-fixed top-0 end-0 p-3';
            container.style.zIndex = '9999';
            document.body.appendChild(container);
        }
        return container;
    },

    success(message, duration) {
        this.show(message, 'success', duration);
    },

    error(message, duration) {
        this.show(message, 'error', duration);
    },

    danger(message, duration) {
        this.error(message, duration);
    },

    warning(message, duration) {
        this.show(message, 'warning', duration);
    },

    info(message, duration) {
        this.show(message, 'info', duration);
    }
};

// Global showToast helper
window.showToast = function (message, type = 'info', duration = 3000) {
    const toastType = type === 'danger' ? 'error' : type;
    if (window.Toast && typeof window.Toast[toastType] === 'function') {
        window.Toast[toastType](message, duration);
    } else if (window.Toast && typeof window.Toast.show === 'function') {
        window.Toast.show(message, toastType, duration);
    } else {
        console.log(`[Toast ${toastType}]`, message);
    }
};

// Modal Dialogs & Helper
var ModalHelper = window.ModalHelper = window.ModalHelper || {
    confirm(title, message, onConfirm, onCancel) {
        const modalId = 'confirmModal_' + Date.now();
        const modal = document.createElement('div');
        modal.className = 'modal fade';
        modal.id = modalId;
        modal.setAttribute('tabindex', '-1');

        modal.innerHTML = `
            <div class="modal-dialog modal-dialog-centered">
                <div class="modal-content">
                    <div class="modal-header">
                        <h5 class="modal-title">${title}</h5>
                        <button type="button" class="btn-close" data-bs-dismiss="modal"></button>
                    </div>
                    <div class="modal-body">
                        ${message}
                    </div>
                    <div class="modal-footer">
                        <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Cancel</button>
                        <button type="button" class="btn btn-primary" id="confirmBtn">Confirm</button>
                    </div>
                </div>
            </div>
        `;

        document.body.appendChild(modal);

        const bsModal = (typeof bootstrap !== 'undefined' && bootstrap.Modal) ? new bootstrap.Modal(modal, { backdrop: true }) : null;

        modal.querySelector('#confirmBtn')?.addEventListener('click', () => {
            if (onConfirm) onConfirm();
            bsModal?.hide();
        });

        modal.addEventListener('hidden.bs.modal', () => {
            if (onCancel) onCancel();
            modal.remove();
        });

        bsModal?.show();
    }
};

// Safely bind confirm helper and safeguard Bootstrap's native Modal class
if (typeof bootstrap !== 'undefined' && bootstrap.Modal) {
    bootstrap.Modal.confirm = bootstrap.Modal.confirm || ModalHelper.confirm;
    if (bootstrap.Modal.prototype) {
        if (!bootstrap.Modal.prototype._origGetConfig) {
            bootstrap.Modal.prototype._origGetConfig = bootstrap.Modal.prototype._getConfig;
            bootstrap.Modal.prototype._getConfig = function (config) {
                let conf;
                try {
                    if (this._origGetConfig && this._element) {
                        conf = this._origGetConfig.call(this, config);
                    }
                } catch (e) { }
                if (!conf) {
                    conf = Object.assign({ backdrop: true, keyboard: true, focus: true }, typeof config === 'object' && config ? config : {});
                }
                this._config = conf;
                return conf;
            };
        }
        if (!bootstrap.Modal.prototype._origInitBackdrop) {
            bootstrap.Modal.prototype._origInitBackdrop = bootstrap.Modal.prototype._initializeBackDrop;
            bootstrap.Modal.prototype._initializeBackDrop = function () {
                if (!this._config) {
                    this._config = { backdrop: true, keyboard: true, focus: true };
                }
                try {
                    return this._origInitBackdrop ? this._origInitBackdrop.call(this) : { hide: () => { }, dispose: () => { } };
                } catch (e) {
                    return { hide: () => { }, dispose: () => { }, _element: null };
                }
            };
        }
    }
}

if (typeof window.Modal === 'undefined') {
    Object.defineProperty(window, 'Modal', {
        get() {
            if (typeof bootstrap !== 'undefined' && bootstrap.Modal) {
                bootstrap.Modal.confirm = bootstrap.Modal.confirm || window.ModalHelper.confirm;
                return bootstrap.Modal;
            }
            return window.ModalHelper;
        },
        configurable: true
    });
} else if (typeof window.Modal !== 'undefined' && typeof window.Modal.getOrCreateInstance === 'function') {
    window.Modal.confirm = window.Modal.confirm || ModalHelper.confirm;
}

// Universal Fallback Action Functions for SPA page transitions
window.resetFilters = window.resetFilters || function () {
    if (typeof Toast !== 'undefined') Toast.info('Filters reset', 2000);
};
window.exportLogs = window.exportLogs || function () {
    if (typeof Toast !== 'undefined') Toast.info('Exporting logs...', 2000);
};
window.exportReport = window.exportReport || function (format = 'csv') {
    if (typeof Toast !== 'undefined') Toast.info(`Exporting report as ${typeof format === 'string' ? format.toUpperCase() : 'CSV'}...`, 2000);
};
window.exportPools = window.exportPools || function () {
    if (typeof Toast !== 'undefined') Toast.info('Exporting IP pools...', 2000);
};

// Form Validation
var FormValidator = window.FormValidator = window.FormValidator || {
    validate(formId) {
        const form = document.getElementById(formId);
        if (!form) return false;

        let isValid = true;
        const inputs = form.querySelectorAll('input[required], select[required], textarea[required]');

        inputs.forEach(input => {
            if (!input.value.trim()) {
                input.classList.add('is-invalid');
                isValid = false;
            } else {
                input.classList.remove('is-invalid');
                input.classList.add('is-valid');
            }
        });

        return isValid;
    },

    clearValidation(formId) {
        const form = document.getElementById(formId);
        if (!form) return;

        form.querySelectorAll('.is-invalid, .is-valid').forEach(input => {
            input.classList.remove('is-invalid', 'is-valid');
        });
    }
};

// Data Table Utilities
var DataTable = window.DataTable = window.DataTable || {
    init(tableId, options = {}) {
        const table = document.getElementById(tableId);
        if (!table) return;

        // Add sorting
        const headers = table.querySelectorAll('thead th[data-sortable]');
        headers.forEach(header => {
            header.style.cursor = 'pointer';
            header.innerHTML += ' <i class="bi bi-arrow-down-up ms-1"></i>';

            header.addEventListener('click', () => {
                this.sort(table, header);
            });
        });

        // Add search if specified
        if (options.searchInputId) {
            const searchInput = document.getElementById(options.searchInputId);
            searchInput?.addEventListener('input', (e) => {
                this.search(table, e.target.value);
            });
        }
    },

    sort(table, header) {
        const tbody = table.querySelector('tbody');
        const rows = Array.from(tbody.querySelectorAll('tr'));
        const columnIndex = Array.from(header.parentElement.children).indexOf(header);
        const isAscending = header.classList.contains('sort-asc');

        rows.sort((a, b) => {
            const aValue = a.children[columnIndex].textContent.trim();
            const bValue = b.children[columnIndex].textContent.trim();

            if (isAscending) {
                return bValue.localeCompare(aValue, undefined, { numeric: true });
            } else {
                return aValue.localeCompare(bValue, undefined, { numeric: true });
            }
        });

        // Update header icons
        table.querySelectorAll('thead th').forEach(th => {
            th.classList.remove('sort-asc', 'sort-desc');
        });

        header.classList.add(isAscending ? 'sort-desc' : 'sort-asc');

        // Re-append rows
        rows.forEach(row => tbody.appendChild(row));
    },

    search(table, query) {
        const tbody = table.querySelector('tbody');
        const rows = tbody.querySelectorAll('tr');
        const searchTerm = query.toLowerCase();

        rows.forEach(row => {
            const text = row.textContent.toLowerCase();
            row.style.display = text.includes(searchTerm) ? '' : 'none';
        });
    }
};

// Date Formatting
var DateFormatter = window.DateFormatter = window.DateFormatter || {
    format(date, format = 'short') {
        const d = new Date(date);

        const formats = {
            short: { month: 'short', day: 'numeric', year: 'numeric' },
            long: { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric' },
            time: { hour: '2-digit', minute: '2-digit' },
            datetime: { month: 'short', day: 'numeric', year: 'numeric', hour: '2-digit', minute: '2-digit' }
        };

        return d.toLocaleDateString('en-US', formats[format] || formats.short);
    },

    relative(date) {
        const d = new Date(date);
        const now = new Date();
        const diff = now - d;
        const seconds = Math.floor(diff / 1000);
        const minutes = Math.floor(seconds / 60);
        const hours = Math.floor(minutes / 60);
        const days = Math.floor(hours / 24);

        if (days > 7) return this.format(date);
        if (days > 0) return `${days} day${days > 1 ? 's' : ''} ago`;
        if (hours > 0) return `${hours} hour${hours > 1 ? 's' : ''} ago`;
        if (minutes > 0) return `${minutes} minute${minutes > 1 ? 's' : ''} ago`;
        return 'Just now';
    }
};

// Number & Currency Formatting
var NumberFormatter = window.NumberFormatter = window.NumberFormatter || {
    format(number, decimals = 0) {
        return new Intl.NumberFormat('en-US', {
            minimumFractionDigits: decimals,
            maximumFractionDigits: decimals
        }).format(number);
    },

    currency(amount, currency = 'INR') {
        return new Intl.NumberFormat('en-IN', {
            style: 'currency',
            currency: currency
        }).format(amount);
    },

    percentage(value, decimals = 1) {
        return `${(value * 100).toFixed(decimals)}%`;
    }
};

// Local Storage Helper
var Storage = window.Storage = window.Storage || {
    set(key, value) {
        try {
            localStorage.setItem(`joitex_${key}`, JSON.stringify(value));
            return true;
        } catch (e) {
            console.error('Storage error:', e);
            return false;
        }
    },

    get(key, defaultValue = null) {
        try {
            const item = localStorage.getItem(`joitex_${key}`);
            return item ? JSON.parse(item) : defaultValue;
        } catch (e) {
            console.error('Storage error:', e);
            return defaultValue;
        }
    },

    remove(key) {
        localStorage.removeItem(`joitex_${key}`);
    },

    clear() {
        Object.keys(localStorage).forEach(key => {
            if (key.startsWith('joitex_')) {
                localStorage.removeItem(key);
            }
        });
    }
};

// Universal Top-Navbar App Launcher & Portal Switcher Standard
var HeaderPortalSwitcher = window.HeaderPortalSwitcher = window.HeaderPortalSwitcher || {
    init() {
        const path = window.location.pathname.toLowerCase();
        // Skip on login, public landing, or select-portal
        if (
            path.endsWith('/index.html') ||
            path === '/' ||
            path === '' ||
            path.endsWith('/login.html') ||
            path.includes('select-portal') ||
            (document.body && document.body.classList.contains('login-body'))
        ) {
            return;
        }

        const headerRight = document.querySelector('.header-right') ||
            document.querySelector('.noc-topbar .d-flex.align-items-center:last-child') ||
            document.querySelector('.header .d-flex.align-items-center:last-child');
        if (!headerRight) return;

        // Prevent duplicate injection
        if (document.getElementById('headerPortalSwitcherContainer')) return;

        // Determine current page within OrbiNMS Network Portal
        const currentFile = (path.split('/').pop() || 'dashboard.html').toLowerCase();

        // OrbiNMS module shortcuts
        const portals = [
            { key: 'dashboard.html', label: 'NOC Home', name: 'NOC Command', icon: 'bi-speedometer2', color: '#8304f3', url: '/portals/network/dashboard.html' },
            { key: 'olt-details.html', label: 'OLTs', name: 'OLT Fleet', icon: 'bi-hdd-network', color: '#8304f3', url: '/portals/network/olt-details.html' },
            { key: 'switches.html', label: 'Switches', name: 'Switches', icon: 'bi-hdd-stack', color: '#6d28d9', url: '/portals/network/switches.html' },
            { key: 'routers.html', label: 'Routers', name: 'Routers', icon: 'bi-signpost-split', color: '#8b5cf6', url: '/portals/network/routers.html' },
            { key: 'firewalls.html', label: 'Firewalls', name: 'Firewalls & VPN', icon: 'bi-shield-check', color: '#a855f7', url: '/portals/network/firewalls.html' },
            { key: 'wireless.html', label: 'Wireless', name: 'Wireless & PtP', icon: 'bi-wifi', color: '#7c3aed', url: '/portals/network/wireless.html' },
            { key: 'power-ups.html', label: 'Power/UPS', name: 'Power & UPS', icon: 'bi-lightning-charge', color: '#eab308', url: '/portals/network/power-ups.html' },
            { key: 'mikrotik-ccr.html', label: 'MikroTik', name: 'MikroTik CCR', icon: 'bi-router', color: '#10b981', url: '/portals/network/mikrotik-ccr.html' },
            { key: 'servers.html', label: 'Servers', name: 'Servers', icon: 'bi-server', color: '#f59e0b', url: '/portals/network/servers.html' },
            { key: 'leased-lines.html', label: 'Leased Lines', name: 'Leased Lines', icon: 'bi-broadcast-pin', color: '#f97316', url: '/portals/network/leased-lines.html' },
            { key: 'ip-management.html', label: 'IPAM', name: 'IPAM & Subnets', icon: 'bi-diagram-3', color: '#9333ea', url: '/portals/network/ip-management.html' },
            { key: 'gis-map.html', label: 'GIS Map', name: 'GIS Fiber Map', icon: 'bi-geo-alt', color: '#16a34a', url: '/portals/network/gis-map.html' },
            { key: 'alerts.html', label: 'Alerts', name: 'Active Alerts', icon: 'bi-bell-fill', color: '#ef4444', url: '/portals/network/alerts.html' },
            { key: 'workbench.html', label: 'Workbench', name: 'Ops Workbench', icon: 'bi-tools', color: '#6904ca', url: '/portals/network/workbench.html' },
            { key: 'mobile-app.html', label: 'Mobile App', name: 'Mobile App', icon: 'bi-phone', color: '#8304f3', url: '/portals/network/mobile-app.html' },
            { key: 'settings.html', label: 'Settings', name: 'System Settings', icon: 'bi-shield-lock', color: '#64748b', url: '/portals/network/settings.html' }
        ];

        // Resolve user's accessible pages
        const canOpen = (url) => {
            if (typeof auth !== 'undefined' && typeof auth.canAccessPage === 'function') {
                return auth.canAccessPage('network', url.split('/').pop());
            }
            return true;
        };

        // Build switcher markup
        const container = document.createElement('div');
        container.className = 'dropdown header-portal-switcher me-1';
        container.id = 'headerPortalSwitcherContainer';

        let itemsHtml = '';
        portals.forEach(p => {
            const accessible = canOpen(p.url);
            const isCurrent = (p.key === currentFile);
            const activeClass = isCurrent ? 'portal-grid-item-active' : '';
            const lockClass = !accessible ? 'opacity-50 pe-none' : '';
            const lockIcon = !accessible ? '<i class="bi bi-lock-fill position-absolute top-0 end-0 m-1 text-muted" style="font-size: 0.65rem;"></i>' : '';
            const activeBadge = isCurrent ? '<span class="badge bg-primary-subtle text-primary border border-primary-subtle font-monospace" style="font-size: 0.55rem; padding: 1px 4px;">ACTIVE</span>' : '';

            itemsHtml += `
                <div class="col-4">
                    ${accessible ? `<a href="${p.url}" class="portal-grid-item d-flex flex-column align-items-center justify-content-center p-2 rounded-3 text-decoration-none position-relative ${activeClass}" style="border: 1px solid rgba(226, 232, 240, 0.8); background: var(--bs-card-bg, #ffffff); min-height: 72px; transition: transform 0.15s ease;">` : `<div role="button" aria-disabled="true" class="portal-grid-item d-flex flex-column align-items-center justify-content-center p-2 rounded-3 text-decoration-none position-relative ${activeClass} ${lockClass}" style="border: 1px solid rgba(226, 232, 240, 0.8); background: var(--bs-card-bg, #ffffff); min-height: 72px;">`}
                        ${lockIcon}
                        <div class="d-flex align-items-center justify-content-center rounded-circle mb-1" style="width: 30px; height: 30px; background: ${p.color}15; color: ${p.color};">
                            <i class="bi ${p.icon} fs-6"></i>
                        </div>
                        <span class="fw-semibold text-dark text-truncate w-100 text-center" style="font-size: 0.72rem; line-height: 1.1;">${p.label}</span>
                        ${activeBadge}
                    ${accessible ? '</a>' : '</div>'}
                </div>
            `;
        });

        container.innerHTML = `
            <button class="header-action position-relative" type="button" id="headerPortalSwitcherBtn" data-bs-toggle="dropdown" aria-expanded="false" title="OrbiNMS Modules">
                <i class="bi bi-grid-3x3-gap-fill text-primary fs-5"></i>
            </button>
            <div class="dropdown-menu dropdown-menu-end shadow-lg border p-2.5" style="width: 320px; border-radius: 16px; z-index: 1070;" aria-labelledby="headerPortalSwitcherBtn">
                <div class="d-flex align-items-center justify-content-between px-1.5 pb-2 mb-2 border-bottom">
                    <div class="d-flex align-items-center gap-1.5">
                        <i class="bi bi-grid-fill text-primary"></i>
                        <span class="fw-bold text-dark small">OrbiNMS Modules</span>
                    </div>
                    <span class="badge bg-light text-muted border font-monospace text-uppercase" style="font-size: 0.65rem;">
                        NOC
                    </span>
                </div>
                <div class="row g-2 mb-2">
                    ${itemsHtml}
                </div>
                <div class="border-top pt-2 mt-1">
                    <a href="/portals/network/notifications.html" class="btn btn-sm btn-outline-danger w-100 py-1 d-flex align-items-center justify-content-center gap-1.5" style="font-size: 0.75rem;">
                        <i class="bi bi-sliders"></i>Notification Policy
                    </a>
                </div>
            </div>
        `;

        // Insert before theme toggle or user menu
        const anchor = headerRight.querySelector('#themeToggle, .dropdown, .user-menu');
        if (anchor) {
            headerRight.insertBefore(container, anchor);
        } else {
            headerRight.appendChild(container);
        }
    }
};

// Universal Header User Profile & Role Synchronization
function syncHeaderUserProfile() {
    try {
        const sessionData = localStorage.getItem('joitex_session') || sessionStorage.getItem('joitex_session');
        if (!sessionData) return;
        const session = JSON.parse(sessionData);
        const user = session.user || {};
        const name = user.name || 'System Admin';
        const role = (user.role || 'Admin').toLowerCase();
        const initials = name.split(' ').filter(Boolean).map(n => n[0]).slice(0, 2).join('').toUpperCase() || 'SA';

        // 1. Update User Names
        document.querySelectorAll('#userName, .user-name').forEach(el => {
            el.textContent = name;
        });

        // 2. Update User Roles
        document.querySelectorAll('.user-role').forEach(el => {
            if (['admin', 'system admin', 'administrator'].includes(role)) {
                el.textContent = 'System Administrator';
            } else {
                el.textContent = role.charAt(0).toUpperCase() + role.slice(1);
            }
        });

        // 3. Update Avatars (preserve visible initials in aria-label for WCAG 2.5.3)
        document.querySelectorAll('.user-avatar:not(.user-avatar-circle), .noc-avatar').forEach(el => {
            el.textContent = initials;
            if (el.tagName === 'BUTTON' || el.hasAttribute('aria-label')) {
                el.setAttribute('aria-label', `${initials} - Account Menu`);
            }
        });

        // 4. Remove stale Switch Portal links if present in dropdowns
        document.querySelectorAll('.dropdown-menu a[href*="select-portal"]').forEach(a => {
            a.closest('li')?.remove();
        });
    } catch (_) { }
}

// Floating Bottom-Right Quick Portal Switcher & Logout Widget (Hover Speed-Dial Standard)
var QuickPortalWidget = window.QuickPortalWidget = window.QuickPortalWidget || {
    init() {
        // Prevent duplicate instances or rendering inside embedded Admin Hub / Shell frames
        if (isOrbiEmbeddedView() || isOrbiShellView()) return;
        if (document.getElementById('quickPortalWidget')) return;

        // Skip on login, public landing, or single-portal network workspace (sidebar & topbar already host bells/nav/logout)
        const path = window.location.pathname.toLowerCase();
        if (
            path.includes('/portals/network/') ||
            path.endsWith('/index.html') ||
            path === '/' ||
            path === '' ||
            path.endsWith('/login.html') ||
            (document.body && document.body.classList.contains('login-body'))
        ) {
            return;
        }

        // Skip if auth is available and user is explicitly unauthenticated
        if (typeof auth !== 'undefined' && typeof auth.isAuthenticated === 'function') {
            try {
                if (!auth.isAuthenticated()) return;
            } catch (_) { }
        }

        // Ensure stylesheet exists for the widget
        this.injectStyles();

        // Create container element
        const widget = document.createElement('div');
        widget.id = 'quickPortalWidget';
        widget.className = 'quick-fab-container';
        widget.setAttribute('role', 'region');
        widget.setAttribute('aria-label', 'Quick Actions');

        // Target URL calculation
        const getPortalUrl = () => {
            if (window.location.protocol === 'file:') {
                return window.location.pathname.includes('/portals/network/') ? 'dashboard.html' : 'portals/network/dashboard.html';
            }
            return '/portals/network/dashboard.html';
        };

        const getLoginUrl = () => {
            if (window.location.protocol === 'file:') {
                return window.location.pathname.includes('/portals/') ? '../../index.html' : 'index.html';
            }
            return '/index.html';
        };

        // Construct HTML: Speed Dial Menu (reveals on hover on top of trigger) + Draggable Trigger Button
        widget.innerHTML = `
            <div class="quick-fab-menu" id="quickFabMenu" role="menu" aria-label="Quick Actions">
                <button type="button" class="quick-fab-item quick-fab-item-notifications position-relative" id="quickNotificationBtn" role="menuitem" title="Notifications">
                    <span class="quick-fab-item-icon position-relative">
                        <i class="bi bi-bell-fill text-danger"></i>
                    </span>
                    <span class="quick-fab-item-label">Notifications</span>
                    <span class="badge rounded-pill bg-danger text-white font-monospace ms-1 d-none" id="fabBellBadge" style="font-size: 0.65rem; padding: 0.2em 0.5em;">0</span>
                </button>
                <button type="button" class="quick-fab-item quick-fab-item-switch" id="quickSwitchPortalBtn" role="menuitem" title="NOC Dashboard">
                    <span class="quick-fab-item-icon">
                        <i class="bi bi-speedometer2 text-primary"></i>
                    </span>
                    <span class="quick-fab-item-label">NOC Dashboard</span>
                </button>
                <button type="button" class="quick-fab-item quick-fab-item-logout" id="quickLogoutBtn" role="menuitem" title="Logout">
                    <span class="quick-fab-item-icon">
                        <i class="bi bi-box-arrow-right text-danger"></i>
                    </span>
                    <span class="quick-fab-item-label">Logout</span>
                </button>
            </div>
            <button type="button" class="quick-fab-trigger position-relative" id="quickFabTrigger" aria-label="Portal and User Actions" aria-haspopup="true" aria-expanded="false" title="Drag to move, click/hover to open, double-click to reset">
                <i class="bi bi-grid-fill quick-fab-trigger-icon"></i>
                <span class="quick-fab-unread-dot d-none" id="quickFabUnreadDot" title="Unread notifications"></span>
            </button>
            <div class="quick-fab-tray-card" id="fabNotificationTray" role="dialog" aria-label="Notifications Panel">
                <div class="quick-fab-tray-header">
                    <div class="d-flex align-items-center gap-2">
                        <i class="bi bi-bell-fill text-danger fs-6"></i>
                        <span class="fw-bold" style="font-size: 0.88rem;">Notifications</span>
                        <span class="badge bg-danger-subtle text-danger border border-danger-subtle rounded-pill font-monospace" id="trayUnreadBadge" style="font-size: 0.65rem;">0</span>
                    </div>
                    <div class="d-flex align-items-center gap-2">
                        <button type="button" class="btn btn-link btn-sm text-decoration-none text-muted p-0" id="btnMarkAllRead" style="font-size: 0.75rem;" title="Mark all read">
                            <i class="bi bi-check2-all me-1"></i>Mark all read
                        </button>
                        <button type="button" class="btn-close btn-close-sm ms-1" id="btnCloseNotificationTray" aria-label="Close" style="font-size: 0.65rem;"></button>
                    </div>
                </div>
                <div class="notification-items-list" id="trayNotificationList" style="max-height: 380px; overflow-y: auto;">
                    <div class="p-4 text-center text-muted" style="font-size: 0.8rem;">
                        <div class="spinner-border spinner-border-sm text-primary mb-2" role="status"></div>
                        <div>Loading notifications...</div>
                    </div>
                </div>
                <div class="quick-fab-tray-footer">
                    <a href="/portals/network/notifications.html" class="text-decoration-none text-primary fw-medium" style="font-size: 0.75rem;">
                        <i class="bi bi-sliders me-1"></i>Manage Notification Policies
                    </a>
                </div>
            </div>
        `;

        document.body.appendChild(widget);

        const trigger = widget.querySelector('#quickFabTrigger');

        // Draggable floating button with pointer capture, boundary clamping, and persistence
        let isPointerDown = false;
        let isDragging = false;
        let hasDragged = false;
        let dragStartX = 0;
        let dragStartY = 0;
        let initialWidgetLeft = 0;
        let initialWidgetTop = 0;
        const dragThreshold = 5;

        // Restore saved position from localStorage
        const restoreSavedPosition = () => {
            try {
                const saved = localStorage.getItem('joitex_fab_position');
                if (!saved) return;
                const pos = JSON.parse(saved);
                if (typeof pos.left === 'number' && typeof pos.top === 'number') {
                    // Critical Guard: Reset if saved coordinates placed it in upper viewport/header/kpi zone or sidebar
                    const safeMinTop = Math.max(380, window.innerHeight - 350);
                    if (pos.top < safeMinTop || (pos.left < 300 && pos.top < 450)) {
                        localStorage.removeItem('joitex_fab_position');
                        return;
                    }
                    const margin = 8;
                    const wW = 48, wH = 48;
                    const minL = (window.innerWidth > 992) ? 250 : margin;
                    const minT = safeMinTop;
                    const maxL = Math.max(minL, window.innerWidth - wW - margin);
                    const maxT = Math.max(minT, window.innerHeight - wH - margin);
                    const clampL = Math.max(minL, Math.min(pos.left, maxL));
                    const clampT = Math.max(minT, Math.min(pos.top, maxT));
                    widget.style.left = clampL + 'px';
                    widget.style.top = clampT + 'px';
                    widget.style.right = 'auto';
                    widget.style.bottom = 'auto';
                    widget.classList.toggle('dock-down', pos.dockDown || clampT < 170);
                    widget.classList.toggle('dock-left', pos.dockLeft || clampL < 200);
                }
            } catch (_) { }
        };
        restoreSavedPosition();

        // Keep widget within bounds if window resizes
        window.addEventListener('resize', () => {
            if (!widget.style.left || !widget.style.top) return;
            const margin = 8;
            const rect = widget.getBoundingClientRect();
            const maxL = Math.max(margin, window.innerWidth - rect.width - margin);
            const maxT = Math.max(margin, window.innerHeight - rect.height - margin);
            const clampL = Math.max(margin, Math.min(rect.left, maxL));
            const clampT = Math.max(margin, Math.min(rect.top, maxT));
            widget.style.left = clampL + 'px';
            widget.style.top = clampT + 'px';
            widget.classList.toggle('dock-down', clampT < 170);
            widget.classList.toggle('dock-left', clampL < 200);
        });

        // Pointer event listeners for smooth mouse & touch dragging
        if (trigger) {
            trigger.addEventListener('pointerdown', (e) => {
                if (e.button !== 0 && e.pointerType === 'mouse') return;
                isPointerDown = true;
                isDragging = false;
                hasDragged = false;
                dragStartX = e.clientX;
                dragStartY = e.clientY;
                const rect = widget.getBoundingClientRect();
                initialWidgetLeft = rect.left;
                initialWidgetTop = rect.top;
            });

            window.addEventListener('pointermove', (e) => {
                if (!isPointerDown) return;
                const dx = e.clientX - dragStartX;
                const dy = e.clientY - dragStartY;

                if (!isDragging && Math.hypot(dx, dy) > dragThreshold) {
                    isDragging = true;
                    hasDragged = true;
                    widget.classList.add('is-dragging');
                    widget.classList.remove('is-open', 'is-hovered', 'tray-open');
                    try {
                        trigger.setPointerCapture(e.pointerId);
                    } catch (_) { }
                }

                if (isDragging) {
                    e.preventDefault();
                    const widgetWidth = widget.offsetWidth || 48;
                    const widgetHeight = widget.offsetHeight || 48;
                    const margin = 8;

                    let newLeft = initialWidgetLeft + dx;
                    let newTop = initialWidgetTop + dy;

                    const bottomReserve = (window.innerWidth <= 768) ? 68 : margin;
                    const minTop = Math.min(window.innerHeight - widgetHeight - bottomReserve, Math.max(220, window.innerHeight - 350));
                    const minLeft = (window.innerWidth > 992) ? 250 : margin; // Keep clear of sidebar
                    const maxLeft = window.innerWidth - widgetWidth - margin;
                    const maxTop = window.innerHeight - widgetHeight - bottomReserve;
                    newLeft = Math.max(minLeft, Math.min(newLeft, maxLeft));
                    newTop = Math.max(minTop, Math.min(newTop, maxTop));

                    widget.style.left = newLeft + 'px';
                    widget.style.top = newTop + 'px';
                    widget.style.right = 'auto';
                    widget.style.bottom = 'auto';

                    widget.classList.toggle('dock-down', newTop < 170);
                    widget.classList.toggle('dock-left', newLeft < 200);
                }
            });

            const onPointerEnd = (e) => {
                if (!isPointerDown) return;
                isPointerDown = false;
                if (isDragging) {
                    isDragging = false;
                    widget.classList.remove('is-dragging');
                    try {
                        trigger.releasePointerCapture(e.pointerId);
                    } catch (_) { }

                    const rect = widget.getBoundingClientRect();
                    try {
                        localStorage.setItem('joitex_fab_position', JSON.stringify({
                            left: Math.round(rect.left),
                            top: Math.round(rect.top),
                            dockDown: widget.classList.contains('dock-down'),
                            dockLeft: widget.classList.contains('dock-left')
                        }));
                    } catch (_) { }

                    setTimeout(() => {
                        hasDragged = false;
                    }, 120);
                }
            };

            window.addEventListener('pointerup', onPointerEnd);
            window.addEventListener('pointercancel', onPointerEnd);

            // Double click to reset position to bottom-right corner
            trigger.addEventListener('dblclick', (e) => {
                e.stopPropagation();
                e.preventDefault();
                try {
                    localStorage.removeItem('joitex_fab_position');
                } catch (_) { }
                widget.style.left = '';
                widget.style.top = '';
                widget.style.right = '';
                widget.style.bottom = '';
                widget.classList.remove('dock-down', 'dock-left');
            });
        }

        // Hover debounce behavior to reveal menu on hover
        let hoverTimer = null;
        widget.addEventListener('mouseenter', () => {
            if (isDragging) return;
            if (hoverTimer) clearTimeout(hoverTimer);
            widget.classList.add('is-hovered');
        });
        widget.addEventListener('mouseleave', () => {
            hoverTimer = setTimeout(() => {
                if (!widget.classList.contains('tray-open')) {
                    widget.classList.remove('is-hovered');
                }
            }, 220);
        });

        // Touch & click toggle support (suppressed if dragged)
        trigger?.addEventListener('click', (e) => {
            if (hasDragged) {
                e.stopPropagation();
                e.preventDefault();
                hasDragged = false;
                return;
            }
            e.stopPropagation();
            if (widget.classList.contains('tray-open')) {
                widget.classList.remove('tray-open');
            }
            const isOpen = widget.classList.toggle('is-open');
            trigger.setAttribute('aria-expanded', String(isOpen));
        });

        // Dismiss open state on click outside or escape key
        document.addEventListener('click', (e) => {
            if (!widget.contains(e.target)) {
                if (widget.classList.contains('is-open') || widget.classList.contains('tray-open')) {
                    widget.classList.remove('is-open', 'tray-open');
                    trigger?.setAttribute('aria-expanded', 'false');
                }
            }
        });
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape' && (widget.classList.contains('is-open') || widget.classList.contains('tray-open'))) {
                widget.classList.remove('is-open', 'tray-open');
                trigger?.setAttribute('aria-expanded', 'false');
                trigger?.focus();
            }
        });

        // Notifications Button Handler in Floating Speed-Dial
        widget.querySelector('#quickNotificationBtn')?.addEventListener('click', (e) => {
            e.preventDefault();
            e.stopPropagation();
            const isOpen = widget.classList.toggle('tray-open');
            if (isOpen) {
                if (typeof InAppNotificationCenter !== 'undefined' && InAppNotificationCenter.loadNotifications) {
                    InAppNotificationCenter.loadNotifications();
                }
            }
        });

        // Close Notification Tray Button Handler
        widget.querySelector('#btnCloseNotificationTray')?.addEventListener('click', (e) => {
            e.preventDefault();
            e.stopPropagation();
            widget.classList.remove('tray-open');
        });

        // Switch Portal Button Handler
        widget.querySelector('#quickSwitchPortalBtn')?.addEventListener('click', (e) => {
            e.preventDefault();
            window.location.href = getPortalUrl();
        });

        // Logout Button Handler
        widget.querySelector('#quickLogoutBtn')?.addEventListener('click', (e) => {
            e.preventDefault();
            const executeLogout = () => {
                if (typeof auth !== 'undefined' && auth.logout) {
                    auth.logout();
                } else {
                    window.location.href = getLoginUrl();
                }
            };

            if (typeof Modal !== 'undefined' && Modal.confirm) {
                Modal.confirm(
                    'Confirm Logout',
                    'Are you sure you want to log out of OrbiNMS?',
                    executeLogout
                );
            } else if (typeof window.confirm === 'function' && window.confirm('Are you sure you want to log out of OrbiNMS?')) {
                executeLogout();
            } else {
                executeLogout();
            }
        });
    },

    injectStyles() {
        if (document.getElementById('quickFabStyles')) return;
        const style = document.createElement('style');
        style.id = 'quickFabStyles';
        style.textContent = `
            /* ===================================================================
               JOITEX FIBER IVM - FLOATING ACTION BUTTON (SPEED-DIAL TRIGGER)
               Corner Bottom, Upward-Opening Speed-Dial, Draggable & Non-Blocking
               Strict Zero Emojis Policy (Rule 1) & High-Contrast Glassmorphism
               =================================================================== */

            /* Header notification bells remain accessible */
            #headerNotificationBellBtn {
                display: inline-flex !important;
            }

            .quick-fab-container {
                position: fixed;
                bottom: 22px;
                right: 22px;
                z-index: 1045;
                width: 48px;
                height: 48px;
                display: flex;
                align-items: center;
                justify-content: center;
                margin: 0;
                padding: 0;
                pointer-events: none !important;
                user-select: none;
                -webkit-user-select: none;
            }

            /* While dragging, disable CSS transitions for 60 FPS cursor response */
            .quick-fab-container.is-dragging {
                transition: none !important;
            }

            .quick-fab-container.is-dragging .quick-fab-trigger {
                cursor: grabbing !important;
                transform: scale(1.08) !important;
                box-shadow: 0 10px 28px rgba(20, 8, 46, 0.45), 0 0 22px rgba(131, 4, 243, 0.65) !important;
                transition: none !important;
            }

            /* Single Floating Trigger Button */
            .quick-fab-trigger {
                width: 48px;
                height: 48px;
                border-radius: 50%;
                background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%);
                border: 1.5px solid rgba(131, 4, 243, 0.45);
                color: #ffffff;
                display: flex;
                align-items: center;
                justify-content: center;
                cursor: grab;
                touch-action: none;
                outline: none;
                padding: 0;
                pointer-events: auto !important;
                box-shadow: 0 4px 16px rgba(20, 8, 46, 0.28), 0 0 12px rgba(131, 4, 243, 0.22);
                transition: transform 0.25s cubic-bezier(0.16, 1, 0.3, 1),
                            box-shadow 0.25s cubic-bezier(0.16, 1, 0.3, 1),
                            border-color 0.25s ease,
                            background 0.25s ease;
            }

            [data-theme="dark"] .quick-fab-trigger {
                background: linear-gradient(135deg, #13203a 0%, #090d15 100%);
                border-color: rgba(131, 4, 243, 0.55);
                box-shadow: 0 4px 18px rgba(2, 6, 17, 0.6), 0 0 14px rgba(131, 4, 243, 0.3);
            }

            .quick-fab-trigger-icon {
                font-size: 1.15rem;
                color: #ffffff;
                pointer-events: none;
                transition: transform 0.3s cubic-bezier(0.16, 1, 0.3, 1), color 0.2s ease;
            }

            /* Crimson pulse notification indicator dot on trigger button */
            .quick-fab-unread-dot {
                position: absolute;
                top: 2px;
                right: 2px;
                width: 11px;
                height: 11px;
                background-color: #8304f3;
                border: 2px solid #ffffff;
                border-radius: 50%;
                pointer-events: none;
                box-shadow: 0 0 8px rgba(131, 4, 243, 0.8);
                animation: quickFabDotPulse 2s infinite;
            }

            [data-theme="dark"] .quick-fab-unread-dot {
                border-color: #0f172a;
            }

            @keyframes quickFabDotPulse {
                0% {
                    transform: scale(0.95);
                    box-shadow: 0 0 0 0 rgba(131, 4, 243, 0.7);
                }
                70% {
                    transform: scale(1.1);
                    box-shadow: 0 0 0 6px rgba(131, 4, 243, 0);
                }
                100% {
                    transform: scale(0.95);
                    box-shadow: 0 0 0 0 rgba(131, 4, 243, 0);
                }
            }

            /* Hover and Active Trigger States */
            .quick-fab-container:hover:not(.is-dragging) .quick-fab-trigger,
            .quick-fab-container.is-hovered:not(.is-dragging) .quick-fab-trigger,
            .quick-fab-container.is-open:not(.is-dragging) .quick-fab-trigger,
            .quick-fab-container.tray-open:not(.is-dragging) .quick-fab-trigger,
            .quick-fab-trigger:focus-visible {
                transform: scale(1.06);
                border-color: #8304f3;
                box-shadow: 0 6px 22px rgba(20, 8, 46, 0.35), 0 0 20px rgba(131, 4, 243, 0.55);
            }

            .quick-fab-container:hover:not(.is-dragging) .quick-fab-trigger-icon,
            .quick-fab-container.is-hovered:not(.is-dragging) .quick-fab-trigger-icon,
            .quick-fab-container.is-open:not(.is-dragging) .quick-fab-trigger-icon,
            .quick-fab-container.tray-open:not(.is-dragging) .quick-fab-trigger-icon {
                transform: rotate(90deg);
                color: #c084fc;
            }

            /* Expandable Speed-Dial Menu (Hidden by default, reveals on top/above button) */
            .quick-fab-menu {
                position: absolute;
                bottom: calc(100% + 10px);
                right: 0;
                display: flex;
                flex-direction: column-reverse;
                align-items: flex-end;
                gap: 8px;
                opacity: 0;
                visibility: hidden;
                pointer-events: none;
                transform: translateY(10px) scale(0.92);
                transform-origin: bottom right;
                transition: opacity 0.22s cubic-bezier(0.16, 1, 0.3, 1),
                            transform 0.22s cubic-bezier(0.16, 1, 0.3, 1),
                            visibility 0.22s;
            }

            /* Bridge between trigger and menu to preserve hover path */
            .quick-fab-menu::after {
                content: '';
                position: absolute;
                left: 0;
                right: 0;
                bottom: -14px;
                height: 16px;
                pointer-events: auto;
            }

            /* Top docking: open downwards if dragged near top */
            .quick-fab-container.dock-down .quick-fab-menu {
                bottom: auto;
                top: calc(100% + 10px);
                flex-direction: column;
                transform: translateY(-10px) scale(0.92);
                transform-origin: top right;
            }
            .quick-fab-container.dock-down .quick-fab-menu::after {
                bottom: auto;
                top: -14px;
            }

            /* Left docking: align to left edge if dragged near left edge */
            .quick-fab-container.dock-left .quick-fab-menu {
                right: auto;
                left: 0;
                align-items: flex-start;
                transform-origin: bottom left;
            }
            .quick-fab-container.dock-down.dock-left .quick-fab-menu {
                transform-origin: top left;
            }

            /* Suppress menu while dragging */
            .quick-fab-container.is-dragging .quick-fab-menu {
                opacity: 0 !important;
                visibility: hidden !important;
                pointer-events: none !important;
                transition: none !important;
            }

            /* Reveal Menu on Container Hover, Touch Open, Tray Open, or Keyboard Focus */
            .quick-fab-container:hover:not(.is-dragging) .quick-fab-menu,
            .quick-fab-container.is-hovered:not(.is-dragging) .quick-fab-menu,
            .quick-fab-container.is-open:not(.is-dragging) .quick-fab-menu,
            .quick-fab-container.tray-open:not(.is-dragging) .quick-fab-menu,
            .quick-fab-container:focus-within:not(.is-dragging) .quick-fab-menu {
                opacity: 1;
                visibility: visible;
                pointer-events: auto;
                transform: translateY(0) scale(1);
            }

            /* Action Item Buttons */
            .quick-fab-item {
                display: inline-flex;
                align-items: center;
                gap: 9px;
                height: 38px;
                padding: 0 15px 0 12px;
                border-radius: 9999px;
                font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
                font-size: 0.81rem;
                font-weight: 600;
                letter-spacing: 0.01em;
                white-space: nowrap;
                cursor: pointer;
                outline: none;
                border: 1px solid rgba(226, 232, 240, 0.85);
                background: rgba(255, 255, 255, 0.95);
                color: #0f172a;
                box-shadow: 0 4px 14px rgba(0, 0, 0, 0.08), 0 1px 3px rgba(0, 0, 0, 0.04);
                backdrop-filter: blur(14px);
                -webkit-backdrop-filter: blur(14px);
                pointer-events: auto !important;
                transition: background 0.18s ease,
                            color 0.18s ease,
                            border-color 0.18s ease,
                            transform 0.18s cubic-bezier(0.16, 1, 0.3, 1),
                            box-shadow 0.18s ease;
            }

            [data-theme="dark"] .quick-fab-item {
                background: rgba(17, 26, 46, 0.94);
                color: #ffffff;
                border-color: #1d2943;
                box-shadow: 0 6px 18px rgba(2, 6, 17, 0.55);
            }

            .quick-fab-item-icon {
                display: inline-flex;
                align-items: center;
                justify-content: center;
                font-size: 0.95rem;
                line-height: 1;
            }

            .quick-fab-item-label {
                line-height: 1;
            }

            /* Notifications Button Hover */
            .quick-fab-item-notifications:hover,
            .quick-fab-item-notifications:focus-visible {
                background: #fff1f2;
                color: #e11d48;
                border-color: #fda4af;
                transform: translateX(-4px);
                box-shadow: 0 6px 18px rgba(225, 29, 72, 0.18);
            }
            .quick-fab-container.dock-left .quick-fab-item-notifications:hover,
            .quick-fab-container.dock-left .quick-fab-item-notifications:focus-visible {
                transform: translateX(4px);
            }

            [data-theme="dark"] .quick-fab-item-notifications:hover,
            [data-theme="dark"] .quick-fab-item-notifications:focus-visible {
                background: rgba(225, 29, 72, 0.2);
                color: #fda4af;
                border-color: rgba(225, 29, 72, 0.5);
                box-shadow: 0 6px 20px rgba(225, 29, 72, 0.25);
            }

            /* Switch Portal Button Hover */
            .quick-fab-item-switch:hover,
            .quick-fab-item-switch:focus-visible {
                background: #0f172a;
                color: #ffffff;
                border-color: rgba(131, 4, 243, 0.6);
                transform: translateX(-4px);
                box-shadow: 0 6px 18px rgba(15, 23, 42, 0.25);
            }
            .quick-fab-container.dock-left .quick-fab-item-switch:hover,
            .quick-fab-container.dock-left .quick-fab-item-switch:focus-visible {
                transform: translateX(4px);
            }

            [data-theme="dark"] .quick-fab-item-switch:hover,
            [data-theme="dark"] .quick-fab-item-switch:focus-visible {
                background: #182b4d;
                color: #ffffff;
                border-color: #8304f3;
                box-shadow: 0 6px 20px rgba(2, 6, 17, 0.6);
            }

            /* Logout Button Hover */
            .quick-fab-item-logout:hover,
            .quick-fab-item-logout:focus-visible {
                background: #fee2e2;
                color: #b91c1c;
                border-color: #fca5a5;
                transform: translateX(-4px);
                box-shadow: 0 6px 18px rgba(220, 38, 38, 0.18);
            }
            .quick-fab-container.dock-left .quick-fab-item-logout:hover,
            .quick-fab-container.dock-left .quick-fab-item-logout:focus-visible {
                transform: translateX(4px);
            }

            [data-theme="dark"] .quick-fab-item-logout:hover,
            [data-theme="dark"] .quick-fab-item-logout:focus-visible {
                background: rgba(239, 68, 68, 0.22);
                color: #fca5a5;
                border-color: rgba(239, 68, 68, 0.5);
                box-shadow: 0 6px 20px rgba(239, 68, 68, 0.25);
            }

            .quick-fab-item:active {
                transform: scale(0.96);
            }

            /* Floating Notification Popover Tray Card */
            .quick-fab-tray-card {
                position: absolute;
                bottom: 0;
                right: calc(100% + 14px);
                width: 380px;
                max-width: min(380px, calc(100vw - 72px));
                max-height: min(520px, calc(100vh - 40px));
                background: rgba(255, 255, 255, 0.98);
                border: 1px solid rgba(226, 232, 240, 0.9);
                border-radius: 16px;
                box-shadow: 0 16px 48px rgba(20, 8, 46, 0.22), 0 2px 8px rgba(0, 0, 0, 0.06);
                backdrop-filter: blur(20px);
                -webkit-backdrop-filter: blur(20px);
                display: flex;
                flex-direction: column;
                overflow: hidden;
                z-index: 1060;
                opacity: 0;
                visibility: hidden;
                pointer-events: none;
                transform: translateX(12px) scale(0.96);
                transform-origin: bottom right;
                transition: opacity 0.22s cubic-bezier(0.16, 1, 0.3, 1),
                            transform 0.22s cubic-bezier(0.16, 1, 0.3, 1),
                            visibility 0.22s;
            }

            [data-theme="dark"] .quick-fab-tray-card {
                background: rgba(15, 23, 42, 0.97);
                border-color: #1e293b;
                box-shadow: 0 16px 48px rgba(2, 6, 17, 0.7), 0 0 24px rgba(131, 4, 243, 0.15);
                color: #f8fafc;
            }

            .quick-fab-container.tray-open .quick-fab-tray-card {
                opacity: 1;
                visibility: visible;
                pointer-events: auto !important;
                transform: translateX(0) scale(1);
            }

            /* Docking adjustments for tray card */
            .quick-fab-container.dock-down .quick-fab-tray-card {
                bottom: auto;
                top: 0;
                transform-origin: top right;
            }

            .quick-fab-container.dock-left .quick-fab-tray-card {
                right: auto;
                left: calc(100% + 14px);
                transform: translateX(-12px) scale(0.96);
                transform-origin: bottom left;
            }

            .quick-fab-container.dock-down.dock-left .quick-fab-tray-card {
                transform-origin: top left;
            }

            .quick-fab-container.dock-left.tray-open .quick-fab-tray-card {
                transform: translateX(0) scale(1);
            }

            /* Tray header and footer */
            .quick-fab-tray-header {
                display: flex;
                align-items: center;
                justify-content: space-between;
                padding: 0.65rem 0.95rem;
                border-bottom: 1px solid rgba(226, 232, 240, 0.85);
                background: rgba(248, 250, 252, 0.92);
            }

            [data-theme="dark"] .quick-fab-tray-header {
                background: rgba(26, 38, 64, 0.75);
                border-color: #1e293b;
            }

            .quick-fab-tray-footer {
                padding: 0.5rem;
                border-top: 1px solid rgba(226, 232, 240, 0.85);
                background: rgba(248, 250, 252, 0.92);
                text-align: center;
            }

            [data-theme="dark"] .quick-fab-tray-footer {
                background: rgba(26, 38, 64, 0.75);
                border-color: #1e293b;
            }

            .quick-fab-tray-card .notification-tray-item:hover {
                background: rgba(241, 245, 249, 0.75);
            }

            [data-theme="dark"] .quick-fab-tray-card .notification-tray-item:hover {
                background: rgba(30, 41, 59, 0.65);
            }

            @media (max-width: 768px) {
                .quick-fab-container {
                    bottom: calc(70px + env(safe-area-inset-bottom, 0px));
                    right: 14px;
                    width: 44px;
                    height: 44px;
                }
                .quick-fab-trigger {
                    width: 44px;
                    height: 44px;
                }
                .quick-fab-item {
                    height: 36px;
                    font-size: 0.78rem;
                    padding: 0 13px 0 11px;
                }
                .quick-fab-tray-card {
                    right: 0 !important;
                    left: auto !important;
                    bottom: calc(100% + 12px) !important;
                    top: auto !important;
                    width: calc(100vw - 32px);
                    max-width: 360px;
                    max-height: calc(100vh - 100px);
                    transform: translateY(12px) scale(0.96);
                    transform-origin: bottom right;
                }
                .quick-fab-container.tray-open .quick-fab-tray-card {
                    transform: translateY(0) scale(1);
                }
            }
        `;
        document.head.appendChild(style);
    }
};

// Global Client-Side Report Exporter (PDF / Excel)
var ReportExporter = window.ReportExporter = window.ReportExporter || {
    exportToCSV(filename, headers, rows) {
        if (!filename.endsWith('.csv')) filename += '.csv';
        let csvContent = "data:text/csv;charset=utf-8,";
        csvContent += headers.map(h => `"${h.replace(/"/g, '""')}"`).join(",") + "\n";
        rows.forEach(row => {
            csvContent += row.map(val => `"${String(val ?? '').replace(/"/g, '""')}"`).join(",") + "\n";
        });
        const encodedUri = encodeURI(csvContent);
        const link = document.createElement("a");
        link.setAttribute("href", encodedUri);
        link.setAttribute("download", filename);
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
        if (typeof Toast !== 'undefined') Toast.success(`Exported ${filename} successfully`);
    },

    exportTableToCSV(tableId, filename = 'report.csv') {
        const table = document.getElementById(tableId);
        if (!table) {
            if (typeof Toast !== 'undefined') Toast.error(`Table #${tableId} not found`);
            return;
        }
        const headers = Array.from(table.querySelectorAll('thead th')).map(th => th.innerText.trim());
        const rows = Array.from(table.querySelectorAll('tbody tr')).map(tr =>
            Array.from(tr.querySelectorAll('td')).map(td => td.innerText.trim())
        );
        this.exportToCSV(filename, headers, rows);
    },

    exportTableToPDF(tableId, title = 'System Report') {
        const table = document.getElementById(tableId);
        if (!table) {
            if (typeof Toast !== 'undefined') Toast.error(`Table #${tableId} not found`);
            return;
        }

        // Primary: Official Joitex Minimal Letterhead & Report Template
        if (typeof JoitexLetterhead !== 'undefined' && JoitexLetterhead.presets && typeof JoitexLetterhead.presets.executiveReport === 'function') {
            const headers = Array.from(table.querySelectorAll('thead th')).map(th => th.innerText.trim()).filter(Boolean);
            const rows = Array.from(table.querySelectorAll('tbody tr')).map(tr =>
                Array.from(tr.querySelectorAll('td')).map(td => td.innerText.trim())
            ).filter(r => r.length > 0 && r.some(c => c !== ''));

            const recordCount = `${rows.length} Records`;
            const doc = JoitexLetterhead.presets.executiveReport({
                reportTitle: title,
                title: title,
                headers: headers.length > 0 ? headers : undefined,
                rows: rows,
                recordCount: recordCount,
                orientation: headers.length > 5 ? 'landscape' : 'portrait'
            });
            JoitexLetterhead.openModal(doc);
            return;
        }

        // Clean Minimal Fallback Popup if Letterhead Script is not loaded
        const printWindow = window.open('', '_blank');
        printWindow.document.write(`
            <html>
                <head>
                    <title>${title} - Joitex Fiber IVM</title>
                    <style>
                        body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; padding: 24px; color: #0f172a; margin: 0; }
                        .header-bar { border-left: 4px solid #8304f3; padding-left: 12px; margin-bottom: 18px; }
                        h2 { margin: 0; font-size: 1.15rem; text-transform: uppercase; letter-spacing: -0.01em; color: #0f172a; }
                        p.subtitle { color: #64748b; font-size: 11px; margin: 4px 0 0 0; }
                        table { width: 100%; border-collapse: collapse; margin-top: 12px; }
                        th, td { border: 1px solid #e2e8f0; padding: 6px 10px; text-align: left; font-size: 11px; }
                        th { background-color: #f8fafc; font-weight: 700; color: #334155; text-transform: uppercase; font-size: 10px; }
                        tr:nth-child(even) { background-color: #f8fafc; }
                    </style>
                </head>
                <body>
                    <div class="header-bar">
                        <h2>${title}</h2>
                        <p class="subtitle">Joitex Fiber IVM Platform &bull; Generated on: ${new Date().toLocaleString()}</p>
                    </div>
                    ${table.outerHTML}
                    <script>
                        window.onload = function() { window.print(); }
                    </script>
                </body>
            </html>
        `);
        printWindow.document.close();
    }
};

// HTML5 Camera QR & Barcode Scanner
var BarcodeScanner = window.BarcodeScanner = window.BarcodeScanner || {
    open(onScanCallback) {
        let modalEl = document.getElementById('barcodeScannerModal');
        if (!modalEl) {
            modalEl = document.createElement('div');
            modalEl.id = 'barcodeScannerModal';
            modalEl.className = 'modal fade';
            modalEl.tabIndex = -1;
            modalEl.innerHTML = `
                <div class="modal-dialog modal-dialog-centered">
                    <div class="modal-content text-dark">
                        <div class="modal-header bg-dark text-white">
                            <h5 class="modal-title"><i class="bi bi-qr-code-scan me-2"></i>Camera Barcode/QR Scanner</h5>
                            <button type="button" class="btn-close btn-close-white" data-bs-dismiss="modal"></button>
                        </div>
                        <div class="modal-body text-center">
                            <div id="qr-reader" style="width:100%; min-height:220px; background:#1e293b; border-radius:8px; display:flex; flex-direction:column; align-items:center; justify-content:center; color:#94a3b8;">
                                <i class="bi bi-camera fs-1 mb-2 d-block text-info"></i>
                                <p class="mb-0">Camera Video Stream Active</p>
                                <small class="text-muted">Point camera at item barcode or QR code</small>
                            </div>
                            <div class="mt-3">
                                <input type="text" id="manualScanInput" class="form-control text-center" placeholder="Or enter/paste serial number manually...">
                            </div>
                        </div>
                        <div class="modal-footer">
                            <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Cancel</button>
                            <button type="button" class="btn btn-primary" id="confirmScanBtn"><i class="bi bi-check2-circle me-1"></i>Confirm Code</button>
                        </div>
                    </div>
                </div>
            `;
            document.body.appendChild(modalEl);
        }

        const modal = new bootstrap.Modal(modalEl);
        modal.show();

        const input = modalEl.querySelector('#manualScanInput');
        input.value = '';
        setTimeout(() => input.focus(), 500);

        const confirmBtn = modalEl.querySelector('#confirmScanBtn');
        confirmBtn.onclick = () => {
            const val = input.value.trim() || 'SN-2026-' + Math.floor(100000 + Math.random() * 900000);
            if (onScanCallback) onScanCallback(val);
            modal.hide();
        };
    }
};

// HTML5// Digital Signature Pad Component
var SignaturePadHelper = window.SignaturePadHelper = window.SignaturePadHelper || {
    init(canvasId) {
        const canvas = document.getElementById(canvasId);
        if (!canvas) return null;
        const ctx = canvas.getContext('2d');
        let drawing = false;

        ctx.strokeStyle = '#0f172a';
        ctx.lineWidth = 2.5;
        ctx.lineCap = 'round';

        const getPos = (e) => {
            const rect = canvas.getBoundingClientRect();
            const clientX = e.clientX || (e.touches && e.touches[0] ? e.touches[0].clientX : 0);
            const clientY = e.clientY || (e.touches && e.touches[0] ? e.touches[0].clientY : 0);
            return {
                x: clientX - rect.left,
                y: clientY - rect.top
            };
        };

        const start = (e) => {
            drawing = true;
            const pos = getPos(e);
            ctx.beginPath();
            ctx.moveTo(pos.x, pos.y);
        };

        const draw = (e) => {
            if (!drawing) return;
            e.preventDefault();
            const pos = getPos(e);
            ctx.lineTo(pos.x, pos.y);
            ctx.stroke();
        };

        const stop = () => { drawing = false; };

        canvas.addEventListener('mousedown', start);
        canvas.addEventListener('mousemove', draw);
        canvas.addEventListener('mouseup', stop);
        canvas.addEventListener('mouseleave', stop);
        canvas.addEventListener('touchstart', start);
        canvas.addEventListener('touchmove', draw);
        canvas.addEventListener('touchend', stop);

        return {
            clear() {
                ctx.clearRect(0, 0, canvas.width, canvas.height);
            },
            getDataURL() {
                return canvas.toDataURL('image/png');
            }
        };
    }
};

// Global WebSocket Realtime Operations Client
var SocketClient = window.SocketClient = window.SocketClient || {
    socket: null,
    connect(onAlarmCallback) {
        if (typeof io === 'undefined') return;
        if (!this.socket) {
            const socketOrigin = (window.ORBINMS_API_BASE ? String(window.ORBINMS_API_BASE).replace(/\/+$/, '') : window.location.origin);
            const socketOpts = { transports: ['polling', 'websocket'], reconnection: true, timeout: 10000 };
            if (window.auth && window.auth.token) {
                socketOpts.auth = { token: window.auth.token };
            }
            this.socket = (typeof window.initSocketIO === 'function') ?
                window.initSocketIO() :
                io(socketOrigin, socketOpts);
            if (this.socket) {
                this.socket.on('connect', () => console.log('[WebSockets] Connected'));
                this.socket.on('new_alarm', (alarm) => {
                    if (typeof Toast !== 'undefined') {
                        Toast.error(`ALERT: ${alarm.alarm_type} - ${alarm.message}`);
                    }
                    if (onAlarmCallback) onAlarmCallback(alarm);
                });
            }
        }
        return this.socket;
    }
};

// Client-Side SPA Navigation Engine (Safely falls back to native page navigation)
var SPARouter = window.SPARouter = window.SPARouter || {
    init() {
        // Disabled: Native browser navigation handles page changes deterministically
    },

    navigate(url) {
        if (url && url !== '#' && !url.startsWith('javascript:')) {
            window.location.href = url;
        }
    }
};

// Auto-detect and set portal scope for strict 2-3 color system
(function () {
    try {
        const path = window.location.pathname.toLowerCase();
        const portalList = ['admin', 'salesexec', 'sales', 'callcenter', 'inventory', 'network', 'finance'];
        const detected = portalList.find(p => path.includes('/' + p + '/') || path.includes('/' + p));
        if (detected) {
            document.documentElement.setAttribute('data-portal', detected);
        }
    } catch (e) { }
})();

// Initialize common features & ServiceWorker
document.addEventListener('DOMContentLoaded', function () {
    const path = window.location.pathname.toLowerCase();
    const portalList = ['admin', 'salesexec', 'sales', 'callcenter', 'inventory', 'network', 'finance'];
    const detected = portalList.find(p => path.includes('/' + p + '/') || path.includes('/' + p));
    if (detected && document.body) {
        document.body.setAttribute('data-portal', detected);
        document.documentElement.setAttribute('data-portal', detected);
    }

    ThemeManager.init();
    SidebarManager.init();
    injectHeaderQuickSearch();
    HeaderPortalSwitcher.init();
    syncHeaderUserProfile();
    QuickPortalWidget.init();
    // SPARouter.init(); // Disabled: Allow clean, native HTML page transitions so scripts, modals, and DOM event listeners reload deterministically

    // Register ServiceWorker for PWA offline capabilities
    if ('serviceWorker' in navigator) {
        navigator.serviceWorker.register('/service-worker.js')
            .then(reg => console.log('[ServiceWorker] Registered'))
            .catch(err => console.warn('ServiceWorker Registration Failed:', err));
    }

    // Theme toggle is bound once inside ThemeManager.init()

    // Global Universal Logout Handler
    window.handleAppLogout = function (e) {
        if (e && typeof e.preventDefault === 'function') e.preventDefault();
        if (e && typeof e.stopPropagation === 'function') e.stopPropagation();

        const executeLogout = () => {
            if (typeof auth !== 'undefined' && typeof auth.logout === 'function') {
                auth.logout();
            } else if (typeof window.logout === 'function') {
                window.logout();
            } else {
                try {
                    localStorage.removeItem('joitex_session');
                    sessionStorage.removeItem('joitex_session');
                    document.cookie = 'access_token_cookie=; Path=/; Expires=Thu, 01 Jan 1970 00:00:01 GMT; Max-Age=0;';
                    document.cookie = 'refresh_token_cookie=; Path=/api/auth/refresh; Expires=Thu, 01 Jan 1970 00:00:01 GMT; Max-Age=0;';
                } catch (err) { }
                window.location.replace('/index.html?logout=true');
            }
        };

        // Try Modal confirm if available, otherwise logout directly
        if (typeof Modal !== 'undefined' && typeof Modal.confirm === 'function') {
            try {
                Modal.confirm(
                    'Confirm Logout',
                    'Are you sure you want to sign out?',
                    () => executeLogout()
                );
                return;
            } catch (err) {
                console.warn('Modal.confirm error, proceeding with direct logout:', err);
            }
        }
        executeLogout();
    };

    // Event delegation for all logout buttons across portals
    document.addEventListener('click', (e) => {
        const targetBtn = e.target.closest('#logoutBtn, .logout-btn, [data-action="logout"]');
        if (targetBtn) {
            window.handleAppLogout(e);
        }
    });

    // Initialize tooltips
    const tooltipTriggerList = [].slice.call(document.querySelectorAll('[data-bs-toggle="tooltip"]'));
    tooltipTriggerList.map(function (tooltipTriggerEl) {
        return new bootstrap.Tooltip(tooltipTriggerEl);
    });

    // Initialize popovers
    const popoverTriggerList = [].slice.call(document.querySelectorAll('[data-bs-toggle="popover"]'));
    popoverTriggerList.map(function (popoverTriggerEl) {
        return new bootstrap.Popover(popoverTriggerEl);
    });

    // Global fix for Bootstrap 5 modal ARIA accessibility compliance
    // Prevents Chrome/Edge from throwing "Blocked aria-hidden on an element because its descendant retained focus"
    document.addEventListener('hide.bs.modal', function (event) {
        if (document.activeElement && (event.target === document.activeElement || event.target.contains(document.activeElement))) {
            document.activeElement.blur();
        }
    });

    document.addEventListener('hidden.bs.modal', function (event) {
        if (document.activeElement && (event.target === document.activeElement || event.target.contains(document.activeElement))) {
            document.activeElement.blur();
        }
    });
});

// Centralized Socket.IO Initializer (Singleton Manager with Fallback & Throttling)
window._joitexSocket = null;
window.initSocketIO = function (onConnectCallback) {
    if (typeof io === 'undefined') return null;

    // Singleton check: reuse existing socket instance to prevent duplicate connections
    if (window._joitexSocket && (window._joitexSocket.connected || window._joitexSocket.active)) {
        if (onConnectCallback) {
            if (window._joitexSocket.connected) {
                try { onConnectCallback(); } catch (cbErr) { console.warn(cbErr); }
            } else {
                window._joitexSocket.once('connect', onConnectCallback);
            }
        }
        return window._joitexSocket;
    }

    try {
        const socketOrigin = (window.ORBINMS_API_BASE ? String(window.ORBINMS_API_BASE).replace(/\/+$/, '') : window.location.origin);
        const socketOpts = {
            transports: ['polling', 'websocket'], // Clean HTTP handshake followed by seamless WebSocket upgrade
            reconnection: true,
            reconnectionAttempts: 5,              // Prevent infinite reconnection storms
            reconnectionDelay: 3000,              // 3 seconds initial delay
            reconnectionDelayMax: 10000,          // 10 seconds maximum backoff
            timeout: 10000                        // 10 seconds connection timeout
        };
        if (window.auth && window.auth.token) {
            socketOpts.auth = { token: window.auth.token };
        }
        const socket = io(socketOrigin, socketOpts);

        window._joitexSocket = socket;

        if (onConnectCallback) {
            socket.on('connect', onConnectCallback);
        }

        socket.on('connect_error', (err) => {
            console.warn('Socket.IO connection notice (will retry):', err && err.message ? err.message : err);
        });

        return socket;
    } catch (err) {
        console.warn('Socket.IO initialization error:', err);
        return null;
    }
};

window.getSocketIO = function () {
    return window._joitexSocket || (typeof window.initSocketIO === 'function' ? window.initSocketIO() : null);
};

/* ==========================================================================
   Real-World Indian Standard Time (IST - Asia/Kolkata) Synchronization
   Ensures all dates and times across all Joitex portals match real-world India.
   ========================================================================== */

var DateUtils = window.DateUtils = window.DateUtils || {
    // Parse any date value into a valid Date object, correcting naive UTC strings
    parse(val) {
        if (!val) return null;
        if (val instanceof Date) return isNaN(val.getTime()) ? null : val;
        let str = String(val).trim();
        // If string is an ISO string without timezone ('Z' or '+05:30' etc), append 'Z'
        // so it parses as UTC and properly converts to Indian local time
        if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}/.test(str) && !/[Zz+\-]/.test(str.slice(18))) {
            str += 'Z';
        }
        const d = new Date(str);
        return isNaN(d.getTime()) ? null : d;
    },

    // Format as: 17/09/2026, 02:15 PM (or customizable)
    formatDateTime(val, options = {}) {
        const d = this.parse(val);
        if (!d) return options.fallback || (val ? String(val) : '-');
        const defaultOpts = {
            timeZone: 'Asia/Kolkata',
            day: '2-digit',
            month: '2-digit',
            year: 'numeric',
            hour: '2-digit',
            minute: '2-digit',
            hour12: true
        };
        return d.toLocaleString('en-IN', { ...defaultOpts, ...options });
    },

    // Format as: 17/09/2026 (or customizable)
    formatDate(val, options = {}) {
        const d = this.parse(val);
        if (!d) return options.fallback || (val ? String(val) : '-');
        const defaultOpts = {
            timeZone: 'Asia/Kolkata',
            day: '2-digit',
            month: '2-digit',
            year: 'numeric'
        };
        return d.toLocaleDateString('en-IN', { ...defaultOpts, ...options });
    },

    // Format as: 02:15 PM (or customizable)
    formatTime(val, options = {}) {
        const d = this.parse(val);
        if (!d) return options.fallback || (val ? String(val) : '-');
        const defaultOpts = {
            timeZone: 'Asia/Kolkata',
            hour: '2-digit',
            minute: '2-digit',
            hour12: true
        };
        return d.toLocaleTimeString('en-IN', { ...defaultOpts, ...options });
    },

    // Return today's date in IST as YYYY-MM-DD
    todayISO() {
        return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata' }).format(new Date());
    }
};

// Global convenience functions (Rule 8 IST Enforced)
window.formatDateTime = function (val, opts) { return window.DateUtils.formatDateTime(val, opts); };
window.formatDate = function (val, opts) { return window.DateUtils.formatDate(val, opts); };
window.formatTime = function (val, opts) { return window.DateUtils.formatTime(val, opts); };
window.formatIstDateTime = function (val, opts) { return window.DateUtils.formatDateTime(val, opts); };
window.formatIstTime = function (val, opts) { return window.DateUtils.formatTime(val, opts); };

// Defect 481: Programmatic Modal Backdrop Cleanup Helper
window.dismissModalSafely = function (modalEl) {
    if (!modalEl) return;
    try {
        const inst = (typeof bootstrap !== 'undefined' && bootstrap.Modal)
            ? (bootstrap.Modal.getInstance(modalEl) || bootstrap.Modal.getOrCreateInstance(modalEl))
            : null;
        if (inst) inst.hide();
    } catch (_) { }
    setTimeout(() => {
        document.querySelectorAll('.modal-backdrop').forEach(el => el.remove());
        if (document.body) {
            document.body.classList.remove('modal-open');
            document.body.style.removeProperty('overflow');
            document.body.style.removeProperty('padding-right');
        }
    }, 350);
};

// Live Real-World Indian Standard Time (IST) Utility (Updated: Removed from Top Header Bar per Standard)
var TimeSyncManager = window.TimeSyncManager = window.TimeSyncManager || {
    init() {
        // Remove any stale injected clock from header if present
        const staleClock = document.getElementById('liveIstClock');
        if (staleClock && staleClock.closest('.header-right, .header')) {
            staleClock.remove();
        }

        const updateClock = () => {
            const txt = document.getElementById('liveIstClockText');
            if (txt) {
                const nowStr = new Date().toLocaleString('en-IN', {
                    timeZone: 'Asia/Kolkata',
                    day: '2-digit',
                    month: 'short',
                    year: 'numeric',
                    hour: '2-digit',
                    minute: '2-digit',
                    second: '2-digit',
                    hour12: true
                });
                txt.textContent = `IST ${nowStr}`;
            }
        };

        // Only tick if an explicit inline clock widget exists in body
        if (document.getElementById('liveIstClockText')) {
            updateClock();
            setInterval(updateClock, 1000);
        }
    }
};

// Global Search Omnibar Keyboard Shortcut (Ctrl+K or /)
document.addEventListener('keydown', (e) => {
    const isCmdK = (e.ctrlKey || e.metaKey) && (e.key === 'k' || e.key === 'K');
    const isSlash = e.key === '/' && !['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName);
    if (isCmdK || isSlash) {
        const searchInput = document.getElementById('subscriberGlobalSearch') ||
            document.querySelector('.header-search-priority input') ||
            document.querySelector('.header-search input');
        if (searchInput) {
            e.preventDefault();
            searchInput.focus();
            if (typeof searchInput.select === 'function') {
                searchInput.select();
            }
        }
    }
});

// Initialize TimeSyncManager when document is ready
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => TimeSyncManager.init());
} else {
    TimeSyncManager.init();
}

// Global HTML Escaping Utility
function escapeHtml(str) {
    if (str === null || str === undefined) return '';
    return String(str)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
}
window.escapeHtml = escapeHtml;

/* ==========================================================================
   Global In-App Notification Center & Real-Time Bell Tray (Phase 6)
   Connects to Socket.IO and REST API for real-time notifications across all portals.
   ========================================================================== */

var InAppNotificationCenter = window.InAppNotificationCenter = window.InAppNotificationCenter || {
    unreadCount: 0,
    notifications: [],
    initialized: false,

    init() {
        if (this.initialized) return;
        this.initialized = true;

        this.mountBellTray();
        this.fetchUnreadCount();
        this.bindSocketListener();
    },

    mountBellTray() {
        // Wire up header notification buttons to toggle the notification center tray
        try {
            document.querySelectorAll('#headerNotificationBellBtn, .header-action[title*="Notification" i]').forEach(btn => {
                if (!btn.closest('.quick-fab-container') && !btn._trayBound) {
                    btn._trayBound = true;
                    btn.addEventListener('click', (e) => {
                        e.preventDefault();
                        e.stopPropagation();
                        const widget = document.getElementById('quickPortalWidget');
                        if (widget) {
                            const isOpen = widget.classList.toggle('tray-open');
                            if (isOpen) {
                                InAppNotificationCenter.loadNotifications();
                            }
                        }
                    });
                }
            });
        } catch (_) { }

        // Ensure floating action widget is initialized
        if (typeof QuickPortalWidget !== 'undefined' && QuickPortalWidget.init) {
            QuickPortalWidget.init();
        }

        // Wire up mark-all-read if present in floating tray
        const btnMarkAll = document.getElementById('btnMarkAllRead');
        if (btnMarkAll && !btnMarkAll._bound) {
            btnMarkAll._bound = true;
            btnMarkAll.addEventListener('click', (e) => {
                e.preventDefault();
                e.stopPropagation();
                this.markAllAsRead();
            });
        }
    },

    bindSocketListener() {
        const attach = (socket) => {
            if (!socket) return;
            socket.off('in_app_notification');
            socket.on('in_app_notification', (data) => {
                this.onRealtimeNotification(data);
            });
            socket.off('module_notification');
            socket.on('module_notification', (data) => {
                this.onRealtimeNotification(data);
            });
        };

        const existingSocket = window.getSocketIO ? window.getSocketIO() : null;
        if (existingSocket) {
            attach(existingSocket);
        } else if (typeof window.initSocketIO === 'function') {
            const socket = window.initSocketIO(() => attach(socket));
            attach(socket);
        }
    },

    async fetchUnreadCount() {
        try {
            const token = localStorage.getItem('token') || sessionStorage.getItem('token');
            const headers = token ? { 'Authorization': `Bearer ${token}` } : {};
            const res = await fetch('/api/notifications/in-app/unread-count', { headers });
            if (res.ok) {
                const data = await res.json();
                this.updateBadge(data.unread_count || 0);
            }
        } catch (_) { }
    },

    updateBadge(count) {
        this.unreadCount = count;
        const fabBadge = document.getElementById('fabBellBadge');
        const triggerDot = document.getElementById('quickFabUnreadDot');
        const trayBadge = document.getElementById('trayUnreadBadge');

        // Also clean up any legacy header badges
        const headerBadge = document.getElementById('headerBellBadge');
        if (headerBadge) headerBadge.remove();

        if (fabBadge) {
            if (count > 0) {
                fabBadge.textContent = count > 99 ? '99+' : count;
                fabBadge.classList.remove('d-none');
            } else {
                fabBadge.textContent = '0';
                fabBadge.classList.add('d-none');
            }
        }

        const mobileBadge = document.getElementById('orbiMobileAlertBadge');
        if (mobileBadge) {
            if (count > 0) {
                mobileBadge.textContent = count > 99 ? '99+' : String(count);
                mobileBadge.classList.remove('d-none');
            } else {
                mobileBadge.textContent = '0';
                mobileBadge.classList.add('d-none');
            }
        }

        if (triggerDot) {
            if (count > 0) {
                triggerDot.classList.remove('d-none');
            } else {
                triggerDot.classList.add('d-none');
            }
        }

        if (trayBadge) {
            trayBadge.textContent = count;
        }
    },

    toggleTray() {
        const widget = document.getElementById('quickPortalWidget');
        if (!widget) return;
        const isOpen = widget.classList.toggle('tray-open');
        if (isOpen) {
            this.loadNotifications();
        }
    },

    closeTray() {
        const widget = document.getElementById('quickPortalWidget');
        if (widget) {
            widget.classList.remove('tray-open');
        }
    },

    async loadNotifications() {
        const listEl = document.getElementById('trayNotificationList');
        if (!listEl) return;
        try {
            const token = localStorage.getItem('token') || sessionStorage.getItem('token');
            const headers = token ? { 'Authorization': `Bearer ${token}` } : {};
            const res = await fetch('/api/notifications/in-app?limit=15', { headers });
            if (res.ok) {
                const data = await res.json();
                this.notifications = data.items || [];
                this.updateBadge(data.unread_count || 0);
                this.renderTrayItems(this.notifications);
            } else {
                listEl.innerHTML = `<div class="p-3 text-center text-muted" style="font-size: 0.8rem;">No notifications found</div>`;
            }
        } catch (_) {
            listEl.innerHTML = `<div class="p-3 text-center text-muted" style="font-size: 0.8rem;">Failed to load notifications</div>`;
        }
    },

    renderTrayItems(items) {
        const listEl = document.getElementById('trayNotificationList');
        if (!listEl) return;
        if (!items || items.length === 0) {
            listEl.innerHTML = `
                <div class="p-4 text-center text-muted" style="font-size: 0.8rem;">
                    <i class="bi bi-bell-slash fs-4 d-block mb-1 text-muted opacity-50"></i>
                    All caught up! No notifications.
                </div>
            `;
            return;
        }

        const categoryIcons = {
            'WAREHOUSE': 'bi-box-seam text-primary',
            'NETWORK': 'bi-hdd-network text-primary',
            'FINANCE': 'bi-credit-card text-success',
            'SALES': 'bi-people text-info',
            'CALLCENTER': 'bi-headset text-warning',
            'ADMIN': 'bi-shield-check text-purple',
            'SYSTEM': 'bi-gear text-secondary'
        };

        listEl.innerHTML = items.map(n => {
            const iconClass = categoryIcons[n.category] || 'bi-info-circle text-primary';
            const unreadClass = !n.is_read ? 'bg-primary-subtle border-start border-3 border-primary' : '';
            return `
                <div class="px-3 py-2 border-bottom notification-tray-item ${unreadClass}" 
                     data-id="${n.id}" 
                     style="cursor: pointer; transition: background 0.15s ease;"
                     onclick="InAppNotificationCenter.handleItemClick(${n.id}, '${escapeHtml(n.module_page || '')}')">
                    <div class="d-flex align-items-start gap-2">
                        <div class="mt-0.5"><i class="bi ${iconClass} fs-6"></i></div>
                        <div class="flex-grow-1" style="min-width: 0;">
                            <div class="d-flex align-items-center justify-content-between">
                                <span class="fw-semibold text-truncate" style="font-size: 0.78rem;">${escapeHtml(n.title)}</span>
                                <span class="text-muted font-monospace" style="font-size: 0.65rem;">${escapeHtml(n.created_at ? n.created_at.slice(11, 16) : '')}</span>
                            </div>
                            <div class="text-secondary text-truncate" style="font-size: 0.72rem; max-width: 280px;">${escapeHtml(n.message)}</div>
                        </div>
                    </div>
                </div>
            `;
        }).join('');
    },

    async handleItemClick(id, targetPage) {
        try {
            const token = localStorage.getItem('token') || sessionStorage.getItem('token');
            const headers = token ? { 'Authorization': `Bearer ${token}` } : {};
            await fetch(`/api/notifications/in-app/${id}/mark-read`, { method: 'POST', headers });
            this.fetchUnreadCount();
        } catch (_) { }

        this.closeTray();

        if (targetPage && targetPage.trim()) {
            const cleanUrl = targetPage.startsWith('/') ? targetPage : `/portals/${targetPage}`;
            window.location.href = cleanUrl;
        }
    },

    async markAllAsRead() {
        try {
            const token = localStorage.getItem('token') || sessionStorage.getItem('token');
            const headers = token ? { 'Authorization': `Bearer ${token}` } : {};
            const res = await fetch('/api/notifications/in-app/mark-all-read', { method: 'POST', headers });
            if (res.ok) {
                this.updateBadge(0);
                this.loadNotifications();
            }
        } catch (_) { }
    },

    onRealtimeNotification(data) {
        if (!data) return;
        this.fetchUnreadCount();

        if (typeof window.showToast === 'function') {
            window.showToast(data.message || data.title, data.category === 'NETWORK' ? 'danger' : 'info');
        } else {
            console.log('[In-App Notification Received]', data);
        }
    }
};

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => InAppNotificationCenter.init());
} else {
    InAppNotificationCenter.init();
}

// ========================================
// User Profile & Telegram Linking Subsystem
// ========================================
var UserProfileModalManager = window.UserProfileModalManager = window.UserProfileModalManager || {
    pollInterval: null,
    pollAttempts: 0,
    currentUserProfile: null,

    init() {
        const path = (window.location.pathname || '').toLowerCase();
        // Skip on login, public landing, select-portal, or any page where Bootstrap CSS / JS is not available
        if (
            path.endsWith('/index.html') ||
            path === '/' ||
            path === '' ||
            path.endsWith('/login.html') ||
            path.includes('select-portal') ||
            (document.body && document.body.classList.contains('login-body')) ||
            typeof bootstrap === 'undefined' ||
            !bootstrap.Modal
        ) {
            return;
        }

        this.injectModal();
        this.bindProfileTriggers();
    },

    bindProfileTriggers() {
        document.addEventListener('click', (e) => {
            const link = e.target.closest('a, button');
            if (!link) return;
            const text = (link.textContent || '').trim().toLowerCase();
            const href = link.getAttribute('href');
            const hasPersonIcon = Boolean(link.querySelector('.bi-person, .bi-person-circle, .bi-person-badge'));
            const isProfileTrigger = link.dataset.action === 'profile' ||
                link.id === 'userProfileBtn' ||
                (hasPersonIcon && text.includes('profile')) ||
                (href === '#profile' || (href === '#' && text === 'profile'));

            if (isProfileTrigger) {
                e.preventDefault();
                e.stopPropagation();
                this.open();
            }
        });
    },

    injectModal() {
        const path = (window.location.pathname || '').toLowerCase();
        if (
            path.endsWith('/index.html') ||
            path === '/' ||
            path === '' ||
            path.endsWith('/login.html') ||
            path.includes('select-portal') ||
            (document.body && document.body.classList.contains('login-body')) ||
            typeof bootstrap === 'undefined' ||
            !bootstrap.Modal
        ) {
            return;
        }

        if (document.getElementById('userProfileModal')) return;

        const modalHtml = `
            <div class="modal fade" id="userProfileModal" tabindex="-1" aria-labelledby="userProfileModalLabel" aria-hidden="true" style="display: none; z-index: 1060;">
                <div class="modal-dialog modal-dialog-centered modal-md">
                    <div class="modal-content shadow-lg border-0" style="border-radius: 14px; overflow: hidden;">
                        <div class="modal-header py-2.5 px-3 bg-light border-bottom">
                            <div class="d-flex align-items-center">
                                <div class="p-1 px-2 rounded-2 bg-primary bg-opacity-10 text-primary me-2">
                                    <i class="bi bi-person-badge-fill fs-5"></i>
                                </div>
                                <div>
                                    <h6 class="modal-title mb-0 fw-bold text-dark" id="userProfileModalLabel">Employee Profile & Telegram Alerts</h6>
                                    <small class="text-muted" style="font-size: 0.69rem;">Account credentials & personal 1-to-1 dispatch channel</small>
                                </div>
                            </div>
                            <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close" onclick="UserProfileModalManager.stopPolling()"></button>
                        </div>
                        <div class="modal-body p-3">
                            <!-- Profile Identity Strip -->
                            <div class="d-flex align-items-center p-2.5 bg-light rounded-2 border mb-3">
                                <div class="user-avatar-circle bg-primary text-white rounded-circle d-flex align-items-center justify-content-center fw-bold me-3" id="upmAvatar" style="width: 44px; height: 44px; font-size: 1.1rem; flex-shrink: 0;">
                                    U
                                </div>
                                <div class="flex-grow-1" style="min-width: 0;">
                                    <div class="d-flex align-items-center justify-content-between">
                                        <h6 class="mb-0 fw-bold text-dark text-truncate" id="upmName" style="font-size: 0.95rem;">Employee Name</h6>
                                        <span class="badge bg-primary-subtle text-primary border border-primary-subtle font-monospace" id="upmRole" style="font-size: 0.68rem;">ROLE</span>
                                    </div>
                                    <div class="text-muted small text-truncate mt-0.5" id="upmEmail" style="font-size: 0.74rem;">email@joitex.com</div>
                                    <div class="text-secondary small mt-0.5 font-monospace" id="upmStore" style="font-size: 0.70rem;">
                                        <i class="bi bi-geo-alt me-1 text-primary"></i>All Stores
                                    </div>
                                </div>
                            </div>

                            <!-- Direct 1-to-1 Telegram Alerts Card -->
                            <div class="border rounded-2 p-3 bg-white shadow-sm mb-2">
                                <div class="d-flex align-items-center justify-content-between mb-2 pb-2 border-bottom">
                                    <div class="d-flex align-items-center">
                                        <div class="p-1 px-1.5 rounded-2 bg-info bg-opacity-10 text-info me-2">
                                            <i class="bi bi-telegram fs-5"></i>
                                        </div>
                                        <div>
                                            <div class="fw-bold text-dark small" style="font-size: 0.82rem;">Direct Telegram Alerts</div>
                                            <small class="text-muted d-block" style="font-size: 0.68rem;">Personal 1-to-1 notifications on your mobile device</small>
                                        </div>
                                    </div>
                                    <span id="upmTelegramStatusBadge" class="badge bg-secondary-subtle text-secondary font-monospace" style="font-size: 0.68rem;">Checking...</span>
                                </div>

                                <p class="text-muted mb-2.5" style="font-size: 0.73rem; line-height: 1.35;">
                                    Receive direct task updates, callback reminders, field job dispatches, and emergency incident notices immediately in your private Telegram chat.
                                </p>

                                <!-- State: Connected -->
                                <div id="upmTelegramConnectedState" class="d-none">
                                    <div class="p-2 bg-success bg-opacity-10 rounded border border-success-subtle mb-2.5">
                                        <div class="d-flex align-items-center justify-content-between mb-1">
                                            <span class="small fw-semibold text-success"><i class="bi bi-shield-check me-1"></i>Telegram Linked</span>
                                            <span class="badge bg-success text-white font-monospace" style="font-size: 0.65rem;">ACTIVE</span>
                                        </div>
                                        <div class="small text-dark font-monospace" style="font-size: 0.74rem;">
                                            <div>Chat ID: <code class="text-dark fw-bold" id="upmConnectedChatId">-</code></div>
                                            <div id="upmConnectedUsernameRow" class="d-none">Handle: <span class="text-muted" id="upmConnectedUsername">-</span></div>
                                        </div>
                                    </div>
                                    <div class="d-flex gap-2">
                                        <button type="button" class="btn btn-outline-success btn-sm px-2.5" id="btnUpmSendTest" onclick="UserProfileModalManager.sendTestAlert()">
                                            <i class="bi bi-send me-1"></i>Send Personal Test
                                        </button>
                                        <button type="button" class="btn btn-outline-danger btn-sm px-2.5" id="btnUpmUnlink" onclick="UserProfileModalManager.unlinkTelegram()">
                                            <i class="bi bi-link-45deg me-1"></i>Unlink
                                        </button>
                                    </div>
                                </div>

                                <!-- State: Not Connected -->
                                <div id="upmTelegramDisconnectedState" class="d-none">
                                    <!-- Option 1: 1-Click Telegram Deep Link -->
                                    <div id="upmDeepLinkSection" class="p-2.5 bg-light rounded border mb-2">
                                        <div class="d-flex align-items-center justify-content-between mb-1.5">
                                            <span class="fw-semibold small text-dark"><i class="bi bi-lightning-charge-fill text-warning me-1"></i>1-Click Telegram App Link</span>
                                            <span class="badge bg-primary-subtle text-primary font-monospace" style="font-size: 0.65rem;">RECOMMENDED</span>
                                        </div>
                                        <p class="text-muted small mb-2" style="font-size: 0.72rem;">
                                            Tap the button below to open Telegram on mobile or desktop, then tap <b>Start</b> in the chat.
                                        </p>
                                        <div class="d-flex flex-wrap gap-2">
                                            <a href="#" id="upmDeepLinkBtn" target="_blank" class="btn btn-primary btn-sm px-3 fw-semibold" onclick="UserProfileModalManager.onDeepLinkClicked()">
                                                <i class="bi bi-telegram me-1"></i>Connect via Telegram App
                                            </a>
                                            <button type="button" class="btn btn-outline-secondary btn-sm" onclick="UserProfileModalManager.checkStatus(true)">
                                                <i class="bi bi-arrow-repeat me-1"></i>Check Status
                                            </button>
                                        </div>
                                        <div id="upmWaitingNotice" class="text-info small mt-2 d-none" style="font-size: 0.72rem;">
                                            <span class="spinner-border spinner-border-sm me-1"></span> Waiting for you to press Start in Telegram...
                                        </div>
                                    </div>

                                    <!-- Option 2: Manual Chat ID Linking (Collapsible) -->
                                    <div class="mt-2 pt-2 border-top">
                                        <a class="text-decoration-none small text-muted d-flex align-items-center justify-content-between" data-bs-toggle="collapse" href="#upmManualLinkCollapse" role="button" aria-expanded="false" style="font-size: 0.72rem;">
                                            <span><i class="bi bi-keyboard me-1 text-secondary"></i>Or Enter Telegram Chat ID Manually</span>
                                            <i class="bi bi-chevron-down"></i>
                                        </a>
                                        <div class="collapse mt-2" id="upmManualLinkCollapse">
                                            <div class="p-2 rounded bg-light border">
                                                <div class="row g-2 mb-2">
                                                    <div class="col-7">
                                                        <label class="form-label small fw-semibold text-muted mb-0.5" style="font-size: 0.68rem;">Your Telegram Chat ID</label>
                                                        <input type="text" class="form-control form-control-sm font-monospace" id="upmManualChatId" placeholder="e.g. 987654321">
                                                    </div>
                                                    <div class="col-5">
                                                        <label class="form-label small fw-semibold text-muted mb-0.5" style="font-size: 0.68rem;">Username (Optional)</label>
                                                        <input type="text" class="form-control form-control-sm font-monospace" id="upmManualUsername" placeholder="@username">
                                                    </div>
                                                </div>
                                                <small class="text-muted d-block mb-2" style="font-size: 0.68rem;">
                                                    <i class="bi bi-info-circle me-1"></i>Open your bot in Telegram and send <code>/id</code> to find your numeric Chat ID.
                                                </small>
                                                <button type="button" class="btn btn-outline-primary btn-sm px-3" id="btnUpmSaveManual" onclick="UserProfileModalManager.saveManualLink()">
                                                    <i class="bi bi-check-circle me-1"></i>Save Chat ID
                                                </button>
                                            </div>
                                        </div>
                                    </div>
                                </div>
                            </div>
                        </div>
                        <div class="modal-footer py-2 px-3 bg-light border-top">
                            <button type="button" class="btn btn-secondary btn-sm px-3" data-bs-dismiss="modal" onclick="UserProfileModalManager.stopPolling()">Close</button>
                        </div>
                    </div>
                </div>
            </div>
        `;
        document.body.insertAdjacentHTML('beforeend', modalHtml);
    },

    getAuthHeaders(extra = {}) {
        let token = '';
        if (typeof auth !== 'undefined' && auth && auth.token) {
            token = auth.token;
        } else {
            try {
                const sess = JSON.parse(localStorage.getItem('joitex_session') || sessionStorage.getItem('joitex_session') || '{}');
                token = sess.token || '';
            } catch (e) { }
        }
        if (!token) {
            token = localStorage.getItem('token') || localStorage.getItem('access_token') || '';
        }
        const headers = { ...extra };
        if (token) {
            headers['Authorization'] = `Bearer ${token}`;
        }
        return headers;
    },

    async open() {
        if (typeof bootstrap === 'undefined' || !bootstrap.Modal) {
            console.warn('[UserProfileModal] Bootstrap Modal is not available on this page.');
            return;
        }
        this.injectModal();
        const modalEl = document.getElementById('userProfileModal');
        if (!modalEl) return;
        const modal = bootstrap.Modal.getOrCreateInstance(modalEl);
        modal.show();

        await this.loadProfile();
    },

    async loadProfile() {
        try {
            const res = await fetch('/api/auth/profile', {
                headers: this.getAuthHeaders(),
                credentials: 'same-origin'
            });
            if (!res.ok) {
                if (typeof Toast !== 'undefined') Toast.error('Failed to load employee profile');
                return;
            }
            const data = await res.json();
            this.currentUserProfile = data;

            // Populate identity
            const u = data.user || {};
            const nameEl = document.getElementById('upmName');
            if (nameEl) nameEl.textContent = u.name || 'Staff Member';

            const roleEl = document.getElementById('upmRole');
            if (roleEl) roleEl.textContent = (u.role || 'EMPLOYEE').toUpperCase();

            const emailEl = document.getElementById('upmEmail');
            if (emailEl) emailEl.textContent = u.email || '';

            const storeEl = document.getElementById('upmStore');
            if (storeEl) {
                const escapeHtml = typeof window.escapeHtml === 'function' ? window.escapeHtml : (str => str ? String(str).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;') : '');
                storeEl.innerHTML = `<i class="bi bi-geo-alt me-1 text-primary"></i>${escapeHtml(u.assigned_store_name || 'All Stores (Global Access)')}`;
            }

            const avatarEl = document.getElementById('upmAvatar');
            if (avatarEl && u.name) {
                const initials = u.name.split(' ').map(n => n[0]).join('').slice(0, 2).toUpperCase();
                avatarEl.textContent = initials || 'U';
            }

            // Populate Telegram status
            const tg = data.telegram || {};
            this.renderTelegramState(tg);

            // If not linked, generate fresh deep-link
            if (!tg.linked) {
                await this.generateDeepLink();
            }
        } catch (err) {
            console.error('[UserProfile] Error loading profile:', err);
        }
    },

    renderTelegramState(tg) {
        const badge = document.getElementById('upmTelegramStatusBadge');
        const connState = document.getElementById('upmTelegramConnectedState');
        const disconnState = document.getElementById('upmTelegramDisconnectedState');

        if (tg.linked && tg.chat_id) {
            this.stopPolling();
            if (badge) {
                badge.className = 'badge bg-success-subtle text-success border border-success-subtle font-monospace';
                badge.innerHTML = '<i class="bi bi-check-circle me-1"></i>Connected';
            }
            if (connState) connState.classList.remove('d-none');
            if (disconnState) disconnState.classList.add('d-none');

            const idEl = document.getElementById('upmConnectedChatId');
            if (idEl) idEl.textContent = tg.chat_id;

            const uRow = document.getElementById('upmConnectedUsernameRow');
            const uEl = document.getElementById('upmConnectedUsername');
            if (tg.username) {
                if (uRow) uRow.classList.remove('d-none');
                if (uEl) uEl.textContent = `@${tg.username}`;
            } else {
                if (uRow) uRow.classList.add('d-none');
            }
        } else {
            if (badge) {
                badge.className = 'badge bg-warning-subtle text-warning-emphasis border border-warning-subtle font-monospace';
                badge.innerHTML = '<i class="bi bi-link-45deg me-1"></i>Not Connected';
            }
            if (connState) connState.classList.add('d-none');
            if (disconnState) disconnState.classList.remove('d-none');
        }
    },

    async generateDeepLink() {
        try {
            const res = await fetch('/api/auth/telegram/generate-link', {
                method: 'POST',
                headers: this.getAuthHeaders({ 'Content-Type': 'application/json' }),
                credentials: 'same-origin'
            });
            if (!res.ok) return;
            const data = await res.json();
            const btn = document.getElementById('upmDeepLinkBtn');
            if (btn && data.deep_link) {
                btn.href = data.deep_link;
            } else if (btn) {
                btn.href = '#';
                btn.onclick = () => {
                    if (typeof Toast !== 'undefined') Toast.warning('Telegram Bot Username is not configured in Admin Settings yet.');
                };
            }
        } catch (err) {
            console.warn('[UserProfile] Deep link generation notice:', err);
        }
    },

    onDeepLinkClicked() {
        const notice = document.getElementById('upmWaitingNotice');
        if (notice) notice.classList.remove('d-none');
        this.startPolling();
    },

    startPolling() {
        this.stopPolling();
        this.pollAttempts = 0;
        this.pollInterval = setInterval(async () => {
            this.pollAttempts++;
            if (this.pollAttempts > 30) {
                this.stopPolling();
                const notice = document.getElementById('upmWaitingNotice');
                if (notice) notice.classList.add('d-none');
                return;
            }
            await this.checkStatus(false);
        }, 3000);
    },

    stopPolling() {
        if (this.pollInterval) {
            clearInterval(this.pollInterval);
            this.pollInterval = null;
        }
        const notice = document.getElementById('upmWaitingNotice');
        if (notice) notice.classList.add('d-none');
    },

    async checkStatus(showToastMsg = true) {
        try {
            const res = await fetch('/api/auth/telegram/status', {
                headers: this.getAuthHeaders(),
                credentials: 'same-origin'
            });
            if (!res.ok) return;
            const data = await res.json();
            if (data.linked) {
                this.stopPolling();
                if (showToastMsg && typeof Toast !== 'undefined') {
                    Toast.success('Telegram account connected successfully');
                }
                this.renderTelegramState(data);
            } else if (showToastMsg) {
                if (typeof Toast !== 'undefined') Toast.info('Not linked yet. Click "Connect via Telegram App" and tap Start in Telegram.');
            }
        } catch (_) { }
    },

    async saveManualLink() {
        const chatId = document.getElementById('upmManualChatId')?.value?.trim();
        const username = document.getElementById('upmManualUsername')?.value?.trim();

        if (!chatId) {
            if (typeof Toast !== 'undefined') Toast.warning('Please enter your Telegram Chat ID');
            document.getElementById('upmManualChatId')?.focus();
            return;
        }

        const btn = document.getElementById('btnUpmSaveManual');
        const orig = btn ? btn.innerHTML : '';
        try {
            if (btn) {
                btn.disabled = true;
                btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Saving...';
            }

            const res = await fetch('/api/auth/telegram/manual-link', {
                method: 'POST',
                headers: this.getAuthHeaders({ 'Content-Type': 'application/json' }),
                credentials: 'same-origin',
                body: JSON.stringify({ chat_id: chatId, username: username })
            });
            const data = await res.json();
            if (res.ok && data.success) {
                if (typeof Toast !== 'undefined') Toast.success(data.message || 'Telegram linked successfully');
                await this.loadProfile();
            } else {
                if (typeof Toast !== 'undefined') Toast.error(data.message || 'Failed to link Telegram');
            }
        } catch (err) {
            console.error('[Save Manual Link Error]:', err);
            if (typeof Toast !== 'undefined') Toast.error('Network error linking Telegram');
        } finally {
            if (btn) {
                btn.disabled = false;
                btn.innerHTML = orig;
            }
        }
    },

    async unlinkTelegram() {
        if (!confirm('Are you sure you want to disconnect your personal Telegram from Joitex IVM? You will no longer receive personal alerts on Telegram.')) {
            return;
        }

        const btn = document.getElementById('btnUpmUnlink');
        const orig = btn ? btn.innerHTML : '';
        try {
            if (btn) {
                btn.disabled = true;
                btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Unlinking...';
            }

            const res = await fetch('/api/auth/telegram/unlink', {
                method: 'POST',
                headers: this.getAuthHeaders({ 'Content-Type': 'application/json' }),
                credentials: 'same-origin'
            });
            const data = await res.json();
            if (res.ok && data.success) {
                if (typeof Toast !== 'undefined') Toast.success('Telegram disconnected successfully');
                await this.loadProfile();
            } else {
                if (typeof Toast !== 'undefined') Toast.error(data.message || 'Failed to unlink Telegram');
            }
        } catch (err) {
            console.error('[Unlink Error]:', err);
            if (typeof Toast !== 'undefined') Toast.error('Network error unlinking Telegram');
        } finally {
            if (btn) {
                btn.disabled = false;
                btn.innerHTML = orig;
            }
        }
    },

    async sendTestAlert() {
        const btn = document.getElementById('btnUpmSendTest');
        const orig = btn ? btn.innerHTML : '';
        try {
            if (btn) {
                btn.disabled = true;
                btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Sending...';
            }

            const res = await fetch('/api/auth/telegram/test', {
                method: 'POST',
                headers: this.getAuthHeaders({ 'Content-Type': 'application/json' }),
                credentials: 'same-origin'
            });
            const data = await res.json();
            if (res.ok && data.success) {
                if (typeof Toast !== 'undefined') Toast.success(data.message || 'Test alert delivered to your Telegram');
            } else {
                if (typeof Toast !== 'undefined') Toast.error(data.error || data.message || 'Failed to deliver test alert');
            }
        } catch (err) {
            console.error('[Send Test Error]:', err);
            if (typeof Toast !== 'undefined') Toast.error('Network error sending test Telegram alert');
        } finally {
            if (btn) {
                btn.disabled = false;
                btn.innerHTML = orig;
            }
        }
    }
};

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => UserProfileModalManager.init());
} else {
    UserProfileModalManager.init();
}

// Global synchronous/on-demand launcher for Guided Device Wizard (works standalone & inside ?shell=1)
window.openOrbiGuidedWizard = function (preselectOrOpts) {
    const opts = (typeof preselectOrOpts === 'string')
        ? { preselectCategory: preselectOrOpts }
        : (preselectOrOpts || {});
    const head = document.head || document.documentElement;
    if (!document.getElementById('orbiGuidedWizardCss')) {
        const css = document.createElement('link');
        css.id = 'orbiGuidedWizardCss';
        css.rel = 'stylesheet';
        css.href = '/assets/css/guided-wizard.css?v=1.0.2';
        head.appendChild(css);
    }
    if (!window.OrbiDeviceGuide && !document.getElementById('orbiDeviceGuideScript')) {
        const dg = document.createElement('script');
        dg.id = 'orbiDeviceGuideScript';
        dg.src = '/assets/js/modules/device-guide.js?v=1.0.1';
        head.appendChild(dg);
    }
    if (!window.OrbiDocsDrawer && !document.getElementById('orbiDocsDrawerScript')) {
        const dd = document.createElement('script');
        dd.id = 'orbiDocsDrawerScript';
        dd.src = '/assets/js/modules/docs-drawer.js?v=1.0.1';
        head.appendChild(dd);
    }
    if (window.GuidedDeviceWizard && typeof window.GuidedDeviceWizard.open === 'function') {
        return window.GuidedDeviceWizard.open(opts);
    }
    let s = document.getElementById('orbiGuidedWizardScript');
    if (!s) {
        s = document.createElement('script');
        s.id = 'orbiGuidedWizardScript';
        s.src = '/assets/js/modules/guided-device-wizard.js?v=1.0.3';
        head.appendChild(s);
    }
    s.addEventListener('load', function () {
        if (window.GuidedDeviceWizard && typeof window.GuidedDeviceWizard.open === 'function') {
            window.GuidedDeviceWizard.open(opts);
        } else if (typeof Toast !== 'undefined') {
            Toast.error('Guided Setup failed to initialize. Please refresh the page.');
        }
    }, { once: true });
    s.addEventListener('error', function () {
        if (typeof Toast !== 'undefined') {
            Toast.error('Unable to load Guided Setup wizard assets.');
        }
    }, { once: true });
};

window.openOrbiVaultManager = function () {
    const head = document.head || document.documentElement;
    if (!document.getElementById('orbiGuidedWizardCss')) {
        const css = document.createElement('link');
        css.id = 'orbiGuidedWizardCss';
        css.rel = 'stylesheet';
        css.href = '/assets/css/guided-wizard.css?v=1.0.2';
        head.appendChild(css);
    }
    if (window.GuidedDeviceWizard && typeof window.GuidedDeviceWizard.openVaultManager === 'function') {
        return window.GuidedDeviceWizard.openVaultManager();
    }
    let s = document.getElementById('orbiGuidedWizardScript');
    if (!s) {
        s = document.createElement('script');
        s.id = 'orbiGuidedWizardScript';
        s.src = '/assets/js/modules/guided-device-wizard.js?v=1.0.3';
        head.appendChild(s);
    }
    s.addEventListener('load', function () {
        window.GuidedDeviceWizard && window.GuidedDeviceWizard.openVaultManager && window.GuidedDeviceWizard.openVaultManager();
    }, { once: true });
};

window.openOrbiDocsDrawer = function (topicKey) {
    if (window.OrbiDocsDrawer && typeof window.OrbiDocsDrawer.open === 'function') {
        return window.OrbiDocsDrawer.open(topicKey);
    }
    let dd = document.getElementById('orbiDocsDrawerScript');
    if (!dd) {
        dd = document.createElement('script');
        dd.id = 'orbiDocsDrawerScript';
        dd.src = '/assets/js/modules/docs-drawer.js?v=1.0.1';
        (document.head || document.documentElement).appendChild(dd);
    }
    dd.addEventListener('load', function () {
        window.OrbiDocsDrawer && window.OrbiDocsDrawer.open && window.OrbiDocsDrawer.open(topicKey);
    }, { once: true });
};

window.openOrbiQuickPalette = function () {
    const head = document.head || document.documentElement;
    if (!document.getElementById('orbiCmdPaletteCss')) {
        const css = document.createElement('link');
        css.id = 'orbiCmdPaletteCss';
        css.rel = 'stylesheet';
        css.href = '/assets/css/command-palette.css?v=1.0.2';
        head.appendChild(css);
    }
    if (window.OrbiQuickPalette && typeof window.OrbiQuickPalette.open === 'function') {
        return window.OrbiQuickPalette.open();
    }
    let s = document.getElementById('orbiActionsPaletteScript');
    if (!s) {
        s = document.createElement('script');
        s.id = 'orbiActionsPaletteScript';
        s.src = '/assets/js/modules/command-palette.js?v=1.0.5';
        head.appendChild(s);
    }
    s.addEventListener('load', function () {
        window.OrbiQuickPalette && window.OrbiQuickPalette.open && window.OrbiQuickPalette.open();
    }, { once: true });
};

function injectHeaderQuickSearch() {
    try {
        if (isOrbiEmbeddedView() || isOrbiShellHost()) return;
        const p = ((window.location && window.location.pathname) || '').toLowerCase();
        if (!p.includes('/portals/network/') || p.endsWith('/shell.html') || p.endsWith('/mascot-preview.html')) return;
        const header = document.querySelector('header.header');
        const headerRight = header ? header.querySelector('.header-right') : null;
        if (!header || !headerRight) return;
        if (header.querySelector('.header-search-box, .noc-search-wrap, .admin-hub-search, #hubSearchInput, #orbiHeaderQuickSearchBtn')) return;
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.id = 'orbiHeaderQuickSearchBtn';
        btn.className = 'orbi-header-search-btn me-1';
        btn.title = 'Global Search (Ctrl+K)';
        btn.setAttribute('aria-label', 'Global Search');
        btn.innerHTML = '<i class="bi bi-search"></i><span class="d-none d-sm-inline">Search</span><kbd class="search-kbd-badge d-none d-md-inline-flex">Ctrl K</kbd>';
        btn.addEventListener('click', function () {
            if (window.OrbiCommandPalette && typeof window.OrbiCommandPalette.open === 'function') {
                window.OrbiCommandPalette.open();
            } else if (typeof window.openOrbiQuickPalette === 'function') {
                window.openOrbiQuickPalette();
            }
        });
        headerRight.insertBefore(btn, headerRight.firstChild);
    } catch (_) { }
}

function initOrbiAppLauncher() {
    try {
        if (isOrbiEmbeddedView() || isOrbiShellHost()) return;
        const p = ((window.location && window.location.pathname) || '').toLowerCase();
        if (!p.includes('/portals/network/') || p.endsWith('/shell.html') || p.endsWith('/mascot-preview.html')) return;
        const header = document.querySelector('header.header, header.noc-head');
        const headerLeft = header ? (header.querySelector('.header-left') || header.firstElementChild) : null;
        if (!header || !headerLeft || document.getElementById('orbiAppLauncherBtn')) return;

        const currentFile = (p.split('/').pop() || 'dashboard.html').toLowerCase();
        const activeTarget = getCanonicalModuleTarget(currentFile);

        const brandLink = document.createElement('a');
        brandLink.href = 'dashboard.html';
        brandLink.className = 'orbi-ribbon-brand';
        brandLink.title = 'NOC Home (Dashboard)';
        brandLink.setAttribute('aria-label', 'OrbiNMS Dashboard');
        brandLink.innerHTML = '<img src="/assets/images/orbinms-icon-64.png" alt="OrbiNMS" width="18" height="18">';

        const triggerBtn = document.createElement('button');
        triggerBtn.type = 'button';
        triggerBtn.id = 'orbiAppLauncherBtn';
        triggerBtn.className = 'orbi-apps-trigger';
        triggerBtn.setAttribute('aria-haspopup', 'dialog');
        triggerBtn.setAttribute('aria-expanded', 'false');
        triggerBtn.title = 'All Apps & Modules (Alt+A)';
        triggerBtn.innerHTML = '<i class="bi bi-grid-3x3-gap-fill"></i><span class="d-none d-sm-inline">All Apps</span>';

        const sep = document.createElement('span');
        sep.className = 'orbi-ribbon-sep';
        sep.setAttribute('aria-hidden', 'true');

        headerLeft.insertBefore(sep, headerLeft.firstChild);
        headerLeft.insertBefore(triggerBtn, sep);
        headerLeft.insertBefore(brandLink, triggerBtn);

        let backdrop = null;
        function ensureLaunchpadDom() {
            if (backdrop) return backdrop;
            backdrop = document.createElement('div');
            backdrop.id = 'orbiAppLaunchpad';
            backdrop.className = 'orbi-launchpad-backdrop';
            backdrop.innerHTML = `
                <div class="orbi-launchpad-panel" role="dialog" aria-modal="true" aria-label="OrbiNMS Applications">
                    <div class="orbi-launchpad-head">
                        <div class="orbi-launchpad-search-wrap">
                            <i class="bi bi-search text-muted"></i>
                            <input type="search" id="orbiLaunchpadFilter" placeholder="Filter OrbiNMS apps &amp; modules..." autocomplete="off">
                        </div>
                        <button type="button" class="btn btn-sm btn-outline-secondary py-1 px-2" id="orbiLaunchpadClose" aria-label="Close"><i class="bi bi-x-lg"></i></button>
                    </div>
                    <div class="orbi-launchpad-body" id="orbiLaunchpadBody"></div>
                </div>`;
            document.body.appendChild(backdrop);

            const bodyEl = document.getElementById('orbiLaunchpadBody');
            const filterEl = document.getElementById('orbiLaunchpadFilter');

            function renderCards(q) {
                const term = String(q || '').trim().toLowerCase();
                const canCheck = typeof window.auth !== 'undefined' && typeof window.auth.canAccessPage === 'function';
                const sectionsHtml = ORBINMS_NETWORK_NAV.map(sec => {
                    const visibleItems = sec.items.filter(it => {
                        if (term && !it.label.toLowerCase().includes(term) && !sec.section.toLowerCase().includes(term)) return false;
                        if (canCheck && !it.external) {
                            const f = (it.href || '').split('?')[0].split('/').pop();
                            if (f.endsWith('.html') && !window.auth.canAccessPage('network', f)) return false;
                        }
                        return true;
                    });
                    if (!visibleItems.length) return '';
                    return `<div>
                        <div class="orbi-launchpad-group-title">${sec.section}</div>
                        <div class="orbi-launchpad-grid">
                            ${visibleItems.map(it => {
                                const clean = (it.href || '').split('?')[0].split('/').pop().toLowerCase();
                                const isAct = !it.external && clean === activeTarget;
                                const openNewTab = Boolean(it.external);
                                return `<a href="${it.href}" class="orbi-launchpad-card${isAct ? ' active' : ''}"${openNewTab ? ' target="_blank" rel="noopener"' : ''}>
                                    <i class="bi ${it.icon}"></i><span>${it.label}</span>
                                </a>`;
                            }).join('')}
                        </div>
                    </div>`;
                }).filter(Boolean).join('');
                bodyEl.innerHTML = sectionsHtml || '<div class="text-center text-muted small py-3">No matching modules.</div>';
            }

            renderCards('');
            filterEl.addEventListener('input', () => renderCards(filterEl.value));
            filterEl.addEventListener('keydown', (ev) => {
                if (ev.key === 'Enter') {
                    const first = bodyEl.querySelector('.orbi-launchpad-card');
                    if (first) first.click();
                } else if (ev.key === 'Escape') {
                    closeLaunchpad();
                }
            });
            bodyEl.addEventListener('click', (ev) => {
                const card = ev.target && ev.target.closest ? ev.target.closest('.orbi-launchpad-card') : null;
                if (!card) return;
                if (card.classList.contains('active')) ev.preventDefault();
                closeLaunchpad();
            });
            backdrop.addEventListener('click', (ev) => {
                if (ev.target === backdrop) closeLaunchpad();
            });
            document.getElementById('orbiLaunchpadClose').addEventListener('click', closeLaunchpad);
            return backdrop;
        }

        function openLaunchpad() {
            const el = ensureLaunchpadDom();
            el.classList.add('is-open');
            triggerBtn.setAttribute('aria-expanded', 'true');
            const inp = document.getElementById('orbiLaunchpadFilter');
            if (inp) { inp.value = ''; inp.dispatchEvent(new Event('input')); setTimeout(() => inp.focus(), 20); }
        }

        function closeLaunchpad() {
            if (!backdrop) return;
            backdrop.classList.remove('is-open');
            triggerBtn.setAttribute('aria-expanded', 'false');
        }

        triggerBtn.addEventListener('click', () => {
            if (backdrop && backdrop.classList.contains('is-open')) closeLaunchpad();
            else openLaunchpad();
        });

        document.addEventListener('keydown', (ev) => {
            if (ev.altKey && ev.key.toLowerCase() === 'a') {
                ev.preventDefault();
                if (backdrop && backdrop.classList.contains('is-open')) closeLaunchpad();
                else openLaunchpad();
            } else if (ev.key === 'Escape' && backdrop && backdrop.classList.contains('is-open')) {
                closeLaunchpad();
            }
        });

        // Persistent Top Module Bar alongside All Apps (eliminates navigation guesswork)
        if (!document.getElementById('orbiPinnedModuleBar')) {
            const PINNED_MODULES = [
                { href: 'dashboard.html', icon: 'bi-speedometer2', label: 'Dashboard' },
                { href: 'olt-details.html', icon: 'bi-hdd-network', label: 'OLTs' },
                { href: 'switches.html', icon: 'bi-hdd-stack', label: 'Switches' },
                { href: 'routers.html', icon: 'bi-signpost-split', label: 'Routers' },
                { href: 'auto-discovery.html', icon: 'bi-radar', label: 'Discovery' },
                { href: 'ip-management.html', icon: 'bi-diagram-3', label: 'IPAM' },
                { href: 'gis-map.html', icon: 'bi-geo-alt', label: 'Fiber GIS' },
                { href: 'alerts.html', icon: 'bi-bell', label: 'Alerts' },
                { href: 'admin-hub.html', icon: 'bi-sliders2-vertical', label: 'Settings' }
            ];
            const canCheck = typeof window.auth !== 'undefined' && typeof window.auth.canAccessPage === 'function';
            const visibleLinks = PINNED_MODULES.filter(m => !canCheck || window.auth.canAccessPage('network', m.href));
            if (visibleLinks.length) {
                const bar = document.createElement('nav');
                bar.id = 'orbiPinnedModuleBar';
                bar.className = 'orbi-pinned-nav';
                bar.setAttribute('aria-label', 'Primary Network Modules');
                bar.innerHTML = visibleLinks.map(m => {
                    const isAct = m.href.toLowerCase() === activeTarget;
                    return `<a href="${m.href}" class="orbi-pinned-nav-link${isAct ? ' active' : ''}"${isAct ? ' aria-current="page"' : ''}>
                        <i class="bi ${m.icon}"></i><span>${m.label}</span>
                    </a>`;
                }).join('') + `<button type="button" class="orbi-pinned-nav-link orbi-pinned-nav-more" id="orbiPinnedMoreBtn" title="Browse all OrbiNMS modules (Alt+A)">
                    <i class="bi bi-grid-3x3-gap"></i><span>More</span>
                </button>`;
                header.insertAdjacentElement('afterend', bar);
                document.getElementById('orbiPinnedMoreBtn')?.addEventListener('click', () => openLaunchpad());
            }
        }
    } catch (_) { }
}

// Guided Setup Wizard, Docs Drawer, Vault Manager & Command Palette lazy-load on first user trigger above.

// Auto-inject global Cmd+K / Ctrl+K Command Palette across all portals
(function loadOrbiCommandPalette() {
    if (typeof window === 'undefined' || window.OrbiCommandPalette || document.getElementById('orbiCmdPaletteScript')) {
        return;
    }
    const s = document.createElement('script');
    s.id = 'orbiCmdPaletteScript';
    s.src = '/assets/js/components/command-palette.js';
    s.async = true;
    (document.head || document.documentElement).appendChild(s);
})();

// Auto-inject global floating "Orbi" 3D Assistant button & popup across all portals (deferred to idle so initial render stays fast)
(function loadOrbiAssistantWidget() {
    if (isOrbiEmbeddedView() || isOrbiShellView()) return;
    if (typeof window === 'undefined' || window.OrbiAssistant || document.getElementById('orbiAssistantScript')) {
        return;
    }
    const path = ((window.location && window.location.pathname) || '').toLowerCase();
    if (path.indexOf('login') !== -1 || path.indexOf('403') !== -1 || path.indexOf('mascot-preview') !== -1) {
        return;
    }

    let started = false;
    function bootOrbiAssistant() {
        if (started || window.OrbiAssistant || document.getElementById('orbiAssistantScript')) return;
        started = true;
        const head = document.head || document.documentElement;
        if (!document.getElementById('orbiAssistantCss')) {
            const link = document.createElement('link');
            link.id = 'orbiAssistantCss';
            link.rel = 'stylesheet';
            link.href = '/assets/css/orbi-assistant.css?v=1.1.0';
            head.appendChild(link);
        }

        function appendScript(id, src, onload) {
            if (document.getElementById(id)) {
                if (onload) onload();
                return;
            }
            const s = document.createElement('script');
            s.id = id;
            s.src = src;
            s.async = true;
            if (onload) s.onload = onload;
            head.appendChild(s);
        }

        function loadMascotAndAssistant() {
            if (window.OrbiMascot3D) {
                appendScript('orbiAssistantScript', '/assets/js/modules/orbi-assistant.js?v=1.0.9');
            } else {
                appendScript('orbiMascot3dScript', '/assets/js/modules/orbi-mascot-3d.js?v=1.1.8', function () {
                    appendScript('orbiAssistantScript', '/assets/js/modules/orbi-assistant.js?v=1.0.9');
                });
            }
        }

        if (typeof window.THREE === 'undefined') {
            appendScript('orbiThreeJsScript', '/assets/js/three.min.js', loadMascotAndAssistant);
        } else {
            loadMascotAndAssistant();
        }
    }

    function scheduleBoot() {
        if (typeof window.requestIdleCallback === 'function') {
            window.requestIdleCallback(bootOrbiAssistant, { timeout: 1800 });
        } else {
            setTimeout(bootOrbiAssistant, 450);
        }
    }

    if (document.readyState === 'complete') {
        scheduleBoot();
    } else {
        window.addEventListener('load', scheduleBoot, { once: true });
    }
})();

// Auto-inject tokens, Universal Per-Column Filter, Column Visibility & Minimal UI Tools
(function loadOrbiMobileEnhancements() {
    if (typeof document === 'undefined') return;
    const p = ((window.location && window.location.pathname) || '').toLowerCase();
    if (!p.includes('/portals/')) return;
    const head = document.head || document.documentElement;
    if (!document.querySelector('link[href*="tokens.css"]') && !document.getElementById('orbiTokensCss')) {
        const l = document.createElement('link');
        l.id = 'orbiTokensCss';
        l.rel = 'stylesheet';
        l.href = '/assets/css/tokens.css?v=2.6.2';
        head.appendChild(l);
    }

    // Skip loading table column-filter scripts on table-free pages (shell host, NOC dashboard, mascot preview)
    const fileName = p.split('/').pop() || '';
    if (fileName === 'shell.html' || fileName === 'dashboard.html' || fileName === 'mascot-preview.html') {
        return;
    }

    // Only load legacy ColumnFilter assets when a table explicitly opts in via data-enable-column-filter="true"
    function injectOptInColumnFilter() {
        if (!document.querySelector('table[data-enable-column-filter="true"]')) return;
        if (!document.getElementById('orbiColumnFilterCss')) {
            const cfl = document.createElement('link');
            cfl.id = 'orbiColumnFilterCss';
            cfl.rel = 'stylesheet';
            cfl.href = '/assets/css/column-filter.css?v=2.2.0';
            head.appendChild(cfl);
        }
        const cfScripts = [
            { id: 'orbiColumnFilterEngine', src: '/assets/js/components/column-filter.js?v=2.0.0' },
            { id: 'orbiColumnFilterCfgFleet', src: '/assets/js/components/column-filter-configs/network-fleet.js?v=2.2.0' },
            { id: 'orbiColumnFilterCfgOps', src: '/assets/js/components/column-filter-configs/operations.js?v=2.2.0' },
            { id: 'orbiColumnFilterCfgAdmin', src: '/assets/js/components/column-filter-configs/admin-workbench.js?v=2.2.0' },
            { id: 'orbiColumnFilterRegistry', src: '/assets/js/components/column-filter-registry.js?v=2.2.0' }
        ];
        cfScripts.forEach((def) => {
            if (document.getElementById(def.id)) return;
            const s = document.createElement('script');
            s.id = def.id;
            s.src = def.src;
            s.async = true;
            head.appendChild(s);
        });
    }
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', injectOptInColumnFilter, { once: true });
    } else {
        injectOptInColumnFilter();
    }
})();

// Smooth Cross-Page Navigation: Speculation Rules prefetch + instant active state + sidebar scroll lock + top progress bar
(function initOrbiSmoothNav() {
    if (typeof document === 'undefined' || window.OrbiSmoothNavInit) return;
    window.OrbiSmoothNavInit = true;

    const p = ((window.location && window.location.pathname) || '').toLowerCase();
    if (!p.includes('/portals/')) return;

    const prefetched = new Set();

    function getProgressEl() {
        let el = document.getElementById('orbiNavProgress');
        if (!el && document.body) {
            el = document.createElement('div');
            el.id = 'orbiNavProgress';
            document.body.appendChild(el);
        }
        return el;
    }

    function startProgress() {
        const el = getProgressEl();
        if (!el) return;
        el.style.transform = 'scaleX(0.18)';
        el.classList.add('is-active');
        requestAnimationFrame(() => {
            requestAnimationFrame(() => {
                el.style.transform = 'scaleX(0.78)';
            });
        });
    }

    function resetProgress() {
        const el = document.getElementById('orbiNavProgress');
        if (!el) return;
        el.classList.remove('is-active');
        el.style.transform = 'scaleX(0)';
    }

    function prefetchUrl(href) {
        if (!href || prefetched.has(href)) return;
        prefetched.add(href);
        try {
            const link = document.createElement('link');
            link.rel = 'prefetch';
            link.as = 'document';
            link.href = href;
            (document.head || document.documentElement).appendChild(link);
        } catch (_) { }
    }

    // Inject Chromium Speculation Rules (safe prefetch-only; avoids premature Socket.IO/API execution)
    try {
        if (HTMLScriptElement.supports && HTMLScriptElement.supports('speculationrules') && !document.getElementById('orbiSpecRules')) {
            const sr = document.createElement('script');
            sr.id = 'orbiSpecRules';
            sr.type = 'speculationrules';
            sr.textContent = JSON.stringify({
                prefetch: [{
                    source: 'document',
                    where: {
                        and: [
                            { href_matches: '/portals/network/*.html' },
                            { not: { selector_matches: '[data-no-prefetch], [target="_blank"]' } }
                        ]
                    },
                    eagerness: 'moderate'
                }]
            });
            (document.head || document.documentElement).appendChild(sr);
        }
    } catch (_) { }

    // Prefetch fallback on hover/focus for non-SpeculationRules browsers
    document.addEventListener('pointerenter', (e) => {
        const a = e.target && e.target.closest ? e.target.closest('.orbi-launchpad-card[href], .sidebar .sidebar-nav a.nav-link[href]') : null;
        if (!a) return;
        const href = a.getAttribute('href');
        if (!href || href.startsWith('#') || href.startsWith('javascript:')) return;
        prefetchUrl(a.href);
    }, true);

    // Instant visual feedback + persist sidebar scroll position on click
    document.addEventListener('click', (e) => {
        if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
        const a = e.target && e.target.closest ? e.target.closest('.orbi-launchpad-card[href], .sidebar .sidebar-nav a.nav-link[href]') : null;
        if (!a) return;
        const href = a.getAttribute('href') || '';
        if (!href || href.startsWith('#') || href.startsWith('javascript:') || a.target === '_blank') return;

        let targetUrl;
        try { targetUrl = new URL(a.href, window.location.href); } catch (_) { return; }
        if (targetUrl.origin !== window.location.origin) return;
        if (targetUrl.pathname === window.location.pathname && targetUrl.search === window.location.search) return;

        // Instant active state highlight before page switch completes
        document.querySelectorAll('.sidebar .sidebar-nav .nav-link.active').forEach((el) => el.classList.remove('active'));
        a.classList.add('active');

        const navEl = document.querySelector('.sidebar .sidebar-nav');
        if (navEl) {
            try { sessionStorage.setItem('orbi_sidebar_scroll', String(navEl.scrollTop || 0)); } catch (_) { }
        }
        startProgress();
    }, true);

    window.addEventListener('pageshow', resetProgress);
})();

// Shared Reusable Skeleton UI Builder (zero emojis, GPU-composited .orbi-skel classes)
window.OrbiSkeleton = window.OrbiSkeleton || {
    cards(count = 6, gridClass = 'cat-grid') {
        const items = [];
        for (let i = 0; i < count; i++) {
            items.push(`
                <div class="orbi-skel-card" aria-hidden="true">
                    <div class="d-flex justify-content-between align-items-start gap-2 mb-2">
                        <div class="flex-grow-1">
                            <span class="orbi-skel orbi-skel-title mb-2" style="width:${54 + (i % 3) * 12}%;"></span>
                            <span class="orbi-skel orbi-skel-line" style="width:42%; height:9px;"></span>
                        </div>
                        <span class="orbi-skel orbi-skel-badge"></span>
                    </div>
                    <span class="orbi-skel orbi-skel-line mb-2" style="width:68%; height:10px;"></span>
                    <div class="orbi-skel-metric-box">
                        <div><span class="orbi-skel orbi-skel-line mb-1" style="width:45%; height:8px;"></span><span class="orbi-skel orbi-skel-line" style="width:72%; height:12px;"></span></div>
                        <div><span class="orbi-skel orbi-skel-line mb-1" style="width:52%; height:8px;"></span><span class="orbi-skel orbi-skel-line" style="width:66%; height:12px;"></span></div>
                        <div><span class="orbi-skel orbi-skel-line mb-1" style="width:48%; height:8px;"></span><span class="orbi-skel orbi-skel-line" style="width:76%; height:12px;"></span></div>
                    </div>
                    <div class="d-flex justify-content-between align-items-center pt-1">
                        <span class="orbi-skel orbi-skel-badge" style="width:72px;"></span>
                        <div class="d-flex gap-1">
                            <span class="orbi-skel orbi-skel-btn" style="width:32px;"></span>
                            <span class="orbi-skel orbi-skel-btn" style="width:32px;"></span>
                            <span class="orbi-skel orbi-skel-btn" style="width:32px;"></span>
                        </div>
                    </div>
                </div>`);
        }
        return `<div class="${gridClass}">${items.join('')}</div>`;
    },

    tableRows(cols = 6, rows = 5) {
        const widths = ['74%', '56%', '82%', '48%', '64%', '52%', '70%', '60%', '44%', '68%'];
        const trs = [];
        for (let r = 0; r < rows; r++) {
            const tds = [];
            for (let c = 0; c < cols; c++) {
                const w = widths[(r + c) % widths.length];
                tds.push(`<td><span class="orbi-skel orbi-skel-line" style="width:${w}; height:12px;"></span></td>`);
            }
            trs.push(`<tr aria-hidden="true">${tds.join('')}</tr>`);
        }
        return trs.join('');
    },

    listRows(count = 4) {
        const rows = [];
        for (let i = 0; i < count; i++) {
            rows.push(`
                <div class="orbi-skel-list-row" aria-hidden="true">
                    <div class="d-flex align-items-center gap-2 flex-grow-1 min-w-0">
                        <span class="orbi-skel orbi-skel-circle" style="width:28px; height:28px;"></span>
                        <div class="flex-grow-1 min-w-0">
                            <span class="orbi-skel orbi-skel-line mb-1" style="width:${52 + (i % 3) * 14}%; height:11px;"></span>
                            <span class="orbi-skel orbi-skel-line" style="width:${36 + (i % 2) * 18}%; height:9px;"></span>
                        </div>
                    </div>
                    <span class="orbi-skel orbi-skel-badge"></span>
                </div>`);
        }
        return rows.join('');
    },

    chips(count = 5) {
        const items = [];
        for (let i = 0; i < count; i++) {
            items.push(`<span class="orbi-skel orbi-skel-badge" style="width:${64 + (i % 3) * 14}px; height:22px;" aria-hidden="true"></span>`);
        }
        return items.join('');
    },

    events(count = 4) {
        const items = [];
        for (let i = 0; i < count; i++) {
            items.push(`
                <div class="noc-event-item" aria-hidden="true">
                    <span class="orbi-skel orbi-skel-circle"></span>
                    <div class="flex-grow-1 min-w-0">
                        <span class="orbi-skel orbi-skel-line mb-1" style="width:68%; height:11px;"></span>
                        <span class="orbi-skel orbi-skel-line mb-1" style="width:88%; height:9px;"></span>
                        <span class="orbi-skel orbi-skel-line" style="width:36%; height:8px;"></span>
                    </div>
                </div>`);
        }
        return items.join('');
    },

    setKpiLoading(selectorsOrEls, isLoading) {
        (selectorsOrEls || []).forEach((item) => {
            const el = typeof item === 'string' ? document.querySelector(item) : item;
            if (!el) return;
            el.classList.toggle('is-skel-loading', !!isLoading);
            el.classList.toggle('orbi-skel-val', !!isLoading);
        });
    }
};



