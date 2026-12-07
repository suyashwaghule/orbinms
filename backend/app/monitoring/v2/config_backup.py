"""Live device running-configuration backup via Paramiko SSH with SHA-256 & unified diffing."""

import difflib
import hashlib
import logging
from datetime import datetime
from typing import Any, Dict, Optional

import paramiko

from ... import db
from ...models_network import DeviceConfigSnapshot, NetworkDevice

logger = logging.getLogger("orbinms.monitoring.config_backup")


def resolve_backup_command(device: NetworkDevice, override_command: Optional[str] = None) -> str:
    """Select the vendor-appropriate CLI command to dump running configuration."""
    if override_command and override_command.strip():
        return override_command.strip()

    vendor = (getattr(device, "vendor", "") or "").lower()
    dtype = (getattr(device, "device_type", "") or "").lower()
    if "mikrotik" in vendor or "ccr" in dtype or "router" in dtype:
        return "/export terse"
    if "server" in dtype or "linux" in vendor or "ubuntu" in vendor or "debian" in vendor:
        return "ip -br addr; ip route; ss -tulnp"
    if "huawei" in vendor:
        return "display current-configuration"
    return "show running-config"


def compute_unified_diff(old_text: str, new_text: str, from_label: str = "previous", to_label: str = "current") -> str:
    """Return a unified diff between two configuration snapshots."""
    lines = difflib.unified_diff(
        (old_text or "").splitlines(keepends=True),
        (new_text or "").splitlines(keepends=True),
        fromfile=from_label,
        tofile=to_label,
        n=3,
    )
    return "".join(lines)


class ConfigBackupManager:
    """Executes SSH configuration dumps over Paramiko and persists diffed snapshots."""

    @classmethod
    def pull_ssh_config(
        cls,
        device: NetworkDevice,
        command: Optional[str] = None,
        timeout: float = 15.0,
        ssh_client_factory=None,
    ) -> Dict[str, Any]:
        """Connect to device via Paramiko SSH and capture running configuration output."""
        cmd = resolve_backup_command(device, command)
        host = device.ip_address
        port = int(getattr(device, "ssh_port", None) or getattr(device, "management_port", None) or 22)
        username = getattr(device, "ssh_username", None) or "admin"
        password = getattr(device, "ssh_password", None) or ""

        client = ssh_client_factory() if ssh_client_factory else paramiko.SSHClient()
        if not ssh_client_factory:
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

        try:
            client.connect(
                hostname=host,
                port=port,
                username=username,
                password=password,
                timeout=timeout,
                banner_timeout=timeout,
                auth_timeout=timeout,
                look_for_keys=False,
                allow_agent=False,
            )
            _, stdout, stderr = client.exec_command(cmd, timeout=timeout)
            out_bytes = stdout.read()
            err_bytes = stderr.read()
            cfg_text = out_bytes.decode("utf-8", errors="replace").strip()
            err_text = err_bytes.decode("utf-8", errors="replace").strip()

            if not cfg_text and err_text:
                return {
                    "success": False,
                    "command": cmd,
                    "error": err_text[:500],
                }

            return {
                "success": True,
                "command": cmd,
                "config_text": cfg_text,
                "error": err_text[:500] if err_text else None,
            }
        except Exception as exc:
            logger.warning("[ConfigBackup] SSH backup failed for %s (%s:%s): %s", device.name, host, port, exc)
            return {
                "success": False,
                "command": cmd,
                "error": str(exc)[:500],
            }
        finally:
            try:
                client.close()
            except Exception:
                pass

    @classmethod
    def capture_and_store(
        cls,
        device: NetworkDevice,
        captured_by: str = "system",
        command: Optional[str] = None,
        timeout: float = 15.0,
        ssh_client_factory=None,
        session=None,
    ) -> Dict[str, Any]:
        """Pull live SSH config, diff against latest snapshot, and store DeviceConfigSnapshot."""
        db_sess = session or db.session
        pull_res = cls.pull_ssh_config(
            device=device,
            command=command,
            timeout=timeout,
            ssh_client_factory=ssh_client_factory,
        )
        if not pull_res.get("success"):
            fail_snap = DeviceConfigSnapshot(
                device_id=device.id,
                vendor=device.vendor,
                transport="ssh",
                command_used=pull_res.get("command"),
                config_text="",
                sha256_hash=hashlib.sha256(b"").hexdigest(),
                line_count=0,
                byte_size=0,
                diff_from_prev="",
                has_changes=False,
                status="FAILED",
                error_message=pull_res.get("error") or "SSH capture failed",
                captured_by=captured_by,
                created_at=datetime.utcnow(),
            )
            db_sess.add(fail_snap)
            db_sess.commit()
            return {"success": False, "snapshot": fail_snap.to_dict(include_config=True), "error": fail_snap.error_message}

        cfg_text = pull_res.get("config_text", "")
        sha = hashlib.sha256(cfg_text.encode("utf-8")).hexdigest()

        prev_snap = (
            db_sess.query(DeviceConfigSnapshot)
            .filter_by(device_id=device.id, status="SUCCESS")
            .order_by(DeviceConfigSnapshot.created_at.desc(), DeviceConfigSnapshot.id.desc())
            .first()
        )
        if prev_snap:
            has_changes = prev_snap.sha256_hash != sha
            diff_text = (
                compute_unified_diff(
                    prev_snap.config_text,
                    cfg_text,
                    from_label=f"rev-{prev_snap.sha256_hash[:8]}",
                    to_label=f"rev-{sha[:8]}",
                )
                if has_changes
                else ""
            )
        else:
            has_changes = True
            diff_text = compute_unified_diff("", cfg_text, from_label="empty", to_label=f"rev-{sha[:8]}")

        snap = DeviceConfigSnapshot(
            device_id=device.id,
            vendor=device.vendor,
            transport="ssh",
            command_used=pull_res.get("command"),
            config_text=cfg_text,
            sha256_hash=sha,
            line_count=len(cfg_text.splitlines()) if cfg_text else 0,
            byte_size=len(cfg_text.encode("utf-8")),
            diff_from_prev=diff_text,
            has_changes=has_changes,
            status="SUCCESS",
            captured_by=captured_by,
            created_at=datetime.utcnow(),
        )
        db_sess.add(snap)
        device.config_revision = sha[:12]
        db_sess.commit()
        return {"success": True, "snapshot": snap.to_dict(include_config=True), "has_changes": has_changes}
