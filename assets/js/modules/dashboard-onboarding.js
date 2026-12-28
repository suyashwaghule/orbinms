/**
 * OrbiNMS Dashboard First-Run Onboarding Checklist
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

            const shortLabelMap = {
                vault_or_ports: '1. Save Credentials',
                first_device: '2. Add Device',
                verify_telemetry: '3. Verify Data',
                alerts_mobile: '4. Alerts'
            };
            const stepTitleMap = {
                vault_or_ports: 'Save reusable SNMP/SSH secrets in the Credential Vault (optional)',
                first_device: 'Run the Guided Setup Wizard to add your first OLT, router, or switch',
                verify_telemetry: 'Inspect live telemetry, optical power, or discovered devices',
                alerts_mobile: 'Set up Telegram, WhatsApp, email, or mobile push alerts'
            };

            if (!allDone && !dismissed) {
                parts.push(`
                    <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 px-3 py-2 rounded-3 border mb-2" id="orbiOnboardCard" style="background:var(--noc-card); border-color:var(--noc-border)!important; box-shadow:var(--noc-shadow);">
                        <div class="d-flex flex-wrap align-items-center gap-2">
                            <span class="badge rounded-pill tabnum" style="background:var(--noc-violet-soft); color:var(--noc-violet); font-size:0.7rem;">Setup ${esc(data.completed_count)}/${esc(data.total_steps)}</span>
                            <div class="d-flex flex-wrap align-items-center gap-1">
                                ${(data.steps || []).map((st, idx) => `
                                    <button type="button" class="btn btn-sm py-0 px-2 d-inline-flex align-items-center gap-1 rounded-pill ${st.completed ? 'btn-outline-success' : 'btn-outline-secondary'}" data-onboard-step="${esc(st.id)}" title="${esc(stepTitleMap[st.id] || st.label || '')}" style="font-size:0.71rem; height:24px;">
                                        <i class="bi ${st.completed ? 'bi-check-circle-fill' : 'bi-circle'}" style="font-size:0.66rem;"></i>
                                        <span>${esc(shortLabelMap[st.id] || ('Step ' + (idx + 1)))}</span>
                                    </button>
                                `).join('')}
                            </div>
                        </div>
                        <div class="d-flex align-items-center gap-1 flex-wrap">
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
                        if (typeof global.openOrbiVaultManager === 'function') {
                            global.openOrbiVaultManager();
                        } else if (global.OrbiDocsDrawer) {
                            global.OrbiDocsDrawer.open('ports_firewall');
                        }
                    } else if (stepId === 'first_device') {
                        if (typeof global.openOrbiGuidedWizard === 'function') {
                            global.openOrbiGuidedWizard();
                        } else if (global.GuidedDeviceWizard) {
                            global.GuidedDeviceWizard.open();
                        }
                    } else if (stepId === 'verify_telemetry') {
                        window.location.href = data.has_real_devices ? 'olt-details.html' : 'auto-discovery.html';
                    } else if (stepId === 'alerts_mobile') {
                        window.location.href = 'admin-hub.html?section=notifications';
                    }
                });
            });
        } catch (_) { }
    }

    document.addEventListener('DOMContentLoaded', loadOnboardingBanner);
    window.addEventListener('orbi:guided-device-created', loadOnboardingBanner);
})(window);
