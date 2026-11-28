/**
 * notification_share.js - Universal Operator Notification & WhatsApp Share Component
 * Joitex Fiber IVM - Phase 2 Implementation
 * 
 * Strict Golden Rules Compliance:
 * - Rule 1: Zero Emojis Policy (Standard Bootstrap Icons only).
 * - Rule 8: Uniform IST Timezone.
 * - Rule 9: Immutable Delivery Audit Ledger (all shares logged to NotificationLog).
 * - Rule 11: POP Location & Reseller Outward Scope.
 */

(function (window, document) {
    'use strict';

    let currentConfig = null;
    let currentRule = null;
    let activeChannel = 'WHATSAPP_DIRECT';

    const MODAL_ID = 'universalShareNotificationModal';

    function ensureModalInDom() {
        if (document.getElementById(MODAL_ID)) return;

        const modalHtml = `
        <div class="modal fade" id="${MODAL_ID}" tabindex="-1" aria-labelledby="${MODAL_ID}Label" aria-hidden="true">
            <div class="modal-dialog modal-dialog-centered modal-lg">
                <div class="modal-content border-0 shadow-lg">
                    <!-- Modal Header -->
                    <div class="modal-header bg-light py-2.5 px-3 border-bottom d-flex align-items-center justify-content-between">
                        <div class="d-flex align-items-center gap-2">
                            <div class="p-1.5 px-2 rounded-2 bg-success bg-opacity-10 text-success fs-5">
                                <i class="bi bi-whatsapp"></i>
                            </div>
                            <div>
                                <h6 class="modal-title fw-bold text-dark mb-0 fs-6" id="${MODAL_ID}Label">Share Notification</h6>
                                <small class="text-muted" id="shareModalSubtitle">Dispatch operational notification</small>
                            </div>
                        </div>
                        <div class="d-flex align-items-center gap-2">
                            <span class="badge bg-secondary-subtle text-secondary border font-monospace fs-8" id="shareModalEventBadge">-</span>
                            <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
                        </div>
                    </div>

                    <!-- Modal Body -->
                    <div class="modal-body p-3 p-md-4">
                        <!-- Channel Selector Pills -->
                        <div class="d-flex align-items-center justify-content-between flex-wrap gap-2 mb-3 pb-2 border-bottom">
                            <div>
                                <label class="form-label small fw-bold text-muted text-uppercase mb-1" id="shareChannelLabel" style="font-size: 0.68rem; letter-spacing: 0.04em;">Dispatch Channel</label>
                                <div class="btn-group btn-group-sm" role="group" id="shareChannelBtnGroup">
                                    <button type="button" class="btn btn-outline-success active fw-semibold" data-channel="WHATSAPP_DIRECT" onclick="window.NotificationShare.setChannel('WHATSAPP_DIRECT')">
                                        <i class="bi bi-whatsapp me-1"></i>Direct WhatsApp
                                    </button>
                                    <button type="button" class="btn btn-outline-success fw-semibold" data-channel="WHATSAPP_GROUP" onclick="window.NotificationShare.setChannel('WHATSAPP_GROUP')">
                                        <i class="bi bi-people me-1"></i>Operational Group
                                    </button>
                                    <button type="button" class="btn btn-outline-primary fw-semibold" data-channel="EMAIL" onclick="window.NotificationShare.setChannel('EMAIL')">
                                        <i class="bi bi-envelope me-1"></i>Email
                                    </button>
                                </div>
                                <div id="shareQuotationNotice" class="d-none">
                                    <span class="badge bg-danger-subtle text-danger border border-danger-subtle font-monospace py-1.5 px-2.5 fs-8">
                                        <i class="bi bi-envelope-at-fill me-1"></i>Direct SMTP Email Only (All other channels disabled)
                                    </span>
                                </div>
                            </div>
                            <div class="text-end">
                                <small class="text-muted d-block" style="font-size: 0.70rem;">Dispatch Policy</small>
                                <span class="badge bg-info-subtle text-info border border-info-subtle font-monospace fs-8" id="shareModalPolicyBadge">MANUAL SHARE</span>
                            </div>
                        </div>

                        <!-- Recipient Target Row -->
                        <div class="row g-2 mb-3">
                            <div class="col-md-7">
                                <label class="form-label small fw-bold text-dark mb-1" id="shareRecipientLabel">
                                    <i class="bi bi-telephone me-1 text-success"></i>Recipient Mobile Number
                                </label>
                                <div class="input-group input-group-sm">
                                    <span class="input-group-text bg-light font-monospace text-muted" id="shareRecipientPrefix">+91</span>
                                    <input type="text" class="form-control font-monospace" id="shareModalRecipient" placeholder="e.g. 9822114455" oninput="window.NotificationShare.onRecipientChange()">
                                </div>
                                <small class="text-muted" style="font-size: 0.70rem;" id="shareRecipientHelper">Enter 10-digit mobile number or standard phone format.</small>
                            </div>
                            <div class="col-md-5">
                                <label class="form-label small fw-bold text-dark mb-1">
                                    <i class="bi bi-hash me-1 text-secondary"></i>Reference ID
                                </label>
                                <input type="text" class="form-control form-control-sm font-monospace bg-light" id="shareModalRefId" readonly>
                                <small class="text-muted" style="font-size: 0.70rem;">Authoritative document or transaction ID.</small>
                            </div>
                        </div>

                        <!-- Subject Row (Visible for Email or Header) -->
                        <div class="mb-2 d-none" id="shareSubjectContainer">
                            <label class="form-label small fw-bold text-dark mb-1">Email Subject Line</label>
                            <input type="text" class="form-control form-control-sm" id="shareModalSubject" placeholder="Email Subject">
                        </div>

                        <!-- Message Content Preview -->
                        <div class="mb-2">
                            <div class="d-flex align-items-center justify-content-between mb-1">
                                <label class="form-label small fw-bold text-dark mb-0" id="shareMessagePreviewLabel">
                                    <i class="bi bi-chat-text me-1 text-primary"></i>Message Preview & Content
                                </label>
                                <button type="button" class="btn btn-sm btn-link p-0 text-decoration-none text-secondary fs-8" onclick="window.NotificationShare.copyToClipboard()" title="Copy message content">
                                    <i class="bi bi-clipboard me-1"></i>Copy Text
                                </button>
                            </div>
                            <textarea class="form-control font-monospace" id="shareModalBody" rows="7" style="font-size: 0.82rem; line-height: 1.45;"></textarea>
                            <div class="d-flex align-items-center justify-content-between mt-1 text-muted" style="font-size: 0.70rem;">
                                <span><i class="bi bi-info-circle me-1"></i>Operator review mode: You can edit or append notes before dispatch.</span>
                                <span class="font-monospace" id="shareCharCount">0 chars</span>
                            </div>
                        </div>

                        <!-- Quiet Hours Banner (if applicable) -->
                        <div class="alert alert-warning py-1.5 px-3 mb-0 d-none" id="shareQuietHoursAlert" style="font-size: 0.76rem;">
                            <i class="bi bi-moon-stars me-1 text-warning"></i>
                            <strong>Quiet Hours Active (IST):</strong> Non-critical automated dispatches are currently paused. Manual shares bypass quiet hours.
                        </div>
                    </div>

                    <!-- Modal Footer -->
                    <div class="modal-footer bg-light py-2 px-3 border-top d-flex align-items-center justify-content-between">
                        <div class="text-muted small" style="font-size: 0.75rem;" id="shareModalFooterNote">
                            <i class="bi bi-shield-check me-1 text-success"></i>Formatted WhatsApp & Minimal HTML Email • IST Timezone • Audit Logged
                        </div>
                        <div class="d-flex align-items-center gap-2">
                            <button type="button" class="btn btn-sm btn-outline-secondary" data-bs-dismiss="modal">Cancel</button>
                            <button type="button" class="btn btn-sm btn-outline-dark d-none" id="btnShareDownloadPdf" onclick="window.NotificationShare.downloadQuotationPdf()">
                                <i class="bi bi-download me-1"></i>Download PDF
                            </button>
                            <button type="button" class="btn btn-sm btn-outline-primary d-none" id="btnShareEmailClient" onclick="window.NotificationShare.openEmailClient()">
                                <i class="bi bi-envelope-open me-1"></i>Open Email App
                            </button>
                            <button type="button" class="btn btn-sm btn-outline-primary" id="btnShareGatewayApi" onclick="window.NotificationShare.dispatchApi()">
                                <i class="bi bi-send me-1"></i>Send via Gateway
                            </button>
                            <button type="button" class="btn btn-sm btn-success fw-bold px-3 shadow-sm" id="btnShareWhatsAppWeb" onclick="window.NotificationShare.openWhatsAppWeb()">
                                <i class="bi bi-whatsapp me-1"></i>Open WhatsApp Web
                            </button>
                        </div>
                    </div>
                </div>
            </div>
        </div>
        `;

        document.body.insertAdjacentHTML('beforeend', modalHtml);

        const bodyEl = document.getElementById('shareModalBody');
        if (bodyEl) {
            bodyEl.addEventListener('input', () => {
                if (currentConfig) currentConfig._userEdited = true;
                const countEl = document.getElementById('shareCharCount');
                if (countEl) countEl.textContent = `${bodyEl.value.length} chars`;
            });
        }
    }

    async function openShareModal(options) {
        ensureModalInDom();

        currentConfig = Object.assign({
            event_key: '',
            reference_id: '',
            recipient_phone: '',
            recipient_email: '',
            context: {},
            default_channel: 'WHATSAPP_DIRECT',
            onSuccess: null,
            _userEdited: false
        }, options);

        const isQuotation = currentConfig?.event_key === 'SALES_QUOTE_SHARE' ||
            currentConfig?.event_key === 'SALES_QUOTE_SENT' ||
            currentConfig?.event_key === 'SALES_QUOTATION_SHARE' ||
            (currentConfig?.reference_id && (String(currentConfig.reference_id).startsWith('JTPL') || String(currentConfig.reference_id).startsWith('QUO') || String(currentConfig.reference_id).startsWith('QT')));

        if (isQuotation) {
            currentConfig.default_channel = 'EMAIL';
            activeChannel = 'EMAIL';
        } else {
            activeChannel = currentConfig.default_channel || 'WHATSAPP_DIRECT';
        }

        // Pre-populate fields
        document.getElementById('shareModalRefId').value = currentConfig.reference_id || '-';
        document.getElementById('shareModalEventBadge').textContent = currentConfig.event_key || 'CUSTOM';

        const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : localStorage.getItem('token');
        const headers = { 'Content-Type': 'application/json' };
        if (token) headers['Authorization'] = `Bearer ${token}`;

        // Fetch pre-rendered preview from backend API
        try {
            document.getElementById('shareModalBody').value = 'Rendering notification preview...';
            const res = await fetch('/api/admin/notifications/render-preview', {
                method: 'POST',
                headers: headers,
                body: JSON.stringify({
                    event_key: currentConfig.event_key,
                    context: currentConfig.context,
                    recipient_phone: currentConfig.recipient_phone,
                    recipient_email: currentConfig.recipient_email
                })
            });

            const data = await res.json();
            if (res.ok && data.success) {
                currentRule = data.rule || {};
                currentConfig.whatsapp_body = data.whatsapp_body || data.rendered_body || '';
                currentConfig.email_body = data.email_body || data.rendered_body || '';
                currentConfig.rendered_body = data.rendered_body || '';
                if (isQuotation) {
                    currentConfig.email_subject = data.email_subject || (currentConfig.reference_id ? `Official Quotation - Joitex Telecom Pvt Ltd (${currentConfig.reference_id})` : 'Official Quotation - Joitex Telecom Pvt Ltd');
                } else if (currentConfig.event_key === 'CC_ROSTER_DISPATCH' || currentConfig.event_key === 'ROSTER_DISPATCH') {
                    currentConfig.email_subject = data.email_subject || (currentConfig.reference_id ? `Weekly Operational Duty Roster - Joitex Fiber IVM (${currentConfig.reference_id})` : 'Weekly Operational Duty Roster - Joitex Fiber IVM');
                } else {
                    currentConfig.email_subject = data.email_subject || data.rendered_subject;
                }

                document.getElementById('shareModalSubtitle').textContent = data.rule?.event_name || 'Notification Preview';
                document.getElementById('shareModalSubject').value = (activeChannel === 'EMAIL' && currentConfig.email_subject) ? currentConfig.email_subject : (data.rendered_subject || '');
                
                const bodyToDisplay = activeChannel === 'EMAIL' ? currentConfig.email_body : currentConfig.whatsapp_body;
                document.getElementById('shareModalBody').value = bodyToDisplay || data.rendered_body || '';

                const mode = data.rule?.dispatch_mode || 'MANUAL';
                const policyBadge = document.getElementById('shareModalPolicyBadge');
                if (policyBadge) {
                    policyBadge.textContent = mode;
                    policyBadge.className = `badge font-monospace fs-8 ${mode === 'AUTOMATED' ? 'bg-success-subtle text-success border border-success-subtle' : 'bg-info-subtle text-info border border-info-subtle'}`;
                }

                // If phone returned or provided
                const phone = data.recipient || currentConfig.recipient_phone || '';
                document.getElementById('shareModalRecipient').value = isQuotation ? (currentConfig.recipient_email || '') : phone;
                if (data.whatsapp_provider) {
                    currentConfig.whatsapp_provider = data.whatsapp_provider;
                }

                // Quiet hours check
                const quietAlert = document.getElementById('shareQuietHoursAlert');
                if (quietAlert && data.rule?.quiet_hours_enabled) {
                    quietAlert.classList.remove('d-none');
                } else if (quietAlert) {
                    quietAlert.classList.add('d-none');
                }
            } else {
                document.getElementById('shareModalBody').value = data.error || 'Failed to render preview template.';
            }
        } catch (err) {
            console.error('Error rendering notification preview:', err);
            document.getElementById('shareModalBody').value = 'Error communicating with notification service.';
        }

        setChannel(activeChannel);

        const countEl = document.getElementById('shareCharCount');
        const bodyEl = document.getElementById('shareModalBody');
        if (countEl && bodyEl) countEl.textContent = `${bodyEl.value.length} chars`;

        const modalEl = document.getElementById(MODAL_ID);
        const modalInstance = bootstrap.Modal.getOrCreateInstance(modalEl);
        modalInstance.show();
    }

    function setChannel(channel) {
        const isQuotation = currentConfig?.event_key === 'SALES_QUOTE_SHARE' ||
            currentConfig?.event_key === 'SALES_QUOTE_SENT' ||
            currentConfig?.event_key === 'SALES_QUOTATION_SHARE' ||
            (currentConfig?.reference_id && (String(currentConfig.reference_id).startsWith('JTPL') || String(currentConfig.reference_id).startsWith('QUO') || String(currentConfig.reference_id).startsWith('QT')));

        if (isQuotation) {
            channel = 'EMAIL';
        }

        activeChannel = channel;

        const btnGroup = document.getElementById('shareChannelBtnGroup');
        const quoteNotice = document.getElementById('shareQuotationNotice');
        const channelLabel = document.getElementById('shareChannelLabel');
        const btnDownloadPdf = document.getElementById('btnShareDownloadPdf');
        const footerNote = document.getElementById('shareModalFooterNote');

        if (isQuotation) {
            if (btnGroup) btnGroup.classList.add('d-none');
            if (quoteNotice) quoteNotice.classList.remove('d-none');
            if (channelLabel) channelLabel.textContent = 'Official Quotation Channel';
            if (btnDownloadPdf) btnDownloadPdf.classList.remove('d-none');
            if (footerNote) footerNote.innerHTML = '<i class="bi bi-shield-check me-1 text-success"></i>Official Joitex Direct Email • PDF Attached • IST Timezone • Audit Logged';
        } else {
            if (btnGroup) {
                btnGroup.classList.remove('d-none');
                btnGroup.querySelectorAll('button').forEach(btn => {
                    const match = btn.getAttribute('data-channel') === channel;
                    btn.classList.toggle('active', match);
                });
            }
            if (quoteNotice) quoteNotice.classList.add('d-none');
            if (channelLabel) channelLabel.textContent = 'Dispatch Channel';
            if (btnDownloadPdf) btnDownloadPdf.classList.add('d-none');
            if (footerNote) footerNote.innerHTML = '<i class="bi bi-shield-check me-1 text-success"></i>Formatted WhatsApp & Minimal HTML Email • IST Timezone • Audit Logged';
        }

        const recipientInput = document.getElementById('shareModalRecipient');
        const labelEl = document.getElementById('shareRecipientLabel');
        const prefixEl = document.getElementById('shareRecipientPrefix');
        const helperEl = document.getElementById('shareRecipientHelper');
        const subjContainer = document.getElementById('shareSubjectContainer');
        const btnWeb = document.getElementById('btnShareWhatsAppWeb');
        const btnApi = document.getElementById('btnShareGatewayApi');
        const btnEmailClient = document.getElementById('btnShareEmailClient');
        const previewLabel = document.getElementById('shareMessagePreviewLabel');
        const isWaManual = !currentConfig?.whatsapp_provider || currentConfig?.whatsapp_provider === 'WA_WEB_MANUAL';

        if (channel === 'EMAIL' || isQuotation) {
            const isRoster = currentConfig?.event_key === 'CC_ROSTER_DISPATCH' || currentConfig?.event_key === 'ROSTER_DISPATCH' || (currentConfig?.reference_id && String(currentConfig.reference_id).includes('ROSTER'));
            if (labelEl) labelEl.innerHTML = '<i class="bi bi-envelope me-1 text-primary"></i>Recipient Email Address';
            if (prefixEl) prefixEl.textContent = '@';
            if (helperEl) {
                if (isQuotation) {
                    helperEl.innerHTML = '<span class="text-danger fw-semibold"><i class="bi bi-file-earmark-pdf-fill me-1"></i>Official ReportLab Quotation PDF will be automatically generated and attached.</span>';
                } else if (isRoster) {
                    helperEl.innerHTML = '<span class="text-danger fw-semibold"><i class="bi bi-file-earmark-pdf-fill me-1"></i>Official ReportLab Weekly Roster PDF will be automatically generated and attached.</span>';
                } else {
                    helperEl.textContent = 'Enter valid corporate or recipient email address.';
                }
            }
            if (subjContainer) subjContainer.classList.remove('d-none');
            const subjInput = document.getElementById('shareModalSubject');
            if (subjInput) {
                if (isQuotation) {
                    subjInput.value = currentConfig?.email_subject || (currentConfig?.reference_id ? `Official Quotation - Joitex Telecom Pvt Ltd (${currentConfig.reference_id})` : 'Official Quotation - Joitex Telecom Pvt Ltd');
                } else if (isRoster) {
                    subjInput.value = currentConfig?.email_subject || (currentConfig?.reference_id ? `Weekly Operational Duty Roster - Joitex Fiber IVM (${currentConfig.reference_id})` : 'Weekly Operational Duty Roster - Joitex Fiber IVM');
                } else if (currentConfig?.rendered_subject) {
                    subjInput.value = currentConfig.rendered_subject;
                }
            }
            if (recipientInput) {
                recipientInput.value = currentConfig?.recipient_email || '';
                recipientInput.placeholder = 'customer@example.com';
            }
            if (previewLabel) previewLabel.innerHTML = '<i class="bi bi-envelope me-1 text-primary"></i>Email Message Content (Executive Formatted)';
            if (currentConfig?.email_body && !currentConfig._userEdited) {
                document.getElementById('shareModalBody').value = currentConfig.email_body;
            }
            if (btnWeb) btnWeb.classList.add('d-none');
            if (btnEmailClient) {
                if (isQuotation) {
                    btnEmailClient.classList.add('d-none');
                } else {
                    btnEmailClient.classList.remove('d-none');
                }
            }
            if (btnApi) {
                btnApi.classList.remove('d-none');
                if (isQuotation) {
                    btnApi.className = 'btn btn-sm btn-danger px-3 shadow-sm';
                    btnApi.innerHTML = '<i class="bi bi-send-fill me-1"></i>Send Quotation via Email (SMTP)';
                } else {
                    btnApi.className = 'btn btn-sm btn-outline-primary';
                    btnApi.innerHTML = '<i class="bi bi-envelope-paper me-1"></i>Send Email via SMTP';
                }
            }
        } else if (channel === 'WHATSAPP_GROUP') {
            if (btnEmailClient) btnEmailClient.classList.add('d-none');
            if (labelEl) labelEl.innerHTML = '<i class="bi bi-people me-1 text-success"></i>Operational Team WhatsApp Group';
            if (prefixEl) prefixEl.textContent = 'JID';
            if (helperEl) helperEl.textContent = 'WhatsApp Web click-to-chat link will open in browser with formatted text ready to paste.';
            if (subjContainer) subjContainer.classList.add('d-none');
            if (previewLabel) previewLabel.innerHTML = '<i class="bi bi-whatsapp me-1 text-success"></i>WhatsApp Message Preview (Formatted Text)';
            if (currentConfig?.whatsapp_body && !currentConfig._userEdited) {
                document.getElementById('shareModalBody').value = currentConfig.whatsapp_body;
            }
            if (btnWeb) btnWeb.classList.remove('d-none');
            if (btnApi) {
                if (isWaManual) {
                    btnApi.classList.add('d-none');
                } else {
                    btnApi.classList.remove('d-none');
                    btnApi.className = 'btn btn-sm btn-outline-primary';
                    btnApi.innerHTML = '<i class="bi bi-send me-1"></i>Send via Meta API';
                }
            }
        } else {
            // WHATSAPP_DIRECT
            if (btnEmailClient) btnEmailClient.classList.add('d-none');
            if (labelEl) labelEl.innerHTML = '<i class="bi bi-telephone me-1 text-success"></i>Recipient Mobile Number';
            if (prefixEl) prefixEl.textContent = '+91';
            if (helperEl) helperEl.textContent = isWaManual ? 'Opens directly via wa.me click-to-chat. Zero Meta API keys required.' : 'Enter 10-digit mobile number or standard phone format.';
            if (subjContainer) subjContainer.classList.add('d-none');
            if (recipientInput) {
                recipientInput.value = currentConfig?.recipient_phone || '';
                recipientInput.placeholder = 'e.g. 9822114455';
            }
            if (previewLabel) previewLabel.innerHTML = '<i class="bi bi-whatsapp me-1 text-success"></i>WhatsApp Message Preview (Formatted Text)';
            if (currentConfig?.whatsapp_body && !currentConfig._userEdited) {
                document.getElementById('shareModalBody').value = currentConfig.whatsapp_body;
            }
            if (btnWeb) btnWeb.classList.remove('d-none');
            if (btnApi) {
                if (isWaManual) {
                    btnApi.classList.add('d-none');
                } else {
                    btnApi.classList.remove('d-none');
                    btnApi.className = 'btn btn-sm btn-outline-primary';
                    btnApi.innerHTML = '<i class="bi bi-send me-1"></i>Send via Meta API';
                }
            }
        }

        const bodyEl = document.getElementById('shareModalBody');
        const countEl = document.getElementById('shareCharCount');
        if (bodyEl && countEl) countEl.textContent = `${bodyEl.value.length} chars`;
    }

    function onRecipientChange() {
        // Can dynamically update state if needed
    }

    function cleanPhone(raw) {
        if (!raw) return '';
        const digits = String(raw).replace(/\D/g, '');
        if (digits.length === 10) return '91' + digits;
        if (digits.length === 11 && digits.startsWith('0')) return '91' + digits.slice(1);
        if (digits.length === 12 && digits.startsWith('91')) return digits;
        return digits;
    }

    async function openWhatsAppWeb() {
        const bodyText = (document.getElementById('shareModalBody').value || '').trim();
        const rawRecipient = (document.getElementById('shareModalRecipient').value || '').trim();
        const cleanRecipient = cleanPhone(rawRecipient);

        if (!bodyText) {
            if (typeof Toast !== 'undefined') Toast.error('Message body cannot be empty.');
            return;
        }

        // Construct standard WhatsApp Web link
        const encodedText = encodeURIComponent(bodyText);
        let waUrl = '';
        if (cleanRecipient) {
            waUrl = `https://wa.me/${cleanRecipient}?text=${encodedText}`;
        } else {
            waUrl = `https://api.whatsapp.com/send?text=${encodedText}`;
        }

        // Open in new tab
        window.open(waUrl, '_blank');

        // Record delivery audit entry asynchronously in NotificationLog (Rule 9)
        const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : localStorage.getItem('token');
        const headers = { 'Content-Type': 'application/json' };
        if (token) headers['Authorization'] = `Bearer ${token}`;

        try {
            await fetch('/api/admin/notifications/manual-dispatch', {
                method: 'POST',
                headers: headers,
                body: JSON.stringify({
                    event_key: currentConfig?.event_key || 'MANUAL_SHARE',
                    channel: activeChannel,
                    dispatch_type: 'MANUAL_WEB',
                    recipient: cleanRecipient || rawRecipient || 'WhatsApp Web',
                    subject: document.getElementById('shareModalSubject').value || 'Notification Share',
                    message_body: bodyText,
                    reference_id: currentConfig?.reference_id || ''
                })
            });
        } catch (e) {
            console.warn('Could not record manual web share log:', e);
        }

        const modalEl = document.getElementById(MODAL_ID);
        const modalInstance = bootstrap.Modal.getInstance(modalEl);
        if (modalInstance) modalInstance.hide();

        if (typeof Toast !== 'undefined') {
            Toast.success('Opened in WhatsApp Web and recorded in audit log.');
        }

        if (currentConfig && typeof currentConfig.onSuccess === 'function') {
            currentConfig.onSuccess();
        }
    }

    async function openEmailClient() {
        const bodyText = (document.getElementById('shareModalBody').value || '').trim();
        const recipient = (document.getElementById('shareModalRecipient').value || '').trim();
        const subject = (document.getElementById('shareModalSubject').value || '').trim();

        if (!bodyText) {
            if (typeof Toast !== 'undefined') Toast.error('Message body cannot be empty.');
            return;
        }

        const mailtoUrl = `mailto:${encodeURIComponent(recipient)}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(bodyText)}`;
        window.location.href = mailtoUrl;

        // Record delivery audit entry asynchronously in NotificationLog (Rule 9)
        const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : localStorage.getItem('token');
        const headers = { 'Content-Type': 'application/json' };
        if (token) headers['Authorization'] = `Bearer ${token}`;

        try {
            await fetch('/api/admin/notifications/manual-dispatch', {
                method: 'POST',
                headers: headers,
                body: JSON.stringify({
                    event_key: currentConfig?.event_key || 'MANUAL_SHARE',
                    channel: 'EMAIL',
                    dispatch_type: 'MANUAL_MAILTO',
                    recipient: recipient || 'Email Client',
                    subject: subject || 'Notification Share',
                    message_body: bodyText,
                    reference_id: currentConfig?.reference_id || ''
                })
            });
        } catch (e) {
            console.warn('Could not record manual email share log:', e);
        }

        const modalEl = document.getElementById(MODAL_ID);
        const modalInstance = bootstrap.Modal.getInstance(modalEl);
        if (modalInstance) modalInstance.hide();

        if (typeof Toast !== 'undefined') {
            Toast.success('Opened in default email application and recorded in audit log.');
        }

        if (currentConfig && typeof currentConfig.onSuccess === 'function') {
            currentConfig.onSuccess();
        }
    }

    async function dispatchApi() {
        const bodyText = (document.getElementById('shareModalBody').value || '').trim();
        const rawRecipient = (document.getElementById('shareModalRecipient').value || '').trim();
        const subjectText = (document.getElementById('shareModalSubject').value || '').trim();

        if (!bodyText) {
            if (typeof Toast !== 'undefined') Toast.error('Message body cannot be empty.');
            return;
        }

        const btn = document.getElementById('btnShareGatewayApi');
        const origHtml = btn.innerHTML;
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>Dispatching...';

        const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : localStorage.getItem('token');
        const headers = { 'Content-Type': 'application/json' };
        if (token) headers['Authorization'] = `Bearer ${token}`;

        try {
            const res = await fetch('/api/admin/notifications/manual-dispatch', {
                method: 'POST',
                headers: headers,
                body: JSON.stringify({
                    event_key: currentConfig?.event_key || 'MANUAL_DISPATCH',
                    channel: activeChannel,
                    dispatch_type: 'MANUAL_API',
                    recipient: rawRecipient,
                    subject: subjectText,
                    message_body: bodyText,
                    reference_id: currentConfig?.reference_id || ''
                })
            });

            const data = await res.json();
            if (res.ok && data.success) {
                const modalEl = document.getElementById(MODAL_ID);
                const modalInstance = bootstrap.Modal.getInstance(modalEl);
                if (modalInstance) modalInstance.hide();

                if (typeof Toast !== 'undefined') {
                    Toast.success('Notification dispatched successfully via gateway.');
                }

                if (currentConfig && typeof currentConfig.onSuccess === 'function') {
                    currentConfig.onSuccess(data);
                }
            } else {
                if (typeof Toast !== 'undefined') {
                    Toast.error(data.error || 'Failed to dispatch notification via gateway.');
                }
            }
        } catch (err) {
            console.error('Dispatch API error:', err);
            if (typeof Toast !== 'undefined') {
                Toast.error('Network error while dispatching notification.');
            }
        } finally {
            btn.disabled = false;
            btn.innerHTML = origHtml;
        }
    }

    function copyToClipboard() {
        const bodyEl = document.getElementById('shareModalBody');
        if (!bodyEl || !bodyEl.value) return;

        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(bodyEl.value).then(() => {
                if (typeof Toast !== 'undefined') Toast.success('Message content copied to clipboard.');
            }).catch(() => {
                bodyEl.select();
                document.execCommand('copy');
                if (typeof Toast !== 'undefined') Toast.success('Message content copied to clipboard.');
            });
        } else {
            bodyEl.select();
            document.execCommand('copy');
            if (typeof Toast !== 'undefined') Toast.success('Message content copied to clipboard.');
        }
    }

    async function downloadQuotationPdf() {
        const refId = currentConfig?.reference_id;
        if (!refId) {
            if (typeof Toast !== 'undefined') Toast.warning('No quotation reference ID available for download.');
            return;
        }

        try {
            if (typeof Toast !== 'undefined') Toast.info('Downloading official quotation PDF...');
            const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : localStorage.getItem('token');
            const headers = {};
            if (token) headers['Authorization'] = `Bearer ${token}`;

            const res = await fetch(`/api/sales/quotations/pdf?quotation_number=${encodeURIComponent(refId)}`, {
                headers: headers
            });
            if (!res.ok) {
                const errJson = await res.json().catch(() => ({}));
                throw new Error(errJson.error || 'Failed to generate PDF');
            }

            const blob = await res.blob();
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            const qClean = String(refId).replace(/[\/\\]/g, '_').replace(/\s+/g, '_');
            a.download = `Quotation_${qClean}_Joitex.pdf`;
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            URL.revokeObjectURL(url);

            if (typeof Toast !== 'undefined') Toast.success('Quotation PDF downloaded successfully.');
        } catch (err) {
            console.error('Error downloading quotation PDF from share modal:', err);
            if (typeof Toast !== 'undefined') Toast.error(err.message || 'Error downloading quotation PDF');
        }
    }

    // Export namespace
    window.NotificationShare = {
        open: openShareModal,
        setChannel: setChannel,
        onRecipientChange: onRecipientChange,
        openWhatsAppWeb: openWhatsAppWeb,
        openEmailClient: openEmailClient,
        dispatchApi: dispatchApi,
        copyToClipboard: copyToClipboard,
        downloadQuotationPdf: downloadQuotationPdf
    };

    // Shorthand alias
    window.openNotificationShareModal = openShareModal;

})(window, document);
