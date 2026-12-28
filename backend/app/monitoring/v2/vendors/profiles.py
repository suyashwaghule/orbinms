"""Declarative multi-vendor SNMP OID & CLI capability profiles for OrbiNMS."""

from typing import Any, Dict, List, Optional


VENDOR_PROFILES: Dict[str, Dict[str, Any]] = {
    "syrotech": {
        "key": "syrotech",
        "vendor": "SyROtech",
        "family": "olt",
        "support_tier": "beta",
        "support_note": "MIB-mapped SyROtech profile; submit one-time SNMP walk to verify live model telemetry.",
        "models": ["SY-GPON-4/8/16OLT", "SY-EPON-4/8OLT", "V1600G0"],
        "sys_object_id_prefixes": ["1.3.6.1.4.1.3902.1012", "1.3.6.1.4.1.50224"],
        "adapter": "SyrotechAdapter",
        "optical_rx_scale": 100.0,
        "optical_rx_offset": 0.0,
        "oids": {
            "cpu": "1.3.6.1.4.1.3902.1082.500.1.2.1.1.1",
            "mem": "1.3.6.1.4.1.3902.1082.500.1.2.1.1.2",
            "temp": "1.3.6.1.4.1.3902.1082.500.1.2.1.1.3",
        },
        "cli_onu_provision": [
            "configure terminal",
            "interface gpon {pon_slot}/{pon_port}",
            "onu {onu_index} type ALL sn {serial_number}",
            "onu {onu_index} profile line {line_profile} srv {srv_profile}",
            "exit",
        ],
    },
    "huawei": {
        "key": "huawei",
        "vendor": "Huawei",
        "family": "olt",
        "support_tier": "beta",
        "support_note": "MIB-mapped SmartAX profile; submit one-time SNMP walk to verify live model telemetry.",
        "models": ["MA5600T", "MA5608T", "MA5800-X7", "MA5800-X15"],
        "sys_object_id_prefixes": ["1.3.6.1.4.1.2011.2.133", "1.3.6.1.4.1.2011.2.6", "1.3.6.1.4.1.2011"],
        "adapter": "DeclarativeOltAdapter",
        "optical_rx_scale": 100.0,
        "optical_rx_offset": 0.0,
        "oids": {
            "cpu": "1.3.6.1.4.1.2011.6.3.4.1.2",
            "mem": "1.3.6.1.4.1.2011.6.3.5.1.1.2",
            "temp": "1.3.6.1.4.1.2011.6.3.3.2.1.6",
            "pon_descr": "1.3.6.1.2.1.31.1.1.1.1",
            "onu_serial": "1.3.6.1.4.1.2011.6.128.1.1.2.43.1.3",
            "onu_status": "1.3.6.1.4.1.2011.6.128.1.1.2.46.1.15",
            "onu_rx_power": "1.3.6.1.4.1.2011.6.128.1.1.2.51.1.4",
            "onu_tx_power": "1.3.6.1.4.1.2011.6.128.1.1.2.51.1.6",
        },
        "status_map": {"1": "ONLINE", "2": "OFFLINE"},
        "cli_onu_provision": [
            "config",
            "interface gpon {pon_slot}",
            "ont add {pon_port} {onu_index} sn-auth {serial_number} omci ont-lineprofile-name {line_profile} ont-srvprofile-name {srv_profile}",
            "quit",
            "service-port vlan {vlan_id} gpon {pon_slot}/{pon_port} ont {onu_index} gemport 1 multi-service user-vlan {vlan_id}",
        ],
    },
    "zte": {
        "key": "zte",
        "vendor": "ZTE",
        "family": "olt",
        "support_tier": "beta",
        "support_note": "MIB-mapped ZXA10 profile; submit one-time SNMP walk to verify live model telemetry.",
        "models": ["ZXA10 C300", "ZXA10 C320", "ZXA10 C600"],
        "sys_object_id_prefixes": ["1.3.6.1.4.1.3902.1082", "1.3.6.1.4.1.3902"],
        "adapter": "DeclarativeOltAdapter",
        "optical_rx_scale": 1000.0,
        "optical_rx_offset": 0.0,
        "oids": {
            "cpu": "1.3.6.1.4.1.3902.1082.500.1.2.1.1.1",
            "mem": "1.3.6.1.4.1.3902.1082.500.1.2.1.1.2",
            "temp": "1.3.6.1.4.1.3902.1082.500.1.2.1.1.3",
            "pon_descr": "1.3.6.1.2.1.31.1.1.1.1",
            "onu_serial": "1.3.6.1.4.1.3902.1082.500.10.2.3.3.1.18",
            "onu_status": "1.3.6.1.4.1.3902.1082.500.10.2.3.8.1.4",
            "onu_rx_power": "1.3.6.1.4.1.3902.1082.500.20.2.2.2.1.10",
            "onu_tx_power": "1.3.6.1.4.1.3902.1082.500.20.2.2.2.1.11",
        },
        "status_map": {"3": "ONLINE", "1": "LOS", "2": "DYING_GASP", "4": "OFFLINE"},
        "cli_onu_provision": [
            "configure terminal",
            "interface gpon-olt_{pon_slot}/{pon_port}",
            "onu {onu_index} type ZTE-F660 sn {serial_number}",
            "exit",
            "interface gpon-onu_{pon_slot}/{pon_port}:{onu_index}",
            "service-port 1 vport 1 user-vlan {vlan_id} vlan {vlan_id}",
        ],
    },
    "bdcom": {
        "key": "bdcom",
        "vendor": "BDCOM",
        "family": "olt",
        "support_tier": "beta",
        "support_note": "MIB-mapped BDCOM GPON/EPON profile; submit one-time SNMP walk to verify live model telemetry.",
        "models": ["GP3600-08", "GP3600-16", "P3310D", "P3616"],
        "sys_object_id_prefixes": ["1.3.6.1.4.1.3320"],
        "adapter": "DeclarativeOltAdapter",
        "optical_rx_scale": 10.0,
        "optical_rx_offset": 0.0,
        "oids": {
            "cpu": "1.3.6.1.4.1.3320.9.109.1.1.1.1.5",
            "mem": "1.3.6.1.4.1.3320.9.48.1.1.1.5",
            "temp": "1.3.6.1.4.1.3320.9.181.1.1.7",
            "pon_descr": "1.3.6.1.2.1.2.2.1.2",
            "onu_serial": "1.3.6.1.4.1.3320.101.10.1.1.26",
            "onu_status": "1.3.6.1.4.1.3320.101.10.1.1.27",
            "onu_rx_power": "1.3.6.1.4.1.3320.101.10.5.1.5",
            "onu_tx_power": "1.3.6.1.4.1.3320.101.10.5.1.6",
        },
        "status_map": {"1": "ONLINE", "2": "OFFLINE", "3": "LOS"},
        "cli_onu_provision": [
            "config",
            "interface gpon 0/{pon_port}",
            "gpon bind-onuid sn {serial_number}",
            "exit",
        ],
    },
    "vsol": {
        "key": "vsol",
        "vendor": "V-SOL",
        "family": "olt",
        "support_tier": "verified",
        "support_note": "Verified on live V1600G0 GPON hardware via SyrotechAdapter (telemetry + RW).",
        "models": ["V1600G0", "V1600G1", "V1600G2", "V1600D8"],
        "sys_object_id_prefixes": ["1.3.6.1.4.1.37950"],
        "adapter": "SyrotechAdapter",
        "optical_rx_scale": 100.0,
        "optical_rx_offset": 0.0,
        "oids": {
            "cpu": "1.3.6.1.4.1.37950.1.1.5.10.12.3.0",
            "mem": "1.3.6.1.4.1.37950.1.1.5.10.12.4.0",
            "temp": "1.3.6.1.4.1.37950.1.1.5.10.12.5.9.0",
            "pon_descr": "1.3.6.1.4.1.37950.1.1.5.10.1.2.1.1.2",
            "onu_serial": "1.3.6.1.4.1.37950.1.1.6.1.1.2.1.5",
            "onu_status": "1.3.6.1.4.1.37950.1.1.6.1.1.1.1.5",
            "onu_rx_power": "1.3.6.1.4.1.37950.1.1.6.1.1.3.1.7",
            "onu_tx_power": "1.3.6.1.4.1.37950.1.1.6.1.1.3.1.6",
        },
        "status_map": {"3": "ONLINE", "4": "LOS", "6": "OFFLINE"},
        "cli_onu_provision": [
            "configure terminal",
            "interface gpon 0/{pon_port}",
            "onu add {onu_index} profile {line_profile} sn {serial_number}",
            "exit",
        ],
    },
    "cdata": {
        "key": "cdata",
        "vendor": "C-Data",
        "family": "olt",
        "support_tier": "beta",
        "support_note": "MIB-mapped C-Data profile; submit one-time SNMP walk to verify live model telemetry.",
        "models": ["FD1608S", "FD1616S", "FD1208S"],
        "sys_object_id_prefixes": ["1.3.6.1.4.1.34592", "1.3.6.1.4.1.17409"],
        "adapter": "DeclarativeOltAdapter",
        "optical_rx_scale": 100.0,
        "optical_rx_offset": -40.0,
        "oids": {
            "cpu": "1.3.6.1.4.1.34592.1.3.100.1.8.1.0",
            "mem": "1.3.6.1.4.1.34592.1.3.100.1.8.2.0",
            "temp": "1.3.6.1.4.1.34592.1.3.100.1.8.3.0",
            "pon_descr": "1.3.6.1.2.1.2.2.1.2",
            "onu_serial": "1.3.6.1.4.1.34592.1.3.100.12.2.1.1.3",
            "onu_status": "1.3.6.1.4.1.34592.1.3.100.12.2.1.1.6",
            "onu_rx_power": "1.3.6.1.4.1.34592.1.3.100.12.3.1.1.6",
            "onu_tx_power": "1.3.6.1.4.1.34592.1.3.100.12.3.1.1.7",
        },
        "status_map": {"1": "ONLINE", "2": "OFFLINE"},
        "cli_onu_provision": [
            "configure terminal",
            "interface gpon 0/0",
            "ont add {pon_port} {onu_index} sn-auth {serial_number} ont-lineprofile-id 1 ont-srvprofile-id 1",
        ],
    },
    "dasan": {
        "key": "dasan",
        "vendor": "Dasan",
        "family": "olt",
        "support_tier": "beta",
        "support_note": "SLE-GPON-MIB mapped (PEN 6296); submit one-time SNMP walk to verify optical scale.",
        "models": ["V5824G", "V5816", "V8106", "V8240"],
        "sys_object_id_prefixes": ["1.3.6.1.4.1.6296"],
        "adapter": "DeclarativeOltAdapter",
        "optical_rx_scale": 10.0,
        "optical_rx_offset": 0.0,
        "oids": {
            "cpu": "1.3.6.1.4.1.6296.101.1.1.1.103",
            "mem": "1.3.6.1.4.1.6296.101.1.1.1.14",
            "temp": "1.3.6.1.4.1.6296.101.2.1.1.4",
            "pon_descr": "1.3.6.1.2.1.31.1.1.1.1",
            "onu_serial": "1.3.6.1.4.1.6296.101.23.3.1.1.4",
            "onu_status": "1.3.6.1.4.1.6296.101.23.3.1.1.2",
            "onu_rx_power": "1.3.6.1.4.1.6296.101.23.3.1.1.16",
            "onu_tx_power": "1.3.6.1.4.1.6296.101.23.3.1.1.21",
        },
        "status_map": {"3": "ONLINE", "2": "ONLINE", "1": "OFFLINE", "7": "OFFLINE"},
        "cli_onu_provision": [
            "configure terminal",
            "gpon",
            "gpon-olt {pon_slot}/{pon_port}",
            "onu add {onu_index} {serial_number}",
        ],
    },
    "fiberhome": {
        "key": "fiberhome",
        "vendor": "FiberHome",
        "family": "olt",
        "support_tier": "beta",
        "support_note": "AN5516/AN6000 MIB-mapped (PEN 5875); submit one-time SNMP walk to verify live model telemetry.",
        "models": ["AN5516-04", "AN5516-06", "AN6000-15"],
        "sys_object_id_prefixes": ["1.3.6.1.4.1.5875"],
        "adapter": "DeclarativeOltAdapter",
        "optical_rx_scale": 100.0,
        "optical_rx_offset": 0.0,
        "oids": {
            "temp": "1.3.6.1.4.1.15497.1.1.1.9.1.5",
            "pon_descr": "1.3.6.1.2.1.31.1.1.1.1",
            "onu_serial": "1.3.6.1.4.1.5875.800.3.9.3.1.1.2",
            "onu_status": "1.3.6.1.4.1.5875.800.3.9.3.1.1.11",
            "onu_rx_power": "1.3.6.1.4.1.5875.800.3.9.3.3.1.6",
        },
        "status_map": {"1": "ONLINE", "0": "OFFLINE", "2": "LOS"},
        "cli_onu_provision": [
            "cd onu",
            "set whitelist phy_addr address {serial_number} action add slot {pon_slot} pon {pon_port} onu {onu_index}",
        ],
    },
    "nokia": {
        "key": "nokia",
        "vendor": "Nokia",
        "family": "olt",
        "support_tier": "beta",
        "support_note": "Nokia ISAM MIB-mapped (PEN 637/6527); submit one-time SNMP walk to verify live model telemetry.",
        "models": ["7360 ISAM FX-4", "7360 ISAM FX-8", "7362 ISAM DF"],
        "sys_object_id_prefixes": ["1.3.6.1.4.1.637", "1.3.6.1.4.1.6527", "1.3.6.1.4.1.28458"],
        "adapter": "DeclarativeOltAdapter",
        "optical_rx_scale": 10.0,
        "optical_rx_offset": 0.0,
        "oids": {
            "cpu": "1.3.6.1.4.1.637.61.1.35.1.1.2",
            "mem": "1.3.6.1.4.1.637.61.1.35.1.1.3",
            "temp": "1.3.6.1.4.1.637.61.1.35.1.1.4",
            "pon_descr": "1.3.6.1.2.1.31.1.1.1.1",
            "onu_serial": "1.3.6.1.4.1.637.61.1.35.10.1.1.5",
            "onu_status": "1.3.6.1.4.1.637.61.1.35.10.1.1.4",
        },
        "status_map": {"1": "ONLINE", "2": "OFFLINE"},
    },
    "calix": {
        "key": "calix",
        "vendor": "Calix",
        "family": "olt",
        "support_tier": "beta",
        "support_note": "Axos-Ont-MIB mapped (PEN 6321); submit one-time SNMP walk to verify live model telemetry.",
        "models": ["E7-2", "E7-20", "AXOS GPON"],
        "sys_object_id_prefixes": ["1.3.6.1.4.1.6321", "1.3.6.1.4.1.6066"],
        "adapter": "DeclarativeOltAdapter",
        "optical_rx_scale": 10.0,
        "optical_rx_offset": 0.0,
        "oids": {
            "pon_descr": "1.3.6.1.2.1.31.1.1.1.1",
            "onu_serial": "1.3.6.1.4.1.6321.1.2.4.2.6.1.1.2",
            "onu_status": "1.3.6.1.4.1.6321.1.2.4.2.6.1.1.4",
            "onu_rx_power": "1.3.6.1.4.1.6321.1.2.4.2.6.1.1.6",
            "onu_tx_power": "1.3.6.1.4.1.6321.1.2.4.2.6.1.1.7",
        },
        "status_map": {"1": "ONLINE", "2": "OFFLINE"},
    },
    "zhone": {
        "key": "zhone",
        "vendor": "DZS / Zhone",
        "family": "olt",
        "support_tier": "beta",
        "support_note": "ZHNGPONLINK mapped (PEN 5504); submit one-time SNMP walk to verify live model telemetry.",
        "models": ["MXK-F142", "MXK-F108", "zNID OLT"],
        "sys_object_id_prefixes": ["1.3.6.1.4.1.5504", "1.3.6.1.4.1.1795"],
        "adapter": "DeclarativeOltAdapter",
        "optical_rx_scale": 100.0,
        "optical_rx_offset": 0.0,
        "oids": {
            "temp": "1.3.6.1.4.1.5504.2.5.1.1.3.1.3",
            "pon_descr": "1.3.6.1.2.1.31.1.1.1.1",
            "onu_serial": "1.3.6.1.4.1.5504.2.5.43.1.2.1.5",
            "onu_status": "1.3.6.1.4.1.5504.2.5.43.1.2.1.2",
            "onu_rx_power": "1.3.6.1.4.1.5504.2.5.43.1.2.1.7",
            "onu_tx_power": "1.3.6.1.4.1.5504.2.5.43.1.2.1.8",
        },
        "status_map": {"1": "ONLINE", "2": "OFFLINE"},
    },
    "raisecom": {
        "key": "raisecom",
        "vendor": "Raisecom",
        "family": "olt",
        "support_tier": "beta",
        "support_note": "RAISECOM-PON-DEVICE-MIB mapped (PEN 8886); submit one-time SNMP walk to verify ONU tables.",
        "models": ["ISCOM5508-GP", "ISCOM6800"],
        "sys_object_id_prefixes": ["1.3.6.1.4.1.8886"],
        "adapter": "DeclarativeOltAdapter",
        "optical_rx_scale": 10.0,
        "optical_rx_offset": 0.0,
        "oids": {
            "cpu": "1.3.6.1.4.1.8886.1.1.1.3.1.2.1.2",
            "mem": "1.3.6.1.4.1.8886.60.1.3.1.1.3",
            "temp": "1.3.6.1.4.1.8886.1.27.2.1.1.10",
            "pon_descr": "1.3.6.1.2.1.31.1.1.1.1",
        },
        "status_map": {"1": "ONLINE", "2": "OFFLINE"},
    },
    "ubiquiti": {
        "key": "ubiquiti",
        "vendor": "Ubiquiti UFiber",
        "family": "olt",
        "support_tier": "beta",
        "support_note": "UFiber OLT profile (PEN 41112); submit one-time SNMP walk to verify ONU telemetry.",
        "models": ["UF-OLT", "UF-OLT-4"],
        "sys_object_id_prefixes": ["1.3.6.1.4.1.41112"],
        "adapter": "DeclarativeOltAdapter",
        "optical_rx_scale": 100.0,
        "optical_rx_offset": 0.0,
        "oids": {
            "pon_descr": "1.3.6.1.2.1.31.1.1.1.1",
        },
        "status_map": {"1": "ONLINE", "2": "OFFLINE"},
    },
    "zyxel": {
        "key": "zyxel",
        "vendor": "ZyXEL",
        "family": "olt",
        "support_tier": "beta",
        "support_note": "ZYXEL-HW-MONITOR-MIB mapped (PEN 890); submit one-time SNMP walk to verify ONU tables.",
        "models": ["OLT1408A", "OLT1404A"],
        "sys_object_id_prefixes": ["1.3.6.1.4.1.890"],
        "adapter": "DeclarativeOltAdapter",
        "optical_rx_scale": 10.0,
        "optical_rx_offset": 0.0,
        "oids": {
            "cpu": "1.3.6.1.4.1.890.1.15.3.2.4",
            "temp": "1.3.6.1.4.1.890.1.15.3.26.1.2.1.3",
            "pon_descr": "1.3.6.1.2.1.31.1.1.1.1",
        },
        "status_map": {"1": "ONLINE", "2": "OFFLINE"},
    },
    "mikrotik": {
        "key": "mikrotik",
        "vendor": "MikroTik",
        "family": "router",
        "support_tier": "verified",
        "support_note": "Verified MIKROTIK-MIB + RouterOS binary/REST API telemetry.",
        "models": ["CCR1036", "CCR2004", "CCR2116", "CCR2216", "CRS326", "CRS328", "RB5009"],
        "sys_object_id_prefixes": ["1.3.6.1.4.1.14988"],
        "adapter": "MikroTikRouterOSAdapter",
        "oids": {
            # Standard HOST-RESOURCES CPU (mtxr MIB has no scalar enterprise CPU OID)
            "cpu": "1.3.6.1.2.1.25.3.3.1.2",
            # mtxrHealth (1.3.6.1.4.1.14988.1.1.3.*)
            "temp": "1.3.6.1.4.1.14988.1.1.3.10.0",
            "cpu_temp": "1.3.6.1.4.1.14988.1.1.3.11.0",
            "cpu_temp_legacy": "1.3.6.1.4.1.14988.1.1.3.6.0",
            "board_temp": "1.3.6.1.4.1.14988.1.1.3.7.0",
            "voltage": "1.3.6.1.4.1.14988.1.1.3.8.0",
            "active_fan": "1.3.6.1.4.1.14988.1.1.3.9.0",
            "power": "1.3.6.1.4.1.14988.1.1.3.12.0",
            "current_ma": "1.3.6.1.4.1.14988.1.1.3.13.0",
            "cpu_freq_mhz": "1.3.6.1.4.1.14988.1.1.3.14.0",
            "psu1_ok": "1.3.6.1.4.1.14988.1.1.3.15.0",
            "psu2_ok": "1.3.6.1.4.1.14988.1.1.3.16.0",
            "fan_speed_1": "1.3.6.1.4.1.14988.1.1.3.17.0",
            "fan_speed_2": "1.3.6.1.4.1.14988.1.1.3.18.0",
            # mtxrSystem (1.3.6.1.4.1.14988.1.1.7.*)
            "serial_number": "1.3.6.1.4.1.14988.1.1.7.3.0",
            "firmware_version": "1.3.6.1.4.1.14988.1.1.7.4.0",
            "board_name": "1.3.6.1.4.1.14988.1.1.7.9.0",
            # mtxrDHCP (1.3.6.1.4.1.14988.1.1.6.*)
            "dhcp_lease_count": "1.3.6.1.4.1.14988.1.1.6.1.0",
            # mtxrOpticalTable (1.3.6.1.4.1.14988.1.1.19.1.1.*)
            "optical_name": "1.3.6.1.4.1.14988.1.1.19.1.1.2",
            "optical_rx_loss": "1.3.6.1.4.1.14988.1.1.19.1.1.3",
            "optical_tx_fault": "1.3.6.1.4.1.14988.1.1.19.1.1.4",
            "optical_wavelength": "1.3.6.1.4.1.14988.1.1.19.1.1.5",
            "optical_temp": "1.3.6.1.4.1.14988.1.1.19.1.1.6",
            "optical_voltage": "1.3.6.1.4.1.14988.1.1.19.1.1.7",
            "optical_bias_ma": "1.3.6.1.4.1.14988.1.1.19.1.1.8",
            "optical_tx_power": "1.3.6.1.4.1.14988.1.1.19.1.1.9",
            "optical_rx_power": "1.3.6.1.4.1.14988.1.1.19.1.1.10",
            "optical_vendor": "1.3.6.1.4.1.14988.1.1.19.1.1.11",
            "optical_serial": "1.3.6.1.4.1.14988.1.1.19.1.1.12",
            "optical_present": "1.3.6.1.4.1.14988.1.1.19.1.1.13",
            # mtxrPOETable (1.3.6.1.4.1.14988.1.1.15.1.1.*)
            "poe_name": "1.3.6.1.4.1.14988.1.1.15.1.1.2",
            "poe_status": "1.3.6.1.4.1.14988.1.1.15.1.1.3",
            "poe_voltage": "1.3.6.1.4.1.14988.1.1.15.1.1.4",
            "poe_current_ma": "1.3.6.1.4.1.14988.1.1.15.1.1.5",
            "poe_power": "1.3.6.1.4.1.14988.1.1.15.1.1.6",
            # mtxrIpPoolTable (1.3.6.1.4.1.14988.1.1.23.1.1.*)
            "ip_pool_name": "1.3.6.1.4.1.14988.1.1.23.1.1.2",
            "ip_pool_total": "1.3.6.1.4.1.14988.1.1.23.1.1.3",
            "ip_pool_used": "1.3.6.1.4.1.14988.1.1.23.1.1.4",
            "ip_pool_available": "1.3.6.1.4.1.14988.1.1.23.1.1.5",
            # mtxrVrrpTable (1.3.6.1.4.1.14988.1.1.25.1.1.*)
            "vrrp_name": "1.3.6.1.4.1.14988.1.1.25.1.1.2",
            "vrrp_vrid": "1.3.6.1.4.1.14988.1.1.25.1.1.3",
            "vrrp_priority": "1.3.6.1.4.1.14988.1.1.25.1.1.4",
            "vrrp_state": "1.3.6.1.4.1.14988.1.1.25.1.1.5",
            # mtxrNetwatchTable (1.3.6.1.4.1.14988.1.1.26.1.1.*)
            "netwatch_name": "1.3.6.1.4.1.14988.1.1.26.1.1.2",
            "netwatch_host": "1.3.6.1.4.1.14988.1.1.26.1.1.3",
            "netwatch_status": "1.3.6.1.4.1.14988.1.1.26.1.1.5",
            "netwatch_loss_rate": "1.3.6.1.4.1.14988.1.1.26.1.1.12",
            "netwatch_rtt_avg": "1.3.6.1.4.1.14988.1.1.26.1.1.13",
            # mtxrNotifications (1.3.6.1.4.1.14988.1.1.9.0.*)
            "trap_generic": "1.3.6.1.4.1.14988.1.1.9.0.1",
            "trap_temperature_exception": "1.3.6.1.4.1.14988.1.1.9.0.2",
        },
        "api_ports": [8728, 8729, 443],
    },
    "cisco": {
        "key": "cisco",
        "vendor": "Cisco",
        "family": "switch",
        "support_tier": "verified",
        "support_note": "Verified RFC + Cisco enterprise switch/router telemetry.",
        "models": ["Catalyst 2960", "Catalyst 9300", "Nexus 9000", "ASR1000"],
        "sys_object_id_prefixes": ["1.3.6.1.4.1.9"],
        "adapter": "SwitchAdapter",
        "oids": {
            "cpu": "1.3.6.1.4.1.9.9.109.1.1.1.1.5",
            "mem_used": "1.3.6.1.4.1.9.9.48.1.1.1.5",
            "temp": "1.3.6.1.4.1.9.9.13.1.3.1.3",
        },
    },
    "arista": {
        "key": "arista",
        "vendor": "Arista",
        "family": "switch",
        "support_tier": "verified",
        "support_note": "Verified RFC + Arista EOS switch telemetry.",
        "models": ["7050X3", "7280R3"],
        "sys_object_id_prefixes": ["1.3.6.1.4.1.30065"],
        "adapter": "SwitchAdapter",
        "oids": {
            "cpu": "1.3.6.1.2.1.25.3.3.1.2",
            "temp": "1.3.6.1.2.1.99.1.1.1.4",
        },
    },
    "juniper": {
        "key": "juniper",
        "vendor": "Juniper",
        "family": "switch",
        "support_tier": "verified",
        "support_note": "Verified RFC + Juniper Junos switch/router telemetry.",
        "models": ["EX4300", "QFX5120", "MX204"],
        "sys_object_id_prefixes": ["1.3.6.1.4.1.2636"],
        "adapter": "SwitchAdapter",
        "oids": {
            "cpu": "1.3.6.1.4.1.2636.3.1.13.1.8",
            "mem": "1.3.6.1.4.1.2636.3.1.13.1.11",
            "temp": "1.3.6.1.4.1.2636.3.1.13.1.7",
        },
    },
}


def detect_vendor_profile(
    vendor: Optional[str] = None,
    device_type: Optional[str] = None,
    sys_object_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Resolve the best matching declarative vendor profile by explicit vendor string, sysObjectID prefix, or device_type."""
    v_norm = (vendor or "").strip().lower().replace("-", "").replace(" ", "")
    if "syro" in v_norm:
        return VENDOR_PROFILES["syrotech"]

    oid = (sys_object_id or "").strip().lstrip(".")
    if oid:
        # SyROtech enterprise tree (37950) uses SyrotechAdapter unless vendor explicitly says V-SOL
        if (oid == "1.3.6.1.4.1.37950" or oid.startswith("1.3.6.1.4.1.37950.")) and "vsol" not in v_norm:
            return VENDOR_PROFILES["syrotech"]
        # Longest-prefix match so Huawei/ZTE subtrees beat broad enterprise prefixes
        candidates: List[tuple[int, Dict[str, Any]]] = []
        for prof in VENDOR_PROFILES.values():
            for pfx in prof.get("sys_object_id_prefixes", []):
                if oid == pfx or oid.startswith(pfx + "."):
                    candidates.append((len(pfx), prof))
        if candidates:
            candidates.sort(key=lambda item: item[0], reverse=True)
            return candidates[0][1]

    for key, prof in VENDOR_PROFILES.items():
        if key in v_norm or prof["vendor"].lower().replace("-", "").replace(" ", "") in v_norm:
            return prof

    dt = (device_type or "").strip().lower()
    if "mikrotik" in dt or "ccr" in dt:
        return VENDOR_PROFILES["mikrotik"]
    if dt == "switch":
        return VENDOR_PROFILES["cisco"]
    return VENDOR_PROFILES["syrotech"]


def _normalize_vendor_token(value: Optional[str]) -> str:
    return (value or "").strip().lower().replace("-", "").replace(" ", "").replace("/", "")


def find_known_vendor_profile(
    vendor: Optional[str] = None,
    sys_object_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Return a matching declarative vendor profile without falling back to any default vendor."""
    v_norm = _normalize_vendor_token(vendor)
    oid = (sys_object_id or "").strip().lstrip(".")

    if oid:
        if (oid == "1.3.6.1.4.1.37950" or oid.startswith("1.3.6.1.4.1.37950.")) and "vsol" not in v_norm:
            return VENDOR_PROFILES["syrotech"]
        candidates: List[tuple[int, Dict[str, Any]]] = []
        for prof in VENDOR_PROFILES.values():
            for pfx in prof.get("sys_object_id_prefixes", []):
                if oid == pfx or oid.startswith(pfx + "."):
                    candidates.append((len(pfx), prof))
        if candidates:
            candidates.sort(key=lambda item: item[0], reverse=True)
            return candidates[0][1]

    if v_norm:
        if "syro" in v_norm:
            return VENDOR_PROFILES["syrotech"]
        if "vsol" in v_norm:
            return VENDOR_PROFILES["vsol"]
        if "zhone" in v_norm or "dzs" in v_norm:
            return VENDOR_PROFILES["zhone"]
        for key, prof in VENDOR_PROFILES.items():
            prof_norm = _normalize_vendor_token(prof["vendor"])
            if key in v_norm or (prof_norm and prof_norm in v_norm):
                return prof

    return None


def get_device_support_status(
    vendor: Optional[str] = None,
    device_type: Optional[str] = None,
    device_category: Optional[str] = None,
    sys_object_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Resolve Verified vs Beta support badge metadata for any network device."""
    dt = (device_type or "").strip().lower()
    dc = (device_category or "").strip().lower()
    v_norm = _normalize_vendor_token(vendor)

    standard_categories = {
        "switch", "router", "mikrotik_ccr", "core_router", "edge_router", "bras",
        "firewall", "fw", "utm", "ngfw", "vpn_concentrator",
        "wireless", "ap", "wifi", "ptp", "ptmp", "wlc", "radio",
        "ups", "pdu", "power", "power_ups",
        "server", "nas", "storage", "hypervisor", "esxi", "vm_host",
    }
    if dt in standard_categories or dc in standard_categories:
        return {
            "support_tier": "verified",
            "support_label": "Verified",
            "profile_key": "mikrotik" if ("mikrotik" in v_norm or "mikrotik" in dt or "ccr" in dt) else None,
        }

    matched_prof = find_known_vendor_profile(vendor=vendor, sys_object_id=sys_object_id)

    if matched_prof is not None:
        tier = matched_prof.get("support_tier", "beta")
        return {
            "support_tier": tier,
            "support_label": "Verified" if tier == "verified" else "Beta",
            "profile_key": matched_prof["key"],
        }

    return {
        "support_tier": "beta",
        "support_label": "Beta",
        "profile_key": None,
    }


def list_vendor_profiles() -> List[Dict[str, Any]]:
    """Return UI/API-friendly summary of supported declarative vendor profiles."""
    out = []
    for key, prof in VENDOR_PROFILES.items():
        tier = prof.get("support_tier", "beta")
        out.append({
            "key": key,
            "vendor": prof["vendor"],
            "family": prof["family"],
            "support_tier": tier,
            "support_label": "Verified" if tier == "verified" else "Beta",
            "support_note": prof.get("support_note", ""),
            "models": prof["models"],
            "adapter": prof["adapter"],
            "sys_object_id_prefixes": prof.get("sys_object_id_prefixes", []),
            "has_cli_provisioning": bool(prof.get("cli_onu_provision")),
        })
    return out
