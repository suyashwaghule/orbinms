from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from . import db
from app.utils_time import format_iso_ist

IST = ZoneInfo('Asia/Kolkata')

class BaseModel(db.Model):
    __abstract__ = True

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        for k, v in kwargs.items():
            setattr(self, k, v)

class Inquiry(BaseModel):
    __tablename__ = 'inquiry'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    inquiry_number = db.Column(db.String(20), unique=True, nullable=False)
    customer_name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(20), nullable=False)
    email = db.Column(db.String(120))
    service_type = db.Column(db.String(20), nullable=False, default='home') # home, business
    plan_details = db.Column(db.String(150), nullable=True) # specific plan / speed / tier interest
    address = db.Column(db.Text, nullable=False)
    city = db.Column(db.String(50))
    pincode = db.Column(db.String(10))
    notes = db.Column(db.Text)
    status = db.Column(db.String(30), default='pending') # pending, forwarded, feasibility, feasible, quoted, converted, closed, cancelled
    is_urgent = db.Column(db.Boolean, default=False)
    lead_id = db.Column(db.Integer, db.ForeignKey('lead.id'), nullable=True)
    lead_number = db.Column(db.String(30), nullable=True)
    callback_time = db.Column(db.DateTime, nullable=True)
    callback_status = db.Column(db.String(20), default=None, nullable=True) # scheduled, completed, cancelled
    callback_notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    created_by_id = db.Column(db.Integer, db.ForeignKey('user.id'))

    creator = db.relationship('User', foreign_keys=[created_by_id], lazy='joined')

    def to_dict(self):
        cb_fmt = None
        if self.callback_time:
            cb_utc = self.callback_time.replace(tzinfo=timezone.utc) if self.callback_time.tzinfo is None else self.callback_time
            cb_ist = cb_utc.astimezone(IST)
            cb_fmt = cb_ist.strftime('%d %b %Y, %I:%M %p')

        creator_name = None
        if self.creator:
            creator_name = self.creator.name or self.creator.email

        created_ist_fmt = None
        created_date_fmt = None
        created_time_fmt = None
        if self.created_at:
            c_utc = self.created_at.replace(tzinfo=timezone.utc) if self.created_at.tzinfo is None else self.created_at
            c_ist = c_utc.astimezone(IST)
            created_ist_fmt = c_ist.strftime('%d %b %Y, %I:%M %p')
            created_date_fmt = c_ist.strftime('%d %b %Y')
            created_time_fmt = c_ist.strftime('%I:%M %p')

        updated_ist_fmt = None
        if self.updated_at:
            u_utc = self.updated_at.replace(tzinfo=timezone.utc) if self.updated_at.tzinfo is None else self.updated_at
            updated_ist_fmt = u_utc.astimezone(IST).strftime('%d %b %Y, %I:%M %p')

        return {
            'id': self.id,
            'inquiry_number': self.inquiry_number,
            'customer_name': self.customer_name,
            'phone': self.phone,
            'email': self.email,
            'service_type': self.service_type,
            'plan_details': self.plan_details,
            'address': self.address,
            'city': self.city,
            'pincode': self.pincode,
            'notes': self.notes,
            'status': self.status,
            'is_urgent': self.is_urgent,
            'lead_id': self.lead_id,
            'lead_number': self.lead_number,
            'callback_time': format_iso_ist(self.callback_time) if self.callback_time else None,
            'callback_formatted': cb_fmt,
            'callback_status': self.callback_status,
            'callback_notes': self.callback_notes,
            'has_scheduled_callback': bool(self.callback_time and self.callback_status == 'scheduled'),
            'created_at': format_iso_ist(self.created_at),
            'updated_at': format_iso_ist(self.updated_at),
            'created_formatted': created_ist_fmt,
            'created_date_formatted': created_date_fmt,
            'created_time_formatted': created_time_fmt,
            'updated_formatted': updated_ist_fmt,
            'created_by_id': self.created_by_id,
            'created_by_name': creator_name or 'Call Center Agent'
        }

class InquiryCallback(BaseModel):
    """
    Dedicated model for customer inquiry scheduled callbacks and follow-up windows.
    Captures customer busy status, requested callback date/time, and outcome logs.
    """
    __tablename__ = 'inquiry_callbacks'
    __table_args__ = (
        db.Index('idx_inq_cb_sched', 'scheduled_time', 'status'),
        db.Index('idx_inq_cb_inq', 'inquiry_id', 'status'),
        db.Index('idx_inq_cb_lead', 'lead_id', 'status'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    inquiry_id = db.Column(db.Integer, db.ForeignKey('inquiry.id'), nullable=True, index=True)
    inquiry_number = db.Column(db.String(20), index=True)
    lead_id = db.Column(db.Integer, db.ForeignKey('lead.id'), nullable=True, index=True)
    lead_number = db.Column(db.String(30), index=True, nullable=True)
    module = db.Column(db.String(20), default='callcenter', index=True) # callcenter, sales
    customer_name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(20), nullable=False)
    scheduled_time = db.Column(db.DateTime, nullable=False, index=True)
    reason = db.Column(db.String(100), default='Customer Busy') # Customer Busy, In Meeting, Driving, Call Later, Specific Request, Comparing Plans
    notes = db.Column(db.Text)
    status = db.Column(db.String(20), default='scheduled', index=True) # scheduled, completed, rescheduled, cancelled
    priority = db.Column(db.String(20), default='normal') # normal, urgent
    agent_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    agent_name = db.Column(db.String(100), default='Call Center Agent')
    completed_at = db.Column(db.DateTime, nullable=True)
    outcome_notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    inquiry = db.relationship('Inquiry', backref=db.backref('callbacks', lazy=True, order_by='InquiryCallback.scheduled_time.desc()'))
    lead = db.relationship('Lead', backref=db.backref('callbacks', lazy=True, order_by='InquiryCallback.scheduled_time.desc()'))

    def to_dict(self):
        now = datetime.utcnow()
        time_status = 'UPCOMING'
        diff_mins = None
        is_due = False
        is_overdue = False

        if self.scheduled_time:
            diff_seconds = (self.scheduled_time - now).total_seconds()
            diff_mins = int(diff_seconds // 60)
            if self.status == 'completed':
                time_status = 'COMPLETED'
            elif diff_seconds < -900: # over 15 mins late
                time_status = 'OVERDUE'
                is_due = True
                is_overdue = True
            elif diff_seconds <= 900: # within next 15 mins or up to 15 mins late
                time_status = 'DUE_NOW'
                is_due = True
            else:
                time_status = 'UPCOMING'

        sched_utc = self.scheduled_time.replace(tzinfo=timezone.utc) if self.scheduled_time and self.scheduled_time.tzinfo is None else self.scheduled_time
        sched_ist = sched_utc.astimezone(IST) if sched_utc else None
        sched_formatted = sched_ist.strftime('%d %b %Y, %I:%M %p') if sched_ist else '-'
        sched_time_only = sched_ist.strftime('%I:%M %p') if sched_ist else '-'
        sched_date_only = sched_ist.strftime('%d %b %Y') if sched_ist else '-'

        completed_formatted = None
        if self.completed_at:
            comp_utc = self.completed_at.replace(tzinfo=timezone.utc) if self.completed_at.tzinfo is None else self.completed_at
            completed_formatted = comp_utc.astimezone(IST).strftime('%d %b %Y, %I:%M %p')

        lead_num = self.lead_number or (self.lead.lead_number if self.lead else '')
        lead_plan = self.lead.plan_interest if self.lead else ''
        lead_service_type = self.lead.service_type if self.lead else ''

        return {
            'id': self.id,
            'module': self.module or ('sales' if self.lead_id else 'callcenter'),
            'inquiry_id': self.inquiry_id,
            'inquiry_number': self.inquiry_number or (self.inquiry.inquiry_number if self.inquiry else ''),
            'lead_id': self.lead_id,
            'lead_number': lead_num,
            'lead_plan': lead_plan,
            'lead_service_type': lead_service_type,
            'customer_name': self.customer_name,
            'phone': self.phone,
            'scheduled_time': self.scheduled_time.isoformat() if self.scheduled_time else None,
            'scheduled_formatted': sched_formatted,
            'scheduled_time_only': sched_time_only,
            'scheduled_date_only': sched_date_only,
            'reason': self.reason or 'Customer Busy',
            'notes': self.notes or '',
            'status': self.status,
            'priority': self.priority or 'normal',
            'agent_id': self.agent_id,
            'agent_name': self.agent_name,
            'completed_at': self.completed_at.isoformat() if self.completed_at else None,
            'completed_formatted': completed_formatted,
            'outcome_notes': self.outcome_notes or '',
            'time_status': time_status,
            'diff_minutes': diff_mins,
            'is_due': is_due,
            'is_overdue': is_overdue,
            'created_at': format_iso_ist(self.created_at),
            'updated_at': format_iso_ist(self.updated_at)
        }
