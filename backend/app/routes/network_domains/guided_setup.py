"""Guided Device Setup Wizard, Smart Preflight Diagnostics & Reusable Credential Profile APIs."""

import logging
import socket
from datetime import datetime, timedelta
from typing import Any, Dict, Optional, Tuple

from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import jwt_required
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError

from app import db
from app.models import IspTenant, NotificationRule, OnboardingFrictionEvent
from app.models_network import (
    NetworkDevice,
    OLTAuditLog,
    OLTCredential,
    OLTNotificationRule,
    OltSnmpWalkSubmission,
)
from app.modules.auto_discovery.models import DiscoveryCredential
from app.monitoring.v2.classifier import CATEGORY_PORTAL_MAP, probe_and_classify_host
from app.monitoring.v2.collector import Collector
from app.monitoring.v2.snmp_client import SNMPClient, SNMPv3Config
from app.monitoring.v2.vendors import get_device_support_status
from app.routes.auth_utils import (
    apply_device_tenant_scope,
    can_access_device,
    get_current_authenticated_user,
    is_global_tenant_user,
    permission_required,
)
from app.routes.network_domains.mib_ops import trigger_one_time_olt_walk_async
from app.utils_network import parse_host_and_port

logger = logging.getLogger(__name__)
guided_setup_bp = Blueprint("network_guided_setup", __name__)

_CATEGORY_DEFAULTS: Dict[str, Dict[str, Any]] = {
    "olt": {
        "device_type": "gpon_olt",
        "device_category": "olt",
        "role": "Optical Line Terminal",
        "default_mgmt_port": 80,
        "portal_url": "/portals/network/olt-details.html",
    },
    "gpon_olt": {
        "device_type": "gpon_olt",
        "device_category": "olt",
        "role": "GPON OLT Chassis",
        "default_mgmt_port": 80,
        "portal_url": "/portals/network/olt-details.html",
    },
    "epon_olt": {
        "device_type": "epon_olt",
        "device_category": "olt",
        "role": "EPON OLT Chassis",
        "default_mgmt_port": 80,
        "portal_url": "/portals/network/olt-details.html",
    },
    "switch": {
        "device_type": "switch",
        "device_category": "switch",
        "role": "Managed Switch",
        "default_mgmt_port": 22,
        "portal_url": "/portals/network/switches.html",
    },
    "router": {
        "device_type": "router",
        "device_category": "router",
        "role": "Core / Edge Router",
        "default_mgmt_port": 22,
        "portal_url": "/portals/network/routers.html",
    },
    "mikrotik_ccr": {
        "device_type": "mikrotik_ccr",
        "device_category": "router",
        "role": "Core BGP Router",
        "default_mgmt_port": 8291,
        "portal_url": "/portals/network/mikrotik-ccr.html",
    },
    "firewall": {
        "device_type": "firewall",
        "device_category": "firewall",
        "role": "Perimeter Firewall",
        "default_mgmt_port": 443,
        "portal_url": "/portals/network/firewalls.html",
    },
    "wireless": {
        "device_type": "wireless",
        "device_category": "wireless",
        "role": "Access Point / PtP Radio",
        "default_mgmt_port": 443,
        "portal_url": "/portals/network/wireless.html",
    },
    "power_ups": {
        "device_type": "power_ups",
        "device_category": "power",
        "role": "UPS / Rack PDU",
        "default_mgmt_port": 443,
        "portal_url": "/portals/network/power-ups.html",
    },
    "server": {
        "device_type": "server",
        "device_category": "server",
        "role": "Infrastructure Server",
        "default_mgmt_port": 22,
        "portal_url": "/portals/network/servers.html",
    },
}


def _caller_tenant(user) -> Optional[str]:
    if not user or is_global_tenant_user(user):
        return None
    return getattr(user, "tenant_id", None)


def _load_scoped_credential_profile(profile_id: Any, user) -> Optional[DiscoveryCredential]:
    if not profile_id:
        return None
    try:
        pid = int(profile_id)
    except (TypeError, ValueError):
        return None
    row = DiscoveryCredential.query.filter_by(id=pid, is_deleted=False).first()
    if not row:
        return None
    caller_tid = _caller_tenant(user)
    if caller_tid is not None and row.tenant_id not in (caller_tid, None):
        return None
    return row


def _resolve_wizard_credentials(data: Dict[str, Any], user) -> Tuple[Dict[str, Any], Optional[DiscoveryCredential], Optional[str]]:
    """Resolve effective SNMP + SSH parameters from either a saved profile ID or inline form inputs."""
    prof = _load_scoped_credential_profile(data.get("credential_profile_id"), user)
    if data.get("credential_profile_id") and prof is None:
        return {}, None, "Selected credential profile was not found or outside company scope."

    mode = str(data.get("monitoring_mode") or (prof.default_monitoring_mode if prof else "snmp_ro") or "snmp_ro").strip().lower()
    if mode not in ("icmp_only", "snmp_ro", "snmp_rw", "snmp_cli"):
        mode = "snmp_ro"

    snmp_version = str(data.get("snmp_version") or (prof.snmp_version if prof else "v2c") or "v2c").strip().lower()
    if snmp_version not in ("v1", "v2c", "v3"):
        snmp_version = "v2c"

    snmp_port = int(data.get("snmp_port") or (prof.snmp_port if prof else 161) or 161)
    ro_comm = str(data.get("snmp_community") or (prof.community if prof else "") or ("public" if mode != "icmp_only" else "")).strip()
    rw_comm = str(data.get("snmp_rw_community") or (prof.rw_community if prof else "") or "").strip()

    v3_username = str(data.get("v3_username") or (prof.v3_username if prof else "") or "").strip()
    v3_auth_proto = str(data.get("v3_auth_proto") or (prof.v3_auth_proto if prof else "SHA256") or "SHA256").strip()
    v3_auth_password = str(data.get("v3_auth_password") or (prof.v3_auth_password if prof else "") or "").strip()
    v3_priv_proto = str(data.get("v3_priv_proto") or (prof.v3_priv_proto if prof else "AES128") or "AES128").strip()
    v3_priv_password = str(data.get("v3_priv_password") or (prof.v3_priv_password if prof else "") or "").strip()
    v3_sec_level = str(data.get("v3_sec_level") or (prof.v3_sec_level if prof else "authPriv") or "authPriv").strip()

    ssh_port = int(data.get("ssh_port") or (prof.ssh_port if prof else 22) or 22)
    ssh_username = str(data.get("ssh_username") or (prof.ssh_username if prof else "") or "").strip()
    ssh_password = str(data.get("ssh_password") or (prof.ssh_password if prof else "") or "").strip()

    resolved = {
        "monitoring_mode": mode,
        "snmp_version": snmp_version,
        "snmp_port": max(1, min(65535, snmp_port)),
        "snmp_community": ro_comm,
        "snmp_rw_community": rw_comm,
        "v3_username": v3_username,
        "v3_auth_proto": v3_auth_proto,
        "v3_auth_password": v3_auth_password,
        "v3_priv_proto": v3_priv_proto,
        "v3_priv_password": v3_priv_password,
        "v3_sec_level": v3_sec_level,
        "ssh_port": max(1, min(65535, ssh_port)),
        "ssh_username": ssh_username,
        "ssh_password": ssh_password,
        "write_privilege_enabled": (
            (mode == "snmp_rw" and bool(rw_comm or snmp_version == "v3"))
            or (mode == "snmp_cli" and bool(rw_comm or snmp_version == "v3" or ssh_password))
        ),
    }
    return resolved, prof, None


def _build_v3_cfg(creds: Dict[str, Any]) -> Optional[SNMPv3Config]:
    if creds.get("snmp_version") != "v3" or not creds.get("v3_username"):
        return None
    return SNMPv3Config(
        username=creds["v3_username"],
        auth_protocol=creds.get("v3_auth_proto") or "SHA256",
        auth_password=creds.get("v3_auth_password") or "",
        priv_protocol=creds.get("v3_priv_proto") or "AES128",
        priv_password=creds.get("v3_priv_password") or "",
        security_level=creds.get("v3_sec_level") or "authPriv",
    )


def _check_tcp_port(ip_address: str, port: int, timeout_s: float = 1.2) -> bool:
    try:
        with socket.create_connection((ip_address, int(port)), timeout=timeout_s):
            return True
    except OSError:
        return False


def _safe_icmp_ping(ip_address: str) -> Tuple[bool, Optional[float]]:
    """Unpack SNMPClient.ping() safely whether it returns 3-tuple (ok, ms, msg) or legacy 2-tuple."""
    try:
        res = SNMPClient.ping(ip_address)
    except Exception as exc:
        logger.debug(f"ICMP ping failed for {ip_address}: {exc}")
        return False, None
    if isinstance(res, (tuple, list)):
        ok = bool(res[0]) if len(res) > 0 else False
        lat = res[1] if len(res) > 1 else None
        return ok, lat
    return bool(res), None


def _build_diagnosis(
    mode: str,
    icmp_ok: bool,
    snmp_ok: bool,
    rw_checked: bool,
    rw_ok: bool,
    ssh_checked: bool,
    ssh_ok: bool,
    snmp_version: str,
    snmp_port: int,
    ssh_port: int,
) -> Dict[str, Any]:
    if mode == "icmp_only":
        if icmp_ok:
            return {
                "code": "READY_ICMP_ONLY",
                "severity": "success",
                "title": "Reachable via ICMP Ping",
                "explanation": "Device responds to ICMP Echo. OrbiNMS can track uptime and latency without SNMP credentials.",
                "steps": ["Click Next to review and save."],
            }
        return {
            "code": "ICMP_UNREACHABLE",
            "severity": "error",
            "title": "Ping did not receive a reply",
            "explanation": "OrbiNMS cannot reach this IP over ICMP.",
            "steps": [
                "Verify the management IP address is reachable from this OrbiNMS server.",
                "Check gateway routing or firewall rules allowing ICMP Echo Requests.",
            ],
        }

    if not icmp_ok and not snmp_ok:
        return {
            "code": "ICMP_AND_SNMP_UNREACHABLE",
            "severity": "error",
            "title": "Host unreachable (both Ping and SNMP timed out)",
            "explanation": f"Neither ICMP nor SNMP UDP/{snmp_port} responded from this IP.",
            "steps": [
                "Confirm the IP address and verify the device is powered on.",
                "If behind a router NAT, forward UDP/161 (or your custom UDP port) to the device.",
                "Confirm this OrbiNMS server IP is allowed in your firewall/router ACL.",
            ],
        }

    if icmp_ok and not snmp_ok:
        if snmp_version == "v3":
            return {
                "code": "SNMP_V3_AUTH_FAIL",
                "severity": "error",
                "title": "Ping OK, but SNMPv3 query failed",
                "explanation": f"Host is online, but SNMPv3 on UDP/{snmp_port} timed out or rejected credentials.",
                "steps": [
                    "Confirm SNMPv3 username, security level (authPriv / authNoPriv), and SHA/AES protocols match the device.",
                    f"Permit UDP/{snmp_port} from this OrbiNMS server IP in the device ACL.",
                ],
            }
        return {
            "code": "SNMP_TIMEOUT_OR_ACL",
            "severity": "error",
            "title": f"Ping OK, but SNMP UDP/{snmp_port} did not respond",
            "explanation": "The device is reachable on the network, so SNMP is either disabled, the Read-Only community mismatches, or an ACL is blocking UDP/161.",
            "steps": [
                "Verify SNMP Agent (v2c) is enabled and Read-Only community matches exact case.",
                f"Allow UDP/{snmp_port} from this OrbiNMS server IP under Network Security / Trusted Hosts / Input Firewall.",
                "Copy and run the CLI commands shown on the right guide panel if unsure.",
            ],
        }

    if rw_checked and not rw_ok:
        return {
            "code": "RW_COMMUNITY_FAILED",
            "severity": "warning",
            "title": "Read-Only SNMP OK, but Read-Write community failed",
            "explanation": "Monitoring metrics will work, but RW community failed verification for port/ONU control.",
            "steps": [
                "Verify the RW community string on the device has Read-Write permission.",
                "Or switch monitoring mode to SNMP Read-Only if remote changes are not needed.",
            ],
        }

    if ssh_checked and not ssh_ok:
        return {
            "code": "SSH_PORT_UNREACHABLE",
            "severity": "warning",
            "title": f"SNMP OK, but SSH TCP/{ssh_port} is unreachable",
            "explanation": "SNMP telemetry is working, but the CLI/SSH port did not accept a TCP connection.",
            "steps": [
                f"Verify SSH service is enabled on TCP/{ssh_port} and permits this server IP.",
                "Or use SNMP Read-Only / SNMP Read+Write mode instead.",
            ],
        }

    if not icmp_ok and snmp_ok:
        return {
            "code": "ICMP_BLOCKED_SNMP_OK",
            "severity": "success",
            "title": "SNMP Verified (ICMP Ping blocked by host firewall)",
            "explanation": "SNMP telemetry works cleanly even though the device drops ICMP Ping. OrbiNMS can monitor it cleanly via SNMP.",
            "steps": ["Safe to save. OrbiNMS uses SNMP reachability fallback automatically."],
        }

    return {
        "code": "READY",
        "severity": "success",
        "title": "All Checks Passed — Ready to Monitor",
        "explanation": "Ping and SNMP responded cleanly and vendor telemetry was detected.",
        "steps": ["Review detected details and click Save & Start Monitoring."],
    }


@guided_setup_bp.route("/credential-profiles", methods=["GET"])
@jwt_required()
@permission_required("network:read")
def list_credential_profiles():
    """List tenant-scoped reusable SNMP/SSH credential profiles (secrets never returned)."""
    user = get_current_authenticated_user()
    caller_tid = _caller_tenant(user)
    q = DiscoveryCredential.query.filter_by(is_deleted=False)
    if caller_tid is not None:
        q = q.filter(or_(DiscoveryCredential.tenant_id == caller_tid, DiscoveryCredential.tenant_id.is_(None)))
    rows = q.order_by(DiscoveryCredential.is_default.desc(), DiscoveryCredential.name.asc()).all()
    return jsonify({"success": True, "total": len(rows), "profiles": [r.to_dict() for r in rows]}), 200


@guided_setup_bp.route("/credential-profiles", methods=["POST"])
@jwt_required()
@permission_required("network:write")
def create_credential_profile():
    """Create a reusable encrypted SNMP (RO/RW/v3) + CLI/SSH credential profile."""
    data = request.get_json(silent=True) or {}
    name = str(data.get("name") or "").strip()[:120]
    if not name:
        return jsonify({"success": False, "error": "Profile name is required"}), 400

    snmp_version = str(data.get("snmp_version") or "v2c").strip().lower()
    if snmp_version not in ("v1", "v2c", "v3"):
        return jsonify({"success": False, "error": "snmp_version must be v1, v2c, or v3"}), 400

    mode = str(data.get("default_monitoring_mode") or "snmp_ro").strip().lower()
    if mode not in ("icmp_only", "snmp_ro", "snmp_rw", "snmp_cli"):
        mode = "snmp_ro"

    ro_comm = str(data.get("snmp_community") or data.get("community") or "").strip()
    rw_comm = str(data.get("snmp_rw_community") or data.get("rw_community") or "").strip()
    v3_user = str(data.get("v3_username") or "").strip()
    if snmp_version in ("v1", "v2c") and not ro_comm and mode != "icmp_only":
        return jsonify({"success": False, "error": "Read-Only SNMP community is required for SNMPv1/v2c"}), 400
    if snmp_version == "v3" and not v3_user:
        return jsonify({"success": False, "error": "SNMPv3 username is required"}), 400

    user = get_current_authenticated_user()
    caller_tid = _caller_tenant(user)
    is_default = bool(data.get("is_default", False))
    if is_default:
        DiscoveryCredential.query.filter_by(tenant_id=caller_tid, is_deleted=False).update({"is_default": False})

    row = DiscoveryCredential(
        name=name,
        description=str(data.get("description") or "").strip()[:255] or None,
        snmp_version=snmp_version,
        snmp_port=max(1, min(65535, int(data.get("snmp_port") or 161))),
        is_default=is_default,
        tenant_id=caller_tid,
        created_by=getattr(user, "id", None) if user else None,
        ssh_port=max(1, min(65535, int(data.get("ssh_port") or 22))),
        ssh_username=str(data.get("ssh_username") or "").strip()[:120] or None,
        default_monitoring_mode=mode,
    )
    if snmp_version == "v3":
        row.v3_username = v3_user
        row.v3_sec_level = str(data.get("v3_sec_level") or "authPriv").strip()
        row.v3_auth_proto = str(data.get("v3_auth_proto") or "SHA256").strip()
        if data.get("v3_auth_password"):
            row.v3_auth_password = str(data["v3_auth_password"])
        row.v3_priv_proto = str(data.get("v3_priv_proto") or "AES128").strip()
        if data.get("v3_priv_password"):
            row.v3_priv_password = str(data["v3_priv_password"])
    else:
        row.community = ro_comm or None

    if rw_comm:
        row.rw_community = rw_comm
    if data.get("ssh_password"):
        row.ssh_password = str(data["ssh_password"])

    db.session.add(row)
    db.session.commit()
    return jsonify({"success": True, "profile": row.to_dict()}), 201


@guided_setup_bp.route("/credential-profiles/<int:cred_id>", methods=["DELETE"])
@jwt_required()
@permission_required("network:write")
def delete_credential_profile(cred_id: int):
    row = DiscoveryCredential.query.filter_by(id=cred_id, is_deleted=False).first()
    if not row:
        return jsonify({"success": False, "error": "Credential profile not found"}), 404
    caller_tid = _caller_tenant(get_current_authenticated_user())
    if caller_tid is not None and row.tenant_id != caller_tid:
        return jsonify({"success": False, "error": "Forbidden: outside company scope"}), 403
    row.soft_delete()
    db.session.commit()
    return jsonify({"success": True}), 200


@guided_setup_bp.route("/preflight-probe", methods=["POST"])
@jwt_required()
@permission_required("network:read")
def preflight_device_probe():
    """Live ICMP + SNMP + RW + CLI preflight check with auto-classification and plain-English diagnostics."""
    data = request.get_json(silent=True) or {}
    raw_ip = str(data.get("ip_address") or "").strip()
    clean_ip, parsed_port = parse_host_and_port(raw_ip)
    if not clean_ip:
        return jsonify({"success": False, "error": "Valid IP address or hostname is required"}), 400

    user = get_current_authenticated_user()
    creds, _, cred_err = _resolve_wizard_credentials(data, user)
    if cred_err:
        return jsonify({"success": False, "error": cred_err}), 404

    if data.get("device_id") and not data.get("credential_profile_id"):
        try:
            dev_id = int(data["device_id"])
            existing_dev = NetworkDevice.query.filter_by(id=dev_id, is_deleted=False).first()
            if existing_dev and can_access_device(existing_dev):
                cred_row = getattr(existing_dev, "credentials", None)
                if not str(data.get("snmp_community") or "").strip():
                    creds["snmp_community"] = (
                        (getattr(cred_row, "community", None) if cred_row else None)
                        or getattr(existing_dev, "snmp_community", None)
                        or "public"
                    )
                if not str(data.get("snmp_rw_community") or "").strip():
                    creds["snmp_rw_community"] = (
                        (getattr(cred_row, "rw_community", None) if cred_row else None)
                        or getattr(existing_dev, "snmp_rw_community", None)
                        or ""
                    )
                if creds["snmp_version"] == "v3" and cred_row:
                    if not creds["v3_username"]:
                        creds["v3_username"] = cred_row.v3_username or ""
                    if not creds["v3_auth_password"]:
                        creds["v3_auth_password"] = cred_row.v3_auth_password or ""
                    if not creds["v3_priv_password"]:
                        creds["v3_priv_password"] = cred_row.v3_priv_password or ""
                if not str(data.get("ssh_password") or "").strip():
                    creds["ssh_password"] = getattr(existing_dev, "ssh_password", None) or ""
        except (TypeError, ValueError):
            pass

    mode = creds["monitoring_mode"]
    snmp_port = creds["snmp_port"]
    snmp_ver = creds["snmp_version"]
    ssh_port = creds["ssh_port"]

    icmp_ok, icmp_lat = _safe_icmp_ping(clean_ip)
    snmp_cls: Dict[str, Any] = {
        "snmp_reachable": False,
        "vendor": "",
        "category": "",
        "device_type": "",
        "sys_name": "",
        "sys_descr": "",
        "sys_object_id": "",
        "confidence": 0.0,
    }

    if mode != "icmp_only":
        v3_cfg = _build_v3_cfg(creds)
        try:
            snmp_cls = probe_and_classify_host(
                clean_ip,
                community=creds["snmp_community"] or "public",
                port=snmp_port,
                v3_config=v3_cfg,
            )
        except Exception as exc:
            logger.debug(f"Preflight SNMP probe exception for {clean_ip}: {exc}")

    snmp_ok = bool(snmp_cls.get("snmp_reachable"))

    # Infer GPON vs EPON when OLT detected
    detected_type = snmp_cls.get("device_type") or ""
    descr_l = (snmp_cls.get("sys_descr") or "").lower()
    if snmp_cls.get("category") == "olt":
        if "epon" in descr_l and "gpon" not in descr_l:
            detected_type = "epon_olt"
        elif "gpon" in descr_l or "v1600g" in descr_l:
            detected_type = "gpon_olt"
        else:
            detected_type = "gpon_olt"
        snmp_cls["device_type"] = detected_type

    rw_checked = False
    rw_ok = False
    if mode in ("snmp_rw", "snmp_cli") and snmp_ok and creds["snmp_rw_community"] and snmp_ver != "v3":
        rw_checked = True
        try:
            rw_client = SNMPClient(default_community=creds["snmp_rw_community"], default_port=snmp_port, default_timeout=2.0, default_retries=1)
            ok_rw, _, _, _ = rw_client.get_single(clean_ip, community=creds["snmp_rw_community"], oid="1.3.6.1.2.1.1.5.0", port=snmp_port)
            rw_ok = bool(ok_rw)
        except Exception as exc:
            logger.debug(f"Preflight RW probe failed for {clean_ip}: {exc}")
            rw_ok = False

    ssh_checked = False
    ssh_ok = False
    if mode == "snmp_cli":
        ssh_checked = True
        ssh_ok = _check_tcp_port(clean_ip, ssh_port, timeout_s=1.2)

    support_status = None
    if snmp_ok and snmp_cls.get("vendor"):
        support_status = get_device_support_status(
            vendor=snmp_cls.get("vendor"),
            device_type=detected_type or snmp_cls.get("category"),
            sys_object_id=snmp_cls.get("sys_object_id"),
        )

    sel_vendor = str(data.get("selected_vendor") or "").strip()
    mismatch = None
    if snmp_ok and sel_vendor and snmp_cls.get("vendor") and snmp_cls["vendor"].lower() not in ("generic", sel_vendor.lower()):
        mismatch = {
            "selected_vendor": sel_vendor,
            "detected_vendor": snmp_cls["vendor"],
            "detected_category": snmp_cls.get("category"),
            "detected_device_type": detected_type,
        }

    diagnosis = _build_diagnosis(
        mode=mode,
        icmp_ok=bool(icmp_ok),
        snmp_ok=snmp_ok,
        rw_checked=rw_checked,
        rw_ok=rw_ok,
        ssh_checked=ssh_checked,
        ssh_ok=ssh_ok,
        snmp_version=snmp_ver,
        snmp_port=snmp_port,
        ssh_port=ssh_port,
    )

    try:
        eff_vendor = (snmp_cls.get("vendor") if snmp_ok and snmp_cls.get("vendor") else data.get("selected_vendor")) or ""
        db.session.add(OnboardingFrictionEvent(
            event_type="preflight_probe",
            step_name="step4_probe",
            device_type=str(data.get("selected_device_type") or snmp_cls.get("device_type") or "")[:48] or None,
            vendor=str(eff_vendor)[:64] or None,
            diagnosis_code=str(diagnosis.get("code") or "")[:64] or None,
            outcome=str(diagnosis.get("severity") or "info")[:32],
        ))
        db.session.commit()
    except Exception:
        db.session.rollback()

    return jsonify({
        "success": True,
        "ip_address": clean_ip,
        "parsed_port": parsed_port,
        "monitoring_mode": mode,
        "icmp_online": bool(icmp_ok),
        "icmp_latency_ms": round(float(icmp_lat or 0.0), 2) if icmp_ok else None,
        "snmp_online": snmp_ok,
        "rw_checked": rw_checked,
        "rw_ok": rw_ok,
        "ssh_checked": ssh_checked,
        "ssh_ok": ssh_ok,
        "detected": snmp_cls,
        "support_status": support_status,
        "auto_detected_mismatch": mismatch,
        "diagnosis": diagnosis,
    }), 200


@guided_setup_bp.route("/guided-devices", methods=["POST"])
@jwt_required()
@permission_required("network:write")
def create_guided_device():
    """Unified guided device creation across all infrastructure categories with optional profile save."""
    data = request.get_json(silent=True) or {}
    raw_ip = str(data.get("ip_address") or "").strip()
    clean_ip, parsed_port = parse_host_and_port(raw_ip)
    if not clean_ip:
        return jsonify({"success": False, "error": "A valid IP address or hostname is required"}), 400

    req_type = str(data.get("device_type") or data.get("category") or "olt").strip().lower()
    if req_type in ("auto", "unknown", ""):
        req_type = "olt"
    spec = _CATEGORY_DEFAULTS.get(req_type, _CATEGORY_DEFAULTS["switch"])
    device_type = spec["device_type"]
    device_category = spec["device_category"]
    is_olt = device_category == "olt"

    user = get_current_authenticated_user()
    if user and not is_global_tenant_user(user):
        tenant_id = getattr(user, "tenant_id", None)
    else:
        tenant_id = data.get("tenant_id") or (getattr(user, "tenant_id", None) if user else None)

    if is_olt and tenant_id:
        t_row = IspTenant.query.filter_by(tenant_id=str(tenant_id).strip(), is_deleted=False).first()
        if t_row is not None:
            if not t_row.is_subscription_active():
                return jsonify({"success": False, "error": "Company subscription is suspended or expired."}), 403
            cur_olts = NetworkDevice.query.filter(
                NetworkDevice.tenant_id == t_row.tenant_id,
                NetworkDevice.is_deleted == False,
                NetworkDevice.device_type.in_(("olt", "gpon_olt", "epon_olt")),
            ).count()
            if cur_olts >= int(t_row.max_olts or 10):
                return jsonify({
                    "success": False,
                    "error": f"OLT quota reached for '{t_row.company_name}' ({t_row.max_olts} OLTs max).",
                }), 409

    creds, saved_profile, cred_err = _resolve_wizard_credentials(data, user)
    if cred_err:
        return jsonify({"success": False, "error": cred_err}), 404

    mgmt_port = int(data.get("management_port") or parsed_port or spec["default_mgmt_port"])
    snmp_port = creds["snmp_port"]

    existing = NetworkDevice.query.filter_by(
        ip_address=clean_ip,
        snmp_port=snmp_port,
        management_port=mgmt_port,
        is_deleted=False,
    ).first()
    if existing:
        return jsonify({
            "success": False,
            "error": f"Device endpoint {clean_ip}:{mgmt_port} (SNMP/{snmp_port}) is already registered as '{existing.name}'.",
            "existing_id": existing.id,
        }), 409

    # Optional: persist entered credentials as a reusable profile
    created_profile = None
    if bool(data.get("save_as_profile")) and not saved_profile:
        prof_name = str(data.get("profile_name") or "").strip()[:120]
        if prof_name:
            new_prof = DiscoveryCredential(
                name=prof_name,
                description=f"Saved during {spec['role']} setup",
                snmp_version=creds["snmp_version"],
                snmp_port=snmp_port,
                is_default=False,
                tenant_id=tenant_id,
                created_by=getattr(user, "id", None) if user else None,
                ssh_port=creds["ssh_port"],
                ssh_username=creds["ssh_username"] or None,
                default_monitoring_mode=creds["monitoring_mode"],
            )
            if creds["snmp_version"] == "v3":
                new_prof.v3_username = creds["v3_username"]
                new_prof.v3_sec_level = creds["v3_sec_level"]
                new_prof.v3_auth_proto = creds["v3_auth_proto"]
                if creds["v3_auth_password"]:
                    new_prof.v3_auth_password = creds["v3_auth_password"]
                new_prof.v3_priv_proto = creds["v3_priv_proto"]
                if creds["v3_priv_password"]:
                    new_prof.v3_priv_password = creds["v3_priv_password"]
            elif creds["snmp_community"]:
                new_prof.community = creds["snmp_community"]
            if creds["snmp_rw_community"]:
                new_prof.rw_community = creds["snmp_rw_community"]
            if creds["ssh_password"]:
                new_prof.ssh_password = creds["ssh_password"]
            db.session.add(new_prof)
            db.session.flush()
            created_profile = new_prof.to_dict()

    # Connectivity test unless skipped
    mode = creds["monitoring_mode"]
    skip_probe = bool(data.get("skip_probe", False))
    connectivity = {"summary_status": "UNKNOWN", "snmp_online": False, "icmp_latency_ms": 0.0}
    if not skip_probe:
        if mode == "icmp_only":
            icmp_ok, icmp_lat = _safe_icmp_ping(clean_ip)
            connectivity = {
                "summary_status": "ONLINE" if icmp_ok else "OFFLINE",
                "snmp_online": False,
                "icmp_latency_ms": icmp_lat or 0.0,
            }
        else:
            connectivity = SNMPClient.test_full_connectivity(
                clean_ip,
                snmp_version=creds["snmp_version"],
                community=creds["snmp_community"] or "public",
                port=snmp_port,
            )

    initial_status = str(data.get("status") or connectivity.get("summary_status") or "UNKNOWN").upper()
    name = str(data.get("name") or "").strip() or f"{(data.get('vendor') or spec['role']).strip()}-{clean_ip}"
    vendor = str(data.get("vendor") or ("MikroTik" if device_type == "mikrotik_ccr" else "Generic")).strip()
    now = datetime.utcnow()

    dev = NetworkDevice(
        name=name[:120],
        ip_address=clean_ip,
        device_type=device_type,
        device_category=device_category,
        vendor=vendor[:64],
        model=str(data.get("model") or "").strip()[:100] or None,
        serial_number=str(data.get("serial_number") or "").strip()[:100] or None,
        role=str(data.get("role") or spec["role"]).strip()[:100],
        os_platform=str(data.get("os_platform") or "").strip()[:100] or None,
        management_port=mgmt_port,
        snmp_port=snmp_port,
        snmp_version=creds["snmp_version"],
        snmp_community=creds["snmp_community"] or None,
        snmp_rw_community=creds["snmp_rw_community"] or None,
        write_privilege_enabled=bool(creds["write_privilege_enabled"]),
        discovery_protocol="ICMP" if mode == "icmp_only" else "SNMP",
        ssh_port=creds["ssh_port"],
        ssh_username=creds["ssh_username"] or None,
        ssh_password=creds["ssh_password"] or None,
        location=str(data.get("location") or "").strip()[:200] or None,
        site=str(data.get("site") or "").strip()[:120] or None,
        tenant_id=tenant_id,
        is_monitored=bool(data.get("is_monitored", True)),
        monitoring_interval=max(15, int(data.get("monitoring_interval") or 60)),
        status=initial_status,
        last_response_time_ms=connectivity.get("icmp_latency_ms") or connectivity.get("snmp_latency_ms") or 0.0,
        last_polled_at=now,
        last_ping_poll=now,
        next_ping_poll=now + timedelta(seconds=15),
        next_health_poll=now + timedelta(seconds=30),
        description=str(data.get("notes") or data.get("description") or "").strip()[:500] or None,
    )
    db.session.add(dev)
    db.session.flush()

    cred_row = OLTCredential(
        olt_id=dev.id,
        snmp_version=creds["snmp_version"],
        community=creds["snmp_community"] or "public",
        rw_community=creds["snmp_rw_community"] or None,
        v3_username=creds["v3_username"] or "",
        v3_auth_proto=creds["v3_auth_proto"],
        v3_auth_password=creds["v3_auth_password"],
        v3_priv_proto=creds["v3_priv_proto"],
        v3_priv_password=creds["v3_priv_password"],
        v3_sec_level=creds["v3_sec_level"],
    )
    db.session.add(cred_row)
    db.session.add(OLTAuditLog(
        user_name=getattr(user, "email", None) or "Operator",
        action="Guided device added",
        olt_id=dev.id,
        details=f"Added {device_type} '{dev.name}' ({dev.ip_address}) via Guided Setup Wizard (mode={mode})",
    ))

    try:
        db.session.add(OnboardingFrictionEvent(
            event_type="device_created",
            step_name="step5_save",
            device_type=dev.device_type[:48],
            vendor=(dev.vendor or "")[:64] or None,
            diagnosis_code=initial_status[:64],
            outcome="success" if initial_status in ("ONLINE", "PING_UNAVAILABLE") else "warning",
        ))
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"success": False, "error": "Device endpoint conflict while saving"}), 409

    if is_olt and (initial_status in ("ONLINE", "PING_UNAVAILABLE") or connectivity.get("snmp_online")):
        try:
            app_obj = current_app._get_current_object()
            Collector.discover_device(app_obj, dev.id)
            dev = db.session.get(NetworkDevice, dev.id)
            trigger_one_time_olt_walk_async(app_obj, dev.id)
        except Exception as exc:
            logger.debug(f"Initial discovery/auto-walk notice for guided OLT #{dev.id}: {exc}")

    return jsonify({
        "success": True,
        "device": dev.to_dict(include_sensitive=False),
        "portal_url": spec["portal_url"],
        "monitoring_mode": mode,
        "connectivity_test": connectivity,
        "saved_profile": created_profile,
        "support_status": get_device_support_status(vendor=dev.vendor, device_type=dev.device_type),
    }), 201


@guided_setup_bp.route("/onboarding-status", methods=["GET"])
@jwt_required()
@permission_required("network:read")
def get_onboarding_status():
    """Phase 1 tenant-scoped checklist state for the Getting Started dashboard card."""
    user = get_current_authenticated_user()
    devs = apply_device_tenant_scope(NetworkDevice.query.filter_by(is_deleted=False), NetworkDevice, user=user).all()

    caller_tid = _caller_tenant(user)
    prof_q = DiscoveryCredential.query.filter_by(is_deleted=False)
    if caller_tid is not None:
        prof_q = prof_q.filter(or_(DiscoveryCredential.tenant_id == caller_tid, DiscoveryCredential.tenant_id.is_(None)))
    vault_count = prof_q.count()

    has_alerts_cfg = bool(getattr(user, "telegram_chat_id", None))
    if not has_alerts_cfg:
        try:
            if devs:
                olt_ids = [d.id for d in devs]
                has_alerts_cfg = OLTNotificationRule.query.filter(
                    OLTNotificationRule.olt_id.in_(olt_ids),
                    OLTNotificationRule.is_deleted == False,
                ).first() is not None
            if not has_alerts_cfg:
                has_alerts_cfg = NotificationRule.query.filter_by(is_deleted=False, enabled=True).first() is not None
        except Exception:
            has_alerts_cfg = False

    walk_count = 0
    try:
        wq = OltSnmpWalkSubmission.query.filter_by(is_deleted=False)
        if caller_tid is not None:
            wq = wq.filter(OltSnmpWalkSubmission.tenant_id == caller_tid)
        walk_count = wq.count()
    except Exception:
        walk_count = 0

    has_online = any((d.status or "").upper() == "ONLINE" for d in devs)
    steps = [
        {
            "id": "vault_or_ports",
            "title": "Prepare Firewall Ports & Credential Vault",
            "description": "Allow UDP/161 & ICMP on equipment ACLs and save a reusable SNMP Credential Profile.",
            "completed": vault_count > 0 or len(devs) > 0,
            "action_label": "Open Vault Setup" if vault_count == 0 else f"{vault_count} Profile(s) Saved",
        },
        {
            "id": "first_device",
            "title": "Add Your First Device (or Run Auto-Discovery)",
            "description": "Use the 5-step Guided Wizard to test live SNMP connectivity and start polling.",
            "completed": len(devs) > 0,
            "action_label": "Launch Guided Wizard" if not devs else f"{len(devs)} Device(s) Active",
        },
        {
            "id": "verify_telemetry",
            "title": "Verify Live Device Reachability",
            "description": "Confirm a monitored device is ONLINE and collecting telemetry.",
            "completed": has_online or walk_count > 0,
            "action_label": "Telemetry Verified" if has_online else "Inspect Devices",
        },
        {
            "id": "alerts_mobile",
            "title": "Configure Alerts (Telegram, Rules & Mobile App)",
            "description": "Link your Telegram account or configure notification thresholds for instant outage alerts.",
            "completed": has_alerts_cfg,
            "action_label": "Configure Alerts",
        },
    ]
    done_cnt = sum(1 for s in steps if s["completed"])
    return jsonify({
        "success": True,
        "completed_count": done_cnt,
        "total_steps": len(steps),
        "progress_pct": int(round((done_cnt / len(steps)) * 100)),
        "has_real_devices": len(devs) > 0,
        "real_device_count": len(devs),
        "steps": steps,
    }), 200


@guided_setup_bp.route("/onboarding-telemetry", methods=["POST"])
@jwt_required()
@permission_required("network:read")
def record_onboarding_telemetry():
    """Record anonymized wizard step drop-offs and UI documentation telemetry."""
    data = request.get_json(silent=True) or {}
    ev_type = str(data.get("event_type") or "").strip().lower()[:48]
    if ev_type not in ("wizard_step", "docs_opened"):
        return jsonify({"success": False, "error": "Invalid event_type"}), 400

    ev = OnboardingFrictionEvent(
        event_type=ev_type,
        step_name=str(data.get("step_name") or "").strip()[:64] or None,
        device_type=str(data.get("device_type") or "").strip()[:48] or None,
        vendor=str(data.get("vendor") or "").strip()[:64] or None,
        diagnosis_code=str(data.get("diagnosis_code") or "").strip()[:64] or None,
        outcome=str(data.get("outcome") or "success").strip()[:32],
        doc_slug=str(data.get("doc_slug") or "").strip()[:96] or None,
    )
    db.session.add(ev)
    db.session.commit()
    return jsonify({"success": True, "id": ev.id}), 201
