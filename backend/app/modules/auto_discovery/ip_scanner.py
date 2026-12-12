"""Concurrent multi-method IP scanner (Nmap fast-path + ICMP + ARP + controlled TCP)."""

import logging
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable, Dict, List, Optional

from .arp_discovery import scan_local_arp
from .icmp_scanner import probe_host_reachability

logger = logging.getLogger('orbinms.auto_discovery.ip_scanner')


def _try_nmap_discovery(ips: List[str], timeout_sec: float = 2.0) -> Dict[str, Dict[str, Any]]:
    """
    Use python-nmap (if both python-nmap package and nmap binary exist) for fast batch ping/ARP sweep.
    Returns empty dict if unavailable so caller seamlessly uses Python concurrent scanner.
    """
    if not ips or not shutil.which('nmap'):
        return {}
    try:
        import nmap  # type: ignore
    except ImportError:
        return {}

    results: Dict[str, Dict[str, Any]] = {}
    scanner = nmap.PortScanner()
    chunk_size = 128
    host_timeout_ms = max(500, int(timeout_sec * 1000))
    for i in range(0, len(ips), chunk_size):
        chunk = ' '.join(ips[i:i + chunk_size])
        try:
            scanner.scan(hosts=chunk, arguments=f"-sn -PE -PS22,80,443 --host-timeout {host_timeout_ms}ms")
            for host in scanner.all_hosts():
                state = scanner[host].state()
                if state == 'up':
                    mac = ''
                    try:
                        mac = (scanner[host].get('addresses') or {}).get('mac', '') or ''
                    except Exception:
                        pass
                    results[host] = {
                        'ip_address': host,
                        'reachable': True,
                        'availability': 'ONLINE',
                        'method': 'NMAP',
                        'mac_address': mac.upper(),
                        'latency_ms': None,
                    }
        except Exception as exc:
            logger.debug(f"Nmap sweep fallback to native prober: {exc}")
            return {}
    return results


def scan_ip_list(
    ips: List[str],
    scan_methods: Optional[List[str]] = None,
    timeout_sec: float = 1.5,
    max_concurrency: int = 32,
    progress_callback: Optional[Callable[[int, int, Dict[str, Any]], None]] = None,
    cancel_event: Optional[threading.Event] = None,
    pause_event: Optional[threading.Event] = None,
) -> Dict[str, Dict[str, Any]]:
    """
    Sweep target IPs for reachability across ARP, Nmap (optional), ICMP, and controlled TCP checks.
    Returns map {ip_address: reachability_dict}.
    """
    methods = {m.lower() for m in (scan_methods or ['icmp', 'arp', 'tcp'])}
    use_icmp = 'icmp' in methods
    use_arp = 'arp' in methods
    use_tcp = 'tcp' in methods

    arp_map: Dict[str, str] = {}
    if use_arp:
        arp_map = scan_local_arp(ips, timeout_sec=timeout_sec)

    nmap_hits: Dict[str, Dict[str, Any]] = {}
    if use_icmp or use_tcp:
        nmap_hits = _try_nmap_discovery(ips, timeout_sec=timeout_sec)

    results: Dict[str, Dict[str, Any]] = {}
    total = len(ips)
    scanned = 0
    workers = max(1, min(int(max_concurrency or 32), total or 1, 64))

    def _scan_one(ip_str: str) -> Dict[str, Any]:
        if cancel_event and cancel_event.is_set():
            return {'ip_address': ip_str, 'reachable': False, 'availability': 'CANCELLED', 'method': 'CANCELLED'}
        while pause_event and pause_event.is_set():
            if cancel_event and cancel_event.is_set():
                return {'ip_address': ip_str, 'reachable': False, 'availability': 'CANCELLED', 'method': 'CANCELLED'}
            pause_event.wait(timeout=0.25)

        if ip_str in nmap_hits:
            res = dict(nmap_hits[ip_str])
            if not res.get('mac_address') and ip_str in arp_map:
                res['mac_address'] = arp_map[ip_str]
            return res

        res = probe_host_reachability(
            ip_str,
            use_icmp=use_icmp,
            use_tcp=use_tcp,
            timeout_sec=timeout_sec,
        )
        if ip_str in arp_map:
            res['mac_address'] = arp_map[ip_str]
            if not res['reachable']:
                res['reachable'] = True
                res['availability'] = 'PING_UNAVAILABLE'
                res['method'] = 'ARP'
        return res

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {executor.submit(_scan_one, ip_str): ip_str for ip_str in ips}
        for future in as_completed(futures):
            res = future.result()
            results[res['ip_address']] = res
            scanned += 1
            if progress_callback:
                try:
                    progress_callback(scanned, total, res)
                except Exception:
                    pass

    return results
