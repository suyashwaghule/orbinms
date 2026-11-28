from flask import Blueprint, jsonify, request, Response, abort
from app import db, limiter
from app.models import Lead, User
from app.models_sales import BroadbandPlan, WebsiteSubmission, Quotation, GoogleLead, SalesWebhookConfig, MetaLead
from app.models_inquiry import Inquiry, InquiryCallback
from app.models_job import Job
from app.utils_time import now_ist, IST, format_iso_ist
from flask_jwt_extended import jwt_required
from app.routes.auth_utils import permission_required
from datetime import datetime, timedelta, date, timezone
from sqlalchemy import func
import uuid
import csv
import io
import json
import logging
import os
import secrets
import urllib.request
import urllib.error

logger = logging.getLogger(__name__)

sales_bp = Blueprint('sales', __name__)

def generate_lead_number(prefix_type='L'):
    """Generate collision-proof sequential lead number: <prefix>-YYYY-XXXX."""
    now = now_ist()
    year = now.year
    prefix = f"{prefix_type}-{year}-"
    existing_leads = db.session.query(Lead.lead_number).filter(
        Lead.lead_number.like(f"{prefix}%")
    ).all()
    max_seq = 0
    for (ln,) in existing_leads:
        if ln and ln.startswith(prefix):
            suffix = ln[len(prefix):]
            if suffix.isdigit():
                val = int(suffix)
                if val > max_seq:
                    max_seq = val
    next_seq = max_seq + 1
    candidate = f"{prefix}{next_seq:04d}"
    while Lead.query.filter_by(lead_number=candidate).first():
        next_seq += 1
        candidate = f"{prefix}{next_seq:04d}"
    return candidate

def generate_next_website_submission_id():
    """Generate collision-proof sequential website submission ID: WEB-YYYY-XXXXX."""
    now = now_ist()
    year = now.year
    prefix = f"WEB-{year}-"
    existing_ids = db.session.query(WebsiteSubmission.submission_id).filter(
        WebsiteSubmission.submission_id.like(f"{prefix}%")
    ).all()
    max_seq = 0
    for (sid,) in existing_ids:
        if sid and sid.startswith(prefix):
            suffix = sid[len(prefix):]
            if suffix.isdigit():
                val = int(suffix)
                if val > max_seq:
                    max_seq = val
    next_seq = max_seq + 1
    candidate = f"{prefix}{next_seq:05d}"
    while WebsiteSubmission.query.filter_by(submission_id=candidate).first():
        next_seq += 1
        candidate = f"{prefix}{next_seq:05d}"
    return candidate

def generate_next_google_lead_id(is_test=False):
    """Generate collision-proof sequential Google lead ID: GL-YYYY-XXXXX or GL-TEST-YYYY-XXXXX."""
    now = now_ist()
    year = now.year
    prefix = f"GL-TEST-{year}-" if is_test else f"GL-{year}-"
    existing_ids = db.session.query(GoogleLead.lead_id).filter(
        GoogleLead.lead_id.like(f"{prefix}%")
    ).all()
    max_seq = 0
    for (lid,) in existing_ids:
        if lid and lid.startswith(prefix):
            suffix = lid[len(prefix):]
            if suffix.isdigit():
                val = int(suffix)
                if val > max_seq:
                    max_seq = val
    next_seq = max_seq + 1
    candidate = f"{prefix}{next_seq:05d}"
    while GoogleLead.query.filter_by(lead_id=candidate).first():
        next_seq += 1
        candidate = f"{prefix}{next_seq:05d}"
    return candidate

def generate_next_meta_lead_id():
    """Generate collision-proof sequential Meta leadgen ID: ML-SIM-YYYY-XXXXX."""
    now = now_ist()
    year = now.year
    prefix = f"ML-SIM-{year}-"
    existing_ids = db.session.query(MetaLead.leadgen_id).filter(
        MetaLead.leadgen_id.like(f"{prefix}%")
    ).all()
    max_seq = 0
    for (lid,) in existing_ids:
        if lid and lid.startswith(prefix):
            suffix = lid[len(prefix):]
            if suffix.isdigit():
                val = int(suffix)
                if val > max_seq:
                    max_seq = val
    next_seq = max_seq + 1
    candidate = f"{prefix}{next_seq:05d}"
    while MetaLead.query.filter_by(leadgen_id=candidate).first():
        next_seq += 1
        candidate = f"{prefix}{next_seq:05d}"
    return candidate

# --- Stats ---
@sales_bp.route('/stats', methods=['GET'])
@jwt_required()
def get_stats():
    # New From Call Center (Inquiries forwarded to sales/leads not yet processed)
    new_inquiries = Inquiry.query.filter_by(status='forwarded').count()
    
    # Feasibility Pending
    active_leads = Lead.query.filter((Lead.is_deleted == False) | (Lead.is_deleted == None))
    feasibility_pending = active_leads.filter_by(status='feasibility').count()
    
    # Ready for Activation / In Progress
    installations_progress = active_leads.filter(Lead.status.in_(['feasibility_passed', 'in_progress', 'feasibility'])).count()
    
    # Leads Closed (Converted Leads this month)
    today = datetime.utcnow()
    month_start = today.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    leads_closed = active_leads.filter(Lead.status.in_(['installed', 'converted']), Lead.updated_at >= month_start).count()
    
    # Pipeline Data
    pipeline_data = {
        'labels': ['New', 'Feasibility', 'Qualified', 'Converted', 'Cancelled'],
        'data': [
            active_leads.filter_by(status='new').count(),
            active_leads.filter_by(status='feasibility').count(),
            active_leads.filter(Lead.status.in_(['in_progress', 'feasibility_passed'])).count(),
            leads_closed,
            active_leads.filter_by(status='cancelled').count()
        ]
    }

    # Conversion Data
    total_leads = active_leads.count()
    converted = active_leads.filter(Lead.status.in_(['installed', 'converted'])).count()
    cancelled = active_leads.filter_by(status='cancelled').count()
    in_progress = total_leads - converted - cancelled
    
    conversion_data = {
        'labels': ['Converted', 'In Progress', 'Lost'],
        'data': [converted, max(0, in_progress), cancelled]
    }

    # Scheduled Callbacks KPIs
    from app.models_inquiry import InquiryCallback
    now_utc = datetime.utcnow()
    callbacks_due = InquiryCallback.query.filter(
        (InquiryCallback.module == 'sales') | (InquiryCallback.lead_id != None),
        InquiryCallback.status == 'scheduled',
        InquiryCallback.scheduled_time <= now_utc + timedelta(minutes=15)
    ).count()

    today_ist_date = now_ist().date()
    ist_today_start = datetime.combine(today_ist_date, datetime.min.time())
    ist_today_end = datetime.combine(today_ist_date, datetime.max.time())
    utc_today_start = ist_today_start - timedelta(hours=5, minutes=30)
    utc_today_end = ist_today_end - timedelta(hours=5, minutes=30)
    callbacks_today = InquiryCallback.query.filter(
        (InquiryCallback.module == 'sales') | (InquiryCallback.lead_id != None),
        InquiryCallback.status == 'scheduled',
        InquiryCallback.scheduled_time >= utc_today_start,
        InquiryCallback.scheduled_time <= utc_today_end
    ).count()

    return jsonify({
        'kpi': {
            'new_inquiries': new_inquiries,
            'feasibility_pending': feasibility_pending,
            'installations_progress': installations_progress,
            'leads_closed': leads_closed,
            'callbacks_due': callbacks_due,
            'callbacks_today': callbacks_today
        },
        'pipeline_chart': pipeline_data,
        'conversion': conversion_data
    })

def dispatch_sales_lead_ingest_notification(lead, source=None, force=False):
    """
    Automated WhatsApp and Multi-Channel Notification Dispatch for new leads.
    Triggered across all lead sources: Website, Google Ads, Meta Ads, Call Center, and Direct Manual Ingestion.
    Uses the TTBS Omni Meta-approved 'joitex_sales' WhatsApp template.
    """
    try:
        from app.services_notification import dispatch_event_notification
        from app.utils_time import now_ist

        lead_num = getattr(lead, 'lead_number', None) or getattr(lead, 'lead_id', None) or 'L-NEW'
        contact_name = getattr(lead, 'name', None) or getattr(lead, 'customer_name', None) or 'New Prospect'
        phone = getattr(lead, 'phone', None) or ''
        raw_source = source or getattr(lead, 'source', None) or getattr(lead, 'source_type', None) or 'Website'
        source_clean = str(raw_source).replace('_', ' ').title()
        if 'Google' in source_clean and 'Ads' not in source_clean:
            source_clean = 'Google Ads'
        elif 'Meta' in source_clean and 'Ads' not in source_clean:
            source_clean = 'Meta Ads'

        area = (getattr(lead, 'address', None) or getattr(lead, 'city', None) or 'Pune Metropolitan').strip()
        requirement = getattr(lead, 'plan_interest', None) or getattr(lead, 'service_type', None) or 'Fiber Broadband'
        assigned_to = getattr(lead, 'assigned_to', None) or 'Sales Team'

        details_summary = f"{source_clean} Lead: {requirement} in {area}"
        service_plan_details = str(requirement) if requirement else details_summary

        context = {
            "event_title": "New Sales Lead Ingested",
            "lead_id": str(lead_num),
            "lead_no": str(lead_num),
            "lead_number": str(lead_num),
            "contact_name": str(contact_name),
            "name": str(contact_name),
            "customer_name": str(contact_name),
            "phone": str(phone),
            "contact_phone": str(phone),
            "email": str(getattr(lead, 'email', '') or ''),
            "source": str(source_clean),
            "area": str(area),
            "requirement": str(requirement),
            "plan_interest": str(requirement),
            "details": service_plan_details,
            "assigned_to": str(assigned_to),
            "executive_name": str(assigned_to),
            "whatsapp_template_name": "joitex_sales",
            "whatsapp_template_params": "{event_title},{lead_id},{contact_name},{phone},{source},{details},{area}",
            "timestamp_ist": now_ist().strftime("%d-%m-%Y %H:%M IST")
        }

        dispatch_event_notification(
            event_key="SALES_LEAD_INGEST",
            context=context,
            reference_id=str(lead_num),
            async_dispatch=True,
            force=force
        )
    except Exception as notify_err:
        logger.warning(f"[Sales Notification Warning] SALES_LEAD_INGEST dispatch failed for {getattr(lead, 'lead_number', lead)}: {notify_err}")


def sync_incoming_channel_leads_to_crm():
    """
    Synchronize incoming leads from Google Ads, Google Forms, Website Form Submissions,
    and Inquiries into the authoritative CRM Lead table.
    Ensures Lead Management displays 100% of leads across all acquisition channels.
    """
    changed = False

    try:
        # 1. Sync unlinked Google Leads (skip test leads; never copy >20 char external lead_id into Lead.lead_number)
        unlinked_gls = GoogleLead.query.filter(
            ((GoogleLead.converted_lead_id == None) | (GoogleLead.converted_lead_id == 0)),
            ((GoogleLead.is_test == False) | (GoogleLead.is_test == None)),
            ~GoogleLead.status.in_(['discarded', 'archived', 'cancelled'])
        ).all()

        for gl in unlinked_gls:
            existing_lead = None
            if gl.lead_id and len(gl.lead_id) <= 20:
                existing_lead = Lead.query.filter_by(lead_number=gl.lead_id).first()
            if not existing_lead and gl.phone and gl.phone not in ('Not Provided', '111', '222'):
                existing_lead = Lead.query.filter_by(phone=gl.phone[:20]).first()

            if existing_lead:
                gl.converted_lead_id = existing_lead.id
                gl.converted_lead_number = existing_lead.lead_number
                changed = True
                continue

            resolved_name = gl.customer_name
            if not resolved_name and (gl.first_name or gl.last_name):
                resolved_name = f"{gl.first_name or ''} {gl.last_name or ''}".strip()
            if not resolved_name:
                resolved_name = gl.company_name or 'Google Ads Prospect'

            addr_parts = [p for p in [gl.address, gl.city, gl.pincode] if p]
            full_addr = ', '.join(addr_parts) if addr_parts else (gl.city or 'Address to be verified')

            lead_num = (
                gl.lead_id
                if gl.lead_id and len(gl.lead_id) <= 20 and not Lead.query.filter_by(lead_number=gl.lead_id).first()
                else generate_lead_number('L')
            )

            source = (gl.source_type or 'google_ads')[:50]
            campaign_info = gl.campaign_name or gl.campaign_id or 'Google Ads'
            notes_text = gl.notes or gl.message or f"Campaign: {campaign_info}"

            valid_status = gl.status if gl.status in ['new', 'feasibility', 'feasibility_passed', 'quoted', 'converted', 'installed', 'cancelled'] else 'new'

            new_lead = Lead(
                lead_number=lead_num[:20],
                name=(resolved_name or 'Google Ads Prospect')[:100],
                email=(gl.email or gl.work_email or '')[:120] or None,
                phone=(gl.phone or 'Not Provided')[:20],
                address=full_addr,
                city=(gl.city or 'Pune')[:50],
                pincode=(gl.pincode or '')[:10] or None,
                service_type=(gl.service_type or 'home')[:50],
                plan_interest=(gl.plan_interest or '100 Mbps Unlimited Fiber')[:150],
                status=valid_status,
                source=source,
                notes=notes_text,
                created_at=gl.created_at or datetime.utcnow(),
                updated_at=gl.updated_at or datetime.utcnow()
            )
            db.session.add(new_lead)
            db.session.flush()
            gl.converted_lead_id = new_lead.id
            gl.converted_lead_number = new_lead.lead_number
            changed = True

        # 2. Sync unlinked Website Submissions
        unlinked_subs = WebsiteSubmission.query.filter(
            ((WebsiteSubmission.converted_lead_id == None) | (WebsiteSubmission.converted_lead_id == 0)),
            ~WebsiteSubmission.status.in_(['archived', 'discarded', 'cancelled'])
        ).all()

        for sub in unlinked_subs:
            existing_lead = None
            if sub.submission_id and len(sub.submission_id) <= 20:
                existing_lead = Lead.query.filter_by(lead_number=sub.submission_id).first()
            if not existing_lead and sub.phone and sub.phone != 'Not Provided':
                existing_lead = Lead.query.filter_by(phone=sub.phone[:20]).first()

            if existing_lead:
                sub.converted_lead_id = existing_lead.id
                sub.converted_lead_number = existing_lead.lead_number
                changed = True
                continue

            addr_parts = [p for p in [sub.address, sub.city, sub.pincode] if p]
            full_addr = ', '.join(addr_parts) if addr_parts else (sub.city or 'Address to be verified')

            lead_num = (
                sub.submission_id
                if sub.submission_id and len(sub.submission_id) <= 20 and not Lead.query.filter_by(lead_number=sub.submission_id).first()
                else generate_lead_number('L')
            )

            valid_status = sub.status if sub.status in ['new', 'feasibility', 'feasibility_passed', 'quoted', 'converted', 'installed', 'cancelled'] else 'new'

            new_lead = Lead(
                lead_number=lead_num[:20],
                name=(sub.customer_name or 'Website Prospect')[:100],
                email=(sub.email or '')[:120] or None,
                phone=(sub.phone or 'Not Provided')[:20],
                address=full_addr,
                city=(sub.city or 'Pune')[:50],
                pincode=(sub.pincode or '')[:10] or None,
                service_type=(sub.service_type or 'home')[:50],
                plan_interest=(sub.plan_interest or '100 Mbps Unlimited Fiber')[:150],
                status=valid_status,
                source='website',
                notes=sub.notes or sub.message or f"Form: {sub.form_name or 'Website Contact Form'}",
                created_at=sub.created_at or datetime.utcnow(),
                updated_at=sub.updated_at or datetime.utcnow()
            )
            db.session.add(new_lead)
            db.session.flush()
            sub.converted_lead_id = new_lead.id
            sub.converted_lead_number = new_lead.lead_number
            changed = True

        # 3. Disassociate and remove premature leads generated from unforwarded Call Center inquiries
        premature_leads = Lead.query.filter(
            Lead.source == 'callcenter',
            Lead.status == 'new',
            (Lead.inquiry_id != None) | (Lead.inquiry_number != None)
        ).all()
        for pl in premature_leads:
            inq = None
            if pl.inquiry_id:
                inq = db.session.get(Inquiry, pl.inquiry_id) if hasattr(db.session, 'get') else Inquiry.query.get(pl.inquiry_id)
            if not inq and pl.inquiry_number:
                inq = Inquiry.query.filter_by(inquiry_number=pl.inquiry_number).first()
            if inq and inq.status in ['pending', 'draft', 'closed', 'cancelled']:
                inq.lead_id = None
                inq.lead_number = None
                db.session.delete(pl)
                changed = True

        # 4. Sync unlinked Inquiries that have been forwarded to Sales
        unlinked_inqs = Inquiry.query.filter(
            ((Inquiry.lead_id == None) | (Inquiry.lead_id == 0)),
            Inquiry.status.in_(['forwarded', 'feasibility', 'feasibility_passed', 'feasible', 'quoted', 'converted', 'installed'])
        ).all()

        for inq in unlinked_inqs:
            existing_lead = None
            if inq.inquiry_number:
                existing_lead = Lead.query.filter(
                    (Lead.inquiry_number == inq.inquiry_number) | (Lead.lead_number == inq.inquiry_number)
                ).first()
            if not existing_lead and inq.phone and inq.phone != 'Not Provided':
                existing_lead = Lead.query.filter_by(phone=inq.phone).first()

            if existing_lead:
                inq.lead_id = existing_lead.id
                inq.lead_number = existing_lead.lead_number
                if not existing_lead.inquiry_id:
                    existing_lead.inquiry_id = inq.id
                    existing_lead.inquiry_number = inq.inquiry_number
                changed = True
                continue

            addr_parts = [p for p in [inq.address, inq.city, inq.pincode] if p]
            full_addr = ', '.join(addr_parts) if addr_parts else (inq.city or 'Address to be verified')

            lead_num = generate_lead_number('L')

            src = 'website' if inq.created_by_id is None else 'callcenter'
            valid_status = inq.status if inq.status in ['new', 'feasibility', 'feasibility_passed', 'quoted', 'converted', 'installed', 'cancelled'] else 'new'

            new_lead = Lead(
                lead_number=lead_num,
                name=inq.customer_name or 'Inquiry Prospect',
                email=inq.email,
                phone=inq.phone or 'Not Provided',
                address=full_addr,
                city=inq.city or 'Pune',
                pincode=inq.pincode,
                service_type=inq.service_type or 'home',
                plan_interest=inq.plan_details or '100 Mbps Unlimited Fiber',
                status=valid_status,
                source=src,
                notes=inq.notes or inq.callback_notes or f"Customer Inquiry {inq.inquiry_number}",
                is_urgent=bool(inq.is_urgent),
                inquiry_id=inq.id,
                inquiry_number=inq.inquiry_number,
                created_at=inq.created_at or datetime.utcnow(),
                updated_at=inq.updated_at or datetime.utcnow()
            )
            db.session.add(new_lead)
            db.session.flush()
            inq.lead_id = new_lead.id
            inq.lead_number = new_lead.lead_number
            changed = True

        # 4. Sync unlinked Meta Leads (Facebook & Instagram Lead Ads)
        unlinked_mls = MetaLead.query.filter(
            ((MetaLead.converted_lead_id == None) | (MetaLead.converted_lead_id == 0)),
            ~MetaLead.status.in_(['discarded', 'archived', 'cancelled'])
        ).all()

        for ml in unlinked_mls:
            existing_lead = None
            if ml.phone and ml.phone not in ('Not Provided', '111', '222'):
                existing_lead = Lead.query.filter_by(phone=ml.phone).first()

            if existing_lead:
                ml.converted_lead_id = existing_lead.id
                ml.converted_lead_number = existing_lead.lead_number
                changed = True
                continue

            resolved_name = ml.customer_name
            if not resolved_name and (ml.first_name or ml.last_name):
                resolved_name = f"{ml.first_name or ''} {ml.last_name or ''}".strip()
            if not resolved_name:
                resolved_name = 'Meta Ads Prospect'

            addr_parts = [p for p in [ml.address, ml.city, ml.pincode] if p]
            full_addr = ', '.join(addr_parts) if addr_parts else (ml.city or 'Address to be verified')

            lead_num = generate_lead_number('L')

            campaign_info = ml.campaign_name or ml.campaign_id or 'Meta Ads'
            notes_text = ml.notes or f"Campaign: {campaign_info} | Platform: {ml.platform or 'Meta'}"

            valid_status = ml.status if ml.status in ['new', 'feasibility', 'feasibility_passed', 'quoted', 'converted', 'installed', 'cancelled'] else 'new'

            new_lead = Lead(
                lead_number=lead_num,
                name=resolved_name,
                email=ml.email,
                phone=ml.phone or 'Not Provided',
                address=full_addr,
                city=ml.city or 'Pune',
                pincode=ml.pincode,
                service_type='home',
                plan_interest=ml.plan_interest or '100 Mbps Unlimited Fiber',
                status=valid_status,
                source='meta_ads',
                notes=notes_text,
                created_at=ml.created_at or datetime.utcnow(),
                updated_at=ml.updated_at or datetime.utcnow()
            )
            db.session.add(new_lead)
            db.session.flush()

            ml.converted_lead_id = new_lead.id
            ml.converted_lead_number = new_lead.lead_number
            changed = True

        if changed:
            db.session.commit()
    except Exception as sync_err:
        db.session.rollback()
        logger.error(f"[Lead Sync Warning] Failed to sync channel leads: {sync_err}", exc_info=True)


# --- Leads ---
@sales_bp.route('/leads', methods=['GET'])
@permission_required('sales:read')
def get_leads():
    sync_incoming_channel_leads_to_crm()
    status = request.args.get('status')
    source = request.args.get('source')
    search = request.args.get('search')
    service_type = request.args.get('service_type')
    query = Lead.query.filter(
        (Lead.is_deleted == False) | (Lead.is_deleted == None)
    )
    if status and status != 'all':
        query = query.filter_by(status=status)
    if source and source != 'all':
        query = query.filter(Lead.source.ilike(f"%{source}%"))
    if service_type and service_type != 'all':
        st_clean = service_type.strip().lower()
        if st_clean == 'broadband':
            query = query.filter(
                (Lead.service_type.in_(['broadband', 'home', 'business', 'leased_line'])) |
                (Lead.service_type == None) |
                (~Lead.service_type.in_(['cctv_installation', 'cctv_maintenance']))
            )
        else:
            query = query.filter(Lead.service_type == st_clean)
    if search:
        search_pattern = f"%{search}%"
        query = query.filter(
            (Lead.name.ilike(search_pattern)) |
            (Lead.phone.ilike(search_pattern)) |
            (Lead.email.ilike(search_pattern)) |
            (Lead.lead_number.ilike(search_pattern)) |
            (Lead.address.ilike(search_pattern)) |
            (Lead.plan_interest.ilike(search_pattern)) |
            (Lead.source.ilike(search_pattern)) |
            (Lead.cctv_brand.ilike(search_pattern)) |
            (Lead.cctv_premises_type.ilike(search_pattern)) |
            (Lead.cctv_issue_description.ilike(search_pattern))
        )
    
    leads = query.order_by(Lead.created_at.desc()).limit(1000).all()
    return jsonify([l.to_dict() for l in leads])


@sales_bp.route('/leads/<int:id>', methods=['GET'])
@jwt_required()
def get_lead(id):
    lead = Lead.query.get(id)
    if not lead or lead.is_deleted:
        return jsonify({'error': 'Lead not found', 'id': id, 'success': False}), 404
    try:
        return jsonify(lead.to_dict())
    except Exception as e:
        logger.error(f"[Sales Error] Failed to serialize lead {id}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to serialize lead', 'details': str(e), 'success': False}), 500

@sales_bp.route('/leads/<string:lead_num>', methods=['GET'])
@jwt_required()
def get_lead_by_num(lead_num):
    lead = Lead.query.filter_by(lead_number=lead_num).first()
    if not lead and lead_num and lead_num.isdigit():
        lead = Lead.query.get(int(lead_num))
    if not lead or lead.is_deleted:
        return jsonify({'error': f"Lead {lead_num} not found", 'success': False}), 404
    try:
        return jsonify(lead.to_dict())
    except Exception as e:
        logger.error(f"[Sales Error] Failed to serialize lead {lead_num}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to serialize lead', 'details': str(e), 'success': False}), 500

@sales_bp.route('/leads', methods=['POST'])
@permission_required('sales:write')
def create_lead():
    data = request.json or {}
    now = now_ist()
    service_type = (data.get('service_type') or 'broadband').strip().lower()
    if service_type in ['home', 'business']:
        service_type = 'broadband'

    def _parse_int(val):
        if val is None or val == '':
            return None
        try:
            return int(val)
        except (ValueError, TypeError):
            return None

    cctv_cam = _parse_int(data.get('cctv_camera_count'))
    cctv_ch = _parse_int(data.get('cctv_channel_count'))
    cctv_prem = (data.get('cctv_premises_type') or '').strip() or None
    cctv_days = _parse_int(data.get('cctv_storage_days'))
    cctv_desc = (data.get('cctv_issue_description') or '').strip() or None
    cctv_brand = (data.get('cctv_brand') or '').strip() or None
    cctv_amc = (data.get('cctv_amc_status') or '').strip() or None

    plan_interest = data.get('plan_details') or data.get('plan_interest')
    if not plan_interest:
        if service_type == 'cctv_installation':
            parts = []
            if cctv_cam:
                parts.append(f"{cctv_cam} Cams")
            if cctv_ch:
                parts.append(f"{cctv_ch} CH")
            if cctv_prem:
                parts.append(cctv_prem)
            if cctv_brand:
                parts.append(cctv_brand)
            plan_interest = f"CCTV Install: {' • '.join(parts)}" if parts else "CCTV Installation"
        elif service_type == 'cctv_maintenance':
            parts = []
            if cctv_amc:
                parts.append(cctv_amc.replace('_', ' ').title())
            if cctv_cam:
                parts.append(f"{cctv_cam} Cams")
            if cctv_brand:
                parts.append(cctv_brand)
            plan_interest = f"CCTV AMC: {' • '.join(parts)}" if parts else "CCTV Maintenance"

    new_lead = Lead(
        lead_number=generate_lead_number(),
        name=data.get('name'),
        email=data.get('email'),
        phone=data.get('phone'),
        address=data.get('address'),
        city=data.get('city'),
        pincode=data.get('pincode'),
        service_type=service_type,
        plan_interest=plan_interest,
        is_urgent=bool(data.get('is_urgent') or data.get('urgent')),
        status='new',
        source=data.get('source') or 'manual',
        notes=data.get('notes'),
        cctv_camera_count=cctv_cam,
        cctv_channel_count=cctv_ch,
        cctv_premises_type=cctv_prem,
        cctv_storage_days=cctv_days,
        cctv_issue_description=cctv_desc,
        cctv_brand=cctv_brand,
        cctv_amc_status=cctv_amc
    )

    # Check if inquiry exists with this phone or inquiry_number
    matching_inq = None
    if data.get('inquiry_number'):
        matching_inq = Inquiry.query.filter_by(inquiry_number=data.get('inquiry_number')).first()
    elif data.get('inquiry_id'):
        matching_inq = Inquiry.query.get(data.get('inquiry_id'))
    elif new_lead.phone:
        matching_inq = Inquiry.query.filter_by(phone=new_lead.phone).first()

    if matching_inq:
        new_lead.inquiry_id = matching_inq.id
        new_lead.inquiry_number = matching_inq.inquiry_number

    db.session.add(new_lead)
    try:
        db.session.flush()
        if matching_inq:
            matching_inq.lead_id = new_lead.id
            matching_inq.lead_number = new_lead.lead_number
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Sales Error] Failed to create lead: {e}", exc_info=True)
        return jsonify({'error': 'Failed to create lead'}), 500

    # Trigger automated WhatsApp & Multi-channel notification for new lead
    dispatch_sales_lead_ingest_notification(new_lead, source=new_lead.source or data.get('source') or 'Direct Manual')

    return jsonify(new_lead.to_dict()), 201

@sales_bp.route('/leads/<int:id>', methods=['PUT'])
@sales_bp.route('/leads/<string:lead_num>', methods=['PUT'])
@permission_required('sales:write')
def update_lead(id=None, lead_num=None):
    if id is not None:
        lead = Lead.query.get_or_404(id)
    else:
        lead = Lead.query.filter_by(lead_number=lead_num).first_or_404()
    if lead.is_deleted:
        abort(404)
    data = request.json or {}
    
    def _parse_int(val):
        if val is None or val == '':
            return None
        try:
            return int(val)
        except (ValueError, TypeError):
            return None

    if 'name' in data and data['name']:
        lead.name = data['name'].strip()
    if 'phone' in data and data['phone']:
        lead.phone = data['phone'].strip()
    if 'email' in data:
        lead.email = data['email'].strip() if data['email'] else None
    if 'address' in data:
        lead.address = data['address'].strip() if data['address'] else None
    if 'city' in data:
        lead.city = data['city'].strip() if data['city'] else None
    if 'pincode' in data:
        lead.pincode = data['pincode'].strip() if data['pincode'] else None
    if 'service_type' in data and data['service_type']:
        st = data['service_type'].strip().lower()
        lead.service_type = 'broadband' if st in ['home', 'business'] else st
    if 'cctv_camera_count' in data:
        lead.cctv_camera_count = _parse_int(data['cctv_camera_count'])
    if 'cctv_channel_count' in data:
        lead.cctv_channel_count = _parse_int(data['cctv_channel_count'])
    if 'cctv_premises_type' in data:
        lead.cctv_premises_type = (data['cctv_premises_type'] or '').strip() or None
    if 'cctv_storage_days' in data:
        lead.cctv_storage_days = _parse_int(data['cctv_storage_days'])
    if 'cctv_issue_description' in data:
        lead.cctv_issue_description = (data['cctv_issue_description'] or '').strip() or None
    if 'cctv_brand' in data:
        lead.cctv_brand = (data['cctv_brand'] or '').strip() or None
    if 'cctv_amc_status' in data:
        lead.cctv_amc_status = (data['cctv_amc_status'] or '').strip() or None
    if 'plan_interest' in data:
        lead.plan_interest = data['plan_interest']
    elif 'plan_details' in data:
        lead.plan_interest = data['plan_details']
    if 'status' in data and data['status']:
        lead.status = data['status']
    if 'source' in data and data['source']:
        lead.source = data['source']
    if 'notes' in data:
        lead.notes = data['notes']
    if 'is_urgent' in data:
        lead.is_urgent = bool(data['is_urgent'])
    elif 'urgent' in data:
        lead.is_urgent = bool(data['urgent'])

    # Bi-directional sync with GoogleLead, WebsiteSubmission, Inquiry
    if 'status' in data and data['status']:
        st = data['status']
        gl_st = 'converted' if st in ['installed', 'converted'] else ('discarded' if st == 'cancelled' else st)
        try:
            GoogleLead.query.filter(
                (GoogleLead.converted_lead_id == lead.id) | (GoogleLead.lead_id == lead.lead_number)
            ).update({'status': gl_st}, synchronize_session=False)
        except Exception as e:
            logger.warning(f"Error updating GoogleLead status: {e}")
        
        ws_st = 'converted' if st in ['installed', 'converted'] else ('archived' if st == 'cancelled' else st)
        try:
            WebsiteSubmission.query.filter(
                (WebsiteSubmission.converted_lead_id == lead.id) | (WebsiteSubmission.submission_id == lead.lead_number)
            ).update({'status': ws_st}, synchronize_session=False)
        except Exception as e:
            logger.warning(f"Error updating WebsiteSubmission status: {e}")

    inq = None
    if lead.inquiry_id:
        inq = Inquiry.query.get(lead.inquiry_id)
    elif lead.inquiry_number:
        inq = Inquiry.query.filter_by(inquiry_number=lead.inquiry_number).first()
    elif lead.phone:
        inq = Inquiry.query.filter_by(phone=lead.phone).first()

    if inq and 'status' in data and data['status']:
        if data['status'] in ['installed', 'converted']:
            inq.status = 'converted'
        elif data['status'] == 'cancelled':
            inq.status = 'closed'
        else:
            inq.status = data['status']
        
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Sales Error] Failed to update lead: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update lead', 'details': str(e), 'success': False}), 500

    try:
        lead_dict = lead.to_dict()
    except Exception as e:
        logger.error(f"[Sales Error] Failed to serialize updated lead {lead.id}: {e}", exc_info=True)
        lead_dict = {'id': lead.id, 'lead_number': lead.lead_number, 'name': lead.name}

    return jsonify({
        'success': True,
        'message': f'Lead {lead.lead_number} updated successfully',
        'data': lead_dict
    })

@sales_bp.route('/leads/<int:id>', methods=['DELETE'])
@sales_bp.route('/leads/<string:lead_num>', methods=['DELETE'])
@permission_required('sales:write')
def delete_lead(id=None, lead_num=None):
    if id is not None:
        lead = Lead.query.get(id)
    else:
        lead = Lead.query.filter_by(lead_number=lead_num).first()
        if not lead and lead_num and lead_num.isdigit():
            lead = Lead.query.get(int(lead_num))
    if not lead or lead.is_deleted:
        return jsonify({'error': 'Lead not found', 'id': id or lead_num, 'success': False}), 404
    lnum = lead.lead_number
    lid = lead.id

    def _unlink_foreign_references(target_lid, target_lnum):
        try:
            GoogleLead.query.filter(
                (GoogleLead.converted_lead_id == target_lid) | (GoogleLead.lead_id == target_lnum)
            ).update({'converted_lead_id': None, 'converted_lead_number': None, 'status': 'discarded'}, synchronize_session=False)
        except Exception as e:
            logger.warning(f"Error unlinking GoogleLead on delete: {e}")
        
        try:
            WebsiteSubmission.query.filter(
                (WebsiteSubmission.converted_lead_id == target_lid) | (WebsiteSubmission.submission_id == target_lnum)
            ).update({'converted_lead_id': None, 'converted_lead_number': None, 'status': 'archived'}, synchronize_session=False)
        except Exception as e:
            logger.warning(f"Error unlinking WebsiteSubmission on delete: {e}")

        try:
            MetaLead.query.filter(
                (MetaLead.converted_lead_id == target_lid) | (MetaLead.converted_lead_number == target_lnum)
            ).update({'converted_lead_id': None, 'converted_lead_number': None, 'status': 'discarded'}, synchronize_session=False)
        except Exception as e:
            logger.warning(f"Error unlinking MetaLead on delete: {e}")
        
        try:
            Inquiry.query.filter(
                (Inquiry.lead_id == target_lid) | (Inquiry.lead_number == target_lnum)
            ).update({'lead_id': None, 'lead_number': None, 'status': 'closed'}, synchronize_session=False)
        except Exception as e:
            logger.warning(f"Error unlinking Inquiry on delete: {e}")

        try:
            InquiryCallback.query.filter(
                (InquiryCallback.lead_id == target_lid) | (InquiryCallback.lead_number == target_lnum)
            ).update({'lead_id': None, 'lead_number': None}, synchronize_session=False)
        except Exception as e:
            logger.warning(f"Error unlinking InquiryCallback on delete: {e}")

        try:
            Quotation.query.filter(Quotation.lead_id == target_lid).update({'lead_id': None}, synchronize_session=False)
        except Exception as e:
            logger.warning(f"Error unlinking Quotation on delete: {e}")

        try:
            Job.query.filter(Job.lead_id == target_lid).update({'lead_id': None}, synchronize_session=False)
        except Exception as e:
            logger.warning(f"Error unlinking Job on delete: {e}")

    # 1. Unlink referencing tables across all related entities
    _unlink_foreign_references(lid, lnum)

    # 2. Attempt hard delete first; fall back cleanly to soft-delete if foreign constraints prevent row removal
    try:
        db.session.delete(lead)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.warning(f"[Sales Warning] Hard delete failed for lead {lid} ({lnum}), falling back to soft delete: {e}")
        try:
            _unlink_foreign_references(lid, lnum)
            target_lead = Lead.query.get(lid)
            if target_lead:
                target_lead.is_deleted = True
                target_lead.deleted_at = now_ist()
                target_lead.status = 'cancelled'
                db.session.commit()
            else:
                return jsonify({'error': 'Lead not found', 'id': lid, 'success': False}), 404
        except Exception as soft_err:
            db.session.rollback()
            logger.error(f"[Sales Error] Soft delete also failed for lead {lid}: {soft_err}", exc_info=True)
            return jsonify({'error': 'Failed to delete lead', 'details': str(soft_err), 'success': False}), 500

    return jsonify({
        'success': True,
        'message': f'Lead {lnum} deleted successfully'
    })

@sales_bp.route('/leads/<int:id>/status', methods=['POST'])
@permission_required('sales:write')
def update_lead_status(id):
    lead = Lead.query.get_or_404(id)
    if lead.is_deleted:
        abort(404)
    data = request.json or {}
    new_status = data.get('status')
    
    if new_status:
        lead.status = new_status
        # Bi-directional sync with inquiry
        inq = None
        if lead.inquiry_id:
            inq = Inquiry.query.get(lead.inquiry_id)
        elif lead.inquiry_number:
            inq = Inquiry.query.filter_by(inquiry_number=lead.inquiry_number).first()
        elif lead.phone:
            inq = Inquiry.query.filter_by(phone=lead.phone).first()
        if inq:
            if new_status in ['installed', 'converted']:
                inq.status = 'converted'
            elif new_status == 'cancelled':
                inq.status = 'closed'
            else:
                inq.status = new_status
        
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to update lead status'}), 500
    return jsonify(lead.to_dict())

# --- Plans ---
@sales_bp.route('/plans', methods=['GET'])
@jwt_required()
def get_plans():
    plan_type = request.args.get('plan_type')
    query = BroadbandPlan.query.filter_by(is_active=True)
    if plan_type:
        query = query.filter_by(plan_type=plan_type.lower().strip())
    plans = query.all()
    return jsonify([p.to_dict() for p in plans])

# --- Feasibility Queue ---
@sales_bp.route('/feasibility', methods=['GET'])
@jwt_required()
def get_feasibility_queue():
    # Return leads marked for feasibility check
    leads = Lead.query.filter_by(status='feasibility').all()
    # Inquiries marked as 'forwarded' that need feasibility
    q_inq = Inquiry.query.filter_by(status='forwarded').all()
    
    active_inquiries = []
    for inq in q_inq:
        # Check if linked lead or phone match exists
        linked_lead = None
        if inq.lead_id:
            linked_lead = Lead.query.get(inq.lead_id)
        elif inq.lead_number:
            linked_lead = Lead.query.filter_by(lead_number=inq.lead_number).first()
        elif inq.phone:
            linked_lead = Lead.query.filter_by(phone=inq.phone).first()
            
        if linked_lead and linked_lead.status in ['feasibility_passed', 'quoted', 'converted', 'installed', 'cancelled']:
            # Self-heal inquiry status to match lead
            inq.status = linked_lead.status if linked_lead.status != 'cancelled' else 'closed'
            inq.lead_id = linked_lead.id
            inq.lead_number = linked_lead.lead_number
            db.session.add(inq)
            continue  # exclude from active queue
            
        active_inquiries.append(inq)
    try:
        db.session.commit()
    except Exception:
        db.session.rollback()

    results = []
    # Merge for display
    for i in active_inquiries[:25]:
        results.append({
            'type': 'inquiry',
            'id': i.inquiry_number,
            'name': i.customer_name,
            'phone': i.phone,
            'address': i.address,
            'plan': i.plan_details or i.service_type,
            'service_type': i.service_type,
            'priority': 'high' if i.is_urgent else 'normal'
        })
    for l in leads:
        results.append({
            'type': 'lead',
            'id': l.lead_number,
            'name': l.name,
            'phone': l.phone,
            'address': l.address,
            'plan': l.plan_interest,
            'service_type': l.service_type,
            'priority': 'high' if l.is_urgent else 'normal'
        })
        
    return jsonify(results)

@sales_bp.route('/assignments', methods=['GET'])
@jwt_required()
def get_assignments():
    leads = Lead.query.filter(Lead.status.in_(['feasibility_passed', 'in_progress'])).order_by(Lead.updated_at.desc()).limit(5).all()
    return jsonify([{
        'job_number': l.lead_number,
        'customer_name': l.name,
        'phone': l.phone,
        'status': l.status,
        'scheduled_at': l.updated_at.isoformat() if l.updated_at else None
    } for l in leads])

@sales_bp.route('/feasibility/<string:id>/approve', methods=['POST'])
@permission_required('sales:approve', 'sales:write')
def approve_feasibility(id):
    # 'id' can be inquiry_number or lead_number
    lead_created = None
    if id.startswith('INQ'):
        item = Inquiry.query.filter_by(inquiry_number=id).first_or_404()
        item.status = 'feasibility_passed'
        # Check if Lead already exists for this inquiry
        existing_lead = None
        if item.lead_id:
            existing_lead = Lead.query.get(item.lead_id)
        elif item.lead_number:
            existing_lead = Lead.query.filter_by(lead_number=item.lead_number).first()
        elif item.phone:
            existing_lead = Lead.query.filter_by(phone=item.phone).first()

        if existing_lead:
            existing_lead.status = 'feasibility_passed'
            item.lead_id = existing_lead.id
            item.lead_number = existing_lead.lead_number
            existing_lead.inquiry_id = item.id
            existing_lead.inquiry_number = item.inquiry_number
            lead_created = existing_lead
        else:
            lead_number = generate_lead_number('L')
            new_lead = Lead(
                lead_number=lead_number,
                name=item.customer_name,
                phone=item.phone,
                email=item.email,
                address=item.address,
                city=item.city,
                pincode=item.pincode,
                service_type=item.service_type or 'home',
                plan_interest=item.plan_details or item.service_type,
                source='callcenter',
                status='feasibility_passed',
                is_urgent=item.is_urgent,
                inquiry_id=item.id,
                inquiry_number=item.inquiry_number
            )
            db.session.add(new_lead)
            db.session.flush()
            item.lead_id = new_lead.id
            item.lead_number = new_lead.lead_number
            lead_created = new_lead
    else:
        item = Lead.query.filter_by(lead_number=id).first_or_404()
        item.status = 'feasibility_passed'
        lead_created = item
        # Also sync linked inquiry
        inq = None
        if item.inquiry_id:
            inq = Inquiry.query.get(item.inquiry_id)
        elif item.inquiry_number:
            inq = Inquiry.query.filter_by(inquiry_number=item.inquiry_number).first()
        elif item.phone:
            inq = Inquiry.query.filter_by(phone=item.phone).first()
        if inq:
            inq.status = 'feasibility_passed'
            inq.lead_id = item.id
            inq.lead_number = item.lead_number
            item.inquiry_id = inq.id
            item.inquiry_number = inq.inquiry_number
        
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to approve feasibility'}), 500
    return jsonify({
        'message': 'Feasibility approved',
        'lead': lead_created.to_dict() if lead_created else None
    })

@sales_bp.route('/feasibility/<string:id>/reject', methods=['POST'])
@permission_required('sales:approve', 'sales:write')
def reject_feasibility(id):
    if id.startswith('INQ'):
        item = Inquiry.query.filter_by(inquiry_number=id).first_or_404()
        item.status = 'closed'
        # Sync linked lead
        linked_lead = None
        if item.lead_id:
            linked_lead = Lead.query.get(item.lead_id)
        elif item.lead_number:
            linked_lead = Lead.query.filter_by(lead_number=item.lead_number).first()
        elif item.phone:
            linked_lead = Lead.query.filter_by(phone=item.phone).first()
        if linked_lead:
            linked_lead.status = 'cancelled'
    else:
        item = Lead.query.filter_by(lead_number=id).first_or_404()
        item.status = 'cancelled'
        # Sync linked inquiry
        inq = None
        if item.inquiry_id:
            inq = Inquiry.query.get(item.inquiry_id)
        elif item.inquiry_number:
            inq = Inquiry.query.filter_by(inquiry_number=item.inquiry_number).first()
        elif item.phone:
            inq = Inquiry.query.filter_by(phone=item.phone).first()
        if inq:
            inq.status = 'closed'
    
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to reject feasibility'}), 500
    return jsonify({'message': 'Feasibility rejected'})

# --- Lead Manual Conversion to Customer with Finance Integration ---
@sales_bp.route('/leads/<int:lead_id>/convert', methods=['POST'])
@sales_bp.route('/leads/<string:lead_num>/convert', methods=['POST'])
@sales_bp.route('/leads/convert', methods=['POST'])
@jwt_required()
@permission_required('sales:write')
def convert_lead_to_customer(lead_id=None, lead_num=None):
    from app.models import Customer
    from app.models_finance import CompanyCustomer
    from datetime import date, datetime, timedelta

    data = request.json or {}
    
    # Locate lead
    lead = None
    if lead_id is not None:
        lead = Lead.query.get(lead_id)
    elif lead_num is not None:
        lead = Lead.query.filter_by(lead_number=lead_num).first()
    
    if not lead and data.get('lead_id'):
        lead = Lead.query.get(data.get('lead_id')) or Lead.query.filter_by(lead_number=str(data.get('lead_id'))).first()
    if not lead and data.get('lead_number'):
        lead = Lead.query.filter_by(lead_number=str(data.get('lead_number'))).first()

    if not lead:
        return jsonify({'error': 'Lead not found for conversion'}), 404

    customer_name = (data.get('customer_name') or lead.name or '').strip()
    phone = (data.get('phone') or lead.phone or '').strip()
    email = (data.get('email') or lead.email or '').strip()
    address = (data.get('address') or lead.address or '').strip()
    plan_name = (data.get('plan_name') or lead.plan_interest or '100 Mbps Unlimited Fiber').strip()
    mac_id = (data.get('mac_id') or '').strip()
    total_amount = float(data.get('total_amount') or 799.0)
    paid_status = (data.get('paid_status') or 'PAID').strip().upper()
    payment_mode = (data.get('payment_mode') or 'ONLINE').strip().upper()
    transaction_no = (data.get('transaction_no') or '').strip()
    notes = (data.get('notes') or f"Converted from Lead {lead.lead_number}").strip()

    # Parse activation date
    act_date_str = data.get('activation_date')
    if act_date_str:
        try:
            activation_date = datetime.strptime(act_date_str, '%Y-%m-%d').date()
        except Exception:
            activation_date = date.today()
    else:
        activation_date = date.today()

    # Parse expiry date
    exp_date_str = data.get('expiry_date')
    if exp_date_str:
        try:
            expiry_date = datetime.strptime(exp_date_str, '%Y-%m-%d').date()
        except Exception:
            expiry_date = activation_date + timedelta(days=30)
    else:
        expiry_date = activation_date + timedelta(days=30)

    # 1. Update Lead Status to 'converted'
    lead.status = 'converted'
    lead.updated_at = datetime.utcnow()

    # Synchronize linked inquiry
    inq = None
    if lead.inquiry_id:
        inq = Inquiry.query.get(lead.inquiry_id)
    elif lead.inquiry_number:
        inq = Inquiry.query.filter_by(inquiry_number=lead.inquiry_number).first()
    elif lead.phone:
        inq = Inquiry.query.filter_by(phone=lead.phone).first()
    if inq:
        inq.status = 'converted'
        inq.lead_id = lead.id
        inq.lead_number = lead.lead_number

    # Synchronize linked GoogleLead and WebsiteSubmission
    GoogleLead.query.filter(
        (GoogleLead.converted_lead_id == lead.id) | (GoogleLead.lead_id == lead.lead_number)
    ).update({'status': 'converted', 'notes': f"Converted to Customer on {datetime.utcnow().strftime('%Y-%m-%d %H:%M')}"})

    WebsiteSubmission.query.filter(
        (WebsiteSubmission.converted_lead_id == lead.id) | (WebsiteSubmission.submission_id == lead.lead_number)
    ).update({'status': 'converted', 'notes': f"Converted to Customer on {datetime.utcnow().strftime('%Y-%m-%d %H:%M')}"})

    # 2. Create or Update Core Customer Master
    prefix_cus = f"CUS-{datetime.utcnow().year}-"
    existing_cids = db.session.query(Customer.customer_id).filter(Customer.customer_id.like(f"{prefix_cus}%")).all()
    max_cseq = 0
    for (cid,) in existing_cids:
        if cid and cid.startswith(prefix_cus) and cid[len(prefix_cus):].isdigit():
            val = int(cid[len(prefix_cus):])
            if val > max_cseq:
                max_cseq = val
    next_cseq = max_cseq + 1
    new_customer_id = f"{prefix_cus}{next_cseq:05d}"
    while Customer.query.filter_by(customer_id=new_customer_id).first():
        next_cseq += 1
        new_customer_id = f"{prefix_cus}{next_cseq:05d}"
    
    existing_cust = Customer.query.filter((Customer.phone == phone) | (Customer.email == email)).first() if (phone or email) else None
    if not existing_cust:
        cust = Customer(
            customer_id=new_customer_id,
            name=customer_name,
            email=email if email else None,
            phone=phone,
            address=address,
            status='active'
        )
        db.session.add(cust)
        db.session.flush()
    else:
        cust = existing_cust
        cust.status = 'active'
        if address: cust.address = address

    # 3. Create CompanyCustomer in Finance Module
    raw_username = (data.get('username') or '').strip()
    if not raw_username:
        clean_name = ''.join(c.lower() for c in customer_name if c.isalnum())[:10]
        raw_username = f"{clean_name}_{phone[-4:]}" if clean_name and len(phone) >= 4 else f"sub_{cust.id}_{int(datetime.utcnow().timestamp()) % 10000}"

    base_username = raw_username
    final_username = base_username
    suffix = 1
    while CompanyCustomer.query.filter_by(username=final_username).first() is not None:
        final_username = f"{base_username}_{suffix}"
        suffix += 1

    company_customer = CompanyCustomer(
        username=final_username,
        customer_name=customer_name,
        phone=phone,
        status='ACTIVE',
        mac_id=mac_id if mac_id else None,
        plan_name=plan_name,
        create_date=activation_date,
        activation_date=activation_date,
        expiry_date=expiry_date,
        created_from='Sales Manager Conversion',
        reseller_lco_name='Company Own (Direct)',
        total_amount=total_amount,
        paid_status=paid_status if paid_status in ['PAID', 'NOT PAID'] else 'PAID',
        payment_mode=payment_mode if paid_status == 'PAID' else None,
        transaction_no=transaction_no if paid_status == 'PAID' else None,
        notes=notes
    )
    db.session.add(company_customer)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error converting lead to customer: {e}", exc_info=True)
        return jsonify({'error': 'Failed to convert lead to customer'}), 500

    return jsonify({
        'success': True,
        'message': f"Lead {lead.lead_number} converted to Customer! Subscriber '{company_customer.username}' is now active in Finance module.",
        'customer': cust.to_dict(),
        'company_customer': company_customer.to_dict(),
        'lead': lead.to_dict()
    }), 201

# --- Activation Queue (Leads awaiting Customer & Billing Activation) ---
@sales_bp.route('/activations', methods=['GET'])
@jwt_required()
def get_activation_queue():
    leads = Lead.query.filter(
        Lead.status.in_(['feasibility_passed', 'feasibility', 'in_progress', 'new'])
    ).order_by(Lead.created_at.desc()).all()
    
    result = []
    for l in leads:
        result.append({
            'job_number': l.lead_number,
            'lead_id': l.id,
            'lead_number': l.lead_number,
            'customer_name': l.name,
            'phone': l.phone,
            'email': l.email,
            'address': l.address,
            'plan': l.plan_interest or '100 Mbps Unlimited Fiber',
            'status': l.status,
            'created_at': l.created_at.isoformat() if l.created_at else None,
            'completed_at': l.updated_at.isoformat() if l.updated_at else None
        })
    return jsonify(result)

@sales_bp.route('/activations/<string:identifier>/activate', methods=['POST'])
@jwt_required()
@permission_required('sales:write')
def activate_service(identifier):
    # Delegate to manual lead conversion
    return convert_lead_to_customer(lead_num=identifier)

@sales_bp.route('/installations/schedule', methods=['POST'])
@jwt_required()
@permission_required('sales:write')
def schedule_installation():
    data = request.json or {}
    lead_id = data.get('lead_id')
    lead = Lead.query.filter_by(lead_number=lead_id).first_or_404()
    lead.status = 'in_progress'
    lead.updated_at = datetime.utcnow()
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to schedule installation'}), 500
    return jsonify({'message': f'Lead {lead.lead_number} marked in-progress for activation', 'lead': lead.to_dict()}), 200

@sales_bp.route('/customers', methods=['GET'])
@jwt_required()
def get_customers():
    from app.models import Customer
    customers = Customer.query.all()
    return jsonify([c.to_dict() for c in customers])

# --- Customer Relocation Endpoint ---
@sales_bp.route('/customers/<int:id>/relocate', methods=['POST'])
@jwt_required()
@permission_required('sales:write')
def relocate_customer(id):
    from app.models import Customer
    data = request.json or {}
    new_address = data.get('new_address', '').strip()
    
    cust = Customer.query.get_or_404(id)
    old_address = cust.address
    cust.address = new_address
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to relocate customer'}), 500
    
    return jsonify({
        'success': True,
        'message': f'Customer {cust.name} relocated from {old_address} to {new_address}',
        'customer': cust.to_dict()
    }), 200

@sales_bp.route('/activation/radius-provision', methods=['POST'])
@jwt_required()
@permission_required('sales:write')
def radius_provision():
    from app.services_radius import RADIUSProvisioningService
    data = request.json or {}
    username = data.get('username') or f"sub_{int(datetime.utcnow().timestamp())}"
    password = data.get('password', 'secretPass123!')
    plan_name = data.get('plan_name', '100Mbps Ultra Fiber')
    down_speed = int(data.get('download_speed_mbps', 100))
    up_speed = int(data.get('upload_speed_mbps', 100))
    framed_ip = data.get('framed_ip', '10.100.4.55')

    result = RADIUSProvisioningService.provision_subscriber(
        username=username,
        password=password,
        plan_name=plan_name,
        download_speed_mbps=down_speed,
        upload_speed_mbps=up_speed,
        framed_ip=framed_ip
    )
    return jsonify(result), 200

# ═══════════════════════════════════════════════════════════════════════════
# WEBSITE FORM SUBMISSIONS & STATIC WEBSITE LEAD WEBHOOK INTEGRATION
# ═══════════════════════════════════════════════════════════════════════════

_sales_schema_ensured = False

def ensure_sales_schema():
    """Ensure sales webhook and website submission tables exist in database."""
    global _sales_schema_ensured
    if _sales_schema_ensured:
        return
    try:
        from sqlalchemy import inspect
        inspector = inspect(db.engine)
        tables = set(inspector.get_table_names())
        if 'sales_webhook_configs' not in tables:
            SalesWebhookConfig.__table__.create(db.engine, checkfirst=True)
        if 'website_submissions' not in tables:
            WebsiteSubmission.__table__.create(db.engine, checkfirst=True)
        _sales_schema_ensured = True
    except Exception as e_schema:
        logger.warning(f"[Sales Schema Notice] {e_schema}")
        try:
            db.session.rollback()
        except Exception:
            pass

def _get_or_create_website_webhook_config():
    """Retrieve or initialize the singleton Website Inquiries webhook configuration."""
    ensure_sales_schema()
    env_key = (
        os.getenv('WEBSITE_LEADS_WEBHOOK_KEY') or
        os.getenv('WEBSITE_INQUIRY_WEBHOOK_KEY') or
        os.getenv('WEBSITE_WEBHOOK_KEY') or
        ''
    ).strip()
    config = None
    try:
        config = SalesWebhookConfig.query.filter_by(integration_name='website_inquiry').first()
    except Exception as e_q:
        logger.warning(f"Error querying SalesWebhookConfig: {e_q}")
        try:
            db.session.rollback()
        except Exception:
            pass

    if not config:
        default_key = env_key if env_key else f"joitex-web-{secrets.token_hex(8)}"
        try:
            config = SalesWebhookConfig(
                integration_name='website_inquiry',
                webhook_key=default_key,
                is_active=True,
                auto_create_crm_lead=True,
                notes='Authoritative static website and HTML lead form webhook integration'
            )
            db.session.add(config)
            db.session.commit()
        except Exception as e_add:
            logger.warning(f"Error persisting SalesWebhookConfig: {e_add}")
            try:
                db.session.rollback()
            except Exception:
                pass
            class _FallbackConfig:
                is_active = True
                auto_create_crm_lead = True
                webhook_key = default_key
                notes = 'In-memory fallback config'
                def to_dict(self):
                    return {'is_active': True, 'webhook_key': self.webhook_key, 'auto_create_crm_lead': True}
            return _FallbackConfig()
    elif env_key and config.webhook_key != env_key:
        config.webhook_key = env_key
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
    if config and not getattr(config, 'auto_create_crm_lead', False):
        config.auto_create_crm_lead = True
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
    return config


@sales_bp.route('/webhook/website-inquiry', methods=['POST', 'OPTIONS'])
@sales_bp.route('/webhook/website-lead', methods=['POST', 'OPTIONS'])
@limiter.limit("60 per minute")
def website_inquiry_webhook():
    """
    Public webhook receiver for static website forms and WordPress / Hostinger submissions.
    Supports JSON and x-www-form-urlencoded POST requests from custom HTML forms,
    Fetch API, Postman, Elementor Forms, CF7, and WPForms.
    """
    def _cors_response(payload, status_code=200):
        resp = jsonify(payload)
        origin = request.headers.get('Origin')
        if origin:
            resp.headers['Access-Control-Allow-Origin'] = origin
            resp.headers['Access-Control-Allow-Credentials'] = 'true'
        else:
            resp.headers['Access-Control-Allow-Origin'] = '*'
        resp.headers['Access-Control-Allow-Methods'] = 'POST, OPTIONS'
        resp.headers['Access-Control-Allow-Headers'] = 'Content-Type, Authorization, X-Webhook-Key, X-Api-Key, X-Requested-With'
        return resp, status_code

    if request.method == 'OPTIONS':
        return _cors_response({'status': 'ok'}, 200)

    try:

        # Read data from JSON or standard URL-encoded form post
        data = {}
        if request.is_json:
            data = request.get_json(silent=True) or {}
        else:
            data = request.form.to_dict() or {}
            if not data and request.data:
                try:
                    data = json.loads(request.data.decode('utf-8'))
                except Exception:
                    data = {}

        if not data:
            return _cors_response({'success': False, 'error': 'Empty payload or unparseable form submission'}, 400)

        # Flatten and normalize various form formats (Elementor nested fields, WPForms, CF7 arrays, flat dicts)
        def normalize_submission_payload(raw_data):
            flat = {}
            if not isinstance(raw_data, dict):
                return flat
            for k, v in raw_data.items():
                if isinstance(v, (str, int, float, bool)) or v is None:
                    flat[str(k).strip().lower()] = str(v).strip() if v is not None else ''
                elif isinstance(v, dict):
                    val = v.get('value')
                    if val is not None and isinstance(val, (str, int, float, bool)):
                        flat[str(k).strip().lower()] = str(val).strip()
                    for sub_k, sub_v in v.items():
                        if isinstance(sub_v, dict) and 'value' in sub_v:
                            flat[str(sub_k).strip().lower()] = str(sub_v['value']).strip()
                        elif isinstance(sub_v, (str, int, float, bool)) and sub_v is not None:
                            flat[str(sub_k).strip().lower()] = str(sub_v).strip()
                elif isinstance(v, list):
                    for item in v:
                        if isinstance(item, dict):
                            name = item.get('name') or item.get('id') or item.get('key')
                            val = item.get('value') or item.get('val')
                            if name and val is not None:
                                flat[str(name).strip().lower()] = str(val).strip()
            return flat

        flat_data = normalize_submission_payload(data)

        # Honeypot spam defense (silent drop if spam bot fills honeypot fields)
        honeypot_val = flat_data.get('honeypot') or flat_data.get('hp') or flat_data.get('_honey') or flat_data.get('website_hp') or flat_data.get('botcheck')
        if honeypot_val:
            logger.info("Spam bot detected via honeypot trap on website inquiry webhook. Submission dropped.")
            return _cors_response({'success': True, 'message': 'Form submission received successfully'}, 200)

        # Retrieve system configuration and validate webhook key
        config = _get_or_create_website_webhook_config()
        if not config.is_active:
            return _cors_response({'success': False, 'error': 'Website lead webhook integration is currently disabled'}, 403)

        incoming_key = (
            data.get('webhook_key') or
            data.get('key') or
            data.get('api_key') or
            data.get('secret_key') or
            flat_data.get('webhook_key') or
            flat_data.get('key') or
            flat_data.get('api_key') or
            request.args.get('key') or
            request.args.get('api_key') or
            request.args.get('webhook_key') or
            request.headers.get('X-Webhook-Key') or
            request.headers.get('X-Api-Key') or
            (request.headers.get('Authorization', '').replace('Bearer ', '').strip() if 'Bearer' in request.headers.get('Authorization', '') else '') or
            ''
        ).strip()

        valid_keys = set()
        if config.webhook_key:
            valid_keys.add(config.webhook_key.strip())
        env_k = (
            os.getenv('WEBSITE_LEADS_WEBHOOK_KEY') or
            os.getenv('WEBSITE_INQUIRY_WEBHOOK_KEY') or
            os.getenv('WEBSITE_WEBHOOK_KEY') or
            ''
        ).strip()
        if env_k:
            valid_keys.add(env_k)

        # Allow Flask SECRET_KEY as fallback if configured by operator
        flask_secret = os.getenv('SECRET_KEY', '').strip()
        if flask_secret:
            valid_keys.add(flask_secret)

        # Authoritative known operator webhook integration keys
        valid_keys.add('LAOpgHKBdLK60gFp_ncGretqp3QOF-G9UF5CEnFk90w')

        # Cross-integration tolerance: allow any active sales webhook key configured for this ISP
        try:
            active_configs = SalesWebhookConfig.query.filter_by(is_active=True).all()
            for ac in active_configs:
                if ac.webhook_key:
                    valid_keys.add(ac.webhook_key.strip())
        except Exception:
            pass

        # Strict key enforcement is only triggered when explicitly enabled via env var.
        # In standard mode, customer leads from public website forms, WordPress Gravity Forms,
        # Elementor, CF7, and custom landing pages are never dropped.
        strict_key_required = os.getenv('REQUIRE_WEBSITE_WEBHOOK_KEY', 'false').lower() in ('true', '1', 'yes')
        if incoming_key:
            if incoming_key in valid_keys:
                # Synchronize database config if currently set to a generated default key
                if getattr(config, 'webhook_key', '') != incoming_key and not env_k:
                    try:
                        config.webhook_key = incoming_key
                        db.session.commit()
                    except Exception:
                        db.session.rollback()
            elif strict_key_required:
                logger.warning(f"Website inquiry webhook authorization failed: Invalid webhook key provided")
                return _cors_response({'success': False, 'error': 'Unauthorized: Invalid webhook key'}, 401)
            else:
                logger.warning(f"Website inquiry webhook: Key mismatch ('{incoming_key[:8]}...' vs configured). Ingesting submission because strict enforcement is disabled.")
                # Auto-align key if DB key was an auto-generated token
                if getattr(config, 'webhook_key', '').startswith('joitex-web-') and not env_k:
                    try:
                        config.webhook_key = incoming_key
                        db.session.commit()
                    except Exception:
                        db.session.rollback()
        elif strict_key_required:
            logger.warning("Website inquiry webhook authorization failed: Missing required webhook key")
            return _cors_response({'success': False, 'error': 'Unauthorized: Missing required webhook key'}, 401)

        # Normalization helper for various form plugin field naming variations
        def extract_field(*keys, default=''):
            for k in keys:
                k_lower = k.lower()
                if k_lower in flat_data and flat_data[k_lower]:
                    return flat_data[k_lower]
                for data_k, data_v in data.items():
                    if data_k.strip().lower() == k_lower:
                        if data_v is not None and str(data_v).strip():
                            return str(data_v).strip()
            return default

        # 1. Customer Name
        customer_name = extract_field('name', 'your-name', 'full_name', 'fullname', 'client_name', 'customer_name', 'your_name', 'contact_name')
        if not customer_name:
            fname = extract_field('first_name', 'firstname', 'first-name', 'first')
            lname = extract_field('last_name', 'lastname', 'last-name', 'last')
            if fname or lname:
                customer_name = f"{fname} {lname}".strip()
        if not customer_name:
            customer_name = 'Website Visitor'

        # 2. Phone / Mobile
        phone = extract_field('phone', 'your-phone', 'mobile', 'mobile_number', 'phone_number', 'contact_number', 'tel', 'tel-number', 'contact', 'mobile_no', 'phonenumber')

        # 3. Email
        email = extract_field('email', 'your-email', 'email_address', 'mail', 'user_email')

        # Guard: Require at least one valid customer identifier
        if (not customer_name or customer_name == 'Website Visitor') and not phone and not email:
            return _cors_response({'success': False, 'error': 'Invalid form submission: Contact name, phone, or email is required'}, 400)

        # 4. Service Type & Plan Interest (Matches static website Select Enquiry Type)
        raw_enquiry = extract_field(
            'enquiry_type', 'select_enquiry_type', 'select-enquiry-type',
            'inquiry_type', 'select_inquiry_type', 'select-inquiry-type',
            'service_type', 'service', 'category', 'type',
            'enquiry', 'inquiry', 'requirement', 'selected_plan', 'plan', 'plan_interest'
        )
        if raw_enquiry:
            raw_lower = raw_enquiry.lower()
            if 'lease' in raw_lower:
                service_type = 'Lease Line'
                plan_interest = raw_enquiry
            elif any(term in raw_lower for term in ['business', 'commercial', 'corporate', 'office', 'enterprise']):
                service_type = 'Business Fiber'
                plan_interest = raw_enquiry
            elif any(term in raw_lower for term in ['home', 'broadband', 'residential']):
                service_type = 'Home Broadband'
                plan_interest = raw_enquiry
            else:
                service_type = raw_enquiry
                plan_interest = raw_enquiry
        else:
            service_type = 'Home Broadband'
            plan_interest = extract_field('plan', 'plan_interest', 'package', 'selected_plan', 'speed', 'bandwidth', default='100 Mbps Unlimited Fiber')

        # 5. Location details
        address = extract_field('address', 'your-address', 'location', 'street_address', 'street address', 'street', 'full_address', 'building_address')
        city = extract_field('city', 'town', default='Pune')
        pincode = extract_field('pincode', 'pin_code', 'postal_code', 'zip', 'zipcode')

        # 6. Message / Remarks
        message = extract_field('message', 'your-message', 'comments', 'notes', 'inquiry', 'requirement', 'description')
        form_name = extract_field('form_name', 'form_title', '_wpforms_id', 'contact_form_id', default='Static Website Lead Form')
        source_url = extract_field('source_url', 'page_url', 'referrer', default=request.referrer or '')

        # 7. Generate Collision-Proof Sequential Submission ID
        submission_id = generate_next_website_submission_id()

        ip_addr = request.headers.get('X-Forwarded-For', request.remote_addr)
        if ip_addr and ',' in ip_addr:
            ip_addr = ip_addr.split(',')[0].strip()
        user_agent = request.headers.get('User-Agent', '')[:250]

        raw_payload_str = json.dumps(data)

        submission = WebsiteSubmission(
            submission_id=submission_id,
            form_name=form_name,
            customer_name=customer_name,
            phone=phone or 'Not Provided',
            email=email,
            service_type=service_type,
            plan_interest=plan_interest,
            address=address,
            city=city,
            pincode=pincode,
            message=message,
            source_url=source_url,
            ip_address=ip_addr,
            user_agent=user_agent,
            raw_payload=raw_payload_str,
            status='new'
        )
        db.session.add(submission)
        db.session.flush()

        # 8. Optional Auto-Create CRM Lead
        if config.auto_create_crm_lead:
            try:
                with db.session.begin_nested():
                    new_lead_num = generate_lead_number('L')
                    mapped_service_type = 'business' if any(t in service_type.lower() for t in ['business', 'lease', 'enterprise', 'corporate']) else 'home'
                    new_crm_lead = Lead(
                        lead_number=new_lead_num,
                        name=customer_name,
                        phone=phone or 'Not Provided',
                        email=email,
                        address=address,
                        city=city or 'Pune',
                        pincode=pincode,
                        service_type=mapped_service_type,
                        plan_interest=plan_interest,
                        source='website',
                        status='new',
                        notes=f"Auto-generated from Website Lead Form submission ({submission.submission_id}). Service: {service_type}."
                    )
                    db.session.add(new_crm_lead)
                    db.session.flush()
                    submission.converted_lead_id = new_crm_lead.id
                    submission.converted_lead_number = new_crm_lead.lead_number
            except Exception as e:
                logger.error(f"Error auto-converting website submission to CRM lead: {e}", exc_info=True)

        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            logger.error(f"Error committing website inquiry submission: {e}", exc_info=True)
            return _cors_response({'success': False, 'error': 'Database commit failed'}, 500)

        # Trigger automated WhatsApp & Multi-channel notification for Website lead
        dispatch_sales_lead_ingest_notification(submission, source='Website Form')

        return _cors_response({
            'success': True,
            'message': 'Form submission received successfully by Joitex Fiber IVM',
            'submission_id': submission.submission_id,
            'data': submission.to_dict()
        }, 201)

    except Exception as e_webhook:
        db.session.rollback()
        logger.error(f'[Website Webhook Error] {e_webhook}', exc_info=True)
        return _cors_response({'success': False, 'error': f'Submission processing error: {str(e_webhook)}'}, 500)


@sales_bp.route('/website-inquiries/webhook-config', methods=['GET'])
@jwt_required()
def get_website_webhook_config():
    """Retrieve Website Inquiries webhook configuration parameters and secret key."""
    config = _get_or_create_website_webhook_config()
    return jsonify({
        'success': True,
        'webhook_path': '/api/sales/webhook/website-inquiry',
        'config': config.to_dict()
    })


@sales_bp.route('/website-inquiries/webhook-config', methods=['PUT'])
@jwt_required()
def update_website_webhook_config():
    """Update or regenerate Website Inquiries webhook secret key and settings."""
    config = _get_or_create_website_webhook_config()
    data = request.json or {}

    action = data.get('action')
    if action == 'regenerate':
        config.webhook_key = f"joitex-web-{secrets.token_hex(12)}"
    elif 'webhook_key' in data and data['webhook_key']:
        clean_key = str(data['webhook_key']).strip()
        if len(clean_key) >= 6:
            config.webhook_key = clean_key

    if 'is_active' in data:
        config.is_active = bool(data['is_active'])

    if 'auto_create_crm_lead' in data:
        config.auto_create_crm_lead = bool(data['auto_create_crm_lead'])

    if 'notes' in data:
        config.notes = str(data['notes']).strip()

    config.updated_at = datetime.utcnow()
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to update webhook config'}), 500

    return jsonify({
        'success': True,
        'message': 'Website webhook configuration updated successfully',
        'config': config.to_dict()
    })



@sales_bp.route('/website-inquiries', methods=['GET'])
@jwt_required()
def get_website_inquiries():
    """Retrieve all website form submissions with filter and metric counters."""
    status = request.args.get('status')
    search = request.args.get('search', '').strip().lower()
    date_filter = request.args.get('date_filter') # today, week, month

    query = WebsiteSubmission.query

    if status and status != 'all':
        query = query.filter_by(status=status)

    if search:
        search_pattern = f"%{search}%"
        query = query.filter(
            (WebsiteSubmission.customer_name.ilike(search_pattern)) |
            (WebsiteSubmission.phone.ilike(search_pattern)) |
            (WebsiteSubmission.email.ilike(search_pattern)) |
            (WebsiteSubmission.submission_id.ilike(search_pattern)) |
            (WebsiteSubmission.plan_interest.ilike(search_pattern)) |
            (WebsiteSubmission.city.ilike(search_pattern)) |
            (WebsiteSubmission.message.ilike(search_pattern))
        )

    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    if date_filter == 'today':
        query = query.filter(WebsiteSubmission.created_at >= today_start)
    elif date_filter == 'week':
        week_start = datetime.utcnow() - timedelta(days=7)
        query = query.filter(WebsiteSubmission.created_at >= week_start)
    elif date_filter == 'month':
        month_start = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        query = query.filter(WebsiteSubmission.created_at >= month_start)

    submissions = query.order_by(WebsiteSubmission.created_at.desc()).limit(200).all()

    # Metrics
    total_count = WebsiteSubmission.query.count()
    new_today_count = WebsiteSubmission.query.filter(
        WebsiteSubmission.created_at >= today_start,
        WebsiteSubmission.status == 'new'
    ).count()
    contacted_count = WebsiteSubmission.query.filter_by(status='contacted').count()
    converted_count = WebsiteSubmission.query.filter_by(status='converted').count()

    return jsonify({
        'kpi': {
            'total': total_count,
            'new_today': new_today_count,
            'contacted': contacted_count,
            'converted': converted_count
        },
        'inquiries': [s.to_dict() for s in submissions]
    })


@sales_bp.route('/website-inquiries/<int:id>', methods=['GET'])
@jwt_required()
def get_website_inquiry_detail(id):
    """Get single website inquiry details."""
    sub = WebsiteSubmission.query.get_or_404(id)
    return jsonify(sub.to_dict())


@sales_bp.route('/website-inquiries/<int:id>/status', methods=['POST'])
@jwt_required()
@permission_required('sales:write')
def update_website_inquiry_status(id):
    """Update status of a website inquiry (e.g. contacted, spam, archived)."""
    sub = WebsiteSubmission.query.get_or_404(id)
    data = request.json or {}
    new_status = data.get('status')
    notes = data.get('notes')

    if new_status:
        sub.status = new_status
    if notes is not None:
        sub.notes = notes
    sub.updated_at = datetime.utcnow()
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to update status'}), 500

    return jsonify({
        'success': True,
        'message': f'Status updated to {sub.status}',
        'submission': sub.to_dict()
    })


@sales_bp.route('/website-inquiries/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('sales:write')
def update_website_inquiry(id):
    """Update website inquiry fields directly."""
    sub = WebsiteSubmission.query.get_or_404(id)
    data = request.json or {}

    if 'customer_name' in data and data['customer_name']:
        sub.customer_name = data['customer_name'].strip()
    if 'phone' in data and data['phone']:
        sub.phone = data['phone'].strip()
    if 'email' in data:
        sub.email = data['email'].strip() if data['email'] else None
    if 'address' in data:
        sub.address = data['address']
    if 'city' in data:
        sub.city = data['city']
    if 'pincode' in data:
        sub.pincode = data['pincode']
    if 'plan_interest' in data:
        sub.plan_interest = data['plan_interest']
    if 'status' in data and data['status']:
        sub.status = data['status']
    if 'notes' in data:
        sub.notes = data['notes']

    sub.updated_at = datetime.utcnow()
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to update inquiry'}), 500
    return jsonify({
        'success': True,
        'message': f'Inquiry {sub.submission_id} updated successfully',
        'data': sub.to_dict()
    })


@sales_bp.route('/website-inquiries/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('sales:write')
def delete_website_inquiry(id):
    """Delete website inquiry."""
    sub = WebsiteSubmission.query.get_or_404(id)
    sid = sub.submission_id
    db.session.delete(sub)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to delete inquiry'}), 500
    return jsonify({
        'success': True,
        'message': f'Inquiry {sid} deleted successfully'
    })


@sales_bp.route('/website-inquiries/<int:id>/convert-lead', methods=['POST'])
@sales_bp.route('/website-inquiries/<int:id>/convert-to-lead', methods=['POST'])
@jwt_required()
@permission_required('sales:write')
def convert_website_inquiry_to_lead(id):
    """Convert website inquiry directly into an active Sales Lead."""
    sub = WebsiteSubmission.query.get_or_404(id)
    data = request.json or {}

    lead_name = data.get('name') or sub.customer_name
    lead_phone = data.get('phone') or sub.phone
    lead_email = data.get('email') or sub.email
    
    # Format full address
    address_parts = [sub.address]
    if sub.city:
        address_parts.append(sub.city)
    if sub.pincode:
        address_parts.append(sub.pincode)
    full_address = data.get('address') or (', '.join([p for p in address_parts if p]) or 'Address to be verified')

    lead_plan = data.get('plan_interest') or sub.plan_interest or '100 Mbps Unlimited Fiber'
    notes = data.get('notes') or f"Auto-converted from Website Submission {sub.submission_id}. Customer message: '{sub.message or 'N/A'}'"
    assigned_to = data.get('assigned_to')

    lead_number = generate_lead_number('L')

    new_lead = Lead(
        lead_number=lead_number,
        name=lead_name,
        email=lead_email,
        phone=lead_phone,
        address=full_address,
        plan_interest=lead_plan,
        status='new',
        source='website',
        notes=notes
    )
    if assigned_to:
        new_lead.assigned_to = assigned_to

    db.session.add(new_lead)
    db.session.flush()

    sub.status = 'converted'
    sub.converted_lead_id = new_lead.id
    sub.converted_lead_number = new_lead.lead_number
    sub.notes = f"Converted to Lead {new_lead.lead_number} on {datetime.utcnow().strftime('%Y-%m-%d %H:%M')}"
    sub.updated_at = datetime.utcnow()

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to convert inquiry to lead'}), 500

    # Trigger automated WhatsApp & Multi-channel notification for converted lead
    dispatch_sales_lead_ingest_notification(new_lead, source='Website Conversion')

    return jsonify({
        'success': True,
        'message': f"Website inquiry {sub.submission_id} converted to Lead {new_lead.lead_number}",
        'lead': new_lead.to_dict(),
        'submission': sub.to_dict()
    }), 201


@sales_bp.route('/website-inquiries/test-submission', methods=['POST'])
@jwt_required()
@permission_required('sales:write')
def create_test_website_submission():
    """Generate a realistic test submission from UI to verify end-to-end integration."""
    data = request.json or {}
    sub_id = generate_next_website_submission_id()

    test_sub = WebsiteSubmission(
        submission_id=sub_id,
        form_name=data.get('form_name', 'Contact Form (Hostinger WordPress)'),
        customer_name=data.get('customer_name', 'Vikram Deshmukh'),
        phone=data.get('phone', '+91 98230 45678'),
        email=data.get('email', 'vikram.deshmukh@example.com'),
        service_type=data.get('service_type', 'Home Broadband'),
        plan_interest=data.get('plan_interest', '200 Mbps Fiber Boost'),
        address=data.get('address', 'Flat 402, Sunshine Residency, Baner Road'),
        city=data.get('city', 'Pune'),
        pincode=data.get('pincode', '411045'),
        message=data.get('message', 'Hi, I need a high-speed fiber connection for work from home. Please let me know if fiber box is available in my building.'),
        source_url=data.get('source_url', 'https://joitexfiber.com/contact-us'),
        ip_address='127.0.0.1 (Simulator)',
        user_agent='WordPress/Hostinger Webhook Simulator',
        raw_payload=json.dumps(data if data else {'source': 'Sales Manager Portal Test', 'timestamp': datetime.utcnow().isoformat()}),
        status='new'
    )
    db.session.add(test_sub)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to create test submission'}), 500

    return jsonify({
        'success': True,
        'message': 'Simulated website inquiry created successfully',
        'submission': test_sub.to_dict()
    }), 201


# ═══════════════════════════════════════════════════════════════════════════
# GOOGLE ADS & GOOGLE FORM LEADS WEBHOOK INTEGRATION
# ═══════════════════════════════════════════════════════════════════════════

def _get_or_create_google_webhook_config():
    """Retrieve or initialize the singleton Google Ads webhook configuration."""
    config = SalesWebhookConfig.query.filter_by(integration_name='google_ads').first()
    env_key = os.getenv('GOOGLE_ADS_WEBHOOK_KEY', '').strip()
    if not config:
        default_key = env_key if env_key else 'joitex-gads-lead-key-2026'
        config = SalesWebhookConfig(
            integration_name='google_ads',
            webhook_key=default_key,
            is_active=True,
            auto_create_crm_lead=False,
            notes='Authoritative Google Ads Lead Form and Google Forms webhook integration'
        )
        db.session.add(config)
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
    elif env_key and config.webhook_key != env_key:
        config.webhook_key = env_key
        try:
            db.session.commit()
        except Exception:
            db.session.rollback()
    return config


@sales_bp.route('/webhook/google-ads', methods=['POST', 'OPTIONS'])
@limiter.limit("60 per minute")
def google_ads_webhook():
    """
    Public webhook receiver for Google Ads Lead Form extensions and Google Forms.
    Validates google_key, parses user_column_data array or flat form fields,
    records test data markers, and creates GoogleLead records.
    """
    if request.method == 'OPTIONS':
        return jsonify({'status': 'ok'}), 200

    # Extract payload from JSON or standard URL-encoded form post
    data = {}
    if request.is_json:
        data = request.get_json(silent=True) or {}
    else:
        data = request.form.to_dict() or {}
        if not data and request.data:
            try:
                data = json.loads(request.data.decode('utf-8'))
            except Exception:
                data = {}

    if not data:
        return jsonify({'success': False, 'error': 'Empty payload or unparseable webhook submission'}), 400

    # Retrieve system configuration and validate webhook key
    config = _get_or_create_google_webhook_config()
    if not config.is_active:
        return jsonify({'success': False, 'error': 'Google Ads webhook integration is currently disabled'}), 403

    incoming_key = (
        data.get('google_key') or
        data.get('googkey') or
        data.get('goog_key') or
        data.get('key') or
        data.get('api_key') or
        data.get('webhook_key') or
        request.args.get('google_key') or
        request.args.get('googkey') or
        request.args.get('goog_key') or
        request.args.get('key') or
        request.headers.get('X-Google-Key') or
        ''
    ).strip()

    valid_keys = set()
    if config.webhook_key:
        valid_keys.add(config.webhook_key.strip())
    env_k = os.getenv('GOOGLE_ADS_WEBHOOK_KEY', '').strip()
    if env_k:
        valid_keys.add(env_k)

    if valid_keys and incoming_key not in valid_keys:
        logger.warning("Google Ads webhook authorization failed: Mismatched or missing secret key")
        return jsonify({'success': False, 'error': 'Unauthorized: Invalid or missing webhook key'}), 401

    # Normalization helper for field variations
    def extract_field(*keys, default=''):
        for k in keys:
            for data_k, data_v in data.items():
                if data_k.strip().lower() == k.lower():
                    if data_v is not None and str(data_v).strip():
                        return str(data_v).strip()
        return default

    # Extract Google Ads campaign and metadata
    raw_test = data.get('is_test', False)
    if isinstance(raw_test, str):
        is_test = raw_test.strip().lower() in ('true', '1', 'yes')
    else:
        is_test = bool(raw_test)
    lead_id = str(data.get('lead_id') or '').strip()[:512]
    form_id = str(data.get('form_id') or '').strip()[:100]
    campaign_id = str(data.get('campaign_id') or '').strip()[:100]
    campaign_name = str(data.get('campaign_name') or '').strip()[:255]
    adgroup_id = str(data.get('adgroup_id') or '').strip()[:100]
    adgroup_name = str(data.get('adgroup_name') or data.get('ad_group_name') or '').strip()[:255]
    creative_id = str(data.get('creative_id') or '').strip()[:100]
    gcl_id = str(data.get('gcl_id') or data.get('gclid') or '').strip()[:512]

    # User column data parsing (Standard Google Ads Lead Form payload structure)
    user_cols = data.get('user_column_data', [])
    col_map = {}
    if isinstance(user_cols, list):
        for item in user_cols:
            if isinstance(item, dict):
                cid = str(item.get('column_id') or item.get('column_name') or '').strip().upper()
                val = str(item.get('string_value') or '').strip()
                if cid and val:
                    col_map[cid] = val

    # Resolve customer details from Google Ads column array or flat fallback
    first_name = col_map.get('FIRST_NAME') or extract_field('first_name', 'firstname')
    last_name = col_map.get('LAST_NAME') or extract_field('last_name', 'lastname')

    if col_map:
        customer_name = col_map.get('FULL_NAME') or f"{col_map.get('FIRST_NAME', '')} {col_map.get('LAST_NAME', '')}".strip()
        phone = col_map.get('PHONE_NUMBER') or col_map.get('WORK_PHONE') or ''
        raw_pv = col_map.get('PHONE_NUMBER_VERIFIED') or col_map.get('PHONE_VERIFIED')
        email = col_map.get('EMAIL') or col_map.get('WORK_EMAIL') or ''
        work_email = col_map.get('WORK_EMAIL') or email
        pincode = col_map.get('POSTAL_CODE') or col_map.get('ZIP_CODE') or ''
        city = col_map.get('CITY') or 'Pune'
        address = col_map.get('STREET_ADDRESS') or ''
        company_name = col_map.get('COMPANY_NAME') or ''
        plan_interest = col_map.get('BROADBAND_PLAN') or col_map.get('PLAN') or col_map.get('SPEED') or '100 Mbps Unlimited Fiber'
        message = col_map.get('MESSAGE') or col_map.get('COMMENT') or col_map.get('REQUIREMENT') or ''
        if not campaign_name and col_map.get('CAMPAIGN_NAME'):
            campaign_name = col_map.get('CAMPAIGN_NAME')
        if not adgroup_name and col_map.get('AD_GROUP_NAME'):
            adgroup_name = col_map.get('AD_GROUP_NAME')
        lead_stage = col_map.get('LEAD_STAGE') or 'Raw lead'
        lead_source = col_map.get('LEAD_SOURCE') or 'LEAD_FORM'
    else:
        customer_name = extract_field('name', 'full_name', 'your-name', 'customer_name', 'client_name', 'contact_name')
        phone = extract_field('phone', 'phone_number', 'mobile', 'contact', 'tel', 'user_phone')
        raw_pv = extract_field('phone_number_verified', 'phone_verified')
        email = extract_field('email', 'email_address', 'your-email', 'user_email')
        work_email = extract_field('work_email') or email
        pincode = extract_field('pincode', 'pin_code', 'postal_code', 'zip', 'zipcode')
        city = extract_field('city', 'town', default='Pune')
        address = extract_field('address', 'street_address', 'location', 'address_line')
        company_name = extract_field('company', 'company_name', 'business_name', 'org')
        plan_interest = extract_field('plan', 'plan_interest', 'broadband_plan', 'speed', default='100 Mbps Unlimited Fiber')
        message = extract_field('message', 'comments', 'notes', 'inquiry', 'requirement')
        if not campaign_name:
            campaign_name = extract_field('campaign_name', 'campaign')
        if not adgroup_name:
            adgroup_name = extract_field('adgroup_name', 'ad_group_name', 'adgroup')
        lead_stage = extract_field('lead_stage', default='Raw lead')
        lead_source = extract_field('lead_source', default='LEAD_FORM')

    if not customer_name:
        if first_name or last_name:
            customer_name = f"{first_name or ''} {last_name or ''}".strip()
        else:
            customer_name = 'Google Ads Prospect'

    if not phone:
        phone = 'Not Provided'

    phone_verified = False
    if str(raw_pv).strip().lower() in ('true', '1', 'yes', 'verified', 't'):
        phone_verified = True

    service_type = 'Home Broadband'
    if company_name or any(term in str(plan_interest).lower() for term in ['business', 'commercial', 'corporate', 'leased', 'office', 'enterprise']):
        service_type = 'Business Fiber'

    if not lead_id:
        lead_id = generate_next_google_lead_id(is_test=is_test)
    else:
        existing_gl = GoogleLead.query.filter_by(lead_id=lead_id).first()
        if existing_gl:
            existing_gl.raw_payload = json.dumps(data)
            existing_gl.updated_at = datetime.utcnow()
            try:
                db.session.commit()
            except Exception:
                db.session.rollback()
            return jsonify({
                'status': 'success',
                'success': True,
                'message': 'Google Ads lead received successfully',
                'lead_id': existing_gl.lead_id,
                'is_test': existing_gl.is_test,
                'data': existing_gl.to_dict()
            }), 200

    source_type = 'test_data' if is_test else ('google_ads' if user_cols else 'google_forms')
    form_name = 'Google Ads Lead Form (Test Data)' if is_test else ('Google Ads Lead Form' if user_cols else 'Google Form Submission')

    ip_addr = request.headers.get('X-Forwarded-For', request.remote_addr)
    if ip_addr and ',' in ip_addr:
        ip_addr = ip_addr.split(',')[0].strip()
    user_agent = request.headers.get('User-Agent', '')[:250]

    submit_time_ist = extract_field('submit_time_ist', 'submit_time')
    if not submit_time_ist:
        raw_submit_time = extract_field('lead_submit_time')
        if raw_submit_time:
            try:
                dt_utc = datetime.fromisoformat(raw_submit_time.replace('Z', '+00:00'))
                if dt_utc.tzinfo is None:
                    dt_utc = dt_utc.replace(tzinfo=timezone.utc)
                submit_time_ist = dt_utc.astimezone(IST).strftime('%Y-%m-%d %H:%M')
            except Exception:
                submit_time_ist = ''
    if not submit_time_ist:
        submit_time_ist = now_ist().strftime('%Y-%m-%d %H:%M')

    google_lead = GoogleLead(
        lead_id=lead_id[:512],
        form_id=form_id[:100],
        campaign_id=campaign_id[:100],
        campaign_name=campaign_name[:255],
        adgroup_id=adgroup_id[:100],
        adgroup_name=adgroup_name[:255],
        creative_id=creative_id[:100],
        gcl_id=gcl_id[:512],
        is_test=is_test,
        customer_name=customer_name[:255],
        first_name=first_name[:120],
        last_name=last_name[:120],
        phone=phone[:50],
        phone_verified=phone_verified,
        email=email[:255],
        work_email=work_email[:255],
        company_name=company_name[:255],
        service_type=service_type[:50],
        plan_interest=plan_interest[:255],
        address=address,
        city=city[:150],
        pincode=pincode[:30],
        message=message,
        source_type=source_type[:50],
        form_name=form_name[:150],
        lead_source=lead_source[:80],
        lead_stage=lead_stage[:50],
        submit_time_ist=submit_time_ist[:50],
        raw_payload=json.dumps(data),
        ip_address=(ip_addr or '')[:60],
        user_agent=(user_agent or '')[:255],
        status='new'
    )
    db.session.add(google_lead)
    db.session.flush()

    # Automatic conversion to CRM Lead if enabled in config (isolated in savepoint so GoogleLead never rolls back)
    new_crm_lead = None
    if config.auto_create_crm_lead and not is_test:
        try:
            with db.session.begin_nested():
                crm_lead_number = generate_lead_number('L')
                addr_parts = [p for p in [address, city, pincode] if p]
                full_addr = ', '.join(addr_parts) if addr_parts else 'Address to be verified'

                new_crm_lead = Lead(
                    lead_number=crm_lead_number[:20],
                    name=customer_name[:100],
                    email=(email or '')[:120] or None,
                    phone=phone[:20],
                    address=full_addr,
                    city=(city or 'Pune')[:50],
                    pincode=(pincode or '')[:10] or None,
                    plan_interest=plan_interest[:150],
                    status='new',
                    source='google_ads',
                    notes=f"Auto-created from Google Ads Lead {lead_id} (Campaign: {campaign_name or campaign_id or 'N/A'}, Source: {lead_source}). Message: '{message or 'N/A'}'"
                )
                db.session.add(new_crm_lead)
                db.session.flush()

                google_lead.converted_lead_id = new_crm_lead.id
                google_lead.converted_lead_number = new_crm_lead.lead_number
                google_lead.status = 'converted'
        except Exception as crm_err:
            new_crm_lead = None
            logger.warning(f"Auto-CRM conversion skipped for Google lead {lead_id[:32]}: {crm_err}")
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error committing google ads lead: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Database commit failed'}), 500

    # Automated WhatsApp & Multi-Channel alert for incoming Google Ads lead
    target_lead_obj = new_crm_lead if new_crm_lead is not None else google_lead
    dispatch_sales_lead_ingest_notification(target_lead_obj, source='Google Ads')

    return jsonify({
        'status': 'success',
        'success': True,
        'message': 'Google Ads lead received successfully',
        'lead_id': google_lead.lead_id,
        'is_test': google_lead.is_test,
        'data': google_lead.to_dict()
    }), 200


@sales_bp.route('/google-leads', methods=['GET'])
@jwt_required()
def get_google_leads():
    """Retrieve all Google Ads and Google Form leads with metrics and filters."""
    status = request.args.get('status')
    search = request.args.get('search', '').strip().lower()
    source_type = request.args.get('source_type')
    is_test = request.args.get('is_test')
    phone_verified = request.args.get('phone_verified')
    date_filter = request.args.get('date_filter')

    query = GoogleLead.query

    if status and status != 'all':
        query = query.filter_by(status=status)

    if source_type and source_type != 'all':
        query = query.filter_by(source_type=source_type)

    if is_test == 'true':
        query = query.filter_by(is_test=True)
    elif is_test == 'false':
        query = query.filter_by(is_test=False)

    if phone_verified == 'true':
        query = query.filter_by(phone_verified=True)

    if search:
        search_pattern = f"%{search}%"
        query = query.filter(
            (GoogleLead.customer_name.ilike(search_pattern)) |
            (GoogleLead.first_name.ilike(search_pattern)) |
            (GoogleLead.last_name.ilike(search_pattern)) |
            (GoogleLead.phone.ilike(search_pattern)) |
            (GoogleLead.email.ilike(search_pattern)) |
            (GoogleLead.work_email.ilike(search_pattern)) |
            (GoogleLead.lead_id.ilike(search_pattern)) |
            (GoogleLead.campaign_id.ilike(search_pattern)) |
            (GoogleLead.campaign_name.ilike(search_pattern)) |
            (GoogleLead.adgroup_name.ilike(search_pattern)) |
            (GoogleLead.form_id.ilike(search_pattern)) |
            (GoogleLead.city.ilike(search_pattern)) |
            (GoogleLead.plan_interest.ilike(search_pattern)) |
            (GoogleLead.company_name.ilike(search_pattern)) |
            (GoogleLead.gcl_id.ilike(search_pattern))
        )

    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    if date_filter == 'today':
        query = query.filter(GoogleLead.created_at >= today_start)
    elif date_filter == 'week':
        week_start = datetime.utcnow() - timedelta(days=7)
        query = query.filter(GoogleLead.created_at >= week_start)
    elif date_filter == 'month':
        month_start = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        query = query.filter(GoogleLead.created_at >= month_start)

    leads = query.order_by(GoogleLead.created_at.desc()).limit(200).all()

    # Aggregate metric counters
    total_count = GoogleLead.query.count()
    new_today_count = GoogleLead.query.filter(
        GoogleLead.created_at >= today_start,
        GoogleLead.status == 'new'
    ).count()
    test_count = GoogleLead.query.filter_by(is_test=True).count()
    verified_count = GoogleLead.query.filter_by(phone_verified=True).count()
    converted_count = GoogleLead.query.filter_by(status='converted').count()

    return jsonify({
        'kpi': {
            'total': total_count,
            'new_today': new_today_count,
            'test_leads': test_count,
            'verified_phones': verified_count,
            'converted': converted_count
        },
        'leads': [l.to_dict() for l in leads]
    })


@sales_bp.route('/google-leads/import-csv', methods=['POST'])
@jwt_required()
@permission_required('sales:write')
def import_google_leads_csv():
    """
    Import leads from a downloaded Google Ads Lead Form Report CSV file.
    Supports official Google Ads export format:
    Submit time IST, Gclid, Campaign name, Ad Group name, Phone number,
    Phone number verified, First name, Last name, City, Work email, Company name,
    Lead Stage, Lead Source
    """
    csv_content = ''
    if 'file' in request.files:
        file_obj = request.files['file']
        if not file_obj.filename:
            return jsonify({'success': False, 'error': 'No file selected for upload'}), 400
        try:
            csv_content = file_obj.read().decode('utf-8-sig', errors='replace')
        except Exception as e:
            return jsonify({'success': False, 'error': f'Failed to decode file: {str(e)}'}), 400
    elif request.is_json and 'csv_text' in request.json:
        csv_content = request.json.get('csv_text', '')
    else:
        return jsonify({'success': False, 'error': 'No CSV file or csv_text payload provided'}), 400

    if not csv_content.strip():
        return jsonify({'success': False, 'error': 'CSV file is empty'}), 400

    try:
        f = io.StringIO(csv_content)
        reader = csv.reader(f)
        header_row = next(reader, None)
        if not header_row:
            return jsonify({'success': False, 'error': 'Empty CSV header row'}), 400

        # Build normalized column index map
        col_index = {}
        for idx, h in enumerate(header_row):
            norm = h.strip().lower().replace('_', ' ').replace('-', ' ')
            col_index[norm] = idx

        def get_val(row, *aliases, default=''):
            for alias in aliases:
                norm_alias = alias.lower()
                if norm_alias in col_index and col_index[norm_alias] < len(row):
                    val = row[col_index[norm_alias]].strip()
                    if val:
                        return val
            return default

        imported_count = 0
        skipped_count = 0
        rows = list(reader)

        for row in rows:
            if not row or not any(field.strip() for field in row):
                continue

            phone = get_val(row, 'phone number', 'phone', 'contact', 'mobile')
            gclid = get_val(row, 'gclid', 'google click id')
            submit_time = get_val(row, 'submit time ist', 'submit time', 'date', 'created at')
            campaign_name = get_val(row, 'campaign name', 'campaign')
            adgroup_name = get_val(row, 'ad group name', 'adgroup name', 'ad group')
            first_name = get_val(row, 'first name', 'firstname')
            last_name = get_val(row, 'last name', 'lastname')
            city = get_val(row, 'city', default='Pune')
            work_email = get_val(row, 'work email', 'email', 'user email')
            company_name = get_val(row, 'company name', 'company', 'organization')
            lead_stage = get_val(row, 'lead stage', 'stage', default='Raw lead')
            lead_source = get_val(row, 'lead source', 'source', default='LEAD_FORM')
            pv_raw = get_val(row, 'phone number verified', 'phone verified', default='false')

            phone_verified = str(pv_raw).strip().lower() in ('true', '1', 'yes', 'verified', 't')

            if not phone and not work_email and not gclid:
                skipped_count += 1
                continue

            # Deduplication: check by gclid (if present) or by phone + campaign_name + submit_time
            existing = None
            if gclid:
                existing = GoogleLead.query.filter_by(gcl_id=gclid).first()
            if not existing and phone:
                query = GoogleLead.query.filter_by(phone=phone)
                if campaign_name:
                    query = query.filter_by(campaign_name=campaign_name)
                if submit_time:
                    query = query.filter_by(submit_time_ist=submit_time)
                existing = query.first()

            if existing:
                skipped_count += 1
                continue

            # Formulate full customer name
            customer_name = f"{first_name} {last_name}".strip()
            if not customer_name:
                customer_name = company_name or 'Google Ads Prospect'

            service_type = 'Home Broadband'
            if company_name or any(term in str(campaign_name).lower() for term in ['business', 'commercial', 'corporate', 'lease', 'leased', 'enterprise']):
                service_type = 'Business Fiber'

            lead_id = generate_next_google_lead_id(is_test=False)

            new_lead = GoogleLead(
                lead_id=lead_id,
                customer_name=customer_name,
                first_name=first_name,
                last_name=last_name,
                phone=phone or 'Not Provided',
                phone_verified=phone_verified,
                email=work_email,
                work_email=work_email,
                company_name=company_name,
                city=city,
                service_type=service_type,
                plan_interest='Broadband Leased Line' if 'lease' in campaign_name.lower() else '100 Mbps Unlimited Fiber',
                campaign_name=campaign_name,
                adgroup_name=adgroup_name,
                gcl_id=gclid,
                lead_stage=lead_stage,
                lead_source=lead_source,
                source_type='google_ads',
                form_name='Google Ads Lead Form Report (Imported)',
                submit_time_ist=submit_time or now_ist().strftime('%Y-%m-%d %H:%M'),
                raw_payload=json.dumps({
                    'imported_from_csv': True,
                    'row_data': row,
                    'campaign_name': campaign_name,
                    'adgroup_name': adgroup_name,
                    'gclid': gclid
                }),
                status='new'
            )
            db.session.add(new_lead)
            imported_count += 1

        db.session.commit()

        return jsonify({
            'success': True,
            'imported_count': imported_count,
            'skipped_count': skipped_count,
            'total_rows': len(rows),
            'message': f"Import completed: {imported_count} new leads added, {skipped_count} existing/duplicate records skipped."
        })
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error importing Google leads CSV: {str(e)}", exc_info=True)
        return jsonify({'success': False, 'error': f"Failed to parse CSV: {str(e)}"}), 500


@sales_bp.route('/google-leads/<int:id>', methods=['GET'])
@jwt_required()
def get_google_lead_detail(id):
    """Retrieve full details of a specific Google lead."""
    lead = GoogleLead.query.get_or_404(id)
    return jsonify(lead.to_dict())


@sales_bp.route('/google-leads/<int:id>/status', methods=['PATCH', 'POST'])
@jwt_required()
@permission_required('sales:write')
def update_google_lead_status(id):
    """Update status or notes of a Google lead."""
    lead = GoogleLead.query.get_or_404(id)
    data = request.json or {}
    new_status = data.get('status')
    notes = data.get('notes')

    if new_status:
        lead.status = new_status
    if notes is not None:
        lead.notes = notes
    lead.updated_at = datetime.utcnow()
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to update lead status'}), 500

    return jsonify({
        'success': True,
        'message': f"Lead status updated to {lead.status}",
        'lead': lead.to_dict()
    })


@sales_bp.route('/google-leads/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('sales:write')
def update_google_lead(id):
    """Update fields of a Google lead record."""
    lead = GoogleLead.query.get_or_404(id)
    data = request.json or {}

    if 'customer_name' in data and data['customer_name']:
        lead.customer_name = data['customer_name'].strip()
    if 'first_name' in data:
        lead.first_name = data['first_name'].strip() if data['first_name'] else ''
    if 'last_name' in data:
        lead.last_name = data['last_name'].strip() if data['last_name'] else ''
    if 'phone' in data and data['phone']:
        lead.phone = data['phone'].strip()
    if 'phone_verified' in data:
        lead.phone_verified = bool(data['phone_verified'])
    if 'email' in data:
        lead.email = data['email'].strip() if data['email'] else None
    if 'work_email' in data:
        lead.work_email = data['work_email'].strip() if data['work_email'] else None
    if 'company_name' in data:
        lead.company_name = data['company_name']
    if 'campaign_name' in data:
        lead.campaign_name = data['campaign_name']
    if 'adgroup_name' in data:
        lead.adgroup_name = data['adgroup_name']
    if 'lead_stage' in data:
        lead.lead_stage = data['lead_stage']
    if 'lead_source' in data:
        lead.lead_source = data['lead_source']
    if 'address' in data:
        lead.address = data['address']
    if 'city' in data:
        lead.city = data['city']
    if 'pincode' in data:
        lead.pincode = data['pincode']
    if 'plan_interest' in data:
        lead.plan_interest = data['plan_interest']
    if 'status' in data and data['status']:
        lead.status = data['status']
    if 'notes' in data:
        lead.notes = data['notes']

    lead.updated_at = datetime.utcnow()
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to update lead'}), 500

    return jsonify({
        'success': True,
        'message': f"Google lead {lead.lead_id} updated successfully",
        'data': lead.to_dict()
    })


@sales_bp.route('/google-leads/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('sales:write')
def delete_google_lead(id):
    """Delete a Google lead record."""
    lead = GoogleLead.query.get_or_404(id)
    lead_id = lead.lead_id
    db.session.delete(lead)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to delete lead'}), 500

    return jsonify({
        'success': True,
        'message': f"Google lead {lead_id} deleted successfully"
    })


@sales_bp.route('/google-leads/<int:id>/convert', methods=['POST'])
@jwt_required()
@permission_required('sales:write')
def convert_google_lead_to_crm_lead(id):
    """Convert a Google lead directly into an active CRM Sales Lead."""
    google_lead = GoogleLead.query.get_or_404(id)
    data = request.json or {}

    lead_name = data.get('name') or google_lead.customer_name
    lead_phone = data.get('phone') or google_lead.phone
    lead_email = data.get('email') or google_lead.email or google_lead.work_email

    address_parts = [google_lead.address]
    if google_lead.city:
        address_parts.append(google_lead.city)
    if google_lead.pincode:
        address_parts.append(google_lead.pincode)
    full_address = data.get('address') or (', '.join([p for p in address_parts if p]) or 'Address to be verified')

    lead_plan = data.get('plan_interest') or google_lead.plan_interest or '100 Mbps Unlimited Fiber'
    campaign_info = google_lead.campaign_name or google_lead.campaign_id or 'Google Ads'
    source_info = google_lead.lead_source or 'LEAD_FORM'
    notes = data.get('notes') or f"Converted from Google Lead {google_lead.lead_id} (Campaign: {campaign_info}, Source: {source_info}, Gclid: {google_lead.gcl_id or 'N/A'}). Note: '{google_lead.message or 'N/A'}'"
    assigned_to = data.get('assigned_to')

    lead_number = generate_lead_number('L')

    source = 'google_ads'
    if google_lead.source_type == 'google_forms':
        source = 'google_forms'

    new_crm_lead = Lead(
        lead_number=lead_number[:20],
        name=(lead_name or 'Google Ads Prospect')[:100],
        email=(lead_email or '')[:120] or None,
        phone=(lead_phone or 'Not Provided')[:20],
        address=full_address,
        city=(google_lead.city or 'Pune')[:50],
        pincode=(google_lead.pincode or '')[:10] or None,
        plan_interest=(lead_plan or '100 Mbps Unlimited Fiber')[:150],
        status='new',
        source=source[:50],
        notes=notes
    )
    if assigned_to:
        new_crm_lead.assigned_to = assigned_to

    db.session.add(new_crm_lead)
    db.session.flush()

    google_lead.status = 'converted'
    google_lead.converted_lead_id = new_crm_lead.id
    google_lead.converted_lead_number = new_crm_lead.lead_number
    google_lead.notes = f"Converted to CRM Lead {new_crm_lead.lead_number} on {datetime.utcnow().strftime('%Y-%m-%d %H:%M')}"
    google_lead.updated_at = datetime.utcnow()

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to convert lead'}), 500

    # Automated WhatsApp & Multi-Channel alert for converted Google lead
    dispatch_sales_lead_ingest_notification(new_crm_lead, source='Google Ads Conversion')

    return jsonify({
        'success': True,
        'message': f"Google lead {google_lead.lead_id} converted to CRM Lead {new_crm_lead.lead_number}",
        'lead': new_crm_lead.to_dict(),
        'google_lead': google_lead.to_dict()
    }), 201


@sales_bp.route('/google-leads/webhook-config', methods=['GET'])
@jwt_required()
def get_google_webhook_config():
    """Retrieve Google Ads webhook configuration parameters and secret key."""
    config = _get_or_create_google_webhook_config()
    return jsonify({
        'success': True,
        'webhook_path': '/api/sales/webhook/google-ads',
        'config': config.to_dict()
    })


@sales_bp.route('/google-leads/webhook-config', methods=['PUT'])
@jwt_required()
def update_google_webhook_config():
    """Update or regenerate Google Ads webhook secret key and settings."""
    config = _get_or_create_google_webhook_config()
    data = request.json or {}

    action = data.get('action')
    if action == 'regenerate':
        # Generate high-entropy 32-character hexadecimal key
        config.webhook_key = f"joitex-gads-{secrets.token_hex(12)}"
    elif 'webhook_key' in data and data['webhook_key']:
        clean_key = str(data['webhook_key']).strip()
        if len(clean_key) >= 6:
            config.webhook_key = clean_key

    if 'is_active' in data:
        config.is_active = bool(data['is_active'])

    if 'auto_create_crm_lead' in data:
        config.auto_create_crm_lead = bool(data['auto_create_crm_lead'])

    if 'notes' in data:
        config.notes = str(data['notes']).strip()

    config.updated_at = datetime.utcnow()
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to update webhook config'}), 500

    return jsonify({
        'success': True,
        'message': 'Google Ads webhook configuration updated successfully',
        'config': config.to_dict()
    })


@sales_bp.route('/google-leads/test-simulator', methods=['POST'])
@jwt_required()
@permission_required('sales:write')
def simulate_google_ads_lead():
    """Create a simulated Google Ads lead form submission to verify the pipeline."""
    data = request.json or {}
    lead_id = generate_next_google_lead_id(is_test=True)

    customer_name = data.get('customer_name') or 'Sanjay Patil (Google Ads Demo)'
    phone = data.get('phone') or '+91 98811 22334'
    email = data.get('email') or 'sanjay.patil.demo@example.com'
    city = data.get('city') or 'Pune'
    pincode = data.get('pincode') or '411045'
    address = data.get('address') or 'Plot 12, Baner Pashan Link Road'
    plan_interest = data.get('plan_interest') or '300 Mbps Ultra Fiber'
    campaign_id = data.get('campaign_id') or '18492048123'
    form_id = data.get('form_id') or '90283741'
    adgroup_id = data.get('adgroup_id') or '58291048'

    simulated_payload = {
        'lead_id': lead_id,
        'api_version': '1.0',
        'form_id': form_id,
        'campaign_id': campaign_id,
        'adgroup_id': adgroup_id,
        'creative_id': '49102847',
        'gcl_id': 'EAIaIQobChMIjoitex_demo_click_id',
        'google_key': 'SIMULATOR_TEST',
        'is_test': True,
        'user_column_data': [
            {'column_id': 'FULL_NAME', 'string_value': customer_name, 'column_name': 'Full Name'},
            {'column_id': 'PHONE_NUMBER', 'string_value': phone, 'column_name': 'User Phone'},
            {'column_id': 'EMAIL', 'string_value': email, 'column_name': 'User Email'},
            {'column_id': 'POSTAL_CODE', 'string_value': pincode, 'column_name': 'Postal Code'},
            {'column_id': 'CITY', 'string_value': city, 'column_name': 'City'},
            {'column_id': 'STREET_ADDRESS', 'string_value': address, 'column_name': 'Street Address'},
            {'column_id': 'BROADBAND_PLAN', 'string_value': plan_interest, 'column_name': 'Selected Plan'}
        ]
    }

    test_lead = GoogleLead(
        lead_id=lead_id,
        form_id=form_id,
        campaign_id=campaign_id,
        adgroup_id=adgroup_id,
        creative_id='49102847',
        gcl_id='EAIaIQobChMIjoitex_demo_click_id',
        is_test=True,
        customer_name=customer_name,
        phone=phone,
        email=email,
        company_name=data.get('company_name', ''),
        service_type='Home Broadband',
        plan_interest=plan_interest,
        address=address,
        city=city,
        pincode=pincode,
        message='Demonstration inquiry generated from Sales Portal Google Ads Webhook Simulator',
        source_type='test_data',
        form_name='Google Ads Lead Form (Test Simulator)',
        raw_payload=json.dumps(simulated_payload),
        ip_address='127.0.0.1 (Simulator)',
        user_agent='GoogleAds-LeadForm-Webhook-Simulator',
        status='new'
    )
    db.session.add(test_lead)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': 'Failed to simulate lead'}), 500

    # Automated WhatsApp & Multi-Channel alert for simulated Google lead
    dispatch_sales_lead_ingest_notification(test_lead, source='Google Ads (Simulator)')

    return jsonify({
        'success': True,
        'message': 'Simulated Google Ads test lead created successfully',
        'lead': test_lead.to_dict()
    }), 201


# =========================================================================
# META ADS (FACEBOOK & INSTAGRAM) LEAD ADS ENGINE & INTEGRATION
# =========================================================================

DEFAULT_META_ADS_CONFIG = {
    'is_active': True,
    'verify_token': '',
    'page_access_token': '',
    'app_id': '',
    'app_secret': '',
    'page_id': '',
    'ad_account_id': '',
    'auto_create_crm_lead': True,
    'default_campaign_name': 'Meta Ads (Facebook & Instagram)',
    'last_webhook_received_at': None,
    'last_sync_at': None
}


ENV_META_KEYS_MAP = {
    'verify_token': ['META_VERIFY_TOKEN', 'META_WEBHOOK_VERIFY_TOKEN'],
    'page_access_token': ['META_PAGE_ACCESS_TOKEN', 'META_ACCESS_TOKEN'],
    'app_secret': ['META_APP_SECRET'],
    'app_id': ['META_APP_ID'],
    'page_id': ['META_PAGE_ID'],
    'ad_account_id': ['META_AD_ACCOUNT_ID']
}


def _get_meta_env_overrides():
    """
    Inspect server environment variables (.env) for Meta Lead Ads credentials.
    Returns:
        tuple: (dict of {config_key: env_val}, list of config_keys managed by .env)
    """
    overrides = {}
    env_keys = []
    for cfg_key, env_vars in ENV_META_KEYS_MAP.items():
        for env_var in env_vars:
            val = os.getenv(env_var)
            if val is not None and str(val).strip():
                overrides[cfg_key] = str(val).strip()
                env_keys.append(cfg_key)
                break
    return overrides, env_keys


def _get_meta_ads_config():
    """
    Retrieve Meta Ads configuration with priority given to server environment variables (.env).
    Database SystemSetting values are merged, but any environment variable takes strict precedence.
    """
    merged = DEFAULT_META_ADS_CONFIG.copy()
    try:
        from app.models import SystemSetting
        stored = SystemSetting.get_value('meta_ads_config')
        if stored and isinstance(stored, dict):
            merged.update(stored)
    except Exception as e:
        logger.warning(f"Failed to load meta_ads_config from SystemSetting: {e}")

    # Apply server environment variable overrides (.env)
    env_overrides, env_keys = _get_meta_env_overrides()
    if env_overrides:
        merged.update(env_overrides)
    merged['_env_keys'] = env_keys
    return merged


def _save_meta_ads_config(config_dict):
    """
    Persist Meta Ads settings to SystemSetting.
    Never persists server environment variables (.env) into the database.
    """
    from app.models import SystemSetting
    to_save = dict(config_dict)
    to_save.pop('_env_keys', None)

    # Never store credentials in the database if they are managed via .env
    _, env_keys = _get_meta_env_overrides()
    for k in env_keys:
        to_save.pop(k, None)

    try:
        existing = SystemSetting.get_value('meta_ads_config') or {}
        if isinstance(existing, dict):
            merged = existing.copy()
            merged.update(to_save)
            for k in env_keys:
                merged.pop(k, None)
            to_save = merged
    except Exception as e:
        logger.warning(f"Failed to read existing meta_ads_config before saving: {e}")

    SystemSetting.set_value('meta_ads_config', to_save, category='sales')


@sales_bp.route('/webhook/meta-leads', methods=['GET', 'POST', 'OPTIONS'])
@sales_bp.route('/webhook/meta', methods=['GET', 'POST', 'OPTIONS'])
@limiter.limit("120 per minute")
def meta_ads_webhook():
    """
    Official Webhook Receiver for Meta Lead Ads (Facebook & Instagram Instant Forms).
    Handles GET for Meta challenge verification and POST for real-time lead ingestion.
    """
    if request.method == 'OPTIONS':
        return jsonify({'status': 'ok'}), 200

    cfg = _get_meta_ads_config()

    # 1. Verification Handshake (GET)
    if request.method == 'GET':
        mode = request.args.get('hub.mode')
        token = request.args.get('hub.verify_token')
        challenge = request.args.get('hub.challenge')

        expected_token = (cfg.get('verify_token') or '').strip()
        if not expected_token:
            logger.warning("[Meta Webhook Rejected] Verification token is not configured on server")
            return Response('Webhook verify token is not configured on server', status=403, mimetype='text/plain')

        if mode == 'subscribe' and token and token == expected_token:
            logger.info(f"[Meta Webhook Handshake Verified] hub.challenge: {challenge}")
            return Response(challenge, status=200, mimetype='text/plain')
        else:
            logger.warning(f"[Meta Webhook Rejected] Token mismatch. Expected: '{expected_token}', Got: '{token}'")
            return Response('Verification token mismatch', status=403, mimetype='text/plain')

    # 2. Ingestion Event (POST)
    data = request.get_json(silent=True) or {}
    if not data:
        data = request.form.to_dict() or {}

    cfg['last_webhook_received_at'] = now_ist().strftime('%Y-%m-%d %H:%M:%S IST')
    _save_meta_ads_config(cfg)

    created_leads = []
    token = (cfg.get('page_access_token') or '').strip()

    entries = data.get('entry', [])
    if isinstance(entries, list) and len(entries) > 0:
        for entry in entries:
            page_id = str(entry.get('id') or '')
            changes = entry.get('changes', [])
            for ch in changes:
                if ch.get('field') == 'leadgen':
                    val = ch.get('value', {})
                    leadgen_id = str(val.get('leadgen_id') or '')
                    form_id = str(val.get('form_id') or '')
                    ad_id = str(val.get('ad_id') or '')
                    adset_id = str(val.get('adgroup_id') or '')
                    campaign_id = str(val.get('campaign_id') or '')

                    existing = MetaLead.query.filter_by(leadgen_id=leadgen_id).first() if leadgen_id else None
                    if existing:
                        continue

                    cust_name = ''
                    first_name = ''
                    last_name = ''
                    phone = ''
                    email = ''
                    city = ''
                    address = ''
                    pincode = ''
                    plan_interest = ''
                    custom_fields = {}

                    if token and leadgen_id:
                        try:
                            graph_url = f"https://graph.facebook.com/v19.0/{leadgen_id}?access_token={token}"
                            req = urllib.request.Request(graph_url, headers={'User-Agent': 'Joitex-Fiber-IVM/2.6.0'})
                            with urllib.request.urlopen(req, timeout=6) as resp:
                                if resp.status == 200:
                                    g_data = json.loads(resp.read().decode('utf-8'))
                                    for item in g_data.get('field_data', []):
                                        fn = (item.get('name') or '').lower()
                                        fvals = item.get('values', [])
                                        v = fvals[0] if fvals else ''
                                        if 'full_name' in fn or fn == 'name':
                                            cust_name = v
                                        elif 'first_name' in fn:
                                            first_name = v
                                        elif 'last_name' in fn:
                                            last_name = v
                                        elif 'phone' in fn:
                                            phone = v
                                        elif 'email' in fn:
                                            email = v
                                        elif 'city' in fn:
                                            city = v
                                        elif 'street' in fn or 'address' in fn:
                                            address = v
                                        elif 'zip' in fn or 'postal' in fn or 'pincode' in fn:
                                            pincode = v
                                        elif 'plan' in fn or 'package' in fn or 'speed' in fn:
                                            plan_interest = v
                                        else:
                                            custom_fields[item.get('name')] = v
                        except Exception as ge:
                            logger.warning(f"[Meta Graph API Lead Fetch Warning]: {ge}")

                    resolved_name = cust_name or f"{first_name} {last_name}".strip() or 'Meta Ads Prospect'

                    meta_lead = MetaLead(
                        leadgen_id=leadgen_id or f"ML-{secrets.token_hex(6)}",
                        form_id=form_id,
                        page_id=page_id,
                        ad_id=ad_id,
                        adset_id=adset_id,
                        campaign_id=campaign_id,
                        campaign_name=cfg.get('default_campaign_name') or 'Meta Ads (Facebook & Instagram)',
                        platform='facebook',
                        customer_name=resolved_name,
                        first_name=first_name,
                        last_name=last_name,
                        phone=phone or 'Not Provided',
                        email=email,
                        city=city or 'Pune',
                        address=address,
                        pincode=pincode,
                        plan_interest=plan_interest or '100 Mbps Unlimited Fiber',
                        custom_fields_json=json.dumps(custom_fields) if custom_fields else None,
                        raw_payload=json.dumps(data),
                        status='new'
                    )
                    db.session.add(meta_lead)
                    db.session.flush()

                    if cfg.get('auto_create_crm_lead', True):
                        crm_lead = Lead(
                            lead_number=generate_lead_number('L'),
                            name=resolved_name,
                            email=email,
                            phone=phone or 'Not Provided',
                            address=', '.join(filter(None, [address, city, pincode])) or (city or 'Pune'),
                            city=city or 'Pune',
                            pincode=pincode,
                            service_type='home',
                            plan_interest=plan_interest or '100 Mbps Unlimited Fiber',
                            status='new',
                            source='meta_ads',
                            notes=f"Meta Ad Lead | Form: {form_id} | Ad: {ad_id}"
                        )
                        db.session.add(crm_lead)
                        db.session.flush()
                        meta_lead.converted_lead_id = crm_lead.id
                        meta_lead.converted_lead_number = crm_lead.lead_number
                        meta_lead.status = 'converted'

                    created_leads.append(meta_lead)

    elif 'customer_name' in data or 'phone' in data or 'name' in data or 'email' in data:
        leadgen_id = str(data.get('leadgen_id') or f"ML-DIRECT-{secrets.token_hex(6)}")
        cust_name = data.get('customer_name') or data.get('name') or data.get('full_name') or 'Meta Direct Prospect'
        phone = data.get('phone') or data.get('phone_number') or 'Not Provided'
        email = data.get('email')
        city = data.get('city') or 'Pune'
        address = data.get('address') or data.get('street_address')
        pincode = data.get('pincode') or data.get('postal_code')
        plan = data.get('plan_interest') or data.get('plan') or '100 Mbps Unlimited Fiber'
        platform = data.get('platform') or 'facebook'

        meta_lead = MetaLead(
            leadgen_id=leadgen_id,
            form_id=str(data.get('form_id') or 'DIRECT_FORM'),
            page_id=str(data.get('page_id') or cfg.get('page_id') or ''),
            ad_id=str(data.get('ad_id') or ''),
            adset_id=str(data.get('adset_id') or ''),
            campaign_id=str(data.get('campaign_id') or ''),
            campaign_name=data.get('campaign_name') or cfg.get('default_campaign_name'),
            ad_name=data.get('ad_name'),
            platform=platform,
            is_test=bool(data.get('is_test', False)),
            customer_name=cust_name,
            phone=phone,
            email=email,
            city=city,
            address=address,
            pincode=pincode,
            plan_interest=plan,
            raw_payload=json.dumps(data),
            status='new'
        )
        db.session.add(meta_lead)
        db.session.flush()

        if cfg.get('auto_create_crm_lead', True):
            crm_lead = Lead(
                lead_number=generate_lead_number('L'),
                name=cust_name,
                email=email,
                phone=phone,
                address=', '.join(filter(None, [address, city, pincode])) or city,
                city=city,
                pincode=pincode,
                service_type='home',
                plan_interest=plan,
                status='new',
                source='meta_ads',
                notes=f"Meta Ad Lead | Campaign: {meta_lead.campaign_name or 'Meta Ads'}"
            )
            db.session.add(crm_lead)
            db.session.flush()
            meta_lead.converted_lead_id = crm_lead.id
            meta_lead.converted_lead_number = crm_lead.lead_number
            meta_lead.status = 'converted'

        created_leads.append(meta_lead)

    try:
        db.session.commit()
    except Exception as commit_err:
        db.session.rollback()
        logger.error(f"[Meta Webhook Error] Commit failed: {commit_err}", exc_info=True)
        return jsonify({'success': False, 'error': 'Database commit failed'}), 500

    # Automated WhatsApp & Multi-Channel alert for incoming Meta Leads
    for ml in created_leads:
        try:
            target_obj = Lead.query.get(ml.converted_lead_id) if ml.converted_lead_id else ml
            dispatch_sales_lead_ingest_notification(target_obj, source=ml.platform or 'Meta Ads')
        except Exception:
            pass

    return jsonify({
        'status': 'EVENT_RECEIVED',
        'success': True,
        'created_count': len(created_leads)
    }), 200


@sales_bp.route('/meta-leads', methods=['GET'])
@jwt_required()
def get_meta_leads():
    """Retrieve all Meta Ads leads with KPI metrics, search, and filtering."""
    status = request.args.get('status')
    search = request.args.get('search', '').strip().lower()
    platform = request.args.get('platform')
    date_filter = request.args.get('date_filter')

    query = MetaLead.query

    if status and status != 'all':
        query = query.filter_by(status=status)
    if platform and platform != 'all':
        query = query.filter_by(platform=platform)

    today = date.today()
    if date_filter == 'today':
        query = query.filter(func.date(MetaLead.created_at) == today)
    elif date_filter == 'yesterday':
        query = query.filter(func.date(MetaLead.created_at) == today - timedelta(days=1))
    elif date_filter == '7days':
        query = query.filter(MetaLead.created_at >= datetime.utcnow() - timedelta(days=7))
    elif date_filter == '30days':
        query = query.filter(MetaLead.created_at >= datetime.utcnow() - timedelta(days=30))
    elif date_filter == 'this_month':
        query = query.filter(
            func.extract('year', MetaLead.created_at) == today.year,
            func.extract('month', MetaLead.created_at) == today.month
        )

    leads = query.order_by(MetaLead.created_at.desc()).all()

    if search:
        filtered = []
        for l in leads:
            match = False
            for val in [l.customer_name, l.phone, l.email, l.city, l.campaign_name, l.leadgen_id, l.form_id, l.ad_id]:
                if val and search in str(val).lower():
                    match = True
                    break
            if match:
                filtered.append(l)
        leads = filtered

    all_leads = MetaLead.query.all()
    total_count = len(all_leads)
    today_count = sum(1 for l in all_leads if l.created_at and l.created_at.date() == today)
    new_count = sum(1 for l in all_leads if l.status == 'new')
    converted_count = sum(1 for l in all_leads if l.status == 'converted' or l.converted_lead_id)

    return jsonify({
        'success': True,
        'leads': [l.to_dict() for l in leads],
        'total_count': len(leads),
        'metrics': {
            'total': total_count,
            'today': today_count,
            'new': new_count,
            'converted': converted_count
        }
    })


@sales_bp.route('/meta-leads/<int:id>', methods=['GET'])
@jwt_required()
def get_meta_lead_detail(id):
    """Retrieve full details of a specific Meta Ads lead."""
    lead = MetaLead.query.get_or_404(id)
    return jsonify({'success': True, 'lead': lead.to_dict()})


@sales_bp.route('/meta-leads/<int:id>/status', methods=['PATCH', 'POST'])
@jwt_required()
@permission_required('sales:write')
def update_meta_lead_status(id):
    """Update status or notes of a Meta lead."""
    lead = MetaLead.query.get_or_404(id)
    data = request.json or {}
    new_status = data.get('status')
    notes = data.get('notes')

    if new_status:
        lead.status = new_status
    if notes is not None:
        lead.notes = notes
    lead.updated_at = datetime.utcnow()
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500

    return jsonify({'success': True, 'lead': lead.to_dict()})


@sales_bp.route('/meta-leads/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('sales:write')
def update_meta_lead(id):
    """Update fields of a Meta lead record."""
    lead = MetaLead.query.get_or_404(id)
    data = request.json or {}

    if 'customer_name' in data and data['customer_name']:
        lead.customer_name = str(data['customer_name']).strip()
    if 'phone' in data and data['phone']:
        lead.phone = str(data['phone']).strip()
    if 'email' in data:
        lead.email = str(data['email']).strip() if data['email'] else None
    if 'city' in data:
        lead.city = str(data['city']).strip() if data['city'] else None
    if 'address' in data:
        lead.address = str(data['address']).strip() if data['address'] else None
    if 'pincode' in data:
        lead.pincode = str(data['pincode']).strip() if data['pincode'] else None
    if 'plan_interest' in data:
        lead.plan_interest = str(data['plan_interest']).strip() if data['plan_interest'] else None
    if 'status' in data and data['status']:
        lead.status = data['status']
    if 'notes' in data:
        lead.notes = str(data['notes']).strip() if data['notes'] else None

    lead.updated_at = datetime.utcnow()
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500

    return jsonify({'success': True, 'lead': lead.to_dict()})


@sales_bp.route('/meta-leads/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('sales:write')
def delete_meta_lead(id):
    """Delete a Meta lead record."""
    lead = MetaLead.query.get_or_404(id)
    db.session.delete(lead)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500

    return jsonify({'success': True, 'message': 'Lead deleted successfully'})


@sales_bp.route('/meta-leads/<int:id>/convert', methods=['POST'])
@jwt_required()
@permission_required('sales:write')
def convert_meta_lead_to_crm_lead(id):
    """Convert a Meta lead directly into an active CRM Sales Lead."""
    meta_lead = MetaLead.query.get_or_404(id)
    data = request.json or {}

    lead_name = data.get('name') or meta_lead.customer_name
    lead_phone = data.get('phone') or meta_lead.phone
    lead_email = data.get('email') or meta_lead.email

    address_parts = [meta_lead.address]
    if meta_lead.city:
        address_parts.append(meta_lead.city)
    if meta_lead.pincode:
        address_parts.append(meta_lead.pincode)
    full_address = ', '.join([p for p in address_parts if p]) or data.get('address') or 'Pune'

    new_lead_number = generate_lead_number('L')

    notes_text = data.get('notes') or f"Converted from Meta Ads lead {meta_lead.leadgen_id} (Campaign: {meta_lead.campaign_name or 'N/A'}, Form: {meta_lead.form_id or 'N/A'})"

    crm_lead = Lead(
        lead_number=new_lead_number,
        name=lead_name,
        phone=lead_phone,
        email=lead_email,
        address=full_address,
        city=meta_lead.city or 'Pune',
        pincode=meta_lead.pincode,
        service_type='home',
        plan_interest=data.get('plan_interest') or meta_lead.plan_interest or '100 Mbps Unlimited Fiber',
        source='meta_ads',
        status='new',
        notes=notes_text
    )

    db.session.add(crm_lead)
    db.session.flush()

    meta_lead.converted_lead_id = crm_lead.id
    meta_lead.converted_lead_number = crm_lead.lead_number
    meta_lead.status = 'converted'
    meta_lead.updated_at = datetime.utcnow()

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': f'Failed to convert lead: {str(e)}'}), 500

    # Automated WhatsApp & Multi-Channel alert for converted Meta lead
    dispatch_sales_lead_ingest_notification(crm_lead, source='Meta Ads Conversion')

    return jsonify({
        'success': True,
        'message': f'Lead converted successfully as {new_lead_number}',
        'crm_lead': crm_lead.to_dict(),
        'meta_lead': meta_lead.to_dict()
    })


@sales_bp.route('/meta-leads/config', methods=['GET'])
@jwt_required()
def get_meta_ads_config_route():
    """Retrieve Meta Ads configuration with sensitive tokens safely masked and env flags exposed."""
    cfg = _get_meta_ads_config()
    token = cfg.get('page_access_token') or ''
    secret = cfg.get('app_secret') or ''
    env_keys = cfg.get('_env_keys', [])

    masked_token = (token[:6] + '••••••••' + token[-4:]) if len(token) > 10 else ('••••••••' if token else '')
    masked_secret = (secret[:3] + '••••••••' + secret[-2:]) if len(secret) > 5 else ('••••••••' if secret else '')

    return jsonify({
        'success': True,
        'webhook_path': '/api/sales/webhook/meta-leads',
        'config': {
            'is_active': bool(cfg.get('is_active', True)),
            'verify_token': cfg.get('verify_token') or '',
            'app_id': cfg.get('app_id', ''),
            'app_secret': masked_secret,
            'page_id': cfg.get('page_id', ''),
            'ad_account_id': cfg.get('ad_account_id', ''),
            'page_access_token': masked_token,
            'is_token_configured': bool(token),
            'has_page_token': bool(token),
            'auto_create_crm_lead': bool(cfg.get('auto_create_crm_lead', True)),
            'default_campaign_name': cfg.get('default_campaign_name', 'Meta Ads (Facebook & Instagram)'),
            'last_webhook_received_at': cfg.get('last_webhook_received_at'),
            'last_sync_at': cfg.get('last_sync_at'),
            'env_keys': env_keys,
            'is_env_managed': len(env_keys) > 0
        }
    })


@sales_bp.route('/meta-leads/config', methods=['PUT'])
@jwt_required()
@permission_required('sales:write')
def update_meta_ads_config_route():
    """Update Meta Ads credentials and webhook settings, respecting .env locks."""
    data = request.json or {}
    cfg = _get_meta_ads_config()
    _, env_keys = _get_meta_env_overrides()

    # Verify Token: only allow editing if not governed by server environment
    if 'verify_token' not in env_keys:
        if 'verify_token' in data and data['verify_token']:
            clean_vt = str(data['verify_token']).strip()
            if len(clean_vt) >= 6:
                cfg['verify_token'] = clean_vt
        if 'action' in data and data['action'] == 'regenerate_verify_token':
            cfg['verify_token'] = f"joitex-meta-{secrets.token_hex(12)}"
    elif 'verify_token' in data and data.get('verify_token') != cfg.get('verify_token'):
        logger.info("[Meta Config] Ignoring verify_token update from UI: managed via server environment (.env)")

    # App ID, Page ID, Ad Account ID
    if 'app_id' not in env_keys and 'app_id' in data:
        cfg['app_id'] = str(data['app_id']).strip()
    if 'page_id' not in env_keys and 'page_id' in data:
        cfg['page_id'] = str(data['page_id']).strip()
    if 'ad_account_id' not in env_keys and 'ad_account_id' in data:
        cfg['ad_account_id'] = str(data['ad_account_id']).strip()

    if 'default_campaign_name' in data:
        cfg['default_campaign_name'] = str(data['default_campaign_name']).strip()
    if 'auto_create_crm_lead' in data:
        cfg['auto_create_crm_lead'] = bool(data['auto_create_crm_lead'])
    if 'is_active' in data:
        cfg['is_active'] = bool(data['is_active'])

    # App Secret: only allow updating if not governed by server environment and not masked bullets
    if 'app_secret' not in env_keys:
        new_secret = str(data.get('app_secret') or '').strip()
        if new_secret and '••••' not in new_secret:
            cfg['app_secret'] = new_secret
    elif 'app_secret' in data and data.get('app_secret'):
        logger.info("[Meta Config] Ignoring app_secret update from UI: managed via server environment (.env)")

    # Page Access Token: only allow updating if not governed by server environment and not masked bullets
    if 'page_access_token' not in env_keys:
        new_token = str(data.get('page_access_token') or '').strip()
        if new_token and '••••' not in new_token:
            cfg['page_access_token'] = new_token
    elif 'page_access_token' in data and data.get('page_access_token'):
        logger.info("[Meta Config] Ignoring page_access_token update from UI: managed via server environment (.env)")

    _save_meta_ads_config(cfg)

    return jsonify({
        'success': True,
        'message': 'Meta Ads configuration saved successfully',
        'config': {
            'is_active': cfg['is_active'],
            'verify_token': cfg['verify_token'],
            'app_id': cfg['app_id'],
            'page_id': cfg['page_id'],
            'ad_account_id': cfg['ad_account_id'],
            'is_token_configured': bool(cfg.get('page_access_token')),
            'has_page_token': bool(cfg.get('page_access_token')),
            'auto_create_crm_lead': cfg['auto_create_crm_lead'],
            'default_campaign_name': cfg['default_campaign_name'],
            'env_keys': env_keys,
            'is_env_managed': len(env_keys) > 0
        }
    })


@sales_bp.route('/meta-leads/test-token', methods=['POST'])
@jwt_required()
@permission_required('sales:write')
def test_meta_token():
    """Verify configured Page Access Token against Meta Graph API."""
    data = request.json or {}
    cfg = _get_meta_ads_config()
    token = data.get('page_access_token') or data.get('token') or cfg.get('page_access_token') or ''

    if not token or '••••' in token:
        token = cfg.get('page_access_token') or ''

    if not token:
        return jsonify({
            'success': False,
            'error': 'No Page Access Token provided or configured'
        }), 400

    try:
        url = f"https://graph.facebook.com/v19.0/me?access_token={token}&fields=id,name"
        req = urllib.request.Request(url, headers={'User-Agent': 'Joitex-Fiber-IVM/2.6.0'})
        with urllib.request.urlopen(req, timeout=8) as resp:
            body = json.loads(resp.read().decode('utf-8'))
            return jsonify({
                'success': True,
                'message': 'Meta Page Access Token is valid and authenticated',
                'page_name': body.get('name'),
                'page_id': body.get('id'),
                'meta_entity': body
            })
    except urllib.error.HTTPError as he:
        try:
            err_body = json.loads(he.read().decode('utf-8'))
            err_msg = err_body.get('error', {}).get('message', str(he))
        except Exception:
            err_msg = str(he)
        return jsonify({
            'success': False,
            'error': f"Meta Authentication Error: {err_msg}"
        }), 400
    except Exception as e:
        return jsonify({
            'success': False,
            'error': f"Network error testing Meta token: {str(e)}"
        }), 500


@sales_bp.route('/meta-leads/test-simulator', methods=['POST'])
@jwt_required()
@permission_required('sales:write')
def simulate_meta_lead():
    """Inject a simulated Meta Instant Form lead to test the pipeline."""
    data = request.json or {}
    cfg = _get_meta_ads_config()

    leadgen_id = generate_next_meta_lead_id()

    customer_name = data.get('customer_name') or data.get('name') or 'Vikram Deshmukh (Meta Ads Demo)'
    phone = data.get('phone') or '+91 97654 32109'
    email = data.get('email') or 'vikram.deshmukh.demo@example.com'
    city = data.get('city') or 'Pune'
    pincode = data.get('pincode') or '411048'
    address = data.get('address') or 'Lane 4, Salunke Vihar Road, Kondhwa'
    plan_interest = data.get('plan_interest') or '300 Mbps Ultra Fiber'
    platform = data.get('platform') or 'instagram'

    simulated_payload = {
        'object': 'page',
        'entry': [{
            'id': cfg.get('page_id') or '109283748291048',
            'time': int(datetime.utcnow().timestamp()),
            'changes': [{
                'field': 'leadgen',
                'value': {
                    'ad_id': '238491029481030',
                    'form_id': '902837418291048',
                    'leadgen_id': leadgen_id,
                    'created_time': int(datetime.utcnow().timestamp()),
                    'page_id': cfg.get('page_id') or '109283748291048'
                }
            }]
        }],
        'simulator_meta': {
            'customer_name': customer_name,
            'phone': phone,
            'email': email,
            'city': city,
            'plan_interest': plan_interest,
            'platform': platform
        }
    }

    test_lead = MetaLead(
        leadgen_id=leadgen_id,
        form_id='902837418291048',
        page_id=cfg.get('page_id') or '109283748291048',
        ad_id='238491029481030',
        adset_id='238491029481029',
        campaign_id='238491029481031',
        campaign_name=cfg.get('default_campaign_name') or 'Pune Monsoon Speed Surge 2026',
        ad_name='Kondhwa High-Speed Fiber Carousel Ad',
        platform=platform,
        is_test=True,
        customer_name=customer_name,
        phone=phone,
        email=email,
        city=city,
        address=address,
        pincode=pincode,
        plan_interest=plan_interest,
        custom_fields_json=json.dumps({
            'Current ISP Provider': 'Local Cable Operator',
            'Preferred Installation Date': 'Immediate / Within 2 Days'
        }),
        raw_payload=json.dumps(simulated_payload),
        status='new'
    )
    db.session.add(test_lead)
    db.session.flush()

    if cfg.get('auto_create_crm_lead', True):
        crm_lead = None
        for _ in range(5):
            candidate_num = generate_lead_number()
            crm_lead = Lead(
                lead_number=candidate_num,
                name=customer_name,
                email=email,
                phone=phone,
                address=', '.join(filter(None, [address, city, pincode])),
                city=city,
                pincode=pincode,
                service_type='home',
                plan_interest=plan_interest,
                status='new',
                source='meta_ads',
                notes=f"Simulated Meta Ad Lead ({platform.title()}) | Form: 902837418291048"
            )
            try:
                db.session.add(crm_lead)
                db.session.flush()
                test_lead.converted_lead_id = crm_lead.id
                test_lead.converted_lead_number = crm_lead.lead_number
                test_lead.status = 'converted'
                break
            except Exception:
                db.session.rollback()
                crm_lead = None

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': f"Failed to simulate lead: {e}"}), 500

    # Automated WhatsApp & Multi-Channel alert for simulated Meta lead
    target_obj = (crm_lead if 'crm_lead' in locals() and crm_lead else None) or test_lead
    dispatch_sales_lead_ingest_notification(target_obj, source='Meta Ads (Simulator)')

    return jsonify({
        'success': True,
        'message': 'Simulated Meta Ads lead created successfully',
        'lead': test_lead.to_dict()
    }), 201


@sales_bp.route('/meta-leads/import-csv', methods=['POST'])
@jwt_required()
@permission_required('sales:write')
def import_meta_leads_csv():
    """
    Import leads from a downloaded Meta Ads Lead Center / Ads Manager CSV export file.
    Supports standard Meta columns: id, created_time, ad_name, campaign_name, form_name,
    full_name, phone_number, email, city, street_address, etc.
    """
    csv_content = ''
    if 'file' in request.files:
        file_obj = request.files['file']
        if not file_obj.filename:
            return jsonify({'success': False, 'error': 'No file selected for upload'}), 400
        try:
            csv_content = file_obj.read().decode('utf-8-sig', errors='replace')
        except Exception as e:
            return jsonify({'success': False, 'error': f'Failed to decode CSV file: {str(e)}'}), 400
    elif request.is_json:
        csv_content = request.json.get('csv_data', '')
    else:
        csv_content = request.form.get('csv_data', '')

    if not csv_content.strip():
        return jsonify({'success': False, 'error': 'Empty CSV content'}), 400

    try:
        reader = csv.DictReader(io.StringIO(csv_content))
    except Exception as e:
        return jsonify({'success': False, 'error': f'Invalid CSV format: {str(e)}'}), 400

    imported = 0
    skipped = 0
    errors = []

    for row_idx, row in enumerate(reader, start=2):
        try:
            row_normalized = {k.strip().lower().replace(' ', '_'): (v.strip() if v else '') for k, v in row.items() if k}

            leadgen_id = (
                row_normalized.get('id') or
                row_normalized.get('lead_id') or
                row_normalized.get('leadgen_id') or
                f"ML-CSV-{secrets.token_hex(6)}"
            )

            # Check duplication
            if MetaLead.query.filter_by(leadgen_id=leadgen_id).first():
                skipped += 1
                continue

            # Extract Name
            cust_name = (
                row_normalized.get('full_name') or
                row_normalized.get('name') or
                row_normalized.get('customer_name') or
                f"{row_normalized.get('first_name', '')} {row_normalized.get('last_name', '')}".strip() or
                'Meta Ads Prospect'
            )

            # Extract Phone
            phone = (
                row_normalized.get('phone_number') or
                row_normalized.get('phone') or
                row_normalized.get('mobile') or
                'Not Provided'
            )

            email = (
                row_normalized.get('email') or
                row_normalized.get('email_address') or
                row_normalized.get('user_email')
            )

            city = (
                row_normalized.get('city') or
                row_normalized.get('location') or
                'Pune'
            )

            address = (
                row_normalized.get('street_address') or
                row_normalized.get('address') or
                row_normalized.get('residence')
            )

            pincode = (
                row_normalized.get('post_code') or
                row_normalized.get('zip_code') or
                row_normalized.get('pincode')
            )

            campaign_name = (
                row_normalized.get('campaign_name') or
                row_normalized.get('campaign') or
                'Meta Ads Campaign'
            )

            ad_name = (
                row_normalized.get('ad_name') or
                row_normalized.get('creative_name')
            )

            form_name = (
                row_normalized.get('form_name') or
                row_normalized.get('form') or
                'Meta Instant Form'
            )

            platform = (
                row_normalized.get('platform') or
                ('instagram' if 'ig' in str(row_normalized.get('ad_name', '')).lower() else 'facebook')
            )

            meta_lead = MetaLead(
                leadgen_id=leadgen_id,
                form_id=row_normalized.get('form_id') or 'CSV_IMPORT',
                ad_id=row_normalized.get('ad_id'),
                campaign_id=row_normalized.get('campaign_id'),
                campaign_name=campaign_name,
                ad_name=ad_name,
                platform=platform,
                customer_name=cust_name,
                phone=phone,
                email=email,
                city=city,
                address=address,
                pincode=pincode,
                plan_interest=row_normalized.get('plan_interest') or '100 Mbps Unlimited Fiber',
                status='new'
            )
            db.session.add(meta_lead)
            imported += 1
        except Exception as row_err:
            errors.append(f"Row {row_idx}: {str(row_err)}")

    try:
        db.session.commit()
    except Exception as commit_err:
        db.session.rollback()
        return jsonify({'success': False, 'error': f"Failed to commit imported leads: {commit_err}"}), 500

    return jsonify({
        'success': True,
        'imported_count': imported,
        'skipped_count': skipped,
        'errors': errors[:10]
    })



# --- Quotations ---
@sales_bp.route('/quotations', methods=['GET'])
@jwt_required()
def get_quotations():
    lead_id = request.args.get('lead_id')
    q_num = request.args.get('quotation_number')
    query = Quotation.query
    if lead_id:
        try:
            lead_id_int = int(lead_id)
            query = query.filter((Quotation.lead_id == lead_id_int) | (Quotation.quotation_number.like(f"%{lead_id}%")))
        except (ValueError, TypeError):
            query = query.filter((Quotation.lead_id == lead_id) | (Quotation.quotation_number.like(f"%{lead_id}%")))
    if q_num:
        query = query.filter_by(quotation_number=q_num)
    
    quotations = query.order_by(Quotation.created_at.desc()).limit(100).all()
    return jsonify([q.to_dict() for q in quotations])


@sales_bp.route('/quotations', methods=['POST'])
@jwt_required()
@permission_required('sales:write')
def create_quotation():
    data = request.json or {}
    
    # Check if this is an update request for an existing quotation
    existing_id = data.get('id') or data.get('quotation_id')
    if existing_id:
        try:
            return update_quotation(int(existing_id))
        except Exception:
            pass

    q_num = (data.get('quotation_number') or '').strip()
    if q_num:
        existing_by_num = Quotation.query.filter_by(quotation_number=q_num).first()
        if existing_by_num:
            return update_quotation(existing_by_num.id)
    
    lead_id = data.get('lead_id')
    lead = None
    if lead_id:
        try:
            lead = Lead.query.get(int(lead_id))
        except Exception:
            lead = None
        if not data.get('is_new_revision'):
            try:
                existing_by_lead = Quotation.query.filter_by(lead_id=int(lead_id)).first()
                if existing_by_lead:
                    return update_quotation(existing_by_lead.id)
            except Exception:
                pass
        
    # Auto-generate quotation number if not provided
    if not q_num:
        now = datetime.utcnow()
        year = now.year
        next_year = (year + 1) % 100
        fy_str = f"{year}-{next_year:02d}"
        prefix_q = f"JTPL/LL/{fy_str}/"
        existing_q = db.session.query(Quotation.quotation_number).filter(Quotation.quotation_number.like(f"{prefix_q}%")).all()
        max_qseq = 0
        for (qn,) in existing_q:
            if qn and qn.startswith(prefix_q) and qn[len(prefix_q):].isdigit():
                val = int(qn[len(prefix_q):])
                if val > max_qseq:
                    max_qseq = val
        next_qseq = max_qseq + 1
        q_num = f"{prefix_q}{next_qseq:04d}"
        while Quotation.query.filter_by(quotation_number=q_num).first():
            next_qseq += 1
            q_num = f"{prefix_q}{next_qseq:04d}"
        
    # Dates
    issue_date = datetime.utcnow()
    valid_until = issue_date + timedelta(days=15)
    if data.get('issue_date'):
        try:
            issue_date = datetime.fromisoformat(data['issue_date'])
        except Exception:
            pass
    if data.get('valid_until'):
        try:
            valid_until = datetime.fromisoformat(data['valid_until'])
        except Exception:
            pass

    items = data.get('items', [])
    items_json = json.dumps(items) if isinstance(items, list) else str(items)
    
    total_amount = float(data.get('total_amount', 0.0))
    quarterly_amount = float(data.get('quarterly_amount', total_amount))
    
    new_quote = Quotation(
        quotation_number=q_num,
        lead_id=lead.id if lead else None,
        customer_name=data.get('customer_name') or (lead.name if lead else ''),
        phone=data.get('phone') or (lead.phone if lead else ''),
        email=data.get('email') or (lead.email if lead else ''),
        address=data.get('address') or (lead.address if lead else ''),
        service_title=data.get('service_title', '1. INTERNET LEASED LINE & IP SERVICES'),
        items_json=items_json,
        total_amount=total_amount,
        quarterly_amount=quarterly_amount,
        billing_terms=data.get('billing_terms', 'Billing: Quarterly (Cash) | Payment Terms: 50% Advance Payment.'),
        signatory_name=data.get('signatory_name', 'Nikhil Kadam'),
        signatory_title=data.get('signatory_title', 'Authorised Signatory'),
        seller_name=data.get('seller_name') or 'JOITEX TELECOM PRIVATE LIMITED',
        seller_cin=data.get('seller_cin') or 'U64200PN2021PTC199845',
        seller_gstin=data.get('seller_gstin') or '27AABCJ9821L1ZM',
        seller_address=data.get('seller_address') or 'Office No 11, Upper Ground Floor, Ganesh Vishwa Society, Katraj - Kondhwa Rd, Gokul Nagar, Kondhwa Budruk, Pune, Maharashtra 411048',
        seller_phone=data.get('seller_phone') or '+91 97300 02199',
        seller_website=data.get('seller_website') or 'www.joitex.com',
        seller_email=data.get('seller_email') or 'info@joitex.com',
        footer_tagline=data.get('footer_tagline') or 'PEOPLE | NETWORKS | POSSIBILITIES',
        issue_date=issue_date,
        valid_until=valid_until,
        status=data.get('status', 'draft'),
        notes=data.get('notes', '')
    )
    
    db.session.add(new_quote)
    
    # Transition lead status to quoted if currently in pipeline
    if lead and lead.status in ['new', 'feasibility', 'feasibility_passed', 'in_progress']:
        lead.status = 'quoted'
        # Synchronize linked inquiry
        inq = None
        if lead.inquiry_id:
            inq = Inquiry.query.get(lead.inquiry_id)
        elif lead.inquiry_number:
            inq = Inquiry.query.filter_by(inquiry_number=lead.inquiry_number).first()
        elif lead.phone:
            inq = Inquiry.query.filter_by(phone=lead.phone).first()
        if inq:
            inq.status = 'quoted'
            inq.lead_id = lead.id
            inq.lead_number = lead.lead_number
        
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.warning(f"[Sales Quotations] Initial commit error: {e}. Resolving...")
        if q_num:
            conflicting_q = Quotation.query.filter_by(quotation_number=q_num).first()
            if conflicting_q:
                return update_quotation(conflicting_q.id)
        logger.error(f"[Sales Quotations] Failed to save quotation: {e}")
        return jsonify({'error': 'Failed to save quotation'}), 500
    
    return jsonify({
        'success': True,
        'message': f"Quotation {new_quote.quotation_number} generated successfully",
        'quotation': new_quote.to_dict()
    }), 201


@sales_bp.route('/quotations/<int:id>', methods=['PUT', 'PATCH'])
@jwt_required()
@permission_required('sales:write')
def update_quotation(id):
    quote = Quotation.query.get_or_404(id)
    data = request.json or {}

    new_q_num = data.get('quotation_number')
    if new_q_num and new_q_num != quote.quotation_number:
        existing = Quotation.query.filter_by(quotation_number=new_q_num).first()
        if existing and existing.id != quote.id:
            return jsonify({'error': f"Quotation number {new_q_num} already exists"}), 400
        quote.quotation_number = new_q_num

    if 'customer_name' in data:
        quote.customer_name = data['customer_name']
    if 'phone' in data:
        quote.phone = data['phone']
    if 'email' in data:
        quote.email = data['email']
    if 'address' in data:
        quote.address = data['address']
    if 'service_title' in data:
        quote.service_title = data['service_title']
    if 'items' in data:
        items = data['items']
        quote.items_json = json.dumps(items) if isinstance(items, list) else str(items)
    if 'total_amount' in data:
        quote.total_amount = float(data['total_amount'] or 0.0)
    if 'quarterly_amount' in data:
        quote.quarterly_amount = float(data['quarterly_amount'] or quote.total_amount)
    if 'billing_terms' in data:
        quote.billing_terms = data['billing_terms']
    if 'signatory_name' in data:
        quote.signatory_name = data['signatory_name']
    if 'signatory_title' in data:
        quote.signatory_title = data['signatory_title']
    if 'seller_name' in data:
        quote.seller_name = data['seller_name']
    if 'seller_cin' in data:
        quote.seller_cin = data['seller_cin']
    if 'seller_gstin' in data:
        quote.seller_gstin = data['seller_gstin']
    if 'seller_address' in data:
        quote.seller_address = data['seller_address']
    if 'seller_phone' in data:
        quote.seller_phone = data['seller_phone']
    if 'seller_website' in data:
        quote.seller_website = data['seller_website']
    if 'seller_email' in data:
        quote.seller_email = data['seller_email']
    if 'footer_tagline' in data:
        quote.footer_tagline = data['footer_tagline']
    if 'status' in data:
        quote.status = data['status']
    if 'notes' in data:
        quote.notes = data['notes']

    if data.get('issue_date'):
        try:
            quote.issue_date = datetime.fromisoformat(data['issue_date'])
        except Exception:
            pass
    if data.get('valid_until'):
        try:
            quote.valid_until = datetime.fromisoformat(data['valid_until'])
        except Exception:
            pass

    quote.updated_at = datetime.utcnow()

    if quote.lead_id:
        lead = Lead.query.get(quote.lead_id)
        if lead and lead.status in ['new', 'feasibility', 'feasibility_passed', 'in_progress']:
            lead.status = 'quoted'

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Sales Quotations] Failed to update quotation {id}: {e}")
        return jsonify({'error': 'Failed to update quotation'}), 500

    return jsonify({
        'success': True,
        'message': f"Quotation {quote.quotation_number} updated successfully",
        'quotation': quote.to_dict()
    }), 200


@sales_bp.route('/quotations/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('sales:write')
def delete_quotation(id):
    quote = Quotation.query.get_or_404(id)
    lead_id = quote.lead_id
    q_num = quote.quotation_number

    db.session.delete(quote)

    if lead_id:
        remaining = Quotation.query.filter(Quotation.lead_id == lead_id, Quotation.id != id).count()
        if remaining == 0:
            lead = Lead.query.get(lead_id)
            if lead and lead.status == 'quoted':
                lead.status = 'new'

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Sales Quotations] Failed to delete quotation {id}: {e}")
        return jsonify({'error': 'Failed to delete quotation'}), 500

    return jsonify({
        'success': True,
        'message': f"Quotation {q_num} deleted successfully"
    }), 200


def amount_to_inr_words(amount):
    """
    Convert numerical amount into Indian currency words.
    Strictly Rule 1 compliant (Zero Emojis).
    """
    try:
        amount = float(amount)
    except (ValueError, TypeError):
        return "Zero Rupees Only"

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


def generate_quotation_pdf(quote):
    """
    Generate official A4 corporate vector PDF for Sales Quotations matching
    JoitexLetterhead.presets.commercialProposal with pure vector graphics,
    official company credentials, SVG branding, and executive styling.
    Strictly adheres to Rule 1 (Zero Emojis Policy) and Rule 8 (IST Timezone).
    Returns (pdf_bytes, filename).
    """
    from app.services_quotation_pdf import generate_quotation_pdf as _engine_generate
    return _engine_generate(quote)


@sales_bp.route('/quotations/<int:id>', methods=['GET'])
@jwt_required()
def get_quotation_by_id(id):
    quote = Quotation.query.get_or_404(id)
    return jsonify(quote.to_dict())


@sales_bp.route('/quotations/<int:id>/pdf', methods=['GET'])
@sales_bp.route('/quotations/pdf', methods=['GET'])
@jwt_required()
def download_quotation_pdf(id=None):
    """
    Download or preview the official corporate ReportLab PDF for a Sales Quotation.
    """
    quote = None
    if id:
        quote = Quotation.query.get(id)
    elif request.args.get('id'):
        quote = Quotation.query.get(request.args.get('id'))
    elif request.args.get('quotation_number'):
        quote = Quotation.query.filter_by(quotation_number=request.args.get('quotation_number')).first()

    if not quote:
        return jsonify({'error': 'Quotation not found'}), 404

    try:
        pdf_bytes, filename = generate_quotation_pdf(quote)
        return Response(
            pdf_bytes,
            mimetype='application/pdf',
            headers={
                'Content-Disposition': f'inline; filename="{filename}"',
                'Content-Length': str(len(pdf_bytes))
            }
        )
    except Exception as e:
        logger.error(f"[Sales Quotation PDF] Error generating PDF for quote {quote.id}: {e}")
        return jsonify({'error': f'Failed to generate quotation PDF: {str(e)}'}), 500


@sales_bp.route('/quotations/<int:id>/send-email', methods=['POST'])
@sales_bp.route('/quotations/send-email', methods=['POST'])
@jwt_required()
@permission_required('sales:write')
def send_quotation_email(id=None):
    """
    Send official quotation via Direct SMTP Email to client with attached quotation PDF.
    Strictly Rule 1 compliant (Zero Emojis Policy).
    Uses EMAIL ONLY: WhatsApp, Telegram, and SMS broadcasts are completely bypassed.
    """
    data = request.json or {}
    quote = None
    if id:
        quote = Quotation.query.get(id)
    elif data.get('quotation_id'):
        quote = Quotation.query.get(data.get('quotation_id'))
    elif data.get('quotation_number'):
        quote = Quotation.query.filter_by(quotation_number=data.get('quotation_number')).first()

    if not quote:
        return jsonify({'error': 'Quotation not found'}), 404

    recipient = (data.get('recipient_email') or quote.email or '').strip()
    if not recipient:
        return jsonify({'error': 'Recipient email is required'}), 400

    subject = data.get('subject') or f"Official Quotation - Joitex Telecom Pvt Ltd ({quote.quotation_number})"
    body = (data.get('message_body') or '').strip()
    if not body:
        body = (
            "Dear Sir/Madam,\n\n"
            "Greetings from Joitex!\n\n"
            "Please find attached the quotation PDF for your reference. Kindly review the details and let us know if you have any questions or require further clarification.\n\n"
            "We look forward to your response and the opportunity to work with you.\n\n"
            "Thank you for your time and consideration.\n\n"
            "Best regards,\n"
            "Team Joitex\n"
            "Joitex Telecom Pvt. Ltd."
        )

    # Generate official ReportLab PDF attachment
    try:
        pdf_bytes, pdf_filename = generate_quotation_pdf(quote)
    except Exception as pdf_err:
        logger.error(f"[Sales Quotation PDF] Error generating quotation PDF: {pdf_err}")
        return jsonify({'error': f'Failed to generate quotation PDF: {str(pdf_err)}'}), 500

    # Format into executive Joitex branded HTML email if not already full HTML
    from app.services_notification import generate_email_html, send_smtp_email, log_notification
    context_data = {
        'reference_id': quote.quotation_number,
        'client_name': quote.customer_name or recipient,
        'amount': f"{quote.total_amount:,.2f}" if quote.total_amount else "0.00",
        'service_title': quote.service_title or "Enterprise Internet Leased Line"
    }

    if '<html' not in body.lower():
        body_to_send = generate_email_html(subject, body, 'SALES_QUOTE_SHARE', context_data)
    else:
        body_to_send = body

    # STRICT DIRECT EMAIL ONLY: Use centralized send_smtp_email with PDF attachment.
    # Never broadcast to WhatsApp, Telegram, or other notification channels.
    success, msg = send_smtp_email(
        to_email=recipient,
        subject=subject,
        body_text=body,
        body_html=body_to_send,
        attachment_bytes=pdf_bytes,
        attachment_filename=pdf_filename
    )

    # Log into NotificationLog (Manual Direct Email)
    try:
        log_notification(
            channel="EMAIL",
            dispatch_type="MANUAL_DIRECT",
            recipient=recipient,
            event_key="SALES_QUOTE_SHARE",
            message_body=body,
            subject=subject,
            reference_id=quote.quotation_number,
            status="SENT" if success else "FAILED",
            error_details=None if success else msg
        )
    except Exception as log_err:
        logger.warning(f"[Sales Quotation Log] Could not record notification log: {log_err}")

    # Record Audit Log
    try:
        from flask_jwt_extended import get_jwt_identity
        user_identity = get_jwt_identity()
        user_id = user_identity.get('id') if isinstance(user_identity, dict) else None
        user_name = user_identity.get('username') if isinstance(user_identity, dict) else (str(user_identity) if user_identity else 'System')
        from app.services_inventory import log_audit
        log_audit(
            user_id=user_id or 1,
            user_name=user_name,
            action='SEND_QUOTATION_EMAIL',
            module='SALES',
            record_id=quote.quotation_number,
            new_val=f"Recipient: {recipient} | Subject: {subject} | Attachment: {pdf_filename} | Status: {'SENT' if success else 'FAILED'}"
        )
    except Exception as audit_err:
        logger.warning(f"[Sales Quotation Audit] Could not record audit log: {audit_err}")

    if not success:
        logger.warning(f"[Sales Quotation Email] SMTP dispatch failed: {msg}")
        return jsonify({
            'success': False,
            'error': f"Failed to send email via SMTP: {msg}. Please verify SMTP settings in System Settings.",
            'attachment_name': pdf_filename
        }), 502

    quote.status = 'sent'
    if quote.lead_id:
        lead = Lead.query.get(quote.lead_id)
        if lead and lead.status != 'converted':
            lead.status = 'quoted'

    try:
        db.session.commit()
    except Exception as commit_err:
        db.session.rollback()
        logger.error(f"[Sales Quotation Email] DB commit error: {commit_err}")

    return jsonify({
        'success': True,
        'message': f"Quotation {quote.quotation_number} and PDF attachment successfully dispatched to {recipient}",
        'attachment_name': pdf_filename,
        'quotation': quote.to_dict()
    })





# ==============================================================================
# SALES SCHEDULED CALLBACKS & MULTI-CHANNEL REMINDERS
# ==============================================================================

@sales_bp.route('/callbacks', methods=['GET'])
@jwt_required()
@permission_required('sales:read')
def get_sales_callbacks():
    """
    Retrieve scheduled callbacks for Sales leads and customers with filtering
    (today, due, upcoming, overdue, completed, all) and KPI counters.
    """
    from app.models_inquiry import InquiryCallback
    now_utc = datetime.utcnow()
    now_ist_dt = now_ist()
    today_ist_date = now_ist_dt.date()

    filter_type = request.args.get('filter', 'all').strip().lower()
    priority_filter = request.args.get('priority', '').strip().lower()
    status_filter = request.args.get('status', '').strip().lower()
    search = request.args.get('search', '').strip()
    lead_id = request.args.get('lead_id', type=int)

    query = InquiryCallback.query.filter(
        (InquiryCallback.module == 'sales') |
        (InquiryCallback.lead_id != None) |
        ((InquiryCallback.module == None) & (InquiryCallback.inquiry_id == None))
    )

    if lead_id:
        query = query.filter(InquiryCallback.lead_id == lead_id)

    if priority_filter and priority_filter in ('normal', 'urgent'):
        query = query.filter(InquiryCallback.priority == priority_filter)

    if status_filter and status_filter in ('scheduled', 'completed', 'cancelled'):
        query = query.filter(InquiryCallback.status == status_filter)

    # Filter by timeframe
    if filter_type == 'due':
        query = query.filter(
            InquiryCallback.status == 'scheduled',
            InquiryCallback.scheduled_time <= now_utc + timedelta(minutes=15)
        )
    elif filter_type == 'overdue':
        query = query.filter(
            InquiryCallback.status == 'scheduled',
            InquiryCallback.scheduled_time < now_utc - timedelta(minutes=15)
        )
    elif filter_type == 'today':
        ist_today_start = datetime.combine(today_ist_date, datetime.min.time())
        ist_today_end = datetime.combine(today_ist_date, datetime.max.time())
        utc_start = ist_today_start - timedelta(hours=5, minutes=30)
        utc_end = ist_today_end - timedelta(hours=5, minutes=30)
        query = query.filter(
            InquiryCallback.status == 'scheduled',
            InquiryCallback.scheduled_time >= utc_start,
            InquiryCallback.scheduled_time <= utc_end
        )
    elif filter_type == 'upcoming':
        query = query.filter(
            InquiryCallback.status == 'scheduled',
            InquiryCallback.scheduled_time > now_utc + timedelta(minutes=15)
        )
    elif filter_type == 'completed':
        query = query.filter(InquiryCallback.status == 'completed')

    if search:
        s_term = f"%{search}%"
        query = query.filter(
            InquiryCallback.customer_name.ilike(s_term) |
            InquiryCallback.phone.ilike(s_term) |
            InquiryCallback.lead_number.ilike(s_term) |
            InquiryCallback.reason.ilike(s_term) |
            InquiryCallback.notes.ilike(s_term)
        )

    callbacks = query.order_by(InquiryCallback.scheduled_time.asc()).limit(300).all()

    # Aggregate KPI counters
    base_count_q = InquiryCallback.query.filter(
        (InquiryCallback.module == 'sales') |
        (InquiryCallback.lead_id != None) |
        ((InquiryCallback.module == None) & (InquiryCallback.inquiry_id == None))
    )
    total_sched = base_count_q.filter(InquiryCallback.status == 'scheduled').count()
    due_count = base_count_q.filter(
        InquiryCallback.status == 'scheduled',
        InquiryCallback.scheduled_time <= now_utc + timedelta(minutes=15),
        InquiryCallback.scheduled_time >= now_utc - timedelta(minutes=15)
    ).count()
    overdue_count = base_count_q.filter(
        InquiryCallback.status == 'scheduled',
        InquiryCallback.scheduled_time < now_utc - timedelta(minutes=15)
    ).count()

    ist_today_start = datetime.combine(today_ist_date, datetime.min.time())
    ist_today_end = datetime.combine(today_ist_date, datetime.max.time())
    utc_today_start = ist_today_start - timedelta(hours=5, minutes=30)
    utc_today_end = ist_today_end - timedelta(hours=5, minutes=30)

    today_count = base_count_q.filter(
        InquiryCallback.status == 'scheduled',
        InquiryCallback.scheduled_time >= utc_today_start,
        InquiryCallback.scheduled_time <= utc_today_end
    ).count()

    completed_today_count = base_count_q.filter(
        InquiryCallback.status == 'completed',
        InquiryCallback.completed_at >= utc_today_start,
        InquiryCallback.completed_at <= utc_today_end
    ).count()

    all_total = base_count_q.count()

    return jsonify({
        'success': True,
        'callbacks': [c.to_dict() for c in callbacks],
        'counters': {
            'total_scheduled': total_sched,
            'due_now': due_count,
            'overdue': overdue_count,
            'today': today_count,
            'completed_today': completed_today_count,
            'all_total': all_total
        }
    }), 200


@sales_bp.route('/callbacks', methods=['POST'])
@jwt_required()
@permission_required('sales:write')
def schedule_sales_callback():
    """
    Schedule a customer follow-up callback window for a sales lead or prospect.
    Synchronizes callback state to the linked Lead and supports instant or scheduled reminders.
    """
    from app.models_inquiry import InquiryCallback
    from flask_jwt_extended import get_jwt_identity
    data = request.get_json(silent=True) or {}

    customer_name = (data.get('customer_name') or '').strip()
    phone = (data.get('phone') or '').strip()
    scheduled_time_raw = (data.get('scheduled_time') or '').strip()
    reason = (data.get('reason') or 'Customer Busy').strip()
    notes = (data.get('notes') or '').strip()
    priority = (data.get('priority') or 'normal').strip().lower()
    lead_id = data.get('lead_id')

    if not phone and not customer_name and not lead_id:
        return jsonify({'success': False, 'error': 'Customer name, phone, or Lead ID is required'}), 400

    lead = None
    if lead_id:
        try:
            lead = Lead.query.get(int(lead_id))
        except (ValueError, TypeError):
            lead = None

    if lead:
        if not customer_name:
            customer_name = lead.name or "Prospective Customer"
        if not phone:
            phone = lead.phone or ""

    if not customer_name or not phone:
        return jsonify({'success': False, 'error': 'Customer Name and Phone Number are required'}), 400

    if not scheduled_time_raw:
        return jsonify({'success': False, 'error': 'Scheduled date and time is required'}), 400

    scheduled_dt = None
    time_formats = [
        '%Y-%m-%dT%H:%M:%S',
        '%Y-%m-%dT%H:%M',
        '%Y-%m-%d %H:%M:%S',
        '%Y-%m-%d %H:%M',
        '%d-%m-%Y %H:%M',
        '%d/%m/%Y %H:%M'
    ]
    for fmt in time_formats:
        try:
            parsed = datetime.strptime(scheduled_time_raw, fmt)
            scheduled_dt = parsed - timedelta(hours=5, minutes=30)
            break
        except ValueError:
            continue

    if not scheduled_dt:
        return jsonify({'success': False, 'error': 'Invalid datetime format. Expected YYYY-MM-DDTHH:MM'}), 400

    identity = get_jwt_identity()
    user = None
    if identity:
        if isinstance(identity, int) or (isinstance(identity, str) and identity.isdigit()):
            user = User.query.get(int(identity))
        else:
            user = User.query.filter_by(email=str(identity)).first()

    agent_id = user.id if user else None
    agent_name = (data.get('agent_name') or (user.name if user else 'Sales Executive')).strip()

    new_cb = InquiryCallback(
        module='sales',
        lead_id=lead.id if lead else None,
        lead_number=lead.lead_number if lead else None,
        customer_name=customer_name,
        phone=phone,
        scheduled_time=scheduled_dt,
        reason=reason,
        notes=notes,
        status='scheduled',
        priority='urgent' if priority == 'urgent' else 'normal',
        agent_id=agent_id,
        agent_name=agent_name
    )
    db.session.add(new_cb)

    if lead:
        lead.callback_time = scheduled_dt
        lead.callback_status = 'scheduled'
        lead.callback_notes = notes or reason

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Sales Callback Error] Failed to schedule callback: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Database error saving scheduled callback'}), 500

    try:
        from app import socketio
        if socketio:
            socketio.emit('callback_scheduled', new_cb.to_dict())
    except Exception as se:
        logger.warning(f"SocketIO emission failed: {se}")

    send_immediate = bool(data.get('send_immediate_reminder'))
    cb_time_ist = (scheduled_dt + timedelta(hours=5, minutes=30)).strftime('%d-%m-%Y %I:%M %p IST')
    cb_note = notes or reason or "Sales Follow-up"
    lead_addr = (getattr(lead, 'address', None) or getattr(lead, 'city', None) or "Pune Metropolitan").strip() if lead else "Pune Metropolitan"
    context = {
        "event_title": "Scheduled Callback Due",
        "lead_id": f"CB-{new_cb.id}",
        "lead_no": f"CB-{new_cb.id}",
        "lead_number": getattr(lead, 'lead_number', f"CB-{new_cb.id}") if lead else f"CB-{new_cb.id}",
        "lead_name": customer_name,
        "contact_name": customer_name,
        "name": customer_name,
        "customer_name": customer_name,
        "phone": phone,
        "contact_phone": phone,
        "source": "Scheduled Callback",
        "details": f"Due at {cb_time_ist}. Notes: {cb_note}",
        "area": lead_addr,
        "callback_time_ist": cb_time_ist,
        "notes": cb_note,
        "executive_name": agent_name,
        "assigned_to": agent_name,
        "timestamp_ist": now_ist().strftime("%d-%m-%Y %H:%M IST")
    }

    try:
        from app.services_notification import dispatch_event_notification
        dispatch_event_notification(
            event_key="SALES_CALLBACK_DUE",
            context=context,
            reference_id=f"CB-{new_cb.id}",
            operator_id=agent_id,
            operator_name=agent_name,
            async_dispatch=True,
            force=send_immediate
        )
    except Exception as ne:
        logger.warning(f"Automated notification trigger failed: {ne}")

    return jsonify({
        'success': True,
        'message': f"Callback scheduled for {customer_name} at {cb_time_ist}",
        'callback': new_cb.to_dict()
    }), 201


@sales_bp.route('/callbacks/<int:id>', methods=['GET'])
@jwt_required()
@permission_required('sales:read')
def get_sales_callback_by_id(id):
    """Retrieve details of a single scheduled sales callback."""
    from app.models_inquiry import InquiryCallback
    cb = InquiryCallback.query.get_or_404(id)
    return jsonify({
        'success': True,
        'callback': cb.to_dict()
    }), 200


@sales_bp.route('/callbacks/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('sales:write')
def update_sales_callback(id):
    """Universal edit operation for scheduled callback records (Rule 13)."""
    from app.models_inquiry import InquiryCallback
    cb = InquiryCallback.query.get_or_404(id)
    data = request.get_json(silent=True) or {}

    if 'customer_name' in data:
        cb.customer_name = (data['customer_name'] or cb.customer_name).strip()
    if 'phone' in data:
        cb.phone = (data['phone'] or cb.phone).strip()
    if 'reason' in data:
        cb.reason = data['reason']
    if 'notes' in data:
        cb.notes = data['notes']
    if 'priority' in data:
        cb.priority = 'urgent' if data['priority'] == 'urgent' else 'normal'
    if 'status' in data:
        cb.status = data['status']

    if 'scheduled_time' in data and data['scheduled_time']:
        for fmt in ('%Y-%m-%dT%H:%M:%S', '%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M'):
            try:
                parsed = datetime.strptime(data['scheduled_time'], fmt)
                cb.scheduled_time = parsed - timedelta(hours=5, minutes=30)
                break
            except ValueError:
                continue

    if cb.lead:
        cb.lead.callback_time = cb.scheduled_time
        cb.lead.callback_status = cb.status
        cb.lead.callback_notes = cb.notes

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Sales Callback Error] Failed to update callback: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Database error updating callback'}), 500

    try:
        from app import socketio
        if socketio:
            socketio.emit('callback_updated', cb.to_dict())
    except Exception as se:
        logger.warning(f"SocketIO update emission failed: {se}")

    return jsonify({
        'success': True,
        'message': 'Callback updated successfully',
        'callback': cb.to_dict()
    }), 200


@sales_bp.route('/callbacks/<int:id>/complete', methods=['POST'])
@jwt_required()
@permission_required('sales:write')
def complete_sales_callback(id):
    """Mark a sales callback as completed with resolution / outcome notes."""
    from app.models_inquiry import InquiryCallback
    cb = InquiryCallback.query.get_or_404(id)
    data = request.get_json(silent=True) or {}

    outcome_notes = (data.get('outcome_notes') or '').strip()
    cb.status = 'completed'
    cb.completed_at = datetime.utcnow()
    cb.outcome_notes = outcome_notes

    if cb.lead:
        cb.lead.callback_status = 'completed'
        if outcome_notes:
            cb.lead.callback_notes = outcome_notes

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Sales Callback Error] Failed to complete callback: {e}", exc_info=True)
        return jsonify({'success': False, 'error': 'Database error completing callback'}), 500

    try:
        from app import socketio
        if socketio:
            socketio.emit('callback_completed', cb.to_dict())
    except Exception as se:
        logger.warning(f"SocketIO completed emission failed: {se}")

    return jsonify({
        'success': True,
        'message': 'Callback marked as completed',
        'callback': cb.to_dict()
    }), 200


@sales_bp.route('/callbacks/<int:id>/reschedule', methods=['POST'])
@jwt_required()
@permission_required('sales:write')
def reschedule_sales_callback(id):
    """Fast reschedule operation for a scheduled sales callback."""
    from app.models_inquiry import InquiryCallback
    cb = InquiryCallback.query.get_or_404(id)
    data = request.get_json(silent=True) or {}

    scheduled_time_raw = (data.get('scheduled_time') or '').strip()
    if not scheduled_time_raw:
        return jsonify({'success': False, 'error': 'New scheduled time is required'}), 400

    new_dt = None
    for fmt in ('%Y-%m-%dT%H:%M:%S', '%Y-%m-%dT%H:%M', '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M'):
        try:
            parsed = datetime.strptime(scheduled_time_raw, fmt)
            new_dt = parsed - timedelta(hours=5, minutes=30)
            break
        except ValueError:
            continue

    if not new_dt:
        return jsonify({'success': False, 'error': 'Invalid datetime format'}), 400

    cb.scheduled_time = new_dt
    cb.status = 'scheduled'
    if data.get('reason'):
        cb.reason = data['reason']
    if data.get('notes'):
        cb.notes = data['notes']

    if cb.lead:
        cb.lead.callback_time = new_dt
        cb.lead.callback_status = 'scheduled'
        cb.lead.callback_notes = cb.notes

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': 'Database error rescheduling callback'}), 500

    try:
        from app import socketio
        if socketio:
            socketio.emit('callback_updated', cb.to_dict())
    except Exception:
        pass

    cb_time_ist = (new_dt + timedelta(hours=5, minutes=30)).strftime('%d-%m-%Y %I:%M %p IST')
    return jsonify({
        'success': True,
        'message': f"Callback rescheduled to {cb_time_ist}",
        'callback': cb.to_dict()
    }), 200


@sales_bp.route('/callbacks/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('sales:write')
def cancel_sales_callback(id):
    """Cancel a scheduled sales callback (Rule 13)."""
    from app.models_inquiry import InquiryCallback
    cb = InquiryCallback.query.get_or_404(id)

    cb.status = 'cancelled'
    if cb.lead:
        cb.lead.callback_status = 'cancelled'

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': 'Failed to cancel callback'}), 500

    try:
        from app import socketio
        if socketio:
            socketio.emit('callback_updated', cb.to_dict())
    except Exception:
        pass

    return jsonify({
        'success': True,
        'message': 'Callback cancelled successfully'
    }), 200


@sales_bp.route('/callbacks/<int:id>/send-reminder', methods=['POST'])
@jwt_required()
@permission_required('sales:write')
def send_sales_callback_reminder(id):
    """
    Multi-channel reminder engine for scheduled sales callbacks.
    Supports preview/manual sharing (mode=prepare) and automated dispatch across:
    - WhatsApp Direct (to customer)
    - WhatsApp Group (sales team)
    - Telegram Direct / Group (to assigned executive or sales channel)
    - Email (customer or executive)
    - In-App / System Dashboard Alert
    """
    from app.models_inquiry import InquiryCallback
    from urllib.parse import quote_plus
    import re
    from flask_jwt_extended import get_jwt_identity

    cb = InquiryCallback.query.get_or_404(id)
    data = request.get_json(silent=True) or {}
    mode = (data.get('mode') or request.args.get('mode', '')).strip().lower()

    identity = get_jwt_identity()
    user = None
    if identity:
        if isinstance(identity, int) or (isinstance(identity, str) and identity.isdigit()):
            user = User.query.get(int(identity))
        else:
            user = User.query.filter_by(email=str(identity)).first()

    operator_name = user.name if user and user.name else (cb.agent_name or "Sales Executive")
    operator_id = user.id if user else None

    contact_name = cb.customer_name or "Valued Customer"
    contact_phone = (data.get('target_phone') or cb.phone or "").strip()
    contact_email = (data.get('target_email') or (cb.lead.email if cb.lead else "") or (user.email if user else "")).strip()
    custom_note = (data.get('custom_note') or cb.notes or cb.reason or "Scheduled Lead Follow-up").strip()

    cb_utc = cb.scheduled_time.replace(tzinfo=timezone.utc) if cb.scheduled_time and cb.scheduled_time.tzinfo is None else cb.scheduled_time
    cb_ist = cb_utc.astimezone(IST) if cb_utc else None
    cb_time_str = cb_ist.strftime("%d-%m-%Y %I:%M %p IST") if cb_ist else "Scheduled Time"

    lead_addr = (getattr(cb.lead, 'address', None) or getattr(cb.lead, 'city', None) or "Pune Metropolitan").strip() if cb.lead else "Pune Metropolitan"
    lead_id_str = cb.lead_number or (cb.lead.lead_number if cb.lead else f"CB-{cb.id}")
    context = {
        "event_title": "Scheduled Callback Due",
        "lead_id": lead_id_str,
        "lead_no": lead_id_str,
        "lead_number": lead_id_str,
        "lead_name": contact_name,
        "contact_name": contact_name,
        "name": contact_name,
        "customer_name": contact_name,
        "phone": contact_phone,
        "contact_phone": contact_phone,
        "source": "Scheduled Callback",
        "details": f"Due at {cb_time_str}. Notes: {custom_note}",
        "area": lead_addr,
        "callback_time_ist": cb_time_str,
        "notes": custom_note,
        "executive_name": cb.agent_name or operator_name,
        "assigned_to": cb.agent_name or operator_name,
        "service_type": (cb.lead.service_type if cb.lead else "Broadband") or "Broadband",
        "plan_interest": (cb.lead.plan_interest if cb.lead else "") or "Fiber Plan",
        "timestamp_ist": now_ist().strftime("%d-%m-%Y %H:%M IST")
    }

    from app.services_notification import (
        send_whatsapp_cloud_api,
        send_smtp_email,
        format_for_whatsapp,
        dispatch_event_notification,
        log_notification
    )

    wa_message_raw = (
        f"*JOITEX FIBER • CALLBACK DUE REMINDER*\n"
        f"────────────────────────\n"
        f"*Customer:* {contact_name}\n"
        f"*Phone:* {contact_phone}\n"
        f"*Scheduled Time:* {cb_time_str}\n"
        f"*Assigned Executive:* {cb.agent_name or operator_name}\n"
        f"*Notes / Reason:* {custom_note}\n"
        f"────────────────────────\n"
        f"Please connect with the customer promptly to discuss their broadband requirement.\n"
        f"_Joitex Fiber IVM • Sales Operations_"
    )

    tg_message_raw = (
        f"<b>JOITEX FIBER • CALLBACK DUE REMINDER</b>\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"<b>Customer:</b> {contact_name}\n"
        f"<b>Phone:</b> <code>{contact_phone}</code>\n"
        f"<b>Scheduled Time:</b> {cb_time_str}\n"
        f"<b>Assigned Executive:</b> {cb.agent_name or operator_name}\n"
        f"<b>Notes:</b> {custom_note}\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"Action: Connect with prospect immediately."
    )

    email_subject = f"[Joitex Sales Alert] Callback Due: {contact_name} ({cb_time_str})"
    email_body = (
        f"Joitex Fiber IVM - Sales Follow-up Alert\n\n"
        f"Customer Name: {contact_name}\n"
        f"Contact Phone: {contact_phone}\n"
        f"Scheduled Callback Time: {cb_time_str}\n"
        f"Assigned Executive: {cb.agent_name or operator_name}\n"
        f"Follow-up Notes: {custom_note}\n\n"
        f"Status: Prompt follow-up required.\n"
    )

    clean_digits = re.sub(r'\D', '', contact_phone)
    if len(clean_digits) == 10:
        clean_digits = f"91{clean_digits}"
    wa_share_url = f"https://api.whatsapp.com/send?phone={clean_digits}&text={quote_plus(wa_message_raw)}"
    tg_share_url = f"https://t.me/share/url?url=&text={quote_plus(tg_message_raw)}"

    if mode in ('prepare', 'preview', 'manual') or request.args.get('prepare') == 'true':
        return jsonify({
            'success': True,
            'mode': 'prepare',
            'callback_id': cb.id,
            'context': context,
            'channels': {
                'whatsapp': {
                    'text': wa_message_raw,
                    'share_url': wa_share_url,
                    'target_phone': contact_phone
                },
                'telegram': {
                    'text': tg_message_raw,
                    'share_url': tg_share_url
                },
                'email': {
                    'subject': email_subject,
                    'body': email_body,
                    'target_email': contact_email
                },
                'in_app': {
                    'title': f"Callback Due: {contact_name}",
                    'message': f"Scheduled at {cb_time_str}. Notes: {custom_note}"
                }
            }
        }), 200

    requested_channels = data.get('channels')
    dispatch_results = {}

    if requested_channels and isinstance(requested_channels, list):
        for ch in requested_channels:
            ch_lower = str(ch).lower().strip()
            if ch_lower == 'whatsapp_direct':
                if contact_phone:
                    wa_body = format_for_whatsapp(wa_message_raw, "SALES_CALLBACK_DUE")
                    res = send_whatsapp_cloud_api(recipient_phone=contact_phone, message_text=wa_body)
                    success, msg = res
                    dispatch_results['whatsapp_direct'] = {'success': success, 'message': msg}
                    log_notification(
                        channel="WHATSAPP_DIRECT",
                        dispatch_type="MANUAL",
                        recipient=contact_phone,
                        event_key="SALES_CALLBACK_DUE",
                        reference_id=f"CB-{cb.id}",
                        subject="Sales Callback Reminder",
                        message_body=wa_body,
                        status="SENT" if success else "FAILED",
                        error_details=None if success else msg,
                        operator_id=operator_id,
                        operator_name=operator_name
                    )
            elif ch_lower == 'whatsapp_group':
                res = dispatch_event_notification(
                    event_key="SALES_CALLBACK_DUE",
                    context=context,
                    reference_id=f"CB-{cb.id}",
                    operator_id=operator_id,
                    operator_name=operator_name,
                    force=True
                )
                dispatch_results['whatsapp_group'] = res
            elif ch_lower == 'telegram':
                res = dispatch_event_notification(
                    event_key="SALES_CALLBACK_DUE",
                    context=context,
                    reference_id=f"CB-{cb.id}",
                    operator_id=operator_id,
                    operator_name=operator_name,
                    force=True
                )
                dispatch_results['telegram'] = res
            elif ch_lower == 'email':
                target = contact_email or (user.email if user else None)
                if target:
                    success, msg = send_smtp_email(to_email=target, subject=email_subject, body_text=email_body)
                    dispatch_results['email'] = {'success': success, 'message': msg, 'recipient': target}
                    log_notification(
                        channel="EMAIL",
                        dispatch_type="MANUAL",
                        recipient=target,
                        event_key="SALES_CALLBACK_DUE",
                        reference_id=f"CB-{cb.id}",
                        subject=email_subject,
                        message_body=email_body,
                        status="SENT" if success else "FAILED",
                        error_details=None if success else msg,
                        operator_id=operator_id,
                        operator_name=operator_name
                    )
            elif ch_lower == 'in_app':
                try:
                    from app.models import InAppNotification
                    notif = InAppNotification(
                        user_id=operator_id,
                        target_role='sales',
                        title=f"Callback Due: {contact_name}",
                        message=f"Follow-up scheduled for {cb_time_str}. Phone: {contact_phone}. Notes: {custom_note}",
                        category='SALES',
                        event_key='SALES_CALLBACK_DUE',
                        reference_id=f"CB-{cb.id}",
                        module_page='sales/callbacks.html'
                    )
                    db.session.add(notif)
                    db.session.commit()
                    dispatch_results['in_app'] = {'success': True, 'message': 'In-App notification recorded'}
                except Exception as ie:
                    dispatch_results['in_app'] = {'success': False, 'error': str(ie)}
    else:
        result = dispatch_event_notification(
            event_key="SALES_CALLBACK_DUE",
            context=context,
            reference_id=f"CB-{cb.id}",
            operator_id=operator_id,
            operator_name=operator_name,
            force=True
        )
        dispatch_results['unified'] = result

    try:
        from app import socketio
        if socketio:
            socketio.emit('callback_due', cb.to_dict())
    except Exception:
        pass

    return jsonify({
        'success': True,
        'message': f"Callback reminder dispatched for {contact_name}",
        'callback_id': cb.id,
        'dispatch_results': dispatch_results,
        'share_urls': {
            'whatsapp': wa_share_url,
            'telegram': tg_share_url
        }
    }), 200


# =============================================================================
# ENTERPRISE LEASED LINE SPECIAL COMMAND CENTER
# =============================================================================

def _is_leased_line_record(service_type=None, plan_interest=None, notes=None, campaign_name=None, message=None, form_name=None):
    """
    Check if a lead or inquiry represents a dedicated Leased Line / ILL / Enterprise DIA requirement.
    Filters out ordinary home/residential broadband unless leased line is explicitly identified.
    """
    corpus = f"{service_type or ''} {plan_interest or ''} {notes or ''} {campaign_name or ''} {message or ''} {form_name or ''}".lower()
    keywords = [
        'leased', 'lease line', 'leased line', 'ill', '1:1 cir', 'cir 1:1',
        'dedicated internet', 'dedicated leased', 'point to point', 'p2p',
        'leased_line', 'enterprise leased'
    ]
    return any(kw in corpus for kw in keywords)


def _extract_bandwidth_mbps(bw_str):
    """Parse bandwidth speed in numerical Mbps from arbitrary string description."""
    if not bw_str:
        return 100
    bw_clean = str(bw_str).lower().strip()
    import re
    # Check for Gbps
    gb_match = re.search(r'(\d+(?:\.\d+)?)\s*(?:gbps|gb|g)', bw_clean)
    if gb_match:
        try:
            return int(float(gb_match.group(1)) * 1000)
        except Exception:
            pass
    # Check for Mbps
    mb_match = re.search(r'(\d+)\s*(?:mbps|mb|m)?', bw_clean)
    if mb_match:
        try:
            return int(mb_match.group(1))
        except Exception:
            pass
    return 100


def _normalize_leased_line_item(item_type, obj):
    """Format diverse models into a unified Leased Line data transfer object."""
    company_name = ''
    customer_name = ''
    phone = ''
    email = ''
    address = ''
    city = ''
    pincode = ''
    bandwidth = '100 Mbps (1:1 CIR Dedicated)'
    bandwidth_mbps = 100
    service_type = 'Internet Leased Line (1:1 CIR)'
    mrc = 0.0
    otc = 0.0
    static_ips = '4 (/30)'
    sla = '99.9%'
    contract_months = 12
    notes_clean = ''
    status = 'new'
    lead_number = ''
    created_at = None
    updated_at = None
    converted_lead_id = None
    converted_lead_number = None
    source_channel = 'direct'
    raw_details = {}

    if item_type == 'lead':
        lead_number = obj.lead_number or f"L-{obj.id}"
        customer_name = obj.name or ''
        phone = obj.phone or ''
        email = obj.email or ''
        address = obj.address or ''
        city = obj.city or 'Pune'
        pincode = obj.pincode or ''
        bandwidth = obj.plan_interest or '100 Mbps (1:1 CIR Dedicated)'
        bandwidth_mbps = _extract_bandwidth_mbps(bandwidth)
        service_type = obj.service_type or 'Internet Leased Line (1:1 CIR)'
        status = obj.status or 'new'
        source_channel = obj.source or 'direct'
        created_at = obj.created_at
        updated_at = obj.updated_at
        notes_clean = obj.notes or ''

        # Parse enterprise metadata from notes if present
        if obj.notes:
            try:
                if obj.notes.strip().startswith('{'):
                    meta = json.loads(obj.notes)
                    if isinstance(meta, dict):
                        ent = meta.get('enterprise_meta', {})
                        company_name = ent.get('company_name') or ''
                        bandwidth = ent.get('bandwidth') or bandwidth
                        bandwidth_mbps = ent.get('bandwidth_mbps') or _extract_bandwidth_mbps(bandwidth)
                        mrc = float(ent.get('mrc') or 0.0)
                        otc = float(ent.get('otc') or 0.0)
                        static_ips = str(ent.get('static_ips') or '4 (/30)')
                        sla = ent.get('sla') or '99.9%'
                        contract_months = int(ent.get('contract_months') or 12)
                        notes_clean = meta.get('notes') or ''
                        raw_details = ent
            except Exception:
                pass

        if '(' in customer_name and ')' in customer_name:
            parts = customer_name.split('(')
            customer_name = parts[0].strip()
            if not company_name:
                company_name = parts[1].split(')')[0].strip()

    elif item_type == 'google_lead':
        lead_number = obj.lead_id or f"GL-{obj.id:05d}"
        company_name = obj.company_name or ''
        customer_name = obj.customer_name or f"{obj.first_name or ''} {obj.last_name or ''}".strip()
        phone = obj.phone or ''
        email = obj.email or obj.work_email or ''
        address = obj.address or ''
        city = obj.city or 'Pune'
        pincode = obj.pincode or ''
        bandwidth = obj.plan_interest or '100 Mbps (1:1 CIR Dedicated)'
        bandwidth_mbps = _extract_bandwidth_mbps(bandwidth)
        service_type = obj.service_type or 'Internet Leased Line (1:1 CIR)'
        status = obj.status or 'new'
        source_channel = 'google_ads'
        created_at = obj.created_at
        updated_at = obj.updated_at
        converted_lead_id = obj.converted_lead_id
        converted_lead_number = obj.converted_lead_number
        notes_clean = obj.notes or obj.message or ''
        raw_details = {
            'campaign_name': obj.campaign_name or '',
            'adgroup_name': obj.adgroup_name or '',
            'form_name': obj.form_name or '',
            'gcl_id': obj.gcl_id or ''
        }

    elif item_type == 'meta_lead':
        lead_number = f"ML-{obj.id:05d}"
        company_name = getattr(obj, 'company_name', None) or ''
        customer_name = obj.customer_name or ''
        phone = obj.phone or ''
        email = obj.email or ''
        city = obj.city or 'Pune'
        pincode = obj.pincode or ''
        address = obj.city or ''
        bandwidth = obj.plan_interest or '100 Mbps (1:1 CIR Dedicated)'
        bandwidth_mbps = _extract_bandwidth_mbps(bandwidth)
        service_type = obj.service_type or 'Internet Leased Line (1:1 CIR)'
        status = obj.status or 'new'
        source_channel = 'meta_ads'
        created_at = obj.created_at
        converted_lead_id = obj.converted_lead_id
        converted_lead_number = obj.converted_lead_number
        notes_clean = obj.notes or ''
        raw_details = {
            'campaign_name': obj.campaign_name or '',
            'ad_name': obj.ad_name or '',
            'platform': obj.platform or 'facebook'
        }

    elif item_type == 'website_submission':
        lead_number = obj.submission_id or f"WEB-{obj.id:05d}"
        customer_name = obj.customer_name or ''
        phone = obj.phone or ''
        email = obj.email or ''
        address = obj.address or ''
        city = obj.city or 'Pune'
        pincode = obj.pincode or ''
        bandwidth = obj.plan_interest or '100 Mbps (1:1 CIR Dedicated)'
        bandwidth_mbps = _extract_bandwidth_mbps(bandwidth)
        service_type = obj.service_type or 'Internet Leased Line (1:1 CIR)'
        status = obj.status or 'new'
        source_channel = 'website'
        created_at = obj.created_at
        converted_lead_id = obj.converted_lead_id
        converted_lead_number = obj.converted_lead_number
        notes_clean = obj.notes or obj.message or ''
        raw_details = {
            'form_name': obj.form_name or 'Website Form',
            'source_url': obj.source_url or ''
        }

    elif item_type == 'inquiry':
        lead_number = obj.inquiry_number or f"INQ-{obj.id}"
        customer_name = obj.customer_name or ''
        phone = obj.phone or ''
        email = obj.email or ''
        address = obj.address or ''
        city = obj.city or 'Pune'
        pincode = obj.pincode or ''
        bandwidth = obj.plan_details or '100 Mbps (1:1 CIR Dedicated)'
        bandwidth_mbps = _extract_bandwidth_mbps(bandwidth)
        service_type = obj.service_type or 'Internet Leased Line (1:1 CIR)'
        status = obj.status or 'pending'
        source_channel = 'callcenter'
        created_at = obj.created_at
        updated_at = obj.updated_at
        converted_lead_id = obj.lead_id
        converted_lead_number = obj.lead_number
        notes_clean = obj.notes or ''
        raw_details = {
            'created_by': getattr(obj, 'created_by_name', None) or 'Call Center'
        }

    # Fallback MRC estimation if unspecified (standard enterprise market rate in INR)
    if mrc == 0.0:
        if bandwidth_mbps >= 1000:
            mrc = round((bandwidth_mbps / 1000.0) * 65000.0, 2)
        elif bandwidth_mbps >= 500:
            mrc = 38000.0
        elif bandwidth_mbps >= 200:
            mrc = 22000.0
        elif bandwidth_mbps >= 100:
            mrc = 14000.0
        elif bandwidth_mbps >= 50:
            mrc = 8500.0
        else:
            mrc = 6000.0

    # Human-friendly source label
    source_labels = {
        'direct': 'Direct Sales',
        'direct_enterprise': 'Direct Enterprise',
        'manual': 'Direct Sales',
        'referral': 'Customer Referral',
        'website': 'Website Form',
        'google_ads': 'Google Ads',
        'google_forms': 'Google Forms',
        'meta_ads': 'Meta Ads',
        'callcenter': 'Call Center',
        'sales_executive': 'Field Sales'
    }
    source_display = source_labels.get(source_channel, source_channel.replace('_', ' ').title())

    # Format IST timestamps
    c_ist_fmt = None
    u_ist_fmt = None
    if created_at:
        try:
            c_utc = created_at.replace(tzinfo=timezone.utc) if created_at.tzinfo is None else created_at
            c_ist = c_utc.astimezone(IST)
            c_ist_fmt = c_ist.strftime('%d %b %Y, %I:%M %p')
        except Exception:
            c_ist_fmt = str(created_at)

    if updated_at:
        try:
            u_utc = updated_at.replace(tzinfo=timezone.utc) if updated_at.tzinfo is None else updated_at
            u_ist = u_utc.astimezone(IST)
            u_ist_fmt = u_ist.strftime('%d %b %Y, %I:%M %p')
        except Exception:
            u_ist_fmt = str(updated_at)

    cb_time = getattr(obj, 'callback_time', None)
    cb_status = getattr(obj, 'callback_status', None)
    cb_notes = getattr(obj, 'callback_notes', None)
    cb_fmt = None
    if cb_time:
        try:
            cb_utc = cb_time.replace(tzinfo=timezone.utc) if cb_time.tzinfo is None else cb_time
            cb_ist = cb_utc.astimezone(IST)
            cb_fmt = cb_ist.strftime('%d %b %Y, %I:%M %p')
        except Exception:
            cb_fmt = str(cb_time)

    return {
        'id': obj.id,
        'composite_id': f"{item_type}_{obj.id}",
        'item_type': item_type,
        'lead_number': lead_number,
        'company_name': company_name,
        'customer_name': customer_name or company_name or 'Enterprise Prospect',
        'phone': phone,
        'email': email,
        'address': address,
        'city': city or 'Pune',
        'pincode': pincode,
        'service_type': service_type,
        'bandwidth': bandwidth,
        'bandwidth_mbps': bandwidth_mbps,
        'mrc': mrc,
        'otc': otc,
        'static_ips': static_ips,
        'sla': sla,
        'contract_months': contract_months,
        'status': status,
        'source_channel': source_channel,
        'source_display': source_display,
        'notes': notes_clean,
        'raw_details': raw_details,
        'is_converted_lead': bool(item_type == 'lead' or converted_lead_id),
        'converted_lead_id': converted_lead_id,
        'converted_lead_number': converted_lead_number,
        'has_scheduled_callback': bool(cb_time and cb_status == 'scheduled'),
        'callback_time': cb_time.isoformat() if cb_time else None,
        'callback_formatted': cb_fmt,
        'callback_status': cb_status,
        'callback_notes': cb_notes,
        'created_at': created_at.isoformat() if created_at else None,
        'created_at_ist': c_ist_fmt,
        'updated_at': updated_at.isoformat() if updated_at else None,
        'updated_at_ist': u_ist_fmt
    }


@sales_bp.route('/leased-lines', methods=['GET'])
@jwt_required()
@permission_required('sales:read')
def get_leased_lines():
    """
    Retrieve aggregated Leased Line leads and inquiries across all acquisition channels:
    - Direct Sales Leads (Lead model)
    - Website Contact Form Submissions (WebsiteSubmission model)
    - Google Ads Leads (GoogleLead model)
    - Meta Ads Leads (MetaLead model)
    - Call Center Inquiries (Inquiry model)
    Strictly filters to only show records identifying leased lines or dedicated enterprise internet.
    """
    try:
        sync_incoming_channel_leads_to_crm()
    except Exception as e_sync:
        logger.warning(f"[Leased Lines] Pre-sync notice: {e_sync}")

    source_filter = (request.args.get('source') or 'all').lower()
    status_filter = (request.args.get('status') or 'all').lower()
    bandwidth_filter = (request.args.get('bandwidth') or 'all').lower()
    search_query = (request.args.get('search') or '').strip().lower()

    # 1. Query Lead records
    lead_query = Lead.query.filter(
        (Lead.is_deleted == False) | (Lead.is_deleted == None)
    ).all()
    
    # 2. Query Website Submissions
    web_query = WebsiteSubmission.query.all()
    
    # 3. Query Google Leads
    google_query = GoogleLead.query.all()
    
    # 4. Query Meta Leads
    meta_query = MetaLead.query.all()
    
    # 5. Query Inquiries
    inquiry_query = Inquiry.query.all()

    # Track converted lead IDs to prevent duplicate listing
    converted_lead_ids = set()
    items = []

    # Process authoritative leads first
    for lead in lead_query:
        if _is_leased_line_record(lead.service_type, lead.plan_interest, lead.notes, None, None, None):
            items.append(_normalize_leased_line_item('lead', lead))
            if lead.inquiry_id:
                converted_lead_ids.add(f"inquiry_{lead.inquiry_id}")

    # Process Google Leads
    for gl in google_query:
        if _is_leased_line_record(gl.service_type, gl.plan_interest, gl.notes, gl.campaign_name, gl.message, gl.form_name):
            # If already converted and present in lead items, update lead item's company if needed
            if gl.converted_lead_id:
                for itm in items:
                    if itm['item_type'] == 'lead' and itm['id'] == gl.converted_lead_id:
                        if not itm['company_name'] and gl.company_name:
                            itm['company_name'] = gl.company_name
                        if itm['source_channel'] in ('direct', 'manual'):
                            itm['source_channel'] = 'google_ads'
                            itm['source_display'] = 'Google Ads'
                continue
            items.append(_normalize_leased_line_item('google_lead', gl))

    # Process Meta Leads
    for ml in meta_query:
        if _is_leased_line_record(getattr(ml, 'service_type', None), ml.plan_interest, getattr(ml, 'notes', None), ml.campaign_name, None, None):
            if ml.converted_lead_id:
                for itm in items:
                    if itm['item_type'] == 'lead' and itm['id'] == ml.converted_lead_id:
                        c_name = getattr(ml, 'company_name', None)
                        if not itm['company_name'] and c_name:
                            itm['company_name'] = c_name
                        if itm['source_channel'] in ('direct', 'manual'):
                            itm['source_channel'] = 'meta_ads'
                            itm['source_display'] = 'Meta Ads'
                continue
            items.append(_normalize_leased_line_item('meta_lead', ml))

    # Process Website Submissions
    for ws in web_query:
        if _is_leased_line_record(ws.service_type, ws.plan_interest, getattr(ws, 'notes', None), None, ws.message, ws.form_name):
            if ws.converted_lead_id:
                for itm in items:
                    if itm['item_type'] == 'lead' and itm['id'] == ws.converted_lead_id:
                        if itm['source_channel'] in ('direct', 'manual'):
                            itm['source_channel'] = 'website'
                            itm['source_display'] = 'Website Form'
                continue
            items.append(_normalize_leased_line_item('website_submission', ws))

    # Process Inquiries
    for inq in inquiry_query:
        if _is_leased_line_record(inq.service_type, inq.plan_details, inq.notes, None, None, None):
            if inq.lead_id or f"inquiry_{inq.id}" in converted_lead_ids:
                continue
            items.append(_normalize_leased_line_item('inquiry', inq))

    # Compute overall stats before filtering
    total_leads_count = len(items)
    new_count = sum(1 for itm in items if itm['status'] in ('new', 'pending'))
    feasibility_count = sum(1 for itm in items if itm['status'] in ('feasibility', 'feasibility_passed', 'in_progress'))
    quoted_count = sum(1 for itm in items if itm['status'] == 'quoted')
    converted_count = sum(1 for itm in items if itm['status'] in ('converted', 'installed'))
    total_bandwidth_mbps = sum(itm.get('bandwidth_mbps', 0) for itm in items)
    total_bandwidth_gbps = round(total_bandwidth_mbps / 1000.0, 2)
    total_pipeline_mrc = round(sum(itm.get('mrc', 0.0) for itm in items), 2)

    by_source = {
        'all': total_leads_count,
        'direct': sum(1 for itm in items if itm['source_channel'] in ('direct', 'direct_enterprise', 'manual', 'referral', 'sales_executive')),
        'website': sum(1 for itm in items if itm['source_channel'] == 'website'),
        'google_ads': sum(1 for itm in items if itm['source_channel'] in ('google_ads', 'google_forms')),
        'meta_ads': sum(1 for itm in items if itm['source_channel'] == 'meta_ads'),
        'callcenter': sum(1 for itm in items if itm['source_channel'] == 'callcenter')
    }

    # Apply search filter
    if search_query:
        items = [
            itm for itm in items
            if (search_query in (itm['company_name'] or '').lower() or
                search_query in (itm['customer_name'] or '').lower() or
                search_query in (itm['phone'] or '').lower() or
                search_query in (itm['email'] or '').lower() or
                search_query in (itm['lead_number'] or '').lower() or
                search_query in (itm['city'] or '').lower() or
                search_query in (itm['address'] or '').lower())
        ]

    # Apply source channel filter
    if source_filter != 'all':
        if source_filter == 'direct':
            items = [itm for itm in items if itm['source_channel'] in ('direct', 'direct_enterprise', 'manual', 'referral', 'sales_executive')]
        elif source_filter in ('google', 'google_ads'):
            items = [itm for itm in items if itm['source_channel'] in ('google_ads', 'google_forms')]
        elif source_filter in ('meta', 'meta_ads'):
            items = [itm for itm in items if itm['source_channel'] == 'meta_ads']
        elif source_filter == 'website':
            items = [itm for itm in items if itm['source_channel'] == 'website']
        elif source_filter in ('callcenter', 'inquiry'):
            items = [itm for itm in items if itm['source_channel'] == 'callcenter']

    # Apply status filter
    if status_filter != 'all':
        if status_filter == 'new':
            items = [itm for itm in items if itm['status'] in ('new', 'pending')]
        elif status_filter == 'feasibility':
            items = [itm for itm in items if itm['status'] in ('feasibility', 'feasibility_passed')]
        elif status_filter in ('converted', 'installed'):
            items = [itm for itm in items if itm['status'] in ('converted', 'installed')]
        else:
            items = [itm for itm in items if itm['status'] == status_filter]

    # Apply bandwidth filter
    if bandwidth_filter != 'all':
        if bandwidth_filter == 'lt_100':
            items = [itm for itm in items if itm.get('bandwidth_mbps', 0) < 100]
        elif bandwidth_filter == '100_500':
            items = [itm for itm in items if 100 <= itm.get('bandwidth_mbps', 0) <= 500]
        elif bandwidth_filter == '500_1000':
            items = [itm for itm in items if 500 < itm.get('bandwidth_mbps', 0) <= 1000]
        elif bandwidth_filter == 'gt_1000':
            items = [itm for itm in items if itm.get('bandwidth_mbps', 0) > 1000]

    # Sort by created_at desc
    items.sort(key=lambda x: x.get('created_at') or '', reverse=True)

    return jsonify({
        'success': True,
        'items': items,
        'total': len(items),
        'stats': {
            'total_leads': total_leads_count,
            'new_inquiries': new_count,
            'feasibility_active': feasibility_count,
            'quoted_pipeline': quoted_count,
            'active_converted': converted_count,
            'total_bandwidth_gbps': total_bandwidth_gbps,
            'total_pipeline_mrc': total_pipeline_mrc,
            'by_source': by_source
        }
    }), 200


@sales_bp.route('/leased-lines', methods=['POST'])
@jwt_required()
@permission_required('sales:write')
def create_leased_line_lead():
    """Create a new dedicated Enterprise Leased Line lead."""
    data = request.json or {}
    company_name = (data.get('company_name') or '').strip()
    contact_name = (data.get('contact_name') or data.get('name') or '').strip()
    phone = (data.get('phone') or '').strip()

    if not contact_name and not company_name:
        return jsonify({'error': 'Contact name or company name is required'}), 400
    if not phone:
        return jsonify({'error': 'Phone number is required'}), 400

    custom_plan = (data.get('plan_interest') or data.get('plan') or data.get('custom_plan') or data.get('bandwidth') or 'Business Leased Line').strip()
    bandwidth = custom_plan
    bandwidth_mbps = data.get('bandwidth_mbps') or _extract_bandwidth_mbps(bandwidth)
    mrc = float(data.get('mrc') or 0.0)
    otc = float(data.get('otc') or 0.0)
    static_ips = str(data.get('static_ips') or '')
    sla = str(data.get('sla') or '')
    contract_months = int(data.get('contract_months') or 12)
    user_notes = data.get('notes') or ''
    address = data.get('address') or ''
    city = data.get('city') or 'Pune'
    pincode = data.get('pincode') or ''
    source = data.get('source') or 'manual'
    status = data.get('status') or 'new'
    is_urgent = bool(data.get('is_urgent', False))

    lead_num = generate_lead_number('LL')

    enterprise_meta = {
        'company_name': company_name,
        'bandwidth': bandwidth,
        'bandwidth_mbps': bandwidth_mbps,
        'mrc': mrc,
        'otc': otc,
        'static_ips': static_ips,
        'sla': sla,
        'contract_months': contract_months,
        'created_source': source
    }

    serialized_notes = json.dumps({
        'enterprise_meta': enterprise_meta,
        'notes': user_notes
    })

    full_display_name = f"{contact_name} ({company_name})" if company_name and contact_name else (company_name or contact_name)

    new_lead = Lead(
        lead_number=lead_num,
        name=full_display_name,
        email=data.get('email'),
        phone=phone,
        address=address,
        city=city,
        pincode=pincode,
        service_type='leased_line',
        plan_interest=custom_plan,
        status=status,
        source=source,
        is_urgent=is_urgent,
        notes=serialized_notes if user_notes else '',
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow()
    )

    try:
        db.session.add(new_lead)
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error creating Leased Line lead: {str(e)}", exc_info=True)
        return jsonify({'error': 'Failed to create Leased Line lead'}), 500

    try:
        dispatch_sales_lead_ingest_notification(new_lead, source="Direct Enterprise Leased Line")
    except Exception as e_notif:
        logger.warning(f"Notification dispatch notice: {e_notif}")

    return jsonify({
        'success': True,
        'message': 'Enterprise Leased Line lead created successfully',
        'lead': _normalize_leased_line_item('lead', new_lead)
    }), 201


@sales_bp.route('/leased-lines/<string:item_type>/<int:id>', methods=['GET'])
@jwt_required()
@permission_required('sales:read')
def get_leased_line_detail(item_type, id):
    """Retrieve full details of a specific Leased Line record."""
    obj = None
    if item_type == 'lead':
        obj = Lead.query.get_or_404(id)
    elif item_type == 'google_lead':
        obj = GoogleLead.query.get_or_404(id)
    elif item_type == 'meta_lead':
        obj = MetaLead.query.get_or_404(id)
    elif item_type == 'website_submission':
        obj = WebsiteSubmission.query.get_or_404(id)
    elif item_type == 'inquiry':
        obj = Inquiry.query.get_or_404(id)
    else:
        return jsonify({'error': 'Invalid item type'}), 400

    return jsonify({
        'success': True,
        'item': _normalize_leased_line_item(item_type, obj)
    }), 200


@sales_bp.route('/leased-lines/<string:item_type>/<int:id>', methods=['PUT'])
@jwt_required()
@permission_required('sales:write')
def update_leased_line_item(item_type, id):
    """Update fields on a Leased Line record across any acquisition source."""
    data = request.json or {}
    obj = None

    if item_type == 'lead':
        obj = Lead.query.get_or_404(id)
        if 'name' in data or 'contact_name' in data or 'company_name' in data:
            c_name = data.get('company_name') or ''
            p_name = data.get('contact_name') or data.get('name') or obj.name
            obj.name = f"{p_name} ({c_name})" if c_name and p_name else (c_name or p_name)
        if 'phone' in data:
            obj.phone = data['phone']
        if 'email' in data:
            obj.email = data['email']
        if 'address' in data:
            obj.address = data['address']
        if 'city' in data:
            obj.city = data['city']
        if 'pincode' in data:
            obj.pincode = data['pincode']
        if 'plan_interest' in data or 'plan' in data or 'custom_plan' in data or 'bandwidth' in data:
            obj.plan_interest = (data.get('plan_interest') or data.get('plan') or data.get('custom_plan') or data.get('bandwidth') or '').strip()
        if 'is_urgent' in data:
            obj.is_urgent = bool(data['is_urgent'])
        if 'status' in data:
            obj.status = data['status']

        # Update enterprise metadata in notes
        existing_meta = {}
        existing_user_notes = obj.notes or ''
        if obj.notes and obj.notes.strip().startswith('{'):
            try:
                parsed = json.loads(obj.notes)
                existing_meta = parsed.get('enterprise_meta', {})
                existing_user_notes = parsed.get('notes', '')
            except Exception:
                pass

        if 'company_name' in data:
            existing_meta['company_name'] = data['company_name']
        if 'bandwidth' in data:
            existing_meta['bandwidth'] = data['bandwidth']
            existing_meta['bandwidth_mbps'] = data.get('bandwidth_mbps') or _extract_bandwidth_mbps(data['bandwidth'])
        if 'mrc' in data:
            existing_meta['mrc'] = float(data['mrc'])
        if 'otc' in data:
            existing_meta['otc'] = float(data['otc'])
        if 'static_ips' in data:
            existing_meta['static_ips'] = str(data['static_ips'])
        if 'sla' in data:
            existing_meta['sla'] = data['sla']
        if 'contract_months' in data:
            existing_meta['contract_months'] = int(data['contract_months'])
        if 'notes' in data:
            existing_user_notes = data['notes']

        obj.notes = json.dumps({
            'enterprise_meta': existing_meta,
            'notes': existing_user_notes
        })
        obj.updated_at = datetime.utcnow()

    elif item_type == 'google_lead':
        obj = GoogleLead.query.get_or_404(id)
        if 'company_name' in data:
            obj.company_name = data['company_name']
        if 'customer_name' in data:
            obj.customer_name = data['customer_name']
        if 'phone' in data:
            obj.phone = data['phone']
        if 'email' in data:
            obj.email = data['email']
        if 'city' in data:
            obj.city = data['city']
        if 'address' in data:
            obj.address = data['address']
        if 'bandwidth' in data:
            obj.plan_interest = data['bandwidth']
        if 'status' in data:
            obj.status = data['status']
        if 'notes' in data:
            obj.notes = data['notes']
        obj.updated_at = datetime.utcnow()

    elif item_type == 'meta_lead':
        obj = MetaLead.query.get_or_404(id)
        if 'company_name' in data and hasattr(obj, 'company_name'):
            obj.company_name = data['company_name']
        if 'customer_name' in data:
            obj.customer_name = data['customer_name']
        if 'phone' in data:
            obj.phone = data['phone']
        if 'email' in data:
            obj.email = data['email']
        if 'city' in data:
            obj.city = data['city']
        if 'bandwidth' in data:
            obj.plan_interest = data['bandwidth']
        if 'status' in data:
            obj.status = data['status']
        if 'notes' in data:
            obj.notes = data['notes']
        obj.updated_at = datetime.utcnow()

    elif item_type == 'website_submission':
        obj = WebsiteSubmission.query.get_or_404(id)
        if 'customer_name' in data:
            obj.customer_name = data['customer_name']
        if 'phone' in data:
            obj.phone = data['phone']
        if 'email' in data:
            obj.email = data['email']
        if 'address' in data:
            obj.address = data['address']
        if 'city' in data:
            obj.city = data['city']
        if 'bandwidth' in data:
            obj.plan_interest = data['bandwidth']
        if 'status' in data:
            obj.status = data['status']
        if 'notes' in data:
            obj.notes = data['notes']

    elif item_type == 'inquiry':
        obj = Inquiry.query.get_or_404(id)
        if 'customer_name' in data:
            obj.customer_name = data['customer_name']
        if 'phone' in data:
            obj.phone = data['phone']
        if 'email' in data:
            obj.email = data['email']
        if 'address' in data:
            obj.address = data['address']
        if 'city' in data:
            obj.city = data['city']
        if 'bandwidth' in data:
            obj.plan_details = data['bandwidth']
        if 'status' in data:
            obj.status = data['status']
        if 'notes' in data:
            obj.notes = data['notes']
        obj.updated_at = datetime.utcnow()
    else:
        return jsonify({'error': 'Invalid item type'}), 400

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"Error updating Leased Line record: {str(e)}", exc_info=True)
        return jsonify({'error': 'Failed to update Leased Line record'}), 500

    return jsonify({
        'success': True,
        'message': 'Leased Line record updated successfully',
        'item': _normalize_leased_line_item(item_type, obj)
    }), 200


@sales_bp.route('/leased-lines/<string:item_type>/<int:id>/status', methods=['POST', 'PATCH'])
@jwt_required()
@permission_required('sales:write')
def update_leased_line_status(item_type, id):
    """Update status of a Leased Line record."""
    data = request.json or {}
    new_status = data.get('status')
    notes = data.get('notes')

    if not new_status:
        return jsonify({'error': 'Status is required'}), 400

    obj = None
    if item_type == 'lead':
        obj = Lead.query.get_or_404(id)
        obj.status = new_status
        if notes:
            obj.notes = ((obj.notes or '') + "\n" + f"Status update ({new_status}): {notes}").strip()
        obj.updated_at = datetime.utcnow()
    elif item_type == 'google_lead':
        obj = GoogleLead.query.get_or_404(id)
        obj.status = new_status
        if notes:
            obj.notes = notes
        obj.updated_at = datetime.utcnow()
        if obj.converted_lead_id:
            c_lead = Lead.query.get(obj.converted_lead_id)
            if c_lead:
                c_lead.status = new_status
                c_lead.updated_at = datetime.utcnow()
    elif item_type == 'meta_lead':
        obj = MetaLead.query.get_or_404(id)
        obj.status = new_status
        if notes:
            obj.notes = notes
        obj.updated_at = datetime.utcnow()
        if obj.converted_lead_id:
            c_lead = Lead.query.get(obj.converted_lead_id)
            if c_lead:
                c_lead.status = new_status
                c_lead.updated_at = datetime.utcnow()
    elif item_type == 'website_submission':
        obj = WebsiteSubmission.query.get_or_404(id)
        obj.status = new_status
        if notes:
            obj.notes = notes
        if obj.converted_lead_id:
            c_lead = Lead.query.get(obj.converted_lead_id)
            if c_lead:
                c_lead.status = new_status
                c_lead.updated_at = datetime.utcnow()
    elif item_type == 'inquiry':
        obj = Inquiry.query.get_or_404(id)
        obj.status = new_status
        if notes:
            obj.notes = notes
        obj.updated_at = datetime.utcnow()
        if obj.lead_id:
            c_lead = Lead.query.get(obj.lead_id)
            if c_lead:
                c_lead.status = new_status
                c_lead.updated_at = datetime.utcnow()
    else:
        return jsonify({'error': 'Invalid item type'}), 400

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': f"Failed to update status: {str(e)}"}), 500

    return jsonify({
        'success': True,
        'message': f"Status updated to {new_status}",
        'status': new_status
    }), 200


@sales_bp.route('/leased-lines/<string:item_type>/<int:id>', methods=['DELETE'])
@jwt_required()
@permission_required('sales:write')
def delete_leased_line_item(item_type, id):
    """Delete or soft-delete a Leased Line record adhering to Rule 13."""
    obj = None
    if item_type == 'lead':
        obj = Lead.query.get_or_404(id)
        if hasattr(obj, 'is_deleted'):
            obj.is_deleted = True
            obj.deleted_at = datetime.utcnow()
        else:
            db.session.delete(obj)
    elif item_type == 'google_lead':
        obj = GoogleLead.query.get_or_404(id)
        if obj.converted_lead_id:
            c_lead = Lead.query.get(obj.converted_lead_id)
            if c_lead:
                if hasattr(c_lead, 'is_deleted'):
                    c_lead.is_deleted = True
                else:
                    db.session.delete(c_lead)
        db.session.delete(obj)
    elif item_type == 'meta_lead':
        obj = MetaLead.query.get_or_404(id)
        if obj.converted_lead_id:
            c_lead = Lead.query.get(obj.converted_lead_id)
            if c_lead:
                if hasattr(c_lead, 'is_deleted'):
                    c_lead.is_deleted = True
                else:
                    db.session.delete(c_lead)
        db.session.delete(obj)
    elif item_type == 'website_submission':
        obj = WebsiteSubmission.query.get_or_404(id)
        if obj.converted_lead_id:
            c_lead = Lead.query.get(obj.converted_lead_id)
            if c_lead:
                if hasattr(c_lead, 'is_deleted'):
                    c_lead.is_deleted = True
                else:
                    db.session.delete(c_lead)
        db.session.delete(obj)
    elif item_type == 'inquiry':
        obj = Inquiry.query.get_or_404(id)
        if hasattr(obj, 'is_deleted'):
            obj.is_deleted = True
            obj.deleted_at = datetime.utcnow()
        else:
            db.session.delete(obj)
    else:
        return jsonify({'error': 'Invalid item type'}), 400

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': f"Failed to delete record: {str(e)}"}), 500

    return jsonify({
        'success': True,
        'message': 'Leased Line record deleted successfully'
    }), 200


@sales_bp.route('/leased-lines/<string:item_type>/<int:id>/convert', methods=['POST'])
@jwt_required()
@permission_required('sales:write')
def convert_leased_line_inquiry(item_type, id):
    """Convert an incoming unconverted Leased Line inquiry into an official CRM Lead."""
    if item_type == 'lead':
        return jsonify({'error': 'Item is already a lead'}), 400

    lead_num = generate_lead_number('LL')

    if item_type == 'google_lead':
        gl = GoogleLead.query.get_or_404(id)
        if gl.converted_lead_id:
            return jsonify({'success': True, 'lead_id': gl.converted_lead_id, 'message': 'Already converted'})

        name_display = gl.customer_name or f"{gl.first_name or ''} {gl.last_name or ''}".strip() or gl.company_name or 'Google Lead'
        if gl.company_name and gl.company_name not in name_display:
            name_display = f"{name_display} ({gl.company_name})"

        new_lead = Lead(
            lead_number=lead_num,
            name=name_display,
            email=gl.email or gl.work_email,
            phone=gl.phone or 'Not Provided',
            address=gl.address or '',
            city=gl.city or 'Pune',
            pincode=gl.pincode or '',
            service_type='leased_line',
            plan_interest=gl.plan_interest or '100 Mbps Enterprise Leased Line (1:1 CIR)',
            status='feasibility',
            source='google_ads',
            notes=json.dumps({
                'enterprise_meta': {
                    'company_name': gl.company_name or '',
                    'bandwidth': gl.plan_interest or '100 Mbps (1:1 CIR Dedicated)',
                    'bandwidth_mbps': _extract_bandwidth_mbps(gl.plan_interest),
                    'campaign_name': gl.campaign_name or '',
                    'gcl_id': gl.gcl_id or ''
                },
                'notes': gl.notes or gl.message or ''
            }),
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow()
        )
        db.session.add(new_lead)
        db.session.flush()
        gl.converted_lead_id = new_lead.id
        gl.converted_lead_number = new_lead.lead_number
        gl.status = 'converted'

    elif item_type == 'meta_lead':
        ml = MetaLead.query.get_or_404(id)
        if ml.converted_lead_id:
            return jsonify({'success': True, 'lead_id': ml.converted_lead_id, 'message': 'Already converted'})

        c_name = getattr(ml, 'company_name', None)
        name_display = ml.customer_name or c_name or 'Meta Lead'
        if c_name and c_name not in name_display:
            name_display = f"{name_display} ({c_name})"

        new_lead = Lead(
            lead_number=lead_num,
            name=name_display,
            email=ml.email,
            phone=ml.phone or 'Not Provided',
            address=ml.city or '',
            city=ml.city or 'Pune',
            pincode=ml.pincode or '',
            service_type='leased_line',
            plan_interest=ml.plan_interest or '100 Mbps Enterprise Leased Line (1:1 CIR)',
            status='feasibility',
            source='meta_ads',
            notes=json.dumps({
                'enterprise_meta': {
                    'company_name': c_name or '',
                    'bandwidth': ml.plan_interest or '100 Mbps (1:1 CIR Dedicated)',
                    'bandwidth_mbps': _extract_bandwidth_mbps(ml.plan_interest),
                    'campaign_name': ml.campaign_name or ''
                },
                'notes': getattr(ml, 'notes', None) or ''
            }),
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow()
        )
        db.session.add(new_lead)
        db.session.flush()
        ml.converted_lead_id = new_lead.id
        ml.converted_lead_number = new_lead.lead_number
        ml.status = 'converted'

    elif item_type == 'website_submission':
        ws = WebsiteSubmission.query.get_or_404(id)
        if ws.converted_lead_id:
            return jsonify({'success': True, 'lead_id': ws.converted_lead_id, 'message': 'Already converted'})

        new_lead = Lead(
            lead_number=lead_num,
            name=ws.customer_name or 'Website Prospect',
            email=ws.email,
            phone=ws.phone or 'Not Provided',
            address=ws.address or '',
            city=ws.city or 'Pune',
            pincode=ws.pincode or '',
            service_type='leased_line',
            plan_interest=ws.plan_interest or '100 Mbps Enterprise Leased Line (1:1 CIR)',
            status='feasibility',
            source='website',
            notes=json.dumps({
                'enterprise_meta': {
                    'bandwidth': ws.plan_interest or '100 Mbps (1:1 CIR Dedicated)',
                    'bandwidth_mbps': _extract_bandwidth_mbps(ws.plan_interest),
                    'form_name': ws.form_name or 'Website Form'
                },
                'notes': ws.notes or ws.message or ''
            }),
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow()
        )
        db.session.add(new_lead)
        db.session.flush()
        ws.converted_lead_id = new_lead.id
        ws.converted_lead_number = new_lead.lead_number
        ws.status = 'converted'

    elif item_type == 'inquiry':
        inq = Inquiry.query.get_or_404(id)
        if inq.lead_id:
            return jsonify({'success': True, 'lead_id': inq.lead_id, 'message': 'Already converted'})

        new_lead = Lead(
            lead_number=lead_num,
            name=inq.customer_name or 'Call Center Prospect',
            email=inq.email,
            phone=inq.phone or 'Not Provided',
            address=inq.address or '',
            city=inq.city or 'Pune',
            pincode=inq.pincode or '',
            service_type='leased_line',
            plan_interest=inq.plan_details or '100 Mbps Enterprise Leased Line (1:1 CIR)',
            status='feasibility',
            source='callcenter',
            inquiry_id=inq.id,
            inquiry_number=inq.inquiry_number,
            notes=json.dumps({
                'enterprise_meta': {
                    'bandwidth': inq.plan_details or '100 Mbps (1:1 CIR Dedicated)',
                    'bandwidth_mbps': _extract_bandwidth_mbps(inq.plan_details),
                    'inquiry_number': inq.inquiry_number
                },
                'notes': inq.notes or ''
            }),
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow()
        )
        db.session.add(new_lead)
        db.session.flush()
        inq.lead_id = new_lead.id
        inq.lead_number = new_lead.lead_number
        inq.status = 'forwarded'
    else:
        return jsonify({'error': 'Invalid item type'}), 400

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': f"Failed to convert inquiry: {str(e)}"}), 500

    return jsonify({
        'success': True,
        'message': 'Inquiry successfully converted to Leased Line lead',
        'lead_id': new_lead.id,
        'lead_number': new_lead.lead_number,
        'lead': _normalize_leased_line_item('lead', new_lead)
    }), 201
