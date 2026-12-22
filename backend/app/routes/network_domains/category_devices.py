"""Phase 2 & Phase 3 Category Device APIs (Switches, Routers, Firewalls, Wireless, Power/UPS)."""

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any, Dict, Optional

from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required
from sqlalchemy import func, or_

from app import db
from app.models_network import (
    DeviceInterfaceState,
    DeviceMetricHistory,
    DeviceWriteAuditLog,
    NetworkDevice,
    OLTCredential,
)
from app.monitoring.v2.classifier import CATEGORY_PORTAL_MAP, classify_snmp_identity, probe_and_classify_host
from app.monitoring.v2.snmp_client import SNMPClient
from app.monitoring.v2.vendors.firewall import FirewallAdapter
from app.monitoring.v2.vendors.power import PowerUpsAdapter
from app.monitoring.v2.vendors.router import RouterAdapter
from app.monitoring.v2.vendors.server import ServerStorageAdapter
from app.monitoring.v2.vendors.switch import SwitchAdapter
from app.monitoring.v2.vendors.wireless import WirelessAdapter
from app.routes.auth_utils import (
    apply_device_tenant_scope,
    can_access_device,
    get_current_authenticated_user,
    permission_required,
)
from app.routes.network_domains.mib_ops import _resolve_device_snmp_params
from app.utils_network import parse_host_and_port

logger = logging.getLogger(__name__)
category_devices_bp = Blueprint("network_category_devices", __name__)

_CATEGORY_SPECS: Dict[str, Dict[str, Any]] = {
    "routers": {
        "label": "Router",
        "types": ("router", "mikrotik_ccr", "core_router", "edge_router", "bras"),
        "categories": ("router",),
        "default_type": "router",
        "default_category": "router",
        "default_vendor": "Cisco",
        "default_role": "Core / Edge Router",
        "default_mgmt_port": 22,
        "adapter_cls": RouterAdapter,
        "id_key": "router_id",
        "rw_prefix": "router_if",
    },
    "firewalls": {
        "label": "Firewall",
        "types": ("firewall", "fw", "utm", "ngfw", "vpn_concentrator"),
        "categories": ("firewall",),
        "default_type": "firewall",
        "default_category": "firewall",
        "default_vendor": "Fortinet",
        "default_role": "Perimeter Firewall",
        "default_mgmt_port": 443,
        "adapter_cls": FirewallAdapter,
        "id_key": "firewall_id",
        "rw_prefix": "firewall_if",
    },
    "wireless": {
        "label": "Wireless Device",
        "types": ("wireless", "ap", "wifi", "ptp", "ptmp", "wlc", "radio"),
        "categories": ("wireless",),
        "default_type": "wireless",
        "default_category": "wireless",
        "default_vendor": "Ubiquiti",
        "default_role": "Access Point / Radio",
        "default_mgmt_port": 22,
        "adapter_cls": WirelessAdapter,
        "id_key": "wireless_id",
        "rw_prefix": "wireless_if",
    },
    "power-ups": {
        "label": "Power / UPS",
        "types": ("ups", "pdu", "power", "power_ups"),
        "categories": ("power", "power_ups", "ups"),
        "default_type": "power_ups",
        "default_category": "power",
        "default_vendor": "APC",
        "default_role": "UPS / Rack PDU",
        "default_mgmt_port": 443,
        "adapter_cls": PowerUpsAdapter,
        "id_key": "power_id",
        "rw_prefix": "power_if",
    },
}


def _get_device_or_err(
    device_id: int,
    expected_types: Optional[tuple] = None,
    expected_categories: Optional[tuple] = None,
):
    dev = NetworkDevice.query.filter_by(id=device_id, is_deleted=False).first()
    if not dev:
        return None, (jsonify({"success": False, "error": "Device not found"}), 404)
    if expected_types or expected_categories:
        dt = (dev.device_type or "").strip().lower()
        dc = (getattr(dev, "device_category", None) or "").strip().lower()
        type_match = dt in (expected_types or ())
        cat_match = dc in (expected_categories or expected_types or ())
        if not type_match and not cat_match:
            return None, (jsonify({"success": False, "error": "Device does not match requested category"}), 404)
    if not can_access_device(dev):
        return None, (jsonify({"success": False, "error": "Forbidden: outside device scope"}), 403)
    return dev, None


def _execute_guarded_rw_set(
    dev: NetworkDevice,
    oid: str,
    mib_symbol: str,
    operation: str,
    new_value: Any,
    value_type: str,
    dry_run: bool = False,
):
    """Shared guarded SNMP SET executor with pre/post GET verification and audit logging."""
    user = get_current_authenticated_user()
    user_id = getattr(user, "id", None)
    user_name = getattr(user, "name", None) or getattr(user, "email", "Operator")
    req_json = request.get_json(silent=True) or {}
    op_reason = str(req_json.get("reason") or req_json.get("note") or "").strip()[:500] or None

    def _audit(status_str: str, old_val: Any = None, err_msg: str = ""):
        row = DeviceWriteAuditLog(
            device_id=dev.id,
            device_name=dev.name,
            device_ip=dev.ip_address,
            user_id=user_id,
            user_name=user_name,
            transport="snmp_set",
            operation=operation,
            target_oid=oid,
            mib_symbol=mib_symbol,
            value_type=value_type,
            old_value=None if old_val is None else str(old_val),
            new_value=str(new_value),
            status=status_str,
            reason=op_reason,
            error_message=err_msg or None,
        )
        db.session.add(row)
        db.session.commit()
        return row

    if not getattr(dev, "write_privilege_enabled", False):
        _audit("blocked", err_msg="Write privilege disabled on device")
        return jsonify({
            "success": False,
            "error": "Write privilege is disabled on this device. Enable write_privilege_enabled first.",
        }), 403

    ro_comm, v3_cfg, ver = _resolve_device_snmp_params(dev, use_rw=False)
    rw_comm, rw_v3_cfg, _ = _resolve_device_snmp_params(dev, use_rw=True)
    if ver != "v3" and not rw_comm:
        _audit("blocked", err_msg="SNMP RW community not configured")
        return jsonify({
            "success": False,
            "error": "SNMP RW community is not configured on this device.",
        }), 400

    port = int(getattr(dev, "snmp_port", 161) or 161)
    client = SNMPClient(default_community=ro_comm or "public", default_port=port, default_timeout=3.5, default_retries=1)
    pre_ok, _, old_val, _ = client.get_single(dev.ip_address, community=ro_comm, oid=oid, port=port, v3_config=v3_cfg)
    if not pre_ok:
        old_val = None

    if dry_run:
        audit = _audit("dry_run", old_val=old_val)
        return jsonify({
            "success": True,
            "dry_run": True,
            "device_id": dev.id,
            "oid": oid,
            "mib_symbol": mib_symbol,
            "old_value": old_val,
            "new_value": new_value,
            "audit_id": audit.id,
        }), 200

    ok, set_res, err_msg = client.set(
        dev.ip_address,
        community=rw_comm,
        varbinds=(oid, new_value),
        port=port,
        v3_config=rw_v3_cfg,
        value_type=value_type,
    )
    if not ok:
        audit = _audit("failed", old_val=old_val, err_msg=err_msg)
        return jsonify({
            "success": False,
            "device_id": dev.id,
            "oid": oid,
            "old_value": old_val,
            "error": err_msg or "SNMP SET failed",
            "audit_id": audit.id,
        }), 502

    post_ok, _, verified_val, _ = client.get_single(dev.ip_address, community=ro_comm, oid=oid, port=port, v3_config=v3_cfg)
    if not post_ok:
        verified_val = set_res.get(oid, new_value)
    audit = _audit("success", old_val=old_val)
    return {
        "success": True,
        "dry_run": False,
        "device_id": dev.id,
        "oid": oid,
        "mib_symbol": mib_symbol,
        "old_value": old_val,
        "new_value": set_res.get(oid, new_value),
        "verified_value": verified_val,
        "audit_id": audit.id,
    }, 200


# ===========================================================================
# Switch VLANs, PoE & Guarded RW Port Controls
# ===========================================================================

@category_devices_bp.route("/switches/<int:device_id>/vlans", methods=["GET"])
@jwt_required()
@permission_required("network:read")
def get_switch_vlans(device_id: int):
    dev, err = _get_device_or_err(device_id, ("switch",))
    if err:
        return err
    vlans = SwitchAdapter(dev).get_vlans()
    return jsonify({"success": True, "switch_id": dev.id, "total": len(vlans), "vlans": vlans}), 200


@category_devices_bp.route("/switches/<int:device_id>/poe", methods=["GET"])
@jwt_required()
@permission_required("network:read")
def get_switch_poe(device_id: int):
    dev, err = _get_device_or_err(device_id, ("switch",))
    if err:
        return err
    poe = SwitchAdapter(dev).get_poe_ports()
    return jsonify({"success": True, "switch_id": dev.id, **poe}), 200


def _apply_if_admin_rw(dev: NetworkDevice, if_index: int, op_prefix: str):
    data = request.get_json(silent=True) or {}
    raw_state = str(data.get("admin_status") or "").strip().lower()
    if raw_state not in ("up", "down", "1", "2"):
        return jsonify({"success": False, "error": "admin_status must be 'up' or 'down'"}), 400
    int_val = 1 if raw_state in ("up", "1") else 2
    norm_state = "up" if int_val == 1 else "down"
    res, code = _execute_guarded_rw_set(
        dev,
        oid=f"1.3.6.1.2.1.2.2.1.7.{if_index}",
        mib_symbol="IF-MIB::ifAdminStatus",
        operation=f"{op_prefix}_{norm_state}",
        new_value=int_val,
        value_type="INTEGER",
        dry_run=bool(data.get("dry_run", False)),
    )
    if code == 200 and isinstance(res, dict) and not res.get("dry_run"):
        row = DeviceInterfaceState.query.filter_by(device_id=dev.id, if_index=if_index).first()
        if row:
            row.admin_status = norm_state
            if norm_state == "down":
                row.oper_status = "down"
            db.session.commit()
    return (jsonify(res) if isinstance(res, dict) else res), code


def _apply_if_alias_rw(dev: NetworkDevice, if_index: int, op_prefix: str):
    data = request.get_json(silent=True) or {}
    if "alias" not in data:
        return jsonify({"success": False, "error": "alias is required"}), 400
    alias = str(data.get("alias") or "").strip()[:64]
    res, code = _execute_guarded_rw_set(
        dev,
        oid=f"1.3.6.1.2.1.31.1.1.1.18.{if_index}",
        mib_symbol="IF-MIB::ifAlias",
        operation=f"{op_prefix}_alias",
        new_value=alias,
        value_type="DisplayString",
        dry_run=bool(data.get("dry_run", False)),
    )
    if code == 200 and isinstance(res, dict) and not res.get("dry_run"):
        row = DeviceInterfaceState.query.filter_by(device_id=dev.id, if_index=if_index).first()
        if row:
            row.alias = alias
            db.session.commit()
    return (jsonify(res) if isinstance(res, dict) else res), code


@category_devices_bp.route("/switches/<int:device_id>/ports/<int:if_index>/admin", methods=["POST"])
@jwt_required()
@permission_required("network:write")
def set_switch_port_admin(device_id: int, if_index: int):
    dev, err = _get_device_or_err(device_id, ("switch",))
    if err:
        return err
    return _apply_if_admin_rw(dev, if_index, "switch_port")


@category_devices_bp.route("/switches/<int:device_id>/ports/<int:if_index>/alias", methods=["POST"])
@jwt_required()
@permission_required("network:write")
def set_switch_port_alias(device_id: int, if_index: int):
    dev, err = _get_device_or_err(device_id, ("switch",))
    if err:
        return err
    return _apply_if_alias_rw(dev, if_index, "switch_port")


@category_devices_bp.route("/switches/<int:device_id>/poe/<path:port_key>/admin", methods=["POST"])
@jwt_required()
@permission_required("network:write")
def set_switch_poe_admin(device_id: int, port_key: str):
    dev, err = _get_device_or_err(device_id, ("switch",))
    if err:
        return err
    clean_key = port_key.strip(".")
    if not all(p.isdigit() for p in clean_key.split(".")):
        return jsonify({"success": False, "error": "Invalid PoE port_key format"}), 400
    data = request.get_json(silent=True) or {}
    enabled = bool(data.get("enabled", True))
    res, code = _execute_guarded_rw_set(
        dev,
        oid=f"1.3.6.1.2.1.105.1.1.1.3.{clean_key}",
        mib_symbol="POWER-ETHERNET-MIB::pethPsePortAdminEnable",
        operation="switch_poe_toggle",
        new_value=1 if enabled else 2,
        value_type="TruthValue",
        dry_run=bool(data.get("dry_run", False)),
    )
    return (jsonify(res) if isinstance(res, dict) else res), code


# ===========================================================================
# Parameterized Multi-Vendor Category Controllers
# (Routers, Firewalls, Wireless/PtP, Power/UPS/PDU)
# ===========================================================================

def _category_query(spec: Dict[str, Any]):
    return apply_device_tenant_scope(NetworkDevice.query.filter_by(is_deleted=False), NetworkDevice).filter(
        or_(
            func.lower(NetworkDevice.device_category).in_(spec["categories"]),
            func.lower(NetworkDevice.device_type).in_(spec["types"]),
        )
    )


def _handle_list(spec: Dict[str, Any]):
    q = _category_query(spec)
    vendor = (request.args.get("vendor") or "").strip()
    if vendor:
        q = q.filter(NetworkDevice.vendor.ilike(f"%{vendor}%"))
    status = (request.args.get("status") or "").strip()
    if status:
        q = q.filter(func.upper(NetworkDevice.status) == status.upper())
    role = (request.args.get("role") or "").strip()
    if role:
        q = q.filter(NetworkDevice.role.ilike(f"%{role}%"))
    search = (request.args.get("search") or "").strip()
    if search:
        like = f"%{search}%"
        q = q.filter(or_(
            NetworkDevice.name.ilike(like),
            NetworkDevice.ip_address.ilike(like),
            NetworkDevice.vendor.ilike(like),
            NetworkDevice.model.ilike(like),
            NetworkDevice.site.ilike(like),
        ))
    devices = q.order_by(NetworkDevice.name.asc()).all()
    return jsonify([d.to_dict() for d in devices]), 200


def _handle_create(spec: Dict[str, Any]):
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    raw_ip = (data.get("ip_address") or "").strip()
    clean_ip, port_from_ip = parse_host_and_port(raw_ip)
    if not name or not clean_ip:
        return jsonify({"success": False, "error": f"{spec['label']} name and IP address are required"}), 400

    snmp_port = int(data.get("snmp_port") or 161)
    mgmt_port = int(data.get("management_port") or port_from_ip or spec["default_mgmt_port"])
    existing = NetworkDevice.query.filter_by(
        ip_address=clean_ip, snmp_port=snmp_port, management_port=mgmt_port, is_deleted=False
    ).first()
    if existing:
        return jsonify({"success": False, "error": f"Endpoint already registered ({existing.name})"}), 400

    vendor = (data.get("vendor") or spec["default_vendor"]).strip()
    ro_comm = (data.get("snmp_community") or "public").strip()
    rw_comm = (data.get("snmp_rw_community") or "").strip()
    snmp_ver = (data.get("snmp_version") or "v2c").strip()

    dev = NetworkDevice(
        name=name,
        ip_address=clean_ip,
        device_type=(data.get("device_type") or spec["default_type"]).strip(),
        device_category=spec["default_category"],
        vendor=vendor,
        model=(data.get("model") or "").strip(),
        serial_number=(data.get("serial_number") or "").strip(),
        role=(data.get("role") or spec["default_role"]).strip(),
        os_platform=(data.get("os_platform") or "").strip(),
        management_port=mgmt_port,
        snmp_port=snmp_port,
        snmp_version=snmp_ver,
        snmp_community=ro_comm,
        snmp_rw_community=rw_comm or None,
        write_privilege_enabled=bool(data.get("write_privilege_enabled", False)),
        location=(data.get("location") or "").strip(),
        site=(data.get("site") or "").strip(),
        status=(data.get("status") or "UNKNOWN").upper(),
        description=(data.get("description") or "").strip(),
    )
    db.session.add(dev)
    db.session.flush()
    db.session.add(OLTCredential(
        olt_id=dev.id,
        snmp_version=snmp_ver,
        community=ro_comm,
        rw_community=rw_comm or None,
    ))
    db.session.commit()
    return jsonify(dev.to_dict()), 201


def _handle_get_one(spec: Dict[str, Any], device_id: int):
    dev, err = _get_device_or_err(device_id, spec["types"], spec["categories"])
    return err if err else (jsonify(dev.to_dict()), 200)


def _handle_update_one(spec: Dict[str, Any], device_id: int):
    dev, err = _get_device_or_err(device_id, spec["types"], spec["categories"])
    if err:
        return err
    data = request.get_json(silent=True) or {}
    for field in ("name", "vendor", "model", "serial_number", "role", "os_platform", "location", "site", "description"):
        if field in data:
            setattr(dev, field, (data[field] or "").strip())
    if "snmp_port" in data and data["snmp_port"]:
        dev.snmp_port = int(data["snmp_port"])
    if "management_port" in data and data["management_port"]:
        dev.management_port = int(data["management_port"])
    if "snmp_version" in data and data["snmp_version"]:
        dev.snmp_version = str(data["snmp_version"]).strip()
    if "snmp_community" in data and data["snmp_community"] and data["snmp_community"] != "••••••••":
        dev.snmp_community = str(data["snmp_community"]).strip()
        if getattr(dev, "credentials", None):
            dev.credentials.community = dev.snmp_community
    if "write_privilege_enabled" in data:
        dev.write_privilege_enabled = bool(data["write_privilege_enabled"])
    if "snmp_rw_community" in data:
        rw_val = str(data["snmp_rw_community"] or "").strip()
        dev.snmp_rw_community = rw_val or None
        if getattr(dev, "credentials", None):
            dev.credentials.rw_community = rw_val or None
    db.session.commit()
    return jsonify(dev.to_dict()), 200


def _handle_delete_one(spec: Dict[str, Any], device_id: int):
    dev, err = _get_device_or_err(device_id, spec["types"], spec["categories"])
    if err:
        return err
    dev.is_deleted = True
    dev.deleted_at = datetime.utcnow()
    db.session.commit()
    return jsonify({"success": True, "message": f"{spec['label']} {dev.name} deleted"}), 200


def _handle_ping_one(spec: Dict[str, Any], device_id: int):
    dev, err = _get_device_or_err(device_id, spec["types"], spec["categories"])
    if err:
        return err
    ro_comm, _, ver = _resolve_device_snmp_params(dev, use_rw=False)
    conn = SNMPClient.test_full_connectivity(
        dev.ip_address,
        snmp_version=ver,
        community=ro_comm or "public",
        port=int(dev.snmp_port or 161),
    )
    now = datetime.utcnow()
    is_up = bool(conn.get("icmp_online") or conn.get("snmp_online"))
    dev.last_polled_at = now
    dev.last_response_time_ms = conn.get("icmp_latency_ms") or conn.get("snmp_latency_ms")
    dev.status = "ONLINE" if is_up else "OFFLINE"
    if is_up:
        dev.last_online_at = now
        dev.consecutive_failures = 0
    else:
        dev.last_offline_at = now
    db.session.commit()
    return jsonify({"success": True, "device": dev.to_dict(), "connectivity": conn}), 200


def _handle_ping_all(spec: Dict[str, Any]):
    devices = _category_query(spec).all()
    if not devices:
        return jsonify({"success": True, "total": 0, "online": 0, "offline": 0}), 200

    def _probe(d: NetworkDevice):
        ok, lat, _ = SNMPClient.ping(d.ip_address, timeout_ms=1500)
        return d.id, ok, lat

    res_map = {}
    with ThreadPoolExecutor(max_workers=min(16, len(devices))) as pool:
        for d_id, ok, lat in pool.map(_probe, devices):
            res_map[d_id] = (ok, lat)

    now = datetime.utcnow()
    online = 0
    for d in devices:
        ok, lat = res_map.get(d.id, (False, None))
        d.last_polled_at = now
        d.last_response_time_ms = lat
        d.status = "ONLINE" if ok else "OFFLINE"
        if ok:
            online += 1
            d.last_online_at = now
        else:
            d.last_offline_at = now
    db.session.commit()
    return jsonify({"success": True, "total": len(devices), "online": online, "offline": len(devices) - online}), 200


def _handle_poll_one(spec: Dict[str, Any], device_id: int):
    dev, err = _get_device_or_err(device_id, spec["types"], spec["categories"])
    if err:
        return err
    adapter = spec["adapter_cls"](dev)
    sys_info = adapter.get_system_info()
    health = adapter.get_health()
    ifaces = adapter.get_interfaces()

    now = datetime.utcnow()
    if sys_info.get("vendor") and sys_info["vendor"] != "Generic" and not dev.vendor:
        dev.vendor = sys_info["vendor"]
    if sys_info.get("model") and not dev.model:
        dev.model = sys_info["model"]
    if sys_info.get("serial_number") and not dev.serial_number:
        dev.serial_number = sys_info["serial_number"]
    if sys_info.get("uptime_seconds"):
        dev.uptime_seconds = int(sys_info["uptime_seconds"])
    if health.get("cpu_usage") is not None:
        dev.cpu_usage = health["cpu_usage"]
    if health.get("memory_usage") is not None:
        dev.memory_usage = health["memory_usage"]
    if health.get("temperature") is not None:
        dev.temperature = health["temperature"]
    dev.last_polled_at = now

    for iface in ifaces[:256]:
        if_idx = iface.get("if_index")
        if if_idx is None:
            continue
        row = DeviceInterfaceState.query.filter_by(device_id=dev.id, if_index=int(if_idx)).first()
        if not row:
            row = DeviceInterfaceState(device_id=dev.id, if_index=int(if_idx))
            db.session.add(row)
        row.name = str(iface.get("name") or f"if-{if_idx}")[:80]
        row.alias = str(iface.get("alias") or "")[:120]
        row.admin_status = str(iface.get("admin_status") or "up")[:20]
        row.oper_status = str(iface.get("oper_status") or "down")[:20]
        row.speed_mbps = int(iface.get("speed_mbps") or 0)
        row.in_octets = int(iface.get("in_octets") or 0)
        row.out_octets = int(iface.get("out_octets") or 0)
        row.in_errors = int(iface.get("in_errors") or 0)
        row.out_errors = int(iface.get("out_errors") or 0)
        row.rx_power_dbm = iface.get("rx_power")
        row.tx_power_dbm = iface.get("tx_power")
        row.updated_at = now

    for m_type, m_val in (
        ("cpu", dev.cpu_usage),
        ("memory", dev.memory_usage),
        ("temperature", dev.temperature),
        ("latency", dev.last_response_time_ms),
    ):
        if m_val is not None:
            db.session.add(DeviceMetricHistory(
                device_id=dev.id,
                metric_type=m_type,
                value=float(m_val),
                created_at=now,
            ))
    db.session.commit()
    return jsonify({
        "success": True,
        "device": dev.to_dict(),
        "interfaces_count": len(ifaces),
        "health": health,
    }), 200


def _handle_diagnostics(spec: Dict[str, Any], device_id: int):
    dev, err = _get_device_or_err(device_id, spec["types"], spec["categories"])
    if err:
        return err
    diag = spec["adapter_cls"](dev).get_diagnostics()
    return jsonify({
        "success": True,
        spec["id_key"]: dev.id,
        "device_name": dev.name,
        "status": dev.status,
        "diagnostics": diag,
    }), 200


def _handle_if_admin(spec: Dict[str, Any], device_id: int, if_index: int):
    dev, err = _get_device_or_err(device_id, spec["types"], spec["categories"])
    if err:
        return err
    return _apply_if_admin_rw(dev, if_index, spec["rw_prefix"])


def _handle_if_alias(spec: Dict[str, Any], device_id: int, if_index: int):
    dev, err = _get_device_or_err(device_id, spec["types"], spec["categories"])
    if err:
        return err
    return _apply_if_alias_rw(dev, if_index, spec["rw_prefix"])


def _register_category_routes(slug: str, spec: Dict[str, Any]) -> None:
    pfx = f"cat_{slug.replace('-', '_')}"

    category_devices_bp.add_url_rule(
        f"/{slug}",
        endpoint=f"{pfx}_list",
        view_func=jwt_required()(permission_required("network:read")(lambda s=spec: _handle_list(s))),
        methods=["GET"],
    )
    category_devices_bp.add_url_rule(
        f"/{slug}",
        endpoint=f"{pfx}_create",
        view_func=jwt_required()(permission_required("network:write")(lambda s=spec: _handle_create(s))),
        methods=["POST"],
    )
    category_devices_bp.add_url_rule(
        f"/{slug}/<int:device_id>",
        endpoint=f"{pfx}_get",
        view_func=jwt_required()(permission_required("network:read")(lambda device_id, s=spec: _handle_get_one(s, device_id))),
        methods=["GET"],
    )
    category_devices_bp.add_url_rule(
        f"/{slug}/<int:device_id>",
        endpoint=f"{pfx}_update",
        view_func=jwt_required()(permission_required("network:write")(lambda device_id, s=spec: _handle_update_one(s, device_id))),
        methods=["PUT"],
    )
    category_devices_bp.add_url_rule(
        f"/{slug}/<int:device_id>",
        endpoint=f"{pfx}_delete",
        view_func=jwt_required()(permission_required("network:write")(lambda device_id, s=spec: _handle_delete_one(s, device_id))),
        methods=["DELETE"],
    )
    category_devices_bp.add_url_rule(
        f"/{slug}/<int:device_id>/ping",
        endpoint=f"{pfx}_ping",
        view_func=jwt_required()(permission_required("network:read")(lambda device_id, s=spec: _handle_ping_one(s, device_id))),
        methods=["POST"],
    )
    category_devices_bp.add_url_rule(
        f"/{slug}/ping-all",
        endpoint=f"{pfx}_ping_all",
        view_func=jwt_required()(permission_required("network:read")(lambda s=spec: _handle_ping_all(s))),
        methods=["POST", "GET"],
    )
    category_devices_bp.add_url_rule(
        f"/{slug}/<int:device_id>/poll",
        endpoint=f"{pfx}_poll",
        view_func=jwt_required()(permission_required("network:read")(lambda device_id, s=spec: _handle_poll_one(s, device_id))),
        methods=["POST"],
    )
    category_devices_bp.add_url_rule(
        f"/{slug}/<int:device_id>/diagnostics",
        endpoint=f"{pfx}_diagnostics",
        view_func=jwt_required()(permission_required("network:read")(lambda device_id, s=spec: _handle_diagnostics(s, device_id))),
        methods=["GET"],
    )
    category_devices_bp.add_url_rule(
        f"/{slug}/<int:device_id>/interfaces/<int:if_index>/admin",
        endpoint=f"{pfx}_if_admin",
        view_func=jwt_required()(permission_required("network:write")(lambda device_id, if_index, s=spec: _handle_if_admin(s, device_id, if_index))),
        methods=["POST"],
    )
    category_devices_bp.add_url_rule(
        f"/{slug}/<int:device_id>/interfaces/<int:if_index>/alias",
        endpoint=f"{pfx}_if_alias",
        view_func=jwt_required()(permission_required("network:write")(lambda device_id, if_index, s=spec: _handle_if_alias(s, device_id, if_index))),
        methods=["POST"],
    )


for _slug, _spec in _CATEGORY_SPECS.items():
    _register_category_routes(_slug, _spec)


@category_devices_bp.route("/power-ups/<int:device_id>/outlets/<path:outlet_key>/control", methods=["POST"])
@jwt_required()
@permission_required("network:write")
def control_pdu_outlet(device_id: int, outlet_key: str):
    """Guarded SNMP RW outlet switching (on/off/reboot) via PowerNet-MIB."""
    spec = _CATEGORY_SPECS["power-ups"]
    dev, err = _get_device_or_err(device_id, spec["types"], spec["categories"])
    if err:
        return err

    clean_key = outlet_key.strip(".")
    if not clean_key or not all(p.isdigit() for p in clean_key.split(".")):
        return jsonify({"success": False, "error": "Invalid PDU outlet_key format"}), 400

    data = request.get_json(silent=True) or {}
    action = str(data.get("action") or "").strip().lower()
    action_map = {"on": 1, "off": 2, "reboot": 3}
    if action not in action_map:
        return jsonify({"success": False, "error": "action must be 'on', 'off', or 'reboot'"}), 400

    default_oid = f"1.3.6.1.4.1.318.1.1.4.4.2.1.3.{clean_key}"
    target_oid = str(data.get("control_oid") or default_oid).strip()
    if not (
        target_oid.startswith("1.3.6.1.4.1.318.1.1.4.4.2.1.3.")
        or target_oid.startswith("1.3.6.1.4.1.318.1.1.26.9.2.4.1.5.")
    ):
        return jsonify({"success": False, "error": "Unsupported PDU outlet control OID"}), 400

    res, code = _execute_guarded_rw_set(
        dev,
        oid=target_oid,
        mib_symbol="PowerNet-MIB::sPDUOutletCtl",
        operation=f"pdu_outlet_{action}",
        new_value=action_map[action],
        value_type="INTEGER",
        dry_run=bool(data.get("dry_run", False)),
    )
    return (jsonify(res) if isinstance(res, dict) else res), code


# ===========================================================================
# Phase 4: Servers/Storage Telemetry, OLT Multi-Vendor RW, Classifier & Fleet
# ===========================================================================

_SERVER_SPEC: Dict[str, Any] = {
    "label": "Server / Storage",
    "types": ("server", "nas", "storage", "hypervisor", "esxi", "vm_host"),
    "categories": ("server", "storage"),
    "adapter_cls": ServerStorageAdapter,
    "id_key": "server_id",
    "rw_prefix": "server_if",
}

_OLT_TYPES = ("olt", "gpon_olt", "epon_olt")
_OLT_CATEGORIES = ("olt",)


@category_devices_bp.route("/servers/<int:device_id>/poll", methods=["POST"])
@jwt_required()
@permission_required("network:read")
def poll_single_server(device_id: int):
    return _handle_poll_one(_SERVER_SPEC, device_id)


@category_devices_bp.route("/servers/<int:device_id>/diagnostics", methods=["GET"])
@jwt_required()
@permission_required("network:read")
def get_server_diagnostics(device_id: int):
    return _handle_diagnostics(_SERVER_SPEC, device_id)


@category_devices_bp.route("/servers/<int:device_id>/interfaces/<int:if_index>/admin", methods=["POST"])
@jwt_required()
@permission_required("network:write")
def set_server_if_admin(device_id: int, if_index: int):
    return _handle_if_admin(_SERVER_SPEC, device_id, if_index)


@category_devices_bp.route("/servers/<int:device_id>/interfaces/<int:if_index>/alias", methods=["POST"])
@jwt_required()
@permission_required("network:write")
def set_server_if_alias(device_id: int, if_index: int):
    return _handle_if_alias(_SERVER_SPEC, device_id, if_index)


@category_devices_bp.route("/olts/<int:device_id>/pon/<int:if_index>/admin", methods=["POST"])
@jwt_required()
@permission_required("network:write")
def set_olt_port_admin(device_id: int, if_index: int):
    dev, err = _get_device_or_err(device_id, _OLT_TYPES, _OLT_CATEGORIES)
    return err if err else _apply_if_admin_rw(dev, if_index, "olt_pon_port")


@category_devices_bp.route("/olts/<int:device_id>/pon/<int:if_index>/alias", methods=["POST"])
@jwt_required()
@permission_required("network:write")
def set_olt_port_alias(device_id: int, if_index: int):
    dev, err = _get_device_or_err(device_id, _OLT_TYPES, _OLT_CATEGORIES)
    return err if err else _apply_if_alias_rw(dev, if_index, "olt_pon_port")


@category_devices_bp.route("/olts/<int:device_id>/rw/system-identity", methods=["POST"])
@jwt_required()
@permission_required("network:write")
def set_olt_system_identity(device_id: int):
    """Guarded SNMP SET on OLT sysName/sysLocation/sysContact (SNMPv2-MIB)."""
    dev, err = _get_device_or_err(device_id, _OLT_TYPES, _OLT_CATEGORIES)
    if err:
        return err
    data = request.get_json(silent=True) or {}
    field = str(data.get("field") or "").strip().lower()
    oid_map = {
        "sysname": ("1.3.6.1.2.1.1.5.0", "SNMPv2-MIB::sysName", "olt_set_sysname"),
        "syslocation": ("1.3.6.1.2.1.1.6.0", "SNMPv2-MIB::sysLocation", "olt_set_syslocation"),
        "syscontact": ("1.3.6.1.2.1.1.4.0", "SNMPv2-MIB::sysContact", "olt_set_syscontact"),
    }
    if field not in oid_map or "value" not in data:
        return jsonify({"success": False, "error": "field (sysName|sysLocation|sysContact) and value are required"}), 400
    oid, sym, op = oid_map[field]
    val = str(data.get("value") or "").strip()[:128]
    dry_run = bool(data.get("dry_run", False))
    res, code = _execute_guarded_rw_set(
        dev,
        oid=oid,
        mib_symbol=sym,
        operation=op,
        new_value=val,
        value_type="DisplayString",
        dry_run=dry_run,
    )
    if code == 200 and isinstance(res, dict) and not res.get("dry_run"):
        if field == "sysname" and val:
            dev.name = val[:100]
        elif field == "syslocation":
            dev.location = val[:200]
        db.session.commit()
    return (jsonify(res) if isinstance(res, dict) else res), code


@category_devices_bp.route("/discovery/classify", methods=["POST"])
@jwt_required()
@permission_required("network:read")
def classify_device_endpoint():
    """Classify an SNMP device from live probe (ip_address) or supplied sysObjectID + sysDescr."""
    data = request.get_json(silent=True) or {}
    ip_addr = (data.get("ip_address") or "").strip()
    if ip_addr:
        clean_ip, _ = parse_host_and_port(ip_addr)
        res = probe_and_classify_host(
            clean_ip,
            community=(data.get("snmp_community") or "public").strip(),
            port=int(data.get("snmp_port") or 161),
        )
        return jsonify({"success": True, **res}), 200

    sys_oid = (data.get("sys_object_id") or "").strip()
    sys_descr = (data.get("sys_descr") or "").strip()
    if not sys_oid and not sys_descr:
        return jsonify({"success": False, "error": "Provide ip_address or sys_object_id/sys_descr"}), 400
    res = classify_snmp_identity(sys_object_id=sys_oid, sys_descr=sys_descr)
    return jsonify({"success": True, **res}), 200


@category_devices_bp.route("/fleet/summary", methods=["GET"])
@jwt_required()
@permission_required("network:read")
def fleet_summary_api():
    """Unified multi-vendor fleet summary grouped by device category."""
    devices = apply_device_tenant_scope(NetworkDevice.query.filter_by(is_deleted=False), NetworkDevice).all()
    buckets: Dict[str, Dict[str, Any]] = {}
    for cat_key, portal in CATEGORY_PORTAL_MAP.items():
        buckets[cat_key] = {
            "category": cat_key,
            "portal_url": portal,
            "total": 0,
            "online": 0,
            "offline": 0,
            "rw_enabled": 0,
        }

    def _bucket_for(d: NetworkDevice) -> str:
        dc = (getattr(d, "device_category", None) or "").strip().lower()
        dt = (d.device_type or "").strip().lower()
        if dc in buckets:
            return dc
        if dt in ("olt", "gpon_olt", "epon_olt"):
            return "olt"
        if dt in _CATEGORY_SPECS["routers"]["types"]:
            return "router"
        if dt in _CATEGORY_SPECS["firewalls"]["types"]:
            return "firewall"
        if dt in _CATEGORY_SPECS["wireless"]["types"]:
            return "wireless"
        if dt in _CATEGORY_SPECS["power-ups"]["types"] or dc == "power_ups":
            return "power"
        if dt in _SERVER_SPEC["types"] or dc == "storage":
            return "server"
        if dt in ("switch", "arista_eos"):
            return "switch"
        return "other"

    for d in devices:
        key = _bucket_for(d)
        b = buckets[key]
        b["total"] += 1
        if str(d.status or "").upper() == "ONLINE":
            b["online"] += 1
        else:
            b["offline"] += 1
        if getattr(d, "write_privilege_enabled", False):
            b["rw_enabled"] += 1

    return jsonify({
        "success": True,
        "total_devices": len(devices),
        "categories": list(buckets.values()),
    }), 200


@category_devices_bp.route("/nav-summary", methods=["GET"])
@jwt_required()
@permission_required("network:read")
def nav_summary_api():
    """Lightweight tenant-scoped summary counts for sidebar badges and header status."""
    from app.models_network import LeasedLine, OLTAlarm

    user = get_current_authenticated_user()
    tenant_id = getattr(user, "tenant_id", None) if user else None

    scoped_devices_q = apply_device_tenant_scope(
        NetworkDevice.query.filter_by(is_deleted=False), NetworkDevice, user=user
    )
    devices = scoped_devices_q.with_entities(
        NetworkDevice.id,
        NetworkDevice.device_type,
        NetworkDevice.device_category,
        NetworkDevice.status,
    ).all()

    page_keys = (
        "olt-details.html",
        "switches.html",
        "routers.html",
        "mikrotik-ccr.html",
        "firewalls.html",
        "wireless.html",
        "power-ups.html",
        "servers.html",
        "leased-lines.html",
        "services.html",
    )
    offline_by_page = {k: 0 for k in page_keys}
    total_by_page = {k: 0 for k in page_keys}
    services_total = 0
    services_offline = 0
    device_ids = []

    def _page_for(device_type: Any, device_category: Any) -> Optional[str]:
        dt = (device_type or "").strip().lower()
        dc = (device_category or "").strip().lower()
        if dt == "service":
            return "services.html"
        if dt == "mikrotik_ccr":
            return "mikrotik-ccr.html"
        if dc == "olt" or dt in ("olt", "gpon_olt", "epon_olt"):
            return "olt-details.html"
        if dc == "router" or dt in _CATEGORY_SPECS["routers"]["types"]:
            return "routers.html"
        if dc == "firewall" or dt in _CATEGORY_SPECS["firewalls"]["types"]:
            return "firewalls.html"
        if dc == "wireless" or dt in _CATEGORY_SPECS["wireless"]["types"]:
            return "wireless.html"
        if dc in ("power", "power_ups") or dt in _CATEGORY_SPECS["power-ups"]["types"]:
            return "power-ups.html"
        if dc in ("server", "storage") or dt in _SERVER_SPEC["types"]:
            return "servers.html"
        if dc == "switch" or dt in ("switch", "arista_eos"):
            return "switches.html"
        return None

    for dev_id, dt, dc, status in devices:
        device_ids.append(dev_id)
        is_online = str(status or "").upper() == "ONLINE"
        page = _page_for(dt, dc)
        if page is None:
            continue
        total_by_page[page] += 1
        if not is_online:
            offline_by_page[page] += 1
        if page == "services.html":
            services_total += 1
            if not is_online:
                services_offline += 1

    # Active alarms scoped to visible devices
    active_alerts = 0
    critical_alerts = 0
    warning_alerts = 0
    unacked_alerts = 0
    if device_ids:
        sev_rows = (
            OLTAlarm.query.filter(
                OLTAlarm.olt_id.in_(device_ids),
                OLTAlarm.is_resolved.is_(False),
            )
            .with_entities(func.lower(OLTAlarm.severity), func.count(OLTAlarm.id))
            .group_by(func.lower(OLTAlarm.severity))
            .all()
        )
        for sev_val, cnt in sev_rows:
            c = int(cnt or 0)
            active_alerts += c
            sn = str(sev_val or "info").lower()
            if sn == "critical":
                critical_alerts += c
            elif sn in ("warning", "major", "minor"):
                warning_alerts += c
        unacked_alerts = (
            OLTAlarm.query.filter(
                OLTAlarm.olt_id.in_(device_ids),
                OLTAlarm.is_resolved.is_(False),
                OLTAlarm.is_acknowledged.is_(False),
            ).count()
        )

    # Leased lines summary
    ll_total = 0
    ll_offline = 0
    try:
        ll_q = LeasedLine.query.filter_by(is_deleted=False)
        if tenant_id is not None and hasattr(LeasedLine, "tenant_id"):
            ll_q = ll_q.filter(or_(LeasedLine.tenant_id == tenant_id, LeasedLine.tenant_id.is_(None)))
        ll_rows = ll_q.with_entities(LeasedLine.status).all()
        ll_total = len(ll_rows)
        ll_offline = sum(1 for (st,) in ll_rows if str(st or "").upper() != "ONLINE")
        total_by_page["leased-lines.html"] = ll_total
        offline_by_page["leased-lines.html"] = ll_offline
    except Exception as exc:
        logger.debug("nav_summary leased_lines skipped: %s", exc)

    # Auto-discovery pending unimported count
    disc_pending = 0
    disc_total = 0
    try:
        from app.modules.auto_discovery.models import DiscoveredDevice

        dq = DiscoveredDevice.query.filter_by(is_deleted=False, ignored=False)
        if tenant_id is not None:
            dq = dq.filter(or_(DiscoveredDevice.tenant_id == tenant_id, DiscoveredDevice.tenant_id.is_(None)))
        disc_total = dq.count()
        disc_pending = dq.filter(func.upper(DiscoveredDevice.import_status) == "NEW").count()
    except Exception as exc:
        logger.debug("nav_summary discovery skipped: %s", exc)

    # Unread in-app notifications count
    unread_notifications = 0
    try:
        from app.services_notification import get_in_app_unread_count

        res = get_in_app_unread_count(
            user_id=user.id if user else None,
            user_role=(user.role or "").lower() if user else None,
        )
        unread_notifications = int((res or {}).get("unread_count") or 0)
    except Exception as exc:
        logger.debug("nav_summary unread count skipped: %s", exc)

    # Background monitor service status
    monitor_status = "STOPPED"
    monitored_devices = 0
    try:
        from app.monitoring.v2.scheduler import monitoring_scheduler

        st = monitoring_scheduler.get_status() or {}
        monitor_status = str(st.get("service_status") or "STOPPED")
        monitored_devices = int(st.get("monitored_devices") or 0)
    except Exception:
        monitor_status = "UNAVAILABLE"

    return jsonify({
        "success": True,
        "alerts": {
            "active": active_alerts,
            "critical": critical_alerts,
            "warning": warning_alerts,
            "unacked": unacked_alerts,
        },
        "unread_notifications": unread_notifications,
        "discovery": {
            "pending": disc_pending,
            "total": disc_total,
        },
        "leased_lines": {
            "total": ll_total,
            "offline": ll_offline,
        },
        "services": {
            "total": services_total,
            "offline": services_offline,
        },
        "offline_by_page": offline_by_page,
        "total_by_page": total_by_page,
        "monitor": {
            "status": monitor_status,
            "monitored_devices": monitored_devices,
        },
    }), 200
