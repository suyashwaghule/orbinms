"""Network device CRUD, IPAM, GIS, and Notification tests with mocked probes."""

import pytest


@pytest.fixture(autouse=True)
def mock_snmp_probes(monkeypatch):
    """Avoid real network timeouts during API CRUD tests."""
    from app.monitoring.v2.snmp_client import SNMPClient
    from app.monitoring.v2.collector import Collector

    monkeypatch.setattr(
        SNMPClient,
        'test_full_connectivity',
        classmethod(lambda cls, ip, **kw: {
            'ip_address': ip,
            'icmp_online': True,
            'icmp_latency_ms': 2.5,
            'snmp_online': False,
            'snmp_latency_ms': 0.0,
            'summary_status': 'PING_UNAVAILABLE',
            'message': 'Mocked probe',
        }),
    )
    monkeypatch.setattr(
        SNMPClient,
        'ping',
        staticmethod(lambda ip, timeout_ms=2000: (True, 1.8, None)),
    )
    monkeypatch.setattr(
        Collector,
        'discover_device',
        classmethod(lambda cls, app_obj, dev_id: {'status': 'SKIPPED'}),
    )


def test_olt_crud_and_noc_endpoints(client, admin_headers):
    create_resp = client.post('/api/network/olts', headers=admin_headers, json={
        'name': 'Core-OLT-01',
        'ip_address': '192.0.2.20',
        'vendor': 'SyROtech',
        'model': 'SY-GPON-8OLT',
        'snmp_community': 'public',
        'snmp_port': 161,
    })
    assert create_resp.status_code in (200, 201), create_resp.get_json()
    olt = create_resp.get_json()
    olt_id = olt['id']

    list_resp = client.get('/api/network/olts', headers=admin_headers)
    assert list_resp.status_code == 200
    assert any(item['id'] == olt_id for item in list_resp.get_json()['items'])

    assert client.get('/api/network/noc/summary', headers=admin_headers).status_code == 200
    assert client.get('/api/network/stats', headers=admin_headers).status_code == 200
    assert client.get('/api/network/monitoring/worker-status', headers=admin_headers).status_code == 200

    del_resp = client.delete(f'/api/network/olts/{olt_id}', headers=admin_headers)
    assert del_resp.status_code == 200


def test_ipam_pool_subpool_and_allocation_flow(client, admin_headers):
    pool_resp = client.post('/api/network/ipam/pools', headers=admin_headers, json={
        'name': 'Core Static Block',
        'cidr': '198.51.100.0/24',
        'gateway': '198.51.100.1',
        'pool_type': 'public',
        'description': 'Test static pool',
    })
    assert pool_resp.status_code == 201, pool_resp.get_json()
    pool_id = pool_resp.get_json()['id']

    sub_resp = client.post('/api/network/ipam/sub-pools', headers=admin_headers, json={
        'pool_id': pool_id,
        'name': 'Customer Block A',
        'cidr': '198.51.100.0/29',
        'purpose': 'Customer Broadband',
    })
    assert sub_resp.status_code == 201, sub_resp.get_json()
    sub_id = sub_resp.get_json()['id']

    assign_resp = client.post(f'/api/network/ipam/sub-pools/{sub_id}/assign-ip', headers=admin_headers, json={
        'ip_address': '198.51.100.2',
        'assigned_to': 'Acme Fiber Client',
        'device_type': 'Customer',
        'ccr_name': 'CCR-01',
        'description': 'Static WAN assignment',
    })
    assert assign_resp.status_code in (200, 201), assign_resp.get_json()

    ips_resp = client.get(f'/api/network/ipam/sub-pools/{sub_id}/ips', headers=admin_headers)
    assert ips_resp.status_code == 200
    ips_data = ips_resp.get_json()
    assigned_entry = next(i for i in ips_data['ips'] if i['ip_address'] == '198.51.100.2')
    assert assigned_entry['status'] == 'active'

    allocs_resp = client.get('/api/network/ipam/allocations', headers=admin_headers)
    assert allocs_resp.status_code == 200
    allocs = allocs_resp.get_json()
    alloc_id = next(a['id'] for a in allocs if a['ip_address'] == '198.51.100.2')

    rel_resp = client.post(f'/api/network/ipam/allocations/{alloc_id}/release', headers=admin_headers)
    assert rel_resp.status_code == 200


def test_gis_junction_route_and_notifications(client, admin_headers):
    junc_resp = client.post('/api/network/gis/fiber-junctions', headers=admin_headers, json={
        'name': 'Baner Joint Closure 1',
        'junction_type': 'JOINT_CLOSURE',
        'latitude': 18.5590,
        'longitude': 73.7868,
        'capacity_ports': 12,
    })
    assert junc_resp.status_code == 201, junc_resp.get_json()
    junc_id = junc_resp.get_json()['junction']['id']

    route_resp = client.post('/api/network/gis/fiber-routes', headers=admin_headers, json={
        'name': 'Main Trunk A',
        'start_junction_id': junc_id,
        'cable_type': '24F',
        'path_coordinates': [[18.5590, 73.7868], [18.5610, 73.7900]],
    })
    assert route_resp.status_code == 201, route_resp.get_json()

    assert client.get('/api/network/gis/summary', headers=admin_headers).status_code == 200
    assert client.get('/api/network/gis/fiber-junctions', headers=admin_headers).status_code == 200
    assert client.get('/api/network/gis/fiber-routes', headers=admin_headers).status_code == 200

    # Cloud services & notifications endpoints
    seed_svc = client.post('/api/network/services/seed-defaults', headers=admin_headers)
    assert seed_svc.status_code in (200, 201)
    assert client.get('/api/notifications/rules', headers=admin_headers).status_code == 200
    assert client.get('/api/notifications/directory', headers=admin_headers).status_code == 200
    assert client.get('/api/notifications/tags', headers=admin_headers).status_code == 200
    assert client.get('/api/notifications/in-app/unread-count', headers=admin_headers).status_code == 200
