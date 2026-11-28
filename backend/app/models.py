from . import db
from datetime import datetime
from app.utils_time import format_iso_ist
import json

class SoftDeleteMixin:
    is_deleted = db.Column(db.Boolean, default=False, nullable=False, index=True)
    deleted_at = db.Column(db.DateTime, nullable=True)

    def soft_delete(self):
        self.is_deleted = True
        self.deleted_at = datetime.utcnow()

    def restore(self):
        self.is_deleted = False
        self.deleted_at = None

class BaseModel(db.Model, SoftDeleteMixin):
    __abstract__ = True

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        for k, v in kwargs.items():
            setattr(self, k, v)

class User(BaseModel):
    __table_args__ = {'extend_existing': True}
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(128))
    name = db.Column(db.String(100))
    role = db.Column(db.String(50))
    phone = db.Column(db.String(20), nullable=True)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    totp_secret = db.Column(db.String(64), nullable=True)
    is_totp_enabled = db.Column(db.Boolean, default=False, nullable=False)
    permissions_json = db.Column(db.Text) 
    portals_json = db.Column(db.Text)
    assigned_store_id = db.Column(db.Integer, db.ForeignKey('stores.id'), nullable=True)
    telegram_chat_id = db.Column(db.String(50), nullable=True, index=True)
    telegram_username = db.Column(db.String(100), nullable=True)
    telegram_link_token = db.Column(db.String(64), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    assigned_store = db.relationship('Store', foreign_keys=[assigned_store_id], lazy=True)
    notification_schedules = db.relationship('UserNotificationSchedule', foreign_keys='UserNotificationSchedule.user_id', lazy=True, cascade='all, delete-orphan', back_populates='user')

    @property
    def permissions(self):
        return json.loads(self.permissions_json) if self.permissions_json else []
    
    @permissions.setter
    def permissions(self, value):
        self.permissions_json = json.dumps(value)

    @property
    def portals(self):
        return json.loads(self.portals_json) if self.portals_json else []

    @portals.setter
    def portals(self, value):
        self.portals_json = json.dumps(value)

    def to_dict(self):
        perms = self.permissions
        ports = self.portals
        if (self.role or '').lower() in ['admin', 'system admin', 'administrator']:
            if not perms or 'all' not in perms:
                perms = ['all']
            ports = ['admin', 'callcenter', 'sales', 'salesexec', 'inventory', 'network', 'finance']

        scheds = [s.to_dict() for s in self.notification_schedules] if getattr(self, 'notification_schedules', None) else []

        return {
            'id': self.id,
            'email': self.email,
            'name': self.name,
            'role': self.role,
            'phone': self.phone or '',
            'is_active': bool(self.is_active) if self.is_active is not None else True,
            'is_totp_enabled': bool(getattr(self, 'is_totp_enabled', False)),
            'assigned_store_id': self.assigned_store_id,
            'assigned_store_name': self.assigned_store.name if self.assigned_store else 'All Stores (Global Access)',
            'permissions': perms,
            'portals': ports,
            'telegram_chat_id': getattr(self, 'telegram_chat_id', '') or '',
            'telegram_username': getattr(self, 'telegram_username', '') or '',
            'telegram_linked': bool(getattr(self, 'telegram_chat_id', None)),
            'notification_schedules': scheds,
            'created_at': format_iso_ist(self.created_at)
        }

class Role(BaseModel):
    __tablename__ = 'roles'
    __table_args__ = {'extend_existing': True}
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), unique=True, nullable=False)
    description = db.Column(db.String(200))
    color = db.Column(db.String(20), default='#1976d2')
    permissions_json = db.Column(db.Text)
    is_system = db.Column(db.Boolean, default=False)
    
    @property
    def permissions(self):
        return json.loads(self.permissions_json) if self.permissions_json else []
    
    @permissions.setter
    def permissions(self, value):
        self.permissions_json = json.dumps(value)

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'description': self.description,
            'color': self.color,
            'permissions': self.permissions,
            'is_system': self.is_system
        }

class Lead(BaseModel):
    __table_args__ = {'extend_existing': True}
    id = db.Column(db.Integer, primary_key=True)
    lead_number = db.Column(db.String(20), unique=True)
    name = db.Column(db.String(100))
    email = db.Column(db.String(120))
    phone = db.Column(db.String(20))
    address = db.Column(db.Text)
    city = db.Column(db.String(50))
    pincode = db.Column(db.String(10))
    service_type = db.Column(db.String(50), default='broadband') # broadband, cctv_installation, cctv_maintenance, home, business
    plan_interest = db.Column(db.String(150))
    status = db.Column(db.String(50), default='new') # new, feasibility, feasibility_passed, quoted, in_progress, installed, converted, cancelled
    source = db.Column(db.String(50), default='manual') # manual, website, referral, callcenter, sales_executive
    assigned_to = db.Column(db.Integer, db.ForeignKey('user.id'))
    follow_up_date = db.Column(db.DateTime)
    notes = db.Column(db.Text)
    is_urgent = db.Column(db.Boolean, default=False)
    inquiry_id = db.Column(db.Integer, db.ForeignKey('inquiry.id'), nullable=True)
    inquiry_number = db.Column(db.String(30), nullable=True)
    callback_time = db.Column(db.DateTime, nullable=True)
    callback_status = db.Column(db.String(20), default=None, nullable=True) # scheduled, completed, cancelled
    callback_notes = db.Column(db.Text, nullable=True)
    # CCTV Contextual Fields
    cctv_camera_count = db.Column(db.Integer, nullable=True)
    cctv_channel_count = db.Column(db.Integer, nullable=True)
    cctv_premises_type = db.Column(db.String(50), nullable=True)
    cctv_storage_days = db.Column(db.Integer, nullable=True)
    cctv_issue_description = db.Column(db.Text, nullable=True)
    cctv_brand = db.Column(db.String(100), nullable=True)
    cctv_amc_status = db.Column(db.String(50), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        cb_fmt = None
        if self.callback_time:
            try:
                cb_val = self.callback_time
                if isinstance(cb_val, str):
                    from datetime import datetime as dt_cls
                    cb_val = dt_cls.fromisoformat(cb_val.replace('Z', '+00:00'))
                from datetime import timezone
                from app.utils_time import IST
                cb_utc = cb_val.replace(tzinfo=timezone.utc) if cb_val.tzinfo is None else cb_val
                cb_ist = cb_utc.astimezone(IST)
                cb_fmt = cb_ist.strftime('%d %b %Y, %I:%M %p')
            except Exception:
                cb_fmt = str(self.callback_time)

        return {
            'id': self.id,
            'lead_number': self.lead_number,
            'name': self.name,
            'email': self.email,
            'phone': self.phone,
            'address': self.address,
            'city': self.city,
            'pincode': self.pincode,
            'service_type': self.service_type or 'broadband',
            'plan_interest': self.plan_interest,
            'status': self.status,
            'source': self.source,
            'is_urgent': self.is_urgent,
            'inquiry_id': self.inquiry_id,
            'inquiry_number': self.inquiry_number,
            'follow_up_date': format_iso_ist(self.follow_up_date),
            'callback_time': format_iso_ist(self.callback_time),
            'callback_formatted': cb_fmt,
            'callback_status': self.callback_status,
            'callback_notes': self.callback_notes,
            'has_scheduled_callback': bool(self.callback_time and self.callback_status == 'scheduled'),
            'notes': self.notes,
            'cctv_camera_count': self.cctv_camera_count,
            'cctv_channel_count': self.cctv_channel_count,
            'cctv_premises_type': self.cctv_premises_type,
            'cctv_storage_days': self.cctv_storage_days,
            'cctv_issue_description': self.cctv_issue_description,
            'cctv_brand': self.cctv_brand,
            'cctv_amc_status': self.cctv_amc_status,
            'created_at': format_iso_ist(self.created_at),
            'updated_at': format_iso_ist(self.updated_at)
        }

class Customer(BaseModel):
    __table_args__ = {'extend_existing': True}
    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True)
    phone = db.Column(db.String(20), nullable=False)
    address = db.Column(db.Text)
    plan_id = db.Column(db.Integer, db.ForeignKey('broadband_plans.id'))
    status = db.Column(db.String(20), default='active') # active, suspended, terminated
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def to_dict(self):
        return {
            'id': self.id,
            'customer_id': self.customer_id,
            'name': self.name,
            'email': self.email,
            'phone': self.phone,
            'address': self.address,
            'status': self.status,
            'created_at': self.created_at.isoformat()
        }

class OLT(BaseModel):
    __table_args__ = {'extend_existing': True}
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100))
    ip_address = db.Column(db.String(50))
    status = db.Column(db.String(20)) # online, offline, maintenance
    sectors = db.Column(db.Integer, default=0)
    connected_users = db.Column(db.Integer, default=0)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow)

class Product(BaseModel):
    __table_args__ = {'extend_existing': True}
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100))
    category = db.Column(db.String(50))
    stock_level = db.Column(db.Integer, default=0)
    min_threshold = db.Column(db.Integer, default=10)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow)

class SystemSetting(BaseModel):
    __tablename__ = 'system_settings'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    category = db.Column(db.String(50), nullable=False, default='general', index=True)
    key = db.Column(db.String(100), unique=True, nullable=False, index=True)
    value = db.Column(db.Text, nullable=True)
    value_type = db.Column(db.String(20), default='string')
    description = db.Column(db.String(255), nullable=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    updated_by = db.Column(db.String(100), nullable=True)

    def get_parsed_value(self):
        if self.value is None:
            return None
        vt = (self.value_type or 'string').lower()
        if vt in ('bool', 'boolean'):
            return self.value.lower() in ('true', '1', 'yes', 't')
        elif vt in ('int', 'integer'):
            try:
                return int(self.value)
            except (ValueError, TypeError):
                return 0
        elif vt == 'float':
            try:
                return float(self.value)
            except (ValueError, TypeError):
                return 0.0
        elif vt == 'json':
            try:
                return json.loads(self.value)
            except Exception:
                return self.value
        return self.value

    def set_parsed_value(self, val):
        if val is None:
            self.value = None
            self.value_type = 'string'
        elif isinstance(val, bool):
            self.value = 'true' if val else 'false'
            self.value_type = 'bool'
        elif isinstance(val, int):
            self.value = str(val)
            self.value_type = 'int'
        elif isinstance(val, float):
            self.value = str(val)
            self.value_type = 'float'
        elif isinstance(val, (dict, list)):
            self.value = json.dumps(val)
            self.value_type = 'json'
        else:
            self.value = str(val)
            self.value_type = 'string'

    def to_dict(self):
        return {
            'id': self.id,
            'category': self.category,
            'key': self.key,
            'value': self.get_parsed_value(),
            'raw_value': self.value,
            'value_type': self.value_type,
            'description': self.description,
            'updated_at': format_iso_ist(self.updated_at),
            'updated_by': self.updated_by or 'System'
        }

    @classmethod
    def get_value(cls, key, default=None):
        setting = cls.query.filter_by(key=key, is_deleted=False).first()
        if setting:
            parsed = setting.get_parsed_value()
            return parsed if parsed is not None else default
        return default

    @classmethod
    def set_value(cls, key, value, category='general', description=None, updated_by=None):
        setting = cls.query.filter_by(key=key).first()
        if not setting:
            setting = cls(key=key, category=category, description=description, updated_by=updated_by)
            db.session.add(setting)
        setting.category = category
        if description:
            setting.description = description
        if updated_by:
            setting.updated_by = updated_by
        setting.set_parsed_value(value)
        setting.updated_at = datetime.utcnow()
        setting.is_deleted = False
        return setting


class NotificationRule(BaseModel):
    """
    Operator-controlled notification policy rules.
    Governs whether an event is AUTOMATED, MANUAL (Share Button), or DISABLED,
    along with transmission medium, recipients, quiet hours, and message template.
    """
    __tablename__ = 'notification_rules'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    event_key = db.Column(db.String(50), unique=True, nullable=False, index=True)
    event_name = db.Column(db.String(100), nullable=False)
    category = db.Column(db.String(30), nullable=False, index=True) # NETWORK, WAREHOUSE, FINANCE, SALES, CALLCENTER, ADMIN
    module_page = db.Column(db.String(100), nullable=True) # Page path e.g. 'inventory/dispatch', 'inventory/catalog'
    description = db.Column(db.String(255), nullable=True) # Concise operational description
    dispatch_mode = db.Column(db.String(20), default='MANUAL', nullable=False) # AUTOMATED, MANUAL, SCHEDULED, DISABLED
    enable_whatsapp_direct = db.Column(db.Boolean, default=False, nullable=False)
    enable_whatsapp_group = db.Column(db.Boolean, default=False, nullable=False)
    enable_email = db.Column(db.Boolean, default=True, nullable=False)
    enable_in_app = db.Column(db.Boolean, default=True, nullable=False)
    enable_telegram = db.Column(db.Boolean, default=True, nullable=False)
    telegram_target = db.Column(db.String(30), default='GROUP', nullable=True) # GROUP, DIRECT, BOTH
    target_telegram_chats = db.Column(db.Text, nullable=True)
    target_group_name = db.Column(db.String(100), nullable=True)
    target_roles = db.Column(db.String(255), nullable=True) # comma-separated roles
    target_emails = db.Column(db.Text, nullable=True) # comma-separated emails
    target_phone = db.Column(db.String(50), nullable=True) # default fallback phone
    quiet_hours_enabled = db.Column(db.Boolean, default=True, nullable=False)
    quiet_hours_start = db.Column(db.String(10), default='22:00', nullable=True)
    quiet_hours_end = db.Column(db.String(10), default='07:00', nullable=True)
    scheduled_digest_time = db.Column(db.String(10), nullable=True) # e.g. '21:00' or None for instant
    scheduled_frequency = db.Column(db.String(20), default='INSTANT', nullable=True) # INSTANT, DAILY, WEEKLY
    template_body = db.Column(db.Text, nullable=True)
    whatsapp_template_name = db.Column(db.String(100), nullable=True) # Pre-approved Meta/TTBS template name
    whatsapp_template_lang = db.Column(db.String(10), default='en', nullable=True) # Template language code (e.g. en, en_US, hi)
    whatsapp_template_params = db.Column(db.Text, nullable=True) # Comma-separated variable mapping: {param1},{param2}...
    channel_schedules_json = db.Column(db.Text, nullable=True) # JSON dict: {'whatsapp': {...}, 'telegram': {...}, 'email': {...}, 'inapp': {...}}
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def get_channel_schedules(self):
        import json
        res = {}
        if self.channel_schedules_json:
            try:
                res = json.loads(self.channel_schedules_json)
            except Exception:
                res = {}
        if not isinstance(res, dict):
            res = {}

        default_channels = ['whatsapp', 'telegram', 'email', 'inapp']
        for ch in default_channels:
            if ch not in res or not isinstance(res[ch], dict):
                res[ch] = {
                    'schedule_type': self.scheduled_frequency or 'INSTANT',
                    'delivery_time': self.scheduled_digest_time or '09:00',
                    'days_of_week': ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN'],
                    'interval_days': 1,
                    'quiet_hours_enabled': bool(self.quiet_hours_enabled),
                    'quiet_hours_start': getattr(self, 'quiet_hours_start', '22:00') or '22:00',
                    'quiet_hours_end': getattr(self, 'quiet_hours_end', '07:00') or '07:00',
                    'allow_critical_instant': True
                }
            else:
                c = res[ch]
                if 'schedule_type' not in c:
                    c['schedule_type'] = self.scheduled_frequency or 'INSTANT'
                if 'delivery_time' not in c:
                    c['delivery_time'] = self.scheduled_digest_time or '09:00'
                if 'days_of_week' not in c:
                    c['days_of_week'] = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN']
                if 'interval_days' not in c:
                    c['interval_days'] = 1
                if 'quiet_hours_enabled' not in c:
                    c['quiet_hours_enabled'] = bool(self.quiet_hours_enabled)
                if 'quiet_hours_start' not in c:
                    c['quiet_hours_start'] = getattr(self, 'quiet_hours_start', '22:00') or '22:00'
                if 'quiet_hours_end' not in c:
                    c['quiet_hours_end'] = getattr(self, 'quiet_hours_end', '07:00') or '07:00'
                if 'allow_critical_instant' not in c:
                    c['allow_critical_instant'] = True
        return res

    def set_channel_schedule(self, channel, sched_dict):
        import json
        curr = self.get_channel_schedules()
        ch = str(channel).lower()
        if ch in curr and isinstance(curr[ch], dict):
            curr[ch].update(sched_dict)
        else:
            curr[ch] = sched_dict
        self.channel_schedules_json = json.dumps(curr)

    def to_dict(self):
        return {
            'id': self.id,
            'event_key': self.event_key,
            'event_name': self.event_name,
            'category': self.category,
            'module_page': getattr(self, 'module_page', '') or '',
            'description': getattr(self, 'description', '') or '',
            'dispatch_mode': self.dispatch_mode or 'MANUAL',
            'enable_whatsapp_direct': bool(self.enable_whatsapp_direct),
            'enable_whatsapp_group': bool(self.enable_whatsapp_group),
            'enable_email': bool(self.enable_email),
            'enable_in_app': bool(getattr(self, 'enable_in_app', True)),
            'enable_telegram': bool(getattr(self, 'enable_telegram', True)),
            'telegram_target': getattr(self, 'telegram_target', 'GROUP') or 'GROUP',
            'target_telegram_chats': getattr(self, 'target_telegram_chats', '') or '',
            'target_group_name': self.target_group_name or '',
            'target_roles': self.target_roles or '',
            'target_emails': self.target_emails or '',
            'target_phone': self.target_phone or '',
            'quiet_hours_enabled': bool(self.quiet_hours_enabled),
            'quiet_hours_start': getattr(self, 'quiet_hours_start', '22:00') or '22:00',
            'quiet_hours_end': getattr(self, 'quiet_hours_end', '07:00') or '07:00',
            'scheduled_digest_time': self.scheduled_digest_time or '',
            'scheduled_frequency': getattr(self, 'scheduled_frequency', 'INSTANT') or 'INSTANT',
            'channel_schedules': self.get_channel_schedules(),
            'template_body': self.template_body or '',
            'whatsapp_template_name': getattr(self, 'whatsapp_template_name', '') or '',
            'whatsapp_template_lang': getattr(self, 'whatsapp_template_lang', 'en') or 'en',
            'whatsapp_template_params': getattr(self, 'whatsapp_template_params', '') or '',
            'is_active': bool(self.is_active),
            'updated_at': format_iso_ist(self.updated_at)
        }


class NotificationLog(BaseModel):
    """
    Immutable audit log for all system-dispatched and operator-shared notifications.
    Tracks channel, delivery status, recipients, and operator attribution.
    """
    __tablename__ = 'notification_logs'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    channel = db.Column(db.String(30), nullable=False) # WHATSAPP_DIRECT, WHATSAPP_GROUP, WHATSAPP_WEB_SHARE, EMAIL
    dispatch_type = db.Column(db.String(20), nullable=False) # AUTOMATED, MANUAL_SHARE
    operator_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    operator_name = db.Column(db.String(100), nullable=True)
    recipient = db.Column(db.String(150), nullable=False)
    event_key = db.Column(db.String(50), nullable=False, index=True)
    reference_id = db.Column(db.String(100), nullable=True)
    subject = db.Column(db.String(200), nullable=True)
    message_body = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(30), default='SENT', nullable=False) # SENT, SHARED_TO_WEB, FAILED, DELIVERED, READ
    external_msg_id = db.Column(db.String(100), index=True, nullable=True)
    error_details = db.Column(db.Text, nullable=True)
    retry_count = db.Column(db.Integer, default=0, nullable=False)
    next_retry_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    operator = db.relationship('User', foreign_keys=[operator_id], lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'channel': self.channel,
            'dispatch_type': self.dispatch_type,
            'operator_id': self.operator_id,
            'operator_name': self.operator_name or (self.operator.name if self.operator else 'System'),
            'recipient': self.recipient,
            'event_key': self.event_key,
            'reference_id': self.reference_id or '',
            'subject': self.subject or '',
            'message_body': self.message_body,
            'status': self.status or 'SENT',
            'external_msg_id': self.external_msg_id or '',
            'error_details': self.error_details or '',
            'retry_count': int(self.retry_count or 0),
            'next_retry_at': format_iso_ist(self.next_retry_at) if self.next_retry_at else None,
            'created_at': format_iso_ist(self.created_at)
        }


class InAppNotification(BaseModel):
    """
    Persistent in-app notification center inbox.
    Delivers real-time notifications to users and groups,
    tracking read/unread state and supporting navigation links.
    """
    __tablename__ = 'in_app_notifications'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=True, index=True)
    target_role = db.Column(db.String(50), nullable=True, index=True) # e.g. 'admin', 'inventory', 'finance', 'callcenter' or None for all
    title = db.Column(db.String(150), nullable=False)
    message = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(50), default='SYSTEM', nullable=False, index=True) # WAREHOUSE, NETWORK, FINANCE, SALES, CALLCENTER, ADMIN, SYSTEM
    event_key = db.Column(db.String(50), nullable=True, index=True)
    reference_id = db.Column(db.String(100), nullable=True)
    module_page = db.Column(db.String(100), nullable=True)
    is_read = db.Column(db.Boolean, default=False, nullable=False, index=True)
    read_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    user = db.relationship('User', foreign_keys=[user_id], lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'target_role': self.target_role or '',
            'title': self.title,
            'message': self.message,
            'category': self.category or 'SYSTEM',
            'event_key': self.event_key or '',
            'reference_id': self.reference_id or '',
            'module_page': self.module_page or '',
            'is_read': bool(self.is_read),
            'read_at': format_iso_ist(self.read_at) if self.read_at else None,
            'created_at': format_iso_ist(self.created_at)
        }


class UserNotificationSchedule(BaseModel):
    """
    User-specific channel-wise delivery schedule and timing policy.
    Governs when, at what time, and how frequently (instant, daily, weekly, interval days)
    an operator receives notification messages across communication channels (WhatsApp, Telegram, Email, In-App).
    """
    __tablename__ = 'user_notification_schedules'
    __table_args__ = (
        db.UniqueConstraint('user_id', 'channel', name='uq_user_channel_schedule'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    channel = db.Column(db.String(30), nullable=False) # 'WHATSAPP', 'TELEGRAM', 'EMAIL', 'IN_APP'
    is_enabled = db.Column(db.Boolean, default=True, nullable=False)
    schedule_type = db.Column(db.String(20), default='INSTANT', nullable=False) # 'INSTANT', 'DAILY', 'WEEKLY', 'INTERVAL'
    delivery_time = db.Column(db.String(10), default='09:00', nullable=True) # HH:MM (IST)
    days_of_week = db.Column(db.String(100), default='MON', nullable=True) # Comma-separated: MON,TUE,WED,THU,FRI,SAT,SUN
    interval_days = db.Column(db.Integer, default=1, nullable=True) # Interval in days: 1, 2, 3, 7, etc.
    last_delivered_at = db.Column(db.DateTime, nullable=True) # UTC timestamp of last delivery
    quiet_hours_enabled = db.Column(db.Boolean, default=False, nullable=False)
    quiet_hours_start = db.Column(db.String(10), default='22:00', nullable=True)
    quiet_hours_end = db.Column(db.String(10), default='07:00', nullable=True)
    allow_critical_instant = db.Column(db.Boolean, default=True, nullable=False)
    categories = db.Column(db.String(255), default='ALL', nullable=True) # 'ALL' or comma-separated list
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = db.relationship('User', foreign_keys=[user_id], lazy=True, back_populates='notification_schedules')

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'channel': (self.channel or '').upper(),
            'is_enabled': bool(self.is_enabled),
            'schedule_type': (self.schedule_type or 'INSTANT').upper(),
            'delivery_time': self.delivery_time or '09:00',
            'days_of_week': (self.days_of_week or 'MON').upper(),
            'interval_days': int(self.interval_days or 1),
            'last_delivered_at': format_iso_ist(self.last_delivered_at) if self.last_delivered_at else None,
            'quiet_hours_enabled': bool(self.quiet_hours_enabled),
            'quiet_hours_start': self.quiet_hours_start or '22:00',
            'quiet_hours_end': self.quiet_hours_end or '07:00',
            'allow_critical_instant': bool(self.allow_critical_instant),
            'categories': self.categories or 'ALL',
            'created_at': format_iso_ist(self.created_at),
            'updated_at': format_iso_ist(self.updated_at)
        }







class AdminVaultItem(BaseModel):
    """
    Encrypted Credentials & Password Vault for individual admin users.
    Passwords and configuration attachments are encrypted at rest via AES-128-CBC + HMAC-SHA256 (Fernet).
    Viewing or editing decrypted passwords requires 2FA (Email OTP / TOTP / Recovery Code) verification.
    """
    __tablename__ = 'admin_vault_items'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    title = db.Column(db.String(150), nullable=False)
    category = db.Column(db.String(50), default='GENERAL', nullable=False, index=True)
    folder = db.Column(db.String(100), default='General', nullable=False, index=True)
    tags = db.Column(db.String(255), nullable=True)
    username = db.Column(db.String(150), nullable=True)
    encrypted_password = db.Column(db.Text, nullable=False)
    url = db.Column(db.String(500), nullable=True)
    notes = db.Column(db.Text, nullable=True)
    is_favorite = db.Column(db.Boolean, default=False, nullable=False, index=True)
    expires_at = db.Column(db.DateTime, nullable=True, index=True)
    config_filename = db.Column(db.String(150), nullable=True)
    config_filesize = db.Column(db.Integer, default=0, nullable=False)
    encrypted_config = db.Column(db.Text, nullable=True)
    last_accessed_at = db.Column(db.DateTime, nullable=True)
    created_by_name = db.Column(db.String(120), nullable=True)
    last_modified_by_name = db.Column(db.String(120), nullable=True)
    last_accessed_by_name = db.Column(db.String(120), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = db.relationship('User', foreign_keys=[user_id], lazy=True)

    def to_dict(self, include_password=False, decrypted_password=None):
        from datetime import datetime
        now_utc = datetime.utcnow()
        is_expired = bool(self.expires_at and self.expires_at < now_utc)
        days_until_expiry = int((self.expires_at - now_utc).days) if self.expires_at else None
        is_expiring_soon = bool(self.expires_at and not is_expired and days_until_expiry is not None and days_until_expiry <= 14)
        tag_list = [t.strip() for t in (self.tags or '').split(',') if t.strip()]

        return {
            'id': self.id,
            'user_id': self.user_id,
            'title': self.title,
            'category': self.category or 'GENERAL',
            'folder': self.folder or 'General',
            'tags': tag_list,
            'tags_raw': self.tags or '',
            'username': self.username or '',
            'url': self.url or '',
            'notes': self.notes or '',
            'is_favorite': bool(self.is_favorite),
            'has_password': bool(self.encrypted_password),
            'password_masked': '••••••••••••' if self.encrypted_password else '',
            'password': decrypted_password if include_password else None,
            'expires_at': format_iso_ist(self.expires_at) if self.expires_at else None,
            'expires_at_date': self.expires_at.strftime('%Y-%m-%d') if self.expires_at else None,
            'is_expired': is_expired,
            'is_expiring_soon': is_expiring_soon,
            'days_until_expiry': days_until_expiry,
            'has_config': bool(self.config_filename and self.encrypted_config),
            'config_filename': self.config_filename or '',
            'config_filesize': int(self.config_filesize or 0),
            'last_accessed_at': format_iso_ist(self.last_accessed_at) if self.last_accessed_at else None,
            'created_by_name': getattr(self, 'created_by_name', None) or (self.user.name if self.user else 'System Admin'),
            'last_modified_by_name': getattr(self, 'last_modified_by_name', None) or (self.user.name if self.user else 'System Admin'),
            'last_accessed_by_name': getattr(self, 'last_accessed_by_name', None) or ((self.user.name if self.user else 'System Admin') if self.last_accessed_at else None),
            'created_at': format_iso_ist(self.created_at),
            'updated_at': format_iso_ist(self.updated_at)
        }


class AdminVault2FA(BaseModel):
    """
    Active 2FA state, TOTP configuration, recovery codes, and unlock session tokens for Admin Vault.
    Guarantees that viewing or editing sensitive credentials requires verified authentication.
    """
    __tablename__ = 'admin_vault_2fa'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, unique=True, index=True)
    otp_code = db.Column(db.String(64), nullable=True)
    otp_expires_at = db.Column(db.DateTime, nullable=True)
    failed_attempts = db.Column(db.Integer, default=0, nullable=False)
    locked_until = db.Column(db.DateTime, nullable=True)
    session_token = db.Column(db.String(64), nullable=True, index=True)
    session_expires_at = db.Column(db.DateTime, nullable=True)
    last_verified_at = db.Column(db.DateTime, nullable=True)

    # Multi-factor security extensions
    totp_secret = db.Column(db.String(64), nullable=True)
    totp_enabled = db.Column(db.Boolean, default=False, nullable=False)
    recovery_codes_hash = db.Column(db.Text, nullable=True)
    master_password_hash = db.Column(db.String(255), nullable=True)
    auto_lock_minutes = db.Column(db.Integer, default=15, nullable=False)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = db.relationship('User', foreign_keys=[user_id], lazy=True)

    def to_dict(self):
        import json
        from datetime import datetime
        now = datetime.utcnow()
        is_locked = bool(self.locked_until and self.locked_until > now)
        lock_remaining = int((self.locked_until - now).total_seconds()) if is_locked else 0
        is_valid = bool(not is_locked and self.session_token and self.session_expires_at and self.session_expires_at > now)
        seconds_remaining = int((self.session_expires_at - now).total_seconds()) if is_valid else 0

        rc_count = 0
        if self.recovery_codes_hash:
            try:
                rc_list = json.loads(self.recovery_codes_hash)
                rc_count = len(rc_list) if isinstance(rc_list, list) else 0
            except Exception:
                rc_count = 0

        return {
            'user_id': self.user_id,
            'is_unlocked': is_valid,
            'is_locked': is_locked,
            'lock_remaining': max(0, lock_remaining),
            'failed_attempts': int(self.failed_attempts or 0),
            'expires_in': max(0, seconds_remaining),
            'last_verified_at': format_iso_ist(self.last_verified_at) if self.last_verified_at else None,
            'totp_enabled': bool(self.totp_enabled),
            'has_master_password': bool(self.master_password_hash),
            'remaining_recovery_codes': rc_count,
            'auto_lock_minutes': int(self.auto_lock_minutes or 15)
        }

class AdminVaultHistory(BaseModel):
    """
    Credential password rotation history and rollback ledger for Admin Vault.
    Maintains previous encrypted password revisions so network engineers are never
    locked out of physical equipment if a newly provisioned credential fails to apply.
    """
    __tablename__ = 'admin_vault_history'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    vault_item_id = db.Column(db.Integer, db.ForeignKey('admin_vault_items.id', ondelete='CASCADE'), nullable=False, index=True)
    encrypted_password = db.Column(db.Text, nullable=False)
    version = db.Column(db.Integer, default=1, nullable=False)
    changed_by_user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    notes = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    vault_item = db.relationship('AdminVaultItem', foreign_keys=[vault_item_id], lazy=True)
    changed_by = db.relationship('User', foreign_keys=[changed_by_user_id], lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'vault_item_id': self.vault_item_id,
            'version': self.version,
            'changed_by_user_id': self.changed_by_user_id,
            'changed_by_name': self.changed_by.name if self.changed_by else 'System Admin',
            'notes': self.notes or '',
            'created_at': format_iso_ist(self.created_at) if self.created_at else None
        }

