"""
Joitex IVM Monitoring Engine V2 - Storage & Persistence
========================================================
High-reliability atomic persistence layer.
Strict rule: Zero database transactions open during network requests.
All functions receive plain Python data structures and execute fast, scoped commits.
"""

import json
import re
import time
from collections import defaultdict
from datetime import datetime, timedelta
import logging
from typing import Dict, Any, List, Optional, Tuple
from sqlalchemy.orm.exc import StaleDataError

from ... import db
from ...models_network import (
    NetworkDevice, OLTPonPort, OLTOnu, OLTHealthMetric,
    ONUOpticalMetric, ONUEvent, ONUDowntimeLog, OLTInterface, OLTPonMacEntry, OLTMacOfflineLog,
    DeviceInterfaceState, DeviceMetricHistory, ONUTrafficMetric, OLTPonPerfMetric
)
from .state_engine import StateEngine
from .vendors.base import BaseAdapter
from .vendors.syrotech import clean_epon_mac
from .snmp_client import (
    decode_telecom_string,
    is_generic_slot_identifier,
    resolve_onu_vendor_and_model,
    KNOWN_GPON_VENDORS,
    KNOWN_EPON_OUIS
)

logger = logging.getLogger('joitex.monitoring.storage')

class Storage:
    """Atomic database persistence manager for network monitoring telemetry."""

    _onu_traffic_cache: Dict[Tuple[int, str], Dict[str, Any]] = {}
    _pon_perf_cache: Dict[Tuple[int, int], Dict[str, Any]] = {}

    @classmethod
    def _apply_onu_traffic(cls, device_id: int, onu: OLTOnu, o_data: Dict[str, Any], raw_status: str, now_mono: float) -> Optional[Dict[str, Any]]:
        """Persist per-ONU byte/packet counters, live/peak Mbps, PPS rates, and return snapshot payload."""
        def _opt_int(v: Any) -> Optional[int]:
            if v is None:
                return None
            try:
                return max(0, int(v))
            except (TypeError, ValueError):
                return None

        def _opt_float(v: Any) -> Optional[float]:
            if v is None:
                return None
            try:
                return max(0.0, float(v))
            except (TypeError, ValueError):
                return None

        curr_rx = _opt_int(o_data.get('rx_bytes'))
        curr_tx = _opt_int(o_data.get('tx_bytes'))
        curr_rx_pkts = _opt_int(o_data.get('rx_packets'))
        curr_tx_pkts = _opt_int(o_data.get('tx_packets'))

        if curr_rx is not None:
            onu.rx_bytes = curr_rx
        if curr_tx is not None:
            onu.tx_bytes = curr_tx
        if curr_rx_pkts is not None:
            onu.rx_packets = curr_rx_pkts
        if curr_tx_pkts is not None:
            onu.tx_packets = curr_tx_pkts

        sn_key = (onu.serial_number or '').upper() or f"{o_data.get('pon_port_num')}:{o_data.get('onu_index')}"
        cache_key = (device_id, sn_key)
        prev = cls._onu_traffic_cache.get(cache_key)

        rx_delta_bytes = 0
        tx_delta_bytes = 0
        if prev is not None:
            if curr_rx is not None and prev.get('rx_bytes') is not None and curr_rx >= prev['rx_bytes']:
                rx_delta_bytes = curr_rx - prev['rx_bytes']
            if curr_tx is not None and prev.get('tx_bytes') is not None and curr_tx >= prev['tx_bytes']:
                tx_delta_bytes = curr_tx - prev['tx_bytes']

        if (raw_status or '').upper() != 'ONLINE':
            onu.rx_rate_mbps = 0.0
            onu.tx_rate_mbps = 0.0
            onu.rx_peak_mbps = 0.0
            onu.tx_peak_mbps = 0.0
            onu.rx_pps = 0
            onu.tx_pps = 0
            onu.rx_peak_pps = 0
            onu.tx_peak_pps = 0
            if any(x is not None for x in (curr_rx, curr_tx, curr_rx_pkts, curr_tx_pkts)):
                cls._onu_traffic_cache[cache_key] = {
                    'ts': now_mono,
                    'rx_bytes': curr_rx,
                    'tx_bytes': curr_tx,
                    'rx_packets': curr_rx_pkts,
                    'tx_packets': curr_tx_pkts,
                }
            return None

        rx_rate = _opt_float(o_data.get('rx_rate_mbps'))
        tx_rate = _opt_float(o_data.get('tx_rate_mbps'))
        rx_peak = _opt_float(o_data.get('rx_peak_mbps'))
        tx_peak = _opt_float(o_data.get('tx_peak_mbps'))
        rx_pps = _opt_int(o_data.get('rx_pps'))
        tx_pps = _opt_int(o_data.get('tx_pps'))
        rx_peak_pps = _opt_int(o_data.get('rx_peak_pps'))
        tx_peak_pps = _opt_int(o_data.get('tx_peak_pps'))

        if prev is not None:
            dt = now_mono - prev['ts']
            if 1.0 <= dt <= 3600.0:
                if (rx_rate is None or rx_rate <= 0.0) and rx_delta_bytes > 0:
                    rx_rate = round((rx_delta_bytes * 8.0) / (dt * 1_000_000.0), 3)
                if (tx_rate is None or tx_rate <= 0.0) and tx_delta_bytes > 0:
                    tx_rate = round((tx_delta_bytes * 8.0) / (dt * 1_000_000.0), 3)
                if (rx_pps is None or rx_pps <= 0) and curr_rx_pkts is not None and prev.get('rx_packets') is not None and curr_rx_pkts >= prev['rx_packets']:
                    rx_pps = int(round((curr_rx_pkts - prev['rx_packets']) / dt))
                if (tx_pps is None or tx_pps <= 0) and curr_tx_pkts is not None and prev.get('tx_packets') is not None and curr_tx_pkts >= prev['tx_packets']:
                    tx_pps = int(round((curr_tx_pkts - prev['tx_packets']) / dt))

        eff_rx_rate = max(0.0, round(rx_rate, 3)) if rx_rate is not None else float(onu.rx_rate_mbps or 0.0)
        eff_tx_rate = max(0.0, round(tx_rate, 3)) if tx_rate is not None else float(onu.tx_rate_mbps or 0.0)
        eff_rx_pps = int(rx_pps) if rx_pps is not None else int(getattr(onu, 'rx_pps', 0) or 0)
        eff_tx_pps = int(tx_pps) if tx_pps is not None else int(getattr(onu, 'tx_pps', 0) or 0)

        prev_peak_rx = float(prev.get('rx_peak_mbps', 0.0)) if prev else 0.0
        prev_peak_tx = float(prev.get('tx_peak_mbps', 0.0)) if prev else 0.0
        eff_rx_peak = round(rx_peak, 3) if rx_peak is not None else round(max(eff_rx_rate, prev_peak_rx), 3)
        eff_tx_peak = round(tx_peak, 3) if tx_peak is not None else round(max(eff_tx_rate, prev_peak_tx), 3)

        prev_peak_rx_pps = int(prev.get('rx_peak_pps', 0)) if prev else 0
        prev_peak_tx_pps = int(prev.get('tx_peak_pps', 0)) if prev else 0
        eff_rx_peak_pps = int(rx_peak_pps) if rx_peak_pps is not None else max(eff_rx_pps, prev_peak_rx_pps)
        eff_tx_peak_pps = int(tx_peak_pps) if tx_peak_pps is not None else max(eff_tx_pps, prev_peak_tx_pps)

        if rx_rate is not None:
            onu.rx_rate_mbps = eff_rx_rate
        if tx_rate is not None:
            onu.tx_rate_mbps = eff_tx_rate
        onu.rx_peak_mbps = eff_rx_peak
        onu.tx_peak_mbps = eff_tx_peak
        onu.rx_pps = eff_rx_pps
        onu.tx_pps = eff_tx_pps
        onu.rx_peak_pps = eff_rx_peak_pps
        onu.tx_peak_pps = eff_tx_peak_pps

        if any(x is not None for x in (curr_rx, curr_tx, curr_rx_pkts, curr_tx_pkts, rx_rate, tx_rate, rx_pps, tx_pps)):
            cls._onu_traffic_cache[cache_key] = {
                'ts': now_mono,
                'rx_bytes': curr_rx,
                'tx_bytes': curr_tx,
                'rx_packets': curr_rx_pkts,
                'tx_packets': curr_tx_pkts,
                'rx_peak_mbps': eff_rx_peak,
                'tx_peak_mbps': eff_tx_peak,
                'rx_peak_pps': eff_rx_peak_pps,
                'tx_peak_pps': eff_tx_peak_pps,
            }
            return {
                'rx_rate_mbps': eff_rx_rate,
                'tx_rate_mbps': eff_tx_rate,
                'rx_peak_mbps': eff_rx_peak,
                'tx_peak_mbps': eff_tx_peak,
                'rx_pps': eff_rx_pps,
                'tx_pps': eff_tx_pps,
                'rx_peak_pps': eff_rx_peak_pps,
                'tx_peak_pps': eff_tx_peak_pps,
                'rx_bytes': int(curr_rx if curr_rx is not None else (onu.rx_bytes or 0)),
                'tx_bytes': int(curr_tx if curr_tx is not None else (onu.tx_bytes or 0)),
                'rx_delta_bytes': int(rx_delta_bytes),
                'tx_delta_bytes': int(tx_delta_bytes),
            }
        return None

    @classmethod
    def save_availability(cls, app, device_id: int, reachability: Dict[str, Any]) -> Tuple[str, bool]:
        """Persist ICMP/SNMP reachability and evaluate device state transition."""
        with app.app_context():
            try:
                device = db.session.get(NetworkDevice, device_id)
                if not device:
                    return 'UNKNOWN', False

                dev_type = (getattr(device, 'device_type', '') or '').lower()
                is_non_olt = dev_type in ('switch', 'mikrotik_ccr', 'server', 'router')

                now = datetime.utcnow()
                device.last_ping_poll = now
                device.last_polled_at = now
                ping_sec = getattr(device, 'ping_interval', 15) or 15
                telem_sec = getattr(device, 'telemetry_interval', 30) or 30
                device.next_ping_poll = now + timedelta(seconds=ping_sec)

                if is_non_olt:
                    # For non-OLTs (switches, routers, servers), ICMP reachability is authoritative for online/offline
                    host_alive = bool(reachability.get('icmp_online') or reachability.get('is_online'))
                    latency = float(reachability.get('latency_ms') or reachability.get('icmp_latency_ms') or 0.0)
                    device.last_response_time_ms = latency
                    old_status = device.status or 'UNKNOWN'

                    if host_alive:
                        device.consecutive_failures = 0
                        device.consecutive_successes = (device.consecutive_successes or 0) + 1

                        if old_status in ('OFFLINE', 'DOWN', 'DEGRADED'):
                            if device.consecutive_successes >= 2:
                                device.status = 'ONLINE'
                                device.last_online_at = now
                                if dev_type == 'switch':
                                    try:
                                        from ...services_notification import dispatch_event_notification
                                        site_val = getattr(device, 'location', None) or (device.capabilities or {}).get('location') or 'POP Hub'
                                        dispatch_event_notification(
                                            event_key='NET_SWITCH_RECOVERED',
                                            context={
                                                'device_name': device.name,
                                                'ip_address': device.ip_address,
                                                'site': site_val,
                                                'reference_id': f"INC-SW-{device.id}"
                                            },
                                            reference_id=f"INC-SW-{device.id}"
                                        )
                                    except Exception as notify_err:
                                        logger.warning(f"Failed to dispatch NET_SWITCH_RECOVERED notification: {notify_err}")
                            else:
                                device.status = old_status
                        else:
                            device.status = 'ONLINE'
                            device.last_online_at = now
                    else:
                        device.consecutive_failures = (device.consecutive_failures or 0) + 1
                        device.consecutive_successes = 0
                        device.last_response_time_ms = 0.0

                        if old_status != 'OFFLINE':
                            if device.consecutive_failures >= 3:
                                device.status = 'OFFLINE'
                                device.last_offline_at = now
                                if dev_type == 'switch':
                                    try:
                                        from ...services_notification import dispatch_event_notification
                                        site_val = getattr(device, 'location', None) or (device.capabilities or {}).get('location') or 'POP Hub'
                                        dispatch_event_notification(
                                            event_key='NET_SWITCH_DOWN',
                                            context={
                                                'device_name': device.name,
                                                'ip_address': device.ip_address,
                                                'site': site_val,
                                                'reference_id': f"INC-SW-{device.id}"
                                            },
                                            reference_id=f"INC-SW-{device.id}"
                                        )
                                    except Exception as notify_err:
                                        logger.warning(f"Failed to dispatch NET_SWITCH_DOWN notification: {notify_err}")
                            else:
                                device.status = old_status
                        else:
                            device.status = 'OFFLINE'

                    new_status = device.status
                    changed = (new_status != old_status)
                else:
                    new_status, changed = StateEngine.evaluate_olt_state(device, reachability, db.session)
                    if not getattr(device, 'next_health_poll', None) or device.next_health_poll <= now:
                        device.next_health_poll = now + timedelta(seconds=telem_sec)

                db.session.commit()
                return new_status, changed
            except StaleDataError as sde:
                db.session.rollback()
                logger.warning(f"Device #{device_id} modified concurrently during availability save: {sde}")
                return 'UNKNOWN', False
            except Exception as e:
                db.session.rollback()
                logger.error(f"Error saving availability for device #{device_id}: {e}", exc_info=True)
                return 'UNKNOWN', False
            finally:
                db.session.remove()

    @classmethod
    def save_health(cls, app, device_id: int, health_data: Dict[str, Any]):
        """Persist CPU, RAM, Temperature, and Uptime metrics into NetworkDevice, OLTHealthMetric, and DeviceMetricHistory."""
        with app.app_context():
            try:
                device = db.session.get(NetworkDevice, device_id)
                if not device:
                    return

                cpu = health_data.get('cpu_usage')
                mem = health_data.get('memory_usage')
                temp = health_data.get('temperature')
                uptime = health_data.get('uptime_seconds')

                if cpu is not None:
                    device.cpu_usage = float(cpu)
                if mem is not None:
                    device.memory_usage = float(mem)
                if temp is not None:
                    device.temperature = float(temp)
                if uptime is not None and uptime > 0:
                    device.uptime_seconds = int(uptime)
                    device.uptime_days = int(uptime // 86400)

                now = datetime.utcnow()
                device.poll_status = 'SUCCESS'
                device.last_success_at = now
                device.last_health_poll = now
                device.last_snmp_health_poll = now
                device.last_telemetry_poll = now
                device.last_polled_at = now
                telem_sec = getattr(device, 'telemetry_interval', 30) or 30
                device.next_health_poll = now + timedelta(seconds=telem_sec)
                device.next_telemetry_poll = now + timedelta(seconds=telem_sec)
                device.next_snmp_health_poll = now + timedelta(seconds=getattr(device, 'snmp_health_interval', 15) or 15)

                # Insert historical time-series record into olt_health_metrics
                metric = OLTHealthMetric(
                    olt_id=device.id,
                    cpu_usage=device.cpu_usage or 0.0,
                    memory_usage=device.memory_usage or 0.0,
                    temperature=device.temperature or 0.0,
                    response_time_ms=device.last_response_time_ms or 0.0,
                    packet_loss=device.last_packet_loss or 0.0,
                    status=device.status or 'ONLINE',
                    online_onus=device.online_onus or 0,
                    offline_onus=device.offline_onus or 0,
                    created_at=datetime.utcnow()
                )
                db.session.add(metric)

                # Persist time-series snapshots in DeviceMetricHistory for switches and network appliances
                dev_type = (getattr(device, 'device_type', '') or '').lower()
                if dev_type in ('switch', 'mikrotik', 'cisco', 'router', 'server'):
                    if cpu is not None:
                        db.session.add(DeviceMetricHistory(device_id=device.id, metric_type='cpu', value=float(cpu), created_at=now))
                    if mem is not None:
                        db.session.add(DeviceMetricHistory(device_id=device.id, metric_type='memory', value=float(mem), created_at=now))
                    if temp is not None:
                        db.session.add(DeviceMetricHistory(device_id=device.id, metric_type='temperature', value=float(temp), created_at=now))
                    if device.last_response_time_ms is not None and device.last_response_time_ms > 0:
                        db.session.add(DeviceMetricHistory(device_id=device.id, metric_type='latency', value=float(device.last_response_time_ms), created_at=now))

                db.session.commit()
            except StaleDataError as sde:
                db.session.rollback()
                logger.warning(f"Device #{device_id} modified concurrently during health save: {sde}")
            except Exception as e:
                db.session.rollback()
                logger.error(f"Error saving health for device #{device_id}: {e}", exc_info=True)
            finally:
                db.session.remove()

    @classmethod
    def save_switch_interfaces(cls, app, device_id: int, if_list: List[Dict[str, Any]]) -> int:
        """
        Persist and update switch interface telemetry in device_interface_states atomically.
        Handles speed, administrative/operational status, error counters, throughput rates, and SFP optics.
        """
        if not if_list:
            return 0

        with app.app_context():
            try:
                now = datetime.utcnow()
                device = db.session.get(NetworkDevice, device_id)
                if not device:
                    return 0

                existing = DeviceInterfaceState.query.filter_by(device_id=device_id).all()
                existing_map = {st.if_index: st for st in existing}

                for item in if_list:
                    idx = item.get('if_index')
                    if not idx:
                        continue

                    st = existing_map.get(idx)
                    if st:
                        st.name = item.get('name') or st.name
                        st.alias = item.get('alias') if item.get('alias') is not None else st.alias
                        st.mac_address = item.get('mac_address') or st.mac_address
                        st.speed_mbps = item.get('speed_mbps', st.speed_mbps or 1000)
                        st.admin_status = item.get('admin_status', st.admin_status or 'up')
                        st.oper_status = item.get('oper_status', st.oper_status or 'up')
                        st.in_octets = item.get('in_octets', st.in_octets or 0)
                        st.out_octets = item.get('out_octets', st.out_octets or 0)
                        st.rx_rate_mbps = item.get('rx_rate_mbps', 0.0)
                        st.tx_rate_mbps = item.get('tx_rate_mbps', 0.0)
                        st.in_errors = item.get('in_errors', 0)
                        st.out_errors = item.get('out_errors', 0)
                        st.in_discards = item.get('in_discards', 0)
                        st.out_discards = item.get('out_discards', 0)
                        st.rx_power = item.get('rx_power')
                        st.tx_power = item.get('tx_power')
                        st.updated_at = now
                    else:
                        st = DeviceInterfaceState(
                            device_id=device_id,
                            if_index=idx,
                            name=item.get('name', f"if{idx}"),
                            alias=item.get('alias', ''),
                            mac_address=item.get('mac_address', ''),
                            speed_mbps=item.get('speed_mbps', 1000),
                            admin_status=item.get('admin_status', 'up'),
                            oper_status=item.get('oper_status', 'up'),
                            in_octets=item.get('in_octets', 0),
                            out_octets=item.get('out_octets', 0),
                            rx_rate_mbps=item.get('rx_rate_mbps', 0.0),
                            tx_rate_mbps=item.get('tx_rate_mbps', 0.0),
                            in_errors=item.get('in_errors', 0),
                            out_errors=item.get('out_errors', 0),
                            in_discards=item.get('in_discards', 0),
                            out_discards=item.get('out_discards', 0),
                            rx_power=item.get('rx_power'),
                            tx_power=item.get('tx_power'),
                            updated_at=now
                        )
                        db.session.add(st)

                # Automatically update device total_ports if we discovered physical interfaces
                if len(if_list) > 0 and (not device.total_ports or device.total_ports < len(if_list)):
                    device.total_ports = len(if_list)

                db.session.commit()
                return len(if_list)
            except Exception as e:
                db.session.rollback()
                logger.error(f"Error persisting switch interfaces for device #{device_id}: {e}", exc_info=True)
                return 0
            finally:
                db.session.remove()

    @classmethod
    def save_pons(cls, app, device_id: int, pon_list: List[Dict[str, Any]]):
        """Synchronize physical PON ports for a device with strict deduplication and SFP Tx power."""
        if not pon_list or len(pon_list) == 0:
            logger.warning(f"save_pons called with empty pon_list for device #{device_id}; skipping cascade deletion to preserve existing port topology.")
            return

        with app.app_context():
            try:
                now = datetime.utcnow()
                all_existing = OLTPonPort.query.filter_by(olt_id=device_id).all()
                existing_by_name = {p.name: p for p in all_existing}
                existing_by_id = {}
                for p in all_existing:
                    if p.port_id and p.port_id > 0:
                        if p.port_id not in existing_by_id:
                            existing_by_id[p.port_id] = []
                        existing_by_id[p.port_id].append(p)

                valid_port_ids = set()

                for p_data in pon_list:
                    name = p_data.get('name')
                    p_id = p_data.get('port_id', 1)
                    if not name:
                        continue
                    valid_port_ids.add(p_id)

                    # Look for existing port by name or port_id
                    ports_for_id = existing_by_id.get(p_id, [])
                    port = existing_by_name.get(name) or (ports_for_id[0] if ports_for_id else None)

                    temp_c = p_data.get('temperature_c')
                    volt_v = p_data.get('voltage_v')
                    bias_ma = p_data.get('bias_current_ma')
                    s_vend = p_data.get('sfp_vendor') or p_data.get('vendor')
                    s_ser = p_data.get('sfp_serial') or p_data.get('serial_number')
                    s_part = p_data.get('sfp_part_number') or p_data.get('part_number')
                    wave = p_data.get('wavelength') or '1490nm'
                    generic_sfp_tokens = {'-', '--', 'unknown', 'null', 'none'}

                    fec_corr = p_data.get('fec_corrected_blocks')
                    fec_uncorr = p_data.get('fec_uncorrectable_blocks')
                    ber_val = p_data.get('ber_rate')
                    churn_val = p_data.get('registration_churn_count')

                    if not port:
                        port = OLTPonPort(
                            olt_id=device_id,
                            name=name,
                            slot_id=p_data.get('slot_id', 0),
                            port_id=p_id,
                            capacity=p_data.get('capacity', 128),
                            admin_status=p_data.get('admin_status', 'up'),
                            oper_status=p_data.get('oper_status', 'up'),
                            tx_power_dbm=p_data.get('tx_power_dbm'),
                            temperature_c=temp_c,
                            voltage_v=volt_v,
                            bias_current_ma=bias_ma,
                            sfp_vendor=str(s_vend).strip() if (s_vend and str(s_vend).strip().lower() not in generic_sfp_tokens) else None,
                            sfp_serial=str(s_ser).strip() if (s_ser and str(s_ser).strip().lower() not in generic_sfp_tokens) else None,
                            sfp_part_number=str(s_part).strip() if (s_part and str(s_part).strip().lower() not in generic_sfp_tokens) else None,
                            wavelength=wave,
                            fec_corrected_blocks=fec_corr,
                            fec_uncorrectable_blocks=fec_uncorr,
                            ber_rate=ber_val,
                            registration_churn_count=churn_val,
                            registered_onus=p_data.get('registered_onus', 0),
                            online_onus=p_data.get('online_onus', 0),
                            poll_status='SUCCESS',
                            updated_at=now
                        )
                        db.session.add(port)
                        existing_by_name[name] = port
                        existing_by_id.setdefault(p_id, []).append(port)
                    else:
                        port.name = name
                        port.port_id = p_id
                        port.capacity = p_data.get('capacity', port.capacity)
                        port.admin_status = p_data.get('admin_status', port.admin_status)
                        port.oper_status = p_data.get('oper_status', port.oper_status)
                        if p_data.get('tx_power_dbm') is not None:
                            port.tx_power_dbm = p_data.get('tx_power_dbm')
                        if temp_c is not None:
                            port.temperature_c = temp_c
                        if volt_v is not None:
                            port.voltage_v = volt_v
                        if bias_ma is not None:
                            port.bias_current_ma = bias_ma
                        if s_vend and str(s_vend).strip().lower() not in generic_sfp_tokens:
                            port.sfp_vendor = str(s_vend).strip()
                        if s_ser and str(s_ser).strip().lower() not in generic_sfp_tokens:
                            port.sfp_serial = str(s_ser).strip()
                        if s_part and str(s_part).strip().lower() not in generic_sfp_tokens:
                            port.sfp_part_number = str(s_part).strip()
                        if wave:
                            port.wavelength = wave
                        if fec_corr is not None:
                            port.fec_corrected_blocks = fec_corr
                        if fec_uncorr is not None:
                            port.fec_uncorrectable_blocks = fec_uncorr
                        if ber_val is not None:
                            port.ber_rate = ber_val
                        if churn_val is not None:
                            port.registration_churn_count = churn_val
                        if p_data.get('registered_onus') is not None:
                            port.registered_onus = p_data['registered_onus']
                        if p_data.get('online_onus') is not None:
                            port.online_onus = p_data['online_onus']
                        port.poll_status = 'SUCCESS'
                        port.updated_at = now

                    # Defect 125: PON administrative state changes update operational state of downstream ONUs
                    if str(port.admin_status or '').lower() in ('down', 'disabled', 'shutdown'):
                        for o in port.onus:
                            if o.status != 'OFFLINE':
                                StateEngine.evaluate_onu_state(o, 'OFFLINE', db.session)

                    # Merge & delete any duplicate ports sharing the same port_id
                    for dup in ports_for_id:
                        if dup.id != port.id:
                            for o in dup.onus:
                                o.pon_port_id = port.id
                            for m in dup.mac_entries:
                                m.pon_port_id = port.id
                            db.session.delete(dup)

                # Clean up legacy corrupt ports or obsolete ports outside discovered range
                # Non-destructive: NEVER delete active ports with connected ONUs
                if valid_port_ids:
                    all_current_ports = OLTPonPort.query.filter_by(olt_id=device_id).all()
                    canonical_ports = [p for p in all_current_ports if p.port_id in valid_port_ids]
                    target_fallback = canonical_ports[0] if canonical_ports else None

                    for p in all_current_ports:
                        if p.port_id <= 0:
                            if target_fallback and p.id != target_fallback.id:
                                for o in p.onus:
                                    o.pon_port_id = target_fallback.id
                                for m in p.mac_entries:
                                    m.pon_port_id = target_fallback.id
                            db.session.delete(p)
                        elif p.port_id not in valid_port_ids:
                            # Protect active ports with registered ONUs against accidental deletion
                            if (p.onus and len(p.onus) > 0) or (p.registered_onus and p.registered_onus > 0):
                                logger.info(f"Retaining active port #{p.id} ({p.name}) with {p.registered_onus} registered ONUs on device #{device_id}")
                                continue
                            if target_fallback and p.id != target_fallback.id:
                                for o in p.onus:
                                    o.pon_port_id = target_fallback.id
                                for m in p.mac_entries:
                                    m.pon_port_id = target_fallback.id
                            db.session.delete(p)

                # Update total PON count on device safely without truncating
                device = db.session.get(NetworkDevice, device_id)
                if device:
                    device.total_pon_ports = max(device.total_pon_ports or 0, len(valid_port_ids))
                    device.last_pon_poll = now
                    p_int = getattr(device, 'pon_interval', 60) or 60
                    device.next_pon_poll = now + timedelta(seconds=p_int)
                    # Auto-promote generic 'olt' device_type based on discovered port naming
                    curr_dtype = (device.device_type or '').lower()
                    if curr_dtype in ('', 'olt'):
                        all_names = [p.get('name', '').upper() for p in pon_list if isinstance(p, dict)]
                        if any('GPON' in n for n in all_names):
                            device.device_type = 'gpon_olt'
                        elif any('EPON' in n for n in all_names):
                            device.device_type = 'epon_olt'

                db.session.commit()
            except Exception as e:
                db.session.rollback()
                logger.error(f"Error saving PON ports for device #{device_id}: {e}", exc_info=True)
            finally:
                db.session.remove()

    @classmethod
    def save_onus(cls, app, device_id: int, onu_list: List[Dict[str, Any]]):
        """
        Synchronize provisioned ONUs and detect state transitions.
        Handles lifecycle states (ACTIVE, REMOVED, REPLACED, MOVED).
        Recomputes live counters on each OLTPonPort.
        """
        if not onu_list:
            return

        with app.app_context():
            try:
                device = db.session.get(NetworkDevice, device_id)
                if not device:
                    return

                # Map existing PON ports with resilient multi-format keys
                all_pons = OLTPonPort.query.filter_by(olt_id=device_id).all()
                pon_ports = {}
                pon_ports_by_num = {}
                for p in all_pons:
                    pon_ports[p.name] = p.id
                    pon_ports[p.name.replace(' ', '').upper()] = p.id
                    if p.port_id:
                        pon_ports_by_num[p.port_id] = p.id
                        pon_ports[f"GPON0/{p.port_id}"] = p.id
                        pon_ports[f"EPON0/{p.port_id}"] = p.id
                        pon_ports[f"PON{p.port_id}"] = p.id
                        pon_ports[f"PON {p.port_id}"] = p.id

                q_exist = OLTOnu.query.filter_by(olt_id=device_id)
                if hasattr(OLTOnu, 'is_deleted'):
                    q_exist = q_exist.filter(OLTOnu.is_deleted == False)
                all_existing_onus = q_exist.all()

                # Deduplicate existing records by (pon_port_id, onu_index)
                grouped_by_slot = defaultdict(list)
                for o in all_existing_onus:
                    if o.pon_port_id is not None and o.onu_index is not None:
                        grouped_by_slot[(o.pon_port_id, o.onu_index)].append(o)

                def _slot_rank(item):
                    rank = 0
                    sn_u = (item.serial_number or '').upper()
                    if sn_u and not sn_u.startswith(('EPON0', 'GPON0')) and len(sn_u) >= 12:
                        rank += 10
                    if item.customer_name and not is_generic_slot_identifier(item.customer_name):
                        rank += 5
                    if item.mac_address:
                        rank += 5
                    return (rank, item.updated_at or datetime.min)

                purged_ids = set()
                now_ts = datetime.utcnow()
                for (p_id, idx), slot_list in grouped_by_slot.items():
                    if len(slot_list) > 1:
                        slot_list.sort(key=_slot_rank, reverse=True)
                        primary = slot_list[0]
                        for duplicate in slot_list[1:]:
                            dup_id = duplicate.id
                            purged_ids.add(dup_id)
                            # Reparent related records to primary to preserve historical metrics and prevent foreign key violations
                            try:
                                OLTMacOfflineLog.query.filter_by(onu_id=dup_id).update({'onu_id': primary.id}, synchronize_session='fetch')
                                OLTPonMacEntry.query.filter_by(onu_id=dup_id).update({'onu_id': primary.id}, synchronize_session='fetch')
                                ONUOpticalMetric.query.filter_by(onu_id=dup_id).update({'onu_id': primary.id}, synchronize_session='fetch')
                                ONUTrafficMetric.query.filter_by(onu_id=dup_id).update({'onu_id': primary.id}, synchronize_session='fetch')
                                ONUEvent.query.filter_by(onu_id=dup_id).update({'onu_id': primary.id}, synchronize_session='fetch')
                                ONUDowntimeLog.query.filter_by(onu_id=dup_id).update({'onu_id': primary.id}, synchronize_session='fetch')
                            except Exception as reparent_err:
                                logger.warning(f"Error reparenting relations from duplicate ONU #{dup_id} to #{primary.id}: {reparent_err}")

                            # Clean up any lingering references to guarantee zero foreign key constraint violations
                            try:
                                OLTMacOfflineLog.query.filter_by(onu_id=dup_id).delete(synchronize_session='fetch')
                                OLTPonMacEntry.query.filter_by(onu_id=dup_id).delete(synchronize_session='fetch')
                            except Exception as cleanup_err:
                                logger.warning(f"Error cleaning references for duplicate ONU #{dup_id}: {cleanup_err}")

                            # Defect 134: Log deduplication purge and notify/record event on primary entity
                            logger.info(f"Deduplication purged duplicate ONU #{dup_id} (reparented to primary #{primary.id}, serial={primary.serial_number})")
                            try:
                                db.session.add(ONUEvent(
                                    onu_id=primary.id,
                                    olt_id=device_id,
                                    event_type='DEDUPLICATION_MERGE',
                                    reason=f"Deduplication purged duplicate ONU record #{dup_id}",
                                    created_at=now_ts
                                ))
                            except Exception:
                                pass

                            db.session.delete(duplicate)

                if purged_ids:
                    all_existing_onus = [o for o in all_existing_onus if o.id not in purged_ids]
                    db.session.flush()

                # Deduplicate existing records by MAC address ONLY for EPON devices where serial_number IS a hardware MAC
                is_epon_dev = bool(device.device_type and 'epon' in device.device_type.lower()) or bool(device.name and 'epon' in device.name.upper()) or bool(device.model and 'epon' in device.model.upper())
                if is_epon_dev:
                    grouped_by_mac = defaultdict(list)
                    for o in all_existing_onus:
                        # In EPON, serial_number is the 12-character hardware MAC address
                        sn_c = clean_epon_mac(o.serial_number or '')[0] if o.serial_number else ''
                        if sn_c and sn_c not in ('000000000000', 'FFFFFFFFFFFF'):
                            grouped_by_mac[sn_c].append(o)

                    for clean_m, mac_list in grouped_by_mac.items():
                        if len(mac_list) > 1:
                            mac_list.sort(key=_slot_rank, reverse=True)
                            primary = mac_list[0]
                            for duplicate in mac_list[1:]:
                                dup_id = duplicate.id
                                purged_ids.add(dup_id)
                                try:
                                    OLTMacOfflineLog.query.filter_by(onu_id=dup_id).update({'onu_id': primary.id}, synchronize_session='fetch')
                                    OLTPonMacEntry.query.filter_by(onu_id=dup_id).update({'onu_id': primary.id}, synchronize_session='fetch')
                                    ONUOpticalMetric.query.filter_by(onu_id=dup_id).update({'onu_id': primary.id}, synchronize_session='fetch')
                                    ONUTrafficMetric.query.filter_by(onu_id=dup_id).update({'onu_id': primary.id}, synchronize_session='fetch')
                                    ONUEvent.query.filter_by(onu_id=dup_id).update({'onu_id': primary.id}, synchronize_session='fetch')
                                    ONUDowntimeLog.query.filter_by(onu_id=dup_id).update({'onu_id': primary.id}, synchronize_session='fetch')
                                except Exception as reparent_mac_err:
                                    logger.warning(f"Error reparenting duplicate MAC ONU #{dup_id} to #{primary.id}: {reparent_mac_err}")
                                try:
                                    OLTMacOfflineLog.query.filter_by(onu_id=dup_id).delete(synchronize_session='fetch')
                                    OLTPonMacEntry.query.filter_by(onu_id=dup_id).delete(synchronize_session='fetch')
                                except Exception as cleanup_mac_err:
                                    logger.warning(f"Error cleaning references for duplicate MAC ONU #{dup_id}: {cleanup_mac_err}")
                                logger.info(f"Deduplication purged duplicate MAC ONU #{dup_id} (reparented to primary #{primary.id})")
                                db.session.delete(duplicate)

                if purged_ids:
                    all_existing_onus = [o for o in all_existing_onus if o.id not in purged_ids]
                    db.session.flush()

                # Purge phantom synthetic stubs (Rule 7 & Rule 17: Zero Fake Data Protocol)
                # Defect 289: Use explicit slot format regex so genuine serials starting with EPON or GPON are never purged
                for o in all_existing_onus:
                    sn_u = (o.serial_number or '').strip().upper()
                    raw_mac_val = o.mac_address or (o.serial_number if len(o.serial_number or '') == 12 else '')
                    clean_m = clean_epon_mac(raw_mac_val)[0] if raw_mac_val else ''
                    has_cust = bool(o.customer_name and not is_generic_slot_identifier(o.customer_name))
                    is_slot_stub = (is_generic_slot_identifier(sn_u) or bool(re.match(r'^(?:EPON|GPON|PON)0?(?:/\d{1,2}:\d{1,3}|/\d{1,2}|\b\d{1,2})$', sn_u, re.I)))
                    if is_slot_stub and not clean_m and not has_cust and (o.status or '').upper() != 'ONLINE':
                        purged_ids.add(o.id)
                        try:
                            OLTMacOfflineLog.query.filter_by(onu_id=o.id).delete(synchronize_session='fetch')
                            OLTPonMacEntry.query.filter_by(onu_id=o.id).delete(synchronize_session='fetch')
                            ONUOpticalMetric.query.filter_by(onu_id=o.id).delete(synchronize_session='fetch')
                            ONUTrafficMetric.query.filter_by(onu_id=o.id).delete(synchronize_session='fetch')
                            ONUEvent.query.filter_by(onu_id=o.id).delete(synchronize_session='fetch')
                            ONUDowntimeLog.query.filter_by(onu_id=o.id).delete(synchronize_session='fetch')
                        except Exception as stub_err:
                            logger.warning(f"Error purging relations for stub ONU #{o.id}: {stub_err}")
                        db.session.delete(o)

                if purged_ids:
                    all_existing_onus = [o for o in all_existing_onus if o.id not in purged_ids]
                    db.session.flush()

                # Strip whitespace when keying existing_onus dictionary
                existing_onus = {o.serial_number.strip().upper(): o for o in all_existing_onus if o.serial_number and o.serial_number.strip()}
                existing_by_clean_mac = {}
                for o in all_existing_onus:
                    raw_mac_val = o.mac_address or (o.serial_number if len(o.serial_number or '') == 12 else '')
                    cm = clean_epon_mac(raw_mac_val)[0] if raw_mac_val else ''
                    if cm and cm not in ('000000000000', 'FFFFFFFFFFFF'):
                        existing_by_clean_mac[cm] = o

                existing_by_loc = {}
                # Prioritize online/most-recently updated records when mapping by slot
                for o in all_existing_onus:
                    if o.pon_port_id is not None and o.onu_index is not None:
                        loc_k = (o.pon_port_id, o.onu_index)
                        if loc_k not in existing_by_loc:
                            existing_by_loc[loc_k] = o
                        else:
                            cur = existing_by_loc[loc_k]
                            if (o.status or '').upper() == 'ONLINE' and (cur.status or '').upper() != 'ONLINE':
                                existing_by_loc[loc_k] = o
                            elif (o.updated_at or datetime.min) > (cur.updated_at or datetime.min):
                                existing_by_loc[loc_k] = o
                    p_num_exist = o.pon_port.port_id if o.pon_port and o.pon_port.port_id else None
                    if p_num_exist is None and o.name:
                        m_pe = re.search(r'(?:GPON|EPON)0?/(\d+)', o.name, re.I)
                        if m_pe:
                            p_num_exist = int(m_pe.group(1))
                    if p_num_exist is not None and o.onu_index is not None:
                        loc_k2 = (p_num_exist, o.onu_index)
                        if loc_k2 not in existing_by_loc:
                            existing_by_loc[loc_k2] = o
                        else:
                            cur2 = existing_by_loc[loc_k2]
                            if (o.status or '').upper() == 'ONLINE' and (cur2.status or '').upper() != 'ONLINE':
                                existing_by_loc[loc_k2] = o
                            elif (o.updated_at or datetime.min) > (cur2.updated_at or datetime.min):
                                existing_by_loc[loc_k2] = o

                now = datetime.utcnow()
                online_count = 0
                offline_count = 0
                seen_serials = set()
                seen_batch_macs = set()
                seen_batch_slots = set()
                pon_counts = {}
                onu_traffic_pending = []

                for o_data in onu_list:
                    sn = o_data.get('serial_number')
                    if not sn or not str(sn).strip():
                        # Fallback to MAC address or slot identifier if serial number is not reported by hardware
                        sn = o_data.get('mac_address')
                        if not sn:
                            p_num = o_data.get('pon_port_num') or o_data.get('pon_num') or 1
                            o_idx = o_data.get('onu_index') or 1
                            pon_name_raw = str(o_data.get('pon_name') or '').upper()
                            is_epon = 'EPON' in pon_name_raw or bool(device.device_type and 'epon' in device.device_type.lower())
                            prefix = "EPON0" if is_epon else "GPON0"
                            sn = f"{prefix}/{p_num}:{o_idx}"
                        o_data['serial_number'] = sn
                    sn_upper = str(sn).strip().upper()
                    raw_mac_in = o_data.get('mac_address') or (sn if len(sn) == 12 else '')
                    clean_in_mac = clean_epon_mac(raw_mac_in)[0] if raw_mac_in else ''
                    if clean_in_mac in ('000000000000', 'FFFFFFFFFFFF'):
                        clean_in_mac = ''

                    pon_name_raw = str(o_data.get('pon_name') or o_data.get('pon_port_name') or o_data.get('pon_port') or '').strip()
                    is_onu_epon = 'EPON' in pon_name_raw.upper() or bool(device.device_type and 'epon' in device.device_type.lower())

                    # Intra-batch deduplication: skip processing duplicate records within a single poll cycle
                    # On EPON, serial is the hardware MAC. On GPON, ITU-T serial is authoritative; learned bridge CAM MACs must never drop distinct ONUs.
                    if is_onu_epon and clean_in_mac and clean_in_mac == sn_upper and clean_in_mac in seen_batch_macs:
                        continue
                    if sn_upper in seen_serials:
                        continue

                    pon_name = pon_name_raw
                    pon_num = o_data.get('pon_port_num') or o_data.get('pon_num') or o_data.get('pon_id')
                    if not pon_num and pon_name.isdigit():
                        pon_num = int(pon_name)
                    if not pon_num and pon_name:
                        m_p = re.search(r'(?:GPON|EPON)0?/(\d+)', pon_name, re.I)
                        if m_p:
                            pon_num = int(m_p.group(1))

                    pon_id = (
                        pon_ports.get(pon_name) or
                        pon_ports.get(pon_name.replace(' ', '').upper()) or
                        (pon_ports_by_num.get(int(pon_num)) if pon_num is not None and str(pon_num).isdigit() else None)
                    )
                    if not pon_id and all_pons:
                        if pon_num and str(pon_num).isdigit() and 1 <= int(pon_num) <= len(all_pons):
                            pon_id = all_pons[int(pon_num) - 1].id
                        elif not pon_name and not pon_num:
                            pon_id = all_pons[0].id

                    # Dynamic synthetic port derivation from discovered ONUs
                    if not pon_id:
                        p_int = int(pon_num) if pon_num and str(pon_num).isdigit() and int(pon_num) > 0 else 1
                        if 'GPON' in pon_name.upper():
                            is_epon = False
                        elif 'EPON' in pon_name.upper():
                            is_epon = True
                        else:
                            is_epon = bool(device.device_type and 'epon' in device.device_type.lower())
                        canon_pon_name = f"EPON0/{p_int}" if is_epon else f"GPON0/{p_int}"
                        new_p = OLTPonPort(
                            olt_id=device_id,
                            name=canon_pon_name,
                            slot_id=0,
                            port_id=p_int,
                            capacity=getattr(device, 'default_pon_capacity', None) or (64 if is_epon else 128),
                            admin_status='up',
                            oper_status='up',
                            poll_status='SUCCESS',
                            updated_at=now
                        )
                        db.session.add(new_p)
                        db.session.flush()
                        pon_id = new_p.id
                        pon_ports[canon_pon_name] = pon_id
                        pon_ports[canon_pon_name.replace(' ', '').upper()] = pon_id
                        pon_ports_by_num[p_int] = pon_id
                        all_pons.append(new_p)

                    # Validate that pon_id belongs to this OLT
                    valid_pon_ids = {p.id for p in all_pons}
                    if pon_id and pon_id not in valid_pon_ids:
                        pon_id = all_pons[0].id if all_pons else None

                    raw_status_val = str(o_data.get('status', 'ONLINE')).upper().strip()
                    is_online = raw_status_val in ('ONLINE', 'UP', 'WORKING', '3', 'AUTH', 'AUTHENTICATED', 'REGISTERED', 'LINKUP')
                    raw_status = 'ONLINE' if is_online else 'OFFLINE'
                    vendor_raw = raw_status
                    onu_idx = o_data.get('onu_index', 1)

                    # Intra-batch slot check: only one ONU per physical PON slot
                    slot_batch_key = (pon_id, onu_idx) if pon_id else None
                    if slot_batch_key and slot_batch_key in seen_batch_slots:
                        continue

                    # Multi-tiered lookup: serial -> clean MAC -> physical slot location
                    onu = existing_onus.get(sn_upper)
                    if not onu and clean_in_mac and (is_onu_epon or clean_in_mac == sn_upper):
                        onu = existing_by_clean_mac.get(clean_in_mac)
                    if not onu:
                        loc_onu = (
                            (existing_by_loc.get((pon_id, onu_idx)) if pon_id else None) or
                            (existing_by_loc.get((int(pon_num), onu_idx)) if pon_num and str(pon_num).isdigit() else None)
                        )
                        if loc_onu:
                            onu = loc_onu
                            onu.serial_number = sn_upper
                            existing_onus[sn_upper] = onu
                            if clean_in_mac and (is_onu_epon or clean_in_mac == sn_upper):
                                existing_by_clean_mac[clean_in_mac] = onu

                    if slot_batch_key:
                        seen_batch_slots.add(slot_batch_key)
                    if clean_in_mac and (is_onu_epon or clean_in_mac == sn_upper):
                        seen_batch_macs.add(clean_in_mac)
                    seen_serials.add(sn_upper)

                    # Decode and sanitize customer name / description
                    raw_cust = o_data.get('customer_name') or o_data.get('description') or o_data.get('name')
                    clean_cust = decode_telecom_string(raw_cust)
                    if is_generic_slot_identifier(clean_cust):
                        clean_cust = None

                    # Resolve and sanitize vendor and hardware model
                    clean_vend, clean_model = resolve_onu_vendor_and_model(
                        serial_number=sn,
                        raw_model=o_data.get('model'),
                        raw_vendor=o_data.get('vendor_id'),
                        raw_version=o_data.get('hardware_version')
                    )

                    # Defect 116: Prioritize pon_name in hybrid OLTs
                    if 'GPON' in pon_name.upper():
                        is_epon = False
                    elif 'EPON' in pon_name.upper():
                        is_epon = True
                    else:
                        is_epon = (
                            (device.device_type and 'epon' in device.device_type.lower()) or
                            (sn and sn.upper().startswith('EPON')) or
                            'EPON' in (device.name or '').upper() or
                            'EPON' in (device.model or '').upper()
                        )
                    prefix = "EPON0/" if is_epon else "GPON0/"
                    slot_tag = f"{prefix}{pon_num or 1}:{onu_idx}"

                    # Safe bounded string truncation (Defect 316) & non-negative distance (Defect 302)
                    raw_dist = o_data.get('distance_m')
                    safe_dist = None
                    if raw_dist is not None:
                        try:
                            d_int = int(raw_dist)
                            safe_dist = d_int if d_int >= 0 else None
                        except (TypeError, ValueError):
                            safe_dist = None

                    sn_bounded = str(sn).strip()[:100]
                    name_bounded = str(clean_cust or o_data.get('name') or slot_tag).strip()[:100]
                    cust_bounded = str(clean_cust).strip()[:100] if clean_cust else None
                    mac_bounded = str(o_data.get('mac_address')).strip()[:50] if o_data.get('mac_address') else None
                    vend_bounded = str(clean_vend or o_data.get('vendor_id') or '').strip()[:50] or None
                    model_bounded = str(clean_model if clean_model != '-' else (o_data.get('model') or '-')).strip()[:100]
                    fw_bounded = str(o_data.get('firmware_version')).strip()[:100] if o_data.get('firmware_version') else None
                    hw_bounded = str(o_data.get('hardware_version')).strip()[:100] if o_data.get('hardware_version') else None

                    is_new = False
                    if not onu:
                        is_new = True
                        onu = OLTOnu(
                            olt_id=device_id,
                            pon_port_id=pon_id,
                            serial_number=sn_bounded,
                            name=name_bounded,
                            customer_name=cust_bounded,
                            onu_index=onu_idx,
                            status=raw_status,
                            vendor_raw_status=vendor_raw,
                            mac_address=mac_bounded,
                            vendor_id=vend_bounded,
                            model=model_bounded,
                            firmware_version=fw_bounded,
                            hardware_version=hw_bounded,
                            distance_m=safe_dist,
                            rx_power_dbm=o_data.get('rx_power_dbm'),
                            tx_power_dbm=o_data.get('tx_power_dbm'),
                            service_profile_id=o_data.get('service_profile_id'),
                            customer_id=o_data.get('customer_id'),
                            service_id=o_data.get('service_id'),
                            management_capability_json=json.dumps(o_data.get('management_capability')) if o_data.get('management_capability') else None,
                            registration_failure_count=1 if (raw_status or '').upper() in ('AUTH_FAILED', 'REG_FAILED', 'CONFIG_FAILED', 'DEACTIVATED') else 0,
                            lifecycle_status='ACTIVE',
                            poll_status='SUCCESS',
                            last_seen_at=now,
                            last_status_change_at=now,
                            last_online_at=now if (raw_status or '').upper() == 'ONLINE' else None,
                            last_offline_at=now if (raw_status or '').upper() != 'ONLINE' else None,
                            created_at=now,
                            updated_at=now
                        )
                        # Defect 132: Wrap insert in savepoint to prevent batch rollbacks on concurrent conflict
                        try:
                            with db.session.begin_nested():
                                db.session.add(onu)
                                db.session.flush()
                        except Exception as insert_err:
                            logger.warning(f"Integrity conflict or concurrent insert for ONU {sn}: {insert_err}")
                            onu = OLTOnu.query.filter_by(olt_id=device_id, serial_number=sn).first()
                            if not onu:
                                continue
                            is_new = False

                        existing_onus[sn.upper()] = onu
                        if pon_id:
                            existing_by_loc[(pon_id, onu_idx)] = onu
                        if pon_num and str(pon_num).isdigit():
                            existing_by_loc[(int(pon_num), onu_idx)] = onu
                    else:
                        onu.pon_port_id = pon_id or onu.pon_port_id
                        onu.onu_index = onu_idx
                        # Defect 120: Serial replacement audit history
                        if sn and sn != onu.serial_number and not sn.startswith(('GPON0', 'EPON0')):
                            old_sn = onu.serial_number
                            logger.info(f"ONU #{onu.id} serial replaced: {old_sn} -> {sn}")
                            try:
                                db.session.add(ONUEvent(
                                    onu_id=onu.id,
                                    olt_id=device_id,
                                    event_type='HARDWARE_REPLACEMENT',
                                    status_from=old_sn,
                                    status_to=sn,
                                    reason=f"Hardware serial replaced from {old_sn} to {sn}",
                                    created_at=now
                                ))
                            except Exception:
                                pass
                            onu.serial_number = sn
                            existing_onus[sn.upper()] = onu

                        if clean_cust:
                            # Discovered genuine customer name from OLT hardware tables
                            onu.customer_name = clean_cust
                            onu.name = clean_cust
                        else:
                            # Incoming has no genuine customer name.
                            # Never overwrite an existing genuine customer name with a generic slot identifier!
                            if not onu.name or is_generic_slot_identifier(onu.name):
                                onu.name = o_data.get('name') or onu.name or slot_tag

                            # Self-healing: if existing onu.customer_name has hex-encoding, decode it
                            if onu.customer_name:
                                healed = decode_telecom_string(onu.customer_name)
                                if healed != onu.customer_name and not is_generic_slot_identifier(healed):
                                    onu.customer_name = healed
                                    if is_generic_slot_identifier(onu.name):
                                        onu.name = healed

                        if o_data.get('mac_address'):
                            onu.mac_address = o_data['mac_address']

                        # Vendor & Model persistence with protection against corruption by generic placeholders
                        if clean_vend and not onu.vendor_id:
                            onu.vendor_id = clean_vend
                        elif o_data.get('vendor_id'):
                            onu.vendor_id = o_data['vendor_id']

                        # Defects 117 & 118: Clean model updates and correcting historical misclassifications
                        incoming_raw_m = str(o_data.get('model') or '').strip()
                        generic_model_placeholders = {'-', '--', 'unknown', 'null', 'none', 'gpon-onu', 'epon-onu', 'onu', 'default'}
                        is_incoming_generic = not incoming_raw_m or incoming_raw_m.lower() in generic_model_placeholders
                        # Include OUI/prefix family names (e.g. 'SY-GPON Series', 'SY-EPON Series') as generic-level
                        known_families = {v[1].lower() for v in KNOWN_GPON_VENDORS.values()}
                        known_epon_families = {v[1].lower() for v in KNOWN_EPON_OUIS.values()}
                        all_family_names = known_families | known_epon_families
                        # clean_model is a specific model only when it is not a generic placeholder AND not a family-level OUI name
                        clean_is_valid = (
                            clean_model and
                            clean_model not in ('-', '--') and
                            clean_model.lower() not in generic_model_placeholders and
                            clean_model.lower() not in all_family_names
                        )
                        clean_is_family = (
                            clean_model and
                            clean_model.lower() in all_family_names
                        )

                        has_specific_existing = (
                            onu.model and
                            onu.model.lower() not in generic_model_placeholders and
                            onu.model.lower() not in all_family_names
                        )

                        if clean_is_valid:
                            # Only overwrite an existing specific model with a strictly more specific incoming model
                            if not has_specific_existing:
                                onu.model = clean_model
                        elif clean_is_family:
                            # Family-level OUI resolution: only populate if nothing specific is already stored
                            if not has_specific_existing:
                                onu.model = clean_model
                        elif not is_incoming_generic:
                            # Explicit non-generic incoming model string from telemetry
                            if not has_specific_existing:
                                onu.model = incoming_raw_m
                        else:
                            # Both clean_model and incoming are generic — preserve whatever is stored
                            if not has_specific_existing:
                                onu.model = clean_model or onu.model or '-'

                        # Defect 119 & 301: Record firmware version upgrades (filtering out SNMP error strings)
                        if o_data.get('firmware_version'):
                            new_fw = str(o_data['firmware_version']).strip()[:100]
                            fw_err_patterns = {'nosuchobject', 'nosuchinstance', 'no such object', 'no such instance', 'error', 'null', 'none', '-'}
                            if new_fw.lower() not in fw_err_patterns:
                                if onu.firmware_version and onu.firmware_version != new_fw:
                                    logger.info(f"ONU #{onu.id} ({onu.serial_number}) firmware upgraded: {onu.firmware_version} -> {new_fw}")
                                    try:
                                        db.session.add(ONUEvent(
                                            onu_id=onu.id,
                                            olt_id=device_id,
                                            event_type='FIRMWARE_UPGRADE',
                                            status_from=onu.firmware_version,
                                            status_to=new_fw,
                                            reason=f"Firmware upgraded from {onu.firmware_version} to {new_fw}",
                                            created_at=now
                                        ))
                                    except Exception:
                                        pass
                                onu.firmware_version = new_fw

                        onu.vendor_raw_status = o_data.get('vendor_raw_status') or o_data.get('raw_status') or raw_status or onu.status or 'OFFLINE'

                        onu.last_seen_at = now

                        if o_data.get('service_profile_id'):
                            onu.service_profile_id = o_data['service_profile_id']
                        if o_data.get('customer_id'):
                            onu.customer_id = o_data['customer_id']
                        if o_data.get('service_id'):
                            onu.service_id = o_data['service_id']
                        if o_data.get('management_capability'):
                            onu.management_capability = o_data['management_capability']

                        if (raw_status or '').upper() in ('AUTH_FAILED', 'REG_FAILED', 'CONFIG_FAILED', 'DEACTIVATED'):
                            onu.registration_failure_count = (onu.registration_failure_count or 0) + 1

                        if o_data.get('hardware_version'):
                            onu.hardware_version = str(o_data['hardware_version']).strip()[:100]
                        # Defect 302: Guard against negative RTT distance values
                        if o_data.get('distance_m') is not None:
                            try:
                                d_val = int(o_data['distance_m'])
                                onu.distance_m = d_val if d_val >= 0 else None
                            except (TypeError, ValueError):
                                pass
                        if o_data.get('rx_power_dbm') is not None:
                            onu.rx_power_dbm = o_data['rx_power_dbm']
                        if o_data.get('tx_power_dbm') is not None:
                            onu.tx_power_dbm = o_data['tx_power_dbm']

                        onu.lifecycle_status = 'ACTIVE'
                        onu.poll_status = 'SUCCESS'

                        # Evaluate state transition (e.g. ONLINE -> LOS -> RECOVERY) for existing ONUs
                        if not is_new:
                            StateEngine.evaluate_onu_state(onu, raw_status, db.session)

                    tr_snap = cls._apply_onu_traffic(device_id, onu, o_data, raw_status, time.monotonic())
                    if tr_snap is not None:
                        onu_traffic_pending.append((onu, tr_snap))

                    if onu.status == 'ONLINE':
                        online_count += 1
                    else:
                        offline_count += 1

                # Reconcile un-seen ONUs: mark genuine stale ONUs as OFFLINE and purge orphaned synthetic stubs
                active_valid_onus = []
                seen_active_ids = set()
                seen_active_macs = set()
                seen_active_slots = set()
                synth_to_delete = []

                for o in existing_onus.values():
                    if o.id in purged_ids or o.id in seen_active_ids:
                        continue
                    sn_u = (o.serial_number or '').upper()
                    raw_mac_val = o.mac_address or (o.serial_number if len(o.serial_number or '') == 12 else '')
                    clean_m = clean_epon_mac(raw_mac_val)[0] if raw_mac_val else ''
                    if clean_m in ('000000000000', 'FFFFFFFFFFFF'):
                        clean_m = ''
                    has_cust = bool(o.customer_name and not is_generic_slot_identifier(o.customer_name))
                    is_synth = (is_generic_slot_identifier(sn_u) or bool(re.match(r'^(?:EPON|GPON|PON)0?(?:/\d{1,2}:\d{1,3}|/\d{1,2}|\b\d{1,2})$', sn_u, re.I))) and not clean_m and not has_cust

                    is_o_epon = bool(o.name and 'EPON' in o.name.upper()) or bool(device.device_type and 'epon' in device.device_type.lower())
                    slot_k = (o.pon_port_id, o.onu_index) if (o.pon_port_id and o.onu_index) else None
                    if is_o_epon and clean_m and clean_m == sn_u and clean_m in seen_active_macs:
                        continue
                    if slot_k and slot_k in seen_active_slots:
                        continue

                    if sn_u in seen_serials and not is_synth:
                        active_valid_onus.append(o)
                        seen_active_ids.add(o.id)
                        if is_o_epon and clean_m: seen_active_macs.add(clean_m)
                        if slot_k: seen_active_slots.add(slot_k)
                    else:
                        if is_synth:
                            synth_to_delete.append(o)
                        else:
                            if o.status != 'OFFLINE':
                                StateEngine.evaluate_onu_state(o, 'OFFLINE', db.session)
                            o.vendor_raw_status = 'OFFLINE'
                            active_valid_onus.append(o)
                            seen_active_ids.add(o.id)
                            if is_o_epon and clean_m: seen_active_macs.add(clean_m)
                            if slot_k: seen_active_slots.add(slot_k)

                if synth_to_delete:
                    with db.session.no_autoflush:
                        for s_o in synth_to_delete:
                            db.session.delete(s_o)

                is_epon = (
                    (device.device_type and 'epon' in device.device_type.lower()) or
                    (device.name and 'EPON' in device.name.upper()) or
                    (device.model and 'EPON' in device.model.upper())
                )

                # Update live counters on each OLTPonPort directly from valid current ONUs and hardware count tables
                for p in all_pons:
                    p_onus = [
                        o for o in active_valid_onus
                        if o.pon_port_id == p.id or (p.port_id and o.pon_port_id == pon_ports_by_num.get(p.port_id))
                    ]
                    p.capacity = p.capacity or (64 if is_epon else 128)
                    hw_reg = p.registered_onus or 0
                    hw_on = p.online_onus or 0
                    # Preserve authoritative hardware count from gOnuNumberTable if greater than discovered active_valid_onus
                    p_reg = max(hw_reg, min(len(p_onus), p.capacity))
                    p_on = max(hw_on, len([o for o in p_onus if (o.status or '').upper() == 'ONLINE'])) if hw_on > 0 else min(len([o for o in p_onus if (o.status or '').upper() == 'ONLINE']), p_reg)
                    p.registered_onus = min(p_reg, p.capacity)
                    p.online_onus = min(p_on, p.registered_onus)
                    p.los_count = min(len([o for o in p_onus if (o.status or '').upper() == 'LOS']), max(0, p.registered_onus - p.online_onus))
                    p.offline_onus = max(0, p.registered_onus - p.online_onus - p.los_count)
                    p.updated_at = now

                # Update device aggregate counters
                total_from_ports = sum(p.registered_onus or 0 for p in all_pons)
                online_from_ports = sum(p.online_onus or 0 for p in all_pons)
                device.total_onus = max(len(active_valid_onus), total_from_ports)
                device.online_onus = min(max(len([o for o in active_valid_onus if (o.status or '').upper() == 'ONLINE']), online_from_ports), device.total_onus)
                device.los_onus = min(len([o for o in active_valid_onus if (o.status or '').upper() == 'LOS']), max(0, device.total_onus - device.online_onus))
                device.offline_onus = max(0, device.total_onus - device.online_onus)
                device.total_pon_ports = max(device.total_pon_ports or 0, len(all_pons))
                device.last_discovery_at = now
                device.last_onu_poll = now
                device.last_onu_status_poll = now
                o_int = getattr(device, 'onu_status_interval', 60) or 60
                device.next_onu_poll = now + timedelta(seconds=o_int)
                device.next_onu_status_poll = now + timedelta(seconds=o_int)

                # Real-time detection of multiple ONUs facing power issues (Mass Power Outage)
                StateEngine.check_mass_power_outage(device_id, db.session)

                if onu_traffic_pending:
                    db.session.flush()
                    traffic_rows = [
                        ONUTrafficMetric(
                            onu_id=onu_obj.id,
                            olt_id=device_id,
                            rx_rate_mbps=snap['rx_rate_mbps'],
                            tx_rate_mbps=snap['tx_rate_mbps'],
                            rx_peak_mbps=snap['rx_peak_mbps'],
                            tx_peak_mbps=snap['tx_peak_mbps'],
                            rx_pps=snap['rx_pps'],
                            tx_pps=snap['tx_pps'],
                            rx_peak_pps=snap['rx_peak_pps'],
                            tx_peak_pps=snap['tx_peak_pps'],
                            rx_bytes=snap['rx_bytes'],
                            tx_bytes=snap['tx_bytes'],
                            rx_delta_bytes=snap['rx_delta_bytes'],
                            tx_delta_bytes=snap['tx_delta_bytes'],
                            created_at=now
                        )
                        for onu_obj, snap in onu_traffic_pending
                        if getattr(onu_obj, 'id', None)
                    ]
                    if traffic_rows:
                        db.session.bulk_save_objects(traffic_rows)

                db.session.commit()
            except Exception as e:
                db.session.rollback()
                logger.error(f"Error saving ONUs for device #{device_id}: {e}", exc_info=True)
            finally:
                db.session.remove()

    @classmethod
    def save_optical(cls, app, device_id: int, optical_list: List[Dict[str, Any]]):
        """Persist optical power levels and append historical records."""
        if not optical_list:
            return

        with app.app_context():
            try:
                # Map ONUs by multiple resilient indexing strategies
                all_pons = OLTPonPort.query.filter_by(olt_id=device_id).all()
                pon_id_to_num = {p.id: p.port_id for p in all_pons}
                onus_by_loc = {}
                onus_by_sn = {}
                q_opt_onus = OLTOnu.query.filter_by(olt_id=device_id)
                if hasattr(OLTOnu, 'is_deleted'):
                    q_opt_onus = q_opt_onus.filter(OLTOnu.is_deleted == False)
                for o in q_opt_onus.all():
                    if o.serial_number:
                        onus_by_sn[o.serial_number.upper()] = o
                    p_num = pon_id_to_num.get(o.pon_port_id)
                    if p_num is None and o.pon_port and o.pon_port.port_id:
                        p_num = o.pon_port.port_id
                    if p_num is None and o.name:
                        m_p = re.search(r'(?:GPON|EPON)0?/(\d+)', o.name, re.I)
                        if m_p:
                            p_num = int(m_p.group(1))
                    if p_num is None:
                        p_num = 1

                    onus_by_loc[(p_num, o.onu_index)] = o
                    onus_by_loc[(str(p_num), str(o.onu_index))] = o
                    try:
                        onus_by_loc[(int(p_num), int(o.onu_index))] = o
                    except Exception:
                        pass

                now = datetime.utcnow()
                records_to_insert = []
                optical_by_pon = defaultdict(list)

                for opt in optical_list:
                    sn = (opt.get('serial_number') or '').strip().upper()
                    onu = onus_by_sn.get(sn) if sn else None

                    p_num = opt.get('pon_port_num') or opt.get('pon_port') or opt.get('pon_id') or 1
                    idx = opt.get('onu_index', 1)

                    if not onu:
                        onu = onus_by_loc.get((p_num, idx)) or onus_by_loc.get((str(p_num), str(idx)))
                    if not onu and str(p_num).isdigit() and str(idx).isdigit():
                        onu = onus_by_loc.get((int(p_num), int(idx)))
                    if not onu and str(p_num).isdigit() and str(idx).isdigit():
                        onu = onus_by_loc.get((int(idx), int(p_num)))
                    if not onu:
                        # Strictly do not create synthetic dummy ONU entities from transient optical sweeps (Rule 17)
                        continue

                    rx = opt.get('rx_power_dbm')
                    tx = opt.get('tx_power_dbm')
                    olt_rx = opt.get('olt_rx_power_dbm')
                    temp = opt.get('temperature')
                    volt = opt.get('voltage')
                    bias = opt.get('bias_current')
                    dist = opt.get('distance_m')

                    eff_pon = (
                        pon_id_to_num.get(onu.pon_port_id) or
                        (onu.pon_port.port_id if (onu.pon_port and onu.pon_port.port_id) else (int(p_num) if str(p_num).isdigit() else 1))
                    )

                    # Ground-truth optical Rx fallback: use OLT SFP receiver measurement if ONT OMCI Rx is null
                    eff_rx = rx if rx is not None else olt_rx

                    prev_rx = onu.rx_power_dbm
                    prev_tx = onu.tx_power_dbm
                    prev_bias = getattr(onu, 'bias_current', None)
                    prev_status = onu.status or 'ONLINE'

                    # Update current state on ONU
                    if eff_rx is not None:
                        onu.rx_power_dbm = eff_rx
                        onu.last_optical_sample_at = now
                        onu.last_seen_at = now
                        optical_by_pon[eff_pon].append(eff_rx)

                        # If optical signal has active communication (> -40.0 dBm) and ONU was OFFLINE/LOS, evaluate recovery
                        if eff_rx > -40.0 and (onu.status or '').upper() in ('OFFLINE', 'LOS', 'DOWN'):
                            StateEngine.evaluate_onu_state(onu, 'ONLINE', db.session, rx_power_dbm=eff_rx)

                        # Calculate baseline, delta dB, and degradation trend
                        if onu.rx_power_baseline_dbm is None:
                            onu.rx_power_baseline_dbm = eff_rx
                            onu.rx_power_delta_db = 0.0
                            onu.rx_power_trend = 'STABLE'
                        else:
                            delta = round(eff_rx - onu.rx_power_baseline_dbm, 2)
                            onu.rx_power_delta_db = delta
                            if delta <= -3.0:
                                onu.rx_power_trend = 'CRITICAL_DROP'
                            elif delta <= -1.0:
                                onu.rx_power_trend = 'DEGRADING'
                            elif delta >= 1.0:
                                onu.rx_power_trend = 'IMPROVING'
                            else:
                                onu.rx_power_trend = 'STABLE'
                    elif (onu.status or '').upper() == 'OFFLINE':
                        onu.rx_power_dbm = None

                    if tx is not None:
                        onu.tx_power_dbm = tx
                    elif (onu.status or '').upper() == 'OFFLINE':
                        onu.tx_power_dbm = None

                    if olt_rx is not None:
                        onu.olt_rx_power_dbm = olt_rx
                    elif (onu.status or '').upper() == 'OFFLINE':
                        onu.olt_rx_power_dbm = None
                    if temp is not None:
                        onu.temperature = temp
                    if volt is not None:
                        onu.voltage = volt
                    if bias is not None:
                        onu.bias_current = bias
                    if dist is not None:
                        onu.distance_m = dist

                    onu.updated_at = now

                    # Batch historical metrics - Deduplicate identical optical metrics per cycle (Defect 128)
                    if eff_rx is not None or olt_rx is not None:
                        rx_delta = abs((prev_rx if prev_rx is not None else 999.0) - (eff_rx if eff_rx is not None else 999.0))
                        tx_delta = abs((prev_tx if prev_tx is not None else 999.0) - (tx if tx is not None else 999.0))
                        bias_delta = abs((prev_bias if prev_bias is not None else 999.0) - (bias if bias is not None else 999.0))
                        is_stale_metric = (rx_delta < 0.1) and (tx_delta < 0.1) and (bias_delta < 0.5) and (prev_status == (onu.status or 'ONLINE'))
                        last_saved = getattr(onu, '_last_optical_saved_at', None)
                        if not is_stale_metric or not last_saved or (now - last_saved).total_seconds() >= 900:
                            sample_time = opt.get('sample_timestamp') or now
                            source_val = opt.get('source') or ('ONT_OMCI' if rx is not None else 'OLT_SFP')
                            quality_val = 'GOOD' if (eff_rx is not None and -28.0 <= eff_rx <= -8.0) else ('DEGRADED' if (eff_rx is not None and -32.0 <= eff_rx < -28.0) else 'CRITICAL')
                            records_to_insert.append(ONUOpticalMetric(
                                onu_id=onu.id,
                                olt_id=device_id,
                                rx_power_dbm=eff_rx if eff_rx is not None else -45.0,
                                tx_power_dbm=tx,
                                olt_rx_power_dbm=olt_rx,
                                temperature=temp,
                                voltage=volt,
                                bias_current=bias,
                                status=onu.status or 'ONLINE',
                                rx_power_delta_db=onu.rx_power_delta_db,
                                source=source_val,
                                quality=quality_val,
                                sample_timestamp=sample_time,
                                created_at=now
                            ))
                            onu._last_optical_saved_at = now

                if records_to_insert:
                    db.session.bulk_save_objects(records_to_insert)

                # Update optical rollups on OLTPonPort
                all_pons = OLTPonPort.query.filter_by(olt_id=device_id).all()
                for p in all_pons:
                    rx_vals = optical_by_pon.get(p.port_id, [])
                    if rx_vals:
                        p.avg_rx_power_dbm = round(sum(rx_vals) / len(rx_vals), 2)
                        p.lowest_rx_power_dbm = min(rx_vals)
                        p.rx_power_dbm = p.avg_rx_power_dbm
                    else:
                        if not p.onus or all(o.status != 'ONLINE' for o in p.onus):
                            p.avg_rx_power_dbm = None
                            p.lowest_rx_power_dbm = None
                            p.rx_power_dbm = None
                    p.updated_at = now

                device = db.session.get(NetworkDevice, device_id)
                if device:
                    device.last_optical_poll = now
                    opt_int = getattr(device, 'optical_interval', 120) or 120
                    device.next_optical_poll = now + timedelta(seconds=opt_int)

                db.session.commit()
            except Exception as e:
                db.session.rollback()
                logger.error(f"Error saving optical metrics for device #{device_id}: {e}", exc_info=True)
            finally:
                db.session.remove()

    @classmethod
    def save_traffic(cls, app, device_id: int, traffic_list: List[Dict[str, Any]]):
        """Update interface throughput rates."""
        if not traffic_list:
            return

        with app.app_context():
            try:
                existing = {i.if_index: i for i in OLTInterface.query.filter_by(olt_id=device_id).all()}
                now = datetime.utcnow()

                for tr in traffic_list:
                    if_idx = tr.get('if_index')
                    if not if_idx:
                        continue

                    iface = existing.get(if_idx)
                    if not iface:
                        iface = OLTInterface(
                            olt_id=device_id,
                            if_index=if_idx,
                            name=tr.get('name', f"Interface {if_idx}"),
                            rx_bytes_sec=tr.get('rx_bytes_sec', 0),
                            tx_bytes_sec=tr.get('tx_bytes_sec', 0),
                            updated_at=now
                        )
                        db.session.add(iface)
                    else:
                        iface.rx_bytes_sec = tr.get('rx_bytes_sec', 0)
                        iface.tx_bytes_sec = tr.get('tx_bytes_sec', 0)
                        iface.updated_at = now

                device = db.session.get(NetworkDevice, device_id)
                if device:
                    device.last_pon_traffic_poll = now
                    pt_int = getattr(device, 'pon_traffic_interval', 60) or 60
                    device.next_pon_traffic_poll = now + timedelta(seconds=pt_int)

                db.session.commit()
            except Exception as e:
                db.session.rollback()
                logger.error(f"Error saving traffic for device #{device_id}: {e}", exc_info=True)
            finally:
                db.session.remove()

    @classmethod
    def save_pon_performance(cls, app, device_id: int, perf_list: List[Dict[str, Any]]) -> int:
        """Persist per-PON speed, utilization, byte/packet mix deltas, and CRC/drop/collision metrics."""
        if not perf_list:
            return 0

        with app.app_context():
            try:
                now = datetime.utcnow()
                now_mono = time.monotonic()
                all_pons = OLTPonPort.query.filter_by(olt_id=device_id).all()
                pon_by_num = {p.port_id: p for p in all_pons if p.port_id}
                pon_by_name = {p.name.upper(): p for p in all_pons if p.name}

                device = db.session.get(NetworkDevice, device_id)
                dtype = (getattr(device, 'device_type', '') or '').lower()
                is_epon = 'epon' in dtype or ('epon' in (getattr(device, 'name', '') or '').lower())
                nom_dn = 1250.0 if is_epon else 2488.0
                nom_up = 1250.0 if is_epon else 1244.0

                rows: List[OLTPonPerfMetric] = []
                for p in perf_list:
                    try:
                        p_idx = int(p.get('pon_index') or 0)
                    except (TypeError, ValueError):
                        p_idx = 0
                    if p_idx <= 0:
                        continue

                    pon_obj = pon_by_num.get(p_idx) or pon_by_name.get(str(p.get('name') or '').upper())
                    port_name = (pon_obj.name if pon_obj else None) or str(p.get('name') or f"{'EPON0' if is_epon else 'GPON0'}/{p_idx}")

                    dn_bytes = int(p.get('down_bytes') if p.get('down_bytes') is not None else (p.get('tx_octets') or p.get('out_octets') or 0))
                    up_bytes = int(p.get('up_bytes') if p.get('up_bytes') is not None else (p.get('rx_octets') or p.get('in_octets') or 0))
                    uc_pkts = int(p.get('unicast_pkts') or 0)
                    bc_pkts = int(p.get('broadcast_pkts') or 0)
                    mc_pkts = int(p.get('multicast_pkts') or 0)
                    crc_cnt = int(p.get('crc_errors') if p.get('crc_errors') is not None else (p.get('error_count') or 0))
                    drop_cnt = int(p.get('drops') if p.get('drops') is not None else (int(p.get('tx_drops') or 0) + int(p.get('rx_drops') or 0)))
                    coll_cnt = int(p.get('collisions') or 0)

                    cache_k = (device_id, p_idx)
                    prev = cls._pon_perf_cache.get(cache_k)

                    def _delta(curr_v: int, key: str) -> int:
                        if prev is None or prev.get(key) is None:
                            return 0
                        return curr_v - prev[key] if curr_v >= prev[key] else 0

                    dn_delta = _delta(dn_bytes, 'down_bytes')
                    up_delta = _delta(up_bytes, 'up_bytes')
                    uc_delta = _delta(uc_pkts, 'uc_pkts')
                    bc_delta = _delta(bc_pkts, 'bc_pkts')
                    mc_delta = _delta(mc_pkts, 'mc_pkts')
                    crc_delta = _delta(crc_cnt, 'crc_cnt')
                    drop_delta = _delta(drop_cnt, 'drop_cnt')
                    coll_delta = _delta(coll_cnt, 'coll_cnt')

                    dn_speed = float(p.get('down_speed_mbps') or 0.0)
                    up_speed = float(p.get('up_speed_mbps') or 0.0)
                    if prev is not None:
                        dt = now_mono - prev['ts']
                        if 1.0 <= dt <= 3600.0:
                            if dn_speed <= 0.0 and dn_delta > 0:
                                dn_speed = round((dn_delta * 8.0) / (dt * 1_000_000.0), 3)
                            if up_speed <= 0.0 and up_delta > 0:
                                up_speed = round((up_delta * 8.0) / (dt * 1_000_000.0), 3)

                    dn_max = max(float(p.get('down_max_mbps') or 0.0), dn_speed)
                    up_max = max(float(p.get('up_max_mbps') or 0.0), up_speed)
                    dn_util = float(p.get('down_util_pct') or 0.0)
                    up_util = float(p.get('up_util_pct') or 0.0)
                    if dn_util <= 0.0 and dn_speed > 0.0:
                        dn_util = min(100.0, round((dn_speed / nom_dn) * 100.0, 2))
                    if up_util <= 0.0 and up_speed > 0.0:
                        up_util = min(100.0, round((up_speed / nom_up) * 100.0, 2))

                    cls._pon_perf_cache[cache_k] = {
                        'ts': now_mono,
                        'down_bytes': dn_bytes,
                        'up_bytes': up_bytes,
                        'uc_pkts': uc_pkts,
                        'bc_pkts': bc_pkts,
                        'mc_pkts': mc_pkts,
                        'crc_cnt': crc_cnt,
                        'drop_cnt': drop_cnt,
                        'coll_cnt': coll_cnt,
                    }

                    rows.append(OLTPonPerfMetric(
                        olt_id=device_id,
                        pon_port_id=pon_obj.id if pon_obj else None,
                        pon_index=p_idx,
                        port_name=port_name[:50],
                        down_speed_mbps=round(dn_speed, 3),
                        up_speed_mbps=round(up_speed, 3),
                        down_max_mbps=round(dn_max, 3),
                        up_max_mbps=round(up_max, 3),
                        down_util_pct=round(dn_util, 2),
                        up_util_pct=round(up_util, 2),
                        down_bytes=dn_bytes,
                        up_bytes=up_bytes,
                        down_delta_bytes=dn_delta,
                        up_delta_bytes=up_delta,
                        unicast_pkts_delta=uc_delta,
                        broadcast_pkts_delta=bc_delta,
                        multicast_pkts_delta=mc_delta,
                        crc_errors_delta=crc_delta,
                        drops_delta=drop_delta,
                        collisions_delta=coll_delta,
                        created_at=now
                    ))

                if rows:
                    db.session.bulk_save_objects(rows)
                    db.session.commit()
                return len(rows)
            except Exception as e:
                db.session.rollback()
                logger.error(f"Error saving PON performance metrics for device #{device_id}: {e}", exc_info=True)
                return 0
            finally:
                db.session.remove()

    @classmethod
    def save_mac_table(cls, app, device_id: int, mac_list: Optional[List[Dict[str, Any]]], is_partial: bool = False, pon_filter: Optional[int] = None):
        """
        Synchronize PON MAC Forwarding Table.
        - Updates active entries with current last_seen_at.
        - Preserves separate distinct entries for identical MAC on different VLANs.
        - Missing entries are retained and marked STALE after 10 minutes.
        - Partial or failed walks do not falsely mark unseen entries as STALE.
        - Permanently removes entries only after 48 hours of inactivity.
        """
        if mac_list is None:
            return

        with app.app_context():
            try:
                now = datetime.utcnow()
                device = db.session.get(NetworkDevice, device_id)
                olt_chassis_mac = getattr(device, 'mac_address', None) if device else None

                all_mac_entries = OLTPonMacEntry.query.filter_by(olt_id=device_id).all()
                existing_macs = {}
                for m in all_mac_entries:
                    m_norm = BaseAdapter.extract_mac_address(m.mac_address)
                    m_clean = m_norm if m_norm else (m.mac_address or '').strip().lower()
                    m_vlan = m.vlan_id if (m.vlan_id is not None and m.vlan_id >= 1) else 1
                    m_pon = m.pon_id or 1
                    # Defect 308: Multi-homed key (mac, vlan, pon) ensures identical MAC across ports is preserved
                    k = (m_clean, m_vlan, m_pon)
                    if k not in existing_macs:
                        existing_macs[k] = m
                    else:
                        # Deduplicate redundant database records with exact same (mac, vlan, pon)
                        older = m if (existing_macs[k].last_seen_at or existing_macs[k].created_at or datetime.min) >= (m.last_seen_at or m.created_at or datetime.min) else existing_macs[k]
                        newer = existing_macs[k] if older is m else m
                        existing_macs[k] = newer
                        db.session.delete(older)

                # Pre-fetch PON ports and ONUs for relationship linkage
                pon_map = {p.port_id: p.id for p in OLTPonPort.query.filter_by(olt_id=device_id).all()}
                onu_map = {}
                onu_mac_map = {}
                q_mac_onus = OLTOnu.query.filter_by(olt_id=device_id)
                if hasattr(OLTOnu, 'is_deleted'):
                    q_mac_onus = q_mac_onus.filter(OLTOnu.is_deleted == False)
                all_olt_onus = q_mac_onus.all()
                for o in all_olt_onus:
                    p_num = o.pon_port.port_id if o.pon_port and o.pon_port.port_id else None
                    if p_num is None and o.name:
                        m_p = re.search(r'(?:GPON|EPON)0?/(\d+)', o.name, re.I)
                        if m_p:
                            p_num = int(m_p.group(1))
                    if p_num is not None and o.onu_index is not None:
                        onu_map[(p_num, o.onu_index)] = o
                        onu_map[(str(p_num), str(o.onu_index))] = o
                    if o.mac_address:
                        m_clean = o.mac_address.strip().lower()
                        onu_mac_map[m_clean] = o
                        onu_mac_map[m_clean.replace(':', '').replace('-', '').replace('.', '')] = o

                # Pre-clean existing corrupted entries (multicast, broadcast, chassis MAC, or invalid PON port)
                for key, entry in list(existing_macs.items()):
                    mac_str = key[0]
                    if not BaseAdapter.is_valid_subscriber_mac(mac_str, olt_chassis_mac) or (entry.pon_id and pon_map and entry.pon_id not in pon_map):
                        db.session.delete(entry)
                        existing_macs.pop(key, None)

                # Reset corrupted MAC addresses on ONUs that match chassis MAC or invalid format
                for o in all_olt_onus:
                    if o.mac_address and not BaseAdapter.is_valid_subscriber_mac(o.mac_address, olt_chassis_mac):
                        o.mac_address = None

                seen_entries = set()
                new_mac_entries = []

                for m_data in mac_list:
                    m_extr = BaseAdapter.extract_mac_address(m_data.get('mac_address'))
                    mac_raw = m_extr if m_extr else (m_data.get('mac_address') or '').strip().lower()
                    if not mac_raw:
                        continue

                    # Strict filter: Must be a genuine unicast subscriber device MAC
                    if not BaseAdapter.is_valid_subscriber_mac(mac_raw, olt_chassis_mac):
                        continue

                    raw_p = m_data.get('pon_id')
                    p_val = int(raw_p) if (raw_p is not None and str(raw_p).isdigit()) else None

                    # If p_val is missing or invalid, attempt to resolve from known ONU MAC
                    cand_onu = onu_mac_map.get(mac_raw) or onu_mac_map.get(mac_raw.replace(':', ''))
                    if (p_val is None or (pon_map and p_val not in pon_map)) and cand_onu:
                        if cand_onu.pon_port and cand_onu.pon_port.port_id in pon_map:
                            p_val = cand_onu.pon_port.port_id

                    if p_val is None or (pon_map and p_val not in pon_map):
                        # Drop entries with missing or non-PON port IDs (e.g. GE/XGE uplink ports)
                        continue

                    raw_o = m_data.get('onu_index')
                    o_idx = int(raw_o) if (raw_o is not None and str(raw_o).isdigit() and 1 <= int(raw_o) <= 128) else None

                    onu_target = None
                    if o_idx is not None:
                        onu_target = onu_map.get((p_val, o_idx)) or onu_map.get((str(p_val), str(o_idx)))
                    if not onu_target and cand_onu:
                        onu_target = cand_onu
                        if o_idx is None and cand_onu.onu_index:
                            o_idx = cand_onu.onu_index

                    raw_v = m_data.get('vlan_id')
                    vlan_val = int(raw_v) if (raw_v is not None and str(raw_v).isdigit()) else 1
                    if vlan_val < 1: vlan_val = 1

                    entry_key = (mac_raw, vlan_val, p_val)
                    seen_entries.add(entry_key)

                    raw_g = m_data.get('gemport_index')
                    gem_idx = int(raw_g) if (raw_g is not None and str(raw_g).isdigit()) else 1
                    if gem_idx < 1: gem_idx = 1

                    raw_gid = m_data.get('gemport_id')
                    gem_id_val = int(raw_gid) if (raw_gid is not None and str(raw_gid).isdigit()) else None

                    pon_port_id = pon_map.get(p_val)
                    onu_id = onu_target.id if onu_target else None

                    # Backfill learned subscriber MAC address on ONU for both GPON and EPON devices
                    if onu_target and mac_raw and not onu_target.mac_address:
                        onu_target.mac_address = mac_raw

                    mac_entry = existing_macs.get(entry_key)
                    if not mac_entry:
                        mac_entry = OLTPonMacEntry(
                            olt_id=device_id,
                            pon_port_id=pon_port_id,
                            onu_id=onu_id,
                            vlan_id=vlan_val,
                            mac_address=mac_raw,
                            mac_type=m_data.get('mac_type', 'Dynamic') or 'Dynamic',
                            pon_id=p_val,
                            onu_index=o_idx,
                            interface_index=m_data.get('interface_index', p_val) or p_val,
                            status='ACTIVE',
                            gemport_index=gem_idx,
                            gemport_id=gem_id_val,
                            first_seen_at=now,
                            last_seen_at=now,
                            last_seen=now,
                            created_at=now,
                            updated_at=now
                        )
                        new_mac_entries.append(mac_entry)
                        existing_macs[entry_key] = mac_entry
                    else:
                        # If recovering from STALE / offline, resolve active offline log
                        if (mac_entry.status or '').upper() == 'STALE':
                            off_log = OLTMacOfflineLog.query.filter_by(
                                olt_id=device_id,
                                mac_address=mac_raw,
                                vlan_id=vlan_val,
                                status='offline'
                            ).first()
                            if not off_log:
                                off_log = OLTMacOfflineLog.query.filter_by(
                                    olt_id=device_id,
                                    mac_address=mac_raw,
                                    status='offline'
                                ).first()
                            if off_log:
                                off_log.status = 'resolved'
                                off_log.restored_at = now
                                off_log.duration_seconds = max(0, int((now - off_log.offline_at).total_seconds()))

                        mac_entry.pon_port_id = pon_port_id
                        mac_entry.onu_id = onu_id
                        mac_entry.vlan_id = vlan_val
                        mac_entry.pon_id = p_val
                        mac_entry.onu_index = o_idx
                        mac_entry.mac_type = m_data.get('mac_type', mac_entry.mac_type) or 'Dynamic'
                        mac_entry.gemport_index = gem_idx
                        mac_entry.gemport_id = gem_id_val
                        mac_entry.status = 'ACTIVE'
                        mac_entry.last_seen_at = now
                        mac_entry.last_seen = now
                        mac_entry.updated_at = now

                # Defect 306: Batch insert newly discovered MAC entries
                if new_mac_entries:
                    db.session.add_all(new_mac_entries)

                # Mark missing entries as STALE; open OLTMacOfflineLog if transitioning from ACTIVE
                # Partial or failed walks do not falsely mark unseen entries as STALE
                purge_cutoff = now - timedelta(hours=48)
                new_offline_logs = []

                if not is_partial:
                    for entry_key, entry in existing_macs.items():
                        if pon_filter is not None and entry.pon_id is not None and entry.pon_id != pon_filter:
                            continue
                        if entry_key not in seen_entries:
                            last_seen = entry.last_seen_at or entry.last_seen
                            if last_seen and last_seen < purge_cutoff:
                                db.session.delete(entry)
                            else:
                                if (entry.status or '').upper() == 'ACTIVE':
                                    entry.status = 'STALE'
                                    # Open historical offline log for MAC/VLAN
                                    off_log = OLTMacOfflineLog.query.filter_by(
                                        olt_id=device_id,
                                        mac_address=entry.mac_address,
                                        vlan_id=entry.vlan_id,
                                        status='offline'
                                    ).first()
                                    if not off_log:
                                        cust_id = None
                                        if entry.onu_id:
                                            cand_o = onu_map.get((entry.pon_id, entry.onu_index)) if entry.pon_id and entry.onu_index else None
                                            if cand_o:
                                                cust_id = getattr(cand_o, 'customer_id', None)
                                            elif getattr(entry, 'onu', None):
                                                cust_id = getattr(entry.onu, 'customer_id', None)

                                        new_off = OLTMacOfflineLog(
                                            olt_id=device_id,
                                            pon_port_id=entry.pon_port_id,
                                            onu_id=entry.onu_id,
                                            customer_id=cust_id,
                                            mac_address=entry.mac_address,
                                            vlan_id=entry.vlan_id,
                                            pon_id=entry.pon_id,
                                            onu_index=entry.onu_index,
                                            status='offline',
                                            offline_at=now,
                                            reason='Disappeared from PON MAC forwarding CAM table'
                                        )
                                        new_offline_logs.append(new_off)
                                else:
                                    entry.status = 'STALE'

                # Defect 306: Batch insert offline log records
                if new_offline_logs:
                    db.session.add_all(new_offline_logs)

                db.session.commit()
            except Exception as e:
                db.session.rollback()
                logger.error(f"Error saving MAC table for device #{device_id}: {e}", exc_info=True)
            finally:
                db.session.remove()

    persist_mac_table = save_mac_table
