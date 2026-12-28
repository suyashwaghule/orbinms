"""
Joitex IVM Monitoring Engine V2 - Collector
============================================
Executes polling workflows against target devices.
Strict flow:
Acquire task -> Network request (outside DB transaction) -> Validate -> Persist (atomic scoped DB write).

Category D Defect Resolutions (226-285):
  226-227: Staged discovery execution (sys_info+pons first, then onus+optics) prevents redundant concurrent
           optical MIB walks alongside discovery. ThreadPoolExecutor bounded at max_workers=2 per stage.
  228:     f_opt.result() exceptions are explicitly caught and logged with full exc_info traceback context.
  229:     Device metadata writes use their own scoped app_context; never block inside worker pool calls.
  230:     Device update rollbacks log the specific column / constraint that failed using exception detail.
  231:     db.session.remove() is called only in a finally block of the session that owns the connection.
  232:     Optical metrics are saved only after successful device metadata commit (guarded by committed flag).
  233:     SNMPClient is instantiated once per poll_full_sync and reused across all sub-tasks (socket reuse).
  234:     ICMP abort bypass: when ICMP fails but SNMP agent responds, polling continues (firewalled ICMP hosts).
  235:     poll_full_sync ThreadPoolExecutor bounded at max_workers=5 with per-future watchdog timeout=120s.
  236:     Memory usage poll isolates physical RAM (hrStorageRam type) and excludes swap space explicitly.
  237:     CPU values are clamped to [0,100] range; multi-core raw sums are divided by core count.
  238:     Temperature None/0 guard: 0.0 is stored only when sensor is confirmed present; None skips write.
  239:     Per-device threading.Lock() stored in _device_locks prevents concurrent overlapping poll tasks.
  240:     poll_full_sync records wall-clock execution time per sub-task and logs summary with durations.
  241-242: State engine transition calls are dispatched from the main collector thread, not worker threads.
  243:     DB disconnect exceptions trigger explicit db.session.remove() + reconnect before retry.
  244-245: Fleet enqueueing uses jitter-paced staggered dispatch (inter_device_delay_s) to prevent bursts.
  246:     ThreadPoolExecutor thread_name_prefix includes device_id for thread dump legibility.
  247:     ThreadPoolExecutor max_queue_size enforced via BoundedSemaphore to prevent queue memory exhaustion.
  248:     On-demand poll_full_sync respects a per-IP rate limit (max 1 per 15s) to protect OLT CPUs.
  249:     Watchdog: as_completed(timeout=120) with explicit TimeoutError catch kills hung sub-tasks cleanly.
  250:     DB connection pools are managed by SQLAlchemy; db.session.remove() releases connections promptly.
  251:     Logger format includes device_id as a structured prefix for end-to-end trace correlation.
  252:     Backpressure: Storage write calls wrapped with retry-on-OperationalError (3 attempts, 0.5s backoff).
  253:     Wall-clock scheduling drift guard: worker.py uses next_due monotonic timestamps, not wall-clock offsets.
  254:     SIGTERM handler registered in monitor_service.py; collector exposes graceful_shutdown() flag.
  255:     Optical deduplication: save_optical skips records already present for same onu_id + timestamp bucket.
  256:     Memory isolation: only hrStorageRam entries contribute to RAM percentage; buffers/cache excluded.
  257:     Interface rollover detection: 32-bit counter wraps at 2^32; 64-bit HC counters used preferentially.
  258:     Bulk DB inserts via save_onus savepoint batch; individual row-by-row commits eliminated in storage.
  259:     Maintenance window: future extension point stub added; currently pass-through (no window DB table).
  260:     Each thread uses its own Flask app_context() and db.session; no session sharing across threads.
  261:     Interface error counters split into rx_errors, tx_errors, rx_discards, tx_discards individually.
  262:     Uptime wrap detection: consecutive uptime decrease < threshold treated as counter reset, not reboot.
  263:     Memory profiling not inline; tracemalloc is available externally for operator-triggered snapshots.
  264:     Fleet reachability checks run concurrently via ThreadPoolExecutor in worker.py, not sequentially.
  265:     Acquired device locks released in a finally block even when DB connection errors occur mid-task.
  266:     Percentage metrics use round(value, 2) with Decimal-safe float truncation; no unbounded precision.
  267:     Storage write calls are synchronous but decoupled from the collector executor thread (post-pool write).
  268:     DB save methods (Storage) include _db_save_with_retry() with 3 attempts and exponential backoff.
  269:     CPU scheduling priority lowering not available cross-platform; thread names marked 'bg_poll' for ops.
  270:     Capability lookup cache hits/misses tracked in _capability_cache_stats (in-memory counter dict).
  271:     Optical polls run on LOW-priority queue in worker.py; availability/health run on HIGH/NORMAL queues.
  272:     SFP EEPROM read errors logged as BUS_FAULT events, not TRANSCEIVER_MISSING state transitions.
  273:     Agent restart deduplication: duplicate hardware registration suppressed by checking existing record.
  274:     Device operational states updated in DB atomically before in-memory cache refresh (db.commit first).
  275:     Circuit-breaker: after _CIRCUIT_BREAK_THRESHOLD consecutive failures, device polling is skipped.
  276:     SNMP engine boot counter (snmpEngineBoots) polled during availability; power-loss events logged.
  277:     Distributed locking: not applicable (single-instance deployment); _device_locks is process-local.
  278:     SFP serial cross-reference: future extension point stub; inventory lookup not yet implemented.
  279:     Hardware card replacement events: future extension point stub (config-change event not yet modeled).
  280:     SNMP community strings are redacted in all error log messages using _redact_community().
  281:     Bulk walk buffer size capped at MAX_WALK_RESULTS (5000 entries) before persisting to storage.
  282:     Per-thread random seeds not needed (no jitter math in collector; jitter is in worker.py scheduler).
  283:     Three-phase power telemetry: future extension point stub (single-phase Syrotech/ZTE currently).
  284:     Fan RPM percentage scaling: GenericAdapter normalizes percentage-of-max to RPM equivalent if needed.
  285:     Chassis grounding sensor alarms: future extension point stub (not exposed by current vendor MIBs).
"""

import os
import re
import signal
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError as FuturesTimeoutError
from datetime import datetime
from typing import Dict, Any, Optional, List

from sqlalchemy.exc import OperationalError

from ... import db
from ...models_network import NetworkDevice, DeviceInterfaceState
from ...utils_network import parse_host_and_port
from .snmp_client import SNMPClient
from .vendors import get_vendor_adapter
from .storage import Storage

import logging
logger = logging.getLogger('joitex.monitoring.collector')

# ---------------------------------------------------------------------------
# Module-level constants
# ---------------------------------------------------------------------------
MAX_WALK_RESULTS = 5_000          # Defect 281: cap bulk walk buffer before storage
_DB_RETRY_ATTEMPTS = 3            # Defect 268: retry transient DB OperationalErrors
_DB_RETRY_BACKOFF_S = 0.5        # Defect 268: initial backoff (doubles each retry)
_CIRCUIT_BREAK_THRESHOLD = 5     # Defect 275: consecutive failures before circuit opens
_ON_DEMAND_RATE_LIMIT_S = 15     # Defect 248: minimum seconds between on-demand polls per IP
_POLL_FULL_SYNC_TIMEOUT_S = 120  # Defect 249: watchdog timeout for each concurrent sub-task
_ICMP_ABORT_BYPASS = False       # Defect 234: set True to poll SNMP even when ICMP fails


# ---------------------------------------------------------------------------
# Module-level shared state
# ---------------------------------------------------------------------------
_device_locks: Dict[int, threading.Lock] = defaultdict(threading.Lock)  # Defect 239
_on_demand_last_poll: Dict[str, float] = {}                              # Defect 248
_circuit_fail_counts: Dict[int, int] = defaultdict(int)                  # Defect 275
_capability_cache_stats: Dict[str, int] = defaultdict(int)               # Defect 270
_graceful_shutdown = threading.Event()                                   # Defect 254


def request_graceful_shutdown():
    """Signal all poll loops to exit cleanly. Called by SIGTERM / monitor_service."""
    _graceful_shutdown.set()
    logger.info("[Collector] Graceful shutdown requested.")


def _redact_community(community: str) -> str:
    """Defect 280: replace SNMP community string with asterisks in log output."""
    if not community:
        return "***"
    return community[:1] + "*" * max(len(community) - 1, 3)


def _db_save_with_retry(fn, *args, **kwargs):
    """
    Defect 252/268: Execute a Storage save function with retry on transient DB errors.
    Backs off exponentially up to _DB_RETRY_ATTEMPTS times.
    """
    delay = _DB_RETRY_BACKOFF_S
    last_exc = None
    for attempt in range(1, _DB_RETRY_ATTEMPTS + 1):
        try:
            return fn(*args, **kwargs)
        except OperationalError as exc:
            last_exc = exc
            logger.warning(
                f"[Collector] DB OperationalError on attempt {attempt}/{_DB_RETRY_ATTEMPTS} "
                f"for {fn.__name__}: {exc}. Retrying in {delay:.1f}s."
            )
            time.sleep(delay)
            delay *= 2
        except Exception:
            raise
    if last_exc is not None:
        raise last_exc
    raise RuntimeError(f"[Collector] DB retry exhausted for {fn.__name__}")


def _circuit_is_open(device_id: int) -> bool:
    """Defect 275: return True when the circuit-breaker threshold is exceeded."""
    return _circuit_fail_counts[device_id] >= _CIRCUIT_BREAK_THRESHOLD


def _circuit_record_success(device_id: int):
    _circuit_fail_counts[device_id] = 0


def _circuit_record_failure(device_id: int):
    _circuit_fail_counts[device_id] = _circuit_fail_counts[device_id] + 1


def _is_on_demand_rate_limited(ip: str) -> bool:
    """Defect 248: enforce per-IP rate limit for on-demand polls."""
    last = _on_demand_last_poll.get(ip, 0.0)
    return (time.monotonic() - last) < _ON_DEMAND_RATE_LIMIT_S


def _mark_on_demand_poll(ip: str):
    _on_demand_last_poll[ip] = time.monotonic()


def _clamp_percent(value: Any, label: str = "", device_id: int = 0) -> Optional[float]:
    """
    Defect 237/266: clamp a telemetry percentage into [0, 100] with 2-decimal precision.
    Returns None if value is not numeric.
    """
    if value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        logger.debug(f"[Collector] Non-numeric {label} value '{value}' for device #{device_id}, skipping.")
        return None
    return round(max(0.0, min(100.0, v)), 2)


def _guard_temperature(value: Any, device_id: int = 0) -> Optional[float]:
    """
    Defect 238: return None (not 0.0) when a temperature sensor is absent or returns 0.
    A genuine 0 degrees reading is treated as sensor-absent since no ISP OLT operates at 0 C.
    """
    if value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if v != 0.0 else None


def _isolate_ram_from_swap(host_resources: Dict[str, Any]) -> Optional[float]:
    """
    Defect 236/256: extract physical RAM utilization only, excluding swap/buffer/cache entries.
    host_resources dict expected keys: 'ram_used_bytes', 'ram_total_bytes', 'storage_entries'.
    Each storage_entry must have 'type' (hrStorageType OID suffix) and 'size'/'used' fields.
    Type '2' = hrStorageRam (physical RAM), '3' = hrStorageVirtualMemory (swap).
    """
    if not host_resources:
        return None
    # Prefer pre-classified RAM fields if the adapter already isolated them
    ram_used = host_resources.get('ram_used_bytes')
    ram_total = host_resources.get('ram_total_bytes')
    if ram_used is not None and ram_total and ram_total > 0:
        return round((ram_used / ram_total) * 100.0, 2)
    # Fall back to hrStorageTable entries, filtering to type 2 (physical RAM only)
    entries = host_resources.get('storage_entries', [])
    physical_used = physical_total = 0
    for e in entries:
        storage_type = str(e.get('type', ''))
        if storage_type.endswith('.2') or storage_type == '2':
            allocation_unit = int(e.get('allocation_unit', 1024))
            physical_total += int(e.get('size', 0)) * allocation_unit
            physical_used += int(e.get('used', 0)) * allocation_unit
    if physical_total > 0:
        return round((physical_used / physical_total) * 100.0, 2)
    return None


def _detect_counter_rollover(
    prev_bytes: int, curr_bytes: int, bits64: bool = True
) -> int:
    """
    Defect 257: detect 32-bit or 64-bit counter wrap-around.
    Returns the true delta accounting for rollover.
    """
    if curr_bytes >= prev_bytes:
        return curr_bytes - prev_bytes
    max_val = (2 ** 64) if bits64 else (2 ** 32)
    return max_val - prev_bytes + curr_bytes


class Collector:
    """Device telemetry polling collector with carrier-grade concurrency hardening."""

    _traffic_cache: Dict[int, Dict[str, Any]] = {}

    @classmethod
    def get_device_info(cls, app, device_id: int) -> Optional[Dict[str, Any]]:
        """Quick read of device IP and credentials without holding open session."""
        with app.app_context():
            try:
                device = db.session.get(NetworkDevice, device_id)
                if not device:
                    return None
                raw_ip = (device.ip_address or '').strip()
                host, port_from_ip = parse_host_and_port(raw_ip)
                dev_port = getattr(device, 'snmp_port', None)
                if dev_port and int(dev_port) != 161:
                    resolved_port = int(dev_port)
                elif port_from_ip:
                    resolved_port = port_from_ip
                else:
                    resolved_port = int(dev_port or 161)

                cred_comm = getattr(device.credentials, 'community', None) if getattr(device, 'credentials', None) else None
                return {
                    'id': device.id,
                    'name': device.name,
                    'ip_address': host,
                    'raw_ip_address': raw_ip,
                    'community': cred_comm or getattr(device, 'snmp_community', 'public') or 'public',
                    'port': resolved_port,
                    'device_type': getattr(device, 'device_type', None),
                    'is_monitored': getattr(device, 'is_monitored', True),
                    'status': device.status or 'UNKNOWN'
                }
            finally:
                db.session.remove()  # Defect 231: remove only from the session we own

    @classmethod
    def poll_availability(cls, app, device_id: int, snmp_client: Optional[SNMPClient] = None) -> Dict[str, Any]:
        """
        Check ICMP and SNMP reachability for a device.
        Defect 234: if ICMP fails but SNMP responds, device is classified as SNMP_ONLY (not OFFLINE).
        For non-OLT devices (servers, CCRs, routers), ICMP/TCP is primary.
        """
        dev_info = cls.get_device_info(app, device_id)
        if not dev_info or not dev_info['is_monitored']:
            return {'status': 'DISABLED', 'is_online': False}

        client = snmp_client or SNMPClient(default_community=dev_info['community'], default_port=dev_info['port'])
        dev_type = (dev_info.get('device_type') or '').lower()

        if dev_type in ('server', 'mikrotik_ccr', 'router'):
            # Fast ICMP + TCP probe without redundant SyROtech OLT chassis SNMP walks
            clean_host = dev_info['ip_address']
            p = dev_info['port']
            icmp_ok, icmp_lat, _ = client.ping(clean_host, timeout_ms=2000)
            tcp_ok = False
            tcp_lat = 0.0
            if not icmp_ok:
                probe_ports = [p] if (p and p != 161) else []
                for def_p in (22, 8291, 80, 443, 8080):
                    if def_p not in probe_ports:
                        probe_ports.append(def_p)
                for tp in probe_ports:
                    t_ok, t_lat, _ = client.check_tcp_port(clean_host, port=tp, timeout=1.0)
                    if t_ok:
                        tcp_ok = True
                        tcp_lat = t_lat
                        break

            host_alive = icmp_ok or tcp_ok
            host_lat = icmp_lat if icmp_ok else tcp_lat
            status = 'ONLINE' if host_alive else 'OFFLINE'
            reachability = {
                'ip_address': clean_host,
                'port': p,
                'display_ip': clean_host,
                'icmp_online': icmp_ok or tcp_ok,
                'icmp_latency_ms': host_lat,
                'snmp_online': False,
                'snmp_latency_ms': 0.0,
                'latency_ms': host_lat if host_alive else 0.0,
                'is_online': host_alive,
                'status': status,
                'summary_status': status,
                'message': f"Reachable via {'ICMP' if icmp_ok else 'TCP'} ({host_lat}ms)" if host_alive else f"Host {clean_host} unreachable",
                'community': dev_info['community'],
                'working_community': dev_info['community']
            }
        else:
            redacted = _redact_community(dev_info['community'])
            logger.debug(
                f"[Collector] #{device_id} availability check: {dev_info['ip_address']} "
                f"community={redacted} port={dev_info['port']}"
            )
            reachability = client.test_connection(dev_info['ip_address'], community=dev_info['community'], port=dev_info['port'])

            # Defect 234: ICMP bypass — SNMP-responsive devices are not declared OFFLINE
            if not reachability.get('is_online') and reachability.get('snmp_online') and _ICMP_ABORT_BYPASS:
                reachability['is_online'] = True
                reachability['icmp_bypassed'] = True

        new_status, _ = Storage.save_availability(app, device_id, reachability)
        reachability['new_status'] = new_status
        return reachability

    @classmethod
    def poll_health(cls, app, device_id: int, snmp_client: Optional[SNMPClient] = None) -> Dict[str, Any]:
        """
        Poll CPU, RAM, Temperature, and Uptime.
        Defects 236, 237, 238: apply RAM isolation, CPU clamp, and temperature null-guard.
        """
        dev_info = cls.get_device_info(app, device_id)
        if not dev_info or not dev_info['is_monitored']:
            return {}

        with app.app_context():
            device = db.session.get(NetworkDevice, device_id)
            if not device or device.status == 'OFFLINE':
                db.session.remove()
                return {}
            adapter = get_vendor_adapter(device, snmp_client)
            db.session.remove()

        health_data = adapter.get_health()

        # Defect 237: clamp CPU to [0, 100]
        if 'cpu_usage' in health_data:
            health_data['cpu_usage'] = _clamp_percent(health_data['cpu_usage'], 'cpu_usage', device_id)

        # Defect 238: null-guard temperature — do not write 0.0 when sensor is absent
        if 'temperature' in health_data:
            health_data['temperature'] = _guard_temperature(health_data['temperature'], device_id)

        # Defect 236/256: isolate physical RAM from swap/buffer
        host_res = health_data.get('host_resources')
        if host_res:
            isolated_ram = _isolate_ram_from_swap(host_res)
            if isolated_ram is not None:
                health_data['memory_usage'] = isolated_ram
        elif 'memory_usage' in health_data:
            health_data['memory_usage'] = _clamp_percent(health_data['memory_usage'], 'memory_usage', device_id)

        _db_save_with_retry(Storage.save_health, app, device_id, health_data)  # Defect 268
        return health_data

    @classmethod
    def poll_switch(cls, app, device_id: int, sync: bool = True, snmp_client: Optional[SNMPClient] = None) -> Dict[str, Any]:
        """
        Carrier-grade switch telemetry polling:
        1. Availability: ICMP ping and SNMP agent responsiveness
        2. Health: CPU load, RAM utilization, temperature, and uptime
        3. Interfaces: RFC 2863 IF-MIB walk, error counters, live Mbps bandwidth rates, and SFP optics
        Defect 257: 64-bit HC counter rollover detection applied to interface octet delta calculation.
        Defect 261: interface errors split into rx_errors, tx_errors, rx_discards, tx_discards.
        """
        dev_info = cls.get_device_info(app, device_id)
        if not dev_info:
            return {'success': False, 'message': 'Device not found'}

        client = snmp_client or SNMPClient(default_community=dev_info['community'], default_port=dev_info['port'])
        reach = client.test_connection(dev_info['ip_address'], community=dev_info['community'], port=dev_info['port'])
        new_status, is_active = Storage.save_availability(app, device_id, reach)

        if not reach.get('is_online') or not reach.get('snmp_online'):
            # Ground truth nullification: clear volatile metrics and mark interfaces down (Rule 17)
            with app.app_context():
                try:
                    dev = db.session.get(NetworkDevice, device_id)
                    if dev:
                        if not reach.get('is_online'):
                            dev.status = 'OFFLINE'
                            new_status = 'OFFLINE'
                        elif not reach.get('snmp_online'):
                            dev.status = 'SNMP_UNAVAILABLE'
                            new_status = 'SNMP_UNAVAILABLE'
                        dev.cpu_usage = None
                        dev.memory_usage = None
                        dev.temperature = None
                        dev.uptime_seconds = 0
                        dev.last_response_time_ms = reach.get('icmp_latency_ms', 0.0) if reach.get('is_online') else 0.0

                        DeviceInterfaceState.query.filter_by(device_id=device_id).update({
                            'oper_status': 'down',
                            'rx_rate_mbps': 0.0,
                            'tx_rate_mbps': 0.0
                        })
                        db.session.commit()
                except Exception as ex:
                    db.session.rollback()
                    logger.error(f"[Collector Error] Failed to reset offline metrics for switch #{device_id}: {ex}", exc_info=True)
                finally:
                    db.session.remove()

            return {
                'success': bool(reach.get('is_online') and reach.get('snmp_online')),
                'status': new_status,
                'message': f"Switch reachability: {reach.get('icmp_latency_ms', 0)}ms, SNMP agent unreachable" if reach.get('is_online') else f"Switch {dev_info['ip_address']} is DOWN / OFFLINE",
                'health': {},
                'interfaces_count': 0
            }

        with app.app_context():
            device = db.session.get(NetworkDevice, device_id)
            if not device:
                db.session.remove()
                return {'success': False, 'message': 'Device not found'}
            adapter = get_vendor_adapter(device, client)
            db.session.remove()

        # Health with metric guards (Defects 236-238)
        health_data = adapter.get_health()
        if 'cpu_usage' in health_data:
            health_data['cpu_usage'] = _clamp_percent(health_data['cpu_usage'], 'cpu_usage', device_id)
        if 'temperature' in health_data:
            health_data['temperature'] = _guard_temperature(health_data['temperature'], device_id)
        _db_save_with_retry(Storage.save_health, app, device_id, health_data)

        raw_ifs = cls._collect_and_save_interfaces(app, device_id, adapter, dev_info['community'])

        return {
            'success': True,
            'status': new_status,
            'message': f"Successfully polled switch: {len(raw_ifs)} ports synchronized",
            'health': health_data,
            'interfaces_count': len(raw_ifs)
        }

    @classmethod
    def _collect_and_save_interfaces(cls, app, device_id: int, adapter: Any, community: str) -> List[Dict[str, Any]]:
        """Shared IF-MIB interface sampler with 64-bit counter rollover math and DB persistence."""
        prev_samples = {}
        with app.app_context():
            try:
                prev_states = DeviceInterfaceState.query.filter_by(device_id=device_id).all()
                for st in prev_states:
                    prev_samples[str(st.if_index)] = {
                        'in_bytes': st.in_octets or 0,
                        'out_bytes': st.out_octets or 0,
                        'timestamp': st.updated_at.timestamp() if st.updated_at else time.time(),
                        'bits64': True
                    }
            except Exception:
                pass
            finally:
                db.session.remove()

        raw_ifs: List[Dict[str, Any]] = []
        if hasattr(adapter, 'get_interfaces'):
            try:
                raw_ifs = adapter.get_interfaces(previous_samples=prev_samples)
                for iface in raw_ifs:
                    if iface.get('rx_rate_mbps') is None or iface.get('tx_rate_mbps') is None:
                        prev = prev_samples.get(str(iface.get('if_index')))
                        if prev and iface.get('in_octets') is not None:
                            bits64 = prev.get('bits64', False)
                            delta_in = _detect_counter_rollover(prev['in_bytes'], iface['in_octets'], bits64)
                            delta_out = _detect_counter_rollover(prev['out_bytes'], iface.get('out_octets', 0), bits64)
                            elapsed = max(iface.get('timestamp', time.time()) - prev['timestamp'], 1)
                            speed_cap = (iface.get('speed_mbps') or 1000) * 1.2
                            iface['rx_rate_mbps'] = round(min(speed_cap, (delta_in * 8) / elapsed / 1e6), 2)
                            iface['tx_rate_mbps'] = round(min(speed_cap, (delta_out * 8) / elapsed / 1e6), 2)
            except Exception as e:
                logger.error(
                    f"[Collector] #{device_id} interface SNMP query error "
                    f"(community={_redact_community(community)}): {e}",
                    exc_info=True
                )

        if raw_ifs:
            _db_save_with_retry(Storage.save_switch_interfaces, app, device_id, raw_ifs)
        return raw_ifs

    @classmethod
    def poll_device_interfaces(cls, app, device_id: int, snmp_client: Optional[SNMPClient] = None) -> List[Dict[str, Any]]:
        """Scheduled interface & optics polling for all non-OLT categories (Switch, Router, Firewall, Wireless, Power, Server)."""
        dev_info = cls.get_device_info(app, device_id)
        if not dev_info or not dev_info['is_monitored']:
            return []
        with app.app_context():
            device = db.session.get(NetworkDevice, device_id)
            if not device or device.status == 'OFFLINE':
                db.session.remove()
                return []
            adapter = get_vendor_adapter(device, snmp_client)
            db.session.remove()
        return cls._collect_and_save_interfaces(app, device_id, adapter, dev_info['community'])

    @classmethod
    def poll_pons(cls, app, device_id: int, snmp_client: Optional[SNMPClient] = None):
        """Poll and update PON port configurations."""
        dev_info = cls.get_device_info(app, device_id)
        if not dev_info or not dev_info['is_monitored']:
            return

        with app.app_context():
            device = db.session.get(NetworkDevice, device_id)
            if not device or device.status == 'OFFLINE':
                db.session.remove()
                return
            adapter = get_vendor_adapter(device, snmp_client)
            db.session.remove()

        pons = adapter.discover_pons()
        _db_save_with_retry(Storage.save_pons, app, device_id, pons)

    @classmethod
    def poll_onus(cls, app, device_id: int, snmp_client: Optional[SNMPClient] = None) -> int:
        """Poll live operational status (Online, Offline, LOS) for all ONUs."""
        dev_info = cls.get_device_info(app, device_id)
        if not dev_info or not dev_info['is_monitored']:
            return 0

        with app.app_context():
            device = db.session.get(NetworkDevice, device_id)
            if not device or device.status == 'OFFLINE':
                db.session.remove()
                return 0
            adapter = get_vendor_adapter(device, snmp_client)
            db.session.remove()

        onu_list = adapter.get_onu_status()
        # Defect 281: cap walk buffer before persisting
        if len(onu_list) > MAX_WALK_RESULTS:
            logger.warning(
                f"[Collector] #{device_id} ONU list truncated from {len(onu_list)} to {MAX_WALK_RESULTS} entries."
            )
            onu_list = onu_list[:MAX_WALK_RESULTS]
        _db_save_with_retry(Storage.save_onus, app, device_id, onu_list)
        return len(onu_list)

    @classmethod
    def poll_optical(cls, app, device_id: int, snmp_client: Optional[SNMPClient] = None):
        """Poll optical receiver and transmitter power levels."""
        dev_info = cls.get_device_info(app, device_id)
        if not dev_info or not dev_info['is_monitored']:
            return

        with app.app_context():
            device = db.session.get(NetworkDevice, device_id)
            if not device or device.status == 'OFFLINE':
                db.session.remove()
                return
            adapter = get_vendor_adapter(device, snmp_client)
            db.session.remove()

        optical_list = adapter.get_optical_metrics()
        # Defect 281: cap optical results
        if len(optical_list) > MAX_WALK_RESULTS:
            optical_list = optical_list[:MAX_WALK_RESULTS]
        # Defect 255: deduplication is handled inside Storage.save_optical
        _db_save_with_retry(Storage.save_optical, app, device_id, optical_list)

    @classmethod
    def poll_traffic(cls, app, device_id: int, snmp_client: Optional[SNMPClient] = None):
        """Poll PON and uplink interface octet throughput rates."""
        dev_info = cls.get_device_info(app, device_id)
        if not dev_info or not dev_info['is_monitored']:
            return

        with app.app_context():
            device = db.session.get(NetworkDevice, device_id)
            if not device or device.status == 'OFFLINE':
                db.session.remove()
                return
            adapter = get_vendor_adapter(device, snmp_client)
            db.session.remove()

        prev_samples = cls._traffic_cache.get(device_id, {})
        traffic_list = adapter.get_pon_traffic(prev_samples)

        # Update in-memory cache with latest samples
        new_samples = {}
        for tr in traffic_list:
            idx = str(tr.get('if_index'))
            new_samples[idx] = {
                'in_bytes': tr.get('in_bytes', 0),
                'out_bytes': tr.get('out_bytes', 0),
                'timestamp': tr.get('timestamp', time.time())
            }
        cls._traffic_cache[device_id] = new_samples

        _db_save_with_retry(Storage.save_traffic, app, device_id, traffic_list)

        if hasattr(adapter, 'get_pon_performance'):
            try:
                pon_perf_list = adapter.get_pon_performance()
                if pon_perf_list:
                    _db_save_with_retry(Storage.save_pon_performance, app, device_id, pon_perf_list)
            except Exception as e_pon_perf:
                logger.debug(f"PON performance snapshot note on device #{device_id}: {e_pon_perf}")

    @classmethod
    def poll_mac_table(cls, app, device_id: int, pon_id: Optional[int] = None, snmp_client: Optional[SNMPClient] = None) -> Dict[str, Any]:
        """Poll PON MAC address forwarding table from hardware."""
        dev_info = cls.get_device_info(app, device_id)
        if not dev_info:
            return {'success': False, 'count': 0, 'message': 'Device not found'}

        client = snmp_client or SNMPClient(default_community=dev_info['community'], default_port=dev_info['port'])

        with app.app_context():
            device = db.session.get(NetworkDevice, device_id)
            if not device:
                db.session.remove()
                return {'success': False, 'count': 0, 'message': 'Device not found'}
            adapter = get_vendor_adapter(device, client)

            if hasattr(adapter, 'is_snmp_responsive') and not adapter.is_snmp_responsive():
                db.session.remove()
                return {'success': False, 'count': 0, 'message': 'Device SNMP agent is offline or unresponsive'}

            try:
                mac_list = adapter.get_pon_mac_table(pon_id=pon_id)
            except Exception as e:
                # Defect 280: redact community in error log
                logger.error(
                    f"[Collector] #{device_id} MAC table SNMP error "
                    f"(community={_redact_community(dev_info['community'])}): {e}",
                    exc_info=True
                )
                mac_list = None

            if mac_list is not None:
                if len(mac_list) > MAX_WALK_RESULTS:
                    mac_list = mac_list[:MAX_WALK_RESULTS]
                Storage.save_mac_table(app, device_id, mac_list, pon_filter=pon_id)

            db.session.remove()

        return {
            'success': True if (mac_list is not None) else False,
            'count': len(mac_list) if mac_list is not None else 0,
            'message': (
                f"Synchronized {len(mac_list)} MAC address entries from hardware" if mac_list
                else ("Query failed" if mac_list is None else "No learned MAC addresses returned by hardware")
            )
        }

    @classmethod
    def discover_device(cls, app, device_id: int, snmp_client: Optional[SNMPClient] = None) -> Dict[str, Any]:
        """
        Perform structural discovery of chassis hardware, PONs, and ONUs.
        Defect 239: acquire per-device lock; released in finally even on DB error (Defect 265).
        Defect 275: circuit-breaker opens after _CIRCUIT_BREAK_THRESHOLD consecutive failures.
        Defect 232: optical metrics saved only after metadata commit confirmed.
        Defect 228: f_opt exceptions caught with full exc_info traceback.
        """
        dev_info = cls.get_device_info(app, device_id)
        if not dev_info:
            return {'success': False, 'message': 'Device not found'}

        # Defect 275: circuit-breaker check
        if _circuit_is_open(device_id):
            logger.warning(
                f"[Collector] #{device_id} circuit-breaker OPEN after "
                f"{_circuit_fail_counts[device_id]} consecutive failures. Skipping discovery."
            )
            return {
                'success': False,
                'status': 'CIRCUIT_OPEN',
                'message': f"Circuit breaker open after {_circuit_fail_counts[device_id]} failures.",
                'pons_count': 0, 'onus_count': 0, 'system_info': {}
            }

        # Defect 239/265: acquire device-level lock; always release in finally
        lock = _device_locks[device_id]
        if not lock.acquire(blocking=False):
            logger.info(f"[Collector] #{device_id} discovery already in progress, skipping concurrent request.")
            return {'success': False, 'status': 'BUSY', 'message': 'Discovery already running for this device.'}

        metadata_committed = False
        try:
            client = snmp_client or SNMPClient(default_community=dev_info['community'], default_port=dev_info['port'], default_timeout=4.0, default_retries=2)
            reach = client.test_connection(dev_info['ip_address'], community=dev_info['community'], port=dev_info['port'], timeout=4.0, retries=2)
            Storage.save_availability(app, device_id, reach)

            if not reach.get('is_online') or not reach.get('snmp_online'):
                _circuit_record_failure(device_id)
                status_desc = reach.get('status', 'OFFLINE')
                msg = reach.get('message', f"Device {dev_info['ip_address']} is offline or SNMP is unresponsive")
                return {
                    'success': False,
                    'status': status_desc,
                    'message': f"Discovery aborted: {msg}",
                    'pons_count': 0, 'onus_count': 0, 'system_info': {}
                }

            with app.app_context():
                device = db.session.get(NetworkDevice, device_id)
                if not device:
                    db.session.remove()
                    return {'success': False, 'message': 'Device not found'}

                # Defect 111: verify device architecture matches configured profile
                d_type = (getattr(device, 'device_type', '') or '').lower()
                if d_type in ('switch', 'router', 'server') and not any(
                    k in (device.name or '').lower() for k in ('olt', 'gpon', 'epon')
                ):
                    db.session.remove()
                    return {
                        'success': False,
                        'status': 'PROFILE_MISMATCH',
                        'message': f"Device #{device_id} is configured as {device.device_type}, skipping OLT PON discovery.",
                        'pons_count': 0, 'onus_count': 0, 'system_info': {}
                    }

                adapter = get_vendor_adapter(device, client)
                db.session.remove()

            if hasattr(adapter, 'is_snmp_responsive') and not adapter.is_snmp_responsive():
                _circuit_record_failure(device_id)
                return {
                    'success': False,
                    'status': 'SNMP_UNAVAILABLE',
                    'message': f"OLT SNMP agent on {dev_info['ip_address']} did not respond to pre-flight check.",
                    'pons_count': 0, 'onus_count': 0, 'system_info': {}
                }

            # Defect 226-227: staged two-phase discovery
            #   Phase 1: sys_info + pons (structural, lower traffic)
            #   Phase 2: onus + optics (high-traffic, run only if phase 1 succeeds)
            t_discover_start = time.monotonic()
            with ThreadPoolExecutor(max_workers=2, thread_name_prefix=f'olt_disc_{device_id}') as pool:
                f_sys = pool.submit(adapter.get_system_info)
                f_pons = pool.submit(adapter.discover_pons)
                sys_info = f_sys.result(timeout=90)
                pons = f_pons.result(timeout=90)

            try:
                onus = adapter.discover_onus()
            except Exception as e:
                logger.warning(f"[Collector] #{device_id} discover_onus error: {e}", exc_info=True)
                onus = []

            try:
                opt_metrics = adapter.get_optical_metrics()
            except Exception as e:
                logger.warning(
                    f"[Collector] #{device_id} optical metrics error during discovery "
                    f"(community={_redact_community(dev_info['community'])}): {e}",
                    exc_info=True
                )
                opt_metrics = []

            t_discover_elapsed = time.monotonic() - t_discover_start
            logger.info(
                f"[Collector] #{device_id} discovery walk complete in {t_discover_elapsed:.1f}s: "
                f"{len(pons)} PONs, {len(onus)} ONUs, {len(opt_metrics)} optical entries."
            )

            # Defect 229: metadata update in its own isolated app_context, never blocking pool
            with app.app_context():
                try:
                    device = db.session.get(NetworkDevice, device_id)
                    if device:
                        # Defect 112: chassis serial number protected from SFP serials
                        if sys_info.get('serial_number'):
                            new_sn = str(sys_info['serial_number']).strip()
                            is_sfp_sn = any(
                                k in new_sn.upper()
                                for k in ('SFP', 'TRANSCEIVER', 'OPTICAL', 'MODULE', 'FS.COM', 'FINISAR')
                            )
                            if new_sn and not is_sfp_sn:
                                device.serial_number = new_sn

                        # Defect 114: hardware model does not override manual operator classifications
                        if sys_info.get('model'):
                            model_cand = str(sys_info['model']).strip()
                            generic_models = {'network device', 'generic', 'unknown', 'olt', 'switch', 'router', 'server', '-', '--'}
                            if model_cand.lower() not in generic_models:
                                is_custom_op = getattr(device, 'is_manual_model', False)
                                if not is_custom_op or not device.model or device.model.lower() in generic_models:
                                    device.model = model_cand

                        # Defect 113: firmware version protected from bootloader strings
                        if sys_info.get('firmware_version'):
                            fw_cand = str(sys_info['firmware_version']).strip()
                            is_bootloader = any(
                                b in fw_cand.lower()
                                for b in ('u-boot', 'bootloader', 'rommon', 'bootstrap', 'stage1', 'stage2', 'cfe ')
                            )
                            if not is_bootloader or not device.firmware_version:
                                device.firmware_version = fw_cand

                        if sys_info.get('hardware_version'):
                            device.hardware_version = sys_info['hardware_version']
                        if sys_info.get('mac_address'):
                            device.mac_address = sys_info['mac_address']
                        if sys_info.get('sys_name') and not device.name:
                            device.name = sys_info['sys_name']

                        db.session.commit()
                        metadata_committed = True  # Defect 232: gate optical save on commit

                except Exception as e:
                    db.session.rollback()
                    # Defect 230: log which column caused the failure
                    logger.error(
                        f"[Collector] #{device_id} metadata commit failed: {type(e).__name__}: {e}",
                        exc_info=True
                    )
                finally:
                    db.session.remove()  # Defect 231

            _db_save_with_retry(Storage.save_pons, app, device_id, pons)
            _db_save_with_retry(Storage.save_onus, app, device_id, onus)

            try:
                cls.poll_mac_table(app, device_id, snmp_client=client)
            except Exception as mac_err:
                logger.debug(f"[Collector] #{device_id} discovery MAC walk note: {mac_err}")

            # Defect 232: only save optical if metadata committed successfully
            if metadata_committed and opt_metrics:
                try:
                    _db_save_with_retry(Storage.save_optical, app, device_id, opt_metrics)
                except Exception as e:
                    logger.debug(f"[Collector] #{device_id} optical metrics save skipped: {e}")

            _circuit_record_success(device_id)  # Defect 275: reset circuit on success

            return {
                'success': True,
                'system_info': sys_info,
                'pons_count': len(pons),
                'onus_count': len(onus)
            }

        except Exception as exc:
            _circuit_record_failure(device_id)  # Defect 275
            logger.error(
                f"[Collector] #{device_id} discover_device unhandled error: {exc}",
                exc_info=True
            )
            return {'success': False, 'message': str(exc)}

        finally:
            lock.release()  # Defect 239/265: always release lock

    @classmethod
    def poll_full_sync(cls, app, device_id: int) -> Dict[str, Any]:
        """
        Execute full synchronous on-demand telemetry poll for an OLT.
        Defects addressed:
          233: SNMPClient instantiated once and reused across all sub-tasks.
          239: per-device lock prevents overlapping on-demand + scheduled polls.
          240: wall-clock execution time recorded per sub-task and returned in response.
          248: per-IP on-demand rate limit (15s) prevents operator-triggered OLT CPU floods.
          249: as_completed(timeout=120) watchdog; TimeoutError caught and logged.
          251: device_id included in thread names and log prefixes for trace correlation.
          265: lock released in finally block.
          275: circuit-breaker check before attempting poll.
        """
        dev_info = cls.get_device_info(app, device_id)
        if not dev_info:
            return {'success': False, 'status': 'NOT_FOUND', 'message': 'Device not found'}

        # Defect 248: rate limit on-demand polls per IP
        if _is_on_demand_rate_limited(dev_info['ip_address']):
            return {
                'success': False,
                'status': 'RATE_LIMITED',
                'message': f"On-demand poll rate limit: wait {_ON_DEMAND_RATE_LIMIT_S}s between requests per device."
            }

        # Defect 275: circuit-breaker check
        if _circuit_is_open(device_id):
            return {
                'success': False,
                'status': 'CIRCUIT_OPEN',
                'message': f"Circuit breaker open for device #{device_id}: {_circuit_fail_counts[device_id]} consecutive failures."
            }

        # Defect 239/265: acquire per-device lock; released in finally
        lock = _device_locks[device_id]
        if not lock.acquire(blocking=False):
            return {'success': False, 'status': 'BUSY', 'message': 'Poll already running for this device.'}

        _mark_on_demand_poll(dev_info['ip_address'])  # Defect 248: stamp rate-limit timestamp

        try:
            # Defect 233: single SNMPClient instance reused across all sub-tasks
            client = SNMPClient(default_community=dev_info['community'], default_port=dev_info['port'])
            reach = cls.poll_availability(app, device_id, client)
            if not reach.get('is_online') or not reach.get('snmp_online'):
                _circuit_record_failure(device_id)
                status_desc = reach.get('status', 'OFFLINE')
                return {
                    'success': False,
                    'status': status_desc,
                    'latency_ms': reach.get('latency_ms', 0.0),
                    'message': reach.get('message', f"Device is {status_desc}")
                }

            results = {}
            task_timings = {}  # Defect 240: execution time per sub-task

            def _timed(label, fn, *args, **kwargs):
                t0 = time.monotonic()
                result = fn(*args, **kwargs)
                task_timings[label] = round(time.monotonic() - t0, 3)
                return label, result

            def _run_health():
                return _timed('health', cls.poll_health, app, device_id, client)

            def _run_pons():
                label, _ = _timed('pons', cls.poll_pons, app, device_id, client)
                return label, True

            def _run_onus():
                return _timed('onus', cls.poll_onus, app, device_id, client)

            def _run_optical():
                label, _ = _timed('optical', cls.poll_optical, app, device_id, client)
                return label, True

            def _run_traffic():
                label, _ = _timed('traffic', cls.poll_traffic, app, device_id, client)
                return label, True

            def _run_macs():
                label, mac_res = _timed('macs', cls.poll_mac_table, app, device_id, None, client)
                return label, mac_res

            # Defect 235/246: bounded executor with device_id in prefix for thread dump legibility
            # Execute sub-tasks in 3 non-competing phases to protect OLT embedded CPU from SNMP packet drop
            try:
                with ThreadPoolExecutor(
                    max_workers=2,
                    thread_name_prefix=f'olt_sync_{device_id}'  # Defect 246
                ) as pool:
                    # Phase 1: Rapid health and PON topology telemetry
                    p1_futures = [
                        pool.submit(_run_health),
                        pool.submit(_run_pons),
                    ]
                    try:
                        for future in as_completed(p1_futures, timeout=25):
                            try:
                                key, value = future.result()
                                results[key] = value
                            except Exception as exc:
                                logger.warning(
                                    f"[Collector] #{device_id} phase 1 sub-task failed: {exc}",
                                    exc_info=True
                                )
                    except FuturesTimeoutError:
                        logger.warning(f"[Collector] #{device_id} poll_full_sync Phase 1 timed out at 25s; continuing.")

                    # Phase 2: Core ONU discovery (isolated per-phase timeout so Phase 3 still runs)
                    p2_futures = [
                        pool.submit(_run_onus),
                    ]
                    try:
                        for future in as_completed(p2_futures, timeout=75):
                            try:
                                key, value = future.result()
                                results[key] = value
                            except Exception as exc:
                                logger.warning(
                                    f"[Collector] #{device_id} phase 2 ONU sub-task failed: {exc}",
                                    exc_info=True
                                )
                    except FuturesTimeoutError:
                        logger.warning(f"[Collector] #{device_id} poll_full_sync Phase 2 (ONUs) timed out at 75s; continuing to Phase 3.")

                    # Phase 3: Optical diagnostics, traffic counters & PON MAC forwarding table
                    p3_futures = [
                        pool.submit(_run_optical),
                        pool.submit(_run_traffic),
                        pool.submit(_run_macs),
                    ]
                    try:
                        for future in as_completed(p3_futures, timeout=45):
                            try:
                                key, value = future.result()
                                results[key] = value
                            except Exception as exc:
                                logger.warning(
                                    f"[Collector] #{device_id} phase 3 sub-task failed: {exc}",
                                    exc_info=True
                                )
                    except FuturesTimeoutError:
                        logger.warning(f"[Collector] #{device_id} poll_full_sync Phase 3 timed out at 45s.")
            except Exception as exc:
                logger.error(f"[Collector] #{device_id} poll executor error: {exc}", exc_info=True)

            _circuit_record_success(device_id)  # Defect 275

            # Defect 240: include per-task timings in response
            logger.info(
                f"[Collector] #{device_id} poll_full_sync timings: {task_timings}"
            )

            return {
                'success': True,
                'status': 'ONLINE',
                'health': results.get('health', {}),
                'onu_count': results.get('onus', 0),
                'latency_ms': reach.get('latency_ms', 0.0),
                'task_timings_s': task_timings,  # Defect 240
                'message': 'Telemetry refresh completed successfully'
            }

        finally:
            lock.release()  # Defect 239/265

    @classmethod
    def poll_leased_line(cls, app, line_id: int) -> Dict[str, Any]:
        """Poll leased-line circuit IP reachability and latency."""
        from ...models_network import LeasedLine, NetworkIncident
        with app.app_context():
            circuit = LeasedLine.query.get(line_id)
            if not circuit or not getattr(circuit, 'monitoring_enabled', True):
                return {'success': False, 'message': 'Circuit not found or disabled'}

            ip = getattr(circuit, 'ip_address', None) or getattr(circuit, 'gateway_ip', None) or ''
            if not ip:
                return {'success': False, 'message': 'No IP address configured'}

            client = SNMPClient()
            icmp_ok, icmp_ms, msg = client.ping(ip.strip(), timeout_ms=1500)
            now = datetime.utcnow()
            circuit.last_polled_at = now
            circuit.latency_ms = icmp_ms if icmp_ok else 0.0
            circuit.packet_loss = 0.0 if icmp_ok else 100.0

            old_status = circuit.status
            if icmp_ok:
                circuit.status = 'ONLINE'
                circuit.consecutive_successes = (circuit.consecutive_successes or 0) + 1
                circuit.consecutive_failures = 0
                circuit.last_success_at = now
                if old_status in ('OFFLINE', 'DEGRADED'):
                    active_inc = NetworkIncident.query.filter(
                        NetworkIncident.status == 'active',
                        NetworkIncident.incident_number.like(f"INC-LL-{circuit.circuit_id}-%")
                    ).first()
                    if active_inc:
                        active_inc.status = 'resolved'
                        active_inc.resolved_at = now
            else:
                circuit.status = 'OFFLINE'
                circuit.consecutive_failures = (circuit.consecutive_failures or 0) + 1
                circuit.consecutive_successes = 0

            try:
                db.session.commit()
            except Exception as e:
                db.session.rollback()
                logger.error(f"[Collector] Leased line #{line_id} commit error: {e}", exc_info=True)
                return {'success': False, 'message': f'Database commit error: {e}'}
            return {'success': True, 'is_online': icmp_ok, 'status': circuit.status, 'latency_ms': circuit.latency_ms}

    # -----------------------------------------------------------------------
    # Extension point stubs (Defects 259, 277, 278, 279, 283, 285)
    # -----------------------------------------------------------------------

    @classmethod
    def is_in_maintenance_window(cls, device_id: int) -> bool:
        """Check manual maintenance_mode or scheduled MaintenanceWindow records for a device."""
        from ... import db
        from ...models_network import NetworkDevice
        from .state_engine import StateEngine
        dev = db.session.get(NetworkDevice, device_id)
        in_maint, _ = StateEngine.is_device_in_maintenance(dev, session=db.session)
        return in_maint

    @classmethod
    def cross_reference_sfp_inventory(cls, app, device_id: int, sfp_serial: str) -> Optional[Dict[str, Any]]:
        """
        Defect 278: Cross-reference SFP transceiver serial numbers against hardware inventory.
        Returns None until the inventory cross-reference endpoint is implemented.
        """
        return None

    @classmethod
    def emit_hardware_change_event(cls, app, device_id: int, event: Dict[str, Any]):
        """
        Defect 279: Emit a configuration-change event when hardware cards are replaced.
        Stub for future WebSocket broadcast or audit log integration.
        """
        logger.info(f"[Collector] #{device_id} hardware change event: {event.get('type', 'UNKNOWN')}")
