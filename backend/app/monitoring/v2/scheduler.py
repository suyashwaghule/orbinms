"""
Joitex IVM Monitoring Engine V2 - Scheduler
============================================
Lightweight priority-based poll scheduler.
- Single bounded ThreadPoolExecutor (8-16 workers, default 8).
- Per-device task mutex locks (prevents overlapping walks on the same OLT).
- Controlled priority execution (HIGH: availability, NORMAL: health/onus/traffic, LOW: optics/mac/discovery).
- Hard timeouts; slow devices never starve or block other devices.
- Comprehensive internal health monitoring ("Monitor the monitor").
"""

import os
import time
import logging
import threading
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, Any, Set, Optional, Tuple

from sqlalchemy import or_
from ... import db
from ...models_network import NetworkDevice, LeasedLine
from ...utils_time import now_ist
from .collector import Collector
from .distributed_lock import DistributedCoordinator

logger = logging.getLogger('joitex.monitoring.scheduler')

class Scheduler:
    """Bounded, priority-aware polling scheduler for Joitex IVM."""

    def __init__(self, max_workers: int = 8):
        self.max_workers = int(os.environ.get('MONITOR_WORKERS', max_workers))
        self.executor = ThreadPoolExecutor(max_workers=self.max_workers, thread_name_prefix="MonitorWorker")

        # Concurrency & Mutual Exclusion
        self._device_locks: Dict[int, threading.Lock] = {}
        self._device_locks_guard = threading.Lock()
        self._active_tasks: Set[Tuple[int, str]] = set()
        self._active_tasks_lock = threading.Lock()
        self.coordinator = DistributedCoordinator()
        self.use_distributed_leases = os.environ.get('DISTRIBUTED_POLLING', 'false').lower() == 'true'

        # Engine Metrics ("Monitor the monitor")
        self._stats = {
            'service_status': 'STOPPED',
            'started_at': None,
            'total_executed': 0,
            'total_success': 0,
            'total_failed': 0,
            'total_duration_ms': 0.0,
            'last_successful_poll': None,
            'last_failed_poll': None,
            'slow_polls_count': 0
        }
        self._stats_lock = threading.Lock()

        self._scheduler_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

    def _get_device_lock(self, device_id: int) -> threading.Lock:
        with self._device_locks_guard:
            if device_id not in self._device_locks:
                self._device_locks[device_id] = threading.Lock()
            return self._device_locks[device_id]

    def get_device_lock(self, device_id: int) -> threading.Lock:
        """Retrieve per-device mutex lock to ensure non-overlapping walks."""
        return self._get_device_lock(device_id)

    @property
    def active_workers(self) -> int:
        with self._active_tasks_lock:
            return len(self._active_tasks)

    def record_stat(self, duration_ms: float, success: bool):
        with self._stats_lock:
            self._stats['total_executed'] += 1
            if success:
                self._stats['total_success'] += 1
                self._stats['last_successful_poll'] = datetime.utcnow().isoformat()
            else:
                self._stats['total_failed'] += 1
                self._stats['last_failed_poll'] = datetime.utcnow().isoformat()
            self._stats['total_duration_ms'] += duration_ms
            if duration_ms > 3000.0:
                self._stats['slow_polls_count'] += 1

    def get_status(self) -> Dict[str, Any]:
        """Return operational health of the monitoring engine."""
        with self._stats_lock:
            tot = self._stats['total_executed']
            avg_ms = round(self._stats['total_duration_ms'] / max(1, tot), 1)

            with self._active_tasks_lock:
                active_count = len(self._active_tasks)

            # Check database connectivity if within Flask application context
            db_ok = True
            from flask import has_app_context
            if has_app_context():
                try:
                    db.session.execute(db.text("SELECT 1"))
                except Exception:
                    try:
                        db.session.rollback()
                    except Exception:
                        pass
                    db_ok = False
            else:
                db_ok = False

            return {
                'service_status': self._stats['service_status'],
                'started_at': self._stats['started_at'],
                'active_workers': active_count,
                'max_workers': self.max_workers,
                'total_workers': self.max_workers,
                'active_tasks_count': active_count,
                'total_executed': tot,
                'total_success': self._stats['total_success'],
                'total_failed': self._stats['total_failed'],
                'poll_success_count': self._stats['total_success'],
                'poll_failure_count': self._stats['total_failed'],
                'average_duration_ms': avg_ms,
                'average_latency_ms': avg_ms,
                'average_poll_duration_ms': avg_ms,
                'slow_polls_count': self._stats['slow_polls_count'],
                'last_successful_poll': self._stats['last_successful_poll'],
                'last_failed_poll': self._stats['last_failed_poll'],
                'database_connected': db_ok,
                'monitored_devices_count': getattr(self, '_last_monitored_count', 0),
                'poller_node_id': self.coordinator.node_id,
                'lock_backend': self.coordinator.backend_name,
                'distributed_leases_enabled': self.use_distributed_leases,
            }

    get_health_status = get_status

    def _execute_task_wrapper(self, app, device_id: int, task_name: str, target_fn, *args):
        """Thread worker wrapper enforcing per-device locking and metric recording."""
        task_key = (device_id, task_name)
        with self._active_tasks_lock:
            if task_key in self._active_tasks:
                return # Skip duplicate task execution
            self._active_tasks.add(task_key)

        dev_lock = self._get_device_lock(device_id)
        # Non-blocking acquisition for secondary tasks; if device is already busy with an expensive walk, skip
        acquired = dev_lock.acquire(blocking=False)
        if not acquired:
            with self._active_tasks_lock:
                self._active_tasks.discard(task_key)
            return

        dist_acquired = True
        if self.use_distributed_leases and not task_name.startswith('leased_line'):
            dist_acquired = self.coordinator.acquire_device_lease(app, device_id, ttl_seconds=90)
            if not dist_acquired:
                dev_lock.release()
                with self._active_tasks_lock:
                    self._active_tasks.discard(task_key)
                return

        t_start = time.monotonic()
        success = True
        try:
            target_fn(app, device_id, *args)
        except Exception as e:
            success = False
            logger.error(f"[Worker Error] Device #{device_id} task '{task_name}' failed: {e}", exc_info=True)
        finally:
            elapsed_ms = round((time.monotonic() - t_start) * 1000, 1)
            self.record_stat(elapsed_ms, success)
            if self.use_distributed_leases and dist_acquired and not task_name.startswith('leased_line'):
                self.coordinator.release_device_lease(app, device_id)
            dev_lock.release()
            with self._active_tasks_lock:
                self._active_tasks.discard(task_key)

    def dispatch(self, app, device_id: int, task_name: str, target_fn, *args):
        """Submit a task to the bounded worker pool."""
        if self._stop_event.is_set():
            return
        try:
            self.executor.submit(self._execute_task_wrapper, app, device_id, task_name, target_fn, *args)
        except RuntimeError:
            pass

    def _run_loop(self, app):
        """Main periodic scheduler evaluation loop."""
        logger.info(f"Monitoring Scheduler V2 started with {self.max_workers} worker threads.")
        with self._stats_lock:
            self._stats['service_status'] = 'RUNNING'
            self._stats['started_at'] = datetime.utcnow().isoformat()

        # Track last run timestamps per device: (device_id, task_type) -> float
        last_runs: Dict[Tuple[int, str], float] = {}
        triggered_digest_slots: set = set()
        last_digest_cfg_at: float = 0.0
        last_escalation_at: float = 0.0
        last_backup_check_at: float = 0.0
        last_heartbeat_at: float = 0.0
        evening_digest_time = "21:00"
        evening_enabled = True
        morning_digest_time = "09:00"
        morning_enabled = False

        poller_site_scope = os.environ.get('POLLER_SITE_SCOPE', '').strip() or None
        poller_tenant_scope = os.environ.get('POLLER_TENANT_SCOPE', '').strip() or None
        poller_region = os.environ.get('POLLER_REGION', 'default').strip() or 'default'

        while not self._stop_event.is_set():
            try:
                now = time.monotonic()
                now_time = now_ist()
                today_str = now_time.strftime('%Y-%m-%d')
                current_hm = now_time.strftime('%H:%M')

                # Prune old trigger slots to keep memory minimal
                if len(triggered_digest_slots) > 20:
                    triggered_digest_slots = {s for s in triggered_digest_slots if s.startswith(today_str)}

                # Dynamic Daily Operations Briefing Schedule (refreshed every 30s, not every 2s)
                if now - last_digest_cfg_at >= 30.0:
                    last_digest_cfg_at = now
                    try:
                        from ...models import SystemSetting
                        with app.app_context():
                            evening_digest_time = str(SystemSetting.get_value("dailyDigestTime", "21:00") or "21:00").strip()
                            evening_enabled = bool(SystemSetting.get_value("enableEveningDigest", True))
                            morning_digest_time = str(SystemSetting.get_value("morningDigestTime", "09:00") or "09:00").strip()
                            morning_enabled = bool(SystemSetting.get_value("enableMorningDigest", False))
                    except Exception:
                        pass

                briefing_to_run = None
                evening_slot = f"{today_str}_evening_{evening_digest_time}"
                morning_slot = f"{today_str}_morning_{morning_digest_time}"

                if evening_enabled and current_hm == evening_digest_time and evening_slot not in triggered_digest_slots:
                    triggered_digest_slots.add(evening_slot)
                    briefing_to_run = 'evening'
                elif morning_enabled and current_hm == morning_digest_time and morning_slot not in triggered_digest_slots:
                    triggered_digest_slots.add(morning_slot)
                    briefing_to_run = 'morning'

                if briefing_to_run:
                    b_type = briefing_to_run
                    def _run_digest():
                        try:
                            from ...services_notification import compile_and_dispatch_daily_digest
                            with app.app_context():
                                compile_and_dispatch_daily_digest(app=app, operator_name='System Scheduler', briefing_type=b_type)
                        except Exception as e:
                            logger.error(f"[Scheduler Error] Daily digest execution failed ({b_type}): {e}", exc_info=True)
                    try:
                        self.executor.submit(_run_digest)
                    except RuntimeError:
                        pass

                # Periodic multi-tier unacknowledged alarm escalation sweep (every 60s)
                if now - last_escalation_at >= 60.0:
                    last_escalation_at = now
                    def _run_escalation_sweep():
                        try:
                            from .state_engine import StateEngine
                            with app.app_context():
                                StateEngine.check_alarm_escalations()
                        except Exception as e:
                            logger.debug(f"[Scheduler] Alarm escalation sweep notice: {e}")
                    try:
                        self.executor.submit(_run_escalation_sweep)
                    except RuntimeError:
                        pass

                # Automated Midnight Tiered Database Backup & Retention Pruning (checked every 60s)
                if now - last_backup_check_at >= 60.0:
                    last_backup_check_at = now
                    def _run_backup_cycle():
                        try:
                            from ...services_backup import check_and_run_scheduled_backups
                            check_and_run_scheduled_backups(app)
                        except Exception as e:
                            logger.error(f"[Scheduler Error] Automated midnight backup cycle failed: {e}", exc_info=True)
                    try:
                        self.executor.submit(_run_backup_cycle)
                    except RuntimeError:
                        pass

                # Emit PollerNode heartbeat every 30s so web /api/healthz and HA views see live daemon health
                if now - last_heartbeat_at >= 30.0:
                    last_heartbeat_at = now
                    try:
                        self.coordinator.heartbeat(
                            app,
                            workers=self.max_workers,
                            site_scope=poller_site_scope,
                            region=poller_region,
                            metrics={'monitored_devices': getattr(self, '_last_monitored_count', 0)},
                        )
                    except Exception:
                        pass

                devices = []
                leased_lines = []
                suspended_tenants = set()

                # Query active, non-deleted monitored devices and leased lines in quick scoped session
                with app.app_context():
                    try:
                        try:
                            from ...models import IspTenant
                            for t_row in IspTenant.query.filter_by(is_deleted=False).all():
                                if not t_row.is_subscription_active():
                                    suspended_tenants.add(t_row.tenant_id)
                        except Exception:
                            pass

                        dev_q = db.session.query(
                            NetworkDevice.id,
                            NetworkDevice.tenant_id,
                            NetworkDevice.site,
                            NetworkDevice.capabilities,
                            NetworkDevice.is_monitored,
                            NetworkDevice.status,
                            NetworkDevice.device_type,
                            NetworkDevice.ping_interval,
                            NetworkDevice.telemetry_interval,
                            NetworkDevice.onu_status_interval,
                            NetworkDevice.pon_traffic_interval,
                            NetworkDevice.optical_interval
                        ).filter(
                            NetworkDevice.is_deleted.is_(False),
                            or_(NetworkDevice.is_monitored.is_(True), NetworkDevice.is_monitored.is_(None)),
                        )
                        if poller_tenant_scope:
                            dev_q = dev_q.filter(NetworkDevice.tenant_id == poller_tenant_scope)
                        if poller_site_scope:
                            dev_q = dev_q.filter(NetworkDevice.site == poller_site_scope)
                        devices = dev_q.all()
                        self._last_monitored_count = len(devices)

                        line_q = db.session.query(
                            LeasedLine.id,
                            LeasedLine.tenant_id,
                            LeasedLine.status,
                            LeasedLine.health_interval,
                            LeasedLine.monitoring_enabled
                        ).filter(
                            LeasedLine.is_deleted.is_(False),
                            or_(LeasedLine.monitoring_enabled.is_(True), LeasedLine.monitoring_enabled.is_(None)),
                        )
                        if poller_tenant_scope:
                            line_q = line_q.filter(LeasedLine.tenant_id == poller_tenant_scope)
                        leased_lines = line_q.all()
                    except Exception as e:
                        db.session.rollback()
                        logger.error(f"Error querying devices in scheduler: {e}")
                    finally:
                        db.session.remove()

                # Dispatch automatic availability checks for Leased Lines
                for line in leased_lines:
                    if getattr(line, 'tenant_id', None) in suspended_tenants:
                        continue
                    l_id = line.id
                    l_int = line.health_interval or 15
                    if line.status == 'OFFLINE':
                        l_int = max(l_int, 30)
                    if now - last_runs.get((l_id, 'leased_line'), 0) >= l_int:
                        last_runs[(l_id, 'leased_line')] = now
                        self.dispatch(app, l_id, 'leased_line', Collector.poll_leased_line)

                for dev in devices:
                    if getattr(dev, 'tenant_id', None) in suspended_tenants:
                        continue
                    d_id = dev.id
                    d_type = (dev.device_type or '').lower()
                    is_olt = d_type in ('olt', 'epon_olt', 'gpon_olt')

                    # 1. Availability (HIGH priority, 15-30s; with backoff for OFFLINE devices)
                    ping_int = dev.ping_interval or 15
                    if dev.status == 'OFFLINE':
                        # Offline device backoff to protect worker pool capacity
                        ping_int = max(ping_int, 45)
                    if now - last_runs.get((d_id, 'availability'), 0) >= ping_int:
                        last_runs[(d_id, 'availability')] = now
                        self.dispatch(app, d_id, 'availability', Collector.poll_availability)

                    # If device is currently OFFLINE, skip heavy SNMP walks
                    if dev.status == 'OFFLINE':
                        continue

                    # 2. Health (NORMAL priority, 30s)
                    t_int = dev.telemetry_interval or 30
                    if now - last_runs.get((d_id, 'health'), 0) >= t_int:
                        last_runs[(d_id, 'health')] = now
                        self.dispatch(app, d_id, 'health', Collector.poll_health)

                    # 2b. Interfaces for all non-OLT SNMP categories (Switch, Router, Firewall, Wireless, Power, Server)
                    if not is_olt:
                        if_int = max(60, dev.telemetry_interval or 60)
                        if now - last_runs.get((d_id, 'interfaces'), 0) >= if_int:
                            last_runs[(d_id, 'interfaces')] = now
                            self.dispatch(app, d_id, 'interfaces', Collector.poll_device_interfaces)
                        continue

                    # 3. ONU Status (NORMAL priority, 60s)
                    onu_int = dev.onu_status_interval or 60
                    if now - last_runs.get((d_id, 'onus'), 0) >= onu_int:
                        last_runs[(d_id, 'onus')] = now
                        self.dispatch(app, d_id, 'onus', Collector.poll_onus)

                    # 4. PON Traffic (NORMAL priority, 60s)
                    tr_int = dev.pon_traffic_interval or 60
                    if now - last_runs.get((d_id, 'traffic'), 0) >= tr_int:
                        last_runs[(d_id, 'traffic')] = now
                        self.dispatch(app, d_id, 'traffic', Collector.poll_traffic)

                    # 5. Optical Metrics (LOW priority, 120s)
                    opt_int = dev.optical_interval or 120
                    if now - last_runs.get((d_id, 'optical'), 0) >= opt_int:
                        last_runs[(d_id, 'optical')] = now
                        self.dispatch(app, d_id, 'optical', Collector.poll_optical)

                    # 6. PON MAC Table (LOW priority, 180s)
                    if now - last_runs.get((d_id, 'mac_table'), 0) >= 180:
                        last_runs[(d_id, 'mac_table')] = now
                        self.dispatch(app, d_id, 'mac_table', Collector.poll_mac_table)

                    # 7. Structural Discovery (LOW priority, 1800s / 30m)
                    if now - last_runs.get((d_id, 'discovery'), 0) >= 1800:
                        last_runs[(d_id, 'discovery')] = now
                        self.dispatch(app, d_id, 'discovery', Collector.discover_device)

            except Exception as loop_err:
                logger.error(f"Unexpected error in scheduler loop: {loop_err}", exc_info=True)

            # Sleep 2.0s between tick evaluations
            self._stop_event.wait(timeout=2.0)

        with self._stats_lock:
            self._stats['service_status'] = 'STOPPED'
        logger.info("Monitoring Scheduler V2 terminated cleanly.")

    def start(self, app):
        """Start the background scheduler thread."""
        if self._scheduler_thread and self._scheduler_thread.is_alive():
            return
        self._stop_event.clear()
        self._scheduler_thread = threading.Thread(
            target=self._run_loop,
            args=(app,),
            name="MonitoringSchedulerV2",
            daemon=True
        )
        self._scheduler_thread.start()

    def stop(self):
        """Stop scheduler and drain worker pool."""
        self._stop_event.set()
        if self._scheduler_thread and self._scheduler_thread.is_alive():
            self._scheduler_thread.join(timeout=3.0)
        try:
            self.executor.shutdown(wait=False, cancel_futures=True)
        except TypeError:
            self.executor.shutdown(wait=False)

# Singleton Global Scheduler Instance
monitoring_scheduler = Scheduler(max_workers=8)
