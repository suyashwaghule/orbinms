
_invoice_schema_ensured = False

def ensure_invoice_schema():
    """Defensive schema check ensuring invoice tables and columns exist once per worker process."""
    global _invoice_schema_ensured
    if _invoice_schema_ensured:
        return
    try:
        from sqlalchemy import text
        from app import db

        is_postgres = db.engine.dialect.name == 'postgresql'
        columns_to_ensure = [
            ('signature_data', 'TEXT'),
            ('signature_signer_name', 'VARCHAR(100)'),
            ('signature_signer_company', 'VARCHAR(150)'),
            ('signature_signer_title', 'VARCHAR(100)'),
            ('signature_signer_email', 'VARCHAR(100)'),
            ('signature_ip', 'VARCHAR(50)'),
            ('signature_certificate_id', 'VARCHAR(100)'),
            ('signed_at', 'TIMESTAMP' if is_postgres else 'DATETIME'),
            ('accent_color', "VARCHAR(20) DEFAULT '#4f46e5'"),
            ('font_family', "VARCHAR(50) DEFAULT 'Plus Jakarta Sans'"),
            ('template_name', "VARCHAR(50) DEFAULT 'Modern Studio'"),
            ('upi_id', 'VARCHAR(100)'),
            ('company_preset_id', 'VARCHAR(50)'),
            ('seller_brand_name', 'VARCHAR(150)'),
            ('seller_tagline', 'VARCHAR(255)'),
            ('seller_logo_url', 'VARCHAR(500)'),
            ('seller_watermark_url', 'VARCHAR(500)'),
            ('watermark_enabled', 'BOOLEAN DEFAULT TRUE' if is_postgres else 'BOOLEAN DEFAULT 1'),
            ('watermark_opacity', 'FLOAT DEFAULT 0.04')
        ]
        with db.engine.connect() as conn:
            for col_name, col_def in columns_to_ensure:
                try:
                    if is_postgres:
                        conn.execute(text(f'ALTER TABLE "invoices" ADD COLUMN IF NOT EXISTS "{col_name}" {col_def};'))
                    else:
                        conn.execute(text(f'ALTER TABLE invoices ADD COLUMN {col_name} {col_def};'))
                    conn.commit()
                except Exception:
                    try:
                        conn.rollback()
                    except Exception:
                        pass

            if is_postgres:
                legacy_not_null_cols = ['vendor_id', 'base_amount', 'net_payable', 'invoice_date', 'due_date', 'po_id', 'grn_id']
                for col in legacy_not_null_cols:
                    try:
                        conn.execute(text(f'ALTER TABLE "invoices" ALTER COLUMN "{col}" DROP NOT NULL;'))
                        conn.commit()
                    except Exception:
                        try:
                            conn.rollback()
                        except Exception:
                            pass
                try:
                    conn.execute(text("""
                        DO $$
                        DECLARE
                            r RECORD;
                        BEGIN
                            FOR r IN (
                                SELECT column_name 
                                FROM information_schema.columns 
                                WHERE table_schema = 'public' 
                                  AND table_name = 'invoices' 
                                  AND is_nullable = 'NO'
                                  AND column_name NOT IN ('id', 'magic_token', 'document_type', 'invoice_number', 'issue_date', 'due_date', 'status', 'currency', 'subtotal', 'tax_rate', 'tax_amount', 'discount_rate', 'discount_amount', 'total', 'paid_amount', 'tds_rate', 'tds_amount', 'net_receivable', 'is_deleted')
                            ) LOOP
                                EXECUTE 'ALTER TABLE "invoices" ALTER COLUMN "' || r.column_name || '" DROP NOT NULL;';
                            END LOOP;
                        END $$;
                    """))
                    conn.commit()
                except Exception:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
        _invoice_schema_ensured = True
    except Exception:
        try:
            from app import db
            db.session.rollback()
        except Exception:
            pass

"""
Joitex Fiber IVM - Polymorphic Invoice & Billing Studio Routes
=============================================================
Endpoints providing:
- CRUD for polymorphic documents (INV, PF, EST, QT, CN, RCPT)
- Authoritative server-side financial calculation and validation
- Dynamic payment recording and status progression
- Sequential numbering engine with collision prevention
- ReportLab vector PDF streaming
- WhatsApp payment chaser message and audit tracking
- Zero-login client magic portal endpoints and e-signature audit trails

Strictly adheres to:
- Rule 1: Zero Emojis Policy
- Rule 8: Uniform IST Timezone
- Rule 13: Universal Edit & Delete Operations
"""

import os
import re
import json
import uuid
import secrets
import logging
from datetime import datetime, date, timedelta

from flask import request, jsonify, Response, current_app
from flask_jwt_extended import jwt_required, get_jwt_identity, verify_jwt_in_request

from app import db
from app.models import User
from app.models_finance import (
    Invoice, InvoiceItem, InvoicePayment, CompanyCustomer, Operator, Vendor
)
from app.models_inventory import AuditLog
from app.services_invoice import (
    InvoiceService, DOCUMENT_PREFIX_MAP, DOCUMENT_TITLE_MAP, SAVED_SERVICE_PRESETS
)
from app.services_invoice_pdf import generate_invoice_pdf
from app.utils_time import now_ist, today_ist, format_iso_ist

try:
    from app.services_letterhead import (
        get_letterhead_config, get_all_branding_presets, get_branding_preset_by_id,
        save_branding_preset, delete_branding_preset, DEFAULT_BRANDING_PRESET
    )
except ImportError:
    from backend.app.services_letterhead import (
        get_letterhead_config, get_all_branding_presets, get_branding_preset_by_id,
        save_branding_preset, delete_branding_preset, DEFAULT_BRANDING_PRESET
    )

logger = logging.getLogger(__name__)


def _log_invoice_audit(user_id, user_name, action, invoice_id, old_val=None, new_val=None):
    """Utility to record an audit log for invoice operations."""
    try:
        audit = AuditLog(
            user_id=int(user_id) if (user_id and str(user_id).isdigit()) else None,
            user_name=str(user_name or 'Finance Officer'),
            action=str(action),
            module='FINANCE_BILLING',
            record_id=str(invoice_id),
            old_value=json.dumps(old_val) if isinstance(old_val, (dict, list)) else (str(old_val) if old_val else None),
            new_value=json.dumps(new_val) if isinstance(new_val, (dict, list)) else (str(new_val) if new_val else None),
            ip_address=request.remote_addr if request else None,
            timestamp=datetime.utcnow()
        )
        db.session.add(audit)
    except Exception as e:
        logger.warning(f"Could not record audit log: {e}")


def _resolve_user_context():
    """Extract authenticated user details from JWT (header or query token)."""
    try:
        verify_jwt_in_request(optional=True)
        identity = get_jwt_identity()
        if not identity and request:
            query_token = request.args.get('token')
            if query_token:
                from flask_jwt_extended import decode_token
                try:
                    decoded = decode_token(query_token)
                    identity = decoded.get('sub')
                except Exception:
                    pass
        if identity:
            uid = int(identity) if str(identity).isdigit() else identity
            user = db.session.get(User, uid) if isinstance(uid, int) else User.query.filter_by(id=uid).first()
            if user:
                return str(user.id), user.name or user.email
            return str(identity), str(identity)
    except Exception:
        pass
    return None, 'Finance Officer'


def register_invoice_routes(bp):
    """Registers invoice and billing studio routes to the given blueprint."""

    @bp.route('/invoices', methods=['GET'])
    @jwt_required(optional=True)
    def list_invoices():
        """Retrieve paginated document ledger with dynamic financial summaries."""
        try:
            ensure_invoice_schema()
            document_type = request.args.get('document_type', 'all').strip().lower()
            status = request.args.get('status', 'all').strip().lower()
            client_id = request.args.get('client_id')
            project_id = request.args.get('project_id')
            search = request.args.get('search', '').strip()
            page = max(1, int(request.args.get('page', 1)))
            per_page = min(100, max(1, int(request.args.get('per_page', 20))))

            query = Invoice.query.filter(Invoice.is_deleted == False)

            if document_type and document_type != 'all':
                query = query.filter(Invoice.document_type == document_type)

            if status and status != 'all':
                query = query.filter(Invoice.status == status)

            if client_id:
                query = query.filter(Invoice.client_id == str(client_id))

            if project_id:
                query = query.filter(Invoice.project_id == str(project_id))

            if search:
                term = f"%{search}%"
                query = query.filter(
                    (Invoice.invoice_number.ilike(term)) |
                    (Invoice.client_name.ilike(term)) |
                    (Invoice.client_gstin.ilike(term)) |
                    (Invoice.client_phone.ilike(term)) |
                    (Invoice.notes.ilike(term))
                )

            # Auto-recalculate overdue status for active records
            today = today_ist()
            all_active = Invoice.query.filter(
                Invoice.is_deleted == False,
                Invoice.status.in_(['issued', 'partially_paid']),
                Invoice.due_date < today
            ).all()
            for inv in all_active:
                InvoiceService.recalculate_invoice_status(inv, today_date=today)
            if all_active:
                db.session.commit()

            total_count = query.count()
            invoices = query.order_by(Invoice.created_at.desc()).offset((page - 1) * per_page).limit(per_page).all()

            # Global Ledger Summary KPI Metrics
            all_invoices = Invoice.query.filter(Invoice.is_deleted == False).all()
            total_billed = sum(float(inv.total or 0.0) for inv in all_invoices if inv.status != 'void')
            total_collected = sum(float(inv.paid_amount or 0.0) for inv in all_invoices if inv.status != 'void')
            total_outstanding = max(0.0, total_billed - total_collected)
            total_overdue = sum(
                max(0.0, float(inv.total or 0.0) - float(inv.paid_amount or 0.0))
                for inv in all_invoices if inv.status == 'overdue'
            )

            return jsonify({
                'success': True,
                'invoices': [inv.to_dict() for inv in invoices],
                'total': total_count,
                'page': page,
                'per_page': per_page,
                'total_pages': max(1, (total_count + per_page - 1) // per_page),
                'summary': {
                    'total_billed': round(total_billed, 2),
                    'total_collected': round(total_collected, 2),
                    'total_outstanding': round(total_outstanding, 2),
                    'total_overdue': round(total_overdue, 2),
                    'count': len(all_invoices)
                }
            }), 200

        except Exception as e:
            logger.error(f"Error listing invoices: {e}", exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/invoices', methods=['POST'])
    @jwt_required(optional=True)
    def create_invoice():
        """Create a new polymorphic document with authoritative server financial recalculation."""
        try:
            ensure_invoice_schema()
            data = request.get_json() or {}
            user_id, user_name = _resolve_user_context()

            doc_type = str(data.get('document_type', 'invoice')).strip().lower()
            if doc_type not in DOCUMENT_PREFIX_MAP:
                doc_type = 'invoice'

            # Parse Issue Date & Due Date
            try:
                issue_date_val = datetime.strptime(data.get('issue_date'), '%Y-%m-%d').date() if data.get('issue_date') else today_ist()
            except ValueError:
                issue_date_val = today_ist()

            try:
                due_date_val = datetime.strptime(data.get('due_date'), '%Y-%m-%d').date() if data.get('due_date') else (issue_date_val + timedelta(days=30))
            except ValueError:
                due_date_val = issue_date_val + timedelta(days=30)

            # Invoice Numbering & Collision Check
            custom_num = str(data.get('invoice_number', '')).strip()
            if custom_num:
                if InvoiceService.validate_invoice_number_collision(custom_num):
                    return jsonify({
                        'success': False,
                        'error': f"Document number '{custom_num}' already exists. Please use a unique number."
                    }), 400
                inv_number = custom_num
            else:
                inv_number = InvoiceService.generate_next_invoice_number(
                    document_type=doc_type,
                    year=issue_date_val.year
                )

            # Authoritative Server Financial Recalculation
            items_input = data.get('items', [])
            tax_rate_in = float(data.get('tax_rate', 0.0) or 0.0)
            disc_rate_in = float(data.get('discount_rate', 0.0) or 0.0)
            tds_rate_in = float(data.get('tds_rate', 0.0) or 0.0)

            subtotal, tax_amount, discount_amount, total, tds_amount, net_receivable, processed_items = (
                InvoiceService.calculate_totals(items_input, tax_rate=tax_rate_in, discount_rate=disc_rate_in, tds_rate=tds_rate_in)
            )

            # Parse Valid Until for Quotes/Estimates
            valid_until_val = None
            if data.get('valid_until'):
                try:
                    valid_until_val = datetime.strptime(data.get('valid_until'), '%Y-%m-%d').date()
                except ValueError:
                    valid_until_val = None

            # Entity Defaults
            letterhead_cfg = get_letterhead_config()
            seller_name = data.get('seller_name') or letterhead_cfg.get('name') or "JOITEX TELECOM PRIVATE LIMITED"
            seller_addr = data.get('seller_address') or letterhead_cfg.get('address')
            seller_gst = data.get('seller_gstin') if 'seller_gstin' in data else (letterhead_cfg.get('gstin') or "27AABCJ9821L1ZM")
            seller_pan = data.get('seller_pan') if 'seller_pan' in data else (letterhead_cfg.get('pan') or "AABCJ9821L")
            seller_cin = data.get('seller_cin') if 'seller_cin' in data else (letterhead_cfg.get('cin') or "U64200PN2021PTC199845")
            seller_phone = data.get('seller_phone') or letterhead_cfg.get('phone')
            seller_email = data.get('seller_email') or letterhead_cfg.get('email')

            bank_details = letterhead_cfg.get('bankDetails', {})
            bank_name = data.get('bank_name') or bank_details.get('bankName', 'HDFC Bank Ltd')
            bank_acc = data.get('bank_account_no') or bank_details.get('accountNumber', '50200067891234')
            bank_ifsc = data.get('bank_ifsc') or bank_details.get('ifsc', 'HDFC0001234')
            bank_type = data.get('bank_account_type') or bank_details.get('accountType', 'Current Account')
            upi_id = data.get('upi_id') or "joitex@hdfcbank"

            new_invoice = Invoice(
                id=str(uuid.uuid4()),
                magic_token=secrets.token_hex(32),
                user_id=str(user_id) if user_id else None,
                client_id=str(data.get('client_id')) if data.get('client_id') else None,
                project_id=str(data.get('project_id')) if data.get('project_id') else None,
                document_type=doc_type,
                invoice_number=inv_number,
                issue_date=issue_date_val,
                due_date=due_date_val,
                status=str(data.get('status', 'draft')).strip().lower(),
                currency=str(data.get('currency', 'INR')).strip().upper(),
                subtotal=subtotal,
                tax_rate=tax_rate_in,
                tax_amount=tax_amount,
                discount_rate=disc_rate_in,
                discount_amount=discount_amount,
                total=total,
                paid_amount=0.00,
                tds_rate=tds_rate_in,
                tds_amount=tds_amount,
                net_receivable=net_receivable,
                tds_section=data.get('tds_section'),
                form_26as_status=data.get('form_26as_status', 'pending'),
                is_export_under_lut=bool(data.get('is_export_under_lut', False)),
                lut_number=data.get('lut_number'),
                firc_number=data.get('firc_number'),
                original_invoice_id=data.get('original_invoice_id'),
                original_invoice_number=data.get('original_invoice_number'),
                reason_for_credit=data.get('reason_for_credit'),
                valid_until=valid_until_val,
                timeline_estimate=data.get('timeline_estimate'),
                payment_schedule=data.get('payment_schedule'),
                payment_method=data.get('payment_method'),
                transaction_id=data.get('transaction_id'),
                payment_terms=data.get('payment_terms', 'Net 30'),
                notes=data.get('notes'),
                client_name=data.get('client_name'),
                client_email=data.get('client_email'),
                client_phone=data.get('client_phone'),
                client_address=data.get('client_address'),
                client_gstin=data.get('client_gstin'),
                client_state_code=data.get('client_state_code'),
                company_preset_id=data.get('company_preset_id'),
                seller_brand_name=data.get('seller_brand_name'),
                seller_tagline=data.get('seller_tagline'),
                seller_logo_url=data.get('seller_logo_url'),
                seller_watermark_url=data.get('seller_watermark_url'),
                watermark_enabled=bool(data.get('watermark_enabled', True)) if 'watermark_enabled' in data else True,
                watermark_opacity=float(data.get('watermark_opacity', 0.04) or 0.04),
                seller_name=seller_name,
                seller_address=seller_addr,
                seller_gstin=seller_gst,
                seller_pan=seller_pan,
                seller_cin=seller_cin,
                seller_phone=seller_phone,
                seller_email=seller_email,
                seller_website=data.get('seller_website') or letterhead_cfg.get('web') or "www.joitex.com",
                footer_tagline=data.get('footer_tagline') or "PEOPLE | NETWORKS | POSSIBILITIES",
                signature_signer_name=data.get('signature_signer_name') or "Central Operations Directorate",
                signature_signer_company=data.get('signature_signer_company') or seller_name,
                signature_signer_title=data.get('signature_signer_title') or "Authorized Signatory",
                bank_name=bank_name,
                bank_account_no=bank_acc,
                bank_ifsc=bank_ifsc,
                bank_swift=data.get('bank_swift'),
                bank_account_type=bank_type,
                upi_id=upi_id,
                accent_color=data.get('accent_color', '#4f46e5'),
                font_family=data.get('font_family', 'Plus Jakarta Sans'),
                template_name=data.get('template_name', 'Modern Studio')
            )

            db.session.add(new_invoice)
            db.session.flush()

            # Add Line Items
            for p_item in processed_items:
                inv_item = InvoiceItem(
                    id=str(uuid.uuid4()),
                    invoice_id=new_invoice.id,
                    description=p_item['description'],
                    sub_description=p_item['sub_description'],
                    hsn_sac_code=p_item['hsn_sac_code'],
                    quantity=p_item['quantity'],
                    unit=p_item['unit'],
                    unit_price=p_item['unit_price'],
                    amount=p_item['amount']
                )
                db.session.add(inv_item)

            # Re-evaluate status
            InvoiceService.recalculate_invoice_status(new_invoice, today_date=today_ist())

            _log_invoice_audit(user_id, user_name, 'CREATE_INVOICE', new_invoice.id, new_val=new_invoice.to_dict())
            try:
                db.session.commit()
            except Exception as commit_err:
                db.session.rollback()
                from sqlalchemy.exc import IntegrityError
                if isinstance(commit_err, IntegrityError) or 'unique' in str(commit_err).lower() or 'duplicate' in str(commit_err).lower():
                    logger.warning(f"Document number collision detected on commit: {commit_err}. Retrying with next available number...")
                    if not custom_num:
                        new_num = InvoiceService.generate_next_invoice_number(
                            document_type=doc_type,
                            year=issue_date_val.year
                        )
                        new_invoice.invoice_number = new_num
                        db.session.add(new_invoice)
                        for p_item in processed_items:
                            inv_item = InvoiceItem(
                                id=str(uuid.uuid4()),
                                invoice_id=new_invoice.id,
                                description=p_item['description'],
                                sub_description=p_item['sub_description'],
                                hsn_sac_code=p_item['hsn_sac_code'],
                                quantity=p_item['quantity'],
                                unit=p_item['unit'],
                                unit_price=p_item['unit_price'],
                                amount=p_item['amount']
                            )
                            db.session.add(inv_item)
                        InvoiceService.recalculate_invoice_status(new_invoice, today_date=today_ist())
                        db.session.commit()
                    else:
                        return jsonify({
                            'success': False,
                            'error': f"Document number '{custom_num}' already exists in the system. Please use a unique number."
                        }), 400
                else:
                    raise commit_err

            return jsonify({
                'success': True,
                'message': f"Document '{new_invoice.invoice_number}' created successfully.",
                'invoice': new_invoice.to_dict()
            }), 201

        except Exception as e:
            db.session.rollback()
            logger.error(f"Error creating invoice: {e}", exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/invoices/<invoice_id>', methods=['GET'])
    @jwt_required(optional=True)
    def get_invoice(invoice_id):
        """Retrieve single invoice with items, payments, and client snapshot."""
        try:
            invoice = Invoice.query.filter_by(id=str(invoice_id), is_deleted=False).first()
            if not invoice:
                return jsonify({'success': False, 'error': 'Invoice not found.'}), 404

            # Recalculate dynamic status based on current date
            InvoiceService.recalculate_invoice_status(invoice, today_date=today_ist())
            db.session.commit()

            # Client Relationship Snapshot
            client_lifetime_billed = 0.0
            client_total_outstanding = 0.0
            if invoice.client_id or invoice.client_name:
                client_filter = (Invoice.client_id == invoice.client_id) if invoice.client_id else (Invoice.client_name == invoice.client_name)
                client_docs = Invoice.query.filter(client_filter, Invoice.is_deleted == False).all()
                client_lifetime_billed = sum(float(d.total or 0.0) for d in client_docs if d.status != 'void')
                client_total_outstanding = sum(
                    max(0.0, float(d.total or 0.0) - float(d.paid_amount or 0.0))
                    for d in client_docs if d.status != 'void'
                )

            inv_dict = invoice.to_dict()
            inv_dict['client_snapshot'] = {
                'lifetime_billed': round(client_lifetime_billed, 2),
                'total_outstanding': round(client_total_outstanding, 2)
            }

            return jsonify({
                'success': True,
                'invoice': inv_dict
            }), 200

        except Exception as e:
            logger.error(f"Error retrieving invoice {invoice_id}: {e}", exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/invoices/<invoice_id>', methods=['PUT'])
    @jwt_required(optional=True)
    def update_invoice(invoice_id):
        """Universal Edit operation for polymorphic invoices."""
        try:
            invoice = Invoice.query.filter_by(id=str(invoice_id), is_deleted=False).first()
            if not invoice:
                return jsonify({'success': False, 'error': 'Invoice not found.'}), 404

            data = request.get_json() or {}
            user_id, user_name = _resolve_user_context()
            old_snapshot = invoice.to_dict()

            # Verify document number uniqueness if altered
            new_num = str(data.get('invoice_number', '')).strip()
            if new_num and new_num != invoice.invoice_number:
                if InvoiceService.validate_invoice_number_collision(new_num, exclude_id=invoice.id):
                    return jsonify({
                        'success': False,
                        'error': f"Document number '{new_num}' already exists. Please choose a different number."
                    }), 400
                invoice.invoice_number = new_num

            # Update dates
            if data.get('issue_date'):
                try:
                    invoice.issue_date = datetime.strptime(data.get('issue_date'), '%Y-%m-%d').date()
                except ValueError:
                    pass

            if data.get('due_date'):
                try:
                    invoice.due_date = datetime.strptime(data.get('due_date'), '%Y-%m-%d').date()
                except ValueError:
                    pass

            # Update scalar fields
            if 'document_type' in data and data['document_type'] in DOCUMENT_PREFIX_MAP:
                invoice.document_type = data['document_type']
            if 'currency' in data:
                invoice.currency = str(data['currency']).strip().upper()
            if 'status' in data and data['status'] in ['draft', 'issued', 'partially_paid', 'paid', 'overdue', 'void', 'signed']:
                invoice.status = data['status']
            if 'payment_terms' in data:
                invoice.payment_terms = data['payment_terms']
            if 'notes' in data:
                invoice.notes = data['notes']
            if 'tds_section' in data:
                invoice.tds_section = data['tds_section']
            if 'form_26as_status' in data:
                invoice.form_26as_status = data['form_26as_status']
            if 'is_export_under_lut' in data:
                invoice.is_export_under_lut = bool(data['is_export_under_lut'])
            if 'lut_number' in data:
                invoice.lut_number = data['lut_number']
            if 'firc_number' in data:
                invoice.firc_number = data['firc_number']
            if 'reason_for_credit' in data:
                invoice.reason_for_credit = data['reason_for_credit']
            if 'timeline_estimate' in data:
                invoice.timeline_estimate = data['timeline_estimate']
            if 'payment_schedule' in data:
                invoice.payment_schedule = data['payment_schedule']
            if 'payment_method' in data:
                invoice.payment_method = data['payment_method']
            if 'transaction_id' in data:
                invoice.transaction_id = data['transaction_id']

            # Update Client Details
            for f in ['client_id', 'client_name', 'client_email', 'client_phone', 'client_address', 'client_gstin', 'client_state_code']:
                if f in data:
                    setattr(invoice, f, data[f])

            # Update Seller & Bank Details
            for f in ['seller_name', 'seller_address', 'seller_gstin', 'seller_pan', 'seller_cin', 'seller_phone', 'seller_email',
                      'seller_website', 'footer_tagline', 'signature_signer_name', 'signature_signer_company', 'signature_signer_title',
                      'bank_name', 'bank_account_no', 'bank_ifsc', 'bank_swift', 'bank_account_type', 'upi_id',
                      'accent_color', 'font_family', 'template_name',
                      'company_preset_id', 'seller_brand_name', 'seller_tagline', 'seller_logo_url', 'seller_watermark_url']:
                if f in data:
                    setattr(invoice, f, data[f])

            if 'watermark_enabled' in data:
                invoice.watermark_enabled = bool(data['watermark_enabled'])
            if 'watermark_opacity' in data:
                try:
                    invoice.watermark_opacity = float(data['watermark_opacity'])
                except (ValueError, TypeError):
                    pass

            # Process Line Items & Recalculate Totals
            if 'items' in data:
                tax_rate_in = float(data.get('tax_rate', invoice.tax_rate) or 0.0)
                disc_rate_in = float(data.get('discount_rate', invoice.discount_rate) or 0.0)
                tds_rate_in = float(data.get('tds_rate', invoice.tds_rate) or 0.0)

                subtotal, tax_amount, discount_amount, total, tds_amount, net_receivable, processed_items = (
                    InvoiceService.calculate_totals(data['items'], tax_rate=tax_rate_in, discount_rate=disc_rate_in, tds_rate=tds_rate_in)
                )

                invoice.subtotal = subtotal
                invoice.tax_rate = tax_rate_in
                invoice.tax_amount = tax_amount
                invoice.discount_rate = disc_rate_in
                invoice.discount_amount = discount_amount
                invoice.total = total
                invoice.tds_rate = tds_rate_in
                invoice.tds_amount = tds_amount
                invoice.net_receivable = net_receivable

                # Clear and re-populate line items
                InvoiceItem.query.filter_by(invoice_id=invoice.id).delete()
                for p_item in processed_items:
                    inv_item = InvoiceItem(
                        id=str(uuid.uuid4()),
                        invoice_id=invoice.id,
                        description=p_item['description'],
                        sub_description=p_item['sub_description'],
                        hsn_sac_code=p_item['hsn_sac_code'],
                        quantity=p_item['quantity'],
                        unit=p_item['unit'],
                        unit_price=p_item['unit_price'],
                        amount=p_item['amount']
                    )
                    db.session.add(inv_item)

            # Re-evaluate status
            InvoiceService.recalculate_invoice_status(invoice, today_date=today_ist())

            _log_invoice_audit(user_id, user_name, 'UPDATE_INVOICE', invoice.id, old_val=old_snapshot, new_val=invoice.to_dict())
            db.session.commit()

            return jsonify({
                'success': True,
                'message': f"Document '{invoice.invoice_number}' updated successfully.",
                'invoice': invoice.to_dict()
            }), 200

        except Exception as e:
            db.session.rollback()
            logger.error(f"Error updating invoice {invoice_id}: {e}", exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/invoices/<invoice_id>', methods=['DELETE'])
    @jwt_required(optional=True)
    def delete_invoice(invoice_id):
        """Universal Delete / Void operation for invoices."""
        try:
            invoice = Invoice.query.filter_by(id=str(invoice_id), is_deleted=False).first()
            if not invoice:
                return jsonify({'success': False, 'error': 'Invoice not found.'}), 404

            user_id, user_name = _resolve_user_context()
            invoice.is_deleted = True

            _log_invoice_audit(user_id, user_name, 'DELETE_INVOICE', invoice.id, old_val=invoice.to_dict())
            db.session.commit()

            return jsonify({
                'success': True,
                'message': f"Document '{invoice.invoice_number}' deleted successfully."
            }), 200

        except Exception as e:
            db.session.rollback()
            logger.error(f"Error deleting invoice {invoice_id}: {e}", exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/invoices/<invoice_id>/payments', methods=['POST'])
    @jwt_required(optional=True)
    def record_invoice_payment(invoice_id):
        """Record payment against invoice, incrementing paid_amount and updating status."""
        try:
            data = request.get_json() or {}
            user_id, user_name = _resolve_user_context()

            amount = float(data.get('amount', 0.0) or 0.0)
            pay_date = data.get('payment_date') or today_ist().isoformat()
            method = data.get('payment_method', 'Bank Transfer')
            ref = data.get('reference_number', '')
            notes = data.get('notes', '')

            payment, invoice = InvoiceService.record_payment(
                invoice_id=invoice_id,
                amount=amount,
                payment_date=pay_date,
                payment_method=method,
                reference_number=ref,
                notes=notes,
                user_id=user_id
            )

            _log_invoice_audit(user_id, user_name, 'RECORD_PAYMENT', invoice.id, new_val=payment.to_dict())

            return jsonify({
                'success': True,
                'message': f"Payment of {invoice.currency} {amount:,.2f} recorded successfully.",
                'payment': payment.to_dict(),
                'invoice': invoice.to_dict()
            }), 201

        except Exception as e:
            db.session.rollback()
            logger.error(f"Error recording payment for {invoice_id}: {e}", exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 400

    @bp.route('/invoices/<invoice_id>/duplicate', methods=['POST'])
    @jwt_required(optional=True)
    def duplicate_invoice(invoice_id):
        """Clones existing items into a new draft invoice with a fresh sequential number."""
        try:
            user_id, user_name = _resolve_user_context()
            new_inv = InvoiceService.duplicate_invoice(invoice_id, user_id=user_id)

            _log_invoice_audit(user_id, user_name, 'DUPLICATE_INVOICE', new_inv.id, new_val=new_inv.to_dict())

            return jsonify({
                'success': True,
                'message': f"Document duplicated as '{new_inv.invoice_number}'.",
                'invoice': new_inv.to_dict()
            }), 201

        except Exception as e:
            db.session.rollback()
            logger.error(f"Error duplicating invoice {invoice_id}: {e}", exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 400

    @bp.route('/invoices/<invoice_id>/pdf', methods=['GET'])
    @jwt_required(optional=True)
    def download_invoice_pdf(invoice_id):
        """Server-side ReportLab vector PDF streaming."""
        try:
            invoice = Invoice.query.filter_by(id=str(invoice_id), is_deleted=False).first()
            if not invoice:
                return jsonify({'success': False, 'error': 'Invoice not found.'}), 404

            pdf_bytes = generate_invoice_pdf(invoice)
            return Response(
                pdf_bytes,
                mimetype='application/pdf',
                headers={
                    'Content-Disposition': f'inline; filename="{invoice.invoice_number}.pdf"',
                    'Content-Length': str(len(pdf_bytes))
                }
            )
        except Exception as e:
            logger.error(f"Error generating PDF for {invoice_id}: {e}", exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/invoices/<invoice_id>/whatsapp-reminder', methods=['GET'])
    @jwt_required(optional=True)
    def get_whatsapp_reminder(invoice_id):
        """Generate stage-tailored WhatsApp reminder copy and wa.me deep link."""
        try:
            invoice = Invoice.query.filter_by(id=str(invoice_id), is_deleted=False).first()
            if not invoice:
                return jsonify({'success': False, 'error': 'Invoice not found.'}), 404

            base_url = request.host_url.rstrip('/')
            reminder_data = InvoiceService.generate_whatsapp_reminder(invoice, base_url=base_url)

            return jsonify({
                'success': True,
                'reminder': reminder_data
            }), 200

        except Exception as e:
            logger.error(f"Error generating WhatsApp reminder for {invoice_id}: {e}", exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/invoices/<invoice_id>/send-whatsapp-reminder', methods=['POST'])
    @jwt_required(optional=True)
    def send_whatsapp_reminder(invoice_id):
        """Update last sent timestamp, increment reminder counter, and write audit trail."""
        try:
            invoice = Invoice.query.filter_by(id=str(invoice_id), is_deleted=False).first()
            if not invoice:
                return jsonify({'success': False, 'error': 'Invoice not found.'}), 404

            user_id, user_name = _resolve_user_context()
            invoice.last_whatsapp_reminder_at = datetime.utcnow()
            invoice.whatsapp_reminders_count = (invoice.whatsapp_reminders_count or 0) + 1

            _log_invoice_audit(
                user_id, user_name, 'SEND_WHATSAPP_REMINDER', invoice.id,
                new_val={'count': invoice.whatsapp_reminders_count}
            )
            db.session.commit()

            return jsonify({
                'success': True,
                'message': f"Reminder logged. Total reminders dispatched: {invoice.whatsapp_reminders_count}.",
                'whatsapp_reminders_count': invoice.whatsapp_reminders_count,
                'last_whatsapp_reminder_at': format_iso_ist(invoice.last_whatsapp_reminder_at)
            }), 200

        except Exception as e:
            db.session.rollback()
            logger.error(f"Error logging WhatsApp reminder for {invoice_id}: {e}", exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/invoices/next-number', methods=['GET'])
    @jwt_required(optional=True)
    def get_next_number():
        """Retrieve next sequential number for given document type."""
        try:
            user_id, _ = _resolve_user_context()
            doc_type = request.args.get('document_type', 'invoice').strip().lower()
            year = request.args.get('year')
            year_int = int(year) if (year and year.isdigit()) else today_ist().year

            next_num = InvoiceService.generate_next_invoice_number(
                user_id=user_id,
                document_type=doc_type,
                year=year_int
            )
            return jsonify({'success': True, 'next_number': next_num}), 200

        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/invoices/clients', methods=['GET'])
    @jwt_required(optional=True)
    def get_client_options():
        """Returns client lookup catalog (Company Customers, Operators, Past Invoices)."""
        try:
            clients = []
            seen = set()

            # 1. Company Customers (Direct FTTH Subscribers)
            customers = CompanyCustomer.query.filter_by(is_deleted=False).limit(300).all()
            for c in customers:
                name = c.customer_name or c.username
                if name and name not in seen:
                    seen.add(name)
                    clients.append({
                        'id': str(c.id),
                        'username': c.username or '',
                        'customer_id': c.username or f"CUST-{c.id:04d}",
                        'name': name,
                        'phone': c.phone or '',
                        'email': '',
                        'address': c.area or '',
                        'gstin': '',
                        'state_code': '27',
                        'type': 'Direct Subscriber',
                        'category': 'direct_customer',
                        'plan_name': c.plan_name or '100 Mbps Unlimited Fiber',
                        'monthly_amount': float(c.total_amount or 799.0),
                        'static_ip': getattr(c, 'static_ip', None) or '',
                        'status': c.status or 'ACTIVE'
                    })

            # 2. Operators / Resellers (LCOs)
            ops = Operator.query.filter_by(is_deleted=False).limit(150).all()
            for o in ops:
                if o.name and o.name not in seen:
                    seen.add(o.name)
                    clients.append({
                        'id': str(o.id),
                        'operator_code': o.operator_code or f"OP-{o.id:03d}",
                        'name': o.name,
                        'phone': o.phone or '',
                        'email': o.email or '',
                        'address': o.address or o.area or '',
                        'gstin': o.gst_number or '',
                        'state_code': o.gst_number[:2] if (o.gst_number and len(o.gst_number) >= 2 and o.gst_number[:2].isdigit()) else '27',
                        'type': 'Operator / LCO',
                        'category': 'reseller_lco',
                        'monthly_amount': float(o.monthly_amount or 0.0),
                        'bandwidth_speed': o.bandwidth_speed or '',
                        'status': o.status or 'ACTIVE'
                    })

            return jsonify({'success': True, 'clients': clients}), 200

        except Exception as e:
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/invoices/presets', methods=['GET'])
    @jwt_required(optional=True)
    def get_service_presets():
        """Returns saved ISP line item presets."""
        return jsonify({'success': True, 'presets': SAVED_SERVICE_PRESETS}), 200

    # ── Universal Multi-Branding & Letterhead Presets Endpoints ──────────
    @bp.route('/invoices/branding-presets', methods=['GET'])
    @jwt_required(optional=True)
    def list_branding_presets():
        """List all company letterhead branding presets."""
        try:
            presets = get_all_branding_presets()
            return jsonify({'success': True, 'presets': presets}), 200
        except Exception as e:
            logger.error(f"Error fetching branding presets: {e}", exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/invoices/branding-presets', methods=['POST'])
    @jwt_required(optional=True)
    def create_branding_preset():
        """Create or update a branding preset."""
        try:
            data = request.get_json() or {}
            user_id, user_name = _resolve_user_context()
            preset = save_branding_preset(data, updated_by=user_name)
            _log_invoice_audit(user_id, user_name, 'CREATE_BRANDING_PRESET', preset.get('id'), new_val=preset)
            return jsonify({'success': True, 'preset': preset, 'message': 'Branding preset saved successfully.'}), 200
        except Exception as e:
            logger.error(f"Error creating branding preset: {e}", exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 400

    @bp.route('/invoices/branding-presets/<preset_id>', methods=['GET'])
    @jwt_required(optional=True)
    def get_branding_preset(preset_id):
        """Retrieve a single branding preset."""
        try:
            preset = get_branding_preset_by_id(preset_id)
            if not preset:
                return jsonify({'success': False, 'error': 'Branding preset not found.'}), 404
            return jsonify({'success': True, 'preset': preset}), 200
        except Exception as e:
            logger.error(f"Error retrieving branding preset {preset_id}: {e}", exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/invoices/branding-presets/<preset_id>', methods=['PUT'])
    @jwt_required(optional=True)
    def update_branding_preset(preset_id):
        """Update an existing branding preset."""
        try:
            data = request.get_json() or {}
            data['id'] = preset_id
            user_id, user_name = _resolve_user_context()
            preset = save_branding_preset(data, updated_by=user_name)
            _log_invoice_audit(user_id, user_name, 'UPDATE_BRANDING_PRESET', preset_id, new_val=preset)
            return jsonify({'success': True, 'preset': preset, 'message': 'Branding preset updated successfully.'}), 200
        except Exception as e:
            logger.error(f"Error updating branding preset {preset_id}: {e}", exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 400

    @bp.route('/invoices/branding-presets/<preset_id>', methods=['DELETE'])
    @jwt_required(optional=True)
    def remove_branding_preset(preset_id):
        """Delete a custom branding preset."""
        try:
            user_id, user_name = _resolve_user_context()
            success, msg = delete_branding_preset(preset_id, updated_by=user_name)
            if not success:
                return jsonify({'success': False, 'error': msg}), 400
            _log_invoice_audit(user_id, user_name, 'DELETE_BRANDING_PRESET', preset_id)
            return jsonify({'success': True, 'message': msg}), 200
        except Exception as e:
            logger.error(f"Error deleting branding preset {preset_id}: {e}", exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/invoices/branding-presets/<preset_id>/set-default', methods=['POST'])
    @jwt_required(optional=True)
    def set_default_branding_preset(preset_id):
        """Set a preset as the system default branding preset."""
        try:
            presets = get_all_branding_presets()
            target = None
            for p in presets:
                if p.get('id') == preset_id:
                    p['is_default'] = True
                    target = p
                else:
                    p['is_default'] = False
            if not target:
                return jsonify({'success': False, 'error': 'Preset not found.'}), 404
            
            from app.models import SystemSetting
            user_id, user_name = _resolve_user_context()
            SystemSetting.set_value(
                key='company_branding_presets',
                value=presets,
                category='letterhead',
                description='Company Branding & Letterhead Presets',
                updated_by=user_name or 'Finance Officer'
            )
            db.session.commit()
            return jsonify({'success': True, 'message': f"Preset '{target.get('name')}' set as default.", 'preset': target}), 200
        except Exception as e:
            db.session.rollback()
            logger.error(f"Error setting default preset: {e}", exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 500

    @bp.route('/invoices/branding-presets/upload-asset', methods=['POST'])
    @jwt_required(optional=True)
    def upload_branding_asset():
        """Upload a logo or watermark image file for letterhead branding."""
        try:
            if 'file' not in request.files:
                return jsonify({'success': False, 'error': 'No file part provided in request.'}), 400
            file = request.files['file']
            if not file or not file.filename:
                return jsonify({'success': False, 'error': 'No file selected.'}), 400

            allowed_exts = {'.png', '.jpg', '.jpeg', '.svg', '.webp'}
            ext = os.path.splitext(file.filename)[1].lower()
            if ext not in allowed_exts:
                return jsonify({'success': False, 'error': f"Unsupported file type '{ext}'. Allowed: PNG, JPG, JPEG, SVG, WEBP."}), 400

            from app import ROOT_DIR
            target_dir = os.path.join(ROOT_DIR, 'assets', 'images', 'branding')
            os.makedirs(target_dir, exist_ok=True)

            unique_filename = f"brand_{uuid.uuid4().hex[:12]}{ext}"
            save_path = os.path.join(target_dir, unique_filename)
            file.save(save_path)

            public_url = f"/assets/images/branding/{unique_filename}"
            return jsonify({
                'success': True,
                'url': public_url,
                'filename': unique_filename,
                'message': 'Asset uploaded successfully.'
            }), 200
        except Exception as e:
            logger.error(f"Error uploading branding asset: {e}", exc_info=True)
            return jsonify({'success': False, 'error': str(e)}), 500

    # ── Zero-Login Client Magic Portal Endpoints (Unauthenticated) ──────────
    @bp.route('/portal/<magic_token>', methods=['GET'])
    def portal_get_document(magic_token):
        return get_magic_portal_invoice(magic_token)

    @bp.route('/portal/<magic_token>/sign', methods=['POST'])
    def portal_sign_document(magic_token):
        return sign_magic_portal_invoice(magic_token)

    @bp.route('/portal/<magic_token>/pdf', methods=['GET'])
    def portal_download_pdf(magic_token):
        return get_magic_portal_pdf(magic_token)


# ── Standalone Public Magic Portal Functions ──────────────────────────────
def get_magic_portal_invoice(magic_token):
    """Zero-login public invoice retrieval via 64-char magic_token."""
    try:
        invoice = Invoice.query.filter_by(magic_token=str(magic_token).strip(), is_deleted=False).first()
        if not invoice:
            return jsonify({'success': False, 'error': 'Invalid or expired document link.'}), 404

        InvoiceService.recalculate_invoice_status(invoice, today_date=today_ist())
        db.session.commit()

        return jsonify({
            'success': True,
            'invoice': invoice.to_dict()
        }), 200

    except Exception as e:
        logger.error(f"Error retrieving magic portal invoice {magic_token}: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500


def sign_magic_portal_invoice(magic_token):
    """Public zero-login client digital e-signature submission."""
    try:
        data = request.get_json() or {}
        sig_data = data.get('signature_data')
        signer_name = data.get('signer_name')
        signer_email = data.get('signer_email')
        client_ip = request.remote_addr

        if not sig_data:
            return jsonify({'success': False, 'error': 'Signature canvas data is required.'}), 400

        result = InvoiceService.capture_e_signature(
            magic_token=magic_token,
            signature_data=sig_data,
            signer_name=signer_name,
            signer_email=signer_email,
            client_ip=client_ip
        )

        return jsonify(result), 200

    except Exception as e:
        db.session.rollback()
        logger.error(f"Error signing magic portal invoice {magic_token}: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 400


def get_magic_portal_pdf(magic_token):
    """Public PDF download for clients accessing via magic portal link."""
    try:
        invoice = Invoice.query.filter_by(magic_token=str(magic_token).strip(), is_deleted=False).first()
        if not invoice:
            return jsonify({'success': False, 'error': 'Document not found.'}), 404

        pdf_bytes = generate_invoice_pdf(invoice)
        return Response(
            pdf_bytes,
            mimetype='application/pdf',
            headers={
                'Content-Disposition': f'inline; filename="{invoice.invoice_number}.pdf"',
                'Content-Length': str(len(pdf_bytes))
            }
        )

    except Exception as e:
        logger.error(f"Error streaming magic portal PDF {magic_token}: {e}", exc_info=True)
        return jsonify({'success': False, 'error': str(e)}), 500
