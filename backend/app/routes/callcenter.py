from flask import Blueprint, request, jsonify, abort, current_app, send_file
from io import BytesIO
from app.routes.auth_utils import permission_required, get_current_authenticated_user, get_user_effective_permissions
from flask_jwt_extended import jwt_required, get_jwt_identity
from datetime import datetime, timedelta, date, timezone
from sqlalchemy import or_, and_, func
from ..models import db, User, NotificationRule, NotificationLog, SystemSetting
from ..models_inquiry import Inquiry
from ..models_inventory import Engineer, AuditLog
from ..models_roster import StaffRosterEntry
from ..utils_time import now_ist, format_iso_ist, today_ist
import uuid
import re
import logging

logger = logging.getLogger(__name__)

bp = Blueprint('callcenter', __name__)

def _is_callcenter_supervisor(user):
    """
    Determine whether user possesses supervisory oversight to view/manage inquiries across all agents.
    Standard call center agents / telecallers are strictly restricted to inquiries created by their own user ID.
    """
    if not user:
        return False
    role = (user.role or '').strip().lower()
    if role in ('admin', 'system admin', 'administrator', 'super_admin', 'management', 'supervisor', 'callcenter_manager', 'manager'):
        return True
    try:
        eff_perms = get_user_effective_permissions(user)
        if {'*', 'all', 'callcenter:manage', 'callcenter:all', 'callcenter:admin'} & eff_perms:
            return True
    except Exception:
        pass
    return False

def _can_access_inquiry(user, inquiry):
    """
    Check if user is authorized to view/edit/delete the given inquiry.
    Supervisors can access any inquiry; standard agents can only access their own.
    """
    if not user or not inquiry:
        return False
    if _is_callcenter_supervisor(user):
        return True
    return inquiry.created_by_id == user.id

def _can_access_callback(user, cb):
    """
    Check if user is authorized to view/edit/reschedule/cancel the given callback.
    Supervisors can access any callback; standard agents can only access callbacks assigned to them
    or associated with an inquiry they created.
    """
    if not user or not cb:
        return False
    if _is_callcenter_supervisor(user):
        return True
    if cb.agent_id == user.id:
        return True
    if cb.inquiry and cb.inquiry.created_by_id == user.id:
        return True
    return False

def _sync_to_lead(inquiry):
    try:
        from ..models import Lead
        from ..utils_time import now_ist
        # Check if lead already exists for this inquiry or phone
        existing = None
        if inquiry.lead_id:
            existing = Lead.query.get(inquiry.lead_id)
        elif inquiry.lead_number:
            existing = Lead.query.filter_by(lead_number=inquiry.lead_number).first()
        elif inquiry.phone:
            existing = Lead.query.filter_by(phone=inquiry.phone).first()

        if existing:
            existing.name = inquiry.customer_name or existing.name
            existing.phone = inquiry.phone or existing.phone
            existing.email = inquiry.email or existing.email
            existing.address = inquiry.address or existing.address
            existing.city = inquiry.city or existing.city
            existing.pincode = inquiry.pincode or existing.pincode
            existing.service_type = inquiry.service_type or existing.service_type
            existing.plan_interest = inquiry.plan_details or inquiry.service_type or existing.plan_interest
            existing.is_urgent = bool(inquiry.is_urgent)
            existing.inquiry_id = inquiry.id
            existing.inquiry_number = inquiry.inquiry_number
            inquiry.lead_id = existing.id
            inquiry.lead_number = existing.lead_number
        else:
            from app.routes.sales import generate_lead_number
            lead = Lead(
                lead_number=generate_lead_number('L'),
                name=inquiry.customer_name,
                phone=inquiry.phone,
                email=inquiry.email,
                address=inquiry.address,
                city=inquiry.city,
                pincode=inquiry.pincode,
                service_type=inquiry.service_type or 'home',
                plan_interest=inquiry.plan_details or inquiry.service_type,
                is_urgent=bool(inquiry.is_urgent),
                inquiry_id=inquiry.id,
                inquiry_number=inquiry.inquiry_number,
                status='new',
                source='callcenter'
            )
            db.session.add(lead)
            db.session.flush()
            inquiry.lead_id = lead.id
            inquiry.lead_number = lead.lead_number
            try:
                from app.routes.sales import dispatch_sales_lead_ingest_notification
                dispatch_sales_lead_ingest_notification(lead, source='Call Center')
            except Exception as d_err:
                logger.warning(f"Failed to dispatch sales lead notification from callcenter: {d_err}")
    except Exception as e:
        logger.error(f"[Callcenter Error] Error bridging lead: {e}", exc_info=True)

@bp.route('/inquiries', methods=['GET'])
@jwt_required()
def get_inquiries():
    user = get_current_authenticated_user()
    is_supervisor = _is_callcenter_supervisor(user)

    # Filter params
    status = request.args.get('status')
    service_type = request.args.get('service_type') or request.args.get('service')
    date_range = request.args.get('date_range')
    search = request.args.get('search')
    scope = request.args.get('scope', '').strip().lower()
    agent_id = request.args.get('agent_id', type=int)
    
    # Pagination params
    page = request.args.get('page', default=1, type=int)
    limit = request.args.get('limit', default=50, type=int)
    if page < 1: page = 1
    if limit < 1: limit = 50
    if limit > 100: limit = 100
    
    query = Inquiry.query

    # Strict role-based agent isolation (Option A)
    if not is_supervisor:
        current_uid = user.id if user else -1
        query = query.filter(Inquiry.created_by_id == current_uid)
    else:
        if scope == 'mine' and user:
            query = query.filter(Inquiry.created_by_id == user.id)
        elif agent_id:
            query = query.filter(Inquiry.created_by_id == agent_id)
    
    if status:
        query = query.filter_by(status=status)
    if service_type:
        query = query.filter(Inquiry.service_type.ilike(f'%{service_type}%'))
    if date_range == 'today':
        now = datetime.utcnow()
        today_start = datetime(now.year, now.month, now.day)
        query = query.filter(Inquiry.created_at >= today_start)
    elif date_range == 'week':
        week_start = datetime.utcnow() - timedelta(days=7)
        query = query.filter(Inquiry.created_at >= week_start)
    elif date_range == 'month':
        month_start = datetime.utcnow() - timedelta(days=30)
        query = query.filter(Inquiry.created_at >= month_start)
        
    if search:
        search_term = f"%{search}%"
        query = query.filter(
            Inquiry.customer_name.ilike(search_term) | 
            Inquiry.phone.ilike(search_term) |
            Inquiry.inquiry_number.ilike(search_term) |
            Inquiry.city.ilike(search_term)
        )
        
    query = query.order_by(Inquiry.created_at.desc())
    total_count = query.count()
    
    if request.args.get('format') == 'paginated':
        inquiries = query.offset((page - 1) * limit).limit(limit).all()
        return jsonify({
            'items': [i.to_dict() for i in inquiries],
            'total': total_count,
            'page': page,
            'limit': limit,
            'pages': (total_count + limit - 1) // limit if limit else 1,
            'is_supervisor': is_supervisor
        })
    elif request.args.get('all') == 'true':
        inquiries = query.limit(500).all()
    else:
        inquiries = query.offset((page - 1) * limit).limit(limit).all()
        
    response = jsonify([i.to_dict() for i in inquiries])
    response.headers['X-Total-Count'] = str(total_count)
    response.headers['X-Page'] = str(page)
    response.headers['X-Limit'] = str(limit)
    response.headers['X-Is-Supervisor'] = 'true' if is_supervisor else 'false'
    return response

@bp.route('/inquiries', methods=['POST'])
@jwt_required()
@permission_required('callcenter:write')
def create_inquiry():
    data = request.get_json() or {}
    user = get_current_authenticated_user()
    user_id = user.id if user else get_jwt_identity()
    if user_id and str(user_id).isdigit():
        user_id = int(user_id)
    
    # Defensive validation of mandatory fields (accepting both camelCase and snake_case)
    customer_name = str(data.get('customerName') or data.get('customer_name') or data.get('name') or '').strip()
    service_type = str(data.get('serviceType') or data.get('service_type') or 'home').strip()
    phone = str(data.get('phone', '')).strip()
    address = str(data.get('address', '')).strip()

    if not customer_name or not phone or not address:
        missing_fields = [f for f, v in [('customerName', customer_name), ('phone', phone), ('address', address)] if not v]
        return jsonify({
            'success': False,
            'error': 'Validation failed: customerName, phone, and address are required.',
            'missing_fields': missing_fields
        }), 400
        
    # Generate ID
    inquiry_num = f"INQ-{uuid.uuid4().hex[:6].upper()}"
    
    new_inquiry = Inquiry(
        inquiry_number=inquiry_num,
        customer_name=customer_name,
        phone=phone,
        email=str(data.get('email', '')).strip() if data.get('email') else None,
        service_type=service_type,
        plan_details=str(data.get('planDetails') or data.get('plan_details') or '').strip() or None,
        address=address,
        city=str(data.get('city', '')).strip() if data.get('city') else '',
        pincode=str(data.get('pincode', '')).strip() if data.get('pincode') else '',
        notes=str(data.get('notes', '')).strip() if data.get('notes') else None,
        status='draft' if data.get('action') == 'draft' else ('forwarded' if data.get('action') == 'forward' else 'pending'),
        is_urgent=bool(data.get('urgent', False) or data.get('is_urgent', False)),
        created_by_id=user_id
    )
    
    db.session.add(new_inquiry)
    db.session.flush()

    if data.get('action') == 'forward':
        _sync_to_lead(new_inquiry)
        
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Callcenter Error] Failed to create inquiry: {e}", exc_info=True)
        return jsonify({'error': 'Failed to create inquiry'}), 500
    
    return jsonify({'success': True, 'message': 'Inquiry created', 'inquiry': new_inquiry.to_dict()}), 201

@bp.route('/inquiries/num/<string:num>', methods=['GET'])
@jwt_required()
def get_inquiry_by_num(num):
    inquiry = Inquiry.query.filter_by(inquiry_number=num).first()
    if not inquiry and num.isdigit():
        inquiry = Inquiry.query.get(int(num))
    if not inquiry:
        abort(404, description=f"Inquiry {num} not found")
    user = get_current_authenticated_user()
    if not _can_access_inquiry(user, inquiry):
        return jsonify({'success': False, 'error': 'Access denied: You can only view your own inquiries.'}), 403
    return jsonify(inquiry.to_dict())

@bp.route('/inquiries/num/<string:num>/status', methods=['PUT', 'POST'])
@jwt_required()
@permission_required('callcenter:write')
def update_status_by_num(num):
    data = request.get_json() or {}
    inquiry = Inquiry.query.filter_by(inquiry_number=num).first()
    if not inquiry and num.isdigit():
        inquiry = Inquiry.query.get(int(num))
    if not inquiry:
        abort(404, description=f"Inquiry {num} not found")
    user = get_current_authenticated_user()
    if not _can_access_inquiry(user, inquiry):
        return jsonify({'success': False, 'error': 'Access denied: You can only update your own inquiries.'}), 403
    
    if 'status' in data:
        inquiry.status = data['status']
        if inquiry.status == 'forwarded':
            _sync_to_lead(inquiry)
        elif inquiry.status in ['pending', 'draft'] and inquiry.lead_id:
            from ..models import Lead
            lead = db.session.get(Lead, inquiry.lead_id) if hasattr(db.session, 'get') else Lead.query.get(inquiry.lead_id)
            if lead and lead.status == 'new':
                db.session.delete(lead)
            inquiry.lead_id = None
            inquiry.lead_number = None
        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            logger.error(f"[Callcenter Error] Failed to update inquiry status: {e}", exc_info=True)
            return jsonify({'error': 'Failed to update inquiry status'}), 500
        
    return jsonify({'success': True, 'message': 'Status updated'})

@bp.route('/inquiries/num/<string:inquiry_num>/status', methods=['PUT', 'POST'])
@jwt_required()
@permission_required('callcenter:write')
def update_inquiry_status_by_number(inquiry_num):
    return update_status_by_num(inquiry_num)


@bp.route('/inquiries/<int:id>', methods=['GET'])
@jwt_required()
def get_inquiry(id):
    inquiry = Inquiry.query.get_or_404(id)
    user = get_current_authenticated_user()
    if not _can_access_inquiry(user, inquiry):
        return jsonify({'success': False, 'error': 'Access denied: You can only view your own inquiries.'}), 403
    return jsonify(inquiry.to_dict())

@bp.route('/inquiries/<int:id>/status', methods=['PUT', 'POST'])
@jwt_required()
@permission_required('callcenter:write')
def update_status(id):
    data = request.get_json() or {}
    inquiry = Inquiry.query.get_or_404(id)
    user = get_current_authenticated_user()
    if not _can_access_inquiry(user, inquiry):
        return jsonify({'success': False, 'error': 'Access denied: You can only update your own inquiries.'}), 403
    
    if 'status' in data:
        inquiry.status = data['status']
        if inquiry.status == 'forwarded':
            _sync_to_lead(inquiry)
        elif inquiry.status in ['pending', 'draft'] and inquiry.lead_id:
            from ..models import Lead
            lead = db.session.get(Lead, inquiry.lead_id) if hasattr(db.session, 'get') else Lead.query.get(inquiry.lead_id)
            if lead and lead.status == 'new':
                db.session.delete(lead)
            inquiry.lead_id = None
            inquiry.lead_number = None
        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            logger.error(f"[Callcenter Error] Failed to update inquiry status: {e}", exc_info=True)
            return jsonify({'error': 'Failed to update inquiry status'}), 500
        
    return jsonify({'success': True, 'message': 'Status updated'})

@bp.route('/inquiries/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('callcenter:write')
def update_inquiry(id):
    inquiry = Inquiry.query.get_or_404(id)
    user = get_current_authenticated_user()
    if not _can_access_inquiry(user, inquiry):
        return jsonify({'success': False, 'error': 'Access denied: You can only update your own inquiries.'}), 403
    data = request.get_json() or {}
    
    # Update fields allowed
    if 'customerName' in data: inquiry.customer_name = data['customerName']
    if 'phone' in data: inquiry.phone = data['phone']
    if 'email' in data: inquiry.email = data['email']
    if 'serviceType' in data: inquiry.service_type = data['serviceType']
    if 'address' in data: inquiry.address = data['address']
    if 'city' in data: inquiry.city = data['city']
    if 'pincode' in data: inquiry.pincode = data['pincode']
    if 'notes' in data: inquiry.notes = data['notes']
    if 'planDetails' in data: inquiry.plan_details = data['planDetails']
    elif 'plan_details' in data: inquiry.plan_details = data['plan_details']
    if 'urgent' in data: inquiry.is_urgent = bool(data['urgent'])
    elif 'is_urgent' in data: inquiry.is_urgent = bool(data['is_urgent'])

    # Sync to linked lead if present
    if inquiry.lead_id or inquiry.lead_number:
        try:
            from ..models import Lead
            lead = Lead.query.get(inquiry.lead_id) if inquiry.lead_id else Lead.query.filter_by(lead_number=inquiry.lead_number).first()
            if lead:
                if 'customerName' in data: lead.name = inquiry.customer_name
                if 'phone' in data: lead.phone = inquiry.phone
                if 'email' in data: lead.email = inquiry.email
                if 'address' in data: lead.address = inquiry.address
                if 'city' in data: lead.city = inquiry.city
                if 'pincode' in data: lead.pincode = inquiry.pincode
                if 'serviceType' in data: lead.service_type = inquiry.service_type
                if inquiry.plan_details: lead.plan_interest = inquiry.plan_details
                lead.is_urgent = inquiry.is_urgent
        except Exception as sync_err:
            logger.warning(f"[Callcenter Warning] Failed syncing updated inquiry to lead: {sync_err}")
    
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Callcenter Error] Failed to update inquiry: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update inquiry'}), 500
    return jsonify({'success': True, 'message': 'Inquiry updated'})

@bp.route('/inquiries/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('callcenter:write')
def delete_inquiry(id):
    inquiry = Inquiry.query.get_or_404(id)
    user = get_current_authenticated_user()
    if not _can_access_inquiry(user, inquiry):
        return jsonify({'success': False, 'error': 'Access denied: You can only delete your own inquiries.'}), 403
    if inquiry.lead_id:
        from ..models import Lead
        lead = db.session.get(Lead, inquiry.lead_id) if hasattr(db.session, 'get') else Lead.query.get(inquiry.lead_id)
        if lead and lead.status == 'new':
            db.session.delete(lead)
        elif lead:
            lead.inquiry_id = None
            lead.inquiry_number = None
    db.session.delete(inquiry)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Callcenter Error] Failed to delete inquiry: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete inquiry'}), 500
    return jsonify({'success': True, 'message': 'Inquiry deleted'})

@bp.route('/stats', methods=['GET'])
@jwt_required()
def get_stats():
    from ..models_inquiry import InquiryCallback
    user = get_current_authenticated_user()
    is_supervisor = _is_callcenter_supervisor(user)
    scope = request.args.get('scope', '').strip().lower()

    inq_base = Inquiry.query
    cb_base = InquiryCallback.query

    if not is_supervisor or scope == 'mine':
        user_id = user.id if user else -1
        inq_base = inq_base.filter(Inquiry.created_by_id == user_id)
        cb_base = cb_base.filter(
            or_(
                InquiryCallback.agent_id == user_id,
                InquiryCallback.inquiry.has(Inquiry.created_by_id == user_id)
            )
        )

    now = datetime.utcnow()
    today_start = datetime(now.year, now.month, now.day)
    today = inq_base.filter(Inquiry.created_at >= today_start).count()
    pending = inq_base.filter_by(status='pending').count()
    forwarded = inq_base.filter_by(status='forwarded').count()
    closed = inq_base.filter_by(status='closed').count()
    
    days = request.args.get('days', default=7, type=int)
    if days not in [7, 30]:
        days = 7
        
    labels = []
    data = []
    for i in range(days - 1, -1, -1):
        day_date = (now - timedelta(days=i)).date()
        d_start = datetime.combine(day_date, datetime.min.time())
        d_end = datetime.combine(day_date, datetime.max.time())
        count = inq_base.filter(Inquiry.created_at >= d_start, Inquiry.created_at <= d_end).count()
        labels.append(day_date.strftime('%b %d') if days == 30 else day_date.strftime('%a'))
        data.append(count)
        
    now_utc = datetime.utcnow()
    callbacks_pending = cb_base.filter_by(status='scheduled').count()
    callbacks_due = cb_base.filter(
        InquiryCallback.status == 'scheduled',
        InquiryCallback.scheduled_time <= now_utc + timedelta(minutes=15)
    ).count()

    return jsonify({
        'today': today,
        'pending': pending,
        'forwarded': forwarded,
        'closed': closed,
        'callbacks_pending': callbacks_pending,
        'callbacks_due_now': callbacks_due,
        'is_supervisor': is_supervisor,
        'chart_data': {
            'labels': labels,
            'data': data
        }
    })


# ===========================================================================
# Inquiry Scheduled Callbacks & Follow-up Window APIs
# ===========================================================================

def _parse_scheduled_time(raw_val):
    """Parse incoming datetime string, interpreting naive input as IST and converting to UTC for DB storage."""
    from zoneinfo import ZoneInfo
    IST = ZoneInfo('Asia/Kolkata')
    if not raw_val:
        return None
    s = str(raw_val).strip()
    s = s.replace(' ', 'T')
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt_ist = dt.replace(tzinfo=IST)
            return dt_ist.astimezone(timezone.utc).replace(tzinfo=None)
        else:
            return dt.astimezone(timezone.utc).replace(tzinfo=None)
    except Exception as e:
        current_app.logger.error(f"Error parsing scheduled time '{raw_val}': {e}")
        return None


@bp.route('/callbacks', methods=['GET'])
@jwt_required()
def get_callbacks():
    """
    Retrieve scheduled callbacks with filtering (today, due, upcoming, overdue, all)
    and operational summary counts for Call Center dashboard widgets and alerts.
    """
    from ..models_inquiry import InquiryCallback
    from zoneinfo import ZoneInfo
    user = get_current_authenticated_user()
    is_supervisor = _is_callcenter_supervisor(user)
    scope = request.args.get('scope', '').strip().lower()
    agent_id = request.args.get('agent_id', type=int)

    status_filter = request.args.get('status') # 'scheduled', 'completed', 'all'
    time_filter = request.args.get('filter') # 'due', 'today', 'upcoming', 'overdue', 'all'
    priority_filter = request.args.get('priority') # 'urgent', 'normal', 'all'
    inquiry_id = request.args.get('inquiry_id', type=int)
    search = request.args.get('search')
    
    now_utc = datetime.utcnow()
    today_ist_date = today_ist()
    ist_start = datetime.combine(today_ist_date, datetime.min.time(), tzinfo=ZoneInfo('Asia/Kolkata'))
    ist_end = datetime.combine(today_ist_date, datetime.max.time(), tzinfo=ZoneInfo('Asia/Kolkata'))
    utc_today_start = ist_start.astimezone(timezone.utc).replace(tzinfo=None)
    utc_today_end = ist_end.astimezone(timezone.utc).replace(tzinfo=None)

    base_query = InquiryCallback.query
    if not is_supervisor or scope == 'mine':
        user_id = user.id if user else -1
        base_query = base_query.filter(
            or_(
                InquiryCallback.agent_id == user_id,
                InquiryCallback.inquiry.has(Inquiry.created_by_id == user_id)
            )
        )
    elif agent_id:
        base_query = base_query.filter(
            or_(
                InquiryCallback.agent_id == agent_id,
                InquiryCallback.inquiry.has(Inquiry.created_by_id == agent_id)
            )
        )

    query = base_query

    if inquiry_id:
        query = query.filter_by(inquiry_id=inquiry_id)

    if priority_filter and priority_filter != 'all':
        query = query.filter(InquiryCallback.priority == priority_filter)

    if status_filter and status_filter != 'all':
        query = query.filter(InquiryCallback.status == status_filter)
    elif not status_filter:
        if time_filter != 'completed':
            query = query.filter(InquiryCallback.status == 'scheduled')

    if time_filter == 'due':
        query = query.filter(
            InquiryCallback.status == 'scheduled',
            InquiryCallback.scheduled_time <= now_utc + timedelta(minutes=15)
        )
    elif time_filter == 'overdue':
        query = query.filter(
            InquiryCallback.status == 'scheduled',
            InquiryCallback.scheduled_time < now_utc - timedelta(minutes=15)
        )
    elif time_filter in ('today', 'due_today'):
        query = query.filter(
            InquiryCallback.status == 'scheduled',
            InquiryCallback.scheduled_time <= utc_today_end
        )
    elif time_filter == 'upcoming':
        query = query.filter(
            InquiryCallback.status == 'scheduled',
            InquiryCallback.scheduled_time > now_utc + timedelta(minutes=15)
        )
    elif time_filter == 'completed':
        query = query.filter(InquiryCallback.status == 'completed')

    if search:
        s_term = f"%{search}%"
        query = query.filter(
            InquiryCallback.customer_name.ilike(s_term) |
            InquiryCallback.phone.ilike(s_term) |
            InquiryCallback.inquiry_number.ilike(s_term) |
            InquiryCallback.notes.ilike(s_term)
        )

    callbacks = query.order_by(InquiryCallback.scheduled_time.asc()).limit(200).all()

    total_sched = base_query.filter(InquiryCallback.status == 'scheduled').count()
    due_count = base_query.filter(
        InquiryCallback.status == 'scheduled',
        InquiryCallback.scheduled_time <= now_utc + timedelta(minutes=15),
        InquiryCallback.scheduled_time >= now_utc - timedelta(minutes=15)
    ).count()
    overdue_count = base_query.filter(
        InquiryCallback.status == 'scheduled',
        InquiryCallback.scheduled_time < now_utc - timedelta(minutes=15)
    ).count()
    today_count = base_query.filter(
        InquiryCallback.status == 'scheduled',
        InquiryCallback.scheduled_time >= utc_today_start,
        InquiryCallback.scheduled_time <= utc_today_end
    ).count()
    completed_today = base_query.filter(
        InquiryCallback.status == 'completed',
        InquiryCallback.completed_at >= utc_today_start
    ).count()

    cb_dicts = [cb.to_dict() for cb in callbacks]

    return jsonify({
        'success': True,
        'callbacks': cb_dicts,
        'is_supervisor': is_supervisor,
        'summary': {
            'total_scheduled': total_sched,
            'due_now_count': due_count + overdue_count,
            'due_window_count': due_count,
            'overdue_count': overdue_count,
            'today_count': today_count,
            'completed_today_count': completed_today
        }
    }), 200


@bp.route('/callbacks', methods=['POST'])
@jwt_required()
@permission_required('callcenter:write')
def create_callback():
    """
    Schedule a customer callback when the customer is busy or requests a specific follow-up window.
    """
    from ..models_inquiry import InquiryCallback, Inquiry
    data = request.get_json() or {}
    user_id = get_jwt_identity()
    user = User.query.get(user_id) if user_id and str(user_id).isdigit() else None
    agent_name = user.name if user else 'Call Center Agent'

    raw_time = data.get('scheduled_time') or data.get('scheduledTime')
    if not raw_time:
        return jsonify({'success': False, 'error': 'Scheduled callback time is required'}), 400

    scheduled_dt = _parse_scheduled_time(raw_time)
    if not scheduled_dt:
        return jsonify({'success': False, 'error': 'Invalid scheduled date/time format'}), 400

    user = get_current_authenticated_user()
    inquiry_id = data.get('inquiry_id') or data.get('inquiryId')
    inquiry_num = data.get('inquiry_number') or data.get('inquiryNumber')
    inq = None
    if inquiry_id:
        inq = Inquiry.query.get(inquiry_id)
    elif inquiry_num:
        inq = Inquiry.query.filter_by(inquiry_number=inquiry_num).first()

    if inq and not _can_access_inquiry(user, inq):
        return jsonify({'success': False, 'error': 'Access denied: Cannot schedule callback for another agent\'s inquiry.'}), 403

    customer_name = data.get('customer_name') or data.get('customerName') or (inq.customer_name if inq else '')
    phone = data.get('phone') or (inq.phone if inq else '')

    if not customer_name or not phone:
        return jsonify({'success': False, 'error': 'Customer name and phone number are required'}), 400

    reason = data.get('reason', 'Customer Busy')
    notes = data.get('notes', '')
    priority = data.get('priority', 'normal')

    new_cb = InquiryCallback(
        inquiry_id=inq.id if inq else None,
        inquiry_number=inq.inquiry_number if inq else (inquiry_num or ''),
        customer_name=str(customer_name).strip(),
        phone=str(phone).strip(),
        scheduled_time=scheduled_dt,
        reason=str(reason).strip(),
        notes=str(notes).strip() if notes else None,
        priority=priority,
        status='scheduled',
        agent_id=user.id if user else None,
        agent_name=agent_name
    )
    db.session.add(new_cb)

    if inq:
        inq.callback_time = scheduled_dt
        inq.callback_status = 'scheduled'
        inq.callback_notes = str(notes).strip() if notes else f"Callback requested: {reason}"
        if inq.status == 'draft':
            inq.status = 'pending'

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error scheduling callback: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Database error scheduling callback'}), 500

    try:
        from .. import socketio
        if socketio:
            socketio.emit('callback_scheduled', new_cb.to_dict())
    except Exception as e:
        current_app.logger.warning(f"SocketIO emission failed: {e}")

    # Phase 3 Automated Notification Trigger: SALES_CALLBACK_DUE
    try:
        from app.services_notification import dispatch_event_notification
        c_name = (inq.customer_name if inq else None) or "Valued Customer"
        c_phone = (inq.phone if inq else None) or ""
        cb_time_str = scheduled_dt.strftime("%d-%m-%Y %H:%M IST") if scheduled_dt else "Scheduled Time"
        dispatch_event_notification(
            event_key="SALES_CALLBACK_DUE",
            context={
                "lead_name": c_name,
                "contact_name": c_name,
                "phone": c_phone,
                "callback_time_ist": cb_time_str,
                "notes": notes or reason or "Inquiry follow-up",
                "executive_name": agent_name or "Sales Team",
                "timestamp_ist": now_ist().strftime("%d-%m-%Y %H:%M IST")
            },
            reference_id=f"CB-{new_cb.id}",
            async_dispatch=True
        )
    except Exception as n_err:
        current_app.logger.warning(f"Notification dispatch failed for callback {new_cb.id}: {n_err}")

    return jsonify({
        'success': True,
        'message': 'Callback scheduled successfully',
        'callback': new_cb.to_dict()
    }), 201


@bp.route('/callbacks/<int:id>/reschedule', methods=['PUT', 'POST'])
@jwt_required()
@permission_required('callcenter:write')
def reschedule_callback(id):
    """Reschedule an existing callback to a new date and time."""
    from ..models_inquiry import InquiryCallback
    cb = InquiryCallback.query.get_or_404(id)
    user = get_current_authenticated_user()
    if not _can_access_callback(user, cb):
        return jsonify({'success': False, 'error': 'Access denied: You can only reschedule your own callbacks.'}), 403
    data = request.get_json() or {}

    raw_time = data.get('scheduled_time') or data.get('scheduledTime')
    if not raw_time:
        return jsonify({'success': False, 'error': 'New scheduled callback time is required'}), 400

    new_dt = _parse_scheduled_time(raw_time)
    if not new_dt:
        return jsonify({'success': False, 'error': 'Invalid datetime format'}), 400

    cb.scheduled_time = new_dt
    cb.status = 'scheduled'
    if 'reason' in data and data['reason']:
        cb.reason = str(data['reason']).strip()
    if 'notes' in data and data['notes']:
        cb.notes = str(data['notes']).strip()

    if cb.inquiry:
        cb.inquiry.callback_time = new_dt
        cb.inquiry.callback_status = 'scheduled'
        if cb.notes:
            cb.inquiry.callback_notes = cb.notes

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error rescheduling callback: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Database error rescheduling callback'}), 500

    try:
        from .. import socketio
        if socketio:
            socketio.emit('callback_rescheduled', cb.to_dict())
    except Exception:
        pass

    return jsonify({
        'success': True,
        'message': 'Callback rescheduled successfully',
        'callback': cb.to_dict()
    }), 200


@bp.route('/callbacks/<int:id>/complete', methods=['PUT', 'POST'])
@jwt_required()
@permission_required('callcenter:write')
def complete_callback(id):
    """Mark a scheduled callback as completed with outcome notes and optional inquiry status update."""
    from ..models_inquiry import InquiryCallback
    cb = InquiryCallback.query.get_or_404(id)
    user = get_current_authenticated_user()
    if not _can_access_callback(user, cb):
        return jsonify({'success': False, 'error': 'Access denied: You can only complete your own callbacks.'}), 403
    data = request.get_json() or {}

    cb.status = 'completed'
    cb.completed_at = datetime.utcnow()
    if 'outcome_notes' in data:
        cb.outcome_notes = str(data['outcome_notes']).strip() if data['outcome_notes'] else ''

    new_status = data.get('inquiry_status')
    if cb.inquiry:
        cb.inquiry.callback_status = 'completed'
        if new_status:
            cb.inquiry.status = new_status
            if new_status == 'forwarded':
                _sync_to_lead(cb.inquiry)

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error completing callback: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Database error completing callback'}), 500

    try:
        from .. import socketio
        if socketio:
            socketio.emit('callback_completed', cb.to_dict())
    except Exception:
        pass

    return jsonify({
        'success': True,
        'message': 'Callback marked as completed',
        'callback': cb.to_dict()
    }), 200


@bp.route('/callbacks/<int:id>', methods=['GET'])
@jwt_required()
def get_callback_by_id(id):
    """Retrieve details of a single scheduled callback."""
    from ..models_inquiry import InquiryCallback
    cb = InquiryCallback.query.get_or_404(id)
    user = get_current_authenticated_user()
    if not _can_access_callback(user, cb):
        return jsonify({'success': False, 'error': 'Access denied: You can only view your own callbacks.'}), 403
    return jsonify({
        'success': True,
        'callback': cb.to_dict()
    }), 200


@bp.route('/callbacks/<int:id>/send-reminder', methods=['POST'])
@jwt_required()
@permission_required('callcenter:write')
def send_callback_reminder(id):
    """
    Trigger on-demand or manual sharing of a scheduled callback reminder (SALES_CALLBACK_DUE).
    Supports preview/manual sharing (mode=prepare) or direct dispatch.
    """
    from ..models_inquiry import InquiryCallback
    cb = InquiryCallback.query.get_or_404(id)
    user = get_current_authenticated_user()
    if not _can_access_callback(user, cb):
        return jsonify({'success': False, 'error': 'Access denied: You can only send reminders for your own callbacks.'}), 403
    data = request.get_json(silent=True) or {}
    mode = (data.get('mode') or request.args.get('mode', '')).strip().lower()

    identity = get_jwt_identity()
    user = User.query.filter_by(id=int(identity)).first() if (isinstance(identity, int) or (isinstance(identity, str) and str(identity).isdigit())) else User.query.filter_by(email=str(identity)).first()
    operator_name = user.name if user and user.name else (cb.agent_name or "Sales Team")
    operator_id = user.id if user else None

    inq = cb.inquiry
    contact_name = (inq.customer_name if inq else None) or "Valued Customer"
    contact_phone = (inq.phone if inq else None) or ""
    cb_time_str = cb.scheduled_time.strftime("%d-%m-%Y %H:%M IST") if cb.scheduled_time else "Scheduled Time"

    context = {
        "lead_name": contact_name,
        "contact_name": contact_name,
        "phone": contact_phone,
        "callback_time_ist": cb_time_str,
        "notes": cb.notes or cb.reason or "Scheduled Inquiry Follow-up",
        "executive_name": cb.agent_name or operator_name,
        "timestamp_ist": now_ist().strftime("%d-%m-%Y %H:%M IST")
    }

    from app.services_notification import prepare_manual_share, dispatch_event_notification

    if mode in ('prepare', 'preview', 'manual') or request.args.get('prepare') == 'true':
        share_payload = prepare_manual_share(
            event_key="SALES_CALLBACK_DUE",
            context=context,
            target_phone=contact_phone,
            operator_name=operator_name
        )
        return jsonify({
            'success': True,
            'mode': 'prepare',
            'callback_id': cb.id,
            'context': context,
            'share_payload': share_payload
        }), 200

    result = dispatch_event_notification(
        event_key="SALES_CALLBACK_DUE",
        context=context,
        reference_id=f"CB-{cb.id}",
        operator_id=operator_id,
        operator_name=operator_name,
        force=True
    )

    return jsonify({
        'success': True,
        'message': f"Callback reminder dispatched for {contact_name}",
        'callback_id': cb.id,
        'context': context,
        'dispatch_result': result
    }), 200


@bp.route('/callbacks/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('callcenter:write')
def update_callback(id):
    """
    Universal edit operation for scheduled callback records (Rule 13).
    Allows modifying customer name, phone, scheduled time, priority, reason, notes, and status.
    """
    from ..models_inquiry import InquiryCallback
    cb = InquiryCallback.query.get_or_404(id)
    user = get_current_authenticated_user()
    if not _can_access_callback(user, cb):
        return jsonify({'success': False, 'error': 'Access denied: You can only update your own callbacks.'}), 403
    data = request.get_json() or {}

    if 'customer_name' in data or 'customerName' in data:
        name = data.get('customer_name') or data.get('customerName')
        if name and str(name).strip():
            cb.customer_name = str(name).strip()
            if cb.inquiry:
                cb.inquiry.customer_name = cb.customer_name

    if 'phone' in data:
        phone = data.get('phone')
        if phone and str(phone).strip():
            cb.phone = str(phone).strip()
            if cb.inquiry:
                cb.inquiry.phone = cb.phone

    raw_time = data.get('scheduled_time') or data.get('scheduledTime')
    if raw_time:
        new_dt = _parse_scheduled_time(raw_time)
        if new_dt:
            cb.scheduled_time = new_dt
            if cb.inquiry:
                cb.inquiry.callback_time = new_dt

    if 'reason' in data:
        cb.reason = str(data['reason']).strip()

    if 'notes' in data:
        cb.notes = str(data['notes']).strip()
        if cb.inquiry and cb.notes:
            cb.inquiry.callback_notes = cb.notes

    if 'priority' in data:
        cb.priority = str(data['priority']).strip()

    if 'status' in data:
        cb.status = str(data['status']).strip()
        if cb.inquiry:
            cb.inquiry.callback_status = cb.status

    if 'outcome_notes' in data:
        cb.outcome_notes = str(data['outcome_notes']).strip()

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"[Callcenter Error] Failed to update callback: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Database error updating callback'}), 500

    try:
        from .. import socketio
        if socketio:
            socketio.emit('callback_updated', cb.to_dict())
    except Exception:
        pass

    return jsonify({
        'success': True,
        'message': 'Callback updated successfully',
        'callback': cb.to_dict()
    }), 200


@bp.route('/callbacks/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('callcenter:write')
def cancel_callback(id):
    """Cancel or remove a scheduled callback."""
    from ..models_inquiry import InquiryCallback
    cb = InquiryCallback.query.get_or_404(id)
    user = get_current_authenticated_user()
    if not _can_access_callback(user, cb):
        return jsonify({'success': False, 'error': 'Access denied: You can only cancel your own callbacks.'}), 403
    
    if cb.inquiry:
        cb.inquiry.callback_status = 'cancelled'

    db.session.delete(cb)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Callcenter Error] Failed to cancel callback: {e}", exc_info=True)
        return jsonify({'error': 'Failed to cancel callback'}), 500

    return jsonify({
        'success': True,
        'message': 'Callback cancelled successfully'
    }), 200


def _clean_ping_target(raw_target: str) -> str:
    """Sanitize target IP or hostname, stripping protocol prefixes and paths."""
    if not raw_target:
        return ''
    cleaned = raw_target.strip()
    if '://' in cleaned:
        cleaned = cleaned.split('://', 1)[1]
    if '/' in cleaned:
        cleaned = cleaned.split('/', 1)[0]
    if ':' in cleaned and not ('::' in cleaned or cleaned.count(':') > 1):
        # Strip port number if IPv4:port
        cleaned = cleaned.split(':', 1)[0]
    return cleaned.strip()


def _execute_icmp_ping_probes(target_ip: str, timeout_ms: int = 300, count: int = 3):
    """
    Execute ICMP ping probes towards target_ip with specified timeout in ms (e.g. 100ms or 300ms).
    Returns detailed packet-by-packet probe metrics, IST timestamp, and SLA summary.
    """
    import os
    import subprocess
    import time
    import re

    cleaned_target = _clean_ping_target(target_ip)
    is_win = os.name == 'nt'
    probes = []
    log_lines = []

    log_lines.append(f"Pinging {cleaned_target} with 32 bytes of data (Timeout: {timeout_ms}ms, Probes: {count}):")

    for seq in range(1, count + 1):
        t0 = time.time()
        timeout_sec = max(0.1, round(timeout_ms / 1000.0, 2))

        if is_win:
            cmd = ['ping', '-n', '1', '-w', str(timeout_ms), cleaned_target]
            proc_timeout = max(2.0, timeout_sec + 1.2)
        else:
            cmd = ['ping', '-c', '1', '-W', str(int(max(1, timeout_sec))), cleaned_target]
            proc_timeout = max(2.0, timeout_sec + 1.2)

        success = False
        lat = None
        ttl = None

        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=proc_timeout)
            out = (res.stdout or '') + (res.stderr or '')
            elapsed = round((time.time() - t0) * 1000, 1)

            err_keywords = [
                'destination host unreachable',
                'destination net unreachable',
                'request timed out',
                'could not find host',
                'general failure',
                'transmit failed',
                'ttl expired in transit',
                'unknown host'
            ]
            is_unreachable = any(k in out.lower() for k in err_keywords)

            m_time = re.search(r'time[=<]([\d\.]+)\s*ms', out, re.IGNORECASE)
            m_ttl = re.search(r'ttl=(\d+)', out, re.IGNORECASE)

            if res.returncode == 0 and not is_unreachable and m_time:
                success = True
                try:
                    lat = float(m_time.group(1))
                    if 'time<1ms' in out.lower().replace(' ', '') or lat == 0.0:
                        lat = 0.5
                except ValueError:
                    lat = elapsed

                if m_ttl:
                    try:
                        ttl = int(m_ttl.group(1))
                    except ValueError:
                        ttl = None

                within_sla = (lat <= timeout_ms)
                status_text = f"Reply from {cleaned_target}: bytes=32 time={lat}ms" + (f" TTL={ttl}" if ttl else "")
                if within_sla:
                    status_text += f" (Pass: <={timeout_ms}ms)"
                else:
                    status_text += f" (Exceeded: >{timeout_ms}ms)"
            elif 'could not find host' in out.lower():
                status_text = f"Ping request could not find host {cleaned_target}. Please verify target name."
            elif 'destination host unreachable' in out.lower():
                status_text = f"Reply from gateway: Destination host unreachable ({cleaned_target})"
            else:
                status_text = f"Request timed out for {cleaned_target} (>{timeout_ms}ms)"
        except subprocess.TimeoutExpired:
            status_text = f"Request timed out for {cleaned_target} (>{timeout_ms}ms)"
        except Exception as e:
            status_text = f"Ping probe error: {str(e)}"

        probes.append({
            'seq': seq,
            'success': success,
            'latency_ms': lat,
            'ttl': ttl,
            'timeout_ms': timeout_ms,
            'within_sla': (lat is not None and lat <= timeout_ms)
        })
        log_lines.append(status_text)

        if seq < count:
            time.sleep(0.04)

    valid_latencies = [p['latency_ms'] for p in probes if p['success'] and p['latency_ms'] is not None]
    received = len(valid_latencies)
    loss_pct = round(((count - received) / count) * 100, 1) if count else 100.0
    min_lat = min(valid_latencies) if valid_latencies else None
    max_lat = max(valid_latencies) if valid_latencies else None
    avg_lat = round(sum(valid_latencies) / len(valid_latencies), 1) if valid_latencies else None

    if received == count and avg_lat is not None and avg_lat <= 100:
        sla_tier = 'OPTIMAL'
        sla_badge = 'Optimal (<100ms)'
    elif received == count and avg_lat is not None and avg_lat <= 300:
        sla_tier = 'STANDARD'
        sla_badge = 'Standard (<300ms)'
    elif received > 0:
        sla_tier = 'DEGRADED'
        sla_badge = 'High Latency / Degraded'
    else:
        sla_tier = 'OFFLINE'
        sla_badge = 'Host Unreachable'

    log_lines.append("")
    log_lines.append(f"--- {cleaned_target} Ping Statistics ---")
    log_lines.append(f"{count} packets transmitted, {received} received, {loss_pct}% packet loss")
    if avg_lat is not None:
        log_lines.append(f"Round-trip min/avg/max = {min_lat}/{avg_lat}/{max_lat} ms | SLA Quality: {sla_badge}")

    return {
        'target_ip': cleaned_target,
        'timeout_ms': timeout_ms,
        'count': count,
        'probes': probes,
        'packets_sent': count,
        'packets_received': received,
        'packet_loss_pct': loss_pct,
        'min_latency_ms': min_lat,
        'max_latency_ms': max_lat,
        'avg_latency_ms': avg_lat,
        'is_online': received > 0,
        'sla_tier': sla_tier,
        'sla_badge': sla_badge,
        'log_output': "\n".join(log_lines),
        'timestamp': format_iso_ist(now_ist())
    }


@bp.route('/network/ping', methods=['POST'])
@jwt_required()
@permission_required('callcenter:write')
def ping_target_ip():
    """
    Execute on-demand ICMP ping diagnostic probe from call center portal.
    Explicitly supports 100ms and 300ms SLA timeout options.
    """
    import re
    data = request.get_json() or {}
    raw_ip = (data.get('ip') or '').strip()

    cleaned_ip = _clean_ping_target(raw_ip)
    if not cleaned_ip or len(cleaned_ip) > 120:
        return jsonify({'error': 'Please provide a valid IP address or hostname to ping'}), 400

    # Strict regex check to prevent command injection
    if not re.match(r'^[a-zA-Z0-9\.\-:_]+$', cleaned_ip):
        return jsonify({'error': 'Invalid characters in IP address or hostname'}), 400

    raw_timeout = data.get('timeout_ms')
    try:
        timeout_ms = int(raw_timeout) if raw_timeout is not None else 300
    except (ValueError, TypeError):
        timeout_ms = 300

    # Clamp timeout between 50ms and 5000ms
    timeout_ms = max(50, min(timeout_ms, 5000))

    raw_count = data.get('count')
    try:
        count = int(raw_count) if raw_count is not None else 3
    except (ValueError, TypeError):
        count = 3

    # Clamp count between 1 and 10
    count = max(1, min(count, 10))

    result = _execute_icmp_ping_probes(cleaned_ip, timeout_ms=timeout_ms, count=count)
    return jsonify(result), 200


@bp.route('/network/devices', methods=['GET'])
@jwt_required()
def get_callcenter_network_devices():
    """
    Return curated list of network targets for quick call center diagnostics.
    """
    dev_list = []
    try:
        from ..models_network import NetworkDevice
        devices = NetworkDevice.query.filter(NetworkDevice.ip_address.isnot(None)).all()
        for d in devices:
            ip = (d.ip_address or '').strip()
            if ip:
                dev_list.append({
                    'id': d.id,
                    'name': d.name,
                    'ip_address': ip,
                    'device_type': (d.device_type or 'DEVICE').upper(),
                    'vendor': d.vendor or 'Generic',
                    'location': getattr(d, 'location', '') or 'Central POP',
                    'status': (d.status or 'UNKNOWN').upper()
                })
    except Exception as e:
        current_app.logger.warning(f"Error fetching network devices for callcenter: {e}")

    # Standard public and core infrastructure presets
    presets = [
        {'id': 'dns-google', 'name': 'Google Public DNS', 'ip_address': '8.8.8.8', 'device_type': 'DNS', 'vendor': 'Google', 'location': 'Anycast CDN', 'status': 'ONLINE'},
        {'id': 'dns-cloudflare', 'name': 'Cloudflare DNS', 'ip_address': '1.1.1.1', 'device_type': 'DNS', 'vendor': 'Cloudflare', 'location': 'Anycast CDN', 'status': 'ONLINE'},
        {'id': 'gateway-local', 'name': 'Local Host Loopback', 'ip_address': '127.0.0.1', 'device_type': 'LOCAL', 'vendor': 'Local', 'location': 'NOC Gateway', 'status': 'ONLINE'}
    ]

    return jsonify({'devices': dev_list + presets}), 200


@bp.route('/network/search-mac', methods=['GET'])
@jwt_required()
def search_callcenter_mac():
    """
    Search subscriber by MAC address, Customer ID, Name, ONU Description,
    ONU coordinate (1:1, GPON0/1:1), or Serial Number specifically for
    Call Center customer support triage.
    Supports all MAC formats and optional ?live=true SNMP polling.
    """
    raw_query = (request.args.get('q') or request.args.get('mac') or '').strip()
    if not raw_query:
        return jsonify({'results': [], 'total': 0, 'query': ''}), 200

    try:
        from flask import current_app
        from app.services_mac_search import perform_universal_mac_search
        live_scan = request.args.get('live', '').lower() in ('true', '1', 'yes')
        limit = min(request.args.get('limit', 50, type=int), 100)
        data = perform_universal_mac_search(
            raw_query,
            live_scan=live_scan,
            limit=limit,
            app_obj=current_app._get_current_object()
        )
        return jsonify(data), 200
    except Exception as e:
        current_app.logger.error(f"Error in search_callcenter_mac: {e}", exc_info=True)
        return jsonify({'error': 'Failed to search subscribers by MAC', 'results': [], 'total': 0, 'query': raw_query}), 500


@bp.route('/network/olts-summary', methods=['GET'])
@jwt_required()
def get_callcenter_olts_summary():
    """
    Return simple, meaningful OLT fleet status and subscriber health for Call Center operators.
    Provides immediate visibility if an entire area OLT is down or degraded.
    """
    from ..models_network import NetworkDevice, OLTOnu
    try:
        olts = NetworkDevice.query.filter(
            or_(
                NetworkDevice.device_type.ilike('%olt%'),
                NetworkDevice.device_type == 'OLT'
            )
        ).all()

        olt_list = []
        total_online = 0
        total_offline = 0

        for o in olts:
            onus = getattr(o, 'onus', None) or []
            onu_total = len(onus)
            onu_online = sum(1 for onu in onus if (getattr(onu, 'status', '') or '').upper() == 'ONLINE')
            onu_offline = onu_total - onu_online
            onu_low_signal = sum(
                1 for onu in onus
                if getattr(onu, 'rx_power_dbm', None) is not None
                and isinstance(onu.rx_power_dbm, (int, float))
                and onu.rx_power_dbm < -27.0
            )

            is_online = (getattr(o, 'status', '') or '').upper() in ('ONLINE', 'PING_UNAVAILABLE')
            if is_online:
                total_online += 1
            else:
                total_offline += 1

            if not is_online:
                health_text = "Chassis Offline - Area Outage"
                health_badge = "DANGER"
            elif onu_low_signal > 0:
                health_text = f"Attention: {onu_low_signal} ONU(s) Low Optical Power"
                health_badge = "WARNING"
            elif onu_total == 0:
                health_text = "Operational (No Registered ONUs)"
                health_badge = "INFO"
            else:
                health_text = f"Optimal: {onu_online}/{onu_total} Subscribers Online"
                health_badge = "SUCCESS"

            last_dt = (
                getattr(o, 'last_seen', None)
                or getattr(o, 'last_online_at', None)
                or getattr(o, 'last_polled_at', None)
                or getattr(o, 'updated_at', None)
            )

            olt_list.append({
                'id': o.id,
                'name': o.name,
                'ip_address': o.ip_address or '',
                'vendor': o.vendor or 'Generic',
                'model': getattr(o, 'model', '') or 'Optical Line Terminal',
                'location': getattr(o, 'location', '') or 'Central POP',
                'status': (getattr(o, 'status', '') or 'OFFLINE').upper(),
                'is_online': is_online,
                'total_onus': onu_total,
                'online_onus': onu_online,
                'offline_onus': onu_offline,
                'low_signal_onus': onu_low_signal,
                'attention_optical': onu_low_signal,
                'health_text': health_text,
                'health_badge': health_badge,
                'last_seen': format_iso_ist(last_dt) if last_dt else None
            })

        return jsonify({
            'success': True,
            'total_olts': len(olt_list),
            'online_olts': total_online,
            'offline_olts': total_offline,
            'outages_count': total_offline,
            'olts': olt_list
        }), 200
    except Exception as e:
        return jsonify({'error': 'Failed to retrieve OLT summary', 'olts': [], 'total_olts': 0}), 500


@bp.route('/network/alerts', methods=['GET'])
@bp.route('/network/active-outages', methods=['GET'])
@jwt_required()
def get_callcenter_network_alerts():
    """
    Return active mass power outages, OLT offline incidents, and critical alerts
    for Call Center operators and status board.
    """
    from ..models_network import NetworkIncident, OLTAlarm
    try:
        incidents = NetworkIncident.query.filter(
            NetworkIncident.status.in_(['active', 'open', 'investigating'])
        ).order_by(NetworkIncident.started_at.desc()).all()

        outage_alarms = OLTAlarm.query.filter(
            OLTAlarm.is_resolved == False,
            OLTAlarm.alarm_type.in_(['MASS_POWER_OUTAGE', 'MASS_POWER_OUTAGE_OLT', 'OLT_OFFLINE', 'FIBER_CUT'])
        ).order_by(OLTAlarm.created_at.desc()).all()

        mass_outages = []
        olt_outages = []
        general_alerts = []

        for inc in incidents:
            t = (inc.title or '').upper()
            inc_dict = inc.to_dict()
            if 'MASS' in t or 'POWER' in t:
                inc_dict['alert_type'] = 'MASS_POWER_OUTAGE'
                mass_outages.append(inc_dict)
            elif 'OLT' in t or 'OFFLINE' in t:
                inc_dict['alert_type'] = 'OLT_OFFLINE'
                olt_outages.append(inc_dict)
            else:
                inc_dict['alert_type'] = 'NETWORK_INCIDENT'
                general_alerts.append(inc_dict)

        total_affected = sum(i.get('affected_count', 0) or 0 for i in mass_outages + olt_outages + general_alerts)

        return jsonify({
            'success': True,
            'has_active_outage': len(incidents) > 0 or len(outage_alarms) > 0,
            'mass_outages': mass_outages,
            'olt_outages': olt_outages,
            'general_alerts': general_alerts,
            'alarms': [a.to_dict() for a in outage_alarms],
            'active_mass_outages_count': len(mass_outages),
            'active_olt_outages_count': len(olt_outages),
            'total_affected_subscribers': total_affected,
            'incidents': [i.to_dict() for i in incidents],
            'active_outages': [i.to_dict() for i in incidents]
        }), 200
    except Exception as e:
        current_app.logger.error(f"Error fetching callcenter network alerts: {e}", exc_info=True)
        return jsonify({
            'success': False,
            'has_active_outage': False,
            'mass_outages': [],
            'olt_outages': [],
            'general_alerts': [],
            'alarms': [],
            'active_mass_outages_count': 0,
            'active_olt_outages_count': 0,
            'total_affected_subscribers': 0,
            'incidents': []
        }), 200


@bp.route('/network/downtime-summary', methods=['GET'])
@jwt_required()
def get_callcenter_downtime_summary():
    """Summary of active incidents and affected counts for quick badges."""
    from ..models_network import NetworkIncident
    try:
        active_inc = NetworkIncident.query.filter(NetworkIncident.status.in_(['active', 'open'])).all()
        mass_count = sum(1 for i in active_inc if 'MASS' in (i.title or '').upper())
        olt_count = sum(1 for i in active_inc if 'OLT' in (i.title or '').upper())
        total_sub = sum(i.affected_count or 0 for i in active_inc)
        return jsonify({
            'active_incidents': len(active_inc),
            'mass_outages': mass_count,
            'olt_outages': olt_count,
            'affected_subscribers': total_sub
        }), 200
    except Exception as e:
        return jsonify({'active_incidents': 0, 'mass_outages': 0, 'olt_outages': 0, 'affected_subscribers': 0}), 200


# ==============================================================================
# STAFF & ENGINEER WEEKLY ROSTER MANAGEMENT
# ==============================================================================

def _parse_date_safe(val):
    """Safely parse input string or object into a date object."""
    if not val:
        return None
    if isinstance(val, date) and not isinstance(val, datetime):
        return val
    if isinstance(val, datetime):
        return val.date()
    try:
        s = str(val).strip()[:10]
        return datetime.strptime(s, '%Y-%m-%d').date()
    except Exception:
        return None


def _get_week_monday_and_sunday(target_date=None):
    """Return Monday and Sunday date objects for the week containing target_date in IST."""
    if not target_date:
        d = today_ist()
    elif isinstance(target_date, str):
        d = _parse_date_safe(target_date) or today_ist()
    elif isinstance(target_date, (datetime, date)):
        d = target_date.date() if isinstance(target_date, datetime) else target_date
    else:
        d = today_ist()

    monday = d - timedelta(days=d.weekday())
    sunday = monday + timedelta(days=6)
    return monday, sunday


def _get_current_user_identity_safe():
    """Safely get JWT identity without raising if called in mock or loose context."""
    try:
        return get_jwt_identity()
    except Exception:
        return None


def log_audit(user_id, user_name, action, module, record_id, old_val=None, new_val=None, ip=None):
    """Immutable audit logging utility for call center operations."""
    try:
        audit = AuditLog(
            user_id=user_id,
            user_name=user_name,
            action=action,
            module=module,
            record_id=str(record_id),
            old_value=old_val,
            new_value=new_val,
            ip_address=ip
        )
        db.session.add(audit)
        db.session.commit()
    except Exception as e:
        logger.warning(f"Failed to record callcenter audit log: {e}")


def _compile_weekly_roster_data(raw_date=None, search_query=None, dept_filter=None, type_filter='ALL', status_filter=None):
    """
    Core data compilation service for the weekly roster schedule.
    Extracts active users, field engineers, and saved roster records for Monday-Sunday.
    """
    monday, sunday = _get_week_monday_and_sunday(raw_date)
    today = today_ist()

    search_query = (search_query or '').strip().lower()
    dept_filter = (dept_filter or '').strip()
    type_filter = (type_filter or 'ALL').strip().upper()
    status_filter = (status_filter or '').strip().upper()

    # Generate 7 days metadata for Monday through Sunday
    day_abbrs = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
    full_day_names = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
    week_days = []
    for i in range(7):
        d = monday + timedelta(days=i)
        week_days.append({
            'date': d.strftime('%Y-%m-%d'),
            'day_name': day_abbrs[i],
            'full_day': full_day_names[i],
            'is_today': (d == today),
            'is_weekend': (i >= 5)
        })

    # Query active System Users (Office Staff / Management)
    staff_registry = []
    try:
        users = User.query.filter_by(is_deleted=False).all()
        for u in users:
            name = (u.name or '').strip()
            if not name:
                continue
            role_title = u.role.title() if u.role else 'Office Staff'
            staff_registry.append({
                'staff_key': f"EMPLOYEE_{u.id}",
                'staff_type': 'EMPLOYEE',
                'staff_id': u.id,
                'staff_name': name,
                'email': u.email or '',
                'phone': getattr(u, 'phone', '') or '',
                'department': getattr(u, 'department', '') or role_title,
                'designation': u.role or 'Staff',
                'is_engineer': False
            })
    except Exception as e:
        current_app.logger.error(f"Error querying users for roster: {e}")

    # Query active Field Engineers (Field Technicians / Splicers / NOC Field Staff)
    try:
        engineers = Engineer.query.filter(Engineer.status != 'INACTIVE').all() if hasattr(Engineer, 'status') else Engineer.query.all()
        for eng in engineers:
            name = (eng.name or '').strip()
            if not name:
                continue
            staff_registry.append({
                'staff_key': f"ENGINEER_{eng.id}",
                'staff_type': 'ENGINEER',
                'staff_id': eng.id,
                'staff_name': name,
                'email': eng.email or '',
                'phone': eng.phone or '',
                'department': eng.department or 'Field Operations',
                'designation': 'Field Engineer',
                'is_engineer': True
            })
    except Exception as e:
        current_app.logger.error(f"Error querying engineers for roster: {e}")

    # Query existing saved Roster Entries for this Monday-Sunday week
    existing_entries = StaffRosterEntry.query.filter(
        or_(
            StaffRosterEntry.week_start_date == monday,
            and_(StaffRosterEntry.roster_date >= monday, StaffRosterEntry.roster_date <= sunday)
        ),
        StaffRosterEntry.is_deleted == False
    ).all()

    # Map existing entries by (staff_type, staff_id, staff_name, date_str)
    entries_map = {}
    for entry in existing_entries:
        d_str = entry.roster_date.strftime('%Y-%m-%d')
        if entry.staff_id is not None:
            entries_map[(entry.staff_type, entry.staff_id, d_str)] = entry
        entries_map[(entry.staff_type, (entry.staff_name or '').strip().lower(), d_str)] = entry

        staff_key = f"{entry.staff_type}_{entry.staff_id or entry.staff_name}"
        if not any(s['staff_key'] == staff_key for s in staff_registry):
            staff_registry.append({
                'staff_key': staff_key,
                'staff_type': entry.staff_type,
                'staff_id': entry.staff_id,
                'staff_name': entry.staff_name,
                'email': '',
                'phone': entry.phone or '',
                'department': entry.department or 'Operations',
                'designation': entry.designation or 'Staff',
                'is_engineer': (entry.staff_type == 'ENGINEER')
            })

    # Build response records with filtering and schedule grid
    result_staff = []
    kpi_today_office = 0
    kpi_today_field = 0
    kpi_today_wfh = 0
    kpi_today_leave = 0
    kpi_today_off = 0
    total_weekly_office = 0
    total_weekly_field = 0

    for s in staff_registry:
        if type_filter == 'EMPLOYEE' and s['staff_type'] != 'EMPLOYEE':
            continue
        if type_filter == 'ENGINEER' and s['staff_type'] != 'ENGINEER':
            continue

        if dept_filter and s['department'] != dept_filter:
            continue

        if search_query:
            match = (
                search_query in s['staff_name'].lower() or
                search_query in (s['phone'] or '').lower() or
                search_query in (s['department'] or '').lower() or
                search_query in (s['designation'] or '').lower()
            )
            if not match:
                continue

        schedule = []
        counts = {'OFFICE': 0, 'FIELD': 0, 'WFH': 0, 'WEEKLY_OFF': 0, 'LEAVE': 0, 'HOLIDAY': 0}

        for day in week_days:
            d_str = day['date']
            d_obj = _parse_date_safe(d_str)

            saved = None
            if s['staff_id'] is not None:
                saved = entries_map.get((s['staff_type'], s['staff_id'], d_str))
            if not saved:
                saved = entries_map.get((s['staff_type'], s['staff_name'].strip().lower(), d_str))

            if saved:
                st = saved.status or 'OFFICE'
                sh = saved.shift or 'General (10 AM - 7 PM)'
                nt = saved.notes or ''
                entry_id = saved.id
                is_saved = True
                updated_by = saved.updated_by_name or 'Call Center'
            else:
                if d_obj.weekday() == 6:
                    st = 'WEEKLY_OFF'
                elif s['is_engineer']:
                    st = 'FIELD'
                else:
                    st = 'OFFICE'
                sh = 'General (10 AM - 7 PM)'
                nt = ''
                entry_id = None
                is_saved = False
                updated_by = None

            counts[st] = counts.get(st, 0) + 1

            if st == 'OFFICE':
                total_weekly_office += 1
            elif st == 'FIELD':
                total_weekly_field += 1

            if day['is_today']:
                if st == 'OFFICE':
                    kpi_today_office += 1
                elif st == 'FIELD':
                    kpi_today_field += 1
                elif st == 'WFH':
                    kpi_today_wfh += 1
                elif st == 'LEAVE':
                    kpi_today_leave += 1
                elif st in ('WEEKLY_OFF', 'HOLIDAY'):
                    kpi_today_off += 1

            schedule.append({
                'entry_id': entry_id,
                'date': d_str,
                'day_name': day['day_name'],
                'full_day': day['full_day'],
                'is_today': day['is_today'],
                'status': st,
                'shift': sh,
                'notes': nt,
                'is_saved': is_saved,
                'updated_by': updated_by
            })

        today_entry = next((item for item in schedule if item['is_today']), None)
        today_status = today_entry['status'] if today_entry else 'OFFICE'

        if status_filter and today_status != status_filter:
            continue

        result_staff.append({
            'staff_key': s['staff_key'],
            'staff_type': s['staff_type'],
            'staff_id': s['staff_id'],
            'staff_name': s['staff_name'],
            'phone': s['phone'],
            'department': s['department'],
            'designation': s['designation'],
            'is_engineer': s['is_engineer'],
            'today_status': today_status,
            'counts': counts,
            'schedule': schedule
        })

    return {
        'success': True,
        'week_start': monday.strftime('%Y-%m-%d'),
        'week_end': sunday.strftime('%Y-%m-%d'),
        'today': today.strftime('%Y-%m-%d'),
        'days': week_days,
        'total_staff': len(staff_registry),
        'filtered_staff_count': len(result_staff),
        'staff': result_staff,
        'kpi': {
            'total_staff': len(staff_registry),
            'today_office': kpi_today_office,
            'today_field': kpi_today_field,
            'today_wfh': kpi_today_wfh,
            'today_leave': kpi_today_leave,
            'today_off': kpi_today_off,
            'weekly_office_shifts': total_weekly_office,
            'weekly_field_shifts': total_weekly_field
        }
    }


@bp.route('/roster/week', methods=['GET'])
@jwt_required()
def get_weekly_roster():
    """
    Retrieve comprehensive weekly roster schedule for all company employees and field engineers.
    Allows Call Center users to view and track whether each staff member is coming to office,
    on field duty, working from home, or on leave for every day of the selected week.
    """
    raw_date = request.args.get('date') or request.args.get('week_start')
    search_query = request.args.get('search')
    dept_filter = request.args.get('department')
    type_filter = request.args.get('staff_type') or 'ALL'
    status_filter = request.args.get('status')

    data = _compile_weekly_roster_data(
        raw_date=raw_date,
        search_query=search_query,
        dept_filter=dept_filter,
        type_filter=type_filter,
        status_filter=status_filter
    )
    return jsonify(data), 200


from ..services_roster_pdf import generate_weekly_roster_pdf



@bp.route('/roster/send-pdf', methods=['POST'])
@jwt_required()
def send_roster_pdf_one_click():
    """
    1-Click Roster PDF Dispatch across configured notification channels (WhatsApp, Telegram, Email).
    Generates official corporate PDF, attaches to Email, sends document to Telegram, and dispatches
    high-impact operational card to WhatsApp.
    """
    data = request.get_json() or {}
    raw_date = data.get('week_start') or data.get('date')
    orientation = data.get('orientation') or 'portrait'
    user_identity = _get_current_user_identity_safe()

    current_user = None
    if user_identity:
        current_user = User.query.filter_by(id=user_identity, is_deleted=False).first()
    operator_name = current_user.name if current_user else "Call Center Operator"
    operator_id = current_user.id if current_user else None

    # 1. Compile roster schedule data
    roster_data = _compile_weekly_roster_data(raw_date=raw_date)
    week_start = roster_data.get('week_start')
    week_end = roster_data.get('week_end')

    # 2. Generate PDF bytes
    try:
        pdf_bytes, filename, summary = generate_weekly_roster_pdf(roster_data, orientation=orientation)
    except Exception as e:
        logger.error(f"[Roster PDF Generation Error] {e}", exc_info=True)
        return jsonify({'success': False, 'error': f"Failed to generate roster PDF: {str(e)}"}), 500

    from ..services_notification import dispatch_event_notification

    context = {
        'week_period': f"{week_start} to {week_end}",
        'total_staff': str(summary['total_staff']),
        'office_shifts': str(summary['office_shifts']),
        'field_shifts': str(summary['field_shifts']),
        'off_shifts': str(summary['off_shifts']),
        'timestamp_ist': summary['timestamp_ist'],
        'operator_name': operator_name
    }

    dispatch_res = dispatch_event_notification(
        event_key="CC_ROSTER_DISPATCH",
        context=context,
        reference_id=f"ROSTER-{week_start}",
        operator_id=operator_id,
        operator_name=operator_name,
        force=True,
        async_dispatch=False,
        attachment_bytes=pdf_bytes,
        attachment_filename=filename
    )

    sent_channels = []
    dispatched = dispatch_res.get('dispatched_channels', [])
    for ch in dispatched:
        ch_upper = str(ch).upper()
        if 'EMAIL' in ch_upper and 'Email' not in sent_channels:
            sent_channels.append('Email')
        if 'TELEGRAM' in ch_upper and 'Telegram' not in sent_channels:
            sent_channels.append('Telegram')
        if 'WHATSAPP' in ch_upper and 'WhatsApp' not in sent_channels:
            sent_channels.append('WhatsApp')

    # Audit Trail
    log_audit(
        user_id=operator_id,
        user_name=operator_name,
        action="DISPATCH_ROSTER_PDF",
        module="CALLCENTER",
        record_id=f"ROSTER-{week_start}",
        new_val=f"Channels: {', '.join(sent_channels) if sent_channels else 'PDF Generated'}; Week: {week_start} to {week_end}"
    )

    summary_str = ", ".join(sent_channels) if sent_channels else "PDF generated (Channels awaiting configuration)"
    return jsonify({
        'success': True,
        'message': f"Weekly roster PDF dispatched successfully via {summary_str}",
        'channels_summary': summary_str,
        'sent_channels': sent_channels,
        'details': dispatch_res,
        'summary': summary,
        'filename': filename,
        'week_start': week_start,
        'week_end': week_end
    }), 200


@bp.route('/roster/pdf', methods=['GET'])
@jwt_required()
def download_weekly_roster_pdf():
    """
    Download official weekly roster PDF for the requested week.
    Defaults to portrait corporate letterhead matching official stationery standard.
    """
    raw_date = request.args.get('week_start') or request.args.get('date')
    orientation = request.args.get('orientation') or 'portrait'
    roster_data = _compile_weekly_roster_data(raw_date=raw_date)
    pdf_bytes, filename, _ = generate_weekly_roster_pdf(roster_data, orientation=orientation)
    return send_file(
        BytesIO(pdf_bytes),
        mimetype='application/pdf',
        as_attachment=True,
        download_name=filename
    )


@bp.route('/roster/entry', methods=['POST'])
@jwt_required()
@permission_required('callcenter:write')
def save_roster_entry():
    """
    Create or update a single day's attendance/roster record for a staff member.
    Allows instant cell editing without requiring full sheet reloads.
    """
    data = request.get_json() or {}
    raw_date = data.get('roster_date')
    roster_d = _parse_date_safe(raw_date)

    if not roster_d:
        return jsonify({'error': 'A valid roster_date (YYYY-MM-DD) is required.'}), 400

    staff_name = (data.get('staff_name') or '').strip()
    if not staff_name:
        return jsonify({'error': 'staff_name is required.'}), 400

    staff_type = (data.get('staff_type') or 'EMPLOYEE').strip().upper()
    if staff_type not in ('EMPLOYEE', 'ENGINEER', 'CUSTOM'):
        staff_type = 'EMPLOYEE'

    staff_id = data.get('staff_id')
    try:
        staff_id = int(staff_id) if staff_id is not None and str(staff_id).strip() != '' else None
    except (ValueError, TypeError):
        staff_id = None

    status = (data.get('status') or 'OFFICE').strip().upper()
    valid_statuses = ('OFFICE', 'FIELD', 'WFH', 'WEEKLY_OFF', 'LEAVE', 'HOLIDAY')
    if status not in valid_statuses:
        status = 'OFFICE'

    shift = (data.get('shift') or 'General (10 AM - 7 PM)').strip()
    notes = (data.get('notes') or '').strip()
    phone = (data.get('phone') or '').strip()
    department = (data.get('department') or '').strip()
    designation = (data.get('designation') or '').strip()

    monday, _ = _get_week_monday_and_sunday(roster_d)

    # Lookup current user for auditing
    user_id = _get_current_user_identity_safe()
    user_name = 'Call Center Agent'
    if user_id:
        try:
            u = User.query.get(int(user_id))
            if u and u.name:
                user_name = u.name
        except Exception:
            pass

    # Look for existing entry to update
    entry = None
    if staff_id is not None:
        entry = StaffRosterEntry.query.filter_by(
            roster_date=roster_d,
            staff_type=staff_type,
            staff_id=staff_id,
            is_deleted=False
        ).first()

    if not entry:
        entry = StaffRosterEntry.query.filter_by(
            roster_date=roster_d,
            staff_type=staff_type,
            staff_name=staff_name,
            is_deleted=False
        ).first()

    if entry:
        entry.status = status
        entry.shift = shift
        entry.notes = notes
        if phone:
            entry.phone = phone
        if department:
            entry.department = department
        if designation:
            entry.designation = designation
        entry.updated_at = datetime.utcnow()
        entry.updated_by_id = user_id
        entry.updated_by_name = user_name
    else:
        entry = StaffRosterEntry(
            roster_date=roster_d,
            week_start_date=monday,
            staff_type=staff_type,
            staff_id=staff_id,
            staff_name=staff_name,
            phone=phone,
            department=department,
            designation=designation,
            status=status,
            shift=shift,
            notes=notes,
            updated_by_id=user_id,
            updated_by_name=user_name
        )
        db.session.add(entry)

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Callcenter Error] Failed to upsert roster entry: {e}", exc_info=True)
        return jsonify({'error': 'Failed to save roster entry'}), 500

    return jsonify({
        'success': True,
        'message': f"Updated schedule for {staff_name} on {roster_d.strftime('%Y-%m-%d')}",
        'entry': entry.to_dict()
    }), 200


@bp.route('/roster/batch-update', methods=['POST'])
@jwt_required()
@permission_required('callcenter:write')
def batch_update_roster():
    """
    Save or update multiple roster entries in a single atomic transaction.
    """
    data = request.get_json() or {}
    entries_list = data.get('entries') or []

    if not entries_list:
        return jsonify({'error': 'No entries provided in payload.'}), 400

    user_id = _get_current_user_identity_safe()
    user_name = 'Call Center Agent'
    if user_id:
        try:
            u = User.query.get(int(user_id))
            if u and u.name:
                user_name = u.name
        except Exception:
            pass

    updated_count = 0
    for item in entries_list:
        raw_date = item.get('roster_date') or item.get('date')
        roster_d = _parse_date_safe(raw_date)
        if not roster_d:
            continue

        staff_name = (item.get('staff_name') or '').strip()
        if not staff_name:
            continue

        staff_type = (item.get('staff_type') or 'EMPLOYEE').strip().upper()
        staff_id = item.get('staff_id')
        try:
            staff_id = int(staff_id) if staff_id is not None and str(staff_id).strip() != '' else None
        except (ValueError, TypeError):
            staff_id = None

        status = (item.get('status') or 'OFFICE').strip().upper()
        shift = (item.get('shift') or 'General (10 AM - 7 PM)').strip()
        notes = (item.get('notes') or '').strip()
        phone = (item.get('phone') or '').strip()
        department = (item.get('department') or '').strip()
        designation = (item.get('designation') or '').strip()

        monday, _ = _get_week_monday_and_sunday(roster_d)

        entry = None
        if staff_id is not None:
            entry = StaffRosterEntry.query.filter_by(
                roster_date=roster_d,
                staff_type=staff_type,
                staff_id=staff_id,
                is_deleted=False
            ).first()

        if not entry:
            entry = StaffRosterEntry.query.filter_by(
                roster_date=roster_d,
                staff_type=staff_type,
                staff_name=staff_name,
                is_deleted=False
            ).first()

        if entry:
            entry.status = status
            entry.shift = shift
            entry.notes = notes
            if phone:
                entry.phone = phone
            if department:
                entry.department = department
            if designation:
                entry.designation = designation
            entry.updated_at = datetime.utcnow()
            entry.updated_by_id = user_id
            entry.updated_by_name = user_name
        else:
            entry = StaffRosterEntry(
                roster_date=roster_d,
                week_start_date=monday,
                staff_type=staff_type,
                staff_id=staff_id,
                staff_name=staff_name,
                phone=phone,
                department=department,
                designation=designation,
                status=status,
                shift=shift,
                notes=notes,
                updated_by_id=user_id,
                updated_by_name=user_name
            )
            db.session.add(entry)
        updated_count += 1

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Callcenter Error] Failed to batch update roster: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update roster entries'}), 500
    return jsonify({
        'success': True,
        'message': f"Successfully updated {updated_count} roster entries.",
        'count': updated_count
    }), 200


@bp.route('/roster/copy-previous-week', methods=['POST'])
@jwt_required()
@permission_required('callcenter:write')
def copy_previous_week_roster():
    """
    1-Click Copy: Copies the entire weekly schedule from the previous week into the target week.
    Saves call center operators hours of re-entering identical weekly schedules.
    """
    data = request.get_json() or {}
    target_raw = data.get('target_week_start') or data.get('week_start')
    target_mon, _ = _get_week_monday_and_sunday(target_raw)

    source_mon = target_mon - timedelta(days=7)

    source_entries = StaffRosterEntry.query.filter(
        StaffRosterEntry.week_start_date == source_mon,
        StaffRosterEntry.is_deleted == False
    ).all()

    if not source_entries:
        return jsonify({
            'success': False,
            'message': f"No saved schedule found in the previous week ({source_mon.strftime('%Y-%m-%d')} to {(source_mon + timedelta(days=6)).strftime('%Y-%m-%d')}) to copy from."
        }), 404

    user_id = _get_current_user_identity_safe()
    user_name = 'Call Center Agent'
    if user_id:
        try:
            u = User.query.get(int(user_id))
            if u and u.name:
                user_name = u.name
        except Exception:
            pass

    copied_count = 0
    for src in source_entries:
        day_offset = (src.roster_date - source_mon).days
        target_d = target_mon + timedelta(days=day_offset)

        # Check existing target entry
        existing = StaffRosterEntry.query.filter_by(
            roster_date=target_d,
            staff_type=src.staff_type,
            staff_name=src.staff_name,
            is_deleted=False
        ).first()

        if existing:
            existing.status = src.status
            existing.shift = src.shift
            existing.notes = src.notes
            existing.updated_at = datetime.utcnow()
            existing.updated_by_id = user_id
            existing.updated_by_name = user_name
        else:
            new_entry = StaffRosterEntry(
                roster_date=target_d,
                week_start_date=target_mon,
                staff_type=src.staff_type,
                staff_id=src.staff_id,
                staff_name=src.staff_name,
                phone=src.phone,
                department=src.department,
                designation=src.designation,
                status=src.status,
                shift=src.shift,
                notes=src.notes,
                updated_by_id=user_id,
                updated_by_name=user_name
            )
            db.session.add(new_entry)
        copied_count += 1

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Callcenter Error] Failed to copy previous week roster: {e}", exc_info=True)
        return jsonify({'error': 'Failed to copy roster'}), 500
    return jsonify({
        'success': True,
        'message': f"Successfully copied {copied_count} schedule entries from previous week into week starting {target_mon.strftime('%Y-%m-%d')}.",
        'copied_count': copied_count
    }), 200


@bp.route('/roster/quick-preset', methods=['POST'])
@jwt_required()
@permission_required('callcenter:write')
def apply_roster_preset():
    """
    Apply standard weekly scheduling presets across staff members:
    - 'DEFAULT_OFFICE' / 'OFFICE_MON_SAT': Mon-Sat Office, Sun Weekly Off
    - 'DEFAULT_FIELD' / 'FIELD_MON_SAT': Mon-Sat Field Duty, Sun Weekly Off
    - 'ALL_OFFICE': Mon-Sun Office
    - 'ALL_FIELD': Mon-Sun Field Duty
    - 'ALL_LEAVE': Mon-Sun On Leave
    - 'ALL_WFH': Mon-Sat Work From Home, Sun Weekly Off
    - 'ROTATIONAL': 24x7 Rotational duty across shifts
    """
    data = request.get_json() or {}
    preset = (data.get('preset') or 'DEFAULT_OFFICE').strip().upper()
    week_start_raw = data.get('week_start')
    monday, sunday = _get_week_monday_and_sunday(week_start_raw)

    staff_keys = data.get('staff_keys') or []

    # Query registry of staff to apply to
    target_staff = data.get('staff_list')
    if not target_staff:
        target_staff = []
        for u in User.query.filter_by(is_deleted=False).all():
            name = (u.name or '').strip()
            if name:
                target_staff.append({
                    'staff_type': 'EMPLOYEE',
                    'staff_id': u.id,
                    'staff_name': name,
                    'phone': getattr(u, 'phone', '') or '',
                    'department': getattr(u, 'department', '') or (u.role.title() if u.role else 'Office Staff'),
                    'designation': u.role or 'Staff'
                })
        eng_list = Engineer.query.filter(Engineer.status != 'INACTIVE').all() if hasattr(Engineer, 'status') else Engineer.query.all()
        for eng in eng_list:
            name = (eng.name or '').strip()
            if name:
                target_staff.append({
                    'staff_type': 'ENGINEER',
                    'staff_id': eng.id,
                    'staff_name': name,
                    'phone': eng.phone or '',
                    'department': eng.department or 'Field Operations',
                    'designation': 'Field Engineer'
                })
        # Also include any custom staff already on the roster for this week
        existing_roster_entries = StaffRosterEntry.query.filter(
            or_(
                StaffRosterEntry.week_start_date == monday,
                and_(StaffRosterEntry.roster_date >= monday, StaffRosterEntry.roster_date <= sunday)
            ),
            StaffRosterEntry.is_deleted == False
        ).all()
        for r in existing_roster_entries:
            r_name = (r.staff_name or '').strip()
            if r_name and not any(
                (s.get('staff_name') or '').strip().lower() == r_name.lower() and s.get('staff_type') == r.staff_type
                for s in target_staff
            ):
                target_staff.append({
                    'staff_type': r.staff_type,
                    'staff_id': r.staff_id,
                    'staff_name': r_name,
                    'phone': r.phone or '',
                    'department': r.department or 'Operations',
                    'designation': r.designation or 'Staff'
                })

    user_id = _get_current_user_identity_safe()
    user_name = 'Call Center Agent'
    if user_id:
        try:
            u = User.query.get(int(user_id))
            if u and u.name:
                user_name = u.name
        except Exception:
            pass

    shifts_rotational = [
        'Morning (08:00 - 16:00)',
        'General (10:00 - 19:00)',
        'Evening (14:00 - 22:00)',
        'Night (22:00 - 07:00)'
    ]

    applied_count = 0
    for staff_idx, st in enumerate(target_staff):
        s_name = (st.get('staff_name') or '').strip()
        if not s_name:
            continue
        s_type = st.get('staff_type', 'EMPLOYEE')
        s_id = st.get('staff_id')
        s_phone = st.get('phone', '')
        s_dept = st.get('department', '')
        s_desig = st.get('designation', '')

        for i in range(7):
            d = monday + timedelta(days=i)
            is_sunday = (i == 6)

            shift_val = 'General (10:00 - 19:00)'
            if preset in ('DEFAULT_FIELD', 'FIELD_MON_SAT'):
                status = 'WEEKLY_OFF' if is_sunday else 'FIELD'
            elif preset == 'ALL_FIELD':
                status = 'FIELD'
            elif preset == 'ALL_OFFICE':
                status = 'OFFICE'
            elif preset == 'ALL_LEAVE':
                status = 'LEAVE'
            elif preset == 'ALL_WFH':
                status = 'WEEKLY_OFF' if is_sunday else 'WFH'
            elif preset == 'ROTATIONAL':
                if is_sunday:
                    status = 'WEEKLY_OFF'
                else:
                    status = 'OFFICE'
                    shift_val = shifts_rotational[(staff_idx + i) % len(shifts_rotational)]
            else: # DEFAULT_OFFICE / OFFICE_MON_SAT
                status = 'WEEKLY_OFF' if is_sunday else 'OFFICE'

            entry = None
            if s_id is not None:
                entry = StaffRosterEntry.query.filter_by(
                    roster_date=d,
                    staff_type=s_type,
                    staff_id=s_id,
                    is_deleted=False
                ).first()
            if not entry:
                entry = StaffRosterEntry.query.filter_by(
                    roster_date=d,
                    staff_type=s_type,
                    staff_name=s_name,
                    is_deleted=False
                ).first()

            if entry:
                entry.week_start_date = monday
                entry.status = status
                entry.shift = shift_val
                if s_phone and not entry.phone:
                    entry.phone = s_phone
                if s_dept and not entry.department:
                    entry.department = s_dept
                if s_desig and not entry.designation:
                    entry.designation = s_desig
                entry.updated_at = datetime.utcnow()
                entry.updated_by_id = user_id
                entry.updated_by_name = user_name
            else:
                entry = StaffRosterEntry(
                    roster_date=d,
                    week_start_date=monday,
                    staff_type=s_type,
                    staff_id=s_id,
                    staff_name=s_name,
                    phone=s_phone,
                    department=s_dept,
                    designation=s_desig,
                    status=status,
                    shift=shift_val,
                    updated_by_id=user_id,
                    updated_by_name=user_name
                )
                db.session.add(entry)
            applied_count += 1

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Callcenter Error] Failed to apply roster preset: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Failed to apply preset', 'message': str(e)}), 500
    return jsonify({
        'success': True,
        'message': f"Preset '{preset}' applied across {len(target_staff)} staff members ({applied_count} day records).",
        'applied_count': applied_count
    }), 200


@bp.route('/roster/today-summary', methods=['GET'])
@jwt_required()
def get_today_roster_summary():
    """
    Get live roster availability for TODAY in IST.
    Provides Call Center agents immediate visibility into who is in the office,
    who is on field duty, who is on leave, and their contact phone numbers.
    Used on Call Center Dashboard and quick telephony triage.
    """
    today = today_ist()
    monday, _ = _get_week_monday_and_sunday(today)

    # Load users and engineers
    users_map = {u.id: u for u in User.query.filter_by(is_deleted=False).all()}
    eng_list = Engineer.query.filter(Engineer.status != 'INACTIVE').all() if hasattr(Engineer, 'status') else Engineer.query.all()
    engineers_map = {e.id: e for e in eng_list}

    # Load today's roster entries
    entries = StaffRosterEntry.query.filter_by(
        roster_date=today,
        is_deleted=False
    ).all()
    entries_by_key = {}
    for e in entries:
        if e.staff_id is not None:
            entries_by_key[(e.staff_type, e.staff_id)] = e
        entries_by_key[(e.staff_type, (e.staff_name or '').strip().lower())] = e

    in_office = []
    field_duty = []
    wfh = []
    on_leave = []
    weekly_off = []

    # Process all active users
    for u in users_map.values():
        name = (u.name or '').strip()
        if not name:
            continue
        entry = entries_by_key.get(('EMPLOYEE', u.id)) or entries_by_key.get(('EMPLOYEE', name.lower()))
        status = entry.status if entry else ('WEEKLY_OFF' if today.weekday() == 6 else 'OFFICE')
        shift = entry.shift if entry else 'General (10 AM - 7 PM)'
        notes = entry.notes if entry else ''

        record = {
            'staff_type': 'EMPLOYEE',
            'staff_id': u.id,
            'name': name,
            'phone': getattr(u, 'phone', '') or '',
            'department': getattr(u, 'department', '') or (u.role.title() if u.role else 'Office Staff'),
            'designation': u.role or 'Staff',
            'status': status,
            'shift': shift,
            'notes': notes,
            'is_saved': entry is not None
        }

        if status == 'OFFICE':
            in_office.append(record)
        elif status == 'FIELD':
            field_duty.append(record)
        elif status == 'WFH':
            wfh.append(record)
        elif status == 'LEAVE':
            on_leave.append(record)
        else:
            weekly_off.append(record)

    # Process all active field engineers
    for eng in engineers_map.values():
        name = (eng.name or '').strip()
        if not name:
            continue
        entry = entries_by_key.get(('ENGINEER', eng.id)) or entries_by_key.get(('ENGINEER', name.lower()))
        status = entry.status if entry else ('WEEKLY_OFF' if today.weekday() == 6 else 'FIELD')
        shift = entry.shift if entry else 'General (10 AM - 7 PM)'
        notes = entry.notes if entry else ''

        record = {
            'staff_type': 'ENGINEER',
            'staff_id': eng.id,
            'name': name,
            'phone': eng.phone or '',
            'department': eng.department or 'Field Operations',
            'designation': 'Field Engineer',
            'status': status,
            'shift': shift,
            'notes': notes,
            'is_saved': entry is not None
        }

        if status == 'OFFICE':
            in_office.append(record)
        elif status == 'FIELD':
            field_duty.append(record)
        elif status == 'WFH':
            wfh.append(record)
        elif status == 'LEAVE':
            on_leave.append(record)
        else:
            weekly_off.append(record)

    total_staff = len(in_office) + len(field_duty) + len(wfh) + len(on_leave) + len(weekly_off)

    return jsonify({
        'success': True,
        'today': today.strftime('%Y-%m-%d'),
        'total_staff': total_staff,
        'counts': {
            'in_office': len(in_office),
            'field_duty': len(field_duty),
            'wfh': len(wfh),
            'on_leave': len(on_leave),
            'weekly_off': len(weekly_off)
        },
        'in_office': in_office,
        'field_duty': field_duty,
        'wfh': wfh,
        'on_leave': on_leave,
        'weekly_off': weekly_off
    }), 200


@bp.route('/roster/entry/<int:entry_id>', methods=['DELETE'])
@jwt_required()
@permission_required('callcenter:write')
def delete_roster_entry(entry_id):
    """
    Reset / clear a specific roster entry (soft delete).
    """
    entry = StaffRosterEntry.query.get_or_404(entry_id)
    entry.soft_delete()
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Callcenter Error] Failed to delete roster entry: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete roster entry'}), 500
    return jsonify({
        'success': True,
        'message': f"Roster entry {entry_id} reset successfully."
    }), 200


@bp.route('/roster/departments', methods=['GET'])
@jwt_required()
def get_roster_departments():
    """
    Get unique department list across all active employees and engineers.
    """
    depts = set()
    for u in User.query.filter_by(is_deleted=False).all():
        d = getattr(u, 'department', '') or (u.role.title() if u.role else '')
        if d:
            depts.add(d.strip())
    eng_list = Engineer.query.filter(Engineer.status != 'INACTIVE').all() if hasattr(Engineer, 'status') else Engineer.query.all()
    for eng in eng_list:
        if eng.department:
            depts.add(eng.department.strip())
    return jsonify({'departments': sorted(list(depts))}), 200


