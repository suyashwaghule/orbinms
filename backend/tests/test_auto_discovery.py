"""Unit and Integration Tests for OrbiNMS Automatic Network Discovery & Topology Engine."""

from unittest.mock import patch

from app import db
from app.models_network import NetworkDevice, OLTCredential, TopologyLink
from app.modules.auto_discovery.device_identifier import classify_device
from app.modules.auto_discovery.device_synchronizer import import_discovered_device
from app.modules.auto_discovery.discovery_scheduler import discovery_scheduler
from app.modules.auto_discovery.discovery_tasks import launch_discovery_job
from app.modules.auto_discovery.discovery_utils import (
    extract_candidate_subnets_from_routes,
    parse_target_specifications,
    verify_authorized_scope,
)
from app.modules.auto_discovery.models import DiscoveredDevice, DiscoveryCredential, DiscoveryJob
from app.modules.auto_discovery.topology_builder import correlate_and_build_topology, get_cytoscape_topology
from app.modules.auto_discovery.vendor_detector import detect_vendor
from app.monitoring.v2.snmp_client import SNMPClient, SNMPv3Config


class _FakeSNMPClient:
    """Deterministic multi-device SNMP simulator for MikroTik, Huawei OLT, ZTE OLT, Switches & Neighbors."""

    def __init__(self, devices):
        self.devices = devices

    def get_single(self, ip_address, community=None, oid='', port=161, timeout=None, retries=None, v3_config=None):
        host = self.devices.get(ip_address)
        if not host:
            return False, oid, None, 0.0
        if host.get('timeout'):
            return False, oid, None, 0.0
        scalars = host.get('scalars', {})
        val = scalars.get(oid)
        if val is not None:
            return True, oid, val, 2.5
        return False, oid, None, 0.0

    def get_multiple(self, ip_address, community=None, oids=None, port=161, timeout=None, retries=None, v3_config=None):
        host = self.devices.get(ip_address)
        if not host or host.get('timeout'):
            return {}
        scalars = host.get('scalars', {})
        return {o: scalars[o] for o in (oids or []) if o in scalars}

    def bulk_walk(self, ip_address, community=None, base_oid='', port=161, timeout=None, retries=None, max_rows=2000, v3_config=None):
        host = self.devices.get(ip_address)
        if not host or host.get('timeout'):
            return []
        walks = host.get('walks', {})
        prefix = base_oid + '.'
        return sorted([(k, v) for k, v in walks.items() if k.startswith(prefix) or k == base_oid])


def _sim_devices():
    return {
        '10.10.1.1': {
            'scalars': {
                '1.3.6.1.2.1.1.1.0': 'RouterOS CCR1036-8G-2S+',
                '1.3.6.1.2.1.1.2.0': '1.3.6.1.4.1.14988.1',
                '1.3.6.1.2.1.1.5.0': 'CORE-CCR-01',
                '1.3.6.1.2.1.1.3.0': 8640000,
                '1.3.6.1.2.1.4.1.0': 1,  # ipForwarding=1
            },
            'walks': {
                '1.3.6.1.2.1.31.1.1.1.1.1': 'sfp-sfpplus1',
                '1.3.6.1.2.1.2.2.1.2.1': 'sfp-sfpplus1',
                '1.3.6.1.2.1.2.2.1.6.1': '4c:5e:0c:11:22:33',
                '1.3.6.1.2.1.2.2.1.7.1': '1',
                '1.3.6.1.2.1.2.2.1.8.1': '1',
                '1.3.6.1.2.1.31.1.1.1.15.1': 10000,
                # LLDP neighbor -> Cisco Switch
                '1.0.8802.1.1.2.1.3.7.1.3.1': 'sfp-sfpplus1',
                '1.0.8802.1.1.2.1.4.1.1.9.100.1.1': 'DIST-SW-01',
                '1.0.8802.1.1.2.1.4.1.1.5.100.1.1': '00:1a:a1:aa:bb:cc',
                '1.0.8802.1.1.2.1.4.1.1.8.100.1.1': 'GigabitEthernet1/0/24',
                '1.0.8802.1.1.2.1.4.2.1.4.100.1.1.1.4.10.10.1.2': 1,
                # ARP entry -> ZTE OLT (inferred L3)
                '1.3.6.1.2.1.4.22.1.2.1.10.10.1.4': '00:19:c6:44:55:66',
                '1.3.6.1.2.1.4.22.1.4.1.10.10.1.4': '3',
                # Routing table -> connected private subnet 10.20.0.0/24 & default 0.0.0.0
                '1.3.6.1.2.1.4.21.1.1.0.0.0.0': '0.0.0.0',
                '1.3.6.1.2.1.4.21.1.11.0.0.0.0': '0.0.0.0',
                '1.3.6.1.2.1.4.21.1.8.0.0.0.0': '4',
                '1.3.6.1.2.1.4.21.1.1.10.20.0.0': '10.20.0.0',
                '1.3.6.1.2.1.4.21.1.11.10.20.0.0': '255.255.255.0',
                '1.3.6.1.2.1.4.21.1.8.10.20.0.0': '3',
            },
        },
        '10.10.1.2': {
            'scalars': {
                '1.3.6.1.2.1.1.1.0': 'Cisco IOS Software, C2960X Software',
                '1.3.6.1.2.1.1.2.0': '1.3.6.1.4.1.9.1.1208',
                '1.3.6.1.2.1.1.5.0': 'DIST-SW-01',
                '1.3.6.1.2.1.17.1.1.0': '00:1a:a1:aa:bb:cc',
            },
            'walks': {
                '1.3.6.1.2.1.31.1.1.1.1.10': 'GigabitEthernet1/0/1',
                '1.3.6.1.2.1.2.2.1.2.10': 'GigabitEthernet1/0/1',
                '1.3.6.1.2.1.2.2.1.6.10': '00:1a:a1:aa:bb:cc',
                '1.3.6.1.2.1.2.2.1.8.10': '1',
                # CDP neighbor -> Huawei OLT
                '1.3.6.1.4.1.9.9.23.1.2.1.1.6.10.1': 'HW-OLT-01',
                '1.3.6.1.4.1.9.9.23.1.2.1.1.7.10.1': 'GE0/1/0',
                '1.3.6.1.4.1.9.9.23.1.2.1.1.4.10.1': '10.10.1.3',
                '1.3.6.1.4.1.9.9.23.1.2.1.1.9.10.1': '00000008',
                # BRIDGE-MIB FDB mapping switch port 10 -> ZTE OLT MAC
                '1.3.6.1.2.1.17.1.4.1.2.10': 10,
                '1.3.6.1.2.1.17.7.1.2.2.1.2.100.0.25.198.68.85.102': 10,
            },
        },
        '10.10.1.3': {
            'scalars': {
                '1.3.6.1.2.1.1.1.0': 'Huawei SmartAX MA5800-X7 GPON OLT',
                '1.3.6.1.2.1.1.2.0': '1.3.6.1.4.1.2011.2.170',
                '1.3.6.1.2.1.1.5.0': 'HW-OLT-01',
            },
            'walks': {
                '1.3.6.1.2.1.2.2.1.2.1': 'GPON 0/1/0',
                '1.3.6.1.2.1.2.2.1.6.1': '00:e0:fc:77:88:99',
                '1.3.6.1.2.1.2.2.1.8.1': '1',
            },
        },
        '10.10.1.4': {
            'scalars': {
                '1.3.6.1.2.1.1.1.0': 'ZTE ZXA10 C320 OLT',
                '1.3.6.1.2.1.1.2.0': '1.3.6.1.4.1.3902.1012',
                '1.3.6.1.2.1.1.5.0': 'ZTE-OLT-01',
            },
            'walks': {
                '1.3.6.1.2.1.2.2.1.2.1': 'gpon-olt_1/1/1',
                '1.3.6.1.2.1.2.2.1.6.1': '00:19:c6:44:55:66',
                '1.3.6.1.2.1.2.2.1.8.1': '1',
            },
        },
        '10.10.1.5': {
            'timeout': True,  # Reachable by ping/TCP, SNMP times out -> Unknown Device
        },
    }


def test_vendor_detection_and_oui_guard():
    # Multi-vendor coverage
    assert detect_vendor('1.3.6.1.4.1.14988.1', 'RouterOS CCR1036-8G-2S+')['vendor'] == 'MikroTik'
    assert detect_vendor('1.3.6.1.4.1.2011.2.170', 'Huawei SmartAX MA5800-X7')['vendor'] == 'Huawei'
    assert detect_vendor('1.3.6.1.4.1.3902.1012', 'ZTE ZXA10 C320')['vendor'] == 'ZTE'
    assert detect_vendor('1.3.6.1.4.1.5875.800', 'FiberHome AN5516-06')['vendor'] == 'FiberHome'
    assert detect_vendor('1.3.6.1.4.1.37950.1', 'V-SOL V1600G1-B')['vendor'] == 'VSOL'
    assert detect_vendor('1.3.6.1.4.1.11863.6', 'TP-Link JetStream TL-SG3428')['vendor'] == 'TP-Link'
    assert detect_vendor('1.3.6.1.4.1.41112.1', 'Ubiquiti EdgeRouter ER-8')['vendor'] == 'Ubiquiti'
    assert detect_vendor('1.3.6.1.4.1.2636.1', 'Juniper Networks EX4300-48T Junos')['vendor'] == 'Juniper'
    assert detect_vendor('1.3.6.1.4.1.6527.1', 'Nokia 7360 ISAM FX-8')['vendor'] == 'Nokia'

    # Rule: MAC OUI alone MUST NOT classify vendor or invent confidence >= 0.30
    oui_only = detect_vendor(sys_object_id='', sys_descr='', mac_address='00:0C:42:11:22:33')
    assert oui_only['vendor'] == 'Unknown'
    cls_unknown = classify_device(oui_only, sys_descr='', sys_object_id='')
    assert cls_unknown['device_type'] == 'Unknown Device'


def test_target_parser_and_scope_security():
    ips, norm = parse_target_specifications('192.168.10.1-192.168.10.4, 10.0.0.0/30')
    assert ips == ['192.168.10.1', '192.168.10.2', '192.168.10.3', '192.168.10.4', '10.0.0.1', '10.0.0.2']
    assert len(norm) == 2

    ok, blocked = verify_authorized_scope(['192.168.1.5', '10.0.0.1'], [])
    assert ok and blocked == []

    ok_pub, blocked_pub = verify_authorized_scope(['8.8.8.8'], [])
    assert not ok_pub and blocked_pub == ['8.8.8.8']

    # Controlled route expansion blocks default route 0.0.0.0 and external public networks
    cands = extract_candidate_subnets_from_routes(
        [
            {'dest': '0.0.0.0', 'mask': '0.0.0.0', 'next_hop': '1.2.3.4'},
            {'dest': '8.8.8.0', 'mask': '255.255.255.0', 'next_hop': '1.2.3.4'},
            {'dest': '10.20.0.0', 'mask': '255.255.255.0', 'next_hop': '10.10.1.1'},
        ],
        authorized_cidrs=['10.0.0.0/8'],
        already_known_cidrs=['10.10.1.0/24'],
    )
    assert len(cands) == 1
    assert cands[0]['cidr'] == '10.20.0.0/24'
    assert cands[0]['authorized'] is True


def test_snmpv3_usm_context_builder():
    v3 = SNMPv3Config(
        username='nocv3',
        auth_key='authSecret123',
        auth_protocol='SHA256',
        priv_key='privSecret123',
        priv_protocol='AES128',
        security_level='authPriv',
    )
    engine, user_data, target, ctx = SNMPClient._build_v3_context('10.10.1.1', 161, 2.0, 1, v3)
    try:
        assert str(user_data.userName) == 'nocv3'
        assert target is not None and ctx is not None
    finally:
        engine.closeDispatcher()
        v3.wipe_credentials()
        assert v3.auth_key is None and v3.priv_key is None


def test_full_e2e_discovery_topology_and_sync(app, client, admin_headers):
    # 1. Store encrypted SNMPv2c and SNMPv3 credentials via API & confirm secrets never leak
    r_c2 = client.post('/api/auto-discovery/credentials', headers=admin_headers, json={
        'name': 'ISP-v2c', 'snmp_version': 'v2c', 'community': 'super-secret-comm', 'is_default': True
    })
    assert r_c2.status_code == 201
    assert 'super-secret-comm' not in r_c2.get_data(as_text=True)

    r_c3 = client.post('/api/auto-discovery/credentials', headers=admin_headers, json={
        'name': 'Core-v3', 'snmp_version': 'v3', 'v3_username': 'orbi_v3',
        'v3_sec_level': 'authPriv', 'v3_auth_proto': 'SHA256', 'v3_auth_password': 'AuthPassword99',
        'v3_priv_proto': 'AES128', 'v3_priv_password': 'PrivPassword99',
    })
    assert r_c3.status_code == 201
    raw_c3 = r_c3.get_data(as_text=True)
    assert 'AuthPassword99' not in raw_c3 and 'PrivPassword99' not in raw_c3

    # Reject arbitrary public internet scan
    r_bad = client.post('/api/auto-discovery/start', headers=admin_headers, json={'targets': '8.8.8.8'})
    assert r_bad.status_code == 403

    fake_snmp = _FakeSNMPClient(_sim_devices())
    with app.app_context():
        job = DiscoveryJob(name='Lab Sweep', snmp_version='v2c', timeout_sec=1.0, retries=0, max_concurrency=4, auto_expand_subnets=True)
        job.targets = ['10.10.1.1-10.10.1.5']
        db.session.add(job)
        db.session.commit()
        jid = job.id

    with patch('app.modules.auto_discovery.discovery_controller.scan_ip_list') as mock_scan:
        mock_scan.return_value = {
            f'10.10.1.{i}': {
                'ip_address': f'10.10.1.{i}', 'reachable': True,
                'availability': 'ONLINE', 'latency_ms': 1.2, 'method': 'ICMP',
            }
            for i in range(1, 6)
        }
        res = launch_discovery_job(app, jid, run_sync=True, snmp_client=fake_snmp)
        assert res['status'] == 'COMPLETED'
        assert res['snmp_responsive'] == 4  # 1..4 responded, .5 timed out

    # Re-run same subnet -> verify deduplication (still 5 DiscoveredDevices, zero duplicates)
    with app.app_context():
        job2 = DiscoveryJob(name='Lab Sweep 2', snmp_version='v2c', timeout_sec=1.0, retries=0, max_concurrency=4)
        job2.targets = ['10.10.1.1-10.10.1.5']
        db.session.add(job2)
        db.session.commit()
        jid2 = job2.id

    with patch('app.modules.auto_discovery.discovery_controller.scan_ip_list') as mock_scan2:
        mock_scan2.return_value = {
            f'10.10.1.{i}': {
                'ip_address': f'10.10.1.{i}', 'reachable': True,
                'availability': 'ONLINE', 'latency_ms': 1.0, 'method': 'ICMP',
            }
            for i in range(1, 6)
        }
        launch_discovery_job(app, jid2, run_sync=True, snmp_client=fake_snmp)

    # Verify discovered devices, classifications, unknown timeout device
    r_devs = client.get('/api/auto-discovery/devices?per_page=20', headers=admin_headers)
    assert r_devs.status_code == 200
    devs = {d['ip_address']: d for d in r_devs.get_json()['devices']}
    assert len(devs) == 5
    assert devs['10.10.1.1']['vendor'] == 'MikroTik' and devs['10.10.1.1']['device_type'] == 'Router'
    assert devs['10.10.1.2']['vendor'] == 'Cisco' and devs['10.10.1.2']['device_type'] == 'Switch'
    assert devs['10.10.1.3']['vendor'] == 'Huawei' and devs['10.10.1.3']['device_type'] == 'OLT'
    assert devs['10.10.1.4']['vendor'] == 'ZTE' and devs['10.10.1.4']['device_type'] == 'OLT'
    assert devs['10.10.1.5']['device_type'] == 'Unknown Device'

    # Verify LLDP, CDP, Bridge MIB & ARP relationships and Confirmed vs Inferred links
    r_topo = client.get('/api/auto-discovery/topology', headers=admin_headers)
    assert r_topo.status_code == 200
    topo = r_topo.get_json()
    protos = {e['data']['protocol']: e['data'] for e in topo['edges']}
    assert 'LLDP' in protos and protos['LLDP']['is_confirmed'] is True
    assert 'CDP' in protos and protos['CDP']['is_confirmed'] is True
    assert 'BRIDGE_MIB' in protos
    assert 'ARP' in protos and protos['ARP']['is_confirmed'] is False

    # Verify connected subnet expansion captured 10.20.0.0/24 from MikroTik routing table
    r_subs = client.get('/api/auto-discovery/subnets', headers=admin_headers)
    cidrs = {s['cidr'] for s in r_subs.get_json()['subnets']}
    assert '10.20.0.0/24' in cidrs

    # Import into NetworkDevice monitoring & prevent duplicates if imported twice
    hw_id = devs['10.10.1.3']['id']
    r_imp1 = client.post(f'/api/auto-discovery/devices/{hw_id}/import', headers=admin_headers, json={'is_monitored': True})
    assert r_imp1.status_code == 200
    assert r_imp1.get_json()['already_existed'] is False

    r_imp2 = client.post(f'/api/auto-discovery/devices/{hw_id}/import', headers=admin_headers, json={'is_monitored': True})
    assert r_imp2.status_code == 200
    assert r_imp2.get_json()['already_existed'] is True

    # Recover interrupted job state
    with app.app_context():
        stale_job = DiscoveryJob(name='Crash Test', snmp_version='v2c', status='RUNNING', current_phase='IP_SCAN')
        stale_job.targets = ['10.10.1.1']
        db.session.add(stale_job)
        db.session.commit()
        sj_id = stale_job.id
    recovered = discovery_scheduler.recover_interrupted_jobs(app)
    assert recovered >= 1
    r_sj = client.get(f'/api/auto-discovery/jobs/{sj_id}', headers=admin_headers)
    assert r_sj.get_json()['job']['status'] == 'INTERRUPTED'

    # Verify core existing OrbiNMS endpoints remain healthy
    assert client.get('/api/healthz').status_code == 200
    assert client.get('/api/network/topology', headers=admin_headers).status_code == 200


def test_ignore_restore_and_reinclude_on_rescan(app, client, admin_headers):
    """Ignored IPs can be listed via IGNORED/include_ignored, manually restored, or re-included by a scan."""
    with app.app_context():
        dev = DiscoveredDevice(
            ip_address='10.50.0.10',
            hostname='EDGE-SW-10',
            scope_key='global',
            vendor='Cisco',
            device_type='Switch',
            snmp_status='RESPONSIVE',
            availability='ONLINE',
            discovery_method='ICMP+SNMPV2C',
            import_status='NEW',
            ignored=False,
        )
        db.session.add(dev)
        db.session.commit()
        dev_id = dev.id

    # Ignore device
    r_ign = client.post(f'/api/auto-discovery/devices/{dev_id}/ignore', headers=admin_headers, json={'ignored': True})
    assert r_ign.status_code == 200
    assert r_ign.get_json()['device']['ignored'] is True
    assert r_ign.get_json()['device']['import_status'] == 'IGNORED'

    # Hidden from default list, visible via import_status=IGNORED and counted in overview
    assert client.get('/api/auto-discovery/devices', headers=admin_headers).get_json()['pagination']['total'] == 0
    r_ign_list = client.get('/api/auto-discovery/devices?import_status=IGNORED', headers=admin_headers)
    assert r_ign_list.status_code == 200
    assert r_ign_list.get_json()['pagination']['total'] == 1
    assert r_ign_list.get_json()['devices'][0]['ip_address'] == '10.50.0.10'
    r_ov = client.get('/api/auto-discovery/overview', headers=admin_headers)
    assert r_ov.get_json()['overview']['ignored_devices'] == 1

    # Normal scan keeps persistent ignore
    with app.app_context():
        job_keep = DiscoveryJob(name='Keep Ignored Scan', snmp_version='v2c', timeout_sec=1.0, retries=0, max_concurrency=2)
        job_keep.targets = ['10.50.0.10']
        db.session.add(job_keep)
        db.session.commit()
        jid_keep = job_keep.id

    fake_snmp = _FakeSNMPClient({'10.50.0.10': {'scalars': {'1.3.6.1.2.1.1.5.0': 'EDGE-SW-10'}}})
    with patch('app.modules.auto_discovery.discovery_controller.scan_ip_list') as mock_scan:
        mock_scan.return_value = {'10.50.0.10': {'ip_address': '10.50.0.10', 'reachable': True, 'availability': 'ONLINE', 'latency_ms': 1.0, 'method': 'ICMP'}}
        launch_discovery_job(app, jid_keep, run_sync=True, snmp_client=fake_snmp)
    assert client.get('/api/auto-discovery/devices', headers=admin_headers).get_json()['pagination']['total'] == 0

    # Scan with reinclude_ignored=True restores the IP automatically
    with app.app_context():
        job_reinc = DiscoveryJob(
            name='Reinclude Scan',
            snmp_version='v2c',
            timeout_sec=1.0,
            retries=0,
            max_concurrency=2,
            auto_import_policy_json='{"reinclude_ignored": true}',
        )
        job_reinc.targets = ['10.50.0.10']
        db.session.add(job_reinc)
        db.session.commit()
        jid_reinc = job_reinc.id

    with patch('app.modules.auto_discovery.discovery_controller.scan_ip_list') as mock_scan2:
        mock_scan2.return_value = {'10.50.0.10': {'ip_address': '10.50.0.10', 'reachable': True, 'availability': 'ONLINE', 'latency_ms': 1.0, 'method': 'ICMP'}}
        launch_discovery_job(app, jid_reinc, run_sync=True, snmp_client=fake_snmp)
    r_vis = client.get('/api/auto-discovery/devices', headers=admin_headers).get_json()
    assert r_vis['pagination']['total'] == 1
    assert r_vis['devices'][0]['ignored'] is False
    assert r_vis['devices'][0]['import_status'] == 'NEW'

    # Manual restore endpoint also works
    client.post(f'/api/auto-discovery/devices/{dev_id}/ignore', headers=admin_headers, json={'ignored': True})
    r_rest = client.post(f'/api/auto-discovery/devices/{dev_id}/ignore', headers=admin_headers, json={'ignored': False})
    assert r_rest.status_code == 200
    assert r_rest.get_json()['device']['ignored'] is False
    assert r_rest.get_json()['device']['import_status'] == 'NEW'


def test_snmp_probe_fallbacks_monitored_creds_and_gevent_dispatch(app):
    """Verify SyROtech/sysUpTime fallback, partial scalar fallback, monitored device cred fallback, and gevent threadpool dispatch."""
    from types import SimpleNamespace
    from app.modules.auto_discovery.discovery_controller import (
        _load_monitored_fallback_profiles,
        _probe_single_host_full,
    )
    from app.modules.auto_discovery.snmp_discovery import probe_and_collect_snmp_device
    from app.monitoring.v2.snmp_client import _run_async

    # 1. SyROtech enterprise OID & batch-rejection fallback
    class _PartialOltSNMP:
        def __init__(self):
            self.last_error = ''

        def get_single(self, ip, community=None, oid='', **_kw):
            if community != 'space':
                self.last_error = f'Timeout on {ip}:161'
                return False, oid, None, 0.0
            vals = {
                '1.3.6.1.4.1.37950.1.1.5.10.12.5.11.0': 'V1600G0',
                '1.3.6.1.2.1.1.1.0': 'VSOL GPON OLT V1600G0',
                '1.3.6.1.2.1.1.5.0': 'DHAYRI-OLT-66',
                '1.3.6.1.2.1.1.3.0': 420000,
            }
            if oid in vals:
                return True, oid, vals[oid], 5.2
            return False, oid, None, 0.0

        def get_multiple(self, *_a, **_kw):
            # Simulate embedded agent returning noSuchName when ipForwarding is in batch
            return {}

        def bulk_walk(self, *_a, **_kw):
            return []

    snmp_res = probe_and_collect_snmp_device(
        _PartialOltSNMP(),
        '103.153.167.66',
        credential_profiles=[{'credential_id': 1, 'snmp_version': 'v2c', 'port': 161, 'community': 'space', 'v3_config': None, 'secrets': ['space']}],
        collect_interfaces=False,
    )
    assert snmp_res['snmp_ok'] is True
    assert snmp_res['sys_name'] == 'DHAYRI-OLT-66'
    assert 'V1600G0' in snmp_res['sys_descr']

    # 2. Failure includes redacted diagnostic error in evidence
    fail_res = _probe_single_host_full(
        _PartialOltSNMP(),
        '103.153.167.66',
        {'ip_address': '103.153.167.66', 'reachable': True, 'availability': 'ONLINE', 'method': 'ICMP'},
        [{'credential_id': 9, 'snmp_version': 'v2c', 'port': 161, 'community': 'wrongsecret', 'v3_config': None, 'secrets': ['wrongsecret']}],
        {'icmp', 'snmp'},
        timeout_sec=1.0,
        retries=0,
    )
    assert fail_res['snmp_data']['snmp_ok'] is False
    assert any(e.get('signal') == 'snmp_error' for e in fail_res['class_info']['evidence'])

    # 3. Monitored NetworkDevice credential fallback resolves host SNMP
    with app.app_context():
        mon_olt = NetworkDevice(
            name='Dhayri OLT 66',
            ip_address='103.153.167.66',
            device_type='gpon_olt',
            vendor='SyROtech',
            snmp_community='space',
            snmp_port=161,
        )
        db.session.add(mon_olt)
        db.session.commit()
        fb_map = _load_monitored_fallback_profiles(['103.153.167.66'])
        assert len(fb_map['103.153.167.66']) == 1
        assert fb_map['103.153.167.66'][0]['community'] == 'space'

    ok_res = _probe_single_host_full(
        _PartialOltSNMP(),
        '103.153.167.66',
        {'ip_address': '103.153.167.66', 'reachable': True, 'availability': 'ONLINE', 'method': 'ICMP'},
        [{'credential_id': 9, 'snmp_version': 'v2c', 'port': 161, 'community': 'wrongsecret', 'v3_config': None, 'secrets': ['wrongsecret']}],
        {'icmp', 'snmp'},
        timeout_sec=1.0,
        retries=0,
        extra_profiles=fb_map['103.153.167.66'],
    )
    assert ok_res['snmp_data']['snmp_ok'] is True
    assert ok_res['vendor_info']['vendor'] == 'VSOL'

    # 4. Gevent monkey-patched dispatch uses gevent hub threadpool cleanly
    async def _ping_coro():
        return 'ok-from-threadpool'

    spawned = []
    fake_tpool = SimpleNamespace(spawn=lambda fn, *a: spawned.append((fn, a)) or SimpleNamespace(get=lambda: fn(*a)))
    fake_gevent = SimpleNamespace(get_hub=lambda: SimpleNamespace(threadpool=fake_tpool))
    fake_gm = SimpleNamespace(is_module_patched=lambda mod: mod == 'socket')
    with patch.dict('sys.modules', {'gevent': fake_gevent, 'gevent.monkey': fake_gm}):
        assert _run_async(_ping_coro()) == 'ok-from-threadpool'
        assert len(spawned) == 1


def test_topology_includes_all_monitored_devices_and_uplinks(app, client, admin_headers):
    """Verify GET /api/auto-discovery/topology?include_monitored=true merges NetworkDevice rows and parent uplinks."""
    with app.app_context():
        core_rtr = NetworkDevice(
            name='CORE-EDGE-RTR',
            ip_address='172.16.10.1',
            device_type='router',
            device_category='router',
            vendor='MikroTik',
            status='ONLINE',
        )
        db.session.add(core_rtr)
        db.session.flush()

        edge_cam = NetworkDevice(
            name='NOC-CAM-01',
            ip_address='172.16.10.64',
            device_type='ip_camera',
            device_category='other',
            vendor='Hikvision',
            parent_device_id=core_rtr.id,
            status='ONLINE',
        )
        db.session.add(edge_cam)
        db.session.commit()

    resp = client.get('/api/auto-discovery/topology?include_monitored=true', headers=admin_headers)
    assert resp.status_code == 200
    data = resp.get_json()
    labels = {n['data']['label']: n['data'] for n in data['nodes']}
    assert 'CORE-EDGE-RTR' in labels
    assert labels['CORE-EDGE-RTR']['device_type'] == 'Router'
    assert 'NOC-CAM-01' in labels
    assert labels['NOC-CAM-01']['device_type'] == 'IP Camera'
    assert any(e['data']['protocol'] == 'UPLINK' for e in data['edges'])


def test_typed_monitor_with_credentials_and_unmonitor_flow(app, client, admin_headers):
    """Verify guided Monitor modal backend contract (device type + credentials) and Unmonitor cleanup."""
    with app.app_context():
        disc_unk = DiscoveredDevice(
            ip_address='103.153.167.221',
            hostname='103.153.167.221',
            vendor='Unknown',
            model='Unknown',
            device_type='Unknown Device',
            availability='ONLINE',
            snmp_status='UNREACHABLE',
            discovery_method='ICMP',
            import_status='NEW',
        )
        disc_olt = DiscoveredDevice(
            ip_address='10.50.0.10',
            hostname='OLT-LAB-10',
            vendor='SyROtech',
            model='SY-GPON-16OLT',
            device_type='OLT',
            availability='ONLINE',
            snmp_status='RESPONSIVE',
            discovery_method='SNMP',
            import_status='NEW',
        )
        db.session.add_all([disc_unk, disc_olt])
        db.session.commit()
        unk_id = disc_unk.id
        olt_disc_id = disc_olt.id

    # 1. Monitor OLT with explicit device_type + SNMPv2c + RW + CLI credentials
    r_mon_olt = client.post(
        f'/api/auto-discovery/devices/{olt_disc_id}/import',
        headers=admin_headers,
        json={
            'is_monitored': True,
            'monitoring_interval': 30,
            'device_config': {
                'name': 'Lab-Core-OLT',
                'device_type': 'OLT',
                'vendor': 'SyROtech',
                'model': 'SY-GPON-16OLT',
                'site': 'POP-A',
                'snmp_version': 'v2c',
                'snmp_community': 'ro_olt_secret',
                'snmp_rw_community': 'rw_olt_secret',
                'write_privilege_enabled': True,
                'snmp_port': 161,
                'management_port': 8080,
                'discovery_protocol': 'SNMP',
                'ssh_port': 2222,
                'ssh_username': 'oltadmin',
                'ssh_password': 'CliSecretPassword',
            },
        },
    )
    assert r_mon_olt.status_code == 200
    j_olt = r_mon_olt.get_json()
    assert j_olt['device_type'] == 'olt'
    assert j_olt['portal_url'] == 'olt-details.html'
    mon_olt_id = j_olt['monitoring_device_id']

    with app.app_context():
        dev = db.session.get(NetworkDevice, mon_olt_id)
        assert dev is not None
        assert dev.device_type == 'olt'
        assert dev.snmp_community == 'ro_olt_secret'
        assert dev.snmp_rw_community == 'rw_olt_secret'
        assert dev.write_privilege_enabled is True
        assert dev.ssh_username == 'oltadmin'
        assert dev.ssh_password == 'CliSecretPassword'
        assert dev.management_port == 8080
        cred = OLTCredential.query.filter_by(olt_id=dev.id).first()
        assert cred is not None and cred.community == 'ro_olt_secret' and cred.rw_community == 'rw_olt_secret'

    # 2. Classify and monitor an ICMP-only Unknown Device as a Server without requiring SNMP
    r_mon_srv = client.post(
        f'/api/auto-discovery/devices/{unk_id}/import',
        headers=admin_headers,
        json={
            'is_monitored': True,
            'device_config': {
                'name': 'Edge-Radius-221',
                'device_type': 'Server',
                'vendor': 'Dell',
                'role': 'RADIUS Server',
                'os_platform': 'Ubuntu 24.04',
                'auth_mode': 'icmp_only',
                'discovery_protocol': 'ICMP',
                'ssh_port': 22,
                'ssh_username': 'ops',
                'ssh_password': 'ServerSshPassword',
            },
        },
    )
    assert r_mon_srv.status_code == 200
    j_srv = r_mon_srv.get_json()
    assert j_srv['device_type'] == 'server'
    assert j_srv['portal_url'] == 'servers.html'
    mon_srv_id = j_srv['monitoring_device_id']

    with app.app_context():
        srv_dev = db.session.get(NetworkDevice, mon_srv_id)
        assert srv_dev.discovery_protocol == 'ICMP'
        assert srv_dev.role == 'RADIUS Server'
        disc_row = db.session.get(DiscoveredDevice, unk_id)
        assert disc_row.device_type == 'Server'
        assert disc_row.monitoring_device_id == mon_srv_id

    # 3. Unmonitor mistakenly added device -> deletes NetworkDevice & resets DiscoveredDevice back to NEW
    r_unmon = client.post(
        f'/api/auto-discovery/devices/{unk_id}/unmonitor',
        headers=admin_headers,
        json={'remove_device': True},
    )
    assert r_unmon.status_code == 200
    j_unmon = r_unmon.get_json()
    assert j_unmon['removed_device_id'] == mon_srv_id
    assert j_unmon['import_status'] == 'NEW'

    with app.app_context():
        assert db.session.get(NetworkDevice, mon_srv_id) is None
        assert OLTCredential.query.filter_by(olt_id=mon_srv_id).first() is None
        disc_row = db.session.get(DiscoveredDevice, unk_id)
        assert disc_row.monitoring_device_id is None
        assert disc_row.import_status == 'NEW'

    # 4. Also verify DELETE /devices/<id>/monitor alias unmonitors OLT cleanly
    r_del = client.delete(f'/api/auto-discovery/devices/{olt_disc_id}/monitor', headers=admin_headers)
    assert r_del.status_code == 200
    with app.app_context():
        assert db.session.get(NetworkDevice, mon_olt_id) is None
        assert db.session.get(DiscoveredDevice, olt_disc_id).monitoring_device_id is None

