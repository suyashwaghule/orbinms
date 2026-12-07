"""Declarative multi-vendor OLT adapter & MikroTik RouterOS API/SNMP adapter."""

import logging
import socket
import ssl
from typing import Any, Dict, List, Optional

import requests

from .generic import GenericAdapter
from .profiles import VENDOR_PROFILES, detect_vendor_profile
from ..snmp_client import SNMPClient, clean_gpon_serial

logger = logging.getLogger("orbinms.monitoring.vendors")


class DeclarativeOltAdapter(GenericAdapter):
    """Profile-driven SNMP OLT adapter supporting Huawei, ZTE, BDCOM, V-SOL, and C-Data."""

    def __init__(self, device: Any, snmp_client: Optional[SNMPClient] = None, profile: Optional[Dict[str, Any]] = None):
        super().__init__(device, snmp_client)
        caps = getattr(device, "capabilities", None) or {}
        self.profile = profile or detect_vendor_profile(
            vendor=getattr(device, "vendor", None),
            device_type=getattr(device, "device_type", None),
            sys_object_id=caps.get("sys_object_id") if isinstance(caps, dict) else None,
        )

    def get_system_info(self) -> Dict[str, Any]:
        info = super().get_system_info()
        info["vendor"] = self.profile.get("vendor") or info.get("vendor")
        info["profile_key"] = self.profile.get("key")
        return info

    def get_health(self) -> Dict[str, Any]:
        health = super().get_health()
        oids = self.profile.get("oids", {})
        for metric_key, target_field in (("cpu", "cpu_usage"), ("mem", "memory_usage"), ("temp", "temperature")):
            oid = oids.get(metric_key)
            if oid and (health.get(target_field) in (None, 0.0)):
                ok, _, val, _ = self.snmp.get(self.ip_address, community=self.community, oids=oid, port=self.port)
                if ok and val is not None:
                    try:
                        health[target_field] = round(float(val), 2)
                    except (ValueError, TypeError):
                        pass
        return health

    def discover_pons(self) -> List[Dict[str, Any]]:
        pon_oid = self.profile.get("oids", {}).get("pon_descr")
        if not pon_oid:
            return super().discover_pons()
        rows = self.snmp.walk(self.ip_address, community=self.community, base_oid=pon_oid, port=self.port, max_rows=512)
        pons: List[Dict[str, Any]] = []
        for idx, (oid_str, val) in enumerate(rows, start=1):
            name = str(val or "").strip()
            if any(tok in name.lower() for tok in ("gpon", "epon", "pon")):
                if_idx = int(oid_str.split(".")[-1]) if oid_str.split(".")[-1].isdigit() else idx
                pons.append({
                    "port_id": len(pons) + 1,
                    "if_index": if_idx,
                    "name": name,
                    "admin_status": "up",
                    "oper_status": "up",
                    "capacity": 128,
                })
        return pons or super().discover_pons()

    def _walk_onu_column(self, oid_key: str) -> Dict[str, Any]:
        base = self.profile.get("oids", {}).get(oid_key)
        if not base:
            return {}
        rows = self.snmp.walk(self.ip_address, community=self.community, base_oid=base, port=self.port, max_rows=2000)
        out: Dict[str, Any] = {}
        clean_base = base.strip(".") + "."
        for oid_str, val in rows:
            clean_oid = oid_str.strip(".")
            suffix = clean_oid[len(clean_base):] if clean_oid.startswith(clean_base) else clean_oid.split(".")[-1]
            out[suffix] = val
        return out

    def discover_onus(self) -> List[Dict[str, Any]]:
        serials = self._walk_onu_column("onu_serial")
        statuses = self._walk_onu_column("onu_status")
        status_map = self.profile.get("status_map", {})
        onus: List[Dict[str, Any]] = []
        for suffix, raw_sn in serials.items():
            sn = clean_gpon_serial(str(raw_sn or ""))
            if not sn:
                continue
            parts = [int(p) for p in suffix.split(".") if p.isdigit()]
            pon_id = parts[0] if len(parts) >= 2 else 1
            onu_idx = parts[-1] if parts else (len(onus) + 1)
            raw_st = str(statuses.get(suffix, "")).strip()
            status = status_map.get(raw_st, "ONLINE" if raw_st in ("1", "up", "online") else "OFFLINE")
            onus.append({
                "pon_id": pon_id,
                "onu_index": onu_idx,
                "serial_number": sn,
                "status": status,
                "vendor_raw_status": raw_st,
            })
        return onus

    def get_onu_status(self) -> List[Dict[str, Any]]:
        return self.discover_onus()

    def get_optical_metrics(self) -> List[Dict[str, Any]]:
        rx_map = self._walk_onu_column("onu_rx_power")
        tx_map = self._walk_onu_column("onu_tx_power")
        scale = float(self.profile.get("optical_rx_scale", 100.0) or 100.0)
        offset = float(self.profile.get("optical_rx_offset", 0.0) or 0.0)
        metrics: List[Dict[str, Any]] = []
        for suffix, raw_rx in rx_map.items():
            parts = [int(p) for p in suffix.split(".") if p.isdigit()]
            pon_id = parts[0] if len(parts) >= 2 else 1
            onu_idx = parts[-1] if parts else 1
            rx_dbm = self.parse_optical_dbm(raw_rx, scale=scale, is_rx=True)
            if rx_dbm is None and offset:
                try:
                    rx_dbm = round((float(raw_rx) / scale) + offset, 2)
                except (ValueError, TypeError):
                    rx_dbm = None
            tx_dbm = self.parse_optical_dbm(tx_map.get(suffix), scale=scale, is_rx=False)
            metrics.append({
                "pon_id": pon_id,
                "onu_index": onu_idx,
                "rx_power_dbm": rx_dbm,
                "tx_power_dbm": tx_dbm,
            })
        return metrics


class MikroTikApiClient:
    """Pure-Python RouterOS native binary API client (ports 8728/8729) with REST API fallback."""

    def __init__(self, host: str, port: int = 8728, use_ssl: bool = False, timeout: float = 5.0):
        self.host = host
        self.port = int(port)
        self.use_ssl = use_ssl
        self.timeout = timeout
        self._sock: Optional[socket.socket] = None

    @staticmethod
    def encode_length(length: int) -> bytes:
        if length < 0x80:
            return bytes([length])
        if length < 0x4000:
            val = length | 0x8000
            return val.to_bytes(2, "big")
        if length < 0x200000:
            val = length | 0xC00000
            return val.to_bytes(3, "big")
        if length < 0x10000000:
            val = length | 0xE0000000
            return val.to_bytes(4, "big")
        return b"\xF0" + length.to_bytes(4, "big")

    @classmethod
    def encode_word(cls, word: str) -> bytes:
        raw = word.encode("utf-8")
        return cls.encode_length(len(raw)) + raw

    def _read_exact(self, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            chunk = self._sock.recv(n - len(buf))
            if not chunk:
                raise EOFError("RouterOS socket closed unexpectedly")
            buf.extend(chunk)
        return bytes(buf)

    def read_length(self) -> int:
        b0 = self._read_exact(1)[0]
        if (b0 & 0x80) == 0:
            return b0
        if (b0 & 0xC0) == 0x80:
            b1 = self._read_exact(1)[0]
            return ((b0 & 0x3F) << 8) | b1
        if (b0 & 0xE0) == 0xC0:
            rest = self._read_exact(2)
            return ((b0 & 0x1F) << 16) | int.from_bytes(rest, "big")
        if (b0 & 0xF0) == 0xE0:
            rest = self._read_exact(3)
            return ((b0 & 0x0F) << 24) | int.from_bytes(rest, "big")
        return int.from_bytes(self._read_exact(4), "big")

    def read_sentence(self) -> List[str]:
        words: List[str] = []
        while True:
            ln = self.read_length()
            if ln == 0:
                return words
            words.append(self._read_exact(ln).decode("utf-8", errors="replace"))

    def write_sentence(self, words: List[str]):
        frame = b"".join(self.encode_word(w) for w in words) + b"\x00"
        self._sock.sendall(frame)

    def connect_and_login(self, username: str, password: str):
        raw_sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        if self.use_ssl:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            self._sock = ctx.wrap_socket(raw_sock, server_hostname=self.host)
        else:
            self._sock = raw_sock
        self.write_sentence(["/login", f"=name={username}", f"=password={password}"])
        reply = self.read_sentence()
        if not reply or reply[0] != "!done":
            raise PermissionError(f"RouterOS API login rejected: {reply}")

    def command(self, words: List[str]) -> List[Dict[str, str]]:
        self.write_sentence(words)
        rows: List[Dict[str, str]] = []
        while True:
            sentence = self.read_sentence()
            if not sentence:
                continue
            tag = sentence[0]
            if tag == "!re":
                item: Dict[str, str] = {}
                for w in sentence[1:]:
                    if w.startswith("=") and "=" in w[1:]:
                        k, v = w[1:].split("=", 1)
                        item[k] = v
                rows.append(item)
            elif tag == "!done":
                return rows
            elif tag in ("!trap", "!fatal"):
                raise RuntimeError(f"RouterOS API error: {sentence}")

    def close(self):
        if self._sock:
            try:
                self._sock.close()
            except Exception:
                pass
            self._sock = None


class MikroTikRouterOSAdapter(GenericAdapter):
    """MikroTik CCR/CRS/RouterOS adapter combining RouterOS API (8728/REST) with MIKROTIK-MIB SNMP."""

    _POE_STATUS_MAP = {
        1: "disabled",
        2: "waitingForLoad",
        3: "poweredOn",
        4: "overload",
        5: "shortCircuit",
        6: "voltageTooLow",
        7: "currentTooLow",
        8: "powerReset",
        9: "voltageTooHigh",
        10: "controllerError",
        11: "controllerUpgrade",
        12: "poeInDetected",
        13: "noValidPsu",
        14: "controllerInit",
        15: "lowVoltageTooLow",
    }

    _VRRP_STATE_MAP = {0: "init", 1: "master", 2: "backup", 3: "fail"}
    _NETWATCH_STATUS_MAP = {0: "unknown", 1: "down", 2: "up"}

    def _snmp_scalar(self, oid: Optional[str]) -> Any:
        if not oid:
            return None
        ok, _, val, _ = self.snmp.get(self.ip_address, community=self.community, oids=oid, port=self.port)
        return val if ok else None

    @staticmethod
    def _scale_float(val: Any, divisor: float = 1.0, decimals: int = 2) -> Optional[float]:
        if val is None or isinstance(val, bool):
            return None
        try:
            return round(float(val) / divisor, decimals)
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _scale_temp(val: Any) -> Optional[float]:
        """Parse mtxrHealth Temperature (DISPLAY-HINT d-1 tenths of deg C or direct deg C)."""
        if val is None or isinstance(val, bool):
            return None
        try:
            tval = float(val)
            if tval > 100:
                tval = tval / 10.0
            if 5.0 <= tval <= 125.0:
                return round(tval, 1)
            return None
        except (ValueError, TypeError):
            return None

    def _walk_indexed_columns(self, columns: Dict[str, str], max_rows: int = 128) -> Dict[str, Dict[str, Any]]:
        """Walk a dict of {field_name: column_oid} and merge rows keyed by their trailing table index."""
        merged: Dict[str, Dict[str, Any]] = {}
        for field_name, base_oid in columns.items():
            if not base_oid:
                continue
            rows = self.snmp.walk(self.ip_address, community=self.community, base_oid=base_oid, port=self.port, max_rows=max_rows)
            prefix = f"{base_oid}."
            for oid_str, val in rows or []:
                oid_clean = str(oid_str).lstrip(".")
                idx = oid_clean[len(prefix):] if oid_clean.startswith(prefix) else oid_clean.rsplit(".", 1)[-1]
                merged.setdefault(idx, {})[field_name] = val
        return merged

    def query_routeros_resources(self) -> Optional[Dict[str, Any]]:
        host = self.ip_address
        username = getattr(self.device, "ssh_username", None) or "admin"
        password = getattr(self.device, "ssh_password", None) or ""
        mgmt_port = getattr(self.device, "management_port", None)
        api_port = int(mgmt_port) if (mgmt_port and int(mgmt_port) not in (22, 23, 80, 443, 161)) else 8728

        client = MikroTikApiClient(host=host, port=api_port, use_ssl=(api_port == 8729), timeout=3.0)
        try:
            client.connect_and_login(username, password)
            res_rows = client.command(["/system/resource/print"])
            ppp_rows = client.command(["/ppp/active/print"])
            if res_rows:
                r0 = res_rows[0]
                total_mem = float(r0.get("total-memory", 0) or 0)
                free_mem = float(r0.get("free-memory", 0) or 0)
                mem_pct = round(((total_mem - free_mem) / total_mem) * 100.0, 2) if total_mem > 0 else 0.0
                return {
                    "cpu_usage": round(float(r0.get("cpu-load", 0) or 0), 2),
                    "memory_usage": mem_pct,
                    "board_name": r0.get("board-name", ""),
                    "version": r0.get("version", ""),
                    "pppoe_active_sessions": len(ppp_rows),
                    "source": "routeros_api",
                }
        except Exception as exc:
            logger.debug("[MikroTikAdapter] Binary API unavailable for %s (%s); trying REST/SNMP.", host, exc)
        finally:
            client.close()

        # REST API fallback on HTTPS 443
        if mgmt_port == 443 and password:
            try:
                r = requests.get(
                    f"https://{host}/rest/system/resource",
                    auth=(username, password),
                    verify=False,
                    timeout=3.0,
                )
                if r.status_code == 200:
                    data = r.json()
                    total_mem = float(data.get("total-memory", 0) or 0)
                    free_mem = float(data.get("free-memory", 0) or 0)
                    mem_pct = round(((total_mem - free_mem) / total_mem) * 100.0, 2) if total_mem > 0 else 0.0
                    return {
                        "cpu_usage": round(float(data.get("cpu-load", 0) or 0), 2),
                        "memory_usage": mem_pct,
                        "board_name": data.get("board-name", ""),
                        "version": data.get("version", ""),
                        "source": "routeros_rest",
                    }
            except Exception:
                pass
        return None

    def get_system_info(self) -> Dict[str, Any]:
        info = super().get_system_info()
        info["vendor"] = "MikroTik"
        info["profile_key"] = "mikrotik"

        mik_oids = VENDOR_PROFILES["mikrotik"]["oids"]
        board_name = str(self._snmp_scalar(mik_oids["board_name"]) or "").strip()
        serial_no = str(self._snmp_scalar(mik_oids["serial_number"]) or "").strip()
        firmware_ver = str(self._snmp_scalar(mik_oids["firmware_version"]) or "").strip()
        if board_name:
            info["model"] = board_name
            info["board_name"] = board_name
        if serial_no:
            info["serial_number"] = serial_no
        if firmware_ver:
            info["firmware_version"] = firmware_ver

        ros = self.query_routeros_resources()
        if ros:
            info["model"] = ros.get("board_name") or info.get("model")
            info["firmware_version"] = ros.get("version") or info.get("firmware_version")
            info["pppoe_active_sessions"] = ros.get("pppoe_active_sessions", 0)
            info["telemetry_source"] = ros.get("source")
        return info

    def get_mikrotik_health_details(self) -> Dict[str, Any]:
        """Query extended hardware sensors from MIKROTIK-MIB::mtxrHealth."""
        mik_oids = VENDOR_PROFILES["mikrotik"]["oids"]
        sensor_temp = self._scale_temp(self._snmp_scalar(mik_oids["temp"]))
        cpu_temp = self._scale_temp(self._snmp_scalar(mik_oids["cpu_temp"])) or self._scale_temp(
            self._snmp_scalar(mik_oids["cpu_temp_legacy"])
        )
        board_temp = self._scale_temp(self._snmp_scalar(mik_oids["board_temp"]))
        voltage = self._scale_float(self._snmp_scalar(mik_oids["voltage"]), divisor=10.0, decimals=2)
        power_w = self._scale_float(self._snmp_scalar(mik_oids["power"]), divisor=10.0, decimals=2)
        current_ma = self._scale_float(self._snmp_scalar(mik_oids["current_ma"]), divisor=1.0, decimals=1)
        cpu_freq = self._scale_float(self._snmp_scalar(mik_oids["cpu_freq_mhz"]), divisor=1.0, decimals=0)
        fan_rpm_1 = self._scale_float(self._snmp_scalar(mik_oids["fan_speed_1"]), divisor=1.0, decimals=0)
        fan_rpm_2 = self._scale_float(self._snmp_scalar(mik_oids["fan_speed_2"]), divisor=1.0, decimals=0)
        active_fan = str(self._snmp_scalar(mik_oids["active_fan"]) or "").strip() or None
        psu1_raw = self._snmp_scalar(mik_oids["psu1_ok"])
        psu2_raw = self._snmp_scalar(mik_oids["psu2_ok"])

        details: Dict[str, Any] = {}
        if sensor_temp is not None:
            details["sensor_temperature"] = sensor_temp
        if cpu_temp is not None:
            details["cpu_temperature"] = cpu_temp
        if board_temp is not None:
            details["board_temperature"] = board_temp
        if voltage is not None:
            details["voltage"] = voltage
        if power_w is not None:
            details["power_watts"] = power_w
        if current_ma is not None:
            details["current_ma"] = current_ma
        if cpu_freq is not None:
            details["cpu_frequency_mhz"] = int(cpu_freq)
        if active_fan is not None:
            details["active_fan"] = active_fan
        if fan_rpm_1 is not None:
            details["fan_speed_1_rpm"] = int(fan_rpm_1)
        if fan_rpm_2 is not None:
            details["fan_speed_2_rpm"] = int(fan_rpm_2)
        if psu1_raw is not None:
            details["psu1_ok"] = bool(int(psu1_raw))
        if psu2_raw is not None:
            details["psu2_ok"] = bool(int(psu2_raw))
        return details

    def get_health(self) -> Dict[str, Any]:
        ros = self.query_routeros_resources()
        if ros:
            return {
                "cpu_usage": ros.get("cpu_usage", 0.0),
                "memory_usage": ros.get("memory_usage", 0.0),
                "temperature": 0.0,
                "pppoe_active_sessions": ros.get("pppoe_active_sessions", 0),
                "source": ros.get("source"),
            }
        health = super().get_health()
        details = self.get_mikrotik_health_details()
        if health.get("temperature") is None:
            health["temperature"] = (
                details.get("sensor_temperature")
                or details.get("cpu_temperature")
                or details.get("board_temperature")
            )
        health.update(details)
        health["source"] = "mikrotik_mib_snmp"
        return health

    def get_sfp_transceivers(self) -> List[Dict[str, Any]]:
        """Walk MIKROTIK-MIB::mtxrOpticalTable for SFP/QSFP DOM optics telemetry."""
        mik_oids = VENDOR_PROFILES["mikrotik"]["oids"]
        rows = self._walk_indexed_columns(
            {
                "name": mik_oids["optical_name"],
                "rx_loss": mik_oids["optical_rx_loss"],
                "tx_fault": mik_oids["optical_tx_fault"],
                "wavelength_raw": mik_oids["optical_wavelength"],
                "temperature": mik_oids["optical_temp"],
                "voltage_raw": mik_oids["optical_voltage"],
                "bias_ma": mik_oids["optical_bias_ma"],
                "tx_power_raw": mik_oids["optical_tx_power"],
                "rx_power_raw": mik_oids["optical_rx_power"],
                "vendor_name": mik_oids["optical_vendor"],
                "vendor_serial": mik_oids["optical_serial"],
                "present": mik_oids["optical_present"],
            }
        )
        transceivers: List[Dict[str, Any]] = []
        for idx, row in sorted(rows.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else kv[0]):
            present = row.get("present")
            if present is not None and int(present) == 0:
                continue
            tx_dbm = self._scale_float(row.get("tx_power_raw"), divisor=1000.0, decimals=3)
            rx_dbm = self._scale_float(row.get("rx_power_raw"), divisor=1000.0, decimals=3)
            # Filter out invalid/unpopulated sentinel powers outside physical transceiver range
            if tx_dbm is not None and not (-50.0 <= tx_dbm <= 20.0):
                tx_dbm = None
            if rx_dbm is not None and not (-50.0 <= rx_dbm <= 20.0):
                rx_dbm = None
            transceivers.append(
                {
                    "if_index": int(idx) if idx.isdigit() else idx,
                    "name": str(row.get("name") or f"sfp-{idx}").strip(),
                    "rx_loss": bool(int(row["rx_loss"])) if row.get("rx_loss") is not None else None,
                    "tx_fault": bool(int(row["tx_fault"])) if row.get("tx_fault") is not None else None,
                    "wavelength_nm": self._scale_float(row.get("wavelength_raw"), divisor=100.0, decimals=2),
                    "temperature_c": self._scale_float(row.get("temperature"), divisor=1.0, decimals=1),
                    "supply_voltage_v": self._scale_float(row.get("voltage_raw"), divisor=1000.0, decimals=3),
                    "tx_bias_ma": self._scale_float(row.get("bias_ma"), divisor=1.0, decimals=2),
                    "tx_power_dbm": tx_dbm,
                    "rx_power_dbm": rx_dbm,
                    "vendor_name": str(row.get("vendor_name") or "").strip(),
                    "vendor_serial": str(row.get("vendor_serial") or "").strip(),
                }
            )
        return transceivers

    def get_poe_ports(self) -> List[Dict[str, Any]]:
        """Walk MIKROTIK-MIB::mtxrPOETable for per-interface PoE delivery state and wattage."""
        mik_oids = VENDOR_PROFILES["mikrotik"]["oids"]
        rows = self._walk_indexed_columns(
            {
                "name": mik_oids["poe_name"],
                "status_code": mik_oids["poe_status"],
                "voltage_raw": mik_oids["poe_voltage"],
                "current_ma": mik_oids["poe_current_ma"],
                "power_raw": mik_oids["poe_power"],
            }
        )
        ports: List[Dict[str, Any]] = []
        for idx, row in sorted(rows.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else kv[0]):
            code = int(row["status_code"]) if row.get("status_code") is not None else None
            ports.append(
                {
                    "if_index": int(idx) if idx.isdigit() else idx,
                    "name": str(row.get("name") or f"ether-{idx}").strip(),
                    "status": self._POE_STATUS_MAP.get(code, "unknown") if code is not None else "unknown",
                    "voltage_v": self._scale_float(row.get("voltage_raw"), divisor=10.0, decimals=1),
                    "current_ma": int(float(row["current_ma"])) if row.get("current_ma") is not None else None,
                    "power_watts": self._scale_float(row.get("power_raw"), divisor=10.0, decimals=1),
                }
            )
        return ports

    def get_routeros_mib_telemetry(self) -> Dict[str, Any]:
        """Collect DHCP lease count, IP pools, VRRP states, and Netwatch probes from MIKROTIK-MIB."""
        mik_oids = VENDOR_PROFILES["mikrotik"]["oids"]
        lease_raw = self._snmp_scalar(mik_oids["dhcp_lease_count"])
        dhcp_lease_count = int(float(lease_raw)) if lease_raw is not None else None

        pool_rows = self._walk_indexed_columns(
            {
                "name": mik_oids["ip_pool_name"],
                "total": mik_oids["ip_pool_total"],
                "used": mik_oids["ip_pool_used"],
                "available": mik_oids["ip_pool_available"],
            }
        )
        ip_pools: List[Dict[str, Any]] = []
        for idx, row in sorted(pool_rows.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else kv[0]):
            total = int(float(row["total"])) if row.get("total") is not None else 0
            used = int(float(row["used"])) if row.get("used") is not None else 0
            avail = int(float(row["available"])) if row.get("available") is not None else max(total - used, 0)
            ip_pools.append(
                {
                    "index": int(idx) if idx.isdigit() else idx,
                    "name": str(row.get("name") or f"pool-{idx}").strip(),
                    "total": total,
                    "used": used,
                    "available": avail,
                    "utilization_pct": round((used / total) * 100.0, 2) if total > 0 else 0.0,
                }
            )

        vrrp_rows = self._walk_indexed_columns(
            {
                "name": mik_oids["vrrp_name"],
                "vrid": mik_oids["vrrp_vrid"],
                "priority": mik_oids["vrrp_priority"],
                "state_code": mik_oids["vrrp_state"],
            }
        )
        vrrp: List[Dict[str, Any]] = []
        for idx, row in sorted(vrrp_rows.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else kv[0]):
            scode = int(row["state_code"]) if row.get("state_code") is not None else None
            vrrp.append(
                {
                    "index": int(idx) if idx.isdigit() else idx,
                    "name": str(row.get("name") or f"vrrp-{idx}").strip(),
                    "vrid": int(row["vrid"]) if row.get("vrid") is not None else None,
                    "priority": int(row["priority"]) if row.get("priority") is not None else None,
                    "state": self._VRRP_STATE_MAP.get(scode, "unknown") if scode is not None else "unknown",
                }
            )

        nw_rows = self._walk_indexed_columns(
            {
                "name": mik_oids["netwatch_name"],
                "host": mik_oids["netwatch_host"],
                "status_code": mik_oids["netwatch_status"],
                "loss_rate_pct": mik_oids["netwatch_loss_rate"],
                "rtt_avg": mik_oids["netwatch_rtt_avg"],
            }
        )
        netwatch: List[Dict[str, Any]] = []
        for idx, row in sorted(nw_rows.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else kv[0]):
            ncode = int(row["status_code"]) if row.get("status_code") is not None else None
            netwatch.append(
                {
                    "index": int(idx) if idx.isdigit() else idx,
                    "name": str(row.get("name") or f"probe-{idx}").strip(),
                    "host": str(row.get("host") or "").strip(),
                    "status": self._NETWATCH_STATUS_MAP.get(ncode, "unknown") if ncode is not None else "unknown",
                    "loss_rate_pct": int(row["loss_rate_pct"]) if row.get("loss_rate_pct") is not None else None,
                    "rtt_avg": int(row["rtt_avg"]) if row.get("rtt_avg") is not None else None,
                }
            )

        return {
            "dhcp_lease_count": dhcp_lease_count,
            "ip_pools": ip_pools,
            "vrrp": vrrp,
            "netwatch": netwatch,
        }

    def get_diagnostics(self) -> Dict[str, Any]:
        """Return full MikroTik hardware health, SFP DOM, PoE, and service diagnostics."""
        sys_info = self.get_system_info()
        health = self.get_health()
        sfps = self.get_sfp_transceivers()
        poe = self.get_poe_ports()
        mib_tel = self.get_routeros_mib_telemetry()
        return {
            "system": sys_info,
            "health": health,
            "sfp_transceivers": sfps,
            "poe_ports": poe,
            "mib_telemetry": mib_tel,
            "port_summary": {
                "optical_transceivers_installed": len(sfps),
                "poe_ports": len(poe),
                "poe_powered_on": sum(1 for p in poe if p.get("status") == "poweredOn"),
                "dhcp_lease_count": mib_tel.get("dhcp_lease_count"),
            },
        }
