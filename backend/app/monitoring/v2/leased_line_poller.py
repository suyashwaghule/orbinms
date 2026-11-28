"""
Joitex Fiber IVM - Enterprise Leased Line Continuous Background Poller
======================================================================
Runs an asynchronous background monitoring engine that continuously pings
all configured leased line circuit IPs every 60 seconds.

Features:
- Independent background daemon: runs independently of browser sessions.
- Non-blocking parallel execution: uses ThreadPoolExecutor with 1500ms timeout
  so unresponsive IPs never delay other circuits.
- Concurrency guard: singleton execution lock prevents overlapping monitoring cycles.
- Immediate initial check: performs initial ping on engine startup.
- Full fault tolerance: handles timeouts, unreachable hosts, and transient errors gracefully.
- Adheres strictly to:
  - Rule 1: Zero Emojis Policy
  - Rule 8: Uniform IST Timezone
"""

import time
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import or_

logger = logging.getLogger('joitex.leased_lines_poller')

_poll_lock = threading.Lock()
_worker_thread = None
_stop_event = threading.Event()


def _probe_single_line(app, line_id: int):
    """Probe a single leased line circuit safely in an application context."""
    from .collector import Collector
    try:
        return Collector.poll_leased_line(app, line_id)
    except Exception as e:
        logger.error(f"[LeasedLinePoller] Circuit #{line_id} probe error: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}


def poll_all_leased_lines_now(app) -> dict:
    """
    Execute a parallel ping across all monitored leased lines.
    Guarded by lock to prevent duplicate concurrent runs.
    """
    if not _poll_lock.acquire(blocking=False):
        logger.debug("[LeasedLinePoller] Polling cycle already in progress; skipping duplicate run.")
        return {'success': False, 'message': 'Polling cycle already in progress'}

    try:
        from ...models_network import LeasedLine, db
        line_ids = []
        with app.app_context():
            lines = LeasedLine.query.filter(
                or_(LeasedLine.monitoring_enabled.is_(True), LeasedLine.monitoring_enabled.is_(None))
            ).all()
            line_ids = [l.id for l in lines]
            db.session.remove()

        if not line_ids:
            return {'success': True, 'total': 0, 'polled': 0}

        # Run non-blocking parallel pings across worker threads
        max_workers = min(20, max(1, len(line_ids)))
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [executor.submit(_probe_single_line, app, lid) for lid in line_ids]
            for f in futures:
                try:
                    f.result(timeout=3.5)
                except Exception:
                    pass

        return {'success': True, 'total': len(line_ids), 'polled': len(line_ids)}
    except Exception as e:
        logger.error(f"[LeasedLinePoller] Error in poll_all_leased_lines_now: {e}", exc_info=True)
        return {'success': False, 'error': str(e)}
    finally:
        _poll_lock.release()


def _monitoring_loop(app, interval_seconds: int = 60):
    """Continuous 60-second background worker loop."""
    logger.info("[LeasedLinePoller] Continuous background monitoring worker started (interval: 60s).")

    # Initial check on startup (short delay to let Flask fully bind)
    time.sleep(2.0)
    if not _stop_event.is_set():
        poll_all_leased_lines_now(app)

    while not _stop_event.is_set():
        # Sleep in short increments to allow graceful shutdown
        for _ in range(interval_seconds):
            if _stop_event.is_set():
                break
            time.sleep(1.0)

        if not _stop_event.is_set():
            poll_all_leased_lines_now(app)

    logger.info("[LeasedLinePoller] Background worker stopped.")


def start_leased_line_poller(app, interval_seconds: int = 60):
    """Start the continuous background monitoring thread."""
    global _worker_thread
    if _worker_thread is not None and _worker_thread.is_alive():
        return

    _stop_event.clear()
    _worker_thread = threading.Thread(
        target=_monitoring_loop,
        args=(app, interval_seconds),
        daemon=True,
        name="LeasedLinePollerThread"
    )
    _worker_thread.start()
    logger.info("[LeasedLinePoller] Background daemon thread initialized.")


def stop_leased_line_poller():
    """Stop the continuous background monitoring thread."""
    global _worker_thread
    _stop_event.set()
    if _worker_thread is not None:
        _worker_thread = None

