from app import db
from app.utils_time import format_iso_ist
from datetime import datetime, date
import uuid
import secrets
import json

class BaseModel(db.Model):
    __abstract__ = True

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        for k, v in kwargs.items():
            setattr(self, k, v)

class Vendor(BaseModel):
    __tablename__ = 'vendors'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    category = db.Column(db.String(50), nullable=False) # software, telecom, telecom_services, infrastructure, equipment, advertisement, iptv_ott
    contact_person = db.Column(db.String(100))
    phone = db.Column(db.String(20))
    email = db.Column(db.String(100))
    payment_terms = db.Column(db.String(50)) # net15, net30, cod, etc.
    address = db.Column(db.Text)
    gst_number = db.Column(db.String(50))
    pan_number = db.Column(db.String(50))
    bank_name = db.Column(db.String(100), default='HDFC Bank')
    bank_account = db.Column(db.String(50), default='50200018920194')
    bank_ifsc = db.Column(db.String(20), default='HDFC0000102')
    monthly_cost = db.Column(db.Float, default=0.0)
    status = db.Column(db.String(20), default='active') # active, inactive, pending_payment
    is_deleted = db.Column(db.Boolean, default=False, nullable=False)
    deleted_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Relationships
    licenses = db.relationship('License', backref='vendor', lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'category': self.category,
            'contact_person': self.contact_person,
            'phone': self.phone,
            'email': self.email,
            'payment_terms': self.payment_terms,
            'address': self.address,
            'gst_number': self.gst_number,
            'pan_number': self.pan_number,
            'bank_name': self.bank_name,
            'bank_account': self.bank_account,
            'bank_ifsc': self.bank_ifsc,
            'monthly_cost': self.monthly_cost,
            'status': self.status,
            'is_deleted': bool(getattr(self, 'is_deleted', False)),
            'deleted_at': format_iso_ist(self.deleted_at) if getattr(self, 'deleted_at', None) else None,
            'license_count': len(self.licenses) if hasattr(self, 'licenses') else 0
        }

class License(BaseModel):
    __tablename__ = 'licenses'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    category = db.Column(db.String(50), nullable=False) # software, regulatory, telecom, infrastructure
    license_number = db.Column(db.String(100), unique=True, nullable=False)
    vendor_id = db.Column(db.Integer, db.ForeignKey('vendors.id'), nullable=False)
    issue_date = db.Column(db.Date, nullable=False)
    expiry_date = db.Column(db.Date, nullable=False)
    annual_cost = db.Column(db.Float, default=0.0)
    status = db.Column(db.String(20), default='active') # active, expiring, expired
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'category': self.category,
            'license_number': self.license_number,
            'vendor_id': self.vendor_id,
            'vendor_name': self.vendor.name if self.vendor else 'Unknown',
            'issue_date': self.issue_date.isoformat() if self.issue_date else None,
            'expiry_date': self.expiry_date.isoformat() if self.expiry_date else None,
            'annual_cost': self.annual_cost,
            'status': self.status,
            'notes': self.notes
        }


class DepartmentBudget(BaseModel):
    __tablename__ = 'department_budgets'

    id = db.Column(db.Integer, primary_key=True)
    department = db.Column(db.String(50), unique=True, nullable=False)
    fiscal_year = db.Column(db.String(20), default='2026-2027')
    monthly_allocated_budget = db.Column(db.Float, default=0.0)
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'department': self.department,
            'fiscal_year': self.fiscal_year,
            'monthly_allocated_budget': self.monthly_allocated_budget,
            'notes': self.notes
        }


class Operator(BaseModel):
    __tablename__ = 'operators'

    id = db.Column(db.Integer, primary_key=True)
    operator_code = db.Column(db.String(50), unique=True, nullable=False) # e.g. OPR-101, RES-KOTHRUD-01
    name = db.Column(db.String(150), nullable=False) # Operator / Agency Name (e.g. Shree Sai Cable Network)
    contact_person = db.Column(db.String(100))
    phone = db.Column(db.String(20), nullable=False)
    email = db.Column(db.String(100))
    area = db.Column(db.String(100), default='', nullable=True) # Optional territory / area
    address = db.Column(db.Text)
    customer_count = db.Column(db.Integer, default=0) # Total retail subscribers under this operator
    agreement_type = db.Column(db.String(50), default='variable_monthly_remittance')
    partner_type = db.Column(db.String(50), default='operator', nullable=True) # 'operator' or 'reseller'
    bank_name = db.Column(db.String(100))
    bank_account = db.Column(db.String(50))
    bank_ifsc = db.Column(db.String(20))
    upi_id = db.Column(db.String(100))
    gst_number = db.Column(db.String(50))
    pan_number = db.Column(db.String(50))
    monthly_amount = db.Column(db.Float, default=0.0, nullable=True) # Optional variable billing amount
    bandwidth_speed = db.Column(db.String(100), default='', nullable=True)
    due_day = db.Column(db.Integer, default=10, nullable=True)
    status = db.Column(db.String(20), default='active') # active, inactive, suspended
    notes = db.Column(db.Text)
    is_deleted = db.Column(db.Boolean, default=False, nullable=False, index=True)
    deleted_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Relationships
    remittances = db.relationship('OperatorRemittance', backref='operator', lazy=True, cascade='all, delete-orphan')
    follow_ups = db.relationship('OperatorFollowUp', backref='operator', lazy=True, cascade='all, delete-orphan')

    def to_dict(self):
        active_remittances = [r for r in (self.remittances or []) if not getattr(r, 'is_deleted', False)]
        total_remitted = sum(r.amount for r in active_remittances)
        last_remittance = max(active_remittances, key=lambda r: r.payment_date) if active_remittances else None
        active_follow_ups = [f for f in (self.follow_ups or []) if not getattr(f, 'is_deleted', False)]

        resolved_partner_type = self.partner_type or ('reseller' if (self.operator_code or '').upper().startswith('RES') else 'operator')

        return {
            'id': self.id,
            'operator_code': self.operator_code,
            'name': self.name,
            'contact_person': self.contact_person,
            'phone': self.phone,
            'email': self.email,
            'area': self.area or '',
            'address': self.address,
            'customer_count': self.customer_count,
            'agreement_type': self.agreement_type,
            'partner_type': resolved_partner_type,
            'monthly_amount': self.monthly_amount or 0.0,
            'bandwidth_speed': self.bandwidth_speed or '1 Gbps CIR',
            'due_day': self.due_day or 10,
            'bank_name': self.bank_name,
            'bank_account': self.bank_account,
            'bank_ifsc': self.bank_ifsc,
            'upi_id': self.upi_id,
            'gst_number': self.gst_number,
            'pan_number': self.pan_number,
            'status': self.status,
            'notes': self.notes,
            'is_deleted': self.is_deleted,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'total_remitted': round(total_remitted, 2),
            'remittance_count': len(active_remittances),
            'follow_ups_count': len(active_follow_ups),
            'last_payment_date': last_remittance.payment_date.isoformat() if last_remittance and last_remittance.payment_date else None,
            'last_payment_amount': last_remittance.amount if last_remittance else 0.0,
            'last_payment_mode': last_remittance.payment_mode if last_remittance else None
        }

class OperatorRemittance(BaseModel):
    __tablename__ = 'operator_remittances'

    id = db.Column(db.Integer, primary_key=True)
    receipt_number = db.Column(db.String(50), unique=True, nullable=False) # e.g. OPR-REC-2026-0001
    operator_id = db.Column(db.Integer, db.ForeignKey('operators.id'), nullable=False)
    settlement_month = db.Column(db.String(20), nullable=False) # e.g. 2026-08, 2026-09
    amount = db.Column(db.Float, default=0.0, nullable=False) # Variable monthly amount
    payment_mode = db.Column(db.String(30), default='cash', nullable=False) # cash, upi, neft_rtgs, cheque, other
    payment_date = db.Column(db.Date, nullable=False)
    reference_number = db.Column(db.String(100)) # Cash voucher #, UPI Ref, Cheque #, or Bank UTR
    cheque_date = db.Column(db.Date, nullable=True)
    cheque_bank = db.Column(db.String(100), nullable=True)
    deposit_account = db.Column(db.String(100), default='', nullable=True) # Optional deposit account
    received_by = db.Column(db.String(100), default='Accounts Department')
    customer_count_reported = db.Column(db.Integer, nullable=True) # Optional reported subscribers count for this month
    status = db.Column(db.String(20), default='received') # received, verified, cancelled
    notes = db.Column(db.Text)
    is_deleted = db.Column(db.Boolean, default=False, nullable=False, index=True)
    deleted_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'receipt_number': self.receipt_number,
            'operator_id': self.operator_id,
            'operator_code': self.operator.operator_code if self.operator else '',
            'operator_name': self.operator.name if self.operator else 'Unknown Operator',
            'operator_area': self.operator.area if self.operator else '',
            'operator_phone': self.operator.phone if self.operator else '',
            'settlement_month': self.settlement_month,
            'amount': self.amount,
            'payment_mode': self.payment_mode,
            'payment_date': self.payment_date.isoformat() if self.payment_date else None,
            'reference_number': self.reference_number,
            'cheque_date': self.cheque_date.isoformat() if self.cheque_date else None,
            'cheque_bank': self.cheque_bank,
            'deposit_account': self.deposit_account,
            'received_by': self.received_by,
            'customer_count_reported': self.customer_count_reported or (self.operator.customer_count if self.operator else 0),
            'status': self.status,
            'notes': self.notes,
            'is_deleted': self.is_deleted,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }

class OperatorFollowUp(BaseModel):
    __tablename__ = 'operator_follow_ups'

    id = db.Column(db.Integer, primary_key=True)
    operator_id = db.Column(db.Integer, db.ForeignKey('operators.id'), nullable=False)
    billing_month = db.Column(db.String(20), nullable=False) # e.g. 2026-09
    follow_up_date = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    contact_person = db.Column(db.String(100))
    contact_phone = db.Column(db.String(20))
    call_status = db.Column(db.String(50), default='promised_to_pay') # promised_to_pay, call_later, not_reachable, requested_extension, disputed, cheque_promised, general_note
    promised_date = db.Column(db.Date, nullable=True) # Promise to Pay (PTP) date
    notes = db.Column(db.Text, nullable=False)
    recorded_by = db.Column(db.String(100), default='Accounts Officer')
    is_deleted = db.Column(db.Boolean, default=False, nullable=False, index=True)
    deleted_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'operator_id': self.operator_id,
            'operator_code': self.operator.operator_code if self.operator else '',
            'operator_name': self.operator.name if self.operator else '',
            'billing_month': self.billing_month,
            'follow_up_date': self.follow_up_date.isoformat() if self.follow_up_date else None,
            'contact_person': self.contact_person,
            'contact_phone': self.contact_phone,
            'call_status': self.call_status,
            'promised_date': self.promised_date.isoformat() if self.promised_date else None,
            'notes': self.notes,
            'recorded_by': self.recorded_by,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }


# =============================================================================
# COMPANY'S OWN CUSTOMER (RETAIL / DIRECT SUBSCRIBERS)
# =============================================================================
class CompanyCustomer(BaseModel):
    __tablename__ = 'company_customers'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False, index=True) # e.g. suyash_w, rahul_baner
    customer_name = db.Column(db.String(150), nullable=False) # Customer full legal name
    phone = db.Column(db.String(20), nullable=False, index=True)
    status = db.Column(db.String(30), default='ACTIVE', index=True) # ACTIVE, EXPIRED, SUSPENDED, PENDING
    mac_id = db.Column(db.String(50), nullable=True) # Hardware MAC ID (e.g. 48:8A:D2:11:22:33)
    plan_name = db.Column(db.String(100), nullable=False) # e.g. 100 Mbps Unlimited Fiber
    create_date = db.Column(db.Date, default=date.today)
    activation_date = db.Column(db.Date, default=date.today)
    expiry_date = db.Column(db.Date, nullable=True)
    created_from = db.Column(db.String(100), default='Company Direct') # Company Direct, Self Care Portal, Admin Desk, Sales Field
    reseller_lco_name = db.Column(db.String(150), default='Company Own (Direct)') # Reseller / LCO Name
    total_amount = db.Column(db.Float, default=799.0) # Plan bill amount in INR
    paid_status = db.Column(db.String(20), default='NOT PAID', index=True) # PAID, NOT PAID
    payment_mode = db.Column(db.String(50), nullable=True) # CASH, UPI, NEFT, CHEQUE
    transaction_no = db.Column(db.String(100), nullable=True)
    area = db.Column(db.String(100), nullable=True) # Customer area / zone
    connection_type = db.Column(db.String(50), default='Fiber FTTH', nullable=True) # Fiber FTTH, Wireless, etc.
    static_ip = db.Column(db.String(50), nullable=True) # Assigned Customer Static IP
    ccr_name = db.Column(db.String(100), nullable=True) # MikroTik CCR router routing this static IP
    notes = db.Column(db.Text, nullable=True)
    is_deleted = db.Column(db.Boolean, default=False, nullable=False, index=True)
    deleted_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Relationships
    follow_ups = db.relationship('CompanyCustomerFollowUp', backref='customer', lazy=True, cascade='all, delete-orphan')
    payments = db.relationship('CompanyCustomerPayment', backref='customer', lazy=True, cascade='all, delete-orphan')

    def to_dict(self):
        active_fus = [f for f in (self.follow_ups or []) if not getattr(f, 'is_deleted', False)]
        latest_fu = max(active_fus, key=lambda f: f.created_at) if active_fus else None

        active_payments = [p for p in (self.payments or []) if not getattr(p, 'is_deleted', False)]
        total_paid_lifetime = sum(p.amount for p in active_payments)
        last_payment = max(active_payments, key=lambda p: p.payment_date) if active_payments else None

        area_val = getattr(self, 'area', None) or self.created_from or 'Main Zone'
        conn_val = getattr(self, 'connection_type', None) or 'Fiber FTTH'

        return {
            'id': self.id,
            'username': self.username,
            'customer_id': self.username,
            'customer_name': self.customer_name,
            'name': self.customer_name,
            'phone': self.phone,
            'status': self.status or 'ACTIVE',
            'mac_id': self.mac_id or '-',
            'plan': self.plan_name,
            'plan_name': self.plan_name,
            'create_date': self.create_date.isoformat() if self.create_date else (self.created_at.strftime('%Y-%m-%d') if self.created_at else '-'),
            'activation_date': self.activation_date.isoformat() if self.activation_date else '-',
            'expiry_date': self.expiry_date.isoformat() if self.expiry_date else '-',
            'created_from': self.created_from or 'Company Direct',
            'reseller_lco_name': self.reseller_lco_name or 'Company Own (Direct)',
            'area': area_val,
            'connection_type': conn_val,
            'static_ip': getattr(self, 'static_ip', None) or '',
            'ccr_name': getattr(self, 'ccr_name', None) or '',
            'total_amount': self.total_amount or 0.0,
            'monthly_amount': self.total_amount or 0.0,
            'paid_status': self.paid_status or 'NOT PAID',
            'payment_mode': self.payment_mode or '-',
            'transaction_no': self.transaction_no or '-',
            'notes': self.notes or '',
            'total_paid_lifetime': round(total_paid_lifetime, 2),
            'payments_count': len(active_payments),
            'last_payment_date': last_payment.payment_date.isoformat() if last_payment and last_payment.payment_date else None,
            'last_payment_amount': last_payment.amount if last_payment else 0.0,
            'last_payment_mode': (last_payment.payment_mode or '').upper() if last_payment else None,
            'last_payment_ref': last_payment.reference_number if last_payment else None,
            'follow_ups_count': len(active_fus),
            'latest_follow_up': latest_fu.to_dict() if latest_fu else None,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }

class CompanyCustomerPayment(BaseModel):
    __tablename__ = 'company_customer_payments'

    id = db.Column(db.Integer, primary_key=True)
    receipt_number = db.Column(db.String(50), unique=True, nullable=False, index=True) # e.g. CUST-REC-2026-0001
    customer_id = db.Column(db.Integer, db.ForeignKey('company_customers.id'), nullable=False)
    settlement_month = db.Column(db.String(20), nullable=False) # e.g. 2026-09
    amount = db.Column(db.Float, default=0.0, nullable=False)
    payment_mode = db.Column(db.String(30), default='upi', nullable=False) # upi, cash, neft, cheque
    payment_date = db.Column(db.Date, nullable=False)
    reference_number = db.Column(db.String(100)) # UTR, UPI Ref, Cash Voucher #
    validity_days = db.Column(db.Integer, default=30)
    extended_expiry = db.Column(db.Date, nullable=True)
    received_by = db.Column(db.String(100), default='Accounts Officer')
    status = db.Column(db.String(20), default='received')
    notes = db.Column(db.Text)
    is_deleted = db.Column(db.Boolean, default=False, nullable=False, index=True)
    deleted_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'receipt_number': self.receipt_number,
            'customer_id': self.customer_id,
            'customer_code': self.customer.username if self.customer else '',
            'customer_name': self.customer.customer_name if self.customer else 'Unknown Customer',
            'customer_phone': self.customer.phone if self.customer else '',
            'customer_area': self.customer.area if self.customer else '',
            'plan_name': self.customer.plan_name if self.customer else '',
            'settlement_month': self.settlement_month,
            'amount': self.amount,
            'payment_mode': (self.payment_mode or 'upi').upper(),
            'payment_date': self.payment_date.isoformat() if self.payment_date else None,
            'reference_number': self.reference_number or '',
            'validity_days': self.validity_days,
            'extended_expiry': self.extended_expiry.isoformat() if self.extended_expiry else None,
            'received_by': self.received_by or 'Accounts Officer',
            'status': self.status,
            'notes': self.notes or '',
            'is_deleted': self.is_deleted,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }

class CompanyCustomerFollowUp(BaseModel):
    __tablename__ = 'company_customer_follow_ups'

    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('company_customers.id'), nullable=False)
    follow_up_date = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    call_status = db.Column(db.String(50), default='promised_to_pay') # promised_to_pay, call_later, not_reachable, disputed, paid
    promised_date = db.Column(db.Date, nullable=True) # Promise to Pay (PTP) date
    notes = db.Column(db.Text, nullable=False)
    recorded_by = db.Column(db.String(100), default='Finance Officer')
    is_deleted = db.Column(db.Boolean, default=False, nullable=False, index=True)
    deleted_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'customer_id': self.customer_id,
            'customer_username': self.customer.username if self.customer else '',
            'customer_name': self.customer.customer_name if self.customer else '',
            'customer_phone': self.customer.phone if self.customer else '',
            'follow_up_date': self.follow_up_date.isoformat() if self.follow_up_date else None,
            'call_status': self.call_status,
            'promised_date': self.promised_date.isoformat() if self.promised_date else None,
            'notes': self.notes,
            'recorded_by': self.recorded_by,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }


# =============================================================================
# STATIC IP COLLECTIONS & PAYMENTS (FINANCE MODULE)
# =============================================================================
class StaticIPPayment(BaseModel):
    __tablename__ = 'static_ip_payments'

    id = db.Column(db.Integer, primary_key=True)
    receipt_number = db.Column(db.String(50), unique=True, nullable=False, index=True) # e.g. IP-REC-2026-0001
    allocation_id = db.Column(db.Integer, nullable=False, index=True) # ID from ip_allocations
    ip_address = db.Column(db.String(50), nullable=False, index=True)
    customer_name = db.Column(db.String(150), nullable=False)
    customer_phone = db.Column(db.String(50), nullable=True)
    amount = db.Column(db.Float, nullable=False, default=0.0)
    payment_mode = db.Column(db.String(50), default='cash') # cash, upi, neft, cheque, bank_transfer
    reference_number = db.Column(db.String(100), nullable=True)
    payment_date = db.Column(db.Date, default=date.today)
    previous_validity = db.Column(db.Date, nullable=True)
    extended_validity = db.Column(db.Date, nullable=True)
    validity_months = db.Column(db.Integer, default=1)
    notes = db.Column(db.Text, nullable=True)
    received_by = db.Column(db.String(100), default='Accountant')
    is_deleted = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'receipt_number': self.receipt_number,
            'allocation_id': self.allocation_id,
            'ip_address': self.ip_address,
            'customer_name': self.customer_name,
            'customer_phone': self.customer_phone or '',
            'amount': self.amount or 0.0,
            'payment_mode': (self.payment_mode or 'cash').upper(),
            'reference_number': self.reference_number or '',
            'payment_date': self.payment_date.isoformat() if self.payment_date else None,
            'previous_validity': self.previous_validity.isoformat() if self.previous_validity else None,
            'extended_validity': self.extended_validity.isoformat() if self.extended_validity else None,
            'validity_months': self.validity_months or 1,
            'notes': self.notes or '',
            'received_by': self.received_by or 'Accountant',
            'created_at': self.created_at.isoformat() if self.created_at else None
        }


# =============================================================================
# COMPANY EXPENSES MANAGEMENT (SALARY, SIM RECHARGE, OFFICE RENT, UTILITIES)
# =============================================================================
class CompanyExpense(BaseModel):
    __tablename__ = 'company_expenses'

    id = db.Column(db.Integer, primary_key=True)
    voucher_no = db.Column(db.String(50), unique=True, nullable=False, index=True) # e.g. SAL-2026-0001, SIM-2026-0001, RNT-2026-0001, EXP-2026-0001
    category = db.Column(db.String(50), nullable=False, index=True) # salary, sim_recharge, office_rent, electricity_utility, fuel_travel, tea_pantry, maintenance, internet_bandwidth, telecom_services, marketing, other
    title = db.Column(db.String(200), nullable=False) # e.g. "September 2026 Salary - Rahul Sharma"
    expense_month = db.Column(db.String(20), nullable=False, index=True) # e.g. "2026-09"
    expense_date = db.Column(db.Date, nullable=False, default=date.today)
    amount = db.Column(db.Float, nullable=False, default=0.0)
    paid_amount = db.Column(db.Float, nullable=False, default=0.0)
    payment_status = db.Column(db.String(20), nullable=False, default='PAID', index=True) # PAID, PENDING, PARTIALLY_PAID
    payment_mode = db.Column(db.String(50), default='BANK_TRANSFER') # BANK_TRANSFER, UPI, CASH, CHEQUE, SALARY_ACCOUNT, NEFT, RTGS, IMPS
    payment_date = db.Column(db.Date, nullable=True)
    reference_no = db.Column(db.String(100), nullable=True) # UTR, UPI Txn ID, Cheque #, Cash Voucher #
    payment_history_json = db.Column(db.Text, default='[]')
    sub_entries_json = db.Column(db.Text, default='[]')
    paid_to = db.Column(db.String(150), nullable=False) # Beneficiary / Employee / Landlord / Vendor
    beneficiary_type = db.Column(db.String(50), default='EMPLOYEE') # EMPLOYEE, LANDLORD, SERVICE_PROVIDER, VENDOR, OFFICE, OTHER
    employee_id = db.Column(db.Integer, nullable=True) # Optional reference to User or Engineer
    employee_name = db.Column(db.String(150), nullable=True)
    employee_phone = db.Column(db.String(20), nullable=True)
    sim_number = db.Column(db.String(20), nullable=True) # Recharged Mobile Number
    sim_operator = db.Column(db.String(50), nullable=True) # Jio, Airtel, Vi, BSNL
    department = db.Column(db.String(100), nullable=True) # Field Operations, NOC, Accounts, Sales, Management
    office_location = db.Column(db.String(150), nullable=True) # e.g. Head Office (Kothrud), Baner POP
    is_recurring = db.Column(db.Boolean, default=False, index=True) # Enables 1-click batch duplication each month
    gst_rate = db.Column(db.Float, default=0.0, nullable=True) # e.g. 18.0, 12.0, 5.0, 28.0
    gst_amount = db.Column(db.Float, default=0.0, nullable=True) # GST Amount in INR
    gst_number = db.Column(db.String(30), nullable=True) # Vendor / Supplier GSTIN
    base_amount = db.Column(db.Float, nullable=True) # Taxable Base Amount before GST
    notes = db.Column(db.Text, nullable=True)
    receipt_url = db.Column(db.String(255), nullable=True)
    recorded_by = db.Column(db.String(100), default='Finance Officer')
    is_deleted = db.Column(db.Boolean, default=False, nullable=False, index=True)
    deleted_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def get_sub_entries(self):
        try:
            return json.loads(self.sub_entries_json or '[]')
        except Exception:
            return []

    def set_sub_entries(self, entries):
        self.sub_entries_json = json.dumps(entries if isinstance(entries, list) else [])

    def sync_sub_entries_totals(self):
        entries = self.get_sub_entries()
        if not entries:
            return
        total = round(sum(float(e.get('amount') or 0.0) for e in entries), 2)
        paid = round(sum(float(e.get('amount') or 0.0) for e in entries if (e.get('payment_status') or 'PAID').upper() == 'PAID'), 2)
        self.amount = total
        self.paid_amount = paid
        if paid >= total and total > 0:
            self.payment_status = 'PAID'
        elif paid > 0:
            self.payment_status = 'PARTIALLY_PAID'
        else:
            self.payment_status = 'PENDING'

    def to_dict(self):
        total_amt = round(self.amount or 0.0, 2)
        status_val = (self.payment_status or 'PAID').upper()
        if self.paid_amount is not None and self.paid_amount > 0:
            paid_amt = round(self.paid_amount, 2)
        elif status_val == 'PAID':
            paid_amt = total_amt
        else:
            paid_amt = 0.0

        bal_amt = max(0.0, round(total_amt - paid_amt, 2))

        try:
            history = json.loads(self.payment_history_json or '[]')
        except Exception:
            history = []

        try:
            sub_entries = json.loads(self.sub_entries_json or '[]')
        except Exception:
            sub_entries = []

        return {
            'id': self.id,
            'voucher_no': self.voucher_no,
            'category': self.category,
            'title': self.title,
            'expense_month': self.expense_month,
            'expense_date': self.expense_date.isoformat() if self.expense_date else None,
            'amount': total_amt,
            'paid_amount': paid_amt,
            'balance_amount': bal_amt,
            'payment_status': status_val,
            'payment_mode': (self.payment_mode or 'BANK_TRANSFER').upper(),
            'payment_date': self.payment_date.isoformat() if self.payment_date else None,
            'reference_no': self.reference_no or '',
            'payment_history': history,
            'sub_entries': sub_entries,
            'sub_entries_count': len(sub_entries),
            'paid_to': self.paid_to,
            'beneficiary_type': self.beneficiary_type or 'EMPLOYEE',
            'employee_id': self.employee_id,
            'employee_name': self.employee_name or '',
            'employee_phone': self.employee_phone or '',
            'sim_number': self.sim_number or '',
            'sim_operator': self.sim_operator or '',
            'department': self.department or '',
            'office_location': self.office_location or '',
            'is_recurring': bool(self.is_recurring),
            'gst_rate': round(self.gst_rate or 0.0, 2),
            'gst_amount': round(self.gst_amount or 0.0, 2),
            'gst_number': self.gst_number or '',
            'base_amount': round(self.base_amount or 0.0, 2) if self.base_amount is not None else None,
            'notes': self.notes or '',
            'receipt_url': self.receipt_url or '',
            'recorded_by': self.recorded_by or 'Finance Officer',
            'is_deleted': self.is_deleted,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }


class Invoice(BaseModel):
    __tablename__ = 'invoices'

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    magic_token = db.Column(db.String(64), unique=True, index=True, nullable=False, default=lambda: secrets.token_hex(32))
    user_id = db.Column(db.String(36), index=True, nullable=True)
    client_id = db.Column(db.String(36), index=True, nullable=True)
    project_id = db.Column(db.String(36), nullable=True)
    document_type = db.Column(db.String(30), default='invoice', nullable=False)  # invoice, proforma, estimate, quote, credit_note, receipt
    invoice_number = db.Column(db.String(50), nullable=False, index=True)
    issue_date = db.Column(db.Date, nullable=False)
    due_date = db.Column(db.Date, nullable=False)
    status = db.Column(db.String(30), default='draft', nullable=False)  # draft, issued, partially_paid, paid, overdue, void, signed
    currency = db.Column(db.String(10), default='INR', nullable=False)  # INR, USD, EUR, GBP, CAD, AUD, AED
    subtotal = db.Column(db.Numeric(12, 2), default=0.00, nullable=False)
    tax_rate = db.Column(db.Numeric(5, 2), default=0.00, nullable=False)
    tax_amount = db.Column(db.Numeric(12, 2), default=0.00, nullable=False)
    discount_rate = db.Column(db.Numeric(5, 2), default=0.00, nullable=False)
    discount_amount = db.Column(db.Numeric(12, 2), default=0.00, nullable=False)
    total = db.Column(db.Numeric(12, 2), default=0.00, nullable=False)
    paid_amount = db.Column(db.Numeric(12, 2), default=0.00, nullable=False)
    tds_rate = db.Column(db.Numeric(5, 2), default=0.00, nullable=False)
    tds_amount = db.Column(db.Numeric(12, 2), default=0.00, nullable=False)
    net_receivable = db.Column(db.Numeric(12, 2), default=0.00, nullable=False)
    tds_section = db.Column(db.String(30), nullable=True)  # '194J (10%)', '194J (2%)', '194C (1%)'
    form_26as_status = db.Column(db.String(30), default='pending')  # pending, credited, reconciled
    is_export_under_lut = db.Column(db.Boolean, default=False)
    lut_number = db.Column(db.String(64), nullable=True)
    firc_number = db.Column(db.String(64), nullable=True)
    original_invoice_id = db.Column(db.String(36), nullable=True)
    original_invoice_number = db.Column(db.String(50), nullable=True)
    reason_for_credit = db.Column(db.String(255), nullable=True)
    valid_until = db.Column(db.Date, nullable=True)
    timeline_estimate = db.Column(db.String(100), nullable=True)
    payment_schedule = db.Column(db.String(255), nullable=True)
    payment_method = db.Column(db.String(50), nullable=True)
    transaction_id = db.Column(db.String(100), nullable=True)
    payment_terms = db.Column(db.String(100), default='Net 30')
    notes = db.Column(db.Text, nullable=True)
    last_whatsapp_reminder_at = db.Column(db.DateTime, nullable=True)
    whatsapp_reminders_count = db.Column(db.Integer, default=0)
    is_recurring = db.Column(db.Boolean, default=False)
    recurrence_pattern = db.Column(db.String(50), nullable=True)

    # Client snapshot
    client_name = db.Column(db.String(150), nullable=True)
    client_email = db.Column(db.String(120), nullable=True)
    client_phone = db.Column(db.String(50), nullable=True)
    client_address = db.Column(db.Text, nullable=True)
    client_gstin = db.Column(db.String(20), nullable=True)
    client_state_code = db.Column(db.String(10), nullable=True)

    # Seller snapshot
    seller_name = db.Column(db.String(150), nullable=True)
    seller_address = db.Column(db.Text, nullable=True)
    seller_gstin = db.Column(db.String(20), nullable=True)
    seller_pan = db.Column(db.String(20), nullable=True)
    seller_cin = db.Column(db.String(30), nullable=True)
    seller_phone = db.Column(db.String(50), nullable=True)
    seller_email = db.Column(db.String(120), nullable=True)
    seller_website = db.Column(db.String(120), nullable=True)
    footer_tagline = db.Column(db.String(200), nullable=True)

    # Multi-Brand Presets & Custom Identity
    company_preset_id = db.Column(db.String(50), nullable=True)
    seller_brand_name = db.Column(db.String(150), nullable=True)
    seller_tagline = db.Column(db.String(255), nullable=True)
    seller_logo_url = db.Column(db.Text, nullable=True)
    seller_watermark_url = db.Column(db.Text, nullable=True)
    watermark_enabled = db.Column(db.Boolean, default=True)
    watermark_opacity = db.Column(db.Float, default=0.04)

    # Bank details & UPI
    bank_name = db.Column(db.String(100), nullable=True)
    bank_account_no = db.Column(db.String(50), nullable=True)
    bank_ifsc = db.Column(db.String(30), nullable=True)
    bank_swift = db.Column(db.String(30), nullable=True)
    bank_account_type = db.Column(db.String(50), nullable=True)
    upi_id = db.Column(db.String(100), nullable=True)

    # Design / Template tokens
    accent_color = db.Column(db.String(20), default='#4f46e5')
    font_family = db.Column(db.String(50), default='Plus Jakarta Sans')
    template_name = db.Column(db.String(50), default='Modern Studio')

    # Legal E-Signature audit trail
    signature_data = db.Column(db.Text, nullable=True)
    signature_signer_name = db.Column(db.String(100), nullable=True)
    signature_signer_company = db.Column(db.String(150), nullable=True)
    signature_signer_title = db.Column(db.String(100), nullable=True)
    signature_signer_email = db.Column(db.String(100), nullable=True)
    signature_ip = db.Column(db.String(50), nullable=True)
    signature_certificate_id = db.Column(db.String(100), nullable=True)
    signed_at = db.Column(db.DateTime, nullable=True)

    is_deleted = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    items = db.relationship('InvoiceItem', backref='invoice', cascade='all, delete-orphan', lazy='joined')
    payments = db.relationship('InvoicePayment', backref='invoice', cascade='all, delete-orphan', lazy='select')

    def to_dict(self):
        balance_due = max(0.0, float(self.total or 0.0) - float(self.paid_amount or 0.0))
        return {
            'id': self.id,
            'magic_token': self.magic_token,
            'user_id': self.user_id,
            'client_id': self.client_id,
            'project_id': self.project_id,
            'document_type': self.document_type,
            'invoice_number': self.invoice_number,
            'issue_date': self.issue_date.isoformat() if self.issue_date else None,
            'due_date': self.due_date.isoformat() if self.due_date else None,
            'status': self.status,
            'currency': self.currency,
            'subtotal': float(self.subtotal or 0.0),
            'tax_rate': float(self.tax_rate or 0.0),
            'tax_amount': float(self.tax_amount or 0.0),
            'discount_rate': float(self.discount_rate or 0.0),
            'discount_amount': float(self.discount_amount or 0.0),
            'total': float(self.total or 0.0),
            'paid_amount': float(self.paid_amount or 0.0),
            'balance_due': round(balance_due, 2),
            'tds_rate': float(self.tds_rate or 0.0),
            'tds_amount': float(self.tds_amount or 0.0),
            'net_receivable': float(self.net_receivable or 0.0),
            'tds_section': self.tds_section,
            'form_26as_status': self.form_26as_status,
            'is_export_under_lut': bool(self.is_export_under_lut),
            'lut_number': self.lut_number,
            'firc_number': self.firc_number,
            'original_invoice_id': self.original_invoice_id,
            'original_invoice_number': self.original_invoice_number,
            'reason_for_credit': self.reason_for_credit,
            'valid_until': self.valid_until.isoformat() if self.valid_until else None,
            'timeline_estimate': self.timeline_estimate,
            'payment_schedule': self.payment_schedule,
            'payment_method': self.payment_method,
            'transaction_id': self.transaction_id,
            'payment_terms': self.payment_terms,
            'notes': self.notes,
            'last_whatsapp_reminder_at': format_iso_ist(self.last_whatsapp_reminder_at) if self.last_whatsapp_reminder_at else None,
            'whatsapp_reminders_count': self.whatsapp_reminders_count,
            'is_recurring': bool(self.is_recurring),
            'recurrence_pattern': self.recurrence_pattern,
            'client_name': self.client_name,
            'client_email': self.client_email,
            'client_phone': self.client_phone,
            'client_address': self.client_address,
            'client_gstin': self.client_gstin,
            'client_state_code': self.client_state_code,
            'seller_name': self.seller_name,
            'seller_address': self.seller_address,
            'seller_gstin': self.seller_gstin,
            'seller_pan': self.seller_pan,
            'seller_cin': self.seller_cin,
            'seller_phone': self.seller_phone,
            'seller_email': self.seller_email,
            'seller_website': self.seller_website or 'www.joitex.com',
            'footer_tagline': self.footer_tagline or 'PEOPLE | NETWORKS | POSSIBILITIES',
            'company_preset_id': self.company_preset_id or '',
            'seller_brand_name': self.seller_brand_name or '',
            'seller_tagline': self.seller_tagline or '',
            'seller_logo_url': self.seller_logo_url or '',
            'seller_watermark_url': self.seller_watermark_url or '',
            'watermark_enabled': bool(self.watermark_enabled if self.watermark_enabled is not None else True),
            'watermark_opacity': float(self.watermark_opacity or 0.04),
            'bank_name': self.bank_name,
            'bank_account_no': self.bank_account_no,
            'bank_ifsc': self.bank_ifsc,
            'bank_swift': self.bank_swift,
            'bank_account_type': self.bank_account_type,
            'upi_id': self.upi_id,
            'accent_color': self.accent_color or '#4f46e5',
            'font_family': self.font_family or 'Plus Jakarta Sans',
            'template_name': self.template_name or 'Modern Studio',
            'signature_data': self.signature_data,
            'signature_signer_name': self.signature_signer_name or 'Central Operations Directorate',
            'signature_signer_company': self.signature_signer_company or self.seller_name or 'JOITEX TELECOM PRIVATE LIMITED',
            'signature_signer_title': self.signature_signer_title or 'Authorized Signatory',
            'signature_signer_email': self.signature_signer_email,
            'signature_certificate_id': self.signature_certificate_id,
            'signed_at': format_iso_ist(self.signed_at) if self.signed_at else None,
            'is_deleted': self.is_deleted,
            'created_at': format_iso_ist(self.created_at) if self.created_at else None,
            'updated_at': format_iso_ist(self.updated_at) if self.updated_at else None,
            'items': [item.to_dict() for item in self.items] if self.items else [],
            'payments': [p.to_dict() for p in self.payments] if self.payments else []
        }


class InvoiceItem(BaseModel):
    __tablename__ = 'invoice_items'

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    invoice_id = db.Column(db.String(36), db.ForeignKey('invoices.id', ondelete='CASCADE'), index=True, nullable=False)
    description = db.Column(db.String(255), nullable=False)
    sub_description = db.Column(db.Text, nullable=True)
    hsn_sac_code = db.Column(db.String(20), nullable=True)
    quantity = db.Column(db.Numeric(10, 2), default=1.00, nullable=False)
    unit = db.Column(db.String(30), default='Project', nullable=False)
    unit_price = db.Column(db.Numeric(12, 2), default=0.00, nullable=False)
    amount = db.Column(db.Numeric(12, 2), default=0.00, nullable=False)

    def to_dict(self):
        return {
            'id': self.id,
            'invoice_id': self.invoice_id,
            'description': self.description,
            'sub_description': self.sub_description or '',
            'hsn_sac_code': self.hsn_sac_code or '',
            'quantity': float(self.quantity or 0.0),
            'unit': self.unit or 'Project',
            'unit_price': float(self.unit_price or 0.0),
            'amount': float(self.amount or 0.0)
        }


class InvoicePayment(BaseModel):
    __tablename__ = 'invoice_payments'

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = db.Column(db.String(36), index=True, nullable=True)
    invoice_id = db.Column(db.String(36), db.ForeignKey('invoices.id', ondelete='CASCADE'), index=True, nullable=False)
    client_id = db.Column(db.String(36), index=True, nullable=True)
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    payment_date = db.Column(db.Date, nullable=False)
    payment_method = db.Column(db.String(50), default='Bank Transfer')
    reference_number = db.Column(db.String(100), nullable=True)
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'invoice_id': self.invoice_id,
            'client_id': self.client_id,
            'amount': float(self.amount or 0.0),
            'payment_date': self.payment_date.isoformat() if self.payment_date else None,
            'payment_method': self.payment_method or 'Bank Transfer',
            'reference_number': self.reference_number or '',
            'notes': self.notes or '',
            'created_at': format_iso_ist(self.created_at) if self.created_at else None
        }
class PayrollStaff(BaseModel):
    __tablename__ = 'payroll_staff'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    designation = db.Column(db.String(100), default='Staff Member')
    department = db.Column(db.String(100), default='Operations')
    phone = db.Column(db.String(20), nullable=True)
    email = db.Column(db.String(120), nullable=True)
    joining_date = db.Column(db.Date, nullable=True)
    actual_salary = db.Column(db.Float, default=0.0, nullable=False)
    ot_rate_per_hour = db.Column(db.Float, default=100.0, nullable=False)

    # Bank Account Credentials
    bank_name = db.Column(db.String(100), nullable=True)
    account_number = db.Column(db.String(50), nullable=True)
    ifsc_code = db.Column(db.String(20), nullable=True)
    account_holder_name = db.Column(db.String(150), nullable=True)

    user_id = db.Column(db.Integer, nullable=True)
    engineer_id = db.Column(db.Integer, nullable=True)

    is_active = db.Column(db.Boolean, default=True, nullable=False)
    is_deleted = db.Column(db.Boolean, default=False, nullable=False)
    deleted_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    payroll_records = db.relationship('MonthlyPayrollRecord', backref='staff', lazy=True, cascade='all, delete-orphan')

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'designation': self.designation or '',
            'department': self.department or '',
            'phone': self.phone or '',
            'email': self.email or '',
            'joining_date': self.joining_date.isoformat() if self.joining_date else None,
            'actual_salary': float(self.actual_salary or 0.0),
            'ot_rate_per_hour': float(self.ot_rate_per_hour or 100.0),
            'bank_name': self.bank_name or '',
            'account_number': self.account_number or '',
            'ifsc_code': self.ifsc_code or '',
            'account_holder_name': self.account_holder_name or self.name,
            'user_id': self.user_id,
            'engineer_id': self.engineer_id,
            'is_active': bool(self.is_active),
            'is_deleted': bool(self.is_deleted),
            'created_at': format_iso_ist(self.created_at) if self.created_at else None,
            'updated_at': format_iso_ist(self.updated_at) if self.updated_at else None
        }


class MonthlyPayrollRecord(BaseModel):
    __tablename__ = 'monthly_payroll_records'

    id = db.Column(db.Integer, primary_key=True)
    month = db.Column(db.String(20), index=True, nullable=False)
    staff_id = db.Column(db.Integer, db.ForeignKey('payroll_staff.id', ondelete='CASCADE'), index=True, nullable=False)

    staff_name = db.Column(db.String(150), nullable=False)
    designation = db.Column(db.String(100), nullable=True)
    department = db.Column(db.String(100), nullable=True)
    joining_date = db.Column(db.Date, nullable=True)
    actual_salary = db.Column(db.Float, default=0.0, nullable=False)

    # Attendance & Working Days
    total_days = db.Column(db.Integer, default=30, nullable=False)
    present_days = db.Column(db.Float, default=30.0, nullable=False)
    paid_leaves = db.Column(db.Float, default=0.0, nullable=False)
    unpaid_leaves = db.Column(db.Float, default=0.0, nullable=False)
    payable_days = db.Column(db.Float, default=30.0, nullable=False)
    earned_basic = db.Column(db.Float, default=0.0, nullable=False)

    # Overtime Computation
    ot_hours = db.Column(db.Float, default=0.0, nullable=False)
    ot_rate = db.Column(db.Float, default=100.0, nullable=False)
    ot_amount = db.Column(db.Float, default=0.0, nullable=False)
    ot_notes = db.Column(db.String(255), nullable=True)

    # Lead Commission / Closed Connections Computation
    lead_commission = db.Column(db.Float, default=0.0, nullable=False)
    commission_details_json = db.Column(db.Text, default='[]')

    other_allowances = db.Column(db.Float, default=0.0, nullable=False)
    deductions = db.Column(db.Float, default=0.0, nullable=False)

    # Final Computed Salary
    final_salary = db.Column(db.Float, default=0.0, nullable=False)

    # Bank Snapshot for disbursement
    bank_name = db.Column(db.String(100), nullable=True)
    account_number = db.Column(db.String(50), nullable=True)
    ifsc_code = db.Column(db.String(20), nullable=True)

    # Payment Status & Settlement
    payment_status = db.Column(db.String(20), default='PENDING', index=True, nullable=False)
    paid_amount = db.Column(db.Float, default=0.0, nullable=False)
    payment_mode = db.Column(db.String(50), default='BANK_TRANSFER')
    payment_date = db.Column(db.Date, nullable=True)
    reference_no = db.Column(db.String(100), nullable=True)
    payment_history_json = db.Column(db.Text, default='[]')

    voucher_no = db.Column(db.String(50), nullable=True)
    notes = db.Column(db.Text, nullable=True)

    is_deleted = db.Column(db.Boolean, default=False, nullable=False)
    deleted_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def calculate_totals(self):
        tot_days = max(1, self.total_days or 30)
        p_days = max(0.0, self.present_days or 0.0)
        p_leaves = max(0.0, self.paid_leaves or 0.0)
        up_leaves = max(0.0, self.unpaid_leaves or 0.0)

        self.payable_days = min(float(tot_days), max(0.0, p_days + p_leaves))
        if up_leaves > 0:
            self.payable_days = max(0.0, float(tot_days) - up_leaves)

        base = float(self.actual_salary or 0.0)
        self.earned_basic = round(base * (self.payable_days / float(tot_days)), 2)

        ot_hrs = max(0.0, float(self.ot_hours or 0.0))
        ot_rt = max(0.0, float(self.ot_rate or 100.0))
        calculated_ot = round(ot_hrs * ot_rt, 2)
        if self.ot_amount is None or (self.ot_amount == 0.0 and ot_hrs > 0):
            self.ot_amount = calculated_ot

        comm = max(0.0, float(self.lead_commission or 0.0))
        allowances = max(0.0, float(self.other_allowances or 0.0))
        ded = max(0.0, float(self.deductions or 0.0))

        self.final_salary = round(self.earned_basic + float(self.ot_amount or 0.0) + comm + allowances - ded, 2)
        return self.final_salary

    def to_dict(self):
        commission_list = []
        try:
            if self.commission_details_json:
                commission_list = json.loads(self.commission_details_json)
        except Exception:
            commission_list = []

        history_list = []
        try:
            if self.payment_history_json:
                history_list = json.loads(self.payment_history_json)
        except Exception:
            history_list = []

        balance = max(0.0, float(self.final_salary or 0.0) - float(self.paid_amount or 0.0))
        return {
            'id': self.id,
            'month': self.month,
            'staff_id': self.staff_id,
            'staff_name': self.staff_name,
            'designation': self.designation or '',
            'department': self.department or '',
            'joining_date': self.joining_date.isoformat() if self.joining_date else None,
            'actual_salary': float(self.actual_salary or 0.0),
            'total_days': self.total_days or 30,
            'present_days': float(self.present_days or 0.0),
            'paid_leaves': float(self.paid_leaves or 0.0),
            'unpaid_leaves': float(self.unpaid_leaves or 0.0),
            'payable_days': float(self.payable_days or 0.0),
            'earned_basic': float(self.earned_basic or 0.0),
            'ot_hours': float(self.ot_hours or 0.0),
            'ot_rate': float(self.ot_rate or 100.0),
            'ot_amount': float(self.ot_amount or 0.0),
            'ot_notes': self.ot_notes or '',
            'lead_commission': float(self.lead_commission or 0.0),
            'commission_details': commission_list,
            'other_allowances': float(self.other_allowances or 0.0),
            'deductions': float(self.deductions or 0.0),
            'final_salary': float(self.final_salary or 0.0),
            'bank_name': self.bank_name or '',
            'account_number': self.account_number or '',
            'ifsc_code': self.ifsc_code or '',
            'payment_status': self.payment_status or 'PENDING',
            'paid_amount': float(self.paid_amount or 0.0),
            'balance_amount': balance,
            'payment_mode': self.payment_mode or 'BANK_TRANSFER',
            'payment_date': self.payment_date.isoformat() if self.payment_date else None,
            'reference_no': self.reference_no or '',
            'payment_history': history_list,
            'voucher_no': self.voucher_no or '',
            'notes': self.notes or '',
            'created_at': format_iso_ist(self.created_at) if self.created_at else None,
            'updated_at': format_iso_ist(self.updated_at) if self.updated_at else None
        }
