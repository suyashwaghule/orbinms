"""
Joitex Fiber IVM - High-Throughput ReportLab Vector PDF Streaming Engine
=======================================================================
Generates pixel-perfect, commercial-grade vector PDF invoices matching the
Official Joitex Corporate Letterhead Stationery with:
- Top-right angular geometric vector accent (#1b2432 navy + #fc012e crimson)
- Authentic Joitex Fiber emblem and brand lockup
- Vertical divider and official company credentials
- Contact strip with red circular indicators and red accent underline
- Subtle central watermark vector
- Bottom angled vector banner with '| PEOPLE | NETWORKS | POSSIBILITIES'
- Two-column metadata grids (Billed To Client, Document Details)
- Zebra-striped line items tables with clean typography
- CBDT Circular 23/2017 Section 194J TDS breakdown and GST tax split
- GST LUT Zero-Rated Export statutory declaration banner
- Dynamic embedded UPI QR code
- Legal e-signature audit certificate block
- Dual-scale legal amount in words banner

Strictly adheres to:
- Rule 1: Zero Emojis Policy
- Rule 8: Uniform IST Timezone
"""

import os
import html
from io import BytesIO
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, KeepTogether, HRFlowable
)
try:
    import qrcode
except ImportError:
    qrcode = None

from app.services_invoice import InvoiceService, DOCUMENT_TITLE_MAP
from app.utils_time import format_iso_ist

try:
    from app.services_letterhead import get_letterhead_config
except ImportError:
    from backend.app.services_letterhead import get_letterhead_config


def _hex_to_color(hex_str, default='#fc012e'):
    try:
        if not hex_str or not isinstance(hex_str, str):
            return colors.HexColor(default)
        hex_clean = hex_str.strip()
        if not hex_clean.startswith('#'):
            hex_clean = '#' + hex_clean
        return colors.HexColor(hex_clean)
    except Exception:
        return colors.HexColor(default)


def generate_invoice_pdf(invoice, user=None, client=None) -> bytes:
    """
    High-throughput vector PDF generator for polymorphic invoices and billing documents
    rendered upon the Authoritative Official Joitex Corporate Letterhead.
    Returns raw PDF bytes suitable for Flask Response streaming.
    """
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=36,
        rightMargin=36,
        topMargin=26,
        bottomMargin=36
    )

    printable_width = 523.27  # A4 width (595.27) - 72pt margins

    # Retrieve official letterhead configuration
    cfg = get_letterhead_config()

    # Styling & Color Tokens
    primary_color = _hex_to_color(invoice.accent_color, '#fc012e')
    navy_color = colors.HexColor('#1b2432')
    dark_slate = colors.HexColor('#0f172a')
    muted_slate = colors.HexColor('#64748b')
    light_bg = colors.HexColor('#f8fafc')
    border_color = colors.HexColor('#cbd5e1')
    highlight_bg = colors.HexColor('#f1f5f9')

    # Path to icon
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
    icon_path = os.path.join(base_dir, 'assets', 'images', 'joitex-icon.png')
    if not os.path.exists(icon_path):
        icon_path = os.path.join(base_dir, 'favicon_io', 'android-chrome-512x512.png')

    styles = getSampleStyleSheet()

    # Typography styles matching official Joitex letterhead
    brand_title_style = ParagraphStyle(
        'InvoiceBrandTitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=15,
        leading=17,
        textColor=dark_slate
    )
    brand_tagline_style = ParagraphStyle(
        'InvoiceBrandTagline',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=5.5,
        leading=7.5,
        textColor=muted_slate
    )
    comp_name_style = ParagraphStyle(
        'InvoiceCompName',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=8.5,
        leading=10.5,
        textColor=dark_slate
    )
    comp_meta_style = ParagraphStyle(
        'InvoiceCompMeta',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7,
        leading=9,
        textColor=colors.HexColor('#475569')
    )
    comp_addr_style = ParagraphStyle(
        'InvoiceCompAddr',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=6.5,
        leading=8.5,
        textColor=colors.HexColor('#334155')
    )
    contact_pill_style = ParagraphStyle(
        'InvoiceContactPill',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7,
        leading=9,
        textColor=dark_slate
    )
    style_seller_info = ParagraphStyle(
        'InvoiceSellerInfo',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7.5,
        leading=10.5,
        textColor=muted_slate
    )
    style_doc_title = ParagraphStyle(
        'InvoiceDocTitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=15,
        leading=17,
        textColor=navy_color
    )
    style_doc_subtitle = ParagraphStyle(
        'InvoiceDocSubtitle',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7,
        leading=9,
        textColor=muted_slate
    )
    style_inv_meta = ParagraphStyle(
        'InvoiceMetaRight',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7.5,
        leading=10.5,
        alignment=2,
        textColor=muted_slate
    )
    style_card_body = ParagraphStyle(
        'InvoiceCardBody',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7.5,
        leading=10.5,
        textColor=dark_slate
    )
    style_th = ParagraphStyle(
        'InvoiceTH',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=7.5,
        leading=9.5,
        textColor=dark_slate
    )
    style_box_header = ParagraphStyle(
        'InvoiceBoxHeader',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=7.5,
        leading=9.5,
        textColor=dark_slate
    )
    style_td = ParagraphStyle(
        'InvoiceTD',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7.5,
        leading=10.5,
        textColor=dark_slate
    )
    style_td_right = ParagraphStyle(
        'InvoiceTDRight',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7.5,
        leading=10.5,
        alignment=2,
        textColor=dark_slate
    )
    style_td_sub = ParagraphStyle(
        'InvoiceTDSub',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=6.5,
        leading=8.5,
        textColor=muted_slate
    )
    style_summary_lbl = ParagraphStyle(
        'InvoiceSummLbl',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7.5,
        leading=10.5,
        alignment=2,
        textColor=muted_slate
    )
    style_summary_val = ParagraphStyle(
        'InvoiceSummVal',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=7.5,
        leading=10.5,
        alignment=2,
        textColor=dark_slate
    )
    style_words = ParagraphStyle(
        'InvoiceWords',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=7.2,
        leading=10,
        textColor=navy_color
    )
    style_footer = ParagraphStyle(
        'InvoiceFooter',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=6.5,
        leading=8.5,
        alignment=1,
        textColor=muted_slate
    )

    story = []

    # =========================================================================
    # 1. OFFICIAL LETTERHEAD HEADER: Brand Lockup | Vertical Divider | Company Block
    # =========================================================================
    def _resolve_asset_path(url_or_path, default_fallback):
        if not url_or_path:
            return default_fallback
        cleaned = str(url_or_path).strip()
        if os.path.isabs(cleaned) and os.path.exists(cleaned):
            return cleaned
        rel = cleaned.lstrip('/')
        disk_path = os.path.join(base_dir, rel.replace('/', os.sep))
        if os.path.exists(disk_path):
            return disk_path
        disk_path2 = os.path.join(base_dir, 'assets', rel.replace('/', os.sep))
        if os.path.exists(disk_path2):
            return disk_path2
        return default_fallback

    custom_logo = getattr(invoice, 'seller_logo_url', None)
    header_logo_path = _resolve_asset_path(custom_logo, icon_path)

    custom_wm = getattr(invoice, 'seller_watermark_url', None)
    watermark_path = _resolve_asset_path(custom_wm, icon_path)

    custom_brand = getattr(invoice, 'seller_brand_name', None)
    custom_tagline = getattr(invoice, 'seller_tagline', None)

    if custom_brand and custom_brand.strip():
        brand_title_markup = f"<b>{custom_brand.strip()}</b>"
    else:
        brand_title_markup = 'Joitex<font color="#fc012e">Fiber</font>'

    if custom_tagline and custom_tagline.strip():
        brand_tagline_markup = str(custom_tagline).strip().upper()
    else:
        brand_tagline_markup = 'CONNECTING A BRIGHTER TOMORROW'

    brand_cell = [
        Table([
            [
                Image(header_logo_path, width=34, height=34) if os.path.exists(header_logo_path) else Paragraph("<b>J</b>", brand_title_style),
                [
                    Paragraph(brand_title_markup, brand_title_style),
                    Paragraph(brand_tagline_markup, brand_tagline_style)
                ]
            ]
        ], colWidths=[38, 122], style=[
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

    seller_name = invoice.seller_name or str(cfg.get('name') or "JOITEX TELECOM PRIVATE LIMITED")
    seller_addr = invoice.seller_address or str(cfg.get('address') or "Office No 11, Upper Ground Floor, Ganesh Vishwa Society, Katraj - Kondhwa Rd, Pune 411048")
    raw_gst = invoice.seller_gstin if invoice.seller_gstin is not None else str(cfg.get('gstin') or "")
    seller_gst = (raw_gst or "").strip()
    raw_cin = invoice.seller_cin if invoice.seller_cin is not None else str(cfg.get('cin') or "")
    seller_cin = (raw_cin or "").strip()
    seller_pan = invoice.seller_pan if invoice.seller_pan is not None else str(cfg.get('pan') or "")
    seller_phone = invoice.seller_phone or str(cfg.get('phone') or "+91 97300 02199")
    seller_email = invoice.seller_email or str(cfg.get('email') or "billing@joitex.com")
    seller_web = getattr(invoice, 'seller_website', None) or str(cfg.get('web') or "www.joitex.com")

    company_cell = [
        Paragraph(f"<b>{seller_name}</b>", comp_name_style)
    ]

    statutory_parts = []
    if seller_cin:
        statutory_parts.append(f"CIN: {html.escape(seller_cin)}")
    if seller_gst:
        statutory_parts.append(f"GSTIN: <b>{html.escape(seller_gst)}</b>")

    if statutory_parts:
        company_cell.append(
            Paragraph("&nbsp;&nbsp;|&nbsp;&nbsp;".join(statutory_parts), comp_meta_style)
        )

    company_cell.append(Paragraph(f"{seller_addr}", comp_addr_style))

    # Clearance from top-right corner polygon: colWidths sum to 523.27
    header_table = Table([[brand_cell, divider_cell, company_cell, '']], colWidths=[160, 10, 265, 88.27])
    header_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))
    story.append(header_table)
    story.append(Spacer(1, 6))

    # Contact Ribbon Strip with red accent line below
    contact_p = Paragraph(
        f'<font color="#fc012e">●</font>&nbsp;<b>{seller_phone}</b>&nbsp;&nbsp;&nbsp;&nbsp;|&nbsp;&nbsp;&nbsp;&nbsp;'
        f'<font color="#fc012e">●</font>&nbsp;<b>{seller_web}</b>&nbsp;&nbsp;&nbsp;&nbsp;|&nbsp;&nbsp;&nbsp;&nbsp;'
        f'<font color="#fc012e">●</font>&nbsp;<b>{seller_email}</b>',
        contact_pill_style
    )
    contact_table = Table([[contact_p, '']], colWidths=[310, 213.27])
    contact_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LINEBELOW', (1, 0), (1, 0), 2, colors.HexColor('#fc012e')),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]))
    story.append(contact_table)
    story.append(Spacer(1, 8))

    # =========================================================================
    # 2. DOCUMENT TITLE ROW: Title (Left) | Invoice Number & Metadata (Right)
    # =========================================================================
    doc_title = DOCUMENT_TITLE_MAP.get(invoice.document_type, 'TAX INVOICE')

    issue_date_str = invoice.issue_date.strftime('%d-%b-%Y') if invoice.issue_date else 'N/A'
    due_date_str = invoice.due_date.strftime('%d-%b-%Y') if invoice.due_date else 'N/A'
    status_str = (invoice.status or 'DRAFT').upper()

    status_color_map = {
        'PAID': '#059669',
        'PARTIALLY_PAID': '#d97706',
        'ISSUED': '#2563eb',
        'OVERDUE': '#dc2626',
        'SIGNED': '#059669',
        'DRAFT': '#64748b',
        'VOID': '#94a3b8'
    }
    badge_bg = status_color_map.get(status_str, '#64748b')

    # =========================================================================
    # 2. DOCUMENT TITLE ROW: Title (Left) | Invoice Number (Right)
    # =========================================================================
    status_str = (invoice.status or "DRAFT").upper()
    badge_color = status_color_map.get(status_str, '#e11d48')

    title_left_cell = [
        Paragraph(f"<font size=20 color='{navy_color.hexval()}'><b>INVOICE</b></font>", style_doc_title),
        Paragraph("Authentic Commercial Billing Instrument", style_doc_subtitle)
    ]
    title_right_cell = Paragraph(f"<font size=11 color='{dark_slate.hexval()}'><b># {invoice.invoice_number}</b></font>", style_td_right)

    title_table = Table([[title_left_cell, title_right_cell]], colWidths=[printable_width * 0.65, printable_width * 0.35])
    title_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LINEBELOW', (0, 0), (-1, -1), 0.5, colors.HexColor('#e2e8f0')),
    ]))
    story.append(title_table)
    story.append(Spacer(1, 8))

    # =========================================================================
    # 3. TWO-COLUMN STRUCTURED BOXES: Billed To (Left) | Invoice Details (Right)
    # =========================================================================
    client_name = invoice.client_name or "Valued Subscriber"
    raw_gstin = (invoice.client_gstin or "").strip()
    client_gstin = raw_gstin if raw_gstin else "NA"
    raw_address = (invoice.client_address or "").strip()
    client_address = raw_address if raw_address else "-"
    client_phone = invoice.client_phone or "-"
    client_email = invoice.client_email or "-"

    safe_name = html.escape(client_name)
    safe_gstin = html.escape(client_gstin)
    safe_address = html.escape(client_address).replace('\n', '<br/>')
    safe_phone = html.escape(client_phone)
    safe_email = html.escape(client_email)

    bill_to_html = (
        f"<b>{safe_name}</b><br/>"
        f"GSTIN &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;: <b>{safe_gstin}</b><br/>"
        f"Address &nbsp;&nbsp;: {safe_address}<br/>"
        f"Phone &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;: {safe_phone}<br/>"
        f"Email &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;: {safe_email}"
    )

    billed_to_box = Table(
        [
            [Paragraph("<b>Billed To:</b>", style_th)],
            [Paragraph(bill_to_html, style_card_body)]
        ],
        colWidths=[printable_width * 0.485]
    )
    billed_to_box.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.5, border_color),
        ('BACKGROUND', (0, 0), (0, 0), light_bg),
        ('TOPPADDING', (0, 0), (0, 0), 2.5),
        ('BOTTOMPADDING', (0, 0), (0, 0), 2.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 1), (0, 1), 4),
        ('BOTTOMPADDING', (0, 1), (0, 1), 6),
    ]))

    invoice_details_html = (
        f"Invoice No. &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;: <b>{invoice.invoice_number}</b> &nbsp;&nbsp;<font color='{badge_color}'><b>[{status_str}]</b></font><br/>"
        f"Invoice Date &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;: <b>{issue_date_str}</b><br/>"
        f"Due Date &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;: <b>{due_date_str}</b><br/>"
        f"Terms &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;: <b>{invoice.payment_terms or 'Net 15'}</b>"
    )
    if invoice.is_export_under_lut and invoice.lut_number:
        invoice_details_html += f"<br/>GST LUT ARN &nbsp;&nbsp;&nbsp;&nbsp;: <b>{invoice.lut_number}</b>"

    invoice_details_box = Table(
        [
            [Paragraph("<b>Billing Details:</b>", style_th)],
            [Paragraph(invoice_details_html, style_card_body)]
        ],
        colWidths=[printable_width * 0.485]
    )
    invoice_details_box.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.5, border_color),
        ('BACKGROUND', (0, 0), (0, 0), light_bg),
        ('TOPPADDING', (0, 0), (0, 0), 2.5),
        ('BOTTOMPADDING', (0, 0), (0, 0), 2.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 1), (0, 1), 4),
        ('BOTTOMPADDING', (0, 1), (0, 1), 6),
    ]))

    boxes_grid = Table(
        [
            [billed_to_box, "", invoice_details_box]
        ],
        colWidths=[printable_width * 0.485, printable_width * 0.03, printable_width * 0.485]
    )
    boxes_grid.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))
    story.append(boxes_grid)
    story.append(Spacer(1, 8))

    # =========================================================================
    # 4. LINE ITEMS TABLE
    # =========================================================================
    col_w = [
        printable_width * 0.58,  # Description & Service Scope
        printable_width * 0.12,  # Qty
        printable_width * 0.15,  # Rate (INR)
        printable_width * 0.15   # Amount (INR)
    ]

    table_data = [
        [
            Paragraph("<b>Description & Service Scope</b>", style_th),
            Paragraph("<b>Qty</b>", ParagraphStyle('THC', parent=style_th, alignment=1)),
            Paragraph("<b>Rate (INR)</b>", ParagraphStyle('THR', parent=style_th, alignment=2)),
            Paragraph("<b>Amount (INR)</b>", ParagraphStyle('THA', parent=style_th, alignment=2)),
        ]
    ]

    items = invoice.items or []
    for item in items:
        desc = item.description or 'Service'
        if item.sub_description:
            desc_html = f"<b>{desc}</b><br/><font color='{muted_slate.hexval()}'>{item.sub_description}</font>"
        else:
            desc_html = f"<b>{desc}</b>"

        table_data.append([
            Paragraph(desc_html, style_td),
            Paragraph(f"{float(item.quantity or 1):g}", ParagraphStyle('TDQty', parent=style_td, alignment=1)),
            Paragraph(f"{float(item.unit_price or 0.0):,.2f}", style_td_right),
            Paragraph(f"{float(item.amount or 0.0):,.2f}", style_td_right)
        ])

    items_table = Table(table_data, colWidths=col_w, repeatRows=1)
    t_styles = [
        ('BACKGROUND', (0, 0), (-1, 0), light_bg),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 3.5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 5),
        ('RIGHTPADDING', (0, 0), (-1, -1), 5),
        ('GRID', (0, 0), (-1, -1), 0.5, border_color),
    ]

    items_table.setStyle(TableStyle(t_styles))
    story.append(items_table)
    story.append(Spacer(1, 2))
    story.append(Paragraph("<font size=6.5 color='#64748b'>All prices exclusive of statutory GST / applicable taxes.</font>", style_td_sub))
    story.append(Spacer(1, 8))

    # =========================================================================
    # 5. BANK / UPI QR & FINANCIAL SUMMARY SECTION
    # =========================================================================
    left_w = printable_width * 0.58
    right_w = printable_width * 0.42

    left_block_elements = []

    bank_name = getattr(invoice, 'bank_name', None) or "HDFC Bank Ltd"
    bank_acc = getattr(invoice, 'bank_account_no', None) or getattr(invoice, 'bank_account', None) or "50200067891234"
    bank_ifsc = getattr(invoice, 'bank_ifsc', None) or "HDFC0001234"
    bank_type = getattr(invoice, 'bank_account_type', None) or getattr(invoice, 'bank_type', None) or "Current"
    upi_id = getattr(invoice, 'upi_id', None) or "joitex@hdfcbank"

    bank_p_content = (
        f"Bank &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;: <b>{bank_name}</b><br/>"
        f"A/C No. &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;: <b>{bank_acc}</b><br/>"
        f"IFSC &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;: <b>{bank_ifsc}</b><br/>"
        f"Account Type &nbsp;&nbsp;&nbsp;&nbsp;: {bank_type} Account<br/>"
        f"UPI VPA &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;: <b>{upi_id}</b>"
    )

    bank_box = Table(
        [
            [Paragraph("<b>Bank Transfer Particulars:</b>", style_box_header)],
            [Paragraph(bank_p_content, style_card_body)]
        ],
        colWidths=[left_w]
    )
    bank_box.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.5, border_color),
        ('BACKGROUND', (0, 0), (0, 0), light_bg),
        ('TOPPADDING', (0, 0), (0, 0), 2.5),
        ('BOTTOMPADDING', (0, 0), (0, 0), 2.5),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 1), (0, 1), 4),
        ('BOTTOMPADDING', (0, 1), (0, 1), 5),
    ]))
    left_block_elements.append(bank_box)

    # Statutory LUT Notice
    if invoice.is_export_under_lut:
        lut_text = (
            f"<b>Zero-Rated Supply (Export under LUT):</b><br/>"
            f"Supply meant for export under bond or Letter of Undertaking without payment "
            f"of Integrated Tax (IGST). GST LUT ARN: <b>{invoice.lut_number or 'N/A'}</b>"
        )
        lut_table = Table([[Paragraph(lut_text, style_seller_info)]], colWidths=[left_w])
        lut_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), highlight_bg),
            ('BOX', (0, 0), (-1, -1), 0.5, border_color),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ]))
        left_block_elements.append(Spacer(1, 4))
        left_block_elements.append(lut_table)

    # Right side: Summary calculations
    subtotal_val = float(invoice.subtotal or 0.0)
    disc_val = float(invoice.discount_amount or 0.0)
    taxable_val = subtotal_val - disc_val
    tax_val = float(invoice.tax_amount or 0.0)
    total_val = float(invoice.total or 0.0)
    tds_val = float(invoice.tds_amount or 0.0)
    net_val = float(invoice.net_receivable or (total_val - tds_val))
    paid_val = float(invoice.paid_amount or 0.0)
    bal_val = max(0.0, total_val - paid_val)

    gst_info = InvoiceService.determine_gst_breakdown(
        seller_gstin=invoice.seller_gstin,
        client_gstin=invoice.client_gstin,
        client_state_code=invoice.client_state_code,
        tax_rate=invoice.tax_rate,
        tax_amount=invoice.tax_amount,
        is_export_under_lut=invoice.is_export_under_lut
    )

    summary_rows = [
        [
            Paragraph("Subtotal", style_summary_lbl),
            Paragraph(f"{subtotal_val:,.2f}", style_summary_val)
        ]
    ]

    if disc_val > 0:
        summary_rows.append([
            Paragraph(f"Discount ({invoice.discount_rate}%):", style_summary_lbl),
            Paragraph(f"<font color='#dc2626'>- {disc_val:,.2f}</font>", style_summary_val)
        ])

    summary_rows.append([
        Paragraph("Taxable Value", style_summary_lbl),
        Paragraph(f"{taxable_val:,.2f}", style_summary_val)
    ])

    if invoice.is_export_under_lut or gst_info.get("is_export"):
        summary_rows.append([
            Paragraph("Export under LUT (0%)", style_summary_lbl),
            Paragraph("0.00", style_summary_val)
        ])
    elif gst_info.get("is_intra_state"):
        cgst_r = gst_info.get("cgst_rate", 9.0)
        sgst_r = gst_info.get("sgst_rate", 9.0)
        cgst_a = gst_info.get("cgst_amount", tax_val / 2.0)
        sgst_a = gst_info.get("sgst_amount", tax_val / 2.0)
        summary_rows.append([
            Paragraph(f"CGST ({cgst_r}%)", style_summary_lbl),
            Paragraph(f"{cgst_a:,.2f}", style_summary_val)
        ])
        summary_rows.append([
            Paragraph(f"SGST ({sgst_r}%)", style_summary_lbl),
            Paragraph(f"{sgst_a:,.2f}", style_summary_val)
        ])
    else:
        summary_rows.append([
            Paragraph(f"IGST ({invoice.tax_rate}%)", style_summary_lbl),
            Paragraph(f"{tax_val:,.2f}", style_summary_val)
        ])

    if tds_val > 0:
        tds_sec = invoice.tds_section or "Sec 194J"
        summary_rows.append([
            Paragraph(f"TDS ({tds_sec})", style_summary_lbl),
            Paragraph(f"<font color='#dc2626'>- {tds_val:,.2f}</font>", style_summary_val)
        ])

    summary_rows.append([
        Paragraph("<b>Total Value</b>", style_summary_lbl),
        Paragraph(f"<b>{total_val:,.2f}</b>", style_summary_val)
    ])

    summary_rows.append([
        Paragraph(f"<font color='{navy_color.hexval()}'><b>Balance Due</b></font>", ParagraphStyle('BalLbl', parent=style_summary_lbl, alignment=0)),
        Paragraph(f"<font color='{navy_color.hexval()}'><b>{bal_val:,.2f}</b></font>", ParagraphStyle('BalVal', parent=style_summary_val, alignment=2))
    ])

    summary_table = Table(
        summary_rows,
        colWidths=[right_w * 0.55, right_w * 0.45]
    )
    s_styles = [
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.5, border_color),
        ('TOPPADDING', (0, 0), (-1, -2), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -2), 2),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#eff6ff')),
        ('TOPPADDING', (0, -1), (-1, -1), 3.5),
        ('BOTTOMPADDING', (0, -1), (-1, -1), 3.5),
    ]
    summary_table.setStyle(TableStyle(s_styles))

    bottom_grid = Table(
        [
            [left_block_elements, summary_table]
        ],
        colWidths=[left_w, right_w]
    )
    bottom_grid.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
    ]))
    story.append(bottom_grid)
    story.append(Spacer(1, 8))

    # =========================================================================
    # 6. FULL-WIDTH AMOUNT IN WORDS BOX
    # =========================================================================
    words_text = InvoiceService.number_to_words(total_val, invoice.currency)
    words_banner = Table(
        [
            [Paragraph(f"<b>Amount in Words:</b> {words_text}", style_words)]
        ],
        colWidths=[printable_width]
    )
    words_banner.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.5, border_color),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
    ]))
    story.append(words_banner)
    story.append(Spacer(1, 8))

    # =========================================================================
    # 7. COMPUTER GENERATED INVOICE NOTICE (Signature Not Required)
    # =========================================================================
    notice_text = "<i>This is a computer-generated invoice and does not require a physical signature.</i>"
    style_cg_notice = ParagraphStyle(
        'ComputerGeneratedNotice',
        parent=style_seller_info,
        alignment=2,
        textColor=muted_slate,
        fontSize=8,
        leading=10
    )
    notice_table = Table([[Paragraph(notice_text, style_cg_notice)]], colWidths=[printable_width])
    notice_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
    ]))
    story.append(notice_table)
    story.append(Spacer(1, 6))

    # =========================================================================
    # 7. TERMS & DISCLAIMER
    # =========================================================================
    footer_text = (
        "Terms: Payments due according to stated payment schedule. Outstanding dues beyond due date accrue statutory interest. "
        "This is an authenticated computer-generated commercial document issued by Joitex Telecom Private Limited."
    )
    story.append(Paragraph(footer_text, style_footer))

    # =========================================================================
    # 8. BACKGROUND DECORATIONS (Top-Right Polygon, Watermark, Bottom Banner)
    # =========================================================================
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

        # 2. Authentic Logo Watermark in Center
        wm_enabled = getattr(invoice, 'watermark_enabled', True)
        if wm_enabled is not False and cfg.get('watermarkEnabled', True) and os.path.exists(watermark_path):
            canvas.saveState()
            wm_opacity = float(getattr(invoice, 'watermark_opacity', None) or cfg.get('watermarkOpacity') or 0.04)
            try:
                canvas.setFillAlpha(wm_opacity)
            except Exception:
                pass
            wm_dim = 160
            canvas.drawImage(
                watermark_path,
                W / 2 - wm_dim / 2,
                H / 2 - 20 - wm_dim / 2,
                width=wm_dim,
                height=wm_dim,
                mask='auto',
                preserveAspectRatio=True
            )
            canvas.restoreState()

        # 3. Bottom Angled Vector Banner
        p_bot_navy = canvas.beginPath()
        p_bot_navy.moveTo(0, 0)
        p_bot_navy.lineTo(340, 0)
        p_bot_navy.lineTo(315, 20)
        p_bot_navy.lineTo(0, 20)
        p_bot_navy.close()
        canvas.setFillColor(colors.HexColor('#1b2432'))
        canvas.drawPath(p_bot_navy, fill=1, stroke=0)

        p_bot_red = canvas.beginPath()
        p_bot_red.moveTo(335, 0)
        p_bot_red.lineTo(365, 0)
        p_bot_red.lineTo(340, 20)
        p_bot_red.lineTo(310, 20)
        p_bot_red.close()
        canvas.setFillColor(colors.HexColor('#fc012e'))
        canvas.drawPath(p_bot_red, fill=1, stroke=0)

        p_bot_ext = canvas.beginPath()
        p_bot_ext.moveTo(360, 0)
        p_bot_ext.lineTo(520, 0)
        p_bot_ext.lineTo(495, 20)
        p_bot_ext.lineTo(335, 20)
        p_bot_ext.close()
        canvas.setFillColor(colors.HexColor('#1b2432'))
        canvas.drawPath(p_bot_ext, fill=1, stroke=0)

        # Banner Manifesto Text
        footer_manifesto = getattr(invoice, 'footer_tagline', None) or 'PEOPLE   |   NETWORKS   |   POSSIBILITIES'
        canvas.setFillColor(colors.HexColor('#fc012e'))
        canvas.setFont('Helvetica-Bold', 6.5)
        canvas.drawString(36, 6, '|')
        canvas.setFillColor(colors.HexColor('#ffffff'))
        canvas.drawString(44, 6, footer_manifesto)

        canvas.restoreState()

    # Build the document with background decorations
    doc.build(story, onFirstPage=draw_background_decorations, onLaterPages=draw_background_decorations)
    pdf_bytes = buffer.getvalue()
    buffer.close()
    return pdf_bytes
