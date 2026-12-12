"""Independent Discovery Scheduler & Interrupted-Job Crash Recovery."""

import logging
import threading
import time
from datetime import datetime, timedelta
from typing import Optional

from app import db
from .discovery_controller import discovery_controller
from .discovery_tasks import launch_discovery_job
from .discovery_utils import record_discovery_history
from .models import DiscoveryJob

logger = logging.getLogger('orbinms.auto_discovery.scheduler')


class DiscoveryScheduler:
    """
    Runs independent scheduled network discovery jobs without interfering with
    OrbiNMS core SNMP monitoring intervals. Recovers interrupted jobs after restarts.
    """

    def __init__(self, check_interval_seconds: int = 30):
        self.check_interval = check_interval_seconds
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._app = None
        self._started = False

    def recover_interrupted_jobs(self, app) -> int:
        """Mark any RUNNING/PAUSED jobs orphaned by process restart cleanly as INTERRUPTED."""
        recovered = 0
        try:
            with app.app_context():
                stale = DiscoveryJob.query.filter(
                    DiscoveryJob.status.in_(['RUNNING', 'PAUSED']),
                    DiscoveryJob.is_deleted == False,
                ).all()
                for job in stale:
                    if not discovery_controller.is_running(job.id):
                        job.status = 'INTERRUPTED'
                        job.current_phase = 'INTERRUPTED_ON_RESTART'
                        job.error_message = 'Job was interrupted by an application restart; re-run or resume to complete.'
                        record_discovery_history(
                            'JOB_INTERRUPTED',
                            f"Recovered interrupted discovery job #{job.id} ('{job.name}') after restart",
                            job_id=job.id,
                            tenant_id=job.tenant_id,
                            commit=False,
                        )
                        recovered += 1
                if recovered:
                    db.session.commit()
                    logger.info(f"[AutoDiscovery] Recovered {recovered} interrupted discovery job(s) after startup.")
        except Exception as exc:
            logger.debug(f"[AutoDiscovery] Interrupted-job recovery skipped: {exc}")
        return recovered

    def start(self, app) -> None:
        if self._started:
            return
        self._app = app
        self._stop_event.clear()
        self.recover_interrupted_jobs(app)
        self._thread = threading.Thread(target=self._run_loop, name="orbi-discovery-scheduler", daemon=True)
        self._thread.start()
        self._started = True

    def stop(self) -> None:
        self._stop_event.set()
        self._started = False

    def _run_loop(self) -> None:
        while not self._stop_event.wait(self.check_interval):
            try:
                self.tick(self._app)
            except Exception as exc:
                logger.warning(f"[AutoDiscovery] Scheduler tick note: {exc}")

    @staticmethod
    def tick(app) -> int:
        """Check scheduled DiscoveryJobs whose next_run_at <= now and spawn fresh runs."""
        if not app:
            return 0
        launched = 0
        now = datetime.utcnow()
        with app.app_context():
            due_jobs = DiscoveryJob.query.filter(
                DiscoveryJob.schedule_interval_minutes.isnot(None),
                DiscoveryJob.schedule_interval_minutes >= 5,
                DiscoveryJob.next_run_at <= now,
                DiscoveryJob.is_deleted == False,
                DiscoveryJob.status.in_(['COMPLETED', 'FAILED', 'CANCELLED', 'INTERRUPTED']),
            ).all()

            for template_job in due_jobs:
                clone = DiscoveryJob(
                    name=f"{template_job.name} (Scheduled)",
                    targets_json=template_job.targets_json,
                    snmp_version=template_job.snmp_version,
                    credential_id=template_job.credential_id,
                    scan_methods_json=template_job.scan_methods_json,
                    timeout_sec=template_job.timeout_sec,
                    retries=template_job.retries,
                    max_concurrency=template_job.max_concurrency,
                    auto_expand_subnets=template_job.auto_expand_subnets,
                    auto_import_policy_json=template_job.auto_import_policy_json,
                    site=template_job.site,
                    tenant_id=template_job.tenant_id,
                    created_by=template_job.created_by,
                    status='PENDING',
                    current_phase='SCHEDULED',
                )
                db.session.add(clone)
                template_job.next_run_at = now + timedelta(minutes=int(template_job.schedule_interval_minutes))
                db.session.flush()
                db.session.commit()
                launch_discovery_job(app, clone.id)
                launched += 1
        return launched


discovery_scheduler = DiscoveryScheduler()
