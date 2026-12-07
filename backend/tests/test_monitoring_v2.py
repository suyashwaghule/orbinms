"""Unit tests for Monitoring V2 (SNMP helpers, adapters, StateEngine, Collector, Storage)."""

from unittest.mock import MagicMock

from app import db
from app.models_network import NetworkDevice, OLTAlarm
from app.monitoring.v2.collector import Collector
from app.monitoring.v2.snmp_client import clean_gpon_serial, decode_telecom_string
from app.monitoring.v2.state_engine import StateEngine
from app.monitoring.v2.storage import Storage
from app.monitoring.v2.vendors.switch import SwitchAdapter


def test_snmp_string_and_serial_decoders():
    assert clean_gpon_serial('HWTC-1234ABCD') == 'HWTC1234ABCD'
    assert clean_gpon_serial('5359524F11223344') == 'SYRO11223344'
    assert decode_telecom_string('4f7262694e4d53') == 'OrbiNMS'
    assert decode_telecom_string('Core-OLT-1') == 'Core-OLT-1'


def test_switch_adapter_get_system_info_mocked():
    device = NetworkDevice(
        name='Dist-Switch-01',
        ip_address='192.0.2.50',
        device_type='switch',
        vendor='Cisco',
        model='Catalyst 2960',
        snmp_community='public',
        snmp_port=161,
    )
    mock_snmp = MagicMock()
    mock_snmp.check_connectivity.return_value = (True, 3.0)

    def fake_get(ip, community, oid, port=161):
        if oid == '1.3.6.1.2.1.1.2.0':
            return (True, 2.0, '1.3.6.1.4.1.9.1.1208', None)
        if oid == '1.3.6.1.2.1.1.1.0':
            return (True, 2.0, 'Cisco IOS Software, C2960 Software', None)
        if oid == '1.3.6.1.2.1.1.5.0':
            return (True, 2.0, 'Dist-Switch-01', None)
        if oid == '1.3.6.1.2.1.1.3.0':
            return (True, 2.0, 360000, None)  # 3600 seconds
        return (False, 0.0, None, 'noSuchObject')

    mock_snmp.get.side_effect = fake_get

    adapter = SwitchAdapter(device, snmp_client=mock_snmp)
    info = adapter.get_system_info()
    assert info['sys_name'] == 'Dist-Switch-01'
    assert info['uptime_seconds'] == 3600


def test_state_engine_olt_hysteresis_and_alarm_lifecycle(app):
    with app.app_context():
        olt = NetworkDevice(
            name='Test-OLT-Hyst',
            ip_address='192.0.2.60',
            device_type='olt',
            status='ONLINE',
            is_monitored=True,
        )
        db.session.add(olt)
        db.session.commit()

        offline_reach = {'icmp_online': False, 'snmp_online': False, 'message': 'timeout'}
        # Failures 1 and 2 stay ONLINE (3-failure hysteresis)
        s1, ch1 = StateEngine.evaluate_olt_state(olt, offline_reach, db.session)
        assert (s1, ch1) == ('ONLINE', False)
        s2, ch2 = StateEngine.evaluate_olt_state(olt, offline_reach, db.session)
        assert (s2, ch2) == ('ONLINE', False)

        # Failure 3 transitions to OFFLINE and opens OLT_OFFLINE alarm
        s3, ch3 = StateEngine.evaluate_olt_state(olt, offline_reach, db.session)
        assert (s3, ch3) == ('OFFLINE', True)
        db.session.commit()

        active_alarm = OLTAlarm.query.filter_by(olt_id=olt.id, alarm_type='OLT_OFFLINE', is_resolved=False).first()
        assert active_alarm is not None

        online_reach = {'icmp_online': True, 'snmp_online': True, 'icmp_latency_ms': 4.2, 'message': 'ok'}
        # Recovery requires 2 consecutive successes
        r1, rc1 = StateEngine.evaluate_olt_state(olt, online_reach, db.session)
        assert (r1, rc1) == ('OFFLINE', False)
        r2, rc2 = StateEngine.evaluate_olt_state(olt, online_reach, db.session)
        assert (r2, rc2) == ('ONLINE', True)
        db.session.commit()

        still_active = OLTAlarm.query.filter_by(olt_id=olt.id, alarm_type='OLT_OFFLINE', is_resolved=False).first()
        assert still_active is None


def test_collector_and_storage_availability_mocked(app):
    with app.app_context():
        srv = NetworkDevice(
            name='Radius-Srv-01',
            ip_address='192.0.2.70',
            device_type='server',
            status='UNKNOWN',
            is_monitored=True,
        )
        db.session.add(srv)
        db.session.commit()
        srv_id = srv.id

    mock_snmp = MagicMock()
    mock_snmp.ping.return_value = (True, 1.5, None)
    reach = Collector.poll_availability(app, srv_id, snmp_client=mock_snmp)
    assert reach['is_online'] is True
    assert reach['status'] == 'ONLINE'
    assert reach['new_status'] == 'ONLINE'

    with app.app_context():
        srv_db = db.session.get(NetworkDevice, srv_id)
        assert srv_db.status == 'ONLINE'

    # Direct Storage transition from UNKNOWN -> ONLINE returns changed=True
    with app.app_context():
        srv2 = NetworkDevice(
            name='Radius-Srv-02',
            ip_address='192.0.2.71',
            device_type='server',
            status='UNKNOWN',
            is_monitored=True,
        )
        db.session.add(srv2)
        db.session.commit()
        srv2_id = srv2.id

    new_status, changed = Storage.save_availability(app, srv2_id, {'icmp_online': True, 'is_online': True, 'latency_ms': 2.0})
    assert new_status == 'ONLINE'
    assert changed is True
