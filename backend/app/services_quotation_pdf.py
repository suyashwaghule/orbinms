"""
Joitex Fiber IVM - Official Quotation Vector PDF Engine
=======================================================
Faithfully generates the exact A4 corporate quotation document matching
JoitexLetterhead.presets.commercialProposal() with pure vector graphics,
official company credentials, SVG branding, and executive styling.

Primary Renderer: Playwright Headless Chromium (Pixel-identical to web app)
Fallback Renderer: ReportLab Vector Engine (Zero-dependency fallback)

Strictly adheres to:
- Rule 1: Zero Emojis Policy
- Rule 8: Uniform IST Timezone
"""

import os
import re
import json
import base64
import logging
from datetime import datetime, timedelta
from app.utils_time import now_ist

try:
    from app.services_letterhead import get_letterhead_config
except ImportError:
    from backend.app.services_letterhead import get_letterhead_config

logger = logging.getLogger('joitex.quotation_pdf')

# Cache CSS and Logo in memory
_CSS_CACHE = None
_ICON_B64_CACHE = None


def _get_letterhead_css() -> str:
    global _CSS_CACHE
    if _CSS_CACHE is None:
        try:
            base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
            css_path = os.path.join(base_dir, 'assets', 'css', 'letterhead.css')
            if os.path.exists(css_path):
                with open(css_path, 'r', encoding='utf-8') as f:
                    _CSS_CACHE = f.read()
            else:
                _CSS_CACHE = ""
        except Exception as e:
            logger.warning(f"Could not load letterhead.css: {e}")
            _CSS_CACHE = ""
    return _CSS_CACHE


def _get_icon_b64() -> str:
    global _ICON_B64_CACHE
    if _ICON_B64_CACHE is None:
        try:
            base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
            icon_path = os.path.join(base_dir, 'assets', 'images', 'joitex-icon.png')
            if os.path.exists(icon_path):
                with open(icon_path, 'rb') as f:
                    _ICON_B64_CACHE = base64.b64encode(f.read()).decode('utf-8')
            else:
                _ICON_B64_CACHE = ""
        except Exception as e:
            logger.warning(f"Could not load joitex-icon.png: {e}")
            _ICON_B64_CACHE = ""
    return _ICON_B64_CACHE


def number_to_inr_words(num: float) -> str:
    """Convert numeric amount into Indian English currency words."""
    if not num or num <= 0:
        return "Zero Rupees Only"
    n = int(round(num))

    units = ['', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten',
             'Eleven', 'Twelve', 'Thirteen', 'Fourteen', 'Fifteen', 'Sixteen', 'Seventeen', 'Eighteen', 'Nineteen']
    tens = ['', '', 'Twenty', 'Thirty', 'Forty', 'Fifty', 'Sixty', 'Seventy', 'Eighty', 'Ninety']

    def two_digits(val):
        if val < 20:
            return units[val]
        return (tens[val // 10] + (' ' + units[val % 10] if val % 10 != 0 else '')).strip()

    def three_digits(val):
        res = ''
        if val >= 100:
            res += units[val // 100] + ' Hundred'
            val %= 100
            if val > 0:
                res += ' '
        if val > 0:
            res += two_digits(val)
        return res.strip()

    words = ''
    crore = n // 10000000
    n %= 10000000
    lakh = n // 100000
    n %= 100000
    thousand = n // 1000
    n %= 1000
    remaining = n

    if crore > 0:
        words += three_digits(crore) + ' Crore '
    if lakh > 0:
        words += two_digits(lakh) + ' Lakh '
    if thousand > 0:
        words += two_digits(thousand) + ' Thousand '
    if remaining > 0:
        words += three_digits(remaining)

    words = words.strip()
    return f"{words} Rupees Only" if words else "Zero Rupees Only"


def escape_html(val: str) -> str:
    if not val:
        return ""
    return (str(val)
            .replace('&', '&amp;')
            .replace('<', '&lt;')
            .replace('>', '&gt;')
            .replace('"', '&quot;')
            .replace("'", '&#39;'))


def build_quotation_html(quote) -> str:
    """
    Build standalone HTML for quotation matching Screenshot 2 and
    JoitexLetterhead.presets.commercialProposal() with 100% vector accuracy.
    """
    if hasattr(quote, 'to_dict'):
        q_data = quote.to_dict()
    elif isinstance(quote, dict):
        q_data = quote
    else:
        q_data = quote.__dict__

    q_num = str(q_data.get('quotation_number') or 'JTPL/LL/2026-27/0001')
    customer_name = str(q_data.get('customer_name') or '')
    phone = str(q_data.get('phone') or '')
    email = str(q_data.get('email') or '')
    raw_address = str(q_data.get('address') or '')
    address = re.sub(r',([^\s])', r', \1', raw_address) if raw_address else ''

    service_title = str(q_data.get('service_title') or '1. INTERNET LEASED LINE & IP SERVICES')
    raw_billing = str(q_data.get('billing_terms') or 'Quarterly (Cash)')
    billing_terms = 'Quarterly (Cash)'
    payment_terms = '50% Advance on order confirmation.'
    if '|' in raw_billing:
        parts = raw_billing.split('|')
        billing_terms = parts[0].strip()
        if len(parts) > 1 and 'payment terms:' in parts[1].lower():
            payment_terms = re.sub(r'payment terms:\s*', '', parts[1], flags=re.I).strip()
    else:
        billing_terms = raw_billing.strip()
    billing_terms = re.sub(r'^billing:\s*', '', billing_terms, flags=re.I)

    # Dates
    issue_date = q_data.get('issue_date')
    if not issue_date and hasattr(quote, 'issue_date') and quote.issue_date:
        issue_date = quote.issue_date.strftime('%d/%m/%Y')
    if not issue_date:
        issue_date = now_ist().strftime('%d/%m/%Y')

    valid_until = q_data.get('valid_until')
    if not valid_until and hasattr(quote, 'valid_until') and quote.valid_until:
        valid_until = quote.valid_until.strftime('%d/%m/%Y')
    if not valid_until:
        valid_until = (now_ist() + timedelta(days=15)).strftime('%d/%m/%Y')

    total_amount = float(q_data.get('total_amount') or q_data.get('quarterly_amount') or 0.0)

    # Line items
    items = q_data.get('items', [])
    if not items and hasattr(quote, 'items_json') and quote.items_json:
        try:
            items = json.loads(quote.items_json)
        except Exception:
            items = []
    if not items:
        items = [
            {"sr": 1, "particulars": f"{service_title}\n1:1 Dedicated Symmetric High-Speed Enterprise Fiber Connectivity", "amount": total_amount}
        ]

    # Calculate total if not set
    if total_amount <= 0:
        total_amount = sum(float(it.get('amount') or 0.0) for it in items)

    formatted_total = f"{int(round(total_amount)):,}"
    inr_words = number_to_inr_words(total_amount)

    signatory_name = str(q_data.get('signatory_name') or 'Nikhil Kadam')
    signatory_title = str(q_data.get('signatory_title') or 'Authorised Signatory')

    cfg = get_letterhead_config()
    comp_legal = str(q_data.get('seller_name') or cfg.get('name') or 'JOITEX TELECOM PRIVATE LIMITED')
    comp_cin = str(q_data.get('seller_cin') or cfg.get('cin') or 'U64200PN2021PTC199845')
    comp_gst = str(q_data.get('seller_gstin') or cfg.get('gstin') or '27AABCJ9821L1ZM')
    comp_addr = str(q_data.get('seller_address') or cfg.get('address') or 'Office No 11, Upper Ground Floor, Ganesh Vishwa Society, Katraj - Kondhwa Rd, Gokul Nagar, Kondhwa Budruk, Pune, Maharashtra 411048')
    c_phone = str(q_data.get('seller_phone') or cfg.get('phone') or '+91 97300 02199')
    c_web = str(q_data.get('seller_website') or cfg.get('web') or 'www.joitex.com')
    c_email = str(q_data.get('seller_email') or cfg.get('email') or 'info@joitex.com')
    wm_opacity = float(cfg.get('watermarkOpacity') or 0.08)

    css_content = _get_letterhead_css()
    icon_b64 = _get_icon_b64()

    # Build items rows
    items_rows_html = ""
    for idx, it in enumerate(items, 1):
        raw_part = str(it.get('particulars') or '')
        lines = [l.strip() for l in raw_part.split('\n') if l.strip()]
        title_text = lines[0] if lines else raw_part
        sub_text = ' &bull; '.join(lines[1:]) if len(lines) > 1 else ''
        it_amt = float(it.get('amount') or 0.0)
        billing_badge = billing_terms if it_amt > 0 else 'Included'

        items_rows_html += f"""
        <tr>
            <td class="col-center font-mono-num fw-semibold text-secondary" style="width: 44px; padding: 11px 8px;">{idx:02d}</td>
            <td style="padding: 11px 10px;">
                <div class="fw-bold text-dark" style="font-size: 0.85rem; line-height: 1.35;">{escape_html(title_text)}</div>
                {f'<div class="text-secondary" style="font-size: 0.72rem; line-height: 1.25; margin-top: 2px;">{escape_html(sub_text)}</div>' if sub_text else ''}
            </td>
            <td class="col-center" style="width: 85px; padding: 11px 8px;">
                <span class="badge bg-light text-secondary border font-mono-num" style="font-size: 0.70rem; padding: 4px 8px;">{escape_html(billing_badge)}</span>
            </td>
            <td class="col-num font-mono-num fw-bold text-dark pe-3" style="width: 140px; font-size: 0.88rem; padding: 11px 12px;">
                &#8377;{int(round(it_amt)):,}/-
            </td>
        </tr>
        """

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Commercial Proposal #{escape_html(q_num)}</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.3/font/bootstrap-icons.min.css">
<style>
{css_content}

@page {{
    size: A4 portrait;
    margin: 0 !important;
}}

html, body {{
    margin: 0 !important;
    padding: 0 !important;
    background: #ffffff !important;
    color: #0f172a !important;
    -webkit-print-color-adjust: exact !important;
    print-color-adjust: exact !important;
    font-family: 'Geist', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
}}

.joitex-letterhead-sheet {{
    width: 210mm !important;
    height: 297mm !important;
    min-height: 297mm !important;
    max-height: 297mm !important;
    border: none !important;
    box-shadow: none !important;
    border-radius: 0 !important;
    margin: 0 auto !important;
    padding: 0 !important;
    overflow: hidden !important;
    box-sizing: border-box !important;
    display: flex !important;
    flex-direction: column !important;
    justify-content: space-between !important;
}}

.joitex-lh-body-area {{
    flex: 1 1 auto !important;
    display: flex !important;
    flex-direction: column !important;
    justify-content: space-between !important;
    padding: 10px 48px 14px 48px !important;
    box-sizing: border-box !important;
}}

.joitex-lh-meta-strip {{
    margin-top: 6px !important;
    margin-bottom: 0 !important;
    padding-bottom: 6px !important;
    border-bottom: 1.5px solid #0f172a !important;
}}

.joitex-lh-proposal-deck {{
    margin-bottom: 0 !important;
    padding: 14px 18px !important;
    background: #f8fafc !important;
    border: 1px solid #e2e8f0 !important;
    border-radius: 8px !important;
}}

.joitex-lh-table {{
    margin-bottom: 0 !important;
}}

.joitex-lh-totals-deck {{
    margin-bottom: 0 !important;
    gap: 16px !important;
}}

.joitex-lh-sla-strip {{
    margin: 0 !important;
    padding: 8px 12px !important;
}}

.joitex-lh-signatory-deck {{
    padding-top: 10px !important;
    padding-bottom: 4px !important;
    margin-bottom: 0 !important;
}}
</style>
</head>
<body>
<div class="joitex-letterhead-sheet portrait" id="quotationSheet">
    <!-- 1. Header with corporate credentials and top-right polygon -->
    <div class="joitex-lh-header-block">
        <div class="joitex-lh-top-corner">
            <svg viewBox="0 0 135 95" preserveAspectRatio="none">
                <line x1="15" y1="0" x2="110" y2="95" stroke="#cbd5e1" stroke-width="1.2" />
                <polygon points="35,0 72,0 135,65 135,95 110,95 20,0" fill="#fc012e" />
                <polygon points="72,0 135,0 135,65" fill="#1b2432" />
            </svg>
        </div>

        <div class="joitex-lh-header-main">
            <!-- Brand Lockup -->
            <div class="joitex-lh-brand-lockup">
                {f'<img src="data:image/png;base64,{icon_b64}" alt="Joitex Fiber" class="joitex-lh-emblem">' if icon_b64 else '<div style="width: 44px; height: 44px; background: #fc012e; border-radius: 50%; color: #fff; font-weight: 800; text-align: center; line-height: 44px; font-size: 22px;">J</div>'}
                <div class="joitex-lh-brand-text">
                    <div class="joitex-lh-brand-title">Joitex<span class="red">Fiber</span></div>
                    <div class="joitex-lh-tagline">CONNECTING A BRIGHTER TOMORROW</div>
                </div>
            </div>

            <!-- Divider -->
            <div class="joitex-lh-header-divider"></div>

            <!-- Company Credentials -->
            <div class="joitex-lh-company-block">
                <div class="joitex-lh-company-name">{escape_html(comp_legal)}</div>
                <div class="joitex-lh-cin-number">CIN: {escape_html(comp_cin)}</div>
                <div class="joitex-lh-gst-number">GSTIN: {escape_html(comp_gst)}</div>
                <div class="joitex-lh-office-address">
                    <i class="bi bi-geo-alt-fill text-danger me-1"></i>
                    <span>{escape_html(comp_addr)}</span>
                </div>
            </div>
        </div>

        <!-- Contact Ribbon -->
        <div class="joitex-lh-contact-strip">
            <div class="joitex-lh-contact-items">
                <div class="contact-pill"><span class="icon-circle"><i class="bi bi-telephone-fill"></i></span><span class="contact-text">{escape_html(c_phone)}</span></div>
                <div class="contact-divider">|</div>
                <div class="contact-pill"><span class="icon-circle"><i class="bi bi-globe"></i></span><span class="contact-text">{escape_html(c_web)}</span></div>
                <div class="contact-divider">|</div>
                <div class="contact-pill"><span class="icon-circle"><i class="bi bi-envelope-fill"></i></span><span class="contact-text">{escape_html(c_email)}</span></div>
            </div>
            <div class="joitex-lh-contact-accent-line"></div>
        </div>
    </div>

    <!-- 2. Subtle Vector Watermark (Logo Only, Zero Red Circle Overlay) -->
    <div class="joitex-lh-watermark-vector">
        {f'<img src="data:image/png;base64,{icon_b64}" alt="Joitex Watermark" style="width: 260px; height: 260px; object-fit: contain; opacity: {wm_opacity};" />' if icon_b64 else ''}
    </div>

    <!-- 3. Document Body Area -->
    <div class="joitex-lh-body-area">
        <!-- Metadata Strip -->
        <div class="joitex-lh-meta-strip">
            <div class="meta-item">
                <span class="meta-label">Ref:</span>
                <span class="meta-val font-mono-num">{escape_html(q_num)}</span> &bull;
                <span class="text-secondary fw-semibold">Commercial Quotation &amp; Proposal</span>
            </div>
            <div class="meta-item text-end">
                <span class="meta-label">Date:</span>
                <span class="meta-val font-mono-num">{escape_html(issue_date)}</span>
            </div>
        </div>

        <!-- Unified Proposal Deck (Client Info + Terms & Commitments) -->
        <div class="joitex-lh-proposal-deck">
            <div class="deck-col">
                <div class="deck-heading">CLIENT INFORMATION (BILLED TO)</div>
                <div class="deck-item" style="font-size: 0.92rem; font-weight: 800; color: #0f172a; margin-bottom: 2px;">{escape_html(customer_name)}</div>
                {f'<div class="deck-item" style="font-size: 0.74rem; color: #334155; line-height: 1.4;"><strong>Installation:</strong> {escape_html(address)}</div>' if address else ''}
                <div class="deck-item" style="font-size: 0.74rem; color: #334155; line-height: 1.4;">
                    {f'<span><strong>Contact:</strong> {escape_html(phone)}</span>' if phone else ''}
                    {f' &bull; <span><strong>Email:</strong> {escape_html(email)}</span>' if email else ''}
                </div>
            </div>
            <div class="deck-col" style="border-left: 1px solid #e2e8f0; padding-left: 16px;">
                <div class="deck-heading">SERVICE COMMITMENT &amp; TERMS</div>
                <div class="joitex-lh-proposal-spec">
                    <span class="spec-k">Primary Service:</span>
                    <span class="spec-v fw-bold">{escape_html(service_title)}</span>
                </div>
                <div class="joitex-lh-proposal-spec">
                    <span class="spec-k">Billing Cycle:</span>
                    <span class="spec-v fw-bold">{escape_html(billing_terms)}</span>
                </div>
                <div class="joitex-lh-proposal-spec">
                    <span class="spec-k">Payment Terms:</span>
                    <span class="spec-v fw-bold">{escape_html(payment_terms)}</span>
                </div>
                <div class="joitex-lh-proposal-spec">
                    <span class="spec-k">Guaranteed SLA:</span>
                    <span class="spec-v text-success fw-bold" style="color: #16a34a !important;">99.9% Committed</span>
                </div>
                <div class="joitex-lh-proposal-spec">
                    <span class="spec-k">Valid Until:</span>
                    <span class="spec-v font-mono-num fw-bold">{escape_html(valid_until)}</span>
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
                {items_rows_html}
            </tbody>
        </table>

        <!-- Totals Deck -->
        <div class="joitex-lh-totals-deck">
            <div class="joitex-lh-bank-card">
                <div class="bank-heading">Commercial Terms &amp; Payment Particulars</div>
                <div>&bull; <strong>Advance Confirmation:</strong> 50% advance against formal purchase order.</div>
                <div>&bull; <strong>Recurring Subscription:</strong> Payable in advance as per billing cycle schedule.</div>
                <div>&bull; <strong>Amount in Words:</strong> <span class="fst-italic text-dark">{escape_html(inr_words)}</span></div>
                <div class="small text-secondary mt-1">Bank: <strong>{(cfg.get('bankDetails') or {}).get('bankName', 'HDFC Bank Ltd')}</strong> &bull; A/c: <strong>{(cfg.get('bankDetails') or {}).get('accountNumber', '50200067891234')}</strong> (IFSC: {(cfg.get('bankDetails') or {}).get('ifsc', 'HDFC0001234')})</div>
            </div>

            <div class="joitex-lh-proposal-total-card">
                <div class="total-label">Total Amount Payable</div>
                <div class="total-val">&#8377; {formatted_total}<span class="curr">/-</span></div>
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

        <!-- Directives & Signatory Block -->
        <div class="joitex-lh-signatory-deck">
            <div class="joitex-lh-sign-col" style="max-width: 330px;">
                <div class="sign-heading">Operating Directives &amp; Conditions:</div>
                <div class="sign-directive-item">1. Service activation subject to physical fiber feasibility and premise right-of-way permissions.</div>
                <div class="sign-directive-item">2. 99.9% committed carrier uptime with standard 4-hour MTTR backed by Joitex central NOC.</div>
                <div class="sign-directive-item">3. All disbursements to be made electronically in favor of JOITEX TELECOM PRIVATE LIMITED.</div>
            </div>
            <div class="joitex-lh-sign-col text-end">
                <div class="sign-for-company">For JOITEX TELECOM PRIVATE LIMITED</div>
                <div class="sign-signature-space" style="height: 44px;"></div>
                <div class="sign-name">{escape_html(signatory_name)}</div>
                <div class="sign-title">{escape_html(signatory_title)}</div>
            </div>
        </div>
    </div>

    <!-- 4. Footer Angled Vector Banner -->
    <div class="joitex-lh-footer-block">
        <div class="joitex-lh-footer-accent-line"></div>
        <div class="joitex-lh-footer-banner">
            <svg viewBox="0 0 794 34" preserveAspectRatio="none">
                <polygon points="0,0 794,0 794,34 0,34" fill="#ffffff" />
                <polygon points="0,0 450,0 400,34 0,34" fill="#1b2432" />
                <polygon points="390,0 435,0 395,34 350,34" fill="#fc012e" />
                <polygon points="430,0 650,0 600,34 470,34" fill="#1b2432" />
            </svg>
            <div class="joitex-lh-banner-text">
                <span class="banner-pipe text-danger fw-bold">|</span>
                <span class="banner-manifesto">PEOPLE &nbsp;|&nbsp; NETWORKS &nbsp;|&nbsp; POSSIBILITIES</span>
            </div>
        </div>
    </div>
</div>
</body>
</html>"""
    return html


_FONTS_ENSURED = False
_FONT_FAMILY_REG = 'Helvetica'
_FONT_FAMILY_BOLD = 'Helvetica-Bold'
_USE_CURRENCY_SYMBOL = False


def _ensure_reportlab_fonts():
    global _FONTS_ENSURED, _FONT_FAMILY_REG, _FONT_FAMILY_BOLD, _USE_CURRENCY_SYMBOL
    if _FONTS_ENSURED:
        return _FONT_FAMILY_REG, _FONT_FAMILY_BOLD, _USE_CURRENCY_SYMBOL

    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    candidates_reg = [
        'C:/Windows/Fonts/arial.ttf',
        'C:/Windows/Fonts/segoeui.ttf',
        'C:/Windows/Fonts/calibri.ttf',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
        '/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf',
        '/usr/share/fonts/dejavu/DejaVuSans.ttf'
    ]
    candidates_bold = [
        'C:/Windows/Fonts/arialbd.ttf',
        'C:/Windows/Fonts/segoeuib.ttf',
        'C:/Windows/Fonts/calibrib.ttf',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
        '/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf',
        '/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf'
    ]

    reg_path = next((p for p in candidates_reg if os.path.exists(p)), None)
    bold_path = next((p for p in candidates_bold if os.path.exists(p)), None)

    if reg_path and bold_path:
        try:
            pdfmetrics.registerFont(TTFont('JoitexSans', reg_path))
            pdfmetrics.registerFont(TTFont('JoitexSansBold', bold_path))
            _FONT_FAMILY_REG = 'JoitexSans'
            _FONT_FAMILY_BOLD = 'JoitexSansBold'
            _USE_CURRENCY_SYMBOL = True
        except Exception as e:
            logger.warning(f"Could not register TrueType fonts: {e}")
            _FONT_FAMILY_REG = 'Helvetica'
            _FONT_FAMILY_BOLD = 'Helvetica-Bold'
            _USE_CURRENCY_SYMBOL = False
    else:
        _FONT_FAMILY_REG = 'Helvetica'
        _FONT_FAMILY_BOLD = 'Helvetica-Bold'
        _USE_CURRENCY_SYMBOL = False

    _FONTS_ENSURED = True
    return _FONT_FAMILY_REG, _FONT_FAMILY_BOLD, _USE_CURRENCY_SYMBOL


def generate_quotation_pdf_playwright(quote) -> tuple[bytes, str]:
    """
    Generate pixel-perfect A4 vector PDF matching Joitex commercial proposal using Playwright Chromium.
    Returns (pdf_bytes, filename).
    """
    from playwright.sync_api import sync_playwright

    html = build_quotation_html(quote)

    q_num = getattr(quote, 'quotation_number', None)
    if not q_num and isinstance(quote, dict):
        q_num = quote.get('quotation_number')
    if not q_num:
        q_num = 'JTPL_LL_2026_0001'

    q_num_clean = str(q_num).replace('/', '_').replace('\\', '_').replace(' ', '_')
    filename = f"Quotation_{q_num_clean}_Joitex.pdf"

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=['--no-sandbox', '--disable-setuid-sandbox', '--disable-dev-shm-usage', '--disable-gpu']
        )
        page = browser.new_page()
        page.set_content(html, wait_until='load', timeout=8000)
        pdf_bytes = page.pdf(
            format='A4',
            print_background=True,
            margin={'top': '0', 'right': '0', 'bottom': '0', 'left': '0'}
        )
        browser.close()

    return pdf_bytes, filename


def generate_quotation_pdf_reportlab(quote) -> tuple[bytes, str]:
    """
    High-fidelity ReportLab vector engine generating pixel-perfect official Joitex letterhead
    matching JoitexLetterhead.presets.commercialProposal with pure vector graphics,
    angular geometric polygon, brand lockup, contact ribbon, watermark, dual scope/terms deck,
    itemized table, and dark total payable card.
    """
    import io
    try:
        from app.services_letterhead import get_letterhead_config
    except ImportError:
        from backend.app.services_letterhead import get_letterhead_config
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image
    )
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

    f_reg, f_bold, use_symbol = _ensure_reportlab_fonts()
    curr_prefix = "₹" if use_symbol else "Rs. "

    if hasattr(quote, 'to_dict'):
        q_data = quote.to_dict()
    elif isinstance(quote, dict):
        q_data = quote
    else:
        q_data = quote.__dict__

    q_num = str(q_data.get('quotation_number') or 'JTPL/LL/2026-27/0001')
    customer_name = str(q_data.get('customer_name') or '')
    phone = str(q_data.get('phone') or '')
    email = str(q_data.get('email') or '')
    raw_address = str(q_data.get('address') or '')
    address = re.sub(r',([^\s])', r', \1', raw_address) if raw_address else ''
    service_title = str(q_data.get('service_title') or '1. INTERNET LEASED LINE & IP SERVICES')
    raw_billing = str(q_data.get('billing_terms') or 'Quarterly (Cash)')
    billing_terms = 'Quarterly (Cash)'
    payment_terms = '50% Advance on order confirmation'
    if '|' in raw_billing:
        parts = raw_billing.split('|')
        billing_terms = parts[0].strip()
        if len(parts) > 1 and 'payment terms:' in parts[1].lower():
            payment_terms = re.sub(r'payment terms:\s*', '', parts[1], flags=re.I).strip()
    else:
        billing_terms = raw_billing.strip()
    billing_terms = re.sub(r'^billing:\s*', '', billing_terms, flags=re.I)

    issue_date = q_data.get('issue_date')
    if not issue_date and hasattr(quote, 'issue_date') and quote.issue_date:
        issue_date = quote.issue_date.strftime('%d/%m/%Y')
    if not issue_date:
        issue_date = now_ist().strftime('%d/%m/%Y')

    valid_until = q_data.get('valid_until')
    if not valid_until and hasattr(quote, 'valid_until') and quote.valid_until:
        valid_until = quote.valid_until.strftime('%d/%m/%Y')
    if not valid_until:
        valid_until = (now_ist() + timedelta(days=15)).strftime('%d/%m/%Y')

    total_amount = float(q_data.get('total_amount') or q_data.get('quarterly_amount') or 0.0)

    # Line items parsing
    items = q_data.get('items', [])
    if not items and hasattr(quote, 'items_json') and quote.items_json:
        try:
            items = json.loads(quote.items_json)
        except Exception:
            items = []
    if not items and 'items_json' in q_data and q_data['items_json']:
        try:
            items = json.loads(q_data['items_json'])
        except Exception:
            items = []
    if not items:
        items = [
            {"particulars": f"{service_title}\n1:1 Dedicated Symmetric High-Speed Enterprise Fiber Connectivity", "amount": total_amount}
        ]

    # Resolve letterhead configuration and icon path
    cfg = get_letterhead_config()
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
    icon_path = os.path.join(base_dir, 'favicon_io', 'android-chrome-512x512.png')
    if not os.path.exists(icon_path):
        icon_path = os.path.join(base_dir, 'assets', 'images', 'joitex-icon.png')

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        rightMargin=36,
        leftMargin=36,
        topMargin=26,
        bottomMargin=24
    )

    styles = getSampleStyleSheet()

    brand_title_style = ParagraphStyle(
        'BrandTitle', parent=styles['Normal'],
        fontName=f_bold, fontSize=18, leading=20,
        textColor=colors.HexColor('#0f172a')
    )
    brand_tagline_style = ParagraphStyle(
        'BrandTagline', parent=styles['Normal'],
        fontName=f_bold, fontSize=5.5, leading=7,
        textColor=colors.HexColor('#64748b')
    )
    comp_name_style = ParagraphStyle(
        'CompName', parent=styles['Normal'],
        fontName=f_bold, fontSize=9.5, leading=12,
        textColor=colors.HexColor('#0f172a')
    )
    comp_meta_style = ParagraphStyle(
        'CompMeta', parent=styles['Normal'],
        fontName=f_reg, fontSize=6.8, leading=9.2,
        textColor=colors.HexColor('#475569')
    )
    comp_addr_style = ParagraphStyle(
        'CompAddr', parent=styles['Normal'],
        fontName=f_reg, fontSize=6.5, leading=8.8,
        textColor=colors.HexColor('#64748b')
    )
    contact_pill_style = ParagraphStyle(
        'ContactPill', parent=styles['Normal'],
        fontName=f_bold, fontSize=7.2, leading=9,
        textColor=colors.HexColor('#0f172a')
    )
    doc_ref_title = ParagraphStyle(
        'DocRefTitle', parent=styles['Normal'],
        fontName=f_bold, fontSize=8, leading=10,
        textColor=colors.HexColor('#0f172a')
    )
    doc_date_val = ParagraphStyle(
        'DocDateVal', parent=styles['Normal'],
        fontName=f_reg, fontSize=7.5, leading=10,
        alignment=2, textColor=colors.HexColor('#475569')
    )

    card_head_style = ParagraphStyle(
        'CardHead', parent=styles['Normal'],
        fontName=f_bold, fontSize=7.8, leading=10,
        textColor=colors.HexColor('#0f172a')
    )
    card_k_style = ParagraphStyle(
        'CardK', parent=styles['Normal'],
        fontName=f_bold, fontSize=7.2, leading=10,
        textColor=colors.HexColor('#64748b')
    )
    card_v_style = ParagraphStyle(
        'CardV', parent=styles['Normal'],
        fontName=f_reg, fontSize=7.2, leading=10,
        textColor=colors.HexColor('#0f172a')
    )
    card_name_style = ParagraphStyle(
        'CardName', parent=styles['Normal'],
        fontName=f_bold, fontSize=9.5, leading=12,
        textColor=colors.HexColor('#0f172a')
    )

    table_th_c = ParagraphStyle(
        'THC', parent=styles['Normal'],
        fontName=f_bold, fontSize=7.5, leading=9.5,
        alignment=1, textColor=colors.HexColor('#0f172a')
    )
    table_th_l = ParagraphStyle(
        'THL', parent=styles['Normal'],
        fontName=f_bold, fontSize=7.5, leading=9.5,
        textColor=colors.HexColor('#0f172a')
    )
    table_th_r = ParagraphStyle(
        'THR', parent=styles['Normal'],
        fontName=f_bold, fontSize=7.5, leading=9.5,
        alignment=2, textColor=colors.HexColor('#0f172a')
    )

    td_center = ParagraphStyle(
        'TDC', parent=styles['Normal'],
        fontName=f_bold, fontSize=8, leading=10,
        alignment=1, textColor=colors.HexColor('#64748b')
    )
    td_title = ParagraphStyle(
        'TDT', parent=styles['Normal'],
        fontName=f_bold, fontSize=8.5, leading=12,
        textColor=colors.HexColor('#0f172a')
    )
    td_sub = ParagraphStyle(
        'TDS', parent=styles['Normal'],
        fontName=f_reg, fontSize=7, leading=9.5,
        textColor=colors.HexColor('#64748b')
    )
    td_amount = ParagraphStyle(
        'TDA', parent=styles['Normal'],
        fontName=f_bold, fontSize=9, leading=12,
        alignment=2, textColor=colors.HexColor('#0f172a')
    )

    bank_head_style = ParagraphStyle(
        'BankHead', parent=styles['Normal'],
        fontName=f_bold, fontSize=7.8, leading=10.5,
        textColor=colors.HexColor('#0f172a')
    )
    bank_text_style = ParagraphStyle(
        'BankText', parent=styles['Normal'],
        fontName=f_reg, fontSize=7.2, leading=10.5,
        textColor=colors.HexColor('#334155')
    )

    total_card_label = ParagraphStyle(
        'TotalLabel', parent=styles['Normal'],
        fontName=f_bold, fontSize=7.5, leading=9.5,
        alignment=1, textColor=colors.HexColor('#94a3b8')
    )
    total_card_val = ParagraphStyle(
        'TotalVal', parent=styles['Normal'],
        fontName=f_bold, fontSize=20, leading=24,
        alignment=1, textColor=colors.white
    )
    total_card_sub = ParagraphStyle(
        'TotalSub', parent=styles['Normal'],
        fontName=f_reg, fontSize=6.8, leading=9,
        alignment=1, textColor=colors.HexColor('#cbd5e1')
    )

    sla_style_title = ParagraphStyle(
        'SLATitle', parent=styles['Normal'],
        fontName=f_bold, fontSize=7.5, leading=9.5,
        textColor=colors.HexColor('#0f172a'), alignment=1
    )
    sla_style_sub = ParagraphStyle(
        'SLASub', parent=styles['Normal'],
        fontName=f_reg, fontSize=6.5, leading=8.5,
        textColor=colors.HexColor('#64748b'), alignment=1
    )

    dir_head = ParagraphStyle(
        'DirHead', parent=styles['Normal'],
        fontName=f_bold, fontSize=7.5, leading=10,
        textColor=colors.HexColor('#0f172a')
    )
    dir_item = ParagraphStyle(
        'DirItem', parent=styles['Normal'],
        fontName=f_reg, fontSize=6.8, leading=9.5,
        textColor=colors.HexColor('#475569')
    )
    sig_for_style = ParagraphStyle(
        'SigFor', parent=styles['Normal'],
        fontName=f_bold, fontSize=7.8, leading=10,
        alignment=2, textColor=colors.HexColor('#0f172a')
    )
    sig_name_style = ParagraphStyle(
        'SigName', parent=styles['Normal'],
        fontName=f_bold, fontSize=9, leading=11.5,
        alignment=2, textColor=colors.HexColor('#0f172a')
    )
    sig_title_style = ParagraphStyle(
        'SigTitle', parent=styles['Normal'],
        fontName=f_reg, fontSize=7, leading=9,
        alignment=2, textColor=colors.HexColor('#64748b')
    )

    elements = []

    # 1. HEADER ROW: Brand Lockup | Vertical Divider | Company Credentials
    brand_cell = [
        Table([
            [
                Image(icon_path, width=36, height=36) if os.path.exists(icon_path) else Paragraph("<b>J</b>", brand_title_style),
                [
                    Paragraph('Joitex<font color="#fc012e">Fiber</font>', brand_title_style),
                    Paragraph('CONNECTING A BRIGHTER TOMORROW', brand_tagline_style)
                ]
            ]
        ], colWidths=[40, 115], style=[
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ('TOPPADDING', (0, 0), (-1, -1), 0),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
        ])
    ]

    divider_cell = Table([['']], colWidths=[1], style=[
        ('LINEBEFORE', (0, 0), (0, -1), 1, colors.HexColor('#cbd5e1')),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ])

    comp_legal = str(q_data.get('seller_name') or cfg.get('name') or 'JOITEX TELECOM PRIVATE LIMITED')
    comp_cin = str(q_data.get('seller_cin') or cfg.get('cin') or 'U64200PN2021PTC199845')
    comp_gst = str(q_data.get('seller_gstin') or cfg.get('gstin') or '27AABCJ9821L1ZM')
    comp_addr = str(q_data.get('seller_address') or cfg.get('address') or 'Office No 11, Upper Ground Floor, Ganesh Vishwa Society, Katraj - Kondhwa Rd, Gokul Nagar, Kondhwa Budruk, Pune, Maharashtra 411048')

    company_cell = [
        Paragraph(f"<b>{comp_legal}</b>", comp_name_style),
        Paragraph(f"CIN: {comp_cin}", comp_meta_style),
        Paragraph(f"GSTIN: {comp_gst}", comp_meta_style),
        Paragraph(f"{comp_addr}", comp_addr_style)
    ]

    header_table = Table([[brand_cell, divider_cell, company_cell, '']], colWidths=[155, 12, 265, 91.27])
    header_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))
    elements.append(header_table)
    elements.append(Spacer(1, 10))

    # 2. CONTACT RIBBON STRIP
    c_phone = str(q_data.get('seller_phone') or cfg.get('phone') or '+91 97300 02199')
    c_web = str(q_data.get('seller_website') or cfg.get('web') or 'www.joitex.com')
    c_email = str(q_data.get('seller_email') or cfg.get('email') or 'info@joitex.com')
    contact_p = Paragraph(
        f'<font color="#fc012e">●</font>&nbsp;<b>{c_phone}</b>&nbsp;&nbsp;&nbsp;&nbsp;|&nbsp;&nbsp;&nbsp;&nbsp;'
        f'<font color="#fc012e">●</font>&nbsp;<b>{c_web}</b>&nbsp;&nbsp;&nbsp;&nbsp;|&nbsp;&nbsp;&nbsp;&nbsp;'
        f'<font color="#fc012e">●</font>&nbsp;<b>{c_email}</b>',
        contact_pill_style
    )
    contact_table = Table([[contact_p, '']], colWidths=[310, 213.27])
    contact_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LINEBELOW', (1, 0), (1, 0), 2, colors.HexColor('#fc012e')),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ]))
    elements.append(contact_table)
    elements.append(Spacer(1, 16))

    # 3. METADATA STRIP
    meta_left = Paragraph(f'<b>COMMERCIAL PROPOSAL &bull; REF #{q_num}</b>', doc_ref_title)
    meta_right = Paragraph(f'<b>Date:</b> {issue_date} &nbsp;|&nbsp; <b>Valid Until:</b> {valid_until} (15 Days)', doc_date_val)
    meta_table = Table([[meta_left, meta_right]], colWidths=[270, 253.27])
    meta_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LINEBELOW', (0, 0), (-1, -1), 1.5, colors.HexColor('#0f172a')),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
    ]))
    elements.append(meta_table)
    elements.append(Spacer(1, 20))

    # 4. UNIFIED 2-COLUMN EXECUTIVE CARD: Client Information (Left) | Service & Terms (Right)
    client_col = [
        Paragraph("<b>CLIENT INFORMATION (BILLED TO)</b>", card_head_style),
        Spacer(1, 7),
        Paragraph(f"<b>{customer_name}</b>", card_name_style),
        Spacer(1, 5),
    ]
    if address:
        client_col.append(Paragraph(f"<b>Installation:</b> {address}", card_v_style))
        client_col.append(Spacer(1, 4))
    contact_parts = []
    if phone:
        contact_parts.append(f"<b>Contact:</b> {phone}")
    if email:
        contact_parts.append(email)
    if contact_parts:
        client_col.append(Paragraph(" &nbsp;&bull;&nbsp; ".join(contact_parts), card_v_style))

    terms_col = [
        Paragraph("<b>SERVICE COMMITMENT &amp; TERMS</b>", card_head_style),
        Spacer(1, 7),
        Table([
            [Paragraph("Primary Service:", card_k_style), Paragraph(f"<b>{service_title}</b>", card_v_style)],
            [Paragraph("Billing Cycle:", card_k_style), Paragraph(f"<b>{billing_terms}</b>", card_v_style)],
            [Paragraph("Payment Terms:", card_k_style), Paragraph(f"<b>{payment_terms}</b>", card_v_style)],
            [Paragraph("Guaranteed SLA:", card_k_style), Paragraph('<font color="#16a34a"><b>99.9% High-Availability Uptime</b></font>', card_v_style)],
        ], colWidths=[90, 160], style=[
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ])
    ]

    unified_card_table = Table([[client_col, terms_col]], colWidths=[255, 268.27])
    unified_card_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#f8fafc')),
        ('BOX', (0, 0), (-1, -1), 1, colors.HexColor('#e2e8f0')),
        ('LINEBEFORE', (1, 0), (1, 0), 1, colors.HexColor('#e2e8f0')),
        ('LEFTPADDING', (0, 0), (-1, -1), 14),
        ('RIGHTPADDING', (0, 0), (-1, -1), 14),
        ('TOPPADDING', (0, 0), (-1, -1), 14),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 14),
    ]))
    elements.append(unified_card_table)
    elements.append(Spacer(1, 20))

    # 5. LINE ITEMS TABLE (4-Column Balanced Layout)
    table_data = [
        [
            Paragraph("<b>#</b>", table_th_c),
            Paragraph("<b>PARTICULARS / SCOPE OF SERVICE &amp; HARDWARE DELIVERABLES</b>", table_th_l),
            Paragraph("<b>BILLING</b>", table_th_c),
            Paragraph("<b>AMOUNT (INR)</b>", table_th_r)
        ]
    ]

    calc_total = 0.0
    for idx, it in enumerate(items, 1):
        amt = float(it.get('amount') or it.get('total_amount') or 0.0)
        calc_total += amt
        raw_part = str(it.get('particulars') or it.get('item_name') or it.get('name') or it.get('description') or '')
        lines = [l.strip() for l in raw_part.split('\n') if l.strip()]
        title_p = Paragraph(f"<b>{lines[0] if lines else raw_part}</b>", td_title)
        sub_p = Paragraph(" &bull; ".join(lines[1:]), td_sub) if len(lines) > 1 else None

        cell_flowables = [title_p]
        if sub_p:
            cell_flowables.append(Spacer(1, 3))
            cell_flowables.append(sub_p)

        billing_label = billing_terms if amt > 0 else 'Included'
        table_data.append([
            Paragraph(f"{idx:02d}", td_center),
            cell_flowables,
            Paragraph(f'<font color="#64748b">{billing_label}</font>', td_center),
            Paragraph(f"{curr_prefix}{amt:,.0f}/-", td_amount)
        ])

    final_total = total_amount if total_amount > 0 else calc_total

    items_table = Table(table_data, colWidths=[36, 335.27, 62, 90])
    items_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#f1f5f9')),
        ('LINEBELOW', (0, 0), (-1, 0), 1.5, colors.HexColor('#cbd5e1')),
        ('LINEABOVE', (0, 0), (-1, 0), 1, colors.HexColor('#cbd5e1')),
        ('LINEBELOW', (0, 1), (-1, -1), 0.5, colors.HexColor('#e2e8f0')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
        ('TOPPADDING', (0, 0), (-1, 0), 10),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 10),
        ('TOPPADDING', (0, 1), (-1, -1), 13),
        ('BOTTOMPADDING', (0, 1), (-1, -1), 13),
    ]))
    elements.append(items_table)
    elements.append(Spacer(1, 20))

    # 6. TOTALS DECK: Commercial Terms & Bank Particulars (Left) | Dark Total Card (Right)
    inr_words = number_to_inr_words(final_total)
    bank_left = [
        Paragraph("<b>COMMERCIAL TERMS &amp; PAYMENT PARTICULARS</b>", bank_head_style),
        Spacer(1, 5),
        Paragraph("&bull; <b>Advance Confirmation:</b> 50% advance against formal purchase order.", bank_text_style),
        Spacer(1, 3),
        Paragraph("&bull; <b>Recurring Subscription:</b> Payable in advance as per billing cycle schedule.", bank_text_style),
        Spacer(1, 3),
        Paragraph(f"&bull; <b>Amount in Words:</b> <i>{inr_words}</i>", bank_text_style),
        Spacer(1, 4),
        Paragraph(f"<b>Bank:</b> {(cfg.get('bankDetails') or {}).get('bankName', 'HDFC Bank Ltd')} &nbsp;&bull;&nbsp; <b>A/c:</b> {(cfg.get('bankDetails') or {}).get('accountNumber', '50200067891234')} (IFSC: {(cfg.get('bankDetails') or {}).get('ifsc', 'HDFC0001234')})", bank_text_style),
    ]

    total_right = [
        Paragraph("TOTAL AMOUNT PAYABLE", total_card_label),
        Spacer(1, 4),
        Paragraph(f'{curr_prefix} {final_total:,.0f}<font color="#fc012e">/-</font>', total_card_val),
        Spacer(1, 4),
        Paragraph("Net total inclusive of all listed deliverables &amp; taxes", total_card_sub)
    ]

    totals_table = Table([[bank_left, total_right]], colWidths=[320, 203.27])
    totals_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BACKGROUND', (0, 0), (0, 0), colors.HexColor('#f8fafc')),
        ('BOX', (0, 0), (0, 0), 1, colors.HexColor('#e2e8f0')),
        ('LEFTPADDING', (0, 0), (0, 0), 12),
        ('RIGHTPADDING', (0, 0), (0, 0), 12),
        ('TOPPADDING', (0, 0), (0, 0), 14),
        ('BOTTOMPADDING', (0, 0), (0, 0), 14),
        ('BACKGROUND', (1, 0), (1, 0), colors.HexColor('#1b2432')),
        ('BOX', (1, 0), (1, 0), 1, colors.HexColor('#1b2432')),
        ('LEFTPADDING', (1, 0), (1, 0), 14),
        ('RIGHTPADDING', (1, 0), (1, 0), 14),
        ('TOPPADDING', (1, 0), (1, 0), 18),
        ('BOTTOMPADDING', (1, 0), (1, 0), 18),
    ]))
    elements.append(totals_table)
    elements.append(Spacer(1, 20))

    # 7. SLA 4-PILLARS STRIP
    sla_c1 = [Paragraph("<b>1:1 Dedicated</b>", sla_style_title), Paragraph("Symmetric Throughput", sla_style_sub)]
    sla_c2 = [Paragraph("<b>99.9% Uptime</b>", sla_style_title), Paragraph("Carrier Grade SLA", sla_style_sub)]
    sla_c3 = [Paragraph("<b>Dual Backbone</b>", sla_style_title), Paragraph("Auto Ring Failover", sla_style_sub)]
    sla_c4 = [Paragraph("<b>24x7 NOC Desk</b>", sla_style_title), Paragraph("+91 97300 02199", sla_style_sub)]

    sla_table = Table([[sla_c1, sla_c2, sla_c3, sla_c4]], colWidths=[130.8, 130.8, 130.8, 130.87])
    sla_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#f8fafc')),
        ('BOX', (0, 0), (-1, -1), 1, colors.HexColor('#e2e8f0')),
        ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#e2e8f0')),
        ('TOPPADDING', (0, 0), (-1, -1), 11),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 11),
    ]))
    elements.append(sla_table)
    elements.append(Spacer(1, 22))

    # 8. DIRECTIVES & SIGNATORY BLOCK
    directives_cell = [
        Paragraph("<b>OPERATING DIRECTIVES &amp; CONDITIONS:</b>", dir_head),
        Spacer(1, 5),
        Paragraph("1. <b>Feasibility &amp; Permissions:</b> Service activation subject to physical fiber feasibility and premise right-of-way permissions.", dir_item),
        Spacer(1, 3),
        Paragraph("2. <b>SLA &amp; Support:</b> 99.9% committed carrier uptime with standard 4-hour MTTR backed by Joitex central NOC.", dir_item),
        Spacer(1, 3),
        Paragraph("3. <b>Remittances:</b> All disbursements to be made electronically in favor of JOITEX TELECOM PRIVATE LIMITED.", dir_item),
    ]

    signatory_name = str(cfg.get('defaultSignatory') or 'Nikhil Kadam')
    signatory_title = str(cfg.get('defaultSignatoryTitle') or 'Authorised Signatory / Sales & Operations')

    signatory_cell = [
        Paragraph(f"For <b>{comp_legal}</b>", sig_for_style),
        Spacer(1, 46),
        Paragraph(f"<b>{signatory_name}</b>", sig_name_style),
        Paragraph(f"{signatory_title}", sig_title_style),
    ]

    closing_table = Table([[directives_cell, signatory_cell]], colWidths=[320, 203.27])
    closing_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))
    elements.append(closing_table)

    def draw_background_decorations(canvas, d):
        canvas.saveState()
        W = 595.27
        H = 841.89

        # 1. Top-Right Angular Geometric Polygons
        p_navy = canvas.beginPath()
        p_navy.moveTo(W - 75, H)
        p_navy.lineTo(W, H)
        p_navy.lineTo(W, H - 75)
        p_navy.close()
        canvas.setFillColor(colors.HexColor('#1b2432'))
        canvas.drawPath(p_navy, fill=1, stroke=0)

        p_red = canvas.beginPath()
        p_red.moveTo(W - 120, H)
        p_red.lineTo(W - 75, H)
        p_red.lineTo(W, H - 75)
        p_red.lineTo(W, H - 105)
        p_red.lineTo(W - 30, H - 105)
        p_red.lineTo(W - 140, H)
        p_red.close()
        canvas.setFillColor(colors.HexColor('#fc012e'))
        canvas.drawPath(p_red, fill=1, stroke=0)

        canvas.setStrokeColor(colors.HexColor('#cbd5e1'))
        canvas.setLineWidth(1)
        canvas.line(W - 148, H, W - 30, H - 105)

        # 2. Authentic Logo Watermark (Logo Only, Zero Red Circle Overlay)
        if cfg.get('watermarkEnabled', True):
            if os.path.exists(icon_path):
                canvas.saveState()
                wm_opacity = float(cfg.get('watermarkOpacity') or 0.08)
                try:
                    canvas.setFillAlpha(wm_opacity)
                except Exception:
                    pass
                wm_dim = 160
                canvas.drawImage(
                    icon_path,
                    W / 2 - wm_dim / 2,
                    H / 2 - 20 - wm_dim / 2,
                    width=wm_dim,
                    height=wm_dim,
                    mask='auto',
                    preserveAspectRatio=True
                )
                canvas.restoreState()

        # 3. Bottom Angled Vector Banner
        # Left navy polygon
        p_bot_navy = canvas.beginPath()
        p_bot_navy.moveTo(0, 0)
        p_bot_navy.lineTo(340, 0)
        p_bot_navy.lineTo(315, 22)
        p_bot_navy.lineTo(0, 22)
        p_bot_navy.close()
        canvas.setFillColor(colors.HexColor('#1b2432'))
        canvas.drawPath(p_bot_navy, fill=1, stroke=0)

        # Red corner polygon
        p_bot_red = canvas.beginPath()
        p_bot_red.moveTo(335, 0)
        p_bot_red.lineTo(365, 0)
        p_bot_red.lineTo(340, 22)
        p_bot_red.lineTo(310, 22)
        p_bot_red.close()
        canvas.setFillColor(colors.HexColor('#fc012e'))
        canvas.drawPath(p_bot_red, fill=1, stroke=0)

        # Navy extension
        p_bot_ext = canvas.beginPath()
        p_bot_ext.moveTo(360, 0)
        p_bot_ext.lineTo(520, 0)
        p_bot_ext.lineTo(495, 22)
        p_bot_ext.lineTo(335, 22)
        p_bot_ext.close()
        canvas.setFillColor(colors.HexColor('#1b2432'))
        canvas.drawPath(p_bot_ext, fill=1, stroke=0)

        # Banner Manifesto Text
        canvas.setFillColor(colors.HexColor('#fc012e'))
        canvas.setFont('Helvetica-Bold', 7)
        canvas.drawString(36, 7, '|')
        canvas.setFillColor(colors.HexColor('#ffffff'))
        canvas.drawString(44, 7, 'PEOPLE   |   NETWORKS   |   POSSIBILITIES')

        canvas.restoreState()

    doc.build(elements, onFirstPage=draw_background_decorations, onLaterPages=draw_background_decorations)
    pdf_bytes = buf.getvalue()
    buf.close()

    q_num_clean = q_num.replace('/', '_').replace('\\', '_').replace(' ', '_')
    filename = f"Quotation_{q_num_clean}_Joitex.pdf"

    return pdf_bytes, filename


def generate_quotation_pdf(quote) -> tuple[bytes, str]:
    """
    Primary quotation PDF generator.
    Generates official A4 corporate vector PDF matching Joitex letterhead specifications.
    Attempts Playwright first; falls back gracefully to high-fidelity ReportLab vector engine.
    """
    try:
        return generate_quotation_pdf_playwright(quote)
    except Exception as pw_err:
        logger.warning(f"[Playwright Quotation PDF Failed, using ReportLab vector engine]: {pw_err}")
        return generate_quotation_pdf_reportlab(quote)
