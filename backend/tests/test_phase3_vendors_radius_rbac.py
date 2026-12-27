"""Phase 3 tests: Multi-vendor adapters, RouterOS binary API, FreeRADIUS SQL + UDP CoA, Zero-Touch ONU provisioning, Multi-Tenant RBAC, Global Search, and Workbench."""

import hashlib
import io
import os
import socket
import struct
import tempfile
import threading
from unittest.mock import MagicMock, patch

from sqlalchemy import create_engine, text


def test_multivendor_detection_and_declarative_adapter():
    from app.models_network import NetworkDevice
    from app.monitoring.v2.vendors import (
        DeclarativeOltAdapter,
        MikroTikRouterOSAdapter,
        SwitchAdapter,
        SyrotechAdapter,
        detect_vendor_profile,
        get_vendor_adapter,
    )

    assert detect_vendor_profile(sys_object_id="1.3.6.1.4.1.2011.2.133.1")["key"] == "huawei"
    assert detect_vendor_profile(sys_object_id="1.3.6.1.4.1.3902.1082.10")["key"] == "zte"
    assert detect_vendor_profile(vendor="BDCOM")["key"] == "bdcom"
    assert detect_vendor_profile(vendor="VSOL")["key"] == "vsol"
    assert detect_vendor_profile(vendor="C-Data")["key"] == "cdata"

    hw_dev = NetworkDevice(name="HW-OLT", ip_address="192.0.2.101", vendor="Huawei", device_type="olt")
    assert isinstance(get_vendor_adapter(hw_dev), DeclarativeOltAdapter)

    sy_dev = NetworkDevice(name="SY-OLT", ip_address="192.0.2.102", vendor="SyROtech", device_type="olt")
    assert isinstance(get_vendor_adapter(sy_dev), SyrotechAdapter)

    vsol_dev = NetworkDevice(
        name="VSOL-V1600G0",
        ip_address="192.0.2.105",
        vendor="V-SOL",
        device_type="olt",
        capabilities={"sys_object_id": "1.3.6.1.4.1.37950.1.1.5.10.14.1"},
    )
    assert isinstance(get_vendor_adapter(vsol_dev), SyrotechAdapter)
    assert "V1600G0" in detect_vendor_profile(vendor="V-SOL")["models"]

    mik_dev = NetworkDevice(name="CCR-01", ip_address="192.0.2.103", vendor="MikroTik", device_type="mikrotik_ccr")
    assert isinstance(get_vendor_adapter(mik_dev), MikroTikRouterOSAdapter)

    sw_dev = NetworkDevice(name="Arista-Core", ip_address="192.0.2.104", vendor="Arista", device_type="switch")
    assert isinstance(get_vendor_adapter(sw_dev), SwitchAdapter)

    # Verify DeclarativeOltAdapter parses Huawei ONUs & optical telemetry from SNMP walk
    mock_snmp = MagicMock()
    mock_snmp.walk.side_effect = lambda ip, base_oid, **kw: {
        "1.3.6.1.4.1.2011.6.128.1.1.2.43.1.3": [("1.3.6.1.4.1.2011.6.128.1.1.2.43.1.3.1.1", "HWTC11223344")],
        "1.3.6.1.4.1.2011.6.128.1.1.2.46.1.15": [("1.3.6.1.4.1.2011.6.128.1.1.2.46.1.15.1.1", 1)],
        "1.3.6.1.4.1.2011.6.128.1.1.2.51.1.4": [("1.3.6.1.4.1.2011.6.128.1.1.2.51.1.4.1.1", -1950)],
        "1.3.6.1.4.1.2011.6.128.1.1.2.51.1.6": [("1.3.6.1.4.1.2011.6.128.1.1.2.51.1.6.1.1", 220)],
    }.get(base_oid, [])
    hw_adapter = get_vendor_adapter(hw_dev, snmp_client=mock_snmp)
    onus = hw_adapter.discover_onus()
    assert len(onus) == 1
    assert onus[0]["serial_number"] == "HWTC11223344"
    assert onus[0]["status"] == "ONLINE"
    opt = hw_adapter.get_optical_metrics()
    assert opt[0]["rx_power_dbm"] == -19.5
    assert opt[0]["tx_power_dbm"] == 2.2


def test_v1600g0_vsol_syrotech_walk_compatibility():
    from app.models_network import NetworkDevice
    from app.monitoring.v2.vendors import SyrotechAdapter, get_vendor_adapter

    vsol_dev = NetworkDevice(
        name="OLT-V1600G0",
        ip_address="192.0.2.166",
        vendor="V-SOL",
        device_type="olt",
        capabilities={"sys_object_id": "1.3.6.1.4.1.37950.1.1.5.10.14.1"},
    )
    walk_data = {
        "1.3.6.1.4.1.37950.1.1.6.1.1.1.1.5": [
            ("1.3.6.1.4.1.37950.1.1.6.1.1.1.1.5.1.1", 6),
            ("1.3.6.1.4.1.37950.1.1.6.1.1.1.1.5.1.3", 3),
        ],
        "1.3.6.1.4.1.37950.1.1.6.1.1.2.1.5": [
            ("1.3.6.1.4.1.37950.1.1.6.1.1.2.1.5.1.1", "GPON0091D810"),
            ("1.3.6.1.4.1.37950.1.1.6.1.1.2.1.5.1.3", "GPON00063ED0"),
        ],
        "1.3.6.1.4.1.37950.1.1.6.1.1.2.1.6": [
            ("1.3.6.1.4.1.37950.1.1.6.1.1.2.1.6.1.1", "unknown"),
            ("1.3.6.1.4.1.37950.1.1.6.1.1.2.1.6.1.3", "V422"),
        ],
        "1.3.6.1.4.1.37950.1.1.6.1.1.4.1.24": [
            ("1.3.6.1.4.1.37950.1.1.6.1.1.4.1.24.1.1", "Sub_Offline"),
            ("1.3.6.1.4.1.37950.1.1.6.1.1.4.1.24.1.3", "Sub_Online"),
        ],
        "1.3.6.1.4.1.37950.1.1.6.1.1.3.1.7": [
            ("1.3.6.1.4.1.37950.1.1.6.1.1.3.1.7.1.1", "N/A"),
            ("1.3.6.1.4.1.37950.1.1.6.1.1.3.1.7.1.3", "-20.706(dBm)"),
        ],
        "1.3.6.1.4.1.37950.1.1.6.1.1.3.1.6": [
            ("1.3.6.1.4.1.37950.1.1.6.1.1.3.1.6.1.1", "N/A"),
            ("1.3.6.1.4.1.37950.1.1.6.1.1.3.1.6.1.3", "2.122(dBm)"),
        ],
        "1.3.6.1.4.1.37950.1.1.6.1.1.12.1.3": [
            ("1.3.6.1.4.1.37950.1.1.6.1.1.12.1.3.1.1", 0),
            ("1.3.6.1.4.1.37950.1.1.6.1.1.12.1.3.1.3", 802),
        ],
    }
    mock_snmp = MagicMock()
    mock_snmp.walk.side_effect = lambda _ip, _comm, oid, **_kw: walk_data.get(oid, [])
    mock_snmp.bulk_walk.side_effect = lambda _ip, _comm, oid, **_kw: walk_data.get(oid, [])
    mock_snmp.get.side_effect = lambda _ip, _comm, oids, **_kw: (
        (True, oids, {"1.3.6.1.4.1.37950.1.1.5.10.12.3.0": 34, "1.3.6.1.4.1.37950.1.1.5.10.12.4.0": 35, "1.3.6.1.4.1.37950.1.1.5.10.12.5.9.0": 49}.get(oids), 1.0)
        if isinstance(oids, str)
        else {}
    )

    adapter = get_vendor_adapter(vsol_dev, snmp_client=mock_snmp)
    assert isinstance(adapter, SyrotechAdapter)
    adapter.is_snmp_responsive = lambda **_kw: True
    adapter._is_epon_chassis = lambda: False
    adapter._gpon_branch = "1.3.6.1.4.1.37950.1.1.6.1.1"

    health = adapter.get_health()
    assert health["cpu_usage"] == 34.0
    assert health["memory_usage"] == 35.0
    assert health["temperature"] == 49.0

    onus = adapter.discover_onus()
    by_idx = {(o["pon_port_num"], o["onu_index"]): o for o in onus}
    assert by_idx[(1, 1)]["status"] == "OFFLINE"
    assert by_idx[(1, 1)]["serial_number"] == "GPON0091D810"
    assert by_idx[(1, 3)]["status"] == "ONLINE"
    assert by_idx[(1, 3)]["description"] == "Sub_Online"
    assert by_idx[(1, 3)]["rx_power_dbm"] == -20.71
    assert by_idx[(1, 3)]["tx_power_dbm"] == 2.12
    assert by_idx[(1, 3)]["distance_m"] == 802


def test_mikrotik_binary_api_socket_protocol():
    from app.models_network import NetworkDevice
    from app.monitoring.v2.vendors.profile_adapter import MikroTikApiClient, MikroTikRouterOSAdapter

    def _enc(words):
        return b"".join(MikroTikApiClient.encode_word(w) for w in words) + b"\x00"

    def _recv_sentence(conn):
        def _rx(n):
            b = bytearray()
            while len(b) < n:
                ch = conn.recv(n - len(b))
                if not ch:
                    raise EOFError()
                b.extend(ch)
            return bytes(b)

        words = []
        while True:
            b0 = _rx(1)[0]
            ln = b0 if b0 < 0x80 else (((b0 & 0x3F) << 8) | _rx(1)[0])
            if ln == 0:
                return words
            words.append(_rx(ln).decode("utf-8"))

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    def _serve():
        conn, _ = srv.accept()
        with conn:
            for _ in range(3):
                req = _recv_sentence(conn)
                if req[0] == "/login":
                    conn.sendall(_enc(["!done"]))
                elif req[0] == "/system/resource/print":
                    conn.sendall(_enc(["!re", "=cpu-load=14", "=total-memory=1000", "=free-memory=250", "=board-name=CCR2004", "=version=7.15"]))
                    conn.sendall(_enc(["!done"]))
                elif req[0] == "/ppp/active/print":
                    conn.sendall(_enc(["!re", "=name=pppoe_01"]))
                    conn.sendall(_enc(["!re", "=name=pppoe_02"]))
                    conn.sendall(_enc(["!done"]))

    t = threading.Thread(target=_serve, daemon=True)
    t.start()
    try:
        dev = NetworkDevice(
            name="CCR-Loopback",
            ip_address="127.0.0.1",
            vendor="MikroTik",
            device_type="mikrotik_ccr",
            management_port=port,
            ssh_username="admin",
            ssh_password="pw",
        )
        adapter = MikroTikRouterOSAdapter(dev)
        health = adapter.get_health()
        assert health["cpu_usage"] == 14.0
        assert health["memory_usage"] == 75.0
        assert health["pppoe_active_sessions"] == 2
        assert health["source"] == "routeros_api"
    finally:
        srv.close()


def test_freeradius_sql_and_udp_disconnect_ack(client, admin_headers):
    from app.services_radius import (
        CODE_DISCONNECT_ACK,
        CODE_DISCONNECT_REQUEST,
        RADIUSProvisioningService,
    )

    # 1. Test real FreeRADIUS SQL provisioning on SQLite
    fd, rad_db = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    rad_uri = "sqlite:///" + rad_db.replace("\\", "/")
    eng = create_engine(rad_uri)
    try:
        with eng.begin() as conn:
            conn.execute(text("CREATE TABLE radcheck (id INTEGER PRIMARY KEY, username TEXT, attribute TEXT, op TEXT, value TEXT)"))
            conn.execute(text("CREATE TABLE radreply (id INTEGER PRIMARY KEY, username TEXT, attribute TEXT, op TEXT, value TEXT)"))
            conn.execute(text("CREATE TABLE radusergroup (id INTEGER PRIMARY KEY, username TEXT, groupname TEXT, priority INTEGER)"))

        res = RADIUSProvisioningService.provision_subscriber(
            username="fiber_cust01",
            password="SecretPass99",
            plan_name="GPON-200M",
            download_speed_mbps=200,
            upload_speed_mbps=100,
            framed_ip="100.64.10.5",
            radius_db_uri=rad_uri,
        )
        assert res["success"] is True
        with eng.connect() as conn:
            pw = conn.execute(text("SELECT value FROM radcheck WHERE username='fiber_cust01'")).scalar()
            rl = conn.execute(text("SELECT value FROM radreply WHERE username='fiber_cust01' AND attribute='Mikrotik-Rate-Limit'")).scalar()
            grp = conn.execute(text("SELECT groupname FROM radusergroup WHERE username='fiber_cust01'")).scalar()
            assert pw == "SecretPass99"
            assert rl == "100M/200M"
            assert grp == "GPON-200M"
    finally:
        eng.dispose()
        if os.path.exists(rad_db):
            os.remove(rad_db)

    # 2. Test real RFC 5176 UDP Disconnect-Request -> signed Disconnect-ACK via API endpoint
    secret = "test_coa_secret"
    udp_srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp_srv.bind(("127.0.0.1", 0))
    coa_port = udp_srv.getsockname()[1]

    def _serve_coa():
        pkt, addr = udp_srv.recvfrom(4096)
        code, ident, _ = struct.unpack("!BBH", pkt[:4])
        assert code == CODE_DISCONNECT_REQUEST
        req_auth = pkt[4:20]
        resp_hdr = struct.pack("!BBH", CODE_DISCONNECT_ACK, ident, 20)
        resp_auth = hashlib.md5(resp_hdr[:4] + req_auth + secret.encode("utf-8")).digest()
        udp_srv.sendto(resp_hdr + resp_auth, addr)

    threading.Thread(target=_serve_coa, daemon=True).start()
    try:
        disc_resp = client.post(
            "/api/network/radius/disconnect",
            headers=admin_headers,
            json={
                "username": "fiber_cust01",
                "coa_host": "127.0.0.1",
                "coa_port": coa_port,
                "radius_secret": secret,
            },
        )
        assert disc_resp.status_code == 200, disc_resp.get_json()
        djson = disc_resp.get_json()
        assert djson["success"] is True
        assert djson["valid_signature"] is True
        assert djson["status"] == "DISCONNECTED"
    finally:
        udp_srv.close()


def test_zero_touch_onu_provisioning_and_multitenant_rbac_and_search(app, client, admin_headers):
    from app import db
    from app.models_network import NetworkDevice

    with app.app_context():
        olt_a = NetworkDevice(name="Huawei-POP1", ip_address="192.0.2.201", vendor="Huawei", device_type="olt", site="POP-1", tenant_id="tenant_a")
        olt_b = NetworkDevice(name="ZTE-POP2", ip_address="192.0.2.202", vendor="ZTE", device_type="olt", site="POP-2", tenant_id="tenant_b")
        db.session.add_all([olt_a, olt_b])
        db.session.commit()
        olt_a_id, olt_b_id = olt_a.id, olt_b.id

    executed_commands = []

    class _FakeZtpSSH:
        def set_missing_host_key_policy(self, p):
            pass

        def connect(self, **kw):
            pass

        def exec_command(self, cmd, timeout=15):
            executed_commands.append(cmd)
            return None, io.BytesIO(b"ONT provisioned OK\n"), io.BytesIO(b"")

        def close(self):
            pass

    with patch("app.monitoring.v2.onu_provisioning.paramiko.SSHClient", side_effect=lambda: _FakeZtpSSH()):
        ztp_resp = client.post(
            "/api/network/onus/zero-touch-provision",
            headers=admin_headers,
            json={
                "olt_id": olt_a_id,
                "serial_number": "HWTC99887766",
                "pon_port": 2,
                "vlan_id": 250,
                "customer_name": "Fiber Biz Co",
                "plan_name": "CORP-500M",
                "transport": "ssh",
            },
        )
    assert ztp_resp.status_code == 201, ztp_resp.get_json()
    zdata = ztp_resp.get_json()
    assert zdata["vendor_profile"] == "huawei"
    assert zdata["onu"]["vlan_id"] == 250
    assert any("HWTC99887766" in c for c in executed_commands)

    # Create a Tenant A / POP-1 scoped operator
    u_resp = client.post(
        "/api/admin/users",
        headers=admin_headers,
        json={
            "name": "Tenant A Tech",
            "email": "techa@orbinms.local",
            "password": "TenantPassword123!",
            "role": "network",
            "permissions": ["network:read", "network:write"],
            "portals": ["network"],
            "tenant_id": "tenant_a",
            "allowed_sites": ["POP-1"],
        },
    )
    assert u_resp.status_code in (200, 201), u_resp.get_json()

    login_a = client.post("/api/auth/login", json={"email": "techa@orbinms.local", "password": "TenantPassword123!"})
    assert login_a.status_code == 200
    headers_a = {"Authorization": f"Bearer {login_a.get_json()['access_token']}"}

    # Tenant A operator only sees Tenant A POP-1 in list & Cmd+K global search
    list_a = client.get("/api/network/olts", headers=headers_a).get_json()
    olts_list = list_a.get("items", list_a.get("olts", list_a if isinstance(list_a, list) else []))
    names_a = {o["name"] for o in olts_list}
    assert "Huawei-POP1" in names_a
    assert "ZTE-POP2" not in names_a

    # Direct access to Tenant B device must be blocked (403)
    deny_b = client.get(f"/api/network/olts/{olt_b_id}", headers=headers_a)
    assert deny_b.status_code == 403

    search_a = client.get("/api/network/global-search?q=POP", headers=headers_a).get_json()
    titles = [r["title"] for r in search_a["results"]]
    assert "Huawei-POP1" in titles
    assert "ZTE-POP2" not in titles

    # Verify Vendor Profiles, Operations Workbench page, and Cmd+K search for ONU
    prof_resp = client.get("/api/network/vendors/profiles", headers=headers_a)
    assert prof_resp.status_code == 200
    assert len(prof_resp.get_json()["profiles"]) >= 8

    wb_resp = client.get("/portals/network/workbench.html")
    assert wb_resp.status_code == 200
    assert b"Operations Workbench" in wb_resp.data
