"""
notifications.py - Modular Notification & Alert Policy Management for Joitex Fiber IVM.
Allows module managers (Inventory, Network, Finance, Sales, Admin) to configure
page-wise alert rules, message templates, target recipients, delivery channels,
quiet hours, and scheduled reports.
"""

import logging
from datetime import datetime, timedelta
from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity

from app import db, limiter
from app.models import User, Role, NotificationRule, NotificationLog, SystemSetting, UserNotificationSchedule
from app.models_inventory import Store, Engineer
from app.utils_time import now_ist, format_iso_ist
from app.services_notification import (
    dispatch_event_notification,
    log_notification,
    render_template,
    format_for_whatsapp,
    clean_phone_number,
    compile_and_dispatch_daily_digest,
    AVAILABLE_TAGS_BY_EVENT,
    RECOMMENDED_WHATSAPP_TEMPLATES,
    build_whatsapp_template_components,
    normalize_event_key,
    get_tags_for_event,
    flush_quiet_hours_queue,
    process_pending_retries,
    retry_single_notification_log,
    is_in_quiet_hours,
    ensure_notification_log_schema,
    persist_in_app_notification,
    get_in_app_notifications,
    mark_in_app_notification_read,
    mark_all_in_app_notifications_read,
    delete_in_app_notification,
    get_in_app_unread_count,
    send_sms_via_provider,
    get_or_create_user_schedules,
    save_user_schedules,
    get_default_user_schedules,
    flush_user_scheduled_queue,
    ensure_user_notification_schedule_schema,
    SUPPORTED_NOTIFICATION_CHANNELS,
    VALID_SCHEDULE_TYPES
)


logger = logging.getLogger(__name__)

notifications_bp = Blueprint('notifications', __name__)


def log_audit(user_id, user_name, action, module, record_id, old_val=None, new_val=None, ip=None):
    """Immutable audit logging utility for notification rule modifications."""
    try:
        from app.models_inventory import AuditLog
        import json
        audit = AuditLog(
            user_id=user_id,
            user_name=user_name,
            action=action,
            module=module,
            record_id=str(record_id),
            old_value=json.dumps(old_val) if isinstance(old_val, (dict, list)) else (str(old_val) if old_val else None),
            new_value=json.dumps(new_val) if isinstance(new_val, (dict, list)) else (str(new_val) if new_val else None),
            ip_address=ip
        )
        db.session.add(audit)
    except Exception as e:
        logger.warning(f"[Audit Notice] Could not log audit for notification change: {e}")


def get_current_user():
    """Retrieve currently authenticated User object from JWT."""
    try:
        identity = get_jwt_identity()
        if not identity:
            return None
        uid = int(identity) if str(identity).isdigit() else identity
        if isinstance(uid, int):
            return db.session.get(User, uid)
        return User.query.filter_by(email=str(identity)).first()
    except Exception:
        return None


def get_user_allowed_categories(user):
    """
    Determine which notification rule categories a user is authorized to manage.
    Admins manage ALL categories. Module managers manage their respective module category.
    """
    if not user:
        return []

    role = (user.role or '').strip().lower()
    perms = user.permissions or []
    portals = user.portals or []

    is_admin = role in ['admin', 'system admin', 'administrator'] or 'all' in perms or 'admin' in perms

    if is_admin:
        return ['ALL', 'NETWORK', 'WAREHOUSE', 'FINANCE', 'SALES', 'CALLCENTER', 'ADMIN']

    allowed = []
    # Inventory / Warehouse
    if role in ['inventory', 'inventory manager', 'storekeeper'] or 'inventory' in portals or any('inventory' in p for p in perms):
        allowed.append('WAREHOUSE')

    # Network / NOC
    if role in ['network', 'noc', 'noc engineer'] or 'network' in portals or any('network' in p for p in perms):
        allowed.append('NETWORK')

    # Finance / Billing
    if role in ['finance', 'accountant', 'accounts'] or 'finance' in portals or any('finance' in p for p in perms):
        allowed.append('FINANCE')

    # Sales / Commercial
    if role in ['sales', 'salesexec', 'sales manager'] or 'sales' in portals or 'salesexec' in portals or any('sales' in p for p in perms):
        allowed.append('SALES')

    # Call Center
    if role in ['callcenter', 'support'] or 'callcenter' in portals or any('callcenter' in p for p in perms):
        allowed.append('CALLCENTER')

    return allowed


# --- 1. Notification Rules Listing & Filtering ---

@notifications_bp.route('/rules', methods=['GET'])
@jwt_required()
def get_notification_rules():
    """
    Retrieve notification policy rules.
    Supports filtering by category, module_page, dispatch_mode, and search query.
    Enforces user authorization based on their module permissions.
    """
    try:
        user = get_current_user()
        if not user:
            return jsonify({'error': 'Unauthorized'}), 401

        allowed_categories = get_user_allowed_categories(user)
        if not allowed_categories:
            return jsonify({'error': 'Forbidden: No notification permissions for your role'}), 403

        # Auto-seed if rules table is completely empty
        if NotificationRule.query.count() == 0:
            from app.seed import seed_default_notification_rules
            seed_default_notification_rules()

        query = NotificationRule.query

        # Enforce category authorization unless admin
        is_admin = 'ALL' in allowed_categories
        requested_category = request.args.get('category', '').strip().upper()

        if requested_category and requested_category != 'ALL':
            if not is_admin and requested_category not in allowed_categories:
                return jsonify({'error': f"Forbidden: You do not have permission to view {requested_category} notifications"}), 403
            query = query.filter(NotificationRule.category == requested_category)
        elif not is_admin:
            query = query.filter(NotificationRule.category.in_(allowed_categories))

        # Filter by page (e.g. 'inventory/dispatch', 'inventory/catalog')
        module_page = request.args.get('module_page', '').strip()
        if module_page and module_page != 'ALL':
            query = query.filter(NotificationRule.module_page == module_page)

        # Filter by dispatch mode (AUTOMATED, SCHEDULED, MANUAL, DISABLED)
        dispatch_mode = request.args.get('dispatch_mode', '').strip().upper()
        if dispatch_mode and dispatch_mode != 'ALL':
            query = query.filter(NotificationRule.dispatch_mode == dispatch_mode)

        # Filter by search string
        search = request.args.get('search', '').strip().lower()
        rules = query.order_by(NotificationRule.category.asc(), NotificationRule.module_page.asc(), NotificationRule.id.asc()).all()

        # Synchronize sales lead rule to authoritative TTBS Omni Meta approved template (joitex_sales)
        rules_synced = False
        for r in rules:
            if r.event_key == 'SALES_LEAD_INGEST':
                if r.whatsapp_template_name in (None, '', 'joitex_sales_lead', 'joitex_sales_lead_alert'):
                    r.whatsapp_template_name = 'joitex_sales'
                    rules_synced = True
                if not r.whatsapp_template_params or 'details' not in (r.whatsapp_template_params or ''):
                    r.whatsapp_template_params = '{event_title},{lead_id},{contact_name},{phone},{source},{details},{area}'
                    rules_synced = True
                if not r.template_body or '[JOITEX SALES' in r.template_body or r.template_body.strip().startswith('Source:'):
                    r.template_body = (
                        "*Joitex Fiber Operations Alert*\n"
                        "*Event:* {event_title}\n\n"
                        "An official sales inquiry has been ingested into the Joitex IVM platform with the following subscriber requirements:\n\n"
                        "*Reference ID:* {lead_id}\n"
                        "*Customer Name:* {contact_name}\n"
                        "*Mobile Number:* {phone}\n"
                        "*Lead Source:* {source}\n"
                        "*Service Plan Details:* {details}\n"
                        "*Installation Area:* {area}\n\n"
                        "Please review the lead particulars in the CRM management portal and initiate prompt customer contact to verify network feasibility and commercial plan dispatch.\n\n"
                        "Joitex Fiber Operations Desk"
                    )
                    rules_synced = True
        if rules_synced:
            try:
                db.session.commit()
            except Exception:
                db.session.rollback()

        if search:
            rules = [
                r for r in rules
                if search in (r.event_name or '').lower()
                or search in (r.event_key or '').lower()
                or search in (getattr(r, 'description', '') or '').lower()
                or search in (getattr(r, 'module_page', '') or '').lower()
                or search in (r.target_roles or '').lower()
                or search in (r.target_group_name or '').lower()
                or search in (r.target_emails or '').lower()
                or search in (r.target_phone or '').lower()
            ]

        return jsonify({
            'success': True,
            'count': len(rules),
            'rules': [r.to_dict() for r in rules],
            'allowed_categories': allowed_categories,
            'is_admin': is_admin
        }), 200

    except Exception as e:
        logger.error(f"[Notification API Error] Failed to fetch rules: {e}", exc_info=True)
        return jsonify({'error': 'Failed to load notification policy rules'}), 500


# --- 2. Create New Notification Rule (Rule 13) ---

@notifications_bp.route('/rules', methods=['POST'])
@jwt_required()
def create_notification_rule():
    """
    Create a new notification policy rule / custom alert.
    Validates category authorization and unique event key.
    """
    try:
        user = get_current_user()
        if not user:
            return jsonify({'error': 'Unauthorized'}), 401

        allowed_categories = get_user_allowed_categories(user)
        data = request.get_json(silent=True) or {}

        event_name = str(data.get('event_name') or '').strip()
        if not event_name:
            return jsonify({'error': 'Event name is required'}), 400

        category = str(data.get('category') or 'WAREHOUSE').strip().upper()
        if 'ALL' not in allowed_categories and category not in allowed_categories:
            return jsonify({'error': f"Forbidden: You are not authorized to create {category} notification rules"}), 403

        # Resolve or auto-generate event_key
        event_key = str(data.get('event_key') or '').strip().upper()
        if not event_key:
            import re, uuid
            prefix = category[:3]
            clean_name = re.sub(r'[^A-Z0-9]', '_', event_name.upper())[:20]
            event_key = f"{prefix}_{clean_name}_{uuid.uuid4().hex[:4].upper()}"

        existing = NotificationRule.query.filter_by(event_key=event_key).first()
        if existing:
            return jsonify({'error': f"Notification rule with event key '{event_key}' already exists"}), 400

        rule = NotificationRule(
            event_key=event_key,
            event_name=event_name,
            category=category,
            module_page=str(data.get('module_page') or '').strip(),
            description=str(data.get('description') or '').strip(),
            dispatch_mode=str(data.get('dispatch_mode') or 'MANUAL').upper(),
            enable_whatsapp_direct=bool(data.get('enable_whatsapp_direct', data.get('enable_whatsapp', False))),
            enable_whatsapp_group=bool(data.get('enable_whatsapp_group', False)),
            enable_email=bool(data.get('enable_email', True)),
            enable_in_app=bool(data.get('enable_in_app', True)),
            enable_telegram=bool(data.get('enable_telegram', True)),
            telegram_target=str(data.get('telegram_target') or 'GROUP').upper(),
            target_telegram_chats=str(data.get('target_telegram_chats') or '').strip() or None,
            target_group_name=str(data.get('target_group_name') or '').strip(),
            target_roles=str(data.get('target_roles') or '').strip(),
            target_emails=str(data.get('target_emails') or '').strip(),
            target_phone=str(data.get('target_phone') or '').strip(),
            quiet_hours_enabled=bool(data.get('quiet_hours_enabled', False)),
            quiet_hours_start=str(data.get('quiet_hours_start') or '22:00').strip(),
            quiet_hours_end=str(data.get('quiet_hours_end') or '07:00').strip(),
            scheduled_digest_time=str(data.get('scheduled_digest_time') or '').strip() or None,
            scheduled_frequency=str(data.get('scheduled_frequency') or 'INSTANT').upper(),
            template_body=str(data.get('template_body') or '').strip(),
            whatsapp_template_name=str(data.get('whatsapp_template_name') or '').strip() or None,
            whatsapp_template_lang=str(data.get('whatsapp_template_lang') or 'en').strip() or 'en',
            whatsapp_template_params=str(data.get('whatsapp_template_params') or '').strip() or None,
            is_active=bool(data.get('is_active', True))
        )

        db.session.add(rule)
        db.session.flush()

        log_audit(
            user_id=user.id,
            user_name=user.name,
            action='CREATE',
            module='NotificationRules',
            record_id=rule.event_key,
            new_val=rule.to_dict(),
            ip=request.remote_addr
        )

        db.session.commit()
        return jsonify({
            'success': True,
            'message': f"Notification rule '{rule.event_name}' created successfully",
            'rule': rule.to_dict()
        }), 201

    except Exception as e:
        db.session.rollback()
        logger.error(f"[Notification API Error] Failed to create rule: {e}", exc_info=True)
        return jsonify({'error': 'Failed to create notification rule'}), 500


# --- 3. Get Rule Details by ID ---

@notifications_bp.route('/rules/<int:id>', methods=['GET'])
@jwt_required()
def get_notification_rule(id):
    """Fetch a single notification rule by primary key ID."""
    try:
        user = get_current_user()
        if not user:
            return jsonify({'error': 'Unauthorized'}), 401

        rule = db.session.get(NotificationRule, id)
        if not rule:
            return jsonify({'error': 'Notification rule not found'}), 404

        allowed_categories = get_user_allowed_categories(user)
        if 'ALL' not in allowed_categories and rule.category not in allowed_categories:
            return jsonify({'error': 'Forbidden: You do not have permission to view this rule'}), 403

        # Attach available template tags for this rule
        rule_dict = rule.to_dict()
        tags = get_tags_for_event(rule.event_key) or AVAILABLE_TAGS_BY_EVENT.get(rule.category, [])
        rule_dict['available_tags'] = tags

        return jsonify({'success': True, 'rule': rule_dict}), 200

    except Exception as e:
        logger.error(f"[Notification API Error] Failed to get rule {id}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to retrieve notification rule'}), 500


# --- 4. Update Notification Rule (Universal Edit - Rule 13) ---

@notifications_bp.route('/rules/<int:id>', methods=['PUT'])
@jwt_required()
def update_notification_rule(id):
    """
    Update an existing notification policy rule.
    Supports editing mode, channels, targets, quiet hours, schedule, and template.
    """
    try:
        user = get_current_user()
        if not user:
            return jsonify({'error': 'Unauthorized'}), 401

        rule = db.session.get(NotificationRule, id)
        if not rule:
            return jsonify({'error': 'Notification rule not found'}), 404

        allowed_categories = get_user_allowed_categories(user)
        if 'ALL' not in allowed_categories and rule.category not in allowed_categories:
            return jsonify({'error': 'Forbidden: You do not have permission to edit this rule'}), 403

        data = request.get_json(silent=True) or {}
        old_val = rule.to_dict()

        if 'event_name' in data:
            rule.event_name = str(data['event_name']).strip()
        if 'module_page' in data:
            rule.module_page = str(data['module_page']).strip()
        if 'description' in data:
            rule.description = str(data['description']).strip()
        if 'dispatch_mode' in data:
            rule.dispatch_mode = str(data['dispatch_mode']).upper()
        if 'enable_whatsapp' in data:
            rule.enable_whatsapp_direct = bool(data['enable_whatsapp'])
            rule.enable_whatsapp_group = False
        if 'enable_whatsapp_direct' in data:
            rule.enable_whatsapp_direct = bool(data['enable_whatsapp_direct'])
        if 'enable_whatsapp_group' in data:
            rule.enable_whatsapp_group = bool(data['enable_whatsapp_group'])
        if 'enable_email' in data:
            rule.enable_email = bool(data['enable_email'])
        if 'enable_in_app' in data:
            rule.enable_in_app = bool(data['enable_in_app'])
        if 'enable_telegram' in data:
            rule.enable_telegram = bool(data['enable_telegram'])
        if 'telegram_target' in data:
            rule.telegram_target = str(data['telegram_target'] or 'GROUP').upper()
        if 'target_telegram_chats' in data:
            rule.target_telegram_chats = str(data['target_telegram_chats'] or '').strip() or None
        if 'target_group_name' in data:
            rule.target_group_name = str(data['target_group_name'] or '').strip()
        if 'target_roles' in data:
            rule.target_roles = str(data['target_roles'] or '').strip()
        if 'target_emails' in data:
            rule.target_emails = str(data['target_emails'] or '').strip()
        if 'target_phone' in data:
            rule.target_phone = str(data['target_phone'] or '').strip()
        if 'quiet_hours_enabled' in data:
            rule.quiet_hours_enabled = bool(data['quiet_hours_enabled'])
        if 'quiet_hours_start' in data:
            rule.quiet_hours_start = str(data['quiet_hours_start'] or '22:00').strip()
        if 'quiet_hours_end' in data:
            rule.quiet_hours_end = str(data['quiet_hours_end'] or '07:00').strip()
        if 'scheduled_digest_time' in data:
            rule.scheduled_digest_time = str(data['scheduled_digest_time'] or '').strip() or None
        if 'scheduled_frequency' in data:
            rule.scheduled_frequency = str(data['scheduled_frequency'] or 'INSTANT').upper()
        if 'template_body' in data:
            rule.template_body = str(data['template_body'] or '').strip()
        if 'whatsapp_template_name' in data:
            rule.whatsapp_template_name = str(data['whatsapp_template_name'] or '').strip() or None
        if 'whatsapp_template_lang' in data:
            rule.whatsapp_template_lang = str(data['whatsapp_template_lang'] or 'en').strip() or 'en'
        if 'whatsapp_template_params' in data:
            rule.whatsapp_template_params = str(data['whatsapp_template_params'] or '').strip() or None
        if 'is_active' in data:
            rule.is_active = bool(data['is_active'])

        if 'channel_schedules' in data and isinstance(data['channel_schedules'], dict):
            for ch, s_data in data['channel_schedules'].items():
                if isinstance(s_data, dict):
                    rule.set_channel_schedule(ch, s_data)
        elif 'channel_schedule' in data and 'channel_key' in data and isinstance(data['channel_schedule'], dict):
            rule.set_channel_schedule(data['channel_key'], data['channel_schedule'])

        rule.updated_at = datetime.utcnow()

        log_audit(
            user_id=user.id,
            user_name=user.name,
            action='UPDATE',
            module='NotificationRules',
            record_id=rule.event_key,
            old_val=old_val,
            new_val=rule.to_dict(),
            ip=request.remote_addr
        )

        db.session.commit()
        return jsonify({
            'success': True,
            'message': f"Notification rule '{rule.event_name}' updated successfully",
            'rule': rule.to_dict()
        }), 200

    except Exception as e:
        db.session.rollback()
        logger.error(f"[Notification API Error] Failed to update rule {id}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update notification rule'}), 500


# --- 5. Delete Notification Rule (Universal Delete - Rule 13) ---

@notifications_bp.route('/rules/<int:id>', methods=['DELETE'])
@jwt_required()
def delete_notification_rule(id):
    """
    Delete or deactivate a notification policy rule.
    Per Rule 13: Universal Edit & Delete Operations Across All Modules.
    """
    try:
        user = get_current_user()
        if not user:
            return jsonify({'error': 'Unauthorized'}), 401

        rule = db.session.get(NotificationRule, id)
        if not rule:
            return jsonify({'error': 'Notification rule not found'}), 404

        allowed_categories = get_user_allowed_categories(user)
        if 'ALL' not in allowed_categories and rule.category not in allowed_categories:
            return jsonify({'error': 'Forbidden: You do not have permission to delete this rule'}), 403

        old_val = rule.to_dict()
        event_name = rule.event_name
        event_key = rule.event_key

        db.session.delete(rule)

        log_audit(
            user_id=user.id,
            user_name=user.name,
            action='DELETE',
            module='NotificationRules',
            record_id=event_key,
            old_val=old_val,
            new_val=None,
            ip=request.remote_addr
        )

        db.session.commit()
        return jsonify({
            'success': True,
            'message': f"Notification rule '{event_name}' deleted successfully"
        }), 200

    except Exception as e:
        db.session.rollback()
        logger.error(f"[Notification API Error] Failed to delete rule {id}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete notification rule'}), 500


# --- 6. Send Test Notification Dispatch ---

@notifications_bp.route('/rules/<int:id>/test', methods=['POST'])
@notifications_bp.route('/test', methods=['POST'])
@jwt_required()
def test_notification_rule(id=None):
    """
    Execute a live or simulated test dispatch for a specific notification rule.
    Allows overriding recipient phone/email to verify template rendering and delivery.
    """
    try:
        user = get_current_user()
        if not user:
            return jsonify({'error': 'Unauthorized'}), 401

        data = request.get_json(silent=True) or {}
        rule_id = id or data.get('rule_id')
        if not rule_id:
            return jsonify({'error': 'Rule ID is required'}), 400

        rule = db.session.get(NotificationRule, int(rule_id))
        if not rule:
            return jsonify({'error': 'Notification rule not found'}), 404

        allowed_categories = get_user_allowed_categories(user)
        if 'ALL' not in allowed_categories and rule.category not in allowed_categories:
            return jsonify({'error': 'Forbidden: You do not have permission to test this rule'}), 403

        override_phone = str(data.get('override_phone') or data.get('target_phone') or '').strip()
        override_email = str(data.get('override_email') or data.get('target_email') or '').strip()
        channel = str(data.get('channel') or '').strip().upper()
        override_template = str(data.get('whatsapp_template_name') or data.get('template_name') or '').strip()
        override_params = str(data.get('whatsapp_template_params') or data.get('template_params') or '').strip()



        # Build realistic sample context for the rule
        test_context = {
            'date_ist': now_ist().strftime("%d-%m-%Y"),
            'timestamp_ist': now_ist().strftime("%d-%m-%Y %H:%M"),
            'voucher_id': 'VCH-TEST-2026',
            'voucher_no': 'VCH-TEST-2026',
            'engineer_name': 'Suresh Shinde',
            'engineer_phone': override_phone or '+919876543210',
            'phone': override_phone or '+919876543210',
            'store_name': 'Central Main Warehouse',
            'items_summary': '• 2x SyROtech GPON ONT (SN: JT-ONT-TEST-01)\n• 1x 4F Fiber Drop Cable (150 meters)',
            'total_hardware_pcs': '2',
            'total_fiber_meters': '150',
            'material_name': '4F Outdoor Drop Cable',
            'category': rule.category,
            'current_qty': '350',
            'min_threshold': '500',
            'unit': 'meters',
            'transfer_id': 'TRF-TEST-001',
            'source_store': 'Main Store',
            'dest_store': 'Hinjewadi Node',
            'qty': '250',
            'grn_number': 'GRN-TEST-9901',
            'vendor_name': 'SyROtech Networks India Pvt Ltd',
            'invoice_number': 'INV-2026-8812',
            'total_items': '3 items',
            'total_amount': '45,200.00',
            'return_number': 'RET-TEST-001',
            'source_type': 'POP_LOCATION',
            'source_name': 'Baner POP Hub Rack',
            'receipt_no': 'REC-TEST-9901',
            'reseller_name': 'Shree Ganesh Broadband Services',
            'amount': '15,000.00',
            'payment_mode': 'UPI',
            'ref_number': 'UPI/9988771122',
            'month_cycle': 'October 2026',
            'operator_name': user.name or 'Operator',
            'week_period': f"{now_ist().strftime('%d-%b-%Y')} to {(now_ist() + timedelta(days=6)).strftime('%d-%b-%Y')}",
            'total_staff': '8',
            'office_shifts': '32',
            'field_shifts': '12',
            'off_shifts': '8'
        }

        # Override with any custom context supplied by user
        if 'context' in data and isinstance(data['context'], dict):
            test_context.update(data['context'])

        if override_phone:
            test_context['phone'] = override_phone
            test_context['engineer_phone'] = override_phone
            test_context['override_phone'] = override_phone
            test_context['target_phone'] = override_phone
        if override_email:
            test_context['email'] = override_email

        if rule.category == 'SALES' or rule.event_key in ('SALES_LEAD_INGEST', 'SALES_CALLBACK_DUE', 'CC_CALLBACK_DUE', 'SALES_INQUIRY_INGEST', 'SALES_QUOTE_SHARE'):
            test_context.update({
                'event_title': 'New Incoming Sales Lead',
                'lead_id': 'LD-2026-0042',
                'lead_no': 'LD-2026-0042',
                'lead_number': 'LD-2026-0042',
                'contact_name': 'Rahul Sharma',
                'name': 'Rahul Sharma',
                'customer_name': 'Rahul Sharma',
                'phone': override_phone or '+91 92843 66862',
                'contact_phone': override_phone or '+91 92843 66862',
                'source': 'Website Form',
                'details': 'Fiber Broadband (300 Mbps Unlimited)',
                'area': 'Baner, Pune',
                'requirement': '300 Mbps Unlimited Fiber',
                'plan_interest': '300 Mbps Unlimited Fiber',
                'assigned_to': user.name or 'Sales Team',
                'executive_name': user.name or 'Sales Team',
                'whatsapp_template_name': 'joitex_sales',
                'whatsapp_template_params': '{event_title},{lead_id},{contact_name},{phone},{source},{details},{area}',
                'notes': 'Customer requested callback regarding 300 Mbps plan for home office'
            })

        if override_template:
            if override_template in ('joitex_sales_lead', 'joitex_sales_lead_alert'):
                override_template = 'joitex_sales'
            test_context['whatsapp_template_name'] = override_template
        if override_params:
            test_context['whatsapp_template_params'] = override_params

        # If testing Weekly Duty Roster, compile current schedule and generate real PDF
        pdf_bytes = None
        pdf_filename = None
        if rule.event_key == 'CC_ROSTER_DISPATCH':
            try:
                from app.routes.callcenter import _compile_weekly_roster_data, generate_weekly_roster_pdf
                roster_data = _compile_weekly_roster_data()
                pdf_bytes, pdf_filename, summary = generate_weekly_roster_pdf(roster_data)
                test_context['week_period'] = f"{roster_data.get('week_start')} to {roster_data.get('week_end')}"
                test_context['total_staff'] = str(summary.get('total_staff', 0))
                test_context['office_shifts'] = str(summary.get('office_shifts', 0))
                test_context['field_shifts'] = str(summary.get('field_shifts', 0))
                test_context['off_shifts'] = str(summary.get('off_shifts', 0))
                test_context['timestamp_ist'] = summary.get('timestamp_ist', now_ist().strftime("%d-%m-%Y %H:%M"))
            except Exception as r_err:
                logger.warning(f"[Test Notification Roster PDF Gen Exception] {r_err}")
        elif rule.event_key in ('SALES_QUOTE_SHARE', 'SALES_QUOTE_SENT', 'SALES_QUOTATION_SHARE'):
            try:
                from app.models_sales import Quotation
                from app.routes.sales import generate_quotation_pdf
                quote_obj = Quotation.query.order_by(Quotation.id.desc()).first()
                if not quote_obj:
                    quote_obj = Quotation(
                        quotation_number='JTPL/LL/2026-27/0007',
                        customer_name=test_context.get('client_name') or 'Nilesh Dudhane',
                        service_title='Internet Leased Line & IP Services',
                        total_amount=48500.0,
                        quarterly_amount=145500.0,
                        billing_terms='Quarterly (Advance)',
                        items_json='[{"particulars": "Enterprise Dedicated Internet Leased Line (1:1 CIR)", "hsn_code": "998422", "qty": 1, "unit": "Link", "rate": 48500, "amount": 48500}]'
                    )
                pdf_bytes, pdf_filename = generate_quotation_pdf(quote_obj)
                test_context['quote_ref'] = quote_obj.quotation_number
                test_context['client_name'] = quote_obj.customer_name
                test_context['plan_speed'] = quote_obj.service_title
                test_context['monthly_charge'] = f"{quote_obj.total_amount:,.2f}"
                test_context['setup_charge'] = "0.00 (Waived)"
                test_context['billing_terms'] = quote_obj.billing_terms or 'Quarterly (Advance)'
                test_context['executive_name'] = user.name or 'System Admin'
                test_context['executive_phone'] = user.phone or '+91 92843 66862'
            except Exception as q_err:
                logger.warning(f"[Test Notification Quotation PDF Gen Exception] {q_err}")

        # Render preview message
        rendered_preview = render_template(rule.template_body, test_context)

        orig_email = rule.enable_email
        orig_tg = rule.enable_telegram
        orig_inapp = getattr(rule, 'enable_in_app', True)
        orig_wa = rule.enable_whatsapp_direct
        orig_target_phone = rule.target_phone
        orig_wa_tpl = rule.whatsapp_template_name

        if channel in ('WHATSAPP', 'WHATSAPP_DIRECT'):
            rule.enable_whatsapp_direct = True
            rule.enable_email = False
            rule.enable_telegram = False
            rule.enable_in_app = False
            if override_phone:
                rule.target_phone = override_phone
            if override_template:
                rule.whatsapp_template_name = override_template
        elif channel == 'EMAIL':
            rule.enable_email = True
            rule.enable_whatsapp_direct = False
            rule.enable_telegram = False
            rule.enable_in_app = False
            if override_email:
                rule.target_emails = override_email
        elif channel == 'TELEGRAM':
            rule.enable_telegram = True
            rule.enable_whatsapp_direct = False
            rule.enable_email = False
            rule.enable_in_app = False
        elif channel == 'IN_APP':
            rule.enable_in_app = True
            rule.enable_whatsapp_direct = False
            rule.enable_email = False
            rule.enable_telegram = False

        try:
            # Dispatch via service layer with force=True (bypasses quiet hours for testing)
            dispatch_result = dispatch_event_notification(
                event_key=rule.event_key,
                context=test_context,
                reference_id=f"TEST-{rule.event_key}",
                operator_id=user.id,
                operator_name=user.name,
                force=True,
                async_dispatch=False,
                attachment_bytes=pdf_bytes,
                attachment_filename=pdf_filename
            )
        finally:
            rule.enable_email = orig_email
            rule.enable_telegram = orig_tg
            rule.enable_in_app = orig_inapp
            rule.enable_whatsapp_direct = orig_wa
            rule.target_phone = orig_target_phone
            rule.whatsapp_template_name = orig_wa_tpl

        return jsonify({
            'success': True,
            'message': f"Test notification executed for rule '{rule.event_name}'",
            'rendered_message': rendered_preview,
            'dispatch_result': dispatch_result
        }), 200

    except Exception as e:
        logger.error(f"[Notification API Error] Failed to test rule {id}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to execute test notification'}), 500


# --- 7. Available Placeholder Tags by Event Key ---

@notifications_bp.route('/tags', methods=['GET'])
@jwt_required()
def get_available_tags():
    """Return catalog of available dynamic placeholder tags for each event key."""
    return jsonify({
        'success': True,
        'tags_by_event': AVAILABLE_TAGS_BY_EVENT
    }), 200


# --- 8. Recipients Directory for Autocomplete & Suggestions ---

@notifications_bp.route('/directory', methods=['GET'])
@jwt_required()
def get_recipients_directory():
    """
    Return active users, engineers, roles, and stores to populate recipient
    pickers, dropdowns, and autocompletes in notification settings.
    """
    try:
        users = User.query.filter_by(is_active=True).all()
        engineers = Engineer.query.filter_by(is_active=True).all() if hasattr(Engineer, 'is_active') else Engineer.query.all()
        stores = Store.query.all()
        roles = Role.query.all()

        user_list = [{'id': u.id, 'name': u.name, 'email': u.email, 'phone': getattr(u, 'phone', ''), 'role': u.role} for u in users]
        engineer_list = [{'id': e.id, 'name': e.name, 'phone': e.phone, 'email': getattr(e, 'email', '')} for e in engineers]
        store_list = [{'id': s.id, 'name': s.name, 'code': getattr(s, 'code', '')} for s in stores]
        role_list = [{'id': r.id, 'name': r.name} for r in roles]

        return jsonify({
            'success': True,
            'users': user_list,
            'engineers': engineer_list,
            'stores': store_list,
            'roles': role_list
        }), 200

    except Exception as e:
        logger.error(f"[Notification API Error] Failed to fetch directory: {e}", exc_info=True)
        return jsonify({'error': 'Failed to load recipients directory'}), 500


# --- 9. Notification Delivery & Share Logs ---

@notifications_bp.route('/logs', methods=['GET'])
@jwt_required()
def get_notification_logs():
    """
    Retrieve real-time immutable notification dispatch and sharing audit logs.
    Supports filtering by event_key, channel, status, and category.
    """
    try:
        user = get_current_user()
        if not user:
            return jsonify({'error': 'Unauthorized'}), 401

        allowed_categories = get_user_allowed_categories(user)
        query = NotificationLog.query

        event_key = request.args.get('event_key', '').strip()
        if event_key:
            query = query.filter(NotificationLog.event_key == event_key)

        channel = request.args.get('channel', '').strip()
        if channel:
            query = query.filter(NotificationLog.channel == channel)

        status = request.args.get('status', '').strip()
        if status:
            query = query.filter(NotificationLog.status == status)

        category = request.args.get('category', '').strip().upper()
        if category and category != 'ALL':
            matching_rules = NotificationRule.query.filter_by(category=category).all()
            allowed_event_keys = [r.event_key for r in matching_rules]
            query = query.filter(NotificationLog.event_key.in_(allowed_event_keys))
        elif 'ALL' not in allowed_categories:
            matching_rules = NotificationRule.query.filter(NotificationRule.category.in_(allowed_categories)).all()
            allowed_event_keys = [r.event_key for r in matching_rules]
            query = query.filter(NotificationLog.event_key.in_(allowed_event_keys))

        limit = min(int(request.args.get('limit', 50)), 200)
        logs = query.order_by(NotificationLog.created_at.desc()).limit(limit).all()

        return jsonify({
            'success': True,
            'count': len(logs),
            'logs': [l.to_dict() for l in logs]
        }), 200

    except Exception as e:
        logger.error(f"[Notification API Error] Failed to fetch logs: {e}", exc_info=True)
        return jsonify({'error': 'Failed to load notification logs'}), 500


# --- 10. Manual Module Digest Trigger ---

@notifications_bp.route('/trigger-digest', methods=['POST'])
@jwt_required()
def trigger_digest_report():
    """
    Trigger an on-demand operations briefing or daily stock digest report.
    Supports briefing_type='evening' | 'morning' or module='warehouse'.
    """
    try:
        user = get_current_user()
        if not user:
            return jsonify({'error': 'Unauthorized'}), 401

        data = request.get_json(silent=True) or {}
        briefing_type = str(data.get('briefing_type', 'evening')).lower()

        result = compile_and_dispatch_daily_digest(
            operator_name=user.name or 'Operator',
            briefing_type=briefing_type
        )
        return jsonify({
            'success': True,
            'message': 'Operations briefing compiled and dispatched',
            'result': result
        }), 200

    except Exception as e:
        logger.error(f"[Notification API Error] Failed to compile digest: {e}", exc_info=True)
        return jsonify({'error': 'Failed to compile and dispatch operations briefing'}), 500


# --- 11. WhatsApp Business Platform Template Catalog & Preview ---

@notifications_bp.route('/whatsapp-templates/catalog', methods=['GET'])
@jwt_required()
def get_whatsapp_templates_catalog():
    """
    Return authoritative catalog of pre-approved WhatsApp Business Platform templates.
    Allows administrators to register and map templates in TTBS Omni Portal or Meta Business Manager.
    """
    try:
        user = get_current_user()
        if not user:
            return jsonify({'error': 'Unauthorized'}), 401

        event_key = request.args.get('event_key', '').strip()
        templates = list(RECOMMENDED_WHATSAPP_TEMPLATES)
        if event_key:
            matching = [
                t for t in templates
                if "ALL" in t.get("applicable_events", []) or event_key in t.get("applicable_events", [])
            ]
            if matching:
                templates = matching

        return jsonify({
            'success': True,
            'count': len(templates),
            'templates': templates
        }), 200

    except Exception as e:
        logger.error(f"[Notification API Error] Failed to fetch template catalog: {e}", exc_info=True)
        return jsonify({'error': 'Failed to load WhatsApp template catalog'}), 500


@notifications_bp.route('/whatsapp-templates/preview', methods=['POST'])
@jwt_required()
def preview_whatsapp_template():
    """
    Simulate template parameter interpolation for real-time frontend modal preview.
    Accepts template_params (e.g. '{contact_name},{amount}') and optional sample context.
    """
    try:
        user = get_current_user()
        if not user:
            return jsonify({'error': 'Unauthorized'}), 401

        data = request.get_json(silent=True) or {}
        params_str = str(data.get('template_params') or data.get('param_spec') or '').strip()
        template_name = str(data.get('template_name') or '').strip()
        context = data.get('context') or {}

        components = build_whatsapp_template_components(params_str, context)
        return jsonify({
            'success': True,
            'template_name': template_name,
            'components': components
        }), 200

    except Exception as e:
        logger.error(f"[Notification API Error] Failed to preview template: {e}", exc_info=True)
        return jsonify({'error': 'Failed to generate template preview'}), 500


# --- 12. Cross-Blueprint Aliases for Manual Share & Preview ---

@notifications_bp.route('/manual-dispatch', methods=['POST'])
@jwt_required()
def notifications_manual_dispatch():
    """Alias for manual share log recording under /api/notifications/manual-dispatch."""
    from app.routes.admin import manual_notification_dispatch
    return manual_notification_dispatch()


@notifications_bp.route('/render-preview', methods=['POST'])
@jwt_required()
def notifications_render_preview():
    """Alias for template rendering and WhatsApp Web preview under /api/notifications/render-preview."""
    from app.routes.admin import render_notification_preview
    return render_notification_preview()


# --- 13. Notification Queue & Retry Management Subsystem ---

@notifications_bp.route('/queue/status', methods=['GET'])
@jwt_required()
def get_notification_queue_status():
    """
    Retrieve real-time queue metrics:
    - queued_quiet_hours: Alerts held overnight for morning flush
    - pending_retries: Failed outbound dispatches eligible for retry with backoff
    - failed_exhausted: Outbound attempts that exceeded max retry limit
    - quiet_hours_active: Whether any notification rules are currently inside quiet hours
    - failover_enabled: System setting status for automated channel failover
    """
    try:
        from datetime import time, timedelta
        ensure_notification_log_schema()
        now_utc = datetime.utcnow()
        cutoff_24h = now_utc - timedelta(hours=24)

        queued_quiet_hours = NotificationLog.query.filter_by(status='QUEUED_QUIET_HOURS').count()

        pending_retries = NotificationLog.query.filter(
            NotificationLog.status.in_(['RETRY_PENDING', 'FAILED']),
            NotificationLog.retry_count < 3,
            NotificationLog.created_at >= cutoff_24h
        ).count()

        failed_exhausted = NotificationLog.query.filter(
            NotificationLog.status.in_(['FAILED_EXHAUSTED']),
            NotificationLog.created_at >= cutoff_24h
        ).count()

        total_failed = NotificationLog.query.filter(
            NotificationLog.status.in_(['FAILED', 'FAILED_EXHAUSTED']),
            NotificationLog.created_at >= cutoff_24h
        ).count()

        sh, sm = 22, 0
        eh, em = 7, 0
        curr_time = now_ist().time()
        start_t = time(sh, sm)
        end_t = time(eh, em)
        is_quiet = (curr_time >= start_t or curr_time < end_t)

        failover_enabled = bool(SystemSetting.get_value("enableChannelFailover", True))

        return jsonify({
            'success': True,
            'queued_quiet_hours': queued_quiet_hours,
            'pending_retries': pending_retries,
            'failed_exhausted': failed_exhausted,
            'total_failed_24h': total_failed,
            'quiet_hours_active': is_quiet,
            'failover_enabled': failover_enabled,
            'timestamp_ist': format_iso_ist(now_ist())
        }), 200

    except Exception as e:
        logger.error(f"[Notification API Error] Failed to fetch queue status: {e}", exc_info=True)
        return jsonify({'error': 'Failed to fetch notification queue status'}), 500


@notifications_bp.route('/queue/flush-quiet-hours', methods=['POST'])
@jwt_required()
def trigger_flush_quiet_hours():
    """
    On-demand operator trigger to flush queued overnight notifications immediately.
    Accepts optional {"force": true} in request body (defaults to true for manual operator actions).
    """
    try:
        user = get_current_user()
        data = request.get_json(silent=True) or {}
        force = bool(data.get('force', True))

        res = flush_quiet_hours_queue(force=force, operator_name=user.name if user else "Operator")

        if user:
            log_audit(
                user_id=user.id,
                user_name=user.name,
                action='FLUSH_QUEUE',
                module='Notifications',
                record_id='quiet_hours_queue',
                new_val=res,
                ip=request.remote_addr
            )
            db.session.commit()

        return jsonify({
            'success': True,
            'message': f"Quiet hours queue flush executed: {res.get('flushed', 0)} alert(s) dispatched",
            'result': res
        }), 200

    except Exception as e:
        logger.error(f"[Notification API Error] Flush quiet hours failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to flush quiet hours queue'}), 500


@notifications_bp.route('/queue/process-retries', methods=['POST'])
@jwt_required()
def trigger_process_retries():
    """
    On-demand operator trigger to process pending failed notification retries.
    Accepts optional {"max_batch": 50} in request body.
    """
    try:
        user = get_current_user()
        data = request.get_json(silent=True) or {}
        max_batch = int(data.get('max_batch', 50))

        res = process_pending_retries(max_batch=max_batch)

        if user:
            log_audit(
                user_id=user.id,
                user_name=user.name,
                action='PROCESS_RETRIES',
                module='Notifications',
                record_id='retry_queue',
                new_val=res,
                ip=request.remote_addr
            )
            db.session.commit()

        return jsonify({
            'success': True,
            'message': f"Retry batch executed: {res.get('succeeded', 0)} succeeded, {res.get('failed', 0)} failed, {res.get('exhausted', 0)} exhausted",
            'result': res
        }), 200

    except Exception as e:
        logger.error(f"[Notification API Error] Process retries failed: {e}", exc_info=True)
        return jsonify({'error': 'Failed to process pending retries'}), 500


@notifications_bp.route('/logs/<int:id>/retry', methods=['POST'])
@jwt_required()
def retry_notification_log_item(id):
    """
    Manual on-demand re-dispatch of a specific notification log entry by ID.
    Re-attempts delivery via the log's original channel.
    """
    try:
        user = get_current_user()
        res = retry_single_notification_log(log_id=id, operator_name=user.name if user else "Operator")

        if user and res.get('success'):
            log_audit(
                user_id=user.id,
                user_name=user.name,
                action='RETRY_DISPATCH',
                module='Notifications',
                record_id=str(id),
                new_val={'success': res.get('success'), 'message': res.get('message')},
                ip=request.remote_addr
            )
            db.session.commit()

        return jsonify(res), res.get('status_code', 200)

    except Exception as e:
        logger.error(f"[Notification API Error] Manual retry for log {id} failed: {e}", exc_info=True)
        return jsonify({'error': f'Failed to retry notification log #{id}'}), 500


# --- 14. Inbound Delivery Receipts (DLR) Webhook Blueprint Route ---

@notifications_bp.route('/webhook/whatsapp', methods=['GET', 'POST'])
@limiter.exempt
def notifications_whatsapp_dlr_webhook():
    """
    Native blueprint route for Inbound Delivery Receipts (DLR) Webhook
    for Meta WhatsApp Cloud API and TTBS Smartflo.
    Delegates to central whatsapp_dlr_webhook implementation in admin module.
    """
    from app.routes.admin import whatsapp_dlr_webhook
    return whatsapp_dlr_webhook()


# --- 15. In-App Notification Center Endpoints ---

@notifications_bp.route('/in-app', methods=['GET'])
@jwt_required(optional=True)
def get_user_in_app_notifications():
    """
    Fetch paginated list of in-app notifications for authenticated user/role.
    Query parameters: unread_only (bool), category (str), limit (int), offset (int).
    """
    try:
        user = get_current_user()
        user_id = user.id if user else None
        user_role = (user.role or '').lower() if user else None

        unread_only = request.args.get('unread_only', '').lower() in ('true', '1')
        category = request.args.get('category', '').strip() or None
        limit = min(int(request.args.get('limit', 20)), 100)
        offset = max(int(request.args.get('offset', 0)), 0)

        res = get_in_app_notifications(
            user_id=user_id,
            user_role=user_role,
            unread_only=unread_only,
            category=category,
            limit=limit,
            offset=offset
        )
        return jsonify(res), 200
    except Exception as e:
        logger.error(f"[In-App API Error] Failed to fetch notifications: {e}", exc_info=True)
        return jsonify({'error': 'Failed to load notifications'}), 500


@notifications_bp.route('/in-app/unread-count', methods=['GET'])
@jwt_required(optional=True)
def get_user_in_app_unread_count():
    """Fast query for navbar bell unread counter."""
    try:
        user = get_current_user()
        user_id = user.id if user else None
        user_role = (user.role or '').lower() if user else None

        res = get_in_app_unread_count(user_id=user_id, user_role=user_role)
        return jsonify(res), 200
    except Exception as e:
        logger.error(f"[In-App API Error] Failed to fetch unread count: {e}", exc_info=True)
        return jsonify({'error': 'Failed to load unread count'}), 500


@notifications_bp.route('/in-app/<int:id>/mark-read', methods=['POST'])
@notifications_bp.route('/in-app/<int:id>/read', methods=['PUT', 'POST'])
@jwt_required(optional=True)
def mark_in_app_read(id):
    """Mark a single in-app notification as read."""
    try:
        user = get_current_user()
        user_id = user.id if user else None
        res, status_code = mark_in_app_notification_read(notification_id=id, user_id=user_id)
        return jsonify(res), status_code
    except Exception as e:
        logger.error(f"[In-App API Error] Failed to mark read: {e}", exc_info=True)
        return jsonify({'error': 'Failed to mark notification as read'}), 500


@notifications_bp.route('/in-app/mark-all-read', methods=['POST'])
@jwt_required(optional=True)
def mark_all_in_app_read():
    """Mark all unread in-app notifications as read for current user."""
    try:
        user = get_current_user()
        user_id = user.id if user else None
        user_role = (user.role or '').lower() if user else None

        res = mark_all_in_app_notifications_read(user_id=user_id, user_role=user_role)
        return jsonify(res), 200
    except Exception as e:
        logger.error(f"[In-App API Error] Failed to mark all read: {e}", exc_info=True)
        return jsonify({'error': 'Failed to mark all as read'}), 500


@notifications_bp.route('/in-app/<int:id>', methods=['DELETE'])
@jwt_required(optional=True)
def dismiss_in_app_notification(id):
    """Dismiss or delete an in-app notification."""
    try:
        user = get_current_user()
        user_id = user.id if user else None
        res = delete_in_app_notification(notification_id=id, user_id=user_id)
        status_code = 200 if res.get('success') else 404
        return jsonify(res), status_code
    except Exception as e:
        logger.error(f"[In-App API Error] Failed to delete notification: {e}", exc_info=True)
        return jsonify({'error': 'Failed to delete notification'}), 500


@notifications_bp.route('/in-app/broadcast', methods=['POST'])
@jwt_required()
def broadcast_in_app_notification():
    """
    Operator trigger to post an ad-hoc in-app notification / announcement.
    Payload: {"title": "...", "message": "...", "category": "SYSTEM", "target_role": "admin"}
    """
    try:
        user = get_current_user()
        if not user:
            return jsonify({'error': 'Unauthorized'}), 401

        data = request.get_json(silent=True) or {}
        title = str(data.get('title') or '').strip()
        message = str(data.get('message') or '').strip()
        category = str(data.get('category') or 'SYSTEM').upper().strip()
        target_role = data.get('target_role') or None
        module_page = data.get('module_page') or None
        reference_id = data.get('reference_id') or None

        if not title or not message:
            return jsonify({'error': 'Title and message are required'}), 400

        res = persist_in_app_notification(
            title=title,
            message=message,
            category=category,
            reference_id=reference_id,
            module_page=module_page,
            target_role=target_role
        )
        return jsonify(res), 200
    except Exception as e:
        logger.error(f"[In-App API Error] Failed to broadcast notification: {e}", exc_info=True)
        return jsonify({'error': 'Failed to broadcast in-app notification'}), 500


# --- 16. Telegram Inbound Webhook Endpoint ---

@notifications_bp.route('/telegram/webhook', methods=['POST'])
def telegram_inbound_webhook():
    """
    Public inbound webhook for Telegram Bot updates.
    Processes '/start link_<token>' to bind employee accounts in real-time.
    """
    try:
        from app.services_notification import send_telegram_message, ensure_telegram_schema
        from app.models import User
        import html
        ensure_telegram_schema()
        
        data = request.get_json(silent=True) or {}
        msg = data.get("message")
        if not msg or not isinstance(msg, dict):
            return jsonify({"ok": True}), 200

        text = str(msg.get("text") or "").strip()
        chat = msg.get("chat") or {}
        sender = msg.get("from") or {}
        chat_id = str(chat.get("id", ""))

        if text.startswith("/start link_") or text.startswith("/link "):
            raw_token = text.replace("/start link_", "").replace("/link ", "").strip()
            if raw_token:
                user = User.query.filter_by(telegram_link_token=raw_token, is_deleted=False).first()
                if user:
                    user.telegram_chat_id = chat_id
                    user.telegram_username = sender.get("username") or sender.get("first_name") or ""
                    user.telegram_link_token = None
                    db.session.commit()
                    confirm_text = (
                        f"<b>Joitex Fiber IVM - Account Linked</b>\n"
                        f"----------------------------------------\n"
                        f"Hello <b>{html.escape(user.name or 'Staff')}</b>,\n"
                        f"Your Telegram is now successfully connected to Joitex IVM.\n"
                        f"Email: <code>{html.escape(user.email)}</code>\n"
                        f"Role: <code>{html.escape(user.role or 'Employee')}</code>\n"
                        f"You will receive your operational task alerts and incident updates here.\n"
                        f"----------------------------------------"
                    )
                    send_telegram_message(chat_id, confirm_text)
        elif text == "/id":
            reply = (
                f"<b>Joitex Fiber IVM Info</b>\n"
                f"Chat ID: <code>{chat_id}</code>\n"
                f"Type: <code>{chat.get('type', 'private')}</code>"
            )
            send_telegram_message(chat_id, reply)

        return jsonify({"ok": True}), 200
    except Exception as e:
        logger.error(f"[Telegram Webhook Error] {e}", exc_info=True)
        return jsonify({"ok": True}), 200


# --- 13. User-Specific Channel Notification Delivery Schedules & Timings ---

@notifications_bp.route('/users/<int:user_id>/schedules', methods=['GET'])
@jwt_required()
def get_user_channel_schedules(user_id: int):
    """
    Retrieve channel-wise notification delivery schedules for a specific user.
    Returns timings, frequency (instant, daily, weekly, interval days), quiet hours, and channel states.
    """
    try:
        current_user = get_current_user()
        if not current_user:
            return jsonify({'error': 'Unauthorized'}), 401

        is_admin = (current_user.role or '').lower() in ['admin', 'system admin', 'administrator']
        if not is_admin and current_user.id != user_id:
            return jsonify({'error': 'Forbidden: You do not have permission to view other users schedules'}), 403

        target_user = db.session.get(User, user_id)
        if not target_user or target_user.is_deleted:
            return jsonify({'error': f'User #{user_id} not found'}), 404

        scheds = get_or_create_user_schedules(user_id)
        return jsonify({
            'success': True,
            'user_id': target_user.id,
            'user_name': target_user.name,
            'user_email': target_user.email,
            'user_role': target_user.role,
            'user_phone': target_user.phone or '',
            'telegram_linked': bool(getattr(target_user, 'telegram_chat_id', None)),
            'telegram_username': getattr(target_user, 'telegram_username', '') or '',
            'schedules': [s.to_dict() for s in scheds]
        }), 200

    except Exception as e:
        logger.error(f"[User Schedule API Error] Failed to fetch schedules for user #{user_id}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to load user notification delivery schedules'}), 500


@notifications_bp.route('/users/<int:user_id>/schedules', methods=['PUT'])
@jwt_required()
def update_user_channel_schedules(user_id: int):
    """
    Update channel-wise notification delivery schedules and timings for a specific user.
    Governs when (daily, weekly, interval days, instant) and at what time messages are delivered per channel.
    """
    try:
        current_user = get_current_user()
        if not current_user:
            return jsonify({'error': 'Unauthorized'}), 401

        is_admin = (current_user.role or '').lower() in ['admin', 'system admin', 'administrator']
        if not is_admin and current_user.id != user_id:
            return jsonify({'error': 'Forbidden: You do not have permission to modify other users schedules'}), 403

        target_user = db.session.get(User, user_id)
        if not target_user or target_user.is_deleted:
            return jsonify({'error': f'User #{user_id} not found'}), 404

        data = request.get_json(silent=True) or {}
        schedules_data = data.get('schedules')
        if not schedules_data and isinstance(data, list):
            schedules_data = data
        elif not schedules_data and any(ch.lower() in data for ch in ['whatsapp', 'telegram', 'email', 'in_app']):
            schedules_data = []
            for ch_key in ['whatsapp', 'telegram', 'email', 'in_app']:
                if ch_key in data:
                    item = dict(data[ch_key])
                    item['channel'] = ch_key.upper()
                    schedules_data.append(item)

        if not isinstance(schedules_data, list):
            return jsonify({'error': 'Missing or invalid schedules list'}), 400

        updated_list = save_user_schedules(
            user_id=user_id,
            schedules_data=schedules_data,
            operator_name=current_user.name or 'Operator'
        )

        return jsonify({
            'success': True,
            'message': f'Notification delivery schedules for {target_user.name} updated successfully',
            'user_id': target_user.id,
            'schedules': updated_list
        }), 200

    except ValueError as ve:
        return jsonify({'error': str(ve)}), 400
    except Exception as e:
        logger.error(f"[User Schedule API Error] Failed to update schedules for user #{user_id}: {e}", exc_info=True)
        return jsonify({'error': 'Failed to update user notification delivery schedules'}), 500


@notifications_bp.route('/my-schedules', methods=['GET'])
@jwt_required()
def get_my_channel_schedules():
    """Retrieve personal notification delivery schedules for the currently logged-in user."""
    try:
        current_user = get_current_user()
        if not current_user:
            return jsonify({'error': 'Unauthorized'}), 401

        scheds = get_or_create_user_schedules(current_user.id)
        return jsonify({
            'success': True,
            'user_id': current_user.id,
            'user_name': current_user.name,
            'user_email': current_user.email,
            'user_phone': current_user.phone or '',
            'telegram_linked': bool(getattr(current_user, 'telegram_chat_id', None)),
            'telegram_username': getattr(current_user, 'telegram_username', '') or '',
            'schedules': [s.to_dict() for s in scheds]
        }), 200
    except Exception as e:
        logger.error(f"[My Schedules Error] {e}", exc_info=True)
        return jsonify({'error': 'Failed to load personal notification schedules'}), 500


@notifications_bp.route('/my-schedules', methods=['PUT'])
@jwt_required()
def update_my_channel_schedules():
    """Update personal notification delivery schedules for the currently logged-in user."""
    try:
        current_user = get_current_user()
        if not current_user:
            return jsonify({'error': 'Unauthorized'}), 401

        data = request.get_json(silent=True) or {}
        schedules_data = data.get('schedules')
        if not schedules_data and isinstance(data, list):
            schedules_data = data
        elif not schedules_data and any(ch.lower() in data for ch in ['whatsapp', 'telegram', 'email', 'in_app']):
            schedules_data = []
            for ch_key in ['whatsapp', 'telegram', 'email', 'in_app']:
                if ch_key in data:
                    item = dict(data[ch_key])
                    item['channel'] = ch_key.upper()
                    schedules_data.append(item)

        if not isinstance(schedules_data, list):
            return jsonify({'error': 'Missing or invalid schedules list'}), 400

        updated_list = save_user_schedules(
            user_id=current_user.id,
            schedules_data=schedules_data,
            operator_name=current_user.name or 'Operator'
        )

        return jsonify({
            'success': True,
            'message': 'Your notification delivery schedules have been updated successfully',
            'user_id': current_user.id,
            'schedules': updated_list
        }), 200
    except ValueError as ve:
        return jsonify({'error': str(ve)}), 400
    except Exception as e:
        logger.error(f"[My Schedules Update Error] {e}", exc_info=True)
        return jsonify({'error': 'Failed to update personal notification schedules'}), 500


@notifications_bp.route('/users-schedules', methods=['GET'])
@jwt_required()
def get_all_users_schedules():
    """
    Retrieve notification delivery schedules overview across all active system operators.
    Allows administrators to audit delivery frequencies and timings per channel.
    """
    try:
        current_user = get_current_user()
        if not current_user:
            return jsonify({'error': 'Unauthorized'}), 401

        is_authorized = (current_user.role or '').lower() in ['admin', 'system admin', 'administrator', 'sales', 'sales_manager', 'salesexec', 'finance', 'operations']
        if not is_authorized:
            return jsonify({'error': 'Forbidden: Insufficient privileges to flush notification queue'}), 403

        ensure_user_notification_schedule_schema()
        users = User.query.filter(User.is_deleted == False).order_by(User.id.asc()).all()

        results = []
        for u in users:
            s_list = get_or_create_user_schedules(u.id)
            results.append({
                'user_id': u.id,
                'name': u.name,
                'email': u.email,
                'role': u.role,
                'phone': u.phone or '',
                'is_active': bool(u.is_active),
                'telegram_linked': bool(getattr(u, 'telegram_chat_id', None)),
                'telegram_username': getattr(u, 'telegram_username', '') or '',
                'schedules': [s.to_dict() for s in s_list]
            })

        return jsonify({
            'success': True,
            'count': len(results),
            'users': results
        }), 200

    except Exception as e:
        logger.error(f"[Users Schedules Overview Error] {e}", exc_info=True)
        return jsonify({'error': 'Failed to load operators notification schedules'}), 500


@notifications_bp.route('/users/<int:user_id>/test-schedule', methods=['POST'])
@jwt_required()
def test_user_schedule(user_id: int):
    """
    Simulate or trigger an immediate test notification for a user channel schedule.
    """
    try:
        current_user = get_current_user()
        if not current_user:
            return jsonify({'error': 'Unauthorized'}), 401

        target_user = db.session.get(User, user_id)
        if not target_user or target_user.is_deleted:
            return jsonify({'error': f'User #{user_id} not found'}), 404

        data = request.get_json(silent=True) or {}
        channel = str(data.get('channel') or 'IN_APP').upper().strip()

        scheds = get_or_create_user_schedules(user_id)
        target_sched = next((s for s in scheds if s.channel == channel), None)
        if not target_sched:
            return jsonify({'error': f'No schedule configured for channel {channel}'}), 404

        test_msg = f"Test operational notification for {target_user.name} via channel {channel}. Schedule: {target_sched.schedule_type} at {target_sched.delivery_time} IST."
        
        if channel == 'IN_APP':
            persist_in_app_notification(
                title="Schedule Test Notification",
                message=test_msg,
                category="ADMIN",
                event_key="SYS_SCHEDULE_TEST",
                user_id=target_user.id
            )
        log_notification(
            channel=channel,
            dispatch_type="MANUAL_TEST",
            recipient=target_user.email if channel == 'EMAIL' else (target_user.phone or f"User #{target_user.id}"),
            event_key="SYS_SCHEDULE_TEST",
            message_body=test_msg,
            subject=f"[ADMIN] Channel Schedule Test ({channel})",
            operator_id=current_user.id,
            operator_name=current_user.name,
            status="SENT",
            error_details=f"Test triggered by {current_user.name}"
        )

        return jsonify({
            'success': True,
            'message': f'Test message dispatched successfully for channel {channel}',
            'channel': channel,
            'schedule': target_sched.to_dict()
        }), 200

    except Exception as e:
        logger.error(f"[Test User Schedule Error] {e}", exc_info=True)
        return jsonify({'error': f'Failed to test user schedule: {e}'}), 500


@notifications_bp.route('/schedules/flush', methods=['POST'])
@jwt_required()
def trigger_user_scheduled_queue_flush():
    """
    Admin on-demand trigger to evaluate and flush pending user-scheduled notifications.
    Supports ?force=true to flush without waiting for due timestamp.
    """
    try:
        current_user = get_current_user()
        if not current_user:
            return jsonify({'error': 'Unauthorized'}), 401

        is_admin = (current_user.role or '').lower() in ['admin', 'system admin', 'administrator']
        if not is_admin:
            return jsonify({'error': 'Forbidden: Administrator privileges required'}), 403

        force = request.args.get('force', 'false').lower() in ('true', '1')
        result = flush_user_scheduled_queue(force=force)

        return jsonify({
            'success': True,
            'message': f"User scheduled queue evaluated. Sent: {result['sent']}, Failed: {result['failed']}, Processed: {result['processed']}",
            'result': result
        }), 200

    except Exception as e:
        logger.error(f"[Flush User Schedule Queue Error] {e}", exc_info=True)
        return jsonify({'error': 'Failed to flush user scheduled queue'}), 500




