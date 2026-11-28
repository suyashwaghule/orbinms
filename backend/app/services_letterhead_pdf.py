"""
Joitex Fiber IVM - Universal Letterhead Vector PDF Service
==========================================================
Renders on-screen digital letterhead stationery into pixel-identical,
standard A4 vector PDF documents using Playwright Headless Chromium.

Features:
- 100% visual parity between on-screen preview and downloaded PDF
- Supports Money Receipts, Remittance Vouchers, Memorandums, and Statements
- Standalone Playwright Chromium execution with CSS inlining
- Fallback vector generation if browser engine is unavailable

Strictly adheres to:
- Rule 1: Zero Emojis Policy
- Rule 8: Uniform IST Timezone
"""

import os
import io
import re
import base64
import html
import logging
from datetime import datetime

try:
    from app.utils_time import now_ist
except ImportError:
    from backend.app.utils_time import now_ist

try:
    from app.services_letterhead import get_letterhead_config
except ImportError:
    from backend.app.services_letterhead import get_letterhead_config

from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors

logger = logging.getLogger('joitex.letterhead_pdf')

_CSS_CACHE = None
_ICON_B64_CACHE = None


def get_letterhead_css() -> str:
    """Load and cache assets/css/letterhead.css for Playwright rendering."""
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


def get_icon_b64() -> str:
    """Load and base64-encode corporate emblem icon."""
    global _ICON_B64_CACHE
    if _ICON_B64_CACHE is None:
        try:
            base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
            for rel_path in ['assets/images/joitex-icon.png', 'favicon_io/android-chrome-512x512.png']:
                icon_path = os.path.join(base_dir, *rel_path.split('/'))
                if os.path.exists(icon_path):
                    with open(icon_path, 'rb') as f:
                        _ICON_B64_CACHE = base64.b64encode(f.read()).decode('utf-8')
                        break
            if _ICON_B64_CACHE is None:
                _ICON_B64_CACHE = ""
        except Exception as e:
            logger.warning(f"Could not load joitex emblem icon: {e}")
            _ICON_B64_CACHE = ""
    return _ICON_B64_CACHE


def escape_html(val) -> str:
    """Safely escape HTML entities."""
    if val is None:
        return ""
    return html.escape(str(val))


def build_full_letterhead_document_html(inner_sheet_html: str, orientation: str = 'portrait') -> str:
    """
    Wraps the inner letterhead sheet HTML into a self-contained, standalone
    HTML document with inlined CSS, Bootstrap 5, and print sizing.
    """
    css_content = get_letterhead_css()
    orient_css = 'landscape' if orientation == 'landscape' else 'portrait'

    # If the provided HTML is already a full html page, return as is
    if '<html' in inner_sheet_html.lower() and '<body' in inner_sheet_html.lower():
        return inner_sheet_html

    # Ensure sheet has class joitex-letterhead-sheet if not already present
    content = inner_sheet_html.strip()
    if not 'joitex-letterhead-sheet' in content:
        content = f'<div class="joitex-letterhead-sheet {orient_css}">{content}</div>'

    doc_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Joitex Official Document</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.2/dist/css/bootstrap.min.css" rel="stylesheet">
    <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.1/font/bootstrap-icons.css">
    <style>
        {css_content}
        @page {{
            size: A4 {orient_css};
            margin: 0;
        }}
        html, body {{
            margin: 0 !important;
            padding: 0 !important;
            background: #ffffff !important;
            -webkit-print-color-adjust: exact !important;
            print-color-adjust: exact !important;
            font-family: 'Geist', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
        }}
        .joitex-letterhead-sheet {{
            box-shadow: none !important;
            border: none !important;
            border-radius: 0 !important;
            margin: 0 auto !important;
            width: 100% !important;
            min-height: 100vh !important;
            page-break-after: avoid !important;
            page-break-inside: avoid !important;
        }}
        * {{
            -webkit-print-color-adjust: exact !important;
            print-color-adjust: exact !important;
        }}
    </style>
</head>
<body>
    {content}
</body>
</html>"""
    return doc_html


def render_html_to_pdf_playwright(html_content: str, orientation: str = 'portrait') -> bytes:
    """
    Renders standalone letterhead HTML into standard A4 vector PDF via Playwright Chromium.
    """
    from playwright.sync_api import sync_playwright

    full_html = build_full_letterhead_document_html(html_content, orientation)
    is_landscape = (orientation == 'landscape')

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=[
                '--no-sandbox',
                '--disable-setuid-sandbox',
                '--disable-dev-shm-usage',
                '--disable-gpu',
                '--font-render-hinting=none'
            ]
        )
        context = browser.new_context(
            viewport={'width': 1200 if not is_landscape else 1600, 'height': 1600 if not is_landscape else 1200},
            device_scale_factor=2
        )
        page = context.new_page()
        page.set_content(full_html, wait_until='networkidle', timeout=15000)

        pdf_bytes = page.pdf(
            format='A4',
            landscape=is_landscape,
            print_background=True,
            margin={'top': '0mm', 'right': '0mm', 'bottom': '0mm', 'left': '0mm'},
            prefer_css_page_size=True
        )
        browser.close()
        return pdf_bytes


def render_html_to_pdf_reportlab_fallback(html_content: str, title: str = "Joitex Official Document") -> bytes:
    """
    Fallback vector PDF generator using ReportLab when Playwright is unavailable.
    """
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=36
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        'FallbackTitle',
        parent=styles['Heading1'],
        fontSize=14,
        leading=18,
        textColor=colors.HexColor('#0f172a'),
        fontName='Helvetica-Bold'
    )
    body_style = ParagraphStyle(
        'FallbackBody',
        parent=styles['Normal'],
        fontSize=9,
        leading=13,
        textColor=colors.HexColor('#334155'),
        fontName='Helvetica'
    )

    clean_text = re.sub(r'<[^>]+>', ' ', html_content)
    clean_text = ' '.join(clean_text.split())

    story = [
        Paragraph("JOITEX TELECOM PRIVATE LIMITED", title_style),
        Paragraph("Joitex Fiber - Operations Platform", body_style),
        Spacer(1, 15),
        Paragraph(escape_html(title), title_style),
        Spacer(1, 10),
        Paragraph(escape_html(clean_text[:2000]), body_style)
    ]

    doc.build(story)
    buffer.seek(0)
    return buffer.getvalue()


def render_letterhead_to_pdf(html_content: str, orientation: str = 'portrait', title: str = 'Document') -> bytes:
    """
    Universal entry point: attempts Playwright Chromium first, falling back to ReportLab.
    """
    try:
        return render_html_to_pdf_playwright(html_content, orientation)
    except Exception as e:
        logger.error(f"[Letterhead PDF Engine] Playwright failed, using fallback: {e}", exc_info=True)
        return render_html_to_pdf_reportlab_fallback(html_content, title)


def generate_generic_payment_receipt_html(
    receipt_no: str,
    doc_date: str,
    party_name: str,
    party_code: str = '',
    party_phone: str = '',
    party_area: str = '',
    party_type_label: str = 'Subscriber / Party',
    service_title: str = 'Optical Broadband Internet Remittance',
    service_sub_html: str = '',
    payment_mode: str = 'Cash',
    ref_no: str = '-',
    amount: float = 0.0,
    amount_in_words: str = '',
    notes: str = '',
    received_by: str = 'Accounts Department'
) -> str:
    """
    Generates official vector A4 payment receipt HTML matching
    JoitexLetterhead.presets.paymentReceipt with 100% visual parity.
    Strictly Rule 1 (Zero Emojis) and Rule 8 (Uniform IST).
    """
    from app.services_quotation_pdf import number_to_inr_words
    if not amount_in_words:
        amount_in_words = number_to_inr_words(amount)

    sheet_html = f"""
    <div class="joitex-letterhead-sheet portrait" id="currentLetterheadSheet">
        <!-- HEADER BLOCK -->
        <div class="joitex-lh-header-block">
            <div class="joitex-lh-header-content">
                <div class="joitex-lh-brand-lockup">
                    <div class="joitex-lh-brand-text">
                        <span class="brand-title">Joitex Fiber</span>
                        <span class="brand-tagline">CONNECTING A BRIGHTER TOMORROW</span>
                    </div>
                </div>
                <div class="joitex-lh-corporate-info">
                    <div class="corp-legal-name">JOITEX TELECOM PRIVATE LIMITED</div>
                    <div class="corp-registry-line">CIN: U64200PN2021PTC199845 &bull; GSTIN: 27AABCJ9821L1ZM</div>
                    <div class="corp-address-line">Office No 11, Upper Ground Floor, Ganesh Vishwa Society, Katraj - Kondhwa Rd, Gokul Nagar, Pune 411048</div>
                </div>
            </div>
            <div class="joitex-lh-header-bottom-strip">
                <div class="contact-pill"><i class="bi bi-telephone-fill"></i> +91 97300 02199</div>
                <div class="contact-pill"><i class="bi bi-globe"></i> www.joitex.com</div>
                <div class="contact-pill"><i class="bi bi-envelope-fill"></i> nikhil@joitex.com</div>
            </div>
        </div>

        <!-- WATERMARK -->
        <div class="joitex-lh-watermark-vector" aria-hidden="true">
            <svg viewBox="0 0 400 400" fill="none" xmlns="http://www.w3.org/2000/svg">
                <circle cx="200" cy="200" r="160" stroke="#fc012e" stroke-width="8" stroke-dasharray="16 10" />
                <path d="M220 120 V230 C220 255 200 275 175 275 C150 275 130 255 130 230" stroke="#fc012e" stroke-width="26" stroke-linecap="round" fill="none" />
                <circle cx="220" cy="120" r="14" fill="#fc012e" />
            </svg>
        </div>

        <!-- BODY AREA -->
        <div class="joitex-lh-body-area">
            <div class="joitex-lh-meta-strip">
                <div class="meta-item"><span class="meta-label">REF:</span> <span class="meta-value font-mono-num">{escape_html(receipt_no)}</span></div>
                <div class="meta-item"><span class="meta-label">DOCUMENT:</span> <span class="meta-value">Official Money Receipt</span></div>
                <div class="meta-item"><span class="meta-label">DATE:</span> <span class="meta-value font-mono-num">{escape_html(doc_date)}</span></div>
            </div>

            <div class="joitex-lh-body">
                <div class="joitex-lh-voucher-banner mb-2">
                    <div>
                        <div class="voucher-title"><i class="bi bi-patch-check-fill text-danger me-1.5"></i>Official Payment Receipt #{escape_html(receipt_no)}</div>
                        <div class="small text-secondary mt-0.5">{escape_html(party_type_label)}: <strong class="text-dark">{escape_html(party_name)}</strong>{f" ({escape_html(party_code)})" if party_code else ""} &bull; {escape_html(party_area if party_area else "Direct Account")}</div>
                    </div>
                    <div class="text-end">
                        <span class="badge bg-success font-mono-num px-2.5 py-1 text-uppercase">PAYMENT CONFIRMED</span>
                        <div class="small text-secondary mt-0.5 font-mono-num">Date: {escape_html(doc_date)}</div>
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
                                <strong>{escape_html(service_title)}</strong>
                                {service_sub_html}
                            </td>
                            <td class="col-center">
                                <span class="badge bg-light text-dark border font-mono-num fw-bold text-uppercase px-2 py-1">
                                    {escape_html(payment_mode)}
                                </span>
                            </td>
                            <td class="font-mono-num small">{escape_html(ref_no)}</td>
                            <td class="col-num fw-bold font-mono-num">₹{amount:,.2f}</td>
                        </tr>
                        <tr class="table-total-row">
                            <td colspan="4" class="text-end fw-bold">TOTAL AMOUNT PAID:</td>
                            <td class="col-num fw-bold font-mono-num text-success fs-7">₹{amount:,.2f}</td>
                        </tr>
                    </tbody>
                </table>

                <div class="card bg-light border p-2.5 my-2.5 rounded-2">
                    <div class="small text-secondary fw-semibold">Amount Received in Words:</div>
                    <div class="fw-bold text-dark font-mono-num fs-7 mt-0.5">{escape_html(amount_in_words)}</div>
                </div>

                {f'''<div class="card border p-2 my-2 rounded-2" style="background: #fafafa;">
                    <div class="text-secondary small"><strong>Accounting Notes:</strong> {escape_html(notes)}</div>
                </div>''' if notes else ''}
            </div>

            <!-- SIGNATORY DECK -->
            <div class="joitex-lh-signatory-deck mt-3">
                <div class="joitex-lh-directives-block">
                    <div class="directive-title">Official Digital Acknowledgment</div>
                    <p class="mb-0">This document is an electronically generated and verified Money Receipt Voucher issued under the authority of Joitex Telecom Private Limited. No physical signature is required.</p>
                </div>
                <div class="joitex-lh-sign-block">
                    <div class="sign-for">For JOITEX TELECOM PRIVATE LIMITED</div>
                    <div class="sign-space" style="height: 38px;"></div>
                    <div class="sign-name">{escape_html(received_by)}</div>
                    <div class="sign-desig">Authorized Cashier / Finance Desk</div>
                </div>
            </div>
        </div>

        <!-- FOOTER BLOCK -->
        <div class="joitex-lh-footer-block">
            <div class="joitex-lh-footer-content">
                <div class="joitex-lh-footer-dash"></div>
                <div class="corp-name">JOITEX TELECOM PRIVATE LIMITED</div>
                <div class="corp-tagline">PEOPLE &bull; NETWORKS &bull; OPPORTUNITIES</div>
                <div class="corp-copy">&copy; {now_ist().year} Joitex Telecom Pvt Ltd. All Rights Reserved.</div>
            </div>
        </div>
    </div>
    """
    return sheet_html


def generate_operator_remittance_receipt_html(remittance, operator=None) -> str:
    """
    Generates official payment receipt HTML for an OperatorRemittance matching
    JoitexLetterhead.presets.paymentReceipt with 100% visual parity.
    """
    receipt_no = remittance.receipt_number or f"RES-REC-{remittance.id}"
    doc_date = remittance.payment_date.strftime('%Y-%m-%d') if remittance.payment_date else now_ist().strftime('%Y-%m-%d')
    party_name = (operator.name if operator else remittance.operator_name) or "Reseller / Operator Partner"
    party_code = (operator.operator_code if operator else remittance.operator_code) or ""
    party_phone = (operator.phone if operator else remittance.operator_phone) or ""
    party_area = (operator.area if operator else remittance.operator_area) or "Direct Account"

    amount = float(remittance.amount or 0.0)
    payment_mode = (remittance.payment_mode or "UPI").upper()
    ref_no = remittance.reference_number or "-"
    settlement_month = remittance.settlement_month or ""
    notes = remittance.notes or f"Bandwidth remittance settlement for {settlement_month or '-'}"
    received_by = remittance.received_by or "Accounts Department"

    from app.services_quotation_pdf import number_to_inr_words
    amount_in_words = number_to_inr_words(amount)

    service_title = f"Bandwidth Remittance Settlement ({settlement_month})" if settlement_month else "Optical Broadband Internet Remittance"
    service_sub_html = f'<div class="text-secondary small mt-0.5">Settlement Billing Cycle: <strong class="font-mono-num text-dark">{escape_html(settlement_month)}</strong> &bull; Optical High-Speed FTTH Service</div>' if settlement_month else ""

    return generate_generic_payment_receipt_html(
        receipt_no=receipt_no,
        doc_date=doc_date,
        party_name=party_name,
        party_code=party_code,
        party_phone=party_phone,
        party_area=party_area,
        party_type_label="Subscriber / Party",
        service_title=service_title,
        service_sub_html=service_sub_html,
        payment_mode=payment_mode,
        ref_no=ref_no,
        amount=amount,
        amount_in_words=amount_in_words,
        notes=notes,
        received_by=received_by
    )


def generate_customer_payment_receipt_html(payment, customer=None) -> str:
    """
    Generates official payment receipt HTML for a CompanyCustomerPayment matching
    JoitexLetterhead.presets.paymentReceipt with 100% visual parity.
    """
    receipt_no = payment.receipt_number or f"CUST-REC-{payment.id}"
    doc_date = payment.payment_date.strftime('%Y-%m-%d') if payment.payment_date else now_ist().strftime('%Y-%m-%d')
    party_name = (customer.customer_name if customer else "") or "Retail Customer"
    party_code = (customer.username if customer else "") or (f"CUST-{payment.customer_id}" if payment.customer_id else "")
    party_phone = (customer.phone if customer else "") or ""
    party_area = (customer.area if customer else "") or "Retail FTTH Subscriber"

    amount = float(payment.amount or 0.0)
    payment_mode = (payment.payment_mode or "Cash").upper()
    ref_no = payment.reference_number or "-"
    settlement_month = payment.settlement_month or ""
    notes = payment.notes or f"Broadband subscription recharge for {settlement_month or '-'}"
    received_by = payment.received_by or "Accounts Department"

    from app.services_quotation_pdf import number_to_inr_words
    amount_in_words = number_to_inr_words(amount)

    service_title = f"Broadband Internet Subscription Recharge ({settlement_month})" if settlement_month else "Optical Broadband Internet Subscription"
    service_sub_html = f'<div class="text-secondary small mt-0.5">Subscription Billing Cycle: <strong class="font-mono-num text-dark">{escape_html(settlement_month)}</strong> &bull; Optical High-Speed FTTH Service</div>' if settlement_month else ""

    return generate_generic_payment_receipt_html(
        receipt_no=receipt_no,
        doc_date=doc_date,
        party_name=party_name,
        party_code=party_code,
        party_phone=party_phone,
        party_area=party_area,
        party_type_label="Subscriber / Customer",
        service_title=service_title,
        service_sub_html=service_sub_html,
        payment_mode=payment_mode,
        ref_no=ref_no,
        amount=amount,
        amount_in_words=amount_in_words,
        notes=notes,
        received_by=received_by
    )


def generate_static_ip_payment_receipt_html(payment) -> str:
    """
    Generates official payment receipt HTML for a StaticIPPayment matching
    JoitexLetterhead.presets.paymentReceipt with 100% visual parity.
    """
    receipt_no = payment.receipt_number or f"IP-REC-{payment.id}"
    doc_date = payment.payment_date.strftime('%Y-%m-%d') if payment.payment_date else now_ist().strftime('%Y-%m-%d')
    party_name = payment.customer_name or "Valued Subscriber"
    party_code = f"ALLOC-{payment.allocation_id}" if payment.allocation_id else "STATIC-IP"
    party_phone = payment.customer_phone or ""
    party_area = "Static IPv4 Fixed Lease"

    amount = float(payment.amount or 0.0)
    payment_mode = (payment.payment_mode or "Cash").upper()
    ref_no = payment.reference_number or "-"
    ip_addr = payment.ip_address or ""
    ext_val = payment.extended_validity.strftime('%d-%b-%Y') if payment.extended_validity else ""
    notes = payment.notes or f"Static IP payment for {ip_addr} with validity till {ext_val or '-'}"
    received_by = payment.received_by or "Accounts Department"

    from app.services_quotation_pdf import number_to_inr_words
    amount_in_words = number_to_inr_words(amount)

    service_title = f"Static IPv4 Address Allocation ({ip_addr})" if ip_addr else "Static IPv4 Address Allocation"
    service_sub_parts = []
    if ip_addr:
        service_sub_parts.append(f'Static IP: <strong class="font-mono-num text-dark">{escape_html(ip_addr)}</strong>')
    if ext_val:
        service_sub_parts.append(f'Validity Extended Till: <strong class="font-mono-num text-success">{escape_html(ext_val)}</strong>')
    service_sub_html = f'<div class="text-secondary small mt-0.5">{" &bull; ".join(service_sub_parts)}</div>' if service_sub_parts else ""

    return generate_generic_payment_receipt_html(
        receipt_no=receipt_no,
        doc_date=doc_date,
        party_name=party_name,
        party_code=party_code,
        party_phone=party_phone,
        party_area=party_area,
        party_type_label="Subscriber / Customer",
        service_title=service_title,
        service_sub_html=service_sub_html,
        payment_mode=payment_mode,
        ref_no=ref_no,
        amount=amount,
        amount_in_words=amount_in_words,
        notes=notes,
        received_by=received_by
    )
