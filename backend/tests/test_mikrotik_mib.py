"""Unit and integration tests for MIKROTIK-MIB (1.3.6.1.4.1.14988) monitoring support."""

from unittest.mock import MagicMock


def test_mikrotik_mib_oid_accuracy():
    from app.monitoring.v2.trap_receiver import TRAP_OID_CATALOG
    from app.monitoring.v2.vendors.generic import GENERIC_OIDS
    from app.monitoring.v2.vendors.profiles import VENDOR_PROFILES
    from app.monitoring.v2.vendors.switch_fingerprint import VENDOR_PRIVATE_OIDS

    # Optical Tx/Rx OIDs must match mtxrOpticalTable (.9 = TxPower, .10 = RxPower)
    mt_fp = VENDOR_PRIVATE_OIDS["mikrotik"]
    assert mt_fp["sfp_tx_power"] == "1.3.6.1.4.1.14988.1.1.19.1.1.9"
    assert mt_fp["sfp_rx_power"] == "1.3.6.1.4.1.14988.1.1.19.1.1.10"

    # CPU load must use HOST-RESOURCES-MIB hrProcessorLoad, not mtxrWlApIndex (.14988.1.1.1.3.1.1)
    hr_cpu = "1.3.6.1.2.1.25.3.3.1.2"
    assert mt_fp["cpu_util"] == hr_cpu
    assert GENERIC_OIDS["mikrotik_cpu"] == hr_cpu
    assert VENDOR_PROFILES["mikrotik"]["oids"]["cpu"] == hr_cpu

    # Notifications from mtxrTraps (1.3.6.1.4.1.14988.1.1.9.0.*)
    assert TRAP_OID_CATALOG["1.3.6.1.4.1.14988.1.1.9.0.1"] == ("mtxrTrap", "warning")
    assert TRAP_OID_CATALOG["1.3.6.1.4.1.14988.1.1.9.0.2"] == ("mtxrTemperatureException", "critical")


def test_mikrotik_adapter_snmp_mib_decoding():
    from app.models_network import NetworkDevice
    from app.monitoring.v2.vendors.profile_adapter import MikroTikRouterOSAdapter
    from app.monitoring.v2.vendors.profiles import VENDOR_PROFILES

    oids = VENDOR_PROFILES["mikrotik"]["oids"]

    scalar_values = {
        # MIB-II scalars
        "1.3.6.1.2.1.1.1.0": "RouterOS CCR2116-12G-4S+",
        "1.3.6.1.2.1.1.5.0": "CCR2116-Core",
        "1.3.6.1.2.1.1.3.0": 8640000,  # 86400s in centiseconds
        # mtxrSystem
        oids["board_name"]: "CCR2116-12G-4S+",
        oids["serial_number"]: "HFA091234ABC",
        oids["firmware_version"]: "7.16.2",
        # mtxrHealth
        oids["temp"]: 465,        # 46.5 C (d-1)
        oids["cpu_temp"]: 520,    # 52.0 C (d-1)
        oids["board_temp"]: 410,  # 41.0 C (d-1)
        oids["voltage"]: 243,     # 24.3 V (d-1)
        oids["power"]: 325,       # 32.5 W (d-1)
        oids["current_ma"]: 1337,
        oids["cpu_freq_mhz"]: 2000,
        oids["active_fan"]: "main",
        oids["fan_speed_1"]: 4200,
        oids["fan_speed_2"]: 4150,
        oids["psu1_ok"]: 1,
        oids["psu2_ok"]: 1,
        # mtxrDHCP
        oids["dhcp_lease_count"]: 148,
    }

    walk_values = {
        "1.3.6.1.2.1.25.3.3.1.2": [
            ("1.3.6.1.2.1.25.3.3.1.2.1", 12),
            ("1.3.6.1.2.1.25.3.3.1.2.2", 18),
        ],
        # Physical RAM in hrStorageTable
        "1.3.6.1.2.1.25.2.3.1.3": [("1.3.6.1.2.1.25.2.3.1.3.65536", "main memory")],
        "1.3.6.1.2.1.25.2.3.1.2": [("1.3.6.1.2.1.25.2.3.1.2.65536", "1.3.6.1.2.1.25.2.1.2")],
        "1.3.6.1.2.1.25.2.3.1.5": [("1.3.6.1.2.1.25.2.3.1.5.65536", 1000)],
        "1.3.6.1.2.1.25.2.3.1.6": [("1.3.6.1.2.1.25.2.3.1.6.65536", 250)],
        # mtxrOpticalTable
        oids["optical_name"]: [(f"{oids['optical_name']}.17", "sfp-sfpplus1")],
        oids["optical_present"]: [(f"{oids['optical_present']}.17", 1)],
        oids["optical_rx_loss"]: [(f"{oids['optical_rx_loss']}.17", 0)],
        oids["optical_tx_fault"]: [(f"{oids['optical_tx_fault']}.17", 0)],
        oids["optical_wavelength"]: [(f"{oids['optical_wavelength']}.17", 131000)],   # 1310.0 nm
        oids["optical_temp"]: [(f"{oids['optical_temp']}.17", 38)],
        oids["optical_voltage"]: [(f"{oids['optical_voltage']}.17", 3312)],          # 3.312 V
        oids["optical_bias_ma"]: [(f"{oids['optical_bias_ma']}.17", 22)],
        oids["optical_tx_power"]: [(f"{oids['optical_tx_power']}.17", -2450)],       # -2.45 dBm
        oids["optical_rx_power"]: [(f"{oids['optical_rx_power']}.17", -18500)],      # -18.5 dBm
        oids["optical_vendor"]: [(f"{oids['optical_vendor']}.17", "MikroTik")],
        oids["optical_serial"]: [(f"{oids['optical_serial']}.17", "MT123456")],
        # mtxrPOETable
        oids["poe_name"]: [(f"{oids['poe_name']}.5", "ether5")],
        oids["poe_status"]: [(f"{oids['poe_status']}.5", 3)],        # poweredOn
        oids["poe_voltage"]: [(f"{oids['poe_voltage']}.5", 482)],     # 48.2 V
        oids["poe_current_ma"]: [(f"{oids['poe_current_ma']}.5", 210)],
        oids["poe_power"]: [(f"{oids['poe_power']}.5", 101)],         # 10.1 W
        # mtxrIpPoolTable
        oids["ip_pool_name"]: [(f"{oids['ip_pool_name']}.1", "pppoe-pool")],
        oids["ip_pool_total"]: [(f"{oids['ip_pool_total']}.1", 1022)],
        oids["ip_pool_used"]: [(f"{oids['ip_pool_used']}.1", 511)],
        oids["ip_pool_available"]: [(f"{oids['ip_pool_available']}.1", 511)],
        # mtxrVrrpTable
        oids["vrrp_name"]: [(f"{oids['vrrp_name']}.30", "vrrp-wan")],
        oids["vrrp_vrid"]: [(f"{oids['vrrp_vrid']}.30", 10)],
        oids["vrrp_priority"]: [(f"{oids['vrrp_priority']}.30", 200)],
        oids["vrrp_state"]: [(f"{oids['vrrp_state']}.30", 1)],       # master
        # mtxrNetwatchTable
        oids["netwatch_name"]: [(f"{oids['netwatch_name']}.1", "upstream-gw")],
        oids["netwatch_host"]: [(f"{oids['netwatch_host']}.1", "8.8.8.8")],
        oids["netwatch_status"]: [(f"{oids['netwatch_status']}.1", 2)],  # up
        oids["netwatch_loss_rate"]: [(f"{oids['netwatch_loss_rate']}.1", 0)],
        oids["netwatch_rtt_avg"]: [(f"{oids['netwatch_rtt_avg']}.1", 14)],
    }

    mock_snmp = MagicMock()
    mock_snmp.get.side_effect = lambda ip, community=None, oids=None, **kw: (
        (True, oids, scalar_values[oids], None) if oids in scalar_values else (False, oids, None, "noSuchObject")
    )
    mock_snmp.walk.side_effect = lambda ip, community=None, base_oid=None, **kw: walk_values.get(base_oid, [])
    mock_snmp.test_connection.return_value = {"is_online": True, "snmp_online": True}

    dev = NetworkDevice(name="CCR2116-Core", ip_address="192.0.2.50", vendor="MikroTik", device_type="mikrotik_ccr")
    adapter = MikroTikRouterOSAdapter(dev, snmp_client=mock_snmp)
    # Bypass binary RouterOS API socket timeout so SNMP MIB path runs deterministically
    adapter.query_routeros_resources = lambda: None

    diag = adapter.get_diagnostics()
    assert diag["system"]["model"] == "CCR2116-12G-4S+"
    assert diag["system"]["serial_number"] == "HFA091234ABC"
    assert diag["system"]["firmware_version"] == "7.16.2"

    health = diag["health"]
    assert health["cpu_usage"] == 15.0
    assert health["memory_usage"] == 25.0
    assert health["temperature"] == 46.5
    assert health["cpu_temperature"] == 52.0
    assert health["board_temperature"] == 41.0
    assert health["voltage"] == 24.3
    assert health["power_watts"] == 32.5
    assert health["fan_speed_1_rpm"] == 4200
    assert health["psu1_ok"] is True
    assert health["source"] == "mikrotik_mib_snmp"

    sfps = diag["sfp_transceivers"]
    assert len(sfps) == 1
    assert sfps[0]["name"] == "sfp-sfpplus1"
    assert sfps[0]["tx_power_dbm"] == -2.45
    assert sfps[0]["rx_power_dbm"] == -18.5
    assert sfps[0]["wavelength_nm"] == 1310.0
    assert sfps[0]["supply_voltage_v"] == 3.312
    assert sfps[0]["rx_loss"] is False

    poe = diag["poe_ports"]
    assert len(poe) == 1
    assert poe[0]["status"] == "poweredOn"
    assert poe[0]["voltage_v"] == 48.2
    assert poe[0]["power_watts"] == 10.1

    mib_tel = diag["mib_telemetry"]
    assert mib_tel["dhcp_lease_count"] == 148
    assert mib_tel["ip_pools"][0]["utilization_pct"] == 50.0
    assert mib_tel["vrrp"][0]["state"] == "master"
    assert mib_tel["netwatch"][0]["status"] == "up"


def test_mikrotik_trap_receiver_and_diagnostics_endpoint(app, client, admin_headers, monkeypatch):
    from app import db
    from app.models_network import NetworkDevice, OLTAlarm, SNMPTrapEvent
    from app.monitoring.v2.trap_receiver import SNMPTrapReceiver

    with app.app_context():
        router = NetworkDevice(
            name="CCR-Trap-Test",
            ip_address="192.0.2.77",
            vendor="MikroTik",
            device_type="mikrotik_ccr",
            status="ONLINE",
        )
        db.session.add(router)
        db.session.commit()
        router_id = router.id

    receiver = SNMPTrapReceiver()
    receiver._app = app
    snmp_eng = MagicMock()
    snmp_eng.observer.getExecutionContext.return_value = {
        "transportAddress": ("192.0.2.77", 1620),
        "securityName": "public",
    }
    var_binds = [
        ("1.3.6.1.2.1.1.3.0", "12345"),
        ("1.3.6.1.6.3.1.1.4.1.0", "1.3.6.1.4.1.14988.1.1.9.0.2"),
    ]
    receiver._on_trap_callback(snmp_eng, None, None, None, var_binds, None)

    with app.app_context():
        ev = SNMPTrapEvent.query.filter_by(device_id=router_id).first()
        assert ev is not None
        assert ev.trap_name == "mtxrTemperatureException"
        assert ev.severity == "critical"

        alarm = OLTAlarm.query.filter_by(olt_id=router_id, alarm_type="TRAP_MIKROTIK_OVERHEAT").first()
        assert alarm is not None
        assert alarm.severity == "critical"
        assert alarm.is_resolved is False

    from app.monitoring.v2.vendors.profile_adapter import MikroTikRouterOSAdapter

    monkeypatch.setattr(
        MikroTikRouterOSAdapter,
        "get_diagnostics",
        lambda self: {"system": {"board_name": "CCR2116-12G-4S+"}, "health": {"voltage": 24.1}, "sfp_transceivers": [], "poe_ports": [], "mib_telemetry": {}},
    )
    resp = client.get(f"/api/network/mikrotik-ccr/{router_id}/diagnostics", headers=admin_headers)
    assert resp.status_code == 200
    payload = resp.get_json()
    assert payload["success"] is True
    assert payload["diagnostics"]["system"]["board_name"] == "CCR2116-12G-4S+"
    assert payload["diagnostics"]["health"]["voltage"] == 24.1
