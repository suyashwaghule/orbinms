"""ICMP & controlled TCP reachability prober with optional Scapy fast-path."""

import logging
import time
from typing import Any, Dict, List, Optional, Tuple

from app.monitoring.v2.snmp_client import SNMPClient

logger = logging.getLogger('orbinms.auto_discovery.icmp')

DEFAULT_TCP_PROBE_PORTS = (22, 80, 443, 8291, 8728, 23, 8080)


def probe_host_reachability(
    ip_address: str,
    use_icmp: bool = True,
    use_tcp: bool = True,
    timeout_sec: float = 1.5,
    tcp_ports: Optional[Tuple[int, ...]] = None,
) -> Dict[str, Any]:
    """
    Probe a single IP for liveness using ICMP first (Scapy or OS ping via SNMPClient),
    then controlled TCP handshake checks for devices that block ICMP echo.
    Never blocks or raises on socket/permission errors.
    """
    icmp_ok = False
    icmp_lat = 0.0
    method = ''

    if use_icmp:
        timeout_ms = max(400, int(timeout_sec * 1000))
        icmp_ok, icmp_lat, _ = SNMPClient.ping_icmp(ip_address, timeout_ms=timeout_ms)
        if icmp_ok:
            method = 'ICMP'
        else:
            # Optional Scapy L3 ICMP echo if installed & running with CAP_NET_RAW/root
            scapy_ok, scapy_lat = _try_scapy_icmp(ip_address, timeout=min(1.5, timeout_sec))
            if scapy_ok:
                icmp_ok = True
                icmp_lat = scapy_lat
                method = 'ICMP_SCAPY'

    tcp_ok = False
    tcp_lat = 0.0
    open_ports: List[int] = []
    if use_tcp and (not icmp_ok):
        ports = tcp_ports or DEFAULT_TCP_PROBE_PORTS
        per_port_timeout = max(0.35, min(1.0, timeout_sec / 2.0))
        for p in ports:
            ok, lat, _ = SNMPClient.check_tcp_port(ip_address, port=p, timeout=per_port_timeout)
            if ok:
                tcp_ok = True
                open_ports.append(p)
                if tcp_lat == 0.0:
                    tcp_lat = lat
                if not method:
                    method = f'TCP:{p}'
                break

    reachable = icmp_ok or tcp_ok
    return {
        'ip_address': ip_address,
        'reachable': reachable,
        'availability': 'ONLINE' if icmp_ok else ('PING_UNAVAILABLE' if tcp_ok else 'OFFLINE'),
        'icmp_online': icmp_ok,
        'tcp_online': tcp_ok,
        'open_ports': open_ports,
        'latency_ms': icmp_lat if icmp_ok else (tcp_lat if tcp_ok else None),
        'method': method or 'NONE',
    }


def _try_scapy_icmp(ip_address: str, timeout: float = 1.0) -> Tuple[bool, float]:
    """Optional Scapy L3 ICMP probe; fails cleanly when unprivileged or unavailable."""
    try:
        from scapy.all import IP, ICMP, sr1  # type: ignore
        t0 = time.monotonic()
        pkt = IP(dst=ip_address) / ICMP()
        reply = sr1(pkt, timeout=timeout, verbose=0)
        if reply is not None:
            return True, round((time.monotonic() - t0) * 1000.0, 2)
    except Exception:
        pass
    return False, 0.0
