"""MIB-Catalog-Backed Multi-Vendor SNMP Device Classifier for OrbiNMS."""

import re
from typing import Any, Dict, Optional

from .mib_catalog import mib_catalog
from .snmp_client import SNMPClient, SNMPv3Config, decode_telecom_string

CATEGORY_PORTAL_MAP = {
    "olt": "/portals/network/olt-details.html",
    "switch": "/portals/network/switches.html",
    "router": "/portals/network/routers.html",
    "firewall": "/portals/network/firewalls.html",
    "wireless": "/portals/network/wireless.html",
    "power": "/portals/network/power-ups.html",
    "server": "/portals/network/servers.html",
    "other": "/portals/network/switches.html",
}

_FIREWALL_PENS = frozenset({12356, 25461, 2620, 3224, 15983, 21067, 8741})
_WIRELESS_PENS = frozenset({41112, 25053, 14525, 161, 17713, 43356, 14823})
_POWER_PENS = frozenset({318, 534, 476, 705, 935, 13400, 4555, 1887})
_OLT_PENS = frozenset({3902, 50224, 3320, 37950, 17409, 34592, 6066, 6321})
_SERVER_PENS = frozenset({8072, 2021, 6574, 24681, 6876, 232, 674, 311})


def classify_snmp_identity(
    sys_object_id: str = "",
    sys_descr: str = "",
    extra_probes: Optional[Dict[str, bool]] = None,
) -> Dict[str, Any]:
    """Infer canonical vendor, PEN, category, device_type, and portal URL from SNMP fingerprints."""
    clean_oid = (sys_object_id or "").strip().lstrip(".")
    descr = (sys_descr or "").strip()
    descr_l = descr.lower()
    probes = extra_probes or {}

    ent = mib_catalog.resolve_enterprise(clean_oid) if clean_oid else None
    pen = ent.get("pen") if ent else None
    vendor = (ent.get("vendor") or "Generic").strip() if ent else "Generic"
    if vendor != "Generic":
        vendor = vendor.replace("-", " ").title() if vendor.islower() else vendor

    # Refine vendor from sysDescr if sysObjectID didn't resolve cleanly
    vendor_hints = (
        ("mikrotik", "MikroTik"),
        ("routeros", "MikroTik"),
        ("cisco", "Cisco"),
        ("juniper", "Juniper"),
        ("junos", "Juniper"),
        ("arista", "Arista"),
        ("huawei", "Huawei"),
        ("fortigate", "Fortinet"),
        ("fortios", "Fortinet"),
        ("palo alto", "Palo Alto"),
        ("pan-os", "Palo Alto"),
        ("check point", "Check Point"),
        ("ubiquiti", "Ubiquiti"),
        ("unifi", "Ubiquiti"),
        ("airmax", "Ubiquiti"),
        ("cambium", "Cambium"),
        ("apc", "APC"),
        ("eaton", "Eaton"),
        ("synology", "Synology"),
        ("qnap", "QNAP"),
        ("vmware", "VMware"),
        ("syrotech", "SyROtech"),
        ("v-sol", "V-SOL"),
        ("vsol", "V-SOL"),
        ("bdcom", "BDCOM"),
        ("zte", "ZTE"),
        ("teltonika", "Teltonika"),
        ("linux", "Linux"),
    )
    if vendor in ("Generic", "Net Snmp", "Ucdavis", "Ucd"):
        for kw, v_name in vendor_hints:
            if kw in descr_l:
                vendor = v_name
                break

    category = "other"
    device_type = "generic"
    confidence = 0.5

    if probes.get("has_ups_mib") or pen in _POWER_PENS or any(k in descr_l for k in ("smart-ups", "symmetra", "eaton", "pdu", "liebert", "ups ")):
        category, device_type, confidence = "power", "power_ups", 0.92
    elif any(k in descr_l for k in ("gpon", "epon", "olt", "c300", "c320", "ma560", "ma580", "v1600", "p3310", "sy-gpon", "sy-epon")) or pen in _OLT_PENS:
        category, device_type, confidence = "olt", "olt", 0.90
    elif pen in _FIREWALL_PENS or any(k in descr_l for k in ("fortigate", "fortios", "palo alto", "pan-os", "asa ", "firepower", "ftd", "checkpoint", "sophos", "pfsense", "opnsense")):
        category, device_type, confidence = "firewall", "firewall", 0.92
    elif pen in _WIRELESS_PENS or any(k in descr_l for k in ("unifi", "uap", "airmax", "nanobeam", "powerbeam", "rocket", "cambium", "epmp", "ruckus", "wlc", "wireless")):
        category, device_type, confidence = "wireless", "wireless", 0.88
    elif "mikrotik" in descr_l or "routeros" in descr_l or pen == 14988:
        if any(k in descr_l for k in ("ccr", "rb", "chr", "router")):
            category, device_type, confidence = "router", ("mikrotik_ccr" if "ccr" in descr_l else "router"), 0.90
        elif "swos" in descr_l or "crs" in descr_l or "css" in descr_l:
            category, device_type, confidence = "switch", "switch", 0.88
        else:
            category, device_type, confidence = "router", "router", 0.78
    elif probes.get("has_bgp_mib") or any(k in descr_l for k in ("ios-xr", "ios xe", "ios-xe", "asr", "isr", "mx204", "mx480", "mx960", "ne40", "ne8000", "vyos", "sr os", "router")):
        category, device_type, confidence = "router", "router", 0.86
    elif any(k in descr_l for k in ("catalyst", "nexus", "eos", "procurve", "aruba", "switch", "c2960", "c9200", "c9300", "ex2300", "ex4300", "dgs-")):
        category, device_type, confidence = "switch", "switch", 0.86
    elif probes.get("has_host_resources") or pen in _SERVER_PENS or any(k in descr_l for k in ("linux", "ubuntu", "debian", "centos", "red hat", "windows", "esxi", "synology", "qnap", "proxmox", "truenas")):
        category, device_type, confidence = "server", "server", 0.84
    elif ent:
        confidence = 0.65

    return {
        "vendor": vendor,
        "pen": pen,
        "enterprise_symbol": ent.get("symbol") if ent else None,
        "sys_object_id": clean_oid,
        "sys_descr": descr[:200],
        "category": category,
        "device_type": device_type,
        "target_portal": CATEGORY_PORTAL_MAP.get(category, "/portals/network/switches.html"),
        "confidence": confidence,
    }


def probe_and_classify_host(
    ip_address: str,
    community: str = "public",
    port: int = 161,
    v3_config: Optional[SNMPv3Config] = None,
) -> Dict[str, Any]:
    """Query SNMPv2-MIB system scalars plus lightweight MIB capability probes and classify host."""
    client = SNMPClient(default_community=community, default_port=port, default_timeout=2.0, default_retries=1)
    vals = client.get_multiple(
        ip_address,
        community=community,
        oids=[
            "1.3.6.1.2.1.1.1.0",  # sysDescr
            "1.3.6.1.2.1.1.2.0",  # sysObjectID
            "1.3.6.1.2.1.1.5.0",  # sysName
            "1.3.6.1.2.1.33.1.2.1.0",  # upsBatteryStatus
            "1.3.6.1.2.1.15.1.0",  # bgpVersion
            "1.3.6.1.2.1.25.1.1.0",  # hrSystemUptime
        ],
        port=port,
        v3_config=v3_config,
    )
    sys_descr = decode_telecom_string(vals.get("1.3.6.1.2.1.1.1.0")) or ""
    sys_oid = str(vals.get("1.3.6.1.2.1.1.2.0") or "").strip().lstrip(".")
    sys_name = decode_telecom_string(vals.get("1.3.6.1.2.1.1.5.0")) or ""
    probes = {
        "has_ups_mib": vals.get("1.3.6.1.2.1.33.1.2.1.0") is not None,
        "has_bgp_mib": vals.get("1.3.6.1.2.1.15.1.0") is not None,
        "has_host_resources": vals.get("1.3.6.1.2.1.25.1.1.0") is not None,
    }
    cls = classify_snmp_identity(sys_object_id=sys_oid, sys_descr=sys_descr, extra_probes=probes)
    cls["sys_name"] = sys_name
    cls["snmp_reachable"] = bool(sys_descr or sys_oid or sys_name)
    return cls
