"""
Joitex IVM Monitoring Engine V2 - Data Retention Pruner
=======================================================
Rolling data retention pruner for historical time-series telemetry.
Safely purges historical records older than RETENTION_DAYS (default: 30 days).
Never touches current state tables.
"""

import os
import logging
import threading
from datetime import datetime, timedelta
from typing import Dict, Any, Optional

from ... import db
from ...models_network import (
    OLTHealthMetric, ONUOpticalMetric, ONUEvent, OLTEvent,
    ONUTrafficMetric, OLTPonPerfMetric
)

logger = logging.getLogger('joitex.monitoring.retention')

RETENTION_DAYS = int(os.environ.get('MONITOR_RETENTION_DAYS', 30))
PRUNE_INTERVAL_SECONDS = int(os.environ.get('MONITOR_PRUNE_INTERVAL', 3600)) # Hourly

class RetentionPruner:
    """Scheduled background cleaner for expired historical metrics."""

    def __init__(self):
        self._pruner_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._last_prune_at: Optional[datetime] = None
        self._total_pruned_lifetime = 0
        self._lock = threading.Lock()

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                'retention_days': RETENTION_DAYS,
                'prune_interval_seconds': PRUNE_INTERVAL_SECONDS,
                'last_prune_at': self._last_prune_at.isoformat() if self._last_prune_at else None,
                'total_pruned_lifetime': self._total_pruned_lifetime
            }

    def prune(self, app) -> Dict[str, int]:
        """Purge time-series records older than RETENTION_DAYS."""
        cutoff = datetime.utcnow() - timedelta(days=RETENTION_DAYS)
        stats = {
            'olt_health_metrics': 0,
            'onu_optical_metrics': 0,
            'onu_traffic_metrics': 0,
            'olt_pon_perf_metrics': 0,
            'onu_events': 0,
            'olt_events': 0
        }

        with app.app_context():
            try:
                stats['olt_health_metrics'] = OLTHealthMetric.query.filter(OLTHealthMetric.created_at < cutoff).delete(synchronize_session=False)
                stats['onu_optical_metrics'] = ONUOpticalMetric.query.filter(ONUOpticalMetric.created_at < cutoff).delete(synchronize_session=False)
                stats['onu_traffic_metrics'] = ONUTrafficMetric.query.filter(ONUTrafficMetric.created_at < cutoff).delete(synchronize_session=False)
                stats['olt_pon_perf_metrics'] = OLTPonPerfMetric.query.filter(OLTPonPerfMetric.created_at < cutoff).delete(synchronize_session=False)
                # Keep critical events slightly longer (90 days)
                event_cutoff = datetime.utcnow() - timedelta(days=max(RETENTION_DAYS, 90))
                stats['onu_events'] = ONUEvent.query.filter(ONUEvent.created_at < event_cutoff).delete(synchronize_session=False)
                stats['olt_events'] = OLTEvent.query.filter(OLTEvent.created_at < event_cutoff).delete(synchronize_session=False)

                db.session.commit()
                total = sum(stats.values())
                with self._lock:
                    self._last_prune_at = datetime.utcnow()
                    self._total_pruned_lifetime += total

                if total > 0:
                    logger.info(f"Retention pruner purged {total} historical records older than {cutoff.isoformat()}")
            except Exception as e:
                db.session.rollback()
                logger.error(f"Error during retention pruning: {e}", exc_info=True)
            finally:
                db.session.remove()

        return stats

    def _loop(self, app):
        logger.info("Retention pruner thread started.")
        while not self._stop_event.is_set():
            self.prune(app)
            elapsed = 0
            while elapsed < PRUNE_INTERVAL_SECONDS and not self._stop_event.is_set():
                self._stop_event.wait(timeout=10.0)
                elapsed += 10
        logger.info("Retention pruner thread terminated cleanly.")

    def start(self, app):
        if self._pruner_thread and self._pruner_thread.is_alive():
            return
        self._stop_event.clear()
        self._pruner_thread = threading.Thread(target=self._loop, args=(app,), name="RetentionPrunerThread", daemon=True)
        self._pruner_thread.start()

    def stop(self):
        self._stop_event.set()
        if self._pruner_thread and self._pruner_thread.is_alive():
            self._pruner_thread.join(timeout=3.0)

# Singleton Global Retention Pruner Instance
retention_pruner = RetentionPruner()
