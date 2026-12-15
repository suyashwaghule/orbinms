"""Confirmation-gated operational action executor and audit helpers for Orbi."""

from typing import Any, Dict, Optional, Tuple

from flask import current_app

from app import db
from app.models_network import DeviceWriteAuditLog, NetworkDevice, OLTOnu, OLTPonPort
from app.monitoring.v2.collector import Collector
from app.monitoring.v2.config_backup import ConfigBackupManager
from app.monitoring.v2.snmp_client import SNMPClient
from app.monitoring.v2.vendors import get_vendor_adapter
from app.routes.auth_utils import can_access_device, has_permission


_ALLOWED_ACTIONS = frozenset({"test_connectivity", "poll_now", "config_backup", "onu_reboot"})


def _is_write_authorized(user: Any) -> bool:
    if not user:
        return False
    return bool(has_permission(user, "network:write") or has_permission(user, "devices:write"))


def _record_write_audit(
    device: NetworkDevice,
    user: Any,
    transport: str,
    operation: str,
    status: str,
    new_value: Optional[str] = None,
    error_message: Optional[str] = None,
) -> None:
    entry = DeviceWriteAuditLog(
        device_id=device.id,
        device_name=device.name,
        device_ip=device.ip_address,
        user_id=getattr(user, "id", None),
        user_name=getattr(user, "name", None) or getattr(user, "email", None) or "Operator",
        transport=transport,
        operation=operation,
        new_value=new_value,
        status=status,
        error_message=error_message,
    )
    db.session.add(entry)
    db.session.commit()


def execute_orbi_action(
    action_id: str,
    device_id: Optional[int],
    onu_id: Optional[int],
    confirmed: bool,
    user: Any,
) -> Tuple[Dict[str, Any], int]:
    """Execute a confirmation-gated action initiated from Orbi with RBAC and audit enforcement."""
    if not confirmed:
        return {
            "success": False,
            "message": "Explicit confirmation is required before Orbi can execute an operational action.",
        }, 400

    if action_id not in _ALLOWED_ACTIONS:
        return {"success": False, "message": f"Unsupported Orbi action '{action_id}'."}, 400

    if not device_id:
        return {"success": False, "message": "A valid target device_id is required."}, 400

    dev = NetworkDevice.query.filter_by(id=int(device_id), is_deleted=False).first()
    if not dev:
        return {"success": False, "message": "Target device not found."}, 404

    if not can_access_device(dev, user):
        return {"success": False, "message": "Access denied for this tenant/site device."}, 403

    if action_id == "test_connectivity":
        if not has_permission(user, "network:read"):
            return {"success": False, "message": "Read permission required for connectivity tests."}, 403
        cred = getattr(dev, "credentials", None)
        comm = (getattr(cred, "community", None) if cred else None) or getattr(dev, "snmp_community", "public") or "public"
        port = getattr(dev, "snmp_port", 161) or 161
        ver = (getattr(cred, "snmp_version", None) if cred else None) or getattr(dev, "snmp_version", "v2c") or "v2c"
        probe = SNMPClient.test_full_connectivity(dev.ip_address, snmp_version=ver, community=comm, port=port)
        icmp_ok = bool(probe.get("icmp_alive"))
        snmp_ok = bool(probe.get("snmp_online"))
        state = "healthy" if (icmp_ok and snmp_ok) else ("warning" if icmp_ok else "critical")
        return {
            "success": True,
            "state": state,
            "reply": (
                f"Connectivity test for {dev.name} ({dev.ip_address}): "
                f"ICMP {'OK' if icmp_ok else 'FAIL'}, SNMP {'OK' if snmp_ok else 'FAIL'} "
                f"(status: {probe.get('summary_status', 'UNKNOWN')})."
            ),
            "cards": [
                {
                    "type": "metrics",
                    "title": f"{dev.name} Connectivity Probe",
                    "items": [
                        {"label": "ICMP", "value": "ALIVE" if icmp_ok else "UNREACHABLE", "tone": "success" if icmp_ok else "danger"},
                        {"label": "SNMP", "value": "ONLINE" if snmp_ok else "FAIL", "tone": "success" if snmp_ok else "warning"},
                        {"label": "ICMP RTT", "value": f"{probe.get('icmp_latency_ms') or 0} ms", "tone": "neutral"},
                        {"label": "SNMP RTT", "value": f"{probe.get('snmp_latency_ms') or 0} ms", "tone": "neutral"},
                    ],
                }
            ],
        }, 200

    if action_id == "poll_now":
        if not has_permission(user, "network:read"):
            return {"success": False, "message": "Read permission required to trigger device poll."}, 403
        app_obj = current_app._get_current_object()
        res = Collector.poll_full_sync(app_obj, dev.id)
        ok = bool(res.get("success"))
        return {
            "success": True,
            "state": "healthy" if ok else "warning",
            "reply": f"On-demand poll for {dev.name}: {res.get('message', 'Completed')}.",
            "cards": [
                {
                    "type": "metrics",
                    "title": f"{dev.name} Poll Result",
                    "items": [
                        {"label": "Result", "value": "SUCCESS" if ok else "PARTIAL/FAIL", "tone": "success" if ok else "warning"},
                        {"label": "Latency", "value": f"{res.get('latency_ms', 0.0)} ms", "tone": "neutral"},
                    ],
                }
            ],
        }, 200

    if action_id == "config_backup":
        if not _is_write_authorized(user):
            return {"success": False, "message": "Write permission required to capture configuration snapshots."}, 403
        captured_by = getattr(user, "name", None) or getattr(user, "email", None) or "Admin"
        res = ConfigBackupManager.capture_and_store(device=dev, captured_by=captured_by)
        ok = bool(res.get("success"))
        _record_write_audit(
            device=dev,
            user=user,
            transport="ssh_cli",
            operation="orbi_config_backup",
            status="success" if ok else "failed",
            new_value=str(res.get("snapshot_id") or ""),
            error_message=None if ok else str(res.get("error") or res.get("message") or "Backup failed"),
        )
        return {
            "success": ok,
            "state": "healthy" if ok else "warning",
            "reply": (
                f"Captured running configuration snapshot for {dev.name}."
                if ok
                else f"Config backup for {dev.name} failed: {res.get('error') or res.get('message') or 'SSH unavailable'}."
            ),
            "cards": [],
        }, (200 if ok else 502)

    # onu_reboot: strict write_privilege_enabled + audit log
    if not _is_write_authorized(user):
        return {"success": False, "message": "Write permission required for ONU reboot."}, 403

    if not getattr(dev, "write_privilege_enabled", False):
        _record_write_audit(
            device=dev,
            user=user,
            transport="snmp_set",
            operation="orbi_onu_reboot",
            status="blocked",
            new_value=str(onu_id or ""),
            error_message="write_privilege_enabled is False on parent OLT",
        )
        return {
            "success": False,
            "message": f"Write privilege is disabled on {dev.name}. Enable guarded RW privilege on the OLT first.",
        }, 403

    if not onu_id:
        return {"success": False, "message": "onu_id is required for onu_reboot."}, 400

    onu = OLTOnu.query.filter_by(id=int(onu_id), olt_id=dev.id).first()
    if not onu:
        return {"success": False, "message": "Target ONU not found on this OLT."}, 404

    pon_num = 1
    if onu.pon_port_id:
        pon_row = db.session.get(OLTPonPort, onu.pon_port_id)
        if pon_row and pon_row.port_id:
            pon_num = int(pon_row.port_id)
    onu_idx = int(onu.onu_index or 1)

    adapter = get_vendor_adapter(dev)
    if not hasattr(adapter, "reboot_onu"):
        _record_write_audit(
            device=dev,
            user=user,
            transport="snmp_set",
            operation="orbi_onu_reboot",
            status="blocked",
            new_value=onu.serial_number,
            error_message="ONU reboot unsupported by vendor adapter",
        )
        return {"success": False, "message": f"ONU reboot is not supported for {dev.vendor or 'this'} adapter."}, 400

    res = adapter.reboot_onu(pon_id=pon_num, onu_id=onu_idx)
    ok = bool(res.get("success"))
    _record_write_audit(
        device=dev,
        user=user,
        transport="snmp_set",
        operation="orbi_onu_reboot",
        status="success" if ok else "failed",
        new_value=onu.serial_number,
        error_message=None if ok else str(res.get("message") or "ONU reboot failed"),
    )
    return {
        "success": ok,
        "state": "healthy" if ok else "warning",
        "reply": res.get("message") or (f"Reboot dispatched for ONU {onu.serial_number}." if ok else "ONU reboot failed."),
        "cards": [],
    }, (200 if ok else 502)
