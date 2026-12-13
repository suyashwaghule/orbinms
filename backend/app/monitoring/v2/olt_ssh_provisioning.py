"""OLT-Only Interactive SSH Provisioning Engine for OrbiNMS.

Provides multi-vendor CLI dialect rendering, dry-run preview, interactive Paramiko PTY
execution (with enable escalation, pager suppression, confirmation handling, and error
detection), DB reconciliation for ONUs, and immutable DeviceWriteAuditLog auditing.
"""

import logging
import re
import time
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

import paramiko

from ... import db
from ...models_network import DeviceWriteAuditLog, NetworkDevice, OLTAuditLog, OLTOnu, OLTPonPort
from .vendors import detect_vendor_profile

logger = logging.getLogger("orbinms.monitoring.olt_ssh_provisioning")

_PROMPT_RE = re.compile(r"(?m)([A-Za-z0-9_.\-/():]+(?:\([^\n\r)]+\))?\s*[>#$])\s*$")
_PASSWORD_RE = re.compile(r"(?i)(password|passwd)\s*:\s*$")
_CONFIRM_RE = re.compile(r"(?i)(\[y/n\]|\(y/n\)|\[yes/no\]|confirm\?|continue\?|overwrite\?)\s*:?\s*$")
_MORE_RE = re.compile(r"(?i)(--\s*more\s*--|----\s*more\s*----|press any key to continue)")

_CLI_ERROR_PATTERNS = (
    re.compile(r"(?im)^\s*%\s*(unknown|invalid|incomplete|ambiguous|error)"),
    re.compile(r"(?im)^\s*(error|failure|failed)\s*:"),
    re.compile(r"(?im)syntax error"),
    re.compile(r"(?im)command not found"),
    re.compile(r"(?im)too many parameters|unknown command|unrecognized command"),
    re.compile(r"(?im)permission denied|authorization failed"),
)


OLT_SSH_DIALECTS: Dict[str, Dict[str, Any]] = {
    "syrotech": {
        "vendor": "SyROtech",
        "enable_cmd": "enable",
        "pager_disable_cmds": ["terminal length 0"],
        "save_cmds": ["write"],
        "autofind_cmds": ["show gpon onu uncfg", "show epon onu-authen-list"],
        "templates": {
            "vlan_setup": [
                "configure terminal",
                "vlan {vlan_id}",
                "name {vlan_name}",
                "exit",
                "interface {uplink_port}",
                "switchport mode trunk",
                "switchport trunk vlan-allowed add {vlan_id}",
                "exit",
                "exit",
            ],
            "onu_authorize": [
                "configure terminal",
                "interface gpon {pon_slot}/{pon_port}",
                "onu {onu_index} type {onu_type} sn {serial_number}",
                "onu {onu_index} profile line {line_profile} srv {srv_profile}",
                "exit",
                "exit",
            ],
            "onu_deprovision": [
                "configure terminal",
                "interface gpon {pon_slot}/{pon_port}",
                "no onu {onu_index}",
                "exit",
                "exit",
            ],
        },
    },
    "huawei": {
        "vendor": "Huawei",
        "enable_cmd": "enable",
        "pager_disable_cmds": ["scroll"],
        "save_cmds": ["save"],
        "autofind_cmds": ["display ont autofind all"],
        "templates": {
            "vlan_setup": [
                "config",
                "vlan {vlan_id} smart",
                "port vlan {vlan_id} {uplink_port}",
                "quit",
            ],
            "onu_authorize": [
                "config",
                "interface gpon {pon_slot}",
                "ont add {pon_port} {onu_index} sn-auth {serial_number} omci ont-lineprofile-name {line_profile} ont-srvprofile-name {srv_profile}",
                "quit",
                "service-port vlan {vlan_id} gpon {pon_slot}/{pon_port} ont {onu_index} gemport 1 multi-service user-vlan {vlan_id}",
                "quit",
            ],
            "onu_deprovision": [
                "config",
                "undo service-port port {pon_slot}/{pon_port} ont {onu_index}",
                "interface gpon {pon_slot}",
                "ont delete {pon_port} {onu_index}",
                "quit",
                "quit",
            ],
        },
    },
    "zte": {
        "vendor": "ZTE",
        "enable_cmd": "enable",
        "pager_disable_cmds": ["terminal length 0"],
        "save_cmds": ["write"],
        "autofind_cmds": ["show gpon onu uncfg"],
        "templates": {
            "vlan_setup": [
                "configure terminal",
                "vlan {vlan_id}",
                "name {vlan_name}",
                "exit",
                "interface {uplink_port}",
                "switchport mode trunk",
                "switchport vlan {vlan_id} tag",
                "exit",
                "exit",
            ],
            "onu_authorize": [
                "configure terminal",
                "interface gpon-olt_{pon_slot}/{pon_port}",
                "onu {onu_index} type {onu_type} sn {serial_number}",
                "exit",
                "interface gpon-onu_{pon_slot}/{pon_port}:{onu_index}",
                "service-port 1 vport 1 user-vlan {vlan_id} vlan {vlan_id}",
                "exit",
                "exit",
            ],
            "onu_deprovision": [
                "configure terminal",
                "interface gpon-olt_{pon_slot}/{pon_port}",
                "no onu {onu_index}",
                "exit",
                "exit",
            ],
        },
    },
    "bdcom": {
        "vendor": "BDCOM",
        "enable_cmd": "enable",
        "pager_disable_cmds": ["terminal length 0"],
        "save_cmds": ["write all"],
        "autofind_cmds": ["show gpon onu-information", "show epon active-onu"],
        "templates": {
            "vlan_setup": [
                "config",
                "vlan {vlan_id}",
                "name {vlan_name}",
                "exit",
                "interface {uplink_port}",
                "switchport mode trunk",
                "switchport trunk vlan-allowed add {vlan_id}",
                "exit",
                "exit",
            ],
            "onu_authorize": [
                "config",
                "interface gpon 0/{pon_port}",
                "gpon bind-onuid sn {serial_number}",
                "exit",
                "exit",
            ],
            "onu_deprovision": [
                "config",
                "interface gpon 0/{pon_port}",
                "no gpon bind-onuid {onu_index}",
                "exit",
                "exit",
            ],
        },
    },
    "vsol": {
        "vendor": "V-SOL",
        "enable_cmd": "enable",
        "pager_disable_cmds": ["terminal length 0"],
        "save_cmds": ["write"],
        "autofind_cmds": ["show onu auto-find"],
        "templates": {
            "vlan_setup": [
                "configure terminal",
                "vlan {vlan_id}",
                "exit",
                "interface {uplink_port}",
                "switchport mode trunk",
                "switchport trunk vlan {vlan_id}",
                "exit",
                "exit",
            ],
            "onu_authorize": [
                "configure terminal",
                "interface gpon 0/{pon_port}",
                "onu add {onu_index} profile {line_profile} sn {serial_number}",
                "exit",
                "exit",
            ],
            "onu_deprovision": [
                "configure terminal",
                "interface gpon 0/{pon_port}",
                "no onu {onu_index}",
                "exit",
                "exit",
            ],
        },
    },
    "cdata": {
        "vendor": "C-Data",
        "enable_cmd": "enable",
        "pager_disable_cmds": ["terminal length 0"],
        "save_cmds": ["save"],
        "autofind_cmds": ["show ont autofind all"],
        "templates": {
            "vlan_setup": [
                "configure terminal",
                "vlan {vlan_id}",
                "exit",
                "interface {uplink_port}",
                "port trunk allow-pass vlan {vlan_id}",
                "exit",
                "exit",
            ],
            "onu_authorize": [
                "configure terminal",
                "interface gpon {pon_slot}/0",
                "ont add {pon_port} {onu_index} sn-auth {serial_number} ont-lineprofile-id 1 ont-srvprofile-id 1",
                "exit",
                "exit",
            ],
            "onu_deprovision": [
                "configure terminal",
                "interface gpon {pon_slot}/0",
                "ont delete {pon_port} {onu_index}",
                "exit",
                "exit",
            ],
        },
    },
    "generic": {
        "vendor": "Generic OLT",
        "enable_cmd": "enable",
        "pager_disable_cmds": ["terminal length 0"],
        "save_cmds": ["write"],
        "autofind_cmds": ["show gpon onu uncfg"],
        "templates": {
            "vlan_setup": [
                "configure terminal",
                "vlan {vlan_id}",
                "name {vlan_name}",
                "exit",
                "exit",
            ],
            "onu_authorize": [
                "configure terminal",
                "interface gpon {pon_slot}/{pon_port}",
                "onu {onu_index} type {onu_type} sn {serial_number}",
                "exit",
                "exit",
            ],
            "onu_deprovision": [
                "configure terminal",
                "interface gpon {pon_slot}/{pon_port}",
                "no onu {onu_index}",
                "exit",
                "exit",
            ],
        },
    },
}

VALID_OLT_SSH_ACTIONS = frozenset({
    "test_connection",
    "show_autofind",
    "vlan_setup",
    "onu_authorize",
    "onu_deprovision",
    "save_config",
    "custom_cli",
})

MUTATING_OLT_SSH_ACTIONS = frozenset({
    "vlan_setup",
    "onu_authorize",
    "onu_deprovision",
    "save_config",
    "custom_cli",
})


def _sanitize_token(value: Any, fallback: str = "", allow_slash: bool = True) -> str:
    """Strip control characters and newlines from CLI template parameters."""
    raw = str(value if value is not None else fallback).strip()
    raw = raw.replace("\r", "").replace("\n", "").replace("\x00", "")
    pattern = r"[^A-Za-z0-9_.\-/: ]" if allow_slash else r"[^A-Za-z0-9_.\-: ]"
    cleaned = re.sub(pattern, "", raw)
    return cleaned or fallback


def resolve_olt_dialect(olt: NetworkDevice) -> Tuple[str, Dict[str, Any]]:
    """Resolve the OLT SSH CLI dialect from vendor/device_type/capabilities."""
    caps = getattr(olt, "capabilities", None) or {}
    profile = detect_vendor_profile(
        vendor=getattr(olt, "vendor", None),
        device_type=getattr(olt, "device_type", None),
        sys_object_id=caps.get("sys_object_id") if isinstance(caps, dict) else None,
    )
    key = (profile or {}).get("key", "generic")
    if key in OLT_SSH_DIALECTS:
        return key, OLT_SSH_DIALECTS[key]
    return "generic", OLT_SSH_DIALECTS["generic"]


def build_olt_ssh_commands(
    olt: NetworkDevice,
    action: str,
    params: Optional[Dict[str, Any]] = None,
    save_config: bool = False,
) -> Dict[str, Any]:
    """Render vendor-specific OLT CLI commands for the requested provisioning action."""
    if action not in VALID_OLT_SSH_ACTIONS:
        raise ValueError(f"Unsupported OLT SSH action '{action}'. Valid: {sorted(VALID_OLT_SSH_ACTIONS)}")

    dialect_key, dialect = resolve_olt_dialect(olt)
    p = params or {}

    if action == "test_connection":
        cmds: List[str] = []
    elif action == "show_autofind":
        cmds = list(dialect.get("autofind_cmds") or ["show gpon onu uncfg"])
    elif action == "save_config":
        cmds = list(dialect.get("save_cmds") or ["write"])
    elif action == "custom_cli":
        raw_lines = p.get("commands")
        if isinstance(raw_lines, str):
            raw_lines = raw_lines.splitlines()
        if not isinstance(raw_lines, list):
            raise ValueError("commands (list or newline-separated string) is required for custom_cli")
        cmds = [
            line.replace("\r", "").replace("\x00", "").strip()
            for line in raw_lines
            if str(line).strip()
        ]
        if not cmds:
            raise ValueError("At least one non-empty CLI command is required for custom_cli")
    else:
        templates = (dialect.get("templates") or {}).get(action)
        if not templates:
            raise ValueError(f"Dialect '{dialect_key}' has no template for action '{action}'")

        pon_slot = int(p.get("pon_slot", 0) or 0)
        pon_port = int(p.get("pon_port", 1) or 1)
        onu_index = int(p.get("onu_index", 1) or 1)
        vlan_id = int(p.get("vlan_id", 100) or 100)
        if not (1 <= vlan_id <= 4094):
            raise ValueError("vlan_id must be between 1 and 4094")

        ctx = {
            "pon_slot": pon_slot,
            "pon_port": pon_port,
            "onu_index": onu_index,
            "serial_number": _sanitize_token(p.get("serial_number"), "", allow_slash=False).upper(),
            "vlan_id": vlan_id,
            "vlan_name": _sanitize_token(p.get("vlan_name"), f"VLAN_{vlan_id}", allow_slash=False),
            "uplink_port": _sanitize_token(p.get("uplink_port"), "ge 0/1"),
            "line_profile": _sanitize_token(p.get("line_profile"), "default", allow_slash=False),
            "srv_profile": _sanitize_token(p.get("srv_profile"), "default", allow_slash=False),
            "onu_type": _sanitize_token(p.get("onu_type"), "ALL" if dialect_key != "zte" else "ZTE-F660", allow_slash=False),
        }
        if action == "onu_authorize" and not ctx["serial_number"]:
            raise ValueError("serial_number is required for onu_authorize")
        cmds = [tpl.format(**ctx) for tpl in templates]

    if save_config and action in ("vlan_setup", "onu_authorize", "onu_deprovision", "custom_cli"):
        for sc in dialect.get("save_cmds") or []:
            if sc not in cmds:
                cmds.append(sc)

    return {
        "dialect": dialect_key,
        "vendor": dialect["vendor"],
        "enable_cmd": dialect.get("enable_cmd"),
        "pager_disable_cmds": list(dialect.get("pager_disable_cmds") or []),
        "commands": cmds,
    }


def _detect_cli_error(output: str) -> Optional[str]:
    """Return matching error line if OLT CLI output indicates a command failure."""
    for line in (output or "").splitlines():
        for pat in _CLI_ERROR_PATTERNS:
            if pat.search(line):
                return line.strip()[:240]
    return None


class OltSshExecutor:
    """Executes CLI command sequences on an OLT via Paramiko interactive PTY shell."""

    @staticmethod
    def _read_until_prompt(
        channel: Any,
        timeout: float = 8.0,
        auto_confirm: bool = True,
    ) -> str:
        """Read channel output until a CLI prompt, password prompt, or timeout occurs."""
        buf = ""
        deadline = time.monotonic() + timeout
        idle_ticks = 0
        while time.monotonic() < deadline:
            if channel.recv_ready():
                chunk = channel.recv(8192).decode("utf-8", errors="replace")
                buf += chunk
                idle_ticks = 0
                tail = buf[-160:]
                if _MORE_RE.search(tail):
                    channel.send(" ")
                    continue
                if auto_confirm and _CONFIRM_RE.search(tail):
                    channel.send("y\n")
                    continue
                if _PASSWORD_RE.search(tail) or _PROMPT_RE.search(tail):
                    break
            else:
                if buf and (_PROMPT_RE.search(buf[-160:]) or _PASSWORD_RE.search(buf[-160:])):
                    break
                idle_ticks += 1
                if buf and idle_ticks >= 12:
                    break
                time.sleep(0.05)
        return buf

    @classmethod
    def run_commands(
        cls,
        olt: NetworkDevice,
        commands: List[str],
        enable_cmd: Optional[str] = "enable",
        pager_disable_cmds: Optional[List[str]] = None,
        timeout: float = 15.0,
        ssh_port_override: Optional[int] = None,
        ssh_client_factory: Optional[Callable[[], Any]] = None,
    ) -> Dict[str, Any]:
        """Connect to OLT over SSH and run commands via interactive PTY (with exec fallback)."""
        host = olt.ip_address
        port = int(ssh_port_override or getattr(olt, "ssh_port", None) or 22)
        username = getattr(olt, "ssh_username", None) or "admin"
        password = getattr(olt, "ssh_password", None) or ""
        enable_password = getattr(olt, "ssh_enable_password", None) or password

        client = ssh_client_factory() if ssh_client_factory else paramiko.SSHClient()
        if hasattr(client, "set_missing_host_key_policy"):
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

        transcript: List[Dict[str, str]] = []
        raw_chunks: List[str] = []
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

            # Prefer interactive PTY shell because real OLTs reject multi-line exec_command
            if hasattr(client, "invoke_shell"):
                channel = client.invoke_shell(term="vt100", width=200, height=60)
                channel.settimeout(timeout)
                banner = cls._read_until_prompt(channel, timeout=min(timeout, 6.0))
                if banner:
                    raw_chunks.append(banner)

                # Privilege escalation if landed in user-exec '>' prompt
                if enable_cmd and banner.rstrip().endswith(">"):
                    channel.send(f"{enable_cmd}\n")
                    esc_out = cls._read_until_prompt(channel, timeout=min(timeout, 5.0))
                    raw_chunks.append(esc_out)
                    if _PASSWORD_RE.search(esc_out[-120:]):
                        channel.send(f"{enable_password}\n")
                        pw_out = cls._read_until_prompt(channel, timeout=min(timeout, 5.0))
                        raw_chunks.append(pw_out)

                for pcmd in pager_disable_cmds or []:
                    channel.send(f"{pcmd}\n")
                    p_out = cls._read_until_prompt(channel, timeout=min(timeout, 4.0))
                    raw_chunks.append(p_out)

                for cmd in commands:
                    channel.send(f"{cmd}\n")
                    out = cls._read_until_prompt(channel, timeout=min(timeout, 8.0))
                    raw_chunks.append(out)
                    transcript.append({"command": cmd, "output": out.strip()})
                    err_line = _detect_cli_error(out)
                    if err_line:
                        return {
                            "success": False,
                            "mode": "pty_shell",
                            "host": host,
                            "port": port,
                            "error": f"OLT CLI rejected command '{cmd}': {err_line}",
                            "transcript": transcript,
                            "output": "\n".join(raw_chunks).strip(),
                        }

                return {
                    "success": True,
                    "mode": "pty_shell",
                    "host": host,
                    "port": port,
                    "transcript": transcript,
                    "output": "\n".join(raw_chunks).strip(),
                }

            # Fallback for non-PTY SSH mocks or constrained servers
            joined = "\n".join(commands) if commands else "show version"
            _, stdout, stderr = client.exec_command(joined, timeout=timeout)
            out_s = stdout.read().decode("utf-8", errors="replace").strip()
            err_s = stderr.read().decode("utf-8", errors="replace").strip()
            combined = out_s or err_s
            err_line = _detect_cli_error(combined)
            if err_line:
                return {
                    "success": False,
                    "mode": "exec_command",
                    "host": host,
                    "port": port,
                    "error": err_line,
                    "transcript": [{"command": joined, "output": combined}],
                    "output": combined,
                }
            return {
                "success": True,
                "mode": "exec_command",
                "host": host,
                "port": port,
                "transcript": [{"command": joined, "output": combined}],
                "output": combined or "SSH connection verified",
            }
        except Exception as exc:
            logger.warning("[OltSshProvisioner] SSH failed on %s (%s:%s): %s", olt.name, host, port, exc)
            return {
                "success": False,
                "mode": "ssh",
                "host": host,
                "port": port,
                "error": str(exc),
                "transcript": transcript,
                "output": "\n".join(raw_chunks).strip(),
            }
        finally:
            try:
                client.close()
            except Exception:
                pass


class OltSshProvisioner:
    """High-level OLT-only SSH provisioning workflow with dry-run, audit logs, and DB sync."""

    @classmethod
    def execute(
        cls,
        olt: NetworkDevice,
        action: str,
        params: Optional[Dict[str, Any]] = None,
        dry_run: bool = False,
        save_config: bool = False,
        operator_id: Optional[int] = None,
        operator_name: str = "Operator",
        timeout: float = 15.0,
        ssh_port_override: Optional[int] = None,
        ssh_client_factory: Optional[Callable[[], Any]] = None,
    ) -> Dict[str, Any]:
        """Preview or execute an OLT-only SSH provisioning action with full audit trail."""
        p = dict(params or {})

        # Auto-allocate onu_index from DB if omitted during onu_authorize
        if action == "onu_authorize" and p.get("onu_index") in (None, ""):
            pon_slot = int(p.get("pon_slot", 0) or 0)
            pon_port = int(p.get("pon_port", 1) or 1)
            pon_obj = OLTPonPort.query.filter_by(olt_id=olt.id, port_id=pon_port).first()
            existing_indices = set()
            if pon_obj:
                existing_indices = {
                    int(o.onu_index)
                    for o in OLTOnu.query.filter_by(olt_id=olt.id, pon_port_id=pon_obj.id, is_deleted=False).all()
                    if o.onu_index is not None
                }
            idx = 1
            while idx in existing_indices:
                idx += 1
            p["onu_index"] = idx
            p.setdefault("pon_slot", pon_slot)

        try:
            rendered = build_olt_ssh_commands(olt, action=action, params=p, save_config=save_config)
        except ValueError as exc:
            return {"success": False, "error": str(exc), "status_code": 400}

        commands = rendered["commands"]
        cmd_preview = "\n".join(commands) if commands else f"[{action}]"

        def _write_audit(status_str: str, err_msg: Optional[str] = None) -> DeviceWriteAuditLog:
            entry = DeviceWriteAuditLog(
                device_id=olt.id,
                device_name=olt.name,
                device_ip=olt.ip_address,
                user_id=operator_id,
                user_name=operator_name,
                transport="ssh_cli",
                operation=f"olt_ssh_{action}",
                target_oid=f"ssh://{olt.ip_address}:{int(ssh_port_override or getattr(olt, 'ssh_port', None) or 22)}",
                mib_symbol=rendered["dialect"],
                value_type="cli_commands",
                old_value=None,
                new_value=cmd_preview,
                status=status_str,
                error_message=err_msg,
            )
            db.session.add(entry)
            db.session.commit()
            return entry

        if dry_run:
            audit = _write_audit("dry_run")
            return {
                "success": True,
                "dry_run": True,
                "action": action,
                "dialect": rendered["dialect"],
                "vendor": rendered["vendor"],
                "commands": commands,
                "resolved_params": p,
                "audit_id": audit.id,
            }

        if action in MUTATING_OLT_SSH_ACTIONS and not getattr(olt, "write_privilege_enabled", False):
            audit = _write_audit("blocked", err_msg="Write privilege disabled on OLT")
            return {
                "success": False,
                "status_code": 403,
                "error": "Write privilege is disabled on this OLT. Enable write privilege before executing SSH provisioning.",
                "dialect": rendered["dialect"],
                "commands": commands,
                "audit_id": audit.id,
            }

        exec_res = OltSshExecutor.run_commands(
            olt=olt,
            commands=commands,
            enable_cmd=rendered["enable_cmd"],
            pager_disable_cmds=rendered["pager_disable_cmds"],
            timeout=timeout,
            ssh_port_override=ssh_port_override,
            ssh_client_factory=ssh_client_factory,
        )

        if not exec_res.get("success"):
            audit = _write_audit("failed", err_msg=exec_res.get("error"))
            return {
                "success": False,
                "status_code": 502,
                "action": action,
                "dialect": rendered["dialect"],
                "vendor": rendered["vendor"],
                "commands": commands,
                "error": exec_res.get("error") or "SSH command execution failed",
                "output": exec_res.get("output", ""),
                "transcript": exec_res.get("transcript", []),
                "audit_id": audit.id,
            }

        # Reconcile OLTOnu inventory in DB after successful SSH provisioning
        reconciled_onu = None
        if action == "onu_authorize":
            reconciled_onu = cls._sync_authorized_onu(olt, p, rendered["dialect"], operator_name)
        elif action == "onu_deprovision":
            reconciled_onu = cls._sync_deprovisioned_onu(olt, p)

        if action in MUTATING_OLT_SSH_ACTIONS:
            db.session.add(
                OLTAuditLog(
                    user_id=operator_id,
                    user_name=operator_name,
                    action=f"OLT SSH {action}",
                    olt_id=olt.id,
                    details=f"Executed {len(commands)} SSH CLI cmd(s) on {olt.name} ({rendered['dialect']}): {cmd_preview[:300]}",
                )
            )
            db.session.commit()

        audit = _write_audit("success")
        return {
            "success": True,
            "dry_run": False,
            "action": action,
            "dialect": rendered["dialect"],
            "vendor": rendered["vendor"],
            "mode": exec_res.get("mode"),
            "commands": commands,
            "output": exec_res.get("output", ""),
            "transcript": exec_res.get("transcript", []),
            "onu": reconciled_onu,
            "audit_id": audit.id,
        }

    @staticmethod
    def _sync_authorized_onu(
        olt: NetworkDevice,
        p: Dict[str, Any],
        dialect_key: str,
        operator_name: str,
    ) -> Optional[Dict[str, Any]]:
        pon_slot = int(p.get("pon_slot", 0) or 0)
        pon_port = int(p.get("pon_port", 1) or 1)
        onu_index = int(p.get("onu_index", 1) or 1)
        vlan_id = int(p.get("vlan_id", 100) or 100)
        sn = _sanitize_token(p.get("serial_number"), "", allow_slash=False).upper()
        if not sn:
            return None

        pon_obj = OLTPonPort.query.filter_by(olt_id=olt.id, port_id=pon_port).first()
        if not pon_obj:
            pon_obj = OLTPonPort(
                olt_id=olt.id,
                slot_id=pon_slot,
                port_id=pon_port,
                name=f"GPON 0/{pon_slot}/{pon_port}",
                admin_status="up",
                oper_status="up",
            )
            db.session.add(pon_obj)
            db.session.flush()

        onu = OLTOnu.query.filter_by(olt_id=olt.id, serial_number=sn, is_deleted=False).first()
        if not onu:
            onu = OLTOnu(
                olt_id=olt.id,
                pon_port_id=pon_obj.id,
                onu_index=onu_index,
                serial_number=sn,
                status="ONLINE",
            )
            db.session.add(onu)
        onu.pon_port_id = pon_obj.id
        onu.onu_index = onu_index
        onu.vlan_id = vlan_id
        onu.service_profile_id = str(p.get("srv_profile") or "default")
        if p.get("customer_name"):
            onu.customer_name = str(p["customer_name"]).strip()
        if p.get("plan_name"):
            onu.plan_name = str(p["plan_name"]).strip()
        onu.lifecycle_status = "ACTIVE"
        onu.updated_by = operator_name
        db.session.commit()
        return onu.to_dict()

    @staticmethod
    def _sync_deprovisioned_onu(olt: NetworkDevice, p: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        pon_port = int(p.get("pon_port", 1) or 1)
        onu_index = int(p.get("onu_index", 1) or 1)
        pon_obj = OLTPonPort.query.filter_by(olt_id=olt.id, port_id=pon_port).first()
        if not pon_obj:
            return None
        onu = OLTOnu.query.filter_by(
            olt_id=olt.id,
            pon_port_id=pon_obj.id,
            onu_index=onu_index,
            is_deleted=False,
        ).first()
        if not onu:
            return None
        onu.is_deleted = True
        onu.deleted_at = datetime.utcnow()
        onu.lifecycle_status = "DEPROVISIONED"
        onu.status = "OFFLINE"
        db.session.commit()
        return {"id": onu.id, "serial_number": onu.serial_number, "onu_index": onu.onu_index, "deprovisioned": True}
