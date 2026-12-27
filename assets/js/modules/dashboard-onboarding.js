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
        if (typeof auth !== 'undefined' && auth.token && auth.token !== 'null' && auth.token !== 'undefined') {
            h['Authorization'] = `Bearer ${auth.token}`;
        }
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
                    <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 px-3 py-2 rounded-3 mb-2 border" id="orbiSandboxBanner" style="background:var(--noc-warn-soft); border-color:rgba(245,158,11,0.35)!important; font-size:0.76rem;">
                        <div class="d-flex align-items-center gap-2">
                            <i class="bi bi-cone-striped text-warning"></i>
                            <strong>Sandbox Active</strong>
                            <span class="opacity-75 tabnum">${esc(data.sandbox_device_count)} simulated devices</span>
                        </div>
                        <div class="d-flex align-items-center gap-2">
                            <a href="olt-details.html" class="btn btn-outline-primary btn-sm py-0 px-2" style="font-size:0.72rem;">Inspect</a>
                            <button type="button" class="btn btn-outline-danger btn-sm py-0 px-2" id="btnRemoveSandboxLab" style="font-size:0.72rem;">Exit</button>
                        </div>
                    </div>`);
            }

            const shortLabelMap = {
                vault_or_ports: 'Vault',
                first_device: 'Add Device',
                verify_telemetry: 'Verify',
                alerts_mobile: 'Alerts'
            };

            if (!allDone && !dismissed) {
                parts.push(`
                    <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 px-3 py-2 rounded-3 border mb-2" id="orbiOnboardCard" style="background:var(--noc-card); border-color:var(--noc-border)!important; box-shadow:var(--noc-shadow);">
                        <div class="d-flex flex-wrap align-items-center gap-2">
                            <span class="badge rounded-pill tabnum" style="background:var(--noc-violet-soft); color:var(--noc-violet); font-size:0.7rem;">Setup ${esc(data.completed_count)}/${esc(data.total_steps)}</span>
                            <div class="d-flex flex-wrap align-items-center gap-1">
                                ${(data.steps || []).map((st, idx) => `
                                    <button type="button" class="btn btn-sm py-0 px-2 d-inline-flex align-items-center gap-1 rounded-pill ${st.completed ? 'btn-outline-success' : 'btn-outline-secondary'}" data-onboard-step="${esc(st.id)}" style="font-size:0.71rem; height:24px;">
                                        <i class="bi ${st.completed ? 'bi-check-circle-fill' : 'bi-circle'}" style="font-size:0.66rem;"></i>
                                        <span>${esc(shortLabelMap[st.id] || ('Step ' + (idx + 1)))}</span>
                                    </button>
                                `).join('')}
                            </div>
                        </div>
                        <div class="d-flex align-items-center gap-1 flex-wrap">
                            ${!data.has_sandbox ? '<button type="button" class="btn btn-outline-warning btn-sm py-0 px-2" id="btnOnboardSandbox" style="font-size:0.71rem; height:24px;"><i class="bi bi-cone-striped me-1"></i>Sandbox</button>' : ''}
                            <button type="button" class="btn btn-outline-secondary btn-sm py-0 px-2" id="btnOnboardTour" style="font-size:0.71rem; height:24px;"><i class="bi bi-compass me-1"></i>Tour</button>
                            <a href="/portals/docs/index.html" target="_blank" rel="noopener" class="btn btn-outline-secondary btn-sm py-0 px-2 d-inline-flex align-items-center" style="font-size:0.71rem; height:24px;"><i class="bi bi-book me-1"></i>Docs</a>
                            <button type="button" class="btn btn-link btn-sm p-0 px-1 text-muted" id="btnDismissOnboard" title="Dismiss" aria-label="Dismiss setup bar" style="font-size:0.85rem;"><i class="bi bi-x-lg"></i></button>
                        </div>
                    </div>`);
            } else if (!allDone && dismissed) {
                parts.push(`
                    <div class="d-flex justify-content-end">
                        <button type="button" class="btn btn-outline-secondary btn-sm py-0 px-2 rounded-pill" id="btnReopenOnboard" style="font-size:0.7rem;">
                            <i class="bi bi-list-check me-1"></i>Setup ${esc(data.completed_count)}/${esc(data.total_steps)}
                        </button>
                    </div>`);
            }

            mount.innerHTML = parts.join('');

            document.getElementById('btnRemoveSandboxLab')?.addEventListener('click', removeSandboxLab);
            document.getElementById('btnOnboardTour')?.addEventListener('click', () => {
                if (global.OrbiTour) {
                    global.OrbiTour.start();
                } else {
                    const s = document.getElementById('orbiActionsPaletteScript') || document.createElement('script');
                    s.id = 'orbiActionsPaletteScript';
                    s.src = '/assets/js/modules/command-palette.js?v=1.0.2';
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
                        if (typeof global.openOrbiGuidedWizard === 'function') {
                            global.openOrbiGuidedWizard();
                        } else if (global.GuidedDeviceWizard) {
                            global.GuidedDeviceWizard.open();
                        }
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
