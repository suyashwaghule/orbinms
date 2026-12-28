/* ==========================================================================
   Orbi Command Center UI Controller (Strict Super Admin Isolation)
   ========================================================================== */
(function () {
    'use strict';

    if (typeof auth === 'undefined' || !auth.protectPage(['super_admin'])) {
        return;
    }

    const state = {
        overview: null,
        companies: [],
        users: [],
        walks: [],
        catalog: null,
        auditLogs: [],
        activeWalkSubId: null,
        lastRevealText: ''
    };

    function esc(v) {
        return String(v == null ? '' : v)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function showBanner(msg, type = 'info') {
        const el = document.getElementById('ccAlertBanner');
        if (!el) return;
        el.className = `alert alert-${type} mb-3`;
        el.textContent = msg;
        el.classList.remove('d-none');
        setTimeout(() => el.classList.add('d-none'), 5000);
    }

    async function apiFetch(url, opts = {}) {
        const headers = new Headers(opts.headers || {});
        if (auth.token && auth.token !== 'null' && auth.token !== 'undefined' && !headers.has('Authorization')) {
            headers.set('Authorization', `Bearer ${auth.token}`);
        }
        if (opts.body && !headers.has('Content-Type')) {
            headers.set('Content-Type', 'application/json');
        }
        const res = await fetch(url, { ...opts, credentials: 'include', headers });
        const ct = res.headers.get('content-type') || '';
        const data = ct.includes('application/json') ? await res.json() : {};
        if (!res.ok) {
            if (res.status === 401) {
                auth.logout();
                return null;
            }
            throw new Error(data.error || data.message || `Request failed (${res.status})`);
        }
        return data;
    }

    function statusBadge(status) {
        const st = String(status || '').toLowerCase();
        if (st === 'active') return '<span class="badge bg-success-subtle text-success border border-success-subtle">Active</span>';
        if (st === 'trial') return '<span class="badge bg-info-subtle text-info border border-info-subtle">Trial</span>';
        if (st === 'suspended') return '<span class="badge bg-danger-subtle text-danger border border-danger-subtle">Suspended</span>';
        return '<span class="badge bg-secondary-subtle text-secondary border border-secondary-subtle">Expired</span>';
    }

    function codeStateBadge(c) {
        if (!c) return '<span class="text-muted">None issued</span>';
        const st = String(c.state || '').toLowerCase();
        const cls = st === 'pending' ? 'warning' : (st === 'used' ? 'success' : 'secondary');
        return `<span class="cc-mono">${esc(c.code_preview)}</span> <span class="badge bg-${cls}-subtle text-${cls} ms-1">${esc(st.toUpperCase())}</span>`;
    }

    function renderOverview() {
        const kpiRow = document.getElementById('ccKpiRow');
        const ovBody = document.getElementById('ccOverviewCompaniesBody');
        if (!state.overview || !kpiRow || !ovBody) return;
        const k = state.overview.kpis || {};
        const cards = [
            { label: 'ISP Companies', val: k.total_companies || 0, sub: `${k.active_companies || 0} active / ${k.suspended_companies || 0} suspended`, icon: 'bi-buildings-fill' },
            { label: 'Registered Users', val: k.total_users || 0, sub: `${k.pending_activation_users || 0} awaiting activation`, icon: 'bi-people-fill' },
            { label: 'Pending Codes', val: k.active_activation_codes || 0, sub: 'Unused one-time invites', icon: 'bi-key-fill' },
            { label: 'SNMP Walks Collected', val: k.total_walks_received || 0, sub: `${k.supported_olt_vendors || 0} OLT vendors (${k.verified_vendors || 0} verified)`, icon: 'bi-file-earmark-code-fill' }
        ];
        kpiRow.innerHTML = cards.map(c => `
            <div class="col-6 col-xl-3">
                <div class="cc-card p-3 h-100 d-flex align-items-center gap-3">
                    <div class="cc-kpi-icon"><i class="bi ${c.icon}"></i></div>
                    <div>
                        <div class="small text-muted fw-semibold">${esc(c.label)}</div>
                        <div class="fs-4 fw-bold lh-sm">${esc(c.val)}</div>
                        <div class="text-muted" style="font-size:0.74rem;">${esc(c.sub)}</div>
                    </div>
                </div>
            </div>
        `).join('');

        const companies = state.overview.companies || [];
        const attentionCompanies = companies.filter(c => !c.subscription_active || c.status === 'trial').slice(0, 6);
        const listCompanies = attentionCompanies.length ? attentionCompanies : companies.slice(0, 6);
        ovBody.innerHTML = listCompanies.length ? listCompanies.map(c => `
            <tr>
                <td>
                    <div class="fw-semibold">${esc(c.company_name)}</div>
                    <div class="cc-mono text-muted" style="font-size:0.7rem;">${esc(c.tenant_id)}</div>
                </td>
                <td><span class="badge bg-primary-subtle text-primary text-uppercase">${esc(c.plan)}</span></td>
                <td>${statusBadge(c.status)}</td>
                <td class="text-muted">${c.expires_at ? esc(c.expires_at.split('T')[0]) : 'No expiry'}</td>
                <td class="text-end">
                    ${c.subscription_active
                        ? `<button class="btn btn-outline-primary btn-sm" onclick="window.__ccSubAction('${esc(c.tenant_id)}','renew')">+30d</button>`
                        : `<button class="btn btn-outline-success btn-sm" onclick="window.__ccSubAction('${esc(c.tenant_id)}','activate')">Activate</button>`
                    }
                </td>
            </tr>
        `).join('') : '<tr><td colspan="5" class="text-center text-muted py-4">No ISP companies registered yet.</td></tr>';

        const pendingEl = document.getElementById('ccOverviewPendingUsers');
        if (pendingEl) {
            const pending = (state.users || []).filter(u => u.needs_activation);
            pendingEl.innerHTML = pending.length ? pending.slice(0, 5).map(u => `
                <div class="d-flex align-items-center justify-content-between gap-2 py-2 border-bottom">
                    <div class="min-w-0">
                        <div class="fw-semibold text-truncate">${esc(u.name)}</div>
                        <div class="text-muted text-truncate" style="font-size:0.74rem;">${esc(u.email)} &bull; ${esc(u.company_name)}</div>
                    </div>
                    <button class="btn btn-outline-primary btn-sm flex-shrink-0" onclick="window.__ccIssueCode(${u.id}, true)">
                        <i class="bi bi-key me-1"></i>Reissue
                    </button>
                </div>
            `).join('') : '<div class="py-3 text-center text-muted">All registered users are activated.</div>';
        }
    }

    function renderCompanies() {
        const body = document.getElementById('ccCompaniesBody');
        if (!body) return;
        const rows = state.companies || [];
        body.innerHTML = rows.length ? rows.map(c => `
            <tr>
                <td>
                    <div class="fw-semibold">${esc(c.company_name)}</div>
                    <div class="small cc-mono text-muted">${esc(c.tenant_id)}</div>
                </td>
                <td>${esc(c.contact_email || '-')}</td>
                <td><span class="badge bg-primary-subtle text-primary text-uppercase">${esc(c.plan)}</span> (${esc(c.max_olts)} OLTs / ${esc(c.max_users)} Users)</td>
                <td>${statusBadge(c.status)}</td>
                <td>${esc(c.olt_count)} OLTs &bull; ${esc(c.user_count)} Users &bull; ${esc(c.walk_count)} Walks</td>
                <td class="text-muted">${c.expires_at ? esc(c.expires_at.split('T')[0]) : 'Perpetual'}</td>
                <td class="text-end text-nowrap">
                    ${c.subscription_active
                        ? `<button class="btn btn-outline-danger btn-sm" onclick="window.__ccSubAction('${esc(c.tenant_id)}','suspend')">Suspend</button>`
                        : `<button class="btn btn-outline-success btn-sm" onclick="window.__ccSubAction('${esc(c.tenant_id)}','activate')">Activate</button>`
                    }
                    <button class="btn btn-outline-secondary btn-sm ms-1" onclick="window.__ccSubAction('${esc(c.tenant_id)}','trial')">Trial 14d</button>
                    <button class="btn btn-outline-primary btn-sm ms-1" onclick="window.__ccSubAction('${esc(c.tenant_id)}','renew')">Renew 30d</button>
                    <button class="btn btn-outline-secondary btn-sm ms-1" title="Edit company profile & quotas" onclick="window.__ccEditCompany('${esc(c.tenant_id)}')"><i class="bi bi-pencil"></i></button>
                    <button class="btn btn-outline-danger btn-sm ms-1" title="Delete / Archive company" onclick="window.__ccDeleteCompany('${esc(c.tenant_id)}')"><i class="bi bi-trash"></i></button>
                </td>
            </tr>
        `).join('') : '<tr><td colspan="7" class="text-center text-muted py-4">No companies match the filter.</td></tr>';

        // Populate company dropdowns
        const companyOpts = ['<option value="">All Companies</option>']
            .concat((state.companies || []).map(c => `<option value="${esc(c.tenant_id)}">${esc(c.company_name)} (${esc(c.tenant_id)})</option>`))
            .join('');
        ['ccUserCompanyFilter', 'ccWalkCompanyFilter'].forEach(id => {
            const sel = document.getElementById(id);
            if (sel) {
                const prev = sel.value;
                sel.innerHTML = companyOpts;
                sel.value = prev;
            }
        });
        ['regUserCompany', 'editUserCompany'].forEach(selId => {
            const sel = document.getElementById(selId);
            if (sel) {
                const prev = sel.value;
                sel.innerHTML = (state.companies || []).map(c => `<option value="${esc(c.tenant_id)}">${esc(c.company_name)} (${esc(c.status)})</option>`).join('');
                if (prev && Array.from(sel.options).some(o => o.value === prev)) sel.value = prev;
            }
        });
    }

    function renderUsers() {
        const body = document.getElementById('ccUsersBody');
        if (!body) return;
        const rows = state.users || [];
        body.innerHTML = rows.length ? rows.map(u => `
            <tr>
                <td>
                    <div class="fw-semibold">${esc(u.name)}</div>
                    <div class="small text-muted">${esc(u.email)}</div>
                </td>
                <td><span class="fw-semibold">${esc(u.company_name)}</span> <span class="small cc-mono text-muted">(${esc(u.tenant_id || 'global')})</span></td>
                <td><span class="badge bg-secondary-subtle text-body text-uppercase">${esc(u.role)}</span></td>
                <td>
                    ${u.needs_activation
                        ? '<span class="badge bg-warning-subtle text-warning border border-warning-subtle">Pending Activation</span>'
                        : (u.is_active ? '<span class="badge bg-success-subtle text-success border border-success-subtle">Activated</span>' : '<span class="badge bg-danger-subtle text-danger">Disabled</span>')}
                </td>
                <td>${codeStateBadge(u.latest_activation_code)}</td>
                <td class="text-end text-nowrap">
                    <button class="btn btn-outline-primary btn-sm" onclick="window.__ccIssueCode(${u.id}, ${Boolean(u.needs_activation)})">
                        <i class="bi bi-key me-1"></i>${u.needs_activation ? 'Reissue Code' : 'Reset &amp; Code'}
                    </button>
                    <button class="btn btn-outline-${u.is_active ? 'danger' : 'success'} btn-sm ms-1" onclick="window.__ccToggleUser(${u.id}, ${!u.is_active})">
                        ${u.is_active ? 'Disable' : 'Enable'}
                    </button>
                    <button class="btn btn-outline-secondary btn-sm ms-1" title="Edit or assign company" onclick="window.__ccEditUser(${u.id})"><i class="bi bi-pencil"></i></button>
                    <button class="btn btn-outline-danger btn-sm ms-1" title="Delete user" onclick="window.__ccDeleteUser(${u.id})"><i class="bi bi-trash"></i></button>
                </td>
            </tr>
        `).join('') : '<tr><td colspan="6" class="text-center text-muted py-4">No users found.</td></tr>';
    }

    function renderWalks() {
        const body = document.getElementById('ccWalksBody');
        if (!body) return;
        const rows = state.walks || [];
        body.innerHTML = rows.length ? rows.map(w => `
            <tr>
                <td class="cc-mono">#${esc(w.id)}</td>
                <td><div class="fw-semibold">${esc(w.company_name || w.isp_name || w.tenant_id || '-')}</div></td>
                <td>${esc(w.olt_name || ('OLT #' + w.olt_id))}</td>
                <td>
                    <span class="fw-semibold">${esc(w.vendor)}</span>
                    <div class="small text-muted">${esc(w.model || '-')}</div>
                </td>
                <td>
                    <div class="cc-mono small">${esc(w.enterprise_oid || '-')}</div>
                    <div class="small text-muted cc-mono text-truncate" style="max-width:220px;">${esc(w.sys_object_id || '')}</div>
                </td>
                <td><span class="badge bg-primary-subtle text-primary">${esc(w.oid_count)}</span></td>
                <td><span class="badge bg-body-secondary text-body">${esc(w.walk_source)}</span></td>
                <td class="text-muted small">${w.created_at ? esc(w.created_at.replace('T', ' ').slice(0, 19)) : '-'}</td>
                <td class="text-end text-nowrap">
                    <button class="btn btn-outline-secondary btn-sm" onclick="window.__ccPreviewWalk(${w.id})">
                        <i class="bi bi-eye me-1"></i>Preview
                    </button>
                    <button class="btn btn-primary btn-sm ms-1" onclick="window.__ccDownloadWalk(${w.id})">
                        <i class="bi bi-download me-1"></i>Download
                    </button>
                </td>
            </tr>
        `).join('') : '<tr><td colspan="9" class="text-center text-muted py-4">No OLT SNMP walks submitted yet. When an ISP registers a reachable OLT, its sanitized walk arrives here automatically.</td></tr>';
    }

    function renderCatalogAndAudit() {
        const vBody = document.getElementById('ccVendorCatalogBody');
        const aBody = document.getElementById('ccAuditLogsBody');
        if (vBody && state.catalog) {
            const profiles = state.catalog.profiles || [];
            vBody.innerHTML = profiles.map(p => `
                <tr>
                    <td class="fw-semibold">${esc(p.vendor)}</td>
                    <td>${p.support_tier === 'verified'
                        ? '<span class="badge bg-success-subtle text-success">Verified</span>'
                        : '<span class="badge bg-warning-subtle text-warning">Beta</span>'}</td>
                    <td class="small text-muted">${esc((p.device_types || []).join(', '))}</td>
                    <td class="text-end"><span class="badge bg-body-secondary text-body">${esc(p.walks_collected || 0)}</span></td>
                </tr>
            `).join('');
        }
        if (aBody) {
            const logs = state.auditLogs || [];
            aBody.innerHTML = logs.length ? logs.map(l => `
                <tr>
                    <td class="small text-muted text-nowrap">${l.created_at ? esc(l.created_at.replace('T', ' ').slice(0, 19)) : '-'}</td>
                    <td class="cc-mono small">${esc(l.action)}</td>
                    <td class="small">${esc(l.target_user_email || l.target_tenant_id || '-')}</td>
                    <td class="small text-muted">${esc(l.details)}</td>
                </tr>
            `).join('') : '<tr><td colspan="4" class="text-center text-muted py-3">No actions recorded yet.</td></tr>';
        }
    }

    function renderFrictionInsights() {
        const el = document.getElementById('ccFrictionSummary');
        if (!el || !state.friction) return;
        const s = state.friction.summary || {};
        const topErrs = state.friction.top_vendor_friction || [];
        const docsVotes = state.friction.docs_helpfulness || [];

        el.innerHTML = `
            <div class="row g-2 mb-3">
                <div class="col-6 col-md-4"><div class="p-2 border rounded-3"><div class="text-muted small">Preflight Probes</div><div class="fw-bold fs-5">${esc(s.total_preflight_probes || 0)}</div><div class="small text-success">${esc(s.preflight_success_count || 0)} passed / ${esc(s.preflight_error_count || 0)} failed</div></div></div>
                <div class="col-6 col-md-4"><div class="p-2 border rounded-3"><div class="text-muted small">Guided Devices Saved</div><div class="fw-bold fs-5">${esc(s.guided_devices_created || 0)}</div></div></div>
                <div class="col-12 col-md-4"><div class="p-2 border rounded-3"><div class="text-muted small">Docs Feedback Votes</div><div class="fw-bold fs-5">${esc(docsVotes.reduce((a, d) => a + (d.helpful_yes || 0) + (d.helpful_no || 0), 0))}</div></div></div>
            </div>
            <div class="row g-3 small">
                <div class="col-md-6">
                    <div class="fw-semibold mb-1">Top Preflight Stumbling Points (Anonymized)</div>
                    ${topErrs.length ? `<ul class="ps-3 mb-0">${topErrs.map(r => `<li><strong>${esc(r.vendor)}</strong> &rarr; <code>${esc(r.diagnosis_code)}</code> (${esc(r.count)}x)</li>`).join('')}</ul>` : '<div class="text-muted">No preflight failures logged yet.</div>'}
                </div>
                <div class="col-md-6">
                    <div class="fw-semibold mb-1">Documentation Helpfulness Scores</div>
                    ${docsVotes.length ? `<ul class="ps-3 mb-0">${docsVotes.map(d => `<li><code>${esc(d.slug)}</code>: <strong>${esc(d.helpful_pct)}%</strong> helpful (${esc(d.helpful_yes)} yes / ${esc(d.helpful_no)} no)</li>`).join('')}</ul>` : '<div class="text-muted">No docs votes recorded yet.</div>'}
                </div>
            </div>`;
    }

    async function loadAll() {
        try {
            const coQ = document.getElementById('ccCompanySearch')?.value.trim() || '';
            const coSt = document.getElementById('ccCompanyStatusFilter')?.value || '';
            const uQ = document.getElementById('ccUserSearch')?.value.trim() || '';
            const uCo = document.getElementById('ccUserCompanyFilter')?.value || '';
            const wQ = document.getElementById('ccWalkSearch')?.value.trim() || '';
            const wCo = document.getElementById('ccWalkCompanyFilter')?.value || '';

            const [ov, co, us, wk, cat, aud] = await Promise.all([
                apiFetch('/api/command-center/overview'),
                apiFetch(`/api/command-center/companies?q=${encodeURIComponent(coQ)}&status=${encodeURIComponent(coSt)}`),
                apiFetch(`/api/command-center/users?q=${encodeURIComponent(uQ)}&tenant_id=${encodeURIComponent(uCo)}`),
                apiFetch(`/api/command-center/snmp-walks?q=${encodeURIComponent(wQ)}&tenant_id=${encodeURIComponent(wCo)}`),
                apiFetch('/api/command-center/vendor-catalog'),
                apiFetch('/api/command-center/audit-logs?limit=100')
            ]);

            if (!ov) return;
            state.overview = ov;
            state.companies = (co && co.companies) || [];
            state.users = (us && us.users) || [];
            state.walks = (wk && wk.items) || [];
            state.catalog = cat;
            state.auditLogs = (aud && aud.items) || [];
            try {
                state.friction = await apiFetch('/api/command-center/friction-analytics');
            } catch (_) {
                state.friction = null;
            }

            renderOverview();
            renderCompanies();
            renderUsers();
            renderWalks();
            renderCatalogAndAudit();
            renderFrictionInsights();
        } catch (err) {
            showBanner(err.message || 'Failed to load Command Center data.', 'danger');
        }
    }

    function openRevealModal(email, companyId, code) {
        document.getElementById('revealUserMeta').textContent = `${email} (${companyId || 'ISP Tenant'})`;
        document.getElementById('revealCodeValue').textContent = code;
        const directUrl = `${window.location.origin}/?mode=activate&email=${encodeURIComponent(email)}&code=${encodeURIComponent(code)}`;
        const urlEl = document.getElementById('revealDirectUrl');
        if (urlEl) urlEl.value = directUrl;
        state.lastRevealUrl = directUrl;
        state.lastRevealText = `OrbiNMS Account Activation\nEmail: ${email}\nOne-Time Activation Code: ${code}\nDirect Activation Link: ${directUrl}\nOr open OrbiNMS Sign-In -> click "Activate Account" -> enter your email, code, and set a new password.`;
        new bootstrap.Modal(document.getElementById('modalCodeReveal')).show();
    }

    window.__ccSubAction = async function (tenantId, action) {
        try {
            await apiFetch(`/api/command-center/companies/${encodeURIComponent(tenantId)}/subscription`, {
                method: 'POST',
                body: JSON.stringify({ action })
            });
            showBanner(`Subscription '${action}' applied to ${tenantId}.`, 'success');
            await loadAll();
        } catch (err) {
            showBanner(err.message, 'danger');
        }
    };

    window.__ccIssueCode = async function (userId, isPending) {
        if (!isPending) {
            const ok = window.confirm('This user is already active. Issuing a new activation code will reset their current password and require reactivation. Continue?');
            if (!ok) return;
        }
        try {
            const res = await apiFetch(`/api/command-center/users/${userId}/activation-code`, {
                method: 'POST',
                body: JSON.stringify({ expires_hours: 72, reset_password: true })
            });
            if (res && res.activation_code) {
                openRevealModal(res.user.email, res.user.tenant_id, res.activation_code);
                await loadAll();
            }
        } catch (err) {
            showBanner(err.message, 'danger');
        }
    };

    window.__ccToggleUser = async function (userId, nextState) {
        try {
            await apiFetch(`/api/command-center/users/${userId}/toggle-active`, {
                method: 'POST',
                body: JSON.stringify({ is_active: Boolean(nextState) })
            });
            showBanner('User status updated.', 'success');
            await loadAll();
        } catch (err) {
            showBanner(err.message, 'danger');
        }
    };

    window.__ccEditCompany = function (tenantId) {
        const c = (state.companies || []).find(item => item.tenant_id === tenantId);
        if (!c) return;
        document.getElementById('coEditTenantId').value = c.tenant_id;
        document.getElementById('modalCompanyTitle').textContent = `Edit Company: ${c.company_name}`;
        document.getElementById('coSubmitBtn').textContent = 'Save Company';
        document.getElementById('coName').value = c.company_name || '';
        const tidEl = document.getElementById('coTenantId');
        tidEl.value = c.tenant_id || '';
        tidEl.readOnly = true;
        document.getElementById('coEmail').value = c.contact_email || '';
        document.getElementById('coPlan').value = c.plan || 'growth';
        document.getElementById('coStatus').value = c.status || 'active';
        document.getElementById('coDaysLabel').textContent = 'Extend Days (Opt)';
        document.getElementById('coDays').value = '';
        document.getElementById('coMaxOlts').value = c.max_olts || 25;
        document.getElementById('coMaxUsers').value = c.max_users || 15;
        new bootstrap.Modal(document.getElementById('modalCompany')).show();
    };

    window.__ccDeleteCompany = async function (tenantId) {
        const c = (state.companies || []).find(item => item.tenant_id === tenantId);
        const label = c ? `${c.company_name} (${tenantId})` : tenantId;
        const devHint = (c && c.olt_count > 0) ? `\nThis company currently has ${c.olt_count} OLT(s) and ${c.user_count} user(s).` : '';
        if (!window.confirm(`Remove ISP company '${label}'? Its user accounts and pending activation codes will also be removed.${devHint}`)) return;
        try {
            await apiFetch(`/api/command-center/companies/${encodeURIComponent(tenantId)}?force=true`, { method: 'DELETE' });
            showBanner(`Removed ISP company '${label}'.`, 'success');
            await loadAll();
        } catch (err) {
            showBanner(err.message, 'danger');
        }
    };

    window.__ccEditUser = function (userId) {
        const u = (state.users || []).find(item => item.id === userId);
        if (!u) return;
        document.getElementById('editUserId').value = String(u.id);
        document.getElementById('editUserEmail').value = u.email || '';
        document.getElementById('editUserName').value = u.name || '';
        const coSel = document.getElementById('editUserCompany');
        if (coSel) {
            coSel.innerHTML = (state.companies || []).map(c => `<option value="${esc(c.tenant_id)}">${esc(c.company_name)} (${esc(c.status)})</option>`).join('');
            if (u.tenant_id && Array.from(coSel.options).some(o => o.value === u.tenant_id)) {
                coSel.value = u.tenant_id;
            }
        }
        document.getElementById('editUserRole').value = u.role || 'admin';
        document.getElementById('editUserActive').checked = Boolean(u.is_active);
        new bootstrap.Modal(document.getElementById('modalEditUser')).show();
    };

    window.__ccDeleteUser = async function (userId) {
        const u = (state.users || []).find(item => item.id === userId);
        const label = u ? `${u.name} (${u.email})` : `#${userId}`;
        if (!window.confirm(`Delete user '${label}'? Their email address will be freed for re-onboarding.`)) return;
        try {
            await apiFetch(`/api/command-center/users/${userId}`, { method: 'DELETE' });
            showBanner(`Deleted user '${label}'.`, 'success');
            await loadAll();
        } catch (err) {
            showBanner(err.message, 'danger');
        }
    };

    window.__ccPreviewWalk = async function (subId) {
        try {
            const res = await apiFetch(`/api/command-center/snmp-walks/${subId}/preview`);
            if (!res) return;
            state.activeWalkSubId = subId;
            const s = res.submission || {};
            document.getElementById('walkPreviewTitle').textContent = `${s.vendor || 'OLT'} Walk #${subId} (${s.olt_name || ''})`;
            document.getElementById('walkPreviewMeta').textContent = `OIDs: ${s.oid_count || 0} | Enterprise OID: ${s.enterprise_oid || '-'} | SHA256: ${(s.walk_sha256 || '').slice(0, 16)}...`;
            document.getElementById('walkPreviewPre').textContent = (res.preview_lines || []).join('\n');
            new bootstrap.Modal(document.getElementById('modalWalkPreview')).show();
        } catch (err) {
            showBanner(err.message, 'danger');
        }
    };

    window.__ccDownloadWalk = async function (subId) {
        try {
            const headers = new Headers();
            if (auth.token && auth.token !== 'null' && auth.token !== 'undefined') {
                headers.set('Authorization', `Bearer ${auth.token}`);
            }
            const res = await fetch(`/api/command-center/snmp-walks/${subId}/download`, { credentials: 'include', headers });
            if (!res.ok) throw new Error(`Download failed (${res.status})`);
            const blob = await res.blob();
            const cd = res.headers.get('content-disposition') || '';
            const match = cd.match(/filename="?([^"]+)"?/i);
            const filename = match ? match[1] : `orbi_olt_walk_${subId}.txt`;
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = filename;
            document.body.appendChild(a);
            a.click();
            a.remove();
            URL.revokeObjectURL(url);
        } catch (err) {
            showBanner(err.message, 'danger');
        }
    };

    document.addEventListener('DOMContentLoaded', function () {
        auth.syncUserProfile();
        const u = auth.getCurrentUser();
        const idEl = document.getElementById('ccAdminIdentity');
        if (idEl && u) idEl.textContent = u.email;

        // Theme toggle
        const themeBtn = document.getElementById('ccThemeBtn');
        const themeIcon = document.getElementById('ccThemeIcon');
        function syncThemeIcon() {
            const dark = document.documentElement.getAttribute('data-theme') === 'dark';
            if (themeIcon) themeIcon.className = dark ? 'bi bi-sun-fill' : 'bi bi-moon-stars';
        }
        syncThemeIcon();
        themeBtn?.addEventListener('click', () => {
            const cur = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
            document.documentElement.setAttribute('data-theme', cur);
            document.documentElement.setAttribute('data-bs-theme', cur);
            localStorage.setItem('joitex_theme', cur);
            localStorage.setItem('theme', cur);
            syncThemeIcon();
        });

        const PLAN_QUOTAS = {
            starter: { olts: 5, users: 5 },
            growth: { olts: 25, users: 15 },
            enterprise: { olts: 100, users: 50 }
        };
        function bindPlanPreset(planId, oltsId, usersId, statusId, daysId) {
            document.getElementById(planId)?.addEventListener('change', (e) => {
                const q = PLAN_QUOTAS[e.target.value];
                if (!q) return;
                const o = document.getElementById(oltsId);
                const u = document.getElementById(usersId);
                if (o) o.value = q.olts;
                if (u) u.value = q.users;
            });
            document.getElementById(statusId)?.addEventListener('change', (e) => {
                const d = document.getElementById(daysId);
                if (!d) return;
                if (e.target.value === 'trial') d.value = 14;
                else if (e.target.value === 'active') d.value = 365;
            });
        }
        bindPlanPreset('coPlan', 'coMaxOlts', 'coMaxUsers', 'coStatus', 'coDays');
        bindPlanPreset('obCoPlan', 'obCoMaxOlts', 'obCoMaxUsers', 'obCoStatus', 'obCoDays');

        document.getElementById('obCoName')?.addEventListener('input', (e) => {
            const slugEl = document.getElementById('obCoTenantId');
            if (!slugEl || slugEl.dataset.touched === '1') return;
            const slug = String(e.target.value || '').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').slice(0, 32);
            slugEl.value = slug;
        });
        document.getElementById('obCoTenantId')?.addEventListener('input', function () {
            this.dataset.touched = this.value.trim() ? '1' : '';
        });

        function setOnboardStep(stepNum) {
            const s1 = document.getElementById('obStep1Pane');
            const s2 = document.getElementById('obStep2Pane');
            const backBtn = document.getElementById('obBackBtn');
            const nextBtn = document.getElementById('obNextBtn');
            const subBtn = document.getElementById('obSubmitBtn');
            const sub = document.getElementById('obStepSubtitle');
            const errEl = document.getElementById('obErrorBox');
            if (errEl) { errEl.classList.add('d-none'); errEl.textContent = ''; }
            if (stepNum === 2) {
                s1?.classList.add('d-none');
                s2?.classList.remove('d-none');
                backBtn?.classList.remove('d-none');
                nextBtn?.classList.add('d-none');
                subBtn?.classList.remove('d-none');
                if (sub) sub.textContent = 'Step 2 of 2: Create First Admin User & Activation Code';
                const cname = document.getElementById('obCoName')?.value.trim() || '-';
                const plan = document.getElementById('obCoPlan')?.value || 'growth';
                document.getElementById('obCompanyPreviewLabel').textContent = `${cname} (${plan.toUpperCase()})`;
                const coMail = document.getElementById('obCoEmail')?.value.trim() || '';
                const uMail = document.getElementById('obUserEmail');
                if (uMail && !uMail.value && coMail) uMail.value = coMail;
            } else {
                s2?.classList.add('d-none');
                s1?.classList.remove('d-none');
                backBtn?.classList.add('d-none');
                nextBtn?.classList.remove('d-none');
                subBtn?.classList.add('d-none');
                if (sub) sub.textContent = 'Step 1 of 2: Company Profile & Plan Quotas';
            }
        }

        document.getElementById('btnStartGuidedOnboard')?.addEventListener('click', () => {
            document.getElementById('formOnboardIsp')?.reset();
            const slugEl = document.getElementById('obCoTenantId');
            if (slugEl) slugEl.dataset.touched = '';
            setOnboardStep(1);
            new bootstrap.Modal(document.getElementById('modalOnboardIsp')).show();
        });
        document.getElementById('btnGoCompaniesTab')?.addEventListener('click', () => {
            document.querySelector('#ccTabs [data-bs-target="#paneCompanies"]')?.click();
        });
        document.getElementById('btnOverviewViewAllCo')?.addEventListener('click', () => {
            document.querySelector('#ccTabs [data-bs-target="#paneCompanies"]')?.click();
        });
        document.getElementById('btnOverviewViewAllUsers')?.addEventListener('click', () => {
            document.querySelector('#ccTabs [data-bs-target="#paneUsers"]')?.click();
        });
        document.getElementById('obNextBtn')?.addEventListener('click', () => {
            const cname = document.getElementById('obCoName')?.value.trim();
            if (!cname) {
                const errEl = document.getElementById('obErrorBox');
                if (errEl) { errEl.textContent = 'Enter a Company / ISP Name first.'; errEl.classList.remove('d-none'); }
                return;
            }
            setOnboardStep(2);
        });
        document.getElementById('obBackBtn')?.addEventListener('click', () => setOnboardStep(1));

        document.getElementById('formOnboardIsp')?.addEventListener('submit', async function (e) {
            e.preventDefault();
            const errEl = document.getElementById('obErrorBox');
            const subBtn = document.getElementById('obSubmitBtn');
            if (errEl) errEl.classList.add('d-none');
            const uName = document.getElementById('obUserName').value.trim();
            const uEmail = document.getElementById('obUserEmail').value.trim();
            if (!uName || !uEmail) {
                if (errEl) { errEl.textContent = 'Admin Name and Email are required.'; errEl.classList.remove('d-none'); }
                return;
            }
            const origBtnHtml = subBtn ? subBtn.innerHTML : '';
            if (subBtn) {
                subBtn.disabled = true;
                subBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Creating...';
            }
            try {
                const payload = {
                    company_name: document.getElementById('obCoName').value.trim(),
                    tenant_id: document.getElementById('obCoTenantId').value.trim(),
                    contact_email: document.getElementById('obCoEmail').value.trim(),
                    plan: document.getElementById('obCoPlan').value,
                    status: document.getElementById('obCoStatus').value,
                    valid_days: parseInt(document.getElementById('obCoDays').value || '365', 10),
                    max_olts: parseInt(document.getElementById('obCoMaxOlts').value || '25', 10),
                    max_users: parseInt(document.getElementById('obCoMaxUsers').value || '15', 10),
                    user_name: uName,
                    user_email: uEmail,
                    role: document.getElementById('obUserRole').value,
                    expires_hours: parseInt(document.getElementById('obCodeHours').value || '72', 10)
                };
                const res = await apiFetch('/api/command-center/onboard', { method: 'POST', body: JSON.stringify(payload) });
                bootstrap.Modal.getInstance(document.getElementById('modalOnboardIsp'))?.hide();
                e.target.reset();
                showBanner(`Onboarded '${payload.company_name}' and created admin '${uEmail}'.`, 'success');
                if (res && res.activation_code) {
                    openRevealModal(res.user.email, res.user.tenant_id, res.activation_code);
                }
                await loadAll();
            } catch (err) {
                if (errEl) { errEl.textContent = err.message; errEl.classList.remove('d-none'); }
            } finally {
                if (subBtn) {
                    subBtn.disabled = false;
                    subBtn.innerHTML = origBtnHtml;
                }
            }
        });

        document.getElementById('ccRefreshBtn')?.addEventListener('click', loadAll);
        document.getElementById('ccLogoutBtn')?.addEventListener('click', () => auth.logout());
        document.getElementById('btnPreviewDownload')?.addEventListener('click', () => {
            if (state.activeWalkSubId) window.__ccDownloadWalk(state.activeWalkSubId);
        });
        document.getElementById('btnCopyDirectUrl')?.addEventListener('click', async () => {
            try {
                await navigator.clipboard.writeText(state.lastRevealUrl || '');
                showBanner('Direct activation link copied.', 'success');
            } catch (_) {
                showBanner('Copy failed; copy link from box.', 'warning');
            }
        });
        document.getElementById('btnCopyRevealCode')?.addEventListener('click', async () => {
            try {
                await navigator.clipboard.writeText(state.lastRevealText);
                showBanner('Activation instructions copied to clipboard.', 'success');
            } catch (_) {
                showBanner('Copy failed; please copy the code manually.', 'warning');
            }
        });

        ['ccCompanySearch', 'ccCompanyStatusFilter', 'ccUserSearch', 'ccUserCompanyFilter', 'ccWalkSearch', 'ccWalkCompanyFilter']
            .forEach(id => document.getElementById(id)?.addEventListener('input', loadAll));

        document.getElementById('modalCompany')?.addEventListener('hidden.bs.modal', function () {
            document.getElementById('coEditTenantId').value = '';
            document.getElementById('modalCompanyTitle').textContent = 'Register ISP Company';
            document.getElementById('coSubmitBtn').textContent = 'Create Company';
            document.getElementById('coDaysLabel').textContent = 'Valid Days';
            const tidEl = document.getElementById('coTenantId');
            if (tidEl) tidEl.readOnly = false;
            document.getElementById('formCreateCompany')?.reset();
        });

        document.getElementById('formCreateCompany')?.addEventListener('submit', async function (e) {
            e.preventDefault();
            try {
                const editTid = document.getElementById('coEditTenantId').value.trim();
                const daysVal = document.getElementById('coDays').value.trim();
                const payload = {
                    company_name: document.getElementById('coName').value.trim(),
                    tenant_id: document.getElementById('coTenantId').value.trim(),
                    contact_email: document.getElementById('coEmail').value.trim(),
                    plan: document.getElementById('coPlan').value,
                    status: document.getElementById('coStatus').value,
                    max_olts: parseInt(document.getElementById('coMaxOlts').value || '25', 10),
                    max_users: parseInt(document.getElementById('coMaxUsers').value || '15', 10)
                };
                if (editTid) {
                    if (daysVal) payload.extend_days = parseInt(daysVal, 10);
                    await apiFetch(`/api/command-center/companies/${encodeURIComponent(editTid)}`, { method: 'PUT', body: JSON.stringify(payload) });
                    showBanner(`Updated ISP company '${payload.company_name}'.`, 'success');
                } else {
                    payload.valid_days = parseInt(daysVal || '365', 10);
                    await apiFetch('/api/command-center/companies', { method: 'POST', body: JSON.stringify(payload) });
                    showBanner(`Registered ISP company '${payload.company_name}'.`, 'success');
                }
                bootstrap.Modal.getInstance(document.getElementById('modalCompany'))?.hide();
                e.target.reset();
                await loadAll();
            } catch (err) {
                showBanner(err.message, 'danger');
            }
        });

        document.getElementById('formEditUser')?.addEventListener('submit', async function (e) {
            e.preventDefault();
            try {
                const uid = document.getElementById('editUserId').value.trim();
                const payload = {
                    name: document.getElementById('editUserName').value.trim(),
                    tenant_id: document.getElementById('editUserCompany').value,
                    role: document.getElementById('editUserRole').value,
                    is_active: Boolean(document.getElementById('editUserActive').checked)
                };
                await apiFetch(`/api/command-center/users/${encodeURIComponent(uid)}`, { method: 'PUT', body: JSON.stringify(payload) });
                bootstrap.Modal.getInstance(document.getElementById('modalEditUser'))?.hide();
                showBanner('Updated user details.', 'success');
                await loadAll();
            } catch (err) {
                showBanner(err.message, 'danger');
            }
        });

        document.getElementById('formRegisterUser')?.addEventListener('submit', async function (e) {
            e.preventDefault();
            try {
                const payload = {
                    tenant_id: document.getElementById('regUserCompany').value,
                    name: document.getElementById('regUserName').value.trim(),
                    email: document.getElementById('regUserEmail').value.trim(),
                    role: document.getElementById('regUserRole').value,
                    expires_hours: parseInt(document.getElementById('regCodeHours').value || '72', 10)
                };
                const res = await apiFetch('/api/command-center/users', { method: 'POST', body: JSON.stringify(payload) });
                bootstrap.Modal.getInstance(document.getElementById('modalRegisterUser'))?.hide();
                e.target.reset();
                if (res && res.activation_code) {
                    openRevealModal(res.user.email, res.user.tenant_id, res.activation_code);
                }
                await loadAll();
            } catch (err) {
                showBanner(err.message, 'danger');
            }
        });

        loadAll();
    });
})();
