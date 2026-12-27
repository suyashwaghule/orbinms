"""Phase 1 MIB Catalog, Enterprise Lookup, and Guarded Multi-Vendor SNMP Read/Write APIs."""

import hashlib
import logging
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from flask import Blueprint, Response, jsonify, request
from flask_jwt_extended import jwt_required
from sqlalchemy.exc import IntegrityError

from app import db
from app.models_network import DeviceWriteAuditLog, NetworkDevice, OLTCredential, OltSnmpWalkSubmission
from app.monitoring.v2.mib_catalog import mib_catalog
from app.monitoring.v2.snmp_client import SNMPClient, SNMPv3Config
from app.monitoring.v2.vendors.profiles import detect_vendor_profile
from app.routes.auth_utils import (
    admin_required,
    apply_device_tenant_scope,
    can_access_device,
    get_current_authenticated_user,
    permission_required,
)

logger = logging.getLogger(__name__)
mib_ops_bp = Blueprint("network_mib_ops", __name__)

_VALID_DEVICE_CATEGORIES = frozenset({
    "olt", "switch", "router", "firewall", "wireless", "power", "server", "other"
})


def _resolve_device_snmp_params(
    device: NetworkDevice,
    use_rw: bool = False,
    override_community: Optional[str] = None,
) -> Tuple[Optional[str], Optional[SNMPv3Config], str]:
    """Resolve SNMP community / v3 config for read or write operations on a NetworkDevice."""
    cred = getattr(device, "credentials", None)
    ver = ((getattr(cred, "snmp_version", None) if cred else None) or getattr(device, "snmp_version", "v2c") or "v2c").lower()

    if ver == "v3" and cred and getattr(cred, "v3_username", None):
        v3_cfg = SNMPv3Config(
            username=cred.v3_username,
            auth_key=cred.v3_auth_password or None,
            auth_protocol=cred.v3_auth_proto or "SHA256",
            priv_key=cred.v3_priv_password or None,
            priv_protocol=cred.v3_priv_proto or "AES128",
            security_level=cred.v3_sec_level or "authPriv",
        )
        return None, v3_cfg, ver

    if override_community is not None and str(override_community).strip():
        return str(override_community).strip(), None, ver

    if use_rw:
        rw_comm = (
            (getattr(cred, "rw_community", None) if cred else None)
            or getattr(device, "snmp_rw_community", None)
            or ""
        ).strip()
        return rw_comm, None, ver

    ro_comm = (
        (getattr(cred, "community", None) if cred else None)
        or getattr(device, "snmp_community", None)
        or "public"
    )
    return ro_comm, None, ver


def _get_scoped_device_or_error(device_id: int):
    dev = NetworkDevice.query.filter_by(id=device_id, is_deleted=False).first()
    if not dev:
        return None, (jsonify({"success": False, "error": "Device not found"}), 404)
    if not can_access_device(dev):
        return None, (jsonify({"success": False, "error": "Forbidden: outside device scope"}), 403)
    return dev, None


# ---------------------------------------------------------------------------
# MIB & OID Catalog APIs
# ---------------------------------------------------------------------------

@mib_ops_bp.route("/mibs/summary", methods=["GET"])
@jwt_required()
def get_mib_catalog_summary():
    """Return summary metrics and index status for the extracted MIB/OID catalog."""
    return jsonify({"success": True, **mib_catalog.get_summary()}), 200


@mib_ops_bp.route("/mibs/vendors", methods=["GET"])
@jwt_required()
def list_mib_vendors():
    """List normalized vendor folders with MIB, OID, PEN, and trap counts."""
    search = request.args.get("search", "")
    limit = request.args.get("limit", 100, type=int) or 100
    offset = request.args.get("offset", 0, type=int) or 0
    return jsonify({"success": True, **mib_catalog.list_vendors(search=search, limit=limit, offset=offset)}), 200


@mib_ops_bp.route("/mibs/oids", methods=["GET"])
@jwt_required()
def search_mib_oids():
    """Search 1.66M+ extracted OIDs by OID prefix, symbol, module, vendor, or RW access."""
    query = request.args.get("q", "")
    vendor = request.args.get("vendor", "")
    access = request.args.get("access", "")
    nodetype = request.args.get("nodetype", "")
    writable_only = str(request.args.get("writable_only", "")).lower() in ("1", "true", "yes")
    limit = request.args.get("limit", 50, type=int) or 50
    offset = request.args.get("offset", 0, type=int) or 0
    res = mib_catalog.search_oids(
        query=query,
        vendor=vendor,
        access=access,
        nodetype=nodetype,
        writable_only=writable_only,
        limit=limit,
        offset=offset,
    )
    return jsonify({"success": True, **res}), 200


@mib_ops_bp.route("/mibs/lookup", methods=["GET"])
@jwt_required()
def lookup_single_oid():
    """Resolve an exact or instance-suffixed OID and its enterprise PEN vendor."""
    oid = (request.args.get("oid") or "").strip()
    if not oid:
        return jsonify({"success": False, "error": "oid query parameter is required"}), 400
    info = mib_catalog.lookup_oid(oid)
    ent = mib_catalog.resolve_enterprise(oid)
    trap = mib_catalog.lookup_trap(oid)
    return jsonify({
        "success": True,
        "oid": oid.lstrip("."),
        "mib_entry": info,
        "enterprise": ent,
        "trap_entry": trap,
    }), 200


@mib_ops_bp.route("/mibs/traps", methods=["GET"])
@jwt_required()
def search_mib_traps():
    """Search the 81k+ trap/notification OID catalog."""
    query = request.args.get("q", "")
    vendor = request.args.get("vendor", "")
    limit = request.args.get("limit", 50, type=int) or 50
    offset = request.args.get("offset", 0, type=int) or 0
    return jsonify({"success": True, **mib_catalog.search_traps(query=query, vendor=vendor, limit=limit, offset=offset)}), 200


# ---------------------------------------------------------------------------
# Guarded Multi-Vendor SNMP Read & Write Operations
# ---------------------------------------------------------------------------

@mib_ops_bp.route("/devices/<int:device_id>/snmp-read", methods=["POST"])
@jwt_required()
@permission_required("network:read")
def device_snmp_read(device_id: int):
    """Execute live SNMP GET or WALK on a device and decode results with the MIB catalog."""
    dev, err = _get_scoped_device_or_error(device_id)
    if err:
        return err

    data = request.get_json(silent=True) or {}
    mode = (data.get("mode") or "get").strip().lower()
    raw_oid = (data.get("oid") or "").strip().lstrip(".")
    raw_oids = data.get("oids")
    if not raw_oid and not raw_oids:
        return jsonify({"success": False, "error": "oid or oids is required"}), 400

    comm, v3_cfg, ver = _resolve_device_snmp_params(dev, use_rw=False)
    port = int(getattr(dev, "snmp_port", 161) or 161)
    client = SNMPClient(default_community=comm or "public", default_port=port, default_timeout=3.5, default_retries=1)

    rows = []
    if mode == "walk":
        target_oid = raw_oid or str(raw_oids[0]).strip().lstrip(".")
        max_rows = min(max(int(data.get("max_rows", 100) or 100), 1), 500)
        walked = client.walk(dev.ip_address, community=comm, base_oid=target_oid, port=port, max_rows=max_rows, v3_config=v3_cfg)
        for oid_s, val in walked:
            meta = mib_catalog.lookup_oid(oid_s)
            rows.append({
                "oid": oid_s,
                "value": val,
                "symbol": meta["fq_name"] if meta else "",
                "syntax": meta["syntax"] if meta else "",
                "access": meta["access"] if meta else "",
                "instance_suffix": meta["instance_suffix"] if meta else "",
            })
        return jsonify({"success": True, "mode": "walk", "device_id": dev.id, "snmp_version": ver, "count": len(rows), "results": rows}), 200

    oid_list = [str(o).strip().lstrip(".") for o in (raw_oids if isinstance(raw_oids, list) else [raw_oid]) if str(o).strip()]
    if len(oid_list) == 1:
        ok, _, single_val, lat_ms = client.get_single(dev.ip_address, community=comm, oid=oid_list[0], port=port, v3_config=v3_cfg)
        res_map = {oid_list[0]: single_val} if ok else {}
    else:
        res_map = client.get_multiple(dev.ip_address, community=comm, oids=oid_list, port=port, v3_config=v3_cfg)
        ok = bool(res_map)
        lat_ms = 0.0
    for oid_s in oid_list:
        val = res_map.get(oid_s)
        meta = mib_catalog.lookup_oid(oid_s)
        rows.append({
            "oid": oid_s,
            "value": val,
            "symbol": meta["fq_name"] if meta else "",
            "syntax": meta["syntax"] if meta else "",
            "access": meta["access"] if meta else "",
            "writable": meta["writable"] if meta else False,
        })
    return jsonify({
        "success": bool(ok),
        "mode": "get",
        "device_id": dev.id,
        "snmp_version": ver,
        "latency_ms": lat_ms,
        "results": rows,
    }), (200 if ok else 502)


@mib_ops_bp.route("/devices/<int:device_id>/rw-credentials", methods=["PUT"])
@jwt_required()
@admin_required()
def update_device_rw_credentials(device_id: int):
    """Configure device_category, write_privilege_enabled, and encrypted RW SNMP community."""
    dev, err = _get_scoped_device_or_error(device_id)
    if err:
        return err

    data = request.get_json(silent=True) or {}
    user = get_current_authenticated_user()
    changes = []

    if "device_category" in data:
        cat = str(data.get("device_category") or "").strip().lower()
        if cat and cat not in _VALID_DEVICE_CATEGORIES:
            return jsonify({"success": False, "error": f"Invalid device_category; expected one of {sorted(_VALID_DEVICE_CATEGORIES)}"}), 400
        dev.device_category = cat or None
        changes.append(f"category={cat or 'unset'}")

    if "write_privilege_enabled" in data:
        dev.write_privilege_enabled = bool(data.get("write_privilege_enabled"))
        changes.append(f"write_privilege={dev.write_privilege_enabled}")

    if "snmp_rw_community" in data:
        rw_val = str(data.get("snmp_rw_community") or "").strip()
        dev.snmp_rw_community = rw_val or None
        cred = getattr(dev, "credentials", None)
        if cred is not None:
            cred.rw_community = rw_val or None
        changes.append("rw_community=updated" if rw_val else "rw_community=cleared")

    audit = DeviceWriteAuditLog(
        device_id=dev.id,
        device_name=dev.name,
        device_ip=dev.ip_address,
        user_id=getattr(user, "id", None),
        user_name=getattr(user, "name", None) or getattr(user, "email", "Admin"),
        transport="config",
        operation="rw_credentials_updated",
        new_value=", ".join(changes) or "no_change",
        status="success",
    )
    db.session.add(audit)
    db.session.commit()

    return jsonify({
        "success": True,
        "device_id": dev.id,
        "device_category": dev.device_category or dev.device_type,
        "write_privilege_enabled": bool(dev.write_privilege_enabled),
        "has_rw_community": bool(
            (getattr(dev.credentials, "rw_community", None) if getattr(dev, "credentials", None) else None)
            or dev.snmp_rw_community
        ),
    }), 200


@mib_ops_bp.route("/devices/<int:device_id>/snmp-write", methods=["POST"])
@jwt_required()
@permission_required("network:write")
def device_snmp_write(device_id: int):
    """Guarded SNMP SET operation with MIB type/access validation, pre/post GET check, and audit log."""
    dev, err = _get_scoped_device_or_error(device_id)
    if err:
        return err

    user = get_current_authenticated_user()
    user_id = getattr(user, "id", None)
    user_name = getattr(user, "name", None) or getattr(user, "email", "Operator")

    data = request.get_json(silent=True) or {}
    oid = str(data.get("oid") or "").strip().lstrip(".")
    if not oid:
        return jsonify({"success": False, "error": "oid is required"}), 400
    if "value" not in data:
        return jsonify({"success": False, "error": "value is required"}), 400

    new_value = data.get("value")
    value_type = (data.get("value_type") or "").strip() or None
    operation = (data.get("operation") or "snmp_set").strip()[:80]
    dry_run = bool(data.get("dry_run", False))
    force_override = bool(data.get("force_override", False))

    def _record_audit(status_str: str, old_val: Any = None, mib_sym: str = "", err_msg: str = "", vtype: str = ""):
        entry = DeviceWriteAuditLog(
            device_id=dev.id,
            device_name=dev.name,
            device_ip=dev.ip_address,
            user_id=user_id,
            user_name=user_name,
            transport="snmp_set",
            operation=operation,
            target_oid=oid,
            mib_symbol=mib_sym,
            value_type=vtype,
            old_value=None if old_val is None else str(old_val),
            new_value=str(new_value),
            status=status_str,
            error_message=err_msg or None,
        )
        db.session.add(entry)
        db.session.commit()
        return entry

    if not getattr(dev, "write_privilege_enabled", False):
        _record_audit("blocked", err_msg="Write privilege disabled on device")
        return jsonify({
            "success": False,
            "error": "Write privilege is disabled on this device. Enable write_privilege_enabled first.",
        }), 403

    allowed, mib_meta, reason = mib_catalog.validate_write_target(oid, new_value, value_type)
    mib_symbol = mib_meta.get("fq_name", "")
    effective_type = value_type or mib_meta.get("syntax") or ""
    if not allowed and not force_override:
        _record_audit("blocked", mib_sym=mib_symbol, vtype=effective_type, err_msg=reason)
        return jsonify({"success": False, "error": reason, "mib_entry": mib_meta}), 400

    ro_comm, v3_cfg, ver = _resolve_device_snmp_params(dev, use_rw=False)
    rw_comm, rw_v3_cfg, _ = _resolve_device_snmp_params(dev, use_rw=True)
    if ver != "v3" and not rw_comm:
        _record_audit("blocked", mib_sym=mib_symbol, vtype=effective_type, err_msg="SNMP RW community is not configured")
        return jsonify({
            "success": False,
            "error": "SNMP RW community is not configured on this device. Set snmp_rw_community first.",
        }), 400

    port = int(getattr(dev, "snmp_port", 161) or 161)
    client = SNMPClient(default_community=ro_comm or "public", default_port=port, default_timeout=3.5, default_retries=1)

    # Pre-flight GET to capture previous state
    pre_ok, _, old_val, _ = client.get_single(dev.ip_address, community=ro_comm, oid=oid, port=port, v3_config=v3_cfg)
    if not pre_ok:
        old_val = None

    if dry_run:
        audit_row = _record_audit("dry_run", old_val=old_val, mib_sym=mib_symbol, vtype=effective_type)
        return jsonify({
            "success": True,
            "dry_run": True,
            "device_id": dev.id,
            "oid": oid,
            "mib_entry": mib_meta,
            "value_type": effective_type,
            "old_value": old_val,
            "new_value": new_value,
            "audit_id": audit_row.id,
        }), 200

    if isinstance(getattr(dev, "capabilities", None), dict) and dev.capabilities.get("is_sandbox"):
        _record_audit("blocked", old_val=old_val, mib_sym=mib_symbol, vtype=effective_type, err_msg="Sandbox devices require dry_run=true")
        return jsonify({
            "success": False,
            "error": "Practice Sandbox devices are simulated labs. Toggle Dry-Run Mode to practice SNMP SET safely without live packets.",
        }), 403

    try:
        ok, set_res, err_msg = client.set(
            dev.ip_address,
            community=rw_comm,
            varbinds=(oid, new_value),
            port=port,
            v3_config=rw_v3_cfg,
            value_type=effective_type or None,
        )
    except Exception as exc:
        ok, set_res, err_msg = False, {}, str(exc)

    if not ok:
        audit_row = _record_audit("failed", old_val=old_val, mib_sym=mib_symbol, vtype=effective_type, err_msg=err_msg)
        return jsonify({
            "success": False,
            "device_id": dev.id,
            "oid": oid,
            "old_value": old_val,
            "error": err_msg or "SNMP SET failed",
            "audit_id": audit_row.id,
        }), 502

    # Post-flight GET verification
    post_ok, _, post_val, _ = client.get_single(dev.ip_address, community=ro_comm, oid=oid, port=port, v3_config=v3_cfg)
    verified_val = post_val if post_ok else set_res.get(oid)
    audit_row = _record_audit("success", old_val=old_val, mib_sym=mib_symbol, vtype=effective_type)

    return jsonify({
        "success": True,
        "dry_run": False,
        "device_id": dev.id,
        "oid": oid,
        "mib_entry": mib_meta,
        "old_value": old_val,
        "new_value": set_res.get(oid, new_value),
        "verified_value": verified_val,
        "audit_id": audit_row.id,
    }), 200


@mib_ops_bp.route("/write-audit-logs", methods=["GET"])
@jwt_required()
@permission_required("network:read")
def list_write_audit_logs():
    """Retrieve paginated immutable RW operation audit trail."""
    q = DeviceWriteAuditLog.query
    device_id = request.args.get("device_id", type=int)
    if device_id:
        dev, err = _get_scoped_device_or_error(device_id)
        if err:
            return err
        q = q.filter(DeviceWriteAuditLog.device_id == dev.id)
    else:
        allowed_ids = [d.id for d in apply_device_tenant_scope(NetworkDevice.query.filter_by(is_deleted=False), NetworkDevice).all()]
        if allowed_ids:
            q = q.filter(DeviceWriteAuditLog.device_id.in_(allowed_ids))
        else:
            return jsonify({"success": True, "total": 0, "items": []}), 200

    limit = min(max(int(request.args.get("limit", 50) or 50), 1), 200)
    rows = q.order_by(DeviceWriteAuditLog.created_at.desc()).limit(limit).all()
    return jsonify({"success": True, "total": len(rows), "items": [r.to_dict() for r in rows]}), 200


# ---------------------------------------------------------------------------
# One-Time Per-OLT SNMP Walk Submission & Vendor Onboarding APIs
# ---------------------------------------------------------------------------

_OID_LINE_RE = re.compile(r"^\s*\.?(1\.3\.6(?:\.\d+)+)\s*=\s*(.+)$")


def _extract_enterprise_prefix(oid_str: Optional[str]) -> str:
    clean = str(oid_str or "").strip().lstrip(".")
    parts = clean.split(".")
    if len(parts) >= 7 and clean.startswith("1.3.6.1.4.1."):
        return ".".join(parts[:7])
    return ""


def _infer_olt_enterprise_oid(device: NetworkDevice, sys_object_id: str = "") -> str:
    ent = _extract_enterprise_prefix(sys_object_id)
    if ent:
        return ent
    caps = device.capabilities if isinstance(device.capabilities, dict) else {}
    ent = _extract_enterprise_prefix(caps.get("sys_object_id"))
    if ent:
        return ent
    prof = detect_vendor_profile(
        vendor=getattr(device, "vendor", None),
        device_type=getattr(device, "device_type", None),
        sys_object_id=sys_object_id or caps.get("sys_object_id"),
    )
    prefixes = prof.get("sys_object_id_prefixes") or []
    return _extract_enterprise_prefix(prefixes[0]) if prefixes else ""


def _sanitize_walk_payload(lines: List[str], secret_tokens: Tuple[str, ...] = ()) -> Tuple[str, int, str, str, str]:
    """Filter valid OID lines, redact SNMP community secrets, and extract system metadata."""
    cleaned: List[str] = []
    sys_descr = ""
    sys_object_id = ""
    enterprise_oid = ""
    total_bytes = 0
    max_bytes = 5 * 1024 * 1024

    tokens = [t for t in secret_tokens if t and len(t) >= 3 and t.lower() not in ("public", "private")]
    for raw_ln in lines:
        m = _OID_LINE_RE.match(raw_ln)
        if not m:
            continue
        oid_s = m.group(1)
        val_s = m.group(2).strip()
        for tok in tokens:
            if tok in val_s:
                val_s = val_s.replace(tok, "***REDACTED***")
        formatted = f".{oid_s} = {val_s}"
        line_bytes = len(formatted.encode("utf-8", errors="ignore")) + 1
        if total_bytes + line_bytes > max_bytes or len(cleaned) >= 50000:
            break
        cleaned.append(formatted)
        total_bytes += line_bytes

        if oid_s == "1.3.6.1.2.1.1.1.0" and not sys_descr:
            sys_descr = re.sub(r'^STRING:\s*', '', val_s).strip().strip('"')[:500]
        elif oid_s == "1.3.6.1.2.1.1.2.0" and not sys_object_id:
            cand = re.sub(r'^OID:\s*', '', val_s).strip().lstrip(".")
            sys_object_id = cand[:160]
        if not enterprise_oid and oid_s.startswith("1.3.6.1.4.1."):
            enterprise_oid = _extract_enterprise_prefix(oid_s)

    if not enterprise_oid and sys_object_id:
        enterprise_oid = _extract_enterprise_prefix(sys_object_id)

    payload = "\n".join(cleaned)
    return payload, len(cleaned), sys_descr, sys_object_id, enterprise_oid


@mib_ops_bp.route("/olts/<int:olt_id>/snmp-walk-submission", methods=["GET"])
@jwt_required()
@permission_required("network:read")
def get_olt_snmp_walk_submission(olt_id: int):
    """Check one-time SNMP walk submission status for an OLT (or download stored walk)."""
    dev, err = _get_scoped_device_or_error(olt_id)
    if err:
        return err

    sub = OltSnmpWalkSubmission.query.filter_by(olt_id=dev.id, is_deleted=False).first()
    if request.args.get("download") in ("1", "true", "yes"):
        if not sub:
            return jsonify({"success": False, "error": "No SNMP walk submitted for this OLT"}), 404
        fname = f"olt_{dev.id}_{(sub.vendor or 'unknown').lower().replace(' ', '_')}_walk.txt"
        return Response(
            sub.walk_payload or "",
            mimetype="text/plain; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )

    return jsonify({
        "success": True,
        "olt_id": dev.id,
        "already_submitted": sub is not None,
        "submission": sub.to_dict(include_payload=False) if sub else None,
    }), 200


@mib_ops_bp.route("/olts/<int:olt_id>/snmp-walk-submit", methods=["POST"])
@jwt_required()
@permission_required("network:write")
def submit_olt_snmp_walk(olt_id: int):
    """Capture or upload SNMP walk data for an OLT (strictly one-time per OLT)."""
    dev, err = _get_scoped_device_or_error(olt_id)
    if err:
        return err

    existing = OltSnmpWalkSubmission.query.filter_by(olt_id=dev.id, is_deleted=False).first()
    if existing:
        return jsonify({
            "success": False,
            "already_submitted": True,
            "error": "SNMP walk data has already been submitted for this OLT (one-time per OLT).",
            "submission": existing.to_dict(include_payload=False),
        }), 409

    is_multipart = bool(request.files)
    data = request.form.to_dict() if is_multipart else (request.get_json(silent=True) or {})
    mode = (data.get("mode") or ("upload" if (is_multipart or data.get("walk_text")) else "live")).strip().lower()
    isp_name = str(data.get("isp_name") or dev.site or "").strip()[:160]

    ro_comm, v3_cfg, _ = _resolve_device_snmp_params(dev, use_rw=False)
    rw_comm, _, _ = _resolve_device_snmp_params(dev, use_rw=True)
    secret_tokens = tuple(t for t in (ro_comm or "", rw_comm or "") if t)

    raw_lines: List[str] = []
    if mode == "upload":
        if "file" in request.files and request.files["file"]:
            walk_text = request.files["file"].read().decode("utf-8", errors="ignore")
        else:
            walk_text = str(data.get("walk_text") or "")
        if not walk_text.strip():
            return jsonify({"success": False, "error": "walk_text or file is required for upload mode"}), 400
        raw_lines = walk_text.splitlines()
        walk_source = "uploaded_file"
    else:
        port = int(getattr(dev, "snmp_port", 161) or 161)
        client = SNMPClient(default_community=ro_comm or "public", default_port=port, default_timeout=3.5, default_retries=1)
        sys_rows = client.walk(dev.ip_address, community=ro_comm, base_oid="1.3.6.1.2.1.1", port=port, max_rows=30, v3_config=v3_cfg)
        live_sys_oid = ""
        for oid_s, val in sys_rows:
            raw_lines.append(f".{str(oid_s).lstrip('.')} = {val}")
            if str(oid_s).lstrip(".") == "1.3.6.1.2.1.1.2.0" and val:
                live_sys_oid = str(val).strip().lstrip(".")

        ent_oid = _infer_olt_enterprise_oid(dev, sys_object_id=live_sys_oid) or "1.3.6.1.4.1"
        ent_rows = client.walk(dev.ip_address, community=ro_comm, base_oid=ent_oid, port=port, max_rows=5000, v3_config=v3_cfg)
        for oid_s, val in ent_rows:
            raw_lines.append(f".{str(oid_s).lstrip('.')} = {val}")

        if not raw_lines:
            return jsonify({
                "success": False,
                "error": "Unable to capture SNMP walk from OLT (SNMP unreachable or empty). Verify UDP/161 & community, or upload an snmpwalk .txt file instead.",
            }), 502
        walk_source = "live_olt"

    payload, oid_count, sys_descr, sys_object_id, enterprise_oid = _sanitize_walk_payload(raw_lines, secret_tokens=secret_tokens)
    if oid_count == 0:
        return jsonify({
            "success": False,
            "error": "No valid SNMP OID lines found (expected lines like '.1.3.6.1... = value').",
        }), 400

    caps = dict(dev.capabilities) if isinstance(dev.capabilities, dict) else {}
    if not sys_object_id:
        sys_object_id = str(caps.get("sys_object_id") or "")
    if not enterprise_oid:
        enterprise_oid = _infer_olt_enterprise_oid(dev, sys_object_id=sys_object_id)

    user = get_current_authenticated_user()
    sub = OltSnmpWalkSubmission(
        olt_id=dev.id,
        tenant_id=getattr(dev, "tenant_id", None),
        submitted_by_user_id=getattr(user, "id", None),
        submitted_by_name=getattr(user, "name", None) or getattr(user, "email", "Operator"),
        isp_name=isp_name,
        olt_name=dev.name,
        vendor=(dev.vendor or "Unknown").strip() or "Unknown",
        model=(dev.model or "").strip(),
        sys_object_id=sys_object_id,
        sys_descr=sys_descr or (dev.description or "")[:500],
        enterprise_oid=enterprise_oid,
        oid_count=oid_count,
        walk_source=walk_source,
        walk_payload=payload,
        walk_sha256=hashlib.sha256(payload.encode("utf-8")).hexdigest(),
        status="submitted",
    )
    caps["walk_submitted"] = True
    dev.capabilities = caps

    try:
        db.session.add(sub)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        existing = OltSnmpWalkSubmission.query.filter_by(olt_id=dev.id, is_deleted=False).first()
        return jsonify({
            "success": False,
            "already_submitted": True,
            "error": "SNMP walk data has already been submitted for this OLT (one-time per OLT).",
            "submission": existing.to_dict(include_payload=False) if existing else None,
        }), 409

    return jsonify({
        "success": True,
        "already_submitted": True,
        "message": f"Captured {oid_count} OIDs for {dev.name} (one-time submission locked).",
        "submission": sub.to_dict(include_payload=False),
    }), 201


@mib_ops_bp.route("/snmp-walk-submissions", methods=["GET"])
@jwt_required()
@permission_required("network:read")
def list_snmp_walk_submissions():
    """List submitted one-time OLT SNMP walks (tenant-scoped for operators, global for admins)."""
    user = get_current_authenticated_user()
    q = OltSnmpWalkSubmission.query.filter_by(is_deleted=False)
    role_low = (getattr(user, "role", "") or "").strip().lower()
    tenant_id = getattr(user, "tenant_id", None)
    if tenant_id and role_low not in ("admin", "system admin", "administrator"):
        q = q.filter(OltSnmpWalkSubmission.tenant_id == tenant_id)

    vendor = (request.args.get("vendor") or "").strip()
    if vendor:
        q = q.filter(OltSnmpWalkSubmission.vendor.ilike(f"%{vendor}%"))

    limit = min(max(int(request.args.get("limit", 50) or 50), 1), 200)
    rows = q.order_by(OltSnmpWalkSubmission.created_at.desc()).limit(limit).all()
    return jsonify({"success": True, "total": len(rows), "items": [r.to_dict(include_payload=False) for r in rows]}), 200


@mib_ops_bp.route("/snmp-walk-submissions/<int:sub_id>/download", methods=["GET"])
@jwt_required()
@permission_required("network:read")
def download_snmp_walk_submission(sub_id: int):
    """Download a stored one-time OLT SNMP walk capture."""
    sub = OltSnmpWalkSubmission.query.filter_by(id=sub_id, is_deleted=False).first()
    if not sub:
        return jsonify({"success": False, "error": "Submission not found"}), 404

    user = get_current_authenticated_user()
    role_low = (getattr(user, "role", "") or "").strip().lower()
    tenant_id = getattr(user, "tenant_id", None)
    if tenant_id and role_low not in ("admin", "system admin", "administrator") and sub.tenant_id != tenant_id:
        return jsonify({"success": False, "error": "Forbidden: outside tenant scope"}), 403

    fname = f"olt_walk_{sub.id}_{(sub.vendor or 'unknown').lower().replace(' ', '_')}.txt"
    return Response(
        sub.walk_payload or "",
        mimetype="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


def capture_olt_walk_once(olt_id: int) -> Optional[dict]:
    """Capture a one-time sanitized read-only SNMP walk for a newly registered OLT if reachable."""
    dev = NetworkDevice.query.filter_by(id=olt_id, is_deleted=False).first()
    if not dev or (getattr(dev, "device_type", "") or "").strip().lower() not in ("olt", "gpon_olt", "epon_olt"):
        return None
    existing = OltSnmpWalkSubmission.query.filter_by(olt_id=dev.id, is_deleted=False).first()
    if existing:
        return None

    ro_comm, v3_cfg, _ = _resolve_device_snmp_params(dev, use_rw=False)
    rw_comm, _, _ = _resolve_device_snmp_params(dev, use_rw=True)
    secret_tokens = tuple(t for t in (ro_comm or "", rw_comm or "") if t)

    port = int(getattr(dev, "snmp_port", 161) or 161)
    client = SNMPClient(default_community=ro_comm or "public", default_port=port, default_timeout=2.5, default_retries=1)
    sys_rows = client.walk(dev.ip_address, community=ro_comm, base_oid="1.3.6.1.2.1.1", port=port, max_rows=30, v3_config=v3_cfg)
    raw_lines: List[str] = []
    live_sys_oid = ""
    for oid_s, val in (sys_rows or []):
        raw_lines.append(f".{str(oid_s).lstrip('.')} = {val}")
        if str(oid_s).lstrip(".") == "1.3.6.1.2.1.1.2.0" and val:
            live_sys_oid = str(val).strip().lstrip(".")

    ent_oid = _infer_olt_enterprise_oid(dev, sys_object_id=live_sys_oid) or "1.3.6.1.4.1"
    ent_rows = client.walk(dev.ip_address, community=ro_comm, base_oid=ent_oid, port=port, max_rows=5000, v3_config=v3_cfg)
    for oid_s, val in (ent_rows or []):
        raw_lines.append(f".{str(oid_s).lstrip('.')} = {val}")

    if not raw_lines:
        return None

    payload, oid_count, sys_descr, sys_object_id, enterprise_oid = _sanitize_walk_payload(raw_lines, secret_tokens=secret_tokens)
    if oid_count == 0:
        return None

    caps = dict(dev.capabilities) if isinstance(dev.capabilities, dict) else {}
    if not sys_object_id:
        sys_object_id = str(caps.get("sys_object_id") or "")
    if not enterprise_oid:
        enterprise_oid = _infer_olt_enterprise_oid(dev, sys_object_id=sys_object_id)

    isp_name = (dev.site or "").strip()[:160]
    try:
        from app.models import IspTenant
        if getattr(dev, "tenant_id", None):
            t_row = IspTenant.query.filter_by(tenant_id=dev.tenant_id, is_deleted=False).first()
            if t_row and t_row.company_name:
                isp_name = t_row.company_name[:160]
    except Exception:
        pass

    sub = OltSnmpWalkSubmission(
        olt_id=dev.id,
        tenant_id=getattr(dev, "tenant_id", None),
        submitted_by_user_id=None,
        submitted_by_name="Auto-Capture on Registration",
        isp_name=isp_name,
        olt_name=dev.name,
        vendor=(dev.vendor or "Unknown").strip() or "Unknown",
        model=(dev.model or "").strip(),
        sys_object_id=sys_object_id,
        sys_descr=sys_descr or (dev.description or "")[:500],
        enterprise_oid=enterprise_oid,
        oid_count=oid_count,
        walk_source="auto_registration",
        walk_payload=payload,
        walk_sha256=hashlib.sha256(payload.encode("utf-8")).hexdigest(),
        status="submitted",
    )
    caps["walk_submitted"] = True
    dev.capabilities = caps

    try:
        db.session.add(sub)
        db.session.commit()
        return sub.to_dict(include_payload=False)
    except IntegrityError:
        db.session.rollback()
        return None
    except Exception as exc:
        db.session.rollback()
        logger.warning(f"Auto OLT walk capture failed for OLT #{olt_id}: {exc}")
        return None


def trigger_one_time_olt_walk_async(app_obj, olt_id: int) -> None:
    """Capture one-time OLT SNMP walk synchronously in test mode or daemon thread in runtime."""
    if not app_obj or not olt_id:
        return
    try:
        if app_obj.config.get("TESTING"):
            with app_obj.app_context():
                capture_olt_walk_once(olt_id)
            return
    except Exception:
        return

    import threading

    def _worker():
        try:
            with app_obj.app_context():
                capture_olt_walk_once(olt_id)
        except Exception as exc:
            logger.debug(f"Background OLT auto-walk worker finished with notice for #{olt_id}: {exc}")

    threading.Thread(target=_worker, name=f"OltAutoWalk-{olt_id}", daemon=True).start()
