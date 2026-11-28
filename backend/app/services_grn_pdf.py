"""
Joitex Fiber IVM - Official Goods Receipt Note (GRN) PDF Engine
===============================================================
Generates the official A4 corporate Goods Receipt Note (GRN) document matching
the universal Joitex letterhead digital stationery with 100% visual parity.

Primary Renderer: Playwright Headless Chromium (100% pixel-identical to web app)
Fallback Renderer: ReportLab Vector Engine (Zero-dependency fallback)

Includes:
- Official Joitex corporate letterhead with CIN, GSTIN, PAN, and address
- Top-right vector geometric polygon and corporate emblem branding
- Inward party cards (Supplier / Vendor vs Receiving Store / Warehouse)
- 10-column itemized equipment table with compact plain-text serial numbers
- Dual-deck verification: Physical Invoice Check vs GST ITC Tax Breakdown
- Strict Net Base Valuation compliance (Ex-GST in stock, GST separately logged)
- Dual signatory authorization desk (Storekeeper & Quality Inspection Officer)
- Corporate footer vector banner with platform manifesto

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

# ReportLab imports for reliable fallback
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether
)
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.pdfgen import canvas

logger = logging.getLogger('joitex.grn_pdf')

_CSS_CACHE = None
_ICON_B64_CACHE = None


def _get_letterhead_css() -> str:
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


def _get_icon_b64() -> str:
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
    """Safely escape HTML entities while maintaining text readability."""
    if val is None:
        return ""
    return html.escape(str(val))


def _extract_grn_data(grn_obj_or_dict) -> dict:
    """Safely normalize SQLAlchemy model instance or dictionary into standard dictionary."""
    if hasattr(grn_obj_or_dict, 'to_dict'):
        return grn_obj_or_dict.to_dict()
    elif isinstance(grn_obj_or_dict, dict):
        return grn_obj_or_dict
    else:
        raise ValueError("Invalid GRN data provided for PDF generation.")


def build_grn_html(grn_obj_or_dict, user_name="Storekeeper") -> str:
    """
    Build standalone A4 HTML matching the universal Joitex letterhead digital stationery
    (JoitexLetterhead.presets.grnReceipt) with 100% pixel-perfect accuracy.
    """
    data = _extract_grn_data(grn_obj_or_dict)

    grn_no = str(data.get('grn_number') or f"GRN-{now_ist().strftime('%Y%m%d%H%M%S')}")
    doc_date = str(data.get('docDate') or data.get('created_at') or now_ist().strftime('%d/%m/%Y'))
    if ' ' in doc_date and len(doc_date) > 10:
        try:
            doc_date = datetime.strptime(doc_date.split(' ')[0], '%Y-%m-%d').strftime('%d/%m/%Y')
        except Exception:
            pass

    receiving_company = str(data.get('receiving_company') or 'Joitex')
    is_spacelink = (receiving_company.lower() == 'spacelink')
    company_display = 'Spacelink Communications' if is_spacelink else 'Joitex Telecom Pvt Ltd'

    try:
        cfg = get_letterhead_config()
    except Exception:
        cfg = {}

    if is_spacelink:
        comp_legal = 'SPACELINK COMMUNICATIONS'
        comp_cin = 'U72900PN2022PTC214589'
        comp_gst = '27AASFC1234F1Z9'
        comp_pan = 'AASFC1234F'
        comp_addr = 'Shop No 4, Ground Floor, Sai Plaza, Sinhagad Road, Pune, Maharashtra 411041'
        c_phone = '+91 98220 12345'
        c_web = 'www.spacelink.in'
        c_email = 'support@spacelink.in'
    else:
        comp_legal = str(cfg.get('name') or 'JOITEX TELECOM PRIVATE LIMITED')
        comp_cin = str(cfg.get('cin') or 'U64200PN2021PTC199845')
        comp_gst = str(cfg.get('gstin') or '27AABCJ9821L1ZM')
        comp_pan = str(cfg.get('pan') or 'AABCJ9821L')
        comp_addr = str(cfg.get('address') or 'Office No 11, Upper Ground Floor, Ganesh Vishwa Society, Katraj - Kondhwa Rd, Gokul Nagar, Kondhwa Budruk, Pune, Maharashtra 411048')
        c_phone = str(cfg.get('phone') or '+91 97300 02199')
        c_web = str(cfg.get('web') or 'www.joitex.com')
        c_email = str(cfg.get('email') or 'info@joitex.com')

    vendor_name = str(data.get('vendor_name') or '-')
    inv_no = str(data.get('invoice_number') or '-')
    inv_date = str(data.get('invoice_date') or doc_date)
    store_name = str(data.get('store_name') or 'Main Store Depot')
    receiver_name = str(data.get('receiver_name') or user_name or 'Store In-Charge')

    items = data.get('items', [])
    calc_subtotal = 0.0
    calc_gst = 0.0
    for it in items:
        qty = float(it.get('quantity') or 0)
        u_price = float(it.get('unit_price') or 0.0)
        t_price = float(it.get('total_price') or (qty * u_price))
        g_rate = float(it.get('gst_rate') or 0.0)
        line_gst = float(it.get('gst_amount') if it.get('gst_amount') is not None else round(t_price * (g_rate / 100.0), 2))
        calc_subtotal += t_price
        calc_gst += line_gst

    subtotal = float(data.get('subtotal') or 0.0)
    if subtotal <= 0 and calc_subtotal > 0:
        subtotal = round(calc_subtotal, 2)

    gst_amount = float(data.get('gst_amount') or 0.0)
    if gst_amount <= 0 and calc_gst > 0:
        gst_amount = round(calc_gst, 2)

    # Total gross invoiced must strictly be subtotal (base net) + gst_amount
    if subtotal > 0 or gst_amount > 0:
        total_amount = round(subtotal + gst_amount, 2)
    else:
        total_amount = float(data.get('total_amount') or 0.0)
    physical_total = float(data.get('physical_invoice_total') or total_amount or 0.0)
    if physical_total <= subtotal and gst_amount > 0:
        physical_total = total_amount
    is_verified = bool(data.get('is_verified'))

    cgst_amount = round(gst_amount / 2.0, 2)
    sgst_amount = round(gst_amount / 2.0, 2)
    table_rows_html = ""

    for idx, it in enumerate(items, 1):
        mat_name = str(it.get('material_name') or it.get('name') or 'Hardware Model')
        unit = str(it.get('unit') or 'pcs').lower()
        qty = float(it.get('quantity') or 0)
        qty_disp = int(qty) if qty.is_integer() else f"{qty:.2f}"
        u_price = float(it.get('unit_price') or 0.0)
        t_price = float(it.get('total_price') or (qty * u_price))
        g_rate = float(it.get('gst_rate') or 0.0)
        line_gst = float(it.get('gst_amount') if it.get('gst_amount') is not None else round(t_price * (g_rate / 100.0), 2))
        line_gross = float(it.get('total_with_tax') if it.get('total_with_tax') is not None else round(t_price + line_gst, 2))
        w_months = int(it.get('warranty_months') or 0)
        cond = str(it.get('condition') or 'GOOD').upper()

        raw_serials = it.get('serials', [])
        if isinstance(raw_serials, str):
            raw_serials = [s.strip() for s in re.split(r'[\r\n,;\t]+', raw_serials) if s.strip()]

        if raw_serials:
            serials_str = ", ".join(escape_html(s) for s in raw_serials)
            serials_html = f'<div class="joitex-lh-serials-plain"><span class="serials-lbl">S/N:</span> <span class="serials-val">{serials_str}</span></div>'
        else:
            serials_html = '<div class="joitex-lh-serials-plain text-secondary small fst-italic">Bulk &bull; Non-serialized</div>'

        cond_class = 'cond-good'
        if cond == 'FAULTY':
            cond_class = 'cond-faulty'
        elif cond == 'DAMAGED':
            cond_class = 'cond-damaged'

        if w_months > 0:
            warranty_html = f'<span class="badge bg-light text-dark border font-mono-num"><i class="bi bi-shield-check text-success me-1"></i>{w_months} Mo</span>'
        else:
            warranty_html = '<span class="text-secondary small">Standard</span>'

        if g_rate > 0:
            gst_badge = f'<span class="badge bg-primary-subtle text-primary font-mono-num">{g_rate:g}% (Rs. {line_gst:,.2f})</span>'
        else:
            gst_badge = '<span class="badge bg-light text-muted border font-mono-num">0%</span>'

        table_rows_html += f"""
        <tr>
            <td class="col-center">{idx}</td>
            <td>
                <strong>{escape_html(mat_name)}</strong>
                {serials_html}
            </td>
            <td class="col-center"><span class="joitex-lh-condition-badge {cond_class}">{escape_html(cond)}</span></td>
            <td class="col-center">{warranty_html}</td>
            <td class="col-center"><span class="badge bg-light text-dark border font-mono-num">{escape_html(unit)}</span></td>
            <td class="col-num font-mono-num fw-bold">{qty_disp}</td>
            <td class="col-num font-mono-num">Rs. {u_price:,.2f}</td>
            <td class="col-num font-mono-num fw-bold">Rs. {t_price:,.2f}</td>
            <td class="col-num font-mono-num">{gst_badge}</td>
            <td class="col-num font-mono-num fw-bold text-dark">Rs. {line_gross:,.2f}</td>
        </tr>
        """

    css_content = _get_letterhead_css()
    icon_b64 = _get_icon_b64()

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Goods Receipt Note #{escape_html(grn_no)}</title>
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
    min-height: 297mm !important;
    border: none !important;
    box-shadow: none !important;
    border-radius: 0 !important;
    margin: 0 auto !important;
    padding: 0 !important;
    box-sizing: border-box !important;
    display: flex !important;
    flex-direction: column !important;
    justify-content: space-between !important;
    position: relative !important;
    background: #ffffff !important;
}}

.joitex-lh-body-area {{
    flex: 1 1 auto !important;
    padding: 10px 44px 14px 44px !important;
    box-sizing: border-box !important;
}}

.joitex-lh-serials-plain {{
    margin-top: 2px !important;
    font-size: 0.68rem !important;
    line-height: 1.35 !important;
    color: #334155 !important;
    word-break: break-word !important;
}}

.joitex-lh-serials-plain .serials-lbl {{
    font-weight: 700 !important;
    color: #64748b !important;
    margin-right: 3px !important;
    font-size: 0.65rem !important;
    text-transform: uppercase !important;
    letter-spacing: 0.03em !important;
}}

.joitex-lh-serials-plain .serials-val {{
    font-family: 'Geist Mono', 'JetBrains Mono', 'SFMono-Regular', Menlo, Consolas, monospace !important;
    color: #0f172a !important;
    font-weight: 500 !important;
    letter-spacing: 0.01em !important;
}}
</style>
</head>
<body>
<div class="joitex-letterhead-sheet portrait" id="grnSheet">
    <!-- Top-Right Angular Vector Geometric Accent -->
    <div class="joitex-lh-top-corner">
        <svg viewBox="0 0 135 95" preserveAspectRatio="none">
            <line x1="15" y1="0" x2="110" y2="95" stroke="#cbd5e1" stroke-width="1.2" />
            <polygon points="35,0 72,0 135,65 135,95 110,95 20,0" fill="#fc012e" />
            <polygon points="72,0 135,0 135,65" fill="#1b2432" />
        </svg>
    </div>

    <!-- Header Block -->
    <div class="joitex-lh-header-block">
        <div class="joitex-lh-header-main">
            <div class="joitex-lh-brand-lockup">
                <img src="data:image/png;base64,{icon_b64}" alt="Joitex" style="width: 44px; height: 44px; object-fit: contain; margin-right: 12px;" />
                <div>
                    <div class="brand-title">Joitex<span class="red">Fiber</span></div>
                    <div class="brand-tagline">CONNECTING A BRIGHTER TOMORROW</div>
                </div>
            </div>
            <div class="joitex-lh-creds-block">
                <div class="cred-company">{escape_html(comp_legal)}</div>
                <div class="cred-row">CIN: <span class="cred-mono">{escape_html(comp_cin)}</span> &bull; GSTIN: <span class="cred-mono">{escape_html(comp_gst)}</span></div>
                <div class="cred-row">{escape_html(comp_addr)}</div>
                <div class="cred-row">Ph: <span class="cred-mono">{escape_html(c_phone)}</span> &bull; Web: <span class="cred-mono">{escape_html(c_web)}</span> &bull; Email: <span class="cred-mono">{escape_html(c_email)}</span></div>
            </div>
        </div>
        <div class="joitex-lh-laser-accent"></div>
    </div>

    <!-- Body Area -->
    <div class="joitex-lh-body-area">
        <!-- Voucher Title Banner -->
        <div class="joitex-lh-voucher-banner">
            <div>
                <div class="voucher-title"><i class="bi bi-box-arrow-in-down text-danger me-1"></i>Goods Receipt Note (GRN) #{escape_html(grn_no)}</div>
                <div class="small text-secondary mt-0.5">Vendor Invoice: <strong class="font-mono-num text-dark">{escape_html(inv_no)}</strong> &bull; Date: <strong class="font-mono-num text-dark">{escape_html(inv_date)}</strong></div>
            </div>
            <div class="text-end">
                <span class="badge {'bg-success text-white' if is_verified else 'bg-warning text-dark'} font-mono-num px-2.5 py-1 text-uppercase">{'VERIFIED & MATCHED' if is_verified else 'UNVERIFIED'}</span>
                <div class="small text-secondary mt-0.5 font-mono-num">{escape_html(company_display)}</div>
            </div>
        </div>

        <!-- Inward Parties Grid -->
        <div class="joitex-lh-party-grid">
            <div class="joitex-lh-party-card">
                <div class="party-role">Inward Vendor / Supplier</div>
                <div class="party-name">{escape_html(vendor_name)}</div>
                <div class="party-meta">Invoice #{escape_html(inv_no)} &bull; Date: {escape_html(inv_date)}</div>
            </div>
            <div class="joitex-lh-party-card">
                <div class="party-role">Receiving Warehouse &amp; Store</div>
                <div class="party-name">{escape_html(store_name)}</div>
                <div class="party-meta">Receiver: {escape_html(receiver_name)} &bull; Entity: {escape_html(company_display)}</div>
            </div>
        </div>

        <!-- Items Table -->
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
                {table_rows_html}
            </tbody>
        </table>

        <!-- Verification & Totals Deck -->
        <div class="joitex-lh-verification-deck">
            <div class="joitex-lh-verify-card">
                <div class="joitex-lh-verify-title">
                    <i class="bi bi-file-earmark-check text-primary me-1"></i> Physical Invoice Verification
                </div>
                <div class="d-flex justify-content-between py-1 border-bottom">
                    <span class="text-secondary">Physical Paper Invoice Total:</span>
                    <span class="font-mono-num fw-bold text-dark">Rs. {physical_total:,.2f}</span>
                </div>
                <div class="d-flex justify-content-between pt-1">
                    <span class="text-secondary">Bill Verification Status:</span>
                    <span class="{'text-success' if is_verified else 'text-warning'} fw-bold"><i class="bi {'bi-patch-check-fill' if is_verified else 'bi-hourglass-split'} me-1"></i>{'Verified & Matched' if is_verified else 'Unverified'}</span>
                </div>
                <div class="text-secondary small mt-1">
                    <strong>Valuation Policy:</strong> Material inventory valuation is strictly counted and recorded at Net Base Rate (Ex-GST).
                </div>
            </div>

            <div class="joitex-lh-verify-card">
                <div class="joitex-lh-verify-title">
                    <i class="bi bi-receipt-cutoff text-success me-1"></i> Financial Totals &amp; GST ITC Breakdown
                </div>
                <div class="d-flex justify-content-between py-0.5">
                    <span class="text-secondary">Taxable Subtotal (Net Base):</span>
                    <span class="font-mono-num fw-bold text-dark">Rs. {subtotal:,.2f}</span>
                </div>
                <div class="d-flex justify-content-between py-0.5">
                    <span class="text-secondary">Central GST (CGST - 50%):</span>
                    <span class="font-mono-num text-secondary">Rs. {cgst_amount:,.2f}</span>
                </div>
                <div class="d-flex justify-content-between py-0.5">
                    <span class="text-secondary">State GST (SGST - 50%):</span>
                    <span class="font-mono-num text-secondary">Rs. {sgst_amount:,.2f}</span>
                </div>
                <div class="d-flex justify-content-between py-0.5 border-top">
                    <span class="text-secondary">Total GST (Input Tax Credit):</span>
                    <span class="font-mono-num fw-bold text-success">Rs. {gst_amount:,.2f}</span>
                </div>
                <div class="d-flex justify-content-between pt-1 border-top mt-1">
                    <span class="fw-bold text-dark">Total Gross Invoiced (Payable):</span>
                    <span class="font-mono-num fw-bold text-danger fs-6">Rs. {total_amount:,.2f}</span>
                </div>
            </div>
        </div>

        <!-- Directives & Dual Signatory Block -->
        <div class="joitex-lh-signatory-deck mt-2">
            <div class="joitex-lh-sign-col" style="max-width: 320px;">
                <div class="sign-heading">Statutory &amp; Operational Directives:</div>
                <div class="sign-directive-item">1. Materials inspected for physical integrity, serial barcodes, and vendor warranty terms prior to storage.</div>
                <div class="sign-directive-item">2. Base valuation recorded in the immutable stock ledger excluding claimable input taxes.</div>
                <div class="sign-directive-item">3. Computer-generated Goods Receipt Note valid for storekeeper reconciliation and internal audit.</div>
            </div>
            <div class="joitex-lh-sign-col text-end">
                <div class="sign-for-company">For {escape_html(comp_legal)}</div>
                <div class="sign-signature-space" style="height: 38px;"></div>
                <div class="sign-name">{escape_html(receiver_name)}</div>
                <div class="sign-title">Storekeeper / Authorised Receiver</div>
            </div>
        </div>
    </div>

    <!-- Footer Block -->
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
    return html_doc


def generate_grn_pdf_playwright(grn_obj_or_dict, user_name="Storekeeper") -> tuple[bytes, str]:
    """
    Generate pixel-perfect A4 vector PDF matching the Joitex universal letterhead
    stationery using Playwright Chromium headless engine.
    """
    from playwright.sync_api import sync_playwright

    data = _extract_grn_data(grn_obj_or_dict)
    grn_no = str(data.get('grn_number') or f"GRN-{now_ist().strftime('%Y%m%d%H%M%S')}")
    clean_grn_no = grn_no.replace('/', '_').replace('\\', '_').replace(' ', '_')
    filename = f"Official_Goods_Receipt_Note_{clean_grn_no}.pdf"

    html_content = build_grn_html(data, user_name)

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=['--no-sandbox', '--disable-setuid-sandbox', '--disable-dev-shm-usage', '--disable-gpu']
        )
        page = browser.new_page()
        page.set_content(html_content, wait_until='load', timeout=10000)
        pdf_bytes = page.pdf(
            format='A4',
            print_background=True,
            margin={'top': '0', 'right': '0', 'bottom': '0', 'left': '0'}
        )
        browser.close()

    return pdf_bytes, filename


class NumberedCanvas(canvas.Canvas):
    """
    Two-pass canvas to dynamically compute and draw total page count,
    corporate running footer, and top registration marks.
    """
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_decorations(num_pages)
            super().showPage()
        super().save()

    def draw_page_decorations(self, page_count):
        self.saveState()
        w, h = A4

        # Top corporate laser line (2.5pt crimson)
        self.setFillColor(colors.HexColor('#fc012e'))
        self.rect(0, h - 3, w, 3, stroke=0, fill=1)

        # Bottom running baseline
        self.setFont('Helvetica', 7.5)
        self.setFillColor(colors.HexColor('#64748b'))
        self.drawString(34, 18, "Joitex Fiber IVM - Official Digital Stationery | CIN: U64200PN2021PTC199845 | GSTIN: 27AABCJ9821L1ZM")
        page_str = f"Page {self._pageNumber} of {page_count}"
        self.drawRightString(w - 34, 18, page_str)

        # Baseline separator rule
        self.setStrokeColor(colors.HexColor('#e2e8f0'))
        self.setLineWidth(0.6)
        self.line(34, 28, w - 34, 28)

        self.restoreState()


def _format_currency(val):
    try:
        f = float(val or 0.0)
        return f"Rs. {f:,.2f}"
    except Exception:
        return "Rs. 0.00"


def generate_grn_pdf_reportlab(grn_obj_or_dict, user_name="Storekeeper") -> tuple[bytes, str]:
    """
    Fallback vector PDF generator using ReportLab with high-fidelity letterhead layout.
    """
    data = _extract_grn_data(grn_obj_or_dict)
    grn_no = str(data.get('grn_number') or f"GRN-{now_ist().strftime('%Y%m%d%H%M%S')}")
    clean_grn_no = grn_no.replace('/', '_').replace('\\', '_').replace(' ', '_')
    filename = f"Official_Goods_Receipt_Note_{clean_grn_no}.pdf"

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=34,
        rightMargin=34,
        topMargin=32,
        bottomMargin=42
    )

    W, H = A4
    printable_w = W - 68

    try:
        cfg = get_letterhead_config()
    except Exception:
        cfg = {}

    styles = getSampleStyleSheet()

    style_company_title = ParagraphStyle(
        'CompanyTitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=12,
        leading=15,
        textColor=colors.HexColor('#0f172a')
    )
    style_company_creds = ParagraphStyle(
        'CompanyCreds',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7.2,
        leading=9.5,
        textColor=colors.HexColor('#475569')
    )
    style_doc_badge = ParagraphStyle(
        'DocBadge',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=9.5,
        leading=12,
        textColor=colors.HexColor('#ffffff'),
        alignment=1
    )
    style_doc_sub = ParagraphStyle(
        'DocSub',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7.2,
        leading=9.5,
        textColor=colors.HexColor('#334155'),
        alignment=2
    )

    style_th = ParagraphStyle(
        'TH',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=6.8,
        leading=8.2,
        textColor=colors.HexColor('#0f172a'),
        alignment=0
    )
    style_th_center = ParagraphStyle(
        'THCenter',
        parent=style_th,
        alignment=1
    )
    style_th_right = ParagraphStyle(
        'THRight',
        parent=style_th,
        alignment=2
    )
    style_td = ParagraphStyle(
        'TD',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7.2,
        leading=9.0,
        textColor=colors.HexColor('#1e293b')
    )
    style_td_center = ParagraphStyle(
        'TDCenter',
        parent=style_td,
        alignment=1
    )
    style_td_right = ParagraphStyle(
        'TDRight',
        parent=style_td,
        alignment=2
    )
    style_serial_plain = ParagraphStyle(
        'SerialPlain',
        parent=styles['Normal'],
        fontName='Courier',
        fontSize=6.5,
        leading=8.0,
        textColor=colors.HexColor('#334155')
    )

    style_box_title = ParagraphStyle(
        'BoxTitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=8.0,
        leading=10.0,
        textColor=colors.HexColor('#0f172a')
    )
    style_box_label = ParagraphStyle(
        'BoxLabel',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7.2,
        leading=9.0,
        textColor=colors.HexColor('#475569')
    )
    style_box_val = ParagraphStyle(
        'BoxVal',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=7.5,
        leading=9.5,
        textColor=colors.HexColor('#0f172a'),
        alignment=2
    )

    elements = []

    # 1. Letterhead Top Header Block
    receiving_company = data.get('receiving_company', 'Joitex')
    if str(receiving_company).lower() == 'spacelink':
        comp_display = 'SPACELINK COMMUNICATIONS'
        comp_cin = 'U72900PN2022PTC214589'
        comp_gstin = '27AASFC1234F1Z9'
        comp_pan = 'AASFC1234F'
    else:
        comp_display = cfg.get('name', 'JOITEX TELECOM PRIVATE LIMITED')
        comp_cin = cfg.get('cin', 'U64200PN2021PTC199845')
        comp_gstin = cfg.get('gstin', '27AABCJ9821L1ZM')
        comp_pan = cfg.get('pan', 'AABCJ9821L')

    comp_address = cfg.get('address', 'Office No 11, Upper Ground Floor, Ganesh Vishwa Society, Katraj - Kondhwa Rd, Gokul Nagar, Kondhwa Budruk, Pune, Maharashtra 411048')
    comp_phone = cfg.get('phone', '+91 97300 02199')
    comp_email = cfg.get('email', 'info@joitex.com')

    header_left = [
        Paragraph(f"<b>{comp_display}</b>", style_company_title),
        Spacer(1, 2),
        Paragraph(f"<b>CIN:</b> {comp_cin} &bull; <b>GSTIN:</b> {comp_gstin} &bull; <b>PAN:</b> {comp_pan}", style_company_creds),
        Paragraph(f"{comp_address}", style_company_creds),
        Paragraph(f"Ph: {comp_phone} &bull; Email: {comp_email} &bull; Web: www.joitex.com", style_company_creds),
    ]

    inv_date = data.get('invoice_date') or data.get('created_at') or now_ist().strftime('%d/%m/%Y')
    is_verified = bool(data.get('is_verified'))

    badge_table = Table([[Paragraph("GOODS RECEIPT NOTE", style_doc_badge)]], colWidths=[printable_w * 0.35])
    badge_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor('#fc012e')),
        ('TOPPADDING', (0,0), (-1,-1), 4),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
        ('ALIGN', (0,0), (-1,-1), 'CENTER'),
    ]))

    header_right = [
        badge_table,
        Spacer(1, 3),
        Paragraph(f"Voucher No: <b>{grn_no}</b>", style_doc_sub),
        Paragraph(f"Voucher Date: <b>{inv_date}</b>", style_doc_sub),
        Paragraph(f"Status: <b>{'VERIFIED & MATCHED' if is_verified else 'UNVERIFIED'}</b>", style_doc_sub),
    ]

    header_table = Table([[header_left, header_right]], colWidths=[printable_w * 0.65, printable_w * 0.35])
    header_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('LEFTPADDING', (0,0), (-1,-1), 0),
        ('RIGHTPADDING', (0,0), (-1,-1), 0),
        ('TOPPADDING', (0,0), (-1,-1), 0),
        ('BOTTOMPADDING', (0,0), (-1,-1), 0),
    ]))
    elements.append(header_table)
    elements.append(Spacer(1, 10))

    # 2. Party Cards Grid
    vendor_name = data.get('vendor_name', 'General Supplier')
    inv_no = data.get('invoice_number', 'N/A')
    store_name = data.get('store_name', 'Main Warehouse')
    receiver_name = data.get('receiver_name') or user_name or 'Storekeeper'

    party_left_content = [
        Paragraph("<b>INWARD VENDOR / SUPPLIER</b>", style_box_title),
        Spacer(1, 2),
        Paragraph(f"Vendor Name: <b>{vendor_name}</b>", style_td),
        Paragraph(f"Vendor Invoice No: <b>{inv_no}</b>", style_td),
        Paragraph(f"Invoice Date: <b>{inv_date}</b>", style_td),
    ]

    party_right_content = [
        Paragraph("<b>RECEIVING WAREHOUSE & STORE</b>", style_box_title),
        Spacer(1, 2),
        Paragraph(f"Store Location: <b>{store_name}</b>", style_td),
        Paragraph(f"Receiving Officer: <b>{receiver_name}</b>", style_td),
        Paragraph(f"Receiving Entity: <b>{comp_display}</b>", style_td),
    ]

    party_left_card = Table([[party_left_content]], colWidths=[printable_w * 0.485])
    party_left_card.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor('#f8fafc')),
        ('BOX', (0,0), (-1,-1), 0.6, colors.HexColor('#cbd5e1')),
        ('TOPPADDING', (0,0), (-1,-1), 6),
        ('BOTTOMPADDING', (0,0), (-1,-1), 6),
        ('LEFTPADDING', (0,0), (-1,-1), 8),
        ('RIGHTPADDING', (0,0), (-1,-1), 8),
    ]))

    party_right_card = Table([[party_right_content]], colWidths=[printable_w * 0.485])
    party_right_card.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor('#f8fafc')),
        ('BOX', (0,0), (-1,-1), 0.6, colors.HexColor('#cbd5e1')),
        ('TOPPADDING', (0,0), (-1,-1), 6),
        ('BOTTOMPADDING', (0,0), (-1,-1), 6),
        ('LEFTPADDING', (0,0), (-1,-1), 8),
        ('RIGHTPADDING', (0,0), (-1,-1), 8),
    ]))

    parties_table = Table([[party_left_card, '', party_right_card]], colWidths=[printable_w * 0.485, printable_w * 0.03, printable_w * 0.485])
    parties_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('LEFTPADDING', (0,0), (-1,-1), 0),
        ('RIGHTPADDING', (0,0), (-1,-1), 0),
        ('TOPPADDING', (0,0), (-1,-1), 0),
        ('BOTTOMPADDING', (0,0), (-1,-1), 0),
    ]))
    elements.append(parties_table)
    elements.append(Spacer(1, 10))

    # 3. Itemized Equipment Table
    col_w = [
        22,
        145.27,
        45,
        45,
        35,
        35,
        50,
        50,
        50,
        50
    ]

    table_rows = [
        [
            Paragraph("#", style_th_center),
            Paragraph("Material Model & Serial Numbers", style_th),
            Paragraph("Condition", style_th_center),
            Paragraph("Warranty", style_th_center),
            Paragraph("Unit", style_th_center),
            Paragraph("Qty", style_th_right),
            Paragraph("Base Rate", style_th_right),
            Paragraph("Taxable Base", style_th_right),
            Paragraph("GST", style_th_right),
            Paragraph("Total Gross", style_th_right),
        ]
    ]

    items = data.get('items', [])
    calc_subtotal = 0.0
    calc_gst = 0.0

    for idx, it in enumerate(items, 1):
        mat_name = it.get('material_name') or it.get('name') or "Hardware Item"
        qty = float(it.get('quantity') or 0)
        qty_str = f"{int(qty)}" if qty.is_integer() else f"{qty:.2f}"
        u_price = float(it.get('unit_price') or 0.0)
        t_price = float(it.get('total_price') or (qty * u_price))
        g_rate = float(it.get('gst_rate') or 0.0)
        g_amt = float(it.get('gst_amount') if it.get('gst_amount') is not None else round(t_price * (g_rate / 100.0), 2))
        t_gross = float(it.get('total_with_tax') if it.get('total_with_tax') is not None else round(t_price + g_amt, 2))

        calc_subtotal += t_price
        calc_gst += g_amt

        cond = (it.get('condition') or 'GOOD').upper()
        w_months = int(it.get('warranty_months') or 0)
        warranty_str = f"{w_months} Mo" if w_months > 0 else "Standard"

        raw_serials = it.get('serials', [])
        if isinstance(raw_serials, str):
            raw_serials = [s.strip() for s in re.split(r'[\r\n,;\t]+', raw_serials) if s.strip()]

        if raw_serials:
            serials_str = ", ".join(raw_serials)
            mat_cell = [
                Paragraph(f"<b>{mat_name}</b>", style_td),
                Paragraph(f"<b>S/N:</b> {serials_str}", style_serial_plain)
            ]
        else:
            mat_cell = [
                Paragraph(f"<b>{mat_name}</b>", style_td),
                Paragraph("<font color='#64748b'>[Bulk consumable / Non-serialized]</font>", style_serial_plain)
            ]

        gst_disp = f"{g_rate:g}%<br/>Rs. {g_amt:,.2f}" if g_rate > 0 else "0%"

        row = [
            Paragraph(str(idx), style_td_center),
            mat_cell,
            Paragraph(cond, style_td_center),
            Paragraph(warranty_str, style_td_center),
            Paragraph(str(it.get('unit') or 'pcs'), style_td_center),
            Paragraph(qty_str, style_td_right),
            Paragraph(f"Rs. {u_price:,.2f}", style_td_right),
            Paragraph(f"Rs. {t_price:,.2f}", style_td_right),
            Paragraph(gst_disp, style_td_right),
            Paragraph(f"Rs. {t_gross:,.2f}", style_td_right),
        ]
        table_rows.append(row)

    items_table = Table(table_rows, colWidths=col_w, repeatRows=1)
    items_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#f1f5f9')),
        ('LINEBELOW', (0,0), (-1,0), 1.2, colors.HexColor('#0f172a')),
        ('LINEBELOW', (0,1), (-1,-1), 0.5, colors.HexColor('#e2e8f0')),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
        ('TOPPADDING', (0,0), (-1,-1), 4),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
        ('LEFTPADDING', (0,0), (-1,-1), 4),
        ('RIGHTPADDING', (0,0), (-1,-1), 4),
    ]))
    elements.append(items_table)
    elements.append(Spacer(1, 10))

    # 4. Dual-Deck Verification & Totals Deck
    stored_subtotal = float(data.get('subtotal') or calc_subtotal)
    stored_gst = float(data.get('gst_amount') or calc_gst)
    # Total gross invoiced must strictly be base net + GST ITC
    if stored_subtotal > 0 or stored_gst > 0:
        stored_total = round(stored_subtotal + stored_gst, 2)
    else:
        stored_total = float(data.get('total_amount') or 0.0)
    phys_total = float(data.get('physical_invoice_total') or stored_total)
    if phys_total <= stored_subtotal and stored_gst > 0:
        phys_total = stored_total

    cgst = round(stored_gst / 2.0, 2)
    sgst = round(stored_gst / 2.0, 2)

    deck_left_rows = [
        [Paragraph("<b>PHYSICAL INVOICE VERIFICATION</b>", style_box_title), ''],
        [Paragraph("Physical Paper Invoice Total:", style_box_label), Paragraph(f"<b>{_format_currency(phys_total)}</b>", style_box_val)],
        [Paragraph("Bill Verification Status:", style_box_label), Paragraph(f"<font color='{'#15803d' if is_verified else '#b45309'}'><b>{'Verified & Matched' if is_verified else 'Unverified'}</b></font>", style_box_val)],
        [Paragraph("<font size=6.5 color='#64748b'><b>Valuation Policy:</b> Material inventory valuation is strictly counted and recorded at Net Base Rate (Ex-GST).</font>", style_td), '']
    ]
    deck_left = Table(deck_left_rows, colWidths=[printable_w * 0.28, printable_w * 0.20])
    deck_left.setStyle(TableStyle([
        ('SPAN', (0,0), (1,0)),
        ('SPAN', (0,3), (1,3)),
        ('LINEBELOW', (0,1), (-1,1), 0.5, colors.HexColor('#e2e8f0')),
        ('TOPPADDING', (0,0), (-1,-1), 2),
        ('BOTTOMPADDING', (0,0), (-1,-1), 2),
        ('LEFTPADDING', (0,0), (-1,-1), 4),
        ('RIGHTPADDING', (0,0), (-1,-1), 4),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
    ]))

    deck_right_rows = [
        [Paragraph("<b>FINANCIAL TOTALS & GST ITC BREAKDOWN</b>", style_box_title), ''],
        [Paragraph("Taxable Subtotal (Net Base):", style_box_label), Paragraph(_format_currency(stored_subtotal), style_box_val)],
        [Paragraph("Central GST (CGST - 50%):", style_box_label), Paragraph(_format_currency(cgst), style_box_val)],
        [Paragraph("State GST (SGST - 50%):", style_box_label), Paragraph(_format_currency(sgst), style_box_val)],
        [Paragraph("Total GST (Input Tax Credit):", style_box_label), Paragraph(f"<font color='#15803d'><b>{_format_currency(stored_gst)}</b></font>", style_box_val)],
        [Paragraph("<b>Total Gross Invoiced (Payable):</b>", style_box_label), Paragraph(f"<font color='#dc2626'><b>{_format_currency(stored_total)}</b></font>", style_box_val)],
    ]
    deck_right = Table(deck_right_rows, colWidths=[printable_w * 0.28, printable_w * 0.20])
    deck_right.setStyle(TableStyle([
        ('SPAN', (0,0), (1,0)),
        ('LINEBELOW', (0,4), (-1,4), 0.8, colors.HexColor('#cbd5e1')),
        ('TOPPADDING', (0,0), (-1,-1), 2),
        ('BOTTOMPADDING', (0,0), (-1,-1), 2),
        ('LEFTPADDING', (0,0), (-1,-1), 4),
        ('RIGHTPADDING', (0,0), (-1,-1), 4),
        ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
    ]))

    deck_table = Table([[deck_left, '', deck_right]], colWidths=[printable_w * 0.485, printable_w * 0.03, printable_w * 0.485])
    deck_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (0,0), colors.HexColor('#f8fafc')),
        ('BACKGROUND', (2,0), (2,0), colors.HexColor('#f8fafc')),
        ('BOX', (0,0), (0,0), 0.6, colors.HexColor('#cbd5e1')),
        ('BOX', (2,0), (2,0), 0.6, colors.HexColor('#cbd5e1')),
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('LEFTPADDING', (0,0), (-1,-1), 4),
        ('RIGHTPADDING', (0,0), (-1,-1), 4),
        ('TOPPADDING', (0,0), (-1,-1), 4),
        ('BOTTOMPADDING', (0,0), (-1,-1), 4),
    ]))
    elements.append(deck_table)
    elements.append(Spacer(1, 10))

    # 5. Dual Signatory Block
    sign_table_data = [
        [
            Paragraph(f"<b>For {comp_display}</b><br/><br/><br/>____________________________<br/><b>{receiver_name}</b><br/>Storekeeper / Receiving In-Charge", style_td),
            Paragraph("<b>Hardware Quality Desk</b><br/><br/><br/>____________________________<br/><b>Quality Inspection Officer</b><br/>Hardware Quality Inspection Desk", style_td_right)
        ]
    ]
    sign_table = Table(sign_table_data, colWidths=[printable_w * 0.5, printable_w * 0.5])
    sign_table.setStyle(TableStyle([
        ('VALIGN', (0,0), (-1,-1), 'TOP'),
        ('LEFTPADDING', (0,0), (-1,-1), 0),
        ('RIGHTPADDING', (0,0), (-1,-1), 0),
        ('TOPPADDING', (0,0), (-1,-1), 0),
        ('BOTTOMPADDING', (0,0), (-1,-1), 0),
    ]))
    elements.append(KeepTogether([sign_table]))

    doc.build(elements, canvasmaker=NumberedCanvas)
    return buffer.getvalue(), filename


def generate_grn_receipt_pdf(grn_obj_or_dict, user_name="Storekeeper") -> tuple[bytes, str]:
    """
    Primary Goods Receipt Note (GRN) PDF generator.
    Generates official A4 corporate vector PDF matching the Joitex letterhead stationery specifications.
    Attempts Playwright first for 100% pixel-perfect visual parity with the web app;
    falls back gracefully to high-fidelity ReportLab vector engine.
    """
    try:
        return generate_grn_pdf_playwright(grn_obj_or_dict, user_name)
    except Exception as pw_err:
        logger.warning(f"[Playwright GRN PDF Failed, using ReportLab vector engine]: {pw_err}")
        return generate_grn_pdf_reportlab(grn_obj_or_dict, user_name)
