"""OrbiNMS Monitoring Engine V2 - Multi-Vendor Adapter Factory."""

from typing import Any, Optional

from .base import BaseAdapter
from .generic import GenericAdapter
from .profile_adapter import DeclarativeOltAdapter, MikroTikRouterOSAdapter
from .profiles import VENDOR_PROFILES, detect_vendor_profile, list_vendor_profiles
from .switch import SwitchAdapter
from .syrotech import SyrotechAdapter
from ..snmp_client import SNMPClient

ADAPTER_REGISTRY = {
    "syrotech": SyrotechAdapter,
    "declarative_olt": DeclarativeOltAdapter,
    "mikrotik": MikroTikRouterOSAdapter,
    "switch": SwitchAdapter,
    "generic": GenericAdapter,
}


def get_vendor_adapter(device: Any, snmp_client: Optional[SNMPClient] = None) -> BaseAdapter:
    """Instantiate the matching vendor adapter using device vendor, device_type, and sysObjectID."""
    d_type = (getattr(device, "device_type", "") or "").strip().lower()
    vendor = (getattr(device, "vendor", "") or "").strip()
    caps = getattr(device, "capabilities", None)
    sys_oid = caps.get("sys_object_id") if isinstance(caps, dict) else None

    if "mikrotik" in d_type or "ccr" in d_type or "mikrotik" in vendor.lower():
        return MikroTikRouterOSAdapter(device, snmp_client)

    if d_type == "switch":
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
    "GenericAdapter",
    "MikroTikRouterOSAdapter",
    "SwitchAdapter",
    "SyrotechAdapter",
    "detect_vendor_profile",
    "get_vendor_adapter",
    "list_vendor_profiles",
]
