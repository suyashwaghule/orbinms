"""Multi-Vendor Core/Edge Router Adapter (Cisco, Juniper, Huawei, Arista, MikroTik, Nokia, VyOS)."""

from typing import Any, Dict, List, Optional

from .switch import SwitchAdapter

BGP_STATE_MAP = {
    "1": "idle",
    "2": "connect",
    "3": "active",
    "4": "opensent",
    "5": "openconfirm",
    "6": "established",
}

OSPF_STATE_MAP = {
    "1": "down",
    "2": "attempt",
    "3": "init",
    "4": "twoWay",
    "5": "exchangeStart",
    "6": "exchange",
    "7": "loading",
    "8": "full",
}

VRRP_STATE_MAP = {
    "1": "initialize",
    "2": "backup",
    "3": "master",
}


class RouterAdapter(SwitchAdapter):
    """Multi-vendor Router adapter combining IF-MIB/DOM, BGP4-MIB, OSPF-MIB, VRRP-MIB & MikroTik extras."""

    def get_health(self) -> Dict[str, Any]:
        health = super().get_health()
        fp = self.get_fingerprint()
        if "mikrotik" in (fp.get("vendor") or "").lower():
            # Enrich MikroTik RouterOS chassis temperature/voltage when HOST-RESOURCES lacks temp
            for oid, key, div in (
                ("1.3.6.1.4.1.14988.1.1.3.10.0", "temperature", 10.0),
                ("1.3.6.1.4.1.14988.1.1.3.11.0", "temperature", 10.0),
                ("1.3.6.1.4.1.14988.1.1.3.8.0", "voltage", 10.0),
            ):
                if key == "temperature" and health.get("temperature") is not None:
                    continue
                ok, _, val, _ = self.snmp.get(self.ip_address, self.community, oid, port=self.port)
                if ok and val is not None:
                    try:
                        v = float(val) / div
                        if key == "temperature" and -20.0 <= v <= 120.0:
                            health["temperature"] = round(v, 1)
                        elif key == "voltage" and 0.0 < v <= 100.0:
                            health["voltage_v"] = round(v, 1)
                    except (ValueError, TypeError):
                        pass
        return health

    def get_bgp_peers(self) -> List[Dict[str, Any]]:
        """Query BGP4-MIB::bgpPeerTable (1.3.6.1.2.1.15.3.1)."""
        if not self.is_snmp_responsive():
            return []

        states = self._walk_suffix_map("1.3.6.1.2.1.15.3.1.2")
        remote_ips = self._walk_suffix_map("1.3.6.1.2.1.15.3.1.7")
        remote_ases = self._walk_suffix_map("1.3.6.1.2.1.15.3.1.9")
        in_updates = self._walk_suffix_map("1.3.6.1.2.1.15.3.1.10")
        out_updates = self._walk_suffix_map("1.3.6.1.2.1.15.3.1.11")
        est_times = self._walk_suffix_map("1.3.6.1.2.1.15.3.1.16")

        peers: List[Dict[str, Any]] = []
        for suffix in sorted(set(list(states.keys()) + list(remote_ips.keys()))):
            code = str(states.get(suffix, "")).strip()
            peer_ip = str(remote_ips.get(suffix) or suffix).strip()
            try:
                asn = int(remote_ases.get(suffix) or 0)
            except (ValueError, TypeError):
                asn = 0
            try:
                up_sec = int(est_times.get(suffix) or 0)
            except (ValueError, TypeError):
                up_sec = 0
            peers.append({
                "peer_ip": peer_ip,
                "remote_as": asn,
                "state_code": code,
                "state": BGP_STATE_MAP.get(code, code or "unknown"),
                "established_seconds": up_sec,
                "in_updates": int(in_updates.get(suffix) or 0) if str(in_updates.get(suffix, "")).isdigit() else 0,
                "out_updates": int(out_updates.get(suffix) or 0) if str(out_updates.get(suffix, "")).isdigit() else 0,
            })
        return peers

    def get_ospf_neighbors(self) -> List[Dict[str, Any]]:
        """Query OSPF-MIB::ospfNbrTable (1.3.6.1.2.1.14.10.1)."""
        if not self.is_snmp_responsive():
            return []

        ips = self._walk_suffix_map("1.3.6.1.2.1.14.10.1.1")
        rtr_ids = self._walk_suffix_map("1.3.6.1.2.1.14.10.1.3")
        states = self._walk_suffix_map("1.3.6.1.2.1.14.10.1.6")

        neighbors: List[Dict[str, Any]] = []
        for suffix in sorted(set(list(ips.keys()) + list(states.keys()))):
            code = str(states.get(suffix, "")).strip()
            neighbors.append({
                "neighbor_ip": str(ips.get(suffix) or suffix).strip(),
                "router_id": str(rtr_ids.get(suffix) or "").strip(),
                "state_code": code,
                "state": OSPF_STATE_MAP.get(code, code or "unknown"),
            })
        return neighbors

    def get_vrrp_groups(self) -> List[Dict[str, Any]]:
        """Query RFC 2787 VRRP-MIB or MIKROTIK-MIB mtxrVrrpTable."""
        if not self.is_snmp_responsive():
            return []

        groups: List[Dict[str, Any]] = []
        states = self._walk_suffix_map("1.3.6.1.2.1.68.1.3.1.3")
        prios = self._walk_suffix_map("1.3.6.1.2.1.68.1.3.1.5")
        masters = self._walk_suffix_map("1.3.6.1.2.1.68.1.3.1.7")

        for suffix in sorted(states.keys()):
            parts = suffix.split(".")
            vrid = int(parts[-1]) if parts[-1].isdigit() else 0
            code = str(states.get(suffix, "")).strip()
            groups.append({
                "vrid": vrid,
                "if_index": int(parts[0]) if len(parts) >= 2 and parts[0].isdigit() else 0,
                "state": VRRP_STATE_MAP.get(code, code or "unknown"),
                "priority": int(prios.get(suffix) or 0) if str(prios.get(suffix, "")).isdigit() else 0,
                "master_ip": str(masters.get(suffix) or "").strip(),
                "source": "VRRP-MIB",
            })

        if not groups:
            mt_names = self._walk_suffix_map("1.3.6.1.4.1.14988.1.1.25.1.1.2")
            mt_vrids = self._walk_suffix_map("1.3.6.1.4.1.14988.1.1.25.1.1.3")
            mt_prios = self._walk_suffix_map("1.3.6.1.4.1.14988.1.1.25.1.1.4")
            mt_states = self._walk_suffix_map("1.3.6.1.4.1.14988.1.1.25.1.1.5")
            for suffix in sorted(mt_names.keys()):
                groups.append({
                    "name": str(mt_names.get(suffix) or "").strip(),
                    "vrid": int(mt_vrids.get(suffix) or 0) if str(mt_vrids.get(suffix, "")).isdigit() else 0,
                    "priority": int(mt_prios.get(suffix) or 0) if str(mt_prios.get(suffix, "")).isdigit() else 0,
                    "state": str(mt_states.get(suffix) or "unknown").strip(),
                    "master_ip": "",
                    "source": "MIKROTIK-MIB",
                })
        return groups

    def get_diagnostics(self) -> Dict[str, Any]:
        """Generate multi-vendor router diagnostics payload."""
        diag = super().get_diagnostics()
        bgp = self.get_bgp_peers()
        ospf = self.get_ospf_neighbors()
        vrrp = self.get_vrrp_groups()
        diag["bgp_peers"] = bgp
        diag["ospf_neighbors"] = ospf
        diag["vrrp_groups"] = vrrp
        diag["routing_summary"] = {
            "bgp_total": len(bgp),
            "bgp_established": sum(1 for p in bgp if p.get("state") == "established"),
            "ospf_total": len(ospf),
            "ospf_full": sum(1 for n in ospf if n.get("state") == "full"),
            "vrrp_total": len(vrrp),
        }
        return diag
