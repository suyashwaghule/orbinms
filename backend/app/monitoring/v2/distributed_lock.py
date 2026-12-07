"""Distributed Poller Coordination & Multi-POP HA Device Locking."""

import json
import logging
import os
import socket
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, Optional

from sqlalchemy.exc import IntegrityError

from app import db
from app.models_network import PollerDeviceLease, PollerNode

logger = logging.getLogger("orbinms.monitoring.distributed")


class DistributedCoordinator:
    """
    Coordinates device poll leases across horizontal poller instances.
    Uses Redis SET NX EX when REDIS_URL is configured and reachable;
    automatically falls back to atomic SQL leases (poller_device_leases).
    """

    def __init__(self, node_id: Optional[str] = None, redis_url: Optional[str] = None):
        self.node_id = node_id or os.environ.get("POLLER_NODE_ID") or f"{socket.gethostname()}-{uuid.uuid4().hex[:8]}"
        self.redis_url = redis_url if redis_url is not None else os.environ.get("REDIS_URL")
        self._redis_client = None
        self._redis_checked = False

    def _get_redis(self):
        if not self.redis_url:
            return None
        if self._redis_checked:
            return self._redis_client
        self._redis_checked = True
        try:
            import redis
            client = redis.from_url(self.redis_url, socket_connect_timeout=1.0, socket_timeout=1.0)
            client.ping()
            self._redis_client = client
        except Exception as exc:
            logger.debug("[DistributedCoordinator] Redis unavailable (%s); using SQL lease fallback.", exc)
            self._redis_client = None
        return self._redis_client

    @property
    def backend_name(self) -> str:
        return "redis" if self._get_redis() is not None else "sql"

    def acquire_device_lease(self, app, device_id: int, ttl_seconds: int = 90) -> bool:
        """Attempt non-blocking lease acquisition for device_id across pollers."""
        ttl = max(5, int(ttl_seconds or 90))
        r = self._get_redis()
        if r is not None:
            key = f"orbinms:poller:lease:{device_id}"
            try:
                cur = r.get(key)
                if cur and cur.decode("utf-8", errors="ignore") == self.node_id:
                    r.expire(key, ttl)
                    return True
                ok = r.set(key, self.node_id, nx=True, ex=ttl)
                return bool(ok)
            except Exception:
                pass

        # Atomic SQL fallback
        now = datetime.utcnow()
        expires = now + timedelta(seconds=ttl)
        with app.app_context():
            try:
                # Reap expired leases first
                PollerDeviceLease.query.filter(PollerDeviceLease.expires_at < now).delete()
                existing = PollerDeviceLease.query.filter_by(device_id=device_id).first()
                if existing:
                    if existing.owner_node_id == self.node_id or existing.expires_at < now:
                        existing.owner_node_id = self.node_id
                        existing.acquired_at = now
                        existing.expires_at = expires
                        db.session.commit()
                        return True
                    return False

                lease = PollerDeviceLease(
                    device_id=device_id,
                    owner_node_id=self.node_id,
                    acquired_at=now,
                    expires_at=expires,
                )
                db.session.add(lease)
                db.session.commit()
                return True
            except IntegrityError:
                db.session.rollback()
                return False
            except Exception as exc:
                db.session.rollback()
                logger.debug("[DistributedCoordinator] SQL lease error for device %s: %s", device_id, exc)
                return True  # Degrade open if table not yet migrated

    def release_device_lease(self, app, device_id: int):
        """Release device lease owned by this node."""
        r = self._get_redis()
        if r is not None:
            key = f"orbinms:poller:lease:{device_id}"
            try:
                val = r.get(key)
                if val and val.decode("utf-8", errors="ignore") == self.node_id:
                    r.delete(key)
                return
            except Exception:
                pass

        with app.app_context():
            try:
                PollerDeviceLease.query.filter_by(
                    device_id=device_id,
                    owner_node_id=self.node_id,
                ).delete()
                db.session.commit()
            except Exception:
                db.session.rollback()

    def heartbeat(
        self,
        app,
        *,
        workers: int = 8,
        site_scope: Optional[str] = None,
        region: str = "default",
        metrics: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Upsert PollerNode heartbeat record so multi-POP poller health is observable in UI/API."""
        now = datetime.utcnow()
        with app.app_context():
            try:
                node = PollerNode.query.filter_by(node_id=self.node_id).first()
                if not node:
                    node = PollerNode(
                        node_id=self.node_id,
                        hostname=socket.gethostname(),
                        site_scope=site_scope,
                        region=region or "default",
                        workers=workers,
                        lock_backend=self.backend_name,
                        status="ONLINE",
                        last_heartbeat=now,
                    )
                    db.session.add(node)
                else:
                    node.hostname = socket.gethostname()
                    node.workers = workers
                    node.lock_backend = self.backend_name
                    node.status = "ONLINE"
                    node.last_heartbeat = now
                    if site_scope is not None:
                        node.site_scope = site_scope
                    if region:
                        node.region = region
                if metrics is not None:
                    node.metrics_json = json.dumps(metrics)
                db.session.commit()
                return node.to_dict()
            except Exception as exc:
                db.session.rollback()
                return {"node_id": self.node_id, "status": "ONLINE", "error": str(exc)}
