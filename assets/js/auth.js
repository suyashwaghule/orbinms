/* ========================================
   Authentication & Authorization Module
   ======================================== */

// Demo user credentials with portal access
window.DEMO_USERS = window.DEMO_USERS || {
    admin: {
        email: 'admin@joitex.com',
        password: 'admin123',
        role: 'admin',
        name: 'System Admin',
        permissions: ['all'],
        portals: ['admin', 'callcenter', 'sales', 'salesexec', 'inventory', 'network', 'finance']
    }
};
var DEMO_USERS = window.DEMO_USERS;

// Get project base path (for subdirectory hosting support)
function getBasePath() {
    const pathname = window.location.pathname;
    const hostname = window.location.hostname;

    if (hostname === 'localhost' || hostname === '127.0.0.1' || hostname === '') {
        return '';
    }
    return '';
}

// Get the correct path for navigation
function getNavigationPath(relativePath) {
    const cleanPath = relativePath.replace(/^\/+/, '');
    return `${window.location.origin}/${cleanPath}`;
}

// Role configurations with relative paths
window.ROLE_CONFIG = window.ROLE_CONFIG || {
    admin: { name: 'Admin', color: '#4f46e5', dashboard: 'portals/admin/dashboard.html' },
    callcenter: { name: 'Call Center', color: '#0d9488', dashboard: 'portals/callcenter/dashboard.html' },
    sales: { name: 'Sales Manager', color: '#2563eb', dashboard: 'portals/sales/dashboard.html' },
    salesexec: { name: 'Sales Executive', color: '#2563eb', dashboard: 'portals/salesexec/dashboard.html' },
    inventory: { name: 'Inventory Manager', color: '#7c3aed', dashboard: 'portals/inventory/dashboard.html' },
    network: { name: 'Network Admin', color: '#059669', dashboard: 'portals/network/dashboard.html' },
    finance: { name: 'Finance Manager', color: '#b45309', dashboard: 'portals/finance/dashboard.html' }
};
var ROLE_CONFIG = window.ROLE_CONFIG;

// Authentication class
// Canonical System Portals and Pages Registry for Strict Granular RBAC Enforcement
window.SYSTEM_PORTAL_PAGES = window.SYSTEM_PORTAL_PAGES || {
    sales: [
        { id: 'dashboard', file: 'dashboard.html', readKey: 'sales:dashboard:read', writeKey: 'sales:dashboard:write' },
        { id: 'leased_lines', file: 'leased-lines.html', readKey: 'sales:leased_lines:read', writeKey: 'sales:leased_lines:write' },
        { id: 'website_inquiries', file: 'website-inquiries.html', readKey: 'sales:website_inquiries:read', writeKey: 'sales:website_inquiries:write' },
        { id: 'google_leads', file: 'google-leads.html', readKey: 'sales:google_leads:read', writeKey: 'sales:google_leads:write' },
        { id: 'meta_leads', file: 'meta-leads.html', readKey: 'sales:meta_leads:read', writeKey: 'sales:meta_leads:write' },
        { id: 'callbacks', file: 'callbacks.html', readKey: 'sales:callbacks:read', writeKey: 'sales:callbacks:write' },
        { id: 'leads', file: 'leads.html', readKey: 'sales:leads:read', writeKey: 'sales:leads:write' },
        { id: 'feasibility', file: 'feasibility.html', readKey: 'sales:feasibility:read', writeKey: 'sales:feasibility:write', extraKey: 'sales:approve' },
        { id: 'commissions', file: 'commissions.html', readKey: 'sales:commissions:read', writeKey: 'sales:commissions:write' },
        { id: 'reports', file: 'reports.html', readKey: 'sales:reports:read', writeKey: 'sales:reports:write' },
        { id: 'meta_config', file: 'meta-config.html', readKey: 'sales:meta_config:read', writeKey: 'sales:meta_config:write' },
        { id: 'notifications', file: 'notifications.html', readKey: 'sales:notifications:read', writeKey: 'sales:notifications:write' }
    ],
    salesexec: [
        { id: 'dashboard', file: 'dashboard.html', readKey: 'sales:dashboard:read', writeKey: 'sales:dashboard:write' },
        { id: 'my_leads', file: 'my-leads.html', readKey: 'sales:leads:read', writeKey: 'sales:leads:write' },
        { id: 'add_lead', file: 'add-lead.html', readKey: 'sales:leads:write', writeKey: 'sales:leads:write' },
        { id: 'leads', file: 'leads.html', readKey: 'sales:leads:read', writeKey: 'sales:leads:write' },
        { id: 'feasibility', file: 'feasibility.html', readKey: 'sales:feasibility:read', writeKey: 'sales:feasibility:write', extraKey: 'sales:approve' },
        { id: 'commissions', file: 'commissions.html', readKey: 'sales:commissions:read', writeKey: 'sales:commissions:write' },
        { id: 'callbacks', file: 'callbacks.html', readKey: 'sales:callbacks:read', writeKey: 'sales:callbacks:write' },
        { id: 'notifications', file: 'notifications.html', readKey: 'sales:notifications:read', writeKey: 'sales:notifications:write' }
    ],
    callcenter: [
        { id: 'dashboard', file: 'dashboard.html', readKey: 'callcenter:dashboard:read', writeKey: 'callcenter:dashboard:write' },
        { id: 'roster', file: 'roster.html', readKey: 'callcenter:roster:read', writeKey: 'callcenter:roster:write' },
        { id: 'create_inquiry', file: 'create-inquiry.html', readKey: 'callcenter:create_inquiry:read', writeKey: 'callcenter:create_inquiry:write' },
        { id: 'my_inquiries', file: 'my-inquiries.html', readKey: 'callcenter:my_inquiries:read', writeKey: 'callcenter:my_inquiries:write' },
        { id: 'callbacks', file: 'callbacks.html', readKey: 'callcenter:callbacks:read', writeKey: 'callcenter:callbacks:write' },
        { id: 'status_board', file: 'status-board.html', readKey: 'callcenter:status_board:read', writeKey: 'callcenter:status_board:write' },
        { id: 'network', file: 'network.html', readKey: 'callcenter:network:read', writeKey: 'callcenter:network:write' },
        { id: 'olt_details', file: 'olt-details.html', readKey: 'callcenter:olt_details:read', writeKey: 'callcenter:olt_details:write', extraKey: 'callcenter:reboot_onu' },
        { id: 'notifications', file: 'notifications.html', readKey: 'callcenter:notifications:read', writeKey: 'callcenter:notifications:write' }
    ],
    inventory: [
        { id: 'dashboard', file: 'dashboard.html', readKey: 'inventory:dashboard:read', writeKey: 'inventory:dashboard:write' },
        { id: 'receive', file: 'receive.html', readKey: 'inventory:receive:read', writeKey: 'inventory:receive:write' },
        { id: 'dispatch', file: 'dispatch.html', readKey: 'inventory:dispatch:read', writeKey: 'inventory:dispatch:write' },
        { id: 'returns', file: 'returns.html', readKey: 'inventory:returns:read', writeKey: 'inventory:returns:write' },
        { id: 'faulty', file: 'faulty.html', readKey: 'inventory:faulty:read', writeKey: 'inventory:faulty:write' },
        { id: 'transfers', file: 'transfers.html', readKey: 'inventory:transfers:read', writeKey: 'inventory:transfers:write' },
        { id: 'catalog', file: 'catalog.html', readKey: 'inventory:catalog:read', writeKey: 'inventory:catalog:write' },
        { id: 'serials', file: 'serials.html', readKey: 'inventory:serials:read', writeKey: 'inventory:serials:write' },
        { id: 'adjustments', file: 'adjustments.html', readKey: 'inventory:adjustments:read', writeKey: 'inventory:adjustments:write' },
        { id: 'transactions', file: 'transactions.html', readKey: 'inventory:transactions:read', writeKey: 'inventory:transactions:write' },
        { id: 'barcode_tags', file: 'barcode-tags.html', readKey: 'inventory:barcode_tags:read', writeKey: 'inventory:barcode_tags:write' },
        { id: 'stores', file: 'stores.html', readKey: 'inventory:stores:read', writeKey: 'inventory:stores:write' },
        { id: 'engineers', file: 'engineers.html', readKey: 'inventory:engineers:read', writeKey: 'inventory:engineers:write' },
        { id: 'vendors', file: 'vendors.html', readKey: 'inventory:vendors:read', writeKey: 'inventory:vendors:write' },
        { id: 'categories', file: 'categories.html', readKey: 'inventory:categories:read', writeKey: 'inventory:categories:write' },
        { id: 'reports', file: 'reports.html', readKey: 'inventory:reports:read', writeKey: 'inventory:reports:write' },
        { id: 'notifications', file: 'notifications.html', readKey: 'inventory:notifications:read', writeKey: 'inventory:notifications:write' }
    ],
    finance: [
        { id: 'dashboard', file: 'dashboard.html', readKey: 'finance:dashboard:read', writeKey: 'finance:dashboard:write' },
        { id: 'expenses', file: 'expenses.html', readKey: 'finance:expenses:read', writeKey: 'finance:expenses:write' },
        { id: 'purchased_materials', file: 'purchased-materials.html', readKey: 'finance:purchased_materials:read', writeKey: 'finance:purchased_materials:write' },
        { id: 'payroll', file: 'payroll.html', readKey: 'finance:payroll:read', writeKey: 'finance:payroll:write' },
        { id: 'invoice_generator', file: 'invoice-generator.html', readKey: 'finance:invoice_generator:read', writeKey: 'finance:invoice_generator:write' },
        { id: 'company_customers', file: 'company-customers.html', readKey: 'finance:company_customers:read', writeKey: 'finance:company_customers:write' },
        { id: 'customer_collections', file: 'customer-collections.html', readKey: 'finance:customer_collections:read', writeKey: 'finance:customer_collections:write' },
        { id: 'reseller_collections', file: 'reseller-collections.html', readKey: 'finance:reseller_collections:read', writeKey: 'finance:reseller_collections:write' },
        { id: 'operator_collections', file: 'operator-collections.html', readKey: 'finance:operator_collections:read', writeKey: 'finance:operator_collections:write' },
        { id: 'ip_collections', file: 'ip-collections.html', readKey: 'finance:ip_collections:read', writeKey: 'finance:ip_collections:write' },
        { id: 'vendors', file: 'vendors.html', readKey: 'finance:vendors:read', writeKey: 'finance:vendors:write' },
        { id: 'licenses', file: 'licenses.html', readKey: 'finance:licenses:read', writeKey: 'finance:licenses:write' },
        { id: 'renewals', file: 'renewals.html', readKey: 'finance:renewals:read', writeKey: 'finance:renewals:write' },
        { id: 'notifications', file: 'notifications.html', readKey: 'finance:notifications:read', writeKey: 'finance:notifications:write' }
    ],
    network: [
        { id: 'dashboard', file: 'dashboard.html', readKey: 'network:dashboard:read', writeKey: 'network:dashboard:write' },
        { id: 'olt_details', file: 'olt-details.html', readKey: 'network:olt_details:read', writeKey: 'network:olt_details:write', extraKey: 'network:reboot_onu' },
        { id: 'switches', file: 'switches.html', readKey: 'network:switches:read', writeKey: 'network:switches:write' },
        { id: 'mikrotik_ccr', file: 'mikrotik-ccr.html', readKey: 'network:mikrotik_ccr:read', writeKey: 'network:mikrotik_ccr:write' },
        { id: 'servers', file: 'servers.html', readKey: 'network:servers:read', writeKey: 'network:servers:write' },
        { id: 'leased_lines', file: 'leased-lines.html', readKey: 'network:leased_lines:read', writeKey: 'network:leased_lines:write' },
        { id: 'ip_management', file: 'ip-management.html', readKey: 'network:ip_management:read', writeKey: 'network:ip_management:write' },
        { id: 'gis_map', file: 'gis-map.html', readKey: 'network:gis_map:read', writeKey: 'network:gis_map:write' },
        { id: 'downtime', file: 'downtime.html', readKey: 'network:downtime:read', writeKey: 'network:downtime:write' },
        { id: 'services', file: 'services.html', readKey: 'network:services:read', writeKey: 'network:services:write' },
        { id: 'alerts', file: 'alerts.html', readKey: 'network:alerts:read', writeKey: 'network:alerts:write' },
        { id: 'onu_operations', file: 'onu-operations.html', readKey: 'network:onu_operations:read', writeKey: 'network:onu_operations:write' },
        { id: 'notifications', file: 'notifications.html', readKey: 'network:notifications:read', writeKey: 'network:notifications:write' }
    ],
    admin: [
        { id: 'dashboard', file: 'dashboard.html', readKey: 'admin:dashboard:read', writeKey: 'admin:dashboard:write' },
        { id: 'users', file: 'users.html', readKey: 'admin:users:read', writeKey: 'admin:users:write' },
        { id: 'plans', file: 'plans.html', readKey: 'admin:plans:read', writeKey: 'admin:plans:write' },
        { id: 'letterhead', file: 'letterhead.html', readKey: 'admin:letterhead:read', writeKey: 'admin:letterhead:write' },
        { id: 'reports', file: 'reports.html', readKey: 'admin:reports:read', writeKey: 'admin:reports:write' },
        { id: 'audits', file: 'audits.html', readKey: 'admin:audits:read', writeKey: 'admin:audits:write' },
        { id: 'settings', file: 'settings.html', readKey: 'admin:settings:read', writeKey: 'admin:settings:write' },
        { id: 'notifications', file: 'notifications.html', readKey: 'admin:notifications:read', writeKey: 'admin:notifications:write' },
        { id: 'vault', file: 'vault.html', readKey: 'admin:vault:read', writeKey: 'admin:vault:write' }
    ]
};
var SYSTEM_PORTAL_PAGES = window.SYSTEM_PORTAL_PAGES;

window.Auth = class Auth {
        constructor() {
            this.currentUser = null;
            this.loadSession();
        }

        async login(email, password, remember = false) {
            try {
                const response = await fetch('/api/auth/login', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json'
                    },
                    body: JSON.stringify({ email, password })
                });

                const contentType = response.headers.get('content-type') || '';
                let data = {};
                if (contentType.includes('application/json')) {
                    data = await response.json();
                } else {
                    const text = await response.text();
                    console.error('Server returned non-JSON response:', text);
                    return { success: false, message: `Server error (${response.status}). Please verify backend service status and dependencies.` };
                }

                if (!response.ok) {
                    return { success: false, message: data.message || 'Login failed' };
                }

                const user = data.user;

                // Session metadata with access token backup for header-based API authorization
                const session = {
                    user,
                    token: data.access_token || null,
                    timestamp: new Date().toISOString(),
                    remember
                };

                localStorage.setItem('joitex_session', JSON.stringify(session));
                sessionStorage.setItem('joitex_session', JSON.stringify(session));

                this.currentUser = user;
                this.token = data.access_token || null;

                const redirectUrl = getNavigationPath(data.redirectUrl || 'select-portal.html');
                return { success: true, user, redirectUrl };

            } catch (error) {
                console.error('Login error:', error);
                return { success: false, message: 'Network error. Could not connect to backend.' };
            }
        }

        async logout() {
            // 1. Immediately purge local session and memory state
            this.clearSession();
            this.currentUser = null;
            this.token = null;

            // 2. Client-side cookie purge fallback
            try {
                document.cookie = 'access_token_cookie=; Path=/; Expires=Thu, 01 Jan 1970 00:00:01 GMT; Max-Age=0;';
                document.cookie = 'refresh_token_cookie=; Path=/api/auth/refresh; Expires=Thu, 01 Jan 1970 00:00:01 GMT; Max-Age=0;';
            } catch (e) { }

            // 3. Notify backend with bounded timeout so slow networks/servers never hang logout
            try {
                const controller = (typeof AbortController !== 'undefined') ? new AbortController() : null;
                const timeoutId = controller ? setTimeout(() => controller.abort(), 1500) : null;
                await fetch('/api/auth/logout', {
                    method: 'POST',
                    credentials: 'include',
                    signal: controller ? controller.signal : undefined
                }).catch(() => {}).finally(() => {
                    if (timeoutId) clearTimeout(timeoutId);
                });
            } catch (e) {
                // Ignore network errors
            }

            // 4. Force browser navigation to login page with logout query flag to prevent redirect loops
            const dest = (typeof getNavigationPath === 'function')
                ? getNavigationPath('index.html?logout=true')
                : '/index.html?logout=true';

            if (window.location.replace) {
                window.location.replace(dest);
            } else {
                window.location.href = dest;
            }
        }

        loadSession() {
            const sessionData = localStorage.getItem('joitex_session') || sessionStorage.getItem('joitex_session');
            if (sessionData) {
                try {
                    const session = JSON.parse(sessionData);
                    this.currentUser = session.user || null;
                    this.token = session.token || null;
                } catch {
                    this.clearSession();
                }
            }
        }

        clearSession() {
            localStorage.removeItem('joitex_session');
            sessionStorage.removeItem('joitex_session');
        }

        isAuthenticated() {
            return !!this.currentUser;
        }

        requireAuth(allowedRoles = []) {
            return this.protectPage(allowedRoles);
        }

        getCurrentPageContext() {
            const pathname = window.location.pathname.toLowerCase();
            const portalList = ['admin', 'salesexec', 'sales', 'callcenter', 'inventory', 'network', 'finance'];
            const portal = portalList.find(p => pathname.includes('/' + p + '/') || pathname.endsWith('/' + p));
            const file = pathname.split('/').pop().split('?')[0] || 'dashboard.html';
            return { portal: portal || null, file };
        }

        canAccessPage(portal, pageFileName) {
            if (!this.currentUser) return false;
            const userRole = (this.currentUser.role || '').toLowerCase().trim();
            if (userRole === 'admin' || userRole === 'system admin' || userRole === 'administrator') return true;

            const perms = Array.isArray(this.currentUser.permissions)
                ? this.currentUser.permissions.map(p => String(p).toLowerCase().trim())
                : [];
            if (perms.includes('*') || perms.includes('all')) return true;

            const pNorm = String(portal || '').toLowerCase().trim();
            if (!pNorm) return false;

            const effectivePortal = (pNorm === 'salesexec') ? 'sales' : pNorm;

            // Explicit portal wildcard grants all pages in that portal
            if (perms.includes(`${pNorm}:*`) || perms.includes(`${effectivePortal}:*`)) return true;

            const cleanFile = String(pageFileName || '').split('/').pop().split('?')[0].toLowerCase().trim();
            if (!cleanFile || cleanFile === '403.html' || cleanFile === 'select-portal.html') return true;

            const pages = (window.SYSTEM_PORTAL_PAGES && (window.SYSTEM_PORTAL_PAGES[pNorm] || window.SYSTEM_PORTAL_PAGES[effectivePortal])) || [];
            const pageDef = pages.find(p => p.file.toLowerCase() === cleanFile || p.id.toLowerCase() === cleanFile.replace('.html', '').replace(/-/g, '_'));

            // Check if user has explicit granular page permissions configured in this portal
            const hasGranularInPortal = perms.some(p => 
                (p.startsWith(`${effectivePortal}:`) || p.startsWith(`${pNorm}:`)) && 
                !p.endsWith(':*') && 
                p !== `${effectivePortal}:read` && 
                p !== `${effectivePortal}:write` && 
                p !== `${pNorm}:read` && 
                p !== `${pNorm}:write`
            );

            if (pageDef) {
                const hasPageRead = perms.includes(pageDef.readKey.toLowerCase());
                const hasPageWrite = perms.includes(pageDef.writeKey.toLowerCase());
                const hasPageExtra = Boolean(pageDef.extraKey && perms.includes(pageDef.extraKey.toLowerCase()));

                if (hasPageRead || hasPageWrite || hasPageExtra) {
                    return true;
                }

                if (hasGranularInPortal) {
                    // Strict granular isolation: user has granular privileges configured but not this page
                    return false;
                }

                // Non-granular accounts fallback: coarse portal write/read keys
                if (perms.includes(`${effectivePortal}:write`) || perms.includes(`${pNorm}:write`) ||
                    perms.includes(`${effectivePortal}:read`) || perms.includes(`${pNorm}:read`)) {
                    return true;
                }

                // If user has no permissions in this portal, access is strictly denied
                return false;
            }

            // Unmapped page fallback
            if (!hasGranularInPortal) {
                if (perms.includes(`${effectivePortal}:write`) || perms.includes(`${pNorm}:write`) ||
                    perms.includes(`${effectivePortal}:read`) || perms.includes(`${pNorm}:read`)) {
                    return true;
                }
            }

            return false;
        }

        isPageReadOnly(portal, pageFileName) {
            if (!this.currentUser) return true;
            const userRole = (this.currentUser.role || '').toLowerCase().trim();
            if (userRole === 'admin' || userRole === 'system admin' || userRole === 'administrator') return false;

            const perms = Array.isArray(this.currentUser.permissions)
                ? this.currentUser.permissions.map(p => String(p).toLowerCase().trim())
                : [];
            if (perms.includes('*') || perms.includes('all')) return false;

            const pNorm = String(portal || '').toLowerCase().trim();
            const effectivePortal = (pNorm === 'salesexec') ? 'sales' : pNorm;

            if (perms.includes(`${pNorm}:*`) || perms.includes(`${effectivePortal}:*`)) return false;

            const cleanFile = String(pageFileName || '').split('/').pop().split('?')[0].toLowerCase().trim();
            const pages = (window.SYSTEM_PORTAL_PAGES && (window.SYSTEM_PORTAL_PAGES[pNorm] || window.SYSTEM_PORTAL_PAGES[effectivePortal])) || [];
            const pageDef = pages.find(p => p.file.toLowerCase() === cleanFile || p.id.toLowerCase() === cleanFile.replace('.html', '').replace(/-/g, '_'));

            if (pageDef) {
                const hasWrite = perms.includes(pageDef.writeKey.toLowerCase()) || 
                                 Boolean(pageDef.extraKey && perms.includes(pageDef.extraKey.toLowerCase()));
                if (hasWrite) return false;

                const hasRead = perms.includes(pageDef.readKey.toLowerCase());
                if (hasRead) return true;
            }

            // Check coarse portal fallback
            if (perms.includes(`${effectivePortal}:write`) || perms.includes(`${pNorm}:write`)) return false;
            if (perms.includes(`${effectivePortal}:read`) || perms.includes(`${pNorm}:read`)) return true;

            return true;
        }

        isCurrentPageReadOnly() {
            const ctx = this.getCurrentPageContext();
            if (!ctx.portal || !ctx.file) return false;
            if (ctx.file === '403.html' || ctx.file === 'select-portal.html' || ctx.file === 'index.html') return false;
            return this.isPageReadOnly(ctx.portal, ctx.file);
        }

        canWriteCurrentPage() {
            return !this.isCurrentPageReadOnly();
        }

        getFirstAccessiblePage(portal) {
            const pNorm = String(portal || '').toLowerCase().trim();
            const effectivePortal = (pNorm === 'salesexec') ? 'sales' : pNorm;
            const pages = (window.SYSTEM_PORTAL_PAGES && (window.SYSTEM_PORTAL_PAGES[pNorm] || window.SYSTEM_PORTAL_PAGES[effectivePortal])) || [];
            for (const page of pages) {
                if (this.canAccessPage(pNorm, page.file)) {
                    return page;
                }
            }
            return null;
        }

        protectPage(allowedRoles = []) {
            if (!this.isAuthenticated()) {
                window.location.href = getNavigationPath('index.html');
                return false;
            }

            const userRole = (this.currentUser?.role || '').toLowerCase().trim();
            if (userRole === 'admin' || userRole === 'system admin' || userRole === 'administrator') {
                return true;
            }

            const perms = Array.isArray(this.currentUser.permissions)
                ? this.currentUser.permissions.map(p => String(p).toLowerCase().trim())
                : [];
            if (perms.includes('all') || perms.includes('*')) {
                return true;
            }

            // Extract detected portal and target HTML page from current URL
            const pathname = window.location.pathname.toLowerCase();
            const portalList = ['admin', 'salesexec', 'sales', 'callcenter', 'inventory', 'network', 'finance'];
            const currentPortal = portalList.find(p => pathname.includes('/' + p + '/') || pathname.endsWith('/' + p));
            const currentPageFile = pathname.split('/').pop().split('?')[0] || 'dashboard.html';

            // 1. Portal-level verification
            if (allowedRoles.length > 0) {
                const lowerAllowed = allowedRoles.map(r => String(r).toLowerCase().trim());
                const userPortals = Array.isArray(this.currentUser.portals)
                    ? this.currentUser.portals.map(p => String(p).toLowerCase().trim())
                    : [];
                const hasPortalRole = lowerAllowed.includes(userRole) || lowerAllowed.some(r => userPortals.includes(r));
                if (!hasPortalRole) {
                    console.warn(`[RBAC] Portal access denied for role "${userRole}" to [${lowerAllowed.join(', ')}]`);
                    window.location.href = getNavigationPath('portals/403.html');
                    return false;
                }
            }

            // 2. Strict Granular Page-level verification
            if (currentPortal && currentPageFile && !currentPageFile.includes('403') && !currentPageFile.includes('index') && !currentPageFile.includes('select-portal')) {
                if (!this.canAccessPage(currentPortal, currentPageFile)) {
                    console.warn(`[RBAC] Strict page permission denied for "${currentPageFile}" in portal "${currentPortal}" to ${this.currentUser.email}`);
                    window.location.href = getNavigationPath('portals/403.html');
                    return false;
                }

                if (this.isPageReadOnly(currentPortal, currentPageFile)) {
                    this.enforceReadOnlyMode(currentPortal, currentPageFile);
                }
            }

            return true;
        }

        enforceReadOnlyMode(portal, pageFileName) {
            if (document.body.classList.contains('rbac-readonly-mode')) {
                this.applyReadOnlyDomLocks();
                return;
            }

            document.body.classList.add('rbac-readonly-mode');
            document.body.setAttribute('data-rbac-readonly', 'true');

            // 1. Inject Read-Only Banner if not present
            if (!document.getElementById('rbacReadOnlyBanner')) {
                const banner = document.createElement('div');
                banner.id = 'rbacReadOnlyBanner';
                banner.className = 'alert alert-warning py-1.5 px-3 mb-3 d-flex align-items-center justify-content-between rbac-readonly-banner';
                banner.style.cssText = 'font-size: 0.8rem; border-left: 4px solid #f59e0b; background-color: #fffbeb; color: #92400e; border-radius: 6px; box-shadow: 0 1px 3px rgba(0,0,0,0.05); margin-top: 8px; z-index: 10; position: relative;';
                banner.innerHTML = `
                    <div class="d-flex align-items-center gap-2">
                        <i class="bi bi-shield-lock-fill text-warning fs-6"></i>
                        <span><strong>Read-Only Mode:</strong> You have viewing privileges for this sub-module. Modifying, creating, editing, and deleting records are restricted by your administrator.</span>
                    </div>
                    <span class="badge bg-warning text-dark py-1 px-2 fw-semibold" style="font-size: 0.68rem; letter-spacing: 0.5px;">VIEW ONLY</span>
                `;

                const targetContainer = document.querySelector('.main-content') || 
                                        document.querySelector('.content-wrapper') || 
                                        document.querySelector('.container-fluid') || 
                                        document.querySelector('main') || 
                                        document.body;
                if (targetContainer) {
                    targetContainer.insertBefore(banner, targetContainer.firstChild);
                }
            }

            // 2. Inject Read-Only Guard CSS
            if (!document.getElementById('rbacReadOnlyStyles')) {
                const style = document.createElement('style');
                style.id = 'rbacReadOnlyStyles';
                style.textContent = `
                    body.rbac-readonly-mode .rbac-write-action,
                    body.rbac-readonly-mode [data-rbac-write="true"],
                    body.rbac-readonly-mode .btn-rbac-write {
                        display: none !important;
                    }
                    body.rbac-readonly-mode .rbac-disabled-action {
                        pointer-events: none !important;
                        opacity: 0.38 !important;
                        cursor: not-allowed !important;
                        filter: grayscale(80%) !important;
                    }
                `;
                document.head.appendChild(style);
            }

            // 3. Scan DOM and apply locks
            this.applyReadOnlyDomLocks();

            // 4. Attach MutationObserver to protect dynamically rendered elements
            if (!window._rbacObserver) {
                let debounceTimer = null;
                window._rbacObserver = new MutationObserver(() => {
                    clearTimeout(debounceTimer);
                    debounceTimer = setTimeout(() => {
                        this.applyReadOnlyDomLocks();
                    }, 80);
                });
                window._rbacObserver.observe(document.body, { childList: true, subtree: true });
            }
        }

        applyReadOnlyDomLocks() {
            if (!document.body || !document.body.classList.contains('rbac-readonly-mode')) return;

            // A. Top-level action buttons: Add, Create, New, Import, Upload, Settle, Dispatch, Adjust, Pay
            const actionButtons = document.querySelectorAll('button, a.btn, input[type="button"], input[type="submit"]');
            actionButtons.forEach(btn => {
                const text = (btn.textContent || '').trim().toLowerCase();
                const aria = (btn.getAttribute('aria-label') || '').toLowerCase();
                const title = (btn.getAttribute('title') || '').toLowerCase();
                const target = (btn.getAttribute('data-bs-target') || '').toLowerCase();
                const onclickStr = (btn.getAttribute('onclick') || '').toLowerCase();
                const id = (btn.id || '').toLowerCase();

                // Safe check: Search, filter, export, print, details, view, history, cancel, close, logout
                const isSafe = text.includes('search') || text.includes('filter') || text.includes('export') || 
                               text.includes('print') || text.includes('history') || text.includes('details') || 
                               text.includes('view') || text.includes('cancel') || text.includes('close') || 
                               text.includes('dismiss') || text.includes('logout') || text.includes('switch portal') ||
                               id.includes('theme') || id.includes('search') || id.includes('filter') ||
                               target.includes('history') || target.includes('details') || target.includes('view') ||
                               id.includes('quickportal');

                if (isSafe) return;

                // Mutating trigger patterns
                const isMutatingTrigger = 
                    text.startsWith('+') || 
                    text.includes('add ') || text === 'add' ||
                    text.includes('create') || 
                    text.includes('new ') || 
                    text.includes('import') || 
                    text.includes('upload') ||
                    text.includes('revert') ||
                    text.includes('disburse') ||
                    text.includes('record payment') ||
                    text.includes('settle') ||
                    text.includes('dispatch') ||
                    text.includes('batch') ||
                    target.includes('add') || target.includes('create') || target.includes('new') ||
                    onclickStr.includes('openadd') || onclickStr.includes('opencreate') || onclickStr.includes('save') || onclickStr.includes('submit');

                if (isMutatingTrigger) {
                    btn.style.display = 'none';
                    btn.setAttribute('data-rbac-hidden', 'true');
                }
            });

            // B. Table Action Buttons (Edit, Delete, Pay, Revert, Settle, Action dropdowns)
            const tableActions = document.querySelectorAll('.table button, .table a.btn, .table .btn-group, .table td:last-child a, .table td:last-child button, .table [onclick]');
            tableActions.forEach(el => {
                const text = (el.textContent || '').trim().toLowerCase();
                const title = (el.getAttribute('title') || '').toLowerCase();
                const onclickStr = (el.getAttribute('onclick') || '').toLowerCase();
                const hasIconEdit = el.querySelector('.bi-pencil, .bi-pencil-square, .bi-pen');
                const hasIconDelete = el.querySelector('.bi-trash, .bi-trash-fill, .bi-x-circle');
                const hasIconPay = el.querySelector('.bi-cash, .bi-currency-rupee, .bi-credit-card');
                const hasIconAction = el.querySelector('.bi-arrow-repeat, .bi-arrow-counterclockwise, .bi-box-arrow-up-right, .bi-arrow-return-left');

                const isSafe = text.includes('history') || text.includes('details') || text.includes('view') || 
                               text.includes('print') || el.querySelector('.bi-eye, .bi-clock-history, .bi-printer, .bi-file-earmark-pdf');
                if (isSafe) return;

                const isTableMutation = hasIconEdit || hasIconDelete || hasIconPay || hasIconAction ||
                    text.includes('edit') || text.includes('delete') || text.includes('pay') || text.includes('revert') ||
                    text.includes('settle') || text.includes('dispatch') || text.includes('adjust') || text.includes('void') ||
                    title.includes('edit') || title.includes('delete') || title.includes('pay') || title.includes('revert') ||
                    onclickStr.includes('edit') || onclickStr.includes('delete') || onclickStr.includes('pay') || onclickStr.includes('revert') ||
                    onclickStr.includes('settle') || onclickStr.includes('dispatch') || onclickStr.includes('adjust');

                if (isTableMutation) {
                    el.classList.add('rbac-disabled-action');
                    el.setAttribute('disabled', 'true');
                    el.setAttribute('title', 'Restricted: Read-Only Mode');
                    el.onclick = function(e) { e.preventDefault(); e.stopPropagation(); return false; };
                }
            });

            // C. Form Modals: Disable inputs and hide submit/save buttons
            const modals = document.querySelectorAll('.modal');
            modals.forEach(modal => {
                const modalId = (modal.id || '').toLowerCase();
                if (modalId.includes('history') || modalId.includes('view') || modalId.includes('details') || modalId.includes('info')) {
                    return;
                }

                const inputs = modal.querySelectorAll('input:not([type="hidden"]):not([type="search"]), select, textarea');
                inputs.forEach(input => {
                    input.disabled = true;
                    input.setAttribute('title', 'Restricted: Read-Only Mode');
                });

                const footerButtons = modal.querySelectorAll('.modal-footer button, .modal-footer input[type="submit"]');
                footerButtons.forEach(btn => {
                    const text = (btn.textContent || '').trim().toLowerCase();
                    const isClose = text.includes('close') || text.includes('cancel') || text.includes('dismiss') || btn.getAttribute('data-bs-dismiss');
                    if (!isClose) {
                        btn.style.display = 'none';
                        btn.setAttribute('data-rbac-hidden', 'true');
                    }
                });
            });
        }

        async syncUserProfile() {
            if (!this.isAuthenticated()) return;
            try {
                const response = await fetch('/api/auth/me', {
                    method: 'GET',
                    credentials: 'include'
                });
                if (!response.ok) {
                    if (response.status === 401) {
                        console.warn('[RBAC] Session invalidated on server. Logging out...');
                        this.logout();
                    }
                    return;
                }
                const data = await response.json();
                const user = data.user || data;
                if (!user) return;

                if (user.is_active === false) {
                    console.warn('[RBAC] User account deactivated. Logging out...');
                    this.logout();
                    return;
                }

                const sessionData = localStorage.getItem('joitex_session') || sessionStorage.getItem('joitex_session');
                let session = {};
                if (sessionData) {
                    try { session = JSON.parse(sessionData); } catch(e) {}
                }
                session.user = user;
                localStorage.setItem('joitex_session', JSON.stringify(session));
                sessionStorage.setItem('joitex_session', JSON.stringify(session));
                this.currentUser = user;

                const ctx = this.getCurrentPageContext();
                if (ctx.portal && ctx.file && ctx.file !== '403.html' && ctx.file !== 'select-portal.html') {
                    if (!this.canAccessPage(ctx.portal, ctx.file)) {
                        console.warn(`[RBAC] Access revoked dynamically for ${ctx.file} in portal ${ctx.portal}`);
                        window.location.replace(getNavigationPath('portals/403.html'));
                        return;
                    }
                    if (this.isPageReadOnly(ctx.portal, ctx.file)) {
                        this.enforceReadOnlyMode(ctx.portal, ctx.file);
                    }
                }
            } catch (err) {
                // Ignore network glitch during sync
            }
        }

        getCurrentUser() {
            return this.currentUser;
        }

        getUser() {
            return this.currentUser;
        }

        hasPermission(req) {
            if (!this.currentUser) return false;
            const role = (this.currentUser.role || '').toLowerCase();
            if (role === 'admin' || role === 'system admin' || role === 'administrator') return true;

            const perms = Array.isArray(this.currentUser.permissions)
                ? this.currentUser.permissions.map(p => String(p).toLowerCase().trim())
                : [];
            if (perms.includes('*') || perms.includes('all')) return true;

            const reqNorm = String(req).toLowerCase().trim();
            if (perms.includes(reqNorm)) return true;

            if (reqNorm.includes(':')) {
                const parts = reqNorm.split(':');
                const mod = parts[0];
                const action = parts[parts.length - 1];

                // 1. Module wildcard or module presence
                if (perms.includes(`${mod}:*`) || perms.includes(mod)) return true;

                // 2. General module write grants all actions in that module
                if (perms.includes(`${mod}:write`)) return true;

                // 3. General module read grants sub-module read
                if (action === 'read' && perms.includes(`${mod}:read`)) return true;

                // 4. Sub-module 3-part check (e.g. 'sales:leads:read' or 'sales:leads:write')
                if (parts.length >= 3) {
                    const sub = parts[1];
                    if (perms.includes(`${mod}:${sub}:*`)) return true;
                    if (action === 'read' && perms.includes(`${mod}:${sub}:write`)) return true;
                }

                // 5. 2-part general write check: any sub-module write grants general module write
                if (parts.length === 2 && action === 'write') {
                    if (perms.some(p => p.startsWith(`${mod}:`) && p.endsWith(':write'))) return true;
                }

                // 6. 2-part general read check: any sub-module permission in that module grants general module read
                if (parts.length === 2 && action === 'read') {
                    if (perms.some(p => p.startsWith(`${mod}:`))) return true;
                }

                // Special case: sales:approve grants sales:write
                if (action === 'write' && mod === 'sales' && (perms.includes('sales:approve') || perms.includes('sales:feasibility:write'))) return true;

                return false;
            } else {
                return perms.some(p => p.startsWith(`${reqNorm}:`)) || 
                       (Array.isArray(this.currentUser.portals) && this.currentUser.portals.map(p => String(p).toLowerCase()).includes(reqNorm));
            }
        }

        hasPagePermission(portal, page, action = 'read') {
            const pNorm = String(portal).toLowerCase();
            const pgNorm = String(page).toLowerCase().replace(/-/g, '_');
            const actNorm = String(action).toLowerCase();
            return this.hasPermission(`${pNorm}:${pgNorm}:${actNorm}`);
        }

        canWrite(module) {
            return this.hasPermission(`${module}:write`);
        }

        async checkResponse(response) {
            if (response.status === 401) {
                console.warn('Unauthorized request detected. Logging out...');
                this.logout();
                return false;
            }
            return true;
        }
    };
var Auth = window.Auth;

if (typeof window.auth === 'undefined' || !(window.auth instanceof window.Auth)) {
    window.auth = new window.Auth();
} else {
    // If instance was already created, ensure new methods are present
    window.auth.requireAuth = function(allowedRoles = []) {
        return this.protectPage(allowedRoles);
    };
}
var auth = window.auth;
window.logout = function() {
    if (window.auth && typeof window.auth.logout === 'function') {
        return window.auth.logout();
    }
    try {
        localStorage.removeItem('joitex_session');
        sessionStorage.removeItem('joitex_session');
    } catch(e) {}
    window.location.replace('/index.html?logout=true');
};

// Helper to detect invalid or placeholder Authorization header values
function isInvalidAuthValue(val) {
    if (!val) return true;
    const clean = String(val).trim().toLowerCase();
    return clean === 'bearer null' || 
           clean === 'bearer undefined' || 
           clean === 'bearer [object object]' || 
           clean === 'bearer' || 
           clean === 'null' || 
           clean === 'undefined';
}

// Auto-intercept fetch requests to inject Authorization header if missing and catch 401/422 token expirations
if (typeof window !== 'undefined' && typeof window.fetch === 'function' && !window._authFetchIntercepted) {
    window._authFetchIntercepted = true;
    const _origFetch = window.fetch;
    window.fetch = async function (url, options) {
        options = options || {};
        const urlStr = String(url);
        if (urlStr.startsWith('/api/')) {
            if (!options.credentials) {
                options.credentials = 'include';
            }
            if (!options.headers) {
                options.headers = {};
            }
            if (options.headers instanceof Headers) {
                if (options.headers.has('Authorization') && isInvalidAuthValue(options.headers.get('Authorization'))) {
                    options.headers.delete('Authorization');
                }
                if (!options.headers.has('Authorization') && window.auth && window.auth.token) {
                    options.headers.set('Authorization', `Bearer ${window.auth.token}`);
                }
            } else if (Array.isArray(options.headers)) {
                options.headers = options.headers.filter(([k, v]) => !(k.toLowerCase() === 'authorization' && isInvalidAuthValue(v)));
                const hasAuth = options.headers.some(([k]) => k.toLowerCase() === 'authorization');
                if (!hasAuth && window.auth && window.auth.token) {
                    options.headers.push(['Authorization', `Bearer ${window.auth.token}`]);
                }
            } else if (typeof options.headers === 'object') {
                for (const k of Object.keys(options.headers)) {
                    if (k.toLowerCase() === 'authorization' && isInvalidAuthValue(options.headers[k])) {
                        delete options.headers[k];
                    }
                }
                const hasAuth = Object.keys(options.headers).some(k => k.toLowerCase() === 'authorization');
                if (!hasAuth && window.auth && window.auth.token) {
                    options.headers['Authorization'] = `Bearer ${window.auth.token}`;
                }
            }
        }
        // Read-Only client mutation blocker
        if (urlStr.startsWith('/api/') && !urlStr.startsWith('/api/auth/logout') && !urlStr.startsWith('/api/auth/refresh') && !urlStr.startsWith('/api/auth/me')) {
            const method = (options.method || 'GET').toUpperCase();
            if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(method)) {
                if (window.auth && typeof window.auth.isCurrentPageReadOnly === 'function' && window.auth.isCurrentPageReadOnly()) {
                    console.warn('[RBAC] Mutating request blocked by client read-only policy:', method, urlStr);
                    if (typeof window.Toast !== 'undefined' && typeof window.Toast.error === 'function') {
                        window.Toast.error('Permission Denied: Your account has Read-Only privileges for this page.');
                    } else if (typeof window.alert === 'function') {
                        if (!window._lastRbacAlert || Date.now() - window._lastRbacAlert > 3000) {
                            window._lastRbacAlert = Date.now();
                            alert('Permission Denied: Your account has Read-Only privileges for this page.');
                        }
                    }
                    return new Response(JSON.stringify({
                        success: false,
                        error: 'Forbidden: Read-Only mode active for this page',
                        message: 'Your account has Read-Only privileges for this sub-module. Modifications are blocked.'
                    }), {
                        status: 403,
                        statusText: 'Forbidden',
                        headers: { 'Content-Type': 'application/json' }
                    });
                }
            }
        }
        const resp = await _origFetch.apply(this, [url, options]);
        if ((resp.status === 401 || resp.status === 422) && urlStr.startsWith('/api/') && !urlStr.startsWith('/api/auth/login') && !urlStr.startsWith('/api/auth/logout')) {
            let shouldLogout = (resp.status === 401);
            if (resp.status === 422) {
                try {
                    const clone = resp.clone();
                    const body = await clone.json();
                    const msg = (body.msg || body.message || body.error || '').toLowerCase();
                    if (msg.includes('segment') || msg.includes('token') || msg.includes('signature') || msg.includes('authorization') || msg.includes('expired')) {
                        shouldLogout = true;
                    }
                } catch (e) { }
            }
            if (shouldLogout) {
                console.warn('API authentication failure (' + resp.status + ') for:', urlStr);
                if (window.auth && typeof window.auth.logout === 'function') {
                    window.auth.logout();
                }
            }
        }
        return resp;
    };
}

// Global authFetch helper
window.authFetch = function(url, options) {
    return window.fetch(url, options);
};


// Global Automatic Page Protection & Read-Only Enforcement
function autoEnforcePageSecurity() {
    if (typeof window === 'undefined' || !window.location) return;

    const pathname = window.location.pathname.toLowerCase();
    if (!pathname.includes('/portals/')) return;
    if (pathname.includes('/portals/403.html') || pathname.endsWith('/403.html')) return;
    if (pathname.includes('/portals/select-portal.html') || pathname.endsWith('/select-portal.html')) return;
    if (pathname.endsWith('/portals/') || pathname.endsWith('/portals/index.html')) {
        const destSelect = typeof getNavigationPath === 'function' ? getNavigationPath('select-portal.html') : '/select-portal.html';
        window.location.replace(destSelect);
        return;
    }

    const portalList = ['admin', 'salesexec', 'sales', 'callcenter', 'inventory', 'network', 'finance'];
    const currentPortal = portalList.find(p => pathname.includes('/' + p + '/') || pathname.endsWith('/' + p));
    const currentPageFile = pathname.split('/').pop().split('?')[0] || 'dashboard.html';

    if (!currentPortal) return;

    if (!window.auth || !window.auth.isAuthenticated()) {
        const dest = typeof getNavigationPath === 'function' ? getNavigationPath('index.html') : '/index.html';
        window.location.replace(dest);
        return;
    }

    // Strict Page Access Check: If user cannot access this page, redirect immediately to 403.html!
    const canAccess = window.auth.canAccessPage(currentPortal, currentPageFile);
    if (!canAccess) {
        console.warn(`[RBAC] Strict access denied for "${currentPageFile}" in portal "${currentPortal}" to ${window.auth.currentUser?.email}`);
        const dest403 = typeof getNavigationPath === 'function' ? getNavigationPath('portals/403.html') : '/portals/403.html';
        window.location.replace(dest403);
        return;
    }

    // Read-Only Enforcement
    const isReadOnly = window.auth.isPageReadOnly(currentPortal, currentPageFile);
    if (isReadOnly) {
        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', () => {
                window.auth.enforceReadOnlyMode(currentPortal, currentPageFile);
            });
        } else {
            window.auth.enforceReadOnlyMode(currentPortal, currentPageFile);
        }
    }

    // Background profile refresh to verify token validity and privileges
    if (typeof window.auth.syncUserProfile === 'function') {
        window.auth.syncUserProfile();
    }
}

// Evaluate immediately
autoEnforcePageSecurity();

// Evaluate on DOMContentLoaded
if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', autoEnforcePageSecurity);
    }
}

if (typeof module !== 'undefined' && module.exports) module.exports = { auth, ROLE_CONFIG };
