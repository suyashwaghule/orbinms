"""Tests for OLT-Only Interactive SSH Provisioning Engine and APIs."""

from unittest.mock import patch


class _FakePtyChannel:
    """Simulates an interactive OLT SSH PTY channel (enable, paging, confirm, error)."""

    def __init__(self, fail_on_cmd=None):
        self.sent_commands = []
        self._out_queue = ["OLT-SYRO> "]
        self._fail_on_cmd = fail_on_cmd
        self._awaiting_enable_pw = False

    def settimeout(self, t):
        pass

    def recv_ready(self):
        return bool(self._out_queue)

    def recv(self, size):
        if not self._out_queue:
            return b""
        return self._out_queue.pop(0).encode("utf-8")

    def send(self, data):
        text = data.strip("\r\n")
        self.sent_commands.append(text)
        if text == "enable":
            self._awaiting_enable_pw = True
            self._out_queue.append("Password: ")
            return
        if self._awaiting_enable_pw:
            self._awaiting_enable_pw = False
            self._out_queue.append("\r\nOLT-SYRO# ")
            return
        if self._fail_on_cmd and self._fail_on_cmd in text:
            self._out_queue.append("\r\n% Invalid input detected at '^' marker.\r\nOLT-SYRO(config)# ")
            return
        if text.startswith("write") or text == "save":
            self._out_queue.append("\r\nConfirm overwrite? [y/n]: ")
            return
        if text == "y":
            self._out_queue.append("\r\nConfiguration saved to flash.\r\nOLT-SYRO# ")
            return
        if text in ("configure terminal", "config"):
            self._out_queue.append("\r\nOLT-SYRO(config)# ")
            return
        if text.startswith("interface "):
            self._out_queue.append("\r\nOLT-SYRO(config-if)# ")
            return
        if text == "exit":
            self._out_queue.append("\r\nOLT-SYRO# ")
            return
        self._out_queue.append(f"\r\nOK: {text}\r\nOLT-SYRO(config-if)# ")


class _FakePtySSHClient:
    def __init__(self, fail_on_cmd=None):
        self.channel = _FakePtyChannel(fail_on_cmd=fail_on_cmd)
        self.connected_kwargs = None

    def set_missing_host_key_policy(self, policy):
        pass

    def connect(self, **kwargs):
        self.connected_kwargs = kwargs

    def invoke_shell(self, **kwargs):
        return self.channel

    def close(self):
        pass


def test_olt_ssh_config_credentials_and_dry_run_dialects(app, client, admin_headers):
    from app import db
    from app.models_network import DeviceWriteAuditLog, NetworkDevice

    with app.app_context():
        olt = NetworkDevice(
            name="SyROtech-POP1",
            ip_address="192.0.2.50",
            vendor="SyROtech",
            device_type="gpon_olt",
            ssh_port=22,
        )
        db.session.add(olt)
        db.session.commit()
        olt_id = olt.id

    cfg_resp = client.get(f"/api/network/olts/{olt_id}/ssh-config", headers=admin_headers)
    assert cfg_resp.status_code == 200
    cfg = cfg_resp.get_json()
    assert cfg["dialect"] == "syrotech"
    assert cfg["write_privilege_enabled"] is False
    assert "onu_authorize" in cfg["supported_actions"]

    # Update SSH credentials & enable write privilege
    cred_resp = client.put(
        f"/api/network/olts/{olt_id}/ssh-credentials",
        headers=admin_headers,
        json={
            "ssh_port": 2222,
            "ssh_username": "noc_admin",
            "ssh_password": "SshSecret!123",
            "ssh_enable_password": "EnableSecret!456",
            "write_privilege_enabled": True,
        },
    )
    assert cred_resp.status_code == 200
    cjson = cred_resp.get_json()
    assert cjson["ssh_port"] == 2222
    assert cjson["ssh_username"] == "noc_admin"
    assert cjson["has_ssh_password"] is True
    assert cjson["has_enable_password"] is True
    assert cjson["write_privilege_enabled"] is True

    # Ensure raw passwords are not leaked in ssh-config GET
    cfg_after = client.get(f"/api/network/olts/{olt_id}/ssh-config", headers=admin_headers).get_json()
    assert "SshSecret" not in str(cfg_after)
    assert "EnableSecret" not in str(cfg_after)

    # Dry-run VLAN setup preview
    dry_vlan = client.post(
        f"/api/network/olts/{olt_id}/ssh-provision",
        headers=admin_headers,
        json={
            "action": "vlan_setup",
            "dry_run": True,
            "save_config": True,
            "params": {"vlan_id": 310, "vlan_name": "FTTH_310", "uplink_port": "xge 0/1"},
        },
    )
    assert dry_vlan.status_code == 200
    dv = dry_vlan.get_json()
    assert dv["dry_run"] is True
    assert dv["dialect"] == "syrotech"
    assert "vlan 310" in dv["commands"]
    assert "write" in dv["commands"]

    with app.app_context():
        audits = DeviceWriteAuditLog.query.filter_by(device_id=olt_id, transport="ssh_cli").all()
        assert len(audits) == 2
        assert {a.status for a in audits} == {"success", "dry_run"}


def test_olt_ssh_write_privilege_guard_and_pty_execution(app, client, admin_headers):
    from app import db
    from app.models_network import DeviceWriteAuditLog, NetworkDevice, OLTAuditLog, OLTOnu

    with app.app_context():
        olt = NetworkDevice(
            name="SyROtech-Guard",
            ip_address="192.0.2.51",
            vendor="SyROtech",
            device_type="gpon_olt",
            ssh_username="admin",
            ssh_password="oltpassword",
            ssh_enable_password="enablepass",
            write_privilege_enabled=False,
        )
        db.session.add(olt)
        db.session.commit()
        olt_id = olt.id

    # Blocked when write_privilege_enabled=False
    blocked = client.post(
        f"/api/network/olts/{olt_id}/ssh-provision",
        headers=admin_headers,
        json={
            "action": "onu_authorize",
            "dry_run": False,
            "params": {"pon_slot": 0, "pon_port": 2, "serial_number": "SYRO11223344", "vlan_id": 220},
        },
    )
    assert blocked.status_code == 403
    assert "Write privilege is disabled" in blocked.get_json()["error"]

    # Enable write privilege and execute via PTY mock
    assert client.put(
        f"/api/network/olts/{olt_id}/ssh-credentials",
        headers=admin_headers,
        json={"write_privilege_enabled": True},
    ).status_code == 200

    fake_ssh = _FakePtySSHClient()
    with patch("app.monitoring.v2.olt_ssh_provisioning.paramiko.SSHClient", side_effect=lambda: fake_ssh):
        auth_resp = client.post(
            f"/api/network/olts/{olt_id}/ssh-provision",
            headers=admin_headers,
            json={
                "action": "onu_authorize",
                "dry_run": False,
                "save_config": True,
                "params": {
                    "pon_slot": 0,
                    "pon_port": 2,
                    "onu_index": 7,
                    "serial_number": "SYRO11223344",
                    "vlan_id": 220,
                    "line_profile": "GPON_100M",
                    "srv_profile": "SRV_DATA",
                    "customer_name": "Fiber Subscriber 7",
                },
            },
        )
    assert auth_resp.status_code == 200, auth_resp.get_json()
    adata = auth_resp.get_json()
    assert adata["success"] is True
    assert adata["mode"] == "pty_shell"
    assert adata["onu"]["serial_number"] == "SYRO11223344"
    assert adata["onu"]["onu_index"] == 7
    assert adata["onu"]["vlan_id"] == 220
    # Verify enable escalation, pager disable, config commands, write & confirm 'y'
    assert "enable" in fake_ssh.channel.sent_commands
    assert "enablepass" in fake_ssh.channel.sent_commands
    assert "terminal length 0" in fake_ssh.channel.sent_commands
    assert "onu 7 type ALL sn SYRO11223344" in fake_ssh.channel.sent_commands
    assert "write" in fake_ssh.channel.sent_commands
    assert "y" in fake_ssh.channel.sent_commands

    # De-provision ONU via PTY mock and verify DB soft-delete
    fake_ssh_del = _FakePtySSHClient()
    with patch("app.monitoring.v2.olt_ssh_provisioning.paramiko.SSHClient", side_effect=lambda: fake_ssh_del):
        del_resp = client.post(
            f"/api/network/olts/{olt_id}/ssh-provision",
            headers=admin_headers,
            json={
                "action": "onu_deprovision",
                "dry_run": False,
                "params": {"pon_slot": 0, "pon_port": 2, "onu_index": 7},
            },
        )
    assert del_resp.status_code == 200
    assert del_resp.get_json()["onu"]["deprovisioned"] is True

    with app.app_context():
        active = OLTOnu.query.filter_by(olt_id=olt_id, serial_number="SYRO11223344", is_deleted=False).first()
        assert active is None
        olt_audits = OLTAuditLog.query.filter_by(olt_id=olt_id).all()
        assert len(olt_audits) == 2
        w_audits = DeviceWriteAuditLog.query.filter_by(device_id=olt_id, status="success", transport="ssh_cli").all()
        assert len(w_audits) >= 3


def test_olt_ssh_cli_error_detection_and_tenant_rbac(app, client, admin_headers):
    from app import db
    from app.models_network import DeviceWriteAuditLog, NetworkDevice

    with app.app_context():
        olt_a = NetworkDevice(
            name="Huawei-SSH",
            ip_address="192.0.2.52",
            vendor="Huawei",
            device_type="gpon_olt",
            tenant_id="tenant_alpha",
            ssh_username="root",
            ssh_password="pw",
            write_privilege_enabled=True,
        )
        olt_b = NetworkDevice(
            name="ZTE-SSH",
            ip_address="192.0.2.53",
            vendor="ZTE",
            device_type="gpon_olt",
            tenant_id="tenant_beta",
            write_privilege_enabled=True,
        )
        db.session.add_all([olt_a, olt_b])
        db.session.commit()
        olt_a_id, olt_b_id = olt_a.id, olt_b.id

    fake_err_ssh = _FakePtySSHClient(fail_on_cmd="ont add")
    with patch("app.monitoring.v2.olt_ssh_provisioning.paramiko.SSHClient", side_effect=lambda: fake_err_ssh):
        resp = client.post(
            f"/api/network/olts/{olt_a_id}/ssh-provision",
            headers=admin_headers,
            json={
                "action": "onu_authorize",
                "dry_run": False,
                "params": {"pon_slot": 0, "pon_port": 1, "onu_index": 3, "serial_number": "HWTC44556677", "vlan_id": 100},
            },
        )
    assert resp.status_code == 502
    rdata = resp.get_json()
    assert rdata["success"] is False
    assert "Invalid input detected" in rdata["error"]

    with app.app_context():
        fail_log = DeviceWriteAuditLog.query.filter_by(device_id=olt_a_id, status="failed").first()
        assert fail_log is not None

    # Create tenant_alpha operator and verify tenant_beta OLT is forbidden
    u_resp = client.post(
        "/api/admin/users",
        headers=admin_headers,
        json={
            "name": "Alpha Tech",
            "email": "alpha_ssh@orbinms.local",
            "password": "AlphaPassword123!",
            "role": "network",
            "tenant_id": "tenant_alpha",
        },
    )
    assert u_resp.status_code in (200, 201), u_resp.get_json()
    tok = client.post(
        "/api/auth/login",
        json={"email": "alpha_ssh@orbinms.local", "password": "AlphaPassword123!"},
    ).get_json()["access_token"]
    alpha_headers = {"Authorization": f"Bearer {tok}"}

    forb = client.post(
        f"/api/network/olts/{olt_b_id}/ssh-provision",
        headers=alpha_headers,
        json={"action": "test_connection", "dry_run": True},
    )
    assert forb.status_code == 403
