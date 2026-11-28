"""
Joitex Fiber IVM - Authoritative Polymorphic Invoice & Billing Engine
====================================================================
Commercial-grade, multi-currency invoicing service providing:
1. Authoritative server-side financial calculations (subtotal, discounts, GST/VAT, Section 194J TDS).
2. Intra-state vs Inter-state GST determination based on 2-digit state codes.
3. CBDT Circular 23/2017 Section 194J TDS Reconciler.
4. GST LUT Zero-Rated Export Compliance.
5. Sequential invoice numbering engine with collision prevention.
6. Number-to-Words converter for Indian and International numeric scales.
7. Legal e-signature audit trail certificate generator.
8. WhatsApp payment chaser message and deep link generator.

Strictly adheres to:
- Rule 1: Zero Emojis in code, logs, and internal templates (operational WhatsApp card formatting permitted).
- Rule 8: Uniform IST Timezone.
"""

import os
import re
import uuid
import time
import secrets
import logging
from datetime import datetime, date, timedelta
from urllib.parse import quote_plus

from app import db
from app.models_finance import Invoice, InvoiceItem, InvoicePayment
from app.utils_time import now_ist, today_ist, format_iso_ist

try:
    from app.services_letterhead import get_letterhead_config
except ImportError:
    from backend.app.services_letterhead import get_letterhead_config

logger = logging.getLogger(__name__)

# Document Type Prefix Mapping
DOCUMENT_PREFIX_MAP = {
    'invoice': 'INV',
    'proforma': 'PF',
    'estimate': 'EST',
    'quote': 'QT',
    'credit_note': 'CN',
    'receipt': 'RCPT'
}

# Document Type Labels
DOCUMENT_TITLE_MAP = {
    'invoice': 'TAX INVOICE',
    'proforma': 'PROFORMA INVOICE',
    'estimate': 'ESTIMATE',
    'quote': 'COMMERCIAL QUOTATION',
    'credit_note': 'CREDIT NOTE',
    'receipt': 'PAYMENT RECEIPT'
}

# Pre-saved ISP Service Line Items Presets
SAVED_SERVICE_PRESETS = [
    {
        'category': 'Broadband FTTH',
        'description': 'Joitex High-Speed FTTH 100 Mbps (Unlimited Symmetrical)',
        'sub_description': '100 Mbps Up/Down, Low-latency optical fiber link with 99.5% uptime SLA',
        'hsn_sac_code': '998422',
        'unit': 'Month',
        'quantity': 1,
        'unit_price': 799.00
    },
    {
        'category': 'Broadband FTTH',
        'description': 'Joitex Ultra FTTH 300 Mbps (Quarterly Enterprise Tier)',
        'sub_description': '300 Mbps Up/Down, Static routing priority, 24/7 dedicated NOC support',
        'hsn_sac_code': '998422',
        'unit': 'Quarter',
        'quantity': 1,
        'unit_price': 2397.00
    },
    {
        'category': 'Leased Line',
        'description': 'Enterprise Dedicated Internet Leased Line (1 Gbps CIR 1:1)',
        'sub_description': '1 Gbps Committed Information Rate, BGP Peering, Dual-path redundant ring, 99.9% SLA',
        'hsn_sac_code': '998422',
        'unit': 'Month',
        'quantity': 1,
        'unit_price': 35000.00
    },
    {
        'category': 'IP Allocation',
        'description': 'Static Public IPv4 Address Rental (/32 Subnet)',
        'sub_description': 'Authoritative static IP allocation, MikroTik CCR routed, valid for 12 months',
        'hsn_sac_code': '998422',
        'unit': 'Year',
        'quantity': 1,
        'unit_price': 2400.00
    },
    {
        'category': 'Hardware Asset',
        'description': 'Dual-Band Wi-Fi 6 Gigabit ONT Optical Router',
        'sub_description': 'GPON ONT with 4x GE Ports, 2.4/5GHz Wi-Fi 6, 2x FXS, High-gain external antennas',
        'hsn_sac_code': '851762',
        'unit': 'pcs',
        'quantity': 1,
        'unit_price': 2850.00
    },
    {
        'category': 'Hardware Asset',
        'description': '10G SFP+ Optical Transceiver Single-Mode 1310nm 10km',
        'sub_description': 'Carrier-grade LC duplex 10G optical interface for distribution switches',
        'hsn_sac_code': '851762',
        'unit': 'pcs',
        'quantity': 2,
        'unit_price': 1450.00
    },
    {
        'category': 'Engineering Services',
        'description': 'Fiber Optic Last-Mile Installation & Core Fusion Splicing',
        'sub_description': 'Drop cable pulling, OTDR optical loss calibration, junction box termination',
        'hsn_sac_code': '998713',
        'unit': 'Job',
        'quantity': 1,
        'unit_price': 1500.00
    },
    {
        'category': 'Engineering Services',
        'description': 'Annual Network Maintenance SLA Retainer (Level-2 NOC Support)',
        'sub_description': 'Preventive maintenance, 4-hour mean time to repair (MTTR) guarantee',
        'hsn_sac_code': '998713',
        'unit': 'Year',
        'quantity': 1,
        'unit_price': 12000.00
    }
]


class InvoiceService:
    """Authoritative financial calculations, tax processing, and document management."""

    @staticmethod
    def calculate_totals(items_data, tax_rate=0.0, discount_rate=0.0, tds_rate=0.0):
        """
        Authoritative Server Financial Engine.
        Order of operations:
        1. Subtotal = Sum of line amounts (qty * unit_price)
        2. Discount is computed on Subtotal
        3. Taxable Value = Subtotal - Discount
        4. Tax / GST is computed on Taxable Value
        5. Total = Taxable Value + Tax Amount
        6. Section 194J TDS (CBDT Circular 23/2017): Computed strictly on Taxable Value BEFORE GST
        7. Net Receivable = Total - TDS Amount
        """
        subtotal = 0.0
        processed_items = []

        if not items_data:
            items_data = []

        for item in items_data:
            try:
                qty = max(0.0, float(item.get('quantity', 1.0) or 0.0))
            except (ValueError, TypeError):
                qty = 1.0

            try:
                unit_price = max(0.0, float(item.get('unit_price', 0.0) or 0.0))
            except (ValueError, TypeError):
                unit_price = 0.0

            line_amount = round(qty * unit_price, 2)
            subtotal += line_amount

            processed_items.append({
                'description': str(item.get('description', '')).strip(),
                'sub_description': str(item.get('sub_description', '') or '').strip(),
                'hsn_sac_code': str(item.get('hsn_sac_code', '') or '').strip(),
                'unit': str(item.get('unit', 'Project') or 'Project').strip(),
                'quantity': qty,
                'unit_price': unit_price,
                'amount': line_amount
            })

        subtotal = round(subtotal, 2)

        # 1. Discount is computed on Subtotal
        try:
            discount_rate_clamped = max(0.0, min(100.0, float(discount_rate or 0.0)))
        except (ValueError, TypeError):
            discount_rate_clamped = 0.0
        discount_amount = round(subtotal * (discount_rate_clamped / 100.0), 2)

        # 2. Taxable Value
        taxable_amount = round(max(0.0, subtotal - discount_amount), 2)

        # 3. Tax / GST is computed on Taxable Value
        try:
            tax_rate_clamped = max(0.0, min(100.0, float(tax_rate or 0.0)))
        except (ValueError, TypeError):
            tax_rate_clamped = 0.0
        tax_amount = round(taxable_amount * (tax_rate_clamped / 100.0), 2)

        # 4. Total Invoice Value
        total = round(taxable_amount + tax_amount, 2)

        # 5. Section 194J TDS Reconciler (CBDT Circular 23/2017)
        # TDS must be calculated strictly on the taxable amount BEFORE GST/tax
        try:
            tds_rate_clamped = max(0.0, min(100.0, float(tds_rate or 0.0)))
        except (ValueError, TypeError):
            tds_rate_clamped = 0.0
        tds_amount = round(taxable_amount * (tds_rate_clamped / 100.0), 2)

        # 6. Net Cash Receivable
        net_receivable = round(total - tds_amount, 2)

        return subtotal, tax_amount, discount_amount, total, tds_amount, net_receivable, processed_items

    @staticmethod
    def determine_gst_breakdown(seller_gstin=None, client_gstin=None, client_state_code=None,
                                tax_rate=0.0, tax_amount=0.0, is_export_under_lut=False):
        """
        Determines Intra-State (CGST + SGST) vs Inter-State (IGST) breakdown
        based on 2-digit Indian State GST codes.
        If is_export_under_lut is True, taxes are Zero-Rated under LUT.
        """
        if is_export_under_lut:
            return {
                'is_intra_state': False,
                'is_export': True,
                'cgst_rate': 0.0,
                'cgst_amount': 0.0,
                'sgst_rate': 0.0,
                'sgst_amount': 0.0,
                'igst_rate': 0.0,
                'igst_amount': 0.0,
                'tax_label': 'Zero-Rated Export under LUT (0% IGST)'
            }

        # Extract seller state code (default 27 for Maharashtra)
        seller_state = '27'
        if seller_gstin and len(seller_gstin) >= 2 and seller_gstin[:2].isdigit():
            seller_state = seller_gstin[:2]

        # Extract client state code
        target_client_state = ''
        if client_state_code and str(client_state_code).strip():
            target_client_state = str(client_state_code).strip()[:2]
        elif client_gstin and len(client_gstin) >= 2 and client_gstin[:2].isdigit():
            target_client_state = client_gstin[:2]

        # If no client state supplied, assume intra-state by default
        is_intra = (not target_client_state) or (target_client_state == seller_state)

        if is_intra:
            half_rate = round(float(tax_rate or 0.0) / 2.0, 2)
            half_amount = round(float(tax_amount or 0.0) / 2.0, 2)
            other_half = round(float(tax_amount or 0.0) - half_amount, 2)
            return {
                'is_intra_state': True,
                'is_export': False,
                'cgst_rate': half_rate,
                'cgst_amount': half_amount,
                'sgst_rate': half_rate,
                'sgst_amount': other_half,
                'igst_rate': 0.0,
                'igst_amount': 0.0,
                'tax_label': f"Intra-State GST (CGST {half_rate}% + SGST {half_rate}%)"
            }
        else:
            return {
                'is_intra_state': False,
                'is_export': False,
                'cgst_rate': 0.0,
                'cgst_amount': 0.0,
                'sgst_rate': 0.0,
                'sgst_amount': 0.0,
                'igst_rate': round(float(tax_rate or 0.0), 2),
                'igst_amount': round(float(tax_amount or 0.0), 2),
                'tax_label': f"Inter-State IGST ({float(tax_rate or 0.0):.1f}%)"
            }

    @staticmethod
    def recalculate_invoice_status(invoice, today_date=None):
        """
        Authoritative Dynamic Status Recalculation Rules:
        - If 'draft' or 'void', status remains unchanged.
        - Sum total payments recorded.
        - If paid_amount >= total -> 'paid'
        - Elif paid_amount > 0 -> 'partially_paid'
        - Else: if due_date < today -> 'overdue', else -> 'issued'
        """
        if invoice.status in ['draft', 'void', 'signed']:
            # Allow signed documents to be paid
            if invoice.status != 'signed':
                return invoice.status

        if today_date is None:
            today_date = today_ist()

        if isinstance(today_date, datetime):
            today_date = today_date.date()

        total_paid = 0.0
        db_payments = InvoicePayment.query.filter_by(invoice_id=invoice.id).all()
        if db_payments:
            total_paid = sum(float(p.amount or 0.0) for p in db_payments)
        elif invoice.payments:
            total_paid = sum(float(p.amount or 0.0) for p in invoice.payments)
        else:
            total_paid = float(invoice.paid_amount or 0.0)

        invoice.paid_amount = round(float(total_paid), 2)
        inv_total = float(invoice.total or 0.0)

        if inv_total > 0 and invoice.paid_amount >= inv_total:
            invoice.status = 'paid'
        elif invoice.paid_amount > 0:
            invoice.status = 'partially_paid'
        else:
            if invoice.status == 'signed':
                pass  # maintain signed status until paid
            elif invoice.due_date and invoice.due_date < today_date:
                invoice.status = 'overdue'
            else:
                invoice.status = 'issued'

        return invoice.status

    @staticmethod
    def generate_next_invoice_number(user_id=None, document_type='invoice', year=None):
        """
        Sequential Numbering Engine with Collision Prevention.
        Format: {PREFIX}-{YEAR}-{INDEX:04d} (e.g. INV-2026-0001, PF-2026-0002).
        Inspects all existing numbers (including soft-deleted) across all users to guarantee
        zero database constraint collisions.
        """
        prefix = DOCUMENT_PREFIX_MAP.get(document_type, 'INV')
        if year is None:
            year = today_ist().year

        pattern = f"{prefix}-{year}-%"

        # Query all existing records matching prefix-year pattern across the entire company
        existing = Invoice.query.filter(Invoice.invoice_number.ilike(pattern)).all()
        max_index = 0

        num_regex = re.compile(rf"^{prefix}-{year}-(\d+)$", re.IGNORECASE)
        existing_numbers = set()
        for inv in existing:
            raw_num = (inv.invoice_number or '').strip()
            existing_numbers.add(raw_num.upper())
            match = num_regex.match(raw_num)
            if match:
                try:
                    idx = int(match.group(1))
                    if idx > max_index:
                        max_index = idx
                except ValueError:
                    continue

        next_index = max_index + 1
        while True:
            candidate = f"{prefix}-{year}-{next_index:04d}"
            if candidate.upper() not in existing_numbers:
                # Direct check against database to be 100% collision-free
                collision = Invoice.query.filter(Invoice.invoice_number.ilike(candidate)).first()
                if not collision:
                    return candidate
            next_index += 1

    @staticmethod
    def validate_invoice_number_collision(invoice_number, user_id=None, exclude_id=None):
        """Returns True if number collides with an existing document across the company."""
        if not invoice_number:
            return False
        q = Invoice.query.filter(
            Invoice.invoice_number.ilike(invoice_number.strip())
        )
        if exclude_id:
            q = q.filter(Invoice.id != str(exclude_id))
        return q.first() is not None

    @staticmethod
    def number_to_words(amount: float, currency: str = 'INR') -> str:
        """
        Dual-Scale Legal Amount in Words Converter.
        - INR: Indian scale (Crores, Lakhs, Thousands, Hundreds) with Rupees & Paise.
        - USD/EUR/GBP/etc: International scale (Billions, Millions, Thousands, Hundreds).
        Appends 'Only' at the end.
        """
        if not amount or amount <= 0:
            cur_unit = 'Rupees' if currency.upper() == 'INR' else 'Units'
            return f"{cur_unit} Zero Only"

        amount_val = round(float(amount), 2)
        integer_part = int(amount_val)
        decimal_part = int(round((amount_val - integer_part) * 100))

        units = ['', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten',
                 'Eleven', 'Twelve', 'Thirteen', 'Fourteen', 'Fifteen', 'Sixteen', 'Seventeen', 'Eighteen', 'Nineteen']
        tens = ['', '', 'Twenty', 'Thirty', 'Forty', 'Fifty', 'Sixty', 'Seventy', 'Eighty', 'Ninety']

        def two_digits(val):
            if val < 20:
                return units[val]
            t = tens[val // 10]
            u = units[val % 10]
            return f"{t}-{u}" if u else t

        def three_digits(val):
            h = val // 100
            rem = val % 100
            parts = []
            if h > 0:
                parts.append(f"{units[h]} Hundred")
            if rem > 0:
                parts.append(two_digits(rem))
            return ' '.join(parts)

        curr_upper = currency.upper()

        if curr_upper == 'INR':
            # Indian Scale: Crores (10^7), Lakhs (10^5), Thousands (10^3), Hundreds
            parts = []
            crores = integer_part // 10000000
            rem = integer_part % 10000000

            lakhs = rem // 100000
            rem = rem % 100000

            thousands = rem // 1000
            rem = rem % 1000

            hundreds = rem

            if crores > 0:
                parts.append(f"{two_digits(crores)} Crore")
            if lakhs > 0:
                parts.append(f"{two_digits(lakhs)} Lakh")
            if thousands > 0:
                parts.append(f"{two_digits(thousands)} Thousand")
            if hundreds > 0:
                parts.append(three_digits(hundreds))

            words = ' '.join(parts).strip() if parts else 'Zero'

            if decimal_part > 0:
                return f"Rupees {words} and {decimal_part}/100 Paise Only"
            else:
                return f"Rupees {words} Only"
        else:
            # International Scale: Billions, Millions, Thousands, Hundreds
            parts = []
            billions = integer_part // 1000000000
            rem = integer_part % 1000000000

            millions = rem // 1000000
            rem = rem % 1000000

            thousands = rem // 1000
            rem = rem % 1000

            hundreds = rem

            if billions > 0:
                parts.append(f"{three_digits(billions)} Billion")
            if millions > 0:
                parts.append(f"{three_digits(millions)} Million")
            if thousands > 0:
                parts.append(f"{three_digits(thousands)} Thousand")
            if hundreds > 0:
                parts.append(three_digits(hundreds))

            words = ' '.join(parts).strip() if parts else 'Zero'

            currency_names = {
                'USD': ('US Dollars', 'Cents'),
                'EUR': ('Euros', 'Cents'),
                'GBP': ('Pounds Sterling', 'Pence'),
                'AED': ('UAE Dirhams', 'Fils'),
                'CAD': ('Canadian Dollars', 'Cents'),
                'AUD': ('Australian Dollars', 'Cents')
            }
            major, minor = currency_names.get(curr_upper, (curr_upper, 'Cents'))

            if decimal_part > 0:
                return f"{major} {words} and {decimal_part}/100 {minor} Only"
            else:
                return f"{major} {words} Only"

    @staticmethod
    def generate_whatsapp_reminder(invoice, base_url="https://billing.joitex.com"):
        """
        WhatsApp & Multi-Channel Payment Chaser Generator.
        Classifies urgency into 3 stages based on due_date - today:
        - upcoming (Due in X days)
        - due_today (Due today)
        - overdue (Overdue by X days)
        Produces clean operational card format and encoded wa.me deep link.
        """
        today = today_ist()
        due = invoice.due_date if invoice.due_date else today

        diff_days = (due - today).days
        total_val = float(invoice.total or 0.0)
        paid_val = float(invoice.paid_amount or 0.0)
        balance_val = max(0.0, total_val - paid_val)

        if diff_days > 0:
            stage = 'upcoming'
            urgency_tag = f"*PAYMENT UPCOMING* (Due in {diff_days} days)"
            status_desc = f"is due on {due.strftime('%d-%b-%Y')}."
        elif diff_days == 0:
            stage = 'due_today'
            urgency_tag = "*PAYMENT DUE TODAY*"
            status_desc = "is scheduled for payment today."
        else:
            stage = 'overdue'
            urgency_tag = f"*OVERDUE BY {abs(diff_days)} DAYS*"
            status_desc = f"was due on {due.strftime('%d-%b-%Y')} and is currently overdue."

        portal_url = f"{base_url.rstrip('/')}/portal/{invoice.magic_token}"
        clean_phone = re.sub(r'[^\d]', '', str(invoice.client_phone or ''))
        if len(clean_phone) == 10:
            clean_phone = '91' + clean_phone

        doc_type_title = DOCUMENT_TITLE_MAP.get(invoice.document_type, 'INVOICE')

        message = (
            f"*Joitex Fiber IVM • Billing Update*\n"
            f"────────────────────────\n"
            f"*Status:* {urgency_tag}\n"
            f"*Document:* `{invoice.invoice_number}` ({doc_type_title})\n"
            f"*Client:* {invoice.client_name or 'Valued Subscriber'}\n"
            f"*Due Date:* {due.strftime('%d-%b-%Y')}\n"
            f"*Total:* {invoice.currency} {total_val:,.2f}\n"
            f"*Balance Due:* *{invoice.currency} {balance_val:,.2f}*\n"
            f"────────────────────────\n"
            f"Your document {status_desc} Please review and settle conveniently online via our secure zero-login client portal.\n"
            f"────────────────────────\n"
            f"*View & Pay Document Online:*\n"
            f"{portal_url}\n"
            f"────────────────────────\n"
            f"Joitex Fiber IVM • Operations Platform"
        )

        wa_url = f"https://wa.me/{clean_phone}?text={quote_plus(message)}" if clean_phone else ""

        return {
            'stage': stage,
            'days_diff': diff_days,
            'balance_due': balance_val,
            'clean_phone': clean_phone,
            'message': message,
            'portal_url': portal_url,
            'whatsapp_url': wa_url
        }

    @staticmethod
    def duplicate_invoice(invoice_id, user_id=None):
        """
        Duplicates an existing invoice into a new draft document
        with a fresh sequential invoice number, fresh magic_token,
        and today's issue date.
        """
        source = Invoice.query.filter_by(id=str(invoice_id), is_deleted=False).first()
        if not source:
            raise ValueError(f"Invoice {invoice_id} not found.")

        today = today_ist()
        due = today + timedelta(days=30)
        new_inv_num = InvoiceService.generate_next_invoice_number(
            user_id=user_id or source.user_id,
            document_type=source.document_type,
            year=today.year
        )

        new_invoice = Invoice(
            id=str(uuid.uuid4()),
            magic_token=secrets.token_hex(32),
            user_id=str(user_id or source.user_id) if (user_id or source.user_id) else None,
            client_id=source.client_id,
            project_id=source.project_id,
            document_type=source.document_type,
            invoice_number=new_inv_num,
            issue_date=today,
            due_date=due,
            status='draft',
            currency=source.currency,
            subtotal=source.subtotal,
            tax_rate=source.tax_rate,
            tax_amount=source.tax_amount,
            discount_rate=source.discount_rate,
            discount_amount=source.discount_amount,
            total=source.total,
            paid_amount=0.00,
            tds_rate=source.tds_rate,
            tds_amount=source.tds_amount,
            net_receivable=source.net_receivable,
            tds_section=source.tds_section,
            form_26as_status='pending',
            is_export_under_lut=source.is_export_under_lut,
            lut_number=source.lut_number,
            payment_terms=source.payment_terms,
            notes=source.notes,
            client_name=source.client_name,
            client_email=source.client_email,
            client_phone=source.client_phone,
            client_address=source.client_address,
            client_gstin=source.client_gstin,
            client_state_code=source.client_state_code,
            seller_name=source.seller_name,
            seller_address=source.seller_address,
            seller_gstin=source.seller_gstin,
            seller_pan=source.seller_pan,
            seller_cin=source.seller_cin,
            seller_phone=source.seller_phone,
            seller_email=source.seller_email,
            bank_name=source.bank_name,
            bank_account_no=source.bank_account_no,
            bank_ifsc=source.bank_ifsc,
            bank_swift=source.bank_swift,
            bank_account_type=source.bank_account_type,
            upi_id=source.upi_id,
            accent_color=source.accent_color,
            font_family=source.font_family,
            template_name=source.template_name
        )

        db.session.add(new_invoice)
        db.session.flush()

        # Clone items
        for item in source.items:
            new_item = InvoiceItem(
                id=str(uuid.uuid4()),
                invoice_id=new_invoice.id,
                description=item.description,
                sub_description=item.sub_description,
                hsn_sac_code=item.hsn_sac_code,
                quantity=item.quantity,
                unit=item.unit,
                unit_price=item.unit_price,
                amount=item.amount
            )
            db.session.add(new_item)

        db.session.commit()
        return new_invoice

    @staticmethod
    def capture_e_signature(magic_token, signature_data, signer_name, signer_email, client_ip):
        """
        Executes zero-login client legal e-signature submission.
        Generates immutable Legal Audit Certificate ID: CERT-IVM-{UUID[:8]}-{TIMESTAMP}.
        """
        invoice = Invoice.query.filter_by(magic_token=magic_token, is_deleted=False).first()
        if not invoice:
            raise ValueError("Invalid or expired document link.")

        cert_id = f"CERT-IVM-{str(uuid.uuid4())[:8].upper()}-{int(time.time())}"
        now_utc = datetime.utcnow()

        invoice.signature_data = signature_data
        invoice.signature_signer_name = str(signer_name).strip() if signer_name else 'Authorized Client Signatory'
        invoice.signature_signer_email = str(signer_email).strip() if signer_email else None
        invoice.signature_ip = str(client_ip or '').strip()
        invoice.signature_certificate_id = cert_id
        invoice.signed_at = now_utc

        if invoice.status in ['draft', 'issued']:
            invoice.status = 'signed'

        db.session.commit()

        return {
            'success': True,
            'certificate_id': cert_id,
            'signer_name': invoice.signature_signer_name,
            'signed_at': format_iso_ist(now_utc),
            'status': invoice.status
        }

    @staticmethod
    def record_payment(invoice_id, amount, payment_date, payment_method='Bank Transfer',
                       reference_number=None, notes=None, user_id=None):
        """Records client payment, recalculates balance and transitions status."""
        invoice = Invoice.query.filter_by(id=str(invoice_id), is_deleted=False).first()
        if not invoice:
            raise ValueError(f"Invoice {invoice_id} not found.")

        amt = float(amount or 0.0)
        if amt <= 0:
            raise ValueError("Payment amount must be greater than zero.")

        if isinstance(payment_date, str):
            try:
                payment_date = datetime.strptime(payment_date, '%Y-%m-%d').date()
            except ValueError:
                payment_date = today_ist()

        payment = InvoicePayment(
            id=str(uuid.uuid4()),
            user_id=str(user_id) if user_id else invoice.user_id,
            invoice=invoice,
            invoice_id=invoice.id,
            client_id=invoice.client_id,
            amount=amt,
            payment_date=payment_date,
            payment_method=payment_method or 'Bank Transfer',
            reference_number=str(reference_number).strip() if reference_number else None,
            notes=str(notes).strip() if notes else None
        )
        db.session.add(payment)
        db.session.flush()

        InvoiceService.recalculate_invoice_status(invoice, today_date=today_ist())
        db.session.commit()

        return payment, invoice
