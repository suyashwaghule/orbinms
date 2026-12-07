"""
Joitex IVM Monitoring Engine V2 - Multi-Vendor Switch Fingerprint & OID Registry
================================================================================
Carrier-grade vendor fingerprinting and MIB-less OID mapping for network switches.
Enables reliable monitoring across Cisco, Juniper, Huawei, MikroTik, D-Link,
TP-Link, HP/Aruba, SyROtech, BDCOM, Edgecore, Netgear, Arista, and generic whitebox
devices without requiring compiled proprietary vendor MIB files.

Addresses Domain 9 (Flaws 801-900) and provides hardware ground truth heuristics.
Zero emojis; strict RFC compliance.
"""

import re
from typing import Dict, Any, Optional, Tuple, List

# ---------------------------------------------------------------------------
# Standard IANA Private Enterprise Numbers (PEN)
# ---------------------------------------------------------------------------
PEN_CISCO = 9
PEN_HP = 11
PEN_D_LINK = 171
PEN_EDGECORE = 259
PEN_HUAWEI = 2011
PEN_JUNIPER = 2636
PEN_BDCOM = 3320
PEN_NETGEAR = 4526
PEN_TP_LINK = 11863
PEN_MIKROTIK = 14988
PEN_ARISTA = 30065
PEN_SYROTECH = 37950

# ---------------------------------------------------------------------------
# Standard RFC Base OIDs (Supported natively by RFC-compliant switches)
# ---------------------------------------------------------------------------
STANDARD_SWITCH_OIDS = {
    # RFC 1213 MIB-II System
    'sys_descr': '1.3.6.1.2.1.1.1.0',
    'sys_object_id': '1.3.6.1.2.1.1.2.0',
    'sys_uptime': '1.3.6.1.2.1.1.3.0',
    'sys_contact': '1.3.6.1.2.1.1.4.0',
    'sys_name': '1.3.6.1.2.1.1.5.0',
    'sys_location': '1.3.6.1.2.1.1.6.0',

    # RFC 2737 / 4133 ENTITY-MIB
    'ent_physical_descr': '1.3.6.1.2.1.47.1.1.1.1.2',
    'ent_physical_class': '1.3.6.1.2.1.47.1.1.1.1.5',
    'ent_physical_name': '1.3.6.1.2.1.47.1.1.1.1.7',
    'ent_physical_hardware_rev': '1.3.6.1.2.1.47.1.1.1.1.8',
    'ent_physical_firmware_rev': '1.3.6.1.2.1.47.1.1.1.1.9',
    'ent_physical_software_rev': '1.3.6.1.2.1.47.1.1.1.1.10',
    'ent_physical_serial': '1.3.6.1.2.1.47.1.1.1.1.11',
    'ent_physical_mfg_name': '1.3.6.1.2.1.47.1.1.1.1.12',
    'ent_physical_model_name': '1.3.6.1.2.1.47.1.1.1.1.13',

    # RFC 2790 HOST-RESOURCES-MIB
    'hr_system_uptime': '1.3.6.1.2.1.25.1.1.0',
    'hr_processor_load': '1.3.6.1.2.1.25.3.3.1.2',
    'hr_storage_type': '1.3.6.1.2.1.25.2.3.1.2',
    'hr_storage_descr': '1.3.6.1.2.1.25.2.3.1.3',
    'hr_storage_allocation_units': '1.3.6.1.2.1.25.2.3.1.4',
    'hr_storage_size': '1.3.6.1.2.1.25.2.3.1.5',
    'hr_storage_used': '1.3.6.1.2.1.25.2.3.1.6',

    # RFC 2863 IF-MIB
    'if_number': '1.3.6.1.2.1.2.1.0',
    'if_descr': '1.3.6.1.2.1.2.2.1.2',
    'if_type': '1.3.6.1.2.1.2.2.1.3',
    'if_speed': '1.3.6.1.2.1.2.2.1.5',
    'if_phys_address': '1.3.6.1.2.1.2.2.1.6',
    'if_admin_status': '1.3.6.1.2.1.2.2.1.7',
    'if_oper_status': '1.3.6.1.2.1.2.2.1.8',
    'if_last_change': '1.3.6.1.2.1.2.2.1.9',
    'if_in_octets': '1.3.6.1.2.1.2.2.1.10',
    'if_in_discards': '1.3.6.1.2.1.2.2.1.13',
    'if_in_errors': '1.3.6.1.2.1.2.2.1.14',
    'if_out_octets': '1.3.6.1.2.1.2.2.1.16',
    'if_out_discards': '1.3.6.1.2.1.2.2.1.19',
    'if_out_errors': '1.3.6.1.2.1.2.2.1.20',

    # RFC 2863 IF-MIB High Capacity 64-bit Extensions
    'if_name': '1.3.6.1.2.1.31.1.1.1.1',
    'if_in_multicast_pkts': '1.3.6.1.2.1.31.1.1.1.2',
    'if_in_broadcast_pkts': '1.3.6.1.2.1.31.1.1.1.3',
    'if_out_multicast_pkts': '1.3.6.1.2.1.31.1.1.1.4',
    'if_out_broadcast_pkts': '1.3.6.1.2.1.31.1.1.1.5',
    'if_hc_in_octets': '1.3.6.1.2.1.31.1.1.1.6',
    'if_hc_out_octets': '1.3.6.1.2.1.31.1.1.1.10',
    'if_high_speed': '1.3.6.1.2.1.31.1.1.1.15',
    'if_promiscuous_mode': '1.3.6.1.2.1.31.1.1.1.16',
    'if_connector_present': '1.3.6.1.2.1.31.1.1.1.17',
    'if_alias': '1.3.6.1.2.1.31.1.1.1.18',

    # RFC 1493 BRIDGE-MIB
    'dot1d_base_bridge_address': '1.3.6.1.2.1.17.1.1.0',
    'dot1d_base_num_ports': '1.3.6.1.2.1.17.1.2.0',
    'dot1d_base_port_ifindex': '1.3.6.1.2.1.17.1.4.1.2',
    'dot1d_stp_port_state': '1.3.6.1.2.1.17.2.15.1.3',
    'dot1d_fdb_addr': '1.3.6.1.2.1.17.4.3.1.1',
    'dot1d_fdb_port': '1.3.6.1.2.1.17.4.3.1.2',
    'dot1d_fdb_status': '1.3.6.1.2.1.17.4.3.1.3',

    # RFC 2674 Q-BRIDGE-MIB
    'q_bridge_fdb_port': '1.3.6.1.2.1.17.7.1.2.2.1.2',
    'q_bridge_fdb_status': '1.3.6.1.2.1.17.7.1.2.2.1.3',
    'q_bridge_vlan_current_egress_ports': '1.3.6.1.2.1.17.7.1.4.2.1.4',

    # RFC 3433 ENTITY-SENSOR-MIB
    'ent_sensor_type': '1.3.6.1.2.1.99.1.1.1.1',
    'ent_sensor_scale': '1.3.6.1.2.1.99.1.1.1.2',
    'ent_sensor_precision': '1.3.6.1.2.1.99.1.1.1.3',
    'ent_sensor_value': '1.3.6.1.2.1.99.1.1.1.4',
    'ent_sensor_status': '1.3.6.1.2.1.99.1.1.1.5',

    # IEEE 802.1AB LLDP-MIB
    'lldp_loc_chassis_id': '1.3.6.1.4.1.2922.1.1.1.0',
    'lldp_rem_sys_name': '1.3.6.1.4.1.2922.1.1.2.1.3',
    'lldp_rem_port_desc': '1.3.6.1.4.1.2922.1.1.2.1.7',
}

# ---------------------------------------------------------------------------
# Vendor-Specific Private Enterprise Health & DDM OID Map
# ---------------------------------------------------------------------------
VENDOR_PRIVATE_OIDS: Dict[str, Dict[str, Any]] = {
    'cisco': {
        # Cisco IOS / IOS-XE Enterprise OIDs
        'cpu_5s': '1.3.6.1.4.1.9.9.109.1.1.1.1.3',
        'cpu_1m': '1.3.6.1.4.1.9.9.109.1.1.1.1.4',
        'cpu_5m': '1.3.6.1.4.1.9.9.109.1.1.1.1.5',
        'mem_pool_name': '1.3.6.1.4.1.9.9.48.1.1.1.2',
        'mem_used': '1.3.6.1.4.1.9.9.48.1.1.1.5',
        'mem_free': '1.3.6.1.4.1.9.9.48.1.1.1.6',
        'temp_sensor': '1.3.6.1.4.1.9.9.13.1.3.1.3',
        'psu_state': '1.3.6.1.4.1.9.9.13.1.5.1.3',
        'fan_state': '1.3.6.1.4.1.9.9.13.1.4.1.3',
        # Cisco Optical SFP DOM (CISCO-ENTITY-SENSOR-MIB)
        'sfp_dom_value': '1.3.6.1.4.1.9.9.91.1.1.1.1.4',
        'sfp_dom_type': '1.3.6.1.4.1.9.9.91.1.1.1.1.1',
        'sfp_dom_scale': '1.3.6.1.4.1.9.9.91.1.1.1.1.2',
        'serial_chassis': '1.3.6.1.4.1.9.3.6.3.0',
    },
    'juniper': {
        # Juniper Junos Enterprise OIDs
        'cpu_5m': '1.3.6.1.4.1.2636.3.1.13.1.8',
        'mem_util': '1.3.6.1.4.1.2636.3.1.13.1.11',
        'temp_sensor': '1.3.6.1.4.1.2636.3.1.13.1.7',
        'serial_chassis': '1.3.6.1.4.1.2636.3.1.3.0',
        'fan_status': '1.3.6.1.4.1.2636.3.1.13.1.4',
        'psu_status': '1.3.6.1.4.1.2636.3.1.13.1.5',
        # Juniper Optical SFP DOM
        'juniper_dom_rx': '1.3.6.1.4.1.2636.3.60.1.1.1.1.5',
        'juniper_dom_tx': '1.3.6.1.4.1.2636.3.60.1.1.1.1.7',
    },
    'huawei': {
        # Huawei VRP Enterprise OIDs
        'cpu_util': '1.3.6.1.4.1.2011.6.3.4.1.2',
        'cpu_entity': '1.3.6.1.4.1.2011.5.25.31.1.1.1.1.5',
        'mem_util': '1.3.6.1.4.1.2011.6.3.5.1.1.2',
        'mem_entity': '1.3.6.1.4.1.2011.5.25.31.1.1.1.1.7',
        'temp_sensor': '1.3.6.1.4.1.2011.6.3.3.2.1.6',
        'temp_entity': '1.3.6.1.4.1.2011.5.25.31.1.1.1.1.11',
        # Huawei Optical SFP DOM (hwOpticalModuleInfoTable)
        'sfp_rx_power': '1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5', # 0.01 dBm
        'sfp_tx_power': '1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7', # 0.01 dBm
        'sfp_temp': '1.3.6.1.4.1.2011.5.25.31.1.1.3.1.1',
        'sfp_voltage': '1.3.6.1.4.1.2011.5.25.31.1.1.3.1.2',
        'sfp_bias_current': '1.3.6.1.4.1.2011.5.25.31.1.1.3.1.3',
    },
    'mikrotik': {
        # MikroTik RouterOS / SwitchOS Enterprise OIDs (verified against mikrotik.mib)
        'cpu_util': '1.3.6.1.2.1.25.3.3.1.2',          # HOST-RESOURCES-MIB hrProcessorLoad
        'temp_sensor': '1.3.6.1.4.1.14988.1.1.3.10.0',  # mtxrHlTemperature (0.1 C)
        'temp_cpu': '1.3.6.1.4.1.14988.1.1.3.11.0',     # mtxrHlProcessorTemperature (0.1 C)
        'temp_board': '1.3.6.1.4.1.14988.1.1.3.7.0',    # mtxrHlBoardTemperature (0.1 C)
        'voltage': '1.3.6.1.4.1.14988.1.1.3.8.0',       # mtxrHlVoltage (0.1 V)
        'power': '1.3.6.1.4.1.14988.1.1.3.12.0',        # mtxrHlPower (0.1 W)
        # MikroTik Optical SFP DOM (mtxrOpticalTable) - IDiv1000 (0.001 dBm)
        'sfp_tx_power': '1.3.6.1.4.1.14988.1.1.19.1.1.9',   # mtxrOpticalTxPower
        'sfp_rx_power': '1.3.6.1.4.1.14988.1.1.19.1.1.10',  # mtxrOpticalRxPower
        'sfp_temp': '1.3.6.1.4.1.14988.1.1.19.1.1.6',       # mtxrOpticalTemperature (C)
        'sfp_voltage': '1.3.6.1.4.1.14988.1.1.19.1.1.7',    # mtxrOpticalSupplyVoltage (0.001 V)
        'sfp_bias_current': '1.3.6.1.4.1.14988.1.1.19.1.1.8',  # mtxrOpticalTxBiasCurrent (mA)
        # MikroTik PoE Table (mtxrPOETable)
        'poe_name': '1.3.6.1.4.1.14988.1.1.15.1.1.2',
        'poe_status': '1.3.6.1.4.1.14988.1.1.15.1.1.3',
        'poe_power': '1.3.6.1.4.1.14988.1.1.15.1.1.6',
    },
    'd_link': {
        # D-Link DGS / DES Enterprise OIDs
        'cpu_util': '1.3.6.1.4.1.171.12.1.1.6.2.0',
        'cpu_util_alt': '1.3.6.1.4.1.171.10.76.1.1.1.1.0',
        'mem_util': '1.3.6.1.4.1.171.12.1.1.6.4.0',
        'temp_sensor': '1.3.6.1.4.1.171.12.11.1.1.1.3.1',
        # D-Link Optical SFP DDM
        'sfp_rx_power': '1.3.6.1.4.1.171.12.71.1.1.1.5',
        'sfp_tx_power': '1.3.6.1.4.1.171.12.71.1.1.1.4',
    },
    'tp_link': {
        # TP-Link JetStream Enterprise OIDs
        'cpu_util': '1.3.6.1.4.1.11863.6.4.1.1.1.1.2',
        'mem_util': '1.3.6.1.4.1.11863.6.4.1.2.1.1.2',
        'temp_sensor': '1.3.6.1.4.1.11863.6.4.1.3.1.1.2',
        # TP-Link Optical DDM
        'sfp_rx_power': '1.3.6.1.4.1.11863.6.85.1.1.1.5',
        'sfp_tx_power': '1.3.6.1.4.1.11863.6.85.1.1.1.4',
    },
    'hp_aruba': {
        # HP ProCurve / ArubaOS-S / ArubaOS-CX
        'cpu_util': '1.3.6.1.4.1.11.2.14.11.5.1.9.6.1.0',
        'mem_total': '1.3.6.1.4.1.11.2.14.11.5.1.1.2.1.1.1.5',
        'mem_free': '1.3.6.1.4.1.11.2.14.11.5.1.1.2.1.1.1.6',
        'temp_sensor': '1.3.6.1.4.1.11.2.14.11.1.2.6.1.4',
    },
    'bdcom': {
        # BDCOM Carrier Ethernet switches
        'cpu_util': '1.3.6.1.4.1.3320.9.109.1.1.1.1.4',
        'mem_free': '1.3.6.1.4.1.3320.9.109.1.1.1.1.7',
        'mem_total': '1.3.6.1.4.1.3320.9.109.1.1.1.1.8',
        'temp_sensor': '1.3.6.1.4.1.3320.9.181.1.1.5',
    },
    'arista': {
        # Arista EOS
        'cpu_util': '1.3.6.1.4.1.30065.3.1.1.0',
        'temp_sensor': '1.3.6.1.4.1.30065.3.4.1.3',
    },
    'netgear': {
        # Netgear ProSafe / M-Series
        'cpu_util': '1.3.6.1.4.1.4526.10.1.1.4.4.0',
        'mem_free': '1.3.6.1.4.1.4526.10.1.1.5.1.0',
        'temp_sensor': '1.3.6.1.4.1.4526.10.43.1.8.1.4',
    }
}


class SwitchFingerprintEngine:
    """
    Intelligent heuristic engine to identify switch vendor, operating system family,
    hardware model series, and optimal OID map without requiring compiled MIB files.
    """

    @classmethod
    def fingerprint(
        cls,
        sys_object_id: Optional[str] = None,
        sys_descr: Optional[str] = None,
        sys_name: Optional[str] = None,
        ent_model: Optional[str] = None,
        ent_mfg: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Derive authoritative vendor and operating system metadata.
        Returns a normalized dictionary with vendor, os_family, model, optical_support,
        and appropriate private OID accessors.
        """
        oid_str = str(sys_object_id or '').strip().lstrip('.')
        descr = str(sys_descr or '').strip()
        name = str(sys_name or '').strip()
        model_hint = str(ent_model or '').strip()
        mfg_hint = str(ent_mfg or '').strip()

        descr_l = descr.lower()
        name_l = name.lower()
        model_l = model_hint.lower()
        mfg_l = mfg_hint.lower()

        # 1. Identify Private Enterprise Number (PEN) from sysObjectID
        pen = cls._extract_pen(oid_str)

        vendor = 'Generic'
        os_family = 'Standard RFC MIB-II'
        model = model_hint or 'Ethernet Switch'
        optical_scale = 100.0 # Default divisor for 0.01 dBm
        optical_unit = 'hundredths_dbm'
        quirks = []

        # -------------------------------------------------------------------
        # Rule Set 1: Cisco Systems
        # -------------------------------------------------------------------
        if pen == PEN_CISCO or 'cisco' in descr_l or 'cisco' in mfg_l:
            vendor = 'Cisco'
            if 'nx-os' in descr_l or 'nxos' in descr_l:
                os_family = 'NX-OS'
            elif any(k in descr_l for k in ('ios-xe', 'ios_xe', 'iosxe', 'ios xe', 'cat9k', 'c9300', 'c9500', 'c9200')):
                os_family = 'IOS-XE'
            elif any(k in descr_l for k in ('sg300', 'sg350', 'sg500', 'cbs250', 'cbs350')):
                os_family = 'Cisco Small Business'
                quirks.append('cisco_sb_no_ios_mibs')
            else:
                os_family = 'Cisco IOS'

            # Parse Cisco Model
            m = re.search(r'WS-C[0-9A-Z\-]+|C9[0-9]{3}[A-Z\-]*|SG[0-9]{3}[A-Z\-]*|CBS[0-9]{3}[A-Z\-]*|N[0-9]K-[0-9A-Z\-]+', descr, re.I)
            if m:
                model = m.group(0).upper()

            optical_scale = 1000.0
            optical_unit = 'microwatts'
            quirks.append('cisco_pvst_vlan_community_indexing')

        # -------------------------------------------------------------------
        # Rule Set 2: Huawei Technologies
        # -------------------------------------------------------------------
        elif pen == PEN_HUAWEI or 'huawei' in descr_l or 'vrp' in descr_l or 'quidway' in descr_l:
            vendor = 'Huawei'
            os_family = 'Huawei VRP'
            m = re.search(r'(?:S[0-9]{4}[A-Z\-]*|CE[0-9]{4}[A-Z\-]*|Quidway\s+[A-Z0-9\-]+)', descr, re.I)
            if m:
                model = m.group(0)
            optical_scale = 100.0
            optical_unit = 'hundredths_dbm'
            quirks.append('huawei_sfp_ddm_hw_entity')

        # -------------------------------------------------------------------
        # Rule Set 3: Juniper Networks
        # -------------------------------------------------------------------
        elif pen == PEN_JUNIPER or 'juniper' in descr_l or 'junos' in descr_l:
            vendor = 'Juniper'
            os_family = 'Junos OS'
            m = re.search(r'(?:EX[0-9]{4}[A-Z\-]*|QFX[0-9]{4}[A-Z\-]*)', descr, re.I)
            if m:
                model = m.group(0)
            optical_scale = 100.0
            optical_unit = 'hundredths_dbm'
            quirks.append('juniper_virtual_chassis_indexing')

        # -------------------------------------------------------------------
        # Rule Set 4: MikroTik
        # -------------------------------------------------------------------
        elif pen == PEN_MIKROTIK or 'routeros' in descr_l or 'switchos' in descr_l or 'mikrotik' in descr_l:
            vendor = 'MikroTik'
            if 'switchos' in descr_l or 'swos' in descr_l:
                os_family = 'SwitchOS (SwOS)'
                quirks.append('swos_no_host_resources_mib')
            else:
                os_family = 'RouterOS'
            m = re.search(r'(?:CRS[0-9]{3}[A-Z0-9\-]*|CSS[0-9]{3}[A-Z0-9\-]*|RB[0-9]{3,4}[A-Z0-9\-]*)', descr, re.I)
            if m:
                model = m.group(0)
            optical_scale = 1000.0
            optical_unit = 'thousandths_dbm'

        # -------------------------------------------------------------------
        # Rule Set 5: D-Link
        # -------------------------------------------------------------------
        elif pen == PEN_D_LINK or 'd-link' in descr_l or 'dgs-' in descr_l or 'des-' in descr_l:
            vendor = 'D-Link'
            os_family = 'D-Link D-View OS'
            m = re.search(r'(?:DGS-[0-9]{4}[A-Z\-]*|DES-[0-9]{4}[A-Z\-]*)', descr, re.I)
            if m:
                model = m.group(0)
            optical_scale = 100.0
            optical_unit = 'hundredths_dbm'

        # -------------------------------------------------------------------
        # Rule Set 6: TP-Link
        # -------------------------------------------------------------------
        elif pen == PEN_TP_LINK or 'tp-link' in descr_l or 'jetstream' in descr_l:
            vendor = 'TP-Link'
            os_family = 'TP-Link JetStream'
            m = re.search(r'(?:TL-SG[0-9]{4}[A-Z\-]*|T[0-9]{4}[A-Z\-]*)', descr, re.I)
            if m:
                model = m.group(0)
            optical_scale = 100.0
            optical_unit = 'hundredths_dbm'

        # -------------------------------------------------------------------
        # Rule Set 7: HP / Aruba
        # -------------------------------------------------------------------
        elif pen == PEN_HP or any(k in descr_l for k in ('procurve', 'aruba', 'hewlett-packard')):
            vendor = 'HP / Aruba'
            if 'arubaos-cx' in descr_l or 'aos-cx' in descr_l:
                os_family = 'ArubaOS-CX'
            else:
                os_family = 'ProCurve (AOS-S)'
            m = re.search(r'(?:Aruba\s+[0-9]{4}[A-Z]*|ProCurve\s+[0-9]{4}[A-Z]*)', descr, re.I)
            if m:
                model = m.group(0)

        # -------------------------------------------------------------------
        # Rule Set 8: SyROtech / BDCOM
        # -------------------------------------------------------------------
        elif pen in (PEN_SYROTECH, PEN_BDCOM) or any(k in descr_l for k in ('syrotech', 'bdcom')):
            vendor = 'SyROtech' if (pen == PEN_SYROTECH or 'syrotech' in descr_l) else 'BDCOM'
            os_family = 'Carrier Ethernet OS'
            m = re.search(r'(?:SY-[0-9A-Z\-]+|S[0-9]{4}[A-Z\-]+)', descr, re.I)
            if m:
                model = m.group(0)
            optical_scale = 100.0
            optical_unit = 'hundredths_dbm'

        # -------------------------------------------------------------------
        # Rule Set 9: Edgecore / Accton
        # -------------------------------------------------------------------
        elif pen == PEN_EDGECORE or 'edgecore' in descr_l or 'accton' in descr_l:
            vendor = 'Edgecore'
            os_family = 'Edgecore Enterprise'
            m = re.search(r'(?:ECS[0-9]{4}[A-Z\-]*|ES[0-9]{4}[A-Z\-]*)', descr, re.I)
            if m:
                model = m.group(0)

        # -------------------------------------------------------------------
        # Rule Set 10: Arista Networks
        # -------------------------------------------------------------------
        elif pen == PEN_ARISTA or 'arista' in descr_l or 'eos' in descr_l:
            vendor = 'Arista'
            os_family = 'Arista EOS'
            m = re.search(r'DCS-[0-9A-Z\-]+', descr, re.I)
            if m:
                model = m.group(0)

        # -------------------------------------------------------------------
        # Rule Set 11: Netgear
        # -------------------------------------------------------------------
        elif pen == PEN_NETGEAR or 'netgear' in descr_l:
            vendor = 'Netgear'
            os_family = 'Netgear ProSafe'
            m = re.search(r'(?:GS[0-9]{3}[A-Z\-]*|M[0-9]{4}[A-Z\-]*)', descr, re.I)
            if m:
                model = m.group(0)

        vendor_key = vendor.lower().replace(' / ', '_').replace(' ', '_').replace('-', '_')
        private_oids = VENDOR_PRIVATE_OIDS.get(vendor_key, {})

        return {
            'vendor': vendor,
            'os_family': os_family,
            'model': model,
            'pen': pen,
            'optical_scale': optical_scale,
            'optical_unit': optical_unit,
            'quirks': quirks,
            'private_oids': private_oids,
            'is_cisco': vendor == 'Cisco',
            'is_huawei': vendor == 'Huawei',
            'is_juniper': vendor == 'Juniper',
            'is_mikrotik': vendor == 'MikroTik',
            'is_d_link': vendor == 'D-Link',
            'is_tp_link': vendor == 'TP-Link',
            'is_aruba': vendor == 'HP / Aruba'
        }

    @staticmethod
    def _extract_pen(oid_str: str) -> Optional[int]:
        """Extract IANA Private Enterprise Number from enterprise OID."""
        # Standard prefix: 1.3.6.1.4.1.<PEN>...
        m = re.search(r'(?:1\.3\.6\.1\.4\.1\.)([0-9]+)', oid_str)
        if m:
            try:
                return int(m.group(1))
            except ValueError:
                return None
        return None
