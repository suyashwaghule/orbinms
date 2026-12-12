"""Real PySNMP UDP SNMPv1/v2c Trap Receiver persisting traps and triggering device events."""

import asyncio
import json
import logging
import os
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional

from pysnmp.carrier.asyncio.dgram import udp
from pysnmp.entity import config as pysnmp_config, engine as pysnmp_engine
from pysnmp.entity.rfc3413 import ntfrcv

logger = logging.getLogger("orbinms.monitoring.traps")

STANDARD_TRAP_OIDS = {
    "1.3.6.1.6.3.1.1.5.1": ("coldStart", "critical"),
    "1.3.6.1.6.3.1.1.5.2": ("warmStart", "warning"),
    "1.3.6.1.6.3.1.1.5.3": ("linkDown", "critical"),
    "1.3.6.1.6.3.1.1.5.4": ("linkUp", "info"),
    "1.3.6.1.6.3.1.1.5.5": ("authenticationFailure", "warning"),
    "1.3.6.1.6.3.1.1.5.6": ("egpNeighborLoss", "warning"),
}

ENTERPRISE_TRAP_OIDS = {
    # MIKROTIK-MIB::mtxrNotifications
    "1.3.6.1.4.1.14988.1.1.9.0.1": ("mtxrTrap", "warning"),
    "1.3.6.1.4.1.14988.1.1.9.0.2": ("mtxrTemperatureException", "critical"),
}

TRAP_OID_CATALOG = {**STANDARD_TRAP_OIDS, **ENTERPRISE_TRAP_OIDS}


class SNMPTrapReceiver:
    """Threaded asyncio PySNMP NotificationReceiver daemon bound to UDP SNMP_TRAP_PORT."""

    def __init__(self):
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._app = None
        self._ready = threading.Event()
        self._is_running = False
        self._port = int(os.environ.get("SNMP_TRAP_PORT", 162))
        self._bind_host = os.environ.get("SNMP_TRAP_BIND", "0.0.0.0")
        self._packets_received = 0
        self._last_trap_at: Optional[datetime] = None
        self._last_error: Optional[str] = None
        self._db_lock = threading.Lock()
        self._communities = [
            c.strip()
            for c in os.environ.get("SNMP_TRAP_COMMUNITIES", "public,private").split(",")
            if c.strip()
        ]

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "status": "OPERATIONAL" if self._is_running else ("ERROR" if self._last_error else "STOPPED"),
                "is_running": self._is_running,
                "implemented": True,
                "bind_host": self._bind_host,
                "port": self._port,
                "packets_received": self._packets_received,
                "last_trap_at": self._last_trap_at.isoformat() if self._last_trap_at else None,
                "error": self._last_error,
            }

    def start(self, app, port: Optional[int] = None, bind_host: Optional[str] = None, communities: Optional[List[str]] = None) -> bool:
        with self._lock:
            if self._is_running:
                return True
            self._app = app
            if port is not None:
                self._port = int(port)
            if bind_host is not None:
                self._bind_host = bind_host
            if communities is not None:
                self._communities = list(communities)
            self._last_error = None
            self._ready.clear()
            self._thread = threading.Thread(target=self._run_loop, name="SNMPTrapReceiver", daemon=True)
            self._thread.start()

        self._ready.wait(timeout=5.0)
        return self._is_running

    def stop(self):
        with self._lock:
            loop = self._loop
            self._is_running = False
        if loop and loop.is_running():
            loop.call_soon_threadsafe(loop.stop)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)

    def _run_loop(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        snmp_eng = None
        try:
            snmp_eng = pysnmp_engine.SnmpEngine()
            pysnmp_config.addTransport(
                snmp_eng,
                udp.domainName,
                udp.UdpTransport().openServerMode((self._bind_host, self._port)),
            )
            for idx, comm in enumerate(self._communities or ["public"], start=1):
                pysnmp_config.addV1System(snmp_eng, f"trap-area-{idx}", comm)

            ntfrcv.NotificationReceiver(snmp_eng, self._on_trap_callback)
            with self._lock:
                self._is_running = True
                self._last_error = None
            self._ready.set()
            logger.info("[TrapReceiver] Listening on UDP %s:%s", self._bind_host, self._port)
            loop.run_forever()
        except Exception as exc:
            with self._lock:
                self._is_running = False
                self._last_error = str(exc)
            self._ready.set()
            logger.warning("[TrapReceiver] Failed to bind UDP %s:%s: %s", self._bind_host, self._port, exc)
        finally:
            try:
                if snmp_eng:
                    snmp_eng.transportDispatcher.closeDispatcher()
            except Exception:
                pass
            loop.close()

    def _on_trap_callback(self, snmpEngine, stateReference, contextEngineId, contextName, varBinds, cbCtx):
        try:
            exec_ctx = snmpEngine.observer.getExecutionContext("rfc3412.receiveMessage:request")
            transport_addr = exec_ctx.get("transportAddress")
            source_ip = str(transport_addr[0]) if transport_addr else "0.0.0.0"
            sec_name = str(exec_ctx.get("securityName", "") or "")
        except Exception:
            source_ip = "0.0.0.0"
            sec_name = ""

        parsed_vbs: List[Dict[str, str]] = []
        trap_oid = "unknown"
        try:
            from .mib_catalog import mib_catalog
        except Exception:
            mib_catalog = None

        for oid, val in varBinds:
            oid_s = str(oid).lstrip(".")
            val_s = str(val)
            vb_entry: Dict[str, str] = {"oid": oid_s, "value": val_s}
            if mib_catalog is not None:
                try:
                    info = mib_catalog.lookup_oid(oid_s, max_trim=3)
                    if info:
                        vb_entry["symbol"] = info["fq_name"]
                except Exception:
                    pass
            parsed_vbs.append(vb_entry)
            if oid_s == "1.3.6.1.6.3.1.1.4.1.0":
                trap_oid = val_s.lstrip(".")

        if trap_oid in TRAP_OID_CATALOG:
            trap_name, severity = TRAP_OID_CATALOG[trap_oid]
        elif mib_catalog is not None:
            t_info = None
            try:
                t_info = mib_catalog.lookup_trap(trap_oid)
            except Exception:
                t_info = None
            if t_info:
                trap_name = f"{t_info['module']}::{t_info['symbol']}" if t_info.get("module") else t_info["symbol"]
                severity = t_info.get("severity") or "info"
            else:
                trap_name, severity = trap_oid, "info"
        else:
            trap_name, severity = trap_oid, "info"

        summary = f"{trap_name} from {source_ip} ({len(parsed_vbs)} varbinds)"

        with self._lock:
            self._packets_received += 1
            self._last_trap_at = datetime.utcnow()

        if self._app is not None:
            self._persist_trap(source_ip, sec_name, trap_oid, trap_name, severity, parsed_vbs, summary)

    def _persist_trap(
        self,
        source_ip: str,
        community: str,
        trap_oid: str,
        trap_name: str,
        severity: str,
        varbinds: List[Dict[str, str]],
        summary: str,
    ):
        from ... import db
        from ...models_network import NetworkDevice, SNMPTrapEvent
        from .state_engine import StateEngine

        with self._db_lock:
            with self._app.app_context():
                try:
                    dev = NetworkDevice.query.filter_by(ip_address=source_ip, is_deleted=False).first()
                    ev = SNMPTrapEvent(
                        device_id=dev.id if dev else None,
                        source_ip=source_ip,
                        snmp_version="v2c",
                        community=community[:100] if community else None,
                        trap_oid=trap_oid[:120],
                        trap_name=trap_name[:120],
                        severity=severity,
                        varbinds_json=json.dumps(varbinds)[:4000],
                        summary=summary[:500],
                        received_at=datetime.utcnow(),
                    )
                    db.session.add(ev)
                    if dev:
                        if trap_name == "linkDown":
                            StateEngine.raise_alarm(dev.id, "TRAP_LINK_DOWN", "critical", f"Trap:{source_ip}", summary)
                        elif trap_name == "linkUp":
                            StateEngine.auto_resolve_alarm(dev.id, "TRAP_LINK_DOWN", f"Trap:{source_ip}", reason="SNMP linkUp trap received")
                        elif trap_name == "mtxrTemperatureException":
                            StateEngine.raise_alarm(dev.id, "TRAP_MIKROTIK_OVERHEAT", "critical", f"Trap:{source_ip}", summary)
                    db.session.commit()
                except Exception as exc:
                    db.session.rollback()
                    logger.warning("[TrapReceiver] Failed to persist SNMP trap: %s", exc)
                finally:
                    db.session.remove()


snmp_trap_receiver = SNMPTrapReceiver()
