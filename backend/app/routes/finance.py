from flask import Blueprint, jsonify, request, abort, send_file
from io import BytesIO
from app import db
from app.models_finance import (
    Vendor, License, DepartmentBudget,
    Operator, OperatorRemittance, OperatorFollowUp,
    CompanyCustomer, CompanyCustomerPayment, CompanyCustomerFollowUp,
    StaticIPPayment, CompanyExpense
)
from app.models import User
from app.models_inventory import (
    Engineer, PurchaseOrder, PurchaseOrderItem, GRN, GRNItem, InventoryVendor, Material, Store
)
from app.models_network import IPAllocation
from app.services_inventory import log_audit
from app.utils_time import now_ist, today_ist, format_iso_ist
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.routes.auth_utils import permission_required
from datetime import datetime, timedelta, date
import os
import io
import uuid
import calendar
import re
import json
import random
import logging

logger = logging.getLogger(__name__)

finance_bp = Blueprint('finance', __name__)

GSTIN_REGEX = re.compile(r'^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$')
PAN_REGEX = re.compile(r'^[A-Z]{5}[0-9]{4}[A-Z]{1}$')

def validate_gstin(gst):
    if not gst: return True, None
    gst = str(gst).strip().upper()
    if not GSTIN_REGEX.match(gst):
        return False, f"Invalid GSTIN '{gst}'. Standard format: 2 digits + 10-char PAN + 1 entity + 'Z' + 1 check character (e.g., 27ABCDE1234F1Z5)."
    return True, gst

def validate_pan(pan):
    if not pan: return True, None
    pan = str(pan).strip().upper()
    if not PAN_REGEX.match(pan):
        return False, f"Invalid PAN '{pan}'. Standard format: 5 letters + 4 digits + 1 letter (e.g., ABCDE1234F)."
    return True, pan

def ensure_company_expenses_schema():
    """Ensure sub_entries_json column exists on company_expenses table."""
    try:
        from sqlalchemy import text, inspect
        inspector = inspect(db.engine)
        if 'company_expenses' in inspector.get_table_names():
            cols = [c['name'] for c in inspector.get_columns('company_expenses')]
            if 'sub_entries_json' not in cols:
                is_postgres = 'postgresql' in str(db.engine.url).lower()
                with db.engine.connect() as conn:
                    if is_postgres:
                        conn.execute(text("ALTER TABLE company_expenses ADD COLUMN IF NOT EXISTS sub_entries_json TEXT DEFAULT '[]';"))
                    else:
                        conn.execute(text("ALTER TABLE company_expenses ADD COLUMN sub_entries_json TEXT DEFAULT '[]';"))
                    conn.commit()
    except Exception as e:
        logger.debug(f"[Schema Guard] ensure_company_expenses_schema notice: {e}")

def get_expense_paid_amount(exp) -> float:
    """Calculate the actual paid amount for an expense voucher.
    Unpaid or pending vouchers yield 0.0.
    Partially paid vouchers yield the recorded paid_amount.
    Paid vouchers yield paid_amount (if set > 0) or the voucher amount.
    """
    if not exp or getattr(exp, 'is_deleted', False):
        return 0.0
    status = (getattr(exp, 'payment_status', None) or '').upper()
    if status == 'PAID':
        p_amt = getattr(exp, 'paid_amount', None)
        if p_amt is not None and p_amt > 0:
            return float(p_amt)
        return float(getattr(exp, 'amount', 0.0) or 0.0)
    elif status == 'PARTIALLY_PAID':
        return float(getattr(exp, 'paid_amount', 0.0) or 0.0)
    return 0.0

def sync_license_statuses():
    """Auto-synchronize license statuses based on current date (Defect 3.4)."""
    today = date.today()
    thirty_days_later = today + timedelta(days=30)
    changed = False

    try:
        lapsed = License.query.filter(License.expiry_date < today, License.status != 'expired').all()
        for lic in lapsed:
            lic.status = 'expired'
            changed = True

        due_soon = License.query.filter(
            License.expiry_date >= today,
            License.expiry_date <= thirty_days_later,
            License.status == 'active'
        ).all()
        for lic in due_soon:
            lic.status = 'expiring'
            changed = True

        if changed:
            db.session.commit()
    except Exception:
        db.session.rollback()

# ==============================================================================
# --- 1. Executive Summary & Telemetry (Universal Period & Category Filtered) ---
# ==============================================================================
@finance_bp.route('/stats', methods=['GET'])
@jwt_required()
def get_stats():
    sync_license_statuses()
    today = today_ist()

    # ── Parse Date Filter Options (Month, Date Range, Period Presets) ──────────
    month_arg = request.args.get('month', '').strip()
    start_date_arg = request.args.get('start_date', '').strip()
    end_date_arg = request.args.get('end_date', '').strip()
    period_arg = request.args.get('period', '').strip().lower()

    if start_date_arg and end_date_arg:
        try:
            start_date = datetime.strptime(start_date_arg, '%Y-%m-%d').date()
            end_date = datetime.strptime(end_date_arg, '%Y-%m-%d').date()
            period_label = f"{start_date.strftime('%d %b %Y')} - {end_date.strftime('%d %b %Y')}"
        except ValueError:
            start_date = date(today.year, today.month, 1)
            _, last_day = calendar.monthrange(today.year, today.month)
            end_date = date(today.year, today.month, last_day)
            period_label = today.strftime('%B %Y')
    elif month_arg and len(month_arg) == 7 and '-' in month_arg:
        try:
            y, m = map(int, month_arg.split('-'))
            _, last_day = calendar.monthrange(y, m)
            start_date = date(y, m, 1)
            end_date = date(y, m, last_day)
            period_label = start_date.strftime('%B %Y')
        except Exception:
            start_date = date(today.year, today.month, 1)
            _, last_day = calendar.monthrange(today.year, today.month)
            end_date = date(today.year, today.month, last_day)
            period_label = today.strftime('%B %Y')
    elif period_arg == 'last_month':
        m = today.month - 1
        y = today.year
        if m == 0:
            m = 12
            y -= 1
        _, last_day = calendar.monthrange(y, m)
        start_date = date(y, m, 1)
        end_date = date(y, m, last_day)
        period_label = start_date.strftime('%B %Y') + " (Last Month)"
    elif period_arg in ('last_3_months', 'last_3m'):
        start_date = today - timedelta(days=90)
        end_date = today
        period_label = f"Last 3 Months ({start_date.strftime('%d %b %Y')} - {end_date.strftime('%d %b %Y')})"
    elif period_arg in ('this_year', 'fiscal_year'):
        start_date = date(today.year, 1, 1)
        end_date = date(today.year, 12, 31)
        period_label = f"Fiscal Year {today.year}"
    elif period_arg in ('all_time', 'all'):
        start_date = date(2020, 1, 1)
        end_date = date(2099, 12, 31)
        period_label = "All Time History"
    else:
        # Default: Current Calendar Month
        _, last_day = calendar.monthrange(today.year, today.month)
        start_date = date(today.year, today.month, 1)
        end_date = date(today.year, today.month, last_day)
        period_label = today.strftime('%B %Y') + " (This Month)"

    days_in_period = max(1, (end_date - start_date).days + 1)
    period_year_fraction = min(1.0, days_in_period / 365.25)

    # ── 1. Collections (Inflow Metrics) ────────────────────────────────────────
    # 1.1 Reseller Total Collection
    reseller_remittances = db.session.query(OperatorRemittance).join(
        Operator, OperatorRemittance.operator_id == Operator.id
    ).filter(
        OperatorRemittance.is_deleted == False,
        OperatorRemittance.status != 'cancelled',
        OperatorRemittance.payment_date >= start_date,
        OperatorRemittance.payment_date <= end_date,
        (Operator.partner_type == 'reseller') | (Operator.operator_code.ilike('RES%'))
    ).all()
    reseller_total = round(sum(float(r.amount or 0.0) for r in reseller_remittances), 2)
    reseller_count = len(reseller_remittances)

    # 1.2 Operator Collection
    operator_remittances = db.session.query(OperatorRemittance).join(
        Operator, OperatorRemittance.operator_id == Operator.id
    ).filter(
        OperatorRemittance.is_deleted == False,
        OperatorRemittance.status != 'cancelled',
        OperatorRemittance.payment_date >= start_date,
        OperatorRemittance.payment_date <= end_date,
        (Operator.partner_type != 'reseller') & (~Operator.operator_code.ilike('RES%'))
    ).all()
    operator_total = round(sum(float(r.amount or 0.0) for r in operator_remittances), 2)
    operator_count = len(operator_remittances)

    # 1.3 Static IP Collection
    ip_payments = StaticIPPayment.query.filter(
        StaticIPPayment.is_deleted == False,
        StaticIPPayment.payment_date >= start_date,
        StaticIPPayment.payment_date <= end_date
    ).all()
    ip_total = round(sum(float(p.amount or 0.0) for p in ip_payments), 2)
    ip_count = len(ip_payments)

    # 1.4 Direct Customer & Invoices Collections
    cust_payments = CompanyCustomerPayment.query.filter(
        CompanyCustomerPayment.is_deleted == False,
        CompanyCustomerPayment.payment_date >= start_date,
        CompanyCustomerPayment.payment_date <= end_date
    ).all()
    cust_total = round(sum(float(p.amount or 0.0) for p in cust_payments), 2)
    cust_count = len(cust_payments)

    inv_payments = []
    inv_total = 0.0
    inv_count = 0
    try:
        from app.models_finance import InvoicePayment
        inv_payments = InvoicePayment.query.filter(
            InvoicePayment.is_deleted == False,
            InvoicePayment.payment_date >= start_date,
            InvoicePayment.payment_date <= end_date
        ).all()
        inv_total = round(sum(float(p.amount or 0.0) for p in inv_payments), 2)
        inv_count = len(inv_payments)
    except Exception:
        inv_payments = []
        inv_total = 0.0
        inv_count = 0

    other_inflow = round(cust_total + inv_total, 2)
    total_collection = round(reseller_total + operator_total + ip_total + other_inflow, 2)
    total_collection_count = reseller_count + operator_count + ip_count + cust_count + inv_count

    # ── 2. Expenses (Outflow Metrics) ──────────────────────────────────────────
    # 2.1 Company Expenses within date range
    all_expenses = CompanyExpense.query.filter(
        CompanyExpense.is_deleted == False,
        CompanyExpense.expense_date >= start_date,
        CompanyExpense.expense_date <= end_date
    ).all()

    opex_total = 0.0
    opex_count = 0
    software_from_exp = 0.0
    software_from_exp_count = 0
    capex_from_exp = 0.0
    capex_from_exp_count = 0

    exp_category_breakdown = {}

    for exp in all_expenses:
        amt = get_expense_paid_amount(exp)
        if amt <= 0.0:
            continue

        cat = (exp.category or 'other').lower()
        title = (exp.title or '').lower()

        if 'software' in cat or 'software' in title or 'saas' in cat or 'saas' in title or 'license' in cat:
            software_from_exp += amt
            software_from_exp_count += 1
            cat_name = 'Software & SaaS'
        elif 'capex' in cat or 'capex' in title or 'capital' in cat or cat == 'material_purchase':
            capex_from_exp += amt
            capex_from_exp_count += 1
            cat_name = 'CapEx & Hardware'
        elif cat in ('telecom_services', 'telecom'):
            opex_total += amt
            opex_count += 1
            cat_name = 'Telecom Services'
        else:
            opex_total += amt
            opex_count += 1
            cat_name = (exp.category or 'Other').replace('_', ' ').title()

        exp_category_breakdown[cat_name] = exp_category_breakdown.get(cat_name, 0.0) + amt

    # 2.2 Active Software & CapEx Licenses
    all_lics = License.query.filter(
        License.status != 'expired',
        License.expiry_date >= start_date
    ).all()

    software_lic_spend = 0.0
    software_lic_count = 0
    capex_lic_spend = 0.0
    capex_lic_count = 0

    for lic in all_lics:
        cost = float(lic.annual_cost or 0.0) * period_year_fraction
        cat = (lic.category or '').lower()
        name = (lic.name or '').lower()
        if cat == 'software' or 'software' in name or 'saas' in name:
            software_lic_spend += cost
            software_lic_count += 1
        else:
            capex_lic_spend += cost
            capex_lic_count += 1

    total_software_expense = round(software_from_exp + software_lic_spend, 2)
    total_software_count = software_from_exp_count + software_lic_count

    total_capex = round(capex_from_exp + capex_lic_spend, 2)
    total_capex_count = capex_from_exp_count + capex_lic_count

    total_opex = round(opex_total, 2)
    total_expense = round(total_opex + total_software_expense + total_capex, 2)
    total_expense_count = opex_count + total_software_count + total_capex_count

    net_surplus = round(total_collection - total_expense, 2)
    operating_margin_pct = round((net_surplus / total_collection * 100), 1) if total_collection > 0 else 0.0

    # ── 3. Filter-Synchronized Cashflow Timeline Trend ────────────────────────
    # Granularity automatically adapts:
    # - Days <= 45 (e.g. This Month, Last Month, custom date range): Daily cashflow trend
    # - Days > 45 (e.g. Last 3 Months, This Year, All Time): Monthly cashflow comparison
    from collections import defaultdict
    coll_by_date = defaultdict(float)
    exp_by_date = defaultdict(float)

    for r in reseller_remittances:
        if r.payment_date:
            coll_by_date[r.payment_date] += float(r.amount or 0.0)

    for r in operator_remittances:
        if r.payment_date:
            coll_by_date[r.payment_date] += float(r.amount or 0.0)

    for p in ip_payments:
        if p.payment_date:
            coll_by_date[p.payment_date] += float(p.amount or 0.0)

    for p in cust_payments:
        if p.payment_date:
            coll_by_date[p.payment_date] += float(p.amount or 0.0)

    for p in inv_payments:
        if p.payment_date:
            coll_by_date[p.payment_date] += float(p.amount or 0.0)

    for exp in all_expenses:
        if exp.expense_date:
            amt = get_expense_paid_amount(exp)
            if amt > 0.0:
                exp_by_date[exp.expense_date] += amt

    month_names = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
    timeline_slots = []

    if days_in_period <= 45:
        timeline_granularity = 'daily'
        cur = start_date
        while cur <= end_date:
            label = f"{cur.day:02d} {month_names[cur.month - 1]}"
            timeline_slots.append(('daily', label, cur, cur))
            cur += timedelta(days=1)
    else:
        timeline_granularity = 'monthly'
        cur_y = start_date.year
        cur_m = start_date.month
        end_y = end_date.year
        end_m = end_date.month

        # Safety bound for open-ended queries like all_time (2020-2099):
        # Anchor to 12 trailing months up to current year-month
        if (end_y - cur_y) * 12 + (end_m - cur_m) > 36:
            ref_end = min(end_date, today)
            end_y = ref_end.year
            end_m = ref_end.month
            cur_y = end_y - 1
            cur_m = end_m + 1
            if cur_m > 12:
                cur_m -= 12
                cur_y += 1

        while (cur_y < end_y) or (cur_y == end_y and cur_m <= end_m):
            _, last_day = calendar.monthrange(cur_y, cur_m)
            s_d = max(start_date, date(cur_y, cur_m, 1))
            e_d = min(end_date, date(cur_y, cur_m, last_day))
            label = f"{month_names[cur_m - 1]} {cur_y}"
            timeline_slots.append(('monthly', label, s_d, e_d))
            cur_m += 1
            if cur_m > 12:
                cur_m = 1
                cur_y += 1

    timeline_labels = [s[1] for s in timeline_slots]
    timeline_collections = []
    timeline_expenses = []
    timeline_net_surplus = []

    # Pro-rate active software/capex license spend across active timeline slots if applicable
    total_lic_period = software_lic_spend + capex_lic_spend
    slot_lic_share = (total_lic_period / len(timeline_slots)) if timeline_slots and total_lic_period > 0 else 0.0

    for _, _, s_d, e_d in timeline_slots:
        c_sum = sum(amt for d, amt in coll_by_date.items() if s_d <= d <= e_d)
        e_sum = sum(amt for d, amt in exp_by_date.items() if s_d <= d <= e_d) + slot_lic_share

        c_val = round(float(c_sum), 2)
        e_val = round(float(e_sum), 2)
        timeline_collections.append(c_val)
        timeline_expenses.append(e_val)
        timeline_net_surplus.append(round(float(c_val - e_val), 2))

    timeline_chart = {
        'granularity': timeline_granularity,
        'labels': timeline_labels,
        'collections': timeline_collections,
        'expenses': timeline_expenses,
        'net_surplus': timeline_net_surplus,
        'data': timeline_expenses
    }

    # ── 4. Composition Doughnut Charts ─────────────────────────────────────────
    collections_breakdown = {
        'labels': ['Reseller Collections', 'Operator Collections', 'Static IP Collections', 'Direct Customer Inflow'],
        'data': [reseller_total, operator_total, ip_total, other_inflow]
    }

    expenses_breakdown = {
        'labels': ['Operational Expenses (OpEx)', 'Software & SaaS Licenses', 'CapEx & Infrastructure'],
        'data': [total_opex, total_software_expense, total_capex]
    }

    if not exp_category_breakdown:
        exp_category_breakdown['No Expenses Logged'] = 0.0

    category_chart = {
        'labels': list(exp_category_breakdown.keys()),
        'data': [round(v, 2) for v in exp_category_breakdown.values()]
    }

    # ── 5. Auxiliary License & Vendor Telemetry (Backward Compatibility) ───────
    thirty_days_later = today + timedelta(days=30)
    total_licenses = License.query.count()
    active_licenses = License.query.filter(License.expiry_date >= today, License.status != 'expired').count()
    expired_licenses = License.query.filter((License.expiry_date < today) | (License.status == 'expired')).count()
    expiring_soon = License.query.filter(
        License.expiry_date >= today,
        License.expiry_date <= thirty_days_later,
        License.status != 'expired'
    ).count()

    total_vendors = Vendor.query.count()
    monthly_vendor_spend = db.session.query(db.func.sum(Vendor.monthly_cost)).scalar() or 0.0
    annual_license_spend = db.session.query(db.func.sum(License.annual_cost)).scalar() or 0.0
    total_monthly_spend = monthly_vendor_spend + (annual_license_spend / 12.0)

    resolved_period = period_arg or ('month' if month_arg else ('custom' if (start_date_arg or end_date_arg) else 'this_month'))

    period_data = {
        'period': resolved_period,
        'start_date': start_date.isoformat(),
        'end_date': end_date.isoformat(),
        'month': month_arg or f"{start_date.year:04d}-{start_date.month:02d}",
        'label': period_label,
        'days': days_in_period
    }

    return jsonify({
        'success': True,
        'period': period_data,
        'filter': period_data,
        'kpi': {
            'reseller_collection': reseller_total,
            'reseller_count': reseller_count,
            'operator_collection': operator_total,
            'operator_count': operator_count,
            'ip_collection': ip_total,
            'ip_count': ip_count,
            'customer_collection': other_inflow,
            'customer_count': cust_count + inv_count,
            'total_collection': total_collection,
            'total_collection_count': total_collection_count,
            'operational_expense': total_opex,
            'operational_expense_count': opex_count,
            'software_expense': total_software_expense,
            'software_expense_count': total_software_count,
            'capex': total_capex,
            'capex_count': total_capex_count,
            'total_expense': total_expense,
            'total_expense_count': total_expense_count,
            'net_surplus': net_surplus,
            'operating_margin_pct': operating_margin_pct
        },
        'reseller_total': reseller_total,
        'operator_total': operator_total,
        'ip_total': ip_total,
        'cust_total': other_inflow,
        'inv_total': inv_total,
        'total_collection': total_collection,
        'opex_total': total_opex,
        'total_software_expense': total_software_expense,
        'total_capex': total_capex,
        'total_expense': total_expense,
        'net_surplus': net_surplus,
        'margin_pct': operating_margin_pct,
        'timeline': timeline_chart,
        'collections_breakdown': collections_breakdown,
        'expenses_breakdown': expenses_breakdown,
        'charts': {
            'timeline': timeline_chart,
            'collections_breakdown': collections_breakdown,
            'expenses_breakdown': expenses_breakdown,
            'category_breakdown': category_chart
        },
        'licenses': {
            'total': total_licenses,
            'active': active_licenses,
            'expired': expired_licenses,
            'expiring_soon': expiring_soon
        },
        'financials': {
            'total_vendors': total_vendors,
            'monthly_spend': round(total_monthly_spend, 2),
            'annual_spend': round(annual_license_spend + (monthly_vendor_spend * 12), 2),
            'expenses_this_month': total_opex
        },
        'spend_chart': timeline_chart,
        'category_chart': category_chart
    })

# ==============================================================================
# --- 2. Vendors CRUD ---
# ==============================================================================
@finance_bp.route('/vendors', methods=['GET'])
@jwt_required()
def get_vendors():
    category = request.args.get('category')
    status = request.args.get('status')
    search = request.args.get('search')
    
    query = Vendor.query.filter(Vendor.is_deleted.is_(False))
    if category:
        cat_clean = category.strip().lower()
        if cat_clean in ('telecom', 'telecom_services'):
            query = query.filter(Vendor.category.in_(['telecom', 'telecom_services', 'Telecom Services']))
        else:
            query = query.filter(Vendor.category.ilike(f'%{category}%'))
    if status:
        query = query.filter_by(status=status)
    if search:
        search_term = f"%{search}%"
        query = query.filter(
            Vendor.name.ilike(search_term) |
            Vendor.contact_person.ilike(search_term) |
            Vendor.phone.ilike(search_term) |
            Vendor.email.ilike(search_term) |
            Vendor.gst_number.ilike(search_term) |
            Vendor.pan_number.ilike(search_term)
        )
        
    vendors = query.order_by(Vendor.name.asc()).all()
    # Ensure legacy monthly_cost is cleared on vendors
    needs_commit = False
    for v in vendors:
        if getattr(v, 'monthly_cost', 0.0) and v.monthly_cost > 0:
            v.monthly_cost = 0.0
            needs_commit = True
    if needs_commit:
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
    return jsonify([v.to_dict() for v in vendors])

@finance_bp.route('/vendors/<int:id>', methods=['GET'])
@jwt_required()
def get_vendor(id):
    if not id or id <= 0:
        return jsonify({'success': False, 'error': 'Invalid vendor ID'}), 400
    try:
        vendor = Vendor.query.get(id)
        if not vendor:
            return jsonify({'success': False, 'error': f'Vendor with ID {id} not found'}), 404
        return jsonify(vendor.to_dict()), 200
    except Exception as e:
        logger.error(f"[Finance Error] Failed to retrieve vendor #{id}: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to retrieve vendor'}), 500

@finance_bp.route('/vendors', methods=['POST'])
@jwt_required()
@permission_required('finance:write')
def create_vendor():
    data = request.get_json() or {}
    
    name = str(data.get('name', '')).strip()
    category = str(data.get('category', '')).strip()
    
    missing_fields = []
    if not name: missing_fields.append('name')
    if not category: missing_fields.append('category')
    
    if missing_fields:
        return jsonify({
            'success': False,
            'error': 'Validation failed: Mandatory fields are missing',
            'missing_fields': missing_fields
        }), 400

    gst_val = data.get('gst_number')
    if gst_val:
        valid, res = validate_gstin(gst_val)
        if not valid: return jsonify({'success': False, 'error': res}), 400
        gst_val = res

    pan_val = data.get('pan_number')
    if pan_val:
        valid, res = validate_pan(pan_val)
        if not valid: return jsonify({'success': False, 'error': res}), 400
        pan_val = res

    try:
        monthly_cost = float(data.get('monthly_cost', 0.0) or 0.0)
    except (ValueError, TypeError):
        monthly_cost = 0.0

    new_vendor = Vendor(
        name=name,
        category=category,
        contact_person=str(data.get('contact_person', '')).strip() if data.get('contact_person') else None,
        phone=str(data.get('phone', '')).strip() if data.get('phone') else None,
        email=str(data.get('email', '')).strip() if data.get('email') else None,
        payment_terms=str(data.get('payment_terms', 'net30')).strip(),
        address=str(data.get('address', '')).strip() if data.get('address') else None,
        gst_number=gst_val,
        pan_number=pan_val,
        bank_name=str(data.get('bank_name', 'HDFC Bank')).strip(),
        bank_account=str(data.get('bank_account', '50200018920194')).strip(),
        bank_ifsc=str(data.get('bank_ifsc', 'HDFC0000102')).strip(),
        monthly_cost=0.0,
        status=str(data.get('status', 'active')).strip()
    )
    db.session.add(new_vendor)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to create vendor: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to create vendor'}), 500
    return jsonify({'success': True, 'vendor': new_vendor.to_dict()}), 201

@finance_bp.route('/vendors/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('finance:write')
def update_vendor(id):
    if not id or id <= 0:
        return jsonify({'success': False, 'error': 'Invalid vendor ID'}), 400
    try:
        vendor = Vendor.query.get(id)
        if not vendor:
            return jsonify({'success': False, 'error': f'Vendor with ID {id} not found'}), 404
        data = request.get_json() or {}
        
        if 'gst_number' in data and data['gst_number']:
            valid, res = validate_gstin(data['gst_number'])
            if not valid: return jsonify({'success': False, 'error': res}), 400
            vendor.gst_number = res
        elif 'gst_number' in data:
            vendor.gst_number = None

        if 'pan_number' in data and data['pan_number']:
            valid, res = validate_pan(data['pan_number'])
            if not valid: return jsonify({'success': False, 'error': res}), 400
            vendor.pan_number = res
        elif 'pan_number' in data:
            vendor.pan_number = None

        if 'name' in data and data['name']: vendor.name = str(data['name']).strip()
        if 'category' in data and data['category']: vendor.category = str(data['category']).strip()
        if 'contact_person' in data: vendor.contact_person = str(data['contact_person']).strip()
        if 'phone' in data: vendor.phone = str(data['phone']).strip()
        if 'email' in data: vendor.email = str(data['email']).strip()
        if 'payment_terms' in data: vendor.payment_terms = str(data['payment_terms']).strip()
        if 'address' in data: vendor.address = str(data['address']).strip()
        if 'bank_name' in data: vendor.bank_name = str(data['bank_name']).strip()
        if 'bank_account' in data: vendor.bank_account = str(data['bank_account']).strip()
        if 'bank_ifsc' in data: vendor.bank_ifsc = str(data['bank_ifsc']).strip()
        if 'status' in data: vendor.status = str(data['status']).strip()
        if 'monthly_cost' in data:
            vendor.monthly_cost = 0.0
            
        db.session.commit()
        return jsonify({'success': True, 'message': 'Vendor updated', 'vendor': vendor.to_dict()})
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to update vendor: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to update vendor'}), 500

@finance_bp.route('/vendors/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('finance:write')
def delete_vendor(id):
    if not id or id <= 0:
        return jsonify({'success': False, 'error': 'Invalid vendor ID'}), 400
    try:
        vendor = Vendor.query.filter_by(id=id, is_deleted=False).first()
        if not vendor:
            vendor_any = Vendor.query.get(id)
            if vendor_any and vendor_any.is_deleted:
                return jsonify({'success': True, 'message': f'Vendor {vendor_any.name} is already deleted'}), 200
            return jsonify({'success': False, 'error': f'Vendor with ID {id} not found'}), 404

        # 1. Check for active unexpired license dependencies
        active_licenses = [lic for lic in getattr(vendor, 'licenses', []) if getattr(lic, 'status', '').lower() == 'active']
        if active_licenses:
            return jsonify({
                'success': False,
                'error': f'Cannot delete vendor {vendor.name}: {len(active_licenses)} active license(s) are linked to it. Please reassign or expire the licenses first.'
            }), 400

        # 2. Rule 13: Universal soft delete with is_deleted=True
        vendor_name = vendor.name
        vendor.is_deleted = True
        vendor.deleted_at = datetime.utcnow()
        vendor.status = 'inactive'
        db.session.commit()
        return jsonify({'success': True, 'message': f'Vendor {vendor_name} deleted successfully'}), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to delete vendor: {e}", exc_info=True)
        return jsonify({'success': False, 'error': f'Failed to delete vendor: {str(e)}'}), 500

# ==============================================================================
# --- 3. Licenses CRUD & Term Extensions ---
# ==============================================================================
@finance_bp.route('/licenses', methods=['GET'])
@jwt_required()
def get_licenses():
    sync_license_statuses()
    category = request.args.get('category')
    status = request.args.get('status')
    search = request.args.get('search')
    
    today = date.today()
    thirty_days_later = today + timedelta(days=30)
    
    query = License.query
    if category:
        query = query.filter(License.category.ilike(f'%{category}%'))
    if status:
        if status == 'expired':
            query = query.filter((License.expiry_date < today) | (License.status == 'expired'))
        elif status == 'expiring':
            query = query.filter(License.expiry_date >= today, License.expiry_date <= thirty_days_later)
        elif status == 'active':
            query = query.filter(License.expiry_date >= today, License.status != 'expired')
        else:
            query = query.filter_by(status=status)
            
    if search:
        search_term = f"%{search}%"
        query = query.filter(
            License.name.ilike(search_term) |
            License.license_number.ilike(search_term) |
            License.notes.ilike(search_term)
        )
        
    licenses = query.order_by(License.expiry_date.asc()).all()
    return jsonify([l.to_dict() for l in licenses])

@finance_bp.route('/licenses/<int:id>', methods=['GET'])
@jwt_required()
def get_license(id):
    license_obj = License.query.get_or_404(id)
    return jsonify(license_obj.to_dict())

@finance_bp.route('/licenses', methods=['POST'])
@jwt_required()
@permission_required('finance:write')
def create_license():
    data = request.get_json() or {}
    
    name = str(data.get('name', '')).strip()
    category = str(data.get('category', '')).strip()
    license_number = str(data.get('license_number', '')).strip()
    vendor_val = data.get('vendor_id') or data.get('vendor')
    
    missing_fields = []
    if not name: missing_fields.append('name')
    if not category: missing_fields.append('category')
    if not license_number: missing_fields.append('license_number')
    if not vendor_val: missing_fields.append('vendor_id')
    
    if missing_fields:
        return jsonify({
            'success': False,
            'error': 'Validation failed: Mandatory fields are missing',
            'missing_fields': missing_fields
        }), 400
        
    existing = License.query.filter_by(license_number=license_number).first()
    if existing:
        return jsonify({
            'success': False,
            'error': f'License number {license_number} is already registered to "{existing.name}".'
        }), 400

    vendor_id = None
    if str(vendor_val).isdigit():
        vendor_id = int(vendor_val)
    else:
        v_match = Vendor.query.filter(Vendor.name.ilike(str(vendor_val).strip())).first()
        if v_match:
            vendor_id = v_match.id
        else:
            new_v = Vendor(name=str(vendor_val).strip(), category=category, status='active')
            db.session.add(new_v)
            db.session.flush()
            vendor_id = new_v.id

    try:
        issue_date_str = str(data.get('issue_date', date.today().isoformat())).strip()
        expiry_date_str = str(data.get('expiry_date', (date.today() + timedelta(days=365)).isoformat())).strip()
        issue_date = datetime.strptime(issue_date_str[:10], '%Y-%m-%d').date()
        expiry_date = datetime.strptime(expiry_date_str[:10], '%Y-%m-%d').date()
    except (ValueError, TypeError):
        return jsonify({'success': False, 'error': 'Invalid date format. Use YYYY-MM-DD'}), 400

    try:
        annual_cost = float(data.get('annual_cost', 0.0) or 0.0)
    except (ValueError, TypeError):
        annual_cost = 0.0

    status = 'active'
    if expiry_date < date.today():
        status = 'expired'
    elif expiry_date <= (date.today() + timedelta(days=30)):
        status = 'expiring'

    new_license = License(
        name=name,
        category=category,
        license_number=license_number,
        vendor_id=vendor_id,
        issue_date=issue_date,
        expiry_date=expiry_date,
        annual_cost=annual_cost,
        status=status,
        notes=str(data.get('notes', '')).strip() if data.get('notes') else None
    )
    db.session.add(new_license)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to create license: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to create license'}), 500
    return jsonify({'success': True, 'license': new_license.to_dict()}), 201

@finance_bp.route('/licenses/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('finance:write')
def update_license(id):
    license_obj = License.query.get_or_404(id)
    data = request.get_json() or {}
    
    if 'license_number' in data and data['license_number']:
        new_lic_num = str(data['license_number']).strip()
        if new_lic_num != license_obj.license_number:
            conflict = License.query.filter_by(license_number=new_lic_num).first()
            if conflict and conflict.id != license_obj.id:
                return jsonify({'success': False, 'error': f'License number {new_lic_num} already exists.'}), 400
        license_obj.license_number = new_lic_num

    if 'name' in data and data['name']: license_obj.name = str(data['name']).strip()
    if 'category' in data and data['category']: license_obj.category = str(data['category']).strip()
    if 'notes' in data: license_obj.notes = str(data['notes']).strip()
    if 'annual_cost' in data:
        try: license_obj.annual_cost = float(data['annual_cost'])
        except (ValueError, TypeError): pass
        
    if 'vendor_id' in data and str(data['vendor_id']).isdigit():
        license_obj.vendor_id = int(data['vendor_id'])
        
    if 'expiry_date' in data and data['expiry_date']:
        try:
            license_obj.expiry_date = datetime.strptime(str(data['expiry_date'])[:10], '%Y-%m-%d').date()
            if license_obj.expiry_date >= date.today():
                license_obj.status = 'active'
            else:
                license_obj.status = 'expired'
        except (ValueError, TypeError):
            pass
            
    if 'status' in data:
        license_obj.status = str(data['status']).strip()

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to update license: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to update license'}), 500
    return jsonify({'success': True, 'message': 'License updated', 'license': license_obj.to_dict()})

@finance_bp.route('/licenses/<int:id>/renew', methods=['POST'])
@jwt_required()
@permission_required('finance:write')
def renew_license(id):
    license_obj = License.query.get_or_404(id)
    data = request.get_json() or {}
    
    duration_days = int(data.get('duration_days', 365))
    base_date = max(license_obj.expiry_date, date.today())
    new_expiry = base_date + timedelta(days=duration_days)
    
    license_obj.expiry_date = new_expiry
    license_obj.status = 'active'
    if 'annual_cost' in data:
        try: license_obj.annual_cost = float(data['annual_cost'])
        except (ValueError, TypeError): pass
        
    timestamp = datetime.utcnow().strftime('%Y-%m-%d %H:%M')
    renewal_note = f"[Renewed on {timestamp} for {duration_days} days until {new_expiry.isoformat()}]"
    license_obj.notes = f"{license_obj.notes or ''} {renewal_note}".strip()
    
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to renew license: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to renew license'}), 500
    return jsonify({
        'success': True,
        'message': f'License {license_obj.name} renewed until {new_expiry.isoformat()}',
        'license': license_obj.to_dict()
    })

@finance_bp.route('/licenses/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('finance:write')
def delete_license(id):
    license_obj = License.query.get_or_404(id)
    db.session.delete(license_obj)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to delete license: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to delete license'}), 500
    return jsonify({'success': True, 'message': f'License {license_obj.name} deleted'})

# ==============================================================================
# --- 9. Department Budgets ---
# ==============================================================================
@finance_bp.route('/budgets', methods=['GET'])
@jwt_required()
def get_department_budgets():
    today = date.today()
    first_of_month = date(today.year, today.month, 1)

    budgets = DepartmentBudget.query.all()
    results = []

    actual_spent = {}

    for b in budgets:
        spent = float(actual_spent.get(b.department, 0.0))
        allocated = float(b.monthly_allocated_budget or 0.0)
        variance = round(allocated - spent, 2)
        utilization = round((spent / allocated * 100.0), 1) if allocated > 0 else 0.0

        results.append({
            'department': b.department,
            'fiscal_year': b.fiscal_year,
            'monthly_allocated_budget': allocated,
            'actual_spent_mtd': spent,
            'variance': variance,
            'utilization_percent': utilization,
            'is_over_budget': spent > allocated
        })

    return jsonify(results)

@finance_bp.route('/budgets/<string:dept>', methods=['PUT'])
@jwt_required()
@permission_required('finance:write')
def set_department_budget(dept):
    data = request.get_json() or {}
    b = DepartmentBudget.query.filter_by(department=dept).first()
    if not b:
        b = DepartmentBudget(department=dept)
        db.session.add(b)
        
    if 'monthly_allocated_budget' in data:
        try: b.monthly_allocated_budget = float(data['monthly_allocated_budget'])
        except (ValueError, TypeError): pass
        
    if 'fiscal_year' in data: b.fiscal_year = str(data['fiscal_year']).strip()
    if 'notes' in data: b.notes = str(data['notes']).strip()
    
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': 'Database transaction failed'}), 500
    return jsonify({'success': True, 'budget': b.to_dict()})

# ==============================================================================
# --- 8. Operators & Monthly Remittance Collections (Accounts Department) ---
# ==============================================================================

def number_to_inr_words(amount):
    """Converts a numeric currency amount into Indian Rupee words format."""
    try:
        amount = round(float(amount), 2)
    except (ValueError, TypeError):
        return ""

    units = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine"]
    teens = ["Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
    tens = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]

    def convert_upto_thousand(n):
        res = []
        if n >= 100:
            res.append(units[n // 100] + " Hundred")
            n %= 100
        if 10 <= n <= 19:
            res.append(teens[n - 10])
        elif n >= 20:
            res.append(tens[n // 10] + (" " + units[n % 10] if n % 10 != 0 else ""))
        elif n > 0:
            res.append(units[n])
        return " ".join([x for x in res if x])

    integer_part = int(amount)
    paise_part = int(round((amount - integer_part) * 100))

    if integer_part == 0:
        words = "Zero Rupees"
    else:
        crores = integer_part // 10000000
        integer_part %= 10000000
        lakhs = integer_part // 100000
        integer_part %= 100000
        thousands = integer_part // 1000
        integer_part %= 1000
        hundreds_and_below = integer_part

        parts = []
        if crores:
            parts.append(convert_upto_thousand(crores) + " Crore")
        if lakhs:
            parts.append(convert_upto_thousand(lakhs) + " Lakh")
        if thousands:
            parts.append(convert_upto_thousand(thousands) + " Thousand")
        if hundreds_and_below:
            parts.append(convert_upto_thousand(hundreds_and_below))
        words = " ".join(parts) + " Rupees"

    if paise_part > 0:
        words += " and " + convert_upto_thousand(paise_part) + " Paise"

    return words + " Only"

@finance_bp.route('/operators', methods=['GET'])
@jwt_required()
def get_operators():
    status = request.args.get('status')
    search = request.args.get('search', '').strip().lower()
    partner_type = (request.args.get('partner_type') or request.args.get('type') or '').strip().lower()

    query = Operator.query.filter_by(is_deleted=False)
    if status:
        query = query.filter(Operator.status == status)
    
    operators = query.order_by(Operator.name.asc()).all()
    if partner_type:
        if partner_type == 'reseller':
            operators = [op for op in operators if (getattr(op, 'partner_type', '') == 'reseller' or (op.operator_code or '').upper().startswith('RES'))]
        elif partner_type == 'operator':
            operators = [op for op in operators if (getattr(op, 'partner_type', '') != 'reseller' and not (op.operator_code or '').upper().startswith('RES'))]

    if search:
        operators = [
            op for op in operators
            if search in (op.name or '').lower()
            or search in (op.operator_code or '').lower()
            or search in (op.area or '').lower()
            or search in (op.contact_person or '').lower()
            or search in (op.phone or '').lower()
        ]

    return jsonify([op.to_dict() for op in operators])

@finance_bp.route('/operators', methods=['POST'])
@jwt_required()
@permission_required('finance:write')
def create_operator():
    data = request.get_json() or {}
    name = (data.get('name') or '').strip()
    phone = (data.get('phone') or '').strip()

    if not name or not phone:
        return jsonify({'error': 'Name and phone number are required'}), 400

    code = (data.get('operator_code') or '').strip().upper()
    partner_type = (data.get('partner_type') or ('reseller' if code.startswith('RES') else 'operator')).strip().lower()
    if not code:
        count = Operator.query.count() + 1
        prefix = "RES" if partner_type == 'reseller' else "OPR"
        code = f"{prefix}-{datetime.utcnow().year}-{count:03d}"

    existing = Operator.query.filter_by(operator_code=code, is_deleted=False).first()
    if existing:
        return jsonify({'error': f"Code '{code}' already exists"}), 400

    operator = Operator(
        operator_code=code,
        name=name,
        contact_person=(data.get('contact_person') or '').strip(),
        phone=phone,
        partner_type=partner_type,
        area=(data.get('area') or '').strip(),
        monthly_amount=float(data.get('monthly_amount') or 0.0),
        bandwidth_speed=(data.get('bandwidth_speed') or '').strip(),
        due_day=int(data.get('due_day') or 10),
        status=data.get('status', 'active'),
        notes=(data.get('notes') or '').strip()
    )

    db.session.add(operator)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to create operator: {e}", exc_info=True)
        return jsonify({'error': 'Failed to create operator'}), 500
    return jsonify(operator.to_dict()), 201

@finance_bp.route('/operators/<int:id>', methods=['GET'])
@jwt_required()
def get_operator(id):
    operator = Operator.query.filter_by(id=id, is_deleted=False).first_or_404()
    remittances = OperatorRemittance.query.filter_by(operator_id=id, is_deleted=False).order_by(OperatorRemittance.payment_date.desc()).all()
    follow_ups = OperatorFollowUp.query.filter_by(operator_id=id, is_deleted=False).order_by(OperatorFollowUp.follow_up_date.desc()).all()
    
    return jsonify({
        'operator': operator.to_dict(),
        'remittances': [r.to_dict() for r in remittances],
        'follow_ups': [f.to_dict() for f in follow_ups]
    })

@finance_bp.route('/operators/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('finance:write')
def update_operator(id):
    operator = Operator.query.filter_by(id=id, is_deleted=False).first_or_404()
    data = request.get_json() or {}

    for field in ['name', 'phone', 'contact_person', 'partner_type', 'area', 'bandwidth_speed', 'status', 'notes']:
        if field in data:
            setattr(operator, field, str(data[field]).strip() if data[field] is not None else '')

    if 'monthly_amount' in data:
        try:
            operator.monthly_amount = float(data['monthly_amount'])
        except (ValueError, TypeError):
            pass

    if 'due_day' in data:
        try:
            operator.due_day = int(data['due_day'])
        except (ValueError, TypeError):
            pass

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to update operator: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update operator'}), 500
    return jsonify(operator.to_dict())

@finance_bp.route('/operators/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('finance:write')
def delete_operator(id):
    operator = Operator.query.filter_by(id=id, is_deleted=False).first_or_404()
    operator.is_deleted = True
    operator.deleted_at = datetime.utcnow()
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to delete operator: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete operator'}), 500
    return jsonify({'success': True, 'message': f"Operator '{operator.name}' deleted successfully"})

@finance_bp.route('/operator-remittances', methods=['GET'])
@jwt_required()
def get_operator_remittances():
    operator_id = request.args.get('operator_id')
    month = request.args.get('month')
    payment_mode = request.args.get('payment_mode')
    status = request.args.get('status')
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')
    search = request.args.get('search', '').strip().lower()

    query = OperatorRemittance.query.filter_by(is_deleted=False)

    if operator_id:
        try:
            query = query.filter(OperatorRemittance.operator_id == int(operator_id))
        except ValueError:
            pass

    if month:
        query = query.filter(OperatorRemittance.settlement_month == month.strip())

    if payment_mode:
        query = query.filter(OperatorRemittance.payment_mode == payment_mode.strip().lower())

    if status:
        query = query.filter(OperatorRemittance.status == status.strip().lower())

    if start_date:
        try:
            s_date = datetime.strptime(start_date, '%Y-%m-%d').date()
            query = query.filter(OperatorRemittance.payment_date >= s_date)
        except ValueError:
            pass

    if end_date:
        try:
            e_date = datetime.strptime(end_date, '%Y-%m-%d').date()
            query = query.filter(OperatorRemittance.payment_date <= e_date)
        except ValueError:
            pass

    remittances = query.order_by(OperatorRemittance.payment_date.desc(), OperatorRemittance.id.desc()).all()

    partner_type = (request.args.get('partner_type') or request.args.get('type') or '').strip().lower()
    if partner_type:
        if partner_type == 'reseller':
            remittances = [r for r in remittances if r.operator and (getattr(r.operator, 'partner_type', '') == 'reseller' or (r.operator.operator_code or '').upper().startswith('RES'))]
        elif partner_type == 'operator':
            remittances = [r for r in remittances if r.operator and (getattr(r.operator, 'partner_type', '') != 'reseller' and not (r.operator.operator_code or '').upper().startswith('RES'))]

    if search:
        remittances = [
            r for r in remittances
            if search in (r.receipt_number or '').lower()
            or search in (r.reference_number or '').lower()
            or search in (r.operator.name if r.operator else '').lower()
            or search in (r.operator.operator_code if r.operator else '').lower()
            or search in (r.operator.area if r.operator else '').lower()
            or search in (r.notes or '').lower()
            or search in (r.deposit_account or '').lower()
        ]

    return jsonify([r.to_dict() for r in remittances])

@finance_bp.route('/operator-remittances', methods=['POST'])
@finance_bp.route('/operator-payments', methods=['POST'])
@permission_required('finance:write')
def create_operator_remittance():
    """Manually add a monthly remittance from an operator (Accounts Department entry)."""
    data = request.get_json() or {}

    operator_id = data.get('operator_id')
    amount_raw = data.get('amount')
    settlement_month = (data.get('settlement_month') or '').strip()
    payment_mode = (data.get('payment_mode') or 'cash').strip().lower()
    payment_date_raw = data.get('payment_date')

    if not operator_id or amount_raw is None or not settlement_month:
        return jsonify({'error': 'Operator, Amount, and Settlement Month are required'}), 400

    try:
        amount = round(float(amount_raw), 2)
        if amount <= 0:
            return jsonify({'error': 'Amount must be a positive value'}), 400
    except (ValueError, TypeError):
        return jsonify({'error': 'Invalid numeric amount'}), 400

    operator = Operator.query.filter_by(id=int(operator_id), is_deleted=False).first()
    if not operator:
        return jsonify({'error': 'Selected operator does not exist'}), 404

    if payment_date_raw:
        try:
            payment_date = datetime.strptime(str(payment_date_raw)[:10], '%Y-%m-%d').date()
        except ValueError:
            return jsonify({'error': 'Invalid payment date format. Expected YYYY-MM-DD'}), 400
    else:
        payment_date = datetime.utcnow().date()

    cheque_date = None
    if data.get('cheque_date'):
        try:
            cheque_date = datetime.strptime(str(data['cheque_date'])[:10], '%Y-%m-%d').date()
        except ValueError:
            pass

    # Auto generate receipt number
    receipt_number = (data.get('receipt_number') or '').strip().upper()
    if not receipt_number:
        count = OperatorRemittance.query.count() + 1
        curr_year = datetime.utcnow().year
        is_res = (getattr(operator, 'partner_type', '') == 'reseller') or (operator.operator_code or '').upper().startswith('RES')
        prefix = 'RES-REC' if is_res else 'OPR-REC'
        receipt_number = f"{prefix}-{curr_year}-{count:04d}"

    # Default reference number if not specified
    ref_num = (data.get('reference_number') or '').strip()
    if not ref_num:
        if payment_mode == 'cash':
            ref_num = f"CSH-VCH-{int(datetime.utcnow().timestamp()) % 1000000:06d}"
        elif payment_mode == 'upi':
            ref_num = f"UPI-{int(datetime.utcnow().timestamp()) % 1000000:06d}"
        else:
            ref_num = f"REF-{int(datetime.utcnow().timestamp()) % 1000000:06d}"

    deposit_account = (data.get('deposit_account') or '').strip()

    cust_count_reported = None
    if data.get('customer_count_reported') is not None:
        try:
            cust_count_reported = int(data['customer_count_reported'])
            if cust_count_reported > 0 and cust_count_reported != operator.customer_count:
                operator.customer_count = cust_count_reported
        except (ValueError, TypeError):
            pass

    remittance = OperatorRemittance(
        receipt_number=receipt_number,
        operator_id=operator.id,
        settlement_month=settlement_month,
        amount=amount,
        payment_mode=payment_mode,
        payment_date=payment_date,
        reference_number=ref_num,
        cheque_date=cheque_date,
        cheque_bank=(data.get('cheque_bank') or '').strip(),
        deposit_account=deposit_account,
        received_by=(data.get('received_by') or 'Accounts Department').strip(),
        customer_count_reported=cust_count_reported,
        status=data.get('status', 'received'),
        notes=(data.get('notes') or '').strip()
    )

    db.session.add(remittance)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to record remittance: {e}", exc_info=True)
        return jsonify({'error': 'Failed to record remittance'}), 500

    # Trigger FIN_RESELLER_RECEIPT notification
    try:
        from app.services_notification import dispatch_event_notification
        clean_amount_str = f"{amount:,.2f}"
        cashier_name = (remittance.received_by or "Accounts Department").strip()
        ref_no = (remittance.utr_number or remittance.reference_number or data.get('utr_number') or data.get('reference_number') or "N/A").strip()
        rc_context = {
            "receipt_no": receipt_number,
            "receipt_number": receipt_number,
            "reseller_name": operator.name,
            "operator_name": cashier_name,
            "amount": clean_amount_str,
            "payment_mode": payment_mode.upper(),
            "ref_number": ref_no,
            "month_cycle": settlement_month,
            "month": settlement_month,
            "settlement_month": settlement_month,
            "phone": operator.phone or "",
            "details": f"Remittance payment of INR {clean_amount_str} recorded for {operator.name} for month {settlement_month} via {payment_mode.upper()}."
        }
        dispatch_event_notification(
            "FIN_RESELLER_RECEIPT",
            context=rc_context,
            reference_id=receipt_number,
            operator_name=cashier_name,
            async_dispatch=True
        )
    except Exception as notify_err:
        logger.warning(f"[Finance Notification Warning] FIN_RESELLER_RECEIPT notification failed: {notify_err}")

    return jsonify({
        'success': True,
        'message': f"Remittance of ₹{amount:,.2f} recorded for {operator.name}",
        'remittance': remittance.to_dict()
    }), 201

@finance_bp.route('/operator-remittances/<int:id>', methods=['GET'])
@jwt_required()
def get_operator_remittance(id):
    remittance = OperatorRemittance.query.filter_by(id=id, is_deleted=False).first_or_404()
    return jsonify(remittance.to_dict())

@finance_bp.route('/operator-remittances/<int:id>', methods=['PUT'])
@permission_required('finance:write')
def update_operator_remittance(id):
    remittance = OperatorRemittance.query.filter_by(id=id, is_deleted=False).first_or_404()
    data = request.get_json() or {}

    if 'amount' in data:
        try:
            amt = round(float(data['amount']), 2)
            if amt > 0:
                remittance.amount = amt
        except (ValueError, TypeError):
            pass

    if 'settlement_month' in data:
        remittance.settlement_month = str(data['settlement_month']).strip()

    if 'payment_mode' in data:
        remittance.payment_mode = str(data['payment_mode']).strip().lower()

    if 'payment_date' in data:
        try:
            remittance.payment_date = datetime.strptime(str(data['payment_date'])[:10], '%Y-%m-%d').date()
        except ValueError:
            pass

    for field in ['reference_number', 'cheque_bank', 'deposit_account', 'received_by', 'status', 'notes']:
        if field in data:
            setattr(remittance, field, str(data[field]).strip() if data[field] is not None else '')

    if 'cheque_date' in data and data['cheque_date']:
        try:
            remittance.cheque_date = datetime.strptime(str(data['cheque_date'])[:10], '%Y-%m-%d').date()
        except ValueError:
            remittance.cheque_date = None

    if 'customer_count_reported' in data and data['customer_count_reported'] is not None:
        try:
            remittance.customer_count_reported = int(data['customer_count_reported'])
        except (ValueError, TypeError):
            pass

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to update remittance: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update remittance'}), 500
    return jsonify({'success': True, 'remittance': remittance.to_dict()})

@finance_bp.route('/operator-remittances/<int:id>', methods=['DELETE'])
@permission_required('finance:write')
def delete_operator_remittance(id):
    remittance = OperatorRemittance.query.filter_by(id=id, is_deleted=False).first_or_404()
    remittance.is_deleted = True
    remittance.deleted_at = datetime.utcnow()
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to delete remittance: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete remittance'}), 500
    return jsonify({'success': True, 'message': f"Remittance record {remittance.receipt_number} deleted successfully"})

@finance_bp.route('/operator-remittances/stats', methods=['GET'])
@jwt_required()
def get_operator_remittance_stats():
    today = date.today()
    current_month_str = today.strftime('%Y-%m') # e.g. 2026-09

    active_remittances = OperatorRemittance.query.filter_by(is_deleted=False).all()
    active_operators = Operator.query.filter_by(is_deleted=False, status='active').all()

    total_operators_count = len(active_operators)
    total_subscribers_count = sum(op.customer_count for op in active_operators)
    lifetime_collections = sum(r.amount for r in active_remittances)

    # Current month stats
    month_remittances = [r for r in active_remittances if r.settlement_month == current_month_str or (r.payment_date and r.payment_date.strftime('%Y-%m') == current_month_str)]
    
    current_month_total = sum(r.amount for r in month_remittances)
    current_month_cash = sum(r.amount for r in month_remittances if (r.payment_mode or '').lower() == 'cash')
    current_month_upi = sum(r.amount for r in month_remittances if (r.payment_mode or '').lower() == 'upi')
    current_month_bank = sum(r.amount for r in month_remittances if (r.payment_mode or '').lower() in ['neft', 'rtgs', 'neft_rtgs', 'imps'])
    current_month_cheque = sum(r.amount for r in month_remittances if (r.payment_mode or '').lower() == 'cheque')
    current_month_digital = current_month_upi + current_month_bank

    # 6-Month Collections Trend
    month_names = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
    trend_labels = []
    trend_total_data = []
    trend_cash_data = []
    trend_digital_data = []

    for i in range(5, -1, -1):
        target_date = today - timedelta(days=i * 30)
        m_str = target_date.strftime('%Y-%m')
        m_label = f"{month_names[target_date.month - 1]} {str(target_date.year)[2:]}"
        trend_labels.append(m_label)

        m_rems = [r for r in active_remittances if r.settlement_month == m_str or (r.payment_date and r.payment_date.strftime('%Y-%m') == m_str)]
        m_tot = sum(r.amount for r in m_rems)
        m_cash = sum(r.amount for r in m_rems if (r.payment_mode or '').lower() == 'cash')
        m_dig = sum(r.amount for r in m_rems if (r.payment_mode or '').lower() != 'cash')

        trend_total_data.append(round(m_tot, 2))
        trend_cash_data.append(round(m_cash, 2))
        trend_digital_data.append(round(m_dig, 2))

    # Top operator contributors
    operator_contributions = []
    for op in active_operators:
        op_rems = [r for r in active_remittances if r.operator_id == op.id]
        tot = sum(r.amount for r in op_rems)
        operator_contributions.append({
            'id': op.id,
            'name': op.name,
            'code': op.operator_code,
            'area': op.area,
            'customer_count': op.customer_count,
            'total_remitted': round(tot, 2),
            'remittance_count': len(op_rems)
        })

    operator_contributions.sort(key=lambda x: x['total_remitted'], reverse=True)

    return jsonify({
        'current_month': current_month_str,
        'current_month_total': round(current_month_total, 2),
        'current_month_cash': round(current_month_cash, 2),
        'current_month_digital': round(current_month_digital, 2),
        'current_month_cheque': round(current_month_cheque, 2),
        'lifetime_collections': round(lifetime_collections, 2),
        'total_active_operators': total_operators_count,
        'total_operator_subscribers': total_subscribers_count,
        'trend': {
            'labels': trend_labels,
            'total': trend_total_data,
            'cash': trend_cash_data,
            'digital': trend_digital_data
        },
        'top_operators': operator_contributions[:6]
    })

@finance_bp.route('/operator-remittances/<int:id>/receipt', methods=['GET'])
@jwt_required()
def get_operator_receipt(id):
    """Returns official formatted Money Receipt Voucher payload for print layout."""
    remittance = OperatorRemittance.query.filter_by(id=id, is_deleted=False).first_or_404()
    operator = remittance.operator

    amount_words = number_to_inr_words(remittance.amount)

    return jsonify({
        'company': {
            'name': 'JOITEX TELECOM PRIVATE LIMITED',
            'brand_name': 'Joitex Fiber',
            'tagline': 'CONNECTING A BRIGHTER TOMORROW',
            'cin': 'U64200PN2021PTC199845',
            'gstin': '27AABCJ9821L1ZM',
            'pan': 'AABCJ9821L',
            'address': 'Office No 11, Upper Ground Floor, Ganesh Vishwa Society, Katraj - Kondhwa Rd, Gokul Nagar, Kondhwa Budruk, Pune, Maharashtra 411048',
            'phone': '+91 97300 02199',
            'email': 'info@joitex.com',
            'bank_name': 'HDFC Bank Ltd, Kondhwa Budruk Branch, Pune',
            'bank_account': '50200067891234',
            'bank_ifsc': 'HDFC0001234'
        },
        'remittance': remittance.to_dict(),
        'operator': operator.to_dict() if operator else None,
        'amount_in_words': amount_words,
        'generated_at': now_ist().strftime('%d-%b-%Y %I:%M %p')
    })

@finance_bp.route('/operator-remittances/<int:id>/receipt/pdf', methods=['GET'])
@jwt_required(optional=True)
def download_operator_remittance_receipt_pdf(id):
    """
    Generate and stream official vector A4 Money Receipt PDF for an operator remittance
    matching the on-screen digital stationery with 100% visual parity.
    """
    remittance = OperatorRemittance.query.filter_by(id=id, is_deleted=False).first_or_404()
    operator = remittance.operator

    try:
        from app.services_letterhead_pdf import generate_operator_remittance_receipt_html, render_letterhead_to_pdf
        receipt_html = generate_operator_remittance_receipt_html(remittance, operator)
        receipt_no = remittance.receipt_number or f"RES-REC-{remittance.id}"
        pdf_bytes = render_letterhead_to_pdf(receipt_html, orientation='portrait', title=f"Official_Payment_Receipt_{receipt_no}")

        clean_no = re.sub(r'[\/\\:\*\?"<>\|]', '_', receipt_no).strip()
        filename = f"Official_Payment_Receipt_{clean_no}.pdf"

        return send_file(
            io.BytesIO(pdf_bytes),
            mimetype='application/pdf',
            as_attachment=True,
            download_name=filename
        )
    except Exception as e:
        logger.error(f"[Finance Error] Failed to generate remittance receipt PDF for ID {id}: {e}", exc_info=True)
        return jsonify({'success': False, 'error': f"Failed to generate receipt PDF: {str(e)}"}), 500


# --- 9. Operator Monthly Bandwidth Billing & Collections Table Module ---
# ==============================================================================

@finance_bp.route('/operator-monthly-billing', methods=['GET'])
@jwt_required()
def get_operator_monthly_billing():
    """
    Returns the comprehensive list of ALL operators with their bandwidth billing,
    payment status, payment mode, transaction number, and follow-up notes for the specified month.
    """
    today = date.today()
    current_ym = today.strftime('%Y-%m') # e.g. 2026-09
    month = request.args.get('month', current_ym).strip()
    partner_type = (request.args.get('partner_type') or request.args.get('type') or '').strip().lower()
    status_filter = (request.args.get('status') or '').strip().lower() # all, paid, unpaid, overdue, partial
    search = (request.args.get('search') or '').strip().lower()

    # Query all active operators
    operators = Operator.query.filter_by(is_deleted=False).order_by(Operator.name.asc()).all()
    if partner_type:
        if partner_type == 'reseller':
            operators = [op for op in operators if (getattr(op, 'partner_type', '') == 'reseller' or (op.operator_code or '').upper().startswith('RES'))]
        elif partner_type == 'operator':
            operators = [op for op in operators if (getattr(op, 'partner_type', '') != 'reseller' and not (op.operator_code or '').upper().startswith('RES'))]

    # Query remittances for this month
    remittances = OperatorRemittance.query.filter_by(settlement_month=month, is_deleted=False).all()
    remittances_by_op = {}
    for r in remittances:
        remittances_by_op.setdefault(r.operator_id, []).append(r)

    # Query follow-ups for this month
    follow_ups = OperatorFollowUp.query.filter_by(billing_month=month, is_deleted=False).order_by(OperatorFollowUp.follow_up_date.desc()).all()
    follow_ups_by_op = {}
    for f in follow_ups:
        follow_ups_by_op.setdefault(f.operator_id, []).append(f)

    rows = []
    total_collected = 0.0
    total_billed = 0.0
    total_outstanding = 0.0
    count_paid = 0
    count_unpaid = 0
    count_partial = 0

    for op in operators:
        op_rems = remittances_by_op.get(op.id, [])
        # Sort payments descending by payment_date, then id
        op_rems.sort(key=lambda x: (x.payment_date or date.min, x.id), reverse=True)
        op_fus = follow_ups_by_op.get(op.id, [])

        paid_amount = round(sum(r.amount for r in op_rems), 2)
        target_billed = round(float(op.monthly_amount or 0.0), 2)
        billed_amount = target_billed if target_billed > 0 else paid_amount
        balance_due = max(0.0, round(billed_amount - paid_amount, 2)) if target_billed > 0 else 0.0

        if target_billed > 0:
            if paid_amount >= target_billed:
                pay_status = 'PAID'
                count_paid += 1
            elif paid_amount > 0:
                pay_status = 'PARTIAL'
                count_partial += 1
            else:
                pay_status = 'PENDING'
                count_unpaid += 1
        else:
            if paid_amount > 0:
                pay_status = 'PAID'
                count_paid += 1
            else:
                pay_status = 'PENDING'
                count_unpaid += 1

        total_collected += paid_amount
        total_billed += billed_amount
        total_outstanding += balance_due

        # Primary (latest) remittance for displaying Mode and Transaction #
        primary_rem = op_rems[0] if op_rems else None
        mode = primary_rem.payment_mode if primary_rem else None
        txn_no = primary_rem.reference_number if primary_rem else None

        latest_fu = op_fus[0] if op_fus else None

        row = {
            'operator_id': op.id,
            'operator_code': op.operator_code,
            'operator_name': op.name,
            'mobile_no': op.phone,
            'contact_person': op.contact_person,
            'operator_area': op.area or '',
            'bandwidth_speed': op.bandwidth_speed or '',
            'monthly_amount': target_billed,
            'month': month,
            'amount': paid_amount,
            'billed_amount': billed_amount,
            'paid_amount': paid_amount,
            'balance_due': balance_due,
            'payment_status': pay_status,
            'payment_mode': mode,
            'transaction_no': txn_no,
            'receipt_id': primary_rem.id if primary_rem else None,
            'receipt_number': primary_rem.receipt_number if primary_rem else None,
            'payment_date': primary_rem.payment_date.isoformat() if primary_rem and primary_rem.payment_date else None,
            'deposit_account': primary_rem.deposit_account if primary_rem else None,
            'due_day': op.due_day or 10,
            'payments_count': len(op_rems),
            'payments': [r.to_dict() for r in op_rems],
            'follow_ups_count': len(op_fus),
            'latest_follow_up': latest_fu.to_dict() if latest_fu else None
        }

        # Apply Filters
        if status_filter and status_filter != 'all':
            if status_filter in ['unpaid', 'pending', 'overdue'] and pay_status not in ['PENDING', 'UNPAID']:
                continue
            elif status_filter == 'paid' and pay_status != 'PAID':
                continue
            elif status_filter == 'partial' and pay_status != 'PARTIAL':
                continue

        if search:
            match_code = search in (op.operator_code or '').lower()
            match_name = search in (op.name or '').lower()
            match_contact = search in (op.contact_person or '').lower()
            match_phone = search in (op.phone or '').lower()
            match_txn = search in (txn_no or '').lower()
            # Also search inside all transaction reference numbers and receipt numbers
            match_payments = any(
                search in (p.reference_number or '').lower() or
                search in (p.receipt_number or '').lower() or
                search in (p.notes or '').lower()
                for p in op_rems
            )
            if not (match_code or match_name or match_contact or match_phone or match_txn or match_payments):
                continue

        rows.append(row)

    return jsonify({
        'month': month,
        'summary': {
            'total_operators': len(operators),
            'total_billed': round(total_billed, 2),
            'total_collected': round(total_collected, 2),
            'total_outstanding': round(total_outstanding, 2),
            'count_paid': count_paid,
            'count_unpaid': count_unpaid,
            'count_overdue': 0,
            'count_partial': count_partial,
            'filtered_count': len(rows)
        },
        'operators': rows,
        'items': rows
    })

@finance_bp.route('/operators/<int:id>/follow-ups', methods=['GET'])
@jwt_required()
def get_operator_follow_ups(id):
    """Returns chronological follow-up audit trail for an operator."""
    operator = Operator.query.filter_by(id=id, is_deleted=False).first_or_404()
    month = request.args.get('month')

    query = OperatorFollowUp.query.filter_by(operator_id=id, is_deleted=False)
    if month:
        query = query.filter_by(billing_month=month.strip())

    follow_ups = query.order_by(OperatorFollowUp.follow_up_date.desc(), OperatorFollowUp.id.desc()).all()
    return jsonify({
        'operator': {
            'id': operator.id,
            'name': operator.name,
            'operator_code': operator.operator_code,
            'phone': operator.phone,
            'area': operator.area,
            'monthly_amount': operator.monthly_amount or 0.0
        },
        'follow_ups': [f.to_dict() for f in follow_ups]
    })

@finance_bp.route('/operators/<int:id>/follow-ups', methods=['POST'])
@jwt_required()
@permission_required('finance:write')
def create_operator_follow_up(id):
    """Records a new follow-up call, note, or Promise-To-Pay commitment for an operator."""
    operator = Operator.query.filter_by(id=id, is_deleted=False).first_or_404()
    data = request.get_json() or {}

    notes = (data.get('notes') or '').strip()
    if not notes:
        return jsonify({'error': 'Follow-up notes/remarks are required'}), 400

    month = (data.get('billing_month') or date.today().strftime('%Y-%m')).strip()
    call_status = (data.get('call_status') or 'promised_to_pay').strip()

    promised_date = None
    if data.get('promised_date'):
        try:
            promised_date = datetime.strptime(str(data['promised_date'])[:10], '%Y-%m-%d').date()
        except ValueError:
            pass

    follow_up = OperatorFollowUp(
        operator_id=operator.id,
        billing_month=month,
        follow_up_date=datetime.utcnow(),
        contact_person=(data.get('contact_person') or operator.contact_person or '').strip(),
        contact_phone=(data.get('contact_phone') or operator.phone or '').strip(),
        call_status=call_status,
        promised_date=promised_date,
        notes=notes,
        recorded_by=(data.get('recorded_by') or 'Accounts Officer').strip()
    )

    db.session.add(follow_up)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to record follow-up: {e}", exc_info=True)
        return jsonify({'error': 'Failed to record follow-up'}), 500

    return jsonify({
        'success': True,
        'message': f"Follow-up note recorded for {operator.name}",
        'follow_up': follow_up.to_dict()
    }), 201

@finance_bp.route('/operator-quick-pay', methods=['POST'])
@jwt_required()
@permission_required('finance:write')
def operator_quick_pay():
    """
    Settle an operator's monthly bandwidth bill with instant receipt generation.
    Supports Cash, UPI, NEFT/RTGS, and Cheque payment modes.
    """
    data = request.get_json() or {}

    operator_id = data.get('operator_id')
    month = (data.get('month') or data.get('settlement_month') or '').strip()
    amount_raw = data.get('amount')
    payment_mode = (data.get('payment_mode') or 'cash').strip().lower()
    transaction_no = (data.get('transaction_no') or data.get('reference_number') or '').strip()

    if not operator_id or not month or amount_raw is None:
        return jsonify({'error': 'Operator, Month, and Amount are required'}), 400

    operator = Operator.query.filter_by(id=int(operator_id), is_deleted=False).first()
    if not operator:
        return jsonify({'error': 'Operator not found'}), 404

    try:
        amount = round(float(amount_raw), 2)
        if amount <= 0:
            return jsonify({'error': 'Payment amount must be greater than zero'}), 400
    except (ValueError, TypeError):
        return jsonify({'error': 'Invalid numeric amount'}), 400

    payment_date_raw = data.get('payment_date') or date.today().isoformat()
    try:
        payment_date = datetime.strptime(str(payment_date_raw)[:10], '%Y-%m-%d').date()
    except ValueError:
        payment_date = date.today()

    # Generate receipt number
    curr_year = datetime.utcnow().year
    count = OperatorRemittance.query.count() + 1
    receipt_number = f"OPR-REC-{curr_year}-{count:04d}"

    # Auto generate transaction ref if not provided
    if not transaction_no:
        ts = int(datetime.utcnow().timestamp()) % 1000000
        if payment_mode == 'cash':
            transaction_no = f"CSH-VCH-{ts:06d}"
        elif payment_mode == 'upi':
            transaction_no = f"UPI-{ts:06d}"
        elif payment_mode in ['neft', 'rtgs', 'neft_rtgs']:
            transaction_no = f"NEFT-{ts:06d}"
        elif payment_mode == 'cheque':
            transaction_no = f"CHQ-{ts:06d}"
        else:
            transaction_no = f"TXN-{ts:06d}"

    cheque_date = None
    if data.get('cheque_date'):
        try:
            cheque_date = datetime.strptime(str(data['cheque_date'])[:10], '%Y-%m-%d').date()
        except ValueError:
            pass

    deposit_account = (data.get('deposit_account') or '').strip()
    if not deposit_account:
        deposit_account = 'Cash Counter / Cash Drawer' if payment_mode == 'cash' else 'HDFC Main Operating A/c (..9012)'

    remittance = OperatorRemittance(
        receipt_number=receipt_number,
        operator_id=operator.id,
        settlement_month=month,
        amount=amount,
        payment_mode=payment_mode,
        payment_date=payment_date,
        reference_number=transaction_no,
        cheque_date=cheque_date,
        cheque_bank=(data.get('cheque_bank') or '').strip(),
        deposit_account=deposit_account,
        received_by=(data.get('received_by') or 'Accounts Officer').strip(),
        status='received',
        notes=(data.get('notes') or f"Monthly bandwidth payment for {month} via {payment_mode.upper()}").strip()
    )

    db.session.add(remittance)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to process quick-pay: {e}", exc_info=True)
        return jsonify({'error': 'Failed to process payment'}), 500

    return jsonify({
        'success': True,
        'message': f"Payment of ₹{amount:,.2f} recorded successfully for {operator.name}",
        'remittance': remittance.to_dict(),
        'receipt_id': remittance.id
    }), 201


# =============================================================================
# COMPANY'S OWN CUSTOMER (RETAIL / DIRECT SUBSCRIBER) ENDPOINTS
# =============================================================================

def ensure_company_customer_seed():
    """Per Rule 7: Zero synthetic seed baseline maintained."""
    pass


@finance_bp.route('/company-customers', methods=['GET'])
def get_company_customers():
    """List company own customers with filtering and search."""
    ensure_company_customer_seed()
    search = request.args.get('search', '').strip().lower()
    paid_status = request.args.get('paid_status', 'all').strip().upper()
    status_filter = request.args.get('status', 'all').strip().upper()
    lco_param = request.args.get('lco', 'all').strip()

    query = CompanyCustomer.query.filter_by(is_deleted=False)

    if paid_status and paid_status != 'ALL':
        if paid_status in ['PAID', 'YES']:
            query = query.filter(CompanyCustomer.paid_status == 'PAID')
        elif paid_status in ['NOT PAID', 'NOT_PAID', 'UNPAID', 'NO']:
            query = query.filter(CompanyCustomer.paid_status != 'PAID')

    if status_filter and status_filter != 'ALL':
        query = query.filter(CompanyCustomer.status == status_filter)

    if lco_param and lco_param.upper() != 'ALL':
        query = query.filter(CompanyCustomer.reseller_lco_name.ilike(f"%{lco_param}%"))

    customers = query.order_by(CompanyCustomer.id.asc()).all()

    results = []
    sr = 1
    for c in customers:
        if search:
            match_fields = [
                c.username or '',
                c.customer_name or '',
                c.phone or '',
                c.mac_id or '',
                c.plan_name or '',
                c.reseller_lco_name or '',
                c.created_from or '',
                c.transaction_no or ''
            ]
            if not any(search in f.lower() for f in match_fields):
                continue

        d = c.to_dict()
        d['sr_no'] = sr
        sr += 1
        results.append(d)

    return jsonify({
        'success': True,
        'count': len(results),
        'customers': results
    })


@finance_bp.route('/company-customers', methods=['POST'])
@jwt_required()
@permission_required('finance:write')
def create_company_customer():
    """Register a new direct / company customer."""
    data = request.json or {}
    username = (data.get('username') or data.get('customer_id') or '').strip()
    customer_name = (data.get('customer_name') or data.get('name') or '').strip()
    phone = (data.get('phone') or '').strip()
    plan_name = (data.get('plan_name') or data.get('plan') or 'Default').strip()
    area = (data.get('area') or data.get('created_from') or 'Main Zone').strip()
    connection_type = (data.get('connection_type') or 'Fiber FTTH').strip()

    if not customer_name:
        return jsonify({'success': False, 'error': 'Customer Name is required.'}), 400
    if not phone:
        return jsonify({'success': False, 'error': 'Phone number is required.'}), 400
    if not plan_name:
        return jsonify({'success': False, 'error': 'Plan name is required.'}), 400

    if not username:
        username = f"CUST-{random.randint(1000, 9999)}"

    # Check username uniqueness
    existing = CompanyCustomer.query.filter_by(username=username, is_deleted=False).first()
    if existing:
        if data.get('username') or data.get('customer_id'):
            return jsonify({'success': False, 'error': f"Customer ID '{username}' already exists. Please choose another."}), 400
        else:
            username = f"{username}-{random.randint(10, 99)}"

    def parse_date(v, default=None):
        if not v: return default
        try:
            return datetime.strptime(str(v)[:10], '%Y-%m-%d').date()
        except ValueError:
            return default

    create_dt = parse_date(data.get('create_date'), default=date.today())
    act_dt = parse_date(data.get('activation_date'), default=date.today())
    exp_dt = parse_date(data.get('expiry_date'), default=None)
    if not exp_dt and act_dt:
        exp_dt = act_dt + timedelta(days=30)

    try:
        amount = float(data.get('total_amount', data.get('monthly_amount', 799.0)))
    except (ValueError, TypeError):
        amount = 799.0

    paid_status = (data.get('paid_status') or 'NOT PAID').strip().upper()
    if paid_status not in ['PAID', 'NOT PAID']:
        paid_status = 'NOT PAID'

    new_customer = CompanyCustomer(
        username=username,
        customer_name=customer_name,
        phone=phone,
        status=(data.get('status') or 'ACTIVE').strip().upper(),
        mac_id=(data.get('mac_id') or '').strip().upper() or None,
        plan_name=plan_name,
        create_date=create_dt,
        activation_date=act_dt,
        expiry_date=exp_dt,
        created_from=area,
        reseller_lco_name=(data.get('reseller_lco_name') or 'Company Own (Direct)').strip(),
        area=area,
        connection_type=connection_type,
        total_amount=amount,
        paid_status=paid_status,
        payment_mode=(data.get('payment_mode') or '').strip().upper() or None,
        transaction_no=(data.get('transaction_no') or '').strip() or None,
        notes=(data.get('notes') or '').strip()
    )

    db.session.add(new_customer)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to create customer: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to create customer'}), 500

    return jsonify({
        'success': True,
        'message': f"Customer '{customer_name}' ({username}) registered successfully.",
        'customer': new_customer.to_dict()
    }), 201


@finance_bp.route('/company-customers/<int:id>', methods=['GET'])
def get_company_customer_detail(id):
    """Get single company customer details."""
    c = CompanyCustomer.query.filter_by(id=id, is_deleted=False).first_or_404()
    return jsonify({
        'success': True,
        'customer': c.to_dict()
    })


@finance_bp.route('/company-customers/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('finance:write')
def update_company_customer(id):
    """Update company customer details."""
    c = CompanyCustomer.query.filter_by(id=id, is_deleted=False).first_or_404()
    data = request.json or {}

    if 'customer_name' in data:
        c.customer_name = str(data['customer_name']).strip()
    elif 'name' in data:
        c.customer_name = str(data['name']).strip()

    if 'customer_id' in data and str(data['customer_id']).strip():
        new_username = str(data['customer_id']).strip()
        if new_username != c.username:
            dup = CompanyCustomer.query.filter(CompanyCustomer.username == new_username, CompanyCustomer.id != id, CompanyCustomer.is_deleted == False).first()
            if not dup:
                c.username = new_username
    elif 'username' in data and str(data['username']).strip():
        new_username = str(data['username']).strip()
        if new_username != c.username:
            dup = CompanyCustomer.query.filter(CompanyCustomer.username == new_username, CompanyCustomer.id != id, CompanyCustomer.is_deleted == False).first()
            if not dup:
                c.username = new_username

    if 'phone' in data:
        c.phone = str(data['phone']).strip()
    if 'status' in data:
        c.status = str(data['status']).strip().upper()
    if 'mac_id' in data:
        c.mac_id = str(data['mac_id']).strip().upper()
    if 'plan_name' in data:
        c.plan_name = str(data['plan_name']).strip()
    elif 'plan' in data:
        c.plan_name = str(data['plan']).strip()
    if 'area' in data:
        c.area = str(data['area']).strip()
        c.created_from = c.area
    elif 'created_from' in data:
        c.created_from = str(data['created_from']).strip()
        c.area = c.created_from
    if 'connection_type' in data:
        c.connection_type = str(data['connection_type']).strip()
    if 'reseller_lco_name' in data:
        c.reseller_lco_name = str(data['reseller_lco_name']).strip()
    if 'total_amount' in data:
        try: c.total_amount = float(data['total_amount'])
        except (ValueError, TypeError): pass
    elif 'monthly_amount' in data:
        try: c.total_amount = float(data['monthly_amount'])
        except (ValueError, TypeError): pass
    if 'paid_status' in data:
        c.paid_status = str(data['paid_status']).strip().upper()
    if 'payment_mode' in data:
        c.payment_mode = str(data['payment_mode']).strip().upper()
    if 'transaction_no' in data:
        c.transaction_no = str(data['transaction_no']).strip()
    if 'expiry_date' in data and data['expiry_date']:
        try: c.expiry_date = datetime.strptime(str(data['expiry_date'])[:10], '%Y-%m-%d').date()
        except ValueError: pass
    if 'activation_date' in data and data['activation_date']:
        try: c.activation_date = datetime.strptime(str(data['activation_date'])[:10], '%Y-%m-%d').date()
        except ValueError: pass
    if 'notes' in data:
        c.notes = str(data['notes']).strip()

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to update customer: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to update customer'}), 500
    return jsonify({
        'success': True,
        'message': f"Customer '{c.username}' updated successfully.",
        'customer': c.to_dict()
    })


@finance_bp.route('/company-customers/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('finance:write')
def delete_company_customer(id):
    """Soft delete company customer."""
    c = CompanyCustomer.query.filter_by(id=id, is_deleted=False).first_or_404()
    c.is_deleted = True
    c.deleted_at = datetime.utcnow()
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to delete customer: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to delete customer'}), 500
    return jsonify({
        'success': True,
        'message': f"Customer '{c.username}' removed successfully."
    })


def process_customer_payment_record(customer, data):
    """Core logic to record customer payment, create receipt and update cycle."""
    today = date.today()
    payment_mode = (data.get('payment_mode') or 'UPI').strip().upper()
    transaction_no = (data.get('transaction_no') or data.get('reference_number') or '').strip()
    if not transaction_no:
        ts = int(datetime.utcnow().timestamp()) % 1000000
        transaction_no = f"{payment_mode[:3]}-{ts:06d}"

    def parse_date(v):
        if not v: return None
        try:
            return datetime.strptime(str(v)[:10], '%Y-%m-%d').date()
        except ValueError:
            return None

    req_act = parse_date(data.get('activation_date'))
    req_exp = parse_date(data.get('expiry_date'))

    try:
        validity_days = int(data.get('validity_days', 30))
    except (ValueError, TypeError):
        validity_days = 30

    if req_act:
        new_act = req_act
    else:
        if customer.expiry_date and customer.expiry_date >= today:
            new_act = customer.expiry_date
        else:
            new_act = today

    if req_exp:
        new_exp = req_exp
    else:
        new_exp = new_act + timedelta(days=validity_days)

    try:
        amount = float(data.get('amount') or data.get('total_amount') or customer.total_amount or 0.0)
    except (ValueError, TypeError):
        amount = float(customer.total_amount or 0.0)

    month = (data.get('month') or data.get('settlement_month') or today.strftime('%Y-%m')).strip()

    curr_year = datetime.utcnow().year
    count = CompanyCustomerPayment.query.count() + 1
    receipt_number = f"CUST-REC-{curr_year}-{count:04d}"

    payment = CompanyCustomerPayment(
        receipt_number=receipt_number,
        customer_id=customer.id,
        settlement_month=month,
        amount=amount,
        payment_mode=payment_mode,
        payment_date=today,
        reference_number=transaction_no,
        validity_days=validity_days,
        extended_expiry=new_exp,
        received_by=(data.get('received_by') or 'Accounts Officer').strip(),
        status='received',
        notes=(data.get('notes') or data.get('remarks') or f"Monthly recharge for {month} via {payment_mode}").strip()
    )
    db.session.add(payment)

    customer.activation_date = new_act
    customer.expiry_date = new_exp
    customer.status = 'ACTIVE'
    customer.paid_status = 'PAID'
    customer.payment_mode = payment_mode
    customer.transaction_no = transaction_no
    if amount > 0:
        customer.total_amount = amount

    recharge_info = f"[Recharge on {today.isoformat()}: Active {new_act.isoformat()} to {new_exp.isoformat()} via {payment_mode} ref {transaction_no} receipt {receipt_number}]"
    if data.get('notes') or data.get('remarks'):
        recharge_info += f" - {str(data.get('notes') or data.get('remarks')).strip()}"

    customer.notes = (customer.notes + ' ' if customer.notes else '') + recharge_info
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to process customer payment record: {e}", exc_info=True)
        raise e

    return payment, customer


@finance_bp.route('/company-customers/<int:id>/pay', methods=['POST'])
@jwt_required()
@permission_required('finance:write')
def record_company_customer_pay(id):
    """Record customer recharge payment and issue official receipt."""
    c = CompanyCustomer.query.filter_by(id=id, is_deleted=False).first_or_404()
    data = request.json or {}
    payment, customer = process_customer_payment_record(c, data)
    return jsonify({
        'success': True,
        'message': f"Payment of ₹{payment.amount:,.2f} recorded for {customer.username}. Receipt #{payment.receipt_number} generated.",
        'customer': customer.to_dict(),
        'payment': payment.to_dict(),
        'receipt_id': payment.id
    })


@finance_bp.route('/company-customers/recharge', methods=['POST'])
@finance_bp.route('/customer-payments', methods=['POST'])
@jwt_required()
@permission_required('finance:write')
def record_customer_payment():
    """Universal customer payment / recharge creation endpoint."""
    data = request.json or {}
    cust_id = data.get('customer_id')
    if not cust_id:
        return jsonify({'success': False, 'error': 'Customer ID is required'}), 400

    c = CompanyCustomer.query.filter_by(id=int(cust_id), is_deleted=False).first()
    if not c:
        return jsonify({'success': False, 'error': 'Customer not found'}), 404

    payment, customer = process_customer_payment_record(c, data)
    return jsonify({
        'success': True,
        'message': f"Payment of ₹{payment.amount:,.2f} recorded for {customer.username}. Receipt #{payment.receipt_number} generated.",
        'customer': customer.to_dict(),
        'payment': payment.to_dict(),
        'remittance': payment.to_dict(),
        'receipt_id': payment.id
    }), 201


@finance_bp.route('/customer-payments', methods=['GET'])
def get_customer_payments():
    """List customer payment receipts history."""
    month = request.args.get('month')
    search = request.args.get('search', '').strip().lower()
    mode = (request.args.get('payment_mode') or '').strip().upper()
    cust_id = request.args.get('customer_id')

    query = CompanyCustomerPayment.query.filter_by(is_deleted=False)
    if cust_id:
        query = query.filter_by(customer_id=int(cust_id))
    if month:
        query = query.filter_by(settlement_month=month)
    if mode:
        query = query.filter(CompanyCustomerPayment.payment_mode.ilike(mode))

    payments = query.order_by(CompanyCustomerPayment.payment_date.desc(), CompanyCustomerPayment.id.desc()).all()

    results = []
    for p in payments:
        if search:
            code = (p.customer.username or '').lower() if p.customer else ''
            name = (p.customer.customer_name or '').lower() if p.customer else ''
            ref = (p.reference_number or '').lower()
            rec = (p.receipt_number or '').lower()
            if search not in code and search not in name and search not in ref and search not in rec:
                continue
        results.append(p.to_dict())

    return jsonify(results)


@finance_bp.route('/customer-payments/<int:id>', methods=['GET'])
def get_customer_payment(id):
    """Retrieve single customer payment record."""
    p = CompanyCustomerPayment.query.filter_by(id=id, is_deleted=False).first_or_404()
    return jsonify(p.to_dict())


@finance_bp.route('/customer-payments/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('finance:write')
def update_customer_payment(id):
    """Edit customer payment receipt."""
    p = CompanyCustomerPayment.query.filter_by(id=id, is_deleted=False).first_or_404()
    data = request.json or {}

    if 'amount' in data:
        try:
            amt = round(float(data['amount']), 2)
            if amt > 0: p.amount = amt
        except (ValueError, TypeError): pass

    if 'payment_mode' in data: p.payment_mode = str(data['payment_mode']).strip().upper()
    if 'reference_number' in data: p.reference_number = str(data['reference_number']).strip()
    if 'received_by' in data: p.received_by = str(data['received_by']).strip()
    if 'notes' in data: p.notes = str(data['notes']).strip()
    if 'payment_date' in data and data['payment_date']:
        try: p.payment_date = datetime.strptime(str(data['payment_date'])[:10], '%Y-%m-%d').date()
        except ValueError: pass

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to update customer payment: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to update payment'}), 500
    return jsonify({'success': True, 'payment': p.to_dict(), 'message': 'Payment record updated successfully'})


@finance_bp.route('/customer-payments/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('finance:write')
def delete_customer_payment(id):
    """Soft-delete customer payment record."""
    p = CompanyCustomerPayment.query.filter_by(id=id, is_deleted=False).first_or_404()
    p.is_deleted = True
    p.deleted_at = datetime.utcnow()
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to delete customer payment: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to delete payment'}), 500
    return jsonify({'success': True, 'message': f"Receipt {p.receipt_number} deleted successfully"})


@finance_bp.route('/customer-payments/<int:id>/receipt', methods=['GET'])
def get_customer_receipt(id):
    """Returns official formatted Money Receipt Voucher payload for print layout."""
    payment = CompanyCustomerPayment.query.filter_by(id=id, is_deleted=False).first_or_404()
    customer = payment.customer
    amount_words = number_to_inr_words(payment.amount)

    return jsonify({
        'company': {
            'name': 'JOITEX TELECOM PRIVATE LIMITED',
            'brand_name': 'Joitex Fiber',
            'tagline': 'CONNECTING A BRIGHTER TOMORROW',
            'cin': 'U64200PN2021PTC199845',
            'gstin': '27AABCJ9821L1ZM',
            'pan': 'AABCJ9821L',
            'address': 'Office No 11, Upper Ground Floor, Ganesh Vishwa Society, Katraj - Kondhwa Rd, Gokul Nagar, Kondhwa Budruk, Pune, Maharashtra 411048',
            'phone': '+91 97300 02199',
            'email': 'info@joitex.com',
            'bank_name': 'HDFC Bank Ltd, Kondhwa Budruk Branch, Pune',
            'bank_account': '50200067891234',
            'bank_ifsc': 'HDFC0001234'
        },
        'remittance': payment.to_dict(),
        'operator': {
            'name': customer.customer_name if customer else 'Retail Customer',
            'operator_code': customer.username if customer else 'CUST',
            'contact_person': customer.customer_name if customer else '',
            'phone': customer.phone if customer else '',
            'area': customer.area if customer else ''
        } if customer else None,
        'customer': customer.to_dict() if customer else None,
        'amount_in_words': amount_words,
        'generated_at': now_ist().strftime('%d-%b-%Y %I:%M %p')
    })


@finance_bp.route('/customer-payments/<int:id>/receipt/pdf', methods=['GET'])
@jwt_required(optional=True)
def download_customer_payment_receipt_pdf(id):
    """
    Generate and stream official vector A4 Money Receipt PDF for customer payment
    matching the on-screen digital stationery with 100% visual parity.
    """
    payment = CompanyCustomerPayment.query.filter_by(id=id, is_deleted=False).first_or_404()
    customer = payment.customer

    try:
        from app.services_letterhead_pdf import generate_customer_payment_receipt_html, render_letterhead_to_pdf
        receipt_html = generate_customer_payment_receipt_html(payment, customer)
        receipt_no = payment.receipt_number or f"CUST-REC-{payment.id}"
        pdf_bytes = render_letterhead_to_pdf(receipt_html, orientation='portrait', title=f"Official_Payment_Receipt_{receipt_no}")

        clean_no = re.sub(r'[\/\:\*\?"<>\|]', '_', receipt_no).strip()
        filename = f"Official_Payment_Receipt_{clean_no}.pdf"

        return send_file(
            io.BytesIO(pdf_bytes),
            mimetype='application/pdf',
            as_attachment=True,
            download_name=filename
        )
    except Exception as e:
        logger.error(f"[Finance Error] Failed to generate customer receipt PDF for ID {id}: {e}", exc_info=True)
        return jsonify({'success': False, 'error': f"Failed to generate receipt PDF: {str(e)}"}), 500


@finance_bp.route('/customer-monthly-billing', methods=['GET'])
def get_customer_monthly_billing():
    """
    Returns the comprehensive list of ALL customers with their monthly subscription billing,
    payment status, payment mode, transaction number, and validity for the specified month.
    """
    today = date.today()
    current_ym = today.strftime('%Y-%m')
    month = request.args.get('month', current_ym).strip()
    status_filter = (request.args.get('status') or '').strip().lower()
    search = (request.args.get('search') or '').strip().lower()
    mode_filter = (request.args.get('payment_mode') or '').strip().upper()

    customers = CompanyCustomer.query.filter_by(is_deleted=False).order_by(CompanyCustomer.customer_name.asc()).all()

    payments = CompanyCustomerPayment.query.filter_by(settlement_month=month, is_deleted=False).all()
    payments_by_cust = {}
    for p in payments:
        payments_by_cust.setdefault(p.customer_id, []).append(p)

    follow_ups = CompanyCustomerFollowUp.query.filter_by(is_deleted=False).order_by(CompanyCustomerFollowUp.follow_up_date.desc()).all()
    follow_ups_by_cust = {}
    for f in follow_ups:
        follow_ups_by_cust.setdefault(f.customer_id, []).append(f)

    rows = []
    total_collected = 0.0
    total_billed = 0.0
    count_paid = 0
    count_unpaid = 0

    for c in customers:
        c_payments = payments_by_cust.get(c.id, [])
        c_fus = follow_ups_by_cust.get(c.id, [])
        paid_amount = round(sum(p.amount for p in c_payments), 2)
        primary_pay = c_payments[0] if c_payments else None

        fee = float(c.total_amount or 0.0)
        total_billed += fee

        is_paid = False
        if paid_amount > 0:
            is_paid = True
        elif (c.paid_status or '').upper() == 'PAID' and c.expiry_date and c.expiry_date.strftime('%Y-%m') >= month:
            is_paid = True
            if paid_amount == 0:
                paid_amount = fee

        if is_paid:
            pay_status = 'PAID'
            count_paid += 1
            total_collected += paid_amount
        else:
            pay_status = 'PENDING'
            count_unpaid += 1

        mode = primary_pay.payment_mode if primary_pay else (c.payment_mode if is_paid else None)
        txn_no = primary_pay.reference_number if primary_pay else (c.transaction_no if is_paid else None)
        pay_date = primary_pay.payment_date.isoformat() if primary_pay and primary_pay.payment_date else (c.activation_date.isoformat() if (is_paid and c.activation_date) else None)

        row = {
            'operator_id': c.id,
            'customer_id': c.id,
            'operator_code': c.username,
            'customer_code': c.username,
            'operator_name': c.customer_name,
            'customer_name': c.customer_name,
            'mobile_no': c.phone,
            'contact_person': c.customer_name,
            'operator_area': c.area or c.created_from or '',
            'area': c.area or c.created_from or '',
            'plan_name': c.plan_name,
            'bandwidth_speed': c.plan_name,
            'connection_type': c.connection_type or 'Fiber FTTH',
            'static_ip': getattr(c, 'static_ip', '') or '',
            'ccr_name': getattr(c, 'ccr_name', '') or '',
            'month': month,
            'amount': paid_amount if is_paid else fee,
            'billed_amount': fee,
            'paid_amount': paid_amount,
            'monthly_amount': fee,
            'payment_status': pay_status,
            'payment_mode': mode,
            'transaction_no': txn_no,
            'payment_date': pay_date,
            'expiry_date': c.expiry_date.isoformat() if c.expiry_date else '-',
            'status': c.status or 'ACTIVE',
            'latest_follow_up': c_fus[0].to_dict() if c_fus else None,
            'follow_ups_count': len(c_fus)
        }
        rows.append(row)

    summary = {
        'total_operators': len(customers),
        'total_customers': len(customers),
        'total_billed': round(total_billed, 2),
        'total_collected': round(total_collected, 2),
        'total_outstanding': round(max(0.0, total_billed - total_collected), 2),
        'count_paid': count_paid,
        'count_unpaid': count_unpaid
    }

    return jsonify({
        'success': True,
        'month': month,
        'summary': summary,
        'operators': rows,
        'customers': rows
    })


@finance_bp.route('/company-customers/<int:id>/follow-ups', methods=['GET', 'POST'])
@jwt_required()
@permission_required('finance:write')
def handle_company_customer_follow_ups(id):
    """Get or log follow-up call notes for company customer."""
    c = CompanyCustomer.query.filter_by(id=id, is_deleted=False).first_or_404()

    if request.method == 'GET':
        fus = CompanyCustomerFollowUp.query.filter_by(customer_id=c.id, is_deleted=False)\
            .order_by(CompanyCustomerFollowUp.created_at.desc()).all()
        return jsonify({
            'success': True,
            'customer': c.to_dict(),
            'follow_ups': [f.to_dict() for f in fus]
        })

    data = request.json or {}
    notes = (data.get('notes') or '').strip()
    if not notes:
        return jsonify({'success': False, 'error': 'Follow-up remarks / notes are required.'}), 400

    ptp_date = None
    if data.get('promised_date'):
        try:
            ptp_date = datetime.strptime(str(data['promised_date'])[:10], '%Y-%m-%d').date()
        except ValueError:
            pass

    fu = CompanyCustomerFollowUp(
        customer_id=c.id,
        call_status=(data.get('call_status') or 'promised_to_pay').strip(),
        promised_date=ptp_date,
        notes=notes,
        recorded_by=(data.get('recorded_by') or 'Finance Officer').strip()
    )
    db.session.add(fu)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to log customer follow-up: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to log follow-up'}), 500

    return jsonify({
        'success': True,
        'message': 'Follow-up note logged successfully.',
        'follow_up': fu.to_dict()
    }), 201


@finance_bp.route('/company-customers/stats', methods=['GET'])
def get_company_customer_stats():
    """Summary metrics for company customers."""
    customers = CompanyCustomer.query.filter_by(is_deleted=False).all()
    total_cust = len(customers)
    total_billed = sum(c.total_amount or 0.0 for c in customers)
    paid_cust = [c for c in customers if c.paid_status == 'PAID']
    unpaid_cust = [c for c in customers if c.paid_status != 'PAID']

    total_collected = sum(c.total_amount or 0.0 for c in paid_cust)
    total_outstanding = sum(c.total_amount or 0.0 for c in unpaid_cust)

    active_count = sum(1 for c in customers if c.status == 'ACTIVE')
    expired_count = sum(1 for c in customers if c.status == 'EXPIRED')

    return jsonify({
        'success': True,
        'stats': {
            'total_customers': total_cust,
            'total_billed': total_billed,
            'total_collected': total_collected,
            'total_outstanding': total_outstanding,
            'paid_count': len(paid_cust),
            'unpaid_count': len(unpaid_cust),
            'active_count': active_count,
            'expired_count': expired_count
        }
    })


# =============================================================================
# STATIC IP BILLING & COLLECTIONS (FINANCE MODULE)
# =============================================================================

def is_customer_static_ip(alloc):
    """
    Check if an IPAllocation represents a Customer Static IP for Finance billing,
    strictly distinguishing it from hardware devices (MikroTik CCR, Switch, OLT, Server)
    and network infrastructure/NAT sub-pools.
    """
    if not alloc:
        return False

    dev_type = (getattr(alloc, 'device_type', None) or '').strip().lower()

    # 1. Non-customer hardware types to strictly exclude
    hardware_types = (
        'mikrotik ccr', 'mikrotik', 'switch', 'olt', 'server', 'router',
        'firewall', 'storage', 'infrastructure', 'core network', 'nat',
        'cctv', 'voip', 'hardware', 'device', 'access point', 'ap'
    )
    if dev_type in hardware_types:
        return False

    # 2. Customer-specific device types to always include
    customer_types = (
        'customer', 'customer static ip', 'broadband', 'subscriber',
        'client', 'customer broadband', 'static ip'
    )
    if dev_type in customer_types:
        return True

    # 3. Check sub-pool purpose if assigned to a sub-pool
    sub_pool = getattr(alloc, 'sub_pool', None)
    if sub_pool:
        purpose = (getattr(sub_pool, 'purpose', None) or '').strip().lower()
        sub_name = (getattr(sub_pool, 'name', None) or '').strip().lower()

        # Strictly exclude non-customer purposes: NAT, Management, Infrastructure, CCTV, VoIP, etc.
        non_cust_indicators = (
            'nat', 'natting', 'management', 'infra', 'core network',
            'server', 'switch', 'olt', 'cctv', 'voip'
        )
        if any(ind in purpose for ind in non_cust_indicators) or any(ind in sub_name for ind in ('natting', 'nat')):
            return False

        # If sub-pool explicitly designates customer broadband / static
        if any(ind in purpose for ind in ('customer', 'broadband', 'static')):
            return True

    # 4. Check parent pool type
    parent_pool = getattr(alloc, 'pool', None)
    if parent_pool:
        pool_type = (getattr(parent_pool, 'type', None) or '').strip().lower()
        if pool_type in ('management', 'infra', 'infrastructure', 'nat'):
            return False

    # 5. Check if linked to an active CompanyCustomer in Finance
    try:
        from app.models_finance import CompanyCustomer
        if CompanyCustomer.query.filter_by(static_ip=alloc.ip_address, is_deleted=False).first():
            return True
    except Exception:
        pass

    # 6. Fallback: Must have customer identification (customer_name or customer_phone or amount > 0 or expiry_date)
    # AND must NOT have an assigned hardware device type
    has_customer_info = bool(alloc.customer_name or alloc.customer_phone or (alloc.amount and alloc.amount > 0) or alloc.expiry_date)
    if has_customer_info and not dev_type:
        return True

    return False


@finance_bp.route('/static-ip-allocations', methods=['GET'])
@jwt_required()
def get_static_ip_allocations():
    """
    Retrieve only customer assigned/allocated static and broadband IPs for finance collection.
    Hardware devices (MikroTik CCR, Switch, OLT, Server) and NAT/Infrastructure sub-pools
    are strictly excluded.
    """
    search = request.args.get('search', '').strip().lower()
    status_filter = request.args.get('status', 'all').strip().lower() # all, active, expiring_soon, expired

    # Accountants see only assigned Customer Static IPs
    raw_allocations = IPAllocation.query.filter(
        IPAllocation.status.in_(['active', 'reserved'])
    ).order_by(IPAllocation.ip_address.asc()).all()

    allocations = [a for a in raw_allocations if is_customer_static_ip(a)]

    today = date.today()
    results = []
    total_billed_rate = 0.0
    active_validity_count = 0
    expired_count = 0
    expiring_soon_count = 0

    for alloc in allocations:
        # Check validity date
        validity_date = alloc.expiry_date.date() if alloc.expiry_date else None
        validity_status = 'NO_VALIDITY'
        days_remaining = None
        is_expired = False

        if validity_date:
            days_remaining = (validity_date - today).days
            if days_remaining < 0:
                validity_status = 'EXPIRED'
                is_expired = True
                expired_count += 1
            elif days_remaining <= 7:
                validity_status = 'EXPIRING_SOON'
                expiring_soon_count += 1
            else:
                validity_status = 'ACTIVE'
                active_validity_count += 1
        else:
            validity_status = 'NO_VALIDITY'

        # Filter by status if requested
        if status_filter == 'active' and validity_status != 'ACTIVE':
            continue
        if status_filter == 'expiring_soon' and validity_status != 'EXPIRING_SOON':
            continue
        if status_filter == 'expired' and validity_status != 'EXPIRED':
            continue

        # Search filter
        c_name = alloc.customer_name or alloc.assigned_to or ''
        c_phone = alloc.customer_phone or ''
        ip_str = alloc.ip_address or ''
        if search:
            if search not in c_name.lower() and search not in c_phone.lower() and search not in ip_str.lower():
                continue

        # Last payment record
        last_payment = StaticIPPayment.query.filter_by(
            allocation_id=alloc.id, is_deleted=False
        ).order_by(StaticIPPayment.created_at.desc()).first()

        rate = alloc.amount or 0.0
        total_billed_rate += rate

        results.append({
            'id': alloc.id,
            'ip_address': alloc.ip_address,
            'customer_name': c_name or 'Broadband Subscriber',
            'customer_phone': c_phone,
            'device_type': alloc.device_type or 'Customer',
            'pool_name': alloc.pool.name if alloc.pool else 'Default Pool',
            'amount': rate,
            'validity_date': validity_date.isoformat() if validity_date else None,
            'validity_status': validity_status,
            'days_remaining': days_remaining,
            'is_expired': is_expired,
            'ccr_name': getattr(alloc, 'ccr_name', None) or getattr(alloc, 'nas_address', None) or '',
            'sub_pool_name': alloc.sub_pool.name if getattr(alloc, 'sub_pool', None) else '',
            'total_validity_days': max(1, (validity_date - alloc.assigned_at.date()).days) if (validity_date and getattr(alloc, 'assigned_at', None)) else None,
            'description': alloc.description or '',
            'status': alloc.status,
            'last_payment': last_payment.to_dict() if last_payment else None
        })

    # Calculate MTD collections for Static IPs
    first_of_month = today.replace(day=1)
    mtd_payments = StaticIPPayment.query.filter(
        StaticIPPayment.payment_date >= first_of_month,
        StaticIPPayment.is_deleted == False
    ).all()
    mtd_total = sum(p.amount or 0.0 for p in mtd_payments)

    return jsonify({
        'success': True,
        'allocations': results,
        'summary': {
            'total_assigned': len(allocations),
            'filtered_count': len(results),
            'active_validity_count': active_validity_count,
            'expiring_soon_count': expiring_soon_count,
            'expired_count': expired_count,
            'total_rate': round(total_billed_rate, 2),
            'total_collected_mtd': round(mtd_total, 2)
        }
    })


@finance_bp.route('/ip-allocations/<int:id>/validity', methods=['PUT'])
@jwt_required()
@permission_required('finance:write')
def update_ip_validity(id):
    """
    Accountant updates the validity date of an assigned IP.
    Accountant cannot assign new IPs; they can only adjust the validity date of already assigned IPs.
    """
    alloc = IPAllocation.query.get_or_404(id)
    data = request.get_json() or {}

    validity_date_raw = data.get('validity_date')
    if not validity_date_raw:
        return jsonify({'error': 'Validity date (YYYY-MM-DD) is required'}), 400

    try:
        new_validity = datetime.strptime(str(validity_date_raw)[:10], '%Y-%m-%d')
    except ValueError:
        return jsonify({'error': 'Invalid date format. Expected YYYY-MM-DD'}), 400

    alloc.expiry_date = new_validity

    if 'amount' in data and data['amount'] is not None:
        try:
            alloc.amount = round(float(data['amount']), 2)
        except (ValueError, TypeError):
            pass

    if 'customer_phone' in data:
        alloc.customer_phone = str(data['customer_phone']).strip()

    if data.get('notes'):
        existing_desc = alloc.description or ''
        alloc.description = f"{existing_desc}\n[Validity updated to {new_validity.strftime('%Y-%m-%d')}]: {data['notes']}".strip()

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to update IP validity: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to update IP validity'}), 500

    return jsonify({
        'success': True,
        'message': f"Validity date for IP {alloc.ip_address} updated to {new_validity.strftime('%Y-%m-%d')}",
        'allocation': alloc.to_dict()
    })


@finance_bp.route('/ip-collections/record-payment', methods=['POST'])
@jwt_required()
@permission_required('finance:write')
def record_static_ip_payment():
    """
    Accountant collects / records payment for an assigned static IP.
    Optionally extends validity date by X months or to a custom date.
    """
    data = request.get_json() or {}
    allocation_id = data.get('allocation_id')
    amount_raw = data.get('amount')

    if not allocation_id:
        return jsonify({'error': 'Assigned IP Allocation is required'}), 400

    alloc = IPAllocation.query.get_or_404(allocation_id)

    try:
        amount = round(float(amount_raw), 2)
        if amount <= 0:
            return jsonify({'error': 'Payment amount must be greater than zero'}), 400
    except (ValueError, TypeError):
        return jsonify({'error': 'Invalid numeric amount'}), 400

    payment_mode = (data.get('payment_mode') or 'cash').strip().lower()
    ref_no = (data.get('reference_number') or '').strip()
    notes = (data.get('notes') or '').strip()
    received_by = (data.get('received_by') or 'Accountant').strip()

    # Payment date
    payment_date = date.today()
    if data.get('payment_date'):
        try:
            payment_date = datetime.strptime(str(data['payment_date'])[:10], '%Y-%m-%d').date()
        except ValueError:
            payment_date = date.today()

    # Previous validity
    prev_validity = alloc.expiry_date.date() if alloc.expiry_date else None

    # Handle validity extension
    new_validity_date = None
    ext_months = data.get('validity_months')

    if data.get('new_validity_date'):
        try:
            new_validity_date = datetime.strptime(str(data['new_validity_date'])[:10], '%Y-%m-%d').date()
        except ValueError:
            new_validity_date = None
    elif ext_months:
        try:
            m = int(ext_months)
            base_date = prev_validity if (prev_validity and prev_validity >= payment_date) else payment_date
            month = base_date.month - 1 + m
            year = base_date.year + month // 12
            month = month % 12 + 1
            day = min(base_date.day, 28)
            new_validity_date = date(year, month, day)
        except Exception:
            new_validity_date = None

    if new_validity_date:
        alloc.expiry_date = datetime.combine(new_validity_date, datetime.min.time())

    # Generate receipt number: IP-REC-YYYY-XXXX
    year = payment_date.year
    prefix = f"IP-REC-{year}-"
    last_receipt = StaticIPPayment.query.filter(
        StaticIPPayment.receipt_number.like(f"{prefix}%")
    ).order_by(StaticIPPayment.id.desc()).first()

    if last_receipt and last_receipt.receipt_number:
        try:
            last_seq = int(last_receipt.receipt_number.split('-')[-1])
            receipt_no = f"{prefix}{last_seq + 1:04d}"
        except ValueError:
            receipt_no = f"{prefix}{random.randint(1000, 9999)}"
    else:
        receipt_no = f"{prefix}0001"

    payment = StaticIPPayment(
        receipt_number=receipt_no,
        allocation_id=alloc.id,
        ip_address=alloc.ip_address,
        customer_name=alloc.customer_name or alloc.assigned_to or 'Broadband Subscriber',
        customer_phone=alloc.customer_phone or '',
        amount=amount,
        payment_mode=payment_mode,
        reference_number=ref_no,
        payment_date=payment_date,
        previous_validity=prev_validity,
        extended_validity=new_validity_date,
        validity_months=int(ext_months) if ext_months else 1,
        notes=notes,
        received_by=received_by
    )
    db.session.add(payment)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to record static IP payment: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to record IP payment'}), 500

    return jsonify({
        'success': True,
        'message': f"Payment of ₹{amount:,.2f} recorded successfully (Receipt #{receipt_no})",
        'payment': payment.to_dict(),
        'allocation': alloc.to_dict()
    }), 201


@finance_bp.route('/ip-collections/payments', methods=['GET'])
@jwt_required()
def get_static_ip_payments():
    """Retrieve all static IP payment receipts for audit and accounting."""
    payments = StaticIPPayment.query.filter_by(
        is_deleted=False
    ).order_by(StaticIPPayment.payment_date.desc(), StaticIPPayment.id.desc()).all()
    return jsonify([p.to_dict() for p in payments])


@finance_bp.route('/ip-collections/payments/<int:id>/receipt', methods=['GET'])
@jwt_required()
def get_static_ip_receipt(id):
    """Returns official formatted Money Receipt Voucher payload for static IP payment."""
    payment = StaticIPPayment.query.filter_by(id=id, is_deleted=False).first_or_404()
    amount_words = number_to_inr_words(payment.amount)

    return jsonify({
        'company': {
            'name': 'JOITEX TELECOM PRIVATE LIMITED',
            'brand_name': 'Joitex Fiber',
            'tagline': 'CONNECTING A BRIGHTER TOMORROW',
            'cin': 'U64200PN2021PTC199845',
            'gstin': '27AABCJ9821L1ZM',
            'pan': 'AABCJ9821L',
            'address': 'Office No 11, Upper Ground Floor, Ganesh Vishwa Society, Katraj - Kondhwa Rd, Gokul Nagar, Kondhwa Budruk, Pune, Maharashtra 411048',
            'phone': '+91 97300 02199',
            'email': 'info@joitex.com',
            'bank_name': 'HDFC Bank Ltd, Kondhwa Budruk Branch, Pune',
            'bank_account': '50200067891234',
            'bank_ifsc': 'HDFC0001234'
        },
        'payment': payment.to_dict(),
        'amount_in_words': amount_words,
        'generated_at': now_ist().strftime('%d-%b-%Y %I:%M %p')
    })


@finance_bp.route('/ip-collections/payments/<int:id>/receipt/pdf', methods=['GET'])
@finance_bp.route('/static-ip-payments/<int:id>/receipt/pdf', methods=['GET'])
@jwt_required(optional=True)
def download_static_ip_payment_receipt_pdf(id):
    """
    Generate and stream official vector A4 Money Receipt PDF for static IP payment
    matching the on-screen digital stationery with 100% visual parity.
    """
    payment = StaticIPPayment.query.filter_by(id=id, is_deleted=False).first_or_404()

    try:
        from app.services_letterhead_pdf import generate_static_ip_payment_receipt_html, render_letterhead_to_pdf
        receipt_html = generate_static_ip_payment_receipt_html(payment)
        receipt_no = payment.receipt_number or f"IP-REC-{payment.id}"
        pdf_bytes = render_letterhead_to_pdf(receipt_html, orientation='portrait', title=f"Official_Payment_Receipt_{receipt_no}")

        clean_no = re.sub(r'[\/\:\*\?"<>\|]', '_', receipt_no).strip()
        filename = f"Official_Payment_Receipt_{clean_no}.pdf"

        return send_file(
            io.BytesIO(pdf_bytes),
            mimetype='application/pdf',
            as_attachment=True,
            download_name=filename
        )
    except Exception as e:
        logger.error(f"[Finance Error] Failed to generate static IP receipt PDF for ID {id}: {e}", exc_info=True)
        return jsonify({'success': False, 'error': f"Failed to generate receipt PDF: {str(e)}"}), 500


@finance_bp.route('/ip-collections/payments/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('finance:write')
def update_static_ip_payment(id):
    """
    Edit an existing Static IP payment transaction record.
    Strictly follows Rule 13 (Universal Edit & Delete Operations) and Rule 8 (Uniform IST).
    """
    payment = StaticIPPayment.query.filter_by(id=id, is_deleted=False).first_or_404()
    data = request.get_json() or {}

    if 'amount' in data:
        try:
            amt = round(float(data['amount']), 2)
            if amt <= 0:
                return jsonify({'success': False, 'error': 'Payment amount must be greater than zero'}), 400
            payment.amount = amt
        except (ValueError, TypeError):
            return jsonify({'success': False, 'error': 'Invalid numeric amount'}), 400

    if 'payment_mode' in data and data['payment_mode']:
        payment.payment_mode = str(data['payment_mode']).strip().lower()

    if 'reference_number' in data:
        payment.reference_number = str(data['reference_number'] or '').strip()

    if 'received_by' in data and data['received_by']:
        payment.received_by = str(data['received_by']).strip()

    if 'notes' in data:
        payment.notes = str(data['notes'] or '').strip()

    if data.get('payment_date'):
        try:
            payment.payment_date = datetime.strptime(str(data['payment_date'])[:10], '%Y-%m-%d').date()
        except ValueError:
            pass

    # Handle extended validity modification
    if 'extended_validity' in data and data['extended_validity']:
        try:
            new_ext = datetime.strptime(str(data['extended_validity'])[:10], '%Y-%m-%d').date()
            payment.extended_validity = new_ext
            if payment.allocation_id:
                alloc = db.session.get(IPAllocation, payment.allocation_id)
                if alloc:
                    alloc.expiry_date = datetime.combine(new_ext, datetime.min.time())
        except ValueError:
            pass

    try:
        db.session.commit()
        user_id = get_jwt_identity()
        user = db.session.get(User, user_id) if user_id else None
        user_name = user.name if (user and user.name) else (user.email if user else 'System Admin')
        log_audit(
            user_id=user_id,
            user_name=user_name,
            action='UPDATE',
            module='FINANCE_IP_COLLECTION',
            record_id=payment.id,
            new_val={
                'receipt_number': payment.receipt_number,
                'ip_address': payment.ip_address,
                'amount': payment.amount,
                'extended_validity': str(payment.extended_validity) if payment.extended_validity else None
            }
        )
        return jsonify({
            'success': True,
            'message': f"Payment receipt #{payment.receipt_number} updated successfully.",
            'payment': payment.to_dict()
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to update Static IP payment #{id}: {e}", exc_info=True)
        return jsonify({'success': False, 'error': f"Failed to update payment: {str(e)}"}), 500


@finance_bp.route('/ip-collections/payments/<int:id>', methods=['DELETE'])
@finance_bp.route('/ip-collections/payments/<int:id>/revert', methods=['POST'])
@jwt_required()
@permission_required('finance:write')
def revert_static_ip_payment(id):
    """
    Revert / delete a Static IP payment transaction and safely restore
    the allocation's validity date to its previous state.
    """
    payment = StaticIPPayment.query.filter_by(id=id, is_deleted=False).first_or_404()
    user_id = get_jwt_identity()

    restored_validity = None
    if payment.allocation_id:
        alloc = db.session.get(IPAllocation, payment.allocation_id)
        if alloc:
            alloc_exp_date = alloc.expiry_date.date() if alloc.expiry_date else None
            # If the allocation's expiry date matches this payment's extended validity, roll it back
            if payment.extended_validity and alloc_exp_date == payment.extended_validity:
                if payment.previous_validity:
                    alloc.expiry_date = datetime.combine(payment.previous_validity, datetime.min.time())
                    restored_validity = payment.previous_validity.strftime('%Y-%m-%d')
                else:
                    # Find previous non-deleted payment for this allocation
                    prev_pay = StaticIPPayment.query.filter(
                        StaticIPPayment.allocation_id == payment.allocation_id,
                        StaticIPPayment.id != payment.id,
                        StaticIPPayment.is_deleted == False
                    ).order_by(StaticIPPayment.payment_date.desc(), StaticIPPayment.id.desc()).first()
                    if prev_pay and prev_pay.extended_validity:
                        alloc.expiry_date = datetime.combine(prev_pay.extended_validity, datetime.min.time())
                        restored_validity = prev_pay.extended_validity.strftime('%Y-%m-%d')
                    else:
                        alloc.expiry_date = None
                        restored_validity = "Unset"

    payment.is_deleted = True
    payment.deleted_at = now_ist()

    try:
        db.session.commit()
        user = db.session.get(User, user_id) if user_id else None
        user_name = user.name if (user and user.name) else (user.email if user else 'System Admin')
        log_audit(
            user_id=user_id,
            user_name=user_name,
            action='REVERT',
            module='FINANCE_IP_COLLECTION',
            record_id=payment.id,
            old_val={
                'receipt_number': payment.receipt_number,
                'ip_address': payment.ip_address,
                'amount': payment.amount
            },
            new_val={
                'is_deleted': True,
                'restored_validity': restored_validity
            }
        )
        msg = f"Payment receipt #{payment.receipt_number} reverted successfully."
        if restored_validity:
            msg += f" Allocation validity safely restored to {restored_validity}."
        return jsonify({
            'success': True,
            'message': msg,
            'restored_validity': restored_validity
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to revert Static IP payment #{id}: {e}", exc_info=True)
        return jsonify({'success': False, 'error': f"Failed to revert payment: {str(e)}"}), 500


@finance_bp.route('/ip-collections/allocations/<int:id>/history', methods=['GET'])
@jwt_required()
def get_static_ip_allocation_payment_history(id):
    """
    Retrieve full lifetime payment history and receipt ledger for a specific static IP allocation.
    """
    alloc = IPAllocation.query.get_or_404(id)

    payments = StaticIPPayment.query.filter(
        (StaticIPPayment.allocation_id == alloc.id) | (StaticIPPayment.ip_address == alloc.ip_address),
        StaticIPPayment.is_deleted == False
    ).order_by(StaticIPPayment.payment_date.desc(), StaticIPPayment.id.desc()).all()

    total_collected = sum(p.amount for p in payments if p.amount)

    return jsonify({
        'success': True,
        'allocation': alloc.to_dict(),
        'payments': [p.to_dict() for p in payments],
        'total_collected': round(total_collected, 2),
        'payments_count': len(payments)
    })


# -------------------------------------------------------------------------
# Static IP Expiry Notices & Automated Reminders (FIN_STATIC_IP_EXPIRY)
# -------------------------------------------------------------------------

@finance_bp.route('/ip-collections/<int:id>/send-expiry-notice', methods=['POST'])
@jwt_required()
@permission_required('finance:write')
def send_static_ip_expiry_notice(id):
    """
    Dispatch or preview a Static IP validity expiry notice for an assigned IP allocation.
    Supports preview/manual sharing (mode=prepare) or direct delivery via configured channels.
    """
    alloc = IPAllocation.query.get_or_404(id)
    data = request.get_json(silent=True) or {}
    mode = (data.get('mode') or request.args.get('mode', '')).strip().lower()

    identity = get_jwt_identity()
    user = User.query.filter_by(id=int(identity)).first() if (isinstance(identity, int) or (isinstance(identity, str) and str(identity).isdigit())) else User.query.filter_by(email=str(identity)).first()
    operator_name = user.name if user and user.name else "Finance Team"
    operator_id = user.id if user else None

    today = date.today()
    validity_date = alloc.expiry_date.date() if alloc.expiry_date else None
    days_left = (validity_date - today).days if validity_date else 0
    if days_left < 0:
        expiry_status = 'EXPIRED'
    elif days_left <= 7:
        expiry_status = 'EXPIRING_SOON'
    else:
        expiry_status = 'ACTIVE'

    customer_name = alloc.customer_name or alloc.assigned_to or "Broadband Subscriber"
    static_ip = alloc.ip_address or "N/A"
    ccr_name = getattr(alloc, 'ccr_name', None) or getattr(alloc, 'nas_address', None) or "MikroTik Gateway"
    expiry_date_str = validity_date.strftime('%d-%m-%Y') if validity_date else "Not Configured"
    amt_str = f"{alloc.amount:,.2f}" if alloc.amount else "0.00"
    phone_val = alloc.customer_phone or ""

    context = {
        "customer_name": customer_name,
        "static_ip": static_ip,
        "ccr_name": ccr_name,
        "expiry_date": expiry_date_str,
        "days_left": days_left,
        "expiry_status": expiry_status,
        "amount": amt_str,
        "phone": phone_val,
        "timestamp_ist": now_ist().strftime("%d-%m-%Y %H:%M IST")
    }

    from app.services_notification import prepare_manual_share, dispatch_event_notification

    if mode in ('prepare', 'preview', 'manual') or request.args.get('prepare') == 'true':
        share_payload = prepare_manual_share(
            event_key="FIN_STATIC_IP_EXPIRY",
            context=context,
            target_phone=phone_val,
            operator_name=operator_name
        )
        return jsonify({
            'success': True,
            'mode': 'prepare',
            'allocation_id': alloc.id,
            'context': context,
            'share_payload': share_payload
        }), 200

    result = dispatch_event_notification(
        event_key="FIN_STATIC_IP_EXPIRY",
        context=context,
        reference_id=f"IP-{alloc.id}",
        operator_id=operator_id,
        operator_name=operator_name,
        force=True
    )

    return jsonify({
        'success': True,
        'message': f"Expiry notice dispatched for Static IP {static_ip} ({customer_name})",
        'allocation_id': alloc.id,
        'context': context,
        'dispatch_result': result
    }), 200


@finance_bp.route('/ip-collections/check-expiries', methods=['POST'])
@jwt_required()
@permission_required('finance:write')
def check_static_ip_expiries():
    """
    Scan assigned static IP allocations and trigger FIN_STATIC_IP_EXPIRY notifications
    for all accounts expiring within the threshold window (default: 7 days) or already expired.
    """
    data = request.get_json(silent=True) or {}
    days_threshold = int(data.get('days') or request.args.get('days', 7))
    dry_run = bool(data.get('dry_run') or request.args.get('dry_run') == 'true')

    identity = get_jwt_identity()
    user = User.query.filter_by(id=int(identity)).first() if (isinstance(identity, int) or (isinstance(identity, str) and str(identity).isdigit())) else User.query.filter_by(email=str(identity)).first()
    operator_name = user.name if user and user.name else "Finance Automation"
    operator_id = user.id if user else None

    today = date.today()

    raw_allocations = IPAllocation.query.filter(
        IPAllocation.status.in_(['active', 'reserved']),
        IPAllocation.expiry_date.isnot(None)
    ).all()
    allocations = [a for a in raw_allocations if is_customer_static_ip(a)]

    from app.services_notification import dispatch_event_notification

    expiring_items = []
    dispatched_count = 0

    for alloc in allocations:
        val_date = alloc.expiry_date.date() if alloc.expiry_date else None
        if not val_date:
            continue
        days_left = (val_date - today).days
        if days_left <= days_threshold:
            item_info = {
                'id': alloc.id,
                'ip_address': alloc.ip_address,
                'customer_name': alloc.customer_name or alloc.assigned_to or 'Broadband Subscriber',
                'customer_phone': alloc.customer_phone or '',
                'expiry_date': val_date.strftime('%d-%m-%Y'),
                'days_left': days_left,
                'expiry_status': 'EXPIRED' if days_left < 0 else 'EXPIRING_SOON'
            }
            expiring_items.append(item_info)

            if not dry_run:
                ctx = {
                    "customer_name": item_info['customer_name'],
                    "static_ip": alloc.ip_address,
                    "ccr_name": getattr(alloc, 'ccr_name', None) or getattr(alloc, 'nas_address', None) or "MikroTik Gateway",
                    "expiry_date": item_info['expiry_date'],
                    "days_left": days_left,
                    "expiry_status": item_info['expiry_status'],
                    "amount": f"{alloc.amount:,.2f}" if alloc.amount else "0.00",
                    "phone": alloc.customer_phone or '',
                    "timestamp_ist": now_ist().strftime("%d-%m-%Y %H:%M IST")
                }
                try:
                    dispatch_event_notification(
                        event_key="FIN_STATIC_IP_EXPIRY",
                        context=ctx,
                        reference_id=f"IP-{alloc.id}",
                        operator_id=operator_id,
                        operator_name=operator_name
                    )
                    dispatched_count += 1
                except Exception as d_err:
                    logger.warning(f"Failed to dispatch expiry notice for IP {alloc.id}: {d_err}")

    return jsonify({
        'success': True,
        'dry_run': dry_run,
        'days_threshold': days_threshold,
        'scanned_total': len(allocations),
        'expiring_count': len(expiring_items),
        'dispatched_count': dispatched_count,
        'expiring_allocations': expiring_items
    }), 200


# ==============================================================================
# --- COMPANY EXPENSES & DISBURSEMENTS MANAGEMENT ---
# ==============================================================================

def generate_expense_voucher_no(category, expense_date):
    """
    Generate sequential collision-proof voucher number based on category prefix:
    - office_rent -> RNT-YYYY-XXXX
    - mobile_recharge / sim_recharge -> SIM-YYYY-XXXX
    - electricity_bill / electricity_utility -> POW-YYYY-XXXX
    - vehicle_fuel / fuel_travel -> FUL-YYYY-XXXX
    - office_tea / tea_pantry -> TEA-YYYY-XXXX
    - fiber_rent -> FBR-YYYY-XXXX
    - bandwidth / internet_bandwidth -> BND-YYYY-XXXX
    - ott_iptv -> OTT-YYYY-XXXX
    - advertisement / marketing -> ADV-YYYY-XXXX
    - salary -> SAL-YYYY-XXXX
    - general / other -> EXP-YYYY-XXXX
    """
    year = expense_date.year if expense_date else today_ist().year
    cat_lower = (category or '').strip().lower()

    category_code_map = {
        'salary': 'SAL',
        'sim_recharge': 'SIM',
        'mobile_recharge': 'SIM',
        'office_rent': 'RNT',
        'electricity_bill': 'POW',
        'electricity_utility': 'POW',
        'vehicle_fuel': 'FUL',
        'fuel_travel': 'FUL',
        'office_tea': 'TEA',
        'tea_pantry': 'TEA',
        'fiber_rent': 'FBR',
        'bandwidth': 'BND',
        'internet_bandwidth': 'BND',
        'telecom_services': 'TEL',
        'telecom': 'TEL',
        'ott_iptv': 'OTT',
        'advertisement': 'ADV',
        'marketing': 'ADV'
    }
    prefix_code = category_code_map.get(cat_lower, 'EXP')
    prefix = f"{prefix_code}-{year}-"

    rows = db.session.query(CompanyExpense.voucher_no).filter(
        CompanyExpense.voucher_no.like(f"{prefix}%")
    ).all()
    max_seq = 0
    for row in rows:
        vno = row[0] if row else None
        if vno and vno.startswith(prefix):
            suffix = vno[len(prefix):]
            if suffix.isdigit():
                val = int(suffix)
                if val > max_seq:
                    max_seq = val
    next_seq = max_seq + 1
    candidate = f"{prefix}{next_seq:04d}"
    while CompanyExpense.query.filter_by(voucher_no=candidate).first():
        next_seq += 1
        candidate = f"{prefix}{next_seq:04d}"

    return candidate


def get_expense_commitment_key(item):
    """
    Derives an authoritative commitment signature for recurring operational overheads.
    Identifies the underlying financial obligation (Payee + Title / SIM / Employee)
    independent of volatile expense categorization (e.g. office_rent vs maintenance).
    This ensures re-categorizing an overhead in subsequent months never creates phantom duplicates.
    """
    if not item:
        return ('', '')
    if isinstance(item, dict):
        sim = (item.get('sim_number') or '').strip()
        if sim:
            return ('sim', sim)
        emp_id = item.get('employee_id')
        title = (item.get('title') or '').strip().lower()
        paid_to = (item.get('paid_to') or '').strip().lower()
        if emp_id:
            return ('emp', str(emp_id), title or paid_to)
        return ('commitment', paid_to, title)

    sim = (getattr(item, 'sim_number', None) or '').strip()
    if sim:
        return ('sim', sim)
    emp_id = getattr(item, 'employee_id', None)
    title = (getattr(item, 'title', None) or '').strip().lower()
    paid_to = (getattr(item, 'paid_to', None) or '').strip().lower()
    if emp_id:
        return ('emp', str(emp_id), title or paid_to)
    return ('commitment', paid_to, title)


@finance_bp.route('/expenses', methods=['GET'])
@jwt_required()
def get_company_expenses():
    """
    Retrieve company expenses filtered by month, category, payment_status, search.
    Computes real-time KPI metrics for the active month.
    """
    month = request.args.get('month', '').strip()
    if not month:
        month = today_ist().strftime('%Y-%m')

    category = request.args.get('category', '').strip().lower()
    status = request.args.get('status', '').strip().upper()
    search = request.args.get('search', '').strip()

    # Auto-rollover recurring expenses for the requested month from active recurring commitments
    if re.match(r'^\d{4}-\d{2}$', month):
        try:
            # 1. Query all earlier expenses from previous months (< month)
            # Ordered by expense_date desc, id desc so the most recent configuration of each commitment is evaluated first
            earlier_expenses = CompanyExpense.query.filter(
                CompanyExpense.expense_month < month
            ).order_by(CompanyExpense.expense_date.desc(), CompanyExpense.id.desc()).all()

            if earlier_expenses:
                # Determine the latest historical state of each commitment
                active_recurring_by_commitment = {}
                seen_commitments = set()

                for item in earlier_expenses:
                    key = get_expense_commitment_key(item)
                    if key in seen_commitments:
                        continue
                    seen_commitments.add(key)

                    # Only roll over if the commitment is actively recurring
                    # (Single-month deletion retains is_recurring=True so future months continue, while termination sets is_recurring=False)
                    if item.is_recurring:
                        active_recurring_by_commitment[key] = item

                # 2. Check all existing expenses in the target month (including soft-deleted ones to prevent resurrection)
                existing_target_items = CompanyExpense.query.filter(
                    CompanyExpense.expense_month == month
                ).all()

                existing_commitments = {
                    get_expense_commitment_key(e)
                    for e in existing_target_items
                }

                t_year, t_mon = map(int, month.split('-'))
                max_day = calendar.monthrange(t_year, t_mon)[1]
                added_any = False

                for key, item in active_recurring_by_commitment.items():
                    if key not in existing_commitments:
                        target_day = min(item.expense_date.day if item.expense_date else 1, max_day)
                        target_date = date(t_year, t_mon, target_day)
                        v_no = generate_expense_voucher_no(item.category, target_date)

                        new_exp = CompanyExpense(
                            voucher_no=v_no,
                            category=item.category,
                            title=item.title,
                            expense_month=month,
                            expense_date=target_date,
                            amount=item.amount,
                            paid_amount=0.0,
                            payment_status='PENDING',
                            payment_mode=item.payment_mode or 'BANK_TRANSFER',
                            payment_date=None,
                            reference_no='',
                            payment_history_json='[]',
                            paid_to=item.paid_to,
                            beneficiary_type=item.beneficiary_type or 'OTHER',
                            employee_id=item.employee_id,
                            employee_name=item.employee_name,
                            employee_phone=item.employee_phone,
                            sim_number=item.sim_number,
                            sim_operator=item.sim_operator,
                            department=item.department,
                            office_location=item.office_location,
                            is_recurring=True,
                            gst_rate=item.gst_rate or 0.0,
                            gst_amount=item.gst_amount or 0.0,
                            gst_number=item.gst_number,
                            base_amount=item.base_amount or item.amount,
                            notes=f"Auto-generated recurring monthly overhead from {item.expense_month}.",
                            receipt_url='',
                            recorded_by='System (Recurring)'
                        )
                        db.session.add(new_exp)
                        db.session.flush()
                        existing_commitments.add(key)
                        added_any = True

                if added_any:
                    db.session.commit()
        except Exception as e:
            db.session.rollback()
            logger.error(f"[Finance Error] Failed auto-rolling recurring expenses for {month}: {e}", exc_info=True)

    # Base query for the month
    base_month_query = CompanyExpense.query.filter(
        CompanyExpense.expense_month == month,
        CompanyExpense.is_deleted == False
    )

    # Compute KPI statistics across the whole month (strictly paid amounts only)
    all_month_expenses = base_month_query.all()
    total_spend = sum(get_expense_paid_amount(e) for e in all_month_expenses)
    salary_total = sum(get_expense_paid_amount(e) for e in all_month_expenses if e.category == 'salary')
    rent_total = sum(get_expense_paid_amount(e) for e in all_month_expenses if e.category == 'office_rent')
    sim_total = sum(get_expense_paid_amount(e) for e in all_month_expenses if e.category in ('sim_recharge', 'mobile_recharge'))
    utilities_total = sum(get_expense_paid_amount(e) for e in all_month_expenses if e.category in ('electricity_utility', 'electricity_bill', 'utilities', 'vehicle_fuel', 'fuel_travel', 'office_tea', 'tea_pantry', 'fiber_rent', 'bandwidth', 'internet_bandwidth', 'telecom_services', 'telecom', 'ott_iptv', 'advertisement', 'marketing', 'maintenance', 'general', 'other'))
    other_total = sum(get_expense_paid_amount(e) for e in all_month_expenses if e.category not in ('salary', 'office_rent', 'sim_recharge', 'mobile_recharge', 'electricity_utility', 'electricity_bill', 'utilities', 'vehicle_fuel', 'fuel_travel', 'office_tea', 'tea_pantry', 'fiber_rent', 'bandwidth', 'internet_bandwidth', 'telecom_services', 'telecom', 'ott_iptv', 'advertisement', 'marketing', 'maintenance', 'general', 'other'))
    paid_total = total_spend
    pending_total = sum(
        max(0.0, (e.amount or 0.0) - get_expense_paid_amount(e))
        for e in all_month_expenses
    )
    paid_count = sum(1 for e in all_month_expenses if get_expense_paid_amount(e) > 0)
    salary_count = sum(1 for e in all_month_expenses if e.category == 'salary')
    sim_count = sum(1 for e in all_month_expenses if e.category in ('sim_recharge', 'mobile_recharge'))

    stats = {
        'month': month,
        'total_spend': round(total_spend, 2),
        'salary_total': round(salary_total, 2),
        'rent_total': round(rent_total, 2),
        'sim_total': round(sim_total, 2),
        'utilities_total': round(utilities_total, 2),
        'other_total': round(other_total, 2),
        'paid_total': round(paid_total, 2),
        'pending_total': round(pending_total, 2),
        'total_count': len(all_month_expenses),
        'paid_count': paid_count,
        'salary_count': salary_count,
        'sim_count': sim_count
    }

    # Now apply category, status, and search filters to list results
    query = base_month_query
    if category and category != 'all':
        cat_filter = category.lower().strip()
        aliases = [cat_filter]
        if cat_filter in ('mobile_recharge', 'sim_recharge'):
            aliases = ['mobile_recharge', 'sim_recharge']
        elif cat_filter in ('electricity_bill', 'electricity_utility'):
            aliases = ['electricity_bill', 'electricity_utility']
        elif cat_filter in ('vehicle_fuel', 'fuel_travel'):
            aliases = ['vehicle_fuel', 'fuel_travel']
        elif cat_filter in ('office_tea', 'tea_pantry'):
            aliases = ['office_tea', 'tea_pantry']
        elif cat_filter in ('bandwidth', 'internet_bandwidth'):
            aliases = ['bandwidth', 'internet_bandwidth']
        elif cat_filter in ('telecom_services', 'telecom'):
            aliases = ['telecom_services', 'telecom']
        elif cat_filter in ('advertisement', 'marketing'):
            aliases = ['advertisement', 'marketing']
        elif cat_filter in ('general', 'other'):
            aliases = ['general', 'other']
        query = query.filter(CompanyExpense.category.in_(aliases))

    if status and status != 'ALL':
        query = query.filter(CompanyExpense.payment_status == status)

    if search:
        pattern = f"%{search}%"
        query = query.filter(
            CompanyExpense.voucher_no.ilike(pattern) |
            CompanyExpense.title.ilike(pattern) |
            CompanyExpense.paid_to.ilike(pattern) |
            CompanyExpense.reference_no.ilike(pattern) |
            CompanyExpense.sim_number.ilike(pattern) |
            CompanyExpense.employee_name.ilike(pattern) |
            CompanyExpense.office_location.ilike(pattern) |
            CompanyExpense.notes.ilike(pattern)
        )

    expenses = query.order_by(CompanyExpense.expense_date.desc(), CompanyExpense.id.desc()).all()

    return jsonify({
        'success': True,
        'month': month,
        'stats': stats,
        'expenses': [e.to_dict() for e in expenses],
        'count': len(expenses)
    })


@finance_bp.route('/expenses', methods=['POST'])
@permission_required('finance:write')
def create_company_expense():
    """
    Create a new expense voucher. Supports one-click preset shortcuts:
    - Salary
    - SIM Card Recharge
    - Office Rent
    - Utilities & Petty Cash
    """
    data = request.get_json() or {}

    category = str(data.get('category', '')).strip().lower()
    title = str(data.get('title', '')).strip()
    paid_to = str(data.get('paid_to') or data.get('payee') or data.get('beneficiary') or '').strip()
    amount_val = data.get('amount')

    if not category:
        return jsonify({'success': False, 'error': 'Expense category is required.'}), 400

    if not title:
        return jsonify({'success': False, 'error': 'Expense title / description is required.'}), 400

    if not paid_to:
        return jsonify({'success': False, 'error': 'Beneficiary / Payee name is required.'}), 400

    is_running_tally = bool(data.get('is_running_tally', False))
    try:
        amount = float(amount_val or 0.0)
        if amount <= 0:
            if is_running_tally or data.get('sub_entries'):
                amount = 0.0
            else:
                return jsonify({'success': False, 'error': 'Expense amount must be greater than zero.'}), 400
    except (ValueError, TypeError):
        if is_running_tally or data.get('sub_entries'):
            amount = 0.0
        else:
            return jsonify({'success': False, 'error': 'A valid numeric amount is required.'}), 400

    # Expense date parsing
    exp_date_str = data.get('expense_date')
    if exp_date_str:
        try:
            exp_date = datetime.strptime(str(exp_date_str).strip(), '%Y-%m-%d').date()
        except ValueError:
            exp_date = today_ist()
    else:
        exp_date = today_ist()

    # Expense month parsing
    exp_month = str(data.get('expense_month', '')).strip()
    if not exp_month or not re.match(r'^\d{4}-\d{2}$', exp_month):
        exp_month = exp_date.strftime('%Y-%m')

    # Payment status & mode
    payment_status = str(data.get('payment_status', 'PAID')).strip().upper()
    if payment_status not in ('PAID', 'PENDING'):
        payment_status = 'PAID'

    payment_mode = str(data.get('payment_mode', 'BANK_TRANSFER')).strip().upper()
    reference_no = str(data.get('reference_no', '')).strip()

    # Payment date
    pay_date = None
    if payment_status == 'PAID':
        pay_date_str = data.get('payment_date')
        if pay_date_str:
            try:
                pay_date = datetime.strptime(str(pay_date_str).strip(), '%Y-%m-%d').date()
            except ValueError:
                pay_date = exp_date
        else:
            pay_date = exp_date

    # Voucher number generation
    voucher_no = generate_expense_voucher_no(category, exp_date)

    # Beneficiary & employee details
    beneficiary_type = str(data.get('beneficiary_type', 'EMPLOYEE')).strip().upper()
    employee_id = data.get('employee_id')
    try:
        employee_id = int(employee_id) if employee_id else None
    except (ValueError, TypeError):
        employee_id = None

    employee_name = str(data.get('employee_name', '')).strip() or (paid_to if beneficiary_type == 'EMPLOYEE' else '')
    employee_phone = str(data.get('employee_phone', '')).strip()
    sim_number = str(data.get('sim_number', '')).strip() or (employee_phone if category in ('sim_recharge', 'mobile_recharge') else '')
    sim_operator = str(data.get('sim_operator', '')).strip()
    department = str(data.get('department', '')).strip()
    office_location = str(data.get('office_location', '')).strip()
    is_recurring = bool(data.get('is_recurring', False))
    notes = str(data.get('notes', '')).strip()
    receipt_url = str(data.get('receipt_url', '')).strip()

    # GST Tax Fields (Requirement 4)
    try:
        gst_rate = float(data.get('gst_rate') or 0.0)
    except (ValueError, TypeError):
        gst_rate = 0.0

    gst_number = str(data.get('gst_number', '')).strip().upper()
    gst_amount = data.get('gst_amount')
    base_amount = data.get('base_amount')

    if gst_rate > 0:
        if base_amount is not None:
            try:
                base_amount = float(base_amount)
            except (ValueError, TypeError):
                base_amount = round(amount / (1.0 + (gst_rate / 100.0)), 2)
        else:
            base_amount = round(amount / (1.0 + (gst_rate / 100.0)), 2)

        if gst_amount is not None:
            try:
                gst_amount = float(gst_amount)
            except (ValueError, TypeError):
                gst_amount = round(amount - base_amount, 2)
        else:
            gst_amount = round(amount - base_amount, 2)
    else:
        gst_rate = 0.0
        gst_amount = 0.0
        base_amount = amount

    # Current user identity
    identity = get_jwt_identity()
    user = User.query.filter_by(id=identity).first() if isinstance(identity, int) else User.query.filter_by(email=str(identity)).first()
    recorded_by = user.name if user and user.name else 'Finance Officer'

    expense = CompanyExpense(
        voucher_no=voucher_no,
        category=category,
        title=title,
        expense_month=exp_month,
        expense_date=exp_date,
        amount=amount,
        paid_amount=amount if payment_status == 'PAID' else float(data.get('paid_amount', 0.0) or 0.0),
        payment_status=payment_status,
        payment_mode=payment_mode,
        payment_date=pay_date,
        reference_no=reference_no,
        paid_to=paid_to,
        beneficiary_type=beneficiary_type,
        employee_id=employee_id,
        employee_name=employee_name,
        employee_phone=employee_phone,
        sim_number=sim_number,
        sim_operator=sim_operator,
        department=department,
        office_location=office_location,
        is_recurring=is_recurring,
        gst_rate=gst_rate,
        gst_amount=gst_amount,
        gst_number=gst_number,
        base_amount=base_amount,
        notes=notes,
        receipt_url=receipt_url,
        recorded_by=recorded_by
    )

    sub_entries_input = data.get('sub_entries')
    if sub_entries_input and isinstance(sub_entries_input, list):
        expense.set_sub_entries(sub_entries_input)
        expense.sync_sub_entries_totals()

    db.session.add(expense)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to create expense voucher: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to create expense voucher'}), 500

    return jsonify({
        'success': True,
        'message': f"Expense voucher {voucher_no} of ₹{amount:,.2f} recorded successfully.",
        'expense': expense.to_dict()
    }), 201


@finance_bp.route('/expenses/<int:id>', methods=['GET'])
@jwt_required()
def get_company_expense_by_id(id):
    """Retrieve single company expense record."""
    expense = CompanyExpense.query.filter_by(id=id, is_deleted=False).first_or_404()
    return jsonify({'success': True, 'expense': expense.to_dict()})


@finance_bp.route('/expenses/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('finance:write')
def update_company_expense(id):
    """Update an existing expense voucher."""
    expense = CompanyExpense.query.filter_by(id=id, is_deleted=False).first_or_404()
    data = request.get_json() or {}

    if 'title' in data and str(data['title']).strip():
        expense.title = str(data['title']).strip()

    if 'category' in data and str(data['category']).strip():
        expense.category = str(data['category']).strip().lower()

    if 'paid_to' in data and str(data['paid_to']).strip():
        expense.paid_to = str(data['paid_to']).strip()

    if 'amount' in data:
        try:
            amt = float(data['amount'])
            if amt <= 0:
                return jsonify({'success': False, 'error': 'Amount must be greater than zero.'}), 400
            expense.amount = amt
        except (ValueError, TypeError):
            return jsonify({'success': False, 'error': 'Invalid numeric amount.'}), 400

    if 'expense_date' in data and data['expense_date']:
        try:
            expense.expense_date = datetime.strptime(str(data['expense_date']).strip(), '%Y-%m-%d').date()
        except ValueError:
            pass

    if 'expense_month' in data and str(data['expense_month']).strip():
        expense.expense_month = str(data['expense_month']).strip()

    if 'payment_status' in data:
        new_status = str(data['payment_status']).strip().upper()
        if new_status in ('PAID', 'PENDING'):
            expense.payment_status = new_status
            if new_status == 'PAID':
                if not expense.payment_date:
                    expense.payment_date = expense.expense_date or today_ist()
                if not expense.paid_amount or expense.paid_amount == 0:
                    expense.paid_amount = expense.amount
            elif new_status == 'PENDING':
                expense.paid_amount = 0.0
                expense.payment_date = None

    if 'payment_mode' in data:
        expense.payment_mode = str(data['payment_mode']).strip().upper()

    if 'payment_date' in data:
        if data['payment_date']:
            try:
                expense.payment_date = datetime.strptime(str(data['payment_date']).strip(), '%Y-%m-%d').date()
            except ValueError:
                pass
        else:
            expense.payment_date = None

    if 'reference_no' in data:
        expense.reference_no = str(data['reference_no']).strip()

    if 'employee_name' in data:
        expense.employee_name = str(data['employee_name']).strip()

    if 'employee_phone' in data:
        expense.employee_phone = str(data['employee_phone']).strip()

    if 'sim_number' in data:
        expense.sim_number = str(data['sim_number']).strip()

    if 'sim_operator' in data:
        expense.sim_operator = str(data['sim_operator']).strip()

    if 'department' in data:
        expense.department = str(data['department']).strip()

    if 'office_location' in data:
        expense.office_location = str(data['office_location']).strip()

    if 'is_recurring' in data:
        expense.is_recurring = bool(data['is_recurring'])

    if 'notes' in data:
        expense.notes = str(data['notes']).strip()

    if 'receipt_url' in data:
        expense.receipt_url = str(data['receipt_url']).strip()

    if 'gst_rate' in data:
        try:
            expense.gst_rate = float(data['gst_rate'] or 0.0)
        except (ValueError, TypeError):
            expense.gst_rate = 0.0

    if 'gst_number' in data:
        expense.gst_number = str(data['gst_number']).strip().upper()

    if 'gst_amount' in data:
        try:
            expense.gst_amount = float(data['gst_amount'] or 0.0)
        except (ValueError, TypeError):
            expense.gst_amount = 0.0

    if 'base_amount' in data and data['base_amount'] is not None:
        try:
            expense.base_amount = float(data['base_amount'])
        except (ValueError, TypeError):
            pass

    if 'sub_entries' in data and isinstance(data['sub_entries'], list):
        expense.set_sub_entries(data['sub_entries'])
        expense.sync_sub_entries_totals()

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to update expense voucher: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to update expense voucher'}), 500

    return jsonify({
        'success': True,
        'message': f"Expense voucher {expense.voucher_no} updated successfully.",
        'expense': expense.to_dict()
    })


@finance_bp.route('/expenses/<int:id>/category', methods=['PUT', 'PATCH'])
@jwt_required()
@permission_required('finance:write')
def update_company_expense_category(id):
    """Update just the category of an existing expense voucher."""
    expense = CompanyExpense.query.filter_by(id=id, is_deleted=False).first_or_404()
    data = request.get_json() or {}
    new_cat = str(data.get('category', '')).strip().lower()
    if not new_cat:
        return jsonify({'success': False, 'error': 'Category is required.'}), 400

    old_cat = expense.category
    expense.category = new_cat
    expense.updated_at = datetime.utcnow()
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to update expense category: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to update category'}), 500

    return jsonify({
        'success': True,
        'message': f"Category updated from {old_cat} to {new_cat}.",
        'old_category': old_cat,
        'new_category': new_cat,
        'expense': expense.to_dict()
    })


@finance_bp.route('/expenses/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('finance:write')
def delete_company_expense(id):
    """
    Soft-delete an expense voucher (Rule 13).
    Supports targeted recurring deletion scopes:
    - 'this_month' (default):
      Deletes this specific voucher for this month only.
      If recurring, preserves past and future months and keeps commitment active for future months.
    - 'terminate':
      Terminates the recurring commitment permanently:
      1. Keeps all past PAID vouchers untouched (preserving financial history).
      2. Deletes any pre-existing UNPAID / PENDING vouchers in upcoming months.
      3. Sets is_recurring = False across all records of this commitment so it never generates again.
    """
    expense = CompanyExpense.query.filter_by(id=id, is_deleted=False).first_or_404()
    data = request.get_json(silent=True) or {}
    scope = (request.args.get('scope') or data.get('scope') or 'this_month').strip().lower()

    if not expense.is_recurring or scope == 'this_month':
        expense.is_deleted = True
        expense.deleted_at = datetime.utcnow()
        # Keep is_recurring=True if it was recurring so future months still recognize and roll over the commitment
        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            logger.error(f"[Finance Error] Failed to delete expense voucher: {e}", exc_info=True)
            return jsonify({'success': False, 'error': 'Failed to delete expense voucher'}), 500

        msg = f"Expense voucher {expense.voucher_no} deleted for {expense.expense_month} only. Future months remain active." if expense.is_recurring else f"Expense voucher {expense.voucher_no} deleted successfully."
        return jsonify({
            'success': True,
            'message': msg,
            'scope': 'this_month'
        })

    # Scope: 'terminate'
    commitment_key = get_expense_commitment_key(expense)

    # 1. Soft-delete current voucher and disable recurrence
    expense.is_deleted = True
    expense.deleted_at = datetime.utcnow()
    expense.is_recurring = False

    # 2. Check all future vouchers (> expense.expense_month)
    future_vouchers = CompanyExpense.query.filter(
        CompanyExpense.expense_month > expense.expense_month
    ).all()

    cancelled_upcoming = 0
    for v in future_vouchers:
        if get_expense_commitment_key(v) == commitment_key:
            v.is_recurring = False
            is_paid = ((v.payment_status or '').upper() == 'PAID') or ((v.paid_amount or 0.0) > 0.0)
            if not is_paid and not v.is_deleted:
                v.is_deleted = True
                v.deleted_at = datetime.utcnow()
                cancelled_upcoming += 1

    # 3. For all earlier/past vouchers of this commitment, mark is_recurring = False
    # so historical vouchers never act as rollover templates in future months.
    # Past PAID vouchers are kept is_deleted = False!
    historical_commitments = CompanyExpense.query.filter(
        CompanyExpense.expense_month <= expense.expense_month,
        CompanyExpense.is_recurring == True
    ).all()
    for v in historical_commitments:
        if get_expense_commitment_key(v) == commitment_key:
            v.is_recurring = False

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to terminate recurring commitment: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to terminate recurring commitment'}), 500

    return jsonify({
        'success': True,
        'message': f"Recurring commitment terminated. {cancelled_upcoming} upcoming unpaid voucher(s) cancelled. Past paid vouchers preserved.",
        'scope': 'terminate',
        'cancelled_upcoming_count': cancelled_upcoming
    })


@finance_bp.route('/expenses/<int:id>/status', methods=['PATCH'])
@jwt_required()
@permission_required('finance:write')
def patch_expense_status(id):
    """1-click status update (e.g. mark PENDING as PAID)."""
    expense = CompanyExpense.query.filter_by(id=id, is_deleted=False).first_or_404()
    data = request.get_json() or {}

    new_status = str(data.get('payment_status', 'PAID')).strip().upper()
    if new_status not in ('PAID', 'PENDING'):
        new_status = 'PAID'

    expense.payment_status = new_status
    if new_status == 'PAID':
        expense.payment_date = today_ist()
        if not expense.paid_amount or expense.paid_amount == 0:
            expense.paid_amount = expense.amount
        if 'payment_mode' in data and data['payment_mode']:
            expense.payment_mode = str(data['payment_mode']).strip().upper()
        if 'reference_no' in data and data['reference_no']:
            expense.reference_no = str(data['reference_no']).strip()
    elif new_status == 'PENDING':
        expense.paid_amount = 0.0
        expense.payment_date = None

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to patch expense status: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to update expense status'}), 500

    return jsonify({
        'success': True,
        'message': f"Expense {expense.voucher_no} marked as {new_status}.",
        'expense': expense.to_dict()
    })


@finance_bp.route('/expenses/<int:id>/pay', methods=['POST'])
@jwt_required()
@permission_required('finance:write')
def record_expense_payment(id):
    """
    Record an itemized payment entry against an expense voucher.
    Supports partial payments, full settlement, mode selection, UTR/reference,
    payment date, notes, and maintains an immutable payment transaction history.
    """
    expense = CompanyExpense.query.filter_by(id=id, is_deleted=False).first_or_404()
    data = request.get_json() or {}

    amount_val = data.get('amount')
    try:
        pay_amount = float(amount_val)
        if pay_amount <= 0:
            return jsonify({'success': False, 'error': 'Payment amount must be greater than zero.'}), 400
    except (ValueError, TypeError):
        return jsonify({'success': False, 'error': 'Valid numeric payment amount is required.'}), 400

    total_amount = round(expense.amount or 0.0, 2)
    current_paid = round(expense.paid_amount or 0.0, 2)
    if current_paid == 0.0 and (expense.payment_status or '').upper() == 'PAID':
        current_paid = total_amount

    outstanding_balance = max(0.0, round(total_amount - current_paid, 2))

    # Guard against overpayment
    if round(pay_amount - outstanding_balance, 2) > 0.01:
        return jsonify({
            'success': False,
            'error': f'Payment amount ({pay_amount:,.2f}) exceeds outstanding balance ({outstanding_balance:,.2f}).'
        }), 400

    payment_mode = str(data.get('payment_mode', 'BANK_TRANSFER')).strip().upper()
    valid_modes = ('UPI', 'NEFT', 'RTGS', 'IMPS', 'BANK_TRANSFER', 'CASH', 'CHEQUE', 'SALARY_ACCOUNT', 'OTHER')
    if payment_mode not in valid_modes:
        payment_mode = 'BANK_TRANSFER'

    reference_no = str(data.get('reference_no', '')).strip()
    if not reference_no and payment_mode not in ('CASH',):
        return jsonify({'success': False, 'error': 'Transaction / UTR Reference number is required.'}), 400
    if not reference_no:
        reference_no = 'CASH-PAYMENT'

    # Parse payment date
    date_str = str(data.get('payment_date', '')).strip()
    if date_str:
        try:
            pay_date = datetime.strptime(date_str, '%Y-%m-%d').date()
        except ValueError:
            return jsonify({'success': False, 'error': 'Invalid payment date format. Use YYYY-MM-DD.'}), 400
    else:
        pay_date = today_ist()

    notes = str(data.get('notes', '')).strip()

    identity = get_jwt_identity()
    user = User.query.filter_by(id=identity).first() if isinstance(identity, int) else User.query.filter_by(email=str(identity)).first()
    recorder_name = user.name if user and user.name else 'Finance Officer'

    # Compute new state
    new_paid = round(current_paid + pay_amount, 2)
    new_balance = max(0.0, round(total_amount - new_paid, 2))
    new_status = 'PAID' if new_balance <= 0.01 else 'PARTIALLY_PAID'

    expense.paid_amount = min(total_amount, new_paid)
    expense.payment_status = new_status
    expense.payment_date = pay_date
    expense.payment_mode = payment_mode
    expense.reference_no = reference_no

    # Append to payment history
    try:
        history = json.loads(expense.payment_history_json or '[]')
    except Exception:
        history = []

    tx_entry = {
        'id': str(uuid.uuid4())[:8].upper(),
        'amount': round(pay_amount, 2),
        'payment_mode': payment_mode,
        'reference_no': reference_no,
        'payment_date': pay_date.isoformat(),
        'balance_after': round(new_balance, 2),
        'notes': notes,
        'recorded_by': recorder_name,
        'created_at': now_ist().isoformat()
    }
    history.append(tx_entry)
    expense.payment_history_json = json.dumps(history)

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to record payment for expense #{id}: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to save payment record.'}), 500

    status_label = 'fully PAID' if new_status == 'PAID' else f'PARTIALLY PAID (Remaining: INR {new_balance:,.2f})'
    return jsonify({
        'success': True,
        'message': f"Payment of INR {pay_amount:,.2f} recorded for {expense.voucher_no}. Voucher is now {status_label}.",
        'expense': expense.to_dict()
    })


@finance_bp.route('/expenses/<int:id>/sub-entries', methods=['GET'])
@jwt_required()
def get_expense_sub_entries(id):
    """Retrieve all running sub-entries for an expense voucher."""
    ensure_company_expenses_schema()
    expense = CompanyExpense.query.filter_by(id=id, is_deleted=False).first_or_404()
    entries = expense.get_sub_entries()
    total_amount = round(sum(float(e.get('amount') or 0.0) for e in entries), 2)
    total_paid = round(sum(float(e.get('amount') or 0.0) for e in entries if (e.get('payment_status') or 'PAID').upper() == 'PAID'), 2)
    return jsonify({
        'success': True,
        'voucher_no': expense.voucher_no,
        'title': expense.title,
        'category': expense.category,
        'paid_to': expense.paid_to,
        'expense_month': expense.expense_month,
        'sub_entries': entries,
        'sub_entries_count': len(entries),
        'total_amount': total_amount,
        'total_paid': total_paid,
        'balance_amount': max(0.0, round(total_amount - total_paid, 2)),
        'expense': expense.to_dict()
    })


@finance_bp.route('/expenses/<int:id>/sub-entries', methods=['POST'])
@jwt_required()
@permission_required('finance:write')
def add_expense_sub_entry(id):
    """
    Append an itemized sub-entry to an expense voucher (e.g. 2-3 day water bottle payments).
    Auto-aggregates and synchronizes total amount and payment status on the parent voucher.
    """
    ensure_company_expenses_schema()
    expense = CompanyExpense.query.filter_by(id=id, is_deleted=False).first_or_404()
    data = request.get_json() or {}

    item_name = str(data.get('item_name') or data.get('particulars') or data.get('title') or '').strip()
    if not item_name:
        return jsonify({'success': False, 'error': 'Sub-entry description / item name is required.'}), 400

    quantity = None
    if data.get('quantity') is not None and str(data.get('quantity')).strip():
        try:
            quantity = float(data['quantity'])
        except (ValueError, TypeError):
            quantity = None

    unit_price = None
    if data.get('unit_price') is not None and str(data.get('unit_price')).strip():
        try:
            unit_price = float(data['unit_price'])
        except (ValueError, TypeError):
            unit_price = None

    amount_val = data.get('amount')
    if amount_val is None or str(amount_val).strip() == '':
        if quantity is not None and unit_price is not None:
            amount = round(quantity * unit_price, 2)
        else:
            return jsonify({'success': False, 'error': 'Valid sub-entry amount is required.'}), 400
    else:
        try:
            amount = round(float(amount_val), 2)
            if amount <= 0:
                return jsonify({'success': False, 'error': 'Sub-entry amount must be greater than zero.'}), 400
        except (ValueError, TypeError):
            return jsonify({'success': False, 'error': 'Valid numeric amount is required.'}), 400

    entry_date_str = str(data.get('entry_date') or data.get('date') or '').strip()
    if entry_date_str:
        try:
            entry_date = datetime.strptime(entry_date_str, '%Y-%m-%d').date()
        except ValueError:
            entry_date = today_ist()
    else:
        entry_date = today_ist()

    payment_mode = str(data.get('payment_mode') or 'CASH').strip().upper()
    payment_status = str(data.get('payment_status') or 'PAID').strip().upper()
    if payment_status not in ('PAID', 'PENDING'):
        payment_status = 'PAID'

    reference_no = str(data.get('reference_no') or '').strip()
    notes = str(data.get('notes') or '').strip()

    identity = get_jwt_identity()
    user = User.query.filter_by(id=identity).first() if isinstance(identity, int) else User.query.filter_by(email=str(identity)).first()
    recorder_name = user.name if user and user.name else 'Finance Officer'

    sub_id = f"SUB-{uuid.uuid4().hex[:8].upper()}"
    new_sub = {
        'id': sub_id,
        'entry_date': entry_date.isoformat(),
        'item_name': item_name,
        'quantity': quantity,
        'unit_price': unit_price,
        'amount': amount,
        'payment_mode': payment_mode,
        'payment_status': payment_status,
        'reference_no': reference_no,
        'notes': notes,
        'recorded_by': recorder_name,
        'created_at': now_ist().isoformat(),
        'updated_at': now_ist().isoformat()
    }

    entries = expense.get_sub_entries()
    entries.append(new_sub)
    expense.set_sub_entries(entries)
    expense.sync_sub_entries_totals()

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to add sub-entry to voucher {expense.voucher_no}: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to save sub-entry.'}), 500

    return jsonify({
        'success': True,
        'message': f"Sub-entry of INR {amount:,.2f} added to {expense.voucher_no}.",
        'sub_entry': new_sub,
        'expense': expense.to_dict()
    }), 201


@finance_bp.route('/expenses/<int:id>/sub-entries/<string:sub_id>', methods=['PUT'])
@jwt_required()
@permission_required('finance:write')
def update_expense_sub_entry(id, sub_id):
    """Update an existing sub-entry and re-synchronize parent voucher totals (Rule 13)."""
    ensure_company_expenses_schema()
    expense = CompanyExpense.query.filter_by(id=id, is_deleted=False).first_or_404()
    data = request.get_json() or {}

    entries = expense.get_sub_entries()
    target_idx = None
    for idx, e in enumerate(entries):
        if e.get('id') == sub_id:
            target_idx = idx
            break

    if target_idx is None:
        return jsonify({'success': False, 'error': f'Sub-entry {sub_id} not found.'}), 404

    target_entry = entries[target_idx]

    if 'item_name' in data and str(data['item_name']).strip():
        target_entry['item_name'] = str(data['item_name']).strip()
    elif 'particulars' in data and str(data['particulars']).strip():
        target_entry['item_name'] = str(data['particulars']).strip()

    if 'quantity' in data:
        try:
            target_entry['quantity'] = float(data['quantity']) if data['quantity'] is not None and str(data['quantity']).strip() else None
        except (ValueError, TypeError):
            pass

    if 'unit_price' in data:
        try:
            target_entry['unit_price'] = float(data['unit_price']) if data['unit_price'] is not None and str(data['unit_price']).strip() else None
        except (ValueError, TypeError):
            pass

    if 'amount' in data and data['amount'] is not None and str(data['amount']).strip():
        try:
            amt = round(float(data['amount']), 2)
            if amt <= 0:
                return jsonify({'success': False, 'error': 'Sub-entry amount must be greater than zero.'}), 400
            target_entry['amount'] = amt
        except (ValueError, TypeError):
            return jsonify({'success': False, 'error': 'Invalid numeric amount.'}), 400
    elif target_entry.get('quantity') is not None and target_entry.get('unit_price') is not None:
        target_entry['amount'] = round(target_entry['quantity'] * target_entry['unit_price'], 2)

    if 'entry_date' in data and data['entry_date']:
        try:
            d = datetime.strptime(str(data['entry_date']).strip(), '%Y-%m-%d').date()
            target_entry['entry_date'] = d.isoformat()
        except ValueError:
            pass

    if 'payment_mode' in data:
        target_entry['payment_mode'] = str(data['payment_mode']).strip().upper()

    if 'payment_status' in data:
        st = str(data['payment_status']).strip().upper()
        if st in ('PAID', 'PENDING'):
            target_entry['payment_status'] = st

    if 'reference_no' in data:
        target_entry['reference_no'] = str(data['reference_no']).strip()

    if 'notes' in data:
        target_entry['notes'] = str(data['notes']).strip()

    target_entry['updated_at'] = now_ist().isoformat()
    entries[target_idx] = target_entry

    expense.set_sub_entries(entries)
    expense.sync_sub_entries_totals()

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to update sub-entry {sub_id}: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to update sub-entry.'}), 500

    return jsonify({
        'success': True,
        'message': f"Sub-entry {sub_id} updated successfully.",
        'sub_entry': target_entry,
        'expense': expense.to_dict()
    })


@finance_bp.route('/expenses/<int:id>/sub-entries/<string:sub_id>', methods=['DELETE'])
@jwt_required()
@permission_required('finance:write')
def delete_expense_sub_entry(id, sub_id):
    """Delete a sub-entry from an expense voucher (Rule 13)."""
    ensure_company_expenses_schema()
    expense = CompanyExpense.query.filter_by(id=id, is_deleted=False).first_or_404()
    entries = expense.get_sub_entries()

    new_entries = [e for e in entries if e.get('id') != sub_id]
    if len(new_entries) == len(entries):
        return jsonify({'success': False, 'error': f'Sub-entry {sub_id} not found.'}), 404

    expense.set_sub_entries(new_entries)
    expense.sync_sub_entries_totals()

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to delete sub-entry {sub_id}: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to delete sub-entry.'}), 500

    return jsonify({
        'success': True,
        'message': f"Sub-entry {sub_id} deleted successfully.",
        'expense': expense.to_dict()
    })


@finance_bp.route('/expenses/ledger/pdf', methods=['GET'])
@jwt_required()
def download_expense_ledger_pdf():
    """
    Generate and stream an official date-wise expense ledger PDF on Joitex corporate letterhead.
    Supports single date, custom date range, or all records with category and status filters.
    """
    from app.services_expense_ledger_pdf import generate_expense_ledger_pdf
    from flask import send_file

    date_mode = request.args.get('date_mode', '').strip().lower() # 'single', 'range', 'all'
    date_single = (request.args.get('date_single') or request.args.get('date') or '').strip()
    date_from = (request.args.get('date_from') or request.args.get('start_date') or '').strip()
    date_to = (request.args.get('date_to') or request.args.get('end_date') or '').strip()
    category = request.args.get('category', '').strip().lower()
    status = request.args.get('status', '').strip().upper()
    search = request.args.get('search', '').strip()

    query = CompanyExpense.query.filter_by(is_deleted=False)

    period_label = "All Time"

    if date_mode == 'single' or (date_single and not date_from and not date_to):
        try:
            d = datetime.strptime(date_single, '%Y-%m-%d').date()
            query = query.filter(CompanyExpense.expense_date == d)
            period_label = f"Single Date: {d.strftime('%d-%b-%Y')}"
        except ValueError:
            return jsonify({'error': 'Invalid date_single format (YYYY-MM-DD required)'}), 400
    elif date_mode == 'range' or date_from or date_to:
        d_from = None
        d_to = None
        if date_from:
            try:
                d_from = datetime.strptime(date_from, '%Y-%m-%d').date()
                query = query.filter(CompanyExpense.expense_date >= d_from)
            except ValueError:
                return jsonify({'error': 'Invalid date_from format (YYYY-MM-DD required)'}), 400
        if date_to:
            try:
                d_to = datetime.strptime(date_to, '%Y-%m-%d').date()
                query = query.filter(CompanyExpense.expense_date <= d_to)
            except ValueError:
                return jsonify({'error': 'Invalid date_to format (YYYY-MM-DD required)'}), 400

        if d_from and d_to:
            period_label = f"{d_from.strftime('%d-%b-%Y')} to {d_to.strftime('%d-%b-%Y')}"
        elif d_from:
            period_label = f"From {d_from.strftime('%d-%b-%Y')}"
        elif d_to:
            period_label = f"Up to {d_to.strftime('%d-%b-%Y')}"
    else:
        # Default or 'all' mode: If month is given, filter by month
        month = request.args.get('month', '').strip()
        if month:
            query = query.filter(CompanyExpense.expense_month == month)
            period_label = f"Month: {month}"
        else:
            period_label = "All Recorded Expenses"

    if category and category != 'all':
        query = query.filter(CompanyExpense.category == category)

    if status and status != 'ALL':
        query = query.filter(CompanyExpense.payment_status == status)

    if search:
        pattern = f"%{search}%"
        query = query.filter(
            CompanyExpense.voucher_no.ilike(pattern) |
            CompanyExpense.title.ilike(pattern) |
            CompanyExpense.paid_to.ilike(pattern) |
            CompanyExpense.reference_no.ilike(pattern)
        )

    expenses = query.order_by(CompanyExpense.expense_date.desc(), CompanyExpense.id.desc()).all()
    expense_dicts = [e.to_dict() for e in expenses]

    identity = get_jwt_identity()
    user = User.query.filter_by(id=identity).first() if isinstance(identity, int) else User.query.filter_by(email=str(identity)).first()
    user_name = user.name if user and user.name else "Finance Officer"

    pdf_bytes = generate_expense_ledger_pdf(
        expenses=expense_dicts,
        period_label=period_label,
        filter_category=category,
        filter_status=status,
        user_name=user_name
    )

    clean_period = period_label.replace(' ', '_').replace(':', '').replace('-', '_')
    filename = f"Joitex_Expense_Ledger_{clean_period}.pdf"

    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype='application/pdf',
        as_attachment=True,
        download_name=filename
    )


@finance_bp.route('/expenses/<int:id>/lifetime-history', methods=['GET'])
@jwt_required()
def get_expense_lifetime_history(id):
    """
    Retrieve lifetime payment statistics and itemized history for an expense's beneficiary / payee.
    Returns total payments till date, vouchers breakdown, first/latest payment dates, and payment history.
    """
    expense = CompanyExpense.query.filter_by(id=id, is_deleted=False).first_or_404()
    paid_to_clean = expense.paid_to.strip()

    # Query all non-deleted vouchers for this beneficiary across all months
    all_vouchers = CompanyExpense.query.filter(
        CompanyExpense.paid_to.ilike(paid_to_clean),
        CompanyExpense.is_deleted == False
    ).order_by(CompanyExpense.expense_date.desc(), CompanyExpense.id.desc()).all()

    total_amount_all_time = round(sum(v.amount or 0.0 for v in all_vouchers), 2)
    paid_vouchers = [v for v in all_vouchers if (v.payment_status or '').upper() == 'PAID']
    pending_vouchers = [v for v in all_vouchers if (v.payment_status or '').upper() == 'PENDING']

    total_paid_amount = round(sum(get_expense_paid_amount(v) for v in all_vouchers), 2)
    total_pending_amount = round(sum(max(0.0, (v.amount or 0.0) - get_expense_paid_amount(v)) for v in all_vouchers), 2)
    total_gst_paid = round(sum(v.gst_amount or 0.0 for v in paid_vouchers), 2)

    dates = [v.expense_date for v in all_vouchers if v.expense_date]
    first_payment_date = min(dates).isoformat() if dates else None
    latest_payment_date = max(dates).isoformat() if dates else None

    # Distinct active months count
    months = set(v.expense_month for v in all_vouchers if v.expense_month)
    avg_monthly_spend = round(total_amount_all_time / max(len(months), 1), 2)

    return jsonify({
        'success': True,
        'beneficiary': paid_to_clean,
        'category': expense.category,
        'beneficiary_type': expense.beneficiary_type or 'OTHER',
        'current_voucher': expense.to_dict(),
        'summary': {
            'total_vouchers_count': len(all_vouchers),
            'paid_vouchers_count': len(paid_vouchers),
            'pending_vouchers_count': len(pending_vouchers),
            'total_amount_all_time': total_amount_all_time,
            'total_paid_amount': total_paid_amount,
            'total_pending_amount': total_pending_amount,
            'total_gst_paid': total_gst_paid,
            'active_months_count': len(months),
            'avg_monthly_spend': avg_monthly_spend,
            'first_payment_date': first_payment_date,
            'latest_payment_date': latest_payment_date
        },
        'vouchers': [v.to_dict() for v in all_vouchers]
    })


@finance_bp.route('/expenses/<int:id>/lifetime-statement-pdf', methods=['GET'])
@jwt_required()
def download_expense_lifetime_statement_pdf(id):
    """
    Generate and stream an official PDF statement of lifetime payments till date for this expense beneficiary.
    """
    expense = CompanyExpense.query.filter_by(id=id, is_deleted=False).first_or_404()
    paid_to_clean = expense.paid_to.strip()

    all_vouchers = CompanyExpense.query.filter(
        CompanyExpense.paid_to.ilike(paid_to_clean),
        CompanyExpense.is_deleted == False
    ).order_by(CompanyExpense.expense_date.asc(), CompanyExpense.id.asc()).all()

    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib import colors
    except ImportError:
        logger.error("[Finance PDF] reportlab package is not installed.")
        return jsonify({'success': False, 'error': 'ReportLab engine is not available'}), 501

    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()

    title_style = ParagraphStyle('DocTitle', parent=styles['Normal'], fontName='Helvetica-Bold', fontSize=13, leading=16, textColor=colors.HexColor('#0f172a'))
    sub_style = ParagraphStyle('DocSub', parent=styles['Normal'], fontName='Helvetica', fontSize=8, leading=11, textColor=colors.HexColor('#475569'))
    heading_style = ParagraphStyle('Heading', parent=styles['Normal'], fontName='Helvetica-Bold', fontSize=9.5, leading=13, textColor=colors.HexColor('#0f172a'))
    cell_style = ParagraphStyle('Cell', parent=styles['Normal'], fontName='Helvetica', fontSize=7.5, leading=9.5)
    cell_bold = ParagraphStyle('CellB', parent=styles['Normal'], fontName='Helvetica-Bold', fontSize=7.5, leading=9.5)
    cell_right = ParagraphStyle('CellR', parent=styles['Normal'], fontName='Helvetica', fontSize=7.5, leading=9.5, alignment=2)
    cell_right_bold = ParagraphStyle('CellRB', parent=styles['Normal'], fontName='Helvetica-Bold', fontSize=7.5, leading=9.5, alignment=2)

    elements = []

    # Header
    elements.append(Paragraph("<b>JOITEX FIBER IVM &bull; OPERATIONS PLATFORM</b>", title_style))
    elements.append(Paragraph("Enterprise Internet Services &bull; Central NOC &bull; Finance & Accounts Department", sub_style))
    elements.append(Spacer(1, 8))

    # Statement Title
    elements.append(Paragraph(f"<b>LIFETIME EXPENSE STATEMENT &bull; {paid_to_clean.upper()}</b>", heading_style))
    elements.append(Paragraph(f"Statement generated on: {today_ist().strftime('%d-%b-%Y')} (IST)", sub_style))
    elements.append(Spacer(1, 8))

    total_amount = sum(v.amount or 0.0 for v in all_vouchers)
    paid_amount = sum(get_expense_paid_amount(v) for v in all_vouchers)
    pending_amount = sum(max(0.0, (v.amount or 0.0) - get_expense_paid_amount(v)) for v in all_vouchers)
    gst_total = sum(v.gst_amount or 0.0 for v in all_vouchers)

    meta_data = [
        [
            Paragraph("<b>Beneficiary / Payee:</b>", cell_bold),
            Paragraph(paid_to_clean, cell_style),
            Paragraph("<b>Total Vouchers:</b>", cell_bold),
            Paragraph(str(len(all_vouchers)), cell_right_bold)
        ],
        [
            Paragraph("<b>Category:</b>", cell_bold),
            Paragraph(expense.category.replace('_', ' ').title(), cell_style),
            Paragraph("<b>Total Spend:</b>", cell_bold),
            Paragraph(f"INR {total_amount:,.2f}", cell_right_bold)
        ],
        [
            Paragraph("<b>Beneficiary Type:</b>", cell_bold),
            Paragraph(expense.beneficiary_type or 'OTHER', cell_style),
            Paragraph("<b>Paid Till Date:</b>", cell_bold),
            Paragraph(f"INR {paid_amount:,.2f}", cell_right_bold)
        ],
        [
            Paragraph("<b>GSTIN:</b>", cell_bold),
            Paragraph(expense.gst_number or 'N/A (Unregistered)', cell_style),
            Paragraph("<b>Pending Due:</b>", cell_bold),
            Paragraph(f"INR {pending_amount:,.2f}", cell_right_bold)
        ]
    ]
    meta_table = Table(meta_data, colWidths=[110, 160, 110, 140])
    meta_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,-1), colors.HexColor('#f8fafc')),
        ('BOX', (0,0), (-1,-1), 0.5, colors.HexColor('#cbd5e1')),
        ('INNERGRID', (0,0), (-1,-1), 0.5, colors.HexColor('#e2e8f0')),
        ('TOPPADDING', (0,0), (-1,-1), 3),
        ('BOTTOMPADDING', (0,0), (-1,-1), 3),
    ]))
    elements.append(meta_table)
    elements.append(Spacer(1, 10))

    headers = [
        Paragraph("<b>Date</b>", cell_bold),
        Paragraph("<b>Voucher #</b>", cell_bold),
        Paragraph("<b>Month</b>", cell_bold),
        Paragraph("<b>Title / Purpose</b>", cell_bold),
        Paragraph("<b>Mode / Ref</b>", cell_bold),
        Paragraph("<b>Status</b>", cell_bold),
        Paragraph("<b>Amount (INR)</b>", cell_right_bold)
    ]
    table_rows = [headers]

    for v in all_vouchers:
        d_str = v.expense_date.strftime('%d-%b-%Y') if v.expense_date else (v.expense_month or '-')
        ref_text = f"{v.payment_mode or 'BANK'}" + (f"<br/>{v.reference_no}" if v.reference_no else "")
        status_color = '#16a34a' if (v.payment_status or '').upper() == 'PAID' else '#d97706'
        status_p = Paragraph(f"<font color='{status_color}'><b>{(v.payment_status or 'PAID').upper()}</b></font>", cell_style)

        table_rows.append([
            Paragraph(d_str, cell_style),
            Paragraph(v.voucher_no or f"EXP-{v.id}", cell_bold),
            Paragraph(v.expense_month or '-', cell_style),
            Paragraph(v.title or '-', cell_style),
            Paragraph(ref_text, cell_style),
            status_p,
            Paragraph(f"{v.amount:,.2f}", cell_right)
        ])

    table_rows.append([
        Paragraph("<b>TOTALS</b>", cell_bold),
        Paragraph("", cell_style),
        Paragraph("", cell_style),
        Paragraph(f"<b>{len(all_vouchers)} Lifetime Vouchers</b>", cell_bold),
        Paragraph("", cell_style),
        Paragraph("", cell_style),
        Paragraph(f"<b>INR {total_amount:,.2f}</b>", cell_right_bold)
    ])

    v_table = Table(table_rows, colWidths=[65, 75, 45, 150, 75, 45, 65])
    v_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#0f172a')),
        ('BOTTOMPADDING', (0,0), (-1,0), 4),
        ('TOPPADDING', (0,0), (-1,0), 4),
        ('GRID', (0,0), (-1,-1), 0.5, colors.HexColor('#e2e8f0')),
        ('ROWBACKGROUNDS', (0,1), (-1,-2), [colors.white, colors.HexColor('#f8fafc')]),
        ('LINEBELOW', (0,-1), (-1,-1), 1.5, colors.HexColor('#0f172a')),
        ('LINEABOVE', (0,-1), (-1,-1), 1, colors.HexColor('#0f172a')),
        ('TOPPADDING', (0,1), (-1,-1), 3),
        ('BOTTOMPADDING', (0,1), (-1,-1), 3),
    ]))
    for col_idx in range(len(headers)):
        table_rows[0][col_idx].style.textColor = colors.white

    elements.append(v_table)
    elements.append(Spacer(1, 12))
    elements.append(Paragraph("This is an authoritative computer-generated lifetime statement from Joitex Fiber IVM. Zero dummy figures.", sub_style))

    doc.build(elements)
    buf.seek(0)

    clean_filename = f"Lifetime_Statement_{re.sub(r'[^a-zA-Z0-9_-]', '_', paid_to_clean)}_{today_ist().strftime('%Y%m%d')}.pdf"
    return send_file(
        buf,
        mimetype='application/pdf',
        as_attachment=True,
        download_name=clean_filename
    )


@finance_bp.route('/expenses/clone-recurring', methods=['POST'])
@jwt_required()
@permission_required('finance:write')
def clone_recurring_expenses():
    """
    1-click recurring expense rollover:
    Copies recurring expenses from source_month (e.g. 2026-08) to target_month (e.g. 2026-09).
    Prevents duplicates by verifying existing records in target month.
    """
    data = request.get_json() or {}

    source_month = str(data.get('source_month', '')).strip()
    target_month = str(data.get('target_month', '')).strip()

    if not source_month or not target_month:
        return jsonify({'success': False, 'error': 'Both source_month and target_month are required.'}), 400

    # Query active recurring expenses in source month
    recurring_items = CompanyExpense.query.filter(
        CompanyExpense.expense_month == source_month,
        CompanyExpense.is_recurring == True,
        CompanyExpense.is_deleted == False
    ).all()

    if not recurring_items:
        return jsonify({
            'success': True,
            'cloned_count': 0,
            'message': f"No recurring expenses found in {source_month} to roll over."
        })

    # Find existing items in target month to prevent duplicates (including intentionally deleted items in target month)
    existing_target_items = CompanyExpense.query.filter(
        CompanyExpense.expense_month == target_month
    ).all()

    existing_commitments = {
        get_expense_commitment_key(e): e
        for e in existing_target_items
    }

    # Derive target expense date
    try:
        t_year, t_mon = map(int, target_month.split('-'))
        target_date = date(t_year, t_mon, min(today_ist().day, 28))
    except Exception:
        target_date = today_ist()

    identity = get_jwt_identity()
    user = User.query.filter_by(id=identity).first() if isinstance(identity, int) else User.query.filter_by(email=str(identity)).first()
    recorder_name = user.name if user and user.name else 'Finance Officer'

    cloned_list = []
    skipped_count = 0

    # Optional filter if caller sent specific IDs
    selected_ids = data.get('selected_ids')
    if selected_ids and isinstance(selected_ids, list):
        id_set = set(int(x) for x in selected_ids if str(x).isdigit())
        recurring_items = [item for item in recurring_items if item.id in id_set]

    for item in recurring_items:
        key = get_expense_commitment_key(item)
        if key in existing_commitments:
            skipped_count += 1
            continue

        voucher_no = generate_expense_voucher_no(item.category, target_date)

        new_expense = CompanyExpense(
            voucher_no=voucher_no,
            category=item.category,
            title=item.title,
            expense_month=target_month,
            expense_date=target_date,
            amount=item.amount,
            payment_status='PENDING', # Set to PENDING for accountant review
            payment_mode=item.payment_mode,
            payment_date=None,
            reference_no='',
            paid_to=item.paid_to,
            beneficiary_type=item.beneficiary_type,
            employee_id=item.employee_id,
            employee_name=item.employee_name,
            employee_phone=item.employee_phone,
            sim_number=item.sim_number,
            sim_operator=item.sim_operator,
            department=item.department,
            office_location=item.office_location,
            is_recurring=True,
            gst_rate=item.gst_rate,
            gst_amount=item.gst_amount,
            gst_number=item.gst_number,
            base_amount=item.base_amount,
            notes=f"Auto-generated from {source_month} recurring batch.",
            receipt_url='',
            recorded_by=recorder_name
        )
        db.session.add(new_expense)
        cloned_list.append(new_expense)

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to clone recurring expenses: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to clone recurring expenses'}), 500

    return jsonify({
        'success': True,
        'cloned_count': len(cloned_list),
        'skipped_count': skipped_count,
        'message': f"Successfully generated {len(cloned_list)} recurring expense vouchers for {target_month} ({skipped_count} skipped as already present).",
        'expenses': [e.to_dict() for e in cloned_list]
    })


STAFF_INFO_FILE = os.path.join(os.path.dirname(__file__), '..', 'staff_payroll_info.json')

def load_staff_payroll_info():
    try:
        if os.path.exists(STAFF_INFO_FILE):
            with open(STAFF_INFO_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
    except Exception as e:
        print(f"Error loading staff payroll info: {e}")
    return {}

def save_staff_payroll_info(data):
    try:
        with open(STAFF_INFO_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2)
        return True
    except Exception as e:
        print(f"Error saving staff payroll info: {e}")
        return False


@finance_bp.route('/expenses/staff-directory', methods=['GET'])
@jwt_required()
def get_staff_directory_for_expenses():
    """
    Unified staff directory querying system users and field engineers.
    Allows instant 1-click population of staff names, phone numbers, and departments.
    """
    staff_map = {}

    # Query system users
    try:
        users = User.query.filter_by(is_deleted=False).all()
        for u in users:
            name_key = (u.name or '').strip().lower()
            if not name_key:
                continue
            staff_map[name_key] = {
                'id': u.id,
                'name': u.name.strip(),
                'email': u.email or '',
                'phone': getattr(u, 'phone', '') or '',
                'role': u.role or 'Staff',
                'department': getattr(u, 'department', '') or (u.role.title() if u.role else 'Office'),
                'source': 'USER'
            }
    except Exception as e:
        print(f"Error querying users for staff directory: {e}")

    # Query field engineers
    try:
        engineers = Engineer.query.filter(Engineer.status != 'INACTIVE').all() if hasattr(Engineer, 'status') else Engineer.query.all()
        for eng in engineers:
            name_key = (eng.name or '').strip().lower()
            if not name_key:
                continue
            if name_key in staff_map:
                if not staff_map[name_key]['phone'] and eng.phone:
                    staff_map[name_key]['phone'] = eng.phone
                if eng.department:
                    staff_map[name_key]['department'] = eng.department
                staff_map[name_key]['engineer_id'] = eng.id
            else:
                staff_map[name_key] = {
                    'id': eng.id,
                    'engineer_id': eng.id,
                    'name': eng.name.strip(),
                    'email': eng.email or '',
                    'phone': eng.phone or '',
                    'role': 'Field Engineer',
                    'department': eng.department or 'Field Operations',
                    'source': 'ENGINEER'
                }
    except Exception as e:
        print(f"Error querying engineers for staff directory: {e}")

    # Enrich each staff member with profile info, base_salary, bank_info, notes
    payroll_profiles = load_staff_payroll_info()
    for name_key, s in staff_map.items():
        profile = payroll_profiles.get(name_key) or {}
        if profile.get('phone'):
            s['phone'] = profile['phone']
        if profile.get('department'):
            s['department'] = profile['department']

        # Base salary from profile, or from last recorded salary voucher
        if 'base_salary' in profile and profile['base_salary']:
            try:
                s['base_salary'] = float(profile['base_salary'])
            except (ValueError, TypeError):
                s['base_salary'] = 20000.0
        else:
            last_sal = CompanyExpense.query.filter(
                CompanyExpense.category == 'salary',
                CompanyExpense.paid_to.ilike(s['name']),
                CompanyExpense.is_deleted == False
            ).order_by(CompanyExpense.expense_date.desc(), CompanyExpense.id.desc()).first()
            if last_sal:
                s['base_salary'] = round(last_sal.amount, 2)
            else:
                role_l = (s.get('role') or '').lower()
                dept_l = (s.get('department') or '').lower()
                if 'admin' in role_l or 'management' in dept_l or 'accounts' in dept_l:
                    s['base_salary'] = 35000.0
                elif 'noc' in role_l or 'noc' in dept_l or 'inventory' in role_l or 'inventory' in dept_l:
                    s['base_salary'] = 25000.0
                elif 'engineer' in role_l or 'engineer' in dept_l:
                    s['base_salary'] = 20000.0
                else:
                    s['base_salary'] = 18000.0

        s['bank_info'] = profile.get('bank_info', '')
        s['notes'] = profile.get('notes', '')

    staff_list = sorted(list(staff_map.values()), key=lambda s: s['name'].lower())

    return jsonify({
        'success': True,
        'staff': staff_list,
        'count': len(staff_list)
    })


@finance_bp.route('/expenses/staff-info', methods=['POST'])
@jwt_required()
@permission_required('finance:write')
def update_staff_payroll_info():
    """Save or update employee additional info (base salary, bank/UPI, notes, phone, department)."""
    data = request.get_json() or {}
    name = str(data.get('name', '')).strip()
    if not name:
        return jsonify({'success': False, 'error': 'Employee name is required.'}), 400

    name_key = name.lower()
    profiles = load_staff_payroll_info()
    if name_key not in profiles:
        profiles[name_key] = {}

    if 'phone' in data:
        profiles[name_key]['phone'] = str(data['phone']).strip()
    if 'department' in data:
        profiles[name_key]['department'] = str(data['department']).strip()
    if 'base_salary' in data:
        try:
            profiles[name_key]['base_salary'] = float(data['base_salary'])
        except (ValueError, TypeError):
            pass
    if 'bank_info' in data:
        profiles[name_key]['bank_info'] = str(data['bank_info']).strip()
    if 'notes' in data:
        profiles[name_key]['notes'] = str(data['notes']).strip()

    save_staff_payroll_info(profiles)

    # Also sync to Engineer table if engineer exists
    eng = Engineer.query.filter(Engineer.name.ilike(name)).first()
    if eng:
        if 'phone' in data and data['phone']:
            eng.phone = str(data['phone']).strip()
        if 'department' in data and data['department']:
            eng.department = str(data['department']).strip()
        if 'notes' in data:
            eng.notes = str(data['notes']).strip()
        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            logger.error(f"[Finance Error] Failed to update engineer profile: {e}", exc_info=True)

    return jsonify({
        'success': True,
        'message': f"Payroll info for {name} saved successfully.",
        'profile': profiles[name_key]
    })


@finance_bp.route('/expenses/1-click-pay', methods=['POST'])
@jwt_required()
@permission_required('finance:write')
def one_click_pay_expense():
    """
    Unified payout handler for salaries and expenses.
    Supports instant 1-click or rich payment form submission with UTR, mode, and partial payments.
    """
    data = request.get_json() or {}
    expense_id = data.get('expense_id')

    identity = get_jwt_identity()
    user = User.query.filter_by(id=identity).first() if isinstance(identity, int) else User.query.filter_by(email=str(identity)).first()
    recorder_name = user.name if user and user.name else 'Finance Officer'

    if expense_id:
        expense = CompanyExpense.query.filter_by(id=int(expense_id), is_deleted=False).first_or_404()

        total_amount = round(expense.amount or 0.0, 2)
        current_paid = round(expense.paid_amount or 0.0, 2)
        if current_paid == 0.0 and (expense.payment_status or '').upper() == 'PAID':
            current_paid = total_amount
        outstanding_balance = max(0.0, round(total_amount - current_paid, 2))

        # Check if custom payment details were provided
        amount_val = data.get('amount')
        pay_amount = float(amount_val) if amount_val is not None else outstanding_balance
        if pay_amount <= 0:
            pay_amount = outstanding_balance if outstanding_balance > 0 else total_amount

        # Guard against overpayment
        if round(pay_amount - outstanding_balance, 2) > 0.01 and outstanding_balance > 0:
            pay_amount = outstanding_balance

        payment_mode = str(data.get('payment_mode', expense.payment_mode or 'BANK_TRANSFER')).strip().upper()
        reference_no = str(data.get('reference_no', '')).strip() or (expense.reference_no or '1-CLICK-PAY')

        date_str = str(data.get('payment_date', '')).strip()
        if date_str:
            try:
                pay_date = datetime.strptime(date_str, '%Y-%m-%d').date()
            except ValueError:
                pay_date = today_ist()
        else:
            pay_date = today_ist()

        notes = str(data.get('notes', '')).strip()

        new_paid = round(current_paid + pay_amount, 2)
        new_balance = max(0.0, round(total_amount - new_paid, 2))
        new_status = 'PAID' if new_balance <= 0.01 else 'PARTIALLY_PAID'

        expense.paid_amount = min(total_amount, new_paid)
        expense.payment_status = new_status
        expense.payment_date = pay_date
        expense.payment_mode = payment_mode
        expense.reference_no = reference_no

        try:
            history = json.loads(expense.payment_history_json or '[]')
        except Exception:
            history = []

        tx_entry = {
            'id': str(uuid.uuid4())[:8].upper(),
            'amount': round(pay_amount, 2),
            'payment_mode': payment_mode,
            'reference_no': reference_no,
            'payment_date': pay_date.isoformat(),
            'balance_after': round(new_balance, 2),
            'notes': notes,
            'recorded_by': recorder_name,
            'created_at': now_ist().isoformat()
        }
        history.append(tx_entry)
        expense.payment_history_json = json.dumps(history)

        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            logger.error(f"[Finance Error] Failed to process expense payment: {e}", exc_info=True)
            return jsonify({'success': False, 'error': 'Failed to update expense status'}), 500
        return jsonify({
            'success': True,
            'message': f"Expense {expense.voucher_no} updated: payment of INR {pay_amount:,.2f} recorded.",
            'expense': expense.to_dict()
        })

    # If salary disbursal on the fly
    category = str(data.get('category', 'salary')).strip().lower()
    paid_to = str(data.get('paid_to', '')).strip()
    amount_val = data.get('amount')
    month = str(data.get('expense_month', '')).strip() or today_ist().strftime('%Y-%m')

    if not paid_to:
        return jsonify({'success': False, 'error': 'Beneficiary / Employee name is required.'}), 400

    try:
        amount = float(amount_val)
        if amount <= 0:
            return jsonify({'success': False, 'error': 'Amount must be greater than zero.'}), 400
    except (ValueError, TypeError):
        return jsonify({'success': False, 'error': 'Valid numeric amount is required.'}), 400

    # Check if a salary voucher already exists for this person in this month
    existing = CompanyExpense.query.filter(
        CompanyExpense.category == category,
        CompanyExpense.expense_month == month,
        CompanyExpense.paid_to.ilike(paid_to),
        CompanyExpense.is_deleted == False
    ).first()

    if existing:
        existing.payment_status = 'PAID'
        existing.payment_date = today_ist()
        existing.amount = amount
        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            return jsonify({'success': False, 'error': 'Failed to update salary voucher'}), 500
        return jsonify({
            'success': True,
            'message': f"Salary voucher {existing.voucher_no} marked as PAID.",
            'expense': existing.to_dict()
        })

    # Otherwise create new voucher directly as PAID
    exp_date = today_ist()
    voucher_no = generate_expense_voucher_no(category, exp_date)
    title = f"{month} Salary - {paid_to}"

    # Lookup staff details
    dept = str(data.get('department', 'Field Operations')).strip()
    phone = str(data.get('employee_phone', '')).strip()

    pay_mode = str(data.get('payment_mode', 'BANK_TRANSFER')).strip().upper()
    ref_no = str(data.get('reference_no', '1-CLICK-PAY')).strip() or '1-CLICK-PAY'
    user_notes = str(data.get('notes', '')).strip()

    history_entry = [{
        'id': str(uuid.uuid4())[:8].upper(),
        'amount': round(amount, 2),
        'payment_mode': pay_mode,
        'reference_no': ref_no,
        'payment_date': exp_date.isoformat(),
        'balance_after': 0.0,
        'notes': user_notes or f"Salary payout recorded on {exp_date.isoformat()}.",
        'recorded_by': recorder_name,
        'created_at': now_ist().isoformat()
    }]

    new_expense = CompanyExpense(
        voucher_no=voucher_no,
        category=category,
        title=title,
        expense_month=month,
        expense_date=exp_date,
        amount=amount,
        paid_amount=amount,
        payment_status='PAID',
        payment_mode=pay_mode,
        payment_date=exp_date,
        reference_no=ref_no,
        payment_history_json=json.dumps(history_entry),
        paid_to=paid_to,
        beneficiary_type='EMPLOYEE',
        employee_name=paid_to,
        employee_phone=phone,
        department=dept,
        is_recurring=True,
        notes=user_notes or f"Salary payout recorded on {exp_date.isoformat()}.",
        recorded_by=recorder_name
    )
    db.session.add(new_expense)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': 'Failed to record salary voucher'}), 500

    return jsonify({
        'success': True,
        'message': f"Salary voucher {voucher_no} of INR {amount:,.2f} recorded as PAID.",
        'expense': new_expense.to_dict()
    })


@finance_bp.route('/expenses/batch-salary', methods=['POST'])
@jwt_required()
@permission_required('finance:write')
def batch_disburse_salaries():
    """
    One-click staff salary disbursal batch.
    Processes multiple employee salaries in an atomic database transaction.
    Prevents duplicate salary vouchers for the same employee in the same expense month.
    """
    data = request.get_json() or {}
    items = data.get('items', [])
    if not items or not isinstance(items, list):
        return jsonify({'success': False, 'error': 'Items list is required for batch salary disbursal.'}), 400

    expense_month = str(data.get('expense_month', '')).strip()
    if not expense_month or not re.match(r'^\d{4}-\d{2}$', expense_month):
        expense_month = today_ist().strftime('%Y-%m')

    expense_date_str = data.get('expense_date')
    if expense_date_str:
        try:
            expense_date = datetime.strptime(str(expense_date_str).strip(), '%Y-%m-%d').date()
        except ValueError:
            expense_date = today_ist()
    else:
        expense_date = today_ist()

    default_payment_mode = str(data.get('payment_mode', 'BANK_TRANSFER')).strip().upper()
    default_payment_status = str(data.get('payment_status', 'PAID')).strip().upper()
    if default_payment_status not in ('PAID', 'PENDING'):
        default_payment_status = 'PAID'

    default_reference_no = str(data.get('default_reference_no', '')).strip()

    # Get current user identity for audit trail
    identity = get_jwt_identity()
    user = User.query.filter_by(id=identity).first() if isinstance(identity, int) else User.query.filter_by(email=str(identity)).first()
    recorded_by = user.name if user and user.name else 'Finance Officer'

    # Check existing salary vouchers for this month to avoid duplicates
    existing_salaries = CompanyExpense.query.filter(
        CompanyExpense.expense_month == expense_month,
        CompanyExpense.category == 'salary',
        CompanyExpense.is_deleted == False
    ).all()
    existing_names = {e.paid_to.strip().lower() for e in existing_salaries if e.paid_to}

    created_expenses = []
    skipped_items = []
    total_disbursed = 0.0

    for item in items:
        emp_name = str(item.get('employee_name', '')).strip()
        if not emp_name:
            continue

        if emp_name.lower() in existing_names:
            skipped_items.append({
                'employee_name': emp_name,
                'reason': f"Salary already disbursed for {expense_month}"
            })
            continue

        # Calculate amount
        try:
            gross_amount = float(item.get('amount', 0) or 0)
            deduction = float(item.get('deduction', 0) or 0)
            net_amount = float(item.get('net_amount', gross_amount - deduction) or 0)
            if net_amount <= 0:
                if gross_amount <= 0:
                    continue
                net_amount = max(gross_amount - deduction, 0.0)
        except (ValueError, TypeError):
            continue

        if net_amount <= 0:
            continue

        pay_mode = str(item.get('payment_mode') or default_payment_mode).strip().upper()
        ref_no = str(item.get('reference_no') or default_reference_no or '').strip()
        pay_status = str(item.get('payment_status') or default_payment_status).strip().upper()
        if pay_status not in ('PAID', 'PENDING'):
            pay_status = 'PAID'

        department = str(item.get('department', '')).strip() or 'Operations'
        emp_phone = str(item.get('employee_phone', '')).strip()
        emp_id = item.get('employee_id')
        try:
            emp_id = int(emp_id) if emp_id else None
        except (ValueError, TypeError):
            emp_id = None

        item_notes = str(item.get('notes', '')).strip()
        if not item_notes and deduction > 0:
            item_notes = f"Gross Salary: Rs.{gross_amount:,.2f}, Advance Deductions: Rs.{deduction:,.2f}"

        # Generate unique sequential voucher number
        voucher_no = generate_expense_voucher_no('salary', expense_date)

        exp = CompanyExpense(
            voucher_no=voucher_no,
            category='salary',
            title=f"{expense_month} Salary - {emp_name}",
            expense_month=expense_month,
            expense_date=expense_date,
            amount=round(net_amount, 2),
            payment_status=pay_status,
            payment_mode=pay_mode,
            payment_date=expense_date if pay_status == 'PAID' else None,
            reference_no=ref_no,
            paid_to=emp_name,
            beneficiary_type='EMPLOYEE',
            employee_id=emp_id,
            employee_name=emp_name,
            employee_phone=emp_phone,
            department=department,
            is_recurring=True,
            notes=item_notes,
            recorded_by=recorded_by
        )
        db.session.add(exp)
        # Flush so the next iteration generates the next sequential voucher number
        db.session.flush()

        created_expenses.append(exp)
        existing_names.add(emp_name.lower())
        total_disbursed += net_amount

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to generate salary vouchers: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to generate salary vouchers'}), 500

    return jsonify({
        'success': True,
        'message': f"Successfully generated {len(created_expenses)} salary vouchers for {expense_month} totaling Rs.{total_disbursed:,.2f}.",
        'created_count': len(created_expenses),
        'skipped_count': len(skipped_items),
        'total_disbursed': round(total_disbursed, 2),
        'skipped_details': skipped_items,
        'vouchers': [e.to_dict() for e in created_expenses]
    })


@finance_bp.route('/expenses/migrate-legacy-categories', methods=['POST'])
@permission_required('finance:write')
def migrate_legacy_expense_categories():
    """
    Safely migrates historical CompanyExpense records from legacy category names
    to the authoritative 10 operational expense categories.
    """
    mapping = {
        'sim_recharge': 'mobile_recharge',
        'electricity_utility': 'electricity_bill',
        'fuel_travel': 'vehicle_fuel',
        'tea_pantry': 'office_tea',
        'internet_bandwidth': 'bandwidth',
        'marketing': 'advertisement',
        'other': 'general'
    }
    migrated_count = 0
    try:
        for old_cat, new_cat in mapping.items():
            records = CompanyExpense.query.filter_by(category=old_cat).all()
            for r in records:
                r.category = new_cat
                migrated_count += 1
        if migrated_count > 0:
            db.session.commit()
            logger.info(f"Migrated {migrated_count} expense records to modern categories")
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Migration Error] {e}", exc_info=True)
        return jsonify({'success': False, 'error': f"Migration failed: {str(e)}"}), 500

    return jsonify({
        'success': True,
        'message': f"Successfully migrated {migrated_count} expense records to modern categories.",
        'migrated_count': migrated_count
    })


@finance_bp.route('/expenses/presets', methods=['GET'])
@jwt_required()
def get_expense_presets():
    """Return standard quick-click presets for UI buttons."""
    return jsonify({
        'success': True,
        'categories': [
            {'id': 'salary', 'label': 'Staff Salary & Payroll', 'icon': 'bi-cash-stack', 'color': 'success'},
            {'id': 'office_rent', 'label': 'Office Rent', 'icon': 'bi-building', 'color': 'warning'},
            {'id': 'mobile_recharge', 'label': 'Mobile recharge', 'icon': 'bi-phone', 'color': 'primary'},
            {'id': 'electricity_bill', 'label': 'Electricity Bill', 'icon': 'bi-lightning-charge', 'color': 'danger'},
            {'id': 'vehicle_fuel', 'label': 'Vehicle Fuel', 'icon': 'bi-fuel-pump', 'color': 'info'},
            {'id': 'office_tea', 'label': 'Office Tea', 'icon': 'bi-cup-hot', 'color': 'warning'},
            {'id': 'fiber_rent', 'label': 'Fiber Rent', 'icon': 'bi-bezier2', 'color': 'secondary'},
            {'id': 'bandwidth', 'label': 'Bandwidth', 'icon': 'bi-router', 'color': 'indigo'},
            {'id': 'ott_iptv', 'label': 'OTT/IPTV', 'icon': 'bi-tv', 'color': 'teal'},
            {'id': 'general', 'label': 'General', 'icon': 'bi-receipt', 'color': 'dark'},
            {'id': 'advertisement', 'label': 'advertisement', 'icon': 'bi-megaphone', 'color': 'purple'}
        ],
        'sim_plans': [
            {'operator': 'Jio', 'amount': 299, 'validity': '28 Days', 'data': '1.5 GB/Day', 'badge': 'Popular'},
            {'operator': 'Jio', 'amount': 349, 'validity': '28 Days', 'data': '2.0 GB/Day', 'badge': 'Unlimited 5G'},
            {'operator': 'Airtel', 'amount': 379, 'validity': '1 Month', 'data': '2.0 GB/Day', 'badge': 'Std'},
            {'operator': 'All', 'amount': 479, 'validity': '56 Days', 'data': '1.5 GB/Day', 'badge': '2 Months'},
            {'operator': 'All', 'amount': 719, 'validity': '84 Days', 'data': '1.5 GB/Day', 'badge': '3 Months'},
            {'operator': 'All', 'amount': 2999, 'validity': '365 Days', 'data': '2.5 GB/Day', 'badge': 'Annual'}
        ],
        'office_locations': [
            'Head Office (Kothrud)',
            'Baner Main POP Hub',
            'Viman Nagar Distribution Point',
            'Hinjewadi Tech POP',
            'Wakad Optical Hub',
            'Hadapsar Station'
        ],
        'salary_presets': [15000, 18000, 20000, 22000, 25000, 30000, 35000, 40000, 50000],
        'petty_cash_presets': [50, 100, 200, 300, 500, 1000, 2000]
    })


# =============================================================================
# PURCHASED MATERIAL ORDERS, ACTION PAY & CA GST MONTHLY LEDGER
# =============================================================================
MATERIAL_PAYMENTS_FILE = os.path.join(os.path.dirname(__file__), '..', 'material_payments.json')

def load_material_payments():
    try:
        if os.path.exists(MATERIAL_PAYMENTS_FILE):
            with open(MATERIAL_PAYMENTS_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
    except Exception as e:
        print(f"Error loading material payments: {e}")
    return {}

def save_material_payments(data):
    try:
        with open(MATERIAL_PAYMENTS_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2)
        return True
    except Exception as e:
        print(f"Error saving material payments: {e}")
        return False


@finance_bp.route('/purchased-materials', methods=['GET'])
@jwt_required()
def get_purchased_material_orders():
    """
    Fetch all purchased material orders across Goods Receipt Notes (GRNs)
    and Purchase Orders for the finance module and CA GST reconciliation.
    """
    month = request.args.get('month', '').strip()
    vendor_id = request.args.get('vendor_id', '').strip()
    status_filter = request.args.get('status', '').strip().upper() # ALL, PAID, UNPAID

    payments = load_material_payments()
    results = []

    # 1. Query GRNs (Inward received material orders with GST invoices)
    # Strictly filter verified GRNs only: Unverified entries are pending delivery/matching and must not show in Finance module till verified.
    grn_query = GRN.query.filter(GRN.is_verified == True).order_by(GRN.created_at.desc())
    if vendor_id and vendor_id.isdigit():
        grn_query = grn_query.filter_by(vendor_id=int(vendor_id))

    grns = grn_query.all()
    for g in grns:
        inv_date_str = g.invoice_date.isoformat() if g.invoice_date else (g.created_at.strftime('%Y-%m-%d') if g.created_at else today_ist().isoformat())
        rec_month = inv_date_str[:7]
        if month and rec_month != month:
            continue

        key = f"GRN-{g.id}"
        pmt_info = payments.get(key)

        # Also check CompanyExpense for matching payment
        if not pmt_info:
            exp_match = CompanyExpense.query.filter(
                CompanyExpense.category.in_(['material_purchase', 'vendor_payment']),
                CompanyExpense.is_deleted == False,
                (CompanyExpense.reference_no.ilike(f"%{g.grn_number}%") | CompanyExpense.title.ilike(f"%{g.grn_number}%") | (CompanyExpense.reference_no == g.invoice_number if g.invoice_number else False))
            ).first()
            if exp_match:
                pmt_info = {
                    'status': 'PAID',
                    'amount': exp_match.amount,
                    'payment_date': exp_match.payment_date.isoformat() if exp_match.payment_date else exp_match.expense_date.isoformat(),
                    'payment_mode': exp_match.payment_mode or 'BANK_TRANSFER',
                    'bank_name': 'Bank Transfer',
                    'reference_no': exp_match.reference_no or exp_match.voucher_no,
                    'voucher_no': exp_match.voucher_no,
                    'recorded_by': exp_match.recorded_by or 'Finance Officer',
                    'notes': exp_match.notes or '',
                    'expense_id': exp_match.id
                }

        is_paid = bool(pmt_info and pmt_info.get('status') == 'PAID')
        current_status = 'PAID' if is_paid else 'UNPAID'
        if status_filter and status_filter != 'ALL' and current_status != status_filter:
            continue

        # Line items
        items_list = []
        calc_items_taxable = 0.0
        calc_items_gst = 0.0
        if g.items:
            for itm in g.items:
                qty = itm.quantity or 1
                u_price = float(itm.unit_price or 0.0)
                t_price = getattr(itm, 'total_price', None)
                if t_price is None or t_price == 0.0:
                    t_price = round(qty * u_price, 2)
                else:
                    t_price = float(t_price)
                g_rate = float(getattr(itm, 'gst_rate', 0.0) or 0.0)
                i_gst = round(t_price * (g_rate / 100.0), 2)
                i_gross = round(t_price + i_gst, 2)

                calc_items_taxable += t_price
                calc_items_gst += i_gst

                items_list.append({
                    'material_name': itm.material.name if (itm.material and itm.material.name) else 'Material Item',
                    'unit': itm.material.unit if (itm.material and itm.material.unit) else 'pcs',
                    'quantity': qty,
                    'unit_price': u_price,
                    'total_amount': t_price,
                    'gst_rate': g_rate,
                    'gst_amount': i_gst,
                    'total_with_tax': i_gross
                })

        subtotal = float(g.subtotal or 0.0)
        if subtotal <= 0 and calc_items_taxable > 0:
            subtotal = round(calc_items_taxable, 2)

        gst_amt = float(g.gst_amount or 0.0)
        if gst_amt <= 0 and calc_items_gst > 0:
            gst_amt = round(calc_items_gst, 2)

        tot_amt = float(g.total_amount or 0.0)
        if tot_amt <= 0:
            tot_amt = round(subtotal + gst_amt, 2)
        elif tot_amt <= subtotal and gst_amt > 0:
            tot_amt = round(subtotal + gst_amt, 2)
        if tot_amt <= 0 and g.physical_invoice_total:
            tot_amt = float(g.physical_invoice_total)

        cgst = round(gst_amt / 2.0, 2)
        sgst = round(gst_amt / 2.0, 2)
        effective_rate = float(g.gst_rate or 0.0)
        if effective_rate <= 0 and subtotal > 0 and gst_amt > 0:
            effective_rate = round((gst_amt / subtotal) * 100.0, 1)

        has_gst_flag = bool(g.has_gst or gst_amt > 0)

        results.append({
            'id': g.id,
            'order_type': 'GRN',
            'voucher_no': g.grn_number,
            'po_id': g.po_id,
            'po_number': g.po.po_number if g.po else None,
            'invoice_number': g.invoice_number or g.grn_number,
            'invoice_date': inv_date_str,
            'month': rec_month,
            'receiving_company': getattr(g, 'receiving_company', 'Connectspacelink Infomedia P Ltd') or 'Connectspacelink Infomedia P Ltd',
            'vendor_id': g.vendor_id,
            'vendor_name': g.vendor.name if g.vendor else 'General Supplier',
            'vendor_gstin': g.vendor.gst_number if g.vendor else '',
            'vendor_phone': g.vendor.phone if g.vendor else '',
            'vendor_address': g.vendor.address if g.vendor else '',
            'subtotal': round(subtotal, 2),
            'has_gst': has_gst_flag,
            'gst_rate': round(effective_rate, 1),
            'gst_amount': round(gst_amt, 2),
            'cgst_amount': cgst,
            'sgst_amount': sgst,
            'total_amount': round(tot_amt, 2),
            'items': items_list,
            'items_count': len(items_list),
            'items_summary': ', '.join([f"{it['material_name']} x{it['quantity']}" for it in items_list[:3]]) + (f" +{len(items_list)-3} more" if len(items_list) > 3 else ''),
            'payment_status': current_status,
            'payment_details': pmt_info,
            'created_at': format_iso_ist(g.created_at)
        })

    # 2. Query PurchaseOrders that don't have a GRN yet
    po_query = PurchaseOrder.query.order_by(PurchaseOrder.created_at.desc())
    if vendor_id and vendor_id.isdigit():
        po_query = po_query.filter_by(vendor_id=int(vendor_id))

    existing_po_ids_in_grn = {g.po_id for g in GRN.query.filter(GRN.po_id.isnot(None)).all()}
    pos = po_query.all()
    for p in pos:
        if p.id in existing_po_ids_in_grn:
            continue

        created_date_str = p.created_at.strftime('%Y-%m-%d') if p.created_at else today_ist().isoformat()
        po_month = created_date_str[:7]
        if month and po_month != month:
            continue

        key = f"PO-{p.id}"
        pmt_info = payments.get(key)
        is_paid = bool(pmt_info and pmt_info.get('status') == 'PAID')
        current_status = 'PAID' if is_paid else 'UNPAID'
        if status_filter and status_filter != 'ALL' and current_status != status_filter:
            continue

        po_dict = p.to_dict()
        subtotal = float(po_dict.get('subtotal', 0.0))
        gst_amt = float(po_dict.get('tax', 0.0))
        tot_amt = float(po_dict.get('total', 0.0))

        items_list = []
        if p.items:
            for itm in p.items:
                qty = itm.quantity or 1
                u_price = float(itm.unit_price or 0.0)
                tax_amt = float(getattr(itm, 'tax', 0.0) or 0.0)
                items_list.append({
                    'material_name': itm.material.name if (itm.material and itm.material.name) else 'Material Item',
                    'unit': itm.material.unit if (itm.material and itm.material.unit) else 'pcs',
                    'quantity': qty,
                    'unit_price': u_price,
                    'total_amount': round((qty * u_price) + tax_amt, 2)
                })

        cgst = round(gst_amt / 2.0, 2)
        sgst = round(gst_amt / 2.0, 2)

        results.append({
            'id': p.id,
            'order_type': 'PO',
            'voucher_no': p.po_number,
            'po_id': p.id,
            'po_number': p.po_number,
            'invoice_number': p.po_number,
            'invoice_date': created_date_str,
            'month': po_month,
            'receiving_company': 'Connectspacelink Infomedia P Ltd',
            'vendor_id': p.vendor_id,
            'vendor_name': p.vendor.name if p.vendor else 'General Supplier',
            'vendor_gstin': p.vendor.gst_number if p.vendor else '',
            'vendor_phone': p.vendor.phone if p.vendor else '',
            'vendor_address': p.vendor.address if p.vendor else '',
            'subtotal': round(subtotal, 2),
            'has_gst': gst_amt > 0,
            'gst_rate': round(p.gst_percent or 18.0, 1),
            'gst_amount': round(gst_amt, 2),
            'cgst_amount': cgst,
            'sgst_amount': sgst,
            'total_amount': round(tot_amt, 2),
            'items': items_list,
            'items_count': len(items_list),
            'items_summary': ', '.join([f"{it['material_name']} x{it['quantity']}" for it in items_list[:3]]) + (f" +{len(items_list)-3} more" if len(items_list) > 3 else ''),
            'payment_status': current_status,
            'payment_details': pmt_info,
            'created_at': format_iso_ist(p.created_at)
        })

    # Sort results newest date first
    results.sort(key=lambda r: (r['invoice_date'] or '', r['voucher_no'] or ''), reverse=True)

    # Compute CA GST stats
    total_taxable = sum(r['subtotal'] for r in results)
    total_gst = sum(r['gst_amount'] for r in results)
    total_invoiced = sum(r['total_amount'] for r in results)
    total_paid = sum(r['total_amount'] for r in results if r['payment_status'] == 'PAID')
    total_unpaid = sum(r['total_amount'] for r in results if r['payment_status'] == 'UNPAID')

    summary_stats = {
        'total_orders': len(results),
        'total_taxable': round(total_taxable, 2),
        'total_cgst': round(total_gst / 2.0, 2),
        'total_sgst': round(total_gst / 2.0, 2),
        'total_gst': round(total_gst, 2),
        'total_invoiced': round(total_invoiced, 2),
        'total_paid': round(total_paid, 2),
        'total_unpaid': round(total_unpaid, 2),
        'itc_claimable': round(total_gst, 2),
        'paid_count': len([r for r in results if r['payment_status'] == 'PAID']),
        'unpaid_count': len([r for r in results if r['payment_status'] == 'UNPAID'])
    }

    return jsonify({
        'success': True,
        'count': len(results),
        'orders': results,
        'summary': summary_stats,
        'stats': summary_stats
    })


@finance_bp.route('/purchased-materials/pay', methods=['POST'])
@jwt_required()
@permission_required('finance:write')
def pay_purchased_material_order():
    """
    Action Pay: One-click payment disbursal for purchased material orders.
    Records the payout in CompanyExpense and marks the order as PAID.
    """
    data = request.get_json() or {}
    order_type = str(data.get('order_type', 'GRN')).strip().upper()
    order_id = data.get('order_id')
    if not order_id:
        return jsonify({'success': False, 'error': 'Order ID is required.'}), 400

    order_id = int(order_id)
    payments = load_material_payments()
    key = f"{order_type}-{order_id}"

    vendor_name = 'Vendor'
    invoice_no = ''
    amount = 0.0

    if order_type == 'GRN':
        grn = GRN.query.get_or_404(order_id)
        if not grn.is_verified:
            return jsonify({'error': 'Cannot record payment for an unverified purchased material entry. Please verify the receipt first.'}), 400
        vendor_name = grn.vendor.name if grn.vendor else 'Material Supplier'
        invoice_no = grn.invoice_number or grn.grn_number
        amount = float(grn.total_amount or (grn.subtotal + (grn.gst_amount or 0.0)))
        if amount <= 0 and grn.physical_invoice_total:
            amount = float(grn.physical_invoice_total)
    else:
        po = PurchaseOrder.query.get_or_404(order_id)
        vendor_name = po.vendor.name if po.vendor else 'Material Supplier'
        invoice_no = po.po_number
        po_dict = po.to_dict()
        amount = float(po_dict.get('total', 0.0))

    custom_amount = data.get('amount')
    if custom_amount:
        try:
            amt_val = float(custom_amount)
            if amt_val > 0:
                amount = amt_val
        except (ValueError, TypeError):
            pass

    payment_mode = str(data.get('payment_mode', 'BANK_TRANSFER')).strip().upper()
    bank_name = str(data.get('bank_name', 'Bharat Bank')).strip() or 'Bharat Bank'
    ref_no = str(data.get('reference_no', '')).strip()
    if not ref_no:
        ref_no = f"PAY-NEFT-{random.randint(1000, 9999)}"

    pay_date_str = str(data.get('payment_date', '')).strip()
    try:
        pay_date = datetime.strptime(pay_date_str, '%Y-%m-%d').date() if pay_date_str else today_ist()
    except ValueError:
        pay_date = today_ist()

    identity = get_jwt_identity()
    user = User.query.filter_by(id=identity).first() if isinstance(identity, int) else User.query.filter_by(email=str(identity)).first()
    recorder_name = user.name if user and user.name else 'Finance Officer'

    voucher_no = generate_expense_voucher_no('vendor_payment', pay_date)
    grn_base = round(float(grn.subtotal or 0.0), 2) if (order_type == 'GRN' and hasattr(grn, 'subtotal')) else None
    grn_gst = round(float(grn.gst_amount or 0.0), 2) if (order_type == 'GRN' and hasattr(grn, 'gst_amount')) else None
    grn_rate = round(float(grn.gst_rate or 0.0), 2) if (order_type == 'GRN' and hasattr(grn, 'gst_rate')) else None
    grn_gstin = grn.vendor.gst_number if (order_type == 'GRN' and grn.vendor and grn.vendor.gst_number) else None

    exp = CompanyExpense(
        voucher_no=voucher_no,
        category='material_purchase',
        title=f"Payment for Material Order - {invoice_no} ({vendor_name})",
        expense_month=pay_date.strftime('%Y-%m'),
        expense_date=pay_date,
        amount=round(amount, 2),
        paid_amount=round(amount, 2),
        base_amount=grn_base,
        gst_amount=grn_gst,
        gst_rate=grn_rate,
        gst_number=grn_gstin,
        payment_status='PAID',
        payment_mode=payment_mode,
        payment_date=pay_date,
        reference_no=ref_no,
        paid_to=vendor_name,
        beneficiary_type='VENDOR',
        notes=f"Disbursed via {bank_name} for {order_type} #{invoice_no}.",
        recorded_by=recorder_name
    )
    db.session.add(exp)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Finance Error] Failed to record vendor disbursement: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to record vendor disbursement'}), 500

    payments[key] = {
        'status': 'PAID',
        'amount': round(amount, 2),
        'payment_date': pay_date.isoformat(),
        'payment_mode': payment_mode,
        'bank_name': bank_name,
        'reference_no': ref_no,
        'voucher_no': voucher_no,
        'recorded_by': recorder_name,
        'notes': exp.notes,
        'expense_id': exp.id
    }
    save_material_payments(payments)

    return jsonify({
        'success': True,
        'message': f"Payment of Rs.{amount:,.2f} recorded successfully for {invoice_no}.",
        'expense': exp.to_dict(),
        'payment': payments[key]
    })


@finance_bp.route('/purchased-materials/revert', methods=['POST'])
@jwt_required()
@permission_required('finance:write')
def revert_purchased_material_payment():
    """
    Revert / delete a material order payment transaction and safely return
    the order to UNPAID status. Marks the linked CompanyExpense as deleted.
    """
    data = request.get_json() or {}
    order_type = str(data.get('order_type', 'GRN')).strip().upper()
    order_id = data.get('order_id')
    if not order_id:
        return jsonify({'success': False, 'error': 'Order ID is required.'}), 400

    order_id = int(order_id)
    key = f"{order_type}-{order_id}"
    payments = load_material_payments()

    pmt_info = payments.get(key)
    expense_id = pmt_info.get('expense_id') if pmt_info else None

    # If expense_id not in payment info, search for matching CompanyExpense
    if not expense_id:
        if order_type == 'GRN':
            grn = db.session.get(GRN, order_id)
            if grn:
                exp_match = CompanyExpense.query.filter(
                    CompanyExpense.category.in_(['material_purchase', 'vendor_payment']),
                    CompanyExpense.is_deleted == False,
                    (CompanyExpense.reference_no.ilike(f"%{grn.grn_number}%") | CompanyExpense.title.ilike(f"%{grn.grn_number}%") | (CompanyExpense.reference_no == grn.invoice_number if grn.invoice_number else False))
                ).first()
                if exp_match:
                    expense_id = exp_match.id

    if expense_id:
        exp = db.session.get(CompanyExpense, expense_id)
        if exp:
            exp.is_deleted = True
            exp.deleted_at = now_ist()
            try:
                db.session.commit()
            except Exception as e:
                db.session.rollback()
                logger.error(f"[Finance Error] Failed to delete linked expense #{expense_id}: {e}", exc_info=True)

    if key in payments:
        del payments[key]
        save_material_payments(payments)

    user_id = get_jwt_identity()
    user = db.session.get(User, user_id) if user_id else None
    user_name = user.name if (user and user.name) else (user.email if user else 'System Admin')

    log_audit(
        user_id=user_id,
        user_name=user_name,
        action='REVERT',
        module='FINANCE_MATERIAL_PURCHASE',
        record_id=order_id,
        old_val=pmt_info,
        new_val={'status': 'UNPAID', 'payment_status': 'UNPAID'}
    )

    return jsonify({
        'success': True,
        'message': f"Payment for {order_type} #{order_id} reverted successfully. Order is now UNPAID."
    })


@finance_bp.route('/ca-gst-ledger', methods=['GET'])
@jwt_required()
def get_ca_gst_ledger_data():
    """
    Generate complete Tally / ERP style Ledger Account Statement
    matching CA requirements for GST filing and Input Tax Credit (ITC) claiming.
    """
    month = request.args.get('month', '').strip()
    vendor_id = request.args.get('vendor_id', '').strip()
    company_name = request.args.get('company', 'Connectspacelink Infomedia P Ltd').strip()

    # Query vendor info if specified
    vendor_obj = None
    if vendor_id and vendor_id.isdigit():
        vendor_obj = InventoryVendor.query.get(int(vendor_id))

    ledger_entries = []

    # Fetch orders
    orders_resp = get_purchased_material_orders().json or {}
    orders = orders_resp.get('orders', [])

    for ord_item in orders:
        if vendor_id and str(ord_item['vendor_id']) != str(vendor_id):
            continue

        inv_date = ord_item['invoice_date'] or today_ist().isoformat()
        inv_no = ord_item['invoice_number'] or ord_item['voucher_no']
        v_name = ord_item['vendor_name']
        amt = ord_item['total_amount']

        try:
            d_obj = datetime.strptime(inv_date, '%Y-%m-%d')
            date_display = d_obj.strftime('%d-%b-%y')
        except Exception:
            date_display = inv_date

        ledger_entries.append({
            'raw_date': inv_date,
            'date': date_display,
            'particulars': f"To GST PURCHASE - {v_name}",
            'vch_type': 'Purchase',
            'vch_no': inv_no,
            'debit': amt,
            'credit': 0.0,
            'is_debit': True,
            'gst_info': {
                'taxable': ord_item['subtotal'],
                'gst_rate': ord_item['gst_rate'],
                'gst_amount': ord_item['gst_amount'],
                'cgst': ord_item['cgst_amount'],
                'sgst': ord_item['sgst_amount'],
                'vendor_gstin': ord_item['vendor_gstin']
            }
        })

        if ord_item['payment_status'] == 'PAID' and ord_item.get('payment_details'):
            pmt = ord_item['payment_details']
            p_date = pmt.get('payment_date') or inv_date
            try:
                pd_obj = datetime.strptime(p_date, '%Y-%m-%d')
                p_date_display = pd_obj.strftime('%d-%b-%y')
            except Exception:
                p_date_display = p_date

            bank_label = pmt.get('bank_name') or 'Bharat Bank'
            ref_no = pmt.get('reference_no') or '1168'
            p_amt = float(pmt.get('amount') or amt)

            ledger_entries.append({
                'raw_date': p_date,
                'date': p_date_display,
                'particulars': f"By {bank_label}",
                'vch_type': 'Payment',
                'vch_no': ref_no,
                'debit': 0.0,
                'credit': p_amt,
                'is_debit': False
            })

    # Sort ledger entries chronologically
    ledger_entries.sort(key=lambda x: (x['raw_date'], 0 if x['is_debit'] else 1))

    total_debit = sum(e['debit'] for e in ledger_entries)
    total_credit = sum(e['credit'] for e in ledger_entries)
    closing_balance = round(total_debit - total_credit, 2)
    grand_total = max(total_debit, total_credit + max(closing_balance, 0.0))

    if ledger_entries:
        first_date = ledger_entries[0]['date']
        last_date = ledger_entries[-1]['date']
        period_str = f"{first_date} to {last_date}"
    else:
        period_str = f"Period: {month or today_ist().strftime('%B %Y')}"

    return jsonify({
        'success': True,
        'company': {
            'name': company_name,
            'account_title': 'Ledger Account',
            'address': 'Sn No 48/1 ,Shop No 13, Shree Ganesh Vishwa Society, Gokul Nagar ,Katraj Kondhawa Road, Pune 411048',
            'phone': '9422344321 / 8484924443',
            'gstin': '27ABCDE1234F1Z5'
        },
        'vendor': {
            'name': vendor_obj.name if vendor_obj else 'Ascent Security Solutions',
            'address': vendor_obj.address if (vendor_obj and vendor_obj.address) else 'Ground Floor, Premanjali Building, Opp Elora Palace, Near Hemi Classic, Balajinagar, Pune .411043',
            'phone': vendor_obj.phone if (vendor_obj and vendor_obj.phone) else '9422344321 / 8484924443',
            'gstin': vendor_obj.gst_number if (vendor_obj and vendor_obj.gst_number) else '27AALFA8920C1Z8'
        },
        'period': period_str,
        'entries': ledger_entries,
        'summary': {
            'total_debit': round(total_debit, 2),
            'total_credit': round(total_credit, 2),
            'closing_balance': closing_balance,
            'grand_total': round(grand_total, 2)
        },
        'stats': orders_resp.get('stats', {})
    })


@finance_bp.route('/ca-gst-ledger/pdf', methods=['GET'])
@jwt_required(optional=True)
def download_ca_gst_ledger_pdf():
    """
    Downloadable A4 Ledger Statement in PDF format.
    Renders the exact format shown in the user's reference image:
    Header, Date, Particulars, Vch Type, Vch No, Debit, Credit, Closing Balance, balanced totals.
    Supports JWT via Bearer Header, Cookie, or '?token=' query parameter.
    """
    user_id = get_jwt_identity()
    if not user_id:
        return jsonify({
            'success': False,
            'error': 'Unauthorized: Please log in to download the CA ledger PDF.'
        }), 401

    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib import colors
    except ImportError:
        logger.error("[Finance PDF] reportlab package is not installed on this system.")
        return jsonify({
            'success': False,
            'error': 'The reportlab PDF generation engine is not installed on this server. Please install it using: pip install reportlab'
        }), 501

    try:
        resp = get_ca_gst_ledger_data()
        data = resp.get_json() if hasattr(resp, 'get_json') else (getattr(resp, 'json', None) or {})
        if not data or not isinstance(data, dict):
            data = {}

        company = data.get('company', {})
        vendor = data.get('vendor', {})
        period = data.get('period', 'Statement Period')
        entries = data.get('entries', [])
        summary = data.get('summary', {})
        stats = data.get('stats', {})

        buf = BytesIO()
        doc = SimpleDocTemplate(
            buf,
            pagesize=A4,
            rightMargin=36,
            leftMargin=36,
            topMargin=36,
            bottomMargin=36
        )

        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            'DocTitle',
            parent=styles['Normal'],
            fontName='Helvetica-Bold',
            fontSize=11,
            leading=14,
            textColor=colors.black
        )
        sub_style = ParagraphStyle(
            'DocSub',
            parent=styles['Normal'],
            fontName='Helvetica',
            fontSize=8,
            leading=11,
            textColor=colors.black
        )
        period_style = ParagraphStyle(
            'DocPeriod',
            parent=styles['Normal'],
            fontName='Helvetica-Bold',
            fontSize=8,
            leading=11,
            textColor=colors.black
        )

        elements = []

        # Vendor / Counterparty Header
        elements.append(Paragraph(f"<b>{vendor.get('name', 'Ascent Security Solutions')}</b>", title_style))
        v_addr = vendor.get('address', 'Ground Floor ,Premanjali Building, Opp Elora Palace , Pune .411043')
        elements.append(Paragraph(v_addr, sub_style))
        elements.append(Paragraph(vendor.get('phone', '9422344321 / 8484924443'), sub_style))
        if vendor.get('gstin'):
            elements.append(Paragraph(f"GSTIN: {vendor.get('gstin')}", sub_style))

        elements.append(Spacer(1, 6))

        # Receiving Company Header
        elements.append(Paragraph(f"<b>{company.get('name', 'Connectspacelink Infomedia P Ltd')}</b>", title_style))
        elements.append(Paragraph("Ledger Account", sub_style))
        c_addr = company.get('address', 'Sn No 48/1 ,Shop No 13, Shree Ganesh Vishwa Society , Gokul Nagar ,Katraj Kondhawa Road Pune 411048')
        elements.append(Paragraph(c_addr, sub_style))

        elements.append(Spacer(1, 10))
        elements.append(Paragraph(f"<b>{period}</b>", period_style))
        elements.append(Spacer(1, 6))

        # Main Ledger Table
        table_data = [
            ['Date', 'Particulars', 'Vch Type', 'Vch No.', 'Debit', 'Credit']
        ]

        for item in entries:
            d_val = f"{item['debit']:,.2f}" if item.get('debit', 0) > 0 else ""
            c_val = f"{item['credit']:,.2f}" if item.get('credit', 0) > 0 else ""
            table_data.append([
                str(item.get('date', '')),
                str(item.get('particulars', '')),
                str(item.get('vch_type', '')),
                str(item.get('vch_no', '')),
                d_val,
                c_val
            ])

        tot_deb = summary.get('total_debit', 0.0)
        tot_crd = summary.get('total_credit', 0.0)
        cls_bal = summary.get('closing_balance', 0.0)
        grd_tot = summary.get('grand_total', 0.0)

        # Subtotal row
        table_data.append([
            '', '', '', '', f"{tot_deb:,.2f}", f"{tot_crd:,.2f}" if tot_crd > 0 else ""
        ])

        # By Closing Balance row
        has_closing = False
        if cls_bal != 0:
            has_closing = True
            table_data.append([
                '', 'By Closing Balance', '', '', '', f"{cls_bal:,.2f}"
            ])

        # Final Grand Balanced Total row
        table_data.append([
            '', '', '', '', f"{grd_tot:,.2f}", f"{grd_tot:,.2f}"
        ])

        col_widths = [65, 175, 55, 95, 65, 65]
        ledger_table = Table(table_data, colWidths=col_widths, repeatRows=1)

        t_style = [
            ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
            ('FONTSIZE', (0,0), (-1,-1), 8),
            ('LEADING', (0,0), (-1,-1), 10),
            ('BOTTOMPADDING', (0,0), (-1,-1), 2.5),
            ('TOPPADDING', (0,0), (-1,-1), 2.5),
            ('ALIGN', (4,0), (5,-1), 'RIGHT'),
            ('LINEBELOW', (0,0), (-1,0), 1.2, colors.black),
            ('LINEABOVE', (4,-1), (5,-1), 0.8, colors.black),
            ('LINEBELOW', (4,-1), (5,-1), 1.2, colors.black),
        ]
        if len(table_data) >= 3:
            subtotal_idx = -3 if has_closing else -2
            t_style.append(('LINEBELOW', (4, subtotal_idx), (5, subtotal_idx), 0.8, colors.black))

        ledger_table.setStyle(TableStyle(t_style))
        elements.append(ledger_table)

        # GST Input Tax Credit (ITC) Summary for CA Filing
        elements.append(Spacer(1, 14))
        itc_title_style = ParagraphStyle('ITCTitle', fontName='Helvetica-Bold', fontSize=9, leading=12)
        elements.append(Paragraph("<b>CA GST INPUT TAX CREDIT (ITC) RECONCILIATION SUMMARY (FOR GSTR-3B / GSTR-2B)</b>", itc_title_style))
        elements.append(Spacer(1, 4))

        itc_table_data = [
            ['Eligible B2B Taxable Purchases', f"Rs. {stats.get('total_taxable', 0.0):,.2f}"],
            ['Central Tax CGST Claimable', f"Rs. {stats.get('total_cgst', 0.0):,.2f}"],
            ['State Tax SGST Claimable', f"Rs. {stats.get('total_sgst', 0.0):,.2f}"],
            ['Total Input Tax Credit (ITC) To Claim', f"Rs. {stats.get('itc_claimable', 0.0):,.2f}"],
            ['Total Gross Invoiced (Debit Total)', f"Rs. {stats.get('total_invoiced', 0.0):,.2f}"],
            ['Disbursed / Paid Amount (Credit Total)', f"Rs. {stats.get('total_paid', 0.0):,.2f}"],
            ['Vendor Outstanding Closing Balance', f"Rs. {stats.get('total_unpaid', 0.0):,.2f}"]
        ]
        itc_table = Table(itc_table_data, colWidths=[280, 240])
        itc_table.setStyle(TableStyle([
            ('FONTNAME', (0,0), (-1,-1), 'Helvetica'),
            ('FONTNAME', (0,3), (-1,3), 'Helvetica-Bold'),
            ('FONTSIZE', (0,0), (-1,-1), 8),
            ('BOTTOMPADDING', (0,0), (-1,-1), 2),
            ('TOPPADDING', (0,0), (-1,-1), 2),
            ('ALIGN', (1,0), (1,-1), 'RIGHT'),
            ('GRID', (0,0), (-1,-1), 0.5, colors.lightgrey),
            ('BACKGROUND', (0,3), (-1,3), colors.whitesmoke)
        ]))
        elements.append(itc_table)

        doc.build(elements)
        pdf_bytes = buf.getvalue()

        clean_period = re.sub(r'[^a-zA-Z0-9_\-]', '_', str(period).strip())
        filename = f"CA_GST_Ledger_{clean_period}.pdf"
        return send_file(
            BytesIO(pdf_bytes),
            mimetype='application/pdf',
            as_attachment=True,
            download_name=filename
        )
    except Exception as e:
        logger.error(f"[Finance PDF Error] Error generating CA GST ledger PDF: {e}", exc_info=True)
        return jsonify({
            'success': False,
            'error': f'Failed to generate CA ledger PDF statement: {str(e)}'
        }), 500


# Register Polymorphic Invoice & Billing Studio Routes
from app.routes.finance_invoices import register_invoice_routes
register_invoice_routes(finance_bp)

# Register Staff Directory, Attendance, Overtime & Payroll Routes
from app.routes.finance_payroll import register_payroll_routes
register_payroll_routes(finance_bp)
