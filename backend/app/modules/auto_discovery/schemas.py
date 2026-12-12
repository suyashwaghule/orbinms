"""Input validation and schema coercion for Auto Discovery API endpoints."""

from typing import Any, Dict, List
from .discovery_utils import parse_target_specifications

ALLOWED_SCAN_METHODS = {'icmp', 'arp', 'tcp', 'snmp', 'lldp', 'cdp', 'bridge', 'routing'}
ALLOWED_SNMP_VERSIONS = {'v2c', 'v3', 'auto'}
ALLOWED_V3_AUTH = {'MD5', 'SHA', 'SHA224', 'SHA256', 'SHA384', 'SHA512', 'NONE'}
ALLOWED_V3_PRIV = {'DES', '3DES', 'AES', 'AES128', 'AES192', 'AES256', 'NONE'}
ALLOWED_V3_SEC = {'noAuthNoPriv', 'authNoPriv', 'authPriv'}


class ValidationError(ValueError):
    """Raised when incoming Auto Discovery request payload fails validation."""
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def validate_start_discovery_payload(data: Dict[str, Any], max_hosts: int = 2048) -> Dict[str, Any]:
    """Validate and normalize POST /api/auto-discovery/start payload."""
    if not isinstance(data, dict):
        raise ValidationError("JSON body is required")

    raw_targets = data.get('targets') or data.get('cidr') or data.get('ip_range') or data.get('subnets')
    try:
        expanded_ips, norm_targets = parse_target_specifications(raw_targets, max_total_hosts=max_hosts)
    except ValueError as exc:
        raise ValidationError(str(exc))

    name = str(data.get('name') or f"Scan {', '.join(norm_targets[:2])}").strip()[:150]
    snmp_version = str(data.get('snmp_version') or 'v2c').strip().lower()
    if snmp_version == '2c':
        snmp_version = 'v2c'
    if snmp_version == '3':
        snmp_version = 'v3'
    if snmp_version not in ALLOWED_SNMP_VERSIONS:
        raise ValidationError(f"Unsupported snmp_version '{snmp_version}'. Allowed: v2c, v3, auto")

    methods_raw = data.get('scan_methods') or ['icmp', 'arp', 'tcp', 'snmp', 'lldp', 'cdp', 'bridge', 'routing']
    if isinstance(methods_raw, str):
        methods_raw = [m.strip().lower() for m in methods_raw.split(',') if m.strip()]
    scan_methods = [str(m).strip().lower() for m in methods_raw if str(m).strip().lower() in ALLOWED_SCAN_METHODS]
    if not scan_methods:
        scan_methods = ['icmp', 'snmp']

    try:
        timeout_sec = max(0.5, min(15.0, float(data.get('timeout_sec', data.get('timeout', 2.0)) or 2.0)))
    except (TypeError, ValueError):
        raise ValidationError("timeout_sec must be numeric")

    try:
        retries = max(0, min(5, int(data.get('retries', 1) if data.get('retries') is not None else 1)))
    except (TypeError, ValueError):
        raise ValidationError("retries must be an integer between 0 and 5")

    try:
        max_concurrency = max(1, min(64, int(data.get('max_concurrency', 32) or 32)))
    except (TypeError, ValueError):
        raise ValidationError("max_concurrency must be between 1 and 64")

    sched_mins = data.get('schedule_interval_minutes')
    if sched_mins is not None and str(sched_mins).strip() != '':
        try:
            sched_mins = max(5, int(sched_mins))
        except (TypeError, ValueError):
            raise ValidationError("schedule_interval_minutes must be an integer >= 5")
    else:
        sched_mins = None

    cred_id = data.get('credential_id')
    if cred_id is not None and str(cred_id).strip() != '':
        try:
            cred_id = int(cred_id)
        except (TypeError, ValueError):
            raise ValidationError("credential_id must be an integer")
    else:
        cred_id = None

    return {
        'name': name,
        'targets': norm_targets,
        'expanded_ips': expanded_ips,
        'snmp_version': snmp_version,
        'credential_id': cred_id,
        'inline_community': str(data.get('community') or '').strip() or None,
        'scan_methods': scan_methods,
        'timeout_sec': timeout_sec,
        'retries': retries,
        'max_concurrency': max_concurrency,
        'schedule_cron': str(data.get('schedule_cron') or '').strip()[:64] or None,
        'schedule_interval_minutes': sched_mins,
        'auto_expand_subnets': bool(data.get('auto_expand_subnets', False)),
        'auto_import_policy': data.get('auto_import_policy') if isinstance(data.get('auto_import_policy'), dict) else {},
        'site': str(data.get('site') or '').strip()[:120] or None,
        'run_sync': bool(data.get('run_sync', False)),
    }


def validate_credential_payload(data: Dict[str, Any]) -> Dict[str, Any]:
    """Validate SNMPv2c / SNMPv3 credential creation payload."""
    if not isinstance(data, dict):
        raise ValidationError("JSON body is required")

    name = str(data.get('name') or '').strip()[:120]
    if not name:
        raise ValidationError("Credential profile name is required")

    ver = str(data.get('snmp_version') or 'v2c').strip().lower()
    if ver == '2c':
        ver = 'v2c'
    if ver == '3':
        ver = 'v3'
    if ver not in {'v2c', 'v3'}:
        raise ValidationError("snmp_version must be v2c or v3")

    try:
        snmp_port = max(1, min(65535, int(data.get('snmp_port', 161) or 161)))
    except (TypeError, ValueError):
        raise ValidationError("snmp_port must be 1-65535")

    if ver == 'v2c':
        comm = str(data.get('community') or '').strip()
        if not comm:
            raise ValidationError("SNMPv2c community string is required")
        return {
            'name': name,
            'description': str(data.get('description') or '').strip()[:255],
            'snmp_version': 'v2c',
            'snmp_port': snmp_port,
            'community': comm,
            'is_default': bool(data.get('is_default', False)),
        }

    v3_user = str(data.get('v3_username') or '').strip()[:120]
    if not v3_user:
        raise ValidationError("v3_username is required for SNMPv3 credentials")
    sec_level = str(data.get('v3_sec_level') or 'authPriv').strip()
    if sec_level not in ALLOWED_V3_SEC:
        raise ValidationError(f"v3_sec_level must be one of {sorted(ALLOWED_V3_SEC)}")

    auth_proto = str(data.get('v3_auth_proto') or 'SHA256').strip().upper()
    if auth_proto not in ALLOWED_V3_AUTH:
        raise ValidationError(f"Unsupported v3_auth_proto '{auth_proto}'")
    priv_proto = str(data.get('v3_priv_proto') or 'AES128').strip().upper()
    if priv_proto not in ALLOWED_V3_PRIV:
        raise ValidationError(f"Unsupported v3_priv_proto '{priv_proto}'")

    auth_pw = str(data.get('v3_auth_password') or '').strip() or None
    priv_pw = str(data.get('v3_priv_password') or '').strip() or None
    if sec_level in ('authNoPriv', 'authPriv') and (not auth_pw or len(auth_pw) < 8):
        raise ValidationError("SNMPv3 authentication password must be at least 8 characters")
    if sec_level == 'authPriv' and (not priv_pw or len(priv_pw) < 8):
        raise ValidationError("SNMPv3 privacy password must be at least 8 characters")

    return {
        'name': name,
        'description': str(data.get('description') or '').strip()[:255],
        'snmp_version': 'v3',
        'snmp_port': snmp_port,
        'v3_username': v3_user,
        'v3_sec_level': sec_level,
        'v3_auth_proto': auth_proto,
        'v3_auth_password': auth_pw,
        'v3_priv_proto': priv_proto,
        'v3_priv_password': priv_pw,
        'v3_context_name': str(data.get('v3_context_name') or '').strip()[:100],
        'is_default': bool(data.get('is_default', False)),
    }


def validate_subnet_payload(data: Dict[str, Any]) -> Dict[str, Any]:
    """Validate authorized subnet creation/update payload."""
    if not isinstance(data, dict):
        raise ValidationError("JSON body is required")
    cidr = str(data.get('cidr') or '').strip()
    if not cidr:
        raise ValidationError("cidr is required")
    _, norm = parse_target_specifications(cidr if '/' in cidr else f"{cidr}/32", max_total_hosts=4096)
    return {
        'cidr': norm[0],
        'name': str(data.get('name') or norm[0]).strip()[:120],
        'site': str(data.get('site') or '').strip()[:120] or None,
        'is_authorized': bool(data.get('is_authorized', True)),
        'auto_expand': bool(data.get('auto_expand', False)),
        'max_hosts': max(1, min(4096, int(data.get('max_hosts', 1024) or 1024))),
        'credential_id': int(data['credential_id']) if data.get('credential_id') else None,
    }


def validate_bulk_import_payload(data: Dict[str, Any]) -> Dict[str, Any]:
    """Validate POST /api/auto-discovery/devices/import-bulk payload."""
    if not isinstance(data, dict):
        raise ValidationError("JSON body is required")
    raw_ids = data.get('device_ids') or []
    if not isinstance(raw_ids, list) or not raw_ids:
        raise ValidationError("device_ids must be a non-empty array")
    ids: List[int] = []
    for item in raw_ids:
        try:
            ids.append(int(item))
        except (TypeError, ValueError):
            raise ValidationError(f"Invalid device id '{item}'")
    return {
        'device_ids': ids,
        'is_monitored': bool(data.get('is_monitored', True)),
        'monitoring_interval': max(15, min(3600, int(data.get('monitoring_interval', 60) or 60))),
        'site': str(data.get('site') or '').strip()[:100] or None,
    }
