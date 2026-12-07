"""Zero-Touch ONU Provisioning Engine (Multi-Vendor CLI over Paramiko SSH + SNMP + FreeRADIUS)."""

import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

import paramiko

from ... import db
from ...models_network import NetworkDevice, OLTAuditLog, OLTOnu, OLTPonPort
from ...services_radius import RADIUSProvisioningService
from .vendors import detect_vendor_profile, get_vendor_adapter

logger = logging.getLogger("orbinms.monitoring.onu_provisioning")


class ZeroTouchONUProvisioner:
    """Automates multi-vendor ONU onboarding across CLI SSH, SNMP authorization, and FreeRADIUS."""

    @classmethod
    def render_cli_commands(
        cls,
        profile: Dict[str, Any],
        pon_slot: int,
        pon_port: int,
        onu_index: int,
        serial_number: str,
        vlan_id: int = 100,
        line_profile: str = "default",
        srv_profile: str = "default",
    ) -> List[str]:
        templates = profile.get("cli_onu_provision") or [
            "configure terminal",
            "interface gpon {pon_slot}/{pon_port}",
            "onu {onu_index} type ALL sn {serial_number}",
            "exit",
        ]
        ctx = {
            "pon_slot": pon_slot,
            "pon_port": pon_port,
            "onu_index": onu_index,
            "serial_number": serial_number,
            "vlan_id": vlan_id,
            "line_profile": line_profile,
            "srv_profile": srv_profile,
        }
        return [tpl.format(**ctx) for tpl in templates]

    @classmethod
    def provision(
        cls,
        olt: NetworkDevice,
        serial_number: str,
        pon_port: int = 1,
        pon_slot: int = 0,
        onu_index: Optional[int] = None,
        vlan_id: int = 100,
        line_profile: str = "default",
        srv_profile: str = "default",
        customer_name: str = "",
        plan_name: str = "",
        transport: str = "ssh",
        radius_username: Optional[str] = None,
        radius_password: Optional[str] = None,
        download_mbps: int = 100,
        upload_mbps: int = 100,
        operator_name: str = "Admin",
        timeout: float = 15.0,
    ) -> Dict[str, Any]:
        sn_clean = (serial_number or "").strip().upper()
        if not sn_clean:
            return {"success": False, "error": "serial_number is required"}

        caps = getattr(olt, "capabilities", None) or {}
        profile = detect_vendor_profile(
            vendor=olt.vendor,
            device_type=olt.device_type,
            sys_object_id=caps.get("sys_object_id") if isinstance(caps, dict) else None,
        )

        # Ensure target PON port record exists
        pon_obj = OLTPonPort.query.filter_by(olt_id=olt.id, port_id=int(pon_port)).first()
        if not pon_obj:
            pon_obj = OLTPonPort(
                olt_id=olt.id,
                slot_id=int(pon_slot),
                port_id=int(pon_port),
                name=f"GPON 0/{pon_slot}/{pon_port}",
                admin_status="up",
                oper_status="up",
            )
            db.session.add(pon_obj)
            db.session.flush()

        # Allocate next free onu_index if omitted
        if onu_index is None:
            existing_indices = {
                int(o.onu_index)
                for o in OLTOnu.query.filter_by(olt_id=olt.id, pon_port_id=pon_obj.id, is_deleted=False).all()
                if o.onu_index is not None
            }
            idx = 1
            while idx in existing_indices:
                idx += 1
            onu_index = idx

        cmds = cls.render_cli_commands(
            profile=profile,
            pon_slot=int(pon_slot),
            pon_port=int(pon_port),
            onu_index=int(onu_index),
            serial_number=sn_clean,
            vlan_id=int(vlan_id),
            line_profile=line_profile,
            srv_profile=srv_profile,
        )

        cli_output = ""
        transport_used = (transport or "ssh").strip().lower()
        if transport_used == "snmp":
            adapter = get_vendor_adapter(olt)
            auth_res = adapter.authorize_onu(
                pon_id=int(pon_port),
                onu_id=int(onu_index),
                serial_number=sn_clean,
                profile=line_profile,
            )
            if not auth_res.get("success"):
                return {"success": False, "transport": "snmp", "commands": cmds, "error": auth_res.get("message")}
            cli_output = str(auth_res.get("message") or "SNMP authorization accepted")
        else:
            ssh_client = paramiko.SSHClient()
            ssh_client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            ssh_port = int(getattr(olt, "ssh_port", None) or getattr(olt, "management_port", None) or 22)
            username = getattr(olt, "ssh_username", None) or "admin"
            password = getattr(olt, "ssh_password", None) or ""
            try:
                ssh_client.connect(
                    hostname=olt.ip_address,
                    port=ssh_port,
                    username=username,
                    password=password,
                    timeout=timeout,
                    look_for_keys=False,
                    allow_agent=False,
                )
                joined = "\n".join(cmds)
                _, stdout, stderr = ssh_client.exec_command(joined, timeout=timeout)
                out_s = stdout.read().decode("utf-8", errors="replace").strip()
                err_s = stderr.read().decode("utf-8", errors="replace").strip()
                cli_output = out_s or err_s or "Executed CLI provisioning sequence"
            except Exception as exc:
                logger.warning("[ZeroTouchONU] SSH provisioning failed on %s for %s: %s", olt.name, sn_clean, exc)
                return {
                    "success": False,
                    "transport": "ssh",
                    "vendor_profile": profile["key"],
                    "commands": cmds,
                    "error": str(exc),
                }
            finally:
                try:
                    ssh_client.close()
                except Exception:
                    pass

        # Upsert OLTOnu record
        onu = OLTOnu.query.filter_by(olt_id=olt.id, serial_number=sn_clean, is_deleted=False).first()
        if not onu:
            onu = OLTOnu(
                olt_id=olt.id,
                pon_port_id=pon_obj.id,
                onu_index=int(onu_index),
                serial_number=sn_clean,
                status="ONLINE",
            )
            db.session.add(onu)
        onu.pon_port_id = pon_obj.id
        onu.onu_index = int(onu_index)
        onu.vlan_id = int(vlan_id)
        onu.service_profile_id = srv_profile
        onu.customer_name = customer_name or onu.customer_name
        onu.plan_name = plan_name or onu.plan_name
        onu.lifecycle_status = "ACTIVE"
        onu.updated_by = operator_name

        radius_result = None
        if radius_username:
            radius_result = RADIUSProvisioningService.provision_subscriber(
                username=radius_username,
                password=radius_password or sn_clean,
                plan_name=plan_name or f"VLAN{vlan_id}",
                download_speed_mbps=int(download_mbps),
                upload_speed_mbps=int(upload_mbps),
            )

        db.session.add(
            OLTAuditLog(
                user_name=operator_name,
                action="Zero-Touch ONU Provision",
                olt_id=olt.id,
                details=f"Provisioned {sn_clean} on PON {pon_port}:{onu_index} (VLAN {vlan_id}, vendor={profile['key']})",
            )
        )
        db.session.commit()

        return {
            "success": True,
            "vendor_profile": profile["key"],
            "transport": transport_used,
            "commands_executed": cmds,
            "cli_output": cli_output,
            "onu": onu.to_dict(),
            "radius": radius_result,
        }
