"""Multi-phase Auto Discovery Orchestrator Controller."""

import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Any, Dict, List, Optional

from app import db, socketio
from app.monitoring.v2.snmp_client import SNMPClient
from .arp_discovery import discover_snmp_arp_table, discover_snmp_routing_table
from .bridge_mib_discovery import discover_bridge_fdb
from .cdp_discovery import discover_cdp_neighbors
from .device_identifier import classify_device
from .device_synchronizer import apply_auto_import_policy
from .discovery_utils import (
    extract_candidate_subnets_from_routes,
    normalize_mac,
    parse_target_specifications,
    record_discovery_history,
    redact_secrets,
)
from .ip_scanner import scan_ip_list
from .lldp_discovery import discover_lldp_neighbors
from .models import (
    DiscoveredDevice,
    DiscoveryCredential,
    DiscoveryInterface,
    DiscoveryJob,
    DiscoveryNeighbor,
    DiscoverySubnet,
)
from .snmp_discovery import credential_to_snmp_params, probe_and_collect_snmp_device
from .topology_builder import correlate_and_build_topology
from .vendor_detector import detect_vendor

logger = logging.getLogger('orbinms.auto_discovery.controller')


class DiscoveryJobController:
    """Thread-safe lifecycle coordinator for active discovery scan jobs (pause/resume/cancel/emit)."""

    def __init__(self):
        self._lock = threading.Lock()
        self._cancel_events: Dict[int, threading.Event] = {}
        self._pause_events: Dict[int, threading.Event] = {}
        self._threads: Dict[int, threading.Thread] = {}

    def register_job(self, job_id: int) -> tuple[threading.Event, threading.Event]:
        with self._lock:
            cancel_ev = threading.Event()
            pause_ev = threading.Event()
            self._cancel_events[job_id] = cancel_ev
            self._pause_events[job_id] = pause_ev
            return cancel_ev, pause_ev

    def set_thread(self, job_id: int, thread: threading.Thread) -> None:
        with self._lock:
            self._threads[job_id] = thread

    def unregister_job(self, job_id: int) -> None:
        with self._lock:
            self._cancel_events.pop(job_id, None)
            self._pause_events.pop(job_id, None)
            self._threads.pop(job_id, None)

    def pause_job(self, job_id: int) -> bool:
        with self._lock:
            ev = self._pause_events.get(job_id)
            if ev:
                ev.set()
                return True
        return False

    def resume_job(self, job_id: int) -> bool:
        with self._lock:
            ev = self._pause_events.get(job_id)
            if ev:
                ev.clear()
                return True
        return False

    def cancel_job(self, job_id: int) -> bool:
        with self._lock:
            ev = self._cancel_events.get(job_id)
            pev = self._pause_events.get(job_id)
            if pev:
                pev.clear()
            if ev:
                ev.set()
                return True
        return False

    def is_running(self, job_id: int) -> bool:
        with self._lock:
            t = self._threads.get(job_id)
            return bool(t and t.is_alive())

    @staticmethod
    def emit_progress(job: DiscoveryJob) -> None:
        try:
            socketio.emit('discovery_progress', job.to_dict())
        except Exception:
            pass

    @staticmethod
    def emit_completed(job: DiscoveryJob, topology_summary: Optional[Dict[str, Any]] = None) -> None:
        try:
            payload = job.to_dict()
            if topology_summary:
                payload['topology_summary'] = topology_summary
            socketio.emit('discovery_completed', payload)
        except Exception:
            pass


discovery_controller = DiscoveryJobController()


def _load_credential_profiles(job: DiscoveryJob, inline_community: Optional[str] = None) -> List[Dict[str, Any]]:
    profiles: List[Dict[str, Any]] = []
    if inline_community:
        profiles.append({
            'credential_id': None,
            'snmp_version': 'v2c',
            'port': 161,
            'community': inline_community,
            'v3_config': None,
            'secrets': [inline_community],
        })
    if job.credential_id:
        c = DiscoveryCredential.query.filter_by(id=job.credential_id, is_deleted=False).first()
        if c:
            profiles.append(credential_to_snmp_params(c))
    else:
        q = DiscoveryCredential.query.filter_by(is_deleted=False)
        if job.tenant_id:
            q = q.filter(db.or_(DiscoveryCredential.tenant_id == job.tenant_id, DiscoveryCredential.tenant_id.is_(None)))
        for c in q.order_by(DiscoveryCredential.is_default.desc(), DiscoveryCredential.id.asc()).all():
            if job.snmp_version in ('auto', (c.snmp_version or 'v2c').lower()):
                profiles.append(credential_to_snmp_params(c))

    if not profiles:
        profiles.append(credential_to_snmp_params(None, fallback_community='public'))
    return profiles


def _upsert_discovered_device(
    job: DiscoveryJob,
    ip_address: str,
    reachability: Dict[str, Any],
    snmp_data: Dict[str, Any],
    vendor_info: Dict[str, Any],
    class_info: Dict[str, Any],
    neighbors: List[Dict[str, Any]],
    subnet_cidr: str,
) -> DiscoveredDevice:
    """Create or update deduplicated DiscoveredDevice, interfaces, and neighbors."""
    now = datetime.utcnow()
    scope_key = job.tenant_id or 'global'
    disc = DiscoveredDevice.query.filter_by(ip_address=ip_address, scope_key=scope_key, is_deleted=False).first()
    is_new_record = disc is None

    primary_mac = normalize_mac(reachability.get('mac_address'))
    if not primary_mac and snmp_data.get('mac_addresses'):
        primary_mac = snmp_data['mac_addresses'][0]

    sys_name = snmp_data.get('sys_name') or ''
    hostname = sys_name or ip_address
    snmp_ok = bool(snmp_data.get('snmp_ok'))

    method_parts = []
    if reachability.get('method') and reachability['method'] != 'NONE':
        method_parts.append(reachability['method'])
    if snmp_ok:
        method_parts.append(f"SNMP{snmp_data.get('snmp_version', 'v2c').upper()}")
    for p in sorted({(n.get('protocol') or '') for n in neighbors if n.get('protocol')}):
        method_parts.append(p)
    disc_method = '+'.join(method_parts) or 'ICMP'

    latency = snmp_data.get('latency_ms') if (reachability.get('latency_ms') is None) else reachability.get('latency_ms')

    if disc is None:
        disc = DiscoveredDevice(
            last_job_id=job.id,
            ip_address=ip_address,
            scope_key=scope_key,
            tenant_id=job.tenant_id,
            first_discovered_at=now,
            last_discovered_at=now,
            is_new=True,
            import_status='NEW',
        )
        db.session.add(disc)
    else:
        disc.last_job_id = job.id
        disc.last_discovered_at = now
        disc.last_rescan_at = now
        if disc.ignored and (job.auto_import_policy or {}).get('reinclude_ignored'):
            disc.ignored = False
            disc.import_status = 'IMPORTED' if disc.monitoring_device_id else 'NEW'

    if primary_mac:
        disc.mac_address = primary_mac
    disc.hostname = hostname[:150]
    disc.sys_name = sys_name[:150]
    disc.sys_descr = snmp_data.get('sys_descr') or disc.sys_descr or ''
    disc.sys_object_id = snmp_data.get('sys_object_id') or disc.sys_object_id or ''
    disc.sys_location = snmp_data.get('sys_location') or disc.sys_location or ''
    disc.sys_contact = snmp_data.get('sys_contact') or disc.sys_contact or ''
    if snmp_data.get('uptime_seconds') is not None:
        disc.uptime_seconds = snmp_data['uptime_seconds']

    if vendor_info.get('vendor') and vendor_info['vendor'] != 'Unknown':
        disc.vendor = vendor_info['vendor'][:80]
    elif not disc.vendor:
        disc.vendor = 'Unknown'

    if vendor_info.get('model') and vendor_info['model'] != 'Unknown':
        disc.model = vendor_info['model'][:120]
    elif not disc.model:
        disc.model = 'Unknown'

    disc.device_type = class_info.get('device_type') or disc.device_type or 'Unknown Device'
    disc.classification_confidence = float(class_info.get('confidence') or 0.0)
    disc.evidence = class_info.get('evidence') or []

    disc.snmp_status = snmp_data.get('snmp_status') or 'UNREACHABLE'
    disc.snmp_version_used = snmp_data.get('snmp_version') or disc.snmp_version_used
    disc.credential_id = snmp_data.get('credential_id') or disc.credential_id
    disc.availability = reachability.get('availability') or ('ONLINE' if snmp_ok else 'OFFLINE')
    disc.latency_ms = latency
    disc.discovery_method = disc_method[:64]
    if subnet_cidr:
        disc.subnet_cidr = subnet_cidr[:64]
    if job.site and not disc.site:
        disc.site = job.site[:120]

    db.session.flush()

    # Sync interfaces
    if snmp_data.get('interfaces'):
        existing_if = {
            i.if_index: i
            for i in DiscoveryInterface.query.filter_by(discovered_device_id=disc.id).all()
        }
        for iface in snmp_data['interfaces']:
            idx = iface['if_index']
            row = existing_if.get(idx)
            if row is None:
                row = DiscoveryInterface(discovered_device_id=disc.id, if_index=idx)
                db.session.add(row)
            row.is_deleted = False
            row.if_name = iface.get('if_name')
            row.if_descr = iface.get('if_descr')
            row.if_alias = iface.get('if_alias')
            row.mac_address = iface.get('mac_address')
            row.ip_address = iface.get('ip_address')
            row.subnet_mask = iface.get('subnet_mask')
            row.oper_status = iface.get('oper_status')
            row.admin_status = iface.get('admin_status')
            row.speed_bps = iface.get('speed_bps') or 0
            row.if_type = iface.get('if_type')
            row.updated_at = now

    # Replace stale neighbor rows from previous scans on this device cleanly
    if neighbors:
        DiscoveryNeighbor.query.filter_by(discovered_device_id=disc.id).delete(synchronize_session=False)
        for n in neighbors:
            db.session.add(DiscoveryNeighbor(
                discovered_device_id=disc.id,
                job_id=job.id,
                protocol=n['protocol'],
                local_interface=n.get('local_interface'),
                local_port_num=n.get('local_port_num'),
                remote_device_id_str=n.get('remote_device_id_str'),
                remote_sys_name=n.get('remote_sys_name'),
                remote_port_id=n.get('remote_port_id'),
                remote_port_desc=n.get('remote_port_desc'),
                remote_mgmt_ip=n.get('remote_mgmt_ip'),
                remote_mac=n.get('remote_mac'),
                remote_platform=n.get('remote_platform'),
                remote_capabilities=n.get('remote_capabilities'),
                vlan_id=n.get('vlan_id'),
                confidence=float(n.get('confidence') or 0.9),
                is_confirmed=bool(n.get('is_confirmed', True)),
                discovered_at=now,
            ))

    record_discovery_history(
        event_type='DEVICE_DISCOVERED' if is_new_record else 'DEVICE_UPDATED',
        summary=f"{'Discovered' if is_new_record else 'Updated'} {disc.vendor} {disc.device_type} at {disc.ip_address}",
        job_id=job.id,
        discovered_device_id=disc.id,
        details={'device_type': disc.device_type, 'vendor': disc.vendor, 'snmp_status': disc.snmp_status},
        tenant_id=job.tenant_id,
        commit=False,
    )
    return disc


def _load_monitored_fallback_profiles(ip_list: List[str]) -> Dict[str, List[Dict[str, Any]]]:
    """Pre-load configured NetworkDevice / OLTCredential SNMP settings for known monitored IPs inside app context."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    if not ip_list:
        return out
    try:
        from app.models_network import NetworkDevice
        devs = NetworkDevice.query.filter(
            NetworkDevice.ip_address.in_(list(set(ip_list))),
            NetworkDevice.is_deleted == False,
        ).all()
        for dev in devs:
            comm = None
            if getattr(dev, 'credentials', None) and getattr(dev.credentials, 'community', None):
                comm = dev.credentials.community
            elif getattr(dev, 'snmp_community', None):
                comm = dev.snmp_community
            if not comm:
                continue
            port = int(getattr(dev, 'snmp_port', 161) or 161)
            out.setdefault(dev.ip_address, []).append({
                'credential_id': None,
                'snmp_version': 'v2c',
                'port': port,
                'community': comm,
                'v3_config': None,
                'secrets': [comm],
            })
    except Exception:
        pass
    return out


def _probe_single_host_full(
    snmp_client: SNMPClient,
    ip_address: str,
    reachability: Dict[str, Any],
    credential_profiles: List[Dict[str, Any]],
    methods: set,
    timeout_sec: float,
    retries: int,
    extra_profiles: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Run SNMP identification, IF-MIB walk, and L2/L3 neighbor walks for one host."""
    all_secrets = [s for p in credential_profiles for s in (p.get('secrets') or [])]
    effective_profiles = list(credential_profiles)
    for ep in (extra_profiles or []):
        if not any(
            (p.get('community') == ep.get('community') and int(p.get('port') or 161) == int(ep.get('port') or 161))
            for p in effective_profiles
        ):
            effective_profiles.append(ep)
            all_secrets.extend(ep.get('secrets') or [])

    snmp_data: Dict[str, Any] = {'snmp_ok': False, 'snmp_status': 'UNREACHABLE', 'interfaces': [], 'mac_addresses': []}
    neighbors: List[Dict[str, Any]] = []
    routes: List[Dict[str, Any]] = []
    has_bridge_mib = False

    if 'snmp' in methods:
        try:
            snmp_data = probe_and_collect_snmp_device(
                snmp_client,
                ip_address,
                credential_profiles=effective_profiles,
                timeout=timeout_sec,
                retries=retries,
                collect_interfaces=True,
            )
        except Exception as exc:
            err_msg = redact_secrets(str(exc), all_secrets)
            snmp_data['snmp_error'] = err_msg
            logger.debug(f"SNMP collect error on {ip_address}: {err_msg}")

    if snmp_data.get('snmp_ok'):
        prof = snmp_data.get('matched_profile') or {}
        comm = prof.get('community')
        port = int(prof.get('port') or 161)
        v3_cfg = prof.get('v3_config')
        if_map = {i['if_index']: i for i in (snmp_data.get('interfaces') or [])}

        if 'lldp' in methods:
            try:
                lldp_res = discover_lldp_neighbors(
                    snmp_client, ip_address, community=comm, port=port,
                    timeout=timeout_sec, retries=retries, v3_config=v3_cfg, interfaces_by_index=if_map
                )
                neighbors.extend(lldp_res.get('neighbors') or [])
                if not snmp_data.get('sys_name') and lldp_res.get('local_sys_name'):
                    snmp_data['sys_name'] = lldp_res['local_sys_name']
            except Exception as exc:
                logger.debug(f"LLDP error on {ip_address}: {redact_secrets(str(exc), all_secrets)}")

        if 'cdp' in methods:
            try:
                neighbors.extend(discover_cdp_neighbors(
                    snmp_client, ip_address, community=comm, port=port,
                    timeout=timeout_sec, retries=retries, v3_config=v3_cfg, interfaces_by_index=if_map
                ))
            except Exception as exc:
                logger.debug(f"CDP error on {ip_address}: {redact_secrets(str(exc), all_secrets)}")

        if 'bridge' in methods:
            try:
                br_res = discover_bridge_fdb(
                    snmp_client, ip_address, community=comm, port=port,
                    timeout=timeout_sec, retries=retries, v3_config=v3_cfg, interfaces_by_index=if_map
                )
                has_bridge_mib = bool(br_res.get('has_bridge_mib'))
                if br_res.get('bridge_mac') and br_res['bridge_mac'] not in snmp_data['mac_addresses']:
                    snmp_data['mac_addresses'].insert(0, br_res['bridge_mac'])
                neighbors.extend((br_res.get('neighbors') or [])[:300])
            except Exception as exc:
                logger.debug(f"Bridge MIB error on {ip_address}: {redact_secrets(str(exc), all_secrets)}")

        if 'arp' in methods:
            try:
                neighbors.extend(discover_snmp_arp_table(
                    snmp_client, ip_address, community=comm, port=port,
                    timeout=timeout_sec, retries=retries, v3_config=v3_cfg
                )[:300])
            except Exception as exc:
                logger.debug(f"SNMP ARP error on {ip_address}: {redact_secrets(str(exc), all_secrets)}")

        if 'routing' in methods:
            try:
                routes = discover_snmp_routing_table(
                    snmp_client, ip_address, community=comm, port=port,
                    timeout=timeout_sec, retries=retries, v3_config=v3_cfg
                )
            except Exception as exc:
                logger.debug(f"SNMP routing error on {ip_address}: {redact_secrets(str(exc), all_secrets)}")

    primary_mac = normalize_mac(reachability.get('mac_address')) or (snmp_data.get('mac_addresses') or [''])[0]
    vendor_info = detect_vendor(
        sys_object_id=snmp_data.get('sys_object_id', ''),
        sys_descr=snmp_data.get('sys_descr', ''),
        mac_address=primary_mac,
    )
    class_info = classify_device(
        vendor_result=vendor_info,
        sys_descr=snmp_data.get('sys_descr', ''),
        sys_object_id=snmp_data.get('sys_object_id', ''),
        sys_services=snmp_data.get('sys_services'),
        interfaces=snmp_data.get('interfaces'),
        neighbors=neighbors,
        open_ports=reachability.get('open_ports'),
        has_bridge_mib=has_bridge_mib,
        has_ip_forwarding=bool(snmp_data.get('has_ip_forwarding')),
        route_count=len(routes),
    )
    if (not snmp_data.get('snmp_ok')) and snmp_data.get('snmp_error'):
        ev_list = list(class_info.get('evidence') or [])
        ev_list.append({'signal': 'snmp_error', 'value': str(snmp_data['snmp_error'])[:180], 'weight': 0.0})
        class_info['evidence'] = ev_list

    return {
        'ip_address': ip_address,
        'reachability': reachability,
        'snmp_data': snmp_data,
        'vendor_info': vendor_info,
        'class_info': class_info,
        'neighbors': neighbors,
        'routes': routes,
    }


def execute_discovery_job(
    app,
    job_id: int,
    inline_community: Optional[str] = None,
    snmp_client: Optional[SNMPClient] = None,
) -> Dict[str, Any]:
    """Execute a persistent Auto Discovery job end-to-end inside an app context."""
    cancel_ev, pause_ev = discovery_controller.register_job(job_id)
    client = snmp_client or SNMPClient()

    try:
        with app.app_context():
            job = db.session.get(DiscoveryJob, job_id)
            if not job:
                return {'error': f'Job {job_id} not found'}

            targets = job.targets
            expanded_ips, norm_targets = parse_target_specifications(targets, max_total_hosts=2048)
            methods = {m.lower() for m in job.scan_methods}
            cred_profiles = _load_credential_profiles(job, inline_community=inline_community)

            job.status = 'RUNNING'
            job.current_phase = 'HOST_DISCOVERY'
            job.current_subnet = norm_targets[0] if norm_targets else ''
            job.total_ips = len(expanded_ips)
            job.scanned_ips = 0
            job.active_hosts = 0
            job.snmp_responsive = 0
            job.identified_devices = 0
            job.failed_queries = 0
            job.progress_pct = 1.0
            job.started_at = datetime.utcnow()
            job.completed_at = None
            job.error_message = None

            record_discovery_history(
                event_type='JOB_STARTED',
                summary=f"Started discovery job '{job.name}' across {len(expanded_ips)} target IPs",
                job_id=job.id,
                details={'targets': norm_targets, 'methods': sorted(methods)},
                tenant_id=job.tenant_id,
                commit=False,
            )
            db.session.commit()
            discovery_controller.emit_progress(job)

            # Ensure registered authorized subnet timestamps update
            scope_key = job.tenant_id or 'global'
            for t_tok in norm_targets:
                if '/' in t_tok:
                    sub = DiscoverySubnet.query.filter_by(cidr=t_tok, scope_key=scope_key, is_deleted=False).first()
                    if sub:
                        sub.last_scanned_at = datetime.utcnow()
                        sub.scan_count = (sub.scan_count or 0) + 1
            db.session.commit()

            # Stage 1: Liveness & ARP sweep
            last_emit_scanned = 0

            def _on_ip_progress(scanned_cnt: int, total_cnt: int, host_res: Dict[str, Any]):
                nonlocal last_emit_scanned
                job.scanned_ips = scanned_cnt
                if host_res.get('reachable'):
                    job.active_hosts = (job.active_hosts or 0) + 1
                job.progress_pct = round(min(45.0, (scanned_cnt / max(total_cnt, 1)) * 45.0), 1)
                if (scanned_cnt - last_emit_scanned) >= max(5, total_cnt // 10) or scanned_cnt == total_cnt:
                    last_emit_scanned = scanned_cnt
                    db.session.commit()
                    discovery_controller.emit_progress(job)

            reach_map = scan_ip_list(
                expanded_ips,
                scan_methods=list(methods),
                timeout_sec=job.timeout_sec,
                max_concurrency=job.max_concurrency,
                progress_callback=_on_ip_progress,
                cancel_event=cancel_ev,
                pause_event=pause_ev,
            )

            if cancel_ev.is_set():
                job.status = 'CANCELLED'
                job.current_phase = 'CANCELLED'
                job.completed_at = datetime.utcnow()
                record_discovery_history('JOB_CANCELLED', f"Job '{job.name}' cancelled during host sweep", job_id=job.id, tenant_id=job.tenant_id)
                db.session.commit()
                discovery_controller.emit_completed(job)
                return job.to_dict()

            # Stage 2: Candidate hosts to probe via SNMP (all reachable hosts, or all targets if <= 32 IPs and ICMP blocked)
            candidates = [ip for ip, r in reach_map.items() if r.get('reachable')]
            if not candidates and len(expanded_ips) <= 32 and 'snmp' in methods:
                candidates = list(expanded_ips)

            job.current_phase = 'SNMP_AND_TOPOLOGY_WALK'
            job.progress_pct = 50.0
            db.session.commit()
            discovery_controller.emit_progress(job)

            monitored_map = _load_monitored_fallback_profiles(candidates)
            probed_results: List[Dict[str, Any]] = []
            max_workers = max(1, min(job.max_concurrency, len(candidates) or 1, 24))
            with ThreadPoolExecutor(max_workers=max_workers) as executor:
                fut_map = {
                    executor.submit(
                        _probe_single_host_full,
                        client, ip_s, reach_map.get(ip_s, {'ip_address': ip_s, 'reachable': False}),
                        cred_profiles, methods, job.timeout_sec, job.retries, monitored_map.get(ip_s)
                    ): ip_s
                    for ip_s in candidates
                }
                done_cnt = 0
                for fut in as_completed(fut_map):
                    if cancel_ev.is_set():
                        break
                    done_cnt += 1
                    try:
                        res = fut.result()
                        if res['reachability'].get('reachable') or res['snmp_data'].get('snmp_ok'):
                            probed_results.append(res)
                    except Exception as exc:
                        logger.debug(f"Host probe task error: {exc}")
                        job.failed_queries = (job.failed_queries or 0) + 1
                    job.progress_pct = round(50.0 + (done_cnt / max(len(candidates), 1)) * 35.0, 1)
                    if done_cnt % 5 == 0 or done_cnt == len(candidates):
                        db.session.commit()
                        discovery_controller.emit_progress(job)

            if cancel_ev.is_set():
                job.status = 'CANCELLED'
                job.current_phase = 'CANCELLED'
                job.completed_at = datetime.utcnow()
                db.session.commit()
                discovery_controller.emit_completed(job)
                return job.to_dict()

            # Stage 3: Persist Discovered Devices, Interfaces, Neighbors, & Routing expansion
            job.current_phase = 'PERSISTING_AND_SUBNET_CHECK'
            auth_cidrs = [
                s.cidr for s in DiscoverySubnet.query.filter_by(is_authorized=True, is_deleted=False).all()
            ] + [t for t in norm_targets if '/' in t]
            known_cidrs = {s.cidr for s in DiscoverySubnet.query.filter_by(is_deleted=False).all()} | set(norm_targets)

            snmp_ok_count = 0
            identified_count = 0
            subnet_label = next((t for t in norm_targets if '/' in t), norm_targets[0] if norm_targets else '')

            for item in probed_results:
                if item['snmp_data'].get('snmp_ok'):
                    snmp_ok_count += 1
                else:
                    job.failed_queries = (job.failed_queries or 0) + 1
                if item['class_info'].get('device_type') != 'Unknown Device':
                    identified_count += 1

                disc = _upsert_discovered_device(
                    job=job,
                    ip_address=item['ip_address'],
                    reachability=item['reachability'],
                    snmp_data=item['snmp_data'],
                    vendor_info=item['vendor_info'],
                    class_info=item['class_info'],
                    neighbors=item['neighbors'],
                    subnet_cidr=subnet_label,
                )

                # Controlled Automatic Subnet Discovery from routers/L3 switches
                if item['routes']:
                    new_subs = extract_candidate_subnets_from_routes(
                        item['routes'], authorized_cidrs=auth_cidrs, already_known_cidrs=known_cidrs
                    )
                    for cand in new_subs:
                        known_cidrs.add(cand['cidr'])
                        db.session.add(DiscoverySubnet(
                            cidr=cand['cidr'],
                            name=f"Discovered via {disc.hostname or disc.ip_address}",
                            site=job.site,
                            tenant_id=job.tenant_id,
                            scope_key=scope_key,
                            source='routing_discovered',
                            discovered_via_device_id=disc.id,
                            is_authorized=bool(cand['authorized'] or job.auto_expand_subnets),
                            auto_expand=bool(job.auto_expand_subnets),
                        ))
                        record_discovery_history(
                            'SUBNET_EXPANSION_DETECTED',
                            f"Detected connected subnet {cand['cidr']} from {disc.ip_address} routing table",
                            job_id=job.id,
                            discovered_device_id=disc.id,
                            details=cand,
                            tenant_id=job.tenant_id,
                        )

            job.snmp_responsive = snmp_ok_count
            job.identified_devices = identified_count
            job.active_hosts = len(probed_results)
            db.session.commit()

            # Stage 4: Build Topology & optional Auto-Import
            job.current_phase = 'TOPOLOGY_CORRELATION'
            job.progress_pct = 92.0
            db.session.commit()
            discovery_controller.emit_progress(job)

            topo_summary = correlate_and_build_topology(job_id=job.id, tenant_id=job.tenant_id, commit=True)
            apply_auto_import_policy(job.id, job.auto_import_policy)

            job.status = 'COMPLETED'
            job.current_phase = 'COMPLETED'
            job.progress_pct = 100.0
            job.completed_at = datetime.utcnow()
            record_discovery_history(
                'JOB_COMPLETED',
                f"Discovery '{job.name}' completed: {len(probed_results)} active, {snmp_ok_count} SNMP, {topo_summary['links_created_or_updated']} links",
                job_id=job.id,
                details={'topology': topo_summary},
                tenant_id=job.tenant_id,
            )
            db.session.commit()
            discovery_controller.emit_completed(job, topology_summary=topo_summary)
            return {**job.to_dict(), 'topology_summary': topo_summary}

    except Exception as exc:
        logger.error(f"Discovery job #{job_id} failed: {exc}", exc_info=True)
        try:
            with app.app_context():
                job = db.session.get(DiscoveryJob, job_id)
                if job:
                    job.status = 'FAILED'
                    job.current_phase = 'FAILED'
                    job.error_message = str(exc)[:500]
                    job.completed_at = datetime.utcnow()
                    db.session.commit()
                    discovery_controller.emit_completed(job)
        except Exception:
            pass
        return {'error': str(exc)}
    finally:
        discovery_controller.unregister_job(job_id)


def rescan_discovered_device(
    app,
    disc_id: int,
    snmp_client: Optional[SNMPClient] = None,
) -> Dict[str, Any]:
    """Re-probe a single DiscoveredDevice immediately and refresh interfaces/neighbors/topology."""
    client = snmp_client or SNMPClient()
    with app.app_context():
        disc = DiscoveredDevice.query.filter_by(id=disc_id, is_deleted=False).first()
        if not disc:
            raise ValueError(f"DiscoveredDevice #{disc_id} not found")

        pseudo_job = DiscoveryJob(
            id=disc.last_job_id,
            name=f"Rescan {disc.ip_address}",
            targets_json=json.dumps([disc.ip_address]),
            snmp_version=disc.snmp_version_used or 'auto',
            credential_id=disc.credential_id,
            tenant_id=disc.tenant_id,
            site=disc.site,
            timeout_sec=2.0,
            retries=1,
            max_concurrency=1,
        )
        cred_profiles = _load_credential_profiles(pseudo_job)
        monitored_map = _load_monitored_fallback_profiles([disc.ip_address])
        reach_map = scan_ip_list([disc.ip_address], scan_methods=['icmp', 'arp', 'tcp'], timeout_sec=1.5, max_concurrency=1)
        reach = reach_map.get(disc.ip_address, {'ip_address': disc.ip_address, 'reachable': False})

        res = _probe_single_host_full(
            client, disc.ip_address, reach, cred_profiles,
            {'icmp', 'arp', 'tcp', 'snmp', 'lldp', 'cdp', 'bridge', 'routing'},
            timeout_sec=2.0, retries=1, extra_profiles=monitored_map.get(disc.ip_address),
        )
        updated = _upsert_discovered_device(
            job=pseudo_job,
            ip_address=disc.ip_address,
            reachability=res['reachability'],
            snmp_data=res['snmp_data'],
            vendor_info=res['vendor_info'],
            class_info=res['class_info'],
            neighbors=res['neighbors'],
            subnet_cidr=disc.subnet_cidr or '',
        )
        db.session.commit()
        correlate_and_build_topology(tenant_id=disc.tenant_id, commit=True)
        return updated.to_dict(include_details=True)
