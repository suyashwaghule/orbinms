"""Orbi Command Center API — Strict Platform Owner Portal (Zero Tenant Operational Data Visibility)."""

import hashlib
import re
import secrets
import time
from datetime import datetime, timedelta
from typing import Optional

from flask import Blueprint, Response, jsonify, request, stream_with_context
from flask_jwt_extended import jwt_required
from sqlalchemy import func

from app import db
from app.models import (
    CommandCenterAuditLog,
    IspTenant,
    OnboardingFrictionEvent,
    User,
    UserActivationCode,
)
from app.models_network import NetworkDevice, OltSnmpWalkSubmission
from app.monitoring.v2.vendors import list_vendor_profiles
from app.routes.auth_utils import get_current_authenticated_user, super_admin_required

command_center_bp = Blueprint("command_center", __name__)

_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _slugify_tenant_id(company_name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", (company_name or "").strip().lower()).strip("_")
    base = slug[:44] or "isp_tenant"
    candidate = base
    idx = 2
    while IspTenant.query.filter_by(tenant_id=candidate, is_deleted=False).first() is not None:
        candidate = f"{base[:40]}_{idx}"
        idx += 1
    return candidate


def _tombstone_user(user: User) -> None:
    """Soft-delete user and free unique email so it can be cleanly reused."""
    original_email = (user.email or "").strip().lower()
    if not original_email.startswith("deleted_"):
        tag = f"deleted_{user.id}_{int(time.time())}_"
        user.email = (tag + original_email)[:120]
    user.is_active = False
    user.is_deleted = True


def _free_soft_deleted_email(email: str) -> None:
    stale = User.query.filter(func.lower(User.email) == email, User.is_deleted == True).all()
    for row in stale:
        _tombstone_user(row)


def _generate_activation_code_pair() -> tuple[str, str, str]:
    """Return (plaintext_code, sha256_hash, masked_preview)."""
    p1 = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(4))
    p2 = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(4))
    plaintext = f"ORBI-{p1}-{p2}"
    norm = plaintext.replace("-", "").strip().upper()
    digest = hashlib.sha256(norm.encode("utf-8")).hexdigest()
    preview = f"ORBI-****-{p2}"
    return plaintext, digest, preview


def _parse_expires_at(raw_iso: Optional[str], valid_days: Optional[int] = None) -> Optional[datetime]:
    if valid_days is not None:
        return datetime.utcnow() + timedelta(days=max(1, int(valid_days)))
    if not raw_iso:
        return None
    s = str(raw_iso).strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = dt.astimezone(tz=None).replace(tzinfo=None)
        return dt
    except Exception:
        return None


def _log_cc_action(
    actor,
    action: str,
    target_tenant_id: Optional[str] = None,
    target_user_email: Optional[str] = None,
    details: Optional[str] = None,
):
    row = CommandCenterAuditLog(
        actor_user_id=getattr(actor, "id", None),
        actor_email=getattr(actor, "email", None) or "super_admin",
        action=action[:64],
        target_tenant_id=(target_tenant_id or "")[:64] or None,
        target_user_email=(target_user_email or "")[:120] or None,
        details=(details or "")[:500] or None,
    )
    db.session.add(row)


def _issue_code_for_user(user: User, actor, expires_hours: int = 72) -> tuple[str, UserActivationCode]:
    # Revoke any previously unused activation codes for this user
    prior = UserActivationCode.query.filter_by(user_id=user.id, is_revoked=False, used_at=None).all()
    for row in prior:
        row.is_revoked = True

    plaintext, digest, preview = _generate_activation_code_pair()
    code_row = UserActivationCode(
        code_hash=digest,
        code_preview=preview,
        user_id=user.id,
        tenant_id=user.tenant_id,
        email=user.email.lower(),
        created_by_user_id=getattr(actor, "id", None),
        expires_at=datetime.utcnow() + timedelta(hours=max(1, min(int(expires_hours or 72), 720))),
        is_revoked=False,
    )
    db.session.add(code_row)
    return plaintext, code_row


@command_center_bp.route("/overview", methods=["GET"])
@jwt_required()
@super_admin_required()
def get_command_center_overview():
    """Aggregate SaaS KPIs (counts only — zero company device/subscriber PII)."""
    tenants = IspTenant.query.filter_by(is_deleted=False).order_by(IspTenant.company_name.asc()).all()
    total_companies = len(tenants)
    active_companies = sum(1 for t in tenants if (t.status or "").lower() == "active" and t.is_subscription_active())
    trial_companies = sum(1 for t in tenants if (t.status or "").lower() == "trial" and t.is_subscription_active())
    suspended_companies = sum(1 for t in tenants if not t.is_subscription_active())

    users = User.query.filter(User.is_deleted == False, func.lower(User.role) != "super_admin").all()
    pending_activation_users = sum(
        1 for u in users if str(getattr(u, "password_hash", "") or "").startswith("!PENDING!")
    )
    active_codes = UserActivationCode.query.filter(
        UserActivationCode.is_deleted == False,
        UserActivationCode.is_revoked == False,
        UserActivationCode.used_at.is_(None),
        UserActivationCode.expires_at >= datetime.utcnow(),
    ).count()

    # Aggregate integer counts grouped by tenant_id (never expose device names, IPs, or ONUs)
    olt_counts = dict(
        db.session.query(NetworkDevice.tenant_id, func.count(NetworkDevice.id))
        .filter(
            NetworkDevice.is_deleted == False,
            NetworkDevice.device_type.in_(("olt", "gpon_olt", "epon_olt")),
        )
        .group_by(NetworkDevice.tenant_id)
        .all()
    )
    user_counts = dict(
        db.session.query(User.tenant_id, func.count(User.id))
        .filter(User.is_deleted == False, func.lower(User.role) != "super_admin")
        .group_by(User.tenant_id)
        .all()
    )
    walk_counts = dict(
        db.session.query(OltSnmpWalkSubmission.tenant_id, func.count(OltSnmpWalkSubmission.id))
        .filter(OltSnmpWalkSubmission.is_deleted == False, OltSnmpWalkSubmission.status != "capturing")
        .group_by(OltSnmpWalkSubmission.tenant_id)
        .all()
    )

    total_walks = OltSnmpWalkSubmission.query.filter(
        OltSnmpWalkSubmission.is_deleted == False,
        OltSnmpWalkSubmission.status != "capturing",
    ).count()
    profiles = list_vendor_profiles()
    olt_profiles = [p for p in profiles if any(t in ("olt", "gpon_olt", "epon_olt") for t in (p.get("device_types") or []))]

    company_summaries = []
    for t in tenants:
        td = t.to_dict()
        td["olt_count"] = int(olt_counts.get(t.tenant_id, 0) or 0)
        td["user_count"] = int(user_counts.get(t.tenant_id, 0) or 0)
        td["walk_count"] = int(walk_counts.get(t.tenant_id, 0) or 0)
        company_summaries.append(td)

    return jsonify({
        "success": True,
        "privacy_mode": "strict_aggregate_only",
        "kpis": {
            "total_companies": total_companies,
            "active_companies": active_companies,
            "trial_companies": trial_companies,
            "suspended_companies": suspended_companies,
            "total_users": len(users),
            "pending_activation_users": pending_activation_users,
            "active_activation_codes": active_codes,
            "total_walks_received": total_walks,
            "supported_olt_vendors": len(olt_profiles),
            "verified_vendors": sum(1 for p in profiles if p.get("support_tier") == "verified"),
            "beta_vendors": sum(1 for p in profiles if p.get("support_tier") == "beta"),
        },
        "companies": company_summaries,
    }), 200


@command_center_bp.route("/companies", methods=["GET"])
@jwt_required()
@super_admin_required()
def list_companies():
    status_filter = (request.args.get("status") or "").strip().lower()
    search_q = (request.args.get("q") or "").strip().lower()

    q = IspTenant.query.filter_by(is_deleted=False)
    if status_filter:
        q = q.filter(func.lower(IspTenant.status) == status_filter)
    tenants = q.order_by(IspTenant.created_at.desc()).all()

    olt_counts = dict(
        db.session.query(NetworkDevice.tenant_id, func.count(NetworkDevice.id))
        .filter(NetworkDevice.is_deleted == False, NetworkDevice.device_type.in_(("olt", "gpon_olt", "epon_olt")))
        .group_by(NetworkDevice.tenant_id)
        .all()
    )
    user_counts = dict(
        db.session.query(User.tenant_id, func.count(User.id))
        .filter(User.is_deleted == False, func.lower(User.role) != "super_admin")
        .group_by(User.tenant_id)
        .all()
    )
    walk_counts = dict(
        db.session.query(OltSnmpWalkSubmission.tenant_id, func.count(OltSnmpWalkSubmission.id))
        .filter(OltSnmpWalkSubmission.is_deleted == False, OltSnmpWalkSubmission.status != "capturing")
        .group_by(OltSnmpWalkSubmission.tenant_id)
        .all()
    )

    items = []
    for t in tenants:
        if search_q and search_q not in (t.company_name or "").lower() and search_q not in (t.tenant_id or "").lower() and search_q not in (t.contact_email or "").lower():
            continue
        td = t.to_dict()
        td["olt_count"] = int(olt_counts.get(t.tenant_id, 0) or 0)
        td["user_count"] = int(user_counts.get(t.tenant_id, 0) or 0)
        td["walk_count"] = int(walk_counts.get(t.tenant_id, 0) or 0)
        items.append(td)

    return jsonify({"success": True, "total": len(items), "companies": items}), 200


def _build_or_restore_tenant(data: dict) -> tuple[Optional[IspTenant], Optional[tuple]]:
    """Validate and stage an IspTenant create or soft-delete restore without committing."""
    company_name = str(data.get("company_name") or "").strip()
    if not company_name:
        return None, (jsonify({"success": False, "error": "company_name is required"}), 400)

    raw_tid = str(data.get("tenant_id") or "").strip().lower()
    if raw_tid:
        tenant_id = re.sub(r"[^a-z0-9_-]+", "_", raw_tid).strip("_")[:64]
        if not tenant_id:
            return None, (jsonify({"success": False, "error": "Invalid tenant_id"}), 400)
    else:
        tenant_id = _slugify_tenant_id(company_name)

    plan = str(data.get("plan") or "starter").strip().lower()
    if plan not in ("starter", "growth", "enterprise", "custom"):
        plan = "starter"

    status = str(data.get("status") or "active").strip().lower()
    if status not in ("active", "trial", "suspended", "expired"):
        status = "active"

    valid_days = data.get("valid_days")
    if valid_days is None and status == "trial":
        valid_days = 14
    expires_at = _parse_expires_at(data.get("expires_at"), int(valid_days) if valid_days is not None else None)
    contact_email = str(data.get("contact_email") or "").strip()[:120] or None
    max_olts = max(1, int(data.get("max_olts") or 10))
    max_users = max(1, int(data.get("max_users") or 10))
    notes = str(data.get("notes") or "").strip()[:500] or None

    existing = IspTenant.query.filter_by(tenant_id=tenant_id).first()
    if existing is not None:
        if not existing.is_deleted:
            return None, (jsonify({
                "success": False,
                "error": f"Company tenant_id '{tenant_id}' already exists in ISP Companies (edit/delete it there or choose another slug)."
            }), 409)
        existing.is_deleted = False
        existing.company_name = company_name[:160]
        existing.contact_email = contact_email
        existing.plan = plan
        existing.status = status
        existing.max_olts = max_olts
        existing.max_users = max_users
        existing.expires_at = expires_at
        existing.notes = notes
        return existing, None

    tenant = IspTenant(
        tenant_id=tenant_id,
        company_name=company_name[:160],
        contact_email=contact_email,
        plan=plan,
        status=status,
        max_olts=max_olts,
        max_users=max_users,
        expires_at=expires_at,
        notes=notes,
    )
    db.session.add(tenant)
    return tenant, None


@command_center_bp.route("/onboard", methods=["POST"])
@jwt_required()
@super_admin_required()
def atomic_onboard_isp():
    """Atomically register an ISP company + its first admin + activation code in one transaction."""
    data = request.get_json(silent=True) or {}
    user_name = str(data.get("user_name") or data.get("admin_name") or "").strip()
    user_email = str(data.get("user_email") or data.get("admin_email") or "").strip().lower()
    role = str(data.get("role") or "admin").strip().lower()
    expires_hours = int(data.get("expires_hours") or 72)

    if not user_name or not user_email:
        return jsonify({"success": False, "error": "Admin name and login email are required"}), 400
    if "@" not in user_email or "." not in user_email.split("@")[-1]:
        return jsonify({"success": False, "error": "Enter a valid admin login email"}), 400
    if role == "super_admin":
        return jsonify({"success": False, "error": "Cannot provision additional super_admin accounts via onboarding"}), 403
    if role not in ("admin", "network", "operator", "viewer", "user"):
        role = "admin"

    active_dup = User.query.filter(func.lower(User.email) == user_email, User.is_deleted == False).first()
    if active_dup is not None:
        return jsonify({"success": False, "error": f"A user with email '{user_email}' already exists"}), 409

    tenant, err_resp = _build_or_restore_tenant(data)
    if err_resp is not None:
        return err_resp

    _free_soft_deleted_email(user_email)
    db.session.flush()

    default_perms = ["network:*"] if role in ("admin", "network", "operator") else ["network:read"]
    user = User(
        name=user_name[:100],
        email=user_email[:120],
        password_hash=f"!PENDING!{secrets.token_hex(16)}",
        role=role,
        portals=["network"],
        permissions=default_perms,
        tenant_id=tenant.tenant_id,
        allowed_sites=[],
        is_active=True,
        is_deleted=False,
    )
    db.session.add(user)
    db.session.flush()

    actor = get_current_authenticated_user()
    plaintext_code, code_row = _issue_code_for_user(user, actor, expires_hours=expires_hours)
    _log_cc_action(
        actor,
        "company_created",
        target_tenant_id=tenant.tenant_id,
        details=f"Guided onboard '{tenant.company_name}' (plan={tenant.plan}, status={tenant.status})",
    )
    _log_cc_action(
        actor,
        "user_registered_with_code",
        target_tenant_id=tenant.tenant_id,
        target_user_email=user_email,
        details=f"Registered admin '{user_name}' ({user_email}) with code {code_row.code_preview}",
    )
    db.session.commit()

    return jsonify({
        "success": True,
        "company": tenant.to_dict(),
        "user": user.to_dict(),
        "activation_code": plaintext_code,
        "activation": code_row.to_dict(),
    }), 201


@command_center_bp.route("/companies", methods=["POST"])
@jwt_required()
@super_admin_required()
def create_company():
    data = request.get_json(silent=True) or {}
    tenant, err_resp = _build_or_restore_tenant(data)
    if err_resp is not None:
        return err_resp

    db.session.flush()
    actor = get_current_authenticated_user()
    _log_cc_action(
        actor,
        "company_created",
        target_tenant_id=tenant.tenant_id,
        details=f"Registered company '{tenant.company_name}' (plan={tenant.plan}, status={tenant.status}, max_olts={tenant.max_olts}, max_users={tenant.max_users})",
    )
    db.session.commit()
    return jsonify({"success": True, "company": tenant.to_dict()}), 201


@command_center_bp.route("/companies/<string:tenant_id>", methods=["DELETE"])
@jwt_required()
@super_admin_required()
def delete_company(tenant_id: str):
    tenant = IspTenant.query.filter_by(tenant_id=tenant_id, is_deleted=False).first()
    if not tenant:
        return jsonify({"success": False, "error": "Company not found"}), 404

    data = request.get_json(silent=True) or {}
    force = str(request.args.get("force") or data.get("force") or "").lower() in ("1", "true", "yes")
    dev_count = NetworkDevice.query.filter_by(tenant_id=tenant_id, is_deleted=False).count()
    if dev_count > 0 and not force:
        return jsonify({
            "success": False,
            "error": f"Company '{tenant.company_name}' still has {dev_count} monitored device(s). Confirm force removal to proceed.",
            "device_count": dev_count,
        }), 409

    tenant_users = User.query.filter_by(tenant_id=tenant_id, is_deleted=False).all()
    for u in tenant_users:
        if (u.role or "").strip().lower() == "super_admin":
            continue
        _tombstone_user(u)
        UserActivationCode.query.filter_by(user_id=u.id, is_deleted=False).update(
            {"is_revoked": True, "is_deleted": True}, synchronize_session=False
        )

    UserActivationCode.query.filter_by(tenant_id=tenant_id, is_deleted=False).update(
        {"is_revoked": True, "is_deleted": True}, synchronize_session=False
    )
    tenant.status = "suspended"
    tenant.is_deleted = True

    actor = get_current_authenticated_user()
    _log_cc_action(
        actor,
        "company_deleted",
        target_tenant_id=tenant_id,
        details=f"Removed company '{tenant.company_name}' (removed_users={len(tenant_users)}, active_devices={dev_count}, force={force})",
    )
    db.session.commit()
    return jsonify({"success": True, "deleted_tenant_id": tenant_id, "removed_users": len(tenant_users)}), 200


@command_center_bp.route("/companies/<string:tenant_id>", methods=["PUT"])
@jwt_required()
@super_admin_required()
def update_company(tenant_id: str):
    tenant = IspTenant.query.filter_by(tenant_id=tenant_id, is_deleted=False).first()
    if not tenant:
        return jsonify({"success": False, "error": "Company not found"}), 404

    data = request.get_json(silent=True) or {}
    if "company_name" in data and str(data["company_name"] or "").strip():
        tenant.company_name = str(data["company_name"]).strip()[:160]
    if "contact_email" in data:
        tenant.contact_email = str(data["contact_email"] or "").strip()[:120] or None
    if "plan" in data and str(data["plan"] or "").strip().lower() in ("starter", "growth", "enterprise", "custom"):
        tenant.plan = str(data["plan"]).strip().lower()
    if "status" in data and str(data["status"] or "").strip().lower() in ("active", "trial", "suspended", "expired"):
        tenant.status = str(data["status"]).strip().lower()
    if "max_olts" in data and data["max_olts"] is not None:
        tenant.max_olts = max(1, int(data["max_olts"]))
    if "max_users" in data and data["max_users"] is not None:
        tenant.max_users = max(1, int(data["max_users"]))
    if "notes" in data:
        tenant.notes = str(data["notes"] or "").strip()[:500] or None
    if "extend_days" in data and data["extend_days"]:
        base = tenant.expires_at if (tenant.expires_at and tenant.expires_at > datetime.utcnow()) else datetime.utcnow()
        tenant.expires_at = base + timedelta(days=max(1, int(data["extend_days"])))
    elif "expires_at" in data:
        tenant.expires_at = _parse_expires_at(data.get("expires_at"))

    actor = get_current_authenticated_user()
    _log_cc_action(
        actor,
        "company_updated",
        target_tenant_id=tenant_id,
        details=f"Updated '{tenant.company_name}' (plan={tenant.plan}, status={tenant.status})",
    )
    db.session.commit()
    return jsonify({"success": True, "company": tenant.to_dict()}), 200


@command_center_bp.route("/companies/<string:tenant_id>/subscription", methods=["POST"])
@jwt_required()
@super_admin_required()
def manage_company_subscription(tenant_id: str):
    tenant = IspTenant.query.filter_by(tenant_id=tenant_id, is_deleted=False).first()
    if not tenant:
        return jsonify({"success": False, "error": "Company not found"}), 404

    data = request.get_json(silent=True) or {}
    action = str(data.get("action") or "").strip().lower()
    if action not in ("activate", "suspend", "trial", "expire", "renew"):
        return jsonify({"success": False, "error": "action must be one of activate, suspend, trial, expire, renew"}), 400

    if action == "activate":
        tenant.status = "active"
        if data.get("extend_days"):
            tenant.expires_at = datetime.utcnow() + timedelta(days=max(1, int(data["extend_days"])))
        elif tenant.expires_at and tenant.expires_at < datetime.utcnow():
            tenant.expires_at = None
    elif action == "suspend":
        tenant.status = "suspended"
    elif action == "trial":
        tenant.status = "trial"
        days = int(data.get("extend_days") or 14)
        tenant.expires_at = datetime.utcnow() + timedelta(days=max(1, days))
    elif action == "expire":
        tenant.status = "expired"
        tenant.expires_at = datetime.utcnow() - timedelta(minutes=1)
    elif action == "renew":
        days = int(data.get("extend_days") or 30)
        base = tenant.expires_at if (tenant.expires_at and tenant.expires_at > datetime.utcnow()) else datetime.utcnow()
        tenant.expires_at = base + timedelta(days=max(1, days))
        if tenant.status in ("suspended", "expired"):
            tenant.status = "active"

    if data.get("plan") in ("starter", "growth", "enterprise", "custom"):
        tenant.plan = data["plan"]
    if data.get("max_olts") is not None:
        tenant.max_olts = max(1, int(data["max_olts"]))
    if data.get("max_users") is not None:
        tenant.max_users = max(1, int(data["max_users"]))

    actor = get_current_authenticated_user()
    _log_cc_action(
        actor,
        f"subscription_{action}",
        target_tenant_id=tenant_id,
        details=f"Subscription action '{action}' on '{tenant.company_name}' (status={tenant.status})",
    )
    db.session.commit()
    return jsonify({"success": True, "company": tenant.to_dict()}), 200


@command_center_bp.route("/users", methods=["GET"])
@jwt_required()
@super_admin_required()
def list_registered_users():
    tenant_filter = (request.args.get("tenant_id") or "").strip()
    search_q = (request.args.get("q") or "").strip().lower()

    q = User.query.filter(User.is_deleted == False, func.lower(User.role) != "super_admin")
    if tenant_filter:
        q = q.filter(User.tenant_id == tenant_filter)
    users = q.order_by(User.id.desc()).all()

    tenants_by_id = {t.tenant_id: t.company_name for t in IspTenant.query.filter_by(is_deleted=False).all()}
    codes = UserActivationCode.query.filter_by(is_deleted=False).order_by(UserActivationCode.id.desc()).all()
    latest_code_by_user = {}
    for c in codes:
        if c.user_id not in latest_code_by_user:
            latest_code_by_user[c.user_id] = c.to_dict()

    items = []
    for u in users:
        if search_q and search_q not in (u.email or "").lower() and search_q not in (u.name or "").lower() and search_q not in (u.tenant_id or "").lower():
            continue
        ud = u.to_dict()
        ud["company_name"] = tenants_by_id.get(u.tenant_id, u.tenant_id or "Unassigned")
        ud["latest_activation_code"] = latest_code_by_user.get(u.id)
        items.append(ud)

    return jsonify({"success": True, "total": len(items), "users": items}), 200


@command_center_bp.route("/users", methods=["POST"])
@jwt_required()
@super_admin_required()
def register_company_user():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name") or "").strip()
    email = str(data.get("email") or "").strip().lower()
    tenant_id = str(data.get("tenant_id") or "").strip()
    role = str(data.get("role") or "admin").strip().lower()
    expires_hours = int(data.get("expires_hours") or 72)

    if not name or not email or not tenant_id:
        return jsonify({"success": False, "error": "name, email, and tenant_id are required"}), 400
    if role == "super_admin":
        return jsonify({"success": False, "error": "Cannot provision additional super_admin accounts via tenant registration"}), 403
    if role not in ("admin", "network", "operator", "viewer", "user"):
        role = "admin"

    tenant = IspTenant.query.filter_by(tenant_id=tenant_id, is_deleted=False).first()
    if not tenant:
        return jsonify({"success": False, "error": f"Company '{tenant_id}' not found"}), 404

    current_user_count = User.query.filter_by(tenant_id=tenant_id, is_deleted=False).count()
    if current_user_count >= int(tenant.max_users or 10):
        return jsonify({
            "success": False,
            "error": f"Company '{tenant.company_name}' reached its user quota ({tenant.max_users} users). Increase max_users first.",
        }), 409

    if User.query.filter(func.lower(User.email) == email, User.is_deleted == False).first():
        return jsonify({"success": False, "error": "A user with this email already exists"}), 409

    _free_soft_deleted_email(email)
    db.session.flush()

    default_perms = ["network:*"] if role in ("admin", "network", "operator") else ["network:read"]
    perms = data.get("permissions")
    if not isinstance(perms, list) or not perms:
        perms = default_perms

    user = User(
        name=name[:100],
        email=email[:120],
        password_hash=f"!PENDING!{secrets.token_hex(16)}",
        role=role,
        portals=["network"],
        permissions=perms,
        tenant_id=tenant_id,
        allowed_sites=data.get("allowed_sites") if isinstance(data.get("allowed_sites"), list) else [],
        is_active=True,
        is_deleted=False,
    )
    db.session.add(user)
    db.session.flush()

    plaintext_code, code_row = _issue_code_for_user(user, get_current_authenticated_user(), expires_hours=expires_hours)
    _log_cc_action(
        get_current_authenticated_user(),
        "user_registered_with_code",
        target_tenant_id=tenant_id,
        target_user_email=email,
        details=f"Registered user '{name}' ({email}) for '{tenant.company_name}' with one-time activation code {code_row.code_preview}",
    )
    db.session.commit()

    return jsonify({
        "success": True,
        "user": user.to_dict(),
        "activation_code": plaintext_code,
        "activation": code_row.to_dict(),
    }), 201


@command_center_bp.route("/users/<int:user_id>/activation-code", methods=["POST"])
@jwt_required()
@super_admin_required()
def regenerate_user_activation_code(user_id: int):
    user = User.query.filter_by(id=user_id, is_deleted=False).first()
    if not user or (user.role or "").strip().lower() == "super_admin":
        return jsonify({"success": False, "error": "User not found"}), 404

    data = request.get_json(silent=True) or {}
    expires_hours = int(data.get("expires_hours") or 72)
    reset_pwd = bool(data.get("reset_password", True))
    if reset_pwd or not str(user.password_hash or "").startswith("!PENDING!"):
        if reset_pwd:
            user.password_hash = f"!PENDING!{secrets.token_hex(16)}"

    actor = get_current_authenticated_user()
    plaintext_code, code_row = _issue_code_for_user(user, actor, expires_hours=expires_hours)
    _log_cc_action(
        actor,
        "activation_code_issued",
        target_tenant_id=user.tenant_id,
        target_user_email=user.email,
        details=f"Issued fresh one-time activation code {code_row.code_preview} for {user.email}",
    )
    db.session.commit()

    return jsonify({
        "success": True,
        "user": user.to_dict(),
        "activation_code": plaintext_code,
        "activation": code_row.to_dict(),
    }), 200


@command_center_bp.route("/users/<int:user_id>/toggle-active", methods=["POST"])
@jwt_required()
@super_admin_required()
def toggle_company_user_active(user_id: int):
    user = User.query.filter_by(id=user_id, is_deleted=False).first()
    if not user or (user.role or "").strip().lower() == "super_admin":
        return jsonify({"success": False, "error": "User not found"}), 404

    data = request.get_json(silent=True) or {}
    if "is_active" in data:
        user.is_active = bool(data["is_active"])
    else:
        user.is_active = not bool(user.is_active)

    actor = get_current_authenticated_user()
    _log_cc_action(
        actor,
        "user_status_changed",
        target_tenant_id=user.tenant_id,
        target_user_email=user.email,
        details=f"Set user {user.email} is_active={user.is_active}",
    )
    db.session.commit()
    return jsonify({"success": True, "user": user.to_dict()}), 200


@command_center_bp.route("/users/<int:user_id>", methods=["PUT"])
@jwt_required()
@super_admin_required()
def update_company_user(user_id: int):
    user = User.query.filter_by(id=user_id, is_deleted=False).first()
    if not user or (user.role or "").strip().lower() == "super_admin":
        return jsonify({"success": False, "error": "User not found"}), 404

    data = request.get_json(silent=True) or {}
    if "name" in data and str(data["name"] or "").strip():
        user.name = str(data["name"]).strip()[:100]
    if "role" in data:
        new_role = str(data["role"] or "").strip().lower()
        if new_role == "super_admin":
            return jsonify({"success": False, "error": "Cannot elevate account to super_admin"}), 403
        if new_role in ("admin", "network", "operator", "viewer", "user"):
            user.role = new_role
            user.permissions = ["network:*"] if new_role in ("admin", "network", "operator") else ["network:read"]
    if "tenant_id" in data:
        next_tid = str(data.get("tenant_id") or "").strip()
        if not next_tid:
            return jsonify({"success": False, "error": "Select an ISP company to assign this user"}), 400
        tenant = IspTenant.query.filter_by(tenant_id=next_tid, is_deleted=False).first()
        if not tenant:
            return jsonify({"success": False, "error": f"Company '{next_tid}' not found"}), 404
        user.tenant_id = next_tid
    if "is_active" in data:
        user.is_active = bool(data["is_active"])

    actor = get_current_authenticated_user()
    _log_cc_action(
        actor,
        "user_updated",
        target_tenant_id=user.tenant_id,
        target_user_email=user.email,
        details=f"Updated user {user.email} (role={user.role}, tenant_id={user.tenant_id}, is_active={user.is_active})",
    )
    db.session.commit()
    return jsonify({"success": True, "user": user.to_dict()}), 200


@command_center_bp.route("/users/<int:user_id>", methods=["DELETE"])
@jwt_required()
@super_admin_required()
def delete_company_user(user_id: int):
    user = User.query.filter_by(id=user_id, is_deleted=False).first()
    if not user or (user.role or "").strip().lower() == "super_admin":
        return jsonify({"success": False, "error": "User not found"}), 404

    actor = get_current_authenticated_user()
    if actor and actor.id == user.id:
        return jsonify({"success": False, "error": "Cannot delete current signed-in user"}), 400

    orig_email = user.email
    orig_tenant = user.tenant_id
    UserActivationCode.query.filter_by(user_id=user.id, is_deleted=False).update(
        {"is_revoked": True, "is_deleted": True}, synchronize_session=False
    )
    _tombstone_user(user)
    _log_cc_action(
        actor,
        "user_deleted",
        target_tenant_id=orig_tenant,
        target_user_email=orig_email,
        details=f"Deleted user {orig_email} (tenant_id={orig_tenant})",
    )
    db.session.commit()
    return jsonify({"success": True, "deleted_user_id": user_id}), 200


@command_center_bp.route("/activation-codes/<int:code_id>/revoke", methods=["POST"])
@jwt_required()
@super_admin_required()
def revoke_activation_code(code_id: int):
    row = UserActivationCode.query.filter_by(id=code_id, is_deleted=False).first()
    if not row:
        return jsonify({"success": False, "error": "Activation code not found"}), 404
    if row.used_at is not None:
        return jsonify({"success": False, "error": "Activation code was already redeemed"}), 409

    row.is_revoked = True
    actor = get_current_authenticated_user()
    _log_cc_action(
        actor,
        "activation_code_revoked",
        target_tenant_id=row.tenant_id,
        target_user_email=row.email,
        details=f"Revoked activation code {row.code_preview}",
    )
    db.session.commit()
    return jsonify({"success": True, "activation": row.to_dict()}), 200


@command_center_bp.route("/snmp-walks", methods=["GET"])
@jwt_required()
@super_admin_required()
def list_command_center_snmp_walks():
    """List one-time OLT SNMP walk files sent to Orbi Command Center (no subscriber/portal operational data)."""
    tenant_filter = (request.args.get("tenant_id") or "").strip()
    vendor_filter = (request.args.get("vendor") or "").strip()
    search_q = (request.args.get("q") or "").strip().lower()

    q = OltSnmpWalkSubmission.query.filter(
        OltSnmpWalkSubmission.is_deleted == False,
        OltSnmpWalkSubmission.status != "capturing",
    )
    if tenant_filter:
        q = q.filter(OltSnmpWalkSubmission.tenant_id == tenant_filter)
    if vendor_filter:
        q = q.filter(OltSnmpWalkSubmission.vendor.ilike(f"%{vendor_filter}%"))

    rows = q.order_by(OltSnmpWalkSubmission.created_at.desc()).limit(300).all()
    tenants_by_id = {t.tenant_id: t.company_name for t in IspTenant.query.filter_by(is_deleted=False).all()}

    items = []
    for r in rows:
        d = r.to_dict(include_payload=False)
        d["company_name"] = tenants_by_id.get(r.tenant_id, r.isp_name or r.tenant_id or "Standalone")
        if search_q:
            hay = f"{d['company_name']} {d.get('vendor','')} {d.get('model','')} {d.get('sys_object_id','')} {d.get('enterprise_oid','')}".lower()
            if search_q not in hay:
                continue
        items.append(d)

    return jsonify({"success": True, "total": len(items), "items": items}), 200


@command_center_bp.route("/snmp-walks/<int:sub_id>/download", methods=["GET"])
@jwt_required()
@super_admin_required()
def download_command_center_snmp_walk(sub_id: int):
    sub = OltSnmpWalkSubmission.query.filter_by(id=sub_id, is_deleted=False).first()
    if not sub:
        return jsonify({"success": False, "error": "SNMP walk submission not found"}), 404
    if sub.status == "capturing":
        return jsonify({"success": False, "capturing": True, "error": "SNMP walk capture is still in progress."}), 409

    tenant_slug = re.sub(r"[^a-z0-9_-]+", "_", (sub.tenant_id or "isp").lower()).strip("_") or "isp"
    vendor_slug = re.sub(r"[^a-z0-9_-]+", "_", (sub.vendor or "unknown").lower()).strip("_") or "unknown"
    fname = f"orbi_walk_{sub.id}_{tenant_slug}_{vendor_slug}.txt"
    return Response(
        stream_with_context(sub.stream_chunks()),
        mimetype="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@command_center_bp.route("/snmp-walks/<int:sub_id>/preview", methods=["GET"])
@jwt_required()
@super_admin_required()
def preview_command_center_snmp_walk(sub_id: int):
    sub = OltSnmpWalkSubmission.query.filter_by(id=sub_id, is_deleted=False).first()
    if not sub:
        return jsonify({"success": False, "error": "SNMP walk submission not found"}), 404
    lines, has_more = sub.iter_preview_lines(limit=200)
    return jsonify({
        "success": True,
        "submission": sub.to_dict(include_payload=False),
        "preview_lines": lines,
        "truncated": bool(has_more or (sub.oid_count or len(lines)) > len(lines)),
    }), 200


@command_center_bp.route("/vendor-catalog", methods=["GET"])
@jwt_required()
@super_admin_required()
def get_command_center_vendor_catalog():
    profiles = list_vendor_profiles()
    walk_counts = dict(
        db.session.query(func.lower(OltSnmpWalkSubmission.vendor), func.count(OltSnmpWalkSubmission.id))
        .filter(OltSnmpWalkSubmission.is_deleted == False, OltSnmpWalkSubmission.status != "capturing")
        .group_by(func.lower(OltSnmpWalkSubmission.vendor))
        .all()
    )
    for prof in profiles:
        k = (prof.get("key") or "").lower()
        name = (prof.get("vendor") or "").lower()
        prof["walks_collected"] = int(walk_counts.get(k, 0) or walk_counts.get(name, 0) or 0)

    return jsonify({
        "success": True,
        "total": len(profiles),
        "verified_count": sum(1 for p in profiles if p.get("support_tier") == "verified"),
        "beta_count": sum(1 for p in profiles if p.get("support_tier") == "beta"),
        "profiles": profiles,
    }), 200


@command_center_bp.route("/audit-logs", methods=["GET"])
@jwt_required()
@super_admin_required()
def list_command_center_audit_logs():
    limit = min(max(int(request.args.get("limit", 100) or 100), 1), 300)
    rows = CommandCenterAuditLog.query.filter_by(is_deleted=False).order_by(CommandCenterAuditLog.created_at.desc()).limit(limit).all()
    return jsonify({"success": True, "total": len(rows), "items": [r.to_dict() for r in rows]}), 200


@command_center_bp.route("/friction-analytics", methods=["GET"])
@jwt_required()
@super_admin_required()
def get_friction_analytics():
    """Anonymized aggregate preflight failures, wizard funnel & docs helpfulness."""
    events = OnboardingFrictionEvent.query.filter_by(is_deleted=False).order_by(OnboardingFrictionEvent.created_at.desc()).limit(2000).all()

    total_probes = 0
    probe_success = 0
    probe_errors = 0
    diag_counts = {}
    vendor_diag_counts = {}
    guided_created = 0
    docs_votes = {}

    for ev in events:
        if ev.event_type == "preflight_probe":
            total_probes += 1
            if ev.outcome == "success":
                probe_success += 1
            else:
                probe_errors += 1
            code = ev.diagnosis_code or "UNKNOWN"
            diag_counts[code] = diag_counts.get(code, 0) + 1
            if ev.outcome != "success":
                key = (ev.vendor or "Unspecified", code)
                vendor_diag_counts[key] = vendor_diag_counts.get(key, 0) + 1
        elif ev.event_type == "device_created":
            guided_created += 1
        elif ev.event_type == "docs_helpful" and ev.doc_slug:
            entry = docs_votes.setdefault(ev.doc_slug, {"yes": 0, "no": 0})
            if ev.helpful:
                entry["yes"] += 1
            else:
                entry["no"] += 1

    top_friction = [
        {"vendor": k[0], "diagnosis_code": k[1], "count": cnt}
        for k, cnt in sorted(vendor_diag_counts.items(), key=lambda x: x[1], reverse=True)[:10]
    ]
    docs_summary = [
        {
            "slug": slug,
            "helpful_yes": counts["yes"],
            "helpful_no": counts["no"],
            "helpful_pct": int(round((counts["yes"] / max(1, counts["yes"] + counts["no"])) * 100)),
        }
        for slug, counts in sorted(docs_votes.items())
    ]

    return jsonify({
        "success": True,
        "privacy_mode": "strict_anonymized_aggregate",
        "summary": {
            "total_preflight_probes": total_probes,
            "preflight_success_count": probe_success,
            "preflight_error_count": probe_errors,
            "guided_devices_created": guided_created,
        },
        "diagnosis_breakdown": diag_counts,
        "top_vendor_friction": top_friction,
        "docs_helpfulness": docs_summary,
    }), 200
