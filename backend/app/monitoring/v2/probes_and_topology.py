"""Synthetic Probes (HTTP/TCP/DNS/TLS Expiry) & LLDP/CDP L2/L3 Topology Discovery."""

import logging
import socket
import ssl
import time
from datetime import datetime
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

import requests

from app import db
from app.models_network import NetworkDevice, SyntheticProbe, TopologyLink
from .snmp_client import SNMPClient

logger = logging.getLogger("orbinms.monitoring.probes_topology")

OID_LLDP_REM_SYSNAME = "1.0.8802.1.1.2.1.4.1.1.9"
OID_LLDP_REM_PORT_DESC = "1.0.8802.1.1.2.1.4.1.1.8"
OID_CDP_CACHE_DEVICE_ID = "1.3.6.1.4.1.9.9.23.1.2.1.1.6"
OID_CDP_CACHE_DEVICE_PORT = "1.3.6.1.4.1.9.9.23.1.2.1.1.7"


def _parse_host_port(target: str, default_port: int = 443):
    t = target.strip()
    if "://" in t:
        u = urlparse(t)
        return u.hostname or t, u.port or (443 if u.scheme == "https" else 80)
    if ":" in t and not t.startswith("["):
        host, port_s = t.rsplit(":", 1)
        if port_s.isdigit():
            return host, int(port_s)
    return t, default_port


def execute_synthetic_probe(probe: SyntheticProbe, commit: bool = True) -> Dict[str, Any]:
    """Run an active HTTP, TCP, DNS, or TLS certificate expiry check and update SyntheticProbe."""
    ptype = (probe.probe_type or "http").strip().lower()
    target = (probe.target or "").strip()
    t0 = time.monotonic()
    status = "DOWN"
    error = ""
    tls_days: Optional[int] = None

    try:
        if ptype == "http":
            url = target if "://" in target else f"https://{target}"
            resp = requests.get(url, timeout=5.0, allow_redirects=True)
            expected = int(probe.expected_status or 200)
            if resp.status_code == expected:
                status = "UP"
            else:
                error = f"HTTP {resp.status_code} != expected {expected}"
                status = "DOWN"
        elif ptype == "tcp":
            host, port = _parse_host_port(target, default_port=80)
            with socket.create_connection((host, port), timeout=3.0):
                status = "UP"
        elif ptype == "dns":
            host, _ = _parse_host_port(target, default_port=53)
            infos = socket.getaddrinfo(host, None)
            if infos:
                status = "UP"
            else:
                error = "Empty DNS resolution"
        elif ptype == "tls":
            host, port = _parse_host_port(target, default_port=443)
            ctx = ssl.create_default_context()
            with socket.create_connection((host, port), timeout=4.0) as raw:
                with ctx.wrap_socket(raw, server_hostname=host) as tls_sock:
                    cert = tls_sock.getpeercert()
            not_after = cert.get("notAfter")
            if not_after:
                exp_dt = datetime.strptime(not_after, "%b %d %H:%M:%S %Y %Z")
                tls_days = (exp_dt - datetime.utcnow()).days
                warn_days = int(probe.tls_warn_days or 14)
                status = "WARNING" if tls_days <= warn_days else ("DOWN" if tls_days < 0 else "UP")
                if tls_days <= warn_days:
                    error = f"TLS certificate expires in {tls_days} days"
            else:
                status = "UP"
        else:
            error = f"Unsupported probe type: {ptype}"
    except Exception as exc:
        status = "DOWN"
        error = str(exc)[:280]

    latency_ms = round((time.monotonic() - t0) * 1000.0, 2)
    probe.last_status = status
    probe.last_latency_ms = latency_ms
    probe.tls_days_remaining = tls_days
    probe.last_error = error
    probe.last_checked_at = datetime.utcnow()
    if commit:
        db.session.commit()
    return probe.to_dict()


def discover_device_topology(
    device: NetworkDevice,
    snmp_client: Optional[SNMPClient] = None,
    commit: bool = True,
) -> List[Dict[str, Any]]:
    """
    Walk LLDP-MIB and CISCO-CDP-MIB on device, correlate discovered neighbor sysNames
    to existing NetworkDevice rows, and persist TopologyLink records.
    """
    client = snmp_client or SNMPClient(
        default_community=getattr(device, "snmp_community", "public") or "public",
        default_port=int(getattr(device, "snmp_port", 161) or 161),
    )
    comm = getattr(device, "snmp_community", "public") or "public"
    port = int(getattr(device, "snmp_port", 161) or 161)

    lldp_names = client.walk(device.ip_address, community=comm, base_oid=OID_LLDP_REM_SYSNAME, port=port, max_rows=256)
    lldp_ports = dict(client.walk(device.ip_address, community=comm, base_oid=OID_LLDP_REM_PORT_DESC, port=port, max_rows=256))

    discovered: List[Dict[str, str]] = []
    for oid_str, val in lldp_names:
        sysname = str(val or "").strip()
        if not sysname:
            continue
        suffix = oid_str.strip(".").replace(OID_LLDP_REM_SYSNAME + ".", "")
        parts = suffix.split(".")
        local_port = f"ifIndex/{parts[1]}" if len(parts) >= 2 else suffix
        rem_port_oid = f"{OID_LLDP_REM_PORT_DESC}.{suffix}"
        rem_port = str(lldp_ports.get(rem_port_oid, "") or "").strip()
        discovered.append({
            "protocol": "LLDP",
            "source_port": local_port,
            "target_port": rem_port,
            "target_sysname": sysname,
        })

    if not discovered:
        cdp_names = client.walk(device.ip_address, community=comm, base_oid=OID_CDP_CACHE_DEVICE_ID, port=port, max_rows=256)
        cdp_ports = dict(client.walk(device.ip_address, community=comm, base_oid=OID_CDP_CACHE_DEVICE_PORT, port=port, max_rows=256))
        for oid_str, val in cdp_names:
            sysname = str(val or "").strip()
            if not sysname:
                continue
            suffix = oid_str.strip(".").replace(OID_CDP_CACHE_DEVICE_ID + ".", "")
            rem_port = str(cdp_ports.get(f"{OID_CDP_CACHE_DEVICE_PORT}.{suffix}", "") or "").strip()
            discovered.append({
                "protocol": "CDP",
                "source_port": suffix.split(".")[0] if "." in suffix else suffix,
                "target_port": rem_port,
                "target_sysname": sysname,
            })

    all_devices = {d.name.lower(): d.id for d in NetworkDevice.query.filter_by(is_deleted=False).all()}
    saved: List[TopologyLink] = []
    for item in discovered:
        t_id = all_devices.get(item["target_sysname"].lower())
        existing = TopologyLink.query.filter_by(
            source_device_id=device.id,
            target_sysname=item["target_sysname"],
            source_port=item["source_port"],
            protocol=item["protocol"],
        ).first()
        if existing:
            existing.target_device_id = t_id
            existing.target_port = item["target_port"]
            existing.discovered_at = datetime.utcnow()
            saved.append(existing)
        else:
            lnk = TopologyLink(
                source_device_id=device.id,
                target_device_id=t_id,
                source_port=item["source_port"],
                target_port=item["target_port"],
                target_sysname=item["target_sysname"],
                protocol=item["protocol"],
            )
            db.session.add(lnk)
            saved.append(lnk)

    if commit:
        db.session.commit()
    return [s.to_dict() for s in saved]
