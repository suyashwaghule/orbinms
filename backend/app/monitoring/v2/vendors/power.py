"""Multi-Vendor UPS & Intelligent PDU Adapter (RFC 1628 UPS-MIB, APC PowerNet-MIB, Eaton XUPS-MIB, Vertiv)."""

from typing import Any, Dict, List, Optional

from .switch import SwitchAdapter

UPS_BATTERY_STATUS = {
    "1": "unknown",
    "2": "batteryNormal",
    "3": "batteryLow",
    "4": "batteryDepleted",
}

UPS_OUTPUT_SOURCE = {
    "1": "other",
    "2": "none",
    "3": "normal",
    "4": "bypass",
    "5": "battery",
    "6": "booster",
    "7": "reducer",
}

APC_OUTPUT_STATUS = {
    "1": "unknown",
    "2": "onLine",
    "3": "onBattery",
    "4": "onSmartBoost",
    "5": "timedSleeping",
    "6": "softwareBypass",
    "7": "off",
    "8": "rebooting",
    "9": "switchedBypass",
    "10": "hardwareFailureBypass",
    "11": "sleepingUntilPowerReturn",
    "12": "onSmartTrim",
}

OUTLET_STATE_MAP = {
    "1": "on",
    "2": "off",
    "3": "rebooting",
}


class PowerUpsAdapter(SwitchAdapter):
    """SNMP telemetry & guarded outlet control adapter for UPS and switched Rack PDUs."""

    @staticmethod
    def _to_float(val: Any) -> Optional[float]:
        if val is None or str(val).strip() == "":
            return None
        try:
            return round(float(str(val).strip()), 1)
        except (ValueError, TypeError):
            return None

    def _get_first_float(self, oid: str) -> Optional[float]:
        ok, _, val, _ = self.snmp.get(self.ip_address, self.community, oid, port=self.port)
        if ok and val is not None:
            return self._to_float(val)
        rows = self._walk_suffix_map(oid.rstrip(".0"), max_rows=8)
        for v in rows.values():
            parsed = self._to_float(v)
            if parsed is not None:
                return parsed
        return None

    def get_power_telemetry(self) -> Dict[str, Any]:
        """Collect standardized UPS battery, input line, and output load telemetry."""
        if not self.is_snmp_responsive():
            return {
                "mib_source": "UPS-MIB",
                "battery_status": "unknown",
                "battery_charge_pct": None,
                "estimated_minutes_remaining": None,
                "battery_temp_c": None,
                "input_voltage_v": None,
                "input_freq_hz": None,
                "output_source": "unknown",
                "output_load_pct": None,
            }

        data: Dict[str, Any] = {
            "mib_source": "UPS-MIB",
            "battery_status": "unknown",
            "battery_charge_pct": self._get_first_float("1.3.6.1.2.1.33.1.2.4.0"),
            "estimated_minutes_remaining": self._get_first_float("1.3.6.1.2.1.33.1.2.3.0"),
            "battery_temp_c": self._get_first_float("1.3.6.1.2.1.33.1.2.7.0"),
            "input_voltage_v": self._get_first_float("1.3.6.1.2.1.33.1.3.3.1.3"),
            "input_freq_hz": None,
            "output_source": "unknown",
            "output_load_pct": self._get_first_float("1.3.6.1.2.1.33.1.4.4.1.5"),
        }

        freq_raw = self._get_first_float("1.3.6.1.2.1.33.1.3.3.1.2")
        if freq_raw is not None:
            data["input_freq_hz"] = round(freq_raw / 10.0, 1) if freq_raw > 100 else freq_raw

        ok_bat, _, bat_raw, _ = self.snmp.get(self.ip_address, self.community, "1.3.6.1.2.1.33.1.2.1.0", port=self.port)
        if ok_bat and bat_raw is not None:
            data["battery_status"] = UPS_BATTERY_STATUS.get(str(bat_raw).strip(), str(bat_raw).strip())

        ok_out, _, out_raw, _ = self.snmp.get(self.ip_address, self.community, "1.3.6.1.2.1.33.1.4.1.0", port=self.port)
        if ok_out and out_raw is not None:
            data["output_source"] = UPS_OUTPUT_SOURCE.get(str(out_raw).strip(), str(out_raw).strip())

        # APC PowerNet-MIB fallback when RFC 1628 scalars are absent
        if data["battery_charge_pct"] is None:
            apc_cap = self._get_first_float("1.3.6.1.4.1.318.1.1.1.2.2.1.0")
            if apc_cap is not None:
                data["mib_source"] = "PowerNet-MIB"
                data["battery_charge_pct"] = apc_cap
                data["battery_temp_c"] = self._get_first_float("1.3.6.1.4.1.318.1.1.1.2.2.2.0")
                data["input_voltage_v"] = self._get_first_float("1.3.6.1.4.1.318.1.1.1.3.2.1.0")
                data["output_load_pct"] = self._get_first_float("1.3.6.1.4.1.318.1.1.1.4.2.3.0")
                ok_apc, _, apc_st, _ = self.snmp.get(self.ip_address, self.community, "1.3.6.1.4.1.318.1.1.1.4.1.1.0", port=self.port)
                if ok_apc and apc_st is not None:
                    data["output_source"] = APC_OUTPUT_STATUS.get(str(apc_st).strip(), str(apc_st).strip())
                    data["battery_status"] = "batteryNormal" if str(apc_st).strip() == "2" else data["output_source"]

        # Eaton XUPS-MIB fallback
        if data["battery_charge_pct"] is None:
            eaton_cap = self._get_first_float("1.3.6.1.4.1.534.1.2.4.0")
            if eaton_cap is not None:
                data["mib_source"] = "XUPS-MIB"
                data["battery_charge_pct"] = eaton_cap
                data["output_load_pct"] = self._get_first_float("1.3.6.1.4.1.534.1.4.1.0")
                data["input_voltage_v"] = self._get_first_float("1.3.6.1.4.1.534.1.3.4.1.2")

        return data

    def get_pdu_outlets(self) -> List[Dict[str, Any]]:
        """Query switched PDU outlet states & names (APC PowerNet-MIB rPDU2 / sPDU)."""
        if not self.is_snmp_responsive():
            return []

        states = self._walk_suffix_map("1.3.6.1.4.1.318.1.1.26.9.2.3.1.5")
        if states:
            names = self._walk_suffix_map("1.3.6.1.4.1.318.1.1.12.3.5.1.1.2")
            ctl_base = "1.3.6.1.4.1.318.1.1.26.9.2.4.1.5"
        else:
            states = self._walk_suffix_map("1.3.6.1.4.1.318.1.1.4.4.2.1.3")
            names = self._walk_suffix_map("1.3.6.1.4.1.318.1.1.4.5.2.1.3")
            ctl_base = "1.3.6.1.4.1.318.1.1.4.4.2.1.3"

        outlets: List[Dict[str, Any]] = []
        for suffix in sorted(states.keys()):
            raw_st = str(states.get(suffix, "")).strip()
            outlets.append({
                "outlet_key": suffix,
                "name": str(names.get(suffix) or f"Outlet {suffix}").strip(),
                "state": OUTLET_STATE_MAP.get(raw_st, raw_st or "unknown"),
                "control_oid": f"{ctl_base}.{suffix}",
                "source": "PowerNet-MIB",
            })
        return outlets

    def get_health(self) -> Dict[str, Any]:
        health = super().get_health()
        pwr = self.get_power_telemetry()
        if health.get("temperature") is None and pwr.get("battery_temp_c") is not None:
            health["temperature"] = pwr["battery_temp_c"]
        if health.get("cpu_usage") is None and pwr.get("output_load_pct") is not None:
            health["load_pct"] = pwr["output_load_pct"]
        return health

    def get_diagnostics(self) -> Dict[str, Any]:
        """Generate UPS/PDU diagnostics combining power telemetry, outlets, and management port."""
        diag = super().get_diagnostics()
        diag["power"] = self.get_power_telemetry()
        diag["outlets"] = self.get_pdu_outlets()
        return diag
