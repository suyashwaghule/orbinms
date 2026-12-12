"""Multi-Vendor Wireless AP, Controller & PtP Backhaul Adapter (Ubiquiti, MikroTik, Cisco, Cambium, Ruckus)."""

from typing import Any, Dict, List

from .switch import SwitchAdapter


class WirelessAdapter(SwitchAdapter):
    """SNMP telemetry & RW interface/PoE adapter for APs, WLCs, and PtP/PtMP wireless links."""

    @staticmethod
    def _to_int(val: Any) -> int:
        try:
            return int(float(str(val).strip()))
        except (ValueError, TypeError):
            return 0

    def get_radios(self) -> List[Dict[str, Any]]:
        """Discover SSIDs, frequencies/bands, client counts, and RF signal levels across vendors."""
        if not self.is_snmp_responsive():
            return []

        radios: List[Dict[str, Any]] = []

        # 1. MikroTik Wireless Station Table (MIKROTIK-MIB::mtxrWlStatTable)
        mt_ssids = self._walk_suffix_map("1.3.6.1.4.1.14988.1.1.1.1.1.5")
        if mt_ssids:
            mt_freqs = self._walk_suffix_map("1.3.6.1.4.1.14988.1.1.1.1.1.7")
            mt_tx = self._walk_suffix_map("1.3.6.1.4.1.14988.1.1.1.1.1.2")
            mt_rx = self._walk_suffix_map("1.3.6.1.4.1.14988.1.1.1.1.1.3")
            mt_sig = self._walk_suffix_map("1.3.6.1.4.1.14988.1.1.1.1.1.4")
            mt_band = self._walk_suffix_map("1.3.6.1.4.1.14988.1.1.1.1.1.8")
            clients = len(self._walk_suffix_map("1.3.6.1.4.1.14988.1.1.1.2.1.3"))
            for idx, suffix in enumerate(sorted(mt_ssids.keys())):
                radios.append({
                    "radio_id": suffix,
                    "ssid": str(mt_ssids.get(suffix) or "").strip(),
                    "band": str(mt_band.get(suffix) or "wireless").strip(),
                    "frequency_mhz": self._to_int(mt_freqs.get(suffix)),
                    "signal_dbm": self._to_int(mt_sig.get(suffix)) if suffix in mt_sig else None,
                    "noise_floor_dbm": None,
                    "tx_rate_mbps": round(self._to_int(mt_tx.get(suffix)) / 1_000_000, 1) if suffix in mt_tx else None,
                    "rx_rate_mbps": round(self._to_int(mt_rx.get(suffix)) / 1_000_000, 1) if suffix in mt_rx else None,
                    "clients": clients if idx == 0 else 0,
                    "ccq_pct": None,
                    "source": "MIKROTIK-MIB",
                })
            return radios

        # 2. Ubiquiti UniFi AP (UBNT-UniFi-MIB::unifiVapTable)
        unifi_ssids = self._walk_suffix_map("1.3.6.1.4.1.41112.1.6.1.2.1.6")
        if unifi_ssids:
            unifi_clients = self._walk_suffix_map("1.3.6.1.4.1.41112.1.6.1.2.1.8")
            for suffix in sorted(unifi_ssids.keys()):
                radios.append({
                    "radio_id": suffix,
                    "ssid": str(unifi_ssids.get(suffix) or "").strip(),
                    "band": "UniFi-VAP",
                    "frequency_mhz": None,
                    "signal_dbm": None,
                    "noise_floor_dbm": None,
                    "tx_rate_mbps": None,
                    "rx_rate_mbps": None,
                    "clients": self._to_int(unifi_clients.get(suffix)),
                    "ccq_pct": None,
                    "source": "UBNT-UniFi-MIB",
                })
            return radios

        # 3. Ubiquiti AirMAX PtP/PtMP (UBNT-AirMAX-MIB)
        air_ssids = self._walk_suffix_map("1.3.6.1.4.1.41112.1.4.5.1.2")
        if air_ssids:
            air_sig = self._walk_suffix_map("1.3.6.1.4.1.41112.1.4.5.1.5")
            air_noise = self._walk_suffix_map("1.3.6.1.4.1.41112.1.4.5.1.8")
            air_ccq = self._walk_suffix_map("1.3.6.1.4.1.41112.1.4.5.1.7")
            air_sta = self._walk_suffix_map("1.3.6.1.4.1.41112.1.4.5.1.15")
            for suffix in sorted(air_ssids.keys()):
                radios.append({
                    "radio_id": suffix,
                    "ssid": str(air_ssids.get(suffix) or "").strip(),
                    "band": "AirMAX",
                    "frequency_mhz": None,
                    "signal_dbm": self._to_int(air_sig.get(suffix)) if suffix in air_sig else None,
                    "noise_floor_dbm": self._to_int(air_noise.get(suffix)) if suffix in air_noise else None,
                    "tx_rate_mbps": None,
                    "rx_rate_mbps": None,
                    "clients": self._to_int(air_sta.get(suffix)),
                    "ccq_pct": self._to_int(air_ccq.get(suffix)) if suffix in air_ccq else None,
                    "source": "UBNT-AirMAX-MIB",
                })
            return radios

        # 4. Cisco AireOS Wireless Controller (AIRESPACE-WIRELESS-MIB)
        cisco_ssids = self._walk_suffix_map("1.3.6.1.4.1.14179.2.1.1.1.2")
        if cisco_ssids:
            ap_count = len(self._walk_suffix_map("1.3.6.1.4.1.14179.2.2.1.1.1"))
            for idx, suffix in enumerate(sorted(cisco_ssids.keys())):
                radios.append({
                    "radio_id": suffix,
                    "ssid": str(cisco_ssids.get(suffix) or "").strip(),
                    "band": "802.11",
                    "frequency_mhz": None,
                    "signal_dbm": None,
                    "noise_floor_dbm": None,
                    "tx_rate_mbps": None,
                    "rx_rate_mbps": None,
                    "clients": ap_count if idx == 0 else 0,
                    "ccq_pct": None,
                    "source": "AIRESPACE-WIRELESS-MIB",
                })

        return radios

    def get_wireless_summary(self, radios: List[Dict[str, Any]]) -> Dict[str, Any]:
        sigs = [r["signal_dbm"] for r in radios if r.get("signal_dbm") is not None]
        return {
            "radio_count": len(radios),
            "total_clients": sum(r.get("clients", 0) or 0 for r in radios),
            "avg_signal_dbm": round(sum(sigs) / len(sigs), 1) if sigs else None,
            "ssids": sorted({r["ssid"] for r in radios if r.get("ssid")}),
        }

    def get_diagnostics(self) -> Dict[str, Any]:
        """Generate Wireless AP/WLC/PtP diagnostics payload."""
        diag = super().get_diagnostics()
        radios = self.get_radios()
        diag["radios"] = radios
        diag["wireless_summary"] = self.get_wireless_summary(radios)
        return diag
