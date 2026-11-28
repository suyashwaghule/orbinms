"""
Joitex IVM Monitoring Engine V2 - Vendor Adapters
=================================================
SyROtech dedicated OLT monitoring adapter factory.
All OLT monitoring is authoritatively and exclusively powered by SyrotechAdapter.
"""

from typing import Any, Optional
from .base import BaseAdapter
from .generic import GenericAdapter
from .syrotech import SyrotechAdapter
from .switch import SwitchAdapter
from ..snmp_client import SNMPClient

ADAPTER_REGISTRY = {
    'syrotech': SyrotechAdapter,
    'switch': SwitchAdapter,
    'generic': GenericAdapter
}

def get_vendor_adapter(device: Any, snmp_client: Optional[SNMPClient] = None) -> BaseAdapter:
    """Instantiate appropriate adapter for target network device.

    Architecture Rule:
    - All OLT monitoring (GPON / EPON) is exclusively and authoritatively powered by SyrotechAdapter.
    - Standard network switches utilize SwitchAdapter for multi-vendor RFC 2863 IF-MIB, RFC 1493 Bridge MIB,
      and vendor-specific hardware health heuristics without requiring compiled MIB files.
    """
    d_type = (getattr(device, 'device_type', '') or '').strip().lower()

    # Network switches use specialized multi-vendor SwitchAdapter
    if d_type == 'switch':
        return SwitchAdapter(device, snmp_client)

    # All OLT modules (olt, gpon_olt, epon_olt) strictly use SyrotechAdapter
    return SyrotechAdapter(device, snmp_client)

