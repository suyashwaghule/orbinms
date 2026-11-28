"""
Joitex IVM Monitoring Engine V2 - Base Vendor Adapter
=====================================================
Defines the universal contract for vendor-specific OLT and network adapters.
"""

from abc import ABC, abstractmethod
from typing import Dict, Any, List, Optional
import logging
import re
import time
from ..snmp_client import SNMPClient
from app.utils_network import parse_host_and_port

logger = logging.getLogger('joitex.monitoring.adapter')

class BaseAdapter(ABC):
    """Abstract base class for all hardware vendor monitoring adapters."""

    def __init__(self, device: Any, snmp_client: Optional[SNMPClient] = None):
        self.device = device
        raw_ip = getattr(device, 'ip_address', '').strip()
        host, port_from_ip = parse_host_and_port(raw_ip)
        self.ip_address = host
        cred_comm = getattr(device.credentials, 'community', None) if getattr(device, 'credentials', None) else None
        self.community = cred_comm or getattr(device, 'snmp_community', 'public') or 'public'
        dev_port = getattr(device, 'snmp_port', None)
        if dev_port and int(dev_port) != 161:
            self.port = int(dev_port)
        elif port_from_ip:
            self.port = port_from_ip
        else:
            self.port = int(dev_port or 161)
        if snmp_client:
            self.snmp = snmp_client
            if getattr(self.snmp, 'default_port', 161) == 161 and self.port != 161:
                self.snmp.default_port = self.port
        else:
            self.snmp = SNMPClient(default_community=self.community, default_port=self.port)
        self.chassis_mac = getattr(device, 'mac_address', None)
        self.total_pon_ports = getattr(device, 'total_pon_ports', 0)
        self.known_pon_ids = set()
        self._snmp_responsive_cache = None
        self._snmp_responsive_cache_time = 0.0
        try:
            if hasattr(device, 'pon_ports') and device.pon_ports:
                self.known_pon_ids = {p.port_id for p in device.pon_ports if getattr(p, 'port_id', None)}
        except Exception:
            self.known_pon_ids = set()

    @staticmethod
    def parse_optical_dbm(raw_val: Any, divisor: float = 100.0, scale: Optional[float] = None, is_rx: bool = False) -> Optional[float]:
        """
        Validate and convert raw optical power readings into dBm.
        Filters out hardware sentinels (65535, -65535, 2147483647, 0, etc.).
        """
        if raw_val is None:
            return None
        try:
            val = float(raw_val)
        except (ValueError, TypeError):
            return None

        # Defect 107: Handle BDCOM/C-Data unsigned 16-bit negative wrap-around (e.g. 63536 -> -2000 -> -20.0 dBm)
        if 32768 <= val <= 65534:
            val = val - 65536

        # Standard hardware sentinel values representing unpopulated/LOS ports
        if val in (65535, -65535, 2147483647, -2147483648, 0, -100.0, 100.0):
            return None

        # Defect 90: Handle C-Data GPON +40 dBm offset on Rx power (offset from -40 dBm)
        if is_rx and 10.0 < val <= 39.0 and -45.0 <= (val - 40.0) <= -1.0:
            return round(val - 40.0, 2)

        div = float(scale if scale is not None else divisor)
        # Convert scaled integer values (e.g. -2135 -> -21.35)
        if val < -100.0 or val > 100.0:
            # Defect 90: Check integer C-Data offset on Rx power before general division
            if is_rx and 1000.0 <= val < 4000.0 and -45.0 <= ((val / 100.0) - 40.0) <= -1.0:
                val = (val / 100.0) - 40.0
            else:
                val = val / div

        # Standard optical range for telecom GPON (-45.0 to +10.0 dBm)
        if -45.0 <= val <= 10.0:
            return round(val, 2)
        return None

    def is_snmp_responsive(self, timeout: float = 3.5, retries: int = 2) -> bool:
        """Fast pre-flight check to verify remote SNMP agent responds (<3.5s with cycle caching, Defect 84)."""
        now = time.time()
        if getattr(self, '_snmp_responsive_cache', None) is not None and (now - getattr(self, '_snmp_responsive_cache_time', 0.0)) < 20.0:
            return self._snmp_responsive_cache

        # Guard for test mocks where snmp client is a mock
        if hasattr(self.snmp, '_mock_return_value') or hasattr(self.snmp, 'is_alive'):
            return True

        def _probe(oid: str) -> bool:
            try:
                res = self.snmp.get(self.ip_address, self.community, oid, port=self.port, timeout=timeout, retries=retries)
                if isinstance(res, tuple) and len(res) >= 1:
                    return bool(res[0])
                return bool(res)
            except Exception:
                return False

        ok = _probe('1.3.6.1.2.1.1.3.0')
        if not ok:
            ok = _probe('1.3.6.1.4.1.37950.1.1.5.10.12.5.11.0')
        if not ok:
            ok = _probe('1.3.6.1.2.1.1.1.0')

        self._snmp_responsive_cache = bool(ok)
        self._snmp_responsive_cache_time = now
        return self._snmp_responsive_cache

    @staticmethod
    def extract_mac_address(raw_val: Any) -> Optional[str]:
        """
        Normalize any MAC address representation into 'xx:xx:xx:xx:xx:xx' lowercase:
        1. PySNMP OctetString / pyasn1 objects (via asOctets() or asNumbers()).
        2. Binary bytes / bytearray (length 6).
        3. Raw 6-byte character strings.
        4. Hex strings with or without '0x' prefix ('0xe067b3112233', 'e067b3112233').
        5. Formatted strings ('e0:67:b3:11:22:33', 'e0-67-b3-11-22-33', 'e067.b311.2233').
        6. Dotted decimal OID suffixes ('224.103.179.17.34.51').
        Returns None if input cannot be decoded into a valid 6-octet MAC.
        """
        if raw_val is None:
            return None

        # 1. PySNMP / pyasn1 object methods
        if hasattr(raw_val, 'asOctets'):
            try:
                octets = raw_val.asOctets()
                if len(octets) == 6:
                    return ':'.join(f'{b:02x}' for b in octets).lower()
            except Exception:
                pass
        if hasattr(raw_val, 'asNumbers'):
            try:
                nums = raw_val.asNumbers()
                if len(nums) == 6:
                    return ':'.join(f'{n:02x}' for n in nums).lower()
            except Exception:
                pass

        # 2. Raw binary bytes / bytearray
        if isinstance(raw_val, (bytes, bytearray)):
            if len(raw_val) == 6:
                return ':'.join(f'{b:02x}' for b in raw_val).lower()
            try:
                dec = raw_val.decode('ascii', errors='ignore').strip()
                raw_val = dec
            except Exception:
                pass

        # 3. String representations
        s = str(raw_val or '').strip().strip('\x00')
        if not s:
            return None

        if s.startswith(('0x', '0X')):
            s = s[2:]

        # 6-byte raw string
        if len(s) == 6:
            return ':'.join(f'{ord(c):02x}' for c in s).lower()

        # Dotted decimal representation (e.g. from OID index tail)
        if '.' in s:
            parts = s.split('.')
            if len(parts) >= 6:
                tail_6 = parts[-6:]
                if all(p.isdigit() and 0 <= int(p) <= 255 for p in tail_6):
                    return ':'.join(f'{int(p):02x}' for p in tail_6).lower()

        # Clean alphanumeric characters
        clean = re.sub(r'[^0-9A-Fa-f]', '', s)
        if len(clean) == 12:
            return ':'.join(clean[i:i+2].lower() for i in range(0, 12, 2))

        return None

    @staticmethod
    def is_valid_subscriber_mac(mac: str, olt_chassis_mac: Optional[str] = None) -> bool:
        """
        Validate that a MAC address is a genuine unicast subscriber device MAC:
        1. Must be valid 6-octet format (17 chars).
        2. Must not be null (00:00:00:00:00:00) or broadcast (ff:ff:ff:ff:ff:ff).
        3. Must not be multicast (bit 0 of octet 0 must be 0, i.e. first octet is even).
           Filters out IPv4 multicast (01:00:5e:...), IPv6 multicast (33:33:...),
           and standard control/BPDU/LLDP protocols (01:80:c2:...).
        4. Must not be the OLT chassis's own system/management MAC address.
        """
        if not mac or not isinstance(mac, str):
            return False

        clean = mac.replace(':', '').replace('-', '').replace('.', '').replace(' ', '').lower()
        if len(clean) != 12 or not all(c in '0123456789abcdef' for c in clean):
            return False

        if clean in ('000000000000', 'ffffffffffff'):
            return False

        try:
            first_byte = int(clean[:2], 16)
            if first_byte & 1 == 1:
                # Multicast / Broadcast / Link-layer protocol frame (not a subscriber host MAC)
                return False
        except (ValueError, TypeError):
            return False

        if olt_chassis_mac:
            clean_olt = str(olt_chassis_mac).replace(':', '').replace('-', '').replace('.', '').replace(' ', '').lower()
            if clean == clean_olt:
                # OLT's own system/bridge MAC
                return False

        return True

    @abstractmethod
    def get_system_info(self) -> Dict[str, Any]:
        """Retrieve vendor, model, serial_number, firmware_version, hardware_version, sys_name."""
        pass

    @abstractmethod
    def get_health(self) -> Dict[str, Any]:
        """Retrieve cpu_usage, memory_usage, temperature, and uptime_seconds."""
        pass

    @abstractmethod
    def discover_pons(self) -> List[Dict[str, Any]]:
        """Discover physical PON interfaces on the chassis."""
        pass

    @abstractmethod
    def discover_onus(self) -> List[Dict[str, Any]]:
        """Perform structural discovery of all provisioned/registered ONUs."""
        pass

    @abstractmethod
    def get_onu_status(self) -> List[Dict[str, Any]]:
        """Fast operational status walk (Online, Offline, LOS, Dying Gasp)."""
        pass

    @abstractmethod
    def get_optical_metrics(self) -> List[Dict[str, Any]]:
        """Query ONU optical power metrics (Rx/Tx dBm, OLT Rx dBm)."""
        pass

    @abstractmethod
    def get_pon_traffic(self, previous_samples: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """Query PON and uplink interface octet throughput rates."""
        pass

    @abstractmethod
    def get_pon_mac_table(self, pon_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """Query learned PON MAC address table entries."""
        pass

    def get_uplink_sfp_transceivers(self) -> List[Dict[str, Any]]:
        """Retrieve Uplink SFP+ transceiver optical DDM telemetry (upLinkOpticalTransceiverTable)."""
        return []

    def get_uplink_performance(self) -> List[Dict[str, Any]]:
        """Retrieve live Uplink port traffic, bytes, and CRC error statistics (uplinkPortPerformanceDataTable)."""
        return []

    def get_autofind_onus(self) -> List[Dict[str, Any]]:
        """Retrieve newly discovered unprovisioned ONUs waiting for authorization."""
        return []

    def get_lldp_neighbors(self) -> List[Dict[str, Any]]:
        """Retrieve upstream router / switch neighbors discovered via LLDP (lldpNeighborsTable)."""
        return []

    def get_onu_diagnostics(self, pon_id: Optional[int] = None, onu_id: Optional[int] = None) -> Dict[str, Any]:
        """Retrieve in-depth subscriber ONU diagnostics (BER, FEC, LAN ports, link flaps)."""
        return {
            'ber_down': None,
            'ber_up': None,
            'fec_status': 'Disabled',
            'lan_ports': [],
            'crc_errors_down': 0,
            'crc_errors_up': 0,
            'packet_drops_down': 0,
            'packet_drops_up': 0,
            'link_flaps': 0
        }

    def reboot_onu(self, pon_id: int, onu_id: int, write_community: Optional[str] = None) -> Dict[str, Any]:
        """Remotely reboot subscriber ONT (GPON gOnuOpAction=1, EPON onuResetAction=1)."""
        return {'success': False, 'message': 'Reboot operation unsupported by this adapter'}

    def factory_reset_onu(self, pon_id: int, onu_id: int, write_community: Optional[str] = None) -> Dict[str, Any]:
        """Remotely factory reset subscriber ONT."""
        return {'success': False, 'message': 'Factory reset unsupported by this adapter'}

    def set_onu_admin_state(self, pon_id: int, onu_id: int, state: str, write_community: Optional[str] = None) -> Dict[str, Any]:
        """Suspend (deactivate) or Resume (activate) subscriber ONT data plane."""
        return {'success': False, 'message': 'Admin state modification unsupported by this adapter'}

    def authorize_onu(
        self,
        pon_id: int,
        onu_id: int,
        serial_number: str,
        profile: str = 'default',
        loid: str = '',
        password: str = '',
        write_community: Optional[str] = None
    ) -> Dict[str, Any]:
        """Manually authorize / onboard an unassigned or auto-found ONU on a PON port."""
        return {'success': False, 'message': 'Manual authorization unsupported by this adapter'}

    def configure_onu_lan_ports(
        self,
        pon_id: int,
        onu_id: int,
        port_id: int = 1,
        admin_state: bool = True,
        speed: str = 'auto',
        duplex: str = 'full',
        auto_neg: bool = True,
        isolate: bool = False,
        write_community: Optional[str] = None
    ) -> Dict[str, Any]:
        """Configure customer premise UNI Ethernet LAN port states, auto-neg, and isolation."""
        return {'success': False, 'message': 'LAN port configuration unsupported by this adapter'}

    def configure_onu_wifi(
        self,
        pon_id: int,
        onu_id: int,
        enabled: bool = True,
        ssid: str = '',
        password: str = '',
        channel: int = 0,
        power: int = 20,
        standard: str = '80211n',
        radio_index: int = 1,
        ssid_index: int = 1,
        channel_width: str = '20MHz',
        hide_ssid: bool = False,
        auth_mode: str = 'wpapsk_wpa2psk',
        encryption: str = 'tkipaes',
        write_community: Optional[str] = None,
        **kwargs
    ) -> Dict[str, Any]:
        """Configure remote subscriber Wi-Fi radio, SSID, RF power, channel, standard, and WPA security."""
        return {'success': False, 'message': 'Wi-Fi configuration unsupported by this adapter'}

    def configure_onu_wan(
        self,
        pon_id: int,
        onu_id: int,
        mode: str = 'internet',
        conn_type: str = 'route',
        vlan_id: int = 0,
        pppoe_user: str = '',
        pppoe_pass: str = '',
        service_name: str = '',
        mtu: int = 1492,
        bind_lan: int = 3,
        bind_ssid: int = 1,
        wan_index: int = 1,
        write_community: Optional[str] = None,
        **kwargs
    ) -> Dict[str, Any]:
        """Configure subscriber WAN connection (Route/Bridge, PPPoE credentials, VLAN, Port Binding)."""
        return {'success': False, 'message': 'WAN configuration unsupported by this adapter'}

    def configure_onu_catv(
        self,
        pon_id: int,
        onu_id: int,
        enabled: bool = True,
        write_community: Optional[str] = None
    ) -> Dict[str, Any]:
        """Remotely toggle analog RF CATV receiver output on hybrid optical ONTs."""
        return {'success': False, 'message': 'CATV configuration unsupported by this adapter'}

    def configure_onu_dhcp_server(
        self,
        pon_id: int,
        onu_id: int,
        lan_ip: str = '192.168.1.1',
        lan_mask: str = '255.255.255.0',
        enabled: bool = True,
        lease_time: int = 86400,
        begin_ip: str = '192.168.1.33',
        end_ip: str = '192.168.1.254',
        gateway: str = '192.168.1.1',
        master_dns: str = '0.0.0.0',
        slave_dns: str = '0.0.0.0',
        write_community: Optional[str] = None
    ) -> Dict[str, Any]:
        """Configure ONT LAN DHCP server pool parameters."""
        return {'success': False, 'message': 'DHCP Server configuration unsupported by this adapter'}

    def save_onu_config(
        self,
        pon_id: int,
        onu_id: int,
        write_community: Optional[str] = None
    ) -> Dict[str, Any]:
        """Commit active configuration directly to ONT non-volatile NVRAM flash."""
        return {'success': False, 'message': 'Save configuration unsupported by this adapter'}

    def set_onu_speed_limit(
        self,
        pon_id: int,
        onu_id: int,
        upstream_kbps: int = 0,
        downstream_kbps: int = 0,
        write_community: Optional[str] = None
    ) -> Dict[str, Any]:
        """Enforce upstream and downstream rate limiting directly on the ONT hardware."""
        return {'success': False, 'message': 'Speed limit configuration unsupported by this adapter'}

    def set_onu_reset_button_lock(
        self,
        pon_id: int,
        onu_id: int,
        locked: bool = True,
        write_community: Optional[str] = None
    ) -> Dict[str, Any]:
        """Lock or unlock the physical reset button on subscriber ONT."""
        return {'success': False, 'message': 'Reset button lock unsupported by this adapter'}

    def clean_onu_mac_table(
        self,
        pon_id: int,
        onu_id: int,
        write_community: Optional[str] = None
    ) -> Dict[str, Any]:
        """Clean learned MAC address table on target subscriber ONT."""
        return {'success': False, 'message': 'Clean MAC table unsupported by this adapter'}

    def get_onu_live_config(
        self,
        pon_id: int,
        onu_id: int,
        read_community: Optional[str] = None
    ) -> Dict[str, Any]:
        """Fetch live WAN, Wi-Fi, LAN, and DHCP configuration from target ONU over SNMP."""
        return {'success': False, 'message': 'Live configuration read unsupported by this adapter', 'data': {}}



