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
    assigned_store_id = db.Column(db.Integer, nullable=True)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    allowed_sites_json = db.Column(db.Text, nullable=True)
    timezone = db.Column(db.String(64), nullable=True, default='UTC')
    locale = db.Column(db.String(32), nullable=True, default='en-US')
    telegram_chat_id = db.Column(db.String(50), nullable=True, index=True)
    telegram_username = db.Column(db.String(100), nullable=True)
    telegram_link_token = db.Column(db.String(64), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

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

    @property
    def allowed_sites(self):
        return json.loads(self.allowed_sites_json) if self.allowed_sites_json else []

    @allowed_sites.setter
    def allowed_sites(self, value):
        cleaned = [str(s).strip() for s in (value or []) if str(s).strip()]
        self.allowed_sites_json = json.dumps(cleaned)

    def to_dict(self):
        perms = self.permissions
        ports = self.portals
        if (self.role or '').lower() in ['admin', 'system admin', 'administrator']:
            if not perms or 'all' not in perms:
                perms = ['all']
            ports = ['network']
        elif (self.role or '').lower() == 'super_admin':
            perms = ['command_center:*']
            ports = ['command_center']

        scheds = [s.to_dict() for s in self.notification_schedules] if getattr(self, 'notification_schedules', None) else []

        return {
            'id': self.id,
            'email': self.email,
            'name': self.name,
            'role': self.role,
            'phone': self.phone or '',
            'is_active': bool(self.is_active) if self.is_active is not None else True,
            'needs_activation': bool((self.password_hash or '').startswith('!PENDING!')),
            'is_totp_enabled': bool(getattr(self, 'is_totp_enabled', False)),
            'assigned_store_id': self.assigned_store_id,
            'assigned_store_name': 'Global Access',
            'tenant_id': getattr(self, 'tenant_id', None),
            'allowed_sites': self.allowed_sites,
            'timezone': getattr(self, 'timezone', None) or 'UTC',
            'locale': getattr(self, 'locale', None) or 'en-US',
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


class MobilePushToken(db.Model):
    """Registered mobile FCM/WebPush device tokens for background outage wakeup alerts."""
    __tablename__ = 'mobile_push_tokens'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    device_token = db.Column(db.String(512), nullable=False, unique=True, index=True)
    platform = db.Column(db.String(20), nullable=False, default='android')
    device_name = db.Column(db.String(120), nullable=True)
    app_version = db.Column(db.String(32), nullable=True)
    min_severity = db.Column(db.String(20), nullable=False, default='CRITICAL')
    quiet_hours_enabled = db.Column(db.Boolean, nullable=False, default=False)
    quiet_hours_start = db.Column(db.String(5), nullable=True)
    quiet_hours_end = db.Column(db.String(5), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    last_seen_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_pushed_at = db.Column(db.DateTime, nullable=True)
    last_error = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = db.relationship('User', foreign_keys=[user_id], lazy=True)

    def to_dict(self):
        tok = self.device_token or ''
        preview = f"...{tok[-8:]}" if len(tok) > 8 else tok
        return {
            'id': self.id,
            'user_id': self.user_id,
            'tenant_id': self.tenant_id,
            'token_preview': preview,
            'platform': self.platform or 'android',
            'device_name': self.device_name or 'Mobile Device',
            'app_version': self.app_version or '',
            'min_severity': (self.min_severity or 'CRITICAL').upper(),
            'quiet_hours_enabled': bool(self.quiet_hours_enabled),
            'quiet_hours_start': self.quiet_hours_start or '',
            'quiet_hours_end': self.quiet_hours_end or '',
            'is_active': bool(self.is_active),
            'last_seen_at': format_iso_ist(self.last_seen_at) if self.last_seen_at else None,
            'last_pushed_at': format_iso_ist(self.last_pushed_at) if self.last_pushed_at else None,
            'last_error': self.last_error or '',
            'created_at': format_iso_ist(self.created_at) if self.created_at else None,
        }


class MobilePairingCode(db.Model):
    """One-time random pairing code / QR payload generated on web app to activate a mobile app."""
    __tablename__ = 'mobile_pairing_codes'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    code_hash = db.Column(db.String(128), nullable=False, unique=True, index=True)
    code_hint = db.Column(db.String(8), nullable=True)
    server_url = db.Column(db.String(255), nullable=True)
    created_by_ip = db.Column(db.String(64), nullable=True)
    expires_at = db.Column(db.DateTime, nullable=False, index=True)
    is_used = db.Column(db.Boolean, nullable=False, default=False)
    used_at = db.Column(db.DateTime, nullable=True)
    paired_device_id = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User', foreign_keys=[user_id], lazy=True)


class MobilePairedDevice(db.Model):
    """Activated mobile app session bound to a never-expiring revocable device refresh token."""
    __tablename__ = 'mobile_paired_devices'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    device_name = db.Column(db.String(120), nullable=False, default='Mobile Device')
    device_model = db.Column(db.String(120), nullable=True)
    platform = db.Column(db.String(20), nullable=False, default='android')
    app_version = db.Column(db.String(32), nullable=True)
    device_token_hash = db.Column(db.String(128), nullable=False, unique=True, index=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    paired_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_active_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_ip = db.Column(db.String(64), nullable=True)
    revoked_at = db.Column(db.DateTime, nullable=True)
    revoked_by = db.Column(db.Integer, nullable=True)

    user = db.relationship('User', foreign_keys=[user_id], lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'user_name': getattr(self.user, 'name', None) or getattr(self.user, 'email', None) if self.user else None,
            'user_email': getattr(self.user, 'email', None) if self.user else None,
            'tenant_id': self.tenant_id,
            'device_name': self.device_name or 'Mobile Device',
            'device_model': self.device_model or '',
            'platform': self.platform or 'android',
            'app_version': self.app_version or '',
            'is_active': bool(self.is_active),
            'paired_at': format_iso_ist(self.paired_at) if self.paired_at else None,
            'last_active_at': format_iso_ist(self.last_active_at) if self.last_active_at else None,
            'last_ip': self.last_ip or '',
            'revoked_at': format_iso_ist(self.revoked_at) if self.revoked_at else None,
        }


class AuditLog(BaseModel):
    """System-wide immutable audit log."""
    __tablename__ = 'audit_logs'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    user_name = db.Column(db.String(100))
    action = db.Column(db.String(50), nullable=False)
    module = db.Column(db.String(50), default='Network')
    record_id = db.Column(db.String(50))
    old_value = db.Column(db.Text)
    new_value = db.Column(db.Text)
    ip_address = db.Column(db.String(50))
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'user_name': self.user_name or 'System',
            'action': self.action,
            'module': self.module,
            'record_id': self.record_id,
            'old_value': self.old_value,
            'new_value': self.new_value,
            'ip_address': self.ip_address,
            'timestamp': format_iso_ist(self.timestamp)
        }


class IspTenant(BaseModel):
    """Multi-tenant ISP company & SaaS subscription registry managed via Orbi Command Center."""
    __tablename__ = 'isp_tenants'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    tenant_id = db.Column(db.String(64), unique=True, nullable=False, index=True)
    company_name = db.Column(db.String(160), nullable=False)
    contact_email = db.Column(db.String(120), nullable=True)
    plan = db.Column(db.String(32), nullable=False, default='starter')  # starter | growth | enterprise
    status = db.Column(db.String(24), nullable=False, default='active', index=True)  # active | trial | suspended | expired
    max_olts = db.Column(db.Integer, nullable=False, default=10)
    max_users = db.Column(db.Integer, nullable=False, default=10)
    expires_at = db.Column(db.DateTime, nullable=True)
    notes = db.Column(db.String(500), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def is_subscription_active(self) -> bool:
        if getattr(self, 'is_deleted', False):
            return False
        st = (self.status or '').strip().lower()
        if st not in ('active', 'trial'):
            return False
        if self.expires_at and self.expires_at < datetime.utcnow():
            return False
        return True

    def to_dict(self):
        return {
            'id': self.id,
            'tenant_id': self.tenant_id,
            'company_name': self.company_name,
            'contact_email': self.contact_email or '',
            'plan': self.plan or 'starter',
            'status': self.status or 'active',
            'subscription_active': self.is_subscription_active(),
            'max_olts': int(self.max_olts or 10),
            'max_users': int(self.max_users or 10),
            'expires_at': format_iso_ist(self.expires_at) if self.expires_at else None,
            'notes': self.notes or '',
            'created_at': format_iso_ist(self.created_at),
            'updated_at': format_iso_ist(self.updated_at) if self.updated_at else None,
        }


class UserActivationCode(BaseModel):
    """One-time activation code issued by Super Admin for first-time user password setup."""
    __tablename__ = 'user_activation_codes'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    code_hash = db.Column(db.String(64), unique=True, nullable=False, index=True)
    code_preview = db.Column(db.String(32), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    email = db.Column(db.String(120), nullable=False, index=True)
    created_by_user_id = db.Column(db.Integer, nullable=True)
    expires_at = db.Column(db.DateTime, nullable=False)
    used_at = db.Column(db.DateTime, nullable=True)
    is_revoked = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    def to_dict(self):
        now = datetime.utcnow()
        state = 'used' if self.used_at else ('revoked' if self.is_revoked else ('expired' if self.expires_at < now else 'pending'))
        return {
            'id': self.id,
            'code_preview': self.code_preview,
            'user_id': self.user_id,
            'tenant_id': self.tenant_id,
            'email': self.email,
            'state': state,
            'expires_at': format_iso_ist(self.expires_at),
            'used_at': format_iso_ist(self.used_at) if self.used_at else None,
            'is_revoked': bool(self.is_revoked),
            'created_at': format_iso_ist(self.created_at),
        }


class CommandCenterAuditLog(BaseModel):
    """Immutable audit log for Orbi Command Center (Super Admin) actions."""
    __tablename__ = 'command_center_audit_logs'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    actor_user_id = db.Column(db.Integer, nullable=True)
    actor_email = db.Column(db.String(120), nullable=True)
    action = db.Column(db.String(64), nullable=False)
    target_tenant_id = db.Column(db.String(64), nullable=True, index=True)
    target_user_email = db.Column(db.String(120), nullable=True)
    details = db.Column(db.String(500), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)

    def to_dict(self):
        return {
            'id': self.id,
            'actor_user_id': self.actor_user_id,
            'actor_email': self.actor_email or '',
            'action': self.action,
            'target_tenant_id': self.target_tenant_id or '',
            'target_user_email': self.target_user_email or '',
            'details': self.details or '',
            'created_at': format_iso_ist(self.created_at),
        }


class OnboardingFrictionEvent(BaseModel):
    """Privacy-safe anonymized onboarding, preflight failure, and docs helpfulness telemetry."""
    __tablename__ = 'onboarding_friction_events'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    event_type = db.Column(db.String(48), nullable=False, index=True)  # preflight_probe|device_created|wizard_step|docs_helpful|docs_opened
    step_name = db.Column(db.String(64), nullable=True)
    device_type = db.Column(db.String(48), nullable=True, index=True)
    vendor = db.Column(db.String(64), nullable=True, index=True)
    diagnosis_code = db.Column(db.String(64), nullable=True, index=True)
    outcome = db.Column(db.String(32), nullable=True)  # success|warning|error
    doc_slug = db.Column(db.String(96), nullable=True, index=True)
    helpful = db.Column(db.Boolean, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)

    def to_dict(self):
        return {
            'id': self.id,
            'event_type': self.event_type,
            'step_name': self.step_name or '',
            'device_type': self.device_type or '',
            'vendor': self.vendor or '',
            'diagnosis_code': self.diagnosis_code or '',
            'outcome': self.outcome or '',
            'doc_slug': self.doc_slug or '',
            'helpful': self.helpful,
            'created_at': format_iso_ist(self.created_at),
        }


class PasswordResetToken(db.Model):
    """Persistent SHA-256 hashed password reset tokens shared across workers/restarts."""
    __tablename__ = 'password_reset_tokens'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    token_hash = db.Column(db.String(64), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id', ondelete='CASCADE'), nullable=False, index=True)
    expires_at = db.Column(db.DateTime, nullable=False, index=True)
    used_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)




