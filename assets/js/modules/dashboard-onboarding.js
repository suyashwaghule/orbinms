/**
 * OrbiNMS Dashboard First-Run Onboarding Checklist & Practice Sandbox Banner (Phases 1 & 9)
 */
(function (global) {
    'use strict';

    const DISMISS_KEY = 'orbi_onboarding_dismissed_v1';

    function esc(v) {
        return String(v == null ? '' : v)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
    }

    function authHeaders(extra) {
        const h = Object.assign({}, extra || {});
        if (typeof auth !== 'undefined' && auth.token) h['Authorization'] = `Bearer ${auth.token}`;
        return h;
    }

    async function launchSandboxLab(btn) {
        const origHtml = btn ? btn.innerHTML : '';
        if (btn) {
            btn.disabled = true;
            btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Launching...';
        }
        try {
            const res = await fetch('/api/network/sandbox-lab', {
                method: 'POST',
                credentials: 'include',
                headers: authHeaders({ 'Content-Type': 'application/json' })
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.error || `Failed to launch Practice Sandbox (${res.status})`);
            if (global.Toast && global.Toast.success) {
                global.Toast.success(data.message || 'Practice Sandbox Lab launched!');
            }
            window.dispatchEvent(new CustomEvent('orbi:sandbox-updated', { detail: data }));
            window.location.reload();
        } catch (err) {
            if (global.Toast && global.Toast.error) global.Toast.error(err.message);
            else alert(err.message);
            if (btn) {
                btn.disabled = false;
                btn.innerHTML = origHtml;
            }
        }
    }

    async function removeSandboxLab() {
        try {
            const res = await fetch('/api/network/sandbox-lab', {
                method: 'DELETE',
                credentials: 'include',
                headers: authHeaders()
            });
            if (res.ok) {
                window.location.reload();
            }
        } catch (_) { }
    }

    async function loadOnboardingBanner() {
        const mount = document.getElementById('orbiOnboardingMount');
        if (!mount) return;

        try {
            const res = await fetch('/api/network/onboarding-status', {
                credentials: 'include',
                headers: authHeaders()
            });
            if (!res.ok) return;
            const data = await res.json();
            if (!data || !data.success) return;

            const dismissed = localStorage.getItem(DISMISS_KEY) === '1';
            const allDone = data.completed_count >= data.total_steps && data.has_real_devices;
            const parts = [];

            if (data.has_sandbox) {
                parts.push(`
                    <div class="orbi-sandbox-banner d-flex flex-wrap align-items-center justify-content-between gap-2" id="orbiSandboxBanner">
                        <div class="d-flex align-items-center gap-2 small">
                            <i class="bi bi-cone-striped text-warning fs-5"></i>
                            <div>
                                <strong>Practice Sandbox Lab Active</strong>
                                <span class="text-muted ms-1">Simulated V1600G0 OLT &amp; MikroTik CCR loaded safely (${esc(data.sandbox_device_count)} practice devices &mdash; zero live network traffic).</span>
                            </div>
                        </div>
                        <div class="d-flex gap-2">
                            <a href="olt-details.html" class="btn btn-outline-primary btn-sm">Inspect Sandbox OLT</a>
                            <button type="button" class="btn btn-outline-danger btn-sm" id="btnRemoveSandboxLab">Exit Practice Lab</button>
                        </div>
                    </div>`);
            }

            if (!allDone && !dismissed) {
                parts.push(`
                    <div class="orbi-onboard-card" id="orbiOnboardCard">
                        <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mb-3">
                            <div>
                                <div class="d-flex align-items-center gap-2">
                                    <h6 class="fw-bold mb-0">Getting Started with OrbiNMS</h6>
                                    <span class="badge bg-primary-subtle text-primary">${esc(data.completed_count)} / ${esc(data.total_steps)} Complete (${esc(data.progress_pct)}%)</span>
                                </div>
                                <div class="small text-muted">Follow this guided checklist to connect your first device cleanly or practice inside the Sandbox Lab.</div>
                            </div>
                            <div class="d-flex flex-wrap gap-2">
                                <button type="button" class="btn btn-outline-secondary btn-sm" id="btnOnboardTour"><i class="bi bi-compass me-1"></i>60s Tour</button>
                                <a href="/portals/docs/index.html" target="_blank" rel="noopener" class="btn btn-outline-secondary btn-sm"><i class="bi bi-book me-1"></i>Read Docs</a>
                                ${!data.has_sandbox ? '<button type="button" class="btn btn-outline-warning btn-sm" id="btnOnboardSandbox"><i class="bi bi-cone-striped me-1"></i>Try Practice Sandbox</button>' : ''}
                                <button type="button" class="btn btn-link btn-sm text-muted" id="btnDismissOnboard">Dismiss</button>
                            </div>
                        </div>
                        <div class="row g-2">
                            ${(data.steps || []).map((st, idx) => `
                                <div class="col-md-6 col-xl-3">
                                    <div class="orbi-onboard-step ${st.completed ? 'is-done' : ''}">
                                        <div class="d-flex justify-content-between align-items-center">
                                            <span class="badge ${st.completed ? 'bg-success' : 'bg-secondary-subtle text-secondary'}">${st.completed ? 'Done' : 'Step ' + (idx + 1)}</span>
                                        </div>
                                        <div class="fw-semibold small">${esc(st.title)}</div>
                                        <div class="text-muted flex-grow-1" style="font-size:0.75rem;">${esc(st.description)}</div>
                                        <button type="button" class="btn btn-sm ${st.completed ? 'btn-outline-success' : 'btn-primary'} mt-1" data-onboard-step="${esc(st.id)}">${esc(st.action_label)}</button>
                                    </div>
                                </div>
                            `).join('')}
                        </div>
                    </div>`);
            } else if (!allDone && dismissed) {
                parts.push(`
                    <div class="d-flex justify-content-end mb-2">
                        <button type="button" class="btn btn-outline-primary btn-sm" id="btnReopenOnboard">
                            <i class="bi bi-list-check me-1"></i>Show Setup Checklist (${esc(data.completed_count)}/${esc(data.total_steps)})
                        </button>
                    </div>`);
            }

            mount.innerHTML = parts.join('');

            document.getElementById('btnRemoveSandboxLab')?.addEventListener('click', removeSandboxLab);
            document.getElementById('btnOnboardTour')?.addEventListener('click', () => {
                if (global.OrbiTour) {
                    global.OrbiTour.start();
                } else {
                    const s = document.getElementById('orbiCmdPaletteScript') || document.createElement('script');
                    s.id = 'orbiCmdPaletteScript';
                    s.src = '/assets/js/modules/command-palette.js?v=1.0.1';
                    s.addEventListener('load', () => global.OrbiTour && global.OrbiTour.start(), { once: true });
                    if (!s.parentNode) document.head.appendChild(s);
                }
            });
            document.getElementById('btnOnboardSandbox')?.addEventListener('click', function () { launchSandboxLab(this); });
            document.getElementById('btnDismissOnboard')?.addEventListener('click', () => {
                localStorage.setItem(DISMISS_KEY, '1');
                loadOnboardingBanner();
            });
            document.getElementById('btnReopenOnboard')?.addEventListener('click', () => {
                localStorage.removeItem(DISMISS_KEY);
                loadOnboardingBanner();
            });

            mount.querySelectorAll('[data-onboard-step]').forEach(btn => {
                btn.addEventListener('click', () => {
                    const stepId = btn.getAttribute('data-onboard-step');
                    if (stepId === 'vault_or_ports') {
                        global.OrbiDocsDrawer && global.OrbiDocsDrawer.open('ports_firewall');
                    } else if (stepId === 'first_device') {
                        global.GuidedDeviceWizard && global.GuidedDeviceWizard.open();
                    } else if (stepId === 'verify_telemetry') {
                        if (!data.has_sandbox) launchSandboxLab(btn);
                        else window.location.href = 'olt-details.html';
                    } else if (stepId === 'alerts_mobile') {
                        window.location.href = 'admin-hub.html?section=notifications';
                    }
                });
            });
        } catch (_) { }
    }

    document.addEventListener('DOMContentLoaded', loadOnboardingBanner);
    window.addEventListener('orbi:guided-device-created', loadOnboardingBanner);
    window.addEventListener('orbi:sandbox-updated', loadOnboardingBanner);
})(window);
