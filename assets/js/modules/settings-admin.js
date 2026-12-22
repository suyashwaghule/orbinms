// Extracted from settings.html for Settings & Ops unified hub (lazy init)
const AdminConsole = window.AdminConsole = {
            users: [],
            roles: [],
            backups: [],
            userModal: null,
            roleModal: null,
            totpModal: null,

            init() {
                // Page & per-section RBAC enforced by OrbiSettingsHub
                if (this.userModal) return;
                this.userModal = new bootstrap.Modal(document.getElementById('userModal'));
                this.roleModal = new bootstrap.Modal(document.getElementById('roleModal'));
                this.totpModal = new bootstrap.Modal(document.getElementById('totpModal'));

                document.getElementById('tab-users-btn')?.addEventListener('shown.bs.tab', () => this.loadUsers());
                document.getElementById('tab-roles-btn')?.addEventListener('shown.bs.tab', () => this.loadRoles());
                document.getElementById('tab-sso-btn')?.addEventListener('shown.bs.tab', () => this.loadSsoLogs());
                document.getElementById('tab-backups-btn')?.addEventListener('shown.bs.tab', () => this.loadBackups());
                document.getElementById('tab-audit-btn')?.addEventListener('shown.bs.tab', () => this.loadAuditLogs());

                this.loadSettings();
            },

            showBanner(msg, type = 'success') {
                const el = document.getElementById('adminAlertBanner');
                el.className = `alert alert-${type} mb-3`;
                el.textContent = msg;
                el.classList.remove('d-none');
                setTimeout(() => el.classList.add('d-none'), 5000);
            },

            esc(str) {
                return String(str ?? '').replace(/[&<>"']/g, s => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[s]));
            },

            async api(url, opts = {}) {
                const headers = { ...(opts.headers || {}) };
                if (typeof auth !== 'undefined' && auth.token) {
                    headers['Authorization'] = `Bearer ${auth.token}`;
                }
                if (opts.body && !headers['Content-Type']) {
                    headers['Content-Type'] = 'application/json';
                }
                const resp = await fetch(url, { credentials: 'include', ...opts, headers });
                const data = await resp.json().catch(() => ({}));
                if (!resp.ok) {
                    throw new Error(data.error || data.message || `Request failed (${resp.status})`);
                }
                return data;
            },

            refreshActiveTab() {
                const active = document.querySelector('#adminTabs .nav-link.active')?.id;
                if (active === 'tab-users-btn') return this.loadUsers();
                if (active === 'tab-roles-btn') return this.loadRoles();
                if (active === 'tab-sso-btn') return this.loadSsoLogs();
                if (active === 'tab-backups-btn') return this.loadBackups();
                if (active === 'tab-audit-btn') return this.loadAuditLogs();
                return this.loadSettings();
            },

            async loadSettings() {
                try {
                    const [sys, tg] = await Promise.all([
                        this.api('/api/admin/settings'),
                        this.api('/api/admin/settings/telegram')
                    ]);
                    const s = sys.settings || {};
                    const alt = s.alerting || {};
                    const rt = alt.routing || {};
                    const thr = s.thresholds || {};
                    const sso = s.sso || {};
                    const col = s.module_colors || {};
                    const gen = s.general || {};
                    const comp = s.company || {};
                    const sec = s.security || {};
                    const bkp = s.backup || {};
                    const email = s.email || {};
                    const wa = s.whatsapp || {};

                    // Alerting (Telegram & WhatsApp)
                    const tgEnabled = Boolean(alt.telegramEnabled ?? tg.telegramEnabled);
                    document.getElementById('altTgEnabled').value = tgEnabled ? 'true' : 'false';
                    document.getElementById('altTgBotToken').value = alt.telegramBotToken || tg.telegramBotToken || '';
                    document.getElementById('altTgDefaultChatId').value = alt.telegramDefaultChatId || tg.telegramGroupNoc || '';

                    const waEnabled = Boolean(alt.whatsappTwilioEnabled ?? wa.enableWhatsApp);
                    document.getElementById('altWaEnabled').value = waEnabled ? 'true' : 'false';
                    document.getElementById('waProvider').value = wa.whatsappProvider || 'twilio';
                    document.getElementById('altWaSid').value = alt.whatsappTwilioSid || wa.whatsappPhoneId || '';
                    document.getElementById('altWaFrom').value = alt.whatsappTwilioFrom || 'whatsapp:+14155238886';
                    document.getElementById('altWaTo').value = alt.whatsappTwilioTo || wa.whatsappPhoneTo || '';

                    const setRow = (g, sId, cId, vId, uId) => {
                        const row = rt[g] || {};
                        document.getElementById(sId).value = row.send === false ? 'false' : 'true';
                        document.getElementById(cId).value = row.chat_id || '';
                        document.getElementById(vId).value = row.repeat_value ?? 0;
                        document.getElementById(uId).value = row.repeat_unit || 'minutes';
                    };
                    setRow('critical_faults', 'rtCritSend', 'rtCritChat', 'rtCritVal', 'rtCritUnit');
                    setRow('optical_pon', 'rtOptSend', 'rtOptChat', 'rtOptVal', 'rtOptUnit');
                    setRow('device_health', 'rtHealthSend', 'rtHealthChat', 'rtHealthVal', 'rtHealthUnit');
                    setRow('everything_else', 'rtOtherSend', 'rtOtherChat', 'rtOtherVal', 'rtOtherUnit');

                    // Thresholds
                    document.getElementById('thrCpuHigh').value = thr.cpuHighPct ?? 85;
                    document.getElementById('thrMemHigh').value = thr.memoryHighPct ?? 85;
                    document.getElementById('thrTempHigh').value = thr.tempHighC ?? 65;
                    document.getElementById('thrRxLow').value = thr.rxPowerLowDbm ?? -27;
                    document.getElementById('thrRxCritical').value = thr.rxPowerCriticalDbm ?? -30;
                    document.getElementById('thrOnuOffline').value = (thr.alarmOnOnuOffline === false) ? 'false' : 'true';
                    document.getElementById('thrPowerOffSev').value = thr.powerOffSeverity || 'warning';
                    document.getElementById('thrConfirmPolls').value = thr.confirmOfflinePolls ?? 2;
                    document.getElementById('thrAdminDisabled').value = (thr.alarmAdminDisabledOnus === false) ? 'false' : 'true';
                    document.getElementById('thrNotifyClears').value = thr.notifyWhenAlarmClears ? 'true' : 'false';

                    // SSO API
                    document.getElementById('ssoEnabled').value = sso.enabled ? 'true' : 'false';
                    document.getElementById('ssoApiUrl').value = sso.ssoApiUrl || '';
                    document.getElementById('ssoMethod').value = sso.requestMethod || 'POST_JSON';
                    document.getElementById('ssoSendKeyAs').value = sso.sendApiKeyAs || 'bearer';
                    document.getElementById('ssoTokenReuse').value = sso.tokenReuse || 'reject';
                    document.getElementById('ssoApiKey').value = sso.apiKey || '';

                    // Module Colours
                    document.getElementById('colPrimary').value = col.primary || '#8304f3';
                    document.getElementById('colDashboard').value = col.dashboard || '#8304f3';
                    document.getElementById('colOlt').value = col.olt || '#8304f3';
                    document.getElementById('colSwitches').value = col.switches || '#6d28d9';
                    document.getElementById('colMikrotik').value = col.mikrotik || '#10b981';
                    document.getElementById('colServers').value = col.servers || '#f59e0b';
                    document.getElementById('colLeased').value = col.leased_lines || '#f97316';
                    document.getElementById('colIpam').value = col.ipam || '#a855f7';
                    document.getElementById('colStOnline').value = col.status_online || '#10b981';
                    document.getElementById('colStWarn').value = col.status_warning || '#f59e0b';
                    document.getElementById('colStCrit').value = col.status_critical || '#ef4444';

                    // General & SMTP
                    document.getElementById('setSystemName').value = gen.systemName || 'OrbiNMS';
                    document.getElementById('setTimeZone').value = gen.timeZone || 'IST';
                    document.getElementById('setCompanyName').value = comp.companyName || '';
                    document.getElementById('setCompanyEmail').value = comp.companyEmail || '';
                    document.getElementById('setSessionTimeout').value = sec.sessionTimeout || 30;
                    document.getElementById('setBackupTime').value = bkp.backupTime || '02:00';
                    document.getElementById('setMaintenanceMode').checked = Boolean(gen.maintenanceMode);
                    document.getElementById('setAutoBackup').checked = Boolean(bkp.autoBackup);

                    document.getElementById('setSmtpHost').value = email.smtpHost || '';
                    document.getElementById('setSmtpPort').value = email.smtpPort || 587;
                    document.getElementById('setSmtpUser').value = email.smtpUsername || '';
                    document.getElementById('setSmtpEnc').value = email.smtpEncryption || 'tls';
                    document.getElementById('setSmtpFromName').value = email.smtpFromName || 'OrbiNMS NOC';
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                }
            },

            async saveAlertingSettings() {
                try {
                    const tgEnabled = document.getElementById('altTgEnabled').value === 'true';
                    const tgToken = document.getElementById('altTgBotToken').value.trim();
                    const tgDefaultChat = document.getElementById('altTgDefaultChatId').value.trim();
                    const waEnabled = document.getElementById('altWaEnabled').value === 'true';
                    const waSid = document.getElementById('altWaSid').value.trim();
                    const waToken = document.getElementById('altWaToken').value.trim();
                    const waFrom = document.getElementById('altWaFrom').value.trim();
                    const waTo = document.getElementById('altWaTo').value.trim();

                    const readRow = (sId, cId, vId, uId) => ({
                        send: document.getElementById(sId).value === 'true',
                        chat_id: document.getElementById(cId).value.trim(),
                        repeat_value: Number(document.getElementById(vId).value || 0),
                        repeat_unit: document.getElementById(uId).value,
                    });

                    const settings = {
                        telegramEnabled: tgEnabled,
                        telegramBotToken: tgToken,
                        telegramDefaultChatId: tgDefaultChat,
                        whatsappTwilioEnabled: waEnabled,
                        whatsappTwilioSid: waSid,
                        whatsappTwilioFrom: waFrom,
                        whatsappTwilioTo: waTo,
                        routing: {
                            critical_faults: readRow('rtCritSend', 'rtCritChat', 'rtCritVal', 'rtCritUnit'),
                            optical_pon: readRow('rtOptSend', 'rtOptChat', 'rtOptVal', 'rtOptUnit'),
                            device_health: readRow('rtHealthSend', 'rtHealthChat', 'rtHealthVal', 'rtHealthUnit'),
                            everything_else: readRow('rtOtherSend', 'rtOtherChat', 'rtOtherVal', 'rtOtherUnit'),
                        }
                    };
                    if (waToken) settings.whatsappTwilioToken = waToken;

                    await Promise.all([
                        this.api('/api/admin/settings', { method: 'PUT', body: JSON.stringify({ category: 'alerting', settings }) }),
                        this.api('/api/admin/settings/telegram', {
                            method: 'POST',
                            body: JSON.stringify({
                                telegramEnabled: tgEnabled,
                                telegramBotToken: tgToken,
                                telegramGroupNoc: tgDefaultChat,
                            })
                        }),
                        this.api('/api/admin/settings', {
                            method: 'PUT',
                            body: JSON.stringify({
                                category: 'whatsapp',
                                settings: {
                                    enableWhatsApp: waEnabled,
                                    whatsappProvider: document.getElementById('waProvider').value,
                                    whatsappPhoneId: waSid,
                                    whatsappPhoneTo: waTo,
                                    ...(waToken ? { whatsappApiToken: waToken } : {}),
                                }
                            })
                        }),
                    ]);
                    this.showBanner('Alerting channels & routing intervals saved');
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                }
            },

            async testAlertGroup(group) {
                try {
                    const res = await this.api('/api/admin/settings/alerting/test', {
                        method: 'POST',
                        body: JSON.stringify({ group })
                    });
                    this.showBanner(res.message || `Test alert dispatched (${group})`);
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                }
            },

            async saveThresholds() {
                try {
                    const settings = {
                        cpuHighPct: Number(document.getElementById('thrCpuHigh').value || 85),
                        memoryHighPct: Number(document.getElementById('thrMemHigh').value || 85),
                        tempHighC: Number(document.getElementById('thrTempHigh').value || 65),
                        rxPowerLowDbm: Number(document.getElementById('thrRxLow').value || -27),
                        rxPowerCriticalDbm: Number(document.getElementById('thrRxCritical').value || -30),
                        alarmOnOnuOffline: document.getElementById('thrOnuOffline').value === 'true',
                        powerOffSeverity: document.getElementById('thrPowerOffSev').value,
                        confirmOfflinePolls: Number(document.getElementById('thrConfirmPolls').value || 2),
                        alarmAdminDisabledOnus: document.getElementById('thrAdminDisabled').value === 'true',
                        notifyWhenAlarmClears: document.getElementById('thrNotifyClears').value === 'true',
                    };
                    await this.api('/api/admin/settings', {
                        method: 'PUT',
                        body: JSON.stringify({ category: 'thresholds', settings })
                    });
                    this.showBanner('Monitoring & ONU offline thresholds saved');
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                }
            },

            async saveSsoSettings() {
                try {
                    const settings = {
                        enabled: document.getElementById('ssoEnabled').value === 'true',
                        ssoApiUrl: document.getElementById('ssoApiUrl').value.trim(),
                        requestMethod: document.getElementById('ssoMethod').value,
                        sendApiKeyAs: document.getElementById('ssoSendKeyAs').value,
                        tokenReuse: document.getElementById('ssoTokenReuse').value,
                    };
                    const key = document.getElementById('ssoApiKey').value.trim();
                    if (key) settings.apiKey = key;
                    await this.api('/api/admin/settings', {
                        method: 'PUT',
                        body: JSON.stringify({ category: 'sso', settings })
                    });
                    this.showBanner('SSO API integration settings saved');
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                }
            },

            async testSsoApi() {
                try {
                    const res = await this.api('/api/admin/settings/sso/test', {
                        method: 'POST',
                        body: JSON.stringify({
                            ssoApiUrl: document.getElementById('ssoApiUrl').value.trim(),
                            requestMethod: document.getElementById('ssoMethod').value,
                            sendApiKeyAs: document.getElementById('ssoSendKeyAs').value,
                            apiKey: document.getElementById('ssoApiKey').value.trim(),
                            token: document.getElementById('ssoTestToken').value.trim(),
                        })
                    });
                    this.showBanner(`SSO API probe ${res.outcome} (HTTP ${res.http_status}, ${res.elapsed_ms} ms)`);
                    this.loadSsoLogs();
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                    this.loadSsoLogs();
                }
            },

            async loadSsoLogs() {
                try {
                    const outcome = document.getElementById('ssoLogFilter')?.value || 'ALL';
                    const data = await this.api(`/api/admin/settings/sso/logs?outcome=${encodeURIComponent(outcome)}`);
                    const rows = data.logs || [];
                    document.getElementById('ssoLogsBody').innerHTML = rows.map(r => {
                        const cls = r.outcome === 'OK' ? 'online' : (r.outcome === 'REJECTED' ? 'warning' : 'offline');
                        return `
                            <tr>
                                <td class="text-nowrap">${this.esc(r.time)}</td>
                                <td>${this.esc(r.source)}</td>
                                <td><code>${this.esc(r.client_ip)}</code></td>
                                <td><span class="status-pill status-pill-${cls}"><span class="status-dot"></span>${this.esc(r.outcome)}</span></td>
                                <td><code>${this.esc(r.http_status)}</code></td>
                                <td>${this.esc(r.elapsed)}</td>
                                <td class="small text-muted text-truncate" style="max-width: 280px;">${this.esc(r.detail)}</td>
                            </tr>
                        `;
                    }).join('') || '<tr><td colspan="7" class="text-center py-3 text-muted">No SSO API activity yet.</td></tr>';
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                }
            },

            async clearSsoLogs() {
                try {
                    await this.api('/api/admin/settings/sso/logs', { method: 'DELETE' });
                    this.showBanner('SSO API logs cleared');
                    this.loadSsoLogs();
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                }
            },

            async saveModuleColors() {
                try {
                    const settings = {
                        primary: document.getElementById('colPrimary').value,
                        dashboard: document.getElementById('colDashboard').value,
                        olt: document.getElementById('colOlt').value,
                        switches: document.getElementById('colSwitches').value,
                        mikrotik: document.getElementById('colMikrotik').value,
                        servers: document.getElementById('colServers').value,
                        leased_lines: document.getElementById('colLeased').value,
                        ipam: document.getElementById('colIpam').value,
                        status_online: document.getElementById('colStOnline').value,
                        status_warning: document.getElementById('colStWarn').value,
                        status_critical: document.getElementById('colStCrit').value,
                    };
                    await this.api('/api/admin/settings', {
                        method: 'PUT',
                        body: JSON.stringify({ category: 'module_colors', settings })
                    });
                    this.showBanner('Module & status colours saved');
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                }
            },

            resetModuleColors() {
                document.getElementById('colPrimary').value = '#8304f3';
                document.getElementById('colDashboard').value = '#8304f3';
                document.getElementById('colOlt').value = '#8304f3';
                document.getElementById('colSwitches').value = '#6d28d9';
                document.getElementById('colMikrotik').value = '#10b981';
                document.getElementById('colServers').value = '#f59e0b';
                document.getElementById('colLeased').value = '#f97316';
                document.getElementById('colIpam').value = '#a855f7';
                document.getElementById('colStOnline').value = '#10b981';
                document.getElementById('colStWarn').value = '#f59e0b';
                document.getElementById('colStCrit').value = '#ef4444';
                this.saveModuleColors();
            },

            async saveGeneralSettings() {
                try {
                    await Promise.all([
                        this.api('/api/admin/settings', {
                            method: 'PUT',
                            body: JSON.stringify({
                                category: 'general',
                                settings: {
                                    systemName: document.getElementById('setSystemName').value.trim(),
                                    timeZone: document.getElementById('setTimeZone').value.trim(),
                                    maintenanceMode: document.getElementById('setMaintenanceMode').checked
                                }
                            })
                        }),
                        this.api('/api/admin/settings', {
                            method: 'PUT',
                            body: JSON.stringify({
                                category: 'company',
                                settings: {
                                    companyName: document.getElementById('setCompanyName').value.trim(),
                                    companyEmail: document.getElementById('setCompanyEmail').value.trim()
                                }
                            })
                        }),
                        this.api('/api/admin/settings', {
                            method: 'PUT',
                            body: JSON.stringify({
                                category: 'backup',
                                settings: {
                                    autoBackup: document.getElementById('setAutoBackup').checked,
                                    backupTime: document.getElementById('setBackupTime').value.trim()
                                }
                            })
                        })
                    ]);
                    this.showBanner('General & backup schedule settings saved');
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                }
            },

            async saveEmailSettings() {
                try {
                    const settings = {
                        smtpHost: document.getElementById('setSmtpHost').value.trim(),
                        smtpPort: Number(document.getElementById('setSmtpPort').value) || 587,
                        smtpUsername: document.getElementById('setSmtpUser').value.trim(),
                        smtpEncryption: document.getElementById('setSmtpEnc').value,
                        smtpFromName: document.getElementById('setSmtpFromName').value.trim()
                    };
                    const pw = document.getElementById('setSmtpPass').value;
                    if (pw) settings.smtpPassword = pw;
                    await this.api('/api/admin/settings', { method: 'PUT', body: JSON.stringify({ category: 'email', settings }) });
                    this.showBanner('SMTP email settings saved');
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                }
            },

            async testEmailGateway() {
                try {
                    const payload = {
                        smtpHost: document.getElementById('setSmtpHost').value.trim(),
                        smtpPort: Number(document.getElementById('setSmtpPort').value) || 587,
                        smtpUsername: document.getElementById('setSmtpUser').value.trim(),
                        smtpEncryption: document.getElementById('setSmtpEnc').value,
                        smtpFromName: document.getElementById('setSmtpFromName').value.trim(),
                        testRecipient: document.getElementById('testEmailRecipient').value.trim()
                    };
                    const pw = document.getElementById('setSmtpPass').value;
                    if (pw) payload.smtpPassword = pw;
                    const res = await this.api('/api/admin/settings/test-email', { method: 'POST', body: JSON.stringify(payload) });
                    this.showBanner(res.message || 'SMTP test passed');
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                }
            },

            async loadUsers() {
                try {
                    const data = await this.api('/api/admin/users');
                    this.users = Array.isArray(data) ? data : [];
                    const tbody = document.getElementById('usersTableBody');
                    if (!this.users.length) {
                        tbody.innerHTML = '<tr><td colspan="8" class="text-center py-4 text-muted">No operators found.</td></tr>';
                        return;
                    }
                    tbody.innerHTML = this.users.map(u => `
                        <tr>
                            <td class="fw-semibold">${this.esc(u.name)}</td>
                            <td>${this.esc(u.email)}</td>
                            <td><span class="badge bg-primary-subtle text-primary">${this.esc(u.role)}</span></td>
                            <td>${this.esc(u.tenant_id || 'global')}${(u.allowed_sites && u.allowed_sites.length) ? ' / ' + this.esc(u.allowed_sites.join(', ')) : ''}</td>
                            <td><code class="small">${this.esc((u.permissions || []).join(', '))}</code></td>
                            <td>${u.is_totp_enabled ? '<span class="badge bg-success-subtle text-success">Enabled</span>' : '<span class="badge bg-secondary-subtle text-secondary">Off</span>'}</td>
                            <td>${u.is_active ? '<span class="status-pill status-pill-online"><span class="status-dot"></span>Active</span>' : '<span class="status-pill status-pill-offline"><span class="status-dot"></span>Inactive</span>'}</td>
                            <td class="text-end">
                                <button class="btn btn-xs btn-outline-primary me-1" title="Edit Operator" onclick="AdminConsole.openUserModal(${u.id})"><i class="bi bi-pencil"></i></button>
                                <button class="btn btn-xs btn-outline-warning me-1" title="Reset Password" onclick="AdminConsole.resetUserPassword(${u.id})"><i class="bi bi-key"></i></button>
                                <button class="btn btn-xs btn-outline-danger" title="Delete Operator" onclick="AdminConsole.deleteUser(${u.id})"><i class="bi bi-trash"></i></button>
                            </td>
                        </tr>
                    `).join('');
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                }
            },

            openUserModal(userId = null) {
                const user = userId ? this.users.find(u => u.id === userId) : null;
                document.getElementById('userModalTitle').textContent = user ? `Edit ${user.name}` : 'Add Operator';
                document.getElementById('editUserId').value = user ? user.id : '';
                document.getElementById('userNameInput').value = user ? user.name : '';
                document.getElementById('userEmailInput').value = user ? user.email : '';
                document.getElementById('userPasswordInput').value = '';
                document.getElementById('userPasswordGroup').style.display = user ? 'none' : 'block';
                document.getElementById('userRoleSelect').value = user ? (user.role || 'network') : 'network';
                document.getElementById('userTenantInput').value = user ? (user.tenant_id || '') : '';
                document.getElementById('userSitesInput').value = user && user.allowed_sites ? user.allowed_sites.join(', ') : '';
                document.getElementById('userPermsInput').value = user ? (user.permissions || []).join(', ') : 'network:read, network:write';
                document.getElementById('userActiveCheck').checked = user ? Boolean(user.is_active) : true;
                this.userModal.show();
            },

            async saveUser() {
                const id = document.getElementById('editUserId').value;
                const payload = {
                    name: document.getElementById('userNameInput').value.trim(),
                    email: document.getElementById('userEmailInput').value.trim(),
                    role: document.getElementById('userRoleSelect').value,
                    tenant_id: document.getElementById('userTenantInput').value.trim() || null,
                    allowed_sites: document.getElementById('userSitesInput').value.split(',').map(s => s.trim()).filter(Boolean),
                    permissions: document.getElementById('userPermsInput').value.split(',').map(s => s.trim()).filter(Boolean),
                    portals: ['network'],
                    is_active: document.getElementById('userActiveCheck').checked
                };
                if (!id) payload.password = document.getElementById('userPasswordInput').value;
                try {
                    await this.api(id ? `/api/admin/users/${id}` : '/api/admin/users', {
                        method: id ? 'PUT' : 'POST',
                        body: JSON.stringify(payload)
                    });
                    this.userModal.hide();
                    this.showBanner(id ? 'Operator updated' : 'Operator created');
                    this.loadUsers();
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                }
            },

            async resetUserPassword(id) {
                const pw = window.prompt('Enter new password for operator:');
                if (!pw) return;
                try {
                    const res = await this.api(`/api/admin/users/${id}/reset-password`, { method: 'POST', body: JSON.stringify({ password: pw }) });
                    this.showBanner(res.message || 'Password reset');
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                }
            },

            async deleteUser(id) {
                if (!window.confirm('Deactivate and remove this operator account?')) return;
                try {
                    await this.api(`/api/admin/users/${id}`, { method: 'DELETE' });
                    this.showBanner('Operator removed');
                    this.loadUsers();
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                }
            },

            async loadRoles() {
                try {
                    const data = await this.api('/api/admin/roles');
                    this.roles = Array.isArray(data) ? data : [];
                    document.getElementById('rolesTableBody').innerHTML = this.roles.map(r => `
                        <tr>
                            <td class="fw-semibold">${this.esc(r.name)}</td>
                            <td>${this.esc(r.description || '')}</td>
                            <td><code>${this.esc((r.permissions || []).join(', '))}</code></td>
                            <td>${r.is_system ? '<span class="badge bg-info-subtle text-info">System</span>' : '<span class="badge bg-secondary-subtle text-secondary">Custom</span>'}</td>
                            <td class="text-end">
                                <button class="btn btn-xs btn-outline-primary me-1" title="Edit Role" onclick="AdminConsole.openRoleModal(${r.id})"><i class="bi bi-pencil"></i></button>
                                ${r.is_system ? '' : `<button class="btn btn-xs btn-outline-danger" title="Delete Role" onclick="AdminConsole.deleteRole(${r.id})"><i class="bi bi-trash"></i></button>`}
                            </td>
                        </tr>
                    `).join('') || '<tr><td colspan="5" class="text-center py-4 text-muted">No roles defined.</td></tr>';
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                }
            },

            openRoleModal(roleId = null) {
                const role = roleId ? this.roles.find(r => r.id === roleId) : null;
                document.getElementById('roleModalTitle').textContent = role ? `Edit Role: ${role.name}` : 'Add Role';
                document.getElementById('editRoleId').value = role ? role.id : '';
                document.getElementById('roleNameInput').value = role ? role.name : '';
                document.getElementById('roleDescInput').value = role ? (role.description || '') : '';
                document.getElementById('rolePermsInput').value = role ? (role.permissions || []).join(', ') : '';
                this.roleModal.show();
            },

            async saveRole() {
                const id = document.getElementById('editRoleId').value;
                const payload = {
                    name: document.getElementById('roleNameInput').value.trim(),
                    description: document.getElementById('roleDescInput').value.trim(),
                    permissions: document.getElementById('rolePermsInput').value.split(',').map(s => s.trim()).filter(Boolean)
                };
                try {
                    await this.api(id ? `/api/admin/roles/${id}` : '/api/admin/roles', {
                        method: id ? 'PUT' : 'POST',
                        body: JSON.stringify(payload)
                    });
                    this.roleModal.hide();
                    this.showBanner(id ? 'Role updated' : 'Role created');
                    this.loadRoles();
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                }
            },

            async deleteRole(id) {
                if (!window.confirm('Delete this role?')) return;
                try {
                    await this.api(`/api/admin/roles/${id}`, { method: 'DELETE' });
                    this.showBanner('Role deleted');
                    this.loadRoles();
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                }
            },

            async loadBackups() {
                try {
                    const data = await this.api('/api/admin/database/backups');
                    this.backups = data.backups || [];
                    document.getElementById('backupsTableBody').innerHTML = this.backups.map(b => `
                        <tr>
                            <td class="fw-semibold"><code>${this.esc(b.filename)}</code></td>
                            <td><span class="badge bg-secondary-subtle text-secondary">${this.esc(b.tier || 'manual')}</span></td>
                            <td>${this.esc(b.size_human || b.size || '')}</td>
                            <td>${this.esc(b.created_at || b.modified || '')}</td>
                            <td>${this.esc(b.retention_status || 'ACTIVE')}</td>
                            <td class="text-end">
                                <a class="btn btn-xs btn-outline-primary me-1" title="Download Snapshot" href="/api/admin/database/backups/${encodeURIComponent(b.filename)}/download"><i class="bi bi-download"></i></a>
                                <button class="btn btn-xs btn-outline-danger" title="Delete Snapshot" onclick="AdminConsole.deleteBackup('${this.esc(b.filename)}')"><i class="bi bi-trash"></i></button>
                            </td>
                        </tr>
                    `).join('') || '<tr><td colspan="6" class="text-center py-4 text-muted">No snapshots created yet.</td></tr>';
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                }
            },

            async createBackup() {
                try {
                    const res = await this.api('/api/admin/database/backup', { method: 'POST', body: JSON.stringify({ tier: 'manual' }) });
                    this.showBanner(res.message || 'Database snapshot created');
                    this.loadBackups();
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                }
            },

            async pruneBackups() {
                try {
                    const res = await this.api('/api/admin/database/backups/prune', { method: 'POST' });
                    this.showBanner(res.message || 'Expired backups pruned');
                    this.loadBackups();
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                }
            },

            async deleteBackup(filename) {
                if (!window.confirm(`Delete backup snapshot ${filename}?`)) return;
                try {
                    await this.api(`/api/admin/database/backups/${encodeURIComponent(filename)}`, { method: 'DELETE' });
                    this.showBanner('Snapshot deleted');
                    this.loadBackups();
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                }
            },

            async loadAuditLogs() {
                try {
                    const search = (document.getElementById('auditSearchInput')?.value || '').trim();
                    const qs = new URLSearchParams({ limit: '100', ...(search ? { search } : {}) });
                    const data = await this.api(`/api/admin/audit-logs?${qs.toString()}`);
                    document.getElementById('auditTableBody').innerHTML = (data.logs || []).map(l => `
                        <tr>
                            <td class="text-nowrap">${this.esc(l.timestamp)}</td>
                            <td class="fw-semibold">${this.esc(l.user_name || 'System')}</td>
                            <td>${this.esc(l.module)}</td>
                            <td><span class="badge bg-info-subtle text-info">${this.esc(l.action)}</span></td>
                            <td><code>${this.esc(l.record_id || '')}</code></td>
                            <td><code>${this.esc(l.ip_address || '')}</code></td>
                        </tr>
                    `).join('') || '<tr><td colspan="6" class="text-center py-4 text-muted">No audit events recorded.</td></tr>';
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                }
            },

            open2FAModal() {
                document.getElementById('totpSetupBox').classList.add('d-none');
                document.getElementById('totpVerifyCode').value = '';
                this.totpModal.show();
            },

            async init2FA() {
                try {
                    const res = await this.api('/api/auth/2fa/setup', { method: 'POST' });
                    document.getElementById('totpSecretVal').textContent = res.totp_secret || '';
                    document.getElementById('totpUriVal').textContent = res.qr_uri || '';
                    document.getElementById('totpSetupBox').classList.remove('d-none');
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                }
            },

            async verify2FA() {
                try {
                    const code = document.getElementById('totpVerifyCode').value.trim();
                    const res = await this.api('/api/auth/2fa/verify', { method: 'POST', body: JSON.stringify({ code }) });
                    this.totpModal.hide();
                    this.showBanner(res.message || '2FA TOTP enabled');
                    this.loadUsers();
                } catch (e) {
                    this.showBanner(e.message, 'danger');
                }
            }
        };

        window.AdminConsole = AdminConsole;
