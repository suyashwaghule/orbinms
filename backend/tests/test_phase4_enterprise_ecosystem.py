"""Phase 4 tests: Distributed Poller Leases, M2M API Keys, ITSM Signed Webhooks & Billing Disconnect, Synthetic Probes, LLDP Topology, SLA/P95 PDF, Branding, Preferences, Sandbox Demo."""

import hashlib
import hmac
import json
import socket
import struct
import threading
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import MagicMock

from app.monitoring.v2.sla_reports import compute_95th_percentile


def test_distributed_poller_lease_and_heartbeat(app, client, admin_headers):
    from app import db
    from app.models_network import NetworkDevice
    from app.monitoring.v2.distributed_lock import DistributedCoordinator

    with app.app_context():
        dev = NetworkDevice(name="Lease-Test-OLT", ip_address="192.0.2.50", vendor="SyROtech", device_type="olt")
        db.session.add(dev)
        db.session.commit()
        dev_id = dev.id

    coord_a = DistributedCoordinator(node_id="poller-alpha", redis_url="")
    coord_b = DistributedCoordinator(node_id="poller-beta", redis_url="")

    assert coord_a.acquire_device_lease(app, dev_id, ttl_seconds=60) is True
    assert coord_b.acquire_device_lease(app, dev_id, ttl_seconds=60) is False
    coord_a.release_device_lease(app, dev_id)
    assert coord_b.acquire_device_lease(app, dev_id, ttl_seconds=60) is True
    coord_b.release_device_lease(app, dev_id)

    hb = client.post(
        "/api/network/pollers/heartbeat",
        headers=admin_headers,
        json={"node_id": "poller-pop-west", "site_scope": "POP-WEST", "workers": 12, "region": "west"},
    )
    assert hb.status_code == 200, hb.get_json()
    assert hb.get_json()["poller"]["node_id"] == "poller-pop-west"

    plist = client.get("/api/network/pollers", headers=admin_headers)
    assert plist.status_code == 200
    assert any(p["node_id"] == "poller-pop-west" for p in plist.get_json()["pollers"])


def test_m2m_api_key_auth_itsm_webhooks_and_billing_disconnect(app, client, admin_headers):
    from app import db
    from app.models_network import NetworkDevice, OLTOnu
    from app.services_radius import CODE_DISCONNECT_ACK, CODE_DISCONNECT_REQUEST

    with app.app_context():
        olt = NetworkDevice(name="Billing-OLT", ip_address="192.0.2.60", vendor="Huawei", device_type="olt", site="POP-1", tenant_id="isp_north")
        db.session.add(olt)
        db.session.flush()
        onu = OLTOnu(olt_id=olt.id, onu_index=1, serial_number="HWTC77665544", customer_name="Late Payer", status="ONLINE")
        db.session.add(onu)
        db.session.commit()

    # 1. Create scoped M2M API Key
    kresp = client.post(
        "/api/network/api-keys",
        headers=admin_headers,
        json={"name": "Splynx Billing Trigger", "tenant_id": "isp_north", "allowed_sites": ["POP-1"], "scopes": ["network:read", "network:write"]},
    )
    assert kresp.status_code == 201, kresp.get_json()
    token = kresp.get_json()["plaintext_token"]
    key_id = kresp.get_json()["api_key"]["id"]
    assert token.startswith("orbi_live_")

    # Verify M2M X-API-Key works without any JWT cookie/header
    lco_resp = client.get("/api/network/lco/overview", headers={"X-API-Key": token})
    assert lco_resp.status_code == 200, lco_resp.get_json()
    assert lco_resp.get_json()["tenant_id"] == "isp_north"
    assert lco_resp.get_json()["total_onus"] >= 1

    # 2. Local HTTP receiver verifying signed HMAC ITSM webhook delivery
    received = []

    class _HookHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            ln = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(ln)
            received.append({
                "sig": self.headers.get("X-OrbiNMS-Signature"),
                "event": self.headers.get("X-OrbiNMS-Event"),
                "body": raw,
            })
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), _HookHandler)
    hport = httpd.server_address[1]
    t_http = threading.Thread(target=httpd.serve_forever, daemon=True)
    t_http.start()

    secret = "whsec_orbinms_test"
    try:
        wh = client.post(
            "/api/network/webhooks",
            headers=admin_headers,
            json={"name": "NOC PagerDuty", "connector_type": "pagerduty", "target_url": f"http://127.0.0.1:{hport}/hook", "secret_token": secret},
        )
        assert wh.status_code == 201, wh.get_json()
        wh_id = wh.get_json()["webhook"]["id"]

        t_resp = client.post(f"/api/network/webhooks/{wh_id}/test", headers=admin_headers, json={"title": "OLT Power Fault", "severity": "critical"})
        assert t_resp.status_code == 200, t_resp.get_json()
        assert len(received) == 1
        expected_sig = "sha256=" + hmac.new(secret.encode(), received[0]["body"], hashlib.sha256).hexdigest()
        assert received[0]["sig"] == expected_sig
        parsed = json.loads(received[0]["body"].decode("utf-8"))
        assert parsed["event_action"] == "trigger"
        assert parsed["payload"]["severity"] == "critical"
    finally:
        httpd.shutdown()
        httpd.server_close()

    # 3. Billing suspend webhook using X-API-Key -> real UDP RADIUS Disconnect-ACK + ONU marked SUSPENDED
    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp.bind(("127.0.0.1", 0))
    uport = udp.getsockname()[1]
    rad_secret = b"radbillsecret"

    def _serve_coa():
        pkt, addr = udp.recvfrom(4096)
        code, ident, _length = struct.unpack("!BBH", pkt[:4])
        req_auth = pkt[4:20]
        assert code == CODE_DISCONNECT_REQUEST
        hdr = struct.pack("!BBH", CODE_DISCONNECT_ACK, ident, 20)
        resp_auth = hashlib.md5(hdr + req_auth + rad_secret).digest()
        udp.sendto(hdr + resp_auth, addr)

    threading.Thread(target=_serve_coa, daemon=True).start()
    try:
        bill = client.post(
            "/api/network/webhooks/billing/event",
            headers={"X-API-Key": token},
            json={
                "event": "subscriber.suspended",
                "username": "late_cust_01",
                "onu_serial": "HWTC77665544",
                "coa_host": "127.0.0.1",
                "coa_port": uport,
                "radius_secret": rad_secret.decode("ascii"),
            },
        )
        assert bill.status_code == 200, bill.get_json()
        bdata = bill.get_json()
        assert "radius_disconnect:DISCONNECTED" in bdata["actions"]
        assert "onu_marked_suspended:HWTC77665544" in bdata["actions"]
    finally:
        udp.close()

    # Revoke API Key -> subsequent X-API-Key calls rejected (401/403)
    rev = client.delete(f"/api/network/api-keys/{key_id}", headers=admin_headers)
    assert rev.status_code == 200
    denied = client.get("/api/network/lco/overview", headers={"X-API-Key": token})
    assert denied.status_code in (401, 422)


def test_synthetic_probes_and_lldp_topology_discovery(app, client, admin_headers):
    from app import db
    from app.models_network import NetworkDevice
    from app.monitoring.v2.probes_and_topology import OID_LLDP_REM_PORT_DESC, OID_LLDP_REM_SYSNAME, discover_device_topology

    class _OkHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"healthy")

        def log_message(self, *args):
            pass

    srv = HTTPServer(("127.0.0.1", 0), _OkHandler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    try:
        http_p = client.post(
            "/api/network/probes",
            headers=admin_headers,
            json={"name": "Local API Probe", "probe_type": "http", "target": f"http://127.0.0.1:{port}/ping", "run_immediately": True},
        )
        assert http_p.status_code == 201, http_p.get_json()
        assert http_p.get_json()["probe"]["last_status"] == "UP"

        tcp_p = client.post(
            "/api/network/probes",
            headers=admin_headers,
            json={"name": "Local TCP Probe", "probe_type": "tcp", "target": f"127.0.0.1:{port}", "run_immediately": True},
        )
        assert tcp_p.status_code == 201
        assert tcp_p.get_json()["probe"]["last_status"] == "UP"

        dns_p = client.post(
            "/api/network/probes",
            headers=admin_headers,
            json={"name": "Local DNS", "probe_type": "dns", "target": "localhost", "run_immediately": True},
        )
        assert dns_p.status_code == 201
        assert dns_p.get_json()["probe"]["last_status"] == "UP"
    finally:
        srv.shutdown()
        srv.server_close()

    with app.app_context():
        core = NetworkDevice(name="CORE-RTR-LLDP", ip_address="192.0.2.70", vendor="MikroTik", device_type="router")
        edge = NetworkDevice(name="EDGE-SW-LLDP", ip_address="192.0.2.71", vendor="Arista", device_type="switch")
        db.session.add_all([core, edge])
        db.session.commit()

        mock_snmp = MagicMock()
        mock_snmp.walk.side_effect = lambda ip, base_oid, **kw: {
            OID_LLDP_REM_SYSNAME: [(f"{OID_LLDP_REM_SYSNAME}.0.1.1", "EDGE-SW-LLDP")],
            OID_LLDP_REM_PORT_DESC: [(f"{OID_LLDP_REM_PORT_DESC}.0.1.1", "Ethernet1")],
        }.get(base_oid, [])
        links = discover_device_topology(core, snmp_client=mock_snmp, commit=True)
        assert len(links) == 1
        assert links[0]["target_device_id"] == edge.id

    topo = client.get("/api/network/topology", headers=admin_headers)
    assert topo.status_code == 200
    assert any(l["target_sysname"] == "EDGE-SW-LLDP" for l in topo.get_json()["links"])


def test_sla_95th_pct_pdf_branding_preferences_and_demo_seed(app, client, admin_headers):
    from app import db
    from app.models_network import InterfaceMetricHistory, MaintenanceWindow, NetworkDevice, OLTDowntimeLog

    assert compute_95th_percentile([10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120, 130, 140, 150, 160, 170, 180, 190, 999]) == 190.0

    # Seed sandbox demo topology & verify SLA + P95 + PDF
    seed_resp = client.post("/api/network/demo/seed", headers=admin_headers)
    assert seed_resp.status_code == 200
    assert seed_resp.get_json()["seeded"] is True

    now = datetime.utcnow()
    with app.app_context():
        olt = NetworkDevice.query.filter_by(name="DEMO-OLT-HUAWEI-01").first()
        # Add maintenance window overlapping a 60m downtime -> should be excused from SLA breach
        db.session.add(MaintenanceWindow(
            device_id=olt.id,
            title="Planned Upgrade",
            start_time=now - timedelta(hours=3),
            end_time=now - timedelta(hours=1),
            is_active=True,
        ))
        db.session.add(OLTDowntimeLog(
            olt_id=olt.id,
            started_at=now - timedelta(hours=2, minutes=30),
            resolved_at=now - timedelta(hours=1, minutes=30),
            duration_seconds=3600,
            status="resolved",
        ))
        db.session.add(InterfaceMetricHistory(device_id=olt.id, if_index=1, rx_rate_mbps=310.0, tx_rate_mbps=750.0, created_at=now))
        db.session.commit()
        olt_id = olt.id

    # Update branding + user locale preferences
    br = client.put("/api/network/branding", headers=admin_headers, json={"org_name": "Acme Fiber NOC", "support_email": "sla@acme.test"})
    assert br.status_code == 200
    assert br.get_json()["branding"]["org_name"] == "Acme Fiber NOC"

    pref = client.put("/api/auth/preferences", headers=admin_headers, json={"timezone": "America/New_York", "locale": "en-GB"})
    assert pref.status_code == 200
    assert pref.get_json()["timezone"] == "America/New_York"

    bad_pref = client.put("/api/auth/preferences", headers=admin_headers, json={"timezone": "Mars/Olympus"})
    assert bad_pref.status_code == 400

    sla = client.get("/api/network/sla/summary?days=30", headers=admin_headers)
    assert sla.status_code == 200
    sdata = sla.get_json()
    demo_row = next(d for d in sdata["devices"] if d["device_id"] == olt_id)
    assert demo_row["maintenance_excused_min"] >= 59.0
    assert demo_row["p95_billable_mbps"] == 750.0

    pdf_resp = client.get("/api/network/sla/report.pdf?days=30", headers=admin_headers)
    assert pdf_resp.status_code == 200
    assert pdf_resp.mimetype == "application/pdf"
    assert pdf_resp.data.startswith(b"%PDF-1.")
