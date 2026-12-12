"""Multi-Vendor Firewall & Security Appliance Adapter (Fortinet, Palo Alto, Check Point, Cisco ASA/FTD, Sophos)."""

from typing import Any, Dict, List

from .switch import SwitchAdapter

FORTIGATE_HA_MODE = {"1": "standalone", "2": "active-active", "3": "active-passive"}
FORTIGATE_VPN_STATUS = {"1": "down", "2": "up"}


class FirewallAdapter(SwitchAdapter):
    """SNMP telemetry & RW interface adapter for NGFW / Firewall / VPN concentrator devices."""

    @staticmethod
    def _to_int(val: Any) -> int:
        try:
            return int(float(str(val).strip()))
        except (ValueError, TypeError):
            return 0

    @staticmethod
    def _to_float(val: Any) -> float:
        try:
            return round(float(str(val).strip()), 1)
        except (ValueError, TypeError):
            return 0.0

    def get_vpn_tunnels(self) -> List[Dict[str, Any]]:
        """Query IPSec Phase-2 VPN tunnels (FORTINET-FORTIGATE-MIB::fgVpnTunEntTable)."""
        if not self.is_snmp_responsive():
            return []

        names = self._walk_suffix_map("1.3.6.1.4.1.12356.101.12.2.2.1.3")
        statuses = self._walk_suffix_map("1.3.6.1.4.1.12356.101.12.2.2.1.20")
        tunnels: List[Dict[str, Any]] = []
        for suffix in sorted(set(list(names.keys()) + list(statuses.keys()))):
            code = str(statuses.get(suffix, "")).strip()
            tunnels.append({
                "index": suffix,
                "name": str(names.get(suffix) or f"vpn-{suffix}").strip(),
                "status": FORTIGATE_VPN_STATUS.get(code, "up" if code == "2" else "down"),
                "source": "FORTINET-FORTIGATE-MIB",
            })
        return tunnels

    def get_security_telemetry(self) -> Dict[str, Any]:
        """Collect vendor-aware firewall session counts, HA state, and IPSec tunnel counts."""
        if not self.is_snmp_responsive():
            return {
                "vendor_family": "generic",
                "active_sessions": 0,
                "peak_sessions": 0,
                "session_utilization_pct": None,
                "ha_mode": "unknown",
                "firmware_version": "",
                "vpn_tunnels": [],
                "vpn_tunnels_up": 0,
                "vpn_tunnels_total": 0,
            }

        tunnels = self.get_vpn_tunnels()
        vpn_up = sum(1 for t in tunnels if t["status"] == "up")
        vendor_l = (getattr(self.device, "vendor", "") or "").lower()
        res: Dict[str, Any] = {
            "vendor_family": vendor_l or "generic",
            "active_sessions": 0,
            "peak_sessions": 0,
            "session_utilization_pct": None,
            "ha_mode": "standalone",
            "firmware_version": "",
            "vpn_tunnels": tunnels,
            "vpn_tunnels_up": vpn_up,
            "vpn_tunnels_total": len(tunnels),
        }

        # Fortinet FortiGate scalar metrics (FORTINET-FORTIGATE-MIB)
        ok, _, fg_ses, _ = self.snmp.get(self.ip_address, self.community, "1.3.6.1.4.1.12356.101.4.1.8.0", port=self.port)
        if ok and fg_ses is not None:
            res["vendor_family"] = "fortinet"
            res["active_sessions"] = self._to_int(fg_ses)
            ok_ha, _, ha_val, _ = self.snmp.get(self.ip_address, self.community, "1.3.6.1.4.1.12356.101.13.1.1.0", port=self.port)
            if ok_ha and ha_val is not None:
                res["ha_mode"] = FORTIGATE_HA_MODE.get(str(ha_val).strip(), str(ha_val).strip())
            return res

        # Palo Alto PAN-COMMON-MIB
        ok_pan, _, pan_ses, _ = self.snmp.get(self.ip_address, self.community, "1.3.6.1.4.1.25461.2.1.2.3.3.0", port=self.port)
        if ok_pan and pan_ses is not None:
            res["vendor_family"] = "paloalto"
            res["active_sessions"] = self._to_int(pan_ses)
            ok_u, _, pan_u, _ = self.snmp.get(self.ip_address, self.community, "1.3.6.1.4.1.25461.2.1.2.3.1.0", port=self.port)
            if ok_u and pan_u is not None:
                res["session_utilization_pct"] = self._to_float(pan_u)
            ok_ha, _, pan_ha, _ = self.snmp.get(self.ip_address, self.community, "1.3.6.1.4.1.25461.2.1.2.1.11.0", port=self.port)
            if ok_ha and pan_ha is not None:
                res["ha_mode"] = str(pan_ha).strip()
            ok_ver, _, pan_ver, _ = self.snmp.get(self.ip_address, self.community, "1.3.6.1.4.1.25461.2.1.2.1.1.0", port=self.port)
            if ok_ver and pan_ver is not None:
                res["firmware_version"] = str(pan_ver).strip()
            return res

        # Check Point CHECKPOINT-MIB
        ok_cp, _, cp_conn, _ = self.snmp.get(self.ip_address, self.community, "1.3.6.1.4.1.2620.1.1.25.3.0", port=self.port)
        if ok_cp and cp_conn is not None:
            res["vendor_family"] = "checkpoint"
            res["active_sessions"] = self._to_int(cp_conn)
            ok_pk, _, cp_pk, _ = self.snmp.get(self.ip_address, self.community, "1.3.6.1.4.1.2620.1.1.25.4.0", port=self.port)
            if ok_pk and cp_pk is not None:
                res["peak_sessions"] = self._to_int(cp_pk)
            ok_ha, _, cp_ha, _ = self.snmp.get(self.ip_address, self.community, "1.3.6.1.4.1.2620.1.5.6.0", port=self.port)
            if ok_ha and cp_ha is not None:
                res["ha_mode"] = str(cp_ha).strip()
            return res

        # Cisco ASA/FTD (CISCO-REMOTE-ACCESS-MONITOR-MIB + CISCO-FIREWALL-MIB)
        ok_ra, _, ra_ses, _ = self.snmp.get(self.ip_address, self.community, "1.3.6.1.4.1.9.9.392.1.3.1.0", port=self.port)
        if ok_ra and ra_ses is not None:
            res["vendor_family"] = "cisco"
            res["active_sessions"] = self._to_int(ra_ses)
        else:
            fw_stats = self._walk_suffix_map("1.3.6.1.4.1.9.9.147.1.2.2.2.1.5", max_rows=32)
            if fw_stats:
                res["vendor_family"] = "cisco"
                res["active_sessions"] = max((self._to_int(v) for v in fw_stats.values()), default=0)

        return res

    def get_health(self) -> Dict[str, Any]:
        health = super().get_health()
        if health.get("cpu_usage") is None:
            ok, _, v, _ = self.snmp.get(self.ip_address, self.community, "1.3.6.1.4.1.12356.101.4.1.3.0", port=self.port)
            if ok and v is not None:
                health["cpu_usage"] = self._to_float(v)
        if health.get("memory_usage") is None:
            ok, _, v, _ = self.snmp.get(self.ip_address, self.community, "1.3.6.1.4.1.12356.101.4.1.4.0", port=self.port)
            if ok and v is not None:
                health["memory_usage"] = self._to_float(v)
        return health

    def get_diagnostics(self) -> Dict[str, Any]:
        """Generate multi-vendor Firewall diagnostics with session, HA, and VPN tunnel telemetry."""
        diag = super().get_diagnostics()
        sec = self.get_security_telemetry()
        diag["security"] = sec
        diag["vpn_tunnels"] = sec.get("vpn_tunnels", [])
        return diag
