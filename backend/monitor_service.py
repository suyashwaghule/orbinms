"""
OrbiNMS - Standalone Network Monitoring Service V2
==================================================
Independent, production-ready daemon process for real-time ISP network monitoring.
Completely decoupled from the Flask / Gunicorn web application lifecycle.
Uses bounded concurrency (8 workers) and mature PySNMP 6.x engine.

Run manually:
    python monitor_service.py

Run as systemd service:
    sudo systemctl start orbinms-monitor.service
"""

import os
import sys
import time
import signal
import logging

# Add parent directory to path to enable clean package resolution
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import create_app, db
from app.monitoring.v2.scheduler import monitoring_scheduler
from app.monitoring.v2.retention import retention_pruner
from app.monitoring.v2.trap_receiver import snmp_trap_receiver
from app.monitoring.v2.syslog_collector import syslog_collector

# Configure structured logging
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] [%(levelname)s] [orbinms-monitor-v2] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger('orbinms.monitoring.service')

# Set environment indicator so Flask app knows it is being run inside the standalone monitor
os.environ['IS_STANDALONE_MONITOR'] = 'true'
os.environ['DISABLE_BACKGROUND_WORKERS'] = 'true'

app = create_app()

_running = True

def handle_shutdown_signal(signum, frame):
    """Graceful termination handler for SIGINT / SIGTERM."""
    global _running
    sig_name = signal.Signals(signum).name if hasattr(signal, 'Signals') else str(signum)
    logger.info("Received signal %s. Initiating graceful shutdown...", sig_name)
    _running = False

def check_db_connection(app_instance) -> bool:
    """Validate database connectivity with reconnect resilience."""
    with app_instance.app_context():
        try:
            db.session.execute(db.text("SELECT 1"))
            return True
        except Exception as e:
            logger.warning("Database connectivity check failed: %s. Will retry...", str(e))
            db.session.rollback()
            return False

def main():
    """Main daemon runner."""
    global _running

    # Register OS signal handlers
    signal.signal(signal.SIGINT, handle_shutdown_signal)
    signal.signal(signal.SIGTERM, handle_shutdown_signal)
    if hasattr(signal, 'SIGHUP'):
        signal.signal(signal.SIGHUP, handle_shutdown_signal)

    logger.info("======================================================")
    logger.info("OrbiNMS Standalone Network Monitoring Engine V2")
    logger.info("Architecture: Single Bounded Pool (8 Workers) | PySNMP 6.x")
    logger.info("======================================================")

    # Validate database reachability before launching workers
    db_ok = False
    for attempt in range(1, 11):
        if check_db_connection(app):
            db_ok = True
            logger.info("Database connection verified successfully.")
            break
        logger.warning("Database unavailable (attempt %d/10). Retrying in 3 seconds...", attempt)
        time.sleep(3)

    if not db_ok:
        logger.error("Could not establish database connection after 10 attempts. Exiting.")
        sys.exit(1)

    # 1. Start Priority Scheduler (Availability, Health, PONs, ONUs, Optics, Traffic, MAC Table, Discovery)
    logger.info("Starting V2 Monitoring Scheduler...")
    monitoring_scheduler.start(app)

    # 2. Start Rolling 30-day Historical Data Retention Pruner
    logger.info("Starting V2 Data Retention Pruner (30-day rolling window)...")
    retention_pruner.start(app)

    # 2b. Auto Discovery Scheduler is disabled by default on cloud servers (opt-in via ENABLE_DISCOVERY_SCHEDULER=true)
    if os.environ.get('ENABLE_DISCOVERY_SCHEDULER', '').lower() == 'true':
        logger.info("Starting Auto Discovery Scheduler...")
        from app.modules.auto_discovery import discovery_scheduler
        discovery_scheduler.start(app)

    # 3. Start Real-Time SNMP Trap Receiver & Syslog Collector (opt-out via env)
    if os.environ.get('DISABLE_TRAP_RECEIVER', '').lower() != 'true':
        if snmp_trap_receiver.start(app):
            logger.info("SNMP Trap Receiver active on UDP port %s.", snmp_trap_receiver.get_status().get('port'))
        else:
            logger.warning("SNMP Trap Receiver did not bind: %s", snmp_trap_receiver.get_status().get('error'))

    if os.environ.get('DISABLE_SYSLOG_COLLECTOR', '').lower() != 'true':
        if syslog_collector.start(app):
            logger.info("Syslog Collector active on UDP port %s.", syslog_collector.get_status().get('port'))
        else:
            logger.warning("Syslog Collector did not bind: %s", syslog_collector.get_status().get('error'))

    logger.info("Monitoring engine V2 is fully active and processing device schedules.")

    # Main supervisory loop
    report_interval = 60  # Log status summary every 60 seconds
    ml_refresh_interval = 900  # Refresh Phase 5 Orbi ML anomaly & optical risk models every 15 minutes
    last_report = time.time()
    last_ml_refresh = time.time()

    while _running:
        try:
            time.sleep(1.0)
            now = time.time()
            if now - last_report >= report_interval:
                last_report = now
                status = monitoring_scheduler.get_status()
                total_exec = status.get('total_executed', status.get('poll_success_count', 0) + status.get('poll_failure_count', 0))
                total_succ = status.get('total_success', status.get('poll_success_count', 0))
                total_fail = status.get('total_failed', status.get('poll_failure_count', 0))
                avg_lat = status.get('average_duration_ms', status.get('average_poll_duration_ms', 0.0))
                dev_count = status.get('monitored_devices_count', 0)

                logger.info(
                    "Heartbeat | Status: %s | Devices Monitored: %d | Workers: %d/%d | Active Tasks: %d | Executed: %d (Success: %d, Fail: %d) | Avg Latency: %.1fms",
                    status.get('service_status'),
                    dev_count,
                    status.get('active_workers', 0),
                    status.get('max_workers', 8),
                    status.get('active_workers', 0),
                    total_exec,
                    total_succ,
                    total_fail,
                    avg_lat
                )

                # Periodic notification queue daemon tick (flushes quiet hours at 07:00 IST & processes retries)
                try:
                    from app.services_notification import run_notification_daemon_tick
                    run_notification_daemon_tick(app)
                except Exception as n_err:
                    logger.debug("Notification queue tick notice: %s", n_err)

            if now - last_ml_refresh >= ml_refresh_interval:
                last_ml_refresh = now
                try:
                    from app.modules.orbi_assistant.ml_engine import run_periodic_ml_refresh
                    run_periodic_ml_refresh(app)
                except Exception as ml_err:
                    logger.debug("Orbi ML refresh notice: %s", ml_err)
        except KeyboardInterrupt:

            _running = False
        except Exception as e:
            logger.error("Unexpected error in monitor service supervisory loop: %s", str(e), exc_info=True)

    # Graceful shutdown procedure
    logger.info("Stopping scheduler and draining worker pool...")
    snmp_trap_receiver.stop()
    syslog_collector.stop()
    monitoring_scheduler.stop()
    retention_pruner.stop()
    if os.environ.get('ENABLE_DISCOVERY_SCHEDULER', '').lower() == 'true':
        from app.modules.auto_discovery import discovery_scheduler
        discovery_scheduler.stop()

    logger.info("Joitex monitoring service V2 has shut down gracefully.")
    os._exit(0)

if __name__ == '__main__':
    main()
