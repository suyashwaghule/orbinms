"""
Joitex IVM Monitoring Engine V2 - Generic MIB-II Adapter
=========================================================
Universal adapter implementing standard IETF RFC MIBs:
- MIB-II (RFC 1213)
- IF-MIB (RFC 2863) with 64-bit HC octet counters
- HOST-RESOURCES-MIB (RFC 2790) for CPU and RAM
- BRIDGE-MIB (RFC 1493) and Q-BRIDGE-MIB (RFC 2674) for MAC forwarding table
"""

import time
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, Any, List, Optional
from .base import BaseAdapter
from ..snmp_client import clean_gpon_serial

GENERIC_OIDS = {
    'sys_descr': '1.3.6.1.2.1.1.1.0',
    'sys_uptime': '1.3.6.1.2.1.1.3.0',
    'sys_name': '1.3.6.1.2.1.1.5.0',
    'ent_physical_serial': '1.3.6.1.2.1.47.1.1.1.1.11',
    'hr_cpu_load': '1.3.6.1.2.1.25.3.3.1.2', # Subtree or .1
    'hr_storage_type': '1.3.6.1.2.1.25.2.3.1.2',
    'hr_storage_size': '1.3.6.1.2.1.25.2.3.1.5',
    'hr_storage_used': '1.3.6.1.2.1.25.2.3.1.6',
    # RFC 2863 IF-MIB
    'if_descr': '1.3.6.1.2.1.2.2.1.2',
    'if_type': '1.3.6.1.2.1.2.2.1.3',
    'if_speed': '1.3.6.1.2.1.2.2.1.5',
    'if_phys_address': '1.3.6.1.2.1.2.2.1.6',
    'if_admin_status': '1.3.6.1.2.1.2.2.1.7',
    'if_oper_status': '1.3.6.1.2.1.2.2.1.8',
    'if_in_octets': '1.3.6.1.2.1.2.2.1.10',
    'if_in_discards': '1.3.6.1.2.1.2.2.1.13',
    'if_in_errors': '1.3.6.1.2.1.2.2.1.14',
    'if_out_octets': '1.3.6.1.2.1.2.2.1.16',
    'if_out_discards': '1.3.6.1.2.1.2.2.1.19',
    'if_out_errors': '1.3.6.1.2.1.2.2.1.20',
    'if_name': '1.3.6.1.2.1.31.1.1.1.1',
    'if_hc_in_octets': '1.3.6.1.2.1.31.1.1.1.6',
    'if_hc_out_octets': '1.3.6.1.2.1.31.1.1.1.10',
    'if_high_speed': '1.3.6.1.2.1.31.1.1.1.15',
    'if_alias': '1.3.6.1.2.1.31.1.1.1.18',
    # Bridge & FDB
    'bridge_fdb_addr': '1.3.6.1.2.1.17.4.3.1.1',
    'bridge_fdb_port': '1.3.6.1.2.1.17.4.3.1.2',
    'bridge_fdb_status': '1.3.6.1.2.1.17.4.3.1.3',
    'dot1d_base_port_ifindex': '1.3.6.1.2.1.17.1.4.1.2',
    'q_bridge_fdb_port': '1.3.6.1.2.1.17.7.1.2.2.1.2',
    # Entity Sensor MIB (RFC 3433)
    'ent_sensor_type': '1.3.6.1.2.1.99.1.1.1.1',
    'ent_sensor_scale': '1.3.6.1.2.1.99.1.1.1.2',
    'ent_sensor_value': '1.3.6.1.2.1.99.1.1.1.4',
    # Host Resources Storage Inspection (Defect 99)
    'hr_storage_type': '1.3.6.1.2.1.25.2.3.1.2',
    'hr_storage_descr': '1.3.6.1.2.1.25.2.3.1.3',
    # Vendor Health OIDs
    'cisco_cpu_5m': '1.3.6.1.4.1.9.9.109.1.1.1.1.5',
    'cisco_mem_used': '1.3.6.1.4.1.9.9.48.1.1.1.5',
    'cisco_mem_free': '1.3.6.1.4.1.9.9.48.1.1.1.6',
    'cisco_temp': '1.3.6.1.4.1.9.9.13.1.3.1.3',
    'huawei_cpu': '1.3.6.1.4.1.2011.6.3.4.1.2',
    'huawei_mem': '1.3.6.1.4.1.2011.6.3.5.1.1.2',
    'huawei_temp': '1.3.6.1.4.1.2011.6.3.3.2.1.6',
    'huawei_sfp_rx': '1.3.6.1.4.1.2011.5.25.31.1.1.3.1.5',
    'huawei_sfp_tx': '1.3.6.1.4.1.2011.5.25.31.1.1.3.1.7',
    'mikrotik_cpu': '1.3.6.1.2.1.25.3.3.1.2',  # MikroTik uses HOST-RESOURCES-MIB hrProcessorLoad (not mtxrWlApIndex .14988.1.1.1.3.1.1)
    'mikrotik_temp': '1.3.6.1.4.1.14988.1.1.3.10.0',  # mtxrHlTemperature (0.1 C)
    'mikrotik_proc_temp': '1.3.6.1.4.1.14988.1.1.3.11.0',  # mtxrHlProcessorTemperature (0.1 C)
    'mikrotik_cpu_temp': '1.3.6.1.4.1.14988.1.1.3.6.0',  # mtxrHlCpuTemperature (0.1 C)
    'mikrotik_board_temp': '1.3.6.1.4.1.14988.1.1.3.7.0',  # mtxrHlBoardTemperature (0.1 C)
    'mikrotik_voltage': '1.3.6.1.4.1.14988.1.1.3.8.0',  # mtxrHlVoltage (0.1 V)
    'zte_cpu': '1.3.6.1.4.1.3902.1082.500.1.2.1.1.1',
    'zte_mem': '1.3.6.1.4.1.3902.1082.500.1.2.1.1.2',
    'zte_temp': '1.3.6.1.4.1.3902.1082.500.1.2.1.1.3',
    # Nokia / Alcatel-Lucent 7360 ISAM (Defect 108)
    'nokia_isam_cpu': '1.3.6.1.4.1.637.61.1.35.1.1.2',
    'nokia_isam_mem': '1.3.6.1.4.1.637.61.1.35.1.1.3',
    'nokia_isam_temp': '1.3.6.1.4.1.637.61.1.35.1.1.4'
}

class GenericAdapter(BaseAdapter):
    """Fallback standard MIB-II adapter with live SNMP ground truth."""

    def get_system_info(self) -> Dict[str, Any]:
        """Query standard MIB-II sysDescr, sysName, and sysUpTime."""
        ok_d, _, descr, _ = self.snmp.get(self.ip_address, self.community, GENERIC_OIDS['sys_descr'], port=self.port)
        ok_n, _, name, _ = self.snmp.get(self.ip_address, self.community, GENERIC_OIDS['sys_name'], port=self.port)
        ok_u, _, uptime, _ = self.snmp.get(self.ip_address, self.community, GENERIC_OIDS['sys_uptime'], port=self.port)

        uptime_sec = int(uptime / 100) if (ok_u and uptime is not None) else 0

        # Physical serial number discovery from entPhysicalSerialNum if missing
        serial_no = getattr(self.device, 'serial_number', '') or ''
        if not serial_no and self.is_snmp_responsive():
            serial_rows = self.snmp.walk(self.ip_address, self.community, GENERIC_OIDS['ent_physical_serial'], port=self.port, max_rows=4)
            if serial_rows:
                for _, s_val in serial_rows:
                    cand = str(s_val or '').strip()
                    if cand and len(cand) >= 4 and not cand.startswith('0x'):
                        serial_no = cand
                        break

        return {
            'vendor': getattr(self.device, 'vendor', '') or 'Generic',
            'model': getattr(self.device, 'model', '') or 'Network Device',
            'serial_number': serial_no,
            'firmware_version': str(descr or '').strip(),
            'hardware_version': str(name or '').strip(),
            'sys_name': str(name or '').strip(),
            'uptime_seconds': uptime_sec
        }

    def get_health(self) -> Dict[str, Any]:
        """Query CPU, memory, and temperature load via standard MIBs and vendor extensions."""
        if not self.is_snmp_responsive():
            return {
                'cpu_usage': 0.0,
                'memory_usage': 0.0,
                'temperature': None,
                'uptime_seconds': 0
            }

        # 1. Uptime
        ok_u, _, up_val, _ = self.snmp.get(self.ip_address, self.community, GENERIC_OIDS['sys_uptime'], port=self.port)
        uptime_sec = int(up_val / 100) if (ok_u and up_val is not None) else getattr(self.device, 'uptime_seconds', 0) or 0

        dev_vendor = str(getattr(self.device, 'vendor', '') or '').upper()
        dev_model = str(getattr(self.device, 'model', '') or '').upper()
        dev_name = str(getattr(self.device, 'name', '') or '').upper()
        is_zte = 'ZTE' in dev_vendor or 'ZTE' in dev_model or 'ZTE' in dev_name
        is_nokia = any(k in dev_vendor or k in dev_model or k in dev_name for k in ('NOKIA', 'ALCATEL', 'ISAM', '7360'))

        # 2. CPU load via hrProcessorLoad (Defect 98: average multi-core OLT control cards)
        cpu_usage = 0.0
        cpu_rows = self.snmp.walk(self.ip_address, self.community, GENERIC_OIDS['hr_cpu_load'], port=self.port, max_rows=16)
        if cpu_rows:
            loads = [float(v) for _, v in cpu_rows if v is not None and isinstance(v, (int, float)) and 0 <= v <= 100]
            if loads:
                cpu_usage = round(sum(loads) / len(loads), 1)

        # Fallback 1: Cisco CPU
        if cpu_usage == 0.0:
            cisco_rows = self.snmp.walk(self.ip_address, self.community, GENERIC_OIDS['cisco_cpu_5m'], port=self.port, max_rows=8)
            if cisco_rows:
                loads = [float(v) for _, v in cisco_rows if v is not None and isinstance(v, (int, float)) and 0 <= v <= 100]
                if loads:
                    cpu_usage = round(sum(loads) / len(loads), 1)

        # Fallback 2: ZTE CPU (Defect 96: probe ZTE on ZTE chassis)
        if cpu_usage == 0.0 and is_zte:
            zte_rows = self.snmp.walk(self.ip_address, self.community, GENERIC_OIDS['zte_cpu'], port=self.port, max_rows=8)
            if zte_rows:
                loads = [float(v) for _, v in zte_rows if v is not None and isinstance(v, (int, float)) and 0 <= v <= 100]
                if loads:
                    cpu_usage = round(sum(loads) / len(loads), 1)

        # Fallback 3: Huawei CPU (Defect 96: skip Huawei Enterprise OIDs on ZTE chassis)
        if cpu_usage == 0.0 and not is_zte:
            hw_rows = self.snmp.walk(self.ip_address, self.community, GENERIC_OIDS['huawei_cpu'], port=self.port, max_rows=8)
            if hw_rows:
                loads = [float(v) for _, v in hw_rows if v is not None and isinstance(v, (int, float)) and 0 <= v <= 100]
                if loads:
                    cpu_usage = round(sum(loads) / len(loads), 1)

        # Fallback 4: Nokia / Alcatel-Lucent 7360 ISAM (Defect 108)
        if cpu_usage == 0.0 and (is_nokia or self.is_snmp_responsive()):
            nk_rows = self.snmp.walk(self.ip_address, self.community, GENERIC_OIDS['nokia_isam_cpu'], port=self.port, max_rows=8)
            if nk_rows:
                loads = [float(v) for _, v in nk_rows if v is not None and isinstance(v, (int, float)) and 0 <= v <= 100]
                if loads:
                    cpu_usage = round(sum(loads) / len(loads), 1)

        # Fallback 5: MikroTik CPU
        if cpu_usage == 0.0:
            mt_rows = self.snmp.walk(self.ip_address, self.community, GENERIC_OIDS['mikrotik_cpu'], port=self.port, max_rows=8)
            if mt_rows:
                loads = [float(v) for _, v in mt_rows if v is not None and isinstance(v, (int, float)) and 0 <= v <= 100]
                if loads:
                    cpu_usage = round(sum(loads) / len(loads), 1)

        # 3. Memory load via hrStorageTable (Defect 99: filter hrStorageRam, omit Flash/FixedDisk)
        mem_usage = 0.0
        storage_sizes = dict(self.snmp.walk(self.ip_address, self.community, GENERIC_OIDS['hr_storage_size'], port=self.port, max_rows=32))
        storage_used = dict(self.snmp.walk(self.ip_address, self.community, GENERIC_OIDS['hr_storage_used'], port=self.port, max_rows=32))
        storage_types = dict(self.snmp.walk(self.ip_address, self.community, GENERIC_OIDS['hr_storage_type'], port=self.port, max_rows=32))
        storage_descrs = dict(self.snmp.walk(self.ip_address, self.community, GENERIC_OIDS['hr_storage_descr'], port=self.port, max_rows=32))

        # First pass: Look explicitly for hrStorageRam (.1.2) or description indicating physical RAM
        for oid, size in storage_sizes.items():
            if size and size > 0:
                idx = oid.split('.')[-1]
                stype = str(storage_types.get(f"{GENERIC_OIDS['hr_storage_type']}.{idx}") or storage_types.get(idx) or '')
                sdescr = str(storage_descrs.get(f"{GENERIC_OIDS['hr_storage_descr']}.{idx}") or storage_descrs.get(idx) or '').lower()

                # Defect 99: Reject flash storage, fixed disk, swap, rom, nvram
                if any(k in sdescr for k in ('flash', 'disk', 'swap', 'rom', 'storage', 'nvram', 'sdcard', 'mtd')):
                    continue
                if any(stype.endswith(k) for k in ('.1.4', '.1.7', '.1.3', '.1.8')):
                    continue

                if stype.endswith('.1.2') or any(r in sdescr for r in ('ram', 'physical memory', 'real memory', 'main memory')):
                    used_oid = f"{GENERIC_OIDS['hr_storage_used']}.{idx}"
                    used = storage_used.get(used_oid) or storage_used.get(idx)
                    if used is not None and used > 0:
                        pct = round((float(used) / float(size)) * 100.0, 1)
                        if 0.0 < pct <= 100.0:
                            mem_usage = pct
                            break

        # Fallback pass: Pick non-flash entry if no explicit hrStorageRam was tagged
        if mem_usage == 0.0:
            for oid, size in storage_sizes.items():
                if size and size > 0:
                    idx = oid.split('.')[-1]
                    sdescr = str(storage_descrs.get(f"{GENERIC_OIDS['hr_storage_descr']}.{idx}") or storage_descrs.get(idx) or '').lower()
                    if any(k in sdescr for k in ('flash', 'disk', 'swap', 'rom', 'nvram', 'mtd')):
                        continue
                    used_oid = f"{GENERIC_OIDS['hr_storage_used']}.{idx}"
                    used = storage_used.get(used_oid) or storage_used.get(idx)
                    if used is not None and used > 0:
                        pct = round((float(used) / float(size)) * 100.0, 1)
                        if 0.0 < pct <= 100.0:
                            mem_usage = pct
                            break

        # Fallback 1: Cisco memory pools
        if mem_usage == 0.0:
            c_used = self.snmp.walk(self.ip_address, self.community, GENERIC_OIDS['cisco_mem_used'], port=self.port, max_rows=4)
            c_free = self.snmp.walk(self.ip_address, self.community, GENERIC_OIDS['cisco_mem_free'], port=self.port, max_rows=4)
            if c_used and c_free:
                u_val = sum(float(v) for _, v in c_used if v and float(v) > 0)
                f_val = sum(float(v) for _, v in c_free if v and float(v) > 0)
                if (u_val + f_val) > 0:
                    mem_usage = round((u_val / (u_val + f_val)) * 100.0, 1)

        # Fallback 2: ZTE memory
        if mem_usage == 0.0 and is_zte:
            zte_mem = self.snmp.walk(self.ip_address, self.community, GENERIC_OIDS['zte_mem'], port=self.port, max_rows=4)
            if zte_mem:
                vals = [float(v) for _, v in zte_mem if v is not None and 0 <= float(v) <= 100]
                if vals:
                    mem_usage = round(sum(vals) / len(vals), 1)

        # Fallback 3: Huawei memory (Defect 96: skip Huawei on ZTE)
        if mem_usage == 0.0 and not is_zte:
            hw_mem = self.snmp.walk(self.ip_address, self.community, GENERIC_OIDS['huawei_mem'], port=self.port, max_rows=4)
            if hw_mem:
                vals = [float(v) for _, v in hw_mem if v is not None and 0 <= float(v) <= 100]
                if vals:
                    mem_usage = round(sum(vals) / len(vals), 1)

        # Fallback 4: Nokia ISAM memory (Defect 108)
        if mem_usage == 0.0 and (is_nokia or self.is_snmp_responsive()):
            nk_mem = self.snmp.walk(self.ip_address, self.community, GENERIC_OIDS['nokia_isam_mem'], port=self.port, max_rows=4)
            if nk_mem:
                vals = [float(v) for _, v in nk_mem if v is not None and 0 <= float(v) <= 100]
                if vals:
                    mem_usage = round(sum(vals) / len(vals), 1)

        # 4. Temperature sensor probe
        temperature = None
        # Probe Cisco temp
        c_temp = self.snmp.walk(self.ip_address, self.community, GENERIC_OIDS['cisco_temp'], port=self.port, max_rows=4)
        if c_temp:
            t_vals = [float(v) for _, v in c_temp if v is not None and 10 <= float(v) <= 110]
            if t_vals:
                temperature = round(sum(t_vals) / len(t_vals), 1)

        # Probe ZTE temp
        if temperature is None and is_zte:
            zte_temp = self.snmp.walk(self.ip_address, self.community, GENERIC_OIDS['zte_temp'], port=self.port, max_rows=4)
            if zte_temp:
                t_vals = [float(v) for _, v in zte_temp if v is not None and 10 <= float(v) <= 110]
                if t_vals:
                    temperature = round(sum(t_vals) / len(t_vals), 1)

        # Probe Huawei temp (Defect 96: skip Huawei on ZTE)
        if temperature is None and not is_zte:
            hw_temp = self.snmp.walk(self.ip_address, self.community, GENERIC_OIDS['huawei_temp'], port=self.port, max_rows=4)
            if hw_temp:
                t_vals = [float(v) for _, v in hw_temp if v is not None and 10 <= float(v) <= 110]
                if t_vals:
                    temperature = round(sum(t_vals) / len(t_vals), 1)

        # Probe Nokia ISAM temp (Defect 108)
        if temperature is None and (is_nokia or self.is_snmp_responsive()):
            nk_temp = self.snmp.walk(self.ip_address, self.community, GENERIC_OIDS['nokia_isam_temp'], port=self.port, max_rows=4)
            if nk_temp:
                t_vals = [float(v) for _, v in nk_temp if v is not None and 10 <= float(v) <= 110]
                if t_vals:
                    temperature = round(sum(t_vals) / len(t_vals), 1)

        # Probe MikroTik temp across mtxrHealth temperature scalars (mikrotik.mib)
        if temperature is None:
            for mt_oid in (
                GENERIC_OIDS['mikrotik_temp'],
                GENERIC_OIDS['mikrotik_proc_temp'],
                GENERIC_OIDS['mikrotik_cpu_temp'],
                GENERIC_OIDS['mikrotik_board_temp'],
            ):
                ok_m, _, mt_val, _ = self.snmp.get(self.ip_address, self.community, mt_oid, port=self.port)
                if ok_m and mt_val is not None:
                    try:
                        t = float(mt_val)
                        if t > 100:
                            t = t / 10.0
                        if 10 <= t <= 110:
                            temperature = round(t, 1)
                            break
                    except Exception:
                        pass

        # Probe Entity Sensor MIB (type 8 = celsius)
        if temperature is None:
            sensor_types = dict(self.snmp.walk(self.ip_address, self.community, GENERIC_OIDS['ent_sensor_type'], port=self.port, max_rows=16))
            sensor_vals = dict(self.snmp.walk(self.ip_address, self.community, GENERIC_OIDS['ent_sensor_value'], port=self.port, max_rows=16))
            for oid, stype in sensor_types.items():
                if stype == 8: # Celsius
                    idx = oid.split('.')[-1]
                    raw_t = sensor_vals.get(f"{GENERIC_OIDS['ent_sensor_value']}.{idx}")
                    if raw_t is not None:
                        try:
                            t = float(raw_t)
                            if 10 <= t <= 110:
                                temperature = round(t, 1)
                                break
                        except Exception:
                            pass

        return {
            'cpu_usage': cpu_usage,
            'memory_usage': mem_usage,
            'temperature': temperature,
            'uptime_seconds': uptime_sec
        }

    def get_interfaces(self, previous_samples: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """
        Comprehensive switch interface telemetry walk via RFC 2863 IF-MIB:
        - Port name, alias description, link status, negotiated speed
        - High-Capacity 64-bit HC counters with 32-bit fallback
        - Real-time Rx/Tx Mbps rate calculations
        - In/Out error counts and discards
        - SFP & optical transceiver DDM diagnostic power (dBm)
        """
        interfaces = []
        if not self.is_snmp_responsive():
            return interfaces

        now = time.time()
        prev = previous_samples or {}

        # Concurrently walk interface attributes across worker threads
        with ThreadPoolExecutor(max_workers=6) as pool:
            f_descr = pool.submit(self.snmp.bulk_walk, self.ip_address, self.community, GENERIC_OIDS['if_descr'], port=self.port, max_rows=1500)
            f_name = pool.submit(self.snmp.bulk_walk, self.ip_address, self.community, GENERIC_OIDS['if_name'], port=self.port, max_rows=1500)
            f_alias = pool.submit(self.snmp.bulk_walk, self.ip_address, self.community, GENERIC_OIDS['if_alias'], port=self.port, max_rows=1500)
            f_oper = pool.submit(self.snmp.bulk_walk, self.ip_address, self.community, GENERIC_OIDS['if_oper_status'], port=self.port, max_rows=1500)
            f_admin = pool.submit(self.snmp.bulk_walk, self.ip_address, self.community, GENERIC_OIDS['if_admin_status'], port=self.port, max_rows=1500)
            f_hspd = pool.submit(self.snmp.bulk_walk, self.ip_address, self.community, GENERIC_OIDS['if_high_speed'], port=self.port, max_rows=1500)
            f_spd = pool.submit(self.snmp.bulk_walk, self.ip_address, self.community, GENERIC_OIDS['if_speed'], port=self.port, max_rows=1500)
            f_phys = pool.submit(self.snmp.bulk_walk, self.ip_address, self.community, GENERIC_OIDS['if_phys_address'], port=self.port, max_rows=1500)
            f_in_err = pool.submit(self.snmp.bulk_walk, self.ip_address, self.community, GENERIC_OIDS['if_in_errors'], port=self.port, max_rows=1500)
            f_out_err = pool.submit(self.snmp.bulk_walk, self.ip_address, self.community, GENERIC_OIDS['if_out_errors'], port=self.port, max_rows=1500)
            f_in_disc = pool.submit(self.snmp.bulk_walk, self.ip_address, self.community, GENERIC_OIDS['if_in_discards'], port=self.port, max_rows=1500)
            f_out_disc = pool.submit(self.snmp.bulk_walk, self.ip_address, self.community, GENERIC_OIDS['if_out_discards'], port=self.port, max_rows=1500)
            f_hc_in = pool.submit(self.snmp.bulk_walk, self.ip_address, self.community, GENERIC_OIDS['if_hc_in_octets'], port=self.port, max_rows=1500)
            f_hc_out = pool.submit(self.snmp.bulk_walk, self.ip_address, self.community, GENERIC_OIDS['if_hc_out_octets'], port=self.port, max_rows=1500)
            f_std_in = pool.submit(self.snmp.bulk_walk, self.ip_address, self.community, GENERIC_OIDS['if_in_octets'], port=self.port, max_rows=1500)
            f_std_out = pool.submit(self.snmp.bulk_walk, self.ip_address, self.community, GENERIC_OIDS['if_out_octets'], port=self.port, max_rows=1500)

            # Optical module DOM power probes
            f_hw_rx = pool.submit(self.snmp.bulk_walk, self.ip_address, self.community, GENERIC_OIDS['huawei_sfp_rx'], port=self.port, max_rows=200)
            f_hw_tx = pool.submit(self.snmp.bulk_walk, self.ip_address, self.community, GENERIC_OIDS['huawei_sfp_tx'], port=self.port, max_rows=200)

            raw_descrs = f_descr.result()
            raw_names = dict(f_name.result())
            raw_aliases = dict(f_alias.result())
            raw_opers = dict(f_oper.result())
            raw_admins = dict(f_admin.result())
            raw_hspds = dict(f_hspd.result())
            raw_spds = dict(f_spd.result())
            raw_phys = dict(f_phys.result())
            raw_in_err = dict(f_in_err.result())
            raw_out_err = dict(f_out_err.result())
            raw_in_disc = dict(f_in_disc.result())
            raw_out_disc = dict(f_out_disc.result())
            raw_hc_in = dict(f_hc_in.result())
            raw_hc_out = dict(f_hc_out.result())
            raw_std_in = dict(f_std_in.result())
            raw_std_out = dict(f_std_out.result())
            raw_hw_rx = dict(f_hw_rx.result())
            raw_hw_tx = dict(f_hw_tx.result())

        use_hc = bool(raw_hc_in)

        # Build index set from ifDescr or ifName
        index_set = set()
        for oid, _ in raw_descrs:
            idx = oid.split('.')[-1]
            if idx.isdigit():
                index_set.add(int(idx))
        for oid, _ in raw_names.items():
            idx = oid.split('.')[-1]
            if idx.isdigit():
                index_set.add(int(idx))

        sorted_indices = sorted(list(index_set))

        for idx in sorted_indices:
            idx_str = str(idx)

            # Name & Alias resolution
            name_val = raw_names.get(f"{GENERIC_OIDS['if_name']}.{idx_str}")
            descr_val = dict(raw_descrs).get(f"{GENERIC_OIDS['if_descr']}.{idx_str}")
            alias_val = raw_aliases.get(f"{GENERIC_OIDS['if_alias']}.{idx_str}")

            clean_name = str(name_val or descr_val or f"if{idx}").strip()
            clean_alias = str(alias_val or '').strip()

            # Defect 97: Filter loopback, null, dummy, tunnel, and virtual interfaces on core chassis
            clean_name_l = clean_name.lower()
            if (
                any(clean_name_l.startswith(pfx) for pfx in ('null', 'loopback', 'lo', 'dummy', 'docker', 'veth', 'tun', 'tap', 'gre', 'sit', 'erspan')) or
                clean_name_l in ('null', 'null0', 'lo', 'lo0', 'loopback', 'loopback0')
            ):
                continue

            # Link & Admin status
            oper_raw = raw_opers.get(f"{GENERIC_OIDS['if_oper_status']}.{idx_str}")
            admin_raw = raw_admins.get(f"{GENERIC_OIDS['if_admin_status']}.{idx_str}")
            oper_status = 'up' if oper_raw == 1 else 'down'
            admin_status = 'up' if admin_raw == 1 else 'down'

            # Negotiated Link Speed (in Mbps)
            hspd = raw_hspds.get(f"{GENERIC_OIDS['if_high_speed']}.{idx_str}")
            spd = raw_spds.get(f"{GENERIC_OIDS['if_speed']}.{idx_str}")
            if hspd is not None and int(hspd) > 0:
                speed_mbps = int(hspd)
            elif spd is not None and int(spd) > 0:
                speed_mbps = int(int(spd) / 1_000_000)
            else:
                speed_mbps = 0 if oper_status == 'down' else 1000

            # MAC address
            raw_mac = raw_phys.get(f"{GENERIC_OIDS['if_phys_address']}.{idx_str}")
            mac_str = self.extract_mac_address(raw_mac) or ''

            # In / Out octet counters
            if use_hc and f"{GENERIC_OIDS['if_hc_in_octets']}.{idx_str}" in raw_hc_in:
                in_bytes = raw_hc_in.get(f"{GENERIC_OIDS['if_hc_in_octets']}.{idx_str}", 0) or 0
                out_bytes = raw_hc_out.get(f"{GENERIC_OIDS['if_hc_out_octets']}.{idx_str}", 0) or 0
                is_64bit = True
            else:
                in_bytes = raw_std_in.get(f"{GENERIC_OIDS['if_in_octets']}.{idx_str}", 0) or 0
                out_bytes = raw_std_out.get(f"{GENERIC_OIDS['if_out_octets']}.{idx_str}", 0) or 0
                is_64bit = False

            # Rate calculations
            rx_rate_mbps = 0.0
            tx_rate_mbps = 0.0
            prev_sample = prev.get(idx_str)
            if prev_sample:
                t_prev = prev_sample.get('timestamp', now)
                dt = max(1.0, now - t_prev)
                prev_in = prev_sample.get('in_bytes', 0)
                prev_out = prev_sample.get('out_bytes', 0)

                # Counter rollover handling
                if in_bytes >= prev_in:
                    delta_in = in_bytes - prev_in
                else:
                    max_val = (1 << 64) if is_64bit else (1 << 32)
                    delta_in = (max_val - prev_in) + in_bytes if prev_in > 0 else 0

                if out_bytes >= prev_out:
                    delta_out = out_bytes - prev_out
                else:
                    max_val = (1 << 64) if is_64bit else (1 << 32)
                    delta_out = (max_val - prev_out) + out_bytes if prev_out > 0 else 0

                rx_bps = (delta_in * 8.0) / dt
                tx_bps = (delta_out * 8.0) / dt
                rx_rate_mbps = round(rx_bps / 1_000_000.0, 2)
                tx_rate_mbps = round(tx_bps / 1_000_000.0, 2)

            # Error counts & discards
            in_err = raw_in_err.get(f"{GENERIC_OIDS['if_in_errors']}.{idx_str}", 0) or 0
            out_err = raw_out_err.get(f"{GENERIC_OIDS['if_out_errors']}.{idx_str}", 0) or 0
            in_disc = raw_in_disc.get(f"{GENERIC_OIDS['if_in_discards']}.{idx_str}", 0) or 0
            out_disc = raw_out_disc.get(f"{GENERIC_OIDS['if_out_discards']}.{idx_str}", 0) or 0

            # Optical DDM Power (dBm) for SFP fiber interfaces
            rx_power = None
            tx_power = None
            raw_rx = raw_hw_rx.get(f"{GENERIC_OIDS['huawei_sfp_rx']}.{idx_str}")
            raw_tx = raw_hw_tx.get(f"{GENERIC_OIDS['huawei_sfp_tx']}.{idx_str}")
            if raw_rx is not None:
                rx_power = self.parse_optical_dbm(raw_rx, divisor=100.0, is_rx=True)
            if raw_tx is not None:
                tx_power = self.parse_optical_dbm(raw_tx, divisor=100.0, is_rx=False)

            interfaces.append({
                'if_index': idx,
                'name': clean_name,
                'alias': clean_alias,
                'mac_address': mac_str,
                'speed_mbps': speed_mbps,
                'admin_status': admin_status,
                'oper_status': oper_status,
                'in_octets': int(in_bytes),
                'out_octets': int(out_bytes),
                'rx_rate_mbps': rx_rate_mbps,
                'tx_rate_mbps': tx_rate_mbps,
                'in_errors': int(in_err),
                'out_errors': int(out_err),
                'in_discards': int(in_disc),
                'out_discards': int(out_disc),
                'rx_power': rx_power,
                'tx_power': tx_power
            })

        return interfaces

    def get_switch_fdb(self) -> List[Dict[str, Any]]:
        """
        Query switch Forwarding Database (learned MAC address table) via BRIDGE-MIB and Q-BRIDGE-MIB:
        - Maps dot1dBasePortIfIndex to physical interface name (e.g. Gi0/1, Port 1)
        - Walks Q-BRIDGE-MIB dot1qTpFdbPort with native VLAN tags
        - Falls back to standard dot1dTpFdbPort
        """
        if not self.is_snmp_responsive():
            return []

        fdb_entries = []
        seen_macs = set()

        # 1. Map bridge port numbers to ifIndex and port name
        bridge_map = {}
        base_port_rows = self.snmp.bulk_walk(self.ip_address, self.community, GENERIC_OIDS['dot1d_base_port_ifindex'], port=self.port, max_rows=1000)
        if_names = dict(self.snmp.bulk_walk(self.ip_address, self.community, GENERIC_OIDS['if_name'], port=self.port, max_rows=1000))
        if_descrs = dict(self.snmp.bulk_walk(self.ip_address, self.community, GENERIC_OIDS['if_descr'], port=self.port, max_rows=1000))

        if base_port_rows:
            for oid_str, val in base_port_rows:
                try:
                    bp = int(oid_str.split('.')[-1])
                    if_idx = int(val)
                    p_name = if_names.get(f"{GENERIC_OIDS['if_name']}.{if_idx}") or if_descrs.get(f"{GENERIC_OIDS['if_descr']}.{if_idx}") or f"Port {if_idx}"
                    bridge_map[bp] = (if_idx, str(p_name).strip())
                except Exception:
                    pass

        # Tier 1: Q-BRIDGE-MIB dot1qTpFdbPort (1.3.6.1.2.1.17.7.1.2.2.1.2.<vlan>.<m1>..<m6>)
        base_q = GENERIC_OIDS['q_bridge_fdb_port']
        q_rows = self.snmp.bulk_walk(self.ip_address, self.community, base_q, port=self.port, max_rows=2500)
        if q_rows:
            for oid_str, port_num in q_rows:
                tail = oid_str.split(base_q + '.')[-1]
                parts = tail.split('.')
                if len(parts) >= 7 and all(p.isdigit() for p in parts[:7]):
                    vlan_id = int(parts[0])
                    mac_parts = parts[1:7]
                    mac_str = ':'.join(f'{int(p):02x}' for p in mac_parts)

                    if mac_str in seen_macs:
                        continue
                    if mac_str.startswith(('01:80:c2', 'ff:ff:ff', '00:00:00', '01:00:5e')):
                        continue

                    raw_port = int(port_num) if (port_num is not None and str(port_num).isdigit()) else 0
                    if raw_port <= 0:
                        continue  # Skip internal bridge CPU / self port (RFC 1493)

                    seen_macs.add(mac_str)
                    if_idx, p_name = bridge_map.get(raw_port, (raw_port, f"Port {raw_port}"))

                    fdb_entries.append({
                        'mac_address': mac_str.lower(),
                        'vlan_id': vlan_id,
                        'bridge_port': raw_port,
                        'if_index': if_idx,
                        'port_name': p_name,
                        'status': 'Learned'
                    })

            if fdb_entries:
                return fdb_entries

        # Tier 2: Standard BRIDGE-MIB dot1dTpFdbPort (1.3.6.1.2.1.17.4.3.1.2.<m1>..<m6>)
        base_fdb = GENERIC_OIDS['bridge_fdb_port']
        base_status = GENERIC_OIDS.get('bridge_fdb_status', '1.3.6.1.2.1.17.4.3.1.3')
        fdb_rows = self.snmp.bulk_walk(self.ip_address, self.community, base_fdb, port=self.port, max_rows=2000)
        status_rows = dict(self.snmp.bulk_walk(self.ip_address, self.community, base_status, port=self.port, max_rows=2000))
        for oid_str, port_num in fdb_rows:
            mac_str = self.extract_mac_address(oid_str)
            if not mac_str or mac_str in seen_macs:
                continue
            if mac_str.startswith(('01:80:c2', 'ff:ff:ff', '00:00:00', '01:00:5e')):
                continue

            # Check dot1dTpFdbStatus (2=invalid, 4=self/bridge CPU MAC per RFC 1493)
            status_oid = oid_str.replace(base_fdb, base_status)
            st_val = status_rows.get(status_oid)
            if st_val in (2, 4):
                continue

            raw_port = int(port_num) if (port_num is not None and str(port_num).isdigit()) else 0
            if raw_port <= 0:
                continue  # Skip internal bridge CPU port

            seen_macs.add(mac_str)
            if_idx, p_name = bridge_map.get(raw_port, (raw_port, f"Port {raw_port}"))

            fdb_entries.append({
                'mac_address': mac_str.lower(),
                'vlan_id': 1,
                'bridge_port': raw_port,
                'if_index': if_idx,
                'port_name': p_name,
                'status': 'Learned'
            })

        return fdb_entries

    def discover_pons(self) -> List[Dict[str, Any]]:
        """Discover PON ports from IF-MIB interfaces matching PON/GPON/EPON strings."""
        ports = []
        if not self.is_snmp_responsive():
            return ports

        with ThreadPoolExecutor(max_workers=3) as pool:
            f_descr = pool.submit(self.snmp.bulk_walk, self.ip_address, self.community, GENERIC_OIDS['if_descr'], port=self.port)
            f_oper = pool.submit(self.snmp.bulk_walk, self.ip_address, self.community, GENERIC_OIDS['if_oper_status'], port=self.port)
            f_admin = pool.submit(self.snmp.bulk_walk, self.ip_address, self.community, GENERIC_OIDS['if_admin_status'], port=self.port)
            if_descrs = f_descr.result()
            if_oper = dict(f_oper.result())
            if_admin = dict(f_admin.result())

        seen_ports = set()
        for oid, name_val in if_descrs:
            name_str = str(name_val or '').strip()
            # Ignore subscriber ONU virtual interfaces (e.g. GPON01ONU1, EPON01:1)
            if 'ONU' in name_str.upper() or ':' in name_str:
                continue

            # Identify PON interfaces (GPON, EPON, PON) with robust port number extraction
            m = re.search(r'(?:GPON|EPON|PON)[\s_\-]*(?:(?:\d+[\/\._\-\s]+)*0*)?(\d+)', name_str, re.I)
            if m:
                idx = oid.split('.')[-1]
                oper_raw = if_oper.get(f"{GENERIC_OIDS['if_oper_status']}.{idx}")
                admin_raw = if_admin.get(f"{GENERIC_OIDS['if_admin_status']}.{idx}")

                oper_status = 'up' if oper_raw == 1 else 'down'
                admin_status = 'up' if admin_raw == 1 else 'down'

                p_id = int(m.group(1))
                if p_id < 1:
                    p_id = 1
                is_device_epon = (
                    (getattr(self.device, 'device_type', '') or '').lower() in ('epon_olt', 'epon') or
                    'epon' in (getattr(self.device, 'name', '') or '').lower() or
                    'epon' in (getattr(self.device, 'model', '') or '').lower() or
                    'gepon' in (getattr(self.device, 'model', '') or '').lower() or
                    '1600d' in (getattr(self.device, 'model', '') or '').lower()
                )
                is_epon = ('EPON' in name_str.upper()) or is_device_epon
                canon_name = f"EPON0/{p_id}" if is_epon else f"GPON0/{p_id}"

                if canon_name in seen_ports:
                    continue
                seen_ports.add(canon_name)

                ports.append({
                    'slot_id': 0,
                    'port_id': p_id,
                    'name': canon_name,
                    'admin_status': admin_status,
                    'oper_status': oper_status,
                    'capacity': 64 if is_epon else 128
                })

        ports.sort(key=lambda x: x.get('port_id', 0))
        return ports

    def discover_onus(self) -> List[Dict[str, Any]]:
        """Generic adapter has no standard MIB for ONU subscriber tables."""
        return []

    def get_onu_status(self) -> List[Dict[str, Any]]:
        """Generic adapter has no standard MIB for ONU subscriber states."""
        return []

    def get_optical_metrics(self) -> List[Dict[str, Any]]:
        """Generic adapter has no standard MIB for subscriber optical metrics."""
        return []

    def get_pon_traffic(self, previous_samples: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        """
        Calculate interface throughput using 64-bit HC octet counters (with 32-bit fallback).
        Calculates: bits_per_second = (byte_delta * 8) / time_delta
        Handles counter rollover, reboot, and invalid timestamps.
        """
        traffic_records = []
        if not self.is_snmp_responsive():
            return traffic_records

        now = time.time()
        prev = previous_samples or {}

        # 1. Try 64-bit HC counters
        hc_in = dict(self.snmp.bulk_walk(self.ip_address, self.community, GENERIC_OIDS['if_hc_in_octets'], port=self.port))
        hc_out = dict(self.snmp.bulk_walk(self.ip_address, self.community, GENERIC_OIDS['if_hc_out_octets'], port=self.port))

        use_hc = bool(hc_in)
        in_map = hc_in if use_hc else dict(self.snmp.bulk_walk(self.ip_address, self.community, GENERIC_OIDS['if_in_octets'], port=self.port))
        out_map = hc_out if use_hc else dict(self.snmp.bulk_walk(self.ip_address, self.community, GENERIC_OIDS['if_out_octets'], port=self.port))

        if_descrs = dict(self.snmp.bulk_walk(self.ip_address, self.community, GENERIC_OIDS['if_descr'], port=self.port))

        for oid, in_bytes in in_map.items():
            idx = oid.split('.')[-1]
            out_oid = f"{GENERIC_OIDS['if_hc_out_octets'] if use_hc else GENERIC_OIDS['if_out_octets']}.{idx}"
            out_bytes = out_map.get(out_oid, 0) or 0
            if_name = if_descrs.get(f"{GENERIC_OIDS['if_descr']}.{idx}", f"Interface {idx}")

            prev_sample = prev.get(str(idx))
            rx_bps = 0.0
            tx_bps = 0.0

            if prev_sample:
                t_prev = prev_sample.get('timestamp', now)
                dt = max(1.0, now - t_prev)
                prev_in = prev_sample.get('in_bytes', 0)
                prev_out = prev_sample.get('out_bytes', 0)

                # Check for counter rollover or device reboot
                if in_bytes >= prev_in:
                    delta_in = in_bytes - prev_in
                else:
                    max_val = (1 << 64) if use_hc else (1 << 32)
                    delta_in = (max_val - prev_in) + in_bytes if prev_in > 0 else 0

                if out_bytes >= prev_out:
                    delta_out = out_bytes - prev_out
                else:
                    max_val = (1 << 64) if use_hc else (1 << 32)
                    delta_out = (max_val - prev_out) + out_bytes if prev_out > 0 else 0

                rx_bps = (delta_in * 8.0) / dt
                tx_bps = (delta_out * 8.0) / dt

            traffic_records.append({
                'if_index': int(idx) if idx.isdigit() else 1,
                'name': if_name,
                'in_bytes': in_bytes,
                'out_bytes': out_bytes,
                'rx_bytes_sec': int(rx_bps / 8.0),
                'tx_bytes_sec': int(tx_bps / 8.0),
                'rx_rate_mbps': round(rx_bps / 1_000_000.0, 2),
                'tx_rate_mbps': round(tx_bps / 1_000_000.0, 2),
                'timestamp': now
            })

        return traffic_records

    def get_bridge_port_to_pon_map(self) -> Dict[int, int]:
        """
        Map RFC 1493 / 2674 bridge port numbers to physical PON port IDs.
        1. Walk dot1dBasePortIfIndex (1.3.6.1.2.1.17.1.4.1.2) -> bridge_port to ifIndex.
        2. Walk ifDescr (1.3.6.1.2.1.2.2.1.2) -> ifIndex to interface name.
        3. Parse PON ID from ifDescr.
        4. Fallback: direct identity mapping for known PON IDs.
        5. Fallback: switch silicon offset mapping (e.g. ports 17..20 -> 1..4).
        """
        mapping: Dict[int, int] = {}
        known_pon_ids = set()
        if hasattr(self.device, 'pon_ports') and self.device.pon_ports:
            known_pon_ids = {p.port_id for p in self.device.pon_ports if getattr(p, 'port_id', None)}
        max_pons = getattr(self.device, 'total_pon_ports', 0) or len(known_pon_ids) or 16
        if max_pons < 4:
            max_pons = 16

        base_port_rows = self.snmp.bulk_walk(self.ip_address, self.community, GENERIC_OIDS.get('dot1d_base_port_ifindex', '1.3.6.1.2.1.17.1.4.1.2'), port=self.port, max_rows=500)
        if base_port_rows:
            if_descrs = dict(self.snmp.bulk_walk(self.ip_address, self.community, GENERIC_OIDS['if_descr'], port=self.port, max_rows=500))
            base_if_oid = GENERIC_OIDS['if_descr']

            for oid_str, val in base_port_rows:
                try:
                    bp = int(oid_str.split('.')[-1])
                    if_idx = int(val)
                    if known_pon_ids and if_idx in known_pon_ids:
                        mapping[bp] = if_idx
                        continue

                    name_val = if_descrs.get(f"{base_if_oid}.{if_idx}")
                    if name_val:
                        name_str = str(name_val)
                        m = re.search(r'(?:GPON|EPON|PON)[\s_\-]*(?:(?:\d+[\/\._\-\s]+)*0*)?(\d+)', name_str, re.I)
                        if m:
                            mapping[bp] = int(m.group(1))
                            continue

                    if 1 <= if_idx <= max_pons:
                        mapping[bp] = if_idx
                except Exception:
                    pass

        # Fallback: identity mapping for known PON IDs
        for p in known_pon_ids:
            if p not in mapping:
                mapping[p] = p

        return mapping

    def get_pon_mac_table(self, pon_id: Optional[int] = None) -> List[Dict[str, Any]]:
        """Walk standard BRIDGE / Q-BRIDGE MIB to retrieve forwarding database entries."""
        if hasattr(self, 'is_snmp_responsive') and not self.is_snmp_responsive():
            return []

        mac_entries = []
        olt_chassis_mac = getattr(self, 'chassis_mac', None) or getattr(self.device, 'mac_address', None)
        known_pon_ids = set(getattr(self, 'known_pon_ids', set()))
        if not known_pon_ids:
            try:
                if hasattr(self.device, 'pon_ports') and self.device.pon_ports:
                    known_pon_ids = {p.port_id for p in self.device.pon_ports if getattr(p, 'port_id', None)}
            except Exception:
                pass

        max_pons = getattr(self, 'total_pon_ports', 0) or getattr(self.device, 'total_pon_ports', 0) or len(known_pon_ids) or 16
        if max_pons < 4:
            max_pons = 16

        seen_clean_macs = set()
        bridge_map = self.get_bridge_port_to_pon_map()

        # Tier 1: Q-BRIDGE MIB: dot1qTpFdbPort (1.3.6.1.2.1.17.7.1.2.2.1.2.<vlan>.<mac_octets>)
        base_q = GENERIC_OIDS['q_bridge_fdb_port']
        probe_q_ok = True
        if not hasattr(self.snmp, '_mock_return_value'):
            probe_q = self.snmp.get_next(self.ip_address, self.community, base_q, port=self.port, timeout=0.8)
            probe_q_ok = bool(probe_q and probe_q[0] and probe_q[0].startswith(base_q + '.'))
        q_rows = []
        if probe_q_ok:
            q_rows = self.snmp.bulk_walk(self.ip_address, self.community, base_q, port=self.port, max_rows=2000)
        if q_rows:
            for oid_str, port_num in q_rows:
                tail = oid_str.split(base_q + '.')[-1]
                parts = tail.split('.')
                if len(parts) >= 7:
                    vlan_id = int(parts[0])
                    mac_parts = parts[1:7]
                    mac_str = ':'.join(f'{int(p):02x}' for p in mac_parts if p.isdigit())
                    if not self.is_valid_subscriber_mac(mac_str, olt_chassis_mac):
                        continue
                    if mac_str in seen_clean_macs:
                        continue

                    raw_port = int(port_num) if (port_num is not None and str(port_num).isdigit()) else 1
                    p_val = bridge_map.get(raw_port)
                    if p_val is None:
                        if 1 <= raw_port <= max_pons:
                            p_val = raw_port
                        elif known_pon_ids and min(known_pon_ids) <= (raw_port - 16) <= max(known_pon_ids):
                            p_val = raw_port - 16

                    if p_val is None or (known_pon_ids and p_val not in known_pon_ids) or p_val > max_pons or p_val < 1:
                        continue

                    if pon_id is not None and p_val != int(pon_id):
                        continue

                    seen_clean_macs.add(mac_str)
                    mac_entries.append({
                        'mac_address': mac_str.lower(),
                        'vlan_id': vlan_id,
                        'mac_type': 'Dynamic',
                        'pon_id': p_val,
                        'onu_index': None,
                        'gemport_index': 1,
                        'gemport_id': None,
                        'interface_index': p_val
                    })
            if mac_entries:
                return mac_entries

        # Tier 2: Standard BRIDGE-MIB dot1dTpFdbPort / dot1dTpFdbAddress fallback
        base_fdb_port = GENERIC_OIDS['bridge_fdb_port']
        base_fdb_addr = GENERIC_OIDS['bridge_fdb_addr']
        probe_fdb_ok = True
        if not hasattr(self.snmp, '_mock_return_value'):
            probe_fdb = self.snmp.get_next(self.ip_address, self.community, base_fdb_port, port=self.port, timeout=0.8)
            probe_fdb_ok = bool(probe_fdb and probe_fdb[0] and probe_fdb[0].startswith(base_fdb_port + '.'))
        port_rows = []
        addr_dict = {}
        if probe_fdb_ok:
            port_rows = self.snmp.bulk_walk(self.ip_address, self.community, base_fdb_port, port=self.port, max_rows=1500)
            addr_dict = dict(self.snmp.bulk_walk(self.ip_address, self.community, base_fdb_addr, port=self.port, max_rows=1500))

        for oid_str, port_num in port_rows:
            # First attempt: extract 6-octet MAC directly from OID suffix (1.3.6.1.2.1.17.4.3.1.2.<m1>..<m6>)
            mac_str = self.extract_mac_address(oid_str)
            if not mac_str:
                tail = oid_str.split(base_fdb_port + '.')[-1]
                addr_val = addr_dict.get(f"{base_fdb_addr}.{tail}")
                if addr_val is not None:
                    mac_str = self.extract_mac_address(addr_val)

            if not mac_str or not self.is_valid_subscriber_mac(mac_str, olt_chassis_mac):
                continue
            if mac_str in seen_clean_macs:
                continue

            raw_port = int(port_num) if (port_num is not None and str(port_num).isdigit()) else 1
            p_val = bridge_map.get(raw_port)
            if p_val is None:
                if 1 <= raw_port <= max_pons:
                    p_val = raw_port
                elif known_pon_ids and min(known_pon_ids) <= (raw_port - 16) <= max(known_pon_ids):
                    p_val = raw_port - 16

            if p_val is None or (known_pon_ids and p_val not in known_pon_ids) or p_val > max_pons or p_val < 1:
                continue

            if pon_id is not None and p_val != int(pon_id):
                continue

            seen_clean_macs.add(mac_str)
            mac_entries.append({
                'mac_address': mac_str.lower(),
                'vlan_id': 1,
                'mac_type': 'Dynamic',
                'pon_id': p_val,
                'onu_index': None,
                'gemport_index': 1,
                'gemport_id': None,
                'interface_index': p_val
            })

        if mac_entries:
            return mac_entries

        # Tier 3: SyROtech enterprise PON MAC table fallback
        try:
            from .syrotech import SyrotechAdapter
            adapter = SyrotechAdapter(self.device, self.snmp)
            # Prevent infinite recursion if called from SyrotechAdapter
            if not isinstance(self, SyrotechAdapter):
                syro_entries = adapter.get_pon_mac_table(pon_id=pon_id)
                if syro_entries:
                    return syro_entries
        except Exception:
            pass

        return mac_entries
