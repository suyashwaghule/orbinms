"""
Joitex IVM Monitoring Engine V2 - SyROtech Vendor Adapter
==========================================================
Production SNMP implementation for SyROtech GPON & EPON chassis
(SY-GPON-4OLT, SY-GPON-8OLT, SY-GPON-16OLT, SY-EPON, VSOL, C-Data).
"""

import re
import math
import time
import threading
import logging
from typing import Dict, Any, List, Optional, Tuple
from concurrent.futures import ThreadPoolExecutor, as_completed
from .base import BaseAdapter
from .generic import GenericAdapter
from ..snmp_client import (
    clean_gpon_serial,
    decode_telecom_string,
    is_generic_slot_identifier,
    resolve_onu_vendor_and_model,
    sanitize_telecom_text
)

logger = logging.getLogger('joitex.monitoring.syrotech')

SYRO_OIDS = {
    # System Information
    'sys_name': '1.3.6.1.4.1.37950.1.1.5.10.12.5.1.0',
    'firmware_version': '1.3.6.1.4.1.37950.1.1.5.10.12.5.4.0',
    'hardware_version': '1.3.6.1.4.1.37950.1.1.5.10.12.5.5.0',
    'mac_address': '1.3.6.1.4.1.37950.1.1.5.10.12.5.7.0',
    'running_time': '1.3.6.1.4.1.37950.1.1.5.10.12.5.8.0',
    'temperature': '1.3.6.1.4.1.37950.1.1.5.10.12.5.9.0',
    'serial_number': '1.3.6.1.4.1.37950.1.1.5.10.12.5.11.0',
    'model': '1.3.6.1.4.1.37950.1.1.5.10.12.5.15.0',
    'power1_status': '1.3.6.1.4.1.37950.1.1.5.10.12.5.16.0',
    'power2_status': '1.3.6.1.4.1.37950.1.1.5.10.12.5.17.0',

    # CPU & Memory (GPON_New-Olt.my & EPON_New.my: cpuLoad / memoryLoad)
    'cpu_load': '1.3.6.1.4.1.37950.1.1.5.10.12.3.0',
    'cpu_subtree': '1.3.6.1.4.1.37950.1.1.5.10.12.3',
    'memory_load': '1.3.6.1.4.1.37950.1.1.5.10.12.4.0',
    'memory_subtree': '1.3.6.1.4.1.37950.1.1.5.10.12.4',
    'hr_processor_load': '1.3.6.1.2.1.25.3.3.1.2',
    'hr_storage_size': '1.3.6.1.2.1.25.2.3.1.5',
    'hr_storage_used': '1.3.6.1.2.1.25.2.3.1.6',

    # GPON ONU Status Table (gOnuStaInfoTable) & Auth Table (gOnuAuthInfoTable)
    'gpon_onu_table': '1.3.6.1.4.1.37950.1.1.6.1.1.2.1',
    'gpon_onu_sn': '1.3.6.1.4.1.37950.1.1.6.1.1.2.1.5',
    'gpon_onu_model': '1.3.6.1.4.1.37950.1.1.6.1.1.2.1.6',
    'gpon_auth_pname': '1.3.6.1.4.1.37950.1.1.6.1.1.2.1.3',
    'gpon_onu_desc': '1.3.6.1.4.1.37950.1.1.6.1.1.1.1.7',
    'gpon_onu_state': '1.3.6.1.4.1.37950.1.1.6.1.1.1.1.5',

    # GPON ONU Detail Table (gOnuDetailInfoTable: 1.3.6.1.4.1.37950.1.1.6.1.1.4.1)
    'gpon_detail_table': '1.3.6.1.4.1.37950.1.1.6.1.1.4.1',
    'gpon_detail_vendor': '1.3.6.1.4.1.37950.1.1.6.1.1.4.1.3',
    'gpon_detail_version': '1.3.6.1.4.1.37950.1.1.6.1.1.4.1.4',
    'gpon_detail_sn': '1.3.6.1.4.1.37950.1.1.6.1.1.4.1.5',
    'gpon_detail_model': '1.3.6.1.4.1.37950.1.1.6.1.1.4.1.17',
    'gpon_detail_desc': '1.3.6.1.4.1.37950.1.1.6.1.1.4.1.24',

    # GPON Optical Diagnostics Table (gOnuOpticalInfoTable)
    'gpon_opt_tx': '1.3.6.1.4.1.37950.1.1.6.1.1.3.1.6',
    'gpon_opt_rx': '1.3.6.1.4.1.37950.1.1.6.1.1.3.1.7',
    'gpon_opt_olt_rx': '1.3.6.1.4.1.37950.1.1.6.1.1.3.1.8',
    'gpon_opt_temp': '1.3.6.1.4.1.37950.1.1.6.1.1.3.1.3',
    'gpon_opt_volt': '1.3.6.1.4.1.37950.1.1.6.1.1.3.1.4',
    'gpon_distance': '1.3.6.1.4.1.37950.1.1.6.1.1.12.1.3',

    # EPON Port Configuration & Link Tables
    'epon_pon_name': '1.3.6.1.4.1.37950.1.1.5.10.1.2.1.1.2',
    'epon_port_descr': '1.3.6.1.4.1.37950.1.1.5.10.1.2.1.1.2',
    'epon_port_admin': '1.3.6.1.4.1.37950.1.1.5.10.1.2.1.1.3',
    'epon_port_link': '1.3.6.1.4.1.37950.1.1.5.10.1.2.3.1.2',
    'epon_port_speed': '1.3.6.1.4.1.37950.1.1.5.10.1.2.3.1.3',

    # EPON Transceiver (SFP DDM) Table (ponTransceiverTable: 1.3.6.1.4.1.37950.1.1.5.10.13.1.1)
    'epon_sfp_temp': '1.3.6.1.4.1.37950.1.1.5.10.13.1.1.2',
    'epon_sfp_volt': '1.3.6.1.4.1.37950.1.1.5.10.13.1.1.3',
    'epon_sfp_bias': '1.3.6.1.4.1.37950.1.1.5.10.13.1.1.4',
    'epon_sfp_tx_power': '1.3.6.1.4.1.37950.1.1.5.10.13.1.1.5',
    'epon_sfp_vendor': '1.3.6.1.4.1.37950.1.1.5.10.13.1.1.6',
    'epon_sfp_wavelen': '1.3.6.1.4.1.37950.1.1.5.10.13.1.1.7',
    'epon_sfp_serial': '1.3.6.1.4.1.37950.1.1.5.10.13.1.1.8',

    # 1. Uplink SFP+ Transceiver (upLinkOpticalTransceiverTable: 1.3.6.1.4.1.37950.1.1.5.10.13.7.1)
    'uplink_sfp_tx': '1.3.6.1.4.1.37950.1.1.5.10.13.7.1.5',
    'uplink_sfp_rx': '1.3.6.1.4.1.37950.1.1.5.10.13.7.1.6',
    'uplink_sfp_temp': '1.3.6.1.4.1.37950.1.1.5.10.13.7.1.2',
    'uplink_sfp_volt': '1.3.6.1.4.1.37950.1.1.5.10.13.7.1.3',
    'uplink_sfp_bias': '1.3.6.1.4.1.37950.1.1.5.10.13.7.1.4',
    'uplink_sfp_vendor': '1.3.6.1.4.1.37950.1.1.5.10.13.7.1.7',
    'uplink_sfp_wavelen': '1.3.6.1.4.1.37950.1.1.5.10.13.7.1.8',
    'uplink_sfp_serial': '1.3.6.1.4.1.37950.1.1.5.10.13.7.1.9',

    # 2. Uplink Port Performance & CRC (uplinkPortPerformanceDataTable: 1.3.6.1.4.1.37950.1.1.5.10.1.1.2.1)
    'uplink_perf_down_bytes': '1.3.6.1.4.1.37950.1.1.5.10.1.1.2.1.36',
    'uplink_perf_up_bytes': '1.3.6.1.4.1.37950.1.1.5.10.1.1.2.1.37',
    'uplink_perf_down_octets': '1.3.6.1.4.1.37950.1.1.5.10.1.1.2.1.2',
    'uplink_perf_up_octets': '1.3.6.1.4.1.37950.1.1.5.10.1.1.2.1.13',
    'uplink_perf_crc_errors': '1.3.6.1.4.1.37950.1.1.5.10.1.1.2.1.25',
    'uplink_perf_dropped_pkts': '1.3.6.1.4.1.37950.1.1.5.10.1.1.2.1.24',
    'uplink_perf_collisions': '1.3.6.1.4.1.37950.1.1.5.10.1.1.2.1.29',
    'uplink_perf_down_pkts': '1.3.6.1.4.1.37950.1.1.5.10.1.1.2.1.9',
    'uplink_perf_up_pkts': '1.3.6.1.4.1.37950.1.1.5.10.1.1.2.1.20',

    # 3. Unregistered / Auto-Find ONUs (onuAutoFindTable & gOnuAutoFindBaseTable)
    'epon_autofind_table': '1.3.6.1.4.1.37950.1.1.5.11.1.13.1',
    'epon_autofind_table_alt': '1.3.6.1.4.1.37950.1.1.5.12.1.13.1',
    'gpon_autofind_base': '1.3.6.1.4.1.37950.1.1.6.1.2.1.1',
    'gpon_autofind_detail': '1.3.6.1.4.1.37950.1.1.6.1.2.2.1',

    # 4. Bit Error Rate (BER) & FEC (GPON_New-Pon.my)
    'gpon_ber_up': '1.3.6.1.4.1.37950.1.1.6.1.1.8.23.1.3',
    'gpon_ber_down': '1.3.6.1.4.1.37950.1.1.6.1.1.8.23.1.4',
    'gpon_fec_state': '1.3.6.1.4.1.37950.1.1.6.1.1.8.22.1.3',

    # 5. ONU LAN Ports & Loop Detect (GPON_New-Pon.my & GPON_New-Olt.my)
    'gpon_port_state': '1.3.6.1.4.1.37950.1.1.6.1.1.8.15.1.4',
    'gpon_port_loop': '1.3.6.1.4.1.37950.1.1.6.1.1.8.15.1.5',
    'gpon_port_speed': '1.3.6.1.4.1.37950.1.1.6.1.1.8.15.1.6',
    'epon_loop_detect': '1.3.6.1.4.1.37950.1.1.5.11.9.2.12.1',
    'epon_loop_detect_alt': '1.3.6.1.4.1.37950.1.1.5.12.9.2.12.1',

    # 6. LLDP Upstream Core Discovery (lldpNeighborsTable: 1.3.6.1.4.1.37950.1.1.5.10.26.5.1)
    'lldp_chassis_id': '1.3.6.1.4.1.37950.1.1.5.10.26.5.1.2',
    'lldp_sys_name': '1.3.6.1.4.1.37950.1.1.5.10.26.5.1.3',
    'lldp_sys_desc': '1.3.6.1.4.1.37950.1.1.5.10.26.5.1.4',
    'lldp_port_id': '1.3.6.1.4.1.37950.1.1.5.10.26.5.1.5',

    # 7. Per-ONU Frame Errors, Discards & Flap Count (onuPortStatTable: ...11.5.1.12.1 & ...12.5.1.12.1)
    'epon_onu_stat_table': '1.3.6.1.4.1.37950.1.1.5.11.5.1.12.1',
    'epon_onu_stat_table_alt': '1.3.6.1.4.1.37950.1.1.5.12.5.1.12.1',
    'epon_onu_dn_octets': '1.3.6.1.4.1.37950.1.1.5.11.5.1.12.1.6',
    'epon_onu_up_octets': '1.3.6.1.4.1.37950.1.1.5.11.5.1.12.1.7',
    'epon_onu_dn_octets_alt': '1.3.6.1.4.1.37950.1.1.5.12.5.1.12.1.6',
    'epon_onu_up_octets_alt': '1.3.6.1.4.1.37950.1.1.5.12.5.1.12.1.7',

    # 8. GPON Per-ONU Live Traffic & Counters (gOnuStaTable: 1.3.6.1.4.1.37950.1.1.6.1.1.17.1)
    'gpon_onu_sta_in_rate_bps': '1.3.6.1.4.1.37950.1.1.6.1.1.17.1.3',
    'gpon_onu_sta_out_rate_bps': '1.3.6.1.4.1.37950.1.1.6.1.1.17.1.5',
    'gpon_onu_sta_in_octets': '1.3.6.1.4.1.37950.1.1.6.1.1.17.1.13',
    'gpon_onu_sta_out_octets': '1.3.6.1.4.1.37950.1.1.6.1.1.17.1.15',

    # Category 1: Subscriber ONU Write Operations
    # 1. Remote Reboot & Factory Reset
    'gpon_onu_op_pon': '1.3.6.1.4.1.37950.1.1.6.1.1.5.1.0',
    'gpon_onu_op_onu': '1.3.6.1.4.1.37950.1.1.6.1.1.5.2.0',
    'gpon_onu_op_action': '1.3.6.1.4.1.37950.1.1.6.1.1.5.3.0',
    'epon_onu_reset_pon': '1.3.6.1.4.1.37950.1.1.5.11.2.11.1.0',
    'epon_onu_reset_onu': '1.3.6.1.4.1.37950.1.1.5.11.2.11.2.0',
    'epon_onu_reset_action': '1.3.6.1.4.1.37950.1.1.5.11.2.11.3.0',
    'epon_onu_factory_pon': '1.3.6.1.4.1.37950.1.1.5.11.3.1.8.1.0',
    'epon_onu_factory_onu': '1.3.6.1.4.1.37950.1.1.5.11.3.1.8.2.0',
    'epon_onu_factory_commit': '1.3.6.1.4.1.37950.1.1.5.11.3.1.8.3.0',
    'gpon_onu_restore_cfg': '1.3.6.1.4.1.37950.1.1.6.1.6.11.4.0',

    # 2. Manual / Auto-Find ONU Authorization
    'gpon_onu_add_pon': '1.3.6.1.4.1.37950.1.1.6.1.1.6.1.0',
    'gpon_onu_add_onu': '1.3.6.1.4.1.37950.1.1.6.1.1.6.2.0',
    'gpon_onu_add_auth_mode': '1.3.6.1.4.1.37950.1.1.6.1.1.6.3.0',
    'gpon_onu_add_profile': '1.3.6.1.4.1.37950.1.1.6.1.1.6.4.0',
    'gpon_onu_add_sn': '1.3.6.1.4.1.37950.1.1.6.1.1.6.5.0',
    'gpon_onu_add_loid': '1.3.6.1.4.1.37950.1.1.6.1.1.6.6.0',
    'gpon_onu_add_pw': '1.3.6.1.4.1.37950.1.1.6.1.1.6.7.0',
    'gpon_onu_add_action': '1.3.6.1.4.1.37950.1.1.6.1.1.6.8.0',

    # 3. Customer Premise UNI LAN Port Controls (gOnuCfgPort) & Loop Detect
    'gpon_lan_port_pon': '1.3.6.1.4.1.37950.1.1.6.1.1.7.8.1.0',
    'gpon_lan_port_onu': '1.3.6.1.4.1.37950.1.1.6.1.1.7.8.2.0',
    'gpon_lan_port_id': '1.3.6.1.4.1.37950.1.1.6.1.1.7.8.3.0',
    'gpon_lan_port_enable': '1.3.6.1.4.1.37950.1.1.6.1.1.7.8.4.0',
    'gpon_lan_port_loop': '1.3.6.1.4.1.37950.1.1.6.1.1.7.8.5.0',
    'gpon_lan_port_speed': '1.3.6.1.4.1.37950.1.1.6.1.1.7.8.6.0',
    'gpon_lan_port_action': '1.3.6.1.4.1.37950.1.1.6.1.1.7.8.7.0',
    'gpon_lan_status_table': '1.3.6.1.4.1.37950.1.1.6.1.1.7.16.1',
    'epon_port_autoneg_restart': '1.3.6.1.4.1.37950.1.1.5.11.5.2.3.4.0',
    'epon_port_isolate_enable': '1.3.6.1.4.1.37950.1.1.5.11.8.3.39.0',
    'epon_port_mode_control': '1.3.6.1.4.1.37950.1.1.5.11.8.3.40.0',

    # 4. Remote Wi-Fi (WLAN) Configuration (GPON & EPON Dual-Stack)
    # GPON Wi-Fi Switch (gOnuPriWifiSwitch: 1.3.6.1.4.1.37950.1.1.6.1.6.3)
    'gpon_wifi_switch_pon': '1.3.6.1.4.1.37950.1.1.6.1.6.3.1.0',
    'gpon_wifi_switch_onu': '1.3.6.1.4.1.37950.1.1.6.1.6.3.2.0',
    'gpon_wifi_switch_no': '1.3.6.1.4.1.37950.1.1.6.1.6.3.3.0',
    'gpon_wifi_switch_module': '1.3.6.1.4.1.37950.1.1.6.1.6.3.4.0',
    'gpon_wifi_switch_country': '1.3.6.1.4.1.37950.1.1.6.1.6.3.5.0',
    'gpon_wifi_switch_channel': '1.3.6.1.4.1.37950.1.1.6.1.6.3.6.0',
    'gpon_wifi_switch_standard': '1.3.6.1.4.1.37950.1.1.6.1.6.3.7.0',
    'gpon_wifi_switch_power': '1.3.6.1.4.1.37950.1.1.6.1.6.3.8.0',
    'gpon_wifi_switch_width': '1.3.6.1.4.1.37950.1.1.6.1.6.3.12.0',
    'gpon_wifi_switch_mesh': '1.3.6.1.4.1.37950.1.1.6.1.6.3.13.0',
    'gpon_wifi_switch_action': '1.3.6.1.4.1.37950.1.1.6.1.6.3.9.0',
    # GPON Wi-Fi SSID (gOnuPriWifiSsid: 1.3.6.1.4.1.37950.1.1.6.1.6.4)
    'gpon_wifi_ssid_pon': '1.3.6.1.4.1.37950.1.1.6.1.6.4.1.0',
    'gpon_wifi_ssid_onu': '1.3.6.1.4.1.37950.1.1.6.1.6.4.2.0',
    'gpon_wifi_ssid_id': '1.3.6.1.4.1.37950.1.1.6.1.6.4.3.0',
    'gpon_wifi_ssid_name': '1.3.6.1.4.1.37950.1.1.6.1.6.4.4.0',
    'gpon_wifi_ssid_enable': '1.3.6.1.4.1.37950.1.1.6.1.6.4.5.0',
    'gpon_wifi_ssid_hide': '1.3.6.1.4.1.37950.1.1.6.1.6.4.6.0',
    'gpon_wifi_ssid_auth': '1.3.6.1.4.1.37950.1.1.6.1.6.4.7.0',
    'gpon_wifi_ssid_encrypt': '1.3.6.1.4.1.37950.1.1.6.1.6.4.8.0',
    'gpon_wifi_ssid_pass': '1.3.6.1.4.1.37950.1.1.6.1.6.4.9.0',
    'gpon_wifi_ssid_action': '1.3.6.1.4.1.37950.1.1.6.1.6.4.22.0',
    # Wi-Fi Query Tables (priWifiSwitchTable, priWifiSsidTable)
    'gpon_wifi_switch_table': '1.3.6.1.4.1.37950.1.1.6.1.8.4.1',
    'gpon_wifi_ssid_table': '1.3.6.1.4.1.37950.1.1.6.1.8.5.1',
    # EPON Wi-Fi
    'wifi_ap_module': '1.3.6.1.4.1.37950.1.1.5.11.3.1.4.3.0',
    'wifi_ssid_name': '1.3.6.1.4.1.37950.1.1.5.11.3.1.5.4.0',
    'wifi_channel': '1.3.6.1.4.1.37950.1.1.5.11.3.1.4.5.0',
    'wifi_power': '1.3.6.1.4.1.37950.1.1.5.11.3.1.4.7.0',
    'wifi_standard': '1.3.6.1.4.1.37950.1.1.5.11.3.1.4.6.0',
    'wifi_commit': '1.3.6.1.4.1.37950.1.1.5.11.3.1.4.8.0',
    'epon_wifi_switch_pon': '1.3.6.1.4.1.37950.1.1.5.11.3.1.4.1.0',
    'epon_wifi_switch_onu': '1.3.6.1.4.1.37950.1.1.5.11.3.1.4.2.0',
    'epon_wifi_ssid_pon': '1.3.6.1.4.1.37950.1.1.5.11.3.1.5.1.0',
    'epon_wifi_ssid_onu': '1.3.6.1.4.1.37950.1.1.5.11.3.1.5.2.0',
    'epon_wifi_ssid_id': '1.3.6.1.4.1.37950.1.1.5.11.3.1.5.3.0',
    'epon_wifi_ssid_pass': '1.3.6.1.4.1.37950.1.1.5.11.3.1.5.9.0',
    'epon_wifi_ssid_action': '1.3.6.1.4.1.37950.1.1.5.11.3.1.5.22.0',

    # 5. WAN Service & IP Configuration (GPON & EPON Dual-Stack)
    # GPON WAN (gOnuPriWanConn: 1.3.6.1.4.1.37950.1.1.6.1.6.1)
    'gpon_wan_pon': '1.3.6.1.4.1.37950.1.1.6.1.6.1.3.1.0',
    'gpon_wan_onu': '1.3.6.1.4.1.37950.1.1.6.1.6.1.3.2.0',
    'gpon_wan_index': '1.3.6.1.4.1.37950.1.1.6.1.6.1.3.3.0',
    'gpon_wan_bind_lan': '1.3.6.1.4.1.37950.1.1.6.1.6.1.3.4.0',
    'gpon_wan_bind_ssid': '1.3.6.1.4.1.37950.1.1.6.1.6.1.3.5.0',
    'gpon_wan_mode': '1.3.6.1.4.1.37950.1.1.6.1.6.1.3.6.0',
    'gpon_wan_type': '1.3.6.1.4.1.37950.1.1.6.1.6.1.3.7.0',
    'gpon_wan_nat': '1.3.6.1.4.1.37950.1.1.6.1.6.1.3.8.0',
    'gpon_wan_conn_mode': '1.3.6.1.4.1.37950.1.1.6.1.6.1.3.9.0',
    'gpon_wan_ip': '1.3.6.1.4.1.37950.1.1.6.1.6.1.3.10.0',
    'gpon_wan_mask': '1.3.6.1.4.1.37950.1.1.6.1.6.1.3.11.0',
    'gpon_wan_gateway': '1.3.6.1.4.1.37950.1.1.6.1.6.1.3.12.0',
    'gpon_wan_dns1': '1.3.6.1.4.1.37950.1.1.6.1.6.1.3.13.0',
    'gpon_wan_dns2': '1.3.6.1.4.1.37950.1.1.6.1.6.1.3.14.0',
    'gpon_wan_pppoe_user': '1.3.6.1.4.1.37950.1.1.6.1.6.1.3.16.0',
    'gpon_wan_pppoe_pass': '1.3.6.1.4.1.37950.1.1.6.1.6.1.3.17.0',
    'gpon_wan_pppoe_server': '1.3.6.1.4.1.37950.1.1.6.1.6.1.3.18.0',
    'gpon_wan_qos': '1.3.6.1.4.1.37950.1.1.6.1.6.1.3.20.0',
    'gpon_wan_vlan_mode': '1.3.6.1.4.1.37950.1.1.6.1.6.1.3.21.0',
    'gpon_wan_vlan_id': '1.3.6.1.4.1.37950.1.1.6.1.6.1.3.22.0',
    'gpon_wan_mtu': '1.3.6.1.4.1.37950.1.1.6.1.6.1.3.25.0',
    'gpon_wan_action': '1.3.6.1.4.1.37950.1.1.6.1.6.1.3.24.0',
    'gpon_wan_commit_pon': '1.3.6.1.4.1.37950.1.1.6.1.6.1.4.1.0',
    'gpon_wan_commit_onu': '1.3.6.1.4.1.37950.1.1.6.1.6.1.4.2.0',
    'gpon_wan_commit_action': '1.3.6.1.4.1.37950.1.1.6.1.6.1.4.3.0',
    'gpon_wan_table': '1.3.6.1.4.1.37950.1.1.6.1.8.3.1',
    # EPON WAN
    'wan_conn_type': '1.3.6.1.4.1.37950.1.1.5.11.8.3.36.3.5.0',
    'wan_conn_mode': '1.3.6.1.4.1.37950.1.1.5.11.8.3.36.3.9.0',
    'wan_conn_vlan_mode': '1.3.6.1.4.1.37950.1.1.5.11.8.3.36.3.21.0',
    'wan_conn_vlan_id': '1.3.6.1.4.1.37950.1.1.5.11.8.3.36.3.6.0',
    'wan_conn_pppoe_user': '1.3.6.1.4.1.37950.1.1.5.11.8.3.36.3.16.0',
    'wan_conn_pppoe_pass': '1.3.6.1.4.1.37950.1.1.5.11.8.3.36.3.17.0',
    'wan_conn_commit': '1.3.6.1.4.1.37950.1.1.5.11.8.3.36.4.0',
    'epon_wan_add_pon': '1.3.6.1.4.1.37950.1.1.5.11.3.1.6.1.1.0',
    'epon_wan_add_onu': '1.3.6.1.4.1.37950.1.1.5.11.3.1.6.1.2.0',
    'epon_wan_add_action': '1.3.6.1.4.1.37950.1.1.5.11.3.1.6.1.4.0',

    # 6. ONT LAN DHCP Server (gOnuPriDhcpServer: 1.3.6.1.4.1.37950.1.1.6.1.6.2)
    'gpon_dhcp_pon': '1.3.6.1.4.1.37950.1.1.6.1.6.2.1.0',
    'gpon_dhcp_onu': '1.3.6.1.4.1.37950.1.1.6.1.6.2.2.0',
    'gpon_dhcp_lan_ip': '1.3.6.1.4.1.37950.1.1.6.1.6.2.3.0',
    'gpon_dhcp_lan_mask': '1.3.6.1.4.1.37950.1.1.6.1.6.2.4.0',
    'gpon_dhcp_enable': '1.3.6.1.4.1.37950.1.1.6.1.6.2.5.0',
    'gpon_dhcp_lease': '1.3.6.1.4.1.37950.1.1.6.1.6.2.6.0',
    'gpon_dhcp_begin_ip': '1.3.6.1.4.1.37950.1.1.6.1.6.2.7.0',
    'gpon_dhcp_end_ip': '1.3.6.1.4.1.37950.1.1.6.1.6.2.8.0',
    'gpon_dhcp_pool_type': '1.3.6.1.4.1.37950.1.1.6.1.6.2.9.0',
    'gpon_dhcp_master_dns': '1.3.6.1.4.1.37950.1.1.6.1.6.2.10.0',
    'gpon_dhcp_slave_dns': '1.3.6.1.4.1.37950.1.1.6.1.6.2.11.0',
    'gpon_dhcp_gateway': '1.3.6.1.4.1.37950.1.1.6.1.6.2.12.0',
    'gpon_dhcp_action': '1.3.6.1.4.1.37950.1.1.6.1.6.2.14.0',
    'gpon_dhcp_table': '1.3.6.1.4.1.37950.1.1.6.1.8.2.1',

    # 7. Misc Control Operations (gOnuPriMiscCtrlOp: 1.3.6.1.4.1.37950.1.1.6.1.6.11)
    'gpon_misc_pon': '1.3.6.1.4.1.37950.1.1.6.1.6.11.1.0',
    'gpon_misc_onu': '1.3.6.1.4.1.37950.1.1.6.1.6.11.2.0',
    'gpon_misc_save': '1.3.6.1.4.1.37950.1.1.6.1.6.11.3.0',
    'gpon_misc_restore': '1.3.6.1.4.1.37950.1.1.6.1.6.11.4.0',
    'gpon_misc_catv': '1.3.6.1.4.1.37950.1.1.6.1.6.11.5.0',
    'gpon_misc_igmp': '1.3.6.1.4.1.37950.1.1.6.1.6.11.6.0',
    'gpon_misc_stp': '1.3.6.1.4.1.37950.1.1.6.1.6.11.7.0',
    'gpon_misc_port_iso': '1.3.6.1.4.1.37950.1.1.6.1.6.11.8.0',
    'gpon_misc_reset_btn': '1.3.6.1.4.1.37950.1.1.6.1.6.11.9.0',
    'gpon_speed_pon': '1.3.6.1.4.1.37950.1.1.6.1.6.12.1.0',
    'gpon_speed_onu': '1.3.6.1.4.1.37950.1.1.6.1.6.12.2.0',
    'gpon_speed_up': '1.3.6.1.4.1.37950.1.1.6.1.6.12.3.0',
    'gpon_speed_down': '1.3.6.1.4.1.37950.1.1.6.1.6.12.4.0',
    'gpon_speed_action': '1.3.6.1.4.1.37950.1.1.6.1.6.12.5.0',
    'gpon_speed_table': '1.3.6.1.4.1.37950.1.1.6.1.8.12.1',
    'gpon_mac_clean_pon': '1.3.6.1.4.1.37950.1.1.6.1.6.14.1.0',
    'gpon_mac_clean_onu': '1.3.6.1.4.1.37950.1.1.6.1.6.14.2.0',
    'gpon_mac_clean_action': '1.3.6.1.4.1.37950.1.1.6.1.6.14.3.0',
    'onu_catv_enable': '1.3.6.1.4.1.37950.1.1.5.11.8.3.32.0',
    'epon_catv_enable': '1.3.6.1.4.1.37950.1.1.5.11.3.1.2.3.0',

    # EPON Port Performance Table (ponPortPerformanceDataTable: 1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1)
    'epon_port_up_octets': '1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1.2',
    'epon_port_up_speed': '1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1.3',
    'pon_perf_up_octets': '1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1.2',
    'pon_perf_up_speed': '1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1.3',
    'pon_perf_up_max_band': '1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1.4',
    'pon_perf_up_proportion': '1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1.5',
    'pon_perf_up_ucast': '1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1.8',
    'pon_perf_up_bcast': '1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1.9',
    'pon_perf_up_mcast': '1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1.10',
    'pon_perf_up_crc': '1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1.11',
    'pon_perf_up_collisions': '1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1.14',
    'pon_perf_up_drops': '1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1.15',
    'pon_perf_down_octets': '1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1.23',
    'pon_perf_down_speed': '1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1.24',
    'pon_perf_down_max_band': '1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1.25',
    'pon_perf_down_proportion': '1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1.26',
    'pon_perf_down_ucast': '1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1.29',
    'pon_perf_down_bcast': '1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1.30',
    'pon_perf_down_mcast': '1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1.31',
    'pon_perf_down_crc': '1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1.32',
    'pon_perf_down_collisions': '1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1.35',
    'pon_perf_down_drops': '1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1.36',
    'pon_perf_down_bytes': '1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1.44',
    'pon_perf_up_bytes': '1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1.45',

    # EPON ONU Auth & Status Table 2 (onuAuthInfo2Table: 1.3.6.1.4.1.37950.1.1.5.11.1.25.1)
    # INDEX: authInfoPonNo2, authInfoOnuNo2 (<pon>.<onu>)
    'epon_onu_status': '1.3.6.1.4.1.37950.1.1.5.11.1.25.1.4',
    'epon_onu_mac': '1.3.6.1.4.1.37950.1.1.5.11.1.25.1.5',
    'epon_onu_descr': '1.3.6.1.4.1.37950.1.1.5.11.1.25.1.9',
    'epon_onu_loid': '1.3.6.1.4.1.37950.1.1.5.11.1.25.1.10',
    'epon_dereg_reason': '1.3.6.1.4.1.37950.1.1.5.11.1.25.1.15',

    # EPON ONU List Table (onuListTable: 1.3.6.1.4.1.37950.1.1.5.11.1.9.1)
    'epon_onulist_pon': '1.3.6.1.4.1.37950.1.1.5.11.1.9.1.2',
    'epon_onulist_llid': '1.3.6.1.4.1.37950.1.1.5.11.1.9.1.3',
    'epon_onulist_status': '1.3.6.1.4.1.37950.1.1.5.11.1.9.1.4',
    'epon_onulist_mac': '1.3.6.1.4.1.37950.1.1.5.11.1.9.1.5',

    # EPON ONU Auth Table 1 (onuAuthInfoTable: 1.3.6.1.4.1.37950.1.1.5.11.1.12.1)
    'epon_auth1_pon': '1.3.6.1.4.1.37950.1.1.5.11.1.12.1.2',
    'epon_auth1_onu': '1.3.6.1.4.1.37950.1.1.5.11.1.12.1.3',
    'epon_auth1_status': '1.3.6.1.4.1.37950.1.1.5.11.1.12.1.5',
    'epon_auth1_mac': '1.3.6.1.4.1.37950.1.1.5.11.1.12.1.6',
    'epon_auth1_type': '1.3.6.1.4.1.37950.1.1.5.11.1.12.1.7',
    'epon_auth1_exchange': '1.3.6.1.4.1.37950.1.1.5.11.1.12.1.8',
    'epon_auth1_desc': '1.3.6.1.4.1.37950.1.1.5.11.1.12.1.10',
    'epon_auth1_rtt': '1.3.6.1.4.1.37950.1.1.5.11.1.12.1.13',

    # EPON ONU SN & Hardware Info Table (onuSnInfoTable: 1.3.6.1.4.1.37950.1.1.5.11.2.1.2.1)
    # INDEX: onuSnInfoPonIndex, onuSnInfoOnuIndex (<pon>.<onu>)
    'epon_sn_vendor': '1.3.6.1.4.1.37950.1.1.5.11.2.1.2.1.3',
    'epon_sn_model': '1.3.6.1.4.1.37950.1.1.5.11.2.1.2.1.4',
    'epon_sn_id': '1.3.6.1.4.1.37950.1.1.5.11.2.1.2.1.5',
    'epon_sn_hw_ver': '1.3.6.1.4.1.37950.1.1.5.11.2.1.2.1.6',
    'epon_sn_sw_ver': '1.3.6.1.4.1.37950.1.1.5.11.2.1.2.1.7',

    # EPON Optical Diagnostics Table 1 (opmDiagInfoTable: 1.3.6.1.4.1.37950.1.1.5.11.2.1.8.1)
    # INDEX: opmDiagInfoPonIndex, opmDiagInfoOnuIndex (<pon>.<onu>)
    'epon_opt_info_table': '1.3.6.1.4.1.37950.1.1.5.11.2.1.8.1',
    'epon_opt_info_temp': '1.3.6.1.4.1.37950.1.1.5.11.2.1.8.1.3',
    'epon_opt_info_volt': '1.3.6.1.4.1.37950.1.1.5.11.2.1.8.1.4',
    'epon_opt_info_bias': '1.3.6.1.4.1.37950.1.1.5.11.2.1.8.1.5',
    'epon_opt_info_tx': '1.3.6.1.4.1.37950.1.1.5.11.2.1.8.1.6',
    'epon_opt_info_rx': '1.3.6.1.4.1.37950.1.1.5.11.2.1.8.1.7',

    # EPON ONU Optical Diagnostics Table 2 (onuOpmDiagTable: 1.3.6.1.4.1.37950.1.1.5.11.2.1.13.1)
    # INDEX: onuOpmDiagPonId, onuOpmDiageOnuId (<pon>.<onu>)
    'epon_opt_temp': '1.3.6.1.4.1.37950.1.1.5.11.2.1.13.1.3',
    'epon_opt_volt': '1.3.6.1.4.1.37950.1.1.5.11.2.1.13.1.4',
    'epon_opt_bias': '1.3.6.1.4.1.37950.1.1.5.11.2.1.13.1.5',
    'epon_opt_tx': '1.3.6.1.4.1.37950.1.1.5.11.2.1.13.1.6',
    'epon_opt_rx': '1.3.6.1.4.1.37950.1.1.5.11.2.1.13.1.7',

    # EPON ONU Count Table (onuNumberTable: 1.3.6.1.4.1.37950.1.1.5.11.1.27.1)
    # INDEX: onuNumberPon
    'epon_onu_number_table': '1.3.6.1.4.1.37950.1.1.5.11.1.27.1',
    'epon_onu_number_pon': '1.3.6.1.4.1.37950.1.1.5.11.1.27.1.1',
    'epon_onu_number_all': '1.3.6.1.4.1.37950.1.1.5.11.1.27.1.2',
    'epon_onu_number_online': '1.3.6.1.4.1.37950.1.1.5.11.1.27.1.3',

    # GPON ONU Count Table (gOnuNumberTable: 1.3.6.1.4.1.37950.1.1.6.1.1.18.1)
    # INDEX: gOnuNumberPon
    'gpon_onu_number_table': '1.3.6.1.4.1.37950.1.1.6.1.1.18.1',
    'gpon_onu_number_pon': '1.3.6.1.4.1.37950.1.1.6.1.1.18.1.1',
    'gpon_onu_number_all': '1.3.6.1.4.1.37950.1.1.6.1.1.18.1.2',
    'gpon_onu_number_online': '1.3.6.1.4.1.37950.1.1.6.1.1.18.1.3',

    # EPON RTT / Fiber Distance Table (onuRttTable: 1.3.6.1.4.1.37950.1.1.5.11.1.17.1.3)
    'epon_distance': '1.3.6.1.4.1.37950.1.1.5.11.1.17.1.3',
    'epon_auth2_dist': '1.3.6.1.4.1.37950.1.1.5.11.1.25.1.17',

    # PON MAC Forwarding Table Candidates
    'pon_mac_table': '1.3.6.1.4.1.37950.1.1.5.10.3.5.1',
    'syro_mac_addr_table': '1.3.6.1.4.1.37950.1.1.5.10.3.2.1',
    'syro_mac_addr1_table': '1.3.6.1.4.1.37950.1.1.5.10.3.12.1',

    # GPON Hardware ONU MAC Table (priOnuInfoOnuMac: 1.3.6.1.4.1.37950.1.1.6.1.8.1.1.5)
    'gpon_onu_mac': '1.3.6.1.4.1.37950.1.1.6.1.8.1.1.5',

    # BDCOM Enterprise Health & EPON OIDs (Enterprise 3320)
    'bdcom_cpu_load': '1.3.6.1.4.1.3320.9.183.1.1.2.1',
    'bdcom_cpu_alt': '1.3.6.1.4.1.3320.9.109.1.1.1.1.1',
    'bdcom_mem_load': '1.3.6.1.4.1.3320.9.183.1.1.3.1',
    'bdcom_mem_alt': '1.3.6.1.4.1.3320.9.109.1.1.1.2.1',
    'bdcom_temp': '1.3.6.1.4.1.3320.9.181.1.1.5.1',
    'bdcom_sfp_tx': '1.3.6.1.4.1.3320.101.9.1.1.5',
    'bdcom_sfp_temp': '1.3.6.1.4.1.3320.101.9.1.1.2',
    'bdcom_sfp_volt': '1.3.6.1.4.1.3320.101.9.1.1.3',
    'bdcom_sfp_bias': '1.3.6.1.4.1.3320.101.9.1.1.4',
    'bdcom_onu_mac': '1.3.6.1.4.1.3320.101.10.1.1.2',
    'bdcom_onu_llid': '1.3.6.1.4.1.3320.101.10.1.1.3',
    'bdcom_onu_status': '1.3.6.1.4.1.3320.101.10.1.1.7',
    'bdcom_onu_rtt': '1.3.6.1.4.1.3320.101.10.1.1.27',
    'bdcom_onu_opt_rx': '1.3.6.1.4.1.3320.101.10.5.1.5',
    'bdcom_onu_opt_tx': '1.3.6.1.4.1.3320.101.10.5.1.6',

    # China Telecom CTC EPON Standard OIDs (Enterprise 17409)
    'ctc_sfp_tx': '1.3.6.1.4.1.17409.2.3.3.1.1.5',
    'ctc_onu_mac': '1.3.6.1.4.1.17409.2.3.4.1.1.7',
    'ctc_onu_status': '1.3.6.1.4.1.17409.2.3.4.1.1.8',
    'ctc_onu_desc': '1.3.6.1.4.1.17409.2.3.4.1.1.2',
    'ctc_onu_opt_rx': '1.3.6.1.4.1.17409.2.3.4.3.1.2',
    'ctc_onu_opt_tx': '1.3.6.1.4.1.17409.2.3.4.3.1.1',
    'ctc_onu_opt_temp': '1.3.6.1.4.1.17409.2.3.4.3.1.6',
    'ctc_onu_opt_volt': '1.3.6.1.4.1.17409.2.3.4.3.1.5'
}

def clean_epon_mac(raw_val: Any) -> Tuple[str, str]:
    """
    Normalize raw EPON MAC address into (clean_sn, formatted_mac):
      clean_sn: 'E067B3112233' (for serial_number indexing)
      formatted_mac: 'e0:67:b3:11:22:33'
    Rejects sentinel / unprovisioned addresses (all-zero, all-F, or invalid length).
    Defect 27: Rejects multicast / broadcast addresses (bit 0 of first octet == 1).
    """
    if not raw_val:
        return '', ''
    formatted = BaseAdapter.extract_mac_address(raw_val)
    if formatted:
        clean = re.sub(r'[^0-9A-Fa-f]', '', formatted).upper()
        if len(clean) == 12:
            if clean in ('000000000000', 'FFFFFFFFFFFF') or not clean.replace('0', '') or not clean.replace('F', ''):
                return '', ''
            # Defect 27: Reject multicast / broadcast MACs (bit 0 of byte 0 == 1)
            try:
                first_byte = int(clean[:2], 16)
                if first_byte & 1 == 1:
                    return '', ''
            except Exception:
                pass
            return clean, formatted

    # Direct fallback for plain hex / raw strings
    clean = ''
    if isinstance(raw_val, (bytes, bytearray)):
        if len(raw_val) == 6:
            clean = raw_val.hex().upper()
        else:
            try:
                dec = raw_val.decode('ascii', errors='ignore').strip()
                clean = re.sub(r'[^0-9A-Fa-f]', '', dec).upper()
            except Exception:
                clean = raw_val.hex().upper()
    else:
        raw_str = str(raw_val).strip()
        if raw_str.startswith(('0x', '0X')):
            raw_str = raw_str[2:]
        clean = re.sub(r'[^0-9A-Fa-f]', '', raw_str).upper()

    if len(clean) >= 12:
        clean = clean[:12]
        if clean in ('000000000000', 'FFFFFFFFFFFF') or not clean.replace('0', '') or not clean.replace('F', ''):
            return '', ''
        # Defect 27: Reject multicast MACs
        try:
            first_byte = int(clean[:2], 16)
            if first_byte & 1 == 1:
                return '', ''
        except Exception:
            pass
        formatted = ':'.join(clean[i:i+2].lower() for i in range(0, 12, 2))
        return clean, formatted
    return '', ''

def _parse_optical_dbm(raw_val: Any, is_rx: bool = False) -> Optional[float]:
    """Parse raw optical sensor value (GPON & EPON), handling strings, units, sentinels, hex, and scaling."""
    if raw_val is None:
        return None

    val = None
    has_explicit_decimal = False
    is_microwatt = False
    is_milliwatt = False
    is_nanowatt = False

    if isinstance(raw_val, str):
        raw_str = raw_val.strip().strip('\x00')
        if not raw_str or any(s in raw_str.lower() for s in ('n/a', 'offline', 'null', 'none', '--', 'invalid', 'down', 'los')):
            return None

        # Priority 1: Check if raw_str contains an explicit dBm reading,
        # e.g. "0.01 mW (-20.22 dBm)", "-20.22 dBm", "1.65 mW (2.16 dBm)", "(2.16 dBm)"
        m_dbm = re.search(r'([-+]?\d+(?:\.\d+)?)\s*(?:dbm)', raw_str, re.IGNORECASE)
        if m_dbm:
            try:
                dbm_cand = float(m_dbm.group(1))
                if -45.0 <= dbm_cand <= 10.0:
                    return round(dbm_cand, 2)
                val = dbm_cand
                has_explicit_decimal = True
            except Exception:
                pass

        raw_lower = raw_str.lower()

        # Check for power units first
        if any(u in raw_lower for u in ('uw', 'µw', 'μw', 'microwatt')):
            is_microwatt = True
        elif 'mw' in raw_lower and 'dbm' not in raw_lower:
            is_milliwatt = True
        elif 'nw' in raw_lower:
            is_nanowatt = True

        # Check if raw_str indicates darkness / receiver noise floor e.g. '< 0.01' or '<0.01'
        if '<' in raw_str and any(thresh in raw_str for thresh in ('0.01', '0.00', '0.1')):
            return None

        # Check if raw_str is a signed hex integer (e.g. 'f6d7' = -2345, 'ff1a' = -230)
        # Must not be a signed decimal integer like '-1914' or '2345'
        if not raw_str.startswith(('-', '+')) and not raw_str.isdigit():
            clean_hex = raw_str.replace(':', '').replace('-', '').replace(' ', '')
            if (len(clean_hex) in (4, 8) and
                    all(c in '0123456789abcdefABCDEF' for c in clean_hex) and
                    any(c in 'abcdefABCDEF' for c in clean_hex) and
                    not any(u in raw_lower for u in ('dbm', 'w', 'v'))):
                try:
                    b = bytes.fromhex(clean_hex)
                    val = float(int.from_bytes(b, byteorder='big', signed=True))
                except Exception:
                    pass

        if val is None:
            if re.search(r'[-+]?\d+\.\d+', raw_str):
                has_explicit_decimal = True
            m = re.search(r'[-+]?\d+(?:\.\d+)?', raw_str)
            if m:
                try:
                    val = float(m.group(0))
                except Exception:
                    return None
            else:
                return None
    elif isinstance(raw_val, (bytes, bytearray)):
        # First attempt decoding as ASCII/UTF-8 string (handles b"2.15", b"-21.50 dBm", b"1.85", b"7.15 uW")
        try:
            dec = raw_val.decode('utf-8', errors='ignore').strip().strip('\x00')
            if dec and any(c.isdigit() for c in dec):
                parsed = _parse_optical_dbm(dec, is_rx=is_rx)
                if parsed is not None:
                    return parsed
        except Exception:
            pass

        # Fallback to signed binary integer only when ASCII decoding fails
        if len(raw_val) in (2, 4):
            val = float(int.from_bytes(raw_val, byteorder='big', signed=True))
        else:
            return None
    elif isinstance(raw_val, float):
        val = raw_val
        if not val.is_integer():
            has_explicit_decimal = True
    else:
        try:
            val = float(raw_val)
        except (ValueError, TypeError):
            return None

    if val is None:
        return None

    # Defect 107: Handle BDCOM/C-Data unsigned 16-bit wrap-around for negative values (e.g. 63536 -> -2000 -> -20.0 dBm)
    if 32768 <= val <= 65534:
        val = val - 65536

    # Sentinel checks: -100, 100, 65535, -65535, 32767, -32768, 2147483647, -2147483648
    if val in (65535, -65535, 32767, -32768, 2147483647, -2147483648, -100.0, 100.0) or int(val) in (65535, -65535, 32767, -32768, 2147483647, -2147483648):
        return None

    # 0.0 reading sentinel (dark fiber / unlit photodiode / uninitialized DDM)
    if val == 0.0:
        return None

    # 1. Micro-watt conversion (EPON onuOpmDiagTable / CTC EPON)
    # Defect 8 & 29: Convert microwatts to dBm via 10*log10(uW / 1000.0)
    if is_microwatt:
        if val <= 0.01:
            return None
        try:
            dbm = 10.0 * math.log10(val / 1000.0)
            if -45.0 <= dbm <= 10.0:
                return round(dbm, 2)
            return None
        except Exception:
            return None

    # 2. Milli-watt conversion
    if is_milliwatt:
        if val <= 0.00001:
            return None
        try:
            dbm = 10.0 * math.log10(val)
            if -45.0 <= dbm <= 10.0:
                return round(dbm, 2)
            return None
        except Exception:
            return None

    # 3. Nano-watt conversion
    if is_nanowatt:
        if val <= 10.0:
            return None
        try:
            dbm = 10.0 * math.log10(val / 1000000.0)
            if -45.0 <= dbm <= 10.0:
                return round(dbm, 2)
            return None
        except Exception:
            return None

    # 4. If already an explicit decimal number within standard operating window (-45.0 to +10.0 dBm)
    # Defect 8: Positive optical power > 10.0 dBm is invalid for PON access transceivers
    if has_explicit_decimal and -45.0 <= val <= 10.0:
        return round(val, 2)

    # Defect 90: Handle C-Data GPON +40 dBm offset on Rx power (offset from -40 dBm)
    if is_rx and has_explicit_decimal and 10.0 < val <= 39.0 and -45.0 <= (val - 40.0) <= -1.0:
        return round(val - 40.0, 2)

    # Refined Scaling Engine for integer MIB telemetry:
    # Defect 90: Check C-Data raw integer hundredths offset on Rx power (e.g. 2050 -> 20.5 - 40.0 = -19.5 dBm)
    if is_rx and 1000.0 <= val < 4000.0 and -45.0 <= ((val / 100.0) - 40.0) <= -1.0:
        val = (val / 100.0) - 40.0
    # 1. Ten-thousandths (0.0001 dBm resolution, e.g. -234500 -> -23.45 dBm, 22700 -> 2.27 dBm)
    elif abs(val) >= 50000:
        val = val / 10000.0
    # 2. Thousandths (0.001 dBm resolution, e.g. -23450 -> -23.45 dBm, 2270 -> 2.27 dBm, -8500 -> -8.5 dBm)
    elif val <= -7000.0 or val >= 700.0:
        val = val / 1000.0
    # 3. Hundredths (0.01 dBm resolution, e.g. -2345 -> -23.45 dBm, -1914 -> -19.14 dBm, -850 -> -8.50 dBm, 115 -> 1.15 dBm, 250 -> 2.50 dBm)
    elif val <= -600.0 or (70.0 <= val < 700.0):
        val = val / 100.0
    # 4. Tenths (0.1 dBm resolution, e.g. -285 -> -28.5 dBm, -191 -> -19.1 dBm, -320 -> -32.0 dBm, 25 -> 2.5 dBm, 45 -> 4.5 dBm)
    elif (-600.0 < val <= -50.0) or (15.0 < val < 70.0):
        val = val / 10.0

    # Defect 23 & 29: Physical optical Rx/Tx window: -45.0 dBm (noise floor) to +10.0 dBm (max Tx)
    if -45.0 <= val <= 10.0:
        return round(val, 2)
    return None

def _parse_temp(raw_val: Any) -> Optional[float]:
    """Parse optical transceiver temperature in degrees Celsius (Defect 24: bounds -40.0C to 100.0C)."""
    if raw_val is None:
        return None
    try:
        if isinstance(raw_val, (int, float)):
            f = float(raw_val)
        else:
            raw_s = str(raw_val).strip()
            if re.match(r'^[-+]?\d+(?:\.\d+)?$', raw_s):
                f = float(raw_s)
            else:
                dec = decode_telecom_string(raw_val)
                m = re.search(r'[-+]?\d+(?:\.\d+)?', dec)
                if not m:
                    return None
                f = float(m.group(0))
        # Sentinel checks
        if f in (65535, -65535, 32767, -32768, 2147483647, -2147483648):
            return None
        # Hundredths of degree Celsius (e.g. 4250 -> 42.5 C)
        if abs(f) >= 200:
            f = f / 100.0
        # Tenths of degree Celsius (e.g. 425 -> 42.5 C)
        elif 120 < abs(f) < 200:
            f = f / 10.0
        # Defect 24: Enforce physical SFP operating limits (-40C to 100C)
        if -40.0 <= f <= 100.0:
            return round(f, 1)
    except Exception:
        pass
    return None

def _parse_volt(raw_val: Any) -> Optional[float]:
    """Parse optical transceiver voltage in Volts (Defect 25: bounds 0.5V to 6.0V)."""
    if raw_val is None:
        return None
    try:
        if isinstance(raw_val, (int, float)):
            v = float(raw_val)
        else:
            raw_s = str(raw_val).strip()
            if re.match(r'^[-+]?\d+(?:\.\d+)?$', raw_s):
                v = float(raw_s)
            else:
                dec = decode_telecom_string(raw_val)
                m = re.search(r'[-+]?\d+(?:\.\d+)?', dec)
                if not m:
                    return None
                v = float(m.group(0))
        if v > 100:
            v = v / 1000.0
        # Defect 25: Physical supply rail boundaries (0.5V to 6.0V)
        if 0.5 <= v <= 6.0:
            return round(v, 2)
    except Exception:
        pass
    return None

def _parse_bias(raw_val: Any) -> Optional[float]:
    """Parse optical transceiver laser bias current in mA (handles uA scaling and strings)."""
    if raw_val is None:
        return None
    try:
        dec = decode_telecom_string(raw_val).strip()
        if not dec or any(s in dec.lower() for s in ('n/a', 'offline', 'null', 'none', '--', 'invalid')):
            return None
        m = re.search(r'[-+]?\d+(?:\.\d+)?', dec)
        if not m:
            return None
        b = float(m.group(0))
        if b in (65535, -65535, 32767, -32768, 2147483647, -2147483648) or b < 0:
            return None
        low = dec.lower()
        if 'ua' in low or 'µa' in low:
            b = b / 1000.0
        elif b > 250.0:
            b = b / 1000.0
        if 0.0 <= b <= 250.0:
            return round(b, 2)
    except Exception:
        pass
    return None

def _parse_dist(raw_val: Any) -> Optional[int]:
    """Parse optical loop distance in meters (Defects 28, 91, 127: handles decameters and bounds 0 to 50,000m)."""
    if raw_val is None:
        return None
    try:
        raw_str = str(raw_val).lower().strip()
        m = re.search(r'\d+', raw_str)
        if m:
            d = int(m.group(0))
            # Defect 91: Handle decameters (dam, 10m units)
            if 'dam' in raw_str or 'decameter' in raw_str:
                d = d * 10
            # Defects 28 & 127: Reject invalid loop distances and outliers (>50km on access PON)
            if 0 < d <= 50000:
                return d
    except Exception:
        pass
    return None

def _parse_psu_status(raw_val: Any) -> Optional[int]:
    """Parse PSU telemetry: 1 = normal/on, 0 = fault/failed, None = not installed/absent (Defect 95)."""
    if raw_val is None:
        return None
    s = str(raw_val).strip().lower()
    if not s or s in ('null', 'none', '-', '--', 'notpresent', 'absent', 'empty', 'uninstalled', 'not_present', 'not_installed', '-1'):
        return None
    if s in ('1', 'on', 'ok', 'normal', 'active', 'good', 'up'):
        return 1
    if s in ('0', 'off', 'fault', 'failed', 'error', 'down', 'bad'):
        return 0
    try:
        iv = int(s)
        if iv == 1:
            return 1
        elif iv == 0:
            return 0
    except Exception:
        pass
    return None

class SyrotechAdapter(GenericAdapter):
    """Production adapter for SyROtech GPON/EPON standalone chassis."""

    _optical_cache: Dict[str, Tuple[float, List[Dict[str, Any]]]] = {}
    _optical_lock = threading.Lock()
    _device_optical_in_flight: Dict[str, threading.Event] = {}
    _device_optical_in_flight_lock = threading.Lock()

    @staticmethod
    def _parse_oid_index(oid_str: str, base_oid: str = '') -> Tuple[Optional[int], Optional[int]]:
        """
        Universal, resilient OID index parser for GPON & EPON subtrees.
        Correctly extracts (pon_port_num, onu_index) across:
        - CTC 2.1 / 3.0 standard 32-bit ifIndex (Defect 3 & 45):
          ifIndex = (slot << 24) | (subslot << 20) | (port << 16) | (llid << 8)
          or BDCOM (port << 8) | llid
        - 4-part: [slot, pon, onu, uni] -> (pon, onu) e.g. 0.1.7.1 -> (1, 7)
        - 3-part: [slot, pon, onu] -> (pon, onu) e.g. 2.1.7 -> (1, 7) (Defect 4: multi-slot chassis)
        - 2-part: [pon, onu] -> (pon, onu) e.g. 1.7 -> (1, 7)
        - ifIndex / single-part: -> (1, onu)
        """
        oid_clean = str(oid_str).strip('.')
        base_clean = str(base_oid).strip('.') if base_oid else ''
        suffix = oid_clean
        if base_clean and oid_clean.startswith(base_clean):
            suffix = oid_clean[len(base_clean):].lstrip('.')

        parts = [int(p) for p in suffix.split('.') if p.isdigit()]
        if not parts:
            return None, None

        if len(parts) >= 12 and parts[0] == 1 and parts[1] == 3 and parts[2] == 6:
            for prefix_len in [15, 14, 13, 12]:
                if len(parts) > prefix_len:
                    parts = parts[prefix_len:]
                    break

        if len(parts) >= 4:
            # Multi-part chassis indices:
            # Case A: Explicit chassis slot prefix 0 e.g. [slot=0, pon, onu, channel/uni]
            if parts[0] == 0 and 1 <= parts[1] <= 64 and 1 <= parts[2] <= 128:
                return parts[1], parts[2]
            # Case B: Standard [pon, onu, channel/subindex, ...]
            if 1 <= parts[0] <= 64 and 1 <= parts[1] <= 128:
                return parts[0], parts[1]
            if 1 <= parts[-3] <= 64 and 1 <= parts[-2] <= 128:
                return parts[-3], parts[-2]
            return parts[-2], parts[-1]
        elif len(parts) == 3:
            # 3-part indices:
            # Case A: Explicit chassis slot prefix 0 e.g. [slot=0, pon, onu]
            if parts[0] == 0 and 1 <= parts[1] <= 64 and 1 <= parts[2] <= 128:
                return parts[1], parts[2]
            # Case B: Standard [pon, onu, channel/subindex] where channel <= 8 e.g. [4, 47, 1] or [2, 10, 1]
            if 1 <= parts[0] <= 64 and 1 <= parts[1] <= 128 and parts[2] <= 8:
                return parts[0], parts[1]
            # Case C: Modular chassis slot or column prefix e.g. [col/slot, pon, onu] e.g. [3, 1, 9]
            if 0 <= parts[0] <= 16 and 1 <= parts[1] <= 64 and 1 <= parts[2] <= 128:
                return parts[1], parts[2]
            return parts[-2], parts[-1]
        elif len(parts) == 2:
            p_val, o_val = parts[0], parts[1]
            # Defect 3 & 45: Decode 32-bit CTC ifIndex or 16-bit encoded port
            if p_val > 1000:
                ctc_port = (p_val >> 16) & 0xFF
                ctc_llid = (p_val >> 8) & 0xFF
                if 1 <= ctc_port <= 64:
                    p_val = ctc_port
                    if (o_val == 0 or o_val == 1) and ctc_llid >= 1:
                        o_val = ctc_llid
                else:
                    bdcom_port = (p_val >> 8) & 0xFF
                    if 1 <= bdcom_port <= 64:
                        p_val = bdcom_port
                        if o_val == 0 and (parts[0] & 0xFF) >= 1:
                            o_val = parts[0] & 0xFF
                    else:
                        p_val = (p_val & 0xFF) or 1
            return p_val, o_val
        elif len(parts) == 1:
            val = parts[0]
            if val > 1000:
                # CTC 32-bit ifIndex: (slot << 24) | (subslot << 20) | (port << 16) | (llid << 8)
                ctc_port = (val >> 16) & 0xFF
                ctc_llid = (val >> 8) & 0xFF
                if 1 <= ctc_port <= 64:
                    if 1 <= ctc_llid <= 128:
                        return ctc_port, ctc_llid
                    low_b = val & 0xFF
                    if 1 <= low_b <= 128:
                        return ctc_port, low_b
                    return ctc_port, 1
                bdcom_port = (val >> 8) & 0xFF
                bdcom_llid = val & 0xFF
                if 1 <= bdcom_port <= 64 and 1 <= bdcom_llid <= 128:
                    return bdcom_port, bdcom_llid
            elif val > 256:
                bdcom_port = (val >> 8) & 0xFF
                bdcom_llid = val & 0xFF
                if 1 <= bdcom_port <= 64 and 1 <= bdcom_llid <= 128:
                    return bdcom_port, bdcom_llid
            return 1, val
        return None, None

    def _safe_probe(self, oid: str, timeout: float = 1.5, retries: int = 1) -> bool:
        """Safely probe if an OID subtree exists without crashing on mocks without get_next (Defect 6 & 84)."""
        clean_oid = str(oid).strip('.')
        has_get_next = hasattr(self.snmp, 'get_next') and not hasattr(self.snmp, '_mock_return_value')
        if has_get_next:
            try:
                probe = self.snmp.get_next(self.ip_address, self.community, clean_oid, port=self.port, timeout=timeout, retries=retries)
                if probe and probe[0]:
                    p_oid = str(probe[0]).lstrip('.')
                    return bool(p_oid.startswith(clean_oid + '.') or p_oid == clean_oid)
            except Exception:
                pass
        # Fallback probe via 1-row bulk_walk only if get_next is unavailable or threw an exception
        if hasattr(self.snmp, 'bulk_walk'):
            try:
                try:
                    rows = self.snmp.bulk_walk(self.ip_address, self.community, clean_oid, port=self.port, timeout=timeout, retries=retries, max_rows=1)
                except TypeError:
                    rows = self.snmp.bulk_walk(self.ip_address, self.community, clean_oid, port=self.port)
                if rows and len(rows) > 0:
                    first_oid = str(rows[0][0]).lstrip('.')
                    return bool(first_oid.startswith(clean_oid + '.') or first_oid == clean_oid)
            except Exception:
                return False
        return False

    def reset_telemetry_cache(self) -> None:
        """Purge internal adapter state and cached telemetry when mode changes (Defect 85)."""
        self._is_epon_detected = None
        self._epon_branch = None
        self._gpon_branch = None

    def _get_epon_branch(self) -> str:
        """
        Dynamically determine whether target EPON OLT chassis mounts eponMgt subtree at:
        - 1.3.6.1.4.1.37950.1.1.5.12 (V-SOL / V1600D / modern SyROtech EPON)
        - 1.3.6.1.4.1.37950.1.1.5.11 (Classic SyROtech EPON)
        Caches result per adapter instance.
        """
        if getattr(self, '_epon_branch', None):
            return self._epon_branch

        # Rapid probe (.12 modern first, then .11 legacy)
        if (
            self._safe_probe('1.3.6.1.4.1.37950.1.1.5.12.1.25.1.4', timeout=2.0) or
            self._safe_probe('1.3.6.1.4.1.37950.1.1.5.12.1.12.1.5', timeout=2.0) or
            self._safe_probe('1.3.6.1.4.1.37950.1.1.5.12.2.1.8.1.7', timeout=2.0)
        ):
            self._epon_branch = '1.3.6.1.4.1.37950.1.1.5.12'
            return self._epon_branch

        if (
            self._safe_probe('1.3.6.1.4.1.37950.1.1.5.11.1.25.1.4', timeout=2.0) or
            self._safe_probe('1.3.6.1.4.1.37950.1.1.5.11.1.12.1.5', timeout=2.0) or
            self._safe_probe('1.3.6.1.4.1.37950.1.1.5.11.2.1.8.1.7', timeout=2.0)
        ):
            self._epon_branch = '1.3.6.1.4.1.37950.1.1.5.11'
            return self._epon_branch

        self._epon_branch = '1.3.6.1.4.1.37950.1.1.5.12' if self._safe_probe('1.3.6.1.4.1.37950.1.1.5.12', timeout=2.0) else '1.3.6.1.4.1.37950.1.1.5.11'
        return self._epon_branch

    def _epon_oid(self, sub_oid: str) -> str:
        """Dynamically map EPON sub-tree OIDs to active branch (.11 or .12)."""
        branch = self._get_epon_branch()
        target = SYRO_OIDS.get(sub_oid, sub_oid)
        if '1.3.6.1.4.1.37950.1.1.5.11' in target:
            return target.replace('1.3.6.1.4.1.37950.1.1.5.11', branch, 1)
        if target.startswith('1.3.6.1.4.1.37950.1.1.5.12'):
            return target.replace('1.3.6.1.4.1.37950.1.1.5.12', branch, 1)
        if target.startswith('.'):
            return f"{branch}{target}"
        return target

    def _get_gpon_branch(self) -> str:
        """
        Dynamically determine whether target GPON OLT chassis mounts gponMgt subtree at:
        - 1.3.6.1.4.1.37950.1.1.6.1.1 (Standard SyROtech GPON)
        - 1.3.6.1.4.1.37950.1.1.5.12.2.1 (Alternate V-SOL / Legacy SyROtech GPON firmware)
        Caches result per adapter instance.
        """
        if getattr(self, '_gpon_branch', None):
            return self._gpon_branch

        if (
            self._safe_probe('1.3.6.1.4.1.37950.1.1.6.1.1.1', timeout=2.5, retries=2) or
            self._safe_probe('1.3.6.1.4.1.37950.1.1.6.1.1.2', timeout=2.5, retries=2) or
            self._safe_probe('1.3.6.1.4.1.37950.1.1.6.1.1.3', timeout=2.5, retries=2) or
            self._safe_probe('1.3.6.1.4.1.37950.1.1.6.1.1.5', timeout=2.5, retries=2)
        ):
            self._gpon_branch = '1.3.6.1.4.1.37950.1.1.6.1.1'
            return self._gpon_branch

        if (
            self._safe_probe('1.3.6.1.4.1.37950.1.1.5.12.2.1.1', timeout=2.5, retries=2) or
            self._safe_probe('1.3.6.1.4.1.37950.1.1.5.12.2.1.2', timeout=2.5, retries=2) or
            self._safe_probe('1.3.6.1.4.1.37950.1.1.5.12.2.1.8', timeout=2.5, retries=2)
        ):
            self._gpon_branch = '1.3.6.1.4.1.37950.1.1.5.12.2.1'
            return self._gpon_branch

        self._gpon_branch = '1.3.6.1.4.1.37950.1.1.6.1.1'
        return self._gpon_branch

    def _gpon_oid(self, sub_oid: str) -> str:
        """Dynamically map GPON sub-tree OIDs to active branch (.1.1.6.1.1 or .1.1.5.12.2.1)."""
        branch = self._get_gpon_branch()
        target = SYRO_OIDS.get(sub_oid, sub_oid)
        if '1.3.6.1.4.1.37950.1.1.6.1.1' in target:
            return target.replace('1.3.6.1.4.1.37950.1.1.6.1.1', branch, 1)
        if target.startswith('1.3.6.1.4.1.37950.1.1.5.12.2.1'):
            return target.replace('1.3.6.1.4.1.37950.1.1.5.12.2.1', branch, 1)
        if target.startswith('.'):
            return f"{branch}{target}"
        return target

    def _is_epon_chassis(self) -> bool:
        """Detect whether target device is an EPON or GPON chassis."""
        if hasattr(self, '_is_epon_detected') and self._is_epon_detected is not None:
            return self._is_epon_detected

        d_type = getattr(self.device, 'device_type', '') or ''
        model = getattr(self.device, 'model', '') or ''
        name = getattr(self.device, 'name', '') or ''
        desc = getattr(self.device, 'description', '') or ''
        tags = getattr(self.device, 'tags', '') or ''

        # 1. Authoritative: Direct device_type check
        if d_type and ('epon' in d_type.lower() or 'gepon' in d_type.lower()):
            self._is_epon_detected = True
            return True
        if d_type and ('gpon' in d_type.lower()):
            self._is_epon_detected = False
            return False

        # 2. Check name and model explicitly
        name_u = name.upper()
        model_u = model.upper()
        if 'EPON' in name_u or 'GEPON' in name_u:
            self._is_epon_detected = True
            return True
        if any(k in model_u for k in ['EPON', 'GEPON', '1600D', '1600E', 'FD1104', 'FD1208', 'DBC-EPON', 'BDCOM-EPON']):
            self._is_epon_detected = True
            return True
        if 'GPON' in name_u:
            self._is_epon_detected = False
            return False
        if any(k in model_u for k in ['GPON', '1600G', 'FD1608', 'FD1616']):
            self._is_epon_detected = False
            return False

        # 3. Check configured/existing PON ports on device (defensive against DetachedInstanceError)
        try:
            if hasattr(self.device, 'pon_ports') and self.device.pon_ports:
                port_names = [str(getattr(p, 'name', '') or '').upper() for p in self.device.pon_ports]
                if any('EPON' in pn for pn in port_names):
                    self._is_epon_detected = True
                    return True
                if any('GPON' in pn for pn in port_names):
                    self._is_epon_detected = False
                    return False
        except Exception:
            pass

        try:
            dev_id = getattr(self.device, 'id', None)
            if dev_id:
                from app.models_network import OLTPonPort
                db_ports = OLTPonPort.query.filter_by(olt_id=dev_id).all()
                if db_ports:
                    pnames = [str(p.name or '').upper() for p in db_ports]
                    if any('EPON' in pn for pn in pnames):
                        self._is_epon_detected = True
                        return True
                    if any('GPON' in pn for pn in pnames):
                        self._is_epon_detected = False
                        return False
        except Exception:
            pass

        # 4. Check description and tags
        text = f"{desc} {tags}".upper()
        if 'EPON' in text or 'GEPON' in text:
            self._is_epon_detected = True
            return True
        if 'GPON' in text:
            self._is_epon_detected = False
            return False

        # 5. Check device capabilities or sys_model
        sys_model = str((getattr(self.device, 'capabilities', None) or {}).get('model', '')).upper()
        if 'EPON' in sys_model or 'GEPON' in sys_model:
            self._is_epon_detected = True
            return True
        if 'GPON' in sys_model:
            self._is_epon_detected = False
            return False

        # 6. Live SNMP interrogation
        if self.is_snmp_responsive():
            try:
                # Check sysDescr
                sys_descr_res = self.snmp.get(self.ip_address, self.community, '1.3.6.1.2.1.1.1.0', port=self.port, timeout=2.0)
                if sys_descr_res and sys_descr_res[0]:
                    s_desc = str(sys_descr_res[2] or '').upper()
                    if any(k in s_desc for k in ['EPON', 'GEPON', 'BDCOM', '1600D', '1600E', 'FD1104', 'FD1208']):
                        self._is_epon_detected = True
                        return True
                    if 'GPON' in s_desc:
                        self._is_epon_detected = False
                        return False

                # Probe SyROtech GPON tables FIRST (primary and alternate GPON subtrees)
                if (
                    self._safe_probe('1.3.6.1.4.1.37950.1.1.6.1.1.1', timeout=2.5, retries=2) or
                    self._safe_probe('1.3.6.1.4.1.37950.1.1.6.1.1.2', timeout=2.5, retries=2) or
                    self._safe_probe('1.3.6.1.4.1.37950.1.1.6.1.1.3', timeout=2.5, retries=2) or
                    self._safe_probe('1.3.6.1.4.1.37950.1.1.6.1.1.5', timeout=2.5, retries=2) or
                    self._safe_probe('1.3.6.1.4.1.37950.1.1.5.12.2.1', timeout=2.5, retries=2)
                ):
                    self._is_epon_detected = False
                    return False

                # Probe SyROtech / VSOL EPON auth/status/list tables (.12 and .11 dual-stack)
                if (
                    self._safe_probe('1.3.6.1.4.1.37950.1.1.5.12.1.25.1.4', timeout=2.5, retries=2) or
                    self._safe_probe('1.3.6.1.4.1.37950.1.1.5.12.1.25.1.5', timeout=2.5, retries=2) or
                    self._safe_probe('1.3.6.1.4.1.37950.1.1.5.12.1.12.1.6', timeout=2.5, retries=2) or
                    self._safe_probe('1.3.6.1.4.1.37950.1.1.5.11.1.25.1.4', timeout=2.5, retries=2) or
                    self._safe_probe('1.3.6.1.4.1.37950.1.1.5.11.1.25.1.5', timeout=2.5, retries=2) or
                    self._safe_probe('1.3.6.1.4.1.37950.1.1.5.11.1.9.1.5', timeout=2.5, retries=2) or
                    self._safe_probe('1.3.6.1.4.1.37950.1.1.5.11.1.12.1.6', timeout=2.5, retries=2)
                ):
                    self._is_epon_detected = True
                    return True

                # Probe BDCOM or CTC EPON tables
                if (
                    self._safe_probe('1.3.6.1.4.1.3320.101.10.1.1.2', timeout=2.5, retries=2) or
                    self._safe_probe('1.3.6.1.4.1.17409.2.3.4.1.1.7', timeout=2.5, retries=2)
                ):
                    self._is_epon_detected = True
                    return True
            except Exception:
                pass

        self._is_epon_detected = False
        return False

    def get_system_info(self) -> Dict[str, Any]:
        """Query official SyROtech systemInfo subtree with MIB-II fallback (Defects 92, 93, 95)."""
        if not self.is_snmp_responsive():
            return super().get_system_info()

        sys_oids = [
            SYRO_OIDS['sys_name'],
            SYRO_OIDS['firmware_version'],
            SYRO_OIDS['hardware_version'],
            SYRO_OIDS['mac_address'],
            SYRO_OIDS['running_time'],
            SYRO_OIDS['temperature'],
            SYRO_OIDS['serial_number'],
            SYRO_OIDS['model'],
            SYRO_OIDS['power1_status'],
            SYRO_OIDS['power2_status']
        ]

        sys_timeout = max(float(getattr(self.snmp, 'default_timeout', 3.0) or 3.0), 5.0)
        data = self.snmp.get(self.ip_address, self.community, sys_oids, port=self.port, timeout=sys_timeout)

        # Defect 92: If initial batch get returns empty or partial data, query remaining scalar OIDs concurrently
        if not data or not any(data.values()):
            data = {}
            with ThreadPoolExecutor(max_workers=4) as pool:
                fut_map = {
                    pool.submit(self.snmp.get, self.ip_address, self.community, oid, port=self.port, timeout=sys_timeout): oid
                    for oid in sys_oids
                }
                for f in as_completed(fut_map):
                    oid = fut_map[f]
                    try:
                        res = f.result()
                        if isinstance(res, tuple) and len(res) >= 3 and res[0]:
                            data[oid] = res[2]
                        elif isinstance(res, dict):
                            data.update(res)
                    except Exception:
                        pass

        is_epon = self._is_epon_chassis()
        sn = decode_telecom_string(data.get(SYRO_OIDS['serial_number']) or getattr(self.device, 'serial_number', '') or '')
        model_raw = data.get(SYRO_OIDS['model']) or getattr(self.device, 'model', '') or ''
        model = decode_telecom_string(model_raw)
        if model:
            m_mix = re.match(r'^([A-Za-z]{2,})([0-9A-Fa-f]{4,})$', model.strip())
            if m_mix and len(m_mix.group(2)) % 2 == 0:
                try:
                    tail_txt = bytes.fromhex(m_mix.group(2)).rstrip(b'\x00').decode('ascii')
                    if tail_txt and all(32 <= ord(ch) <= 126 for ch in tail_txt):
                        model = m_mix.group(1) + tail_txt
                except Exception:
                    pass
        fw = decode_telecom_string(data.get(SYRO_OIDS['firmware_version']) or getattr(self.device, 'firmware_version', '') or '')
        hw = decode_telecom_string(data.get(SYRO_OIDS['hardware_version']) or getattr(self.device, 'hardware_version', '') or '')
        mac_raw = data.get(SYRO_OIDS['mac_address']) or getattr(self.device, 'mac_address', '') or ''
        mac = self.extract_mac_address(mac_raw) or sanitize_telecom_text(mac_raw)
        name = decode_telecom_string(data.get(SYRO_OIDS['sys_name']) or getattr(self.device, 'name', '') or '')

        # Fallback to standard MIB-II sysDescr, sysName if enterprise scalars are blank
        if not fw or not name or not sn:
            with ThreadPoolExecutor(max_workers=2) as pool:
                f_d = pool.submit(self.snmp.get, self.ip_address, self.community, '1.3.6.1.2.1.1.1.0', port=self.port)
                f_n = pool.submit(self.snmp.get, self.ip_address, self.community, '1.3.6.1.2.1.1.5.0', port=self.port)
                try:
                    ok_d, _, d_val, _ = f_d.result()
                    if ok_d and d_val and not fw:
                        fw = str(d_val).strip()
                    if not sn and d_val:
                        m_sn = re.search(r'(?:SN|S/N|Serial)[\s:]*([A-Za-z0-9_-]{6,})', str(d_val), re.I)
                        if m_sn:
                            sn = m_sn.group(1).strip()
                except Exception:
                    pass
                try:
                    ok_n, _, n_val, _ = f_n.result()
                    if ok_n and n_val and not name:
                        name = str(n_val).strip()
                except Exception:
                    pass

        # Defect 93: Resilient running time parsing supporting unspaced units (e.g. 1Days14Hours)
        rt_str = str(data.get(SYRO_OIDS['running_time']) or '')
        uptime_sec = 0
        if rt_str and any(k in rt_str.lower() for k in ('day', 'hour', 'min', 'sec')):
            d_m = re.search(r'(\d+)\s*d(?:ays?)?', rt_str, re.I)
            h_m = re.search(r'(\d+)\s*h(?:ours?)?', rt_str, re.I)
            m_m = re.search(r'(\d+)\s*m(?:in(?:utes?)?)?', rt_str, re.I)
            s_m = re.search(r'(\d+)\s*s(?:ec(?:onds?)?)?', rt_str, re.I)
            d = int(d_m.group(1)) if d_m else 0
            h = int(h_m.group(1)) if h_m else 0
            mins = int(m_m.group(1)) if m_m else 0
            s = int(s_m.group(1)) if s_m else 0
            uptime_sec = (d * 86400) + (h * 3600) + (mins * 60) + s
        if not uptime_sec:
            ok_u, _, up_val, _ = self.snmp.get(self.ip_address, self.community, '1.3.6.1.2.1.1.3.0', port=self.port)
            if ok_u and up_val:
                uptime_sec = int(up_val / 100)

        # Defect 95: Power supply status distinguishing active (1), failed (0), and missing/uninstalled (None)
        p1 = _parse_psu_status(data.get(SYRO_OIDS['power1_status']))
        p2 = _parse_psu_status(data.get(SYRO_OIDS['power2_status']))

        return {
            'vendor': 'SyROtech',
            'model': str(model).strip(),
            'serial_number': str(sn).strip(),
            'firmware_version': str(fw).strip(),
            'hardware_version': str(hw).strip(),
            'mac_address': str(mac).strip(),
            'sys_name': str(name).strip(),
            'running_time': rt_str,
            'uptime_seconds': uptime_sec,
            'power1_status': p1,
            'power2_status': p2
        }

    def get_health(self) -> Dict[str, Any]:
        """Query genuine SyROtech CPU, Memory, and Temperature with multi-tier table fallbacks."""
        if not self.is_snmp_responsive():
            return {
                'cpu_usage': 0.0,
                'memory_usage': 0.0,
                'temperature': None,
                'uptime_seconds': 0
            }

        health_timeout = max(float(getattr(self.snmp, 'default_timeout', 3.0) or 3.0), 5.0)

        # 1. CPU Load
        cpu_usage = 0.0
        ok_c, _, c_val, _ = self.snmp.get(self.ip_address, self.community, SYRO_OIDS['cpu_load'], port=self.port, timeout=health_timeout)
        if ok_c and c_val is not None:
            try:
                v = float(c_val)
                if 0.0 <= v <= 100.0:
                    cpu_usage = round(v, 1)
            except Exception:
                pass

        # If static .0 OID was not available, walk SyROtech CPU subtree (1.3.6.1.4.1.37950.1.1.5.10.12.3)
        if not cpu_usage:
            cpu_walk = self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS.get('cpu_subtree', '1.3.6.1.4.1.37950.1.1.5.10.12.3'), port=self.port, max_rows=5)
            if cpu_walk:
                for _, val in cpu_walk:
                    try:
                        v = float(val)
                        if 0.0 <= v <= 100.0:
                            cpu_usage = round(v, 1)
                            break
                    except Exception:
                        pass

        # Try BDCOM CPU OIDs
        if not cpu_usage:
            ok_bc, _, bc_val, _ = self.snmp.get(self.ip_address, self.community, SYRO_OIDS.get('bdcom_cpu_load', '1.3.6.1.4.1.3320.9.183.1.1.2.1'), port=self.port, timeout=health_timeout)
            if not ok_bc or bc_val is None:
                ok_bc, _, bc_val, _ = self.snmp.get(self.ip_address, self.community, SYRO_OIDS.get('bdcom_cpu_alt', '1.3.6.1.4.1.3320.9.109.1.1.1.1.1'), port=self.port, timeout=health_timeout)
            if ok_bc and bc_val is not None:
                try:
                    v = float(bc_val)
                    if 0.0 <= v <= 100.0:
                        cpu_usage = round(v, 1)
                except Exception:
                    pass

        # Try HOST-RESOURCES-MIB hrProcessorLoad
        if not cpu_usage:
            cpu_rows = self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS.get('hr_processor_load', '1.3.6.1.2.1.25.3.3.1.2'), port=self.port, max_rows=16)
            if cpu_rows:
                loads = [float(v) for _, v in cpu_rows if v is not None and str(v).replace('.','').isdigit() and 0 <= float(v) <= 100]
                if loads:
                    cpu_usage = round(sum(loads) / len(loads), 1)

        # 2. Memory Load
        mem_usage = 0.0
        ok_m, _, m_val, _ = self.snmp.get(self.ip_address, self.community, SYRO_OIDS['memory_load'], port=self.port, timeout=health_timeout)
        if ok_m and m_val is not None:
            try:
                v = float(m_val)
                if 0.0 <= v <= 100.0:
                    mem_usage = round(v, 1)
            except Exception:
                pass

        # If static .0 OID was not available, walk SyROtech Memory subtree (1.3.6.1.4.1.37950.1.1.5.10.12.4)
        if not mem_usage:
            mem_walk = self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS.get('memory_subtree', '1.3.6.1.4.1.37950.1.1.5.10.12.4'), port=self.port, max_rows=5)
            if mem_walk:
                for _, val in mem_walk:
                    try:
                        v = float(val)
                        if 0.0 <= v <= 100.0:
                            mem_usage = round(v, 1)
                            break
                    except Exception:
                        pass

        # Try BDCOM Memory OIDs
        if not mem_usage:
            ok_bm, _, bm_val, _ = self.snmp.get(self.ip_address, self.community, SYRO_OIDS.get('bdcom_mem_load', '1.3.6.1.4.1.3320.9.183.1.1.3.1'), port=self.port, timeout=health_timeout)
            if not ok_bm or bm_val is None:
                ok_bm, _, bm_val, _ = self.snmp.get(self.ip_address, self.community, SYRO_OIDS.get('bdcom_mem_alt', '1.3.6.1.4.1.3320.9.109.1.1.1.2.1'), port=self.port, timeout=health_timeout)
            if ok_bm and bm_val is not None:
                try:
                    v = float(bm_val)
                    if 0.0 <= v <= 100.0:
                        mem_usage = round(v, 1)
                except Exception:
                    pass

        # Try HOST-RESOURCES-MIB hrStorageTable
        if not mem_usage:
            storage_sizes = dict(self.snmp.bulk_walk(self.ip_address, self.community, '1.3.6.1.2.1.25.2.3.1.5', port=self.port, max_rows=32))
            storage_used = dict(self.snmp.bulk_walk(self.ip_address, self.community, '1.3.6.1.2.1.25.2.3.1.6', port=self.port, max_rows=32))
            for oid, size in storage_sizes.items():
                if size and size > 0:
                    idx = oid.split('.')[-1]
                    used = storage_used.get(f"1.3.6.1.2.1.25.2.3.1.6.{idx}") or storage_used.get(idx)
                    if used is not None and used > 0:
                        pct = round((float(used) / float(size)) * 100.0, 1)
                        if 0.0 < pct <= 100.0:
                            mem_usage = pct
                            break

        # 3. Temperature (Defect 94: handle trailing unit strings e.g. "42 C")
        temp_celsius = None
        ok_t, _, t_val, _ = self.snmp.get(self.ip_address, self.community, SYRO_OIDS['temperature'], port=self.port, timeout=health_timeout)
        if ok_t and t_val is not None:
            temp_celsius = _parse_temp(t_val)

        if temp_celsius is None:
            # Walk SyROtech Temperature subtree (1.3.6.1.4.1.37950.1.1.5.10.12.5.9)
            temp_walk = self.snmp.bulk_walk(self.ip_address, self.community, '1.3.6.1.4.1.37950.1.1.5.10.12.5.9', port=self.port, max_rows=5)
            if temp_walk:
                for _, val in temp_walk:
                    temp_cand = _parse_temp(val)
                    if temp_cand is not None:
                        temp_celsius = temp_cand
                        break

        if temp_celsius is None:
            # BDCOM Temperature
            ok_bt, _, bt_val, _ = self.snmp.get(self.ip_address, self.community, SYRO_OIDS.get('bdcom_temp', '1.3.6.1.4.1.3320.9.181.1.1.5.1'), port=self.port, timeout=health_timeout)
            if ok_bt and bt_val is not None:
                temp_celsius = _parse_temp(bt_val)

        if temp_celsius is None:
            # Entity Sensor MIB (1.3.6.1.2.1.99.1.1.1.4)
            ent_rows = self.snmp.bulk_walk(self.ip_address, self.community, '1.3.6.1.2.1.99.1.1.1.4', port=self.port, max_rows=16)
            if ent_rows:
                for _, v in ent_rows:
                    try:
                        f = float(v)
                        if 5.0 <= f <= 110.0:
                            temp_celsius = round(f, 1)
                            break
                        elif 500 <= f <= 11000:
                            temp_celsius = round(f / 100.0, 1)
                            break
                    except Exception:
                        pass

        # 4. Uptime
        info = self.get_system_info()
        uptime_sec = info.get('uptime_seconds') or 0

        return {
            'cpu_usage': cpu_usage,
            'memory_usage': mem_usage,
            'temperature': temp_celsius,
            'uptime_seconds': uptime_sec
        }

    def discover_pons(self) -> List[Dict[str, Any]]:
        """Discover PON ports via IF-MIB or SyROtech enterprise PON tables."""
        ports = super().discover_pons()
        is_epon = self._is_epon_chassis()

        if not ports:
            # Universal SyROtech enterprise PON port configuration table (ponPortConfigTable: 1.3.6.1.4.1.37950.1.1.5.10.1.2.1.1)
            # Shared across both GPON and EPON standalone chassis
            port_descrs = self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['epon_port_descr'], port=self.port, max_rows=64)
            port_admins = dict(self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['epon_port_admin'], port=self.port, max_rows=64))
            port_links = dict(self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['epon_port_link'], port=self.port, max_rows=64))

            if port_descrs:
                base_desc = SYRO_OIDS['epon_port_descr']
                seen_ids = set()
                for oid_str, raw_desc in port_descrs:
                    tail = oid_str.split(base_desc + '.')[-1]
                    p_id = int(tail) if tail.isdigit() else len(ports) + 1
                    if p_id in seen_ids:
                        continue
                    seen_ids.add(p_id)

                    admin_raw = port_admins.get(f"{SYRO_OIDS['epon_port_admin']}.{tail}", 1)
                    link_raw = port_links.get(f"{SYRO_OIDS['epon_port_link']}.{tail}", 1)

                    admin_status = 'up' if str(admin_raw).strip() in ('1', 'enable', 'up') else 'down'
                    oper_status = 'up' if str(link_raw).strip() in ('1', 'linkUp', 'up') else 'down'

                    ports.append({
                        'slot_id': 0,
                        'port_id': p_id,
                        'name': f"EPON0/{p_id}" if is_epon else f"GPON0/{p_id}",
                        'admin_status': admin_status,
                        'oper_status': oper_status,
                        'capacity': 64 if is_epon else 128
                    })

            # Fallback for GPON: probe active PON indexes from gOnuAuthInfoPonInx
            if not ports and not is_epon:
                gpon_auth_pon_rows = self.snmp.bulk_walk(self.ip_address, self.community, '1.3.6.1.4.1.37950.1.1.6.1.1.2.1.1', port=self.port, max_rows=500)
                if gpon_auth_pon_rows:
                    unique_pids = sorted(list(set(int(val) for _, val in gpon_auth_pon_rows if str(val).isdigit() and int(val) > 0)))
                    for p_id in unique_pids:
                        ports.append({
                            'slot_id': 0,
                            'port_id': p_id,
                            'name': f"GPON0/{p_id}",
                            'admin_status': 'up',
                            'oper_status': 'up',
                            'capacity': 128
                        })

            # Fallback for EPON: probe active PON indexes from registered/existing or live discovered ONUs
            if not ports and is_epon:
                try:
                    active_pids = set()
                    if hasattr(self.device, 'onus') and self.device.onus:
                        for o in self.device.onus:
                            if getattr(o, 'pon_port', None) and getattr(o.pon_port, 'port_id', None):
                                active_pids.add(o.pon_port.port_id)
                            elif getattr(o, 'pon_port_id', None) and 1 <= getattr(o, 'pon_port_id') <= 64:
                                active_pids.add(o.pon_port_id)
                    if not active_pids:
                        live_onus = self._discover_epon_onus()
                        if live_onus:
                            for o in live_onus:
                                p_n = o.get('pon_port_num')
                                if p_n and isinstance(p_n, int) and 1 <= p_n <= 64:
                                    active_pids.add(p_n)
                    for p_id in sorted(active_pids):
                        ports.append({
                            'slot_id': 0,
                            'port_id': p_id,
                            'name': f"EPON0/{p_id}",
                            'admin_status': 'up',
                            'oper_status': 'up',
                            'capacity': 64
                        })
                except Exception:
                    pass

        # Fallback 3: Inspect SFP transceivers table (ponTransceiverTable: 1.3.6.1.4.1.37950.1.1.5.10.13.1.1)
        if not ports:
            try:
                sfps = self.get_sfp_transceivers()
                if sfps:
                    sfp_pids = sorted(list(set(s.get('pon_index') for s in sfps if s.get('pon_index') and s.get('pon_index') > 0)))
                    for p_id in sfp_pids:
                        ports.append({
                            'slot_id': 0,
                            'port_id': p_id,
                            'name': f"EPON0/{p_id}" if is_epon else f"GPON0/{p_id}",
                            'admin_status': 'up',
                            'oper_status': 'up',
                            'capacity': 64 if is_epon else 128
                        })
            except Exception:
                pass

        # Fallback 4: When all SNMP tables return empty, auto-provision canonical ports from total_pon_ports
        if not ports:
            try:
                total_pons = getattr(self.device, 'total_pon_ports', 0) or 0
                if total_pons > 0:
                    for p_id in range(1, total_pons + 1):
                        ports.append({
                            'slot_id': 0,
                            'port_id': p_id,
                            'name': f"EPON0/{p_id}" if is_epon else f"GPON0/{p_id}",
                            'admin_status': 'up',
                            'oper_status': 'up',
                            'capacity': 64 if is_epon else 128
                        })
            except Exception:
                pass



        if ports:
            # Canonicalize names strictly to EPON0/{id} or GPON0/{id}
            for p in ports:
                p_id = p.get('port_id', 1)
                p['name'] = f"EPON0/{p_id}" if is_epon else f"GPON0/{p_id}"
                p['capacity'] = 64 if is_epon else 128

            # Enrich discovered PON ports with SFP DDM transmit power
            try:
                sfps = self.get_sfp_transceivers()
                if sfps:
                    sfp_map = {s.get('pon_index'): s.get('tx_power_dbm') for s in sfps if s.get('tx_power_dbm') is not None}
                    for p in ports:
                        p_id = p.get('port_id')
                        if p_id in sfp_map:
                            p['tx_power_dbm'] = sfp_map[p_id]
            except Exception:
                pass

            # Enrich discovered PON ports with hardware ground truth counters (gOnuNumberTable or epon_onu_number_table)
            try:
                num_table_oid = SYRO_OIDS.get('epon_onu_number_table') if is_epon else SYRO_OIDS.get('gpon_onu_number_table')
                if num_table_oid:
                    all_counts = dict(self.snmp.bulk_walk(self.ip_address, self.community, f"{num_table_oid}.2", port=self.port, max_rows=64))
                    online_counts = dict(self.snmp.bulk_walk(self.ip_address, self.community, f"{num_table_oid}.3", port=self.port, max_rows=64))
                    for p in ports:
                        p_id = p.get('port_id')
                        k2 = f"{num_table_oid}.2.{p_id}"
                        k3 = f"{num_table_oid}.3.{p_id}"
                        if k2 in all_counts:
                            try: p['registered_onus'] = int(all_counts[k2])
                            except (ValueError, TypeError): pass
                        if k3 in online_counts:
                            try: p['online_onus'] = int(online_counts[k3])
                            except (ValueError, TypeError): pass
            except Exception as e_num:
                logger.debug(f"Error querying hardware ONU count table: {e_num}")

            ports.sort(key=lambda x: x.get('port_id', 0))
            return ports

        return []

    def _discover_gpon_onus_for_branch(self, branch: str, include_heavy: bool = True) -> List[Dict[str, Any]]:
        """Walk GPON tables under the specified MIB branch and return discovered ONUs."""
        if branch.endswith('.6.1.1'):
            base_state = f"{branch}.1.1.5"
            base_desc = f"{branch}.1.1.7"
            base_dereg = f"{branch}.1.1.10"
            base_auth_pname = f"{branch}.2.1.3"
            base_detail_desc = f"{branch}.4.1.24"
            base_auth_sn = f"{branch}.2.1.5"
            base_model = f"{branch}.2.1.6"
            base_detail_model = f"{branch}.4.1.17"
            base_detail_version = f"{branch}.4.1.4"
            base_detail_sn = f"{branch}.4.1.5"
            base_detail_vendor = f"{branch}.4.1.3"
            base_hw_mac = '1.3.6.1.4.1.37950.1.1.6.1.8.1.1.5'
            base_unauth = f"{branch}.10.1"
        else:
            base_state = f"{branch}.4"
            base_desc = f"{branch}.5"
            base_dereg = f"{branch}.1.1.10"
            base_auth_pname = f"{branch}.5"
            base_detail_desc = f"{branch}.5"
            base_auth_sn = f"{branch}.3"
            base_model = f"{branch}.8"
            base_detail_model = f"{branch}.8"
            base_detail_version = f"{branch}.6"
            base_detail_sn = f"{branch}.3"
            base_detail_vendor = f"{branch}.7"
            base_hw_mac = f"{branch}.2"
            base_unauth = f"{branch}.10.1"

        # Fast-probe core ONU presence before walking all metadata tables on this branch
        has_state = self._safe_probe(base_state, timeout=1.5, retries=1)
        has_auth_sn = self._safe_probe(base_auth_sn, timeout=1.5, retries=1)
        if not has_state and not has_auth_sn:
            return []

        tables_to_walk = [
            ('state', base_state),
            ('detail_desc', base_detail_desc),
            ('auth_pname', base_auth_pname),
            ('desc', base_desc),
            ('dereg', base_dereg),
            ('auth_sn', base_auth_sn),
            ('detail_sn', base_detail_sn),
            ('model', base_model),
            ('detail_model', base_detail_model),
            ('detail_ver', base_detail_version),
            ('vendor', base_detail_vendor),
            ('unauth', base_unauth),
        ]
        if base_hw_mac and self._safe_probe(base_hw_mac, timeout=0.8, retries=1):
            tables_to_walk.append(('mac', base_hw_mac))

        walk_results = {}
        with ThreadPoolExecutor(max_workers=4) as executor:
            future_to_key = {
                executor.submit(
                    self.snmp.bulk_walk,
                    self.ip_address,
                    self.community,
                    oid,
                    port=self.port,
                    timeout=2.5,
                    retries=1,
                    max_repetitions=20,
                    max_rows=2000
                ): key
                for key, oid in tables_to_walk
            }
            for future in as_completed(future_to_key):
                key = future_to_key[future]
                try:
                    walk_results[key] = future.result()
                except Exception:
                    walk_results[key] = []

        # Resilient sequential GETNEXT fallback ONLY when both primary identity/state bulk_walks failed
        oid_by_key = dict(tables_to_walk)
        if not walk_results.get('auth_sn') and not walk_results.get('state'):
            for key, fb_timeout, fb_retries in (('auth_sn', 3.5, 1), ('state', 4.0, 2)):
                if not walk_results.get(key) and oid_by_key.get(key):
                    try:
                        walk_results[key] = self.snmp.walk(
                            self.ip_address,
                            self.community,
                            oid_by_key[key],
                            port=self.port,
                            timeout=fb_timeout,
                            retries=fb_retries,
                            max_rows=2000
                        )
                    except Exception:
                        pass

        raw_state_rows = walk_results.get('state', [])
        raw_detail_desc_rows = walk_results.get('detail_desc', [])
        raw_auth_pname_rows = walk_results.get('auth_pname', [])
        raw_desc_rows = walk_results.get('desc', [])
        raw_dereg_rows = walk_results.get('dereg', [])
        raw_auth_sn_rows = walk_results.get('auth_sn', [])
        raw_detail_sn_rows = walk_results.get('detail_sn', [])
        raw_model_rows = walk_results.get('model', [])
        raw_detail_model_rows = walk_results.get('detail_model', [])
        raw_detail_ver_rows = walk_results.get('detail_ver', [])
        raw_vendor_rows = walk_results.get('vendor', [])
        raw_mac_rows = walk_results.get('mac', [])
        raw_unauth_rows = walk_results.get('unauth', [])

        unauth_map = {}
        for oid_str, val in raw_unauth_rows:
            p, o = self._parse_oid_index(oid_str, base_unauth)
            if p and o:
                unauth_map[(p, o)] = val

        state_map = {}
        for oid_str, val in raw_state_rows:
            p, o = self._parse_oid_index(oid_str, base_state)
            if p and o:
                state_map[(p, o)] = val

        dereg_map = {}
        for oid_str, val in raw_dereg_rows:
            p, o = self._parse_oid_index(oid_str, base_dereg)
            if p and o:
                dereg_map[(p, o)] = val

        detail_desc_map = {}
        for oid_str, val in raw_detail_desc_rows:
            p, o = self._parse_oid_index(oid_str, base_detail_desc)
            if p and o:
                detail_desc_map[(p, o)] = val

        auth_pname_map = {}
        for oid_str, val in raw_auth_pname_rows:
            p, o = self._parse_oid_index(oid_str, base_auth_pname)
            if p and o:
                auth_pname_map[(p, o)] = val

        desc_map = {}
        for oid_str, val in raw_desc_rows:
            p, o = self._parse_oid_index(oid_str, base_desc)
            if p and o:
                desc_map[(p, o)] = val

        auth_sn_map = {}
        for oid_str, val in raw_auth_sn_rows:
            p, o = self._parse_oid_index(oid_str, base_auth_sn)
            if p and o:
                auth_sn_map[(p, o)] = val

        detail_sn_map = {}
        for oid_str, val in raw_detail_sn_rows:
            p, o = self._parse_oid_index(oid_str, base_detail_sn)
            if p and o:
                detail_sn_map[(p, o)] = val

        model_map = {}
        for oid_str, val in raw_model_rows:
            p, o = self._parse_oid_index(oid_str, base_model)
            if p and o:
                model_map[(p, o)] = val

        detail_model_map = {}
        for oid_str, val in raw_detail_model_rows:
            p, o = self._parse_oid_index(oid_str, base_detail_model)
            if p and o:
                detail_model_map[(p, o)] = val

        detail_ver_map = {}
        for oid_str, val in raw_detail_ver_rows:
            p, o = self._parse_oid_index(oid_str, base_detail_version)
            if p and o:
                detail_ver_map[(p, o)] = val

        vendor_map = {}
        for oid_str, val in raw_vendor_rows:
            p, o = self._parse_oid_index(oid_str, base_detail_vendor)
            if p and o:
                vendor_map[(p, o)] = val

        mac_map = {}
        for oid_str, val in raw_mac_rows:
            p, o = self._parse_oid_index(oid_str, base_hw_mac)
            if p and o and val:
                raw_b = val.asOctets() if hasattr(val, 'asOctets') else (val if isinstance(val, (bytes, bytearray)) else str(val).encode('utf-8', errors='ignore'))
                if len(raw_b) == 6:
                    fmt_m = ':'.join(f'{b:02x}' for b in raw_b)
                    if self.is_valid_subscriber_mac(fmt_m, self.device.mac_address if self.device else None):
                        mac_map[(p, o)] = fmt_m

        # Form union of all discovered coordinates so no provisioned ONUs are dropped
        all_coords = (
            set(state_map.keys()) |
            set(dereg_map.keys()) |
            set(detail_desc_map.keys()) |
            set(auth_pname_map.keys()) |
            set(desc_map.keys()) |
            set(auth_sn_map.keys()) |
            set(detail_sn_map.keys()) |
            set(model_map.keys()) |
            set(detail_model_map.keys()) |
            set(detail_ver_map.keys()) |
            set(mac_map.keys()) |
            set(unauth_map.keys())
        )

        if not all_coords:
            return []

        onus = []
        for pon_port_num, onu_idx in sorted(all_coords):
            clean_sn = clean_gpon_serial(detail_sn_map.get((pon_port_num, onu_idx))) or clean_gpon_serial(auth_sn_map.get((pon_port_num, onu_idx)))
            if not clean_sn or len(clean_sn) < 4:
                clean_sn = ''

            # Phase state: 1=los, 3=working/online, 4=dyingGasp, 6=offline
            raw_state = state_map.get((pon_port_num, onu_idx))
            state_int = None
            if raw_state is not None:
                try:
                    state_int = int(str(raw_state).strip())
                except (ValueError, TypeError):
                    state_int = None
            state_str = str(raw_state or '').strip().lower()

            dereg_raw = dereg_map.get((pon_port_num, onu_idx))
            dereg_str = str(dereg_raw or '').strip().lower()

            # GPON gOnuStaState: 3 = working/online. Strictly online or offline as fetched from OLT.
            if state_int == 3 or state_str in ('3', 'working', 'online', 'up', 'registered', 'auth', 'authorized', 'authenticated'):
                status = 'ONLINE'
            else:
                status = 'OFFLINE'

            desc_val = ''
            for raw_candidate in (
                desc_map.get((pon_port_num, onu_idx)),
                detail_desc_map.get((pon_port_num, onu_idx)),
                auth_pname_map.get((pon_port_num, onu_idx))
            ):
                if raw_candidate:
                    decoded = decode_telecom_string(raw_candidate)
                    if decoded and not is_generic_slot_identifier(decoded):
                        desc_val = decoded
                        break

            raw_m_detail = detail_model_map.get((pon_port_num, onu_idx))
            raw_m_auth = model_map.get((pon_port_num, onu_idx))
            raw_v_detail = vendor_map.get((pon_port_num, onu_idx))
            raw_ver_detail = detail_ver_map.get((pon_port_num, onu_idx))

            clean_m_auth = decode_telecom_string(raw_m_auth).strip() if raw_m_auth else ''
            clean_m_detail = decode_telecom_string(raw_m_detail).strip() if raw_m_detail else ''
            model_cand = ''
            for m in (clean_m_detail, clean_m_auth):
                if m and m.lower() not in ('unknown', 'null', 'none', '-', '--', 'gpon-onu', 'epon-onu', 'onu', 'default', 'n/a'):
                    model_cand = m
                    break
            if not model_cand:
                model_cand = clean_m_detail or clean_m_auth

            resolved_vendor, resolved_model = resolve_onu_vendor_and_model(
                serial_number=clean_sn,
                raw_model=model_cand,
                raw_vendor=raw_v_detail,
                raw_version=raw_ver_detail
            )

            slot_id_tag = f"GPON0/{pon_port_num}:{onu_idx}"
            onus.append({
                'serial_number': clean_sn,
                'pon_name': f"GPON0/{pon_port_num}",
                'pon_port_num': pon_port_num,
                'onu_index': onu_idx,
                'status': status,
                'vendor_raw_status': status,
                'name': desc_val if desc_val else slot_id_tag,
                'customer_name': desc_val if desc_val else None,
                'description': desc_val,
                'model': resolved_model,
                'vendor_id': resolved_vendor,
                'hardware_version': decode_telecom_string(raw_ver_detail) if raw_ver_detail else '',
                'mac_address': mac_map.get((pon_port_num, onu_idx))
            })

        if include_heavy:
            # Enrich discovered GPON ONUs with optical DDM metrics
            try:
                opt_metrics = self.get_optical_metrics()
                if opt_metrics:
                    opt_map = {}
                    for m in opt_metrics:
                        p = m.get('pon_port_num')
                        o = m.get('onu_index')
                        sn = (m.get('serial_number') or '').upper()
                        if p and o:
                            opt_map[(p, o)] = m
                        if sn:
                            opt_map[sn] = m
                    for o in onus:
                        p = o.get('pon_port_num')
                        idx = o.get('onu_index')
                        sn = (o.get('serial_number') or '').upper()
                        m = opt_map.get((p, idx)) or opt_map.get(sn)
                        if m:
                            if m.get('rx_power_dbm') is not None:
                                o['rx_power_dbm'] = m['rx_power_dbm']
                            if m.get('tx_power_dbm') is not None:
                                o['tx_power_dbm'] = m['tx_power_dbm']
                            if m.get('olt_rx_power_dbm') is not None:
                                o['olt_rx_power_dbm'] = m['olt_rx_power_dbm']
                            if m.get('temperature') is not None and o.get('temperature') is None:
                                o['temperature'] = m['temperature']
                            if m.get('voltage') is not None and o.get('voltage') is None:
                                o['voltage'] = m['voltage']
                            if m.get('distance_m') is not None and o.get('distance_m') is None:
                                o['distance_m'] = m['distance_m']
                        o['vendor_raw_status'] = o.get('status', 'OFFLINE')
            except Exception as e:
                logger.debug(f"GPON optical metrics enrichment note: {e}")

            self._enrich_onus_with_traffic(onus, is_epon=False)
        return onus

    def _discover_ctc_onus(self) -> List[Dict[str, Any]]:
        """Walk China Telecom CTC standard table (1.3.6.1.4.1.17409.2.3.4.1.1)."""
        base_mac = SYRO_OIDS.get('ctc_onu_mac', '1.3.6.1.4.1.17409.2.3.4.1.1.7')
        base_status = SYRO_OIDS.get('ctc_onu_status', '1.3.6.1.4.1.17409.2.3.4.1.1.8')
        base_desc = SYRO_OIDS.get('ctc_onu_desc', '1.3.6.1.4.1.17409.2.3.4.1.1.2')

        if not self._safe_probe(base_mac, timeout=2.0, retries=1):
            return []

        raw_macs = self.snmp.bulk_walk(self.ip_address, self.community, base_mac, port=self.port, max_rows=1000)
        if not raw_macs:
            return []

        raw_statuses = dict(self.snmp.bulk_walk(self.ip_address, self.community, base_status, port=self.port, max_rows=1000))
        raw_descs = dict(self.snmp.bulk_walk(self.ip_address, self.community, base_desc, port=self.port, max_rows=1000))

        onus = []
        for oid_str, val in raw_macs:
            p, o = self._parse_oid_index(oid_str, base_mac)
            if not p or not o:
                continue
            sn, formatted_mac = clean_epon_mac(val)
            if not sn:
                clean_sn = clean_gpon_serial(val)
                sn = clean_sn if clean_sn else ''

            st_val = raw_statuses.get(f"{base_status}.{oid_str.split(base_mac + '.')[-1]}", 2)
            status = 'ONLINE' if str(st_val).strip() in ('1', '3', 'up', 'online') else 'OFFLINE'
            desc_val = decode_telecom_string(raw_descs.get(f"{base_desc}.{oid_str.split(base_mac + '.')[-1]}", ''))
            f_vend, f_model = resolve_onu_vendor_and_model(serial_number=sn)

            onus.append({
                'serial_number': sn,
                'pon_name': f"GPON0/{p}",
                'pon_port_num': p,
                'onu_index': o,
                'status': status,
                'vendor_raw_status': status,
                'name': desc_val if desc_val else f"GPON0/{p}:{o}",
                'customer_name': desc_val if desc_val else None,
                'description': desc_val,
                'model': f_model,
                'vendor_id': f_vend,
                'mac_address': formatted_mac
            })
        return onus

    def discover_onus(self, include_heavy: bool = True) -> List[Dict[str, Any]]:
        """Perform structural discovery of all provisioned ONUs across GPON or EPON."""
        if not self.is_snmp_responsive():
            return []

        # Defect 85: Check for mode change between EPON and GPON and clear stale caches
        is_epon = self._is_epon_chassis()
        current_mode = 'EPON' if is_epon else 'GPON'
        if hasattr(self, '_last_discovered_mode') and self._last_discovered_mode != current_mode:
            self.reset_telemetry_cache()
            if hasattr(self.device, '_cached_onus'):
                self.device._cached_onus = None
        self._last_discovered_mode = current_mode

        # If explicitly marked as EPON, prioritize EPON discovery
        if is_epon:
            epon_onus = self._discover_epon_onus()
            if epon_onus:
                return epon_onus

        # 1. Multi-table GPON Discovery: Try active/candidate GPON branches (.6.1.1 standard and .5.12.2.1 alternate)
        gpon_branches_to_try = [
            '1.3.6.1.4.1.37950.1.1.6.1.1',
            '1.3.6.1.4.1.37950.1.1.5.12.2.1',
        ]
        active_b = getattr(self, '_gpon_branch', None)
        if active_b and active_b in gpon_branches_to_try:
            gpon_branches_to_try.remove(active_b)
            gpon_branches_to_try.insert(0, active_b)

        for branch in gpon_branches_to_try:
            gpon_onus = self._discover_gpon_onus_for_branch(branch, include_heavy=include_heavy)
            if gpon_onus:
                self._gpon_branch = branch
                return gpon_onus

        # 2. China Telecom CTC GPON / EPON standard table probe
        ctc_onus = self._discover_ctc_onus()
        if ctc_onus:
            return ctc_onus

        # 3. Fallback to EPON discovery if GPON tables returned no ONUs
        if not is_epon:
            epon_onus = self._discover_epon_onus()
            if epon_onus:
                return epon_onus

        return []

    def _enrich_epon_onus_with_optics(self, onus: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Enrich discovered EPON ONUs with live optical DDM power levels, temp, and distance."""
        if not onus:
            return onus
        try:
            opt_metrics = self._get_epon_optical_metrics() or self.get_optical_metrics()
            if opt_metrics:
                opt_map = {}
                for m in opt_metrics:
                    p = m.get('pon_port_num')
                    o = m.get('onu_index')
                    sn = (m.get('serial_number') or '').upper()
                    if p and o:
                        opt_map[(p, o)] = m
                    if o and (1, o) not in opt_map:
                        opt_map[(1, o)] = m
                    if sn:
                        opt_map[sn] = m
                for o in onus:
                    p = o.get('pon_port_num')
                    idx = o.get('onu_index')
                    sn = (o.get('serial_number') or '').upper()
                    m = opt_map.get((p, idx)) or opt_map.get((1, idx)) or opt_map.get(sn)
                    if m:
                        if m.get('rx_power_dbm') is not None:
                            o['rx_power_dbm'] = m['rx_power_dbm']
                        if m.get('tx_power_dbm') is not None:
                            o['tx_power_dbm'] = m['tx_power_dbm']
                        if m.get('temperature') is not None and o.get('temperature') is None:
                            o['temperature'] = m['temperature']
                        if m.get('voltage') is not None and o.get('voltage') is None:
                            o['voltage'] = m['voltage']
                        if m.get('distance_m') is not None and o.get('distance_m') is None:
                            o['distance_m'] = m['distance_m']

                    # Receiver optical saturation flag (> -6.0 dBm)
                    if o.get('rx_power_dbm') is not None and o['rx_power_dbm'] > -6.0:
                        o['is_rx_saturated'] = True

                    # Flag non-zero distances on dark fiber lines where signal is lost
                    if o.get('distance_m') and (o.get('status') in ('OFFLINE', 'LOS') or (o.get('rx_power_dbm') is not None and o.get('rx_power_dbm') <= -40.0)):
                        o['dark_fiber_loss'] = True
        except Exception as e:
            logger.debug(f"Optical metrics enrichment note: {e}")
        self._enrich_onus_with_traffic(onus, is_epon=True)
        return onus

    def _walk_with_fallback(self, base_oid: str, timeout: float = 3.5, retries: int = 1, max_rows: int = 1000) -> List[Tuple[str, Any]]:
        """Run bulk_walk with sequential walk fallback when OLT rejects GETBULK."""
        rows = self.snmp.bulk_walk(
            self.ip_address, self.community, base_oid,
            port=self.port, timeout=timeout, retries=retries,
            max_repetitions=15, max_rows=max_rows
        )
        if not rows:
            rows = self.snmp.walk(
                self.ip_address, self.community, base_oid,
                port=self.port, timeout=timeout, retries=retries, max_rows=max_rows
            )
        return rows or []

    def get_onu_traffic_metrics(self, is_epon: bool = False) -> Dict[Tuple[int, int], Dict[str, Any]]:
        """
        Walk per-ONU traffic counters and live rates from GPON gOnuStaTable
        (1.3.6.1.4.1.37950.1.1.6.1.1.17.1) or EPON onuPortStatTable
        (1.3.6.1.4.1.37950.1.1.5.11.5.1.12.1).
        OLT Input = subscriber upstream (tx), OLT Output = subscriber downstream (rx).
        """
        metrics: Dict[Tuple[int, int], Dict[str, Any]] = {}

        def _parse_int(val: Any) -> Optional[int]:
            if val is None:
                return None
            try:
                return max(0, int(str(val).strip()))
            except (ValueError, TypeError):
                return None

        def _parse_pon_onu_idx(full_oid: str, base_oid: str, allow_subport: bool = False) -> Optional[Tuple[int, int]]:
            if not full_oid.startswith(base_oid + '.'):
                return None
            parts = full_oid[len(base_oid) + 1:].split('.')
            if len(parts) < 2:
                return None
            if not allow_subport and len(parts) > 2:
                # Ignore unexpected deep suffixes for 2-index tables unless 2 integers
                pass
            try:
                p = int(parts[0])
                o = int(parts[1])
                if p > 0 and o > 0:
                    return (p, o)
            except (ValueError, TypeError):
                return None
            return None

        if not is_epon:
            branch = getattr(self, '_gpon_branch', None) or '1.3.6.1.4.1.37950.1.1.6.1.1'
            sta_base = f"{branch}.17.1" if branch.endswith('.6.1.1') else '1.3.6.1.4.1.37950.1.1.6.1.1.17.1'
            oid_fields = (
                ('out_octets', f"{sta_base}.15"),
                ('in_octets', f"{sta_base}.13"),
                ('out_packets', f"{sta_base}.16"),
                ('in_packets', f"{sta_base}.14"),
                ('out_rate_bps', f"{sta_base}.5"),
                ('in_rate_bps', f"{sta_base}.3"),
                ('out_rate_pps', f"{sta_base}.6"),
                ('in_rate_pps', f"{sta_base}.4"),
                ('out_peak_bps', f"{sta_base}.11"),
                ('in_peak_bps', f"{sta_base}.9"),
                ('out_peak_pps', f"{sta_base}.12"),
                ('in_peak_pps', f"{sta_base}.10"),
            )
            with ThreadPoolExecutor(max_workers=4) as pool:
                fut_map = {pool.submit(self._walk_with_fallback, oid): (field, oid) for field, oid in oid_fields}
                for f in as_completed(fut_map):
                    field, base_oid = fut_map[f]
                    try:
                        rows = f.result()
                        for oid, val in rows:
                            key = _parse_pon_onu_idx(oid, base_oid)
                            parsed = _parse_int(val)
                            if key and parsed is not None:
                                metrics.setdefault(key, {})[field] = parsed
                    except Exception as e:
                        logger.debug(f"GPON traffic walk {base_oid} note: {e}")

            normalized: Dict[Tuple[int, int], Dict[str, Any]] = {}
            for key, raw in metrics.items():
                entry: Dict[str, Any] = {}
                if 'out_octets' in raw:
                    entry['rx_bytes'] = raw['out_octets']
                if 'in_octets' in raw:
                    entry['tx_bytes'] = raw['in_octets']
                if 'out_packets' in raw:
                    entry['rx_packets'] = raw['out_packets']
                if 'in_packets' in raw:
                    entry['tx_packets'] = raw['in_packets']
                if raw.get('out_rate_bps') is not None:
                    entry['rx_rate_mbps'] = round(raw['out_rate_bps'] / 1_000_000.0, 4)
                if raw.get('in_rate_bps') is not None:
                    entry['tx_rate_mbps'] = round(raw['in_rate_bps'] / 1_000_000.0, 4)
                if raw.get('out_peak_bps') is not None:
                    entry['rx_peak_mbps'] = round(raw['out_peak_bps'] / 1_000_000.0, 4)
                if raw.get('in_peak_bps') is not None:
                    entry['tx_peak_mbps'] = round(raw['in_peak_bps'] / 1_000_000.0, 4)
                if raw.get('out_rate_pps') is not None:
                    entry['rx_pps'] = raw['out_rate_pps']
                if raw.get('in_rate_pps') is not None:
                    entry['tx_pps'] = raw['in_rate_pps']
                if raw.get('out_peak_pps') is not None:
                    entry['rx_peak_pps'] = raw['out_peak_pps']
                if raw.get('in_peak_pps') is not None:
                    entry['tx_peak_pps'] = raw['in_peak_pps']
                if entry:
                    normalized[key] = entry
            return normalized

        # EPON onuPortStatTable (...11.5.1.12.1 or ...12.5.1.12.1) indexed by pon.onu.port
        for base_tbl in ('1.3.6.1.4.1.37950.1.1.5.11.5.1.12.1', '1.3.6.1.4.1.37950.1.1.5.12.5.1.12.1'):
            dn_oid = f"{base_tbl}.6"
            up_oid = f"{base_tbl}.7"
            dn_pkt_oid = f"{base_tbl}.8"
            up_pkt_oid = f"{base_tbl}.9"
            try:
                dn_rows = self._walk_with_fallback(dn_oid)
                up_rows = self._walk_with_fallback(up_oid)
            except Exception as e:
                logger.debug(f"EPON traffic walk {dn_oid} note: {e}")
                continue
            if not dn_rows and not up_rows:
                continue
            dn_pkt_rows = self._walk_with_fallback(dn_pkt_oid)
            up_pkt_rows = self._walk_with_fallback(up_pkt_oid)
            for oid, val in dn_rows:
                key = _parse_pon_onu_idx(oid, dn_oid, allow_subport=True)
                parsed = _parse_int(val)
                if key and parsed is not None:
                    metrics.setdefault(key, {})['rx_bytes'] = metrics.get(key, {}).get('rx_bytes', 0) + parsed
            for oid, val in up_rows:
                key = _parse_pon_onu_idx(oid, up_oid, allow_subport=True)
                parsed = _parse_int(val)
                if key and parsed is not None:
                    metrics.setdefault(key, {})['tx_bytes'] = metrics.get(key, {}).get('tx_bytes', 0) + parsed
            for oid, val in dn_pkt_rows:
                key = _parse_pon_onu_idx(oid, dn_pkt_oid, allow_subport=True)
                parsed = _parse_int(val)
                if key and parsed is not None:
                    metrics.setdefault(key, {})['rx_packets'] = metrics.get(key, {}).get('rx_packets', 0) + parsed
            for oid, val in up_pkt_rows:
                key = _parse_pon_onu_idx(oid, up_pkt_oid, allow_subport=True)
                parsed = _parse_int(val)
                if key and parsed is not None:
                    metrics.setdefault(key, {})['tx_packets'] = metrics.get(key, {}).get('tx_packets', 0) + parsed
            if metrics:
                break
        return metrics

    def _enrich_onus_with_traffic(self, onus: List[Dict[str, Any]], is_epon: bool = False) -> None:
        """Attach per-ONU byte/packet counters and live Mbps/PPS rates to discovered ONUs."""
        if not onus:
            return
        try:
            traffic_map = self.get_onu_traffic_metrics(is_epon=is_epon)
            if not traffic_map:
                return
            for o in onus:
                p = o.get('pon_port_num')
                idx = o.get('onu_index')
                if not p or not idx:
                    continue
                t = traffic_map.get((int(p), int(idx)))
                if not t:
                    continue
                for field in (
                    'rx_bytes', 'tx_bytes', 'rx_packets', 'tx_packets',
                    'rx_rate_mbps', 'tx_rate_mbps', 'rx_peak_mbps', 'tx_peak_mbps',
                    'rx_pps', 'tx_pps', 'rx_peak_pps', 'tx_peak_pps'
                ):
                    if t.get(field) is not None:
                        o[field] = t[field]
        except Exception as e:
            logger.debug(f"ONU traffic metrics enrichment note: {e}")

    def _discover_epon_onus_auth2(self) -> List[Dict[str, Any]]:
        """Query primary EPON table: onuAuthInfo2Table (1.3.6.1.4.1.37950.1.1.5.11.1.25.1 or .12...)."""
        onus = []
        # Hardware Info probe: onuSnInfoTable (1.3.6.1.4.1.37950.1.1.5.11.2.1.2.1 or .12...)
        sn_id_oid = self._epon_oid('epon_sn_id')
        try:
            use_sn = self._safe_probe(sn_id_oid, timeout=3.5, retries=2)
        except TypeError:
            use_sn = self._safe_probe(sn_id_oid)

        # Optical Diagnostics probe: probe Table 1 (opmDiagInfoTable) then Table 2 (onuOpmDiagTable)
        opm_rx_oid = None
        opm_tx_oid = None
        opm_temp_oid = None
        opm_volt_oid = None

        opt_info_rx = self._epon_oid('epon_opt_info_rx')
        opt_info_tx = self._epon_oid('epon_opt_info_tx')
        opt_rx = self._epon_oid('epon_opt_rx')
        opt_tx = self._epon_oid('epon_opt_tx')

        if self._safe_probe(opt_info_rx, timeout=3.5, retries=2) or self._safe_probe(opt_info_tx, timeout=3.5, retries=2):
            opm_rx_oid = opt_info_rx
            opm_tx_oid = opt_info_tx
            opm_temp_oid = self._epon_oid('epon_opt_info_temp')
            opm_volt_oid = self._epon_oid('epon_opt_info_volt')
        elif self._safe_probe(opt_rx, timeout=3.5, retries=2) or self._safe_probe(opt_tx, timeout=3.5, retries=2):
            opm_rx_oid = opt_rx
            opm_tx_oid = opt_tx
            opm_temp_oid = self._epon_oid('epon_opt_temp')
            opm_volt_oid = self._epon_oid('epon_opt_volt')

        epon_tables = [
            ('status', self._epon_oid('epon_onu_status')),
            ('mac', self._epon_oid('epon_onu_mac')),
            ('descr', self._epon_oid('epon_onu_descr')),
            ('dereg', self._epon_oid('epon_dereg_reason')),
            ('dist', self._epon_oid('epon_distance')),
            ('auth2_dist', self._epon_oid('epon_auth2_dist')),
            ('auth1_type', self._epon_oid('epon_auth1_type')),
        ]
        if use_sn:
            epon_tables.extend([
                ('sn_id', self._epon_oid('epon_sn_id')),
                ('vendor', self._epon_oid('epon_sn_vendor')),
                ('model', self._epon_oid('epon_sn_model')),
                ('hw', self._epon_oid('epon_sn_hw_ver')),
                ('sw', self._epon_oid('epon_sn_sw_ver')),
            ])
        if opm_rx_oid:
            epon_tables.extend([
                ('opm_rx', opm_rx_oid),
                ('opm_tx', opm_tx_oid),
                ('opm_temp', opm_temp_oid),
                ('opm_volt', opm_volt_oid),
            ])

        epon_results = {}
        with ThreadPoolExecutor(max_workers=4) as pool:
            future_map = {
                pool.submit(self.snmp.bulk_walk, self.ip_address, self.community, oid, port=self.port, timeout=4.0, retries=2, max_rows=1000): key
                for key, oid in epon_tables
            }
            for fut in as_completed(future_map):
                k = future_map[fut]
                try:
                    epon_results[k] = fut.result()
                except Exception:
                    epon_results[k] = []

        status_rows = epon_results.get('status', [])
        mac_rows = epon_results.get('mac', [])
        descr_rows = epon_results.get('descr', [])
        dereg_rows = epon_results.get('dereg', [])
        dist_rows = epon_results.get('dist', [])
        auth2_dist_rows = epon_results.get('auth2_dist', [])
        auth1_type_rows = epon_results.get('auth1_type', [])
        sn_id_rows = epon_results.get('sn_id', [])
        vendor_rows = epon_results.get('vendor', [])
        model_rows = epon_results.get('model', [])
        hw_rows = epon_results.get('hw', [])
        sw_rows = epon_results.get('sw', [])
        opm_rx_rows = epon_results.get('opm_rx', [])
        opm_tx_rows = epon_results.get('opm_tx', [])
        opm_temp_rows = epon_results.get('opm_temp', [])
        opm_volt_rows = epon_results.get('opm_volt', [])

        status_map = {}
        status_base = self._epon_oid('epon_onu_status')
        for oid_str, val in status_rows:
            p, o = self._parse_oid_index(oid_str, status_base)
            if p and o:
                status_map[(p, o)] = val

        mac_map = {}
        mac_base = self._epon_oid('epon_onu_mac')
        for oid_str, val in mac_rows:
            p, o = self._parse_oid_index(oid_str, mac_base)
            if p and o:
                mac_map[(p, o)] = clean_epon_mac(val)

        desc_map = {}
        desc_base = self._epon_oid('epon_onu_descr')
        for oid_str, val in descr_rows:
            p, o = self._parse_oid_index(oid_str, desc_base)
            if p and o:
                desc_map[(p, o)] = val

        dereg_map = {}
        dereg_base = self._epon_oid('epon_dereg_reason')
        for oid_str, val in dereg_rows:
            p, o = self._parse_oid_index(oid_str, dereg_base)
            if p and o:
                dereg_map[(p, o)] = val

        type_map = {}
        type_base = self._epon_oid('epon_auth1_type')
        for oid_str, val in auth1_type_rows:
            p, o = self._parse_oid_index(oid_str, type_base)
            if p and o:
                type_map[(p, o)] = val

        sn_id_map = {}
        sn_base = self._epon_oid('epon_sn_id')
        for oid_str, val in sn_id_rows:
            p, o = self._parse_oid_index(oid_str, sn_base)
            if p and o:
                sn_id_map[(p, o)] = val

        vendor_map = {}
        vendor_base = self._epon_oid('epon_sn_vendor')
        for oid_str, val in vendor_rows:
            p, o = self._parse_oid_index(oid_str, vendor_base)
            if p and o:
                vendor_map[(p, o)] = val

        model_map = {}
        model_base = self._epon_oid('epon_sn_model')
        for oid_str, val in model_rows:
            p, o = self._parse_oid_index(oid_str, model_base)
            if p and o:
                model_map[(p, o)] = val

        hw_map = {}
        hw_base = self._epon_oid('epon_sn_hw_ver')
        for oid_str, val in hw_rows:
            p, o = self._parse_oid_index(oid_str, hw_base)
            if p and o:
                hw_map[(p, o)] = val

        sw_map = {}
        sw_base = self._epon_oid('epon_sn_sw_ver')
        for oid_str, val in sw_rows:
            p, o = self._parse_oid_index(oid_str, sw_base)
            if p and o:
                sw_map[(p, o)] = val

        dist_map = {}
        auth2_dist_base = self._epon_oid('epon_auth2_dist')
        for oid_str, val in auth2_dist_rows:
            p, o = self._parse_oid_index(oid_str, auth2_dist_base)
            if p and o and val is not None:
                d_val = _parse_dist(val)
                if d_val is not None:
                    dist_map[(p, o)] = d_val
        if not dist_map:
            dist_base = self._epon_oid('epon_distance')
            for oid_str, val in dist_rows:
                p, o = self._parse_oid_index(oid_str, dist_base)
                if p and o and val is not None:
                    d_val = _parse_dist(val)
                    if d_val is not None:
                        dist_map[(p, o)] = d_val

        opm_rx_map = {}
        if opm_rx_oid:
            for oid_str, val in opm_rx_rows:
                p, o = self._parse_oid_index(oid_str, opm_rx_oid)
                if p and o:
                    parsed_pwr = _parse_optical_dbm(val, is_rx=True)
                    opm_rx_map[(p, o)] = parsed_pwr
                    if p == 0:
                        opm_rx_map[(1, o)] = parsed_pwr

        opm_tx_map = {}
        if opm_tx_oid:
            for oid_str, val in opm_tx_rows:
                p, o = self._parse_oid_index(oid_str, opm_tx_oid)
                if p and o:
                    parsed_tx = _parse_optical_dbm(val, is_rx=False)
                    opm_tx_map[(p, o)] = parsed_tx
                    if p == 0:
                        opm_tx_map[(1, o)] = parsed_tx

        opm_temp_map = {}
        if opm_temp_oid:
            for oid_str, val in opm_temp_rows:
                p, o = self._parse_oid_index(oid_str, opm_temp_oid)
                if p and o:
                    opm_temp_map[(p, o)] = _parse_temp(val)

        opm_volt_map = {}
        if opm_volt_oid:
            for oid_str, val in opm_volt_rows:
                p, o = self._parse_oid_index(oid_str, opm_volt_oid)
                if p and o:
                    opm_volt_map[(p, o)] = _parse_volt(val)

        # Authoritative EPON provisioned coordinates strictly derived from onuAuthInfo2Table
        all_coords = set(status_map.keys()) | set(mac_map.keys())
        if not all_coords and desc_map:
            all_coords = set(desc_map.keys())

        seen_macs = set()
        seen_slots = set()
        seen_serials = {}

        if all_coords:
            for pon_num, onu_idx in sorted(all_coords):
                clean_mac, formatted_mac = mac_map.get((pon_num, onu_idx), ('', ''))
                
                # Resilient lookup for auxillary hardware info with port fallbacks
                raw_custom_sn = str(
                    sn_id_map.get((pon_num, onu_idx)) or
                    sn_id_map.get((0, onu_idx)) or
                    sn_id_map.get((1, onu_idx)) or
                    ''
                ).strip()
                custom_sn = sanitize_telecom_text(raw_custom_sn).upper()
                if is_generic_slot_identifier(custom_sn) or re.match(r'^(EPON|GPON|PON)\d+/\d+', custom_sn, re.I):
                    custom_sn = ''

                has_valid_custom_sn = bool(
                    custom_sn and
                    len(custom_sn) >= 8 and
                    custom_sn not in ('0', '00000000', 'FFFFFFFF', 'DEFAULT', 'UNKNOWN', 'NULL', 'NONE', 'NOT_APPLICABLE') and
                    len(set(custom_sn)) > 2 and
                    not custom_sn.startswith('0000') and
                    not is_generic_slot_identifier(custom_sn) and
                    not re.match(r'^(EPON|GPON|PON)\d+/\d+', custom_sn, re.I)
                )

                # Prune unprovisioned / empty LLID slots unconditionally (Rule 7 & Rule 17: Zero Fake Data Protocol)
                if (not clean_mac or clean_mac in ('000000000000', 'FFFFFFFFFFFF')) and not has_valid_custom_sn:
                    continue

                serial_num = clean_mac if clean_mac else custom_sn

                raw_st = status_map.get((pon_num, onu_idx))
                raw_st_val = str(raw_st).strip().lower() if raw_st is not None else None
                dereg_val = dereg_map.get((pon_num, onu_idx))
                dereg_str = str(dereg_val or '').lower()
                dereg_code = None
                if dereg_val is not None:
                    try:
                        dereg_code = int(re.sub(r'[^\d]', '', str(dereg_val)))
                    except (ValueError, TypeError):
                        pass

                # Status Normalization (EPON lineStatus2 definition: 1 = online, 0 = offline). Strictly online or offline as fetched from OLT.
                if raw_st_val in ('1', '2', '3', 'online', 'up', 'auth', 'authorized', 'authenticated', 'registered', 'linkup'):
                    status = 'ONLINE'
                elif raw_st_val in ('0', 'offline', 'down') or 'dereg' in dereg_str or 'unauth' in dereg_str or (dereg_code is not None and dereg_code > 0):
                    status = 'OFFLINE'
                elif raw_st_val is None:
                    rx_check = opm_rx_map.get((pon_num, onu_idx)) or opm_rx_map.get((1, onu_idx))
                    if rx_check is not None and -35.0 <= rx_check <= -8.0:
                        status = 'ONLINE'
                    else:
                        status = 'OFFLINE'
                else:
                    status = 'OFFLINE'

                raw_descr = desc_map.get((pon_num, onu_idx))
                desc_val = sanitize_telecom_text(decode_telecom_string(raw_descr))
                if is_generic_slot_identifier(desc_val):
                    desc_val = ''
                slot_id_tag = f"EPON0/{pon_num}:{onu_idx}"
                display_name = desc_val if desc_val else slot_id_tag

                v_val = sanitize_telecom_text(vendor_map.get((pon_num, onu_idx)) or vendor_map.get((0, onu_idx)))
                m_val = sanitize_telecom_text(decode_telecom_string(type_map.get((pon_num, onu_idx)) or model_map.get((pon_num, onu_idx)) or model_map.get((0, onu_idx))))
                hw_val = sanitize_telecom_text(decode_telecom_string(hw_map.get((pon_num, onu_idx)) or hw_map.get((0, onu_idx))))
                sw_val = sanitize_telecom_text(decode_telecom_string(sw_map.get((pon_num, onu_idx)) or sw_map.get((0, onu_idx))))

                dist_m = dist_map.get((pon_num, onu_idx)) or dist_map.get((1, onu_idx))
                rx_pwr = opm_rx_map.get((pon_num, onu_idx)) or opm_rx_map.get((1, onu_idx))
                tx_pwr = opm_tx_map.get((pon_num, onu_idx)) or opm_tx_map.get((1, onu_idx))
                temp_v = opm_temp_map.get((pon_num, onu_idx)) or opm_temp_map.get((1, onu_idx))
                volt_v = opm_volt_map.get((pon_num, onu_idx)) or opm_volt_map.get((1, onu_idx))

                # Extra check: skip unprovisioned / empty LLID slots if offline without optics
                if status == 'OFFLINE' and not clean_mac and not has_valid_custom_sn and not desc_val and not m_val and rx_pwr is None and tx_pwr is None:
                    continue

                is_dark_loss = bool(dist_m and (status in ('OFFLINE', 'LOS') or (rx_pwr is not None and rx_pwr <= -40.0)))

                resolved_vendor, resolved_model = resolve_onu_vendor_and_model(
                    serial_number=serial_num,
                    raw_model=m_val,
                    raw_vendor=v_val,
                    raw_version=hw_val
                )

                onu_entry = {
                    'serial_number': serial_num,
                    'pon_name': f"EPON0/{pon_num}",
                    'pon_port_num': pon_num,
                    'onu_index': onu_idx,
                    'status': status,
                    'name': display_name,
                    'customer_name': desc_val if desc_val else None,
                    'description': desc_val,
                    'mac_address': formatted_mac if formatted_mac else None,
                    'vendor_id': resolved_vendor,
                    'model': resolved_model,
                    'firmware_version': sw_val or '',
                    'hardware_version': hw_val or '',
                    'distance_m': dist_m,
                    'rx_power_dbm': rx_pwr,
                    'tx_power_dbm': tx_pwr,
                    'temperature': temp_v,
                    'voltage': volt_v,
                    'is_rx_saturated': bool(rx_pwr is not None and rx_pwr > -6.0),
                    'dark_fiber_loss': is_dark_loss,
                    'rx_sensitivity_min_dbm': -27.0,
                    'rx_sensitivity_max_dbm': -8.0,
                    'laser_admin_state': 'ENABLED',
                    'power_loss_type': 'AC' if status == 'DYING_GASP' else None
                }

                canon_mac = clean_mac if clean_mac and clean_mac not in ('000000000000', 'FFFFFFFFFFFF') else None

                # Multi-dimensional intra-discovery deduplication:
                # Prevent duplicate entries by clean MAC, by (pon_num, onu_idx) slot, or by serial_num
                if canon_mac and canon_mac in seen_macs:
                    continue
                if (pon_num, onu_idx) in seen_slots:
                    continue
                if serial_num in seen_serials:
                    prev_idx = seen_serials[serial_num]
                    prev_onu = onus[prev_idx]
                    if prev_onu['status'] != 'ONLINE' and status == 'ONLINE':
                        onus[prev_idx] = onu_entry
                    continue

                if canon_mac:
                    seen_macs.add(canon_mac)
                seen_slots.add((pon_num, onu_idx))
                seen_serials[serial_num] = len(onus)
                onus.append(onu_entry)

        return onus

    def _discover_epon_onus(self) -> List[Dict[str, Any]]:
        """Discover ONUs on SyROtech / V-SOL / BDCOM / CTC EPON chassis via official EPON MIB tables."""
        onus = []
        if not self.is_snmp_responsive():
            return onus

        # Query Primary Table: onuAuthInfo2Table (1.3.6.1.4.1.37950.1.1.5.11.1.25.1 or .12...) with resilient probe
        # Defect 6 & 84: 3.5s timeout with 2 retries
        use_auth2 = (
            self._safe_probe(self._epon_oid('epon_onu_status'), timeout=3.5, retries=2) or
            self._safe_probe(self._epon_oid('epon_onu_mac'), timeout=3.5, retries=2) or
            self._safe_probe(self._epon_oid('epon_onu_descr'), timeout=3.5, retries=2)
        )

        if use_auth2:
            onus = self._discover_epon_onus_auth2()
            if onus:
                self._is_epon_detected = True
                return self._enrich_epon_onus_with_optics(onus)
            # Defect 6: If primary auth2 table returned 0 ONUs, do NOT abort; fall through to fallback tables!

        # Fallback Table 1: onuListTable (1.3.6.1.4.1.37950.1.1.5.11.1.9.1 or .12...)
        # Defect 37: Resilient timeout=3.5 and retries=2
        onulist_mac_oid = self._epon_oid('epon_onulist_mac')
        onulist_macs = self.snmp.bulk_walk(self.ip_address, self.community, onulist_mac_oid, port=self.port, timeout=3.5, retries=2, max_rows=1000)
        if onulist_macs:
            onulist_pon_oid = self._epon_oid('epon_onulist_pon')
            onulist_llid_oid = self._epon_oid('epon_onulist_llid')
            onulist_stat_oid = self._epon_oid('epon_onulist_status')
            onulist_pons = self.snmp.bulk_walk(self.ip_address, self.community, onulist_pon_oid, port=self.port, timeout=3.5, retries=2, max_rows=1000)
            onulist_llids = self.snmp.bulk_walk(self.ip_address, self.community, onulist_llid_oid, port=self.port, timeout=3.5, retries=2, max_rows=1000)
            onulist_stats = self.snmp.bulk_walk(self.ip_address, self.community, onulist_stat_oid, port=self.port, timeout=3.5, retries=2, max_rows=1000)

            # Defect 38: Default missing PON port indices to parsed coordinate p, not hardcoded 1
            pon_map = {}
            for o_str, val in onulist_pons:
                p, o = self._parse_oid_index(o_str, onulist_pon_oid)
                if p and o:
                    pon_map[(p, o)] = int(val) if (val and str(val).isdigit()) else p

            # Defect 39: Default missing LLID indices to parsed coordinate o, not table row index
            llid_map = {}
            for o_str, val in onulist_llids:
                p, o = self._parse_oid_index(o_str, onulist_llid_oid)
                if p and o:
                    llid_map[(p, o)] = int(val) if (val and str(val).isdigit()) else o

            stat_map = {}
            for o_str, val in onulist_stats:
                p, o = self._parse_oid_index(o_str, onulist_stat_oid)
                if p and o:
                    stat_map[(p, o)] = val

            for o_str, raw_mac in onulist_macs:
                p, o = self._parse_oid_index(o_str, onulist_mac_oid)
                if not p or not o:
                    continue
                clean_mac, formatted_mac = clean_epon_mac(raw_mac)
                if not clean_mac:
                    continue
                p_id = pon_map.get((p, o), p)
                llid = llid_map.get((p, o), o)
                st_raw = str(stat_map.get((p, o), '2')).lower()
                # Defect 40: 1 = authenticated/online, 2 = offline, 3 = standby/unregistered
                status = 'ONLINE' if ('online' in st_raw or 'auth' in st_raw or st_raw in ('1', 'up')) else 'OFFLINE'
                f_vend, f_model = resolve_onu_vendor_and_model(serial_number=clean_mac)
                onus.append({
                    'serial_number': clean_mac,
                    'pon_name': f"EPON0/{p_id}",
                    'pon_port_num': p_id,
                    'onu_index': llid,
                    'status': status,
                    'name': f"EPON0/{p_id}:{llid}",
                    'mac_address': formatted_mac,
                    'vendor_id': f_vend,
                    'model': f_model
                })
            if onus:
                self._is_epon_detected = True
                return self._enrich_epon_onus_with_optics(onus)

        # Fallback Table 2: onuAuthInfoTable (1.3.6.1.4.1.37950.1.1.5.11.1.12.1 or .12...)
        # Defect 41: max_rows=500 to protect embedded OLT memory limits
        auth1_mac_oid = self._epon_oid('epon_auth1_mac')
        auth1_macs = self.snmp.bulk_walk(self.ip_address, self.community, auth1_mac_oid, port=self.port, timeout=4.0, retries=2, max_rows=500)
        if auth1_macs:
            auth1_pon_oid = self._epon_oid('epon_auth1_pon')
            auth1_onu_oid = self._epon_oid('epon_auth1_onu')
            auth1_stat_oid = self._epon_oid('epon_auth1_status')
            auth1_desc_oid = self._epon_oid('epon_auth1_desc')
            auth1_rtt_oid = self._epon_oid('epon_auth1_rtt')
            auth1_type_oid = self._epon_oid('epon_auth1_type')
            auth1_ex_oid = self._epon_oid('epon_auth1_exchange')

            auth1_pons = self.snmp.bulk_walk(self.ip_address, self.community, auth1_pon_oid, port=self.port, timeout=4.0, retries=2, max_rows=500)
            auth1_onus = self.snmp.bulk_walk(self.ip_address, self.community, auth1_onu_oid, port=self.port, timeout=4.0, retries=2, max_rows=500)
            auth1_stats = self.snmp.bulk_walk(self.ip_address, self.community, auth1_stat_oid, port=self.port, timeout=4.0, retries=2, max_rows=500)
            auth1_descs = self.snmp.bulk_walk(self.ip_address, self.community, auth1_desc_oid, port=self.port, timeout=4.0, retries=2, max_rows=500)
            auth1_rtts = self.snmp.bulk_walk(self.ip_address, self.community, auth1_rtt_oid, port=self.port, timeout=4.0, retries=2, max_rows=500)
            auth1_types = self.snmp.bulk_walk(self.ip_address, self.community, auth1_type_oid, port=self.port, timeout=4.0, retries=2, max_rows=500)
            auth1_exchanges = self.snmp.bulk_walk(self.ip_address, self.community, auth1_ex_oid, port=self.port, timeout=4.0, retries=2, max_rows=500)

            pon_map = {self._parse_oid_index(o, auth1_pon_oid): int(v) for o, v in auth1_pons if v and str(v).isdigit()}
            onu_map = {self._parse_oid_index(o, auth1_onu_oid): int(v) for o, v in auth1_onus if v and str(v).isdigit()}
            stat_map = {self._parse_oid_index(o, auth1_stat_oid): v for o, v in auth1_stats}
            desc_map = {self._parse_oid_index(o, auth1_desc_oid): v for o, v in auth1_descs}
            rtt_map = {self._parse_oid_index(o, auth1_rtt_oid): v for o, v in auth1_rtts}
            type_map = {self._parse_oid_index(o, auth1_type_oid): v for o, v in auth1_types}
            ex_map = {self._parse_oid_index(o, auth1_ex_oid): v for o, v in auth1_exchanges}

            for o_str, raw_mac in auth1_macs:
                coord = self._parse_oid_index(o_str, auth1_mac_oid)
                p, o = coord
                if not p or not o:
                    continue
                clean_mac, formatted_mac = clean_epon_mac(raw_mac)
                if not clean_mac:
                    continue
                p_id = pon_map.get(coord, p)
                o_id = onu_map.get(coord, o)
                st_raw = str(stat_map.get(coord, 0)).lower()
                ex_raw = str(ex_map.get(coord, '')).lower()
                
                # Defect 42: Support localized Chinese and Russian de-registration messages
                if any(k in ex_raw for k in ('dereg', 'unauth', '注销', 'отключение')) or st_raw in ('0', 'offline', 'down'):
                    status = 'OFFLINE'
                elif st_raw in ('1', '2', '3', 'online', 'up', 'auth') or 'finish' in ex_raw or '成功' in ex_raw:
                    status = 'ONLINE'
                else:
                    status = 'OFFLINE'

                # Defect 44: Do not overwrite genuine customer descriptions with generic slot IDs
                raw_desc = desc_map.get(coord)
                desc_val = sanitize_telecom_text(decode_telecom_string(raw_desc))
                if is_generic_slot_identifier(desc_val):
                    desc_val = ''
                slot_id_tag = f"EPON0/{p_id}:{o_id}"
                display_name = desc_val if desc_val else slot_id_tag

                raw_t = sanitize_telecom_text(decode_telecom_string(type_map.get(coord)))
                rtt_v = rtt_map.get(coord)
                dist_m = None
                if rtt_v is not None and str(rtt_v).isdigit() and 0 < int(rtt_v) < 65535:
                    # Defect 43: Single-mode fiber refractive index n=1.4682 -> 1.6335m per RTT tick
                    dist_conv = int(int(rtt_v) * 1.6335) if int(rtt_v) < 10000 else int(rtt_v)
                    if 0 < dist_conv <= 50000:
                        dist_m = dist_conv
                if status == 'OFFLINE':
                    dist_m = None

                f_vend, f_model = resolve_onu_vendor_and_model(serial_number=clean_mac, raw_model=raw_t)
                onus.append({
                    'serial_number': clean_mac,
                    'pon_name': f"EPON0/{p_id}",
                    'pon_port_num': p_id,
                    'onu_index': o_id,
                    'status': status,
                    'name': display_name,
                    'customer_name': desc_val if desc_val else None,
                    'description': desc_val,
                    'mac_address': formatted_mac,
                    'vendor_id': f_vend,
                    'model': f_model,
                    'distance_m': dist_m
                })
            if onus:
                self._is_epon_detected = True
                return self._enrich_epon_onus_with_optics(onus)

        # Fallback Table 3: China Telecom CTC EPON Table (1.3.6.1.4.1.17409.2.3.4.1.1)
        # Defect 10 & 45: Strip leading dots on all dictionary keys and robust multi-digit parsing
        ctc_macs = self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['ctc_onu_mac'], port=self.port, max_rows=1000)
        if ctc_macs:
            ctc_stats = {k.lstrip('.'): v for k, v in self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['ctc_onu_status'], port=self.port, max_rows=1000)}
            ctc_descs = {k.lstrip('.'): v for k, v in self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['ctc_onu_desc'], port=self.port, max_rows=1000)}
            base_mac_clean = SYRO_OIDS['ctc_onu_mac'].lstrip('.')
            base_stat_clean = SYRO_OIDS['ctc_onu_status'].lstrip('.')
            base_desc_clean = SYRO_OIDS['ctc_onu_desc'].lstrip('.')

            for o_str, raw_mac in ctc_macs:
                p, o = self._parse_oid_index(o_str, SYRO_OIDS['ctc_onu_mac'])
                if not p or not o:
                    continue
                clean_mac, formatted_mac = clean_epon_mac(raw_mac)
                if not clean_mac:
                    continue
                o_clean = o_str.lstrip('.')
                tail = o_clean[len(base_mac_clean):].lstrip('.') if o_clean.startswith(base_mac_clean) else f"{p}.{o}"
                # Defect 10: Default missing status lookup to '0' (OFFLINE), NOT 1 (ONLINE)
                st_val = str(ctc_stats.get(f"{base_stat_clean}.{tail}", '0')).lower()
                status = 'ONLINE' if st_val in ('1', 'up', 'online') else 'OFFLINE'
                # Defect 46: Sanitize description removing null bytes and control codes
                d_val = sanitize_telecom_text(decode_telecom_string(ctc_descs.get(f"{base_desc_clean}.{tail}")))
                if is_generic_slot_identifier(d_val):
                    d_val = ''
                f_vend, f_model = resolve_onu_vendor_and_model(serial_number=clean_mac)
                onus.append({
                    'serial_number': clean_mac,
                    'pon_name': f"EPON0/{p}",
                    'pon_port_num': p,
                    'onu_index': o,
                    'status': status,
                    'name': d_val or f"EPON0/{p}:{o}",
                    'customer_name': d_val if d_val else None,
                    'description': d_val,
                    'mac_address': formatted_mac,
                    'vendor_id': f_vend,
                    'model': f_model
                })
            if onus:
                self._is_epon_detected = True
                return self._enrich_epon_onus_with_optics(onus)

        # Fallback Table 4: BDCOM EPON Table (1.3.6.1.4.1.3320.101.10.1.1)
        # Defect 11 & 47 & 48: Strip leading dots, use parsed coordinates p and o, default missing to OFFLINE
        bdcom_macs = self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['bdcom_onu_mac'], port=self.port, max_rows=1000)
        if bdcom_macs:
            bdcom_stats = {k.lstrip('.'): v for k, v in self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['bdcom_onu_status'], port=self.port, max_rows=1000)}
            bdcom_rtts = {k.lstrip('.'): v for k, v in self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['bdcom_onu_rtt'], port=self.port, max_rows=1000)}
            base_mac_clean = SYRO_OIDS['bdcom_onu_mac'].lstrip('.')
            base_stat_clean = SYRO_OIDS['bdcom_onu_status'].lstrip('.')
            base_rtt_clean = SYRO_OIDS['bdcom_onu_rtt'].lstrip('.')

            for o_str, raw_mac in bdcom_macs:
                p, o = self._parse_oid_index(o_str, SYRO_OIDS['bdcom_onu_mac'])
                if not p or not o:
                    continue
                clean_mac, formatted_mac = clean_epon_mac(raw_mac)
                if not clean_mac:
                    continue
                o_clean = o_str.lstrip('.')
                tail = o_clean[len(base_mac_clean):].lstrip('.') if o_clean.startswith(base_mac_clean) else f"{p}.{o}"
                # Defect 11: Default missing status lookup to '0' (OFFLINE)
                st_val = str(bdcom_stats.get(f"{base_stat_clean}.{tail}", '0')).lower()
                status = 'ONLINE' if st_val in ('1', '2', 'up', 'online', 'auth') else 'OFFLINE'
                rtt_v = bdcom_rtts.get(f"{base_rtt_clean}.{tail}")
                dist_m = None
                if rtt_v is not None and str(rtt_v).isdigit() and 0 < int(rtt_v) < 65535:
                    # Defect 43: Apply velocity factor if in RTT units
                    dist_conv = int(int(rtt_v) * 1.6335) if int(rtt_v) < 10000 else int(rtt_v)
                    if 0 < dist_conv <= 50000:
                        dist_m = dist_conv
                if status == 'OFFLINE':
                    dist_m = None
                f_vend, f_model = resolve_onu_vendor_and_model(serial_number=clean_mac)
                onus.append({
                    'serial_number': clean_mac,
                    'pon_name': f"EPON0/{p}",
                    'pon_port_num': p,
                    'onu_index': o,
                    'status': status,
                    'name': f"EPON0/{p}:{o}",
                    'mac_address': formatted_mac,
                    'vendor_id': f_vend,
                    'model': f_model,
                    'distance_m': dist_m
                })
            if onus:
                self._is_epon_detected = True
                return self._enrich_epon_onus_with_optics(onus)

        # Rule 7 & Rule 17 (Zero Fake Data & Hardware Ground Truth):
        # Never synthesize fake ONUs from bridge CAM table (syro_mac_addr_table).
        # If no authentic ONUs are found in physical MIB tables, return empty list.
        return onus

    def get_onu_status(self) -> List[Dict[str, Any]]:
        """Fast ONU operational status polling (Online/Offline/LOS)."""
        return self.discover_onus(include_heavy=False)

    def get_optical_metrics(self, force_refresh: bool = False) -> List[Dict[str, Any]]:
        """Query optical power diagnostics across GPON or EPON ONUs with concurrent stampede deduplication."""
        cache_key = f"{self.ip_address}:{self.port}"
        now_mono = time.monotonic()
        if not force_refresh:
            with self._optical_lock:
                if cache_key in self._optical_cache:
                    cached_time, cached_val = self._optical_cache[cache_key]
                    if (now_mono - cached_time) < 15.0:
                        return [dict(m) for m in cached_val]

        wait_event = None
        is_leader = False
        with self._device_optical_in_flight_lock:
            if cache_key in self._device_optical_in_flight:
                wait_event = self._device_optical_in_flight[cache_key]
            else:
                wait_event = threading.Event()
                self._device_optical_in_flight[cache_key] = wait_event
                is_leader = True

        if not is_leader:
            wait_event.wait(timeout=45.0)
            with self._optical_lock:
                if cache_key in self._optical_cache:
                    _, cached_val = self._optical_cache[cache_key]
                    return [dict(m) for m in cached_val]
            return []

        try:
            return self._query_optical_metrics_uncached(now_mono, cache_key)
        finally:
            with self._device_optical_in_flight_lock:
                self._device_optical_in_flight.pop(cache_key, None)
            if wait_event:
                wait_event.set()

    def _query_optical_metrics_uncached(self, now_mono: float, cache_key: str) -> List[Dict[str, Any]]:
        metrics = []
        if not self.is_snmp_responsive():
            return metrics

        # If chassis is EPON, prioritize EPON optics
        if self._is_epon_chassis():
            epon_metrics = self._get_epon_optical_metrics()
            if epon_metrics:
                with self._optical_lock:
                    self._optical_cache[cache_key] = (now_mono, [dict(m) for m in epon_metrics])
                return epon_metrics

        # GPON Candidate Optical Trees across SyROtech / V-SOL firmware variants:
        gpon_trees = [
            # Tree 1: GPON_New-Pon.my official gOnuOpticalInfoTable (1.3.6.1.4.1.37950.1.1.6.1.1.3.1)
            {
                'rx': '1.3.6.1.4.1.37950.1.1.6.1.1.3.1.7',
                'tx': '1.3.6.1.4.1.37950.1.1.6.1.1.3.1.6',
                'olt_rx': '1.3.6.1.4.1.37950.1.1.6.1.1.3.1.8',
                'temp': '1.3.6.1.4.1.37950.1.1.6.1.1.3.1.3',
                'volt': '1.3.6.1.4.1.37950.1.1.6.1.1.3.1.4',
                'bias': '1.3.6.1.4.1.37950.1.1.6.1.1.3.1.5',
                'dist': '1.3.6.1.4.1.37950.1.1.6.1.1.12.1.3'
            },
            # Tree 2: Enterprise alternate subtree (GPON_New-Olt.my: opmDiagInfoTable 1.3.6.1.4.1.37950.1.1.5.12.2.1.8.1)
            {
                'rx': '1.3.6.1.4.1.37950.1.1.5.12.2.1.8.1.7',
                'tx': '1.3.6.1.4.1.37950.1.1.5.12.2.1.8.1.6',
                'olt_rx': None,  # opmDiagInfoEntry defines columns 1..7 (no OLT Rx column)
                'temp': '1.3.6.1.4.1.37950.1.1.5.12.2.1.8.1.3',
                'volt': '1.3.6.1.4.1.37950.1.1.5.12.2.1.8.1.4',
                'bias': '1.3.6.1.4.1.37950.1.1.5.12.2.1.8.1.5',
                'dist': '1.3.6.1.4.1.37950.1.1.6.1.1.12.1.3'  # gpon_distance
            },
            # Tree 3: China Telecom CTC GPON standard (1.3.6.1.4.1.17409.2.3.4.3.1)
            {
                'rx': '1.3.6.1.4.1.17409.2.3.4.3.1.2',
                'tx': '1.3.6.1.4.1.17409.2.3.4.3.1.1',
                'olt_rx': '1.3.6.1.4.1.17409.2.3.4.3.1.3',
                'temp': '1.3.6.1.4.1.17409.2.3.4.3.1.6',
                'volt': '1.3.6.1.4.1.17409.2.3.4.3.1.5',
                'bias': None,
                'dist': '1.3.6.1.4.1.37950.1.1.6.1.1.12.1.3'
            }
        ]

        merged_metrics: Dict[Tuple[int, int], Dict[str, Any]] = {}
        walk_timeout = max(float(getattr(self, 'default_timeout', 3.0) or 3.0), 4.0)
        probe_timeout = 1.5

        for tree in gpon_trees:
            rx_probe = self._safe_probe(tree['rx'], timeout=probe_timeout, retries=1) if tree.get('rx') else False
            olt_probe = self._safe_probe(tree['olt_rx'], timeout=probe_timeout, retries=1) if tree.get('olt_rx') else False
            tx_probe = self._safe_probe(tree['tx'], timeout=probe_timeout, retries=1) if tree.get('tx') else False

            if not (rx_probe or olt_probe or tx_probe):
                continue

            opt_tables = []
            if rx_probe:
                opt_tables.append(('rx', tree['rx']))
            elif tree.get('rx') and self._safe_probe(tree['rx'], timeout=probe_timeout, retries=1):
                opt_tables.append(('rx', tree['rx']))

            if olt_probe:
                opt_tables.append(('olt_rx', tree['olt_rx']))
            elif tree.get('olt_rx') and self._safe_probe(tree['olt_rx'], timeout=probe_timeout, retries=1):
                opt_tables.append(('olt_rx', tree['olt_rx']))

            if tx_probe:
                opt_tables.append(('tx', tree['tx']))
            elif tree.get('tx') and self._safe_probe(tree['tx'], timeout=probe_timeout, retries=1):
                opt_tables.append(('tx', tree['tx']))

            if tree.get('temp') and self._safe_probe(tree['temp'], timeout=probe_timeout, retries=1):
                opt_tables.append(('temp', tree['temp']))
            if tree.get('volt') and self._safe_probe(tree['volt'], timeout=probe_timeout, retries=1):
                opt_tables.append(('volt', tree['volt']))
            if tree.get('bias') and self._safe_probe(tree['bias'], timeout=probe_timeout, retries=1):
                opt_tables.append(('bias', tree['bias']))
            if tree.get('dist') and self._safe_probe(tree['dist'], timeout=probe_timeout, retries=1):
                opt_tables.append(('dist', tree['dist']))

            opt_results = {}
            with ThreadPoolExecutor(max_workers=min(3, len(opt_tables) or 1)) as pool:
                future_map = {
                    pool.submit(self.snmp.bulk_walk, self.ip_address, self.community, oid, port=self.port, timeout=walk_timeout, retries=2, max_rows=1000): key
                    for key, oid in opt_tables
                }
                for f in as_completed(future_map):
                    key = future_map[f]
                    try:
                        opt_results[key] = f.result()
                    except Exception:
                        opt_results[key] = []

            rx_rows = opt_results.get('rx', [])
            olt_rx_rows = opt_results.get('olt_rx', [])
            tx_rows = opt_results.get('tx', [])
            temp_rows = opt_results.get('temp', [])
            volt_rows = opt_results.get('volt', [])
            bias_rows = opt_results.get('bias', [])
            dist_rows = opt_results.get('dist', [])

            rx_map = {}
            for oid_str, raw_v in rx_rows:
                p, o = self._parse_oid_index(oid_str, tree['rx'])
                if p and o:
                    rx_map[(p, o)] = raw_v

            olt_rx_map = {}
            for oid_str, raw_v in olt_rx_rows:
                p, o = self._parse_oid_index(oid_str, tree['olt_rx'])
                if p and o:
                    olt_rx_map[(p, o)] = raw_v

            tx_map = {}
            for oid_str, raw_v in tx_rows:
                p, o = self._parse_oid_index(oid_str, tree['tx'])
                if p and o:
                    tx_map[(p, o)] = raw_v

            temp_map = {}
            for oid_str, raw_v in temp_rows:
                p, o = self._parse_oid_index(oid_str, tree['temp'])
                if p and o:
                    temp_map[(p, o)] = raw_v

            volt_map = {}
            for oid_str, raw_v in volt_rows:
                p, o = self._parse_oid_index(oid_str, tree['volt'])
                if p and o:
                    volt_map[(p, o)] = raw_v

            bias_map = {}
            if tree.get('bias'):
                for oid_str, raw_v in bias_rows:
                    p, o = self._parse_oid_index(oid_str, tree['bias'])
                    if p and o:
                        bias_map[(p, o)] = raw_v

            dist_map = {}
            for oid_str, raw_v in dist_rows:
                p, o = self._parse_oid_index(oid_str, tree['dist'])
                if p and o:
                    dist_map[(p, o)] = raw_v

            all_coords = set(rx_map.keys()) | set(olt_rx_map.keys()) | set(tx_map.keys()) | set(dist_map.keys())
            for p_num, onu_idx in sorted(all_coords):
                coord = (p_num, onu_idx)
                if coord not in merged_metrics:
                    merged_metrics[coord] = {
                        'pon_port_num': p_num,
                        'onu_index': onu_idx,
                        'rx_power_dbm': None,
                        'tx_power_dbm': None,
                        'olt_rx_power_dbm': None,
                        'temperature': None,
                        'voltage': None,
                        'bias_current': None,
                        'distance_m': None
                    }

                cur = merged_metrics[coord]

                raw_rx = rx_map.get(coord)
                rx_dbm = _parse_optical_dbm(raw_rx, is_rx=True)
                if rx_dbm is not None and cur['rx_power_dbm'] is None:
                    cur['rx_power_dbm'] = rx_dbm

                raw_olt_rx = olt_rx_map.get(coord)
                olt_rx_dbm = _parse_optical_dbm(raw_olt_rx, is_rx=True)
                if olt_rx_dbm is not None and cur['olt_rx_power_dbm'] is None:
                    cur['olt_rx_power_dbm'] = olt_rx_dbm

                raw_tx = tx_map.get(coord)
                tx_dbm = _parse_optical_dbm(raw_tx, is_rx=False)
                if tx_dbm is not None and cur['tx_power_dbm'] is None:
                    cur['tx_power_dbm'] = tx_dbm

                raw_temp = temp_map.get(coord)
                temp_val = _parse_temp(raw_temp)
                if temp_val is not None and cur['temperature'] is None:
                    cur['temperature'] = temp_val

                raw_volt = volt_map.get(coord)
                volt_val = _parse_volt(raw_volt)
                if volt_val is not None and cur['voltage'] is None:
                    cur['voltage'] = volt_val

                raw_bias = bias_map.get(coord)
                bias_val = _parse_bias(raw_bias)
                if bias_val is not None and cur.get('bias_current') is None:
                    cur['bias_current'] = bias_val

                raw_dist = dist_map.get(coord)
                dist_val = _parse_dist(raw_dist)
                if dist_val is not None and cur['distance_m'] is None:
                    cur['distance_m'] = dist_val

            # If this candidate optical tree returned valid optical metrics for active ONUs, stop probing redundant trees
            if merged_metrics and any(m.get('rx_power_dbm') is not None or m.get('olt_rx_power_dbm') is not None for m in merged_metrics.values()):
                break

        # Ground Truth Optical Fallback:
        # If ONU OMCI Rx is null but OLT SFP receiver detected Rx power, apply fallback
        for cur in merged_metrics.values():
            if cur['rx_power_dbm'] is None and cur['olt_rx_power_dbm'] is not None:
                cur['rx_power_dbm'] = cur['olt_rx_power_dbm']

        has_valid_optics = any(
            m['rx_power_dbm'] is not None or m['olt_rx_power_dbm'] is not None or m['tx_power_dbm'] is not None
            for m in merged_metrics.values()
        )
        if has_valid_optics:
            res = list(merged_metrics.values())
            with self._optical_lock:
                self._optical_cache[cache_key] = (now_mono, [dict(m) for m in res])
            return res

        # If GPON returned no valid optical rows, probe EPON optical diagnostics
        epon_res = self._get_epon_optical_metrics()
        if epon_res:
            with self._optical_lock:
                self._optical_cache[cache_key] = (now_mono, [dict(m) for m in epon_res])
            return epon_res

        res = list(merged_metrics.values()) if merged_metrics else []
        with self._optical_lock:
            self._optical_cache[cache_key] = (now_mono, [dict(m) for m in res])
        return res

    def _get_epon_optical_metrics(self) -> List[Dict[str, Any]]:
        """Query optical telemetry from official EPON onuOpmDiagTable with CTC and BDCOM fallbacks."""
        metrics = []
        if not self.is_snmp_responsive():
            return metrics

        # Candidate EPON optical trees
        trees = [
            # Tree 1: SyROtech opmDiagInfoTable (1.3.6.1.4.1.37950.1.1.5.11.2.1.8.1 or .12...)
            {
                'rx': self._epon_oid('epon_opt_info_rx'),
                'tx': self._epon_oid('epon_opt_info_tx'),
                'temp': self._epon_oid('epon_opt_info_temp'),
                'volt': self._epon_oid('epon_opt_info_volt'),
                'bias': self._epon_oid('epon_opt_info_bias'),
                'dist': self._epon_oid('epon_distance')
            },
            # Tree 2: SyROtech / V-SOL onuOpmDiagTable (1.3.6.1.4.1.37950.1.1.5.11.2.1.13.1 or .12...)
            {
                'rx': self._epon_oid('epon_opt_rx'),
                'tx': self._epon_oid('epon_opt_tx'),
                'temp': self._epon_oid('epon_opt_temp'),
                'volt': self._epon_oid('epon_opt_volt'),
                'bias': self._epon_oid('epon_opt_bias'),
                'dist': self._epon_oid('epon_distance')
            },
            # Tree 3: China Telecom CTC EPON optical table (1.3.6.1.4.1.17409.2.3.4.3.1)
            {
                'rx': SYRO_OIDS['ctc_onu_opt_rx'],
                'tx': SYRO_OIDS['ctc_onu_opt_tx'],
                'temp': SYRO_OIDS['ctc_onu_opt_temp'],
                'volt': SYRO_OIDS['ctc_onu_opt_volt'],
                'dist': None
            },
            # Tree 4: BDCOM EPON optical table (1.3.6.1.4.1.3320.101.10.5.1)
            {
                'rx': SYRO_OIDS['bdcom_onu_opt_rx'],
                'tx': SYRO_OIDS['bdcom_onu_opt_tx'],
                'temp': None,
                'volt': None,
                'dist': SYRO_OIDS['bdcom_onu_rtt']
            }
        ]

        walk_timeout = max(float(getattr(self, 'default_timeout', 3.0) or 3.0), 4.0)

        for tree in trees:
            # Resilient pre-probe: verify subtree with 3.5s and 2 retries
            has_sub = self._safe_probe(tree['rx'], timeout=3.5, retries=2)
            if not has_sub and tree.get('tx'):
                has_sub = self._safe_probe(tree['tx'], timeout=3.5, retries=2)
            if not has_sub:
                continue

            opt_queries = [('rx', tree['rx'])]
            if tree.get('tx'): opt_queries.append(('tx', tree['tx']))
            if tree.get('temp'): opt_queries.append(('temp', tree['temp']))
            if tree.get('volt'): opt_queries.append(('volt', tree['volt']))
            if tree.get('bias'): opt_queries.append(('bias', tree['bias']))
            if tree.get('dist'): opt_queries.append(('dist', tree['dist']))

            opt_walks = {}
            with ThreadPoolExecutor(max_workers=min(5, len(opt_queries) or 1)) as pool:
                fut_map = {
                    pool.submit(self.snmp.bulk_walk, self.ip_address, self.community, oid, port=self.port, timeout=walk_timeout, retries=2, max_rows=1000): key
                    for key, oid in opt_queries
                }
                for f in as_completed(fut_map):
                    key = fut_map[f]
                    try:
                        opt_walks[key] = f.result()
                    except Exception:
                        opt_walks[key] = []

            rx_rows = opt_walks.get('rx', [])
            tx_rows = opt_walks.get('tx', [])
            temp_rows = opt_walks.get('temp', [])
            volt_rows = opt_walks.get('volt', [])
            bias_rows = opt_walks.get('bias', [])
            dist_rows = opt_walks.get('dist', [])
            dist_base = tree.get('dist')

            # Fallback to EPON_New.my onuAuthInfoDistance2 (epon_auth2_dist) if epon_distance (onuRttTable) was empty
            if not dist_rows and dist_base:
                alt_dist_oid = self._epon_oid('epon_auth2_dist')
                if alt_dist_oid != dist_base:
                    alt_rows = self.snmp.bulk_walk(self.ip_address, self.community, alt_dist_oid, port=self.port, timeout=walk_timeout, retries=1, max_rows=1000)
                    if alt_rows:
                        dist_rows = alt_rows
                        dist_base = alt_dist_oid

            if not rx_rows and not tx_rows and not temp_rows and not volt_rows:
                continue

            rx_map = {}
            for oid_str, val in rx_rows:
                p, o = self._parse_oid_index(oid_str, tree['rx'])
                if p and o:
                    rx_map[(p, o)] = val

            tx_map = {}
            for oid_str, val in tx_rows:
                p, o = self._parse_oid_index(oid_str, tree['tx'])
                if p and o:
                    tx_map[(p, o)] = val

            temp_map = {}
            for oid_str, val in temp_rows:
                p, o = self._parse_oid_index(oid_str, tree['temp'])
                if p and o:
                    temp_map[(p, o)] = val

            volt_map = {}
            for oid_str, val in volt_rows:
                p, o = self._parse_oid_index(oid_str, tree['volt'])
                if p and o:
                    volt_map[(p, o)] = val

            bias_map = {}
            if tree.get('bias'):
                for oid_str, val in bias_rows:
                    p, o = self._parse_oid_index(oid_str, tree['bias'])
                    if p and o:
                        bias_map[(p, o)] = val

            dist_map = {}
            if dist_base:
                for oid_str, val in dist_rows:
                    p, o = self._parse_oid_index(oid_str, dist_base)
                    if p and o:
                        dist_map[(p, o)] = val

            all_coords = sorted(list(set(rx_map.keys()) | set(tx_map.keys()) | set(temp_map.keys()) | set(volt_map.keys())))
            for p_num, onu_idx in all_coords:
                if not p_num or not onu_idx:
                    continue

                norm_p = 1 if p_num == 0 else p_num
                raw_rx = rx_map.get((p_num, onu_idx))
                rx_dbm = _parse_optical_dbm(raw_rx, is_rx=True) if raw_rx is not None else None
                raw_tx = tx_map.get((p_num, onu_idx))
                tx_dbm = _parse_optical_dbm(raw_tx, is_rx=False) if raw_tx is not None else None
                raw_temp = temp_map.get((p_num, onu_idx))
                temp_val = _parse_temp(raw_temp) if raw_temp is not None else None
                raw_volt = volt_map.get((p_num, onu_idx))
                volt_val = _parse_volt(raw_volt) if raw_volt is not None else None
                if volt_val is None and raw_volt is not None:
                    try:
                        m_v = re.search(r'[-+]?\d+(?:\.\d+)?', str(raw_volt))
                        if m_v:
                            v_f = float(m_v.group(0))
                            if v_f > 100: v_f /= 1000.0
                            if 0.0 < v_f < 0.5:
                                volt_val = round(v_f, 2)
                    except Exception:
                        pass

                raw_dist = dist_map.get((p_num, onu_idx))
                dist_val = _parse_dist(raw_dist) if raw_dist is not None else None
                raw_bias = bias_map.get((p_num, onu_idx))
                bias_val = _parse_bias(raw_bias) if raw_bias is not None else None

                metrics.append({
                    'pon_port_num': norm_p,
                    'onu_index': onu_idx,
                    'serial_number': None,
                    'rx_power_dbm': rx_dbm,
                    'tx_power_dbm': tx_dbm,
                    'olt_rx_power_dbm': None,
                    'temperature': temp_val,
                    'voltage': volt_val,
                    'bias_current': bias_val,
                    'distance_m': dist_val
                })

            if metrics:
                return metrics

        return metrics

    def get_sfp_transceivers(self) -> List[Dict[str, Any]]:
        """Retrieve live PON SFP transceiver optical DDM diagnostics for both GPON and EPON."""
        sfps = []
        if not self.is_snmp_responsive():
            return sfps

        is_epon = self._is_epon_chassis()

        # Defect 57: Increase max_rows to 64 to support large 48-port modular chassis
        # 1. Universal SyROtech enterprise PON SFP Transceiver Table (ponTransceiverTable: 1.3.6.1.4.1.37950.1.1.5.10.13.1.1)
        base_tx = SYRO_OIDS['epon_sfp_tx_power']
        tx_rows = self.snmp.bulk_walk(self.ip_address, self.community, base_tx, port=self.port, max_rows=64)
        temp_rows = {k.lstrip('.'): v for k, v in self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['epon_sfp_temp'], port=self.port, max_rows=64)}
        volt_rows = {k.lstrip('.'): v for k, v in self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['epon_sfp_volt'], port=self.port, max_rows=64)}
        bias_rows = {k.lstrip('.'): v for k, v in self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['epon_sfp_bias'], port=self.port, max_rows=64)}
        vendor_rows = {k.lstrip('.'): v for k, v in self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['epon_sfp_vendor'], port=self.port, max_rows=64)}
        wavelen_rows = {k.lstrip('.'): v for k, v in self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['epon_sfp_wavelen'], port=self.port, max_rows=64)}
        serial_rows = {k.lstrip('.'): v for k, v in self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['epon_sfp_serial'], port=self.port, max_rows=64)}

        base_temp_clean = SYRO_OIDS['epon_sfp_temp'].lstrip('.')
        base_volt_clean = SYRO_OIDS['epon_sfp_volt'].lstrip('.')
        base_bias_clean = SYRO_OIDS['epon_sfp_bias'].lstrip('.')
        base_vendor_clean = SYRO_OIDS['epon_sfp_vendor'].lstrip('.')
        base_wavelen_clean = SYRO_OIDS['epon_sfp_wavelen'].lstrip('.')
        base_serial_clean = SYRO_OIDS['epon_sfp_serial'].lstrip('.')

        for oid_str, raw_tx in tx_rows:
            # Defect 58: Robust port index extraction (prefer single scalar 1..64 index before multi-part parser)
            o_clean = oid_str.lstrip('.')
            tail = o_clean.split(base_tx.lstrip('.') + '.')[-1]
            if tail.isdigit() and 1 <= int(tail) <= 64:
                p_id = int(tail)
            else:
                p_parsed, _ = self._parse_oid_index(oid_str, base_tx)
                p_id = p_parsed if (p_parsed and 1 <= p_parsed <= 64) else (int(tail) if tail.isdigit() else len(sfps) + 1)
            tx_pwr = _parse_optical_dbm(raw_tx)
            raw_temp = temp_rows.get(f"{base_temp_clean}.{tail}")
            raw_volt = volt_rows.get(f"{base_volt_clean}.{tail}")
            raw_bias = bias_rows.get(f"{base_bias_clean}.{tail}")
            raw_vendor = vendor_rows.get(f"{base_vendor_clean}.{tail}")
            raw_wavelen = wavelen_rows.get(f"{base_wavelen_clean}.{tail}")
            raw_serial = serial_rows.get(f"{base_serial_clean}.{tail}")

            # Defect 59: Accurate voltage scaling (microvolts / millivolts / volts), decoding colon-hex strings
            volt_v = None
            if raw_volt is not None:
                try:
                    dec_volt = decode_telecom_string(raw_volt)
                    m_v = re.search(r'[-+]?\d+(?:\.\d+)?', dec_volt)
                    if m_v:
                        v_num = float(m_v.group(0))
                        if v_num > 100000: v_num /= 1000000.0
                        elif v_num > 100: v_num /= 1000.0
                        if 0.5 <= v_num <= 6.0: volt_v = round(v_num, 2)
                except Exception:
                    pass

            # Defect 60: Accurate laser bias current scaling (microamps / 10uA / mA), decoding colon-hex strings
            bias_ma = None
            if raw_bias is not None:
                try:
                    dec_bias = decode_telecom_string(raw_bias)
                    m_b = re.search(r'[-+]?\d+(?:\.\d+)?', dec_bias)
                    if m_b:
                        b_num = float(m_b.group(0))
                        if b_num > 1000: b_num /= 1000.0
                        elif b_num > 100: b_num /= 100.0
                        if 0.1 <= b_num <= 150.0: bias_ma = round(b_num, 2)
                except Exception:
                    pass

            # Dynamic vendor label based on MIB transceiver table or architecture
            vendor_str = sanitize_telecom_text(raw_vendor) if raw_vendor else ''
            if not vendor_str:
                vendor_str = 'SyROtech SFP PX20+' if is_epon else 'SyROtech GPON SFP C++'

            wavelen_str = '1490 nm'
            if raw_wavelen:
                try:
                    w_num = int(re.search(r'\d+', str(raw_wavelen)).group(0))
                    if 800 <= w_num <= 1650:
                        wavelen_str = f"{w_num} nm"
                except Exception:
                    pass

            serial_str = sanitize_telecom_text(raw_serial) if raw_serial else ''

            sfps.append({
                'pon_index': p_id,
                'name': f"EPON0/{p_id}" if is_epon else f"GPON0/{p_id}",
                'tx_power_dbm': tx_pwr,
                'temperature_c': _parse_temp(raw_temp),
                'voltage_v': volt_v,
                'bias_current_ma': bias_ma,
                'vendor': vendor_str,
                'wavelength': wavelen_str,
                'serial_number': serial_str,
                'active_onus': 0
            })

        # Defect 62: CTC SFP fallback on both EPON and hybrid GPON chassis
        if not sfps:
            ctc_tx_rows = self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['ctc_sfp_tx'], port=self.port, max_rows=64)
            if ctc_tx_rows:
                for oid_str, raw_tx in ctc_tx_rows:
                    tail = oid_str.lstrip('.').split(SYRO_OIDS['ctc_sfp_tx'].lstrip('.') + '.')[-1]
                    if tail.isdigit() and 1 <= int(tail) <= 64:
                        p_id = int(tail)
                    else:
                        p_parsed, _ = self._parse_oid_index(oid_str, SYRO_OIDS['ctc_sfp_tx'])
                        p_id = p_parsed if (p_parsed and 1 <= p_parsed <= 64) else (int(tail) if tail.isdigit() else len(sfps) + 1)
                    sfps.append({
                        'pon_index': p_id,
                        'name': f"EPON0/{p_id}" if is_epon else f"GPON0/{p_id}",
                        'tx_power_dbm': _parse_optical_dbm(raw_tx),
                        'temperature_c': None,
                        'voltage_v': None,
                        'bias_current_ma': None,
                        'vendor': '',
                        'wavelength': '1490 nm',
                        'serial_number': '',
                        'active_onus': 0
                    })

        # Defect 63: BDCOM SFP fallback with bias current and supply voltage extractions
        if not sfps:
            bdcom_tx_rows = self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['bdcom_sfp_tx'], port=self.port, max_rows=64)
            if bdcom_tx_rows:
                b_temp = {k.lstrip('.'): v for k, v in self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['bdcom_sfp_temp'], port=self.port, max_rows=64)}
                b_volt = {k.lstrip('.'): v for k, v in self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['bdcom_sfp_volt'], port=self.port, max_rows=64)}
                b_bias = {k.lstrip('.'): v for k, v in self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['bdcom_sfp_bias'], port=self.port, max_rows=64)}
                base_b_temp = SYRO_OIDS['bdcom_sfp_temp'].lstrip('.')
                base_b_volt = SYRO_OIDS['bdcom_sfp_volt'].lstrip('.')
                base_b_bias = SYRO_OIDS['bdcom_sfp_bias'].lstrip('.')

                for oid_str, raw_tx in bdcom_tx_rows:
                    p_parsed, _ = self._parse_oid_index(oid_str, SYRO_OIDS['bdcom_sfp_tx'])
                    tail = oid_str.split(SYRO_OIDS['bdcom_sfp_tx'] + '.')[-1]
                    p_id = p_parsed if (p_parsed and 1 <= p_parsed <= 64) else (int(tail) if tail.isdigit() else len(sfps) + 1)
                    raw_b_volt = b_volt.get(f"{base_b_volt}.{tail}")
                    raw_b_bias = b_bias.get(f"{base_b_bias}.{tail}")

                    volt_v = None
                    if raw_b_volt:
                        try:
                            v_n = float(re.search(r'[-+]?\d+(?:\.\d+)?', str(raw_b_volt)).group(0))
                            if v_n > 100: v_n /= 1000.0
                            if 0.5 <= v_n <= 6.0: volt_v = round(v_n, 2)
                        except Exception: pass

                    bias_ma = None
                    if raw_b_bias:
                        try:
                            b_n = float(re.search(r'[-+]?\d+(?:\.\d+)?', str(raw_b_bias)).group(0))
                            if b_n > 1000: b_n /= 1000.0
                            elif b_n > 100: b_n /= 100.0
                            if 0.1 <= b_n <= 150.0: bias_ma = round(b_n, 2)
                        except Exception: pass

                    sfps.append({
                        'pon_index': p_id,
                        'name': f"EPON0/{p_id}" if is_epon else f"GPON0/{p_id}",
                        'tx_power_dbm': _parse_optical_dbm(raw_tx),
                        'temperature_c': _parse_temp(b_temp.get(f"{base_b_temp}.{tail}")),
                        'voltage_v': volt_v,
                        'bias_current_ma': bias_ma,
                        'vendor': '',
                        'wavelength': '1490 nm',
                        'serial_number': '',
                        'active_onus': 0
                    })

        # Defect 64 / Fallback: synthesize SFP entries for discovered PON ports so SFP Tab 3 is never blank
        if not sfps:
            try:
                known_pons = getattr(self.device, 'pon_ports', []) or []
                if known_pons:
                    for p in known_pons:
                        p_id = getattr(p, 'port_id', None) if hasattr(p, 'port_id') else (p.get('port_id', 1) if isinstance(p, dict) else 1)
                        tx_v = getattr(p, 'tx_power_dbm', None) if hasattr(p, 'tx_power_dbm') else (p.get('tx_power_dbm') if isinstance(p, dict) else None)
                        sfps.append({
                            'pon_index': p_id,
                            'name': f"EPON0/{p_id}" if is_epon else f"GPON0/{p_id}",
                            'tx_power_dbm': tx_v,
                            'temperature_c': None,
                            'voltage_v': None,
                            'bias_current_ma': None,
                            'vendor': 'SyROtech SFP PX20+' if is_epon else 'SyROtech GPON SFP C++',
                            'wavelength': '1490 nm',
                            'serial_number': '',
                            'active_onus': getattr(p, 'online_onus', 0) if hasattr(p, 'online_onus') else 0
                        })
                else:
                    total_pons = getattr(self.device, 'total_pon_ports', 0) or 0
                    if total_pons > 0:
                        for p_id in range(1, total_pons + 1):
                            sfps.append({
                                'pon_index': p_id,
                                'name': f"EPON0/{p_id}" if is_epon else f"GPON0/{p_id}",
                                'tx_power_dbm': None,
                                'temperature_c': None,
                                'voltage_v': None,
                                'bias_current_ma': None,
                                'vendor': 'SyROtech SFP PX20+' if is_epon else 'SyROtech GPON SFP C++',
                                'wavelength': '1490 nm',
                                'serial_number': '',
                                'active_onus': 0
                            })
            except Exception:
                pass

        return sfps

    def get_pon_performance(self) -> List[Dict[str, Any]]:
        """Retrieve per-PON speed, max burst, utilization %, byte/packet mix, CRC errors, drops & collisions."""
        perf: List[Dict[str, Any]] = []
        if not self.is_snmp_responsive():
            return perf

        is_epon = self._is_epon_chassis()
        nominal_dn_mbps = 1250.0 if is_epon else 2488.0
        nominal_up_mbps = 1250.0 if is_epon else 1244.0

        def _num(raw_val: Any) -> Optional[float]:
            if raw_val is None:
                return None
            try:
                dec = decode_telecom_string(raw_val).strip()
                m = re.search(r'[-+]?\d+(?:\.\d+)?', dec)
                return max(0.0, float(m.group(0))) if m else None
            except Exception:
                return None

        def _norm_speed_mbps(raw_val: Any) -> Optional[float]:
            v = _num(raw_val)
            if v is None:
                return None
            txt = str(raw_val).lower()
            if 'kbps' in txt or ('k' in txt and 'mbps' not in txt):
                return round(v / 1000.0, 4)
            if 'bps' in txt and 'mbps' not in txt and 'kbps' not in txt:
                return round(v / 1_000_000.0, 4)
            if v > 10_000_000:
                return round(v / 1_000_000.0, 4)
            if v > 10_000:
                return round(v / 1000.0, 4)
            return round(v, 4)

        perf_keys = {
            'up_octets': SYRO_OIDS['pon_perf_up_octets'],
            'up_speed': SYRO_OIDS['pon_perf_up_speed'],
            'up_max': SYRO_OIDS['pon_perf_up_max_band'],
            'up_prop': SYRO_OIDS['pon_perf_up_proportion'],
            'up_ucast': SYRO_OIDS['pon_perf_up_ucast'],
            'up_bcast': SYRO_OIDS['pon_perf_up_bcast'],
            'up_mcast': SYRO_OIDS['pon_perf_up_mcast'],
            'up_crc': SYRO_OIDS['pon_perf_up_crc'],
            'up_coll': SYRO_OIDS['pon_perf_up_collisions'],
            'up_drops': SYRO_OIDS['pon_perf_up_drops'],
            'down_octets': SYRO_OIDS['pon_perf_down_octets'],
            'down_speed': SYRO_OIDS['pon_perf_down_speed'],
            'down_max': SYRO_OIDS['pon_perf_down_max_band'],
            'down_prop': SYRO_OIDS['pon_perf_down_proportion'],
            'down_ucast': SYRO_OIDS['pon_perf_down_ucast'],
            'down_bcast': SYRO_OIDS['pon_perf_down_bcast'],
            'down_mcast': SYRO_OIDS['pon_perf_down_mcast'],
            'down_crc': SYRO_OIDS['pon_perf_down_crc'],
            'down_coll': SYRO_OIDS['pon_perf_down_collisions'],
            'down_drops': SYRO_OIDS['pon_perf_down_drops'],
            'down_bytes': SYRO_OIDS['pon_perf_down_bytes'],
            'up_bytes': SYRO_OIDS['pon_perf_up_bytes'],
        }

        probe_ok = self._safe_probe(perf_keys['up_octets'], timeout=2.0, retries=1) or self._safe_probe(perf_keys['down_octets'], timeout=2.0, retries=1)
        by_port: Dict[int, Dict[str, Any]] = {}
        if probe_ok:
            walk_results: Dict[str, List[Tuple[str, Any]]] = {}
            with ThreadPoolExecutor(max_workers=6) as pool:
                fut_map = {
                    pool.submit(self.snmp.bulk_walk, self.ip_address, self.community, oid, port=self.port, timeout=3.5, retries=1, max_rows=64): k
                    for k, oid in perf_keys.items()
                }
                for f in as_completed(fut_map):
                    k = fut_map[f]
                    try:
                        walk_results[k] = f.result() or []
                    except Exception:
                        walk_results[k] = []

            for k, rows in walk_results.items():
                base_oid = perf_keys[k]
                for oid_str, val in rows:
                    if not oid_str.startswith(base_oid + '.'):
                        continue
                    tail = oid_str[len(base_oid) + 1:].split('.')[-1]
                    if not tail.isdigit():
                        continue
                    p_id = int(tail)
                    if p_id <= 0 or p_id > 64:
                        continue
                    by_port.setdefault(p_id, {})[k] = val

        if by_port:
            for p_id in sorted(by_port):
                r = by_port[p_id]
                up_bytes = int(_num(r.get('up_bytes')) or _num(r.get('up_octets')) or 0)
                down_bytes = int(_num(r.get('down_bytes')) or _num(r.get('down_octets')) or 0)
                up_speed = _norm_speed_mbps(r.get('up_speed')) or 0.0
                down_speed = _norm_speed_mbps(r.get('down_speed')) or 0.0
                up_max = _norm_speed_mbps(r.get('up_max')) or up_speed
                down_max = _norm_speed_mbps(r.get('down_max')) or down_speed

                raw_dn_prop = _num(r.get('down_prop'))
                raw_up_prop = _num(r.get('up_prop'))
                dn_util = min(100.0, round(raw_dn_prop, 2)) if raw_dn_prop is not None and raw_dn_prop <= 100.0 else min(100.0, round((down_speed / nominal_dn_mbps) * 100.0, 2))
                up_util = min(100.0, round(raw_up_prop, 2)) if raw_up_prop is not None and raw_up_prop <= 100.0 else min(100.0, round((up_speed / nominal_up_mbps) * 100.0, 2))

                dn_uc = int(_num(r.get('down_ucast')) or 0)
                dn_bc = int(_num(r.get('down_bcast')) or 0)
                dn_mc = int(_num(r.get('down_mcast')) or 0)
                up_uc = int(_num(r.get('up_ucast')) or 0)
                up_bc = int(_num(r.get('up_bcast')) or 0)
                up_mc = int(_num(r.get('up_mcast')) or 0)

                dn_crc = int(_num(r.get('down_crc')) or 0)
                up_crc = int(_num(r.get('up_crc')) or 0)
                dn_drop = int(_num(r.get('down_drops')) or 0)
                up_drop = int(_num(r.get('up_drops')) or 0)
                dn_coll = int(_num(r.get('down_coll')) or 0)
                up_coll = int(_num(r.get('up_coll')) or 0)

                perf.append({
                    'pon_index': p_id,
                    'name': f"EPON0/{p_id}" if is_epon else f"GPON0/{p_id}",
                    'link_speed': '1.25G/1.25G' if is_epon else '2.5G/1.25G',
                    'speed_mbps': down_speed or nominal_dn_mbps,
                    'down_speed_mbps': down_speed,
                    'up_speed_mbps': up_speed,
                    'down_max_mbps': down_max,
                    'up_max_mbps': up_max,
                    'down_util_pct': dn_util,
                    'up_util_pct': up_util,
                    'in_octets': up_bytes,
                    'out_octets': down_bytes,
                    'tx_octets': down_bytes,
                    'rx_octets': up_bytes,
                    'down_bytes': down_bytes,
                    'up_bytes': up_bytes,
                    'tx_packets': dn_uc + dn_bc + dn_mc,
                    'rx_packets': up_uc + up_bc + up_mc,
                    'unicast_pkts': dn_uc + up_uc,
                    'broadcast_pkts': dn_bc + up_bc,
                    'multicast_pkts': dn_mc + up_mc,
                    'tx_drops': dn_drop,
                    'rx_drops': up_drop,
                    'drops': dn_drop + up_drop,
                    'crc_errors': dn_crc + up_crc,
                    'collisions': dn_coll + up_coll,
                    'error_count': dn_crc + up_crc + dn_drop + up_drop,
                })
            return perf

        # Fallback: standard IF-MIB counters when enterprise PON perf table is unavailable
        up_octets = self.snmp.bulk_walk(self.ip_address, self.community, '1.3.6.1.2.1.31.1.1.1.6', port=self.port, max_rows=64)
        base_oct = '1.3.6.1.2.1.31.1.1.1.6'
        if not up_octets:
            up_octets = self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['epon_port_up_octets'], port=self.port, max_rows=64)
            base_oct = SYRO_OIDS['epon_port_up_octets']

        dn_octets_map = dict(self.snmp.bulk_walk(self.ip_address, self.community, '1.3.6.1.2.1.31.1.1.1.10', port=self.port, max_rows=64))
        up_speeds = dict(self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['epon_port_up_speed'], port=self.port, max_rows=64))
        in_errors = dict(self.snmp.bulk_walk(self.ip_address, self.community, '1.3.6.1.2.1.2.2.1.14', port=self.port, max_rows=64))
        base_err = '1.3.6.1.2.1.2.2.1.14'

        for oid_str, raw_oct in up_octets:
            tail = oid_str.split(base_oct + '.')[-1]
            p_id = int(tail) if tail.isdigit() else len(perf) + 1
            sp = up_speeds.get(f"{SYRO_OIDS['epon_port_up_speed']}.{tail}", 0)
            err_cnt = int(_num(in_errors.get(f"{base_err}.{tail}")) or 0)
            up_b = int(_num(raw_oct) or 0)
            dn_b = int(_num(dn_octets_map.get(f"1.3.6.1.2.1.31.1.1.1.10.{tail}")) or 0)
            perf.append({
                'pon_index': p_id,
                'name': f"EPON0/{p_id}" if is_epon else f"GPON0/{p_id}",
                'in_octets': up_b,
                'out_octets': dn_b,
                'tx_octets': dn_b,
                'rx_octets': up_b,
                'down_bytes': dn_b,
                'up_bytes': up_b,
                'error_count': err_cnt,
                'crc_errors': err_cnt,
                'drops': 0,
                'collisions': 0,
                'unicast_pkts': 0,
                'broadcast_pkts': 0,
                'multicast_pkts': 0,
                'down_speed_mbps': 0.0,
                'up_speed_mbps': _norm_speed_mbps(sp) or 0.0,
                'down_max_mbps': 0.0,
                'up_max_mbps': 0.0,
                'down_util_pct': 0.0,
                'up_util_pct': 0.0,
                'speed_mbps': float(sp) if str(sp).replace('.', '').isdigit() else nominal_dn_mbps
            })
        return perf

    def get_all_official_telemetry(self) -> Dict[str, Any]:
        """Aggregate complete live chassis health, SFP DDM, PON performance, and ONU fleet."""
        if not self.is_snmp_responsive():
            return {
                'snmp_available': False,
                'unresponsive_reason': 'SNMP agent did not respond to liveness check',
                'chassis': {},
                'power_and_fan': {},
                'sfp_transceivers': [],
                'uplink_sfp_transceivers': [],
                'uplink_performance': [],
                'autofind_onus': [],
                'lldp_neighbors': [],
                'pon_performance': [],
                'ports': [],
                'onus': [],
                'raw_oids': []
            }

        sys_info = self.get_system_info()
        health = self.get_health()
        ports = self.discover_pons()
        onus = self.discover_onus()
        sfps = self.get_sfp_transceivers()
        pon_perf = self.get_pon_performance()
        optical_metrics = self.get_optical_metrics()

        # Defect 67 & 68: Correlate PON port link/admin down state with downstream ONU status
        down_pons = set()
        for p in (ports or []):
            p_num = getattr(p, 'port_id', None) if hasattr(p, 'port_id') else (p.get('port_id') if isinstance(p, dict) else None)
            st = getattr(p, 'status', None) if hasattr(p, 'status') else (p.get('status') if isinstance(p, dict) else None)
            if p_num and st in ('OFFLINE', 'DOWN', 'ADMIN_DOWN', 'DISABLED'):
                down_pons.add(p_num)

        if down_pons:
            for o in (onus or []):
                if o.get('pon_port_num') in down_pons and o.get('status') == 'ONLINE':
                    o['status'] = 'LOS'

        return {
            'snmp_available': True,
            'chassis': {
                'name': sys_info.get('sys_name'),
                'model': sys_info.get('model'),
                'serial_number': sys_info.get('serial_number'),
                'firmware_version': sys_info.get('firmware_version'),
                'hardware_version': sys_info.get('hardware_version'),
                'mac_address': sys_info.get('mac_address'),
                'running_time': sys_info.get('running_time'),
                'uptime_seconds': health.get('uptime_seconds', 0),
                'cpu_usage': health.get('cpu_usage', 0.0),
                'memory_usage': health.get('memory_usage', 0.0),
                'temperature': health.get('temperature')
            },
            'power_and_fan': {
                'power1_status': 'OK' if sys_info.get('power1_status') == 1 else ('FAIL' if sys_info.get('power1_status') == 0 else 'N/A'),
                'power2_status': 'OK' if sys_info.get('power2_status') == 1 else ('FAIL' if sys_info.get('power2_status') == 0 else 'N/A'),
                'fan_status': 'N/A'
            },
            'sfp_transceivers': sfps,
            'uplink_sfp_transceivers': self.get_uplink_sfp_transceivers(),
            'uplink_performance': self.get_uplink_performance(),
            'autofind_onus': self.get_autofind_onus(),
            'lldp_neighbors': self.get_lldp_neighbors(),
            'pon_performance': pon_perf,
            'ports': ports,
            'onus': onus,
            'optical_metrics': optical_metrics,
            'raw_oids': [
                {'oid': SYRO_OIDS['sys_name'], 'name': 'sysHostName', 'value': sys_info.get('sys_name')},
                {'oid': SYRO_OIDS['firmware_version'], 'name': 'sysFirmVersion', 'value': sys_info.get('firmware_version')},
                {'oid': SYRO_OIDS['hardware_version'], 'name': 'sysHardVersion', 'value': sys_info.get('hardware_version')},
                {'oid': SYRO_OIDS['mac_address'], 'name': 'sysMac', 'value': sys_info.get('mac_address')},
                {'oid': SYRO_OIDS['running_time'], 'name': 'sysRunningTime', 'value': sys_info.get('running_time')},
                {'oid': SYRO_OIDS['temperature'], 'name': 'sysTemperature', 'value': health.get('temperature')},
                {'oid': SYRO_OIDS['serial_number'], 'name': 'sysSerialNumber', 'value': sys_info.get('serial_number')},
                {'oid': SYRO_OIDS['model'], 'name': 'sysDeviceModel', 'value': sys_info.get('model')},
                {'oid': SYRO_OIDS['power1_status'], 'name': 'sysPower1Status', 'value': sys_info.get('power1_status')},
                {'oid': SYRO_OIDS['power2_status'], 'name': 'sysPower2Status', 'value': sys_info.get('power2_status')},
                {'oid': SYRO_OIDS['cpu_load'], 'name': 'cpuLoad', 'value': health.get('cpu_usage')},
                {'oid': SYRO_OIDS['memory_load'], 'name': 'memoryLoad', 'value': health.get('memory_usage')}
            ]
        }

    @staticmethod
    def _parse_pon_onu_value(raw_val: Any, max_pons: int = 16, known_pon_ids: Optional[set] = None) -> Tuple[Optional[int], Optional[int], Optional[str]]:
        """
        Parse PON:ONU from any representation returned by SyROtech / V-SOL OLTs:
        1. Interface format: 'GPON0/1', 'EPON0/1', 'PON 1', 'Slot0/Port1' -> (1, None, 'Port 1')
        2. Interface with ONU: 'GPON0/1:2', 'EPON0/1:2' -> (1, 2, '1:2')
        3. Plain text with single colon: '1:44', '4:43', 'GPON01:44', 'EPON01:44'
        4. Slash format: '1/44', 'GPON0/1/44'
        5. Hex-encoded ASCII: '313A3434' -> '1:44', '343A3433' -> '4:43'
        6. Binary packed 2-byte hex: '012C' -> (1, 44), '042B' -> (4, 43), '011F' -> (1, 31)
        7. Binary packed 4-byte hex: '0001002C' -> (1, 44)
        8. Single integer: '1', '2', '3', '4' (if in known_pon_ids or 1 <= val <= max_pons) -> (val, None, f"Port {val}")
        Returns: (pon_id: Optional[int], onu_index: Optional[int], formatted_str: Optional[str])
        Strict rule: Returns (None, None, None) for uplink ports, zero values, or invalid inputs.
        """
        if not raw_val:
            return None, None, None
        raw_str = str(raw_val).strip().strip('\x00')
        if not raw_str or raw_str in ('0', '0:0', '0/0', '0.0', 'GE', 'Uplink', 'CPU', '0000'):
            return None, None, None

        # Check for explicit uplink port markers (e.g. GE1, XGE2, Uplink, MGMT)
        if any(marker in raw_str.upper() for marker in ('GE', 'ETH', 'UPLINK', 'MGMT', 'CPU', 'XGE')):
            return None, None, None

        # 1. Interface name matching (e.g. GPON0/1, EPON0/1:2, PON 1, Slot0/Port1)
        m_iface = re.search(r'(?:GPON|EPON|PON)[\s_\-]*(?:(?:\d+[\/\._\-\s]+)*0*)?(\d+)(?:[:/](\d+))?', raw_str, re.I)
        if m_iface:
            p = int(m_iface.group(1))
            o = int(m_iface.group(2)) if m_iface.group(2) else None
            if 1 <= p <= 64:
                disp = f"{p}:{o}" if o is not None else f"Port {p}"
                return p, o, disp

        # 2. Plain text with single colon: '1:44', '4:43', 'GPON01:44', 'EPON01:44'
        if raw_str.count(':') == 1:
            parts = raw_str.split(':')
            p_d = ''.join(c for c in parts[0] if c.isdigit())
            o_d = ''.join(c for c in parts[1] if c.isdigit())
            if p_d and o_d:
                p, o = int(p_d), int(o_d)
                if 1 <= p <= 64 and 1 <= o <= 256:
                    return p, o, f"{p}:{o}"
            elif p_d and not o_d:
                p = int(p_d)
                if 1 <= p <= 64:
                    return p, None, f"Port {p}"
            return None, None, None

        # 3. Slash format: '1/44'
        if '/' in raw_str:
            parts = raw_str.split('/')
            if len(parts) >= 2:
                p_d = ''.join(c for c in parts[-2] if c.isdigit())
                o_d = ''.join(c for c in parts[-1] if c.isdigit())
                if p_d and o_d:
                    p, o = int(p_d), int(o_d)
                    if 1 <= p <= 64 and 1 <= o <= 256:
                        return p, o, f"{p}:{o}"
            return None, None, None

        # 4. Clean hex string (strip colons, dashes, spaces)
        hex_clean = raw_str.replace(':', '').replace('-', '').replace(' ', '')

        # 4a. Hex-encoded ASCII: e.g. '313A3434' -> '1:44'
        try:
            if len(hex_clean) >= 4 and len(hex_clean) % 2 == 0 and all(c in '0123456789abcdefABCDEF' for c in hex_clean):
                dec = bytes.fromhex(hex_clean).decode('ascii', errors='ignore').strip('\x00').strip()
                if ':' in dec:
                    parts = dec.split(':')
                    p_d = ''.join(c for c in parts[0] if c.isdigit())
                    o_d = ''.join(c for c in parts[1] if c.isdigit())
                    if p_d and o_d:
                        p, o = int(p_d), int(o_d)
                        if 1 <= p <= 64 and 1 <= o <= 256:
                            return p, o, f"{p}:{o}"
        except Exception:
            pass

        # 4b. Binary packed hex: 2-byte ('012c' -> PON 1, ONU 44) or 4-byte ('0001002c')
        try:
            if len(hex_clean) in (4, 8) and all(c in '0123456789abcdefABCDEF' for c in hex_clean):
                raw_b = bytes.fromhex(hex_clean)
                if len(raw_b) == 2:
                    p, o = raw_b[0], raw_b[1]
                    if 1 <= p <= 64 and 1 <= o <= 256:
                        return p, o, f"{p}:{o}"
                elif len(raw_b) == 4:
                    p = (raw_b[0] << 8) | raw_b[1]
                    o = (raw_b[2] << 8) | raw_b[3]
                    if 1 <= p <= 64 and 1 <= o <= 256:
                        return p, o, f"{p}:{o}"
        except Exception:
            pass

        # 5. Plain integer port number (e.g. '1', '2', '3', '4' in macAddrTable)
        # Strictly associates to physical PON port with onu_index=None (guaranteeing ZERO bleed-over onto ONU 1).
        if raw_str.isdigit():
            val = int(raw_str)
            if known_pon_ids and val in known_pon_ids:
                return val, None, f"Port {val}"
            elif 1 <= val <= max_pons:
                return val, None, f"Port {val}"
            elif known_pon_ids and min(known_pon_ids) <= (val - 16) <= max(known_pon_ids):
                mapped_pon = val - 16
                return mapped_pon, None, f"Port {mapped_pon}"

        return None, None, None

    @staticmethod
    def _parse_gemport_value(raw_val: Any) -> Tuple[int, Optional[int], str]:
        """
        Parse Gemport Index:Id from any representation:
        1. Plain text: '1:173', '1:163'
        2. Hex-encoded ASCII: '313A313733' -> '1:173'
        3. Binary packed hex: '0100AD' -> (1, 173, '1:173')
        4. Numeric string: '173' -> (1, 173, '1:173')
        Returns: (gemport_index: int, gemport_id: Optional[int], display_str: str)
        """
        if not raw_val:
            return 1, None, "1"
        raw_str = str(raw_val).strip().strip('\x00')
        if raw_str.count(':') == 1:
            parts = raw_str.split(':')
            idx_d = ''.join(c for c in parts[0] if c.isdigit())
            gid_d = ''.join(c for c in parts[1] if c.isdigit())
            idx = int(idx_d) if idx_d else 1
            gid = int(gid_d) if gid_d else None
            return idx, gid, f"{idx}:{gid}" if gid is not None else str(idx)

        hex_clean = raw_str.replace(':', '').replace('-', '').replace(' ', '')
        try:
            if len(hex_clean) >= 4 and len(hex_clean) % 2 == 0 and all(c in '0123456789abcdefABCDEF' for c in hex_clean):
                dec = bytes.fromhex(hex_clean).decode('ascii', errors='ignore').strip('\x00').strip()
                if ':' in dec:
                    parts = dec.split(':')
                    idx_d = ''.join(c for c in parts[0] if c.isdigit())
                    gid_d = ''.join(c for c in parts[1] if c.isdigit())
                    idx = int(idx_d) if idx_d else 1
                    gid = int(gid_d) if gid_d else None
                    return idx, gid, f"{idx}:{gid}" if gid is not None else str(idx)
                elif dec.isdigit():
                    return 1, int(dec), f"1:{dec}"
        except Exception:
            pass

        try:
            if len(hex_clean) in (4, 6, 8) and all(c in '0123456789abcdefABCDEF' for c in hex_clean):
                raw_b = bytes.fromhex(hex_clean)
                if len(raw_b) == 3:  # 0x01, 0x00AD -> (1, 173)
                    idx = raw_b[0]
                    gid = (raw_b[1] << 8) | raw_b[2]
                    return idx, gid, f"{idx}:{gid}"
        except Exception:
            pass

        if raw_str.isdigit():
            v = int(raw_str)
            if v > 10:
                return 1, v, f"1:{v}"
            return v, None, str(v)

        return 1, None, "1"

    def get_pon_mac_table(self, pon_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """
        Retrieve learned PON MAC forwarding table entries using official SyROtech
        enterprise tables with fallback hierarchy:
        1. Primary: 1.3.6.1.4.1.37950.1.1.5.10.3.5.1 (ponMacTable)
        2. Secondary: 1.3.6.1.4.1.37950.1.1.5.10.3.2.1 (macAddrTable)
        3. Tertiary: 1.3.6.1.4.1.37950.1.1.5.10.3.12.1 (macAddr1Table)
        4. Fallback: Generic Q-BRIDGE / BRIDGE MIB (via super().get_pon_mac_table)

        Strict Validation Guarantee:
        - Drops multicast, broadcast, and invalid/null MAC addresses.
        - Drops the OLT chassis's own system MAC.
        - Drops MACs learned on Uplink GE/XGE ports (ports > total PON ports or 0).
        - Retains entries for verified PON ports even when onu_index is not directly reported.
        """
        if not self.is_snmp_responsive():
            return []

        mac_entries = []
        candidate_tables = [
            SYRO_OIDS.get('pon_mac_table', '1.3.6.1.4.1.37950.1.1.5.10.3.5.1'),
            '1.3.6.1.4.1.37950.1.1.5.12.1.26.1',  # GPON onuMacTable (onuMacAddress)
            SYRO_OIDS.get('syro_mac_addr_table', '1.3.6.1.4.1.37950.1.1.5.10.3.2.1'),
            SYRO_OIDS.get('syro_mac_addr1_table', '1.3.6.1.4.1.37950.1.1.5.10.3.12.1')
        ]

        raw_rows = []
        chosen_base = None
        for base_mac in candidate_tables:
            # Fast probe table existence (<0.8s) before executing 3000-row bulk walk
            if not self._safe_probe(base_mac, timeout=0.8):
                continue

            res = self.snmp.bulk_walk(self.ip_address, self.community, base_mac, port=self.port, timeout=2.5, retries=1, max_rows=3000)
            if res:
                raw_rows = res
                chosen_base = base_mac
                break

        if not raw_rows:
            # Device did not respond to enterprise candidate tables; fall back to generic bridge walk
            return super().get_pon_mac_table(pon_id=pon_id)

        # Retrieve chassis hardware ground truth to guard port boundaries
        olt_chassis_mac = getattr(self, 'chassis_mac', None) or getattr(self.device, 'mac_address', None)
        known_pon_ids = set(getattr(self, 'known_pon_ids', set()))
        if not known_pon_ids:
            try:
                if hasattr(self.device, 'pon_ports') and self.device.pon_ports:
                    known_pon_ids = {p.port_id for p in self.device.pon_ports if getattr(p, 'port_id', None)}
            except Exception:
                pass

        raw_max = getattr(self, 'total_pon_ports', None) or getattr(self.device, 'total_pon_ports', None)
        try:
            max_pons = int(raw_max) if raw_max is not None else (len(known_pon_ids) or 16)
        except Exception:
            max_pons = 16
        if max_pons < 4:
            max_pons = 16

        rows: Dict[str, Dict[int, Any]] = {}
        for oid_str, val in raw_rows:
            tail = oid_str.split(chosen_base + '.')[-1]
            parts = tail.split('.')
            if len(parts) >= 2:
                try:
                    col = int(parts[0])
                    row_key = '.'.join(parts[1:])
                    if row_key not in rows:
                        rows[row_key] = {}
                    rows[row_key][col] = val
                except (ValueError, IndexError):
                    pass

        seen_clean_macs = set()
        is_onu_mac_table = bool(chosen_base and '12.1.26' in chosen_base)

        for r_key in sorted(rows.keys()):
            r = rows[r_key]

            if is_onu_mac_table:
                # GPON onuMacTable: col 5 is onuMacAddress, col 4 is onuMacVlan
                # OID index: onuMacPon.onuMacOnuId.onuMacNum -> r_key = "pon.onu_id.mac_num"
                val_cand = r.get(5)
                mac_str = self.extract_mac_address(val_cand) if val_cand is not None else None
                if not mac_str and r.get(3) is not None:
                    mac_str = self.extract_mac_address(r.get(3))
                if not mac_str or not self.is_valid_subscriber_mac(mac_str, olt_chassis_mac):
                    continue
                if mac_str in seen_clean_macs:
                    continue

                r_parts = r_key.split('.')
                try:
                    p_val = int(r.get(1) if r.get(1) is not None else r_parts[0])
                except Exception:
                    p_val = 1
                try:
                    o_idx = int(r.get(2) if r.get(2) is not None else (r_parts[1] if len(r_parts) > 1 else None))
                except Exception:
                    o_idx = None
                pon_onu_disp = f"GPON0/{p_val}:{o_idx}" if o_idx is not None else f"Port {p_val}"

                try:
                    vlan = int(r.get(4, 1))
                except Exception:
                    vlan = 1

                mac_type = 'Dynamic'
                gem_idx = 1
                gem_id = None
                gem_disp = '1'
                onu_info_raw = ''
            else:
                # Identify candidate MAC from column 3, 2, 1, or row_key index suffix
                mac_str = None
                for col_idx in (3, 2, 1):
                    val_cand = r.get(col_idx)
                    if val_cand is not None:
                        extracted = self.extract_mac_address(val_cand)
                        if extracted and self.is_valid_subscriber_mac(extracted, olt_chassis_mac):
                            mac_str = extracted
                            break

                if not mac_str:
                    # Fallback: check if row_key itself contains dotted-decimal MAC address octets
                    key_extracted = self.extract_mac_address(r_key)
                    if key_extracted and self.is_valid_subscriber_mac(key_extracted, olt_chassis_mac):
                        mac_str = key_extracted

                if not mac_str:
                    continue

                # Prevent duplicate MAC entries in the same walk
                if mac_str in seen_clean_macs:
                    continue

                # Parse port / pon:onu from column 5 (or column 4 / 6 if 5 missing)
                pon_onu_raw = r.get(5, '') or r.get(4, '')
                p_val, o_idx, pon_onu_disp = self._parse_pon_onu_value(pon_onu_raw, max_pons=max_pons, known_pon_ids=known_pon_ids)

                try:
                    vlan = int(r.get(2, 1))
                except Exception:
                    vlan = 1

                mac_type = 'Static' if str(r.get(4, '')).strip() in ('0', 'static', 'STATIC') else 'Dynamic'

                # Parse "gemIndexPortId" from column 6
                gem_raw = r.get(6, '')
                gem_idx, gem_id, gem_disp = self._parse_gemport_value(gem_raw)

                # Parse optional ONU info from column 7
                onu_info_raw = str(r.get(7, '') or '').strip().strip('\x00')

            seen_clean_macs.add(mac_str)

            mac_entries.append({
                'mac_address': mac_str,
                'vlan_id': vlan,
                'mac_type': mac_type,
                'pon_id': p_val,
                'onu_index': o_idx,
                'pon_onu': pon_onu_disp or (f"{p_val}:{o_idx}" if o_idx is not None else f"Port {p_val}"),
                'gemport_index': gem_idx,
                'gemport_id': gem_id,
                'gemport_display': gem_disp,
                'onu_info': onu_info_raw,
                'interface_index': p_val
            })

        if mac_entries:
            return mac_entries

        # If enterprise tables yielded 0 valid entries, fallback to generic bridge tables
        return super().get_pon_mac_table(pon_id=pon_id)

    def get_full_oid_dump(self) -> Dict[str, Any]:
        """
        Comprehensive Multi-MIB Dump walking the authoritative SyROtech enterprise subtree (1.3.6.1.4.1.37950)
        spanning all 3 official vendor MIB files:
        1. GPON_New-Pon.my (GPON ONU, Auth, Optical, Detail, and RTT subtrees under 1.3.6.1.4.1.37950.1.1.6)
        2. GPON_New-Olt.my (System Info, CPU, Memory, PON Port Config, and Transceiver DDM under 1.3.6.1.4.1.37950.1.1.5.10)
        3. EPON_New.my (Chassis, PON Port, Auth Table 1 & 2, ONU List, SN Info, and Optical Diagnostic MIBs under 1.3.6.1.4.1.37950.1.1.5.10 and .11)
        """
        if not self.is_snmp_responsive():
            return {
                'snmp_available': False,
                'message': 'SyROtech SNMP agent is unresponsive or offline',
                'mibs_inspected': ['GPON_New-Pon.my', 'GPON_New-Olt.my', 'EPON_New.my'],
                'scalars': {},
                'tables': {}
            }

        is_epon = self._is_epon_chassis()

        # 1. Scalar OID queries from GPON_New-Olt.my & EPON_New.my (systemInfo & EPONSysCfg)
        scalar_targets = {
            'sys_name': (SYRO_OIDS['sys_name'], 'Chassis Host Name (systemInfo.1)'),
            'firmware_version': (SYRO_OIDS['firmware_version'], 'Chassis Software/Firmware Version (systemInfo.4)'),
            'hardware_version': (SYRO_OIDS['hardware_version'], 'Chassis Hardware Version (systemInfo.5)'),
            'mac_address': (SYRO_OIDS['mac_address'], 'Chassis Base MAC Address (systemInfo.7)'),
            'running_time': (SYRO_OIDS['running_time'], 'Chassis Uptime String (systemInfo.8)'),
            'temperature': (SYRO_OIDS['temperature'], 'Chassis Thermal Sensor Celsius (systemInfo.9)'),
            'serial_number': (SYRO_OIDS['serial_number'], 'Chassis Serial Number (systemInfo.11)'),
            'device_model': (SYRO_OIDS['model'], 'Chassis Hardware Model (systemInfo.15)'),
            'power1_status': (SYRO_OIDS['power1_status'], 'Power Supply 1 Status (systemInfo.16)'),
            'power2_status': (SYRO_OIDS['power2_status'], 'Power Supply 2 Status (systemInfo.17)'),
            'cpu_load': (SYRO_OIDS['cpu_load'], 'Chassis CPU Utilization % (EPONSysCfg.3)'),
            'memory_load': (SYRO_OIDS['memory_load'], 'Chassis Memory Utilization % (EPONSysCfg.4)')
        }

        scalar_results = {}
        scalar_timeout = max(float(getattr(self.snmp, 'default_timeout', 3.0) or 3.0), 4.0)
        for key, (oid, descr) in scalar_targets.items():
            ok, _, val, _ = self.snmp.get(self.ip_address, self.community, oid, port=self.port, timeout=scalar_timeout)
            scalar_results[key] = {
                'oid': oid,
                'description': descr,
                'value': str(val).strip() if (ok and val is not None) else None
            }

        # 2. Key official tables from GPON_New-Pon.my, GPON_New-Olt.my, and EPON_New.my
        table_targets = [
            ('ponTransceiverTable', SYRO_OIDS['epon_sfp_tx_power'], 'SFP Transceiver Optical DDM Table (1.3.6.1.4.1.37950.1.1.5.10.13.1.1)'),
            ('upLinkOpticalTransceiverTable', SYRO_OIDS['uplink_sfp_tx'], 'Uplink SFP+ Transceiver DDM Table (1.3.6.1.4.1.37950.1.1.5.10.13.7.1)'),
            ('ponPortConfigTable', SYRO_OIDS['epon_port_descr'], 'PON Port Configuration & Status Table (1.3.6.1.4.1.37950.1.1.5.10.1.2.1.1)'),
            ('ponPortLinkTable', SYRO_OIDS['epon_port_link'], 'PON Port Link & Speed Table (1.3.6.1.4.1.37950.1.1.5.10.1.2.3.1)'),
            ('ponPortPerformanceDataTable', SYRO_OIDS['epon_port_up_octets'], 'PON Port Traffic & Error Performance (1.3.6.1.4.1.37950.1.1.5.10.1.2.2.1)'),
            ('uplinkPortPerformanceDataTable', SYRO_OIDS['uplink_perf_down_bytes'], 'Uplink Port Traffic & Error Performance (1.3.6.1.4.1.37950.1.1.5.10.1.1.2.1)'),
            ('lldpNeighborsTable', SYRO_OIDS['lldp_sys_name'], 'Upstream Core Router LLDP Neighbors Table (1.3.6.1.4.1.37950.1.1.5.10.26.5.1)'),
            ('ponMacTable', SYRO_OIDS['pon_mac_table'], 'PON Subscriber MAC Forwarding Table (1.3.6.1.4.1.37950.1.1.5.10.3.5.1)'),
        ]

        if is_epon:
            table_targets.extend([
                ('onuAuthInfo2Table', SYRO_OIDS['epon_onu_status'], 'EPON ONU Auth & Registration Status Table 2 (1.3.6.1.4.1.37950.1.1.5.11.1.25.1)'),
                ('onuListTable', SYRO_OIDS['epon_onulist_mac'], 'EPON Discovered ONU LLID & MAC List Table (1.3.6.1.4.1.37950.1.1.5.11.1.9.1)'),
                ('onuSnInfoTable', SYRO_OIDS['epon_sn_id'], 'EPON ONU Hardware Vendor & Model Info (1.3.6.1.4.1.37950.1.1.5.11.2.1.2.1)'),
                ('onuOpmDiagTable', SYRO_OIDS['epon_opt_rx'], 'EPON ONU Optical DDM Diagnostic Power (1.3.6.1.4.1.37950.1.1.5.11.2.1.13.1)'),
                ('onuRttTable', SYRO_OIDS['epon_distance'], 'EPON Fiber Distance & RTT Measurement (1.3.6.1.4.1.37950.1.1.5.11.1.17.1)'),
                ('onuAutoFindTable', SYRO_OIDS['epon_autofind_table'], 'EPON Auto-Find / Unregistered ONUs (1.3.6.1.4.1.37950.1.1.5.11.1.13.1)'),
                ('onuPortStatTable', SYRO_OIDS['epon_onu_stat_table'], 'EPON Subscriber Frame Stats & Flap Table (1.3.6.1.4.1.37950.1.1.5.11.5.1.12.1)'),
            ])
        else:
            table_targets.extend([
                ('gOnuStaInfoTable', SYRO_OIDS['gpon_onu_state'], 'GPON ONU Status & Operational Phase Table (1.3.6.1.4.1.37950.1.1.6.1.1.1.1)'),
                ('gOnuAuthInfoTable', SYRO_OIDS['gpon_onu_sn'], 'GPON Serial Number & Auth Table (1.3.6.1.4.1.37950.1.1.6.1.1.2.1)'),
                ('gOnuOpticalInfoTable', SYRO_OIDS['gpon_opt_rx'], 'GPON Optical Power Diagnostic DDM Table (1.3.6.1.4.1.37950.1.1.6.1.1.3.1)'),
                ('gOnuDetailInfoTable', SYRO_OIDS['gpon_detail_sn'], 'GPON ONU Hardware Vendor & Firmware Version (1.3.6.1.4.1.37950.1.1.6.1.1.4.1)'),
                ('gOnuRttTable', SYRO_OIDS['gpon_distance'], 'GPON Fiber Distance & RTT Table (1.3.6.1.4.1.37950.1.1.6.1.1.12.1)'),
                ('gOnuAutoFindBaseTable', SYRO_OIDS['gpon_autofind_base'], 'GPON Auto-Find / Unregistered ONUs (1.3.6.1.4.1.37950.1.1.6.1.2.1.1)'),
                ('gOnuSrvBerTable', SYRO_OIDS['gpon_ber_down'], 'GPON Bit Error Rate (BER) Diagnostics (1.3.6.1.4.1.37950.1.1.6.1.1.8.23.1)'),
                ('gOnuSrvFecTable', SYRO_OIDS['gpon_fec_state'], 'GPON Forward Error Correction (FEC) State (1.3.6.1.4.1.37950.1.1.6.1.1.8.22.1)'),
                ('gOnuSrvInfoPortTable', SYRO_OIDS['gpon_port_state'], 'GPON Subscriber Physical LAN Ports (1.3.6.1.4.1.37950.1.1.6.1.1.8.15.1)'),
            ])

        table_results = {}
        for t_name, base_oid, descr in table_targets:
            walk_data = self.snmp.bulk_walk(self.ip_address, self.community, base_oid, port=self.port, timeout=2.0, max_rows=100)
            table_results[t_name] = {
                'base_oid': base_oid,
                'description': descr,
                'row_count': len(walk_data),
                'sample_entries': [{'oid': oid, 'value': str(val)} for oid, val in walk_data[:10]]
            }

        return {
            'snmp_available': True,
            'chassis_ip': self.ip_address,
            'device_mode': 'EPON' if is_epon else 'GPON',
            'mibs_inspected': [
                'GPON_New-Pon.my (Subtree 1.3.6.1.4.1.37950.1.1.6)',
                'GPON_New-Olt.my (Subtree 1.3.6.1.4.1.37950.1.1.5.10)',
                'EPON_New.my (Subtree 1.3.6.1.4.1.37950.1.1.5.11)'
            ],
            'scalars': scalar_results,
            'tables': table_results,
            'summary': {
                'total_scalars_probed': len(scalar_results),
                'total_tables_probed': len(table_results),
                'active_scalars': sum(1 for s in scalar_results.values() if s.get('value') is not None),
                'active_tables': sum(1 for t in table_results.values() if t.get('row_count', 0) > 0)
            }
        }

    def get_uplink_sfp_transceivers(self) -> List[Dict[str, Any]]:
        """
        Retrieve live Uplink SFP+ optical transceiver DDM diagnostics (GPON_New-Olt.my: upLinkOpticalTransceiverTable).
        Reports Rx/Tx power (dBm), temperature, voltage, bias current, vendor, wavelength, and serial number.
        """
        uplink_sfps = []
        if not self.is_snmp_responsive():
            return uplink_sfps

        base_rx = SYRO_OIDS['uplink_sfp_rx']
        base_tx = SYRO_OIDS['uplink_sfp_tx']
        rx_rows = self.snmp.bulk_walk(self.ip_address, self.community, base_rx, port=self.port, max_rows=32)
        if not rx_rows:
            tx_rows = self.snmp.bulk_walk(self.ip_address, self.community, base_tx, port=self.port, max_rows=32)
        else:
            tx_rows = self.snmp.bulk_walk(self.ip_address, self.community, base_tx, port=self.port, max_rows=32)

        driver_rows = rx_rows or tx_rows
        if not driver_rows:
            return uplink_sfps

        temp_rows = {k.lstrip('.'): v for k, v in self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['uplink_sfp_temp'], port=self.port, max_rows=32)}
        volt_rows = {k.lstrip('.'): v for k, v in self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['uplink_sfp_volt'], port=self.port, max_rows=32)}
        bias_rows = {k.lstrip('.'): v for k, v in self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['uplink_sfp_bias'], port=self.port, max_rows=32)}
        tx_dict = {k.lstrip('.'): v for k, v in tx_rows}
        rx_dict = {k.lstrip('.'): v for k, v in rx_rows}
        vendor_rows = {k.lstrip('.'): v for k, v in self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['uplink_sfp_vendor'], port=self.port, max_rows=32)}
        wavelen_rows = {k.lstrip('.'): v for k, v in self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['uplink_sfp_wavelen'], port=self.port, max_rows=32)}
        serial_rows = {k.lstrip('.'): v for k, v in self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['uplink_sfp_serial'], port=self.port, max_rows=32)}

        base_clean = (base_rx if rx_rows else base_tx).lstrip('.')
        base_tx_clean = base_tx.lstrip('.')
        base_rx_clean = base_rx.lstrip('.')
        base_temp_clean = SYRO_OIDS['uplink_sfp_temp'].lstrip('.')
        base_volt_clean = SYRO_OIDS['uplink_sfp_volt'].lstrip('.')
        base_bias_clean = SYRO_OIDS['uplink_sfp_bias'].lstrip('.')
        base_vendor_clean = SYRO_OIDS['uplink_sfp_vendor'].lstrip('.')
        base_wavelen_clean = SYRO_OIDS['uplink_sfp_wavelen'].lstrip('.')
        base_serial_clean = SYRO_OIDS['uplink_sfp_serial'].lstrip('.')

        for oid_str, _ in driver_rows:
            o_clean = oid_str.lstrip('.')
            tail = o_clean.split(base_clean + '.')[-1]
            p_id = int(tail) if tail.isdigit() else (len(uplink_sfps) + 1)

            raw_tx = tx_dict.get(f"{base_tx_clean}.{tail}")
            raw_rx = rx_dict.get(f"{base_rx_clean}.{tail}")
            raw_temp = temp_rows.get(f"{base_temp_clean}.{tail}")
            raw_volt = volt_rows.get(f"{base_volt_clean}.{tail}")
            raw_bias = bias_rows.get(f"{base_bias_clean}.{tail}")
            raw_vendor = vendor_rows.get(f"{base_vendor_clean}.{tail}")
            raw_wavelen = wavelen_rows.get(f"{base_wavelen_clean}.{tail}")
            raw_serial = serial_rows.get(f"{base_serial_clean}.{tail}")

            volt_v = None
            if raw_volt:
                try:
                    m_v = re.search(r'[-+]?\d+(?:\.\d+)?', str(raw_volt))
                    if m_v:
                        v_num = float(m_v.group(0))
                        if v_num > 100000: v_num /= 1000000.0
                        elif v_num > 100: v_num /= 1000.0
                        if 0.5 <= v_num <= 6.0: volt_v = round(v_num, 2)
                except Exception:
                    pass

            bias_ma = None
            if raw_bias:
                try:
                    m_b = re.search(r'[-+]?\d+(?:\.\d+)?', str(raw_bias))
                    if m_b:
                        b_num = float(m_b.group(0))
                        if b_num > 10000: b_num /= 1000.0
                        elif b_num > 100: b_num /= 100.0
                        if 0.1 <= b_num <= 150.0: bias_ma = round(b_num, 2)
                except Exception:
                    pass

            vendor_str = sanitize_telecom_text(raw_vendor) if raw_vendor else 'SyROtech SFP+'
            wavelen_str = '1310 nm'
            if raw_wavelen:
                try:
                    w_num = int(re.search(r'\d+', str(raw_wavelen)).group(0))
                    if 800 <= w_num <= 1650:
                        wavelen_str = f"{w_num} nm"
                except Exception:
                    pass

            serial_str = sanitize_telecom_text(raw_serial) if raw_serial else ''

            uplink_sfps.append({
                'port_index': p_id,
                'name': f"Uplink {p_id}",
                'tx_power_dbm': _parse_optical_dbm(raw_tx),
                'rx_power_dbm': _parse_optical_dbm(raw_rx, is_rx=True),
                'temperature_c': _parse_temp(raw_temp),
                'voltage_v': volt_v,
                'bias_current_ma': bias_ma,
                'vendor': vendor_str,
                'wavelength': wavelen_str,
                'serial_number': serial_str
            })

        return uplink_sfps

    def get_uplink_performance(self) -> List[Dict[str, Any]]:
        """
        Retrieve live Uplink port traffic, bytes, and CRC error stats (GPON_New-Olt.my: uplinkPortPerformanceDataTable).
        """
        perf = []
        if not self.is_snmp_responsive():
            return perf

        base_crc = SYRO_OIDS['uplink_perf_crc_errors']
        base_dn = SYRO_OIDS['uplink_perf_down_bytes']
        base_up = SYRO_OIDS['uplink_perf_up_bytes']
        base_drop = SYRO_OIDS['uplink_perf_dropped_pkts']
        base_col = SYRO_OIDS['uplink_perf_collisions']

        crc_rows = self.snmp.bulk_walk(self.ip_address, self.community, base_crc, port=self.port, max_rows=32)
        dn_bytes_raw = self.snmp.bulk_walk(self.ip_address, self.community, base_dn, port=self.port, max_rows=32)
        up_bytes_raw = self.snmp.bulk_walk(self.ip_address, self.community, base_up, port=self.port, max_rows=32)
        drop_raw = self.snmp.bulk_walk(self.ip_address, self.community, base_drop, port=self.port, max_rows=32)
        col_raw = self.snmp.bulk_walk(self.ip_address, self.community, base_col, port=self.port, max_rows=32)

        if not any([crc_rows, dn_bytes_raw, up_bytes_raw, drop_raw, col_raw]):
            return perf

        def _extract_port_map(rows, base_oid):
            base_clean = base_oid.lstrip('.')
            res = {}
            for o_str, val in (rows or []):
                o_clean = o_str.lstrip('.')
                if base_clean in o_clean:
                    tail = o_clean.split(base_clean + '.')[-1]
                else:
                    tail = o_clean.split('.')[-1]
                if tail.isdigit():
                    res[int(tail)] = val
            return res

        crc_dict = _extract_port_map(crc_rows, base_crc)
        dn_bytes_rows = _extract_port_map(dn_bytes_raw, base_dn)
        up_bytes_rows = _extract_port_map(up_bytes_raw, base_up)
        drop_rows = _extract_port_map(drop_raw, base_drop)
        col_rows = _extract_port_map(col_raw, base_col)

        all_port_indices = sorted(set(crc_dict.keys()) | set(dn_bytes_rows.keys()) | set(up_bytes_rows.keys()) | set(drop_rows.keys()) | set(col_rows.keys()))

        def _to_int(val: Any) -> int:
            try:
                return int(val) if val is not None else 0
            except (ValueError, TypeError):
                return 0

        for p_id in all_port_indices:
            raw_crc = crc_dict.get(p_id, 0)
            raw_dn = dn_bytes_rows.get(p_id, 0)
            raw_up = up_bytes_rows.get(p_id, 0)
            raw_drop = drop_rows.get(p_id, 0)
            raw_col = col_rows.get(p_id, 0)

            perf.append({
                'port_index': p_id,
                'name': f"Uplink {p_id}",
                'crc_errors': _to_int(raw_crc),
                'down_bytes': _to_int(raw_dn),
                'up_bytes': _to_int(raw_up),
                'dropped_packets': _to_int(raw_drop),
                'collisions': _to_int(raw_col)
            })

        return perf

    def get_autofind_onus(self) -> List[Dict[str, Any]]:
        """
        Retrieve newly discovered unprovisioned ONUs waiting for authorization.
        Checks both EPON (onuAutoFindTable) and GPON (gOnuAutoFindBaseTable / gOnuAutoFindDetailTable).
        """
        autofind = []
        if not self.is_snmp_responsive():
            return autofind

        is_epon = self._is_epon_chassis()

        # EPON Auto-Find Discovery
        if is_epon:
            epon_tbl = SYRO_OIDS['epon_autofind_table']
            rows = self.snmp.bulk_walk(self.ip_address, self.community, epon_tbl, port=self.port, max_rows=64)
            if not rows:
                epon_tbl = SYRO_OIDS['epon_autofind_table_alt']
                rows = self.snmp.bulk_walk(self.ip_address, self.community, epon_tbl, port=self.port, max_rows=64)

            mac_map = {}
            pon_map = {}
            loid_map = {}
            for o_str, val in (rows or []):
                tail = o_str.split(epon_tbl + '.')[-1]
                parts = tail.split('.')
                if len(parts) >= 2:
                    try:
                        col = int(parts[0])
                        idx = '.'.join(parts[1:])
                        if col == 3: mac_map[idx] = val
                        elif col == 2: pon_map[idx] = val
                        elif col == 5: loid_map[idx] = val
                    except ValueError:
                        pass

            for idx, raw_mac in mac_map.items():
                c_mac, fmt_mac = clean_epon_mac(raw_mac)
                if not c_mac:
                    continue
                p_id = int(pon_map.get(idx, 1)) if str(pon_map.get(idx, 1)).isdigit() else 1
                loid_str = sanitize_telecom_text(loid_map.get(idx, ''))
                autofind.append({
                    'pon_port_num': p_id,
                    'pon_name': f"EPON0/{p_id}",
                    'serial_number': c_mac,
                    'mac_address': fmt_mac,
                    'loid': loid_str,
                    'model': 'EPON ONU',
                    'status': 'PENDING_PROVISION'
                })

        # GPON Auto-Find Discovery
        if not is_epon or not autofind:
            gpon_base = SYRO_OIDS['gpon_autofind_base']
            gpon_detail = SYRO_OIDS['gpon_autofind_detail']
            b_rows = self.snmp.bulk_walk(self.ip_address, self.community, gpon_base, port=self.port, max_rows=64)
            d_rows = self.snmp.bulk_walk(self.ip_address, self.community, gpon_detail, port=self.port, max_rows=64)

            sn_map = {}
            model_map = {}
            loid_map = {}
            for o_str, val in (b_rows or []):
                tail = o_str.split(gpon_base + '.')[-1]
                parts = tail.split('.')
                if len(parts) >= 3:
                    try:
                        col = int(parts[0])
                        p_val = int(parts[1])
                        o_val = int(parts[2])
                        if col == 3 and val:
                            c_sn = clean_gpon_serial(val)
                            if c_sn:
                                sn_map[(p_val, o_val)] = c_sn
                    except ValueError:
                        pass
                else:
                    p, o = self._parse_oid_index(o_str, gpon_base)
                    if p and o and val:
                        c_sn = clean_gpon_serial(val)
                        if c_sn:
                            sn_map[(p, o)] = c_sn

            for o_str, val in (d_rows or []):
                tail = o_str.split(gpon_detail + '.')[-1]
                parts = tail.split('.')
                if len(parts) >= 3:
                    try:
                        col = int(parts[0])
                        p_val = int(parts[1])
                        o_val = int(parts[2])
                        if col == 3 and (p_val, o_val) not in sn_map:
                            c_sn = clean_gpon_serial(val)
                            if c_sn: sn_map[(p_val, o_val)] = c_sn
                        elif col == 7:
                            # GPON_New-Pon.my: gOnuAutoFindDetailModel (column 7)
                            model_map[(p_val, o_val)] = sanitize_telecom_text(val)
                        elif col == 8:
                            # GPON_New-Pon.my: gOnuAutoFindDetailVersion (column 8) - fallback if col 7 absent
                            if (p_val, o_val) not in model_map:
                                model_map[(p_val, o_val)] = sanitize_telecom_text(val)
                        elif col == 5:
                            loid_map[(p_val, o_val)] = sanitize_telecom_text(val)
                    except ValueError:
                        pass

            for (p_val, o_val), sn in sn_map.items():
                m_str = model_map.get((p_val, o_val), 'GPON ONU')
                l_str = loid_map.get((p_val, o_val), '')
                autofind.append({
                    'pon_port_num': p_val,
                    'pon_name': f"GPON0/{p_val}",
                    'serial_number': sn,
                    'mac_address': '',
                    'loid': l_str,
                    'model': m_str,
                    'status': 'PENDING_PROVISION'
                })

        return autofind

    def get_lldp_neighbors(self) -> List[Dict[str, Any]]:
        """
        Retrieve upstream router / switch neighbors discovered via LLDP (GPON_New-Olt.my: lldpNeighborsTable).
        """
        neighbors = []
        if not self.is_snmp_responsive():
            return neighbors

        base_name = SYRO_OIDS['lldp_sys_name']
        name_rows = self.snmp.bulk_walk(self.ip_address, self.community, base_name, port=self.port, max_rows=32)
        if not name_rows:
            return neighbors

        desc_rows = {k.lstrip('.'): v for k, v in self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['lldp_sys_desc'], port=self.port, max_rows=32)}
        port_rows = {k.lstrip('.'): v for k, v in self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['lldp_port_id'], port=self.port, max_rows=32)}
        chassis_rows = {k.lstrip('.'): v for k, v in self.snmp.bulk_walk(self.ip_address, self.community, SYRO_OIDS['lldp_chassis_id'], port=self.port, max_rows=32)}

        base_name_clean = base_name.lstrip('.')
        base_desc_clean = SYRO_OIDS['lldp_sys_desc'].lstrip('.')
        base_port_clean = SYRO_OIDS['lldp_port_id'].lstrip('.')
        base_chassis_clean = SYRO_OIDS['lldp_chassis_id'].lstrip('.')

        for oid_str, val in name_rows:
            o_clean = oid_str.lstrip('.')
            tail = o_clean.split(base_name_clean + '.')[-1]
            sys_name = sanitize_telecom_text(val)
            if not sys_name:
                continue

            raw_desc = desc_rows.get(f"{base_desc_clean}.{tail}")
            raw_port = port_rows.get(f"{base_port_clean}.{tail}")
            raw_chassis = chassis_rows.get(f"{base_chassis_clean}.{tail}")

            chassis_mac = self.extract_mac_address(raw_chassis) if raw_chassis else ''

            neighbors.append({
                'local_interface': tail,
                'system_name': sys_name,
                'system_description': sanitize_telecom_text(raw_desc) if raw_desc else '',
                'port_id': sanitize_telecom_text(raw_port) if raw_port else '',
                'chassis_id': chassis_mac or str(raw_chassis or '')
            })

        return neighbors

    def get_onu_diagnostics(self, pon_id: Optional[int] = None, onu_id: Optional[int] = None) -> Dict[str, Any]:
        """
        Retrieve in-depth subscriber ONU diagnostics:
        1. Bit Error Rate (BER Down & Up) & FEC status (GPON_New-Pon.my)
        2. Customer premise LAN port link state, speed, and loop detect (gOnuSrvInfoPortTable)
        3. Frame CRC errors, packet drops, and link flap count (onuPortStatTable)
        """
        diagnostics = {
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
        if not self.is_snmp_responsive():
            return diagnostics

        p = int(pon_id) if pon_id else 1
        o = int(onu_id) if onu_id else 1

        # 1. Query GPON BER & FEC
        try:
            ber_dn_oid = f"{SYRO_OIDS['gpon_ber_down']}.{p}.{o}"
            ber_up_oid = f"{SYRO_OIDS['gpon_ber_up']}.{p}.{o}"
            fec_oid = f"{SYRO_OIDS['gpon_fec_state']}.{p}.{o}"
            ok_bd, _, val_bd, _ = self.snmp.get(self.ip_address, self.community, ber_dn_oid, port=self.port, timeout=0.8)
            ok_bu, _, val_bu, _ = self.snmp.get(self.ip_address, self.community, ber_up_oid, port=self.port, timeout=0.8)
            ok_fec, _, val_fec, _ = self.snmp.get(self.ip_address, self.community, fec_oid, port=self.port, timeout=0.8)

            if ok_bd and val_bd: diagnostics['ber_down'] = str(val_bd).strip()
            if ok_bu and val_bu: diagnostics['ber_up'] = str(val_bu).strip()
            if ok_fec and val_fec:
                diagnostics['fec_status'] = 'Enabled' if str(val_fec).strip() in ('1', 'enabled') else 'Disabled'
        except Exception:
            pass

        # 2. Query LAN Port Link State, Speed & Loop Detect (Ports 1..4)
        lan_ports = []
        for port_idx in range(1, 5):
            try:
                state_oid = f"{SYRO_OIDS['gpon_port_state']}.{p}.{o}.{port_idx}"
                speed_oid = f"{SYRO_OIDS['gpon_port_speed']}.{p}.{o}.{port_idx}"
                loop_oid = f"{SYRO_OIDS['gpon_port_loop']}.{p}.{o}.{port_idx}"
                ok_s, _, val_s, _ = self.snmp.get(self.ip_address, self.community, state_oid, port=self.port, timeout=0.6)
                ok_sp, _, val_sp, _ = self.snmp.get(self.ip_address, self.community, speed_oid, port=self.port, timeout=0.6)
                ok_lp, _, val_lp, _ = self.snmp.get(self.ip_address, self.community, loop_oid, port=self.port, timeout=0.6)

                if ok_s:
                    val_s_clean = str(val_s).strip().lower()
                    # GPON_New-Pon.my: enable(0), disable(1). Standard ifOperStatus: up(1), down(2).
                    st_str = 'Up' if (val_s_clean in ('0', 'enable', 'up', '1') and val_s_clean not in ('2', 'disable', 'down')) else 'Down'

                    # GPON_New-Pon.my: auto(1), half-10(2), full-10(3), half-100(4), full-100(5), full-1000(6), half-1000(7), full-10g(8)...
                    sp_raw = str(val_sp).strip().lower() if (ok_sp and val_sp is not None) else ''
                    if sp_raw in ('6', '7', '1000', '3', 'full-1000', 'half-1000'):
                        speed_str = '1000 Mbps'
                    elif sp_raw in ('4', '5', '100', '2', 'full-100', 'half-100'):
                        speed_str = '100 Mbps'
                    elif sp_raw in ('10', 'full-10', 'half-10'):
                        speed_str = '10 Mbps'
                    elif sp_raw in ('1', 'auto'):
                        speed_str = 'Auto'
                    elif sp_raw in ('8', '10g', 'full-10g'):
                        speed_str = '10 Gbps'
                    elif sp_raw in ('9', '2.5g', 'full-2point5g'):
                        speed_str = '2.5 Gbps'
                    else:
                        speed_str = '--'

                    val_lp_clean = str(val_lp).strip().lower()
                    is_loop = val_lp_clean in ('1', 'loop', 'detected', 'true')
                    loop_str = 'Loop Detected' if is_loop else 'Normal'
                    lan_ports.append({
                        'port_id': port_idx,
                        'name': f"LAN{port_idx}",
                        'link_status': st_str,
                        'speed': speed_str,
                        'loop_detected': is_loop,
                        'loop_status': loop_str
                    })
            except Exception:
                pass

        diagnostics['lan_ports'] = lan_ports

        # 3. Query Frame CRC, Drops, and Flap Counter
        for base_stat in (SYRO_OIDS['epon_onu_stat_table'], SYRO_OIDS['epon_onu_stat_table_alt']):
            try:
                crc_dn_oid = f"{base_stat}.14.{p}.{o}.1"
                crc_up_oid = f"{base_stat}.15.{p}.{o}.1"
                drop_dn_oid = f"{base_stat}.4.{p}.{o}.1"
                drop_up_oid = f"{base_stat}.5.{p}.{o}.1"
                flap_oid = f"{base_stat}.40.{p}.{o}.1"

                ok_cd, _, val_cd, _ = self.snmp.get(self.ip_address, self.community, crc_dn_oid, port=self.port, timeout=0.6)
                if ok_cd and val_cd is not None:
                    _, _, val_cu, _ = self.snmp.get(self.ip_address, self.community, crc_up_oid, port=self.port, timeout=0.6)
                    _, _, val_dd, _ = self.snmp.get(self.ip_address, self.community, drop_dn_oid, port=self.port, timeout=0.6)
                    _, _, val_du, _ = self.snmp.get(self.ip_address, self.community, drop_up_oid, port=self.port, timeout=0.6)
                    _, _, val_fl, _ = self.snmp.get(self.ip_address, self.community, flap_oid, port=self.port, timeout=0.6)

                    def _safe_int(x):
                        try: return int(x) if x is not None else 0
                        except Exception: return 0

                    diagnostics['crc_errors_down'] = _safe_int(val_cd)
                    diagnostics['crc_errors_up'] = _safe_int(val_cu)
                    diagnostics['packet_drops_down'] = _safe_int(val_dd)
                    diagnostics['packet_drops_up'] = _safe_int(val_du)
                    diagnostics['link_flaps'] = _safe_int(val_fl)
                    break
            except Exception:
                pass

        # 4. Query Live Optical Telemetry (Rx, Tx, OLT Rx, Temp, Volt, Bias, Distance)
        rx_val = None
        tx_val = None
        olt_rx_val = None
        temp_val = None
        volt_val = None
        bias_val = None
        dist_val = None

        is_epon = self._is_epon_chassis()
        if is_epon:
            epon_bases = [
                SYRO_OIDS.get('epon_onu_optical_table', '1.3.6.1.4.1.37950.1.1.5.10.15.1'),
                '1.3.6.1.4.1.37950.1.1.5.10.14.1',
                '1.3.6.1.4.1.37950.1.1.5.10.23.1'
            ]
            for base_opt in epon_bases:
                try:
                    ok_r, _, vr, _ = self.snmp.get(self.ip_address, self.community, f"{base_opt}.7.{p}.{o}", port=self.port, timeout=0.6)
                    if ok_r and vr is not None:
                        rx_val = _parse_optical_dbm(vr, is_rx=True)
                        _, _, vt, _ = self.snmp.get(self.ip_address, self.community, f"{base_opt}.6.{p}.{o}", port=self.port, timeout=0.6)
                        tx_val = _parse_optical_dbm(vt, is_rx=False)
                        _, _, vo, _ = self.snmp.get(self.ip_address, self.community, f"{base_opt}.8.{p}.{o}", port=self.port, timeout=0.6)
                        olt_rx_val = _parse_optical_dbm(vo, is_rx=True)
                        _, _, vte, _ = self.snmp.get(self.ip_address, self.community, f"{base_opt}.3.{p}.{o}", port=self.port, timeout=0.6)
                        temp_val = _parse_temp(vte)
                        _, _, vv, _ = self.snmp.get(self.ip_address, self.community, f"{base_opt}.4.{p}.{o}", port=self.port, timeout=0.6)
                        volt_val = _parse_volt(vv)
                        _, _, vb, _ = self.snmp.get(self.ip_address, self.community, f"{base_opt}.5.{p}.{o}", port=self.port, timeout=0.6)
                        bias_val = _parse_bias(vb)
                        break
                except Exception:
                    pass
            for base_dist in ('1.3.6.1.4.1.37950.1.1.5.10.14.1', '1.3.6.1.4.1.37950.1.1.5.10.23.1'):
                try:
                    ok_d, _, vd, _ = self.snmp.get(self.ip_address, self.community, f"{base_dist}.3.{p}.{o}", port=self.port, timeout=0.6)
                    if ok_d and vd is not None:
                        dist_val = _parse_dist(vd)
                        if dist_val is not None:
                            break
                except Exception:
                    pass
        else:
            gpon_bases = [
                '1.3.6.1.4.1.37950.1.1.6.1.1.3.1',
                '1.3.6.1.4.1.37950.1.1.6.1.1.3',
                SYRO_OIDS.get('gpon_onu_optical_table', '1.3.6.1.4.1.37950.1.1.6.1.1.3.1')
            ]
            for base_opt in gpon_bases:
                try:
                    ok_r, _, vr, _ = self.snmp.get(self.ip_address, self.community, f"{base_opt}.7.{p}.{o}", port=self.port, timeout=0.6)
                    if ok_r and vr is not None:
                        rx_val = _parse_optical_dbm(vr, is_rx=True)
                        _, _, vt, _ = self.snmp.get(self.ip_address, self.community, f"{base_opt}.6.{p}.{o}", port=self.port, timeout=0.6)
                        tx_val = _parse_optical_dbm(vt, is_rx=False)
                        _, _, vo, _ = self.snmp.get(self.ip_address, self.community, f"{base_opt}.8.{p}.{o}", port=self.port, timeout=0.6)
                        olt_rx_val = _parse_optical_dbm(vo, is_rx=True)
                        _, _, vte, _ = self.snmp.get(self.ip_address, self.community, f"{base_opt}.3.{p}.{o}", port=self.port, timeout=0.6)
                        temp_val = _parse_temp(vte)
                        _, _, vv, _ = self.snmp.get(self.ip_address, self.community, f"{base_opt}.4.{p}.{o}", port=self.port, timeout=0.6)
                        volt_val = _parse_volt(vv)
                        _, _, vb, _ = self.snmp.get(self.ip_address, self.community, f"{base_opt}.5.{p}.{o}", port=self.port, timeout=0.6)
                        bias_val = _parse_bias(vb)
                        break
                except Exception:
                    pass

            try:
                ok_d, _, vd, _ = self.snmp.get(self.ip_address, self.community, f"1.3.6.1.4.1.37950.1.1.6.1.1.12.1.3.{p}.{o}", port=self.port, timeout=0.6)
                if ok_d and vd is not None:
                    dist_val = _parse_dist(vd)
            except Exception:
                pass

        if rx_val is not None: diagnostics['rx_power_dbm'] = rx_val
        if tx_val is not None: diagnostics['tx_power_dbm'] = tx_val
        if olt_rx_val is not None: diagnostics['olt_rx_power_dbm'] = olt_rx_val
        if temp_val is not None: diagnostics['temperature'] = temp_val
        if volt_val is not None: diagnostics['voltage'] = volt_val
        if bias_val is not None: diagnostics['bias_current'] = bias_val
        if dist_val is not None: diagnostics['distance_m'] = dist_val

        return diagnostics

    def _get_write_community(self, override_comm: Optional[str] = None) -> str:
        """Resolve write community string, falling back to device write community, standard community, or 'private'."""
        if override_comm and str(override_comm).strip():
            return str(override_comm).strip()
        dev_write = getattr(self.device, 'snmp_write_community', None)
        if dev_write and str(dev_write).strip():
            return str(dev_write).strip()
        dev_comm = getattr(self.device, 'snmp_community', None) or self.community
        return dev_comm or 'private'

    def reboot_onu(self, pon_id: int, onu_id: int, write_community: Optional[str] = None) -> Dict[str, Any]:
        """Remotely reboot subscriber ONT (GPON gOnuOpAction=1, EPON onuResetAction=1)."""
        comm = self._get_write_community(write_community)
        is_epon = self._is_epon_chassis()
        p, o = int(pon_id), int(onu_id)

        if is_epon:
            varbinds = [
                (self._epon_oid('epon_onu_reset_pon'), p),
                (self._epon_oid('epon_onu_reset_onu'), o),
                (self._epon_oid('epon_onu_reset_action'), 1)
            ]
        else:
            varbinds = [
                (SYRO_OIDS['gpon_onu_op_pon'], p),
                (SYRO_OIDS['gpon_onu_op_onu'], o),
                (SYRO_OIDS['gpon_onu_op_action'], 1)
            ]

        ok, res, err = self.snmp.set(self.ip_address, comm, varbinds, port=self.port, timeout=3.0, retries=2)
        if not ok and comm != 'private' and not write_community:
            logger.info(f"[SyrotechAdapter] Retrying ONU {p}:{o} reboot with fallback write community 'private'")
            ok, res, err = self.snmp.set(self.ip_address, 'private', varbinds, port=self.port, timeout=3.0, retries=2)

        if ok:
            return {'success': True, 'message': f"ONU {p}:{o} reboot command dispatched successfully via SNMP", 'details': res}
        return {'success': False, 'message': f"Failed to reboot ONU {p}:{o}: {err or 'SNMP timeout'}", 'error': err}

    def factory_reset_onu(self, pon_id: int, onu_id: int, write_community: Optional[str] = None) -> Dict[str, Any]:
        """Remotely factory reset subscriber ONT (GPON priMiscCtrlOpRestoreCfg=1, EPON priFactoryReset=1)."""
        comm = self._get_write_community(write_community)
        is_epon = self._is_epon_chassis()
        p, o = int(pon_id), int(onu_id)

        if is_epon:
            varbinds = [
                (self._epon_oid('epon_onu_factory_pon'), p),
                (self._epon_oid('epon_onu_factory_onu'), o),
                (self._epon_oid('epon_onu_factory_commit'), 1)
            ]
        else:
            varbinds = [
                (SYRO_OIDS['gpon_onu_op_pon'], p),
                (SYRO_OIDS['gpon_onu_op_onu'], o),
                (SYRO_OIDS['gpon_onu_restore_cfg'], 1)
            ]

        ok, res, err = self.snmp.set(self.ip_address, comm, varbinds, port=self.port, timeout=3.0, retries=2)
        if not ok and comm != 'private' and not write_community:
            logger.info(f"[SyrotechAdapter] Retrying ONU {p}:{o} factory reset with fallback write community 'private'")
            ok, res, err = self.snmp.set(self.ip_address, 'private', varbinds, port=self.port, timeout=3.0, retries=2)

        if ok:
            return {'success': True, 'message': f"ONU {p}:{o} factory reset command dispatched successfully via SNMP", 'details': res}
        return {'success': False, 'message': f"Failed to factory reset ONU {p}:{o}: {err or 'SNMP timeout'}", 'error': err}

    def set_onu_admin_state(self, pon_id: int, onu_id: int, state: str, write_community: Optional[str] = None) -> Dict[str, Any]:
        """Suspend (deactivate) or Resume (activate) subscriber ONT data plane."""
        comm = self._get_write_community(write_community)
        p, o = int(pon_id), int(onu_id)
        st = str(state).strip().lower()
        action_val = 3 if st in ('activate', 'resume', 'enable', 'up') else 4
        action_label = 'activated' if action_val == 3 else 'deactivated'

        varbinds = [
            (SYRO_OIDS['gpon_onu_op_pon'], p),
            (SYRO_OIDS['gpon_onu_op_onu'], o),
            (SYRO_OIDS['gpon_onu_op_action'], action_val)
        ]

        ok, res, err = self.snmp.set(self.ip_address, comm, varbinds, port=self.port, timeout=3.0, retries=2)
        if not ok and comm != 'private' and not write_community:
            logger.info(f"[SyrotechAdapter] Retrying ONU {p}:{o} admin state with fallback write community 'private'")
            ok, res, err = self.snmp.set(self.ip_address, 'private', varbinds, port=self.port, timeout=3.0, retries=2)

        if ok:
            return {'success': True, 'message': f"ONU {p}:{o} successfully {action_label} via SNMP", 'action': action_label, 'details': res}
        return {'success': False, 'message': f"Failed to modify admin state for ONU {p}:{o}: {err or 'SNMP timeout'}", 'error': err}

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
        """Manually authorize / onboard an unassigned or auto-found ONU on a PON port (gOnuManualAdd)."""
        comm = self._get_write_community(write_community)
        p, o = int(pon_id), int(onu_id)
        sn_clean = str(serial_number or '').strip().replace(':', '').replace('-', '')
        prof_clean = str(profile or 'default').strip()

        auth_mode = 1
        if loid and password: auth_mode = 4
        elif loid: auth_mode = 3
        elif password: auth_mode = 2

        varbinds = [
            (SYRO_OIDS['gpon_onu_add_pon'], p),
            (SYRO_OIDS['gpon_onu_add_onu'], o),
            (SYRO_OIDS['gpon_onu_add_auth_mode'], auth_mode),
            (SYRO_OIDS['gpon_onu_add_profile'], prof_clean),
            (SYRO_OIDS['gpon_onu_add_sn'], sn_clean),
            (SYRO_OIDS['gpon_onu_add_loid'], str(loid or '')),
            (SYRO_OIDS['gpon_onu_add_pw'], str(password or '')),
            (SYRO_OIDS['gpon_onu_add_action'], 1)
        ]

        ok, res, err = self.snmp.set(self.ip_address, comm, varbinds, port=self.port, timeout=4.0, retries=2)
        if ok:
            return {'success': True, 'message': f"ONU {sn_clean} provisioned on port {p}:{o} successfully", 'details': res}
        return {'success': False, 'message': f"Failed to authorize ONU on port {p}:{o}: {err or 'SNMP timeout'}", 'error': err}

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
        loop_detect: bool = True,
        write_community: Optional[str] = None
    ) -> Dict[str, Any]:
        """Configure customer premise UNI Ethernet LAN port states, speed, loop detect (gOnuCfgPort)."""
        comm = self._get_write_community(write_community)
        is_epon = self._is_epon_chassis()
        p, o, port_num = int(pon_id), int(onu_id), int(port_id)

        if is_epon:
            varbinds = []
            if auto_neg:
                varbinds.append((SYRO_OIDS['epon_port_autoneg_restart'], 1))
            varbinds.append((SYRO_OIDS['epon_port_isolate_enable'], 1 if isolate else 0))
            mode_val = 1
            spd_str = str(speed).lower()
            dup_str = str(duplex).lower()
            if '1000' in spd_str: mode_val = 6
            elif '100' in spd_str: mode_val = 5 if 'full' in dup_str else 4
            elif '10' in spd_str: mode_val = 3 if 'full' in dup_str else 2
            varbinds.append((SYRO_OIDS['epon_port_mode_control'], mode_val))
        else:
            # GPON gOnuCfgPort: 1.3.6.1.4.1.37950.1.1.6.1.1.7.8
            speed_val = 1  # auto
            spd_str = str(speed).lower()
            if '1000' in spd_str: speed_val = 6
            elif '100' in spd_str: speed_val = 5
            elif '10' in spd_str: speed_val = 3

            varbinds = [
                (SYRO_OIDS['gpon_lan_port_pon'], p),
                (SYRO_OIDS['gpon_lan_port_onu'], o),
                (SYRO_OIDS['gpon_lan_port_id'], port_num),
                (SYRO_OIDS['gpon_lan_port_enable'], 0 if admin_state else 1),
                (SYRO_OIDS['gpon_lan_port_loop'], 0 if loop_detect else 1),
                (SYRO_OIDS['gpon_lan_port_speed'], speed_val),
                (SYRO_OIDS['gpon_lan_port_action'], 1)  # submit(1)
            ]

        ok, res, err = self.snmp.set(self.ip_address, comm, varbinds, port=self.port, timeout=4.0, retries=2)
        if ok:
            return {'success': True, 'message': f"LAN{port_num} configured on ONU {p}:{o} successfully", 'details': res}
        return {'success': False, 'message': f"Failed to configure LAN{port_num} on ONU {p}:{o}: {err or 'SNMP timeout'}", 'error': err}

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
        write_community: Optional[str] = None
    ) -> Dict[str, Any]:
        """Configure remote subscriber Wi-Fi radio, SSID, password, RF power, and channel (GPON gOnuPriWifi)."""
        comm = self._get_write_community(write_community)
        is_epon = self._is_epon_chassis()
        p, o = int(pon_id), int(onu_id)
        rad_idx = int(radio_index or 1)
        s_idx = int(ssid_index or 1)

        std_str = str(standard).lower()
        if is_epon:
            std_val = 2
            if 'ac' in std_str: std_val = 3
            elif 'g' in std_str: std_val = 1
            elif 'b' in std_str: std_val = 0

            varbinds = [
                (self._epon_oid('epon_wifi_switch_pon'), p),
                (self._epon_oid('epon_wifi_switch_onu'), o),
                (self._epon_oid('wifi_ap_module'), 1 if enabled else 0),
                (self._epon_oid('wifi_channel'), min(13, max(0, int(channel or 0)))),
                (self._epon_oid('wifi_power'), min(20, max(0, int(power or 20)))),
                (self._epon_oid('wifi_standard'), std_val),
                (self._epon_oid('wifi_commit'), 1)
            ]
            if ssid:
                varbinds.extend([
                    (self._epon_oid('epon_wifi_ssid_pon'), p),
                    (self._epon_oid('epon_wifi_ssid_onu'), o),
                    (self._epon_oid('epon_wifi_ssid_id'), s_idx),
                    (self._epon_oid('wifi_ssid_name'), str(ssid).strip()),
                    (self._epon_oid('epon_wifi_ssid_action'), 1)
                ])
                if password:
                    varbinds.append((self._epon_oid('epon_wifi_ssid_pass'), str(password).strip()))
            ok, res, err = self.snmp.set(self.ip_address, comm, varbinds, port=self.port, timeout=4.0, retries=2)
            if ok:
                return {'success': True, 'message': f"Wi-Fi parameters updated for EPON ONU {p}:{o}", 'details': res}
            return {'success': False, 'message': f"Failed to update Wi-Fi for EPON ONU {p}:{o}: {err or 'SNMP timeout'}", 'error': err}

        # GPON Dual-Stack WiFi Engine (gOnuPriWifiSwitch & gOnuPriWifiSsid)
        # 1. Standard mapping
        gpon_std_map = {
            'b': 0, 'g': 1, 'bg': 2, 'n': 3, 'bgn': 4,
            'ac': 5, '802.11ac': 5, '80211ac': 5, '802.11acANAC': 10, '802.11bgn': 4, '80211bgn': 4,
            '802.11n': 3, '80211n': 3,
            'ax': 13, '802.11ax': 13, '80211ax': 13, 'wifi6': 13
        }
        std_val = gpon_std_map.get(std_str, 4)

        # 2. Width mapping
        width_map = {'20mhz': 0, '40mhz': 1, '80mhz': 2, '20_40mhz': 3, '160mhz': 5}
        w_val = width_map.get(str(channel_width).lower(), 0 if rad_idx == 2 else 2)

        # Step 1: Push Wi-Fi RF Radio Switch Settings
        radio_varbinds = [
            (SYRO_OIDS['gpon_wifi_switch_pon'], p),
            (SYRO_OIDS['gpon_wifi_switch_onu'], o),
            (SYRO_OIDS['gpon_wifi_switch_no'], rad_idx),
            (SYRO_OIDS['gpon_wifi_switch_module'], 1 if enabled else 0),
            (SYRO_OIDS['gpon_wifi_switch_country'], 11),  # global
            (SYRO_OIDS['gpon_wifi_switch_channel'], min(14, max(0, int(channel or 0)))),
            (SYRO_OIDS['gpon_wifi_switch_standard'], std_val),
            (SYRO_OIDS['gpon_wifi_switch_power'], min(20, max(0, int(power or 20)))),
            (SYRO_OIDS['gpon_wifi_switch_width'], w_val),
            (SYRO_OIDS['gpon_wifi_switch_action'], 1)  # commit(1)
        ]
        ok_rad, res_rad, err_rad = self.snmp.set(self.ip_address, comm, radio_varbinds, port=self.port, timeout=4.0, retries=2)
        if not ok_rad:
            logger.warning(f"[GPON Wi-Fi Radio Set Warning] {p}:{o}: {err_rad}")
            if not (ssid or password):
                return {
                    'success': False,
                    'message': f"Failed to push Wi-Fi radio settings to ONU {p}:{o}: {err_rad or 'Target ONU rejected OMCI Wi-Fi setting or timed out'}",
                    'error': err_rad
                }

        # Step 2: Push Wi-Fi SSID Name & Security Password if provided
        if ssid or password:
            auth_val = 9  # wpapsk_wpa2psk
            enc_val = 5   # tkipaes
            if 'wpa3' in str(auth_mode).lower(): auth_val = 10
            elif 'wpa2' in str(auth_mode).lower(): auth_val = 6
            elif 'open' in str(auth_mode).lower(): auth_val = 1

            if 'aes' in str(encryption).lower() and 'tkip' not in str(encryption).lower(): enc_val = 4
            elif 'tkip' in str(encryption).lower() and 'aes' not in str(encryption).lower(): enc_val = 3

            ssid_varbinds = [
                (SYRO_OIDS['gpon_wifi_ssid_pon'], p),
                (SYRO_OIDS['gpon_wifi_ssid_onu'], o),
                (SYRO_OIDS['gpon_wifi_ssid_id'], s_idx),
                (SYRO_OIDS['gpon_wifi_ssid_enable'], 1 if enabled else 0),
                (SYRO_OIDS['gpon_wifi_ssid_hide'], 1 if hide_ssid else 0),
                (SYRO_OIDS['gpon_wifi_ssid_auth'], auth_val),
                (SYRO_OIDS['gpon_wifi_ssid_encrypt'], enc_val)
            ]
            if ssid:
                ssid_varbinds.append((SYRO_OIDS['gpon_wifi_ssid_name'], str(ssid).strip()))
            if password:
                ssid_varbinds.append((SYRO_OIDS['gpon_wifi_ssid_pass'], str(password).strip()))
            ssid_varbinds.append((SYRO_OIDS['gpon_wifi_ssid_action'], 1))  # commit(1)

            ok_ssid, res_ssid, err_ssid = self.snmp.set(self.ip_address, comm, ssid_varbinds, port=self.port, timeout=4.0, retries=2)
            if not ok_ssid:
                err_msg = err_ssid or err_rad or 'Target ONU rejected OMCI Wi-Fi setting or timed out'
                return {
                    'success': False,
                    'message': f"Wi-Fi configuration push failed on ONU {p}:{o}: {err_msg}",
                    'error': err_msg
                }

        if not ok_rad:
            return {
                'success': False,
                'message': f"SSID push succeeded but Wi-Fi radio activation failed on ONU {p}:{o}: {err_rad}",
                'error': err_rad
            }

        return {
            'success': True,
            'message': f"Wi-Fi network '{ssid or 'WIFI'}' configured and committed to ONU {p}:{o}",
            'details': {'radio': res_rad}
        }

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
        write_community: Optional[str] = None
    ) -> Dict[str, Any]:
        """Configure subscriber WAN connection (Route/Bridge, PPPoE credentials, VLAN, Port Binding)."""
        comm = self._get_write_community(write_community)
        is_epon = self._is_epon_chassis()
        p, o = int(pon_id), int(onu_id)
        is_route = str(conn_type).lower() in ('route', 'router')
        has_vlan = int(vlan_id or 0) > 0
        has_pppoe = bool(pppoe_user and str(pppoe_user).strip())

        if is_epon:
            varbinds = [
                (SYRO_OIDS['epon_wan_add_pon'], p),
                (SYRO_OIDS['epon_wan_add_onu'], o),
                (SYRO_OIDS['wan_conn_type'], 1 if is_route else 0),
                (SYRO_OIDS['wan_conn_mode'], 2 if has_pppoe else 0),
                (SYRO_OIDS['wan_conn_vlan_mode'], 1 if has_vlan else 0),
                (SYRO_OIDS['wan_conn_vlan_id'], int(vlan_id or 0))
            ]
            if has_pppoe:
                varbinds.append((SYRO_OIDS['wan_conn_pppoe_user'], str(pppoe_user).strip()))
                varbinds.append((SYRO_OIDS['wan_conn_pppoe_pass'], str(pppoe_pass or '').strip()))
            varbinds.append((SYRO_OIDS['wan_conn_commit'], 1))

            ok, res, err = self.snmp.set(self.ip_address, comm, varbinds, port=self.port, timeout=4.0, retries=2)
            if ok:
                return {'success': True, 'message': f"WAN connection configured on EPON ONU {p}:{o}", 'details': res}
            return {'success': False, 'message': f"Failed to configure WAN on EPON ONU {p}:{o}: {err or 'SNMP timeout'}", 'error': err}

        # GPON Full Parameter Configuration (gOnuPriWanConn: 1.3.6.1.4.1.37950.1.1.6.1.6.1)
        w_idx = int(wan_index or 1)
        srv_mode = 0  # internet
        if 'tr069' in str(mode).lower() and 'internet' in str(mode).lower(): srv_mode = 3
        elif 'tr069' in str(mode).lower(): srv_mode = 2
        elif 'voip' in str(mode).lower(): srv_mode = 7

        varbinds = [
            (SYRO_OIDS['gpon_wan_pon'], p),
            (SYRO_OIDS['gpon_wan_onu'], o),
            (SYRO_OIDS['gpon_wan_index'], w_idx),
            (SYRO_OIDS['gpon_wan_bind_lan'], int(bind_lan or 3)),     # Bitmask: LAN1=1, LAN2=2, Both=3
            (SYRO_OIDS['gpon_wan_bind_ssid'], int(bind_ssid or 1)),   # Bitmask: SSID1=1
            (SYRO_OIDS['gpon_wan_mode'], srv_mode),
            (SYRO_OIDS['gpon_wan_type'], 1 if is_route else 0),
            (SYRO_OIDS['gpon_wan_nat'], 1 if is_route else 0),
            (SYRO_OIDS['gpon_wan_conn_mode'], 2 if has_pppoe else (0 if is_route else 0)),  # 2=pppoe, 0=dhcp
            (SYRO_OIDS['gpon_wan_vlan_mode'], 1 if has_vlan else 0),
            (SYRO_OIDS['gpon_wan_vlan_id'], int(vlan_id or 0)),
            (SYRO_OIDS['gpon_wan_mtu'], min(1500, max(576, int(mtu or 1492)))),
            (SYRO_OIDS['gpon_wan_action'], 1)  # commit(1)
        ]
        if has_pppoe:
            varbinds.append((SYRO_OIDS['gpon_wan_pppoe_user'], str(pppoe_user).strip()))
            varbinds.append((SYRO_OIDS['gpon_wan_pppoe_pass'], str(pppoe_pass or '').strip()))
            if service_name:
                varbinds.append((SYRO_OIDS['gpon_wan_pppoe_server'], str(service_name).strip()))

        ok, res, err = self.snmp.set(self.ip_address, comm, varbinds, port=self.port, timeout=4.0, retries=2)
        if not ok:
            return {'success': False, 'message': f"Failed to stage WAN parameters on ONU {p}:{o}: {err or 'SNMP timeout'}", 'error': err}

        # Step 2: Push persistent flash commit (gOnuPriWanConnCommit: 1.3.6.1.4.1.37950.1.1.6.1.6.1.4)
        commit_varbinds = [
            (SYRO_OIDS['gpon_wan_commit_pon'], p),
            (SYRO_OIDS['gpon_wan_commit_onu'], o),
            (SYRO_OIDS['gpon_wan_commit_action'], 1)
        ]
        self.snmp.set(self.ip_address, comm, commit_varbinds, port=self.port, timeout=3.0, retries=1)

        return {'success': True, 'message': f"WAN routing profile committed to ONU {p}:{o} successfully", 'details': res}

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
        """Configure ONT LAN DHCP server pool parameters (gOnuPriDhcpServer)."""
        comm = self._get_write_community(write_community)
        p, o = int(pon_id), int(onu_id)

        varbinds = [
            (SYRO_OIDS['gpon_dhcp_pon'], p),
            (SYRO_OIDS['gpon_dhcp_onu'], o),
            (SYRO_OIDS['gpon_dhcp_lan_ip'], str(lan_ip or '192.168.1.1').strip()),
            (SYRO_OIDS['gpon_dhcp_lan_mask'], str(lan_mask or '255.255.255.0').strip()),
            (SYRO_OIDS['gpon_dhcp_enable'], 1 if enabled else 0),
            (SYRO_OIDS['gpon_dhcp_lease'], int(lease_time or 86400)),
            (SYRO_OIDS['gpon_dhcp_begin_ip'], str(begin_ip or '192.168.1.33').strip()),
            (SYRO_OIDS['gpon_dhcp_end_ip'], str(end_ip or '192.168.1.254').strip()),
            (SYRO_OIDS['gpon_dhcp_pool_type'], 0),  # PC
            (SYRO_OIDS['gpon_dhcp_gateway'], str(gateway or lan_ip or '192.168.1.1').strip()),
            (SYRO_OIDS['gpon_dhcp_master_dns'], str(master_dns or '0.0.0.0').strip()),
            (SYRO_OIDS['gpon_dhcp_slave_dns'], str(slave_dns or '0.0.0.0').strip()),
            (SYRO_OIDS['gpon_dhcp_action'], 1)  # commit(1)
        ]

        ok, res, err = self.snmp.set(self.ip_address, comm, varbinds, port=self.port, timeout=4.0, retries=2)
        if ok:
            return {'success': True, 'message': f"DHCP Server configured on ONU {p}:{o} successfully", 'details': res}
        return {'success': False, 'message': f"Failed to configure DHCP Server on ONU {p}:{o}: {err or 'SNMP timeout'}", 'error': err}

    def save_onu_config(
        self,
        pon_id: int,
        onu_id: int,
        write_community: Optional[str] = None
    ) -> Dict[str, Any]:
        """Commit active configuration directly to ONT non-volatile NVRAM flash."""
        comm = self._get_write_community(write_community)
        p, o = int(pon_id), int(onu_id)
        varbinds = [
            (SYRO_OIDS['gpon_misc_pon'], p),
            (SYRO_OIDS['gpon_misc_onu'], o),
            (SYRO_OIDS['gpon_misc_save'], 1)
        ]
        ok, res, err = self.snmp.set(self.ip_address, comm, varbinds, port=self.port, timeout=4.0, retries=2)
        if ok:
            return {'success': True, 'message': f"Configuration saved to flash for ONU {p}:{o}", 'details': res}
        return {'success': False, 'message': f"Failed to save configuration on ONU {p}:{o}: {err or 'SNMP timeout'}", 'error': err}

    def set_onu_speed_limit(
        self,
        pon_id: int,
        onu_id: int,
        upstream_kbps: int = 0,
        downstream_kbps: int = 0,
        write_community: Optional[str] = None
    ) -> Dict[str, Any]:
        """Enforce upstream and downstream rate limiting directly on the ONT hardware."""
        comm = self._get_write_community(write_community)
        p, o = int(pon_id), int(onu_id)
        varbinds = [
            (SYRO_OIDS['gpon_speed_pon'], p),
            (SYRO_OIDS['gpon_speed_onu'], o),
            (SYRO_OIDS['gpon_speed_up'], int(upstream_kbps or 0)),
            (SYRO_OIDS['gpon_speed_down'], int(downstream_kbps or 0)),
            (SYRO_OIDS['gpon_speed_action'], 1)
        ]
        ok, res, err = self.snmp.set(self.ip_address, comm, varbinds, port=self.port, timeout=4.0, retries=2)
        if ok:
            return {'success': True, 'message': f"Rate limits set for ONU {p}:{o} (Up: {upstream_kbps}k, Down: {downstream_kbps}k)", 'details': res}
        return {'success': False, 'message': f"Failed to set rate limits on ONU {p}:{o}: {err or 'SNMP timeout'}", 'error': err}

    def set_onu_reset_button_lock(
        self,
        pon_id: int,
        onu_id: int,
        locked: bool = True,
        write_community: Optional[str] = None
    ) -> Dict[str, Any]:
        """Lock or unlock the physical reset button on subscriber ONT to prevent configuration wipe."""
        comm = self._get_write_community(write_community)
        p, o = int(pon_id), int(onu_id)
        val = 0 if locked else 1  # 0=disable physical button, 1=enable
        varbinds = [
            (SYRO_OIDS['gpon_misc_pon'], p),
            (SYRO_OIDS['gpon_misc_onu'], o),
            (SYRO_OIDS['gpon_misc_reset_btn'], val)
        ]
        ok, res, err = self.snmp.set(self.ip_address, comm, varbinds, port=self.port, timeout=4.0, retries=2)
        state_str = 'locked (disabled)' if locked else 'unlocked (enabled)'
        if ok:
            return {'success': True, 'message': f"Physical reset button {state_str} for ONU {p}:{o}", 'details': res}
        return {'success': False, 'message': f"Failed to update reset button state for ONU {p}:{o}: {err or 'SNMP timeout'}", 'error': err}

    def clean_onu_mac_table(
        self,
        pon_id: int,
        onu_id: int,
        write_community: Optional[str] = None
    ) -> Dict[str, Any]:
        """Clean learned MAC address table on target subscriber ONT."""
        comm = self._get_write_community(write_community)
        p, o = int(pon_id), int(onu_id)
        varbinds = [
            (SYRO_OIDS['gpon_mac_clean_pon'], p),
            (SYRO_OIDS['gpon_mac_clean_onu'], o),
            (SYRO_OIDS['gpon_mac_clean_action'], 1)
        ]
        ok, res, err = self.snmp.set(self.ip_address, comm, varbinds, port=self.port, timeout=4.0, retries=2)
        if ok:
            return {'success': True, 'message': f"MAC address table cleaned for ONU {p}:{o}", 'details': res}
        return {'success': False, 'message': f"Failed to clean MAC table on ONU {p}:{o}: {err or 'SNMP timeout'}", 'error': err}

    def configure_onu_catv(
        self,
        pon_id: int,
        onu_id: int,
        enabled: bool = True,
        write_community: Optional[str] = None
    ) -> Dict[str, Any]:
        """Remotely toggle analog RF CATV receiver output on hybrid optical ONTs."""
        comm = self._get_write_community(write_community)
        is_epon = self._is_epon_chassis()
        p, o = int(pon_id), int(onu_id)
        val = 1 if enabled else 0

        if is_epon:
            varbinds = [(SYRO_OIDS['epon_catv_enable'], val)]
        else:
            varbinds = [
                (SYRO_OIDS['gpon_misc_pon'], p),
                (SYRO_OIDS['gpon_misc_onu'], o),
                (SYRO_OIDS['gpon_misc_catv'], val)
            ]

        ok, res, err = self.snmp.set(self.ip_address, comm, varbinds, port=self.port, timeout=3.0, retries=2)
        state_label = 'enabled' if enabled else 'disabled'
        if ok:
            return {'success': True, 'message': f"CATV RF output {state_label} on ONU {p}:{o}", 'enabled': enabled, 'details': res}
        return {'success': False, 'message': f"Failed to toggle CATV on ONU {p}:{o}: {err or 'SNMP timeout'}", 'error': err}

    def get_onu_live_config(
        self,
        pon_id: int,
        onu_id: int,
        read_community: Optional[str] = None
    ) -> Dict[str, Any]:
        """Fetch live WAN, Wi-Fi, LAN, and DHCP configuration from target ONU over SNMP."""
        comm = read_community or self.community
        p, o = int(pon_id), int(onu_id)

        config_data = {
            'pon_id': p,
            'onu_id': o,
            'wan_connections': [],
            'wifi_switches': [],
            'wifi_ssids': [],
            'lan_ports': [],
            'dhcp_server': None,
            'speed_limit': {'upstream_kbps': 0, 'downstream_kbps': 0}
        }

        # 1. Probe WAN Connection Table (priWanConnTable: 1.3.6.1.4.1.37950.1.1.6.1.8.3.1)
        try:
            wan_res = dict(self.snmp.walk(self.ip_address, community=comm, base_oid=SYRO_OIDS['gpon_wan_table'], port=self.port, timeout=3.0))
            wan_map = {}
            if wan_res:
                for oid, val in wan_res.items():
                    # Suffix format: ...<col>.<pon>.<onu>.<wan_idx>
                    parts = oid.split('.')
                    if len(parts) >= 4:
                        try:
                            s_pon, s_onu, s_widx = int(parts[-3]), int(parts[-2]), int(parts[-1])
                            col = int(parts[-4])
                            if s_pon == p and s_onu == o:
                                entry = wan_map.setdefault(s_widx, {'index': s_widx})
                                if col == 4: entry['bind_lan'] = int(val or 0)
                                elif col == 5: entry['bind_ssid'] = int(val or 0)
                                elif col == 6:
                                    # GPON_New-Pon.my: priWanModeS internet(0), multicast(1), tr069(2), tr069_internet(3), voip(7)
                                    raw_m = str(val).strip().lower()
                                    if raw_m in ('0', 'internet', '1'):
                                        entry['mode'] = 'internet'
                                    elif raw_m in ('2', '3', 'tr069', 'tr069_internet'):
                                        entry['mode'] = 'tr069'
                                    elif raw_m in ('7', '4', 'voip', 'tr069_voip'):
                                        entry['mode'] = 'voip'
                                    else:
                                        entry['mode'] = 'other'
                                elif col == 7:
                                    entry['type'] = 'route' if str(val) in ('1', 'route') else 'bridge'
                                elif col == 8:
                                    entry['vlan_id'] = int(val or 0)
                                elif col == 10:
                                    entry['nat_enable'] = bool(str(val) in ('1', 'enable', 'true'))
                                elif col == 11:
                                    # GPON_New-Pon.my: priWanConnModeS dhcp(0), static(1), pppoe(2)
                                    raw_cm = str(val).strip().lower()
                                    if raw_cm in ('2', '3', 'pppoe'):
                                        entry['connect_mode'] = 'pppoe'
                                    elif raw_cm in ('1', 'static'):
                                        entry['connect_mode'] = 'static'
                                    else:
                                        entry['connect_mode'] = 'dhcp'
                                elif col == 12:
                                    entry['ip_address'] = str(val or '').strip()
                                elif col == 13:
                                    entry['ip_mask'] = str(val or '').strip()
                                elif col == 14:
                                    entry['gateway'] = str(val or '').strip()
                                elif col == 15:
                                    entry['master_dns'] = str(val or '').strip()
                                elif col == 16:
                                    entry['slave_dns'] = str(val or '').strip()
                                elif col == 18:
                                    entry['pppoe_username'] = str(val or '').strip()
                                elif col == 19:
                                    entry['pppoe_password'] = str(val or '').strip()
                                elif col == 20:
                                    entry['pppoe_server'] = str(val or '').strip()
                                elif col == 23:
                                    entry['vlan_mode'] = 'enable' if str(val) in ('1', 'enable', 'tag') else 'disable'
                                elif col == 33:
                                    entry['mtu'] = int(val or 1492)
                        except (ValueError, IndexError):
                            pass

            # Targeted O(1) query fallback if table walk was empty
            if not wan_map:
                try:
                    target_widx = 1
                    target_cols = {
                        6: 'mode', 7: 'type', 8: 'vlan_id', 10: 'nat_enable',
                        11: 'connect_mode', 12: 'ip_address', 18: 'pppoe_username',
                        19: 'pppoe_password', 20: 'pppoe_server', 23: 'vlan_mode', 33: 'mtu'
                    }
                    entry = {'index': target_widx}
                    found_any = False
                    for col_id, field_name in target_cols.items():
                        t_oid = f"{SYRO_OIDS['gpon_wan_table']}.{col_id}.{p}.{o}.{target_widx}"
                        ok_w, _, w_val, _ = self.snmp.get(self.ip_address, comm, t_oid, port=self.port, timeout=0.6)
                        if ok_w and w_val is not None:
                            found_any = True
                            if col_id == 6:
                                # GPON_New-Pon.my: priWanModeS internet(0), multicast(1), tr069(2), tr069_internet(3), voip(7)
                                raw_m = str(w_val).strip().lower()
                                if raw_m in ('0', 'internet', '1'):
                                    entry['mode'] = 'internet'
                                elif raw_m in ('2', '3', 'tr069', 'tr069_internet'):
                                    entry['mode'] = 'tr069'
                                elif raw_m in ('7', '4', 'voip', 'tr069_voip'):
                                    entry['mode'] = 'voip'
                                else:
                                    entry['mode'] = 'other'
                            elif col_id == 7:
                                entry['type'] = 'route' if str(w_val) in ('1', 'route') else 'bridge'
                            elif col_id == 8:
                                entry['vlan_id'] = int(w_val or 0)
                            elif col_id == 11:
                                # GPON_New-Pon.my: priWanConnModeS dhcp(0), static(1), pppoe(2)
                                raw_cm = str(w_val).strip().lower()
                                entry['connect_mode'] = 'pppoe' if raw_cm in ('2', '3', 'pppoe') else ('static' if raw_cm in ('1', 'static') else 'dhcp')
                            elif col_id == 18:
                                entry['pppoe_username'] = str(w_val or '').strip()
                            elif col_id == 19:
                                entry['pppoe_password'] = str(w_val or '').strip()
                            elif col_id == 20:
                                entry['pppoe_server'] = str(w_val or '').strip()
                            elif col_id == 23:
                                entry['vlan_mode'] = 'enable' if str(w_val) in ('1', 'enable') else 'disable'
                            elif col_id == 33:
                                entry['mtu'] = int(w_val or 1492)
                            else:
                                entry[field_name] = str(w_val or '').strip()
                    if found_any:
                        wan_map[target_widx] = entry
                except Exception:
                    pass

            config_data['wan_connections'] = list(wan_map.values())
        except Exception as e:
            logger.debug(f"[Live Config WAN Read] {e}")

        # 2. Probe Wi-Fi Switch Table (priWifiSwitchTable: 1.3.6.1.4.1.37950.1.1.6.1.8.4.1)
        try:
            wifi_res = dict(self.snmp.walk(self.ip_address, community=comm, base_oid=SYRO_OIDS['gpon_wifi_switch_table'], port=self.port, timeout=3.0))
            sw_map = {}
            if wifi_res:
                for oid, val in wifi_res.items():
                    parts = oid.split('.')
                    if len(parts) >= 4:
                        try:
                            s_pon, s_onu, s_rad = int(parts[-3]), int(parts[-2]), int(parts[-1])
                            col = int(parts[-4])
                            if s_pon == p and s_onu == o:
                                entry = sw_map.setdefault(s_rad, {'radio_index': s_rad, 'radio_name': 'WIFI0 (5G)' if s_rad == 1 else 'WIFI1 (2.4G)'})
                                if col == 4: entry['status'] = 'enable' if str(val) in ('1', 'enable') else 'disable'
                                elif col == 5: entry['country'] = str(val or 'IND')
                                elif col == 6: entry['channel'] = int(val or 0)
                                elif col == 7: entry['standard'] = str(val or '802.11ac')
                                elif col == 8: entry['power_dbm'] = int(val or 20)
                                elif col == 9: entry['channel_width'] = str(val or '80MHz')
                                elif col == 10: entry['easymesh'] = 'enable' if str(val) in ('1', 'enable') else 'disable'
                        except (ValueError, IndexError):
                            pass

            if not sw_map:
                for r_idx in (1, 2):
                    try:
                        st_oid = f"{SYRO_OIDS['gpon_wifi_switch_table']}.4.{p}.{o}.{r_idx}"
                        ch_oid = f"{SYRO_OIDS['gpon_wifi_switch_table']}.6.{p}.{o}.{r_idx}"
                        pw_oid = f"{SYRO_OIDS['gpon_wifi_switch_table']}.8.{p}.{o}.{r_idx}"
                        ok_st, _, val_st, _ = self.snmp.get(self.ip_address, comm, st_oid, port=self.port, timeout=0.5)
                        if ok_st and val_st is not None:
                            _, _, val_ch, _ = self.snmp.get(self.ip_address, comm, ch_oid, port=self.port, timeout=0.5)
                            _, _, val_pw, _ = self.snmp.get(self.ip_address, comm, pw_oid, port=self.port, timeout=0.5)
                            sw_map[r_idx] = {
                                'radio_index': r_idx,
                                'radio_name': 'WIFI0 (5G)' if r_idx == 1 else 'WIFI1 (2.4G)',
                                'status': 'enable' if str(val_st) in ('1', 'enable') else 'disable',
                                'channel': int(val_ch or 0),
                                'power_dbm': int(val_pw or 20)
                            }
                    except Exception:
                        pass

            config_data['wifi_switches'] = list(sw_map.values())
        except Exception as e:
            logger.debug(f"[Live Config WiFi Switch Read] {e}")

        # 3. Probe Wi-Fi SSID Table (priWifiSsidTable: 1.3.6.1.4.1.37950.1.1.6.1.8.5.1)
        try:
            ssid_res = dict(self.snmp.walk(self.ip_address, community=comm, base_oid=SYRO_OIDS['gpon_wifi_ssid_table'], port=self.port, timeout=3.0))
            ssid_map = {}
            if ssid_res:
                for oid, val in ssid_res.items():
                    parts = oid.split('.')
                    if len(parts) >= 4:
                        try:
                            s_pon, s_onu, s_sid = int(parts[-3]), int(parts[-2]), int(parts[-1])
                            col = int(parts[-4])
                            if s_pon == p and s_onu == o:
                                entry = ssid_map.setdefault(s_sid, {'ssid_index': s_sid})
                                if col == 4: entry['name'] = str(val or '').strip()
                                elif col == 5: entry['status'] = 'enable' if str(val) in ('1', 'enable') else 'disable'
                                elif col == 6: entry['hide'] = 'enable' if str(val) in ('1', 'enable') else 'disable'
                                elif col == 7: entry['auth_mode'] = str(val or 'wpapsk_wpa2psk')
                                elif col == 8: entry['encrypt_type'] = str(val or 'aes')
                                elif col == 9: entry['password'] = str(val or '').strip()
                        except (ValueError, IndexError):
                            pass

            if not ssid_map:
                for sid_idx in (1, 2):
                    try:
                        n_oid = f"{SYRO_OIDS['gpon_wifi_ssid_table']}.4.{p}.{o}.{sid_idx}"
                        p_oid = f"{SYRO_OIDS['gpon_wifi_ssid_table']}.9.{p}.{o}.{sid_idx}"
                        ok_n, _, val_n, _ = self.snmp.get(self.ip_address, comm, n_oid, port=self.port, timeout=0.5)
                        if ok_n and val_n is not None and str(val_n).strip():
                            _, _, val_p, _ = self.snmp.get(self.ip_address, comm, p_oid, port=self.port, timeout=0.5)
                            ssid_map[sid_idx] = {
                                'ssid_index': sid_idx,
                                'name': str(val_n).strip(),
                                'password': str(val_p or '').strip(),
                                'status': 'enable',
                                'hide': 'disable'
                            }
                    except Exception:
                        pass

            config_data['wifi_ssids'] = list(ssid_map.values())
        except Exception as e:
            logger.debug(f"[Live Config WiFi SSID Read] {e}")

        # 4. Probe UNI LAN Port Status (gOnuCfgRateLimitTable: 1.3.6.1.4.1.37950.1.1.6.1.1.7.16.1)
        speed_status_map = {
            0: 'auto', 1: '10M Full', 2: '100M Full', 3: '1000M Full',
            4: '10M Half', 5: '100M Half', 6: '1000M Half', 7: 'unknown',
            8: '10G Full', 9: '2.5G Full'
        }
        speed_cfg_map = {0: 'auto', 1: '10M Full', 2: '100M Full', 3: '1000M Full'}
        try:
            lan_res = dict(self.snmp.walk(self.ip_address, community=comm, base_oid=SYRO_OIDS['gpon_lan_status_table'], port=self.port, timeout=3.0))
            lan_map = {}
            if lan_res:
                for oid, val in lan_res.items():
                    parts = oid.split('.')
                    if len(parts) >= 4:
                        try:
                            s_pon, s_onu, s_port = int(parts[-3]), int(parts[-2]), int(parts[-1])
                            col = int(parts[-4])
                            if s_pon == p and s_onu == o:
                                entry = lan_map.setdefault(s_port, {'port_id': s_port, 'name': f"LAN{s_port}"})
                                if col == 4:
                                    entry['speed_status'] = speed_status_map.get(int(val or 0), 'auto')
                                elif col == 5:
                                    entry['speed_config'] = speed_cfg_map.get(int(val or 0), 'auto')
                                elif col == 6:
                                    entry['link_status'] = 'up' if str(val).strip() in ('0', 'up') else 'down'
                                elif col == 7:
                                    entry['admin_status'] = 'enable' if str(val).strip() in ('0', 'enable') else 'disable'
                                elif col == 8:
                                    entry['loop_status'] = 'enable' if str(val).strip() in ('3', 'enable') else 'disable'
                                elif col == 10:
                                    entry['max_frame'] = int(val or 1632)
                        except (ValueError, IndexError):
                            pass

            if not lan_map:
                for port_idx in range(1, 5):
                    try:
                        link_oid = f"{SYRO_OIDS['gpon_lan_status_table']}.6.{p}.{o}.{port_idx}"
                        admin_oid = f"{SYRO_OIDS['gpon_lan_status_table']}.7.{p}.{o}.{port_idx}"
                        spd_oid = f"{SYRO_OIDS['gpon_lan_status_table']}.4.{p}.{o}.{port_idx}"
                        ok_lk, _, val_lk, _ = self.snmp.get(self.ip_address, comm, link_oid, port=self.port, timeout=0.5)
                        if ok_lk and val_lk is not None:
                            _, _, val_ad, _ = self.snmp.get(self.ip_address, comm, admin_oid, port=self.port, timeout=0.5)
                            _, _, val_sp, _ = self.snmp.get(self.ip_address, comm, spd_oid, port=self.port, timeout=0.5)
                            lan_map[port_idx] = {
                                'port_id': port_idx,
                                'name': f"LAN{port_idx}",
                                'link_status': 'up' if str(val_lk).strip() in ('0', 'up') else 'down',
                                'admin_status': 'enable' if str(val_ad).strip() in ('0', 'enable') else 'disable',
                                'speed_status': speed_status_map.get(int(val_sp or 0), 'auto'),
                                'speed_config': 'auto',
                                'loop_status': 'disable',
                                'max_frame': 1632
                            }
                    except Exception:
                        pass

            config_data['lan_ports'] = list(lan_map.values())
        except Exception as e:
            logger.debug(f"[Live Config LAN Read] {e}")

        # Ensure all 4 LAN ports are represented
        existing_lan_ids = {x.get('port_id') for x in config_data['lan_ports']}
        for p_idx in range(1, 5):
            if p_idx not in existing_lan_ids:
                config_data['lan_ports'].append({
                    'port_id': p_idx,
                    'name': f"LAN{p_idx}",
                    'speed_status': 'auto',
                    'speed_config': 'auto',
                    'link_status': 'down',
                    'admin_status': 'enable',
                    'loop_status': 'disable',
                    'max_frame': 1632
                })
        config_data['lan_ports'].sort(key=lambda x: x.get('port_id', 0))

        # 5. Probe DHCP Server Table (priDhcpServerTable: 1.3.6.1.4.1.37950.1.1.6.1.8.2.1)
        try:
            dhcp_res = dict(self.snmp.walk(self.ip_address, community=comm, base_oid=SYRO_OIDS['gpon_dhcp_table'], port=self.port, timeout=3.0))
            if dhcp_res:
                for oid, val in dhcp_res.items():
                    parts = oid.split('.')
                    if len(parts) >= 3:
                        try:
                            s_pon, s_onu = int(parts[-2]), int(parts[-1])
                            col = int(parts[-3])
                            if s_pon == p and s_onu == o:
                                if config_data['dhcp_server'] is None:
                                    config_data['dhcp_server'] = {
                                        'lan_ip': '192.168.1.1',
                                        'lan_mask': '255.255.255.0',
                                        'enabled': True,
                                        'lease_time': 86400,
                                        'begin_ip': '192.168.1.33',
                                        'end_ip': '192.168.1.254',
                                        'gateway': '192.168.1.1',
                                        'master_dns': '8.8.8.8',
                                        'slave_dns': '1.1.1.1'
                                    }
                                ds = config_data['dhcp_server']
                                if col == 3: ds['lan_ip'] = str(val or '192.168.1.1').strip()
                                elif col == 4: ds['lan_mask'] = str(val or '255.255.255.0').strip()
                                elif col == 5: ds['enabled'] = bool(str(val) in ('1', 'enable', 'true'))
                                elif col == 6: ds['lease_time'] = int(val or 86400)
                                elif col == 7: ds['begin_ip'] = str(val or '192.168.1.33').strip()
                                elif col == 8: ds['end_ip'] = str(val or '192.168.1.254').strip()
                                elif col == 10: ds['master_dns'] = str(val or '8.8.8.8').strip()
                                elif col == 11: ds['slave_dns'] = str(val or '1.1.1.1').strip()
                                elif col == 12: ds['gateway'] = str(val or ds.get('lan_ip', '192.168.1.1')).strip()
                        except (ValueError, IndexError):
                            pass

            if config_data['dhcp_server'] is None:
                try:
                    ip_oid = f"{SYRO_OIDS['gpon_dhcp_table']}.3.{p}.{o}"
                    en_oid = f"{SYRO_OIDS['gpon_dhcp_table']}.5.{p}.{o}"
                    ok_ip, _, val_ip, _ = self.snmp.get(self.ip_address, comm, ip_oid, port=self.port, timeout=0.5)
                    if ok_ip and val_ip is not None and str(val_ip).strip():
                        _, _, val_en, _ = self.snmp.get(self.ip_address, comm, en_oid, port=self.port, timeout=0.5)
                        config_data['dhcp_server'] = {
                            'lan_ip': str(val_ip).strip(),
                            'lan_mask': '255.255.255.0',
                            'enabled': bool(str(val_en) in ('1', 'enable')),
                            'lease_time': None,
                            'begin_ip': None,
                            'end_ip': None,
                            'gateway': str(val_ip).strip(),
                            'master_dns': None,
                            'slave_dns': None
                        }
                except Exception:
                    pass
        except Exception as e:
            logger.debug(f"[Live Config DHCP Read] {e}")

        # 6. Probe Speed Limit Table (priSpeedLimitTable: 1.3.6.1.4.1.37950.1.1.6.1.8.12.1)
        try:
            spd_res = dict(self.snmp.walk(self.ip_address, community=comm, base_oid=SYRO_OIDS['gpon_speed_table'], port=self.port, timeout=3.0))
            if spd_res:
                for oid, val in spd_res.items():
                    parts = oid.split('.')
                    if len(parts) >= 3:
                        try:
                            s_pon, s_onu = int(parts[-2]), int(parts[-1])
                            col = int(parts[-3])
                            if s_pon == p and s_onu == o:
                                if col == 3: config_data['speed_limit']['upstream_kbps'] = int(val or 0)
                                elif col == 4: config_data['speed_limit']['downstream_kbps'] = int(val or 0)
                        except (ValueError, IndexError):
                            pass
        except Exception as e:
            logger.debug(f"[Live Config Speed Read] {e}")

        # Ensure Wi-Fi switches and SSIDs are sorted
        config_data['wifi_switches'].sort(key=lambda x: x.get('radio_index', 0))
        config_data['wifi_ssids'].sort(key=lambda x: x.get('ssid_index', 0))

        has_live_data = bool(
            config_data['wan_connections'] or
            config_data['wifi_switches'] or
            config_data['wifi_ssids'] or
            config_data['dhcp_server'] or
            bool(lan_map) or
            any(lp.get('link_status') == 'up' for lp in config_data['lan_ports'])
        )

        return {
            'success': True,
            'has_live_data': has_live_data,
            'message': f"Live configuration retrieved for ONU {p}:{o}",
            'data': config_data
        }
