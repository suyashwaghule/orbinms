// Extracted from mobile-app.html for Settings & Ops unified hub (lazy init)
let currentPairingId = null;
        let currentPairingCode = '';
        let currentDownloadUrl = '';
        let currentServerUrl = '';
        let pairExpiresAtMs = 0;
        let countdownTimer = null;
        let pollTimer = null;

        function esc(s) {
            return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
        }

        function getHeaders() {
            const h = { 'Content-Type': 'application/json' };
            if (typeof auth !== 'undefined' && auth.token) {
                h['Authorization'] = `Bearer ${auth.token}`;
            }
            return h;
        }

        function notify(msg, type = 'info') {
            if (typeof Toast !== 'undefined' && Toast[type]) {
                Toast[type](msg);
            } else {
                alert(msg);
            }
        }

        async function copyText(val, label) {
            if (!val) return;
            try {
                await navigator.clipboard.writeText(val);
                notify(label || 'Copied', 'success');
            } catch (_) {
                const ta = document.createElement('textarea');
                ta.value = val;
                document.body.appendChild(ta);
                ta.select();
                document.execCommand('copy');
                ta.remove();
                notify(label || 'Copied', 'success');
            }
        }

        function setPairStatus(state, text) {
            const pill = document.getElementById('pairStatusPill');
            const txt = document.getElementById('pairStatusText');
            if (!pill || !txt) return;
            pill.className = `pair-status-pill is-${state}`;
            txt.textContent = text;
        }

        function stopTimers() {
            if (countdownTimer) { clearInterval(countdownTimer); countdownTimer = null; }
            if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
        }

        function startCountdown() {
            if (countdownTimer) clearInterval(countdownTimer);
            const el = document.getElementById('pairCountdown');
            const tick = () => {
                const left = Math.max(0, Math.floor((pairExpiresAtMs - Date.now()) / 1000));
                const mm = String(Math.floor(left / 60)).padStart(2, '0');
                const ss = String(left % 60).padStart(2, '0');
                if (el) el.textContent = `${mm}:${ss}`;
                if (left <= 0) {
                    stopTimers();
                    setPairStatus('expired', 'Code Expired');
                }
            };
            tick();
            countdownTimer = setInterval(tick, 1000);
        }

        function startStatusPolling() {
            if (pollTimer) clearInterval(pollTimer);
            pollTimer = setInterval(async () => {
                if (!currentPairingId) return;
                try {
                    const res = await fetch(`/api/mobile/pairing/status/${currentPairingId}`, {
                        headers: getHeaders(),
                        credentials: 'same-origin'
                    });
                    if (!res.ok) return;
                    const data = await res.json();
                    if (data.status === 'paired') {
                        stopTimers();
                        const name = (data.device && data.device.device_name) || 'Mobile Device';
                        setPairStatus('paired', `Activated: ${name}`);
                        notify(`Phone activated: ${name}`, 'success');
                        loadPairedDevices();
                    } else if (data.status === 'expired') {
                        stopTimers();
                        setPairStatus('expired', 'Code Expired');
                    }
                } catch (_) { }
            }, 2500);
        }

        async function generatePairingCode() {
            stopTimers();
            setPairStatus('pending', 'Generating...');
            try {
                const res = await fetch('/api/mobile/pairing/create', {
                    method: 'POST',
                    headers: getHeaders(),
                    credentials: 'same-origin'
                });
                const data = await res.json();
                if (!res.ok || !data.success) {
                    setPairStatus('expired', 'Failed');
                    notify(data.error || 'Could not generate activation code', 'error');
                    return;
                }
                currentPairingId = data.pairing_id;
                currentPairingCode = data.code || '';
                currentServerUrl = data.server_url || window.location.origin;
                currentDownloadUrl = data.download_url || `${currentServerUrl}/api/mobile/download`;

                document.getElementById('pairCodeDisplay').textContent = currentPairingCode;
                document.getElementById('pairServerUrl').textContent = currentServerUrl;
                document.getElementById('downloadUrlInput').value = currentDownloadUrl;
                const qrBox = document.getElementById('pairQrBox');
                if (qrBox) {
                    qrBox.innerHTML = data.qr_svg || '<span class="small text-muted">QR unavailable</span>';
                }
                const dlQrBox = document.getElementById('downloadQrBox');
                if (dlQrBox && data.download_qr_svg) {
                    dlQrBox.innerHTML = data.download_qr_svg;
                }
                const dlBtn = document.getElementById('btnDownloadApp');
                dlBtn.href = currentDownloadUrl;
                dlBtn.innerHTML = data.apk_size_mb
                    ? `<i class="bi bi-download me-1"></i>Download APK (${data.apk_size_mb} MB)`
                    : '<i class="bi bi-download me-1"></i>Download APK';
                document.getElementById('appVersionBadge').textContent = `v${data.recommended_version || '1.0.0'}`;

                const adminVer = document.getElementById('adminApkVerInput');
                if (adminVer && !adminVer.value) adminVer.value = data.recommended_version || '1.0.0';

                pairExpiresAtMs = Date.now() + ((data.ttl_seconds || 600) * 1000);
                setPairStatus('pending', 'Waiting for activation');
                startCountdown();
                startStatusPolling();
            } catch (_) {
                setPairStatus('expired', 'Error');
                notify('Network error generating code', 'error');
            }
        }

        async function loadPairedDevices() {
            const tbody = document.getElementById('pairedDevicesTbody');
            if (!tbody) return;
            const allUsers = Boolean(document.getElementById('chkAllUsers')?.checked);
            try {
                const res = await fetch(`/api/mobile/devices/paired?include_revoked=true${allUsers ? '&scope=all' : ''}`, {
                    headers: getHeaders(),
                    credentials: 'same-origin'
                });
                const data = await res.json();
                const list = (data && data.devices) || [];
                if (!list.length) {
                    tbody.innerHTML = '<tr><td colspan="7" class="text-center py-4 text-muted">No mobile devices activated yet.</td></tr>';
                    return;
                }
                tbody.innerHTML = list.map(d => {
                    const badge = d.is_active
                        ? '<span class="badge bg-success-subtle text-success">Active</span>'
                        : '<span class="badge bg-secondary-subtle text-secondary">Revoked</span>';
                    const actionBtn = d.is_active
                        ? `<button type="button" class="btn btn-sm btn-outline-danger" onclick="revokeDevice(${d.id}, '${esc(d.device_name)}')"><i class="bi bi-x-circle me-1"></i>Revoke</button>`
                        : '<span class="text-muted small">-</span>';
                    return `
                        <tr>
                            <td><div class="fw-semibold">${esc(d.device_name)}</div>${d.device_model ? `<div class="small text-muted font-monospace">${esc(d.device_model)}</div>` : ''}</td>
                            <td>${esc(d.user_name || d.user_email || '-')}</td>
                            <td><span class="badge bg-light text-dark border text-uppercase">${esc(d.platform || 'android')}</span></td>
                            <td class="font-monospace small">${esc(d.paired_at || '-')}</td>
                            <td class="font-monospace small">${esc(d.last_active_at || '-')}</td>
                            <td>${badge}</td>
                            <td class="text-end">${actionBtn}</td>
                        </tr>`;
                }).join('');
            } catch (_) {
                tbody.innerHTML = '<tr><td colspan="7" class="text-center py-4 text-danger">Failed to load devices.</td></tr>';
            }
        }

        async function revokeDevice(id, name) {
            if (!confirm(`Revoke "${name}"? It will need a new activation code to sign in again.`)) return;
            try {
                const res = await fetch(`/api/mobile/devices/paired/${id}/revoke`, {
                    method: 'POST',
                    headers: getHeaders(),
                    credentials: 'same-origin'
                });
                const data = await res.json();
                if (res.ok && data.success) {
                    notify(`Revoked ${name}`, 'success');
                    loadPairedDevices();
                } else {
                    notify(data.error || 'Failed to revoke device', 'error');
                }
            } catch (_) {
                notify('Network error revoking device', 'error');
            }
        }

        function toggleDownloadQr() {
            document.getElementById('downloadQrWrap')?.classList.toggle('d-none');
        }

        function sharePairingCode() {
            const msg = `OrbiNMS Mobile Activation\nServer: ${currentServerUrl}\nCode: ${currentPairingCode}\n(Valid for 10 min, single-use)`;
            if (navigator.share) {
                navigator.share({ title: 'OrbiNMS Activation Code', text: msg }).catch(() => copyText(msg, 'Activation details copied'));
            } else {
                copyText(msg, 'Activation details copied');
            }
        }

        function shareVia(channel) {
            const url = currentDownloadUrl || window.location.href;
            const text = `Download OrbiNMS Mobile APK: ${url}`;
            if (channel === 'native') {
                if (navigator.share) {
                    navigator.share({ title: 'OrbiNMS Mobile App', text: 'Install OrbiNMS Mobile App', url }).catch(() => copyText(url, 'Download link copied'));
                } else {
                    copyText(text, 'Download link copied');
                }
            } else if (channel === 'whatsapp') {
                window.open(`https://wa.me/?text=${encodeURIComponent(text)}`, '_blank', 'noopener');
            } else if (channel === 'telegram') {
                window.open(`https://t.me/share/url?url=${encodeURIComponent(url)}&text=${encodeURIComponent('OrbiNMS Mobile App')}`, '_blank', 'noopener');
            } else if (channel === 'email') {
                window.location.href = `mailto:?subject=${encodeURIComponent('OrbiNMS Mobile App')}&body=${encodeURIComponent(text)}`;
            }
        }

        async function saveApkConfig() {
            const dl = (document.getElementById('adminApkUrlInput')?.value || '').trim();
            const ver = (document.getElementById('adminApkVerInput')?.value || '').trim() || '1.0.0';
            try {
                const res = await fetch('/api/mobile/app-info', {
                    method: 'POST',
                    headers: getHeaders(),
                    credentials: 'same-origin',
                    body: JSON.stringify({ download_url: dl, recommended_version: ver })
                });
                const data = await res.json();
                if (res.ok && data.success) {
                    currentDownloadUrl = data.download_url;
                    document.getElementById('downloadUrlInput').value = currentDownloadUrl;
                    document.getElementById('btnDownloadApp').href = currentDownloadUrl;
                    document.getElementById('appVersionBadge').textContent = `v${data.recommended_version}`;
                    notify('App download settings updated', 'success');
                } else {
                    notify(data.error || 'Failed to update settings', 'error');
                }
            } catch (_) {
                notify('Network error saving settings', 'error');
            }
        }

        window.OrbiMobileAppHub = {
            _started: false,
            loadPairedDevices,
            generatePairingCode,
            init() {
                if (this._started) return;
                this._started = true;
                
            try {
                const user = (typeof auth !== 'undefined' && auth.getCurrentUser) ? auth.getCurrentUser() : null;
                if (user) {
                    const role = String(user.role || '').toLowerCase();
                    if (role === 'admin' || role === 'superadmin' || role === 'superuser') {
                        document.getElementById('adminApkConfigWrap')?.classList.remove('d-none');
                        const sw = document.getElementById('adminScopeWrap');
                        if (sw) sw.style.display = 'inline-flex';
                    }
                }
            } catch (_) { }
            generatePairingCode();
            loadPairedDevices();
        
                window.addEventListener('beforeunload', stopTimers);
            }
        };
