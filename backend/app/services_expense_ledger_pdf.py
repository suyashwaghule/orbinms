"""
Joitex Fiber IVM - Official Operational Expenses Ledger Vector PDF Engine
==========================================================================
Generates executive-grade A4 corporate expense ledger documents with
Joitex corporate letterhead, statutory numbers, financial summaries,
and itemized expense transactions matching official branding standards.

Adheres strictly to:
- Rule 1: Zero Emojis Policy
- Rule 8: Uniform IST Timezone
"""

import os
import io
import logging
from datetime import datetime
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, KeepTogether
)
from reportlab.pdfgen import canvas

from app.utils_time import now_ist
from app.services_letterhead import get_letterhead_config

logger = logging.getLogger('joitex.expense_ledger_pdf')


class NumberedCanvas(canvas.Canvas):
    """Custom canvas that performs two passes to compute accurate total page counts."""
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
            self.draw_page_number(num_pages)
            super().showPage()
        super().save()

    def draw_page_number(self, page_count):
        self.saveState()
        self.setFont("Helvetica", 7.5)
        self.setFillColor(colors.HexColor('#64748b'))
        page_str = f"Page {self._pageNumber} of {page_count}"
        self.drawRightString(A4[0] - 36, 26, page_str)
        self.restoreState()


def format_category_name(cat: str) -> str:
    """Format machine category name into clean readable label."""
    if not cat:
        return 'General'
    mapping = {
        'salary': 'Salary & Payroll',
        'office_rent': 'Office Rent',
        'mobile_recharge': 'Mobile Recharge',
        'sim_recharge': 'Mobile Recharge',
        'electricity_bill': 'Electricity Bill',
        'electricity_utility': 'Electricity Bill',
        'vehicle_fuel': 'Vehicle Fuel',
        'fuel_travel': 'Vehicle Fuel',
        'office_tea': 'Office Tea',
        'tea_pantry': 'Office Tea',
        'fiber_rent': 'Fiber Rent',
        'bandwidth': 'Bandwidth',
        'internet_bandwidth': 'Bandwidth',
        'ott_iptv': 'OTT/IPTV',
        'advertisement': 'Advertisement',
        'marketing': 'Advertisement',
        'maintenance': 'Repairs & Maintenance',
        'materials': 'Purchased Materials',
        'general': 'General',
        'other': 'General'
    }
    return mapping.get(cat.lower(), cat.replace('_', ' ').title())


def generate_expense_ledger_pdf(
    expenses,
    period_label="All Time",
    filter_category=None,
    filter_status=None,
    user_name="Finance Officer"
):
    """
    Generate an official high-fidelity vector PDF for an expense ledger on Joitex corporate letterhead.
    """
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=34,
        rightMargin=34,
        topMargin=36,
        bottomMargin=44
    )

    W, H = A4
    cfg = get_letterhead_config()

    styles = getSampleStyleSheet()

    # Define custom typography styles
    style_company_title = ParagraphStyle(
        'CompanyTitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=13,
        leading=16,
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
    style_doc_title = ParagraphStyle(
        'DocTitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=11.5,
        leading=14,
        textColor=colors.HexColor('#fc012e')
    )
    style_period_meta = ParagraphStyle(
        'PeriodMeta',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=8,
        leading=10,
        textColor=colors.HexColor('#1e293b'),
        alignment=2 # Right
    )
    style_period_sub = ParagraphStyle(
        'PeriodSub',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7.2,
        leading=9.5,
        textColor=colors.HexColor('#64748b'),
        alignment=2 # Right
    )
    style_th = ParagraphStyle(
        'TableHead',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=7,
        leading=8.5,
        textColor=colors.HexColor('#ffffff')
    )
    style_td = ParagraphStyle(
        'TableData',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=6.8,
        leading=8.5,
        textColor=colors.HexColor('#1e293b')
    )
    style_td_bold = ParagraphStyle(
        'TableDataBold',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=6.8,
        leading=8.5,
        textColor=colors.HexColor('#0f172a')
    )
    style_td_num = ParagraphStyle(
        'TableDataNum',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=6.8,
        leading=8.5,
        textColor=colors.HexColor('#0f172a'),
        alignment=2
    )
    style_td_sub = ParagraphStyle(
        'TableDataSub',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=6.2,
        leading=7.5,
        textColor=colors.HexColor('#64748b')
    )
    style_summary_lbl = ParagraphStyle(
        'SummaryLabel',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7.2,
        leading=9,
        textColor=colors.HexColor('#64748b')
    )
    style_summary_val = ParagraphStyle(
        'SummaryValue',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=10,
        leading=12,
        textColor=colors.HexColor('#0f172a')
    )
    style_footer_statement = ParagraphStyle(
        'FooterStatement',
        parent=styles['Normal'],
        fontName='Helvetica-Oblique',
        fontSize=6.8,
        leading=8.5,
        textColor=colors.HexColor('#64748b'),
        alignment=1
    )

    story = []

    # =========================================================================
    # 1. CORPORATE LETTERHEAD HEADER
    # =========================================================================
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
    icon_path = os.path.join(base_dir, 'assets', 'images', 'joitex-icon.png')
    logo_img = None
    if os.path.exists(icon_path):
        try:
            logo_img = Image(icon_path, width=44, height=44)
        except Exception:
            logo_img = None

    company_name = cfg.get('name', 'JOITEX TELECOM PRIVATE LIMITED')
    cin = cfg.get('cin', 'U64200PN2021PTC199845')
    gstin = cfg.get('gstin', '27AABCJ9821L1ZM')
    pan = cfg.get('pan', 'AABCJ9821L')
    address = cfg.get('address', 'Office No 11, Upper Ground Floor, Ganesh Vishwa Society, Katraj - Kondhwa Rd, Gokul Nagar, Kondhwa Budruk, Pune, Maharashtra 411048')
    phone = cfg.get('phone', '+91 97300 02199')
    email = cfg.get('email', 'info@joitex.com')
    web = cfg.get('web', 'www.joitex.com')

    header_left = [
        Paragraph(company_name, style_company_title),
        Spacer(1, 2),
        Paragraph(f"CIN: <b>{cin}</b> | GSTIN: <b>{gstin}</b> | PAN: <b>{pan}</b>", style_company_creds),
        Paragraph(f"Reg. Office: {address}", style_company_creds),
        Paragraph(f"Phone: {phone} | Email: {email} | Web: {web}", style_company_creds),
    ]

    header_cols = [52, W - 68 - 52] if logo_img else [W - 68]
    header_data = [[logo_img or "", header_left]] if logo_img else [[header_left]]

    header_table = Table(header_data, colWidths=header_cols)
    header_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
    ]))
    story.append(header_table)
    story.append(Spacer(1, 4))

    # Dual Crimson & Slate Horizontal Line
    line_data = [["", ""]]
    line_table = Table(line_data, colWidths=[120, W - 68 - 120], rowHeights=[2])
    line_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (0, 0), colors.HexColor('#fc012e')),
        ('BACKGROUND', (1, 0), (1, 0), colors.HexColor('#cbd5e1')),
        ('TOPPADDING', (0, 0), (-1, -1), 0),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
    ]))
    story.append(line_table)
    story.append(Spacer(1, 6))

    # =========================================================================
    # 2. DOCUMENT TITLE & PERIOD BAR
    # =========================================================================
    title_left = [
        Paragraph("OPERATIONAL EXPENSES LEDGER", style_doc_title),
        Paragraph(f"Filter: Category: <b>{format_category_name(filter_category) if filter_category and filter_category != 'all' else 'All Categories'}</b> | Status: <b>{filter_status or 'All Statuses'}</b>", style_period_sub)
    ]
    title_right = [
        Paragraph(f"Period: {period_label}", style_period_meta),
        Paragraph(f"Generated: {now_ist().strftime('%d-%b-%Y %I:%M %p IST')} | By: {user_name}", style_period_sub)
    ]

    title_table = Table([[title_left, title_right]], colWidths=[(W - 68) * 0.58, (W - 68) * 0.42])
    title_table.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 0),
        ('RIGHTPADDING', (0, 0), (-1, -1), 0),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]))
    story.append(title_table)
    story.append(Spacer(1, 4))

    # =========================================================================
    # 3. FINANCIAL SUMMARY METRIC CARDS
    # =========================================================================
    total_spend = sum(e.get('amount', 0.0) for e in expenses)
    paid_total = sum(e.get('paid_amount', 0.0) if (e.get('paid_amount') and e.get('paid_amount') > 0) else (e.get('amount', 0.0) if e.get('payment_status') == 'PAID' else 0.0) for e in expenses)
    pending_total = max(0.0, total_spend - paid_total)
    total_count = len(expenses)

    # Category breakdown mapping
    cat_summary = {}
    for e in expenses:
        c = e.get('category', 'other')
        cat_summary[c] = cat_summary.get(c, 0.0) + (e.get('amount') or 0.0)

    col_w = (W - 68) / 4.0
    summary_cells = [
        [
            Paragraph("TOTAL EXPENSE SPEND", style_summary_lbl),
            Paragraph(f"INR {total_spend:,.2f}", style_summary_val)
        ],
        [
            Paragraph("TOTAL VOUCHERS", style_summary_lbl),
            Paragraph(f"{total_count} Recorded", style_summary_val)
        ],
        [
            Paragraph("TOTAL DISBURSED (PAID)", style_summary_lbl),
            Paragraph(f"INR {paid_total:,.2f}", style_summary_val)
        ],
        [
            Paragraph("PENDING OUTSTANDING", style_summary_lbl),
            Paragraph(f"INR {pending_total:,.2f}", style_summary_val)
        ],
    ]

    summary_table = Table([summary_cells], colWidths=[col_w] * 4)
    summary_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#f8fafc')),
        ('BOX', (0, 0), (-1, -1), 0.6, colors.HexColor('#cbd5e1')),
        ('INNERGRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#e2e8f0')),
        ('TOPPADDING', (0, 0), (-1, -1), 5),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
    ]))
    story.append(summary_table)
    story.append(Spacer(1, 6))

    # =========================================================================
    # 4. ITEMIZED TRANSACTIONS LEDGER TABLE
    # =========================================================================
    col_widths = [
        22,                # 0: Sr #
        46,                # 1: Date
        62,                # 2: Voucher #
        70,                # 3: Category
        152,               # 4: Description & Payee
        54,                # 5: Mode
        60,                # 6: Ref / UTR
        61                 # 7: Amount (INR)
    ]

    table_data = [[
        Paragraph("#", style_th),
        Paragraph("DATE", style_th),
        Paragraph("VOUCHER #", style_th),
        Paragraph("CATEGORY", style_th),
        Paragraph("PARTICULARS / BENEFICIARY", style_th),
        Paragraph("MODE", style_th),
        Paragraph("REF / UTR", style_th),
        Paragraph("AMOUNT (INR)", style_th)
    ]]

    for idx, e in enumerate(expenses, 1):
        date_str = str(e.get('expense_date') or e.get('created_at') or '')[:10]
        v_no = e.get('voucher_no') or '-'
        cat_lbl = format_category_name(e.get('category'))
        title_val = e.get('title') or '-'
        payee_val = e.get('paid_to') or e.get('employee_name') or ''
        particulars_cell = [
            Paragraph(f"<b>{title_val}</b>", style_td_bold),
            Paragraph(f"Payee: {payee_val}", style_td_sub) if payee_val else Paragraph("", style_td_sub)
        ]
        subs = e.get('sub_entries') or []
        if subs:
            particulars_cell.append(Paragraph(f"Sub-Entries: {len(subs)} micro-logs", style_td_sub))
        mode_val = (e.get('payment_mode') or 'BANK_TRANSFER').replace('_', ' ')
        ref_val = e.get('reference_no') or '-'
        amt_val = float(e.get('amount') or 0.0)

        table_data.append([
            Paragraph(str(idx), style_td),
            Paragraph(date_str, style_td),
            Paragraph(f"<b>{v_no}</b>", style_td_bold),
            Paragraph(cat_lbl, style_td),
            particulars_cell,
            Paragraph(mode_val, style_td),
            Paragraph(f"<code>{ref_val}</code>", style_td),
            Paragraph(f"{amt_val:,.2f}", style_td_num)
        ])

    # Total row at bottom of table
    table_data.append([
        Paragraph("", style_th),
        Paragraph("", style_th),
        Paragraph("", style_th),
        Paragraph("", style_th),
        Paragraph("<b>GRAND TOTAL EXPENDITURE</b>", style_th),
        Paragraph("", style_th),
        Paragraph(f"{total_count} Items", style_th),
        Paragraph(f"INR {total_spend:,.2f}", style_th)
    ])

    ledger_table = Table(table_data, colWidths=col_widths, repeatRows=1)
    t_style = [
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1e293b')), # Navy header
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ('GRID', (0, 0), (-1, -1), 0.35, colors.HexColor('#cbd5e1')),
        ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#0f172a')), # Navy grand total footer
    ]

    # Alternate row shading
    for r in range(1, len(table_data) - 1):
        if r % 2 == 0:
            t_style.append(('BACKGROUND', (0, r), (-1, r), colors.HexColor('#f8fafc')))

    ledger_table.setStyle(TableStyle(t_style))
    story.append(ledger_table)
    story.append(Spacer(1, 8))

    # =========================================================================
    # 5. CATEGORY BREAKDOWN TABLE (COMPACT)
    # =========================================================================
    if cat_summary:
        cat_rows = [[
            Paragraph("CATEGORY BREAKDOWN", style_th),
            Paragraph("TOTAL INR", style_th),
            Paragraph("% SHARE", style_th)
        ]]
        for cat_key, cat_amt in sorted(cat_summary.items(), key=lambda x: x[1], reverse=True):
            pct = (cat_amt / total_spend * 100) if total_spend > 0 else 0
            cat_rows.append([
                Paragraph(format_category_name(cat_key), style_td),
                Paragraph(f"INR {cat_amt:,.2f}", style_td_num),
                Paragraph(f"{pct:.1f}%", style_td_num)
            ])
        cat_table = Table(cat_rows, colWidths=[150, 100, 60])
        cat_table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#475569')),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('GRID', (0, 0), (-1, -1), 0.3, colors.HexColor('#cbd5e1')),
            ('TOPPADDING', (0, 0), (-1, -1), 2.5),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2.5),
            ('LEFTPADDING', (0, 0), (-1, -1), 5),
            ('RIGHTPADDING', (0, 0), (-1, -1), 5),
        ]))
        story.append(KeepTogether([
            Paragraph("<b>Category-Wise Expenditure Summary:</b>", style_td_bold),
            Spacer(1, 2),
            cat_table
        ]))
        story.append(Spacer(1, 8))

    # =========================================================================
    # 6. AUTHENTICATION & LEGAL NOTICE
    # =========================================================================
    disclaimer_text = (
        "This is an authenticated computer-generated official expense ledger document issued by Joitex Telecom Private Limited. "
        "It constitutes an immutable audit trail and does not require a physical signature."
    )
    story.append(KeepTogether([
        Spacer(1, 4),
        Paragraph(disclaimer_text, style_footer_statement)
    ]))

    # =========================================================================
    # 7. BACKGROUND DECORATIONS (Top Geometry, Watermark, Bottom Banner)
    # =========================================================================
    def draw_decorations(canvas_obj, d):
        canvas_obj.saveState()

        # 1. Top-Right Angular Geometric Polygons
        p_navy = canvas_obj.beginPath()
        p_navy.moveTo(W - 65, H)
        p_navy.lineTo(W, H)
        p_navy.lineTo(W, H - 65)
        p_navy.close()
        canvas_obj.setFillColor(colors.HexColor('#1b2432'))
        canvas_obj.drawPath(p_navy, fill=1, stroke=0)

        p_red = canvas_obj.beginPath()
        p_red.moveTo(W - 105, H)
        p_red.lineTo(W - 65, H)
        p_red.lineTo(W, H - 65)
        p_red.lineTo(W, H - 90)
        p_red.lineTo(W - 25, H - 90)
        p_red.lineTo(W - 120, H)
        p_red.close()
        canvas_obj.setFillColor(colors.HexColor('#fc012e'))
        canvas_obj.drawPath(p_red, fill=1, stroke=0)

        # 2. Watermark in Center
        if cfg.get('watermarkEnabled', True) and os.path.exists(icon_path):
            canvas_obj.saveState()
            try:
                canvas_obj.setFillAlpha(0.04)
            except Exception:
                pass
            wm_dim = 180
            canvas_obj.drawImage(
                icon_path,
                (W - wm_dim) / 2,
                (H - wm_dim) / 2,
                width=wm_dim,
                height=wm_dim,
                mask='auto',
                preserveAspectRatio=True
            )
            canvas_obj.restoreState()

        # 3. Bottom Vector Banner
        p_bot_navy = canvas_obj.beginPath()
        p_bot_navy.moveTo(0, 0)
        p_bot_navy.lineTo(260, 0)
        p_bot_navy.lineTo(240, 16)
        p_bot_navy.lineTo(0, 16)
        p_bot_navy.close()
        canvas_obj.setFillColor(colors.HexColor('#1b2432'))
        canvas_obj.drawPath(p_bot_navy, fill=1, stroke=0)

        p_bot_red = canvas_obj.beginPath()
        p_bot_red.moveTo(255, 0)
        p_bot_red.lineTo(285, 0)
        p_bot_red.lineTo(265, 16)
        p_bot_red.lineTo(235, 16)
        p_bot_red.close()
        canvas_obj.setFillColor(colors.HexColor('#fc012e'))
        canvas_obj.drawPath(p_bot_red, fill=1, stroke=0)

        canvas_obj.setFillColor(colors.HexColor('#fc012e'))
        canvas_obj.setFont('Helvetica-Bold', 6)
        canvas_obj.drawString(34, 5, '|')
        canvas_obj.setFillColor(colors.HexColor('#ffffff'))
        canvas_obj.drawString(40, 5, 'PEOPLE   |   NETWORKS   |   OPPORTUNITIES')

        canvas_obj.restoreState()

    doc.build(story, canvasmaker=NumberedCanvas, onFirstPage=draw_decorations, onLaterPages=draw_decorations)
    pdf_bytes = buffer.getvalue()
    buffer.close()
    return pdf_bytes

