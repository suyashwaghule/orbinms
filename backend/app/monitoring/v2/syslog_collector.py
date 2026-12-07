"""Real RFC 3164 / RFC 5424 UDP Syslog Collector."""

import logging
import os
import re
import socketserver
import threading
from datetime import datetime
from typing import Any, Dict, Optional

logger = logging.getLogger("orbinms.monitoring.syslog")

SEVERITY_LABELS = {
    0: "emerg",
    1: "alert",
    2: "crit",
    3: "err",
    4: "warning",
    5: "notice",
    6: "info",
    7: "debug",
}

_PRI_RE = re.compile(r"^<(\d{1,3})>(.*)$", re.DOTALL)
_RFC5424_RE = re.compile(r"^1\s+\S+\s+(\S+)\s+(\S+)\s+\S+\s+\S+\s+(?:\[.*?\]|-)\s*(.*)$", re.DOTALL)
_RFC3164_RE = re.compile(r"^(?:[A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2}\s+)?([^\s:]+)\s+([^\s:\[]+)(?:\[\d+\])?:\s*(.*)$", re.DOTALL)


def parse_syslog_packet(raw_text: str, source_ip: str = "0.0.0.0") -> Dict[str, Any]:
    """Parse an RFC 3164 or RFC 5424 syslog datagram into structured fields."""
    text = (raw_text or "").strip("\x00\r\n ")
    facility = 1
    severity = 6
    hostname = source_ip
    app_name = ""
    message = text

    m_pri = _PRI_RE.match(text)
    body = text
    if m_pri:
        pri = int(m_pri.group(1))
        facility = pri >> 3
        severity = pri & 0x07
        body = m_pri.group(2).strip()

    m_5424 = _RFC5424_RE.match(body)
    if m_5424:
        hostname = "" if m_5424.group(1) == "-" else m_5424.group(1)
        app_name = "" if m_5424.group(2) == "-" else m_5424.group(2)
        message = m_5424.group(3).strip() or body
    else:
        m_3164 = _RFC3164_RE.match(body)
        if m_3164:
            hostname = m_3164.group(1)
            app_name = m_3164.group(2)
            message = m_3164.group(3).strip() or body
        else:
            message = body

    return {
        "facility": facility,
        "severity": severity,
        "severity_label": SEVERITY_LABELS.get(severity, "info"),
        "hostname": hostname[:150],
        "app_name": app_name[:100],
        "message": message,
        "raw_packet": text[:4000],
    }


class SyslogCollector:
    """Threaded UDP socket collector persisting RFC 3164/5424 syslog messages."""

    def __init__(self):
        self._lock = threading.Lock()
        self._server: Optional[socketserver.ThreadingUDPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._app = None
        self._is_running = False
        self._port = int(os.environ.get("SYSLOG_PORT", 514))
        self._bind_host = os.environ.get("SYSLOG_BIND", "0.0.0.0")
        self._messages_received = 0
        self._last_message_at: Optional[datetime] = None
        self._last_error: Optional[str] = None
        self._db_lock = threading.Lock()

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "status": "OPERATIONAL" if self._is_running else ("ERROR" if self._last_error else "STOPPED"),
                "is_running": self._is_running,
                "bind_host": self._bind_host,
                "port": self._port,
                "messages_received": self._messages_received,
                "last_message_at": self._last_message_at.isoformat() if self._last_message_at else None,
                "error": self._last_error,
            }

    def start(self, app, port: Optional[int] = None, bind_host: Optional[str] = None) -> bool:
        with self._lock:
            if self._is_running:
                return True
            self._app = app
            if port is not None:
                self._port = int(port)
            if bind_host is not None:
                self._bind_host = bind_host
            self._last_error = None

        collector_ref = self

        class _UDPHandler(socketserver.BaseRequestHandler):
            def handle(self):
                raw_bytes = self.request[0]
                src_ip = str(self.client_address[0])
                raw_text = raw_bytes.decode("utf-8", errors="replace")
                collector_ref._ingest_packet(raw_text, src_ip)

        try:
            class _SyslogUDPServer(socketserver.ThreadingUDPServer):
                allow_reuse_address = True

            srv = _SyslogUDPServer((self._bind_host, self._port), _UDPHandler)
            with self._lock:
                self._server = srv
                self._port = int(srv.server_address[1])
                self._is_running = True
                self._thread = threading.Thread(target=srv.serve_forever, name="SyslogCollector", daemon=True)
                self._thread.start()
            logger.info("[SyslogCollector] Listening on UDP %s:%s", self._bind_host, self._port)
            return True
        except Exception as exc:
            with self._lock:
                self._is_running = False
                self._last_error = str(exc)
            logger.warning("[SyslogCollector] Failed to bind UDP %s:%s: %s", self._bind_host, self._port, exc)
            return False

    def stop(self):
        with self._lock:
            srv = self._server
            self._server = None
            self._is_running = False
        if srv:
            try:
                srv.shutdown()
                srv.server_close()
            except Exception:
                pass
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)

    def _ingest_packet(self, raw_text: str, source_ip: str):
        parsed = parse_syslog_packet(raw_text, source_ip=source_ip)
        with self._lock:
            self._messages_received += 1
            self._last_message_at = datetime.utcnow()

        if self._app is None:
            return

        from ... import db
        from ...models_network import NetworkDevice, OLTEvent, SyslogMessage

        with self._db_lock:
            with self._app.app_context():
                try:
                    dev = NetworkDevice.query.filter_by(ip_address=source_ip, is_deleted=False).first()
                    rec = SyslogMessage(
                        device_id=dev.id if dev else None,
                        source_ip=source_ip,
                        facility=parsed["facility"],
                        severity=parsed["severity"],
                        severity_label=parsed["severity_label"],
                        hostname=parsed["hostname"],
                        app_name=parsed["app_name"],
                        message=parsed["message"],
                        raw_packet=parsed["raw_packet"],
                        received_at=datetime.utcnow(),
                    )
                    db.session.add(rec)
                    if dev and parsed["severity"] <= 3:
                        ev = OLTEvent(
                            olt_id=dev.id,
                            event_type="syslog",
                            severity="critical" if parsed["severity"] <= 2 else "warning",
                            description=f"[Syslog:{parsed['severity_label']}] {parsed['app_name']}: {parsed['message'][:300]}",
                            created_at=datetime.utcnow(),
                        )
                        db.session.add(ev)
                    db.session.commit()
                except Exception as exc:
                    db.session.rollback()
                    logger.warning("[SyslogCollector] Failed to store syslog packet: %s", exc)
                finally:
                    db.session.remove()


syslog_collector = SyslogCollector()
