"""Background Task Runner & Async Dispatch for Auto Discovery Jobs."""

import logging
import threading
from typing import Optional

from app.monitoring.v2.snmp_client import SNMPClient
from .discovery_controller import discovery_controller, execute_discovery_job

logger = logging.getLogger('orbinms.auto_discovery.tasks')


def launch_discovery_job(
    app,
    job_id: int,
    inline_community: Optional[str] = None,
    run_sync: bool = False,
    snmp_client: Optional[SNMPClient] = None,
):
    """
    Launch discovery job asynchronously in a bounded daemon thread so Flask request workers
    never block. Set run_sync=True only for deterministic unit/integration tests.
    """
    if run_sync:
        return execute_discovery_job(app, job_id, inline_community=inline_community, snmp_client=snmp_client)

    t = threading.Thread(
        target=execute_discovery_job,
        args=(app, job_id),
        kwargs={'inline_community': inline_community, 'snmp_client': snmp_client},
        name=f"orbi-autodiscovery-{job_id}",
        daemon=True,
    )
    discovery_controller.set_thread(job_id, t)
    t.start()
    return t
