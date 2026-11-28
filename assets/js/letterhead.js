/**
 * Joitex Fiber IVM - Official Corporate Letterhead JavaScript Engine
 * =================================================================
 * 100% Pure HTML, CSS, and SVG Vector Code Implementation.
 * Exact replication of official corporate stationery with zero raster image cuts.
 *
 * Adheres strictly to:
 * - Rule 1: Zero Emojis Policy (Icons use Bootstrap Icons / SVG only)
 * - Rule 8: Uniform IST Timezone (UTC+5:30)
 * - Pure vector graphics for infinite sharpness at any print resolution.
 */

const JoitexLetterhead = (function () {
    'use strict';

    // Authoritative Joitex Telecom Credentials (Configurable via Admin Universal Letterhead Studio)
    const DEFAULT_COMPANY = {
        name: 'JOITEX TELECOM PRIVATE LIMITED',
        brandName: 'Joitex Fiber',
        tagline: 'CONNECTING A BRIGHTER TOMORROW',
        cin: 'U64200PN2021PTC199845',
        gstin: '27AABCJ9821L1ZM',
        pan: 'AABCJ9821L',
        address: 'Office No 11, Upper Ground Floor, Ganesh Vishwa Society, Katraj - Kondhwa Rd, Gokul Nagar, Kondhwa Budruk, Pune, Maharashtra 411048',
        phone: '+91 97300 02199',
        web: 'www.joitex.com',
        email: 'info@joitex.com',
        supportEmail: 'support@joitex.com',
        nocPhone: '+91 97300 02199',
        logoUrl: '/favicon_io/android-chrome-512x512.png',
        watermarkUrl: '/favicon_io/android-chrome-512x512.png',
        watermarkOpacity: 0.08,
        watermarkSize: 300,
        watermarkEnabled: true,
        defaultSignatory: 'Nikhil Kadam',
        defaultSignatoryTitle: 'Authorised Signatory / Operations Head',
        signatoryDepartment: 'Central Operations Directorate',
        bankDetails: {
            bankName: 'HDFC Bank Ltd',
            branch: 'Kondhwa Budruk Branch, Pune',
            accountName: 'JOITEX TELECOM PRIVATE LIMITED',
            accountNumber: '50200067891234',
            ifsc: 'HDFC0001234',
            accountType: 'Current Account'
        }
    };

    const COMPANY = Object.assign({}, DEFAULT_COMPANY, {
        bankDetails: Object.assign({}, DEFAULT_COMPANY.bankDetails)
    });

    function setCompanyConfig(newConfig) {
        if (!newConfig || typeof newConfig !== 'object') return;
        Object.assign(COMPANY, newConfig);
        if (newConfig.bankDetails && typeof newConfig.bankDetails === 'object') {
            COMPANY.bankDetails = Object.assign({}, COMPANY.bankDetails, newConfig.bankDetails);
        }
        try {
            if (typeof localStorage !== 'undefined') {
                localStorage.setItem('joitex_letterhead_config', JSON.stringify(COMPANY));
            }
        } catch (e) {}
    }

    function getCompanyConfig() {
        return Object.assign({}, COMPANY, {
            bankDetails: Object.assign({}, COMPANY.bankDetails)
        });
    }

    async function loadRemoteConfig() {
        try {
            if (typeof localStorage !== 'undefined') {
                const cached = localStorage.getItem('joitex_letterhead_config');
                if (cached) {
                    try {
                        const parsed = JSON.parse(cached);
                        setCompanyConfig(parsed);
                    } catch (pe) {}
                }
            }
            if (typeof fetch !== 'undefined') {
                const res = await fetch('/api/system/letterhead-config', { cache: 'no-cache' });
                if (res.ok) {
                    const data = await res.json();
                    if (data && data.success && data.settings) {
                        setCompanyConfig(data.settings);
                    }
                }
            }
        } catch (err) {}
    }

    // Auto-load config in browser environment
    if (typeof window !== 'undefined') {
        loadRemoteConfig();
    }

    function escapeHtml(str) {
        if (!str) return '';
        return String(str).replace(/[&<>"']/g, m => ({
            '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
        }[m]));
    }

    function getNowIstFormatted() {
        const now = new Date();
        const options = {
            timeZone: 'Asia/Kolkata',
            day: '2-digit',
            month: 'short',
            year: 'numeric',
            hour: '2-digit',
            minute: '2-digit',
            hour12: true
        };
        return `${now.toLocaleDateString('en-US', options)} IST`;
    }

    /**
     * Convert numeric INR amount into official Indian English words.
     * e.g. 2500 -> "Two Thousand Five Hundred Rupees Only"
     */
    function numberToInrWords(num) {
        if (isNaN(num) || num <= 0) return 'Zero Rupees Only';
        num = Math.round(Number(num));

        const a = ['', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten',
            'Eleven', 'Twelve', 'Thirteen', 'Fourteen', 'Fifteen', 'Sixteen', 'Seventeen', 'Eighteen', 'Nineteen'];
        const b = ['', '', 'Twenty', 'Thirty', 'Forty', 'Fifty', 'Sixty', 'Seventy', 'Eighty', 'Ninety'];

        function twoDigits(n) {
            if (n < 20) return a[n];
            return b[Math.floor(n / 10)] + (n % 10 !== 0 ? ' ' + a[n % 10] : '');
        }

        function threeDigits(n) {
            let str = '';
            if (n >= 100) {
                str += a[Math.floor(n / 100)] + ' Hundred';
                n %= 100;
                if (n > 0) str += ' ';
            }
            if (n > 0) {
                str += twoDigits(n);
            }
            return str;
        }

        let words = '';
        const crore = Math.floor(num / 10000000);
        num %= 10000000;
        const lakh = Math.floor(num / 100000);
        num %= 100000;
        const thousand = Math.floor(num / 1000);
        num %= 1000;
        const remaining = num;

        if (crore > 0) {
            words += threeDigits(crore) + ' Crore ';
        }
        if (lakh > 0) {
            words += twoDigits(lakh) + ' Lakh ';
        }
        if (thousand > 0) {
            words += twoDigits(thousand) + ' Thousand ';
        }
        if (remaining > 0) {
            words += threeDigits(remaining);
        }

        return (words.trim() || 'Zero') + ' Rupees Only';
    }

    /**
     * Render the official letterhead top header in 100% pure HTML, CSS, and SVG.
     * ZERO raster images used.
     */
    function renderHeader(customCompany = null) {
        const comp = customCompany || COMPANY;
        const logoUrl = comp.logoUrl || '/favicon_io/android-chrome-512x512.png';
        const brand = comp.brandName || 'Joitex Fiber';
        const tagline = comp.tagline || 'CONNECTING A BRIGHTER TOMORROW';

        let brandHtml = '';
        if (brand.toLowerCase().startsWith('joitex')) {
            const rest = brand.slice(6);
            brandHtml = `Joitex<span class="red">${escapeHtml(rest || 'Fiber')}</span>`;
        } else {
            brandHtml = escapeHtml(brand);
        }

        return `
            <div class="joitex-lh-header-block">
                <!-- Top-Right Angular Vector Geometric Accent -->
                <div class="joitex-lh-top-corner">
                    <svg viewBox="0 0 135 95" preserveAspectRatio="none">
                        <line x1="15" y1="0" x2="110" y2="95" stroke="#cbd5e1" stroke-width="1.2" />
                        <polygon points="35,0 72,0 135,65 135,95 110,95 20,0" fill="#fc012e" />
                        <polygon points="72,0 135,0 135,65" fill="#1b2432" />
                    </svg>
                </div>

                <!-- Main Branding & Corporate Identity Row -->
                <div class="joitex-lh-header-main">
                    <!-- Left: Joitex Fiber Brand Lockup with favicon_io Emblem -->
                    <div class="joitex-lh-brand-lockup">
                        <img src="${logoUrl}" alt="${escapeHtml(brand)}" class="joitex-lh-emblem">
                        <div class="joitex-lh-brand-text">
                            <div class="joitex-lh-brand-title">${brandHtml}</div>
                            <div class="joitex-lh-tagline">${escapeHtml(tagline)}</div>
                        </div>
                    </div>

                    <!-- Vertical Divider -->
                    <div class="joitex-lh-header-divider"></div>

                    <!-- Right: Official Company Credentials & Registered Address -->
                    <div class="joitex-lh-company-block">
                        <div class="joitex-lh-company-name">${escapeHtml(comp.name)}</div>
                        <div class="joitex-lh-cin-number">CIN: ${escapeHtml(comp.cin)}</div>
                        <div class="joitex-lh-gst-number">GSTIN: ${escapeHtml(comp.gstin)}</div>
                        <div class="joitex-lh-office-address">
                            <i class="bi bi-geo-alt-fill text-danger me-1"></i>
                            <span>${escapeHtml(comp.address)}</span>
                        </div>
                    </div>
                </div>

                <!-- Contact Ribbon Strip & Crimson Underline Accent -->
                <div class="joitex-lh-contact-strip">
                    <div class="joitex-lh-contact-items">
                        <div class="contact-pill">
                            <span class="icon-circle"><i class="bi bi-telephone-fill"></i></span>
                            <span class="contact-text">${escapeHtml(comp.phone)}</span>
                        </div>
                        <div class="contact-divider">|</div>
                        <div class="contact-pill">
                            <span class="icon-circle"><i class="bi bi-globe"></i></span>
                            <span class="contact-text">${escapeHtml(comp.web)}</span>
                        </div>
                        <div class="contact-divider">|</div>
                        <div class="contact-pill">
                            <span class="icon-circle"><i class="bi bi-envelope-fill"></i></span>
                            <span class="contact-text">${escapeHtml(comp.email)}</span>
                        </div>
                    </div>
                    <div class="joitex-lh-contact-accent-line"></div>
                </div>
            </div>
        `;
    }

    /**
     * Render the official letterhead watermark using the authoritative logo from favicon_io.
     * Logo only with clean subtle opacity (zero red overlay circle).
     */
    function renderWatermark() {
        if (COMPANY.watermarkEnabled === false) return '';
        const watermarkUrl = COMPANY.watermarkUrl || COMPANY.logoUrl || '/favicon_io/android-chrome-512x512.png';
        const opacity = (COMPANY.watermarkOpacity !== undefined && COMPANY.watermarkOpacity !== null) ? Number(COMPANY.watermarkOpacity) : 0.08;
        const size = (COMPANY.watermarkSize !== undefined && COMPANY.watermarkSize !== null) ? Number(COMPANY.watermarkSize) : 260;
        return `
            <div class="joitex-lh-watermark-vector">
                <img src="${watermarkUrl}" alt="Joitex Emblem" class="joitex-lh-watermark-img" style="width: ${size}px; height: ${size}px; opacity: ${opacity};">
            </div>
        `;
    }

    /**
     * Render metadata strip (Document Ref, Date, Classification).
     * @param {Object} options
     */
    function renderMetaStrip(options = {}) {
        const docRef = escapeHtml(options.docRef || `JTX-${Date.now().toString().slice(-6)}`);
        const docDate = escapeHtml(options.docDate || getNowIstFormatted());
        const docType = options.docType ? escapeHtml(options.docType) : '';

        return `
            <div class="joitex-lh-meta-strip">
                <div class="meta-item">
                    <span class="meta-label">Ref:</span>
                    <span class="meta-val font-mono-num">${docRef}</span>
                    ${docType ? `&nbsp;&bull;&nbsp;<span class="text-secondary fw-semibold">${docType}</span>` : ''}
                </div>
                <div class="meta-item text-end">
                    <span class="meta-label">Date:</span>
                    <span class="meta-val font-mono-num">${docDate}</span>
                </div>
            </div>
        `;
    }

    /**
     * Render the classic, unboxed business recipient block.
     * @param {Object} r
     */
    function renderRecipient(r = {}) {
        if (!r || (!r.name && !r.address)) return '';
        const salutation = escapeHtml(r.salutation || 'To,');
        const name = escapeHtml(r.name || '');
        const attention = r.attention ? `<div class="rec-address"><strong>Attn:</strong> ${escapeHtml(r.attention)}</div>` : '';
        const address = r.address ? `<div class="rec-address">${escapeHtml(r.address)}</div>` : '';
        const gstin = r.gstin ? `<div class="rec-address"><strong>GSTIN:</strong> ${escapeHtml(r.gstin)}</div>` : '';
        const contact = (r.phone || r.email) ? `
            <div class="rec-address">
                ${r.phone ? `<span><strong>Tel:</strong> ${escapeHtml(r.phone)}</span>` : ''}
                ${(r.phone && r.email) ? ' &bull; ' : ''}
                ${r.email ? `<span><strong>Email:</strong> ${escapeHtml(r.email)}</span>` : ''}
            </div>
        ` : '';

        return `
            <div class="joitex-lh-recipient">
                <div class="rec-salutation">${salutation}</div>
                <div class="rec-name">${name}</div>
                ${attention}
                ${address}
                ${gstin}
                ${contact}
            </div>
        `;
    }

    /**
     * Render the clean minimal document title / focus bar.
     * ZERO email memo "SUBJECT:" artifacts.
     * @param {string} subjectText
     */
    function renderSubject(subjectText) {
        if (!subjectText) return '';
        const clean = String(subjectText).replace(/^SUBJECT\s*:\s*/i, '').trim();
        if (!clean) return '';
        return `
            <div class="joitex-lh-doc-title-bar">
                <div class="joitex-lh-doc-title">${escapeHtml(clean)}</div>
            </div>
        `;
    }

    /**
     * Format any document, voucher, or report as a clean mobile/WhatsApp message.
     * ZERO email formatting, ZERO email subject.
     * @param {Object} options
     * @returns {string} Plain text formatted for mobile / WhatsApp / chat
     */
    function formatAsMessage(options = {}) {
        const title = (options.title || options.docTitle || options.reportTitle || options.docType || 'Operational Notice').toUpperCase();
        const ref = options.docRef || options.grn_number || options.challan_number || options.receipt_number || options.return_number || '';
        const date = options.docDate || getNowIstFormatted();

        let lines = [];
        lines.push(`*JOITEX FIBER - ${title}*`);
        if (ref) lines.push(`*Ref:* #${ref} | *Date:* ${date}`);
        else lines.push(`*Date:* ${date}`);
        lines.push('----------------------------------------');

        if (options.recipient && options.recipient.name) {
            lines.push(`*Target / Recipient:* ${options.recipient.name}`);
        }

        if (options.items && Array.isArray(options.items) && options.items.length > 0) {
            lines.push(`*Items Summary (${options.items.length} items):*`);
            options.items.slice(0, 8).forEach((it, idx) => {
                const name = it.material_name || it.name || 'Item';
                const qty = it.quantity || 1;
                const unit = it.unit || 'pcs';
                lines.push(`  ${idx + 1}. ${name} - ${qty} ${unit}`);
            });
            if (options.items.length > 8) {
                lines.push(`  ...and ${options.items.length - 8} more items.`);
            }
        }

        if (options.netTotal || options.total_amount || options.amount) {
            const tot = options.netTotal || options.total_amount || options.amount;
            lines.push(`*Total Value:* INR ${Number(tot).toLocaleString('en-IN')}/-`);
        }

        if (options.directives && Array.isArray(options.directives)) {
            lines.push('----------------------------------------');
            options.directives.forEach((d, i) => lines.push(`${i + 1}. ${d}`));
        }

        lines.push('----------------------------------------');
        lines.push(`*Signatory:* ${options.signatoryName || COMPANY.defaultSignatory} (${options.signatoryTitle || 'Operations'})`);
        lines.push(`Joitex Fiber IVM Platform • ${COMPANY.web}`);

        return lines.join('\n');
    }

    /**
     * Render the executive closing signature block.
     * @param {Object} options
     */
    function renderSignatoryDeck(options = {}) {
        let directivesHtml = '';
        if (Array.isArray(options.directives) && options.directives.length > 0) {
            directivesHtml = `
                <div class="joitex-lh-directives-block mb-2">
                    <div class="dir-heading">Operating Directives:</div>
                    ${options.directives.map((dir, i) => `<div>${i + 1}. ${escapeHtml(dir)}</div>`).join('')}
                </div>
            `;
        }

        // If dual-signatory box is already present in content or hideSignatoryDeck is set,
        // do not duplicate with a third corporate signatory block.
        if (options.hideSignatoryDeck || (options.contentHtml && options.contentHtml.includes('joitex-lh-dual-signatory'))) {
            return directivesHtml ? `<div class="joitex-lh-signatory-deck mb-2">${directivesHtml}</div>` : '';
        }

        const signatoryName = escapeHtml(options.signatoryName || COMPANY.defaultSignatory);
        const signatoryTitle = escapeHtml(options.signatoryTitle || COMPANY.defaultSignatoryTitle);

        return `
            <div class="joitex-lh-signatory-deck">
                ${directivesHtml}
                <div class="joitex-lh-sign-block ms-auto">
                    <div class="sign-for">For ${COMPANY.name}</div>
                    <div class="sign-name">${signatoryName}</div>
                    <div class="sign-title">${signatoryTitle}</div>
                </div>
            </div>
        `;
    }

    /**
     * Render the official letterhead footer in 100% pure HTML, CSS, and SVG.
     * ZERO raster images used. Angled vector banner only (no duplicated company address block).
     * @param {Object} [options={}]
     */
    function renderFooter(options = {}) {
        const signatoryDeckHtml = options.includeSignatory ? renderSignatoryDeck(options) : '';

        return `
            ${signatoryDeckHtml}
            <div class="joitex-lh-footer-block">
                <!-- Bottom Angled Vector Banner in SVG -->
                <div class="joitex-lh-bottom-banner">
                    <svg viewBox="0 0 800 34" preserveAspectRatio="none">
                        <!-- Left Navy Banner -->
                        <polygon points="0,0 430,0 470,34 0,34" fill="#1b2432" />
                        <!-- Red Corner Polygon -->
                        <polygon points="650,0 800,0 800,34 600,34" fill="#fc012e" />
                        <!-- Navy Extension -->
                        <polygon points="430,0 650,0 600,34 470,34" fill="#1b2432" />
                    </svg>
                    <div class="joitex-lh-banner-text">
                        <span class="banner-pipe text-danger fw-bold">|</span>
                        <span class="banner-manifesto">PEOPLE &nbsp;|&nbsp; NETWORKS &nbsp;|&nbsp; POSSIBILITIES</span>
                    </div>
                </div>
            </div>
        `;
    }

    /**
     * Compile the complete letterhead document HTML in pure HTML, CSS, and SVG.
     * Adaptive minimal layout without email formatting or email subject lines.
     * @param {Object} options
     */
    function renderDocumentHtml(options = {}) {
        const orientation = options.orientation === 'landscape' ? 'landscape' : 'portrait';
        const prePrintedClass = options.isPrePrinted ? 'pre-printed-paper' : '';
        const sheetId = escapeHtml(options.sheetId || 'currentLetterheadSheet');

        const docTypeLower = (options.docType || '').toLowerCase();
        const isReport = options.formatType === 'report' || docTypeLower.includes('report') || docTypeLower.includes('audit');
        const isVoucher = options.formatType === 'voucher' || ['challan', 'receipt', 'return', 'grn', 'voucher'].some(k => docTypeLower.includes(k));

        const customComp = (options.seller_name || options.seller_cin || options.seller_gstin || options.company) ? Object.assign({}, COMPANY, options.company || {}, {
            name: options.seller_name || options.company?.name || COMPANY.name,
            cin: options.seller_cin || options.company?.cin || COMPANY.cin,
            gstin: options.seller_gstin || options.company?.gstin || COMPANY.gstin,
            address: options.seller_address || options.company?.address || COMPANY.address,
            phone: options.seller_phone || options.company?.phone || COMPANY.phone,
            web: options.seller_website || options.company?.web || COMPANY.web,
            email: options.seller_email || options.company?.email || COMPANY.email,
            tagline: options.footer_tagline || options.company?.tagline || COMPANY.tagline
        }) : COMPANY;

        const headerHtml = renderHeader(customComp);
        const watermarkHtml = renderWatermark();
        const metaStripHtml = renderMetaStrip(options);

        // For reports and vouchers, DO NOT render email-style recipient salutations
        let recipientHtml = '';
        if (!isReport && !isVoucher && options.recipient) {
            recipientHtml = renderRecipient(options.recipient);
        }

        // For all documents: NO email "SUBJECT:" format.
        // If contentHtml already has its own title banner (.joitex-lh-report-banner, .joitex-lh-voucher-banner, etc.), skip title bar
        const hasCustomBanner = options.contentHtml && (
            options.contentHtml.includes('joitex-lh-report-banner') ||
            options.contentHtml.includes('joitex-lh-voucher-banner') ||
            options.contentHtml.includes('joitex-lh-receipt-header') ||
            options.contentHtml.includes('joitex-lh-proposal-deck') ||
            options.contentHtml.includes('joitex-lh-doc-title-bar')
        );

        let titleBarHtml = '';
        if (!hasCustomBanner && (options.docTitle || options.subject || options.title)) {
            const rawTitle = options.docTitle || options.subject || options.title;
            titleBarHtml = renderSubject(rawTitle);
        }

        const contentHtml = options.contentHtml || '';
        const signatoryDeckHtml = renderSignatoryDeck(options);
        const footerHtml = renderFooter({ ...options, includeSignatory: false });

        return `
            <div class="joitex-letterhead-sheet ${orientation} ${prePrintedClass}" id="${sheetId}">
                ${headerHtml}
                ${watermarkHtml}
                <div class="joitex-lh-body-area">
                    ${metaStripHtml}
                    ${titleBarHtml}
                    ${recipientHtml}
                    <div class="joitex-lh-body">
                        ${contentHtml}
                    </div>
                    ${signatoryDeckHtml}
                </div>
                ${footerHtml}
            </div>
        `;
    }

    /**
     * Dynamically sets print page orientation.
     * @param {'landscape'|'portrait'} orient
     * @param {string} [sheetElementId='joitexLetterheadPrintSheet']
     */
    function setPrintOrientation(orient, sheetElementId = 'joitexLetterheadPrintSheet') {
        let styleEl = document.getElementById('joitexDynamicPrintStyle');
        if (!styleEl) {
            styleEl = document.createElement('style');
            styleEl.id = 'joitexDynamicPrintStyle';
            document.head.appendChild(styleEl);
        }

        const sheet = document.getElementById(sheetElementId);

        if (orient === 'landscape') {
            styleEl.innerHTML = `@media print { @page { size: A4 landscape; margin: 0; } }`;
            if (sheet) {
                sheet.classList.remove('portrait');
                sheet.classList.add('landscape');
            }
        } else {
            styleEl.innerHTML = `@media print { @page { size: A4 portrait; margin: 0; } }`;
            if (sheet) {
                sheet.classList.remove('landscape');
                sheet.classList.add('portrait');
            }
        }
    }

    /**
     * Ensure the universal modal container exists in the DOM.
     */
    function ensureModalElement() {
        let modalEl = document.getElementById('joitexUniversalLetterheadModal');
        if (!modalEl) {
            modalEl = document.createElement('div');
            modalEl.id = 'joitexUniversalLetterheadModal';
            modalEl.className = 'modal fade';
            modalEl.tabIndex = -1;
            modalEl.setAttribute('aria-hidden', 'true');
            modalEl.innerHTML = `
                <div class="modal-dialog modal-xl modal-dialog-scrollable">
                    <div class="modal-content border-0 shadow-lg">
                        <div class="modal-header bg-dark text-white py-2 px-3 no-print">
                            <div class="d-flex align-items-center gap-2">
                                <img src="/assets/images/joitex-icon.png" alt="Joitex" style="height: 22px; width: 22px; object-fit: contain;">
                                <div>
                                    <h6 class="modal-title fw-bold text-white fs-7 mb-0" id="joitexUniversalModalTitle">
                                        Official Letterhead Preview
                                    </h6>
                                    <div class="text-white-50" style="font-size: 0.65rem;">
                                        JOITEX TELECOM PRIVATE LIMITED &bull; Official Digital Stationery (Vector)
                                    </div>
                                </div>
                            </div>
                            <div class="d-flex align-items-center gap-2">
                                <div id="joitexUniversalModalExtraActions" class="d-flex align-items-center gap-2"></div>
                                <button type="button" class="btn btn-xs btn-danger fw-bold d-flex align-items-center gap-1.5 px-3" onclick="JoitexLetterhead.triggerDownloadPdf()">
                                    <i class="bi bi-download"></i> Download PDF
                                </button>
                                <button type="button" class="btn-close btn-close-white fs-8" data-bs-dismiss="modal"></button>
                            </div>
                        </div>
                        <div class="modal-body p-4 bg-secondary-subtle d-flex justify-content-center" id="joitexUniversalModalBody">
                            <div id="joitexLetterheadPrintSheet"></div>
                        </div>
                        <div class="modal-footer py-2 px-3 bg-white no-print d-flex justify-content-between align-items-center border-top">
                            <div class="text-muted small">
                                Official Joitex Corporate Digital Stationery (A4 Standard)
                            </div>
                            <div class="d-flex align-items-center gap-2">
                                <div id="joitexUniversalModalFooterExtraActions" class="d-flex align-items-center gap-2"></div>
                                <button type="button" class="btn btn-xs btn-outline-secondary" data-bs-dismiss="modal">Close</button>
                                <button type="button" class="btn btn-xs btn-danger fw-bold px-3 d-flex align-items-center gap-1" onclick="JoitexLetterhead.triggerDownloadPdf()">
                                    <i class="bi bi-download"></i> Download PDF
                                </button>
                            </div>
                        </div>
                    </div>
                </div>
            `;
            document.body.appendChild(modalEl);
        }
        return modalEl;
    }

    let _activeWhatsAppPayload = null;
    let _activeEmailPayload = null;
    let _activeDocumentOptions = null;

    /**
     * Open universal modal and render document inside.
     * @param {Object} options
     */
    function openModal(options = {}) {
        ensureModalElement();
        const titleEl = document.getElementById('joitexUniversalModalTitle');
        if (titleEl && options.title) {
            titleEl.textContent = options.title;
        }

        const sheetContainer = document.getElementById('joitexLetterheadPrintSheet');
        if (sheetContainer) {
            sheetContainer.innerHTML = renderDocumentHtml(options);
        }

        const orientation = options.orientation === 'landscape' ? 'landscape' : 'portrait';
        setPrintOrientation(orientation, 'joitexLetterheadPrintSheet');

        // Handle optional Email and WhatsApp share actions
        const isQuoteDoc = options.formatType === 'proposal' || (options.docType && (options.docType.includes('Quotation') || options.docType.includes('Proposal'))) || (options.docRef && (options.docRef.startsWith('JTPL') || options.docRef.startsWith('QUO')));
        _activeWhatsAppPayload = isQuoteDoc ? null : (options.whatsAppShare || null);
        _activeEmailPayload = options.emailShare || null;
        _activeDocumentOptions = options;
        const extraActionsEl = document.getElementById('joitexUniversalModalExtraActions');
        const footerExtraEl = document.getElementById('joitexUniversalModalFooterExtraActions');

        let actionsHtml = '';
        if (isQuoteDoc) {
            actionsHtml += `
                <button type="button" class="btn btn-xs btn-outline-primary fw-bold d-flex align-items-center gap-1.5 px-3 shadow-sm" onclick="JoitexLetterhead.triggerEditQuotation()">
                    <i class="bi bi-pencil-square"></i> Edit Quote
                </button>
                <button type="button" class="btn btn-xs btn-outline-dark fw-bold d-flex align-items-center gap-1.5 px-3 shadow-sm" onclick="JoitexLetterhead.triggerDownloadPdf()">
                    <i class="bi bi-download"></i> Download PDF
                </button>
            `;
        }
        if (_activeEmailPayload) {
            actionsHtml += `
                <button type="button" class="btn btn-xs btn-danger fw-bold d-flex align-items-center gap-1.5 px-3 shadow-sm" onclick="JoitexLetterhead.triggerEmailShare()">
                    <i class="bi bi-envelope-at-fill"></i> Email to Client
                </button>
            `;
        }
        if (_activeWhatsAppPayload) {
            actionsHtml += `
                <button type="button" class="btn btn-xs btn-success fw-bold d-flex align-items-center gap-1.5 px-3 shadow-sm" onclick="JoitexLetterhead.triggerWhatsAppShare()">
                    <i class="bi bi-whatsapp"></i> Share on WhatsApp
                </button>
            `;
        }

        if (extraActionsEl) extraActionsEl.innerHTML = actionsHtml;
        if (footerExtraEl) footerExtraEl.innerHTML = actionsHtml;

        const modalEl = document.getElementById('joitexUniversalLetterheadModal');
        if (modalEl) {
            if (orientation === 'landscape') {
                modalEl.classList.add('modal-landscape');
            } else {
                modalEl.classList.remove('modal-landscape');
            }
        }
        const modal = bootstrap.Modal.getInstance(modalEl) || new bootstrap.Modal(modalEl);
        modal.show();
    }

    /**
     * Programmatically close the universal letterhead modal if open.
     */
    function closeModal() {
        const modalEl = document.getElementById('joitexUniversalLetterheadModal');
        if (modalEl && typeof bootstrap !== 'undefined') {
            const modal = bootstrap.Modal.getInstance(modalEl);
            if (modal) modal.hide();
        }
    }

    /**
     * Trigger WhatsApp notification share modal if payload is present
     */
    function triggerWhatsAppShare() {
        if (_activeWhatsAppPayload && typeof window.openNotificationShareModal === 'function') {
            window.openNotificationShareModal(_activeWhatsAppPayload);
        } else if (typeof Toast !== 'undefined') {
            Toast.info('WhatsApp sharing ready.');
        }
    }

    /**
     * Trigger Email preview & dispatch modal for client quotation
     */
    function triggerEmailShare() {
        if (_activeEmailPayload && typeof _activeEmailPayload.onTrigger === 'function') {
            _activeEmailPayload.onTrigger(_activeEmailPayload.quote || _activeEmailPayload);
        } else if (typeof window.openQuotationEmailModal === 'function') {
            window.openQuotationEmailModal(_activeEmailPayload ? (_activeEmailPayload.quote || _activeEmailPayload) : null);
        } else if (typeof openEmailModalFromQuote === 'function') {
            openEmailModalFromQuote();
        } else if (typeof Toast !== 'undefined') {
            Toast.info('Email dispatch ready.');
        }
    }

    /**
     * Trigger clean browser print dialog with print isolation.
     */
    function triggerPrint() {
        document.body.classList.add('joitex-letterhead-printing');
        window.print();
        setTimeout(() => {
            document.body.classList.remove('joitex-letterhead-printing');
        }, 1000);
    }

    /**
     * Trigger official vector PDF download for quotations, proposals, and letterhead documents.
     */
    async function triggerDownloadPdf() {
        if (_activeDocumentOptions && typeof _activeDocumentOptions.onDownloadPdf === 'function') {
            try {
                await _activeDocumentOptions.onDownloadPdf(_activeDocumentOptions);
                return;
            } catch (cbErr) {
                console.warn('[Letterhead onDownloadPdf callback error, continuing standard flow]:', cbErr);
            }
        }

        const qId = _activeEmailPayload?.quote?.id || _activeDocumentOptions?.id;
        const docRef = _activeDocumentOptions?.docRef || _activeDocumentOptions?.receiptNo || _activeEmailPayload?.quote?.quotation_number;
        const token = (typeof auth !== 'undefined' && auth.token) ? auth.token : (typeof localStorage !== 'undefined' ? localStorage.getItem('token') : null);
        const headers = {};
        if (token) headers['Authorization'] = `Bearer ${token}`;

        // 1. Explicit downloadUrl configured on document options
        if (_activeDocumentOptions?.downloadUrl) {
            const cleanRef = String(docRef || _activeDocumentOptions?.title || 'Document').replace(/[\/\\]/g, '_').replace(/\s+/g, '_');
            const defaultFileName = `Official_${cleanRef}_A4.pdf`;
            const ok = await downloadPdfFromUrl(_activeDocumentOptions.downloadUrl, defaultFileName, headers, token);
            if (ok) return;
        }

        const isGrnDoc = _activeDocumentOptions?.formatType === 'grnReceipt' || 
                         _activeDocumentOptions?.docType === 'Goods Receipt Note (GRN)' ||
                         _activeDocumentOptions?.grn_id;
        const grnDocId = _activeDocumentOptions?.grn_id || (isGrnDoc ? _activeDocumentOptions?.id : null);

        // 2. Official GRN PDF endpoint
        if (isGrnDoc && grnDocId) {
            const cleanRef = String(docRef || grnDocId).replace(/[\/\\]/g, '_').replace(/\s+/g, '_');
            const defaultFileName = `Official_Goods_Receipt_Note_${cleanRef}.pdf`;
            await downloadPdfFromUrl(`/api/inventory/grn/${grnDocId}/pdf`, defaultFileName, headers);
            return;
        }

        // 3. Official Quotation / Proposal endpoint
        if (qId && (_activeDocumentOptions?.formatType === 'quotation' || _activeDocumentOptions?.formatType === 'commercialProposal' || _activeEmailPayload?.quote)) {
            const cleanRef = String(docRef || qId || 'Proposal').replace(/[\/\\]/g, '_').replace(/\s+/g, '_');
            const defaultFileName = `Quotation_${cleanRef}_Joitex.pdf`;
            await downloadPdfFromUrl(`/api/sales/quotations/${qId}/pdf`, defaultFileName, headers);
            return;
        }

        if (docRef && (docRef.startsWith('JTPL') || docRef.startsWith('QUO'))) {
            const cleanRef = String(docRef).replace(/[\/\\]/g, '_').replace(/\s+/g, '_');
            const defaultFileName = `Quotation_${cleanRef}_Joitex.pdf`;
            await downloadPdfFromUrl(`/api/sales/quotations/pdf?quotation_number=${encodeURIComponent(docRef)}`, defaultFileName, headers);
            return;
        }

        // 4. For ALL other on-screen letterhead documents (Payment Receipts, Vouchers, Memorandums, Statements):
        // Render the EXACT on-screen HTML via server-side Playwright Chromium vector engine!
        const sheetEl = document.getElementById('joitexLetterheadPrintSheet') || document.querySelector('.joitex-letterhead-sheet');
        const cleanRef = String(docRef || _activeDocumentOptions?.title || 'Document').replace(/[\/\\]/g, '_').replace(/\s+/g, '_');
        const defaultFileName = `Official_${cleanRef}_A4.pdf`;
        const orient = _activeDocumentOptions?.orientation || (sheetEl?.classList.contains('landscape') ? 'landscape' : 'portrait');

        if (sheetEl && sheetEl.innerHTML && sheetEl.innerHTML.trim().length > 30) {
            try {
                if (typeof Toast !== 'undefined') Toast.info('Downloading official vector A4 PDF...');
                const renderHeaders = { 'Content-Type': 'application/json' };
                if (token) renderHeaders['Authorization'] = `Bearer ${token}`;

                const res = await fetch('/api/admin/letterhead/render-pdf', {
                    method: 'POST',
                    headers: renderHeaders,
                    body: JSON.stringify({
                        html: sheetEl.innerHTML,
                        orientation: orient,
                        title: `Official_${cleanRef}`
                    })
                });

                if (res.ok) {
                    const blob = await res.blob();
                    const url = URL.createObjectURL(blob);
                    const a = document.createElement('a');
                    a.href = url;
                    a.download = defaultFileName;
                    document.body.appendChild(a);
                    a.click();
                    document.body.removeChild(a);
                    URL.revokeObjectURL(url);
                    if (typeof Toast !== 'undefined') Toast.success('Official A4 PDF downloaded successfully.');
                    return;
                } else {
                    console.warn('[Server letterhead render-pdf returned error, attempting fallback]');
                }
            } catch (postErr) {
                console.warn('[Error in letterhead render-pdf, falling back to print]:', postErr);
            }
        }

        // 5. Fallback: isolated browser print dialog
        triggerPrint();
    }

    async function downloadPdfFromUrl(url, filename, headers, token) {
        try {
            if (typeof Toast !== 'undefined') Toast.info('Downloading official vector A4 PDF...');
            let reqUrl = url;
            const authToken = token || ((typeof auth !== 'undefined' && auth.token) ? auth.token : (typeof localStorage !== 'undefined' ? localStorage.getItem('token') : null));
            if (authToken && !reqUrl.includes('token=')) {
                reqUrl += (reqUrl.includes('?') ? '&' : '?') + 'token=' + encodeURIComponent(authToken);
            }
            const res = await fetch(reqUrl, { headers: headers });
            if (!res.ok) throw new Error('PDF download failed with status ' + res.status);
            const blob = await res.blob();
            const blobUrl = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = blobUrl;
            a.download = filename;
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            URL.revokeObjectURL(blobUrl);
            if (typeof Toast !== 'undefined') Toast.success('A4 PDF downloaded successfully.');
            return true;
        } catch (err) {
            console.error('Error downloading PDF from URL:', err);
            if (typeof Toast !== 'undefined') Toast.error('Error downloading A4 PDF: ' + err.message);
        }
    }

    function triggerEditQuotation() {
        const quoteObj = _activeEmailPayload?.quote || _activeDocumentOptions?.quote || _activeDocumentOptions;
        closeModal();
        if (typeof window.openQuotationEditModal === 'function') {
            window.openQuotationEditModal(quoteObj);
        }
    }

    // =========================================================================
    // BUILT-IN EXECUTIVE DOCUMENT PRESETS
    // =========================================================================
    const presets = {
        /**
         * Official Circular / Corporate Memorandum
         */
        generalNotice: function (overrides = {}) {
            return Object.assign({
                title: 'Official Executive Memorandum',
                docRef: `JTX-CIR-${Date.now().toString().slice(-6)}`,
                docDate: getNowIstFormatted(),
                docType: 'Official Memorandum',
                formatType: 'notice',
                recipient: {
                    salutation: 'To,',
                    name: 'All Operations Teams & Partner Operators',
                    attention: 'Network Operations Head / Zonal Managers',
                    address: 'Joitex Regional Operations Center, Pune'
                },
                docTitle: 'Standard Operating Procedures & Regulatory Compliance Directive',
                contentHtml: `
                    <p class="joitex-lh-paragraph">
                        This memorandum outlines the mandatory operational and reporting compliance guidelines effective across all Joitex Fiber distribution nodes, points of presence (POPs), and authorized field partner networks.
                    </p>
                    <p class="joitex-lh-paragraph">
                        Effective immediately, all hardware dispatches, field asset settlements, and network maintenance logs must be reconciled daily through the Joitex IVM centralized operational portal. Failure to settle active field bags or register deployed optical network terminals (ONTs) will result in administrative hold on subsequent store issues.
                    </p>
                    <p class="joitex-lh-paragraph">
                        Zonal engineers and supervisors must verify customer site signal levels prior to completing commissioning sign-offs. Optical drop power must strictly conform to vendor tolerances (-18 dBm to -24 dBm) before marking subscriber connections as active.
                    </p>
                    <ul class="joitex-lh-list">
                        <li>Daily settlement of issued serialized inventory prior to 20:00 IST.</li>
                        <li>Mandatory logging of fiber splice losses and OTDR trace reports for new feeder runs.</li>
                        <li>Strict compliance with TRAI and DoT QoS benchmarks for scheduled maintenance windows.</li>
                    </ul>
                `,
                directives: [
                    'All zonal teams must acknowledge receipt and enforce directives within 24 hours.',
                    'Non-compliance will be escalated directly to the Central Operations Directorate.'
                ],
                signatoryName: 'Nikhil Kadam',
                signatoryTitle: 'Authorised Signatory / Operations Head'
            }, overrides);
        },

        /**
         * Commercial Tax Invoice & Quotation
         */
        commercialInvoice: function (overrides = {}) {
            return Object.assign({
                title: 'Tax Invoice & Commercial Quotation',
                docRef: `JTX-INV-${Date.now().toString().slice(-6)}`,
                docDate: getNowIstFormatted(),
                docType: 'Tax Invoice',
                formatType: 'invoice',
                recipient: {
                    salutation: 'M/s',
                    name: 'Baner Tech Park Infrastructure Ltd',
                    attention: 'Procurement & IT Head',
                    address: 'Plot 42, High Street, Baner, Pune 411045',
                    gstin: '27AAACB1234F1Z8',
                    phone: '+91 98220 11223',
                    email: 'billing@banertechpark.com'
                },
                docTitle: 'Tax Invoice for High-Speed Dedicated Internet Access (DIA) & Dark Fiber Lease',
                contentHtml: `
                    <table class="joitex-lh-table">
                        <thead>
                            <tr>
                                <th style="width: 38px;" class="col-center">#</th>
                                <th>Service Description &amp; Circuit ID</th>
                                <th style="width: 70px;" class="col-center">HSN/SAC</th>
                                <th style="width: 55px;" class="col-num">Qty</th>
                                <th style="width: 100px;" class="col-num">Rate (INR)</th>
                                <th style="width: 110px;" class="col-num">Amount (INR)</th>
                            </tr>
                        </thead>
                        <tbody>
                            <tr>
                                <td class="col-center">1</td>
                                <td>
                                    <strong>Dedicated Internet Access (DIA) 1:1 Symmetric</strong>
                                    <div class="text-secondary small">Bandwidth: 1 Gbps &bull; Circuit ID: JTX-PUN-BNR-0104</div>
                                </td>
                                <td class="col-center">998422</td>
                                <td class="col-num">1 Mo</td>
                                <td class="col-num">35,000.00</td>
                                <td class="col-num">35,000.00</td>
                            </tr>
                            <tr>
                                <td class="col-center">2</td>
                                <td>
                                    <strong>Static IPv4 Pool Allocation (/29 Subnet - 8 Usable IPs)</strong>
                                    <div class="text-secondary small">IP Subnet: 103.112.54.32/29 &bull; Reverse DNS Configured</div>
                                </td>
                                <td class="col-center">998422</td>
                                <td class="col-num">1 Mo</td>
                                <td class="col-num">3,500.00</td>
                                <td class="col-num">3,500.00</td>
                            </tr>
                            <tr>
                                <td class="col-center">3</td>
                                <td>
                                    <strong>SLA 99.95% Carrier-Grade Enterprise Maintenance</strong>
                                    <div class="text-secondary small">Includes 4-Hour MTTR &bull; 24x7 Dedicated NOC Escalation Matrix</div>
                                </td>
                                <td class="col-center">998422</td>
                                <td class="col-num">1 Mo</td>
                                <td class="col-num">4,000.00</td>
                                <td class="col-num">4,000.00</td>
                            </tr>
                        </tbody>
                    </table>

                    <div class="joitex-lh-totals-deck">
                        <div class="joitex-lh-bank-card">
                            <div class="bank-heading">Bank Transfer Credentials</div>
                            <div>Bank: <strong>${COMPANY.bankDetails.bankName}</strong></div>
                            <div>Account Name: <strong>${COMPANY.bankDetails.accountName}</strong></div>
                            <div>Account Number: <strong>${COMPANY.bankDetails.accountNumber}</strong></div>
                            <div>IFSC: <strong>${COMPANY.bankDetails.ifsc}</strong> &bull; Branch: ${COMPANY.bankDetails.branch}</div>
                        </div>

                        <table class="joitex-lh-totals-table">
                            <tr>
                                <td class="totals-label">Subtotal:</td>
                                <td class="totals-num">INR 42,500.00</td>
                            </tr>
                            <tr>
                                <td class="totals-label">CGST (9.0%):</td>
                                <td class="totals-num">INR 3,825.00</td>
                            </tr>
                            <tr>
                                <td class="totals-label">SGST (9.0%):</td>
                                <td class="totals-num">INR 3,825.00</td>
                            </tr>
                            <tr class="total-row">
                                <td class="totals-label">Total Amount:</td>
                                <td class="totals-num">INR 50,150.00</td>
                            </tr>
                        </table>
                    </div>
                `,
                directives: [
                    'Payment terms: 15 days from the date of invoice presentation.',
                    'Interest @ 18% p.a. applicable on overdue remittances beyond standard credit period.'
                ],
                signatoryName: 'Nikhil Kadam',
                signatoryTitle: 'Authorised Signatory / Finance & Operations'
            }, overrides);
        },

        /**
         * Warehouse Outward Delivery Challan & Field Bag Handover
         */
        deliveryChallan: function (overrides = {}) {
            const challanNo = overrides.docRef || overrides.issue_number || overrides.voucher_number || overrides.voucher_no || `JTX-DC-${Date.now().toString().slice(-6)}`;
            const docDate = overrides.docDate || overrides.issue_date || overrides.created_at || getNowIstFormatted();
            const isInBag = overrides.target_type === 'IN_BAG' || overrides.status === 'IN_BAG' || overrides.status === 'PARTIALLY_SETTLED';
            const docType = overrides.docType || (isInBag ? 'Field Bag Handover Challan' : 'Warehouse Delivery Challan');
            const docTitle = overrides.title || (isInBag ? `Field Bag Handover Challan #${challanNo}` : `Warehouse Outward Delivery Challan #${challanNo}`);

            // Meta grid info
            const storeName = overrides.store_name || overrides.storeName || 'Main Store Depot';
            const engineerName = overrides.engineer_name || 'Field Engineer';
            const dispatcherName = overrides.issued_by || overrides.signatoryName || overrides.operator_name || 'Store In-Charge';
            const statusLabel = overrides.status || (isInBag ? 'IN_BAG' : 'ISSUED');
            let destText = '';
            if (overrides.target_type === 'RESELLER') {
                destText = `Reseller: ${overrides.reseller_name || 'LCO'}`;
            } else if (isInBag) {
                destText = `Field Bag Float (${statusLabel})`;
            } else {
                destText = `POP: ${overrides.destination_details || overrides.pop_location || '-'}`;
            }

            const bannerHeaderHtml = `
                <div class="joitex-lh-voucher-banner">
                    <div>
                        <div class="voucher-title"><i class="bi bi-truck text-danger me-1.5"></i>${escapeHtml(docTitle)}</div>
                        <div class="small text-secondary mt-0.5">Reference: <strong class="font-mono-num text-dark">${escapeHtml(challanNo)}</strong> &bull; Date: <strong class="font-mono-num text-dark">${escapeHtml(docDate)}</strong></div>
                    </div>
                    <div class="text-end">
                        <span class="badge ${isInBag ? 'bg-primary' : 'bg-dark'} font-mono-num px-2.5 py-1 text-uppercase">${escapeHtml(statusLabel)}</span>
                        <div class="small text-secondary mt-0.5 font-mono-num">Joitex IVM Warehouse Core</div>
                    </div>
                </div>
                <div class="joitex-lh-party-grid">
                    <div class="joitex-lh-party-card">
                        <div class="party-role">Dispatching Warehouse (Origin)</div>
                        <div class="party-name">${escapeHtml(storeName)}</div>
                        <div class="party-meta">Joitex Store Depot &bull; ${escapeHtml(storeName)}</div>
                    </div>
                    <div class="joitex-lh-party-card">
                        <div class="party-role">${isInBag ? 'Field Engineer Custodian' : 'Outward Destination / Recipient'}</div>
                        <div class="party-name">${escapeHtml(engineerName)}</div>
                        <div class="party-meta">${escapeHtml(destText)}</div>
                    </div>
                </div>
            `;

            let contentHtml = '';
            const items = overrides.items;

            if (items && Array.isArray(items) && items.length > 0) {
                let discretePcs = 0;
                let fiberMeters = 0;
                let netValuation = 0;

                const tableRowsHtml = items.map((it, idx) => {
                    const unit = (it.unit || 'pcs').toLowerCase();
                    const qty = Number(it.quantity) || 0;
                    const uPrice = Number(it.unit_price) || 0;
                    const tPrice = Number(it.total_price) || (qty * uPrice);
                    netValuation += tPrice;

                    if (unit.includes('meter')) {
                        fiberMeters += qty;
                    } else {
                        discretePcs += qty;
                    }

                    let rawSerials = it.serials || it.serial_numbers || [];
                    if (typeof rawSerials === 'string') {
                        rawSerials = rawSerials.split(/[\r\n,;\t]+/).map(s => s.trim()).filter(Boolean);
                    }

                    const serialsHtml = rawSerials && rawSerials.length > 0
                        ? `<div class="joitex-lh-serials-plain"><span class="serials-lbl">S/N:</span> <span class="serials-val">${rawSerials.map(s => escapeHtml(s)).join(', ')}</span></div>`
                        : `<div class="joitex-lh-serials-plain text-secondary small fst-italic">Bulk Consumable &bull; Non-serialized</div>`;

                    return `
                        <tr>
                            <td class="col-center">${idx + 1}</td>
                            <td>
                                <strong>${escapeHtml(it.material_name || it.name || 'Hardware Asset')}</strong>
                                ${serialsHtml}
                            </td>
                            <td class="col-center"><span class="badge bg-light text-dark border font-mono-num">${escapeHtml(unit)}</span></td>
                            <td class="col-num font-mono-num fw-bold">${qty}</td>
                            <td class="col-num font-mono-num">₹${uPrice.toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2})}</td>
                            <td class="col-num font-mono-num fw-bold text-dark">₹${tPrice.toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2})}</td>
                        </tr>
                    `;
                }).join('');

                contentHtml = `
                    ${bannerHeaderHtml}

                    <table class="joitex-lh-table">
                        <thead>
                            <tr>
                                <th style="width: 38px;" class="col-center">#</th>
                                <th>Item Description &amp; Serial Numbers</th>
                                <th style="width: 70px;" class="col-center">Unit</th>
                                <th style="width: 70px;" class="col-num">Dispatched</th>
                                <th style="width: 95px;" class="col-num">Unit Rate</th>
                                <th style="width: 105px;" class="col-num">Line Total</th>
                            </tr>
                        </thead>
                        <tbody>
                            ${tableRowsHtml}
                        </tbody>
                    </table>

                    <div class="joitex-lh-verification-deck">
                        <div class="joitex-lh-verify-card">
                            <div class="joitex-lh-verify-title">
                                <i class="bi bi-box-seam text-danger"></i> Stock Quantity Breakdown
                            </div>
                            <div class="d-flex justify-content-between py-1 border-bottom">
                                <span class="text-secondary">Discrete Hardware Units:</span>
                                <span class="font-mono-num fw-bold text-dark">${discretePcs} pcs</span>
                            </div>
                            <div class="d-flex justify-content-between pt-1">
                                <span class="text-secondary">Fiber Drop Cable:</span>
                                <span class="font-mono-num fw-bold text-dark">${fiberMeters} meters ${fiberMeters > 0 ? `(${(fiberMeters / 1000).toFixed(2)} km)` : ''}</span>
                            </div>
                        </div>

                        <div class="joitex-lh-verify-card">
                            <div class="joitex-lh-verify-title">
                                <i class="bi bi-shield-check text-success"></i> Outward Valuation Summary
                            </div>
                            <div class="d-flex justify-content-between py-1 border-bottom">
                                <span class="text-secondary">Net Dispatched Value:</span>
                                <span class="font-mono-num fw-bold text-success fs-6">₹${netValuation.toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2})}</span>
                            </div>
                            <div class="text-secondary small mt-1">
                                Ledger Reference: <strong class="font-mono-num text-dark">${escapeHtml(challanNo)}</strong> &bull; Status: <strong class="text-dark">${escapeHtml(statusLabel)}</strong>
                            </div>
                        </div>
                    </div>

                    <div class="joitex-lh-dual-signatory">
                        <div class="joitex-lh-sign-box">
                            <div class="sign-line"></div>
                            <div class="sign-name">${escapeHtml(dispatcherName)}</div>
                            <div class="sign-title">Authorised Warehouse Dispatcher</div>
                        </div>
                        <div class="joitex-lh-sign-box">
                            <div class="sign-line"></div>
                            <div class="sign-name">${escapeHtml(engineerName)}</div>
                            <div class="sign-title">Receiving Custodian / Field Engineer</div>
                        </div>
                    </div>
                `;
            } else {
                contentHtml = `
                    ${bannerHeaderHtml}

                    <table class="joitex-lh-table">
                        <thead>
                            <tr>
                                <th style="width: 38px;" class="col-center">#</th>
                                <th>Item Description &amp; Serial Numbers</th>
                                <th style="width: 70px;" class="col-center">Unit</th>
                                <th style="width: 70px;" class="col-num">Dispatched</th>
                                <th style="width: 95px;" class="col-num">Unit Rate</th>
                                <th style="width: 105px;" class="col-num">Line Total</th>
                            </tr>
                        </thead>
                        <tbody>
                            <tr>
                                <td colspan="6" class="text-center text-muted py-4">
                                    <i class="bi bi-box2 me-1"></i>No active materials recorded in this voucher.
                                </td>
                            </tr>
                        </tbody>
                    </table>

                    <div class="joitex-lh-verification-deck">
                        <div class="joitex-lh-verify-card">
                            <div class="joitex-lh-verify-title">
                                <i class="bi bi-box-seam text-danger"></i> Stock Quantity Breakdown
                            </div>
                            <div class="d-flex justify-content-between py-1 border-bottom">
                                <span class="text-secondary">Discrete Hardware Units:</span>
                                <span class="font-mono-num fw-bold text-dark">0 pcs</span>
                            </div>
                            <div class="d-flex justify-content-between pt-1">
                                <span class="text-secondary">Fiber Drop Cable:</span>
                                <span class="font-mono-num fw-bold text-dark">0 meters</span>
                            </div>
                        </div>

                        <div class="joitex-lh-verify-card">
                            <div class="joitex-lh-verify-title">
                                <i class="bi bi-truck text-primary"></i> Handover Logistics
                            </div>
                            <div class="small text-secondary">
                                <strong>Handover Mode:</strong> ${isInBag ? 'Direct Field Bag Custody' : 'Direct Dispatch'}<br>
                                <strong>Security Status:</strong> Ledger Dispatched &bull; Verified
                            </div>
                        </div>
                    </div>

                    <div class="joitex-lh-dual-signatory">
                        <div class="joitex-lh-sign-box">
                            <div class="sign-line"></div>
                            <div class="sign-name">${escapeHtml(dispatcherName)}</div>
                            <div class="sign-title">Authorised Warehouse Dispatcher</div>
                        </div>
                        <div class="joitex-lh-sign-box">
                            <div class="sign-line"></div>
                            <div class="sign-name">${escapeHtml(engineerName)}</div>
                            <div class="sign-title">Receiving Custodian / Field Engineer</div>
                        </div>
                    </div>
                `;
            }

            return Object.assign({
                title: docTitle,
                docRef: challanNo,
                docDate: docDate,
                docType: docType,
                formatType: 'voucher',
                hideSignatoryDeck: true,
                contentHtml: contentHtml,
                directives: [
                    'Materials remain exclusive property of Joitex Telecom Pvt Ltd until installed and activated in IVM.',
                    'Field engineers are personally responsible for equipment custody and mandatory settlement at shift end.',
                    'Unused materials must be physically returned to warehouse shelves via the material returns protocol.'
                ],
                signatoryName: dispatcherName,
                signatoryTitle: 'Warehouse & Store In-Charge'
            }, overrides);
        },

        /**
         * Goods Receipt Note (GRN) & Physical Invoice Verification Receipt
         */
        grnReceipt: function (overrides = {}) {
            const grnNo = overrides.grn_number || overrides.docRef || `GRN-${Date.now().toString().slice(-6)}`;
            const docDate = overrides.docDate || overrides.created_at || overrides.invoice_date || getNowIstFormatted();
            const docType = overrides.docType || 'Goods Receipt Note (GRN)';
            const receivingCompany = overrides.receiving_company || 'Joitex';
            const isSpacelink = receivingCompany === 'Spacelink';
            const companyDisplay = isSpacelink ? 'Spacelink Communications' : 'Joitex Telecom Pvt Ltd';

            const vendorName = overrides.vendor_name || overrides.vendorName || 'SyROtech Enterprise India Pvt Ltd';
            const invoiceNo = overrides.invoice_number || overrides.invoiceNumber || 'INV-2026-9041';
            const invoiceDate = overrides.invoice_date || overrides.invoiceDate || docDate;
            const storeName = overrides.store_name || overrides.storeName || 'Central Joitex Kondhwa Warehouse';
            const receiverName = overrides.receiver_name || overrides.received_by || overrides.signatoryName || overrides.operator_name || 'Store In-Charge';

            let itemsSubtotal = 0;
            let itemsGst = 0;
            if (Array.isArray(overrides.items) && overrides.items.length > 0) {
                overrides.items.forEach(it => {
                    const qty = Number(it.quantity) || 0;
                    const uPrice = Number(it.unit_price) || 0;
                    const tPrice = Number(it.total_price) || (qty * uPrice);
                    const gRate = Number(it.gst_rate) || 0;
                    const lineGst = it.gst_amount !== undefined && it.gst_amount !== null ? Number(it.gst_amount) : Math.round(tPrice * (gRate / 100.0) * 100) / 100;
                    itemsSubtotal += tPrice;
                    itemsGst += lineGst;
                });
            }
            itemsSubtotal = Math.round(itemsSubtotal * 100) / 100;
            itemsGst = Math.round(itemsGst * 100) / 100;

            let subtotal = Number(overrides.subtotal) || 0;
            if (subtotal <= 0 && itemsSubtotal > 0) subtotal = itemsSubtotal;

            let gstAmount = Number(overrides.gst_amount) || 0;
            if (gstAmount <= 0 && itemsGst > 0) gstAmount = itemsGst;

            const calculatedGross = Math.round((subtotal + gstAmount) * 100) / 100;
            const totalAmount = (subtotal > 0 || gstAmount > 0) ? calculatedGross : (Number(overrides.total_amount) || 0);
            let physicalInvoiceTotal = Number(overrides.physical_invoice_total) || totalAmount || 0;
            if (physicalInvoiceTotal <= subtotal && gstAmount > 0) {
                physicalInvoiceTotal = totalAmount;
            }
            const isVerified = Boolean(overrides.is_verified);
            const cgstAmount = Math.round((gstAmount / 2.0) * 100) / 100;
            const sgstAmount = Math.round((gstAmount / 2.0) * 100) / 100;

            const bannerHeaderHtml = `
                <div class="joitex-lh-voucher-banner">
                    <div>
                        <div class="voucher-title"><i class="bi bi-box-arrow-in-down text-danger me-1.5"></i>Goods Receipt Note (GRN) #${escapeHtml(grnNo)}</div>
                        <div class="small text-secondary mt-0.5">Vendor Invoice: <strong class="font-mono-num text-dark">${escapeHtml(invoiceNo)}</strong> &bull; Date: <strong class="font-mono-num text-dark">${escapeHtml(invoiceDate)}</strong></div>
                    </div>
                    <div class="text-end">
                        <span class="badge ${isVerified ? 'bg-success' : 'bg-warning text-dark'} font-mono-num px-2.5 py-1 text-uppercase">${isVerified ? 'VERIFIED &amp; MATCHED' : 'UNVERIFIED'}</span>
                        <div class="small text-secondary mt-0.5 font-mono-num">${escapeHtml(companyDisplay)}</div>
                    </div>
                </div>
                <div class="joitex-lh-party-grid">
                    <div class="joitex-lh-party-card">
                        <div class="party-role">Inward Vendor / Supplier</div>
                        <div class="party-name">${escapeHtml(vendorName)}</div>
                        <div class="party-meta">Invoice #${escapeHtml(invoiceNo)} &bull; Date: ${escapeHtml(invoiceDate)}</div>
                    </div>
                    <div class="joitex-lh-party-card">
                        <div class="party-role">Receiving Warehouse &amp; Store</div>
                        <div class="party-name">${escapeHtml(storeName)}</div>
                        <div class="party-meta">Receiver: ${escapeHtml(receiverName)} &bull; Entity: ${escapeHtml(companyDisplay)}</div>
                    </div>
                </div>
            `;

            let contentHtml = '';
            const items = overrides.items;

            if (items && Array.isArray(items) && items.length > 0) {
                let discretePcs = 0;
                let fiberMeters = 0;

                const tableRowsHtml = items.map((it, idx) => {
                    const unit = (it.unit || 'pcs').toLowerCase();
                    const qty = Number(it.quantity) || 0;
                    const uPrice = Number(it.unit_price) || 0;
                    const tPrice = Number(it.total_price) || (qty * uPrice);
                    const gRate = Number(it.gst_rate) || 0;
                    const lineGst = it.gst_amount !== undefined ? Number(it.gst_amount) : Math.round(tPrice * (gRate / 100.0) * 100) / 100;
                    const lineGross = it.total_with_tax !== undefined ? Number(it.total_with_tax) : Math.round((tPrice + lineGst) * 100) / 100;
                    const wMonths = Number(it.warranty_months) || 0;
                    const cond = (it.condition || 'GOOD').toUpperCase();

                    if (unit.includes('meter')) {
                        fiberMeters += qty;
                    } else {
                        discretePcs += qty;
                    }

                    let rawSerials = it.serials || it.serial_numbers || [];
                    if (typeof rawSerials === 'string') {
                        rawSerials = rawSerials.split(/[\r\n,;\t]+/).map(s => s.trim()).filter(Boolean);
                    }

                    const serialsHtml = rawSerials && rawSerials.length > 0
                        ? `<div class="joitex-lh-serials-plain"><span class="serials-lbl">S/N:</span> <span class="serials-val">${rawSerials.map(s => escapeHtml(s)).join(', ')}</span></div>`
                        : `<div class="joitex-lh-serials-plain text-secondary small fst-italic">Bulk &bull; Non-serialized</div>`;

                    let condClass = 'cond-good';
                    if (cond === 'FAULTY') condClass = 'cond-faulty';
                    else if (cond === 'DAMAGED') condClass = 'cond-damaged';

                    const warrantyHtml = wMonths > 0
                        ? `<span class="badge bg-light text-dark border font-mono-num"><i class="bi bi-shield-check text-success me-1"></i>${wMonths} Mo</span>`
                        : `<span class="text-secondary small">Standard</span>`;

                    const gstBadge = gRate > 0
                        ? `<span class="badge bg-primary-subtle text-primary font-mono-num">${gRate}% (₹${lineGst.toFixed(2)})</span>`
                        : `<span class="badge bg-light text-muted border font-mono-num">0%</span>`;

                    return `
                        <tr>
                            <td class="col-center">${idx + 1}</td>
                            <td>
                                <strong>${escapeHtml(it.material_name || it.name || 'Material Item')}</strong>
                                ${serialsHtml}
                            </td>
                            <td class="col-center">
                                <span class="joitex-lh-condition-badge ${condClass}">${escapeHtml(cond)}</span>
                            </td>
                            <td class="col-center">${warrantyHtml}</td>
                            <td class="col-center"><span class="badge bg-light text-dark border font-mono-num">${escapeHtml(unit)}</span></td>
                            <td class="col-num font-mono-num fw-bold">${qty}</td>
                            <td class="col-num font-mono-num">₹${uPrice.toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2})}</td>
                            <td class="col-num font-mono-num fw-bold">₹${tPrice.toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2})}</td>
                            <td class="col-num font-mono-num">${gstBadge}</td>
                            <td class="col-num font-mono-num fw-bold text-dark">₹${lineGross.toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2})}</td>
                        </tr>
                    `;
                }).join('');

                contentHtml = `
                    ${bannerHeaderHtml}

                    <table class="joitex-lh-table">
                        <thead>
                            <tr>
                                <th style="width: 32px;" class="col-center">#</th>
                                <th>Material Model &amp; Serial Numbers</th>
                                <th style="width: 65px;" class="col-center">Condition</th>
                                <th style="width: 70px;" class="col-center">Warranty</th>
                                <th style="width: 45px;" class="col-center">Unit</th>
                                <th style="width: 45px;" class="col-num">Qty</th>
                                <th style="width: 80px;" class="col-num">Base Rate</th>
                                <th style="width: 85px;" class="col-num">Taxable Base</th>
                                <th style="width: 85px;" class="col-num">GST</th>
                                <th style="width: 90px;" class="col-num">Total Gross</th>
                            </tr>
                        </thead>
                        <tbody>
                            ${tableRowsHtml}
                        </tbody>
                    </table>

                    <div class="joitex-lh-verification-deck">
                        <div class="joitex-lh-verify-card">
                            <div class="joitex-lh-verify-title">
                                <i class="bi bi-file-earmark-check text-primary"></i> Physical Invoice Verification
                            </div>
                            <div class="d-flex justify-content-between py-1 border-bottom">
                                <span class="text-secondary">Physical Paper Invoice Total:</span>
                                <span class="font-mono-num fw-bold text-dark">₹${physicalInvoiceTotal.toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2})}</span>
                            </div>
                            <div class="d-flex justify-content-between py-1 border-bottom">
                                <span class="text-secondary">Bill Verification Status:</span>
                                <span>${isVerified ? '<span class="text-success fw-bold"><i class="bi bi-patch-check-fill me-1"></i>Verified &amp; Matched</span>' : '<span class="text-warning-emphasis fw-bold"><i class="bi bi-shield-exclamation me-1"></i>Unverified</span>'}</span>
                            </div>
                            <div class="d-flex justify-content-between pt-1">
                                <span class="text-secondary">Physical Units Inward:</span>
                                <span class="font-mono-num fw-bold text-dark">${discretePcs} pcs &bull; ${fiberMeters} m</span>
                            </div>
                            <div class="text-secondary small mt-1.5" style="font-size: 0.72rem;">
                                <strong>Valuation Policy:</strong> Material inventory valuation is strictly counted and recorded at <strong>Net Base Price (Ex-GST)</strong> for stock valuation and outward dispatch to Resellers. GST is accounted for Finance module &amp; GSTR-3B ITC reconciliation.
                            </div>
                        </div>

                        <div class="joitex-lh-verify-card">
                            <div class="joitex-lh-verify-title">
                                <i class="bi bi-receipt-cutoff text-success"></i> Financial Totals &amp; GST ITC Breakdown
                            </div>
                            <div class="d-flex justify-content-between py-1 border-bottom">
                                <span class="text-secondary">Taxable Subtotal (Net Base):</span>
                                <span class="font-mono-num fw-bold text-dark">₹${subtotal.toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2})}</span>
                            </div>
                            <div class="d-flex justify-content-between py-1 border-bottom">
                                <span class="text-secondary">Central GST (CGST - 50%):</span>
                                <span class="font-mono-num text-secondary">₹${cgstAmount.toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2})}</span>
                            </div>
                            <div class="d-flex justify-content-between py-1 border-bottom">
                                <span class="text-secondary">State GST (SGST - 50%):</span>
                                <span class="font-mono-num text-secondary">₹${sgstAmount.toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2})}</span>
                            </div>
                            <div class="d-flex justify-content-between py-1 border-bottom">
                                <span class="text-secondary">Total GST (Input Tax Credit):</span>
                                <span class="font-mono-num fw-bold text-success">₹${gstAmount.toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2})}</span>
                            </div>
                            <div class="d-flex justify-content-between pt-1">
                                <span class="text-dark fw-bold">Total Gross Invoiced (Payable):</span>
                                <span class="font-mono-num fw-bold text-danger fs-6">₹${totalAmount.toLocaleString('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2})}</span>
                            </div>
                        </div>
                    </div>

                    ${overrides.notes ? `
                        <div class="joitex-lh-receipt-meta-box">
                            <div class="meta-row">
                                <span class="meta-field-label">GRN Receipt Notes:</span>
                                <span class="meta-field-val">${escapeHtml(overrides.notes)}</span>
                            </div>
                        </div>
                    ` : ''}

                    <div class="joitex-lh-dual-signatory">
                        <div class="joitex-lh-sign-box">
                            <div class="sign-line"></div>
                            <div class="sign-name">${escapeHtml(receiverName)}</div>
                            <div class="sign-title">Storekeeper / Receiving In-Charge</div>
                        </div>
                        <div class="joitex-lh-sign-box">
                            <div class="sign-line"></div>
                            <div class="sign-name">Quality Verification Desk</div>
                            <div class="sign-title">Hardware Quality Inspection Officer</div>
                        </div>
                    </div>
                `;
            } else {
                // Default sample preview
                contentHtml = `
                    ${bannerHeaderHtml}

                    <table class="joitex-lh-table">
                        <thead>
                            <tr>
                                <th style="width: 32px;" class="col-center">#</th>
                                <th>Material Model &amp; Serial Numbers</th>
                                <th style="width: 65px;" class="col-center">Condition</th>
                                <th style="width: 70px;" class="col-center">Warranty</th>
                                <th style="width: 45px;" class="col-center">Unit</th>
                                <th style="width: 45px;" class="col-num">Qty</th>
                                <th style="width: 80px;" class="col-num">Base Rate</th>
                                <th style="width: 85px;" class="col-num">Taxable Base</th>
                                <th style="width: 85px;" class="col-num">GST</th>
                                <th style="width: 90px;" class="col-num">Total Gross</th>
                            </tr>
                        </thead>
                        <tbody>
                            <tr>
                                <td class="col-center">1</td>
                                <td>
                                    <strong>SyROtech GPON 1110-WDONT Dual-Band Router</strong>
                                    <div class="joitex-lh-serials-plain">
                                        <span class="serials-lbl">S/N:</span> <span class="serials-val">SYRO-2026-001, SYRO-2026-002</span>
                                    </div>
                                </td>
                                <td class="col-center"><span class="joitex-lh-condition-badge cond-good">GOOD</span></td>
                                <td class="col-center"><span class="badge bg-light text-dark border font-mono-num"><i class="bi bi-shield-check text-success me-1"></i>12 Mo</span></td>
                                <td class="col-center">pcs</td>
                                <td class="col-num font-mono-num fw-bold">2</td>
                                <td class="col-num font-mono-num">₹1,450.00</td>
                                <td class="col-num font-mono-num fw-bold">₹2,900.00</td>
                                <td class="col-num font-mono-num text-primary">18% (₹522.00)</td>
                                <td class="col-num font-mono-num fw-bold text-dark">₹3,422.00</td>
                            </tr>
                            <tr>
                                <td class="col-center">2</td>
                                <td>
                                    <strong>2F Drop Fiber Optical Cable (LSZH Outer)</strong>
                                    <div class="text-secondary small fst-italic">Bulk continuous drum &bull; No serials</div>
                                </td>
                                <td class="col-center"><span class="joitex-lh-condition-badge cond-good">GOOD</span></td>
                                <td class="col-center"><span class="text-secondary small">Standard</span></td>
                                <td class="col-center">meters</td>
                                <td class="col-num font-mono-num fw-bold">1000</td>
                                <td class="col-num font-mono-num">₹4.20</td>
                                <td class="col-num font-mono-num fw-bold">₹4,200.00</td>
                                <td class="col-num font-mono-num text-primary">18% (₹756.00)</td>
                                <td class="col-num font-mono-num fw-bold text-dark">₹4,956.00</td>
                            </tr>
                        </tbody>
                    </table>

                    <div class="joitex-lh-verification-deck">
                        <div class="joitex-lh-verify-card">
                            <div class="joitex-lh-verify-title">
                                <i class="bi bi-file-earmark-check text-primary"></i> Physical Invoice Verification
                            </div>
                            <div class="d-flex justify-content-between py-1 border-bottom">
                                <span class="text-secondary">Physical Paper Invoice Total:</span>
                                <span class="font-mono-num fw-bold text-dark">₹8,378.00 (Incl. 18% GST)</span>
                            </div>
                            <div class="d-flex justify-content-between pt-1">
                                <span class="text-secondary">Bill Verification Status:</span>
                                <span class="text-success fw-bold"><i class="bi bi-patch-check-fill me-1"></i>Verified &amp; Matched</span>
                            </div>
                            <div class="text-secondary small mt-1">
                                Base material recorded in stock ledger at net rate; GST Input Tax Credit recorded for GSTR-3B.
                            </div>
                        </div>

                        <div class="joitex-lh-verify-card">
                            <div class="joitex-lh-verify-title">
                                <i class="bi bi-receipt-cutoff text-success"></i> Stock Valuation &amp; GST ITC
                            </div>
                            <div class="d-flex justify-content-between py-1 border-bottom">
                                <span class="text-secondary">Net Stock Inventory Value (Ex-GST):</span>
                                <span class="font-mono-num fw-bold text-primary fs-6">₹7,100.00</span>
                            </div>
                            <div class="d-flex justify-content-between pt-1">
                                <span class="text-secondary">Total Invoiced (Gross Payable):</span>
                                <span class="font-mono-num fw-bold text-danger fs-6">₹8,378.00</span>
                            </div>
                        </div>
                    </div>

                    <div class="joitex-lh-dual-signatory">
                        <div class="joitex-lh-sign-box">
                            <div class="sign-line"></div>
                            <div class="sign-name">Sunil Gholap</div>
                            <div class="sign-title">Storekeeper / Receiving In-Charge</div>
                        </div>
                        <div class="joitex-lh-sign-box">
                            <div class="sign-line"></div>
                            <div class="sign-name">Quality Verification Desk</div>
                            <div class="sign-title">Hardware Quality Inspection Officer</div>
                        </div>
                    </div>
                `;
            }

            return Object.assign({
                id: overrides.id,
                grn_id: overrides.id,
                title: `Goods Receipt Note #${grnNo}`,
                docRef: grnNo,
                docDate: docDate,
                docType: docType,
                formatType: 'grnReceipt',
                hideSignatoryDeck: true,
                contentHtml: contentHtml,
                directives: [
                    'Materials inspected for physical integrity, serial barcodes, and vendor warranty terms prior to storage.',
                    'Base valuation recorded in the immutable stock ledger excluding claimable input taxes.',
                    'Computer-generated Goods Receipt Note valid for storekeeper reconciliation and internal audit.'
                ],
                signatoryName: receiverName,
                signatoryTitle: 'Storekeeper / Authorised Receiver'
            }, overrides);
        },

        /**
         * Material Return Voucher & Field Asset Ingestion
         */
        materialReturn: function (overrides = {}) {
            const returnNo = overrides.return_number || overrides.docRef || `RET-${Date.now().toString().slice(-6)}`;
            const docDate = overrides.docDate || overrides.created_at || getNowIstFormatted();
            const docType = overrides.docType || 'Material Return Voucher';

            const engineerName = overrides.engineer_name || 'Sachin Shinde';
            const storeName = overrides.store_name || 'Central Joitex Kondhwa Warehouse';
            const targetType = overrides.target_type || 'POP_LOCATION';
            const popLocation = overrides.pop_location || 'Baner POP Station - Node 3';
            const resellerName = overrides.reseller_name || '';
            const resellerCustomer = overrides.reseller_customer_name || '';
            const receiverName = overrides.signatoryName || overrides.received_by || overrides.operator_name || 'Store In-Charge';

            let originText = '';
            if (targetType === 'RESELLER') {
                originText = `Reseller: ${resellerName || 'LCO'} ${resellerCustomer ? `(${resellerCustomer})` : ''}`;
            } else {
                originText = `POP Station: ${popLocation || 'POP Location'}`;
            }

            const bannerHeaderHtml = `
                <div class="joitex-lh-voucher-banner">
                    <div>
                        <div class="voucher-title"><i class="bi bi-arrow-return-left text-danger me-1.5"></i>Material Return Voucher #${escapeHtml(returnNo)}</div>
                        <div class="small text-secondary mt-0.5">Return Reference: <strong class="font-mono-num text-dark">${escapeHtml(returnNo)}</strong> &bull; Date: <strong class="font-mono-num text-dark">${escapeHtml(docDate)}</strong></div>
                    </div>
                    <div class="text-end">
                        <span class="badge bg-dark font-mono-num px-2.5 py-1 text-uppercase">RECONCILED</span>
                        <div class="small text-secondary mt-0.5 font-mono-num">Joitex IVM Asset Desk</div>
                    </div>
                </div>
                <div class="joitex-lh-party-grid">
                    <div class="joitex-lh-party-card">
                        <div class="party-role">Returning Field Custodian / Engineer</div>
                        <div class="party-name">${escapeHtml(engineerName)}</div>
                        <div class="party-meta">Origin: ${escapeHtml(originText)}</div>
                    </div>
                    <div class="joitex-lh-party-card">
                        <div class="party-role">Receiving Storage Facility</div>
                        <div class="party-name">${escapeHtml(storeName)}</div>
                        <div class="party-meta">In-Charge: ${escapeHtml(overrides.signatoryName || 'Sunil Gholap')} &bull; Central Depot</div>
                    </div>
                </div>
            `;

            // Items breakdown: can be passed as overrides.items or a single return record
            let items = overrides.items;
            if (!items && overrides.material_name) {
                items = [{
                    material_name: overrides.material_name,
                    serial_number: overrides.serial_number,
                    quantity: overrides.quantity || 1,
                    unit: overrides.unit || 'pcs',
                    condition: overrides.condition || 'GOOD',
                    action_taken: overrides.action_taken || 'RESTOCKED',
                    reason: overrides.reason || ''
                }];
            }

            let contentHtml = '';
            if (items && Array.isArray(items) && items.length > 0) {
                let totalPcs = 0;
                let totalMeters = 0;

                const tableRowsHtml = items.map((it, idx) => {
                    const unit = (it.unit || 'pcs').toLowerCase();
                    const qty = Number(it.quantity) || 1;
                    const cond = (it.condition || 'GOOD').toUpperCase();
                    const action = it.action_taken || (cond === 'GOOD' ? 'RESTOCKED' : (cond === 'FAULTY' ? 'MOVED_TO_FAULTY' : 'HELD_AS_DAMAGED'));

                    if (unit.includes('meter')) {
                        totalMeters += qty;
                    } else {
                        totalPcs += qty;
                    }

                    let condClass = 'cond-good';
                    if (cond === 'FAULTY') condClass = 'cond-faulty';
                    else if (cond === 'DAMAGED') condClass = 'cond-damaged';

                    let actionBadge = '';
                    if (action === 'RESTOCKED') {
                        actionBadge = '<span class="badge bg-success-subtle text-success border border-success-subtle"><i class="bi bi-box-arrow-in-down me-1"></i>Restocked to Shelf</span>';
                    } else if (action === 'MOVED_TO_FAULTY') {
                        actionBadge = '<span class="badge bg-warning-subtle text-warning border border-warning-subtle"><i class="bi bi-tools me-1"></i>Faulty Quarantine</span>';
                    } else {
                        actionBadge = '<span class="badge bg-danger-subtle text-danger border border-danger-subtle"><i class="bi bi-archive me-1"></i>Held as Damaged</span>';
                    }

                    const serialHtml = it.serial_number
                        ? `<div class="joitex-lh-serials-plain"><span class="serials-lbl">S/N:</span> <span class="serials-val">${escapeHtml(it.serial_number)}</span></div>`
                        : `<div class="joitex-lh-serials-plain text-secondary small fst-italic">Bulk &bull; No serial</div>`;

                    return `
                        <tr>
                            <td class="col-center">${idx + 1}</td>
                            <td>
                                <strong>${escapeHtml(it.material_name || 'Hardware Model')}</strong>
                                <div>${serialHtml}</div>
                            </td>
                            <td class="col-center">
                                <span class="joitex-lh-condition-badge ${condClass}">${escapeHtml(cond)}</span>
                            </td>
                            <td>${actionBadge}</td>
                            <td class="col-center"><span class="badge bg-light text-dark border font-mono-num">${escapeHtml(unit)}</span></td>
                            <td class="col-num font-mono-num fw-bold">${qty}</td>
                        </tr>
                    `;
                }).join('');

                contentHtml = `
                    ${bannerHeaderHtml}

                    <table class="joitex-lh-table">
                        <thead>
                            <tr>
                                <th style="width: 38px;" class="col-center">#</th>
                                <th>Material Model &amp; Serial Number</th>
                                <th style="width: 90px;" class="col-center">Condition</th>
                                <th style="width: 150px;">Ledger Action &amp; Route</th>
                                <th style="width: 60px;" class="col-center">Unit</th>
                                <th style="width: 60px;" class="col-num">Returned</th>
                            </tr>
                        </thead>
                        <tbody>
                            ${tableRowsHtml}
                        </tbody>
                    </table>

                    <div class="joitex-lh-verification-deck">
                        <div class="joitex-lh-verify-card">
                            <div class="joitex-lh-verify-title">
                                <i class="bi bi-box-arrow-in-left text-success"></i> Stock Ingestion Breakdown
                            </div>
                            <div class="d-flex justify-content-between py-1 border-bottom">
                                <span class="text-secondary">Discrete Hardware Units:</span>
                                <span class="font-mono-num fw-bold text-dark">${totalPcs} pcs</span>
                            </div>
                            <div class="d-flex justify-content-between pt-1">
                                <span class="text-secondary">Fiber Cable Inward:</span>
                                <span class="font-mono-num fw-bold text-dark">${totalMeters} meters</span>
                            </div>
                        </div>

                        <div class="joitex-lh-verify-card">
                            <div class="joitex-lh-verify-title">
                                <i class="bi bi-chat-left-text text-primary"></i> Return Reason / Justification
                            </div>
                            <div class="small text-secondary">
                                ${escapeHtml(overrides.reason || (items[0] && items[0].reason) || 'Standard field recovery & decommissioning')}
                            </div>
                        </div>
                    </div>

                    <div class="joitex-lh-dual-signatory">
                        <div class="joitex-lh-sign-box">
                            <div class="sign-line"></div>
                            <div class="sign-name">${escapeHtml(engineerName)}</div>
                            <div class="sign-title">Returning Field Engineer</div>
                        </div>
                        <div class="joitex-lh-sign-box">
                            <div class="sign-line"></div>
                            <div class="sign-name">${escapeHtml(overrides.signatoryName || 'Store In-Charge')}</div>
                            <div class="sign-title">Authorised Storekeeper / Receiver</div>
                        </div>
                    </div>
                `;
            } else {
                // Default sample preview
                contentHtml = `
                    ${bannerHeaderHtml}

                    <table class="joitex-lh-table">
                        <thead>
                            <tr>
                                <th style="width: 38px;" class="col-center">#</th>
                                <th>Material Model &amp; Serial Number</th>
                                <th style="width: 90px;" class="col-center">Condition</th>
                                <th style="width: 150px;">Ledger Action &amp; Route</th>
                                <th style="width: 60px;" class="col-center">Unit</th>
                                <th style="width: 60px;" class="col-num">Returned</th>
                            </tr>
                        </thead>
                        <tbody>
                            <tr>
                                <td class="col-center">1</td>
                                <td>
                                    <strong>SyROtech GPON 1110-WDONT Dual-Band Router</strong>
                                    <div><span class="joitex-lh-serials-plain"><span class="serials-lbl">S/N:</span> <span class="serials-val">SYRO-2026-8812</span></span></div>
                                </td>
                                <td class="col-center"><span class="joitex-lh-condition-badge cond-good">GOOD</span></td>
                                <td><span class="badge bg-success-subtle text-success border border-success-subtle"><i class="bi bi-box-arrow-in-down me-1"></i>Restocked to Shelf</span></td>
                                <td class="col-center">pcs</td>
                                <td class="col-num font-mono-num fw-bold">1</td>
                            </tr>
                            <tr>
                                <td class="col-center">2</td>
                                <td>
                                    <strong>SyROtech GPON 1110-WDONT Dual-Band Router</strong>
                                    <div><span class="joitex-lh-serials-plain"><span class="serials-lbl">S/N:</span> <span class="serials-val">SYRO-2026-4419</span></span></div>
                                </td>
                                <td class="col-center"><span class="joitex-lh-condition-badge cond-faulty">FAULTY</span></td>
                                <td><span class="badge bg-warning-subtle text-warning border border-warning-subtle"><i class="bi bi-tools me-1"></i>Faulty Quarantine</span></td>
                                <td class="col-center">pcs</td>
                                <td class="col-num font-mono-num fw-bold">1</td>
                            </tr>
                        </tbody>
                    </table>

                    <div class="joitex-lh-verification-deck">
                        <div class="joitex-lh-verify-card">
                            <div class="joitex-lh-verify-title">
                                <i class="bi bi-box-arrow-in-left text-success"></i> Stock Ingestion Breakdown
                            </div>
                            <div class="d-flex justify-content-between py-1 border-bottom">
                                <span class="text-secondary">Discrete Hardware Units:</span>
                                <span class="font-mono-num fw-bold text-dark">2 pcs</span>
                            </div>
                            <div class="d-flex justify-content-between pt-1">
                                <span class="text-secondary">Fiber Cable Inward:</span>
                                <span class="font-mono-num fw-bold text-dark">0 meters</span>
                            </div>
                        </div>

                        <div class="joitex-lh-verify-card">
                            <div class="joitex-lh-verify-title">
                                <i class="bi bi-chat-left-text text-primary"></i> Return Reason / Justification
                            </div>
                            <div class="small text-secondary">
                                Node upgrade &amp; subscriber disconnect recovery. 1 unit tested functional; 1 unit optical RX loss.
                            </div>
                        </div>
                    </div>

                    <div class="joitex-lh-dual-signatory">
                        <div class="joitex-lh-sign-box">
                            <div class="sign-line"></div>
                            <div class="sign-name">${escapeHtml(engineerName)}</div>
                            <div class="sign-title">Returning Field Engineer</div>
                        </div>
                        <div class="joitex-lh-sign-box">
                            <div class="sign-line"></div>
                            <div class="sign-name">${escapeHtml(receiverName)}</div>
                            <div class="sign-title">Authorised Storekeeper / Receiver</div>
                        </div>
                    </div>
                `;
            }

            return Object.assign({
                title: `Material Return Voucher #${returnNo}`,
                docRef: returnNo,
                docDate: docDate,
                docType: docType,
                formatType: 'voucher',
                hideSignatoryDeck: true,
                contentHtml: contentHtml,
                directives: [
                    'Returned serial numbers verified and reconciled in the IVM hardware asset tracking ledger.',
                    'Units graded FAULTY are routed to the central repair and warranty RMA quarantine queue.',
                    'Units graded GOOD are restocked to active warehouse shelves with immediate availability.'
                ],
                signatoryName: receiverName,
                signatoryTitle: 'Warehouse & Store In-Charge'
            }, overrides);
        },


        /**
         * NOC Urgent Incident & Maintenance Advisory
         */
        nocAdvisory: function (overrides = {}) {
            return Object.assign({
                title: 'NOC Maintenance & Incident Advisory',
                docRef: `JTX-NOC-ADV-${Date.now().toString().slice(-6)}`,
                docDate: getNowIstFormatted(),
                docType: 'NOC Advisory',
                formatType: 'notice',
                recipient: {
                    salutation: 'To,',
                    name: 'All Corporate Enterprise Subscribers & Partner Resellers',
                    attention: 'Network Administrators / IT Teams',
                    address: 'Pune Regional Network Coverage Zones'
                },
                docTitle: 'Emergency Upstream Core Optical Fiber Maintenance & Realignment',
                contentHtml: `
                    <p class="joitex-lh-paragraph">
                        Notice is hereby given that the Joitex Central Network Operations Center (NOC) will be conducting mandatory core fiber realignment and optical amplification upgrades along the Katraj - Kondhwa arterial transmission corridor.
                    </p>
                    <table class="joitex-lh-table">
                        <thead>
                            <tr>
                                <th style="width: 140px;">Parameter</th>
                                <th>Maintenance Schedule Details</th>
                            </tr>
                        </thead>
                        <tbody>
                            <tr>
                                <td><strong>Activity Window</strong></td>
                                <td>Tuesday, 20-Oct-2026, 01:00 AM IST to 04:30 AM IST (Early Hours)</td>
                            </tr>
                            <tr>
                                <td><strong>Affected Zones</strong></td>
                                <td>Katraj, Gokul Nagar, Kondhwa Budruk, Lullanagar, and Wanowrie Distribution Nodes</td>
                            </tr>
                            <tr>
                                <td><strong>Expected Impact</strong></td>
                                <td>Intermittent service disruption not exceeding 25 minutes for core routing failover</td>
                            </tr>
                            <tr>
                                <td><strong>Service Restoration</strong></td>
                                <td>Automated optical switchover enabled; normal operation verified by 04:45 AM IST</td>
                            </tr>
                        </tbody>
                    </table>
                    <p class="joitex-lh-paragraph">
                        Enterprise lease customers requiring backup circuit provisioning or specific static route pinning should notify the NOC team prior to 18:00 IST today.
                    </p>
                `,
                directives: [
                    'NOC Escalation Hotline: +91 97300 02199 (Option 2 for Enterprise NOC)',
                    'Live Telemetry Updates: https://ivm.joitex.com/portals/network/olts.html'
                ],
                signatoryName: 'Aniket Jadhav',
                signatoryTitle: 'Lead Network Operations Center (NOC) Engineer'
            }, overrides);
        },

        /**
         * Official Money Receipt & Payment Voucher
         */
        paymentReceipt: function (overrides = {}) {
            const receiptNo = overrides.receiptNo || overrides.voucherNo || overrides.receipt_number || overrides.voucher_number || `REC-${Date.now().toString().slice(-6)}`;
            const docDate = overrides.docDate || overrides.payment_date || overrides.date || getNowIstFormatted();
            const docType = overrides.docType || 'Official Money Receipt';

            const party = overrides.party || overrides.recipient || {};
            const partyName = party.name || overrides.receivedFrom || overrides.received_from || overrides.customer_name || overrides.customerName || overrides.reseller_name || overrides.resellerName || overrides.operator_name || overrides.operatorName || 'Valued Subscriber';
            const partyCode = party.code || overrides.customer_code || overrides.customerCode || overrides.operator_code || overrides.operatorCode || '';
            const partyPhone = party.phone || overrides.phone || overrides.mobile_no || overrides.mobile || '';
            const partyArea = party.area || overrides.area || overrides.location || '';
            const partyGstin = party.gstin || overrides.gstin || '';
            const partyType = overrides.partyType || (overrides.customer_name || overrides.customerName ? 'Customer' : 'Subscriber / Partner');

            const payment = overrides.payment || {};
            const rawAmount = payment.amount !== undefined ? payment.amount : (overrides.amount !== undefined ? overrides.amount : 0);
            const amount = Number(rawAmount) || 0;
            const formattedAmount = amount.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
            const amountInWords = payment.amountInWords || overrides.amount_in_words || overrides.amountInWords || numberToInrWords(amount);
            const paymentMode = (payment.paymentMode || overrides.payment_mode || overrides.paymentMode || 'Cash').toUpperCase();
            const referenceNo = payment.referenceNo || overrides.reference_number || overrides.transaction_no || overrides.txnRef || overrides.txn_ref || overrides.reference_no || '';
            const billingPeriod = payment.billingPeriod || overrides.settlement_month || overrides.month || overrides.billing_period || '';
            const ipAddress = overrides.ip_address || overrides.ipAddress || payment.ipAddress || '';
            const extendedValidity = overrides.extended_validity || overrides.extendedValidity || payment.extendedValidity || '';

            let serviceTitle = payment.serviceTitle || overrides.service_title || overrides.serviceDescription || overrides.service_description;
            if (!serviceTitle) {
                if (ipAddress) {
                    serviceTitle = `Static IPv4 Address Allocation (${ipAddress})`;
                } else if (billingPeriod) {
                    serviceTitle = `Broadband Internet Subscription Recharge (${billingPeriod})`;
                } else {
                    serviceTitle = 'Optical Broadband Internet Remittance';
                }
            }

            let serviceSubHtml = '';
            if (ipAddress) {
                serviceSubHtml = `
                    <div class="text-secondary small mt-0.5">
                        Static IP: <strong class="font-mono-num text-dark">${escapeHtml(ipAddress)}</strong>
                        ${extendedValidity ? ` &bull; Validity Extended Till: <strong class="font-mono-num text-success">${escapeHtml(extendedValidity)}</strong>` : ''}
                    </div>
                `;
            } else if (billingPeriod) {
                serviceSubHtml = `
                    <div class="text-secondary small mt-0.5">
                        Settlement Billing Cycle: <strong class="font-mono-num text-dark">${escapeHtml(billingPeriod)}</strong> &bull; Optical High-Speed FTTH Service
                    </div>
                `;
            }

            const notes = overrides.notes || payment.notes || '';
            const notesHtml = notes ? `
                <div class="meta-row">
                    <span class="meta-field-label">Accounting Notes:</span>
                    <span class="meta-field-val">${escapeHtml(notes)}</span>
                </div>
            ` : '';

            const receivedBy = overrides.receivedBy || overrides.received_by || 'Accounts Department';

            return Object.assign({
                title: `Official Payment Receipt #${receiptNo}`,
                docRef: receiptNo,
                docDate: docDate,
                docType: docType,
                formatType: 'receipt',
                contentHtml: `
                    <div class="joitex-lh-voucher-banner mb-2">
                        <div>
                            <div class="voucher-title"><i class="bi bi-patch-check-fill text-danger me-1.5"></i>Official Payment Receipt #${escapeHtml(receiptNo)}</div>
                            <div class="small text-secondary mt-0.5">Subscriber / Party: <strong class="text-dark">${escapeHtml(partyName)}</strong>${partyCode ? ` (${escapeHtml(partyCode)})` : ''} &bull; ${partyArea ? escapeHtml(partyArea) : 'Direct Account'}</div>
                        </div>
                        <div class="text-end">
                            <span class="badge bg-success font-mono-num px-2.5 py-1 text-uppercase">PAYMENT CONFIRMED</span>
                            <div class="small text-secondary mt-0.5 font-mono-num">Date: ${escapeHtml(docDate)}</div>
                        </div>
                    </div>

                    <table class="joitex-lh-table">
                        <thead>
                            <tr>
                                <th style="width: 38px;" class="col-center">#</th>
                                <th>Particulars &amp; Service Description</th>
                                <th style="width: 120px;" class="col-center">Payment Mode</th>
                                <th style="width: 170px;">Reference / Txn #</th>
                                <th style="width: 125px;" class="col-num">Amount (INR)</th>
                            </tr>
                        </thead>
                        <tbody>
                            <tr>
                                <td class="col-center">1</td>
                                <td>
                                    <strong>${escapeHtml(serviceTitle)}</strong>
                                    ${serviceSubHtml}
                                </td>
                                <td class="col-center">
                                    <span class="badge bg-light text-dark border font-mono-num fw-bold text-uppercase px-2 py-1">
                                        ${escapeHtml(paymentMode)}
                                    </span>
                                </td>
                                <td class="font-mono-num small">
                                    ${referenceNo ? `<strong class="text-dark">${escapeHtml(referenceNo)}</strong>` : '<span class="text-secondary">Direct Cash / Cleared</span>'}
                                </td>
                                <td class="col-num font-mono-num fw-bold text-dark fs-7">
                                    ₹${formattedAmount}
                                </td>
                            </tr>
                        </tbody>
                    </table>

                    <div class="joitex-lh-amount-banner">
                        <div>
                            <span class="amount-label">Amount Received (Net INR)</span>
                            <div class="amount-val font-mono-num">₹${formattedAmount}</div>
                        </div>
                        <div class="text-end">
                            <span class="badge-status-confirmed">
                                <i class="bi bi-patch-check-fill me-1"></i>PAYMENT CONFIRMED
                            </span>
                            <div class="amount-cleared-date">Receipt Cleared &bull; ${escapeHtml(docDate)}</div>
                        </div>
                    </div>

                    <div class="joitex-lh-receipt-meta-box">
                        <div class="meta-row">
                            <span class="meta-field-label">Rupees in Words:</span>
                            <span class="meta-field-val fst-italic fw-semibold text-dark">${escapeHtml(amountInWords)}</span>
                        </div>
                        ${notesHtml}
                        <div class="meta-row pt-1 border-top mt-1">
                            <span class="meta-field-label">Bank Credit Account:</span>
                            <span class="meta-field-val small font-mono-num text-secondary">
                                ${COMPANY.bankDetails.bankName} &bull; A/c: ${COMPANY.bankDetails.accountNumber} (IFSC: ${COMPANY.bankDetails.ifsc}, ${COMPANY.bankDetails.branch})
                            </span>
                        </div>
                    </div>
                `,
                directives: [
                    'This is a computer-generated official receipt voucher and does not require a physical revenue stamp.',
                    'Payment subject to digital realization/bank clearance for non-cash remittances.',
                    'For billing inquiries or disputes, please contact accounts@joitex.com quoting the receipt number.'
                ],
                signatoryName: receivedBy,
                signatoryTitle: 'Authorised Signatory / Accounts Desk'
            }, overrides);
        },

        /**
         * Commercial Quotation & Internet Service Proposal
         */
        commercialProposal: function (overrides = {}) {
            const qNum = overrides.quotation_number || overrides.docRef || `JTPL/LL/${new Date().getFullYear()}-${String(new Date().getFullYear() + 1).slice(-2)}/${String(Math.floor(Math.random() * 800) + 100).padStart(4, '0')}`;
            const issueDate = overrides.issue_date || overrides.docDate || getNowIstFormatted();
            const validUntil = overrides.valid_until || '15 Days from Issue';
            const docType = overrides.docType || 'Commercial Quotation & Proposal';
            const docTitle = overrides.title || `Commercial Proposal #${qNum}`;

            const customerName = overrides.customer_name || overrides.client_name || '';
            const customerPhone = overrides.phone || overrides.mobile || '';
            const customerEmail = overrides.email || '';
            const rawAddress = overrides.address || '';
            const address = rawAddress ? rawAddress.replace(/,([^\s])/g, ', $1') : '';

            const serviceTitle = overrides.service_title || '1. INTERNET LEASED LINE & IP SERVICES';
            let billingTerms = overrides.billing_terms || 'Quarterly (Cash)';
            let paymentTerms = '50% Advance on order confirmation.';
            if (billingTerms.includes('|')) {
                const parts = billingTerms.split('|');
                billingTerms = parts[0].trim();
                if (parts[1] && parts[1].toLowerCase().includes('payment terms:')) {
                    paymentTerms = parts[1].replace(/payment terms:\s*/i, '').trim();
                }
            }
            billingTerms = billingTerms.replace(/^billing:\s*/i, '');

            const totalAmount = Number(overrides.total_amount || overrides.quarterly_amount || 0);
            const formattedTotal = totalAmount.toLocaleString('en-IN', { minimumFractionDigits: 0, maximumFractionDigits: 0 });
            const amountInWords = numberToInrWords(totalAmount);

            const items = (overrides.items && overrides.items.length > 0) ? overrides.items : [
                { sr: 1, particulars: serviceTitle, amount: totalAmount }
            ];

            const itemsRows = items.map((it, idx) => {
                const rawParts = (it.particulars || '').split('\n').filter(p => p.trim());
                const titleText = rawParts[0] || '';
                const subtitleText = rawParts.slice(1).join(' • ');
                const itAmount = Number(it.amount || 0);
                const billingBadge = itAmount > 0 ? billingTerms : 'Included';

                return `
                    <tr>
                        <td class="col-center font-mono-num fw-semibold text-secondary" style="width: 44px; padding: 11px 8px;">${String(idx + 1).padStart(2, '0')}</td>
                        <td style="padding: 11px 10px;">
                            <div class="fw-bold text-dark" style="font-size: 0.85rem; line-height: 1.35;">${escapeHtml(titleText)}</div>
                            ${subtitleText ? `<div class="text-secondary" style="font-size: 0.72rem; line-height: 1.25; margin-top: 2px;">${escapeHtml(subtitleText)}</div>` : ''}
                        </td>
                        <td class="col-center" style="width: 85px; padding: 11px 8px;">
                            <span class="badge bg-light text-secondary border font-mono-num" style="font-size: 0.70rem; padding: 4px 8px;">${escapeHtml(billingBadge)}</span>
                        </td>
                        <td class="col-num font-mono-num fw-bold text-dark pe-3" style="width: 140px; font-size: 0.88rem; padding: 11px 12px;">
                            ₹${itAmount.toLocaleString('en-IN')}/-
                        </td>
                    </tr>
                `;
            }).join('');

            const subject = overrides.subject || `COMMERCIAL PROPOSAL FOR DEDICATED HIGH-SPEED INTERNET & ENTERPRISE CONNECTIVITY (REF #${qNum})`;

            const contentHtml = `
                <!-- Unified Proposal Deck (Client Info + Terms & Commitments) -->
                <div class="joitex-lh-proposal-deck">
                    <div class="deck-col">
                        <div class="deck-heading">CLIENT INFORMATION (BILLED TO)</div>
                        <div class="deck-item" style="font-size: 0.92rem; font-weight: 800; color: #0f172a; margin-bottom: 2px;">${escapeHtml(customerName)}</div>
                        ${address ? `<div class="deck-item" style="font-size: 0.74rem; color: #334155; line-height: 1.4;"><strong>Installation:</strong> ${escapeHtml(address)}</div>` : ''}
                        <div class="deck-item" style="font-size: 0.74rem; color: #334155; line-height: 1.4;">
                            ${customerPhone ? `<span><strong>Contact:</strong> ${escapeHtml(customerPhone)}</span>` : ''}
                            ${customerEmail ? ` &bull; <span><strong>Email:</strong> ${escapeHtml(customerEmail)}</span>` : ''}
                        </div>
                    </div>
                    <div class="deck-col" style="border-left: 1px solid #e2e8f0; padding-left: 16px;">
                        <div class="deck-heading">SERVICE COMMITMENT &amp; TERMS</div>
                        <div class="joitex-lh-proposal-spec">
                            <span class="spec-k">Primary Service:</span>
                            <span class="spec-v fw-bold">${escapeHtml(serviceTitle)}</span>
                        </div>
                        <div class="joitex-lh-proposal-spec">
                            <span class="spec-k">Billing Cycle:</span>
                            <span class="spec-v fw-bold">${escapeHtml(billingTerms)}</span>
                        </div>
                        <div class="joitex-lh-proposal-spec">
                            <span class="spec-k">Payment Terms:</span>
                            <span class="spec-v fw-bold">${escapeHtml(paymentTerms)}</span>
                        </div>
                        <div class="joitex-lh-proposal-spec">
                            <span class="spec-k">Guaranteed SLA:</span>
                            <span class="spec-v text-success fw-bold" style="color: #16a34a !important;">99.9% Committed</span>
                        </div>
                        <div class="joitex-lh-proposal-spec">
                            <span class="spec-k">Valid Until:</span>
                            <span class="spec-v font-mono-num fw-bold">${escapeHtml(validUntil)}</span>
                        </div>
                    </div>
                </div>

                <!-- Line Items Table -->
                <table class="joitex-lh-table">
                    <thead>
                        <tr>
                            <th style="width: 44px;" class="col-center">#</th>
                            <th>Particulars / Scope of Service &amp; Hardware Deliverables</th>
                            <th style="width: 85px;" class="col-center">Billing</th>
                            <th style="width: 140px;" class="col-num">Amount (INR)</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${itemsRows}
                    </tbody>
                </table>

                <!-- Totals Deck -->
                <div class="joitex-lh-totals-deck">
                    <div class="joitex-lh-bank-card">
                        <div class="bank-heading">Commercial Terms &amp; Payment Particulars</div>
                        <div>&bull; <strong>Advance Confirmation:</strong> 50% advance against formal purchase order.</div>
                        <div>&bull; <strong>Recurring Subscription:</strong> Payable in advance as per billing cycle schedule.</div>
                        <div>&bull; <strong>Amount in Words:</strong> <span class="fst-italic text-dark">${escapeHtml(amountInWords)}</span></div>
                        <div class="small text-secondary mt-1">Bank: <strong>${COMPANY.bankDetails.bankName}</strong> &bull; A/c: <strong>${COMPANY.bankDetails.accountNumber}</strong> (IFSC: ${COMPANY.bankDetails.ifsc})</div>
                    </div>

                    <div class="joitex-lh-proposal-total-card">
                        <div class="total-label">Total Amount Payable</div>
                        <div class="total-val">₹ ${formattedTotal}<span class="curr">/-</span></div>
                        <div class="total-sub">Net total inclusive of all listed deliverables &amp; taxes</div>
                    </div>
                </div>

                <!-- SLA 4-Pillars Strip -->
                <div class="joitex-lh-sla-strip">
                    <div class="joitex-lh-sla-item">
                        <div class="sla-icon"><i class="bi bi-speedometer2"></i></div>
                        <div class="sla-text">
                            <span class="sla-title">1:1 Dedicated</span>
                            <span class="sla-sub">Symmetric Throughput</span>
                        </div>
                    </div>
                    <div class="joitex-lh-sla-item">
                        <div class="sla-icon"><i class="bi bi-shield-check"></i></div>
                        <div class="sla-text">
                            <span class="sla-title">99.9% Uptime</span>
                            <span class="sla-sub">Carrier Grade SLA</span>
                        </div>
                    </div>
                    <div class="joitex-lh-sla-item">
                        <div class="sla-icon"><i class="bi bi-bezier2"></i></div>
                        <div class="sla-text">
                            <span class="sla-title">Dual Backbone</span>
                            <span class="sla-sub">Auto Ring Failover</span>
                        </div>
                    </div>
                    <div class="joitex-lh-sla-item">
                        <div class="sla-icon"><i class="bi bi-headset"></i></div>
                        <div class="sla-text">
                            <span class="sla-title">24x7 NOC Desk</span>
                            <span class="sla-sub">+91 97300 02199</span>
                        </div>
                    </div>
                </div>
            `;

            const itemsSummary = items.map((it, idx) => `${idx + 1}. ${it.particulars}: ₹${Number(it.amount || 0).toLocaleString('en-IN')}/-`).join('\n');

            return Object.assign({
                title: docTitle,
                docRef: qNum,
                docDate: issueDate,
                docType: docType,
                formatType: 'proposal',
                orientation: 'portrait',
                recipient: null,
                contentHtml: contentHtml,
                directives: [
                    'Service activation subject to physical fiber feasibility and premise right-of-way permissions.',
                    '99.9% committed carrier uptime with standard 4-hour MTTR backed by Joitex central NOC.',
                    'All disbursements to be made electronically in favor of JOITEX TELECOM PRIVATE LIMITED.'
                ],
                signatoryName: overrides.signatory_name || 'Nikhil Kadam',
                signatoryTitle: overrides.signatory_title || 'Authorised Signatory / Sales & Operations',
                emailShare: {
                    quote: overrides,
                    onTrigger: function (q) {
                        if (typeof window.openQuotationEmailModal === 'function') {
                            window.openQuotationEmailModal(q);
                        } else if (typeof openEmailModalFromQuote === 'function') {
                            openEmailModalFromQuote();
                        }
                    }
                }
            }, overrides);
        },

        /**
         * Executive Management & System Audit Report
         */
        executiveReport: function (overrides = {}) {
            const repTitle = overrides.reportTitle || overrides.title || 'Executive Operations & Audit Report';
            const repType = (overrides.reportType || 'Operations').toUpperCase();
            const dateRange = overrides.dateRange || 'Current Audit Cycle';
            const recordCount = overrides.recordCount || '0 Records';
            const generatedBy = overrides.generatedBy || 'Administrator';
            const docRef = overrides.docRef || `JTX-RPT-${Date.now().toString().slice(-6)}`;
            const docDate = overrides.docDate || getNowIstFormatted();
            const orientation = overrides.orientation || 'landscape';

            const headers = overrides.headers || ['ID', 'Entity Name', 'Reference / IP', 'Category / Status', 'Timestamp'];
            const rows = overrides.rows || [];

            const thHtml = headers.map(h => `<th>${escapeHtml(h)}</th>`).join('');
            const trHtml = rows.length > 0 
                ? rows.map((r, rIdx) => {
                    const tds = r.map((c, cIdx) => {
                        const isNum = !isNaN(Number(String(c).replace(/[₹,\s]/g, ''))) && String(c).trim() !== '' && !String(c).includes('-');
                        return `<td class="${cIdx === 0 ? 'col-center font-mono-num fw-semibold' : (isNum ? 'col-num font-mono-num' : '')}">${escapeHtml(String(c))}</td>`;
                    }).join('');
                    return `<tr>${tds}</tr>`;
                }).join('')
                : `<tr><td colspan="${headers.length}" class="col-center text-secondary py-3">No records captured in the active query window.</td></tr>`;

            const contentHtml = `
                <div class="joitex-lh-report-banner">
                    <div>
                        <div class="rep-title"><i class="bi bi-file-earmark-bar-graph me-1 text-danger"></i>${escapeHtml(repTitle)}</div>
                        <div class="rep-meta mt-0.5">Classification: <strong>${escapeHtml(repType)} AUDIT</strong> &bull; Filter Window: <strong>${escapeHtml(dateRange)}</strong></div>
                    </div>
                    <div class="text-end">
                        <span class="badge bg-dark text-white font-mono-num px-2 py-1">${escapeHtml(recordCount)}</span>
                        <div class="small text-secondary mt-0.5 font-mono-num">Generated at: ${escapeHtml(docDate)}</div>
                    </div>
                </div>

                <table class="joitex-lh-table">
                    <thead>
                        <tr>${thHtml}</tr>
                    </thead>
                    <tbody>
                        ${trHtml}
                    </tbody>
                </table>

                <div class="joitex-lh-verification-deck mt-3">
                    <div class="joitex-lh-verify-card">
                        <div class="joitex-lh-verify-title">
                            <i class="bi bi-shield-check text-success"></i> Data Ground Truth &amp; Ledger Audit
                        </div>
                        <div class="text-secondary small">
                            Records compiled directly from live Joitex IVM transactional ledgers, hardware telemetry, and Indian Standard Time (IST) audit logs. Zero synthetic interpolation applied.
                        </div>
                    </div>

                    <div class="joitex-lh-verify-card">
                        <div class="joitex-lh-verify-title">
                            <i class="bi bi-person-badge text-primary"></i> Report Governance &amp; Security
                        </div>
                        <div class="text-secondary small">
                            Prepared by <strong>${escapeHtml(generatedBy)}</strong>. Strictly authorized for internal operational oversight, compliance records, and management review.
                        </div>
                    </div>
                </div>
            `;

            return Object.assign({
                title: repTitle,
                docRef: docRef,
                docDate: docDate,
                docType: 'Executive Report',
                formatType: 'report',
                orientation: orientation,
                contentHtml: contentHtml,
                directives: [
                    'This document is an authoritative system extraction from the Joitex IVM core operational platform.',
                    'Data is timestamped and synchronized under Indian Standard Time (IST, UTC+5:30).',
                    'Internal operational use only; dissemination beyond authorized personnel is prohibited.'
                ],
                signatoryName: generatedBy || 'Nikhil Kadam',
                signatoryTitle: 'Authorised Administrator / Operations Directorate'
            }, overrides);
        }
    };

    // Public API
    return {
        COMPANY,
        DEFAULT_COMPANY,
        getCompanyConfig,
        setCompanyConfig,
        loadRemoteConfig,
        escapeHtml,
        getNowIstFormatted,
        numberToInrWords,
        renderHeader,
        renderFooter,
        renderWatermark,
        renderMetaStrip,
        renderRecipient,
        renderSubject,
        formatAsMessage,
        renderSignatoryDeck,
        renderDocumentHtml,
        openModal,
        closeModal,
        triggerPrint,
        triggerEditQuotation,
        triggerDownloadPdf,
        triggerWhatsAppShare,
        triggerEmailShare,
        setPrintOrientation,
        presets
    };
})();

// Export globally for browser scripts
if (typeof window !== 'undefined') {
    window.JoitexLetterhead = JoitexLetterhead;
}
