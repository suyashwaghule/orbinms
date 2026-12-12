"""Server, Hypervisor & NAS/Storage SNMP Adapter (HOST-RESOURCES-MIB, UCD-SNMP-MIB, SYNOLOGY-DISK/RAID-MIB)."""

from typing import Any, Dict, List, Optional

from .switch import SwitchAdapter

SYNOLOGY_DISK_STATUS = {
    "1": "normal",
    "2": "initialized",
    "3": "notInitialized",
    "4": "systemPartitionFailed",
    "5": "crashed",
}

SYNOLOGY_RAID_STATUS = {
    "1": "normal",
    "2": "repairing",
    "3": "migrating",
    "4": "expanding",
    "5": "deleting",
    "6": "creating",
    "7": "raidSyncing",
    "8": "raidParityChecking",
    "9": "raidAssembling",
    "10": "canceling",
    "11": "degraded",
    "12": "crashed",
}


class ServerStorageAdapter(SwitchAdapter):
    """SNMP telemetry & RW NIC adapter for Linux/Windows Servers, VMware ESXi, and Synology/QNAP NAS."""

    @staticmethod
    def _to_float(val: Any) -> Optional[float]:
        if val is None or str(val).strip() == "":
            return None
        try:
            return round(float(str(val).strip()), 2)
        except (ValueError, TypeError):
            return None

    def get_storage_and_compute(self) -> Dict[str, Any]:
        """Query CPU load averages, RAM/filesystem volumes, process count, and NAS disks/RAID arrays."""
        if not self.is_snmp_responsive():
            return {
                "cpu_cores": [],
                "cpu_avg_pct": None,
                "load_averages": [],
                "processes": None,
                "volumes": [],
                "disks": [],
                "raid_arrays": [],
                "memory_pct": None,
            }

        # 1. HOST-RESOURCES-MIB CPU cores & running process count
        hr_cpus = self._walk_suffix_map("1.3.6.1.2.1.25.3.3.1.2", max_rows=256)
        core_vals = [float(v) for v in hr_cpus.values() if self._to_float(v) is not None]
        cpu_avg = round(sum(core_vals) / len(core_vals), 1) if core_vals else None

        ok_proc, _, raw_proc, _ = self.snmp.get(self.ip_address, self.community, "1.3.6.1.2.1.25.1.6.0", port=self.port)
        proc_cnt = int(float(raw_proc)) if ok_proc and raw_proc is not None and str(raw_proc).strip().isdigit() else None

        # 2. UCD-SNMP-MIB load averages & real memory
        loads_map = self._walk_suffix_map("1.3.6.1.4.1.2021.10.1.3", max_rows=8)
        loads = [str(loads_map[k]).strip() for k in sorted(loads_map.keys())[:3]]

        ok_mt, _, mem_total, _ = self.snmp.get(self.ip_address, self.community, "1.3.6.1.4.1.2021.4.5.0", port=self.port)
        ok_ma, _, mem_avail, _ = self.snmp.get(self.ip_address, self.community, "1.3.6.1.4.1.2021.4.6.0", port=self.port)
        mem_pct = None
        if ok_mt and ok_ma and mem_total and mem_avail:
            mt_f = self._to_float(mem_total)
            ma_f = self._to_float(mem_avail)
            if mt_f and mt_f > 0 and ma_f is not None:
                mem_pct = round(((mt_f - ma_f) / mt_f) * 100.0, 1)

        # 3. HOST-RESOURCES-MIB::hrStorageTable
        st_descr = self._walk_suffix_map("1.3.6.1.2.1.25.2.3.1.3", max_rows=128)
        st_units = self._walk_suffix_map("1.3.6.1.2.1.25.2.3.1.4", max_rows=128)
        st_size = self._walk_suffix_map("1.3.6.1.2.1.25.2.3.1.5", max_rows=128)
        st_used = self._walk_suffix_map("1.3.6.1.2.1.25.2.3.1.6", max_rows=128)
        volumes: List[Dict[str, Any]] = []
        for idx in sorted(st_descr.keys()):
            label = str(st_descr.get(idx) or "").strip()
            unit = self._to_float(st_units.get(idx)) or 1024.0
            total_u = self._to_float(st_size.get(idx)) or 0.0
            used_u = self._to_float(st_used.get(idx)) or 0.0
            if total_u <= 0:
                continue
            total_gb = round((total_u * unit) / (1024.0 ** 3), 2)
            used_gb = round((used_u * unit) / (1024.0 ** 3), 2)
            pct = round((used_u / total_u) * 100.0, 1)
            if mem_pct is None and "physical memory" in label.lower():
                mem_pct = pct
            volumes.append({
                "index": idx,
                "name": label,
                "total_gb": total_gb,
                "used_gb": used_gb,
                "used_pct": pct,
            })

        # 4. Synology DSM Disks & RAID Arrays
        disk_models = self._walk_suffix_map("1.3.6.1.4.1.6574.2.1.1.3", max_rows=64)
        disk_statuses = self._walk_suffix_map("1.3.6.1.4.1.6574.2.1.1.5", max_rows=64)
        disk_temps = self._walk_suffix_map("1.3.6.1.4.1.6574.2.1.1.6", max_rows=64)
        disks: List[Dict[str, Any]] = []
        for idx in sorted(set(list(disk_models.keys()) + list(disk_statuses.keys()))):
            raw_st = str(disk_statuses.get(idx, "")).strip()
            disks.append({
                "slot": idx,
                "model": str(disk_models.get(idx) or f"Disk {idx}").strip(),
                "status": SYNOLOGY_DISK_STATUS.get(raw_st, raw_st or "unknown"),
                "temperature_c": self._to_float(disk_temps.get(idx)),
            })

        raid_names = self._walk_suffix_map("1.3.6.1.4.1.6574.3.1.1.2", max_rows=32)
        raid_statuses = self._walk_suffix_map("1.3.6.1.4.1.6574.3.1.1.3", max_rows=32)
        raid_arrays: List[Dict[str, Any]] = []
        for idx in sorted(set(list(raid_names.keys()) + list(raid_statuses.keys()))):
            raw_rs = str(raid_statuses.get(idx, "")).strip()
            raid_arrays.append({
                "index": idx,
                "name": str(raid_names.get(idx) or f"RAID-{idx}").strip(),
                "status": SYNOLOGY_RAID_STATUS.get(raw_rs, raw_rs or "unknown"),
            })

        return {
            "cpu_cores": core_vals,
            "cpu_avg_pct": cpu_avg,
            "load_averages": loads,
            "processes": proc_cnt,
            "volumes": volumes,
            "disks": disks,
            "raid_arrays": raid_arrays,
            "memory_pct": mem_pct,
        }

    def get_health(self) -> Dict[str, Any]:
        health = super().get_health()
        sc = self.get_storage_and_compute()
        if health.get("cpu_usage") is None and sc.get("cpu_avg_pct") is not None:
            health["cpu_usage"] = sc["cpu_avg_pct"]
        if health.get("memory_usage") is None and sc.get("memory_pct") is not None:
            health["memory_usage"] = sc["memory_pct"]
        disk_temps = [d["temperature_c"] for d in sc.get("disks", []) if d.get("temperature_c") is not None]
        if health.get("temperature") is None and disk_temps:
            health["temperature"] = round(max(disk_temps), 1)
        return health

    def get_diagnostics(self) -> Dict[str, Any]:
        """Generate Server / Hypervisor / NAS diagnostics payload."""
        diag = super().get_diagnostics()
        diag["compute_storage"] = self.get_storage_and_compute()
        return diag
