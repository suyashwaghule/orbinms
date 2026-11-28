from app import db
from datetime import datetime
import json

class BroadbandPlan(db.Model):
    __tablename__ = 'broadband_plans'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    speed_mbps = db.Column(db.Integer, nullable=False)
    price_monthly = db.Column(db.Float, nullable=False)
    data_limit_gb = db.Column(db.Integer, default=0) # 0 for unlimited
    validity_days = db.Column(db.Integer, default=30)
    description = db.Column(db.Text)
    plan_type = db.Column(db.String(20), default='home') # 'home', 'business'
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        for k, v in kwargs.items():
            setattr(self, k, v)

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'speed_mbps': self.speed_mbps,
            'price_monthly': self.price_monthly,
            'data_limit': 'Unlimited' if self.data_limit_gb == 0 else f"{self.data_limit_gb} GB",
            'data_limit_gb': self.data_limit_gb,
            'validity_days': self.validity_days,
            'description': self.description,
            'plan_type': (self.plan_type or 'home').lower(),
            'is_active': self.is_active
        }

class WebsiteSubmission(db.Model):
    __tablename__ = 'website_submissions'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    submission_id = db.Column(db.String(30), unique=True, index=True) # e.g. WEB-2026-0001
    form_name = db.Column(db.String(100), default='Website Contact Form')
    customer_name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(30), nullable=False)
    email = db.Column(db.String(120))
    service_type = db.Column(db.String(50), default='Home Broadband') # Home, Business, Leased Line, etc.
    plan_interest = db.Column(db.String(100))
    address = db.Column(db.Text)
    city = db.Column(db.String(80))
    pincode = db.Column(db.String(20))
    message = db.Column(db.Text)
    source_url = db.Column(db.String(255))
    ip_address = db.Column(db.String(60))
    user_agent = db.Column(db.String(255))
    raw_payload = db.Column(db.Text) # JSON string
    status = db.Column(db.String(30), default='new', index=True) # new, contacted, converted, spam, archived
    converted_lead_id = db.Column(db.Integer, db.ForeignKey('lead.id'), nullable=True)
    converted_lead_number = db.Column(db.String(30), nullable=True)
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        for k, v in kwargs.items():
            setattr(self, k, v)

    def to_dict(self):
        parsed_payload = {}
        if self.raw_payload:
            try:
                parsed_payload = json.loads(self.raw_payload)
            except Exception:
                parsed_payload = {'raw': self.raw_payload}

        return {
            'id': self.id,
            'submission_id': self.submission_id,
            'form_name': self.form_name or 'Website Form',
            'customer_name': self.customer_name,
            'phone': self.phone,
            'email': self.email or '',
            'service_type': self.service_type or 'Home Broadband',
            'plan_interest': self.plan_interest or 'Not Specified',
            'address': self.address or '',
            'city': self.city or '',
            'pincode': self.pincode or '',
            'message': self.message or '',
            'source_url': self.source_url or '',
            'ip_address': self.ip_address or '',
            'raw_payload': parsed_payload,
            'status': self.status or 'new',
            'converted_lead_id': self.converted_lead_id,
            'converted_lead_number': self.converted_lead_number,
            'notes': self.notes or '',
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }

class Quotation(db.Model):
    __tablename__ = 'sales_quotations'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    quotation_number = db.Column(db.String(50), unique=True, index=True, nullable=False)
    lead_id = db.Column(db.Integer, db.ForeignKey('lead.id'), nullable=True)
    customer_name = db.Column(db.String(150), nullable=False)
    phone = db.Column(db.String(30))
    email = db.Column(db.String(120))
    address = db.Column(db.Text)
    service_title = db.Column(db.String(150), default="1. INTERNET LEASED LINE & IP SERVICES")
    items_json = db.Column(db.Text, default='[]')
    total_amount = db.Column(db.Float, default=0.0)
    quarterly_amount = db.Column(db.Float, default=0.0)
    billing_terms = db.Column(db.String(255), default="Billing: Quarterly (Cash) | Payment Terms: 50% Advance Payment.")
    signatory_name = db.Column(db.String(100), default="Nikhil Kadam")
    signatory_title = db.Column(db.String(100), default="Authorised Signatory")
    seller_name = db.Column(db.String(150), default="JOITEX TELECOM PRIVATE LIMITED")
    seller_cin = db.Column(db.String(30), default="U64200PN2021PTC199845")
    seller_gstin = db.Column(db.String(20), default="27AABCJ9821L1ZM")
    seller_address = db.Column(db.Text, default="Office No 11, Upper Ground Floor, Ganesh Vishwa Society, Katraj - Kondhwa Rd, Gokul Nagar, Kondhwa Budruk, Pune, Maharashtra 411048")
    seller_phone = db.Column(db.String(50), default="+91 97300 02199")
    seller_website = db.Column(db.String(120), default="www.joitex.com")
    seller_email = db.Column(db.String(120), default="info@joitex.com")
    footer_tagline = db.Column(db.String(200), default="PEOPLE | NETWORKS | POSSIBILITIES")
    issue_date = db.Column(db.DateTime, default=datetime.utcnow)
    valid_until = db.Column(db.DateTime)
    status = db.Column(db.String(30), default='draft')  # draft, sent, accepted, expired, cancelled
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        for k, v in kwargs.items():
            setattr(self, k, v)

    def to_dict(self):
        items = []
        if self.items_json:
            try:
                items = json.loads(self.items_json)
            except Exception:
                items = []

        return {
            'id': self.id,
            'quotation_number': self.quotation_number,
            'lead_id': self.lead_id,
            'customer_name': self.customer_name,
            'phone': self.phone or '',
            'email': self.email or '',
            'address': self.address or '',
            'service_title': self.service_title or '1. INTERNET LEASED LINE & IP SERVICES',
            'items': items,
            'total_amount': self.total_amount,
            'quarterly_amount': self.quarterly_amount,
            'billing_terms': self.billing_terms or '',
            'signatory_name': self.signatory_name or 'Nikhil Kadam',
            'signatory_title': self.signatory_title or 'Authorised Signatory',
            'seller_name': self.seller_name or 'JOITEX TELECOM PRIVATE LIMITED',
            'seller_cin': self.seller_cin or 'U64200PN2021PTC199845',
            'seller_gstin': self.seller_gstin or '27AABCJ9821L1ZM',
            'seller_address': self.seller_address or 'Office No 11, Upper Ground Floor, Ganesh Vishwa Society, Katraj - Kondhwa Rd, Gokul Nagar, Kondhwa Budruk, Pune, Maharashtra 411048',
            'seller_phone': self.seller_phone or '+91 97300 02199',
            'seller_website': self.seller_website or 'www.joitex.com',
            'seller_email': self.seller_email or 'info@joitex.com',
            'footer_tagline': self.footer_tagline or 'PEOPLE | NETWORKS | POSSIBILITIES',
            'issue_date': self.issue_date.strftime('%d/%m/%Y') if self.issue_date else None,
            'issue_date_iso': self.issue_date.isoformat() if self.issue_date else None,
            'valid_until': self.valid_until.strftime('%d/%m/%Y') if self.valid_until else None,
            'valid_until_iso': self.valid_until.isoformat() if self.valid_until else None,
            'status': self.status or 'draft',
            'notes': self.notes or '',
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }


class GoogleLead(db.Model):
    __tablename__ = 'google_leads'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    lead_id = db.Column(db.String(512), index=True) # Google Ads lead ID (228+ hex chars in production) or internal GL-YYYY-XXXXX
    form_id = db.Column(db.String(100), index=True) # Google Ads form/asset ID
    campaign_id = db.Column(db.String(100), index=True) # Google Ads campaign ID
    adgroup_id = db.Column(db.String(100)) # Google Ads ad group ID
    creative_id = db.Column(db.String(100)) # Google Ads creative ID
    gcl_id = db.Column(db.String(512)) # Google Click ID
    is_test = db.Column(db.Boolean, default=False) # True if Google Ads sent as test data

    # Campaign and Ad Metadata
    campaign_name = db.Column(db.String(255)) # e.g. 'Google Search Lease Line'
    adgroup_name = db.Column(db.String(255)) # e.g. 'Ad group 1'

    # Customer and Contact Details
    customer_name = db.Column(db.String(255), nullable=False)
    first_name = db.Column(db.String(120))
    last_name = db.Column(db.String(120))
    phone = db.Column(db.String(50), nullable=False)
    phone_verified = db.Column(db.Boolean, default=False) # True if verified by Google Ads
    email = db.Column(db.String(255))
    work_email = db.Column(db.String(255))
    company_name = db.Column(db.String(255))
    service_type = db.Column(db.String(50), default='Home Broadband')
    plan_interest = db.Column(db.String(255))
    address = db.Column(db.Text)
    city = db.Column(db.String(150))
    pincode = db.Column(db.String(30))
    message = db.Column(db.Text)

    # Lead Metadata
    source_type = db.Column(db.String(50), default='google_ads') # google_ads, google_forms, test_simulator
    form_name = db.Column(db.String(150), default='Google Ads Lead Form')
    lead_source = db.Column(db.String(80), default='LEAD_FORM') # LEAD_FORM, LEAD_FORM_BOQ, etc.
    lead_stage = db.Column(db.String(50), default='Raw lead') # Raw lead, Contacted, Converted, etc.
    submit_time_ist = db.Column(db.String(50)) # Submit time IST string representation
    raw_payload = db.Column(db.Text) # Full JSON payload text
    ip_address = db.Column(db.String(60))
    user_agent = db.Column(db.String(255))

    # Processing and Conversion
    status = db.Column(db.String(30), default='new', index=True) # new, contacted, converted, discarded
    converted_lead_id = db.Column(db.Integer, db.ForeignKey('lead.id'), nullable=True)
    converted_lead_number = db.Column(db.String(30), nullable=True)
    notes = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        for k, v in kwargs.items():
            setattr(self, k, v)

    def to_dict(self):
        parsed_payload = {}
        if self.raw_payload:
            try:
                parsed_payload = json.loads(self.raw_payload)
            except Exception:
                parsed_payload = {'raw': self.raw_payload}

        resolved_name = self.customer_name
        if not resolved_name and (self.first_name or self.last_name):
            resolved_name = f"{self.first_name or ''} {self.last_name or ''}".strip()

        return {
            'id': self.id,
            'lead_id': self.lead_id or f"GL-{self.id:05d}",
            'form_id': self.form_id or '',
            'campaign_id': self.campaign_id or '',
            'campaign_name': self.campaign_name or '',
            'adgroup_id': self.adgroup_id or '',
            'adgroup_name': self.adgroup_name or '',
            'creative_id': self.creative_id or '',
            'gcl_id': self.gcl_id or '',
            'is_test': bool(self.is_test),
            'customer_name': resolved_name or 'Google Ads Prospect',
            'first_name': self.first_name or '',
            'last_name': self.last_name or '',
            'phone': self.phone,
            'phone_verified': bool(self.phone_verified),
            'email': self.email or '',
            'work_email': self.work_email or self.email or '',
            'company_name': self.company_name or '',
            'service_type': self.service_type or 'Home Broadband',
            'plan_interest': self.plan_interest or 'Not Specified',
            'address': self.address or '',
            'city': self.city or '',
            'pincode': self.pincode or '',
            'message': self.message or '',
            'source_type': self.source_type or 'google_ads',
            'form_name': self.form_name or 'Google Ads Lead Form',
            'lead_source': self.lead_source or 'LEAD_FORM',
            'lead_stage': self.lead_stage or 'Raw lead',
            'submit_time_ist': self.submit_time_ist or (self.created_at.strftime('%Y-%m-%d %H:%M') if self.created_at else ''),
            'raw_payload': parsed_payload,
            'ip_address': self.ip_address or '',
            'status': self.status or 'new',
            'converted_lead_id': self.converted_lead_id,
            'converted_lead_number': self.converted_lead_number,
            'notes': self.notes or '',
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }


class SalesWebhookConfig(db.Model):
    __tablename__ = 'sales_webhook_configs'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    integration_name = db.Column(db.String(50), unique=True, default='google_ads', index=True)
    webhook_key = db.Column(db.String(100), nullable=False)
    is_active = db.Column(db.Boolean, default=True)
    auto_create_crm_lead = db.Column(db.Boolean, default=False)
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        for k, v in kwargs.items():
            setattr(self, k, v)

    def to_dict(self):
        return {
            'id': self.id,
            'integration_name': self.integration_name,
            'webhook_key': self.webhook_key,
            'is_active': bool(self.is_active),
            'auto_create_crm_lead': bool(self.auto_create_crm_lead),
            'notes': self.notes or '',
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }


class MetaLead(db.Model):
    __tablename__ = 'meta_leads'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    leadgen_id = db.Column(db.String(100), index=True) # Meta leadgen_id
    form_id = db.Column(db.String(100), index=True) # Meta Instant Form ID
    page_id = db.Column(db.String(100), index=True) # Facebook Page ID
    ad_id = db.Column(db.String(100)) # Meta Ad ID
    adset_id = db.Column(db.String(100)) # Meta AdSet ID
    campaign_id = db.Column(db.String(100)) # Meta Campaign ID
    campaign_name = db.Column(db.String(150)) # e.g. 'Pune High-Speed Fiber'
    ad_name = db.Column(db.String(150)) # e.g. 'Instant Connect Feed Ad'
    platform = db.Column(db.String(50), default='facebook') # facebook, instagram, messenger
    is_test = db.Column(db.Boolean, default=False)

    # Customer and Contact Details
    customer_name = db.Column(db.String(120), nullable=False)
    first_name = db.Column(db.String(80))
    last_name = db.Column(db.String(80))
    phone = db.Column(db.String(30), nullable=False)
    phone_verified = db.Column(db.Boolean, default=False)
    email = db.Column(db.String(120))
    city = db.Column(db.String(80))
    address = db.Column(db.Text)
    pincode = db.Column(db.String(20))
    plan_interest = db.Column(db.String(100))
    custom_fields_json = db.Column(db.Text) # Stored answers to custom form questions (JSON)
    raw_payload = db.Column(db.Text) # Full JSON payload text
    ip_address = db.Column(db.String(60))

    # Processing and Conversion
    status = db.Column(db.String(30), default='new', index=True) # new, contacted, converted, discarded
    converted_lead_id = db.Column(db.Integer, db.ForeignKey('lead.id'), nullable=True)
    converted_lead_number = db.Column(db.String(30), nullable=True)
    notes = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        for k, v in kwargs.items():
            setattr(self, k, v)

    def to_dict(self):
        parsed_custom = {}
        if self.custom_fields_json:
            try:
                parsed_custom = json.loads(self.custom_fields_json)
            except Exception:
                parsed_custom = {'raw': self.custom_fields_json}

        parsed_payload = {}
        if self.raw_payload:
            try:
                parsed_payload = json.loads(self.raw_payload)
            except Exception:
                parsed_payload = {'raw': self.raw_payload}

        resolved_name = self.customer_name
        if not resolved_name and (self.first_name or self.last_name):
            resolved_name = f"{self.first_name or ''} {self.last_name or ''}".strip()

        return {
            'id': self.id,
            'leadgen_id': self.leadgen_id or f"ML-{self.id:05d}",
            'form_id': self.form_id or '',
            'page_id': self.page_id or '',
            'ad_id': self.ad_id or '',
            'adset_id': self.adset_id or '',
            'campaign_id': self.campaign_id or '',
            'campaign_name': self.campaign_name or '',
            'ad_name': self.ad_name or '',
            'platform': self.platform or 'facebook',
            'is_test': bool(self.is_test),
            'customer_name': resolved_name or 'Meta Ads Prospect',
            'first_name': self.first_name or '',
            'last_name': self.last_name or '',
            'phone': self.phone or 'Not Provided',
            'phone_verified': bool(self.phone_verified),
            'email': self.email or '',
            'city': self.city or '',
            'address': self.address or '',
            'pincode': self.pincode or '',
            'plan_interest': self.plan_interest or 'Not Specified',
            'custom_fields': parsed_custom,
            'raw_payload': parsed_payload,
            'ip_address': self.ip_address or '',
            'status': self.status or 'new',
            'converted_lead_id': self.converted_lead_id,
            'converted_lead_number': self.converted_lead_number,
            'notes': self.notes or '',
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }




