/**
 * OrbiNMS Operations Workbench Module
 * Modular JS controller backing portals/network/workbench.html.
 */
(function (global) {
    function esc(str) {
        return String(str ?? '').replace(/[&<>"']/g, s => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[s]));
    }

    const Workbench = {
        devices: [],

        init() {
            if (global.auth && global.auth.protectPage) {
                global.auth.protectPage(['network', 'admin']);
            }
            this.loadDevices();
            this.loadVendorProfiles();
            this.loadSnmpWalkSubmissions();
            this.loadMaintenanceWindows();
            this.loadTrapsAndSyslog();
            this.loadPollers();
            this.loadSlaSummary();
            this.loadIntegrations();
            this.loadEcosystem();
        },

        notify(msg, type = 'success') {
            const el = document.getElementById('wbAlert');
            if (!el) return;
            el.className = `alert alert-${type} mb-3`;
            el.textContent = msg;
            el.classList.remove('d-none');
            setTimeout(() => el.classList.add('d-none'), 5000);
        },

        async loadDevices() {
            try {
                const res = await OrbiApi.get('/api/network/olts?limit=200');
                const items = Array.isArray(res) ? res : (res.olts || res.items || []);
                this.devices = items;
                const opts = items.map(d => `<option value="${d.id}">${esc(d.name)} (${esc(d.ip_address)})</option>`).join('');
                ['ztpOltId', 'mwDeviceId', 'cfgDeviceId', 'rcaChildId', 'rcaParentId', 'rwDeviceId'].forEach(selId => {
                    const sel = document.getElementById(selId);
                    if (!sel) return;
                    const blankLabel = selId === 'mwDeviceId' ? '<option value="">Global / Site-wide</option>' : (selId === 'rcaParentId' ? '<option value="">None (Root Device)</option>' : '<option value="">Select device...</option>');
                    sel.innerHTML = blankLabel + opts;
                });
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        async loadVendorProfiles() {
            try {
                const res = await OrbiApi.get('/api/network/vendors/profiles');
                const profiles = res.profiles || [];
                document.getElementById('vendorProfilesBody').innerHTML = profiles.map(p => {
                    const isVerified = p.support_tier === 'verified';
                    const tierBadge = isVerified
                        ? '<span class="badge bg-success-subtle text-success border border-success-subtle"><i class="bi bi-patch-check-fill me-1"></i>Verified</span>'
                        : '<span class="badge bg-warning-subtle text-warning-emphasis border border-warning-subtle"><i class="bi bi-lightning-charge me-1"></i>Beta</span>';
                    return `
                    <tr>
                        <td class="fw-semibold">${esc(p.vendor)}</td>
                        <td>${tierBadge}</td>
                        <td><span class="badge bg-primary-subtle text-primary">${esc(p.family)}</span></td>
                        <td><code>${esc(p.adapter)}</code></td>
                        <td class="small text-muted">${esc((p.models || []).join(', '))}</td>
                        <td><code>${esc((p.sys_object_id_prefixes || []).join(', '))}</code></td>
                        <td>${p.has_cli_provisioning ? '<span class="badge bg-success-subtle text-success">Supported</span>' : '<span class="badge bg-secondary-subtle text-secondary">SNMP/API</span>'}</td>
                    </tr>`;
                }).join('');
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        async loadSnmpWalkSubmissions() {
            const tbody = document.getElementById('walkSubmissionsBody');
            if (!tbody) return;
            try {
                const res = await OrbiApi.get('/api/network/snmp-walk-submissions?limit=50');
                const items = res.items || [];
                tbody.innerHTML = items.map(s => `
                    <tr>
                        <td><code>${esc((s.created_at || '').slice(0, 19).replace('T', ' '))}</code></td>
                        <td>${esc(s.isp_name || '-')}</td>
                        <td class="fw-semibold">${esc(s.olt_name || (s.olt_id ? `OLT #${s.olt_id}` : '-'))}</td>
                        <td>${esc(s.vendor)} <small class="text-muted">${esc(s.model || '')}</small></td>
                        <td><code>${esc(s.enterprise_oid || s.sys_object_id || '-')}</code></td>
                        <td><span class="badge bg-light text-dark border">${Number(s.oid_count || 0).toLocaleString()}</span></td>
                        <td><span class="badge bg-info-subtle text-info">${esc(s.walk_source)}</span></td>
                        <td class="text-end">
                            <button class="btn btn-xs btn-outline-primary" onclick="OrbiWorkbench.downloadSnmpWalk(${s.id}, '${esc(s.vendor)}')"><i class="bi bi-download me-1"></i>.txt</button>
                        </td>
                    </tr>
                `).join('') || '<tr><td colspan="8" class="text-center text-muted py-3">No OLT SNMP walks submitted yet.</td></tr>';
            } catch (e) {
                tbody.innerHTML = `<tr><td colspan="8" class="text-center text-danger py-3">${esc(e.message)}</td></tr>`;
            }
        },

        async downloadSnmpWalk(subId, vendor) {
            try {
                const token = localStorage.getItem('token') || localStorage.getItem('access_token') || '';
                const res = await fetch(`/api/network/snmp-walk-submissions/${subId}/download`, {
                    headers: token ? { Authorization: `Bearer ${token}` } : {},
                    credentials: 'include',
                });
                if (!res.ok) throw new Error(`Download failed (${res.status})`);
                const blob = await res.blob();
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = `olt_walk_${subId}_${String(vendor || 'olt').toLowerCase().replace(/[^a-z0-9]+/g, '_')}.txt`;
                document.body.appendChild(a);
                a.click();
                a.remove();
                URL.revokeObjectURL(url);
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        async runZeroTouchProvision() {
            const payload = {
                olt_id: Number(document.getElementById('ztpOltId').value),
                serial_number: document.getElementById('ztpSerial').value.trim(),
                pon_port: Number(document.getElementById('ztpPon').value || 1),
                vlan_id: Number(document.getElementById('ztpVlan').value || 100),
                transport: document.getElementById('ztpTransport').value,
                customer_name: document.getElementById('ztpCustomer').value.trim(),
                plan_name: document.getElementById('ztpPlan').value.trim(),
                radius_username: document.getElementById('ztpRadUser').value.trim() || null,
                radius_password: document.getElementById('ztpRadPass').value.trim() || null,
            };
            if (!payload.olt_id || !payload.serial_number) {
                return this.notify('Target OLT and ONU Serial Number are required.', 'warning');
            }
            try {
                const res = await OrbiApi.post('/api/network/onus/zero-touch-provision', payload);
                this.notify(`Provisioned ${payload.serial_number} via ${res.vendor_profile} (${res.transport})`);
                document.getElementById('ztpResultPre').textContent = JSON.stringify(res, null, 2);
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        async disconnectRadiusSubscriber() {
            const username = document.getElementById('radDisconnectUser').value.trim();
            if (!username) return this.notify('PPPoE Username required.', 'warning');
            try {
                const res = await OrbiApi.post('/api/network/radius/disconnect', { username });
                this.notify(res.message || 'Disconnect-ACK received');
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        async loadMaintenanceWindows() {
            try {
                const res = await OrbiApi.get('/api/network/maintenance-windows');
                const wins = res.windows || [];
                document.getElementById('mwTableBody').innerHTML = wins.map(w => `
                    <tr>
                        <td class="fw-semibold">${esc(w.title)}</td>
                        <td>${esc(w.device_name || w.site || 'Global')}</td>
                        <td><code>${esc(w.start_time)}</code></td>
                        <td><code>${esc(w.end_time)}</code></td>
                        <td>${w.is_currently_active ? '<span class="badge bg-warning text-dark">Active</span>' : '<span class="badge bg-secondary-subtle text-secondary">Scheduled</span>'}</td>
                        <td class="text-end"><button class="btn btn-xs btn-outline-danger" title="Delete" onclick="OrbiWorkbench.deleteMaintenanceWindow(${w.id})"><i class="bi bi-trash"></i></button></td>
                    </tr>
                `).join('') || '<tr><td colspan="6" class="text-center text-muted py-3">No maintenance windows configured.</td></tr>';
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        async createMaintenanceWindow() {
            const devVal = document.getElementById('mwDeviceId').value;
            const payload = {
                title: document.getElementById('mwTitle').value.trim(),
                device_id: devVal ? Number(devVal) : null,
                site: document.getElementById('mwSite').value.trim() || null,
                start_time: new Date().toISOString(),
                end_time: new Date(Date.now() + (Number(document.getElementById('mwDurationMin').value || 60) * 60000)).toISOString(),
                reason: document.getElementById('mwReason').value.trim(),
            };
            if (!payload.title) return this.notify('Window title is required.', 'warning');
            try {
                await OrbiApi.post('/api/network/maintenance-windows', payload);
                this.notify('Maintenance window created');
                this.loadMaintenanceWindows();
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        async deleteMaintenanceWindow(id) {
            try {
                await OrbiApi.del(`/api/network/maintenance-windows/${id}`);
                this.notify('Maintenance window removed');
                this.loadMaintenanceWindows();
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        async assignUpstreamParent() {
            const childId = document.getElementById('rcaChildId').value;
            const parentVal = document.getElementById('rcaParentId').value;
            if (!childId) return this.notify('Select downstream device.', 'warning');
            try {
                await OrbiApi.put(`/api/network/devices/${childId}/parent`, {
                    parent_device_id: parentVal ? Number(parentVal) : null,
                });
                this.notify('Parent-child RCA dependency updated');
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        async pullSshConfigBackup() {
            const devId = document.getElementById('cfgDeviceId').value;
            if (!devId) return this.notify('Select device first.', 'warning');
            try {
                const res = await OrbiApi.post(`/api/network/devices/${devId}/config-backup`, {});
                this.notify(res.has_changes ? 'Config snapshot captured (changes detected)' : 'Config snapshot captured (unchanged)');
                this.loadConfigSnapshots();
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        async loadConfigSnapshots() {
            const devId = document.getElementById('cfgDeviceId').value;
            if (!devId) return;
            try {
                const res = await OrbiApi.get(`/api/network/devices/${devId}/config-snapshots`);
                const snaps = res.snapshots || [];
                document.getElementById('cfgSnapshotsBody').innerHTML = snaps.map(s => `
                    <tr>
                        <td><code>${esc(s.short_rev)}</code></td>
                        <td>${esc(s.command_used || '')}</td>
                        <td>${s.has_changes ? '<span class="badge bg-info-subtle text-info">Changed</span>' : '<span class="badge bg-secondary-subtle text-secondary">Same</span>'}</td>
                        <td>${esc(s.status)}</td>
                        <td><code>${esc(s.created_at)}</code></td>
                        <td class="text-end"><button class="btn btn-xs btn-outline-primary" title="View Diff" onclick="OrbiWorkbench.viewSnapshotDiff(${devId}, ${s.id})"><i class="bi bi-file-diff"></i></button></td>
                    </tr>
                `).join('') || '<tr><td colspan="6" class="text-center text-muted py-3">No config snapshots for this device.</td></tr>';
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        async viewSnapshotDiff(devId, snapId) {
            try {
                const res = await OrbiApi.get(`/api/network/devices/${devId}/config-snapshots/${snapId}`);
                const s = res.snapshot || {};
                document.getElementById('cfgDiffOutput').textContent = s.diff_from_prev || s.config_text || '(empty snapshot)';
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        async loadTrapsAndSyslog() {
            try {
                const [tStat, traps, sStat, syslogs] = await Promise.all([
                    OrbiApi.get('/api/network/traps/status'),
                    OrbiApi.get('/api/network/traps/recent?limit=25'),
                    OrbiApi.get('/api/network/syslog/status'),
                    OrbiApi.get('/api/network/syslog/recent?limit=25'),
                ]);
                document.getElementById('trapStatusBadge').textContent = `${tStat.status} (UDP/${tStat.port}, pkts=${tStat.packets_received || 0})`;
                document.getElementById('syslogStatusBadge').textContent = `${sStat.status} (UDP/${sStat.port}, msgs=${sStat.messages_received || 0})`;

                document.getElementById('trapsBody').innerHTML = (Array.isArray(traps) ? traps : []).map(t => `
                    <tr>
                        <td><code>${esc(t.source_ip)}</code></td>
                        <td class="fw-semibold">${esc(t.trap_name)}</td>
                        <td><span class="badge bg-warning-subtle text-warning">${esc(t.severity)}</span></td>
                        <td class="small">${esc(t.summary)}</td>
                        <td><code>${esc(t.received_at)}</code></td>
                    </tr>
                `).join('') || '<tr><td colspan="5" class="text-center text-muted py-3">No SNMP traps recorded.</td></tr>';

                document.getElementById('syslogBody').innerHTML = (syslogs.messages || []).map(m => `
                    <tr>
                        <td><code>${esc(m.source_ip)}</code></td>
                        <td><span class="badge bg-info-subtle text-info">${esc(m.severity_label)}</span></td>
                        <td><code>${esc(m.app_name || '-')}</code></td>
                        <td class="small">${esc(m.message)}</td>
                        <td><code>${esc(m.received_at)}</code></td>
                    </tr>
                `).join('') || '<tr><td colspan="5" class="text-center text-muted py-3">No syslog messages recorded.</td></tr>';
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        async loadPollers() {
            try {
                const res = await OrbiApi.get('/api/network/pollers');
                const loc = res.local_scheduler || {};
                const badge = document.getElementById('localPollerBadge');
                if (badge) badge.textContent = `${loc.poller_node_id || 'local'} (${loc.lock_backend || 'sql'})`;
                const rows = res.pollers || [];
                const body = document.getElementById('pollersBody');
                if (body) {
                    body.innerHTML = rows.map(n => `
                        <tr>
                            <td><code>${esc(n.node_id)}</code></td>
                            <td>${esc(n.hostname)}</td>
                            <td>${esc(n.site_scope)}</td>
                            <td><span class="badge bg-info-subtle text-info">${esc(n.lock_backend)}</span></td>
                            <td>${esc(n.workers)}</td>
                            <td><span class="badge bg-${n.status === 'ONLINE' ? 'success' : 'danger'}-subtle text-${n.status === 'ONLINE' ? 'success' : 'danger'}">${esc(n.status)}</span></td>
                            <td><code>${esc(n.last_heartbeat)}</code></td>
                        </tr>
                    `).join('') || '<tr><td colspan="7" class="text-center text-muted py-3">No remote pollers registered yet.</td></tr>';
                }
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        async sendPollerHeartbeat() {
            try {
                await OrbiApi.post('/api/network/pollers/heartbeat', { workers: 8, region: 'primary' });
                this.notify('Poller heartbeat recorded');
                this.loadPollers();
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        async loadSlaSummary() {
            try {
                const days = document.getElementById('slaDaysSelect')?.value || 30;
                const res = await OrbiApi.get(`/api/network/sla/summary?days=${days}`);
                const badge = document.getElementById('slaFleetBadge');
                if (badge) badge.textContent = `Fleet Avg SLA: ${res.fleet_avg_sla_pct}% (${res.breach_count} breaches)`;
                const body = document.getElementById('slaBody');
                if (body) {
                    body.innerHTML = (res.devices || []).map(d => `
                        <tr>
                            <td class="fw-semibold">${esc(d.name)}</td>
                            <td>${esc(d.site)}</td>
                            <td>${esc(d.unplanned_downtime_min)}</td>
                            <td>${esc(d.maintenance_excused_min)}</td>
                            <td class="fw-bold">${esc(d.sla_pct)}%</td>
                            <td><code>${esc(d.p95_billable_mbps)}</code></td>
                            <td>${d.breached ? '<span class="badge bg-danger-subtle text-danger">BREACH</span>' : '<span class="badge bg-success-subtle text-success">COMPLIANT</span>'}</td>
                        </tr>
                    `).join('') || '<tr><td colspan="7" class="text-center text-muted py-3">No monitored devices in SLA scope.</td></tr>';
                }
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        async downloadSlaPdf() {
            try {
                const days = document.getElementById('slaDaysSelect')?.value || 30;
                const resp = await fetch(`/api/network/sla/report.pdf?days=${days}`, {
                    headers: OrbiApi.authHeaders(),
                    credentials: 'same-origin',
                });
                if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
                const blob = await resp.blob();
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = `orbinms_sla_${days}d.pdf`;
                a.click();
                URL.revokeObjectURL(url);
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        async loadIntegrations() {
            try {
                const [keysRes, whRes] = await Promise.all([
                    OrbiApi.get('/api/network/api-keys'),
                    OrbiApi.get('/api/network/webhooks'),
                ]);
                const kBody = document.getElementById('apiKeysBody');
                if (kBody) {
                    kBody.innerHTML = (keysRes.api_keys || []).map(k => `
                        <tr>
                            <td>${esc(k.name)}</td>
                            <td><code>${esc(k.key_prefix)}...</code></td>
                            <td>${esc(k.tenant_id || 'global')}</td>
                            <td>${k.is_active ? '<span class="badge bg-success-subtle text-success">Active</span>' : '<span class="badge bg-secondary-subtle text-secondary">Revoked</span>'}</td>
                            <td class="text-end">${k.is_active ? `<button class="btn btn-xs btn-outline-danger" title="Revoke Key" onclick="OrbiWorkbench.revokeApiKey(${k.id})"><i class="bi bi-slash-circle"></i></button>` : ''}</td>
                        </tr>
                    `).join('') || '<tr><td colspan="5" class="text-center text-muted py-2">No API keys.</td></tr>';
                }
                const wBody = document.getElementById('webhooksBody');
                if (wBody) {
                    wBody.innerHTML = (whRes.webhooks || []).map(w => `
                        <tr>
                            <td>${esc(w.name)}</td>
                            <td><span class="badge bg-primary-subtle text-primary">${esc(w.connector_type)}</span></td>
                            <td>${esc(w.last_status_code || '-')}</td>
                            <td class="text-end">
                                <button class="btn btn-xs btn-outline-primary me-1" title="Test Delivery" onclick="OrbiWorkbench.testWebhook(${w.id})"><i class="bi bi-send"></i></button>
                                <button class="btn btn-xs btn-outline-danger" title="Delete" onclick="OrbiWorkbench.deleteWebhook(${w.id})"><i class="bi bi-trash"></i></button>
                            </td>
                        </tr>
                    `).join('') || '<tr><td colspan="4" class="text-center text-muted py-2">No webhooks configured.</td></tr>';
                }
            } catch (_) {}
        },

        async createApiKey() {
            const name = document.getElementById('apiKeyName').value.trim();
            if (!name) return this.notify('API Key name required.', 'warning');
            try {
                const res = await OrbiApi.post('/api/network/api-keys', {
                    name,
                    tenant_id: document.getElementById('apiKeyTenant').value.trim() || null,
                });
                const out = document.getElementById('apiKeySecretOut');
                if (out) {
                    out.textContent = `Token (copy now): ${res.plaintext_token}`;
                    out.classList.remove('d-none');
                }
                this.notify('M2M API key generated');
                this.loadIntegrations();
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        async revokeApiKey(id) {
            try {
                await OrbiApi.del(`/api/network/api-keys/${id}`);
                this.notify('API key revoked');
                this.loadIntegrations();
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        async createWebhook() {
            const name = document.getElementById('whName').value.trim();
            const target_url = document.getElementById('whUrl').value.trim();
            if (!name || !target_url) return this.notify('Webhook name and URL required.', 'warning');
            try {
                await OrbiApi.post('/api/network/webhooks', {
                    name,
                    connector_type: document.getElementById('whConnector').value,
                    target_url,
                    secret_token: document.getElementById('whSecret').value.trim() || null,
                });
                this.notify('Webhook connector added');
                this.loadIntegrations();
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        async testWebhook(id) {
            try {
                await OrbiApi.post(`/api/network/webhooks/${id}/test`, {});
                this.notify('Webhook delivered');
                this.loadIntegrations();
            } catch (e) {
                this.notify(e.message, 'danger');
                this.loadIntegrations();
            }
        },

        async deleteWebhook(id) {
            try {
                await OrbiApi.del(`/api/network/webhooks/${id}`);
                this.loadIntegrations();
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        async loadEcosystem() {
            try {
                const [prRes, topRes, brRes, prefRes] = await Promise.all([
                    OrbiApi.get('/api/network/probes'),
                    OrbiApi.get('/api/network/topology'),
                    OrbiApi.get('/api/network/branding'),
                    OrbiApi.get('/api/auth/preferences'),
                ]);
                const pBody = document.getElementById('probesBody');
                if (pBody) {
                    pBody.innerHTML = (prRes.probes || []).map(p => `
                        <tr>
                            <td>${esc(p.name)}</td>
                            <td><code>${esc(p.probe_type)}</code></td>
                            <td><span class="badge bg-${p.last_status === 'UP' ? 'success' : 'warning'}-subtle text-${p.last_status === 'UP' ? 'success' : 'warning'}">${esc(p.last_status)}</span></td>
                            <td>${p.last_latency_ms ?? '-'} ms${p.tls_days_remaining != null ? ` / ${p.tls_days_remaining}d` : ''}</td>
                            <td class="text-end"><button class="btn btn-xs btn-outline-primary" title="Run Probe" onclick="OrbiWorkbench.runProbe(${p.id})"><i class="bi bi-play-fill"></i></button></td>
                        </tr>
                    `).join('') || '<tr><td colspan="5" class="text-center text-muted py-2">No synthetic probes configured.</td></tr>';
                }
                const tBody = document.getElementById('topologyBody');
                if (tBody) {
                    tBody.innerHTML = (topRes.links || []).map(l => `
                        <tr>
                            <td>${esc(l.source_device_name || l.source_device_id)}</td>
                            <td><code>${esc(l.source_port)}</code></td>
                            <td class="fw-semibold">${esc(l.target_device_name)}</td>
                            <td><code>${esc(l.target_port)}</code></td>
                            <td><span class="badge bg-secondary-subtle text-secondary">${esc(l.protocol)}</span></td>
                        </tr>
                    `).join('') || '<tr><td colspan="5" class="text-center text-muted py-2">No LLDP/CDP topology links yet.</td></tr>';
                }
                const br = brRes.branding || {};
                if (document.getElementById('brOrgName')) document.getElementById('brOrgName').value = br.org_name || 'OrbiNMS';
                if (document.getElementById('brEmail')) document.getElementById('brEmail').value = br.support_email || '';
                if (document.getElementById('brFooter')) document.getElementById('brFooter').value = br.footer_text || '';
                if (document.getElementById('prefTimezone')) document.getElementById('prefTimezone').value = prefRes.timezone || 'UTC';
                if (document.getElementById('prefLocale')) document.getElementById('prefLocale').value = prefRes.locale || 'en-US';
            } catch (_) {}
        },

        async createProbe() {
            const name = document.getElementById('prName').value.trim();
            const target = document.getElementById('prTarget').value.trim();
            if (!name || !target) return this.notify('Probe name and target required.', 'warning');
            try {
                await OrbiApi.post('/api/network/probes', {
                    name,
                    target,
                    probe_type: document.getElementById('prType').value,
                    run_immediately: true,
                });
                this.notify('Synthetic probe created and executed');
                this.loadEcosystem();
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        async runProbe(id) {
            try {
                await OrbiApi.post(`/api/network/probes/${id}/run`, {});
                this.notify('Probe check updated');
                this.loadEcosystem();
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        async seedDemoTopology() {
            try {
                const res = await OrbiApi.post('/api/network/demo/seed', {});
                this.notify(res.message || 'Sandbox demo topology seeded');
                this.loadDevices();
                this.loadEcosystem();
                this.loadSlaSummary();
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        async saveBranding() {
            try {
                await OrbiApi.put('/api/network/branding', {
                    org_name: document.getElementById('brOrgName').value.trim(),
                    support_email: document.getElementById('brEmail').value.trim(),
                    footer_text: document.getElementById('brFooter').value.trim(),
                });
                this.notify('White-label branding updated');
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        async savePreferences() {
            try {
                await OrbiApi.put('/api/auth/preferences', {
                    timezone: document.getElementById('prefTimezone').value.trim() || 'UTC',
                    locale: document.getElementById('prefLocale').value.trim() || 'en-US',
                });
                this.notify('Operator timezone & locale saved');
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        _mibInitDone: false,
        async initMibExplorer() {
            if (!this._mibInitDone) {
                this._mibInitDone = true;
                try {
                    const [sum, vres] = await Promise.all([
                        OrbiApi.get('/api/network/mibs/summary'),
                        OrbiApi.get('/api/network/mibs/vendors?limit=150'),
                    ]);
                    const badge = document.getElementById('mibCatalogBadge');
                    if (badge) {
                        badge.textContent = `${Number(sum.total_canonical_mibs || 0).toLocaleString()} MIBs • ${Number(sum.total_extracted_oids || 0).toLocaleString()} OIDs`;
                    }
                    const sel = document.getElementById('mibVendorFilter');
                    if (sel && Array.isArray(vres.items)) {
                        sel.innerHTML = '<option value="">All Vendors</option>' + vres.items.map(v =>
                            `<option value="${esc(v.vendor)}">${esc(v.vendor)} (${Number(v.oid_count || 0).toLocaleString()})</option>`
                        ).join('');
                    }
                } catch (e) {
                    this.notify(e.message, 'danger');
                }
            }
            this.searchMibOids();
            this.loadWriteAuditLogs();
        },

        async searchMibOids() {
            const q = (document.getElementById('mibSearchQuery')?.value || '').trim();
            const vendor = (document.getElementById('mibVendorFilter')?.value || '').trim();
            const writableOnly = Boolean(document.getElementById('mibWritableOnly')?.checked);
            try {
                const params = new URLSearchParams({ q, vendor, writable_only: writableOnly ? '1' : '0', limit: '50' });
                const res = await OrbiApi.get(`/api/network/mibs/oids?${params.toString()}`);
                const rows = res.items || [];
                document.getElementById('mibOidsBody').innerHTML = rows.map(r => `
                    <tr style="cursor:pointer;" onclick="OrbiWorkbench.selectMibOid('${esc(r.oid)}','${esc(r.syntax)}')">
                        <td><code>${esc(r.fq_name)}</code></td>
                        <td><code>${esc(r.oid)}</code></td>
                        <td>${esc(r.vendor)}</td>
                        <td class="small text-muted">${esc(r.syntax)}</td>
                        <td><span class="badge ${r.writable ? 'bg-warning text-dark' : 'bg-secondary-subtle text-secondary'}">${esc(r.access || 'node')}</span></td>
                    </tr>
                `).join('') || '<tr><td colspan="5" class="text-center text-muted py-3">No matching OIDs found.</td></tr>';
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        },

        selectMibOid(oid, syntax) {
            const oidEl = document.getElementById('rwOid');
            if (oidEl) oidEl.value = oid;
            const synEl = document.getElementById('rwValueType');
            if (synEl && syntax) {
                const tok = syntax.split(/[\s({]/)[0];
                const opt = Array.from(synEl.options).find(o => o.value.toLowerCase() === tok.toLowerCase());
                synEl.value = opt ? opt.value : '';
            }
        },

        async runSnmpRead(mode) {
            const deviceId = Number(document.getElementById('rwDeviceId')?.value);
            const oid = (document.getElementById('rwOid')?.value || '').trim();
            if (!deviceId || !oid) return this.notify('Target device and OID are required.', 'warning');
            try {
                const res = await OrbiApi.post(`/api/network/devices/${deviceId}/snmp-read`, { mode, oid });
                document.getElementById('rwConsoleOutput').textContent = JSON.stringify(res, null, 2);
            } catch (e) {
                document.getElementById('rwConsoleOutput').textContent = `ERROR: ${e.message}`;
                this.notify(e.message, 'danger');
            }
        },

        async runSnmpWrite(dryRun) {
            const deviceId = Number(document.getElementById('rwDeviceId')?.value);
            const oid = (document.getElementById('rwOid')?.value || '').trim();
            const value = document.getElementById('rwValue')?.value;
            const valueType = document.getElementById('rwValueType')?.value || '';
            if (!deviceId || !oid || value === '') return this.notify('Device, OID, and Write Value are required.', 'warning');
            if (!dryRun && !confirm(`Execute live SNMP SET on device #${deviceId} (${oid} = ${value})?`)) return;
            try {
                const res = await OrbiApi.post(`/api/network/devices/${deviceId}/snmp-write`, {
                    oid,
                    value,
                    value_type: valueType || null,
                    dry_run: Boolean(dryRun),
                });
                document.getElementById('rwConsoleOutput').textContent = JSON.stringify(res, null, 2);
                this.notify(dryRun ? 'Dry-run validated' : 'SNMP SET applied & verified');
                this.loadWriteAuditLogs();
            } catch (e) {
                document.getElementById('rwConsoleOutput').textContent = `ERROR: ${e.message}`;
                this.notify(e.message, 'danger');
                this.loadWriteAuditLogs();
            }
        },

        async loadWriteAuditLogs() {
            try {
                const res = await OrbiApi.get('/api/network/write-audit-logs?limit=30');
                const items = res.items || [];
                document.getElementById('rwAuditBody').innerHTML = items.map(a => `
                    <tr>
                        <td><code>${esc((a.created_at || '').slice(11, 19))}</code></td>
                        <td>${esc(a.device_name || a.device_ip)}</td>
                        <td>${esc(a.user_name)}</td>
                        <td><code>${esc(a.mib_symbol || a.target_oid || a.operation)}</code></td>
                        <td><code>${esc(a.old_value ?? '-')}</code> &rarr; <code>${esc(a.new_value ?? '-')}</code></td>
                        <td><span class="badge ${a.status === 'success' ? 'bg-success' : (a.status === 'dry_run' ? 'bg-info text-dark' : 'bg-danger')}">${esc(a.status)}</span></td>
                    </tr>
                `).join('') || '<tr><td colspan="6" class="text-center text-muted py-3">No write operations recorded yet.</td></tr>';
            } catch (e) {
                this.notify(e.message, 'danger');
            }
        }
    };

    document.addEventListener('DOMContentLoaded', () => Workbench.init());
    global.OrbiWorkbench = Workbench;
})(typeof window !== 'undefined' ? window : globalThis);
