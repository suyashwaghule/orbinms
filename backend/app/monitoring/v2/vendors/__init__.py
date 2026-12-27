"""OrbiNMS Monitoring Engine V2 - Multi-Vendor Adapter Factory."""

from typing import Any, Optional

from .base import BaseAdapter
from .firewall import FirewallAdapter
from .generic import GenericAdapter
from .power import PowerUpsAdapter
from .profile_adapter import DeclarativeOltAdapter, MikroTikRouterOSAdapter
from .profiles import VENDOR_PROFILES, detect_vendor_profile, get_device_support_status, list_vendor_profiles
from .router import RouterAdapter
from .server import ServerStorageAdapter
from .switch import SwitchAdapter
from .syrotech import SyrotechAdapter
from .wireless import WirelessAdapter
from ..snmp_client import SNMPClient

ADAPTER_REGISTRY = {
    "syrotech": SyrotechAdapter,
    "declarative_olt": DeclarativeOltAdapter,
    "mikrotik": MikroTikRouterOSAdapter,
    "router": RouterAdapter,
    "firewall": FirewallAdapter,
    "wireless": WirelessAdapter,
    "power": PowerUpsAdapter,
    "server": ServerStorageAdapter,
    "switch": SwitchAdapter,
    "generic": GenericAdapter,
}


def get_vendor_adapter(device: Any, snmp_client: Optional[SNMPClient] = None) -> BaseAdapter:
    """Instantiate the matching vendor adapter using device vendor, device_type, and sysObjectID."""
    d_type = (getattr(device, "device_type", "") or "").strip().lower()
    d_cat = (getattr(device, "device_category", "") or "").strip().lower()
    vendor = (getattr(device, "vendor", "") or "").strip()
    caps = getattr(device, "capabilities", None)
    sys_oid = caps.get("sys_object_id") if isinstance(caps, dict) else None

    if d_type == "mikrotik_ccr":
        return MikroTikRouterOSAdapter(device, snmp_client)

    if d_type in ("router", "core_router", "edge_router", "bras") or d_cat == "router":
        return RouterAdapter(device, snmp_client)

    if d_type in ("firewall", "fw", "utm", "ngfw", "vpn_concentrator") or d_cat == "firewall":
        return FirewallAdapter(device, snmp_client)

    if d_type in ("wireless", "ap", "wifi", "ptp", "ptmp", "wlc", "radio") or d_cat == "wireless":
        return WirelessAdapter(device, snmp_client)

    if d_type in ("ups", "pdu", "power", "power_ups") or d_cat in ("power", "power_ups", "ups"):
        return PowerUpsAdapter(device, snmp_client)

    if d_type in ("server", "nas", "storage", "hypervisor", "esxi", "vm_host") or d_cat in ("server", "storage"):
        return ServerStorageAdapter(device, snmp_client)

    if "mikrotik" in d_type or "ccr" in d_type or "mikrotik" in vendor.lower():
        return MikroTikRouterOSAdapter(device, snmp_client)

    if d_type == "switch" or d_cat == "switch":
        return SwitchAdapter(device, snmp_client)

    profile = detect_vendor_profile(vendor=vendor, device_type=d_type, sys_object_id=sys_oid)
    adapter_name = profile.get("adapter")
    if adapter_name == "DeclarativeOltAdapter":
        return DeclarativeOltAdapter(device, snmp_client, profile=profile)
    if adapter_name == "MikroTikRouterOSAdapter":
        return MikroTikRouterOSAdapter(device, snmp_client)
    if adapter_name == "SwitchAdapter":
        return SwitchAdapter(device, snmp_client)
    if d_type in ("server", "service", "generic"):
        return GenericAdapter(device, snmp_client)
    return SyrotechAdapter(device, snmp_client)


__all__ = [
    "ADAPTER_REGISTRY",
    "VENDOR_PROFILES",
    "BaseAdapter",
    "DeclarativeOltAdapter",
    "FirewallAdapter",
    "GenericAdapter",
    "MikroTikRouterOSAdapter",
    "PowerUpsAdapter",
    "RouterAdapter",
    "ServerStorageAdapter",
    "SwitchAdapter",
    "SyrotechAdapter",
    "WirelessAdapter",
    "detect_vendor_profile",
    "get_device_support_status",
    "get_vendor_adapter",
    "list_vendor_profiles",
]
