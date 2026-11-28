from datetime import datetime
from . import db
from app.utils_time import format_iso_ist, now_ist, today_ist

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

class StaffRosterEntry(BaseModel):
    """
    Staff and Engineer Weekly Roster Schedule Model.
    Tracks attendance, office presence, field duty, WFH, leaves, and shifts
    across all employees and field engineers for each day of the week.
    """
    __tablename__ = 'staff_roster_entries'
    __table_args__ = (
        db.Index('idx_roster_date_staff', 'roster_date', 'staff_type', 'staff_id'),
        db.Index('idx_roster_week_start', 'week_start_date'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    roster_date = db.Column(db.Date, nullable=False, index=True) # Specific calendar date (YYYY-MM-DD)
    week_start_date = db.Column(db.Date, nullable=False, index=True) # Monday of corresponding week (YYYY-MM-DD)
    staff_type = db.Column(db.String(20), nullable=False, default='EMPLOYEE') # 'EMPLOYEE', 'ENGINEER', 'CUSTOM'
    staff_id = db.Column(db.Integer, nullable=True) # User.id or Engineer.id
    staff_name = db.Column(db.String(120), nullable=False, index=True)
    phone = db.Column(db.String(30), nullable=True)
    department = db.Column(db.String(80), nullable=True)
    designation = db.Column(db.String(80), nullable=True)

    # Attendance / Availability status:
    # 'OFFICE'     -> In Office (Coming to Office)
    # 'FIELD'      -> Field Duty (On-Site Operations, Dispatches, Splicing)
    # 'WFH'        -> Work From Home
    # 'WEEKLY_OFF' -> Scheduled Weekly Off
    # 'LEAVE'      -> Approved Leave / Absent
    # 'HOLIDAY'    -> Public / Company Holiday
    status = db.Column(db.String(30), nullable=False, default='OFFICE')

    # Shift timing details
    shift = db.Column(db.String(60), nullable=True, default='General (10 AM - 7 PM)')
    
    # Custom remarks / duty location / availability notes
    notes = db.Column(db.String(255), nullable=True)

    # Auditing
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    updated_by_id = db.Column(db.Integer, nullable=True)
    updated_by_name = db.Column(db.String(100), nullable=True)

    def to_dict(self):
        return {
            'id': self.id,
            'roster_date': self.roster_date.strftime('%Y-%m-%d') if self.roster_date else None,
            'week_start_date': self.week_start_date.strftime('%Y-%m-%d') if self.week_start_date else None,
            'staff_type': self.staff_type,
            'staff_id': self.staff_id,
            'staff_name': self.staff_name,
            'phone': self.phone or '',
            'department': self.department or 'Operations',
            'designation': self.designation or '',
            'status': self.status or 'OFFICE',
            'shift': self.shift or 'General (10 AM - 7 PM)',
            'notes': self.notes or '',
            'created_at': format_iso_ist(self.created_at) if self.created_at else None,
            'updated_at': format_iso_ist(self.updated_at) if self.updated_at else None,
            'updated_by_id': self.updated_by_id,
            'updated_by_name': self.updated_by_name or 'Call Center'
        }
