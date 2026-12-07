"""OrbiNMS - FreeRADIUS (SQL + RFC 5176 UDP CoA/DM + radclient) Provisioning Service."""

import hashlib
import logging
import os
import shutil
import socket
import struct
import subprocess
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import create_engine, text

logger = logging.getLogger(__name__)

# RFC 2865 / RFC 5176 RADIUS Packet Codes
CODE_ACCOUNTING_RESPONSE = 5
CODE_DISCONNECT_REQUEST = 40
CODE_DISCONNECT_ACK = 41
CODE_DISCONNECT_NAK = 42
CODE_COA_REQUEST = 43
CODE_COA_ACK = 44
CODE_COA_NAK = 45

# Standard Attribute Types
ATTR_USER_NAME = 1
ATTR_FRAMED_IP_ADDRESS = 8
ATTR_VENDOR_SPECIFIC = 26
MIKROTIK_VENDOR_ID = 14988
MIKROTIK_RATE_LIMIT_TYPE = 8


def _encode_avp(attr_type: int, value_bytes: bytes) -> bytes:
    length = 2 + len(value_bytes)
    if length > 255:
        value_bytes = value_bytes[:253]
        length = 255
    return struct.pack("!BB", attr_type, length) + value_bytes


def _encode_mikrotik_rate_limit(rate_limit: str) -> bytes:
    inner = _encode_avp(MIKROTIK_RATE_LIMIT_TYPE, rate_limit.encode("utf-8"))
    return _encode_avp(ATTR_VENDOR_SPECIFIC, struct.pack("!I", MIKROTIK_VENDOR_ID) + inner)


def build_radius_accounting_coa_packet(
    code: int,
    identifier: int,
    secret: str,
    attributes: List[Tuple[int, bytes]],
    extra_raw_avps: Optional[List[bytes]] = None,
) -> Tuple[bytes, bytes]:
    """Build RFC 5176 CoA-Request / Disconnect-Request UDP packet with MD5 Request Authenticator."""
    avp_blob = b"".join(_encode_avp(t, v) for t, v in attributes)
    if extra_raw_avps:
        avp_blob += b"".join(extra_raw_avps)
    total_len = 20 + len(avp_blob)
    zero_auth = b"\x00" * 16
    header_placeholder = struct.pack("!BBH", code, identifier & 0xFF, total_len) + zero_auth
    req_auth = hashlib.md5(header_placeholder + avp_blob + secret.encode("utf-8")).digest()
    packet = struct.pack("!BBH", code, identifier & 0xFF, total_len) + req_auth + avp_blob
    return packet, req_auth


def verify_radius_response(resp_bytes: bytes, req_auth: bytes, secret: str) -> Dict[str, Any]:
    """Validate RADIUS Response Authenticator (RFC 2865 Section 3) and return parsed header."""
    if len(resp_bytes) < 20:
        raise ValueError("Truncated RADIUS response (<20 bytes)")
    code, resp_id, resp_len = struct.unpack("!BBH", resp_bytes[:4])
    if resp_len > len(resp_bytes):
        raise ValueError("Invalid RADIUS response length")
    resp_auth = resp_bytes[4:20]
    attrs = resp_bytes[20:resp_len]
    expected = hashlib.md5(struct.pack("!BBH", code, resp_id, resp_len) + req_auth + attrs + secret.encode("utf-8")).digest()
    valid_sig = (resp_auth == expected)
    return {
        "code": code,
        "identifier": resp_id,
        "valid_signature": valid_sig,
        "accepted": code in (CODE_DISCONNECT_ACK, CODE_COA_ACK) and valid_sig,
    }


class RADIUSProvisioningService:
    """Real FreeRADIUS SQL + RFC 5176 UDP CoA / Disconnect service layer."""

    @classmethod
    def _send_udp_coa(
        cls,
        host: str,
        port: int,
        secret: str,
        code: int,
        username: str,
        rate_limit: Optional[str] = None,
        framed_ip: Optional[str] = None,
        timeout: float = 3.0,
    ) -> Dict[str, Any]:
        attrs: List[Tuple[int, bytes]] = [(ATTR_USER_NAME, username.encode("utf-8"))]
        if framed_ip and framed_ip != "0.0.0.0":
            try:
                attrs.append((ATTR_FRAMED_IP_ADDRESS, socket.inet_aton(framed_ip)))
            except OSError:
                pass
        extra = [_encode_mikrotik_rate_limit(rate_limit)] if rate_limit else []

        ident = int(datetime.utcnow().timestamp()) & 0xFF
        pkt, req_auth = build_radius_accounting_coa_packet(code, ident, secret, attrs, extra_raw_avps=extra)

        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(timeout)
            sock.sendto(pkt, (host, int(port)))
            resp_data, _ = sock.recvfrom(4096)

        parsed = verify_radius_response(resp_data, req_auth, secret)
        return {
            "success": bool(parsed["accepted"]),
            "code": parsed["code"],
            "valid_signature": parsed["valid_signature"],
            "transport": "udp_rfc5176",
            "target": f"{host}:{port}",
        }

    @classmethod
    def _write_freeradius_sql(
        cls,
        db_uri: str,
        username: str,
        password: str,
        plan_name: str,
        rate_limit: str,
        framed_ip: Optional[str] = None,
    ) -> Dict[str, Any]:
        engine = create_engine(db_uri)
        try:
            with engine.begin() as conn:
                conn.execute(text("DELETE FROM radcheck WHERE username = :u AND attribute = 'Cleartext-Password'"), {"u": username})
                conn.execute(
                    text("INSERT INTO radcheck (username, attribute, op, value) VALUES (:u, 'Cleartext-Password', ':=', :pw)"),
                    {"u": username, "pw": password},
                )
                conn.execute(text("DELETE FROM radreply WHERE username = :u AND attribute IN ('Mikrotik-Rate-Limit', 'Framed-IP-Address')"), {"u": username})
                conn.execute(
                    text("INSERT INTO radreply (username, attribute, op, value) VALUES (:u, 'Mikrotik-Rate-Limit', ':=', :rl)"),
                    {"u": username, "rl": rate_limit},
                )
                if framed_ip and framed_ip != "0.0.0.0":
                    conn.execute(
                        text("INSERT INTO radreply (username, attribute, op, value) VALUES (:u, 'Framed-IP-Address', ':=', :ip)"),
                        {"u": username, "ip": framed_ip},
                    )
                if plan_name:
                    conn.execute(text("DELETE FROM radusergroup WHERE username = :u"), {"u": username})
                    conn.execute(
                        text("INSERT INTO radusergroup (username, groupname, priority) VALUES (:u, :g, 1)"),
                        {"u": username, "g": plan_name},
                    )
            return {"success": True, "transport": "freeradius_sql"}
        finally:
            engine.dispose()

    @classmethod
    def provision_subscriber(
        cls,
        username: str,
        password: str,
        plan_name: str,
        download_speed_mbps: int,
        upload_speed_mbps: int,
        framed_ip: Optional[str] = None,
        radius_db_uri: Optional[str] = None,
        coa_host: Optional[str] = None,
        coa_port: Optional[int] = None,
        radius_secret: Optional[str] = None,
        send_coa: bool = False,
    ) -> Dict[str, Any]:
        """Provision subscriber credentials & rate-limits into FreeRADIUS SQL and/or UDP CoA."""
        db_uri = radius_db_uri or os.getenv("RADIUS_DB_URI", "").strip()
        srv_host = coa_host or os.getenv("RADIUS_COA_IP", os.getenv("RADIUS_SERVER_IP", "")).strip()
        srv_port = int(coa_port or os.getenv("RADIUS_COA_PORT", 3799))
        secret = radius_secret or os.getenv("RADIUS_SECRET", "secret123")
        rate_limit = f"{upload_speed_mbps}M/{download_speed_mbps}M"

        attributes = {
            "User-Name": username,
            "Framed-Protocol": "PPP",
            "Service-Type": "Framed-User",
            "Mikrotik-Rate-Limit": rate_limit,
            "Framed-IP-Address": framed_ip or "0.0.0.0",
            "Vendor-Specific-Plan": plan_name,
            "Provisioned-At": datetime.utcnow().isoformat(),
        }

        if not db_uri and not (send_coa and srv_host):
            return {
                "success": False,
                "implemented": True,
                "status": "NOT_CONFIGURED",
                "username": username,
                "plan": plan_name,
                "speed_limit": f"{download_speed_mbps} Mbps Down / {upload_speed_mbps} Mbps Up",
                "attributes": attributes,
                "message": "Neither RADIUS_DB_URI nor live CoA target is configured.",
            }

        results: Dict[str, Any] = {}
        overall_ok = True
        if db_uri:
            try:
                results["sql"] = cls._write_freeradius_sql(db_uri, username, password, plan_name, rate_limit, framed_ip)
            except Exception as exc:
                overall_ok = False
                results["sql"] = {"success": False, "error": str(exc)}

        if send_coa and srv_host:
            try:
                coa_res = cls._send_udp_coa(srv_host, srv_port, secret, CODE_COA_REQUEST, username, rate_limit=rate_limit, framed_ip=framed_ip)
                results["coa"] = coa_res
                overall_ok = overall_ok and coa_res["success"]
            except Exception as exc:
                overall_ok = False
                results["coa"] = {"success": False, "error": str(exc)}

        return {
            "success": overall_ok,
            "implemented": True,
            "status": "PROVISIONED" if overall_ok else "FAILED",
            "username": username,
            "plan": plan_name,
            "speed_limit": f"{download_speed_mbps} Mbps Down / {upload_speed_mbps} Mbps Up",
            "attributes": attributes,
            "transports": results,
            "message": f"Subscriber '{username}' provisioned." if overall_ok else f"RADIUS provisioning failed for '{username}'.",
        }

    @classmethod
    def disconnect_subscriber(
        cls,
        username: str,
        coa_host: Optional[str] = None,
        coa_port: Optional[int] = None,
        radius_secret: Optional[str] = None,
        framed_ip: Optional[str] = None,
        timeout: float = 3.0,
    ) -> Dict[str, Any]:
        """Send live RADIUS Disconnect-Request (RFC 5176 Code 40) to BRAS via radclient or UDP."""
        srv_host = coa_host or os.getenv("RADIUS_COA_IP", os.getenv("RADIUS_SERVER_IP", "")).strip()
        srv_port = int(coa_port or os.getenv("RADIUS_COA_PORT", 3799))
        secret = radius_secret or os.getenv("RADIUS_SECRET", "secret123")
        transport_mode = os.getenv("RADIUS_TRANSPORT", "udp").strip().lower()

        if not srv_host:
            return {
                "success": False,
                "implemented": True,
                "status": "NOT_CONFIGURED",
                "username": username,
                "message": "RADIUS_COA_IP / RADIUS_SERVER_IP is not configured.",
            }

        if transport_mode == "radclient" and shutil.which("radclient"):
            try:
                payload = f'User-Name = "{username}"\n'
                if framed_ip:
                    payload += f'Framed-IP-Address = {framed_ip}\n'
                proc = subprocess.run(
                    ["radclient", "-t", str(int(timeout)), "-r", "1", f"{srv_host}:{srv_port}", "disconnect", secret],
                    input=payload,
                    capture_output=True,
                    text=True,
                    timeout=timeout + 2,
                )
                ok = proc.returncode == 0
                return {
                    "success": ok,
                    "implemented": True,
                    "transport": "radclient",
                    "status": "DISCONNECTED" if ok else "NAK",
                    "username": username,
                    "target": f"{srv_host}:{srv_port}",
                    "message": proc.stdout.strip() or proc.stderr.strip(),
                }
            except Exception as exc:
                return {"success": False, "implemented": True, "username": username, "error": str(exc)}

        try:
            res = cls._send_udp_coa(
                srv_host,
                srv_port,
                secret,
                CODE_DISCONNECT_REQUEST,
                username,
                framed_ip=framed_ip,
                timeout=timeout,
            )
            return {
                **res,
                "implemented": True,
                "status": "DISCONNECTED" if res["success"] else "NAK",
                "username": username,
                "message": f"Disconnect-ACK received from {srv_host}:{srv_port}." if res["success"] else f"Disconnect-Request rejected (Code {res['code']}).",
            }
        except Exception as exc:
            logger.warning("[RADIUS Service] Disconnect-Request failed for '%s': %s", username, exc)
            return {
                "success": False,
                "implemented": True,
                "status": "UNREACHABLE",
                "username": username,
                "target": f"{srv_host}:{srv_port}",
                "message": f"Disconnect-Request failed: {exc}",
            }
