"""
OrbiNMS - Celery Distributed Task Queue & Beat Scheduler
========================================================
Configures background worker tasks and periodic Beat schedules for
multi-OLT SNMP polling via Monitoring Engine V2.
"""

import os
from celery import Celery

broker_url = os.environ.get('CELERY_BROKER_URL', 'redis://localhost:6379/0')
result_backend = os.environ.get('CELERY_RESULT_BACKEND', 'redis://localhost:6379/0')

celery_app = Celery(
    'orbinms',
    broker=broker_url,
    backend=result_backend
)

celery_app.conf.update(
    task_serializer='json',
    accept_content=['json'],
    result_serializer='json',
    timezone='UTC',
    enable_utc=True,
    task_track_started=True,
    task_time_limit=300,
    beat_schedule={
        'periodic-olt-snmp-poll-every-15s': {
            'task': 'poll_olt_devices_task',
            'schedule': 15.0,
        },
        'periodic-mass-outage-check-every-60s': {
            'task': 'check_mass_outages_task',
            'schedule': 60.0,
        }
    }
)

@celery_app.task(name='poll_single_olt_celery_task')
def poll_single_olt_celery_task(olt_id):
    """Celery worker executing single OLT SNMP polling sweep via Engine V2."""
    try:
        from app import create_app
        from app.monitoring.v2.collector import Collector
        flask_app = create_app()
        result = Collector.poll_availability(flask_app, olt_id)
        Collector.poll_health(flask_app, olt_id)
        return {"status": "success", "olt_id": olt_id, "result": result}
    except Exception as e:
        return {"status": "error", "olt_id": olt_id, "error": str(e)}

@celery_app.task(name='poll_olt_devices_task')
def poll_olt_devices_task(olt_id_list=None):
    """Distributed background task to trigger multi-OLT SNMP polling across Celery workers."""
    try:
        from app import create_app
        from app.models_network import NetworkDevice
        flask_app = create_app()
        with flask_app.app_context():
            if olt_id_list:
                olts = NetworkDevice.query.filter(NetworkDevice.id.in_(olt_id_list)).all()
            else:
                olts = NetworkDevice.query.filter_by(is_monitored=True).all()

            dispatched = 0
            for olt in olts:
                poll_single_olt_celery_task.delay(olt.id)
                dispatched += 1
            return {"status": "success", "dispatched_workers": dispatched}
    except Exception as e:
        return {"status": "error", "error": str(e)}

@celery_app.task(name='check_mass_outages_task')
def check_mass_outages_task():
    """Distributed background task to sweep active OLTs for PON fiber cut / mass ONU outages."""
    try:
        from app import create_app
        from app.models_network import NetworkDevice
        from app.monitoring.v2.collector import Collector
        flask_app = create_app()
        swept = 0
        with flask_app.app_context():
            olts = NetworkDevice.query.filter(
                NetworkDevice.is_monitored.is_(True),
                NetworkDevice.device_type.in_(['olt', 'epon_olt', 'gpon_olt'])
            ).all()
            olt_ids = [o.id for o in olts]
        for oid in olt_ids:
            Collector.poll_onus(flask_app, oid)
            swept += 1
        return {"status": "success", "swept_olts": swept}
    except Exception as e:
        return {"status": "error", "error": str(e)}
