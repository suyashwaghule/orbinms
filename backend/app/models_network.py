from app import db
from datetime import datetime, timezone, timedelta
from typing import Optional
import json
import re
from .crypto_utils import encrypt_credential, decrypt_credential
from .utils_network import parse_host_and_port, format_host_and_port

def to_utc_naive(dt):
    """Normalize a datetime to naive UTC to prevent offset-naive vs offset-aware TypeError."""
    if not dt:
        return None
    if isinstance(dt, str):
        try:
            from dateutil import parser
            dt = parser.parse(dt)
        except Exception:
            return None
    if getattr(dt, 'tzinfo', None) is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt

def safe_isoformat(dt):
    """Safely format a datetime or string to ISO string in IST (Rule 8)."""
    if not dt:
        return None
    try:
        from app.utils_time import format_iso_ist
        return format_iso_ist(dt)
    except Exception:
        if isinstance(dt, str):
            return dt
        if hasattr(dt, 'isoformat'):
            return dt.isoformat()
        return str(dt)

def safe_round(val, ndigits=2):
    """Safely round numeric or numeric string, returning None on failure."""
    if val is None:
        return None
    try:
        return round(float(val), ndigits)
    except (ValueError, TypeError):
        return None

def safe_float(val, default=0.0):
    """Safely convert to float, returning default on failure."""
    if val is None:
        return default
    try:
        return float(val)
    except (ValueError, TypeError):
        return default

def safe_int(val, default=0):
    """Safely convert to int, returning default on failure."""
    if val is None:
        return default
    try:
        return int(val)
    except (ValueError, TypeError):
        return default

class BaseModel(db.Model):
    __abstract__ = True

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        for k, v in kwargs.items():
            setattr(self, k, v)

class NetworkDevice(BaseModel):
    __tablename__ = 'network_devices'
    __table_args__ = (
        db.Index(
            'uq_netdev_active_tenant_endpoint',
            'tenant_id', 'ip_address', 'snmp_port', 'management_port',
            unique=True,
            sqlite_where=db.text('is_deleted = 0'),
            postgresql_where=db.text('is_deleted = false'),
        ),
        db.Index('idx_netdev_type_status', 'device_type', 'status'),
        {'extend_existing': True}
    )

    def __init__(self, **kwargs):
        if 'ip_address' in kwargs and kwargs['ip_address']:
            host, parsed_port = parse_host_and_port(kwargs['ip_address'])
            kwargs['ip_address'] = host
            if parsed_port:
                if 'management_port' not in kwargs or kwargs.get('management_port') in (22, 80, None):
                    kwargs['management_port'] = parsed_port
                if 'snmp_port' not in kwargs or kwargs.get('snmp_port') is None:
                    kwargs['snmp_port'] = parsed_port
        super().__init__(**kwargs)

    id = db.Column(db.Integer, primary_key=True)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    name = db.Column(db.String(100), nullable=False)
    vendor = db.Column(db.String(50), nullable=True)
    model = db.Column(db.String(50), nullable=True)
    serial_number = db.Column(db.String(100))
    ip_address = db.Column(db.String(50), nullable=False, index=True)
    management_port = db.Column(db.Integer, nullable=True, default=None)
    location = db.Column(db.String(100))
    site = db.Column(db.String(100))
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    description = db.Column(db.Text)
    parent_device_id = db.Column(db.Integer, db.ForeignKey('network_devices.id'), nullable=True, index=True)
    device_type = db.Column(db.String(50), default='olt') # olt, switch, router, server
    device_category = db.Column(db.String(40), nullable=True, index=True) # olt, switch, router, firewall, wireless, power, server, other
    role = db.Column(db.String(100)) # Switch role (Core, Distribution, Access) or Server role (RADIUS, DNS, Web, DB, etc.)
    total_ports = db.Column(db.Integer, default=24) # for switches
    os_platform = db.Column(db.String(100)) # for servers / switches
    cpu_specs = db.Column(db.String(100)) # for servers
    ram_specs = db.Column(db.String(100)) # for servers
    disk_specs = db.Column(db.String(100)) # for servers
    
    # SNMP Configuration
    snmp_version = db.Column(db.String(10), default='v2c') # v1, v2c, v3
    _snmp_community = db.Column('snmp_community', db.String(500), default=lambda: encrypt_credential('public'))
    _snmp_rw_community = db.Column('snmp_rw_community', db.String(500), nullable=True)
    snmp_port = db.Column(db.Integer, default=161)

    def _get_snmp_community(self):
        val = getattr(self, '_snmp_community', None)
        return decrypt_credential(val) if val else 'public'

    def _set_snmp_community(self, val):
        self._snmp_community = encrypt_credential(val or 'public')

    snmp_community = db.synonym('_snmp_community', descriptor=property(_get_snmp_community, _set_snmp_community))

    def _get_snmp_rw_community(self):
        val = getattr(self, '_snmp_rw_community', None)
        return decrypt_credential(val) if val else ''

    def _set_snmp_rw_community(self, val):
        self._snmp_rw_community = encrypt_credential(val) if val else None

    snmp_rw_community = db.synonym('_snmp_rw_community', descriptor=property(_get_snmp_rw_community, _set_snmp_rw_community))
    
    # Monitoring controls
    is_monitored = db.Column(db.Boolean, default=True, nullable=False)
    is_deleted = db.Column(db.Boolean, default=False, nullable=False)
    deleted_at = db.Column(db.DateTime, nullable=True)
    monitoring_interval = db.Column(db.Integer, default=60) # in seconds
    maintenance_mode = db.Column(db.Boolean, default=False, nullable=False)
    discovery_protocol = db.Column(db.String(20), default='SNMP') # SNMP, Telnet, CLI, NETCONF
    ssh_port = db.Column(db.Integer, default=22, nullable=True)
    telnet_port = db.Column(db.Integer, default=23, nullable=True)
    ssh_username = db.Column(db.String(100), default='admin', nullable=True)
    _ssh_password = db.Column('ssh_password', db.String(500), nullable=True)
    _ssh_enable_password = db.Column('ssh_enable_password', db.String(500), nullable=True)
    write_privilege_enabled = db.Column(db.Boolean, default=False, nullable=False)

    def _get_ssh_password(self):
        val = getattr(self, '_ssh_password', None)
        return decrypt_credential(val) if val else ''

    def _set_ssh_password(self, val):
        self._ssh_password = encrypt_credential(val) if val else None

    ssh_password = db.synonym('_ssh_password', descriptor=property(_get_ssh_password, _set_ssh_password))

    def _get_ssh_enable_password(self):
        val = getattr(self, '_ssh_enable_password', None)
        return decrypt_credential(val) if val else ''

    def _set_ssh_enable_password(self, val):
        self._ssh_enable_password = encrypt_credential(val) if val else None

    ssh_enable_password = db.synonym('_ssh_enable_password', descriptor=property(_get_ssh_enable_password, _set_ssh_enable_password))
    maintenance_reason = db.Column(db.String(255))
    maintenance_started_at = db.Column(db.DateTime)
    maintenance_expected_end = db.Column(db.DateTime)
    tags = db.Column(db.String(255), default='')
    notes = db.Column(db.Text)
    
    # Configuration Revision & Hardware Geolocation (Defects 330, 334, 348, 351, 354)
    config_revision = db.Column(db.String(100), nullable=True)
    config_hash = db.Column(db.String(128), nullable=True)
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    snmp_engine_boots = db.Column(db.Integer, default=0)
    snmp_engine_time = db.Column(db.Integer, default=0)
    admin_contact = db.Column(db.String(100), nullable=True)
    escalation_team = db.Column(db.String(100), nullable=True)
    silenced_until = db.Column(db.DateTime, nullable=True)
    silenced_reason = db.Column(db.String(255), nullable=True)
    silenced_by = db.Column(db.String(100), nullable=True)
    version_id = db.Column(db.Integer, default=1)
    
    # Multi-tier monitoring intervals (seconds)
    ping_interval = db.Column(db.Integer, default=15)
    snmp_health_interval = db.Column(db.Integer, default=15)
    health_interval = db.Column(db.Integer, default=15) # legacy alias
    telemetry_interval = db.Column(db.Integer, default=30)
    interface_interval = db.Column(db.Integer, default=60)
    onu_status_interval = db.Column(db.Integer, default=60)
    pon_interval = db.Column(db.Integer, default=60)
    pon_traffic_interval = db.Column(db.Integer, default=60)
    optical_interval = db.Column(db.Integer, default=120)
    discovery_interval = db.Column(db.Integer, default=1800)

    # Next scheduled execution timestamps (UTC)
    next_ping_poll = db.Column(db.DateTime, index=True)
    next_snmp_health_poll = db.Column(db.DateTime, index=True)
    next_health_poll = db.Column(db.DateTime, index=True) # legacy alias
    next_telemetry_poll = db.Column(db.DateTime)
    next_interface_poll = db.Column(db.DateTime)
    next_onu_status_poll = db.Column(db.DateTime)
    next_onu_poll = db.Column(db.DateTime) # legacy alias
    next_pon_poll = db.Column(db.DateTime)
    next_pon_traffic_poll = db.Column(db.DateTime)
    next_optical_poll = db.Column(db.DateTime)
    next_discovery_poll = db.Column(db.DateTime)

    # Last successful execution timestamps
    last_ping_poll = db.Column(db.DateTime)
    last_snmp_health_poll = db.Column(db.DateTime)
    last_health_poll = db.Column(db.DateTime) # legacy alias
    last_telemetry_poll = db.Column(db.DateTime)
    last_interface_poll = db.Column(db.DateTime)
    last_onu_status_poll = db.Column(db.DateTime)
    last_onu_poll = db.Column(db.DateTime) # legacy alias
    last_pon_poll = db.Column(db.DateTime)
    last_pon_traffic_poll = db.Column(db.DateTime)
    last_optical_poll = db.Column(db.DateTime)
    last_discovery_poll = db.Column(db.DateTime)
    monitoring_state = db.Column(db.Text, default='{}')

    # Status & Counters
    status = db.Column(db.String(30), default='ONLINE') # ONLINE, OFFLINE, DEGRADED, SNMP_UNAVAILABLE, PING_UNAVAILABLE, MAINTENANCE, DISABLED, UNKNOWN
    consecutive_failures = db.Column(db.Integer, default=0)
    consecutive_successes = db.Column(db.Integer, default=0)
    uptime_days = db.Column(db.Integer, default=0)
    uptime_seconds = db.Column(db.Integer, default=0)
    last_polled_at = db.Column(db.DateTime)
    last_online_at = db.Column(db.DateTime)
    last_offline_at = db.Column(db.DateTime)
    last_response_time_ms = db.Column(db.Float, default=0.0)
    last_packet_loss = db.Column(db.Float, default=0.0)
    
    # Live Health & Telemetry Metrics
    cpu_usage = db.Column(db.Float, default=0.0)
    memory_usage = db.Column(db.Float, default=0.0)
    temperature = db.Column(db.Float, default=0.0)
    total_pon_ports = db.Column(db.Integer, default=0)
    total_onus = db.Column(db.Integer, default=0)
    online_onus = db.Column(db.Integer, default=0)
    offline_onus = db.Column(db.Integer, default=0)
    los_onus = db.Column(db.Integer, default=0)
    active_alarms_count = db.Column(db.Integer, default=0)
    capabilities_json = db.Column(db.Text, default='{}')
    last_discovery_at = db.Column(db.DateTime)
    last_success_at = db.Column(db.DateTime)
    poll_status = db.Column(db.String(30), default='SUCCESS') # SUCCESS, FAILED, TIMEOUT, STALE, UNSUPPORTED
    last_poll_status_message = db.Column(db.String(255), nullable=True)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Relationships
    credentials = db.relationship('OLTCredential', backref='olt', cascade='all, delete-orphan', uselist=False, lazy=True)
    health_metrics = db.relationship('OLTHealthMetric', backref='olt', cascade='all, delete-orphan', lazy=True)
    pon_ports = db.relationship('OLTPonPort', backref='olt', cascade='all, delete-orphan', order_by='OLTPonPort.port_id.asc()', lazy=True)
    onus = db.relationship('OLTOnu', backref='olt', cascade='all, delete-orphan', lazy=True)
    interfaces = db.relationship('OLTInterface', backref='olt', cascade='all, delete-orphan', lazy=True)
    alarms = db.relationship('OLTAlarm', foreign_keys='OLTAlarm.olt_id', backref='olt', cascade='all, delete-orphan', lazy=True)
    events = db.relationship('OLTEvent', backref='olt', cascade='all, delete-orphan', lazy=True)
    downtime_logs = db.relationship('OLTDowntimeLog', backref='olt', cascade='all, delete-orphan', lazy=True)
    onu_downtime_logs = db.relationship('ONUDowntimeLog', backref='olt', cascade='all, delete-orphan', lazy=True)
    interface_states = db.relationship('DeviceInterfaceState', backref='device', cascade='all, delete-orphan', lazy=True)
    metric_history = db.relationship('DeviceMetricHistory', backref='device', cascade='all, delete-orphan', lazy=True)
    mac_entries = db.relationship('OLTPonMacEntry', backref='olt', cascade='all, delete-orphan', lazy=True)
    mac_offline_logs = db.relationship('OLTMacOfflineLog', backref='olt', cascade='all, delete-orphan', lazy=True)

    @property
    def packet_loss(self):
        return getattr(self, 'last_packet_loss', 0.0) or 0.0

    @packet_loss.setter
    def packet_loss(self, val):
        self.last_packet_loss = float(val or 0.0)

    @property
    def capabilities(self):
        try:
            return json.loads(self.capabilities_json) if self.capabilities_json else {}
        except Exception:
            return {}

    @capabilities.setter
    def capabilities(self, val):
        self.capabilities_json = json.dumps(val or {})

    @property
    def hardware_version(self):
        return (self.capabilities or {}).get('hardware_version') or ''

    @hardware_version.setter
    def hardware_version(self, val):
        caps = dict(self.capabilities or {})
        caps['hardware_version'] = str(val or '')
        self.capabilities = caps

    @property
    def firmware_version(self):
        return (self.capabilities or {}).get('firmware_version') or ''

    @firmware_version.setter
    def firmware_version(self, val):
        caps = dict(self.capabilities or {})
        caps['firmware_version'] = str(val or '')
        self.capabilities = caps

    @property
    def mac_address(self):
        return (self.capabilities or {}).get('mac_address') or ''

    @mac_address.setter
    def mac_address(self, val):
        caps = dict(self.capabilities or {})
        caps['mac_address'] = str(val or '')
        self.capabilities = caps

    @property
    def sys_name(self):
        return (self.capabilities or {}).get('sys_name') or ''

    @sys_name.setter
    def sys_name(self, val):
        caps = dict(self.capabilities or {})
        caps['sys_name'] = str(val or '')
        self.capabilities = caps

    @property
    def running_time(self):
        return (self.capabilities or {}).get('running_time') or ''

    @running_time.setter
    def running_time(self, val):
        caps = dict(self.capabilities or {})
        caps['running_time'] = str(val or '')
        self.capabilities = caps

    @property
    def power1_status(self):
        return (self.capabilities or {}).get('power1_status', 1)

    @power1_status.setter
    def power1_status(self, val):
        caps = dict(self.capabilities or {})
        caps['power1_status'] = int(val) if val is not None else 1
        self.capabilities = caps

    @property
    def power2_status(self):
        return (self.capabilities or {}).get('power2_status', 0)

    @power2_status.setter
    def power2_status(self, val):
        caps = dict(self.capabilities or {})
        caps['power2_status'] = int(val) if val is not None else 0
        self.capabilities = caps

    @property
    def device_model(self):
        return (self.capabilities or {}).get('device_model') or self.model or ''

    @device_model.setter
    def device_model(self, val):
        caps = dict(self.capabilities or {})
        caps['device_model'] = str(val or '')
        self.capabilities = caps

    @property
    def display_ip(self):
        snmp_p = getattr(self, 'snmp_port', 161) or 161
        if snmp_p != 161:
            return f"{self.ip_address}:{snmp_p}"
        return self.ip_address or ''

    @property
    def web_gui_port(self):
        port = getattr(self, 'management_port', None)
        if port in (22, 80, 443, None):
            return None
        return port

    @property
    def web_gui_url(self):
        port = getattr(self, 'management_port', None)
        if not port or port in (80, 443, 22):
            return f"https://{self.ip_address}/action/login.html"
        else:
            return f"https://{self.ip_address}:{port}/action/login.html"

    @property
    def last_seen(self):
        return self.last_online_at or self.last_polled_at or getattr(self, 'updated_at', None)

    @property
    def last_seen_at(self):
        return self.last_seen

    @property
    def is_stale(self):
        last = to_utc_naive(self.last_polled_at)
        if not last:
            return True
        expected = (getattr(self, 'health_interval', 15) or 15) * 2
        return (datetime.utcnow() - last).total_seconds() > expected

    @property
    def data_age_seconds(self):
        last = to_utc_naive(self.last_polled_at)
        if not last:
            return None
        return max(0, int((datetime.utcnow() - last).total_seconds()))

    @property
    def is_silenced(self):
        if not self.silenced_until:
            return False
        return datetime.utcnow() < to_utc_naive(self.silenced_until)

    @property
    def uptime_formatted(self):
        # Prioritize official vendor running time (e.g. "1 Days 14 Hours 0 Minutes 51 Seconds")
        rt = (self.capabilities or {}).get('running_time')
        if rt and ('Days' in str(rt) or 'Hours' in str(rt)):
            m = re.search(r'(\d+)\s*Days?\s*(\d+)\s*Hours?\s*(\d+)\s*Minutes?', str(rt), re.I)
            if m:
                return f"{m.group(1)}d {m.group(2)}h {m.group(3)}m"
            return str(rt)
        sec = getattr(self, 'uptime_seconds', 0) or 0
        if not sec and getattr(self, 'uptime_days', 0):
            sec = self.uptime_days * 86400
        if not sec:
            return '0s'
        days = sec // 86400
        hours = (sec % 86400) // 3600
        minutes = (sec % 3600) // 60
        secs = sec % 60
        if days > 0:
            return f"{days}d {hours}h {minutes}m"
        elif hours > 0:
            return f"{hours}h {minutes}m {secs}s"
        elif minutes > 0:
            return f"{minutes}m {secs}s"
        return f"{secs}s"

    def get_schedules_dict(self):
        now = datetime.utcnow()
        def _calc_sched(last_dt, next_dt, interval_sec):
            last_naive = to_utc_naive(last_dt)
            next_naive = to_utc_naive(next_dt)
            if not next_naive and last_naive:
                next_naive = last_naive + timedelta(seconds=interval_sec)
                next_dt = next_naive
            elif not next_naive and not last_naive:
                created = to_utc_naive(getattr(self, 'created_at', None)) or now
                next_naive = created + timedelta(seconds=interval_sec)
                next_dt = next_naive
            last_ago = max(0, int((now - last_naive).total_seconds())) if last_naive else None
            next_in = max(0, int((next_naive - now).total_seconds())) if next_naive else None
            return {
                'interval': interval_sec,
                'last_success': safe_isoformat(last_dt),
                'last_success_ago_seconds': last_ago,
                'next_poll': safe_isoformat(next_dt),
                'next_poll_in_seconds': next_in,
                'is_overdue': next_in == 0 and next_naive is not None and (now - next_naive).total_seconds() > 5
            }

        ping_int = getattr(self, 'ping_interval', 15) or 15
        snmp_int = getattr(self, 'snmp_health_interval', 15) or 15
        t_int = getattr(self, 'telemetry_interval', 30) or 30
        i_int = getattr(self, 'interface_interval', 60) or 60
        o_int = getattr(self, 'onu_status_interval', 60) or 60
        p_int = getattr(self, 'pon_interval', 60) or 60
        pt_int = getattr(self, 'pon_traffic_interval', 60) or 60
        opt_int = getattr(self, 'optical_interval', 120) or 120

        res = {
            'ping': _calc_sched(self.last_ping_poll or self.last_polled_at, self.next_ping_poll, ping_int),
            'snmp': _calc_sched(self.last_snmp_health_poll or self.last_polled_at, self.next_snmp_health_poll, snmp_int),
            'telemetry': _calc_sched(self.last_telemetry_poll, self.next_telemetry_poll, t_int),
            'interfaces': _calc_sched(self.last_interface_poll, self.next_interface_poll, i_int)
        }
        if self.device_type in ('olt', 'epon_olt', 'gpon_olt'):
            res['onu_status'] = _calc_sched(self.last_onu_status_poll or self.last_onu_poll, self.next_onu_status_poll or self.next_onu_poll, o_int)
            res['pon_status'] = _calc_sched(self.last_pon_poll, self.next_pon_poll, p_int)
            res['pon_traffic'] = _calc_sched(self.last_pon_traffic_poll, self.next_pon_traffic_poll, pt_int)
            res['optical'] = _calc_sched(self.last_optical_poll, self.next_optical_poll, opt_int)
        return res

    def get_monitoring_profile(self):
        """Summarize configured telemetry transport and write capability without exposing secrets."""
        proto = str(getattr(self, 'discovery_protocol', None) or 'SNMP').strip().upper()
        is_icmp_only = proto == 'ICMP'
        cred = getattr(self, 'credentials', None)
        snmp_ver = str((getattr(cred, 'snmp_version', None) if cred else None) or getattr(self, 'snmp_version', 'v2c') or 'v2c').strip().lower()
        if snmp_ver not in ('v1', 'v2c', 'v3'):
            snmp_ver = 'v2c'
        has_rw_comm = bool((getattr(cred, 'rw_community', None) if cred else None) or getattr(self, 'snmp_rw_community', ''))
        write_enabled = bool(getattr(self, 'write_privilege_enabled', False))
        has_ssh_pwd = bool(getattr(self, 'ssh_password', ''))
        snmp_rw_enabled = bool((not is_icmp_only) and write_enabled and (has_rw_comm or snmp_ver == 'v3'))
        ssh_cli_enabled = bool(write_enabled and has_ssh_pwd)

        if is_icmp_only:
            mode = 'icmp_only'
            method_label = 'Ping Only'
        elif ssh_cli_enabled:
            mode = 'snmp_cli'
            method_label = f'SNMP{snmp_ver}'
        elif snmp_rw_enabled:
            mode = 'snmp_rw'
            method_label = f'SNMP{snmp_ver}'
        else:
            mode = 'snmp_ro'
            method_label = f'SNMP{snmp_ver}'

        if is_icmp_only:
            access_level = 'icmp_only'
            access_label = 'Ping Only'
        elif snmp_rw_enabled and ssh_cli_enabled:
            access_level = 'snmp_rw_and_ssh'
            access_label = 'SNMP Write + SSH'
        elif ssh_cli_enabled:
            access_level = 'ssh_cli'
            access_label = 'SSH CLI'
        elif snmp_rw_enabled:
            access_level = 'snmp_rw'
            access_label = 'SNMP Write'
        else:
            access_level = 'read_only'
            access_label = 'Read-Only'

        return {
            'mode': mode,
            'method': 'icmp_only' if is_icmp_only else f'snmp_{snmp_ver}',
            'method_label': method_label,
            'discovery_protocol': proto,
            'access_level': access_level,
            'access_label': access_label,
            'is_read_only': not (snmp_rw_enabled or ssh_cli_enabled),
            'capabilities': {
                'icmp': True,
                'snmp_ro': not is_icmp_only,
                'snmp_rw': snmp_rw_enabled,
                'ssh_cli': ssh_cli_enabled,
                'ssh_configured': has_ssh_pwd,
            },
        }

    def to_dict(self, include_sensitive=False):
        now = datetime.utcnow()
        ping_int = getattr(self, 'ping_interval', 15) or 15
        telem_int = getattr(self, 'telemetry_interval', 30) or 30

        # Calculate robust fallback poll timestamps if unpopulated
        fallback_next_ping = self.next_ping_poll
        if not fallback_next_ping:
            if self.last_ping_poll:
                fallback_next_ping = self.last_ping_poll + timedelta(seconds=ping_int)
            elif self.last_polled_at:
                fallback_next_ping = self.last_polled_at + timedelta(seconds=ping_int)
            elif self.created_at:
                fallback_next_ping = self.created_at + timedelta(seconds=ping_int)
            else:
                fallback_next_ping = now + timedelta(seconds=ping_int)

        fallback_next_health = self.next_health_poll
        if not fallback_next_health:
            if self.last_health_poll:
                fallback_next_health = self.last_health_poll + timedelta(seconds=telem_int)
            elif self.last_polled_at:
                fallback_next_health = self.last_polled_at + timedelta(seconds=telem_int)
            elif self.created_at:
                fallback_next_health = self.created_at + timedelta(seconds=telem_int)
            else:
                fallback_next_health = now + timedelta(seconds=telem_int)

        caps = self.capabilities if isinstance(self.capabilities, dict) else {}
        try:
            from app.monitoring.v2.vendors.profiles import get_device_support_status
            support_info = get_device_support_status(
                vendor=self.vendor,
                device_type=self.device_type,
                device_category=getattr(self, 'device_category', None),
                sys_object_id=caps.get('sys_object_id'),
            )
        except Exception:
            support_info = {'support_tier': 'beta', 'support_label': 'Beta'}

        walk_submitted = bool(caps.get('walk_submitted', False))
        if not walk_submitted and self.id:
            try:
                walk_submitted = OltSnmpWalkSubmission.query.filter_by(olt_id=self.id).first() is not None
            except Exception:
                walk_submitted = False

        mon_profile = self.get_monitoring_profile()

        return {
            'id': self.id,
            'name': self.name,
            'vendor': self.vendor or '',
            'model': self.model or '',
            'support_tier': support_info['support_tier'],
            'support_label': support_info['support_label'],
            'walk_submitted': walk_submitted,
            'serial_number': getattr(self, 'serial_number', '') or (self.capabilities or {}).get('serial_number') or '',
            'hardware_version': self.hardware_version,
            'firmware_version': self.firmware_version,
            'mac_address': self.mac_address,
            'sys_name': self.sys_name,
            'running_time': self.running_time,
            'power1_status': self.power1_status,
            'power2_status': self.power2_status,
            'device_model': self.device_model,
            'ip_address': self.ip_address,
            'display_ip': self.display_ip,
            'management_port': getattr(self, 'management_port', None),
            'web_gui_port': self.web_gui_port,
            'web_gui_url': self.web_gui_url,
            'location': self.location or '',
            'site': getattr(self, 'site', '') or '',
            'description': getattr(self, 'description', '') or '',
            'device_type': self.device_type,
            'device_category': getattr(self, 'device_category', None) or (self.device_type or 'olt'),
            'role': getattr(self, 'role', '') or '',
            'total_ports': getattr(self, 'total_ports', 24) or 24,
            'os_platform': getattr(self, 'os_platform', '') or '',
            'cpu_specs': getattr(self, 'cpu_specs', '') or '',
            'ram_specs': getattr(self, 'ram_specs', '') or '',
            'disk_specs': getattr(self, 'disk_specs', '') or '',
            'snmp_version': (getattr(self.credentials, 'snmp_version', None) if getattr(self, 'credentials', None) else None) or getattr(self, 'snmp_version', 'v2c') or 'v2c',
            'snmp_community': '••••••••' if not include_sensitive else ((getattr(self.credentials, 'community', None) if getattr(self, 'credentials', None) else None) or getattr(self, 'snmp_community', 'public')),
            'has_rw_community': bool(
                (getattr(self.credentials, 'rw_community', None) if getattr(self, 'credentials', None) else None)
                or getattr(self, 'snmp_rw_community', '')
            ),
            'has_ssh_password': bool(getattr(self, 'ssh_password', '')),
            'ssh_port': int(getattr(self, 'ssh_port', None) or 22),
            'discovery_protocol': mon_profile['discovery_protocol'],
            'monitoring_mode': mon_profile['mode'],
            'monitoring_method_label': mon_profile['method_label'],
            'access_level': mon_profile['access_level'],
            'access_level_label': mon_profile['access_label'],
            'is_read_only': mon_profile['is_read_only'],
            'monitoring_profile': mon_profile,
            'write_privilege_enabled': bool(getattr(self, 'write_privilege_enabled', False)),
            'snmp_port': getattr(self, 'snmp_port', 161) or 161,
            'is_monitored': getattr(self, 'is_monitored', True),
            'monitoring_interval': getattr(self, 'monitoring_interval', 60) or 60,
            'ping_interval': getattr(self, 'ping_interval', 15) or 15,
            'snmp_health_interval': getattr(self, 'snmp_health_interval', 15) or 15,
            'health_interval': getattr(self, 'health_interval', 15) or 15,
            'telemetry_interval': getattr(self, 'telemetry_interval', 30) or 30,
            'interface_interval': getattr(self, 'interface_interval', 60) or 60,
            'onu_status_interval': getattr(self, 'onu_status_interval', 60) or 60,
            'pon_interval': getattr(self, 'pon_interval', 60) or 60,
            'pon_traffic_interval': getattr(self, 'pon_traffic_interval', 60) or 60,
            'optical_interval': getattr(self, 'optical_interval', 120) or 120,
            'parent_device_id': getattr(self, 'parent_device_id', None),
            'tenant_id': getattr(self, 'tenant_id', None),
            'maintenance_mode': getattr(self, 'maintenance_mode', False),
            'maintenance_reason': getattr(self, 'maintenance_reason', '') or '',
            'tags': [t.strip() for t in (self.tags or '').split(',') if t.strip()],
            'notes': getattr(self, 'notes', '') or '',
            'status': self.status or 'UNKNOWN',
            'poll_status': getattr(self, 'poll_status', 'SUCCESS') or 'SUCCESS',
            'last_poll_status_message': getattr(self, 'last_poll_status_message', '') or '',
            'consecutive_failures': getattr(self, 'consecutive_failures', 0) or 0,
            'consecutive_successes': getattr(self, 'consecutive_successes', 0) or 0,
            'uptime_days': getattr(self, 'uptime_days', 0) or 0,
            'uptime_seconds': getattr(self, 'uptime_seconds', 0) or 0,
            'uptime_formatted': self.uptime_formatted,
            'last_polled_at': safe_isoformat(self.last_polled_at),
            'last_online_at': safe_isoformat(self.last_online_at),
            'last_offline_at': safe_isoformat(self.last_offline_at),
            'last_discovery_at': safe_isoformat(self.last_discovery_at),
            'last_success_at': safe_isoformat(self.last_success_at),
            'last_ping_poll': safe_isoformat(getattr(self, 'last_ping_poll', None)),
            'last_snmp_health_poll': safe_isoformat(getattr(self, 'last_snmp_health_poll', None)),
            'next_ping_poll': safe_isoformat(fallback_next_ping),
            'next_snmp_health_poll': safe_isoformat(getattr(self, 'next_snmp_health_poll', None)),
            'next_health_poll': safe_isoformat(fallback_next_health),
            'next_telemetry_poll': safe_isoformat(getattr(self, 'next_telemetry_poll', None)),
            'next_interface_poll': safe_isoformat(getattr(self, 'next_interface_poll', None)),
            'next_onu_status_poll': safe_isoformat(getattr(self, 'next_onu_status_poll', None) or getattr(self, 'next_onu_poll', None)),
            'next_pon_poll': safe_isoformat(getattr(self, 'next_pon_poll', None)),
            'next_pon_traffic_poll': safe_isoformat(getattr(self, 'next_pon_traffic_poll', None)),
            'next_optical_poll': safe_isoformat(getattr(self, 'next_optical_poll', None)),
            'is_stale': self.is_stale,
            'data_age_seconds': self.data_age_seconds,
            'freshness': {
                'is_stale': self.is_stale,
                'data_age_seconds': self.data_age_seconds
            },
            'schedules': self.get_schedules_dict(),
            'capabilities': self.capabilities,
            'last_response_time_ms': safe_round(getattr(self, 'last_response_time_ms', None), 1) if (self.status == 'ONLINE' or getattr(self, 'last_response_time_ms', None)) else None,
            'packet_loss': safe_round(getattr(self, 'last_packet_loss', None), 1) if getattr(self, 'last_packet_loss', None) is not None else (0.0 if self.status == 'ONLINE' else (100.0 if self.status == 'OFFLINE' else 0.0)),
            'last_packet_loss': safe_round(getattr(self, 'last_packet_loss', None), 1),
            'cpu_usage': safe_round(self.cpu_usage, 1) if self.cpu_usage is not None else None,
            'memory_usage': safe_round(self.memory_usage, 1) if self.memory_usage is not None else None,
            'temperature': safe_round(self.temperature, 1) if self.temperature is not None else None,
            'total_pon_ports': getattr(self, 'total_pon_ports', 0) or 0,
            'total_onus': getattr(self, 'total_onus', 0) or 0,
            'online_onus': getattr(self, 'online_onus', 0) or 0,
            'offline_onus': getattr(self, 'offline_onus', 0) or 0,
            'los_onus': getattr(self, 'los_onus', 0) or 0,
            'active_alarms_count': getattr(self, 'active_alarms_count', 0) or 0,
            'config_revision': self.config_revision or '',
            'latitude': self.latitude,
            'longitude': self.longitude,
            'admin_contact': self.admin_contact or '',
            'escalation_team': self.escalation_team or '',
            'is_silenced': self.is_silenced,
            'silenced_until': safe_isoformat(self.silenced_until),
            'silenced_reason': self.silenced_reason or '',
            'created_at': safe_isoformat(self.created_at)
        }


class OLTCredential(BaseModel):
    __tablename__ = 'olt_credentials'

    id = db.Column(db.Integer, primary_key=True)
    olt_id = db.Column(db.Integer, db.ForeignKey('network_devices.id'), nullable=False, unique=True)
    snmp_version = db.Column(db.String(10), default='v2c') # v1, v2c, v3
    _community = db.Column('community', db.String(500), default=lambda: encrypt_credential('public'))
    _rw_community = db.Column('rw_community', db.String(500), nullable=True)
    v3_username = db.Column(db.String(100))
    v3_auth_proto = db.Column(db.String(20), default='SHA') # MD5, SHA, SHA256
    _v3_auth_password = db.Column('v3_auth_password', db.String(500))
    v3_priv_proto = db.Column(db.String(20), default='AES') # DES, AES, AES128
    _v3_priv_password = db.Column('v3_priv_password', db.String(500))
    v3_sec_level = db.Column(db.String(30), default='authPriv') # noAuthNoPriv, authNoPriv, authPriv
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def _get_community(self):
        val = getattr(self, '_community', None)
        return decrypt_credential(val) if val else 'public'

    def _set_community(self, val):
        self._community = encrypt_credential(val or 'public')

    community = db.synonym('_community', descriptor=property(_get_community, _set_community))

    def _get_rw_community(self):
        val = getattr(self, '_rw_community', None)
        return decrypt_credential(val) if val else ''

    def _set_rw_community(self, val):
        self._rw_community = encrypt_credential(val) if val else None

    rw_community = db.synonym('_rw_community', descriptor=property(_get_rw_community, _set_rw_community))

    def _get_v3_auth_password(self):
        val = getattr(self, '_v3_auth_password', None)
        return decrypt_credential(val) if val else ''

    def _set_v3_auth_password(self, val):
        self._v3_auth_password = encrypt_credential(val) if val else None

    v3_auth_password = db.synonym('_v3_auth_password', descriptor=property(_get_v3_auth_password, _set_v3_auth_password))

    def _get_v3_priv_password(self):
        val = getattr(self, '_v3_priv_password', None)
        return decrypt_credential(val) if val else ''

    def _set_v3_priv_password(self, val):
        self._v3_priv_password = encrypt_credential(val) if val else None

    v3_priv_password = db.synonym('_v3_priv_password', descriptor=property(_get_v3_priv_password, _set_v3_priv_password))

    def to_dict(self, include_secrets=False):
        return {
            'id': self.id,
            'olt_id': self.olt_id,
            'snmp_version': self.snmp_version,
            'community': '••••••••' if not include_secrets else self.community,
            'v3_username': self.v3_username or '',
            'v3_auth_proto': self.v3_auth_proto or 'SHA',
            'v3_priv_proto': self.v3_priv_proto or 'AES',
            'v3_sec_level': self.v3_sec_level or 'authPriv'
        }

class OLTHealthMetric(BaseModel):
    __tablename__ = 'olt_health_metrics'
    __table_args__ = (
        db.Index('idx_olt_health_created', 'olt_id', 'created_at'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    olt_id = db.Column(db.Integer, db.ForeignKey('network_devices.id', ondelete='CASCADE'), nullable=False, index=True)
    cpu_usage = db.Column(db.Float, default=0.0)
    memory_usage = db.Column(db.Float, default=0.0)
    temperature = db.Column(db.Float, default=0.0)
    response_time_ms = db.Column(db.Float, default=0.0)
    packet_loss = db.Column(db.Float, default=0.0)
    status = db.Column(db.String(30), default='ONLINE')
    online_onus = db.Column(db.Integer, default=0)
    offline_onus = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    @db.validates('cpu_usage', 'memory_usage')
    def validate_pct_metrics(self, key, value):
        if value is not None:
            try:
                v = float(value)
                return round(max(0.0, min(100.0, v)), 2)
            except (TypeError, ValueError):
                return 0.0
        return 0.0

    def to_dict(self):
        return {
            'id': self.id,
            'olt_id': self.olt_id,
            'cpu_usage': safe_float(self.cpu_usage),
            'memory_usage': safe_float(self.memory_usage),
            'temperature': safe_float(self.temperature),
            'response_time_ms': safe_round(self.response_time_ms, 1) or 0.0,
            'packet_loss': safe_float(self.packet_loss),
            'status': self.status,
            'online_onus': self.online_onus,
            'offline_onus': self.offline_onus,
            'created_at': safe_isoformat(self.created_at)
        }

class OLTPonPort(BaseModel):
    __tablename__ = 'olt_pon_ports'
    __mapper_args__ = {'confirm_deleted_rows': False}
    __table_args__ = (
        db.Index('idx_olt_pon_port_name', 'olt_id', 'name'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    olt_id = db.Column(db.Integer, db.ForeignKey('network_devices.id'), nullable=False, index=True)
    slot_id = db.Column(db.Integer, default=0)
    port_id = db.Column(db.Integer, nullable=False, default=1)
    name = db.Column(db.String(50), nullable=False) # e.g. GPON 0/1/1
    admin_status = db.Column(db.String(20), default='up') # up, down
    oper_status = db.Column(db.String(20), default='up') # up, down
    capacity = db.Column(db.Integer, default=128)
    registered_onus = db.Column(db.Integer, default=0)
    online_onus = db.Column(db.Integer, default=0)
    offline_onus = db.Column(db.Integer, default=0)
    los_count = db.Column(db.Integer, default=0)
    tx_power_dbm = db.Column(db.Float, default=None, nullable=True)
    rx_power_dbm = db.Column(db.Float, default=None, nullable=True)
    avg_rx_power_dbm = db.Column(db.Float, default=None, nullable=True)
    lowest_rx_power_dbm = db.Column(db.Float, default=None, nullable=True)
    temperature_c = db.Column(db.Float, default=None, nullable=True)
    voltage_v = db.Column(db.Float, default=None, nullable=True)
    bias_current_ma = db.Column(db.Float, default=None, nullable=True)
    sfp_vendor = db.Column(db.String(50), default=None, nullable=True)
    sfp_serial = db.Column(db.String(50), default=None, nullable=True)
    sfp_part_number = db.Column(db.String(50), default=None, nullable=True)
    wavelength = db.Column(db.String(20), default='1490nm', nullable=True)
    tca_alarm_flag = db.Column(db.Boolean, default=False, nullable=True)
    fec_corrected_blocks = db.Column(db.BigInteger, default=0)
    fec_uncorrectable_blocks = db.Column(db.BigInteger, default=0)
    ber_rate = db.Column(db.Float, default=None, nullable=True)
    registration_churn_count = db.Column(db.Integer, default=0)
    poll_status = db.Column(db.String(30), default='SUCCESS') # SUCCESS, FAILED, TIMEOUT, STALE, UNSUPPORTED
    updated_by = db.Column(db.String(50), default='collector')
    updated_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_deleted = db.Column(db.Boolean, default=False, nullable=False)
    deleted_at = db.Column(db.DateTime, nullable=True)

    # Relationships
    onus = db.relationship('OLTOnu', backref='pon_port', cascade='all, delete-orphan', lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'olt_id': self.olt_id,
            'slot_id': self.slot_id,
            'port_id': self.port_id,
            'name': self.name,
            'admin_status': self.admin_status,
            'oper_status': self.oper_status,
            'capacity': self.capacity or 128,
            'registered_onus': self.registered_onus or 0,
            'online_onus': self.online_onus or 0,
            'offline_onus': self.offline_onus or 0,
            'los_count': self.los_count or 0,
            'poll_status': getattr(self, 'poll_status', 'SUCCESS') or 'SUCCESS',
            'utilization': round(((self.registered_onus or 0) / float(self.capacity or 128)) * 100, 1),
            'tx_power_dbm': safe_round(self.tx_power_dbm, 2),
            'rx_power_dbm': safe_round(self.rx_power_dbm, 2),
            'avg_rx_power_dbm': safe_round(self.avg_rx_power_dbm, 2),
            'lowest_rx_power_dbm': safe_round(self.lowest_rx_power_dbm, 2),
            'temperature_c': safe_round(self.temperature_c, 1),
            'voltage_v': safe_round(self.voltage_v, 2),
            'bias_current_ma': safe_round(self.bias_current_ma, 1),
            'sfp_vendor': self.sfp_vendor or '',
            'sfp_serial': self.sfp_serial or '',
            'sfp_part_number': self.sfp_part_number or '',
            'wavelength': self.wavelength or '1490nm',
            'tca_alarm_flag': bool(self.tca_alarm_flag),
            'fec_corrected_blocks': getattr(self, 'fec_corrected_blocks', 0) or 0,
            'fec_uncorrectable_blocks': getattr(self, 'fec_uncorrectable_blocks', 0) or 0,
            'ber_rate': getattr(self, 'ber_rate', None),
            'registration_churn_count': getattr(self, 'registration_churn_count', 0) or 0,
            'updated_at': safe_isoformat(self.updated_at)
        }

class OLTOnu(BaseModel):
    __tablename__ = 'olt_onus'
    __mapper_args__ = {'confirm_deleted_rows': False}
    __table_args__ = (
        db.UniqueConstraint('olt_id', 'serial_number', name='uq_olt_onu_serial'),
        db.Index('idx_olt_onu_slot_coord', 'olt_id', 'pon_port_id', 'onu_index'),
        db.Index('idx_olt_onu_status', 'olt_id', 'status'),
        db.CheckConstraint('rx_power_dbm IS NULL OR (rx_power_dbm >= -45.0 AND rx_power_dbm <= 10.0)', name='ck_onu_rx_power_range'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    olt_id = db.Column(db.Integer, db.ForeignKey('network_devices.id'), nullable=False, index=True)
    pon_port_id = db.Column(db.Integer, db.ForeignKey('olt_pon_ports.id'), nullable=True, index=True)
    onu_index = db.Column(db.Integer, default=1)
    serial_number = db.Column(db.String(100), nullable=False, index=True)
    vendor_id = db.Column(db.String(50), default=None, nullable=True)
    name = db.Column(db.String(100))
    customer_name = db.Column(db.String(100))
    customer_id = db.Column(db.String(50))
    plan_name = db.Column(db.String(100))
    service_id = db.Column(db.String(100))
    address = db.Column(db.String(255))
    
    # Status, Lifecycle & Telemetry
    status = db.Column(db.String(30), default='ONLINE') # ONLINE, OFFLINE, LOS, DYING_GASP, POWER_OFF, UNKNOWN, DISABLED, UNREGISTERED
    vendor_raw_status = db.Column(db.String(50), nullable=True) # untouched vendor status code / raw string from OLT MIB
    lifecycle_status = db.Column(db.String(30), default='ACTIVE') # ACTIVE, REMOVED, REPLACED, MOVED
    poll_status = db.Column(db.String(30), default='SUCCESS') # SUCCESS, FAILED, TIMEOUT, STALE, UNSUPPORTED
    offline_reason = db.Column(db.String(100)) # LOS, Dying Gasp, Power Off, Admin Down, Normal Deact
    last_down_reason = db.Column(db.String(100), nullable=True)
    reason_source = db.Column(db.String(50), default='poll') # 'snmp_trap', 'poll', 'inferred', 'omci', 'manual'
    registration_failure_count = db.Column(db.Integer, default=0)
    rx_power_dbm = db.Column(db.Float, default=None, nullable=True)
    tx_power_dbm = db.Column(db.Float, default=None, nullable=True)
    olt_rx_power_dbm = db.Column(db.Float, default=None, nullable=True)
    rx_power_baseline_dbm = db.Column(db.Float, default=None, nullable=True)
    rx_power_delta_db = db.Column(db.Float, default=None, nullable=True)
    rx_power_trend = db.Column(db.String(30), default='STABLE') # STABLE, DEGRADING, IMPROVING, CRITICAL_DROP, NO_DATA
    last_optical_sample_at = db.Column(db.DateTime, default=None, nullable=True)
    temperature = db.Column(db.Float, default=None, nullable=True)
    voltage = db.Column(db.Float, default=None, nullable=True)
    bias_current = db.Column(db.Float, default=None, nullable=True)
    distance_m = db.Column(db.Integer, default=None, nullable=True)
    
    # Hardware & Specs
    firmware_version = db.Column(db.String(100), default=None, nullable=True)
    hardware_version = db.Column(db.String(100), default=None, nullable=True)
    model = db.Column(db.String(100), default=None, nullable=True)
    mac_address = db.Column(db.String(50), default=None, nullable=True)
    vlan_id = db.Column(db.Integer, default=100)
    service_profile_id = db.Column(db.String(100), default=None, nullable=True)
    management_capability_json = db.Column(db.Text, default='["reboot", "optical", "status"]')
    
    # Traffic Counters & Live Rate Telemetry
    rx_bytes = db.Column(db.BigInteger, default=0)
    tx_bytes = db.Column(db.BigInteger, default=0)
    rx_rate_mbps = db.Column(db.Float, default=0.0)
    tx_rate_mbps = db.Column(db.Float, default=0.0)
    rx_peak_mbps = db.Column(db.Float, default=0.0)
    tx_peak_mbps = db.Column(db.Float, default=0.0)
    rx_pps = db.Column(db.Integer, default=0)
    tx_pps = db.Column(db.Integer, default=0)
    rx_peak_pps = db.Column(db.Integer, default=0)
    tx_peak_pps = db.Column(db.Integer, default=0)
    rx_packets = db.Column(db.BigInteger, default=0)
    tx_packets = db.Column(db.BigInteger, default=0)
    
    # Uptime & SLA Statistics
    uptime_seconds = db.Column(db.Integer, default=0)
    last_seen_at = db.Column(db.DateTime, nullable=True, index=True)
    last_online_at = db.Column(db.DateTime)
    last_offline_at = db.Column(db.DateTime)
    last_status_change_at = db.Column(db.DateTime, nullable=True)
    last_reboot_at = db.Column(db.DateTime, nullable=True)
    reboot_count = db.Column(db.Integer, default=0)
    downtime_seconds = db.Column(db.Integer, default=0)
    outages_count = db.Column(db.Integer, default=0)
    longest_outage_minutes = db.Column(db.Integer, default=0)
    repeat_failures_count = db.Column(db.Integer, default=0)
    customer_impact_minutes = db.Column(db.Integer, default=0)
    mttr_minutes = db.Column(db.Float, default=0.0)
    mtbf_hours = db.Column(db.Float, default=0.0)
    availability_pct = db.Column(db.Float, default=100.0)
    availability_coverage_pct = db.Column(db.Float, default=100.0)

    # Operational & Audit Flags
    is_deleted = db.Column(db.Boolean, default=False, nullable=False)
    deleted_at = db.Column(db.DateTime, nullable=True)
    discovery_protocol = db.Column(db.String(20), default='SNMP')
    updated_by = db.Column(db.String(50), default='collector')

    # Customer Router & Service Hierarchy
    router_status = db.Column(db.String(30), default='UNKNOWN') # ONLINE, OFFLINE, UNKNOWN
    router_ip = db.Column(db.String(50))
    router_mac = db.Column(db.String(50))
    ont_lan_status = db.Column(db.String(20), default='unknown') # up, down, unknown
    service_status = db.Column(db.String(30), default='ONLINE') # ONLINE, OFFLINE, INFRASTRUCTURE_FAILURE, SUSPENDED
    last_success_at = db.Column(db.DateTime)
    latitude = db.Column(db.Float, nullable=True)
    longitude = db.Column(db.Float, nullable=True)
    
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    optical_metrics = db.relationship('ONUOpticalMetric', backref='onu', cascade='all, delete-orphan', lazy=True)
    traffic_metrics = db.relationship('ONUTrafficMetric', backref='onu', cascade='all, delete-orphan', lazy=True)
    events = db.relationship('ONUEvent', backref='onu', cascade='all, delete-orphan', lazy=True)
    downtime_logs = db.relationship('ONUDowntimeLog', backref='onu', cascade='all, delete-orphan', lazy=True)

    @property
    def optical_sample_age_seconds(self):
        target_dt = self.last_optical_sample_at or self.updated_at
        if not target_dt:
            return None
        return max(0, int((datetime.utcnow() - target_dt).total_seconds()))

    @property
    def management_capability(self):
        try:
            return json.loads(self.management_capability_json) if self.management_capability_json else ['reboot', 'optical', 'status']
        except Exception:
            return ['reboot', 'optical', 'status']

    @management_capability.setter
    def management_capability(self, val):
        if isinstance(val, (list, dict)):
            self.management_capability_json = json.dumps(val)
        elif isinstance(val, str):
            try:
                json.loads(val)
                self.management_capability_json = val
            except Exception:
                self.management_capability_json = json.dumps([s.strip() for s in val.split(',') if s.strip()])

    def calculate_availability_metrics(self, lookback_days: int = 30):
        """
        Calculate genuine availability, MTTR, MTBF, and data coverage based on observation windows.
        Prevents automatically assigning 100% when polls are missing.
        """
        now = datetime.utcnow()
        start_time = now - timedelta(days=lookback_days)
        total_seconds = lookback_days * 86400
        if self.created_at and self.created_at > start_time:
            total_seconds = max(60, int((now - self.created_at).total_seconds()))

        effective_downtime = min(total_seconds, self.downtime_seconds or 0)
        observed_uptime = max(0, total_seconds - effective_downtime)
        avail = round((observed_uptime / float(total_seconds)) * 100.0, 2)
        outages = max(1, self.outages_count or 0)
        mttr = round((effective_downtime / 60.0) / outages, 1) if self.outages_count else 0.0
        mtbf = round((observed_uptime / 3600.0) / outages, 1) if self.outages_count else round(observed_uptime / 3600.0, 1)

        return {
            'availability_pct': avail,
            'coverage_pct': self.availability_coverage_pct or 100.0,
            'mttr_minutes': mttr,
            'mtbf_hours': mtbf,
            'outages_count': self.outages_count or 0,
            'downtime_seconds': effective_downtime,
            'longest_outage_minutes': self.longest_outage_minutes or 0,
            'repeat_failures_count': self.repeat_failures_count or 0,
            'customer_impact_minutes': self.customer_impact_minutes or int(effective_downtime / 60)
        }

    @db.validates('mac_address')
    def validate_mac_address(self, key, value):
        if not value:
            return None
        clean = re.sub(r'[^0-9a-fA-F]', '', str(value).strip().lower())
        if len(clean) == 12:
            return ':'.join(clean[i:i+2] for i in range(0, 12, 2))
        return value.strip().lower()

    @db.validates('firmware_version', 'hardware_version')
    def validate_version_strings(self, key, value):
        if value is not None:
            return str(value).strip()[:100]
        return None

    @property
    def optical_health(self):
        """Evaluate optical power health condition (normal, warning, critical, unknown)."""
        if self.rx_power_dbm is None:
            return 'unknown'
        rx = self.rx_power_dbm
        if rx < -27.0 or rx > -5.0:
            return 'critical'
        elif rx < -24.0 or rx > -8.0:
            return 'warning'
        return 'normal'

    @property
    def optical_status(self):
        """Semantic optical diagnosis: OFFLINE, LOS, NO_DDM, NORMAL, WARNING, CRITICAL."""
        st = (self.status or '').upper()
        if st == 'LOS':
            return 'LOS'
        if st in ('OFFLINE', 'DOWN', 'INACTIVE', 'POWER_OFF'):
            return 'OFFLINE'
        if self.rx_power_dbm is None:
            return 'NO_DDM'
        rx = self.rx_power_dbm
        if rx < -27.0 or rx > -5.0:
            return 'CRITICAL'
        elif rx < -24.0 or rx > -8.0:
            return 'WARNING'
        return 'NORMAL'

    @property
    def rx_status(self):
        """Semantic Rx diagnostic status: OFFLINE, LOS, NO_DDM, or ONLINE."""
        st = (self.status or '').upper()
        if st == 'LOS':
            return 'LOS'
        if st in ('OFFLINE', 'DOWN', 'INACTIVE', 'POWER_OFF'):
            return 'OFFLINE'
        if self.rx_power_dbm is None:
            return 'NO_DDM'
        return 'ONLINE'

    @property
    def tx_status(self):
        """Semantic Tx diagnostic status: OFFLINE, LOS, NO_DDM, or ONLINE."""
        st = (self.status or '').upper()
        if st == 'LOS':
            return 'LOS'
        if st in ('OFFLINE', 'DOWN', 'INACTIVE', 'POWER_OFF'):
            return 'OFFLINE'
        if self.tx_power_dbm is None:
            return 'NO_DDM'
        return 'ONLINE'

    def evaluate_service_status(self, olt_status=None, pon_status=None):
        """
        Evaluate customer service status based on hierarchy:
        - If upstream OLT or PON is down => INFRASTRUCTURE_FAILURE
        - Else if ONU is not ONLINE => OFFLINE
        - Else if ONT LAN port is DOWN or Router is OFFLINE => OFFLINE (Customer Router disconnected/powered off)
        - Else => ONLINE
        """
        if olt_status in ['OFFLINE', 'DEGRADED'] or pon_status in ['down', 'DOWN']:
            self.service_status = 'INFRASTRUCTURE_FAILURE'
            self.router_status = 'UNKNOWN'
        elif self.status != 'ONLINE':
            self.service_status = 'OFFLINE'
            self.router_status = 'UNKNOWN'
        elif self.ont_lan_status == 'down':
            self.router_status = 'OFFLINE'
            self.service_status = 'OFFLINE'
        else:
            if self.ont_lan_status == 'up':
                self.router_status = 'ONLINE'
            self.service_status = 'ONLINE'
        return self.service_status


    @property
    def is_stale(self):
        if not self.updated_at:
            return True
        return (datetime.utcnow() - self.updated_at).total_seconds() > 90

    def to_dict(self):
        p_num = self.pon_port.port_id if (self.pon_port and self.pon_port.port_id) else None
        if p_num is None and self.name:
            m_p = re.search(r'(?:GPON|EPON)0?/(\d+)', self.name, re.I)
            if m_p:
                try:
                    p_num = int(m_p.group(1))
                except Exception:
                    pass
        if p_num is None:
            p_num = 1

        p_name = self.pon_port.name if self.pon_port else ''
        is_epon = False
        if 'EPON' in p_name.upper():
            is_epon = True
        elif self.olt and (
            'epon' in (getattr(self.olt, 'device_type', '') or '').lower() or
            'EPON' in (getattr(self.olt, 'name', '') or '').upper() or
            'EPON' in (getattr(self.olt, 'model', '') or '').upper()
        ):
            is_epon = True
        elif (self.name and 'EPON' in self.name.upper()) or (self.serial_number and self.serial_number.upper().startswith('EPON')):
            is_epon = True

        prefix = 'EPON0/' if is_epon else 'GPON0/'
        onu_id_tag = f"{prefix}{p_num}:{self.onu_index}"

        # Resolve genuine customer name / description with telecom hex decoding
        from app.monitoring.v2.snmp_client import (
            decode_telecom_string,
            is_generic_slot_identifier,
            resolve_onu_vendor_and_model
        )

        best_name = None
        for candidate in (self.customer_name, self.name):
            if not candidate:
                continue
            decoded = decode_telecom_string(candidate)
            if decoded and not is_generic_slot_identifier(decoded):
                best_name = decoded
                break

        desc_val = best_name if best_name else onu_id_tag
        cust_val = best_name if best_name else (self.customer_name or onu_id_tag)

        # Resolve hardware model and vendor identity if omitted or generic
        res_vendor, res_model = resolve_onu_vendor_and_model(
            serial_number=self.serial_number,
            raw_model=self.model,
            raw_vendor=self.vendor_id,
            raw_version=self.hardware_version
        )
        final_model = self.model
        if not final_model or final_model.lower() in ('unknown', 'null', 'none', '-', '--', 'gpon-onu', 'epon-onu', 'onu', 'default'):
            final_model = res_model if res_model != '-' else '-'

        final_vendor = self.vendor_id or res_vendor or ''

        # Resolve learned MAC addresses from bridge CAM forwarding table
        learned_mac_list = []
        try:
            if hasattr(self, 'mac_entries') and self.mac_entries:
                for me in self.mac_entries:
                    if me.mac_address and (getattr(me, 'status', 'ACTIVE') or 'ACTIVE').upper() == 'ACTIVE':
                        learned_mac_list.append({
                            'id': me.id,
                            'mac_address': me.mac_address.lower(),
                            'vlan_id': me.vlan_id or self.vlan_id or 1,
                            'mac_type': me.mac_type or 'Dynamic',
                            'gemport_display': getattr(me, 'gemport_display', None) or '1',
                            'status': me.status or 'ACTIVE',
                            'last_seen_at': me.last_seen_at.isoformat() if me.last_seen_at else None
                        })
            if not learned_mac_list:
                matching_entries = OLTPonMacEntry.query.filter(
                    OLTPonMacEntry.olt_id == self.olt_id,
                    db.or_(
                        OLTPonMacEntry.onu_id == self.id,
                        db.and_(OLTPonMacEntry.pon_id == p_num, OLTPonMacEntry.onu_index == self.onu_index)
                    )
                ).all()
                for me in matching_entries:
                    if me.mac_address and (getattr(me, 'status', 'ACTIVE') or 'ACTIVE').upper() == 'ACTIVE':
                        learned_mac_list.append({
                            'id': me.id,
                            'mac_address': me.mac_address.lower(),
                            'vlan_id': me.vlan_id or self.vlan_id or 1,
                            'mac_type': me.mac_type or 'Dynamic',
                            'gemport_display': getattr(me, 'gemport_display', None) or '1',
                            'status': me.status or 'ACTIVE',
                            'last_seen_at': me.last_seen_at.isoformat() if me.last_seen_at else None
                        })
                        if not me.onu_id and self.id:
                            me.onu_id = self.id
        except Exception:
            pass

        learned_macs_raw = [m['mac_address'] for m in learned_mac_list]
        if not learned_macs_raw and self.mac_address:
            clean_self_mac = self.mac_address.strip().lower()
            learned_macs_raw = [clean_self_mac]
            learned_mac_list.append({
                'id': None,
                'mac_address': clean_self_mac,
                'vlan_id': self.vlan_id or 100,
                'mac_type': 'Static',
                'gemport_display': '1',
                'status': 'ACTIVE',
                'last_seen_at': None
            })
        elif learned_macs_raw and not self.mac_address:
            self.mac_address = learned_macs_raw[0]

        return {
            'id': self.id,
            'olt_id': self.olt_id,
            'olt_name': self.olt.name if self.olt else 'Unknown',
            'pon_port_id': self.pon_port_id,
            'pon_port_name': self.pon_port.name if self.pon_port else f"{prefix}{p_num}",
            'pon_name': self.pon_port.name if self.pon_port else f"{prefix}{p_num}",
            'pon_id': f"{'EPON' if is_epon else 'PON'}{p_num}",
            'pon_num': p_num,
            'is_epon': is_epon,
            'onu_index': self.onu_index,
            'onu_id': onu_id_tag,
            'onu_id_tag': onu_id_tag,
            'serial_number': self.serial_number,
            'info': self.serial_number,
            'vendor_id': final_vendor,
            'descriptions': desc_val,
            'description': desc_val,
            'name': desc_val,
            'customer_name': cust_val,
            'customer_id': self.customer_id or '',
            'plan_name': self.plan_name or '',
            'service_id': self.service_id or '',
            'address': self.address or '',
            'status': self.status or 'ONLINE',
            'offline_reason': self.offline_reason or ('LOS' if self.status == 'LOS' else 'None'),
            'optical_health': self.optical_health,
            'optical_status': self.optical_status,
            'rx_status': self.rx_status,
            'tx_status': self.tx_status,
            'rx_power_dbm': safe_round(self.rx_power_dbm, 2),
            'tx_power_dbm': safe_round(self.tx_power_dbm, 2),
            'olt_rx_power_dbm': safe_round(self.olt_rx_power_dbm, 2),
            'temperature': safe_round(self.temperature, 1),
            'voltage': safe_round(self.voltage, 2),
            'bias_current': safe_round(self.bias_current, 1),
            'distance_m': self.distance_m,
            'firmware_version': self.firmware_version or '',
            'hardware_version': self.hardware_version or '',
            'model': final_model,
            'mac_address': self.mac_address or '',
            'vlan_id': self.vlan_id or 100,
            'mac_entries': learned_mac_list,
            'learned_macs': learned_macs_raw,
            'learned_mac_count': len(learned_mac_list),
            'primary_mac': learned_macs_raw[0] if learned_macs_raw else '',
            'primary_vlan': (learned_mac_list[0]['vlan_id'] if learned_mac_list else self.vlan_id) or 100,
            'rx_bytes': int(self.rx_bytes or 0),
            'tx_bytes': int(self.tx_bytes or 0),
            'rx_rate_mbps': safe_round(self.rx_rate_mbps, 3) or 0.0,
            'tx_rate_mbps': safe_round(self.tx_rate_mbps, 3) or 0.0,
            'rx_peak_mbps': safe_round(getattr(self, 'rx_peak_mbps', 0.0), 3) or 0.0,
            'tx_peak_mbps': safe_round(getattr(self, 'tx_peak_mbps', 0.0), 3) or 0.0,
            'rx_pps': int(getattr(self, 'rx_pps', 0) or 0),
            'tx_pps': int(getattr(self, 'tx_pps', 0) or 0),
            'rx_peak_pps': int(getattr(self, 'rx_peak_pps', 0) or 0),
            'tx_peak_pps': int(getattr(self, 'tx_peak_pps', 0) or 0),
            'rx_packets': int(getattr(self, 'rx_packets', 0) or 0),
            'tx_packets': int(getattr(self, 'tx_packets', 0) or 0),
            'uptime_seconds': self.uptime_seconds or 0,
            'router_status': self.router_status or 'UNKNOWN',
            'router_ip': self.router_ip or '',
            'router_mac': self.router_mac or '',
            'ont_lan_status': self.ont_lan_status or 'unknown',
            'service_status': self.service_status or 'ONLINE',
            'last_online_at': safe_isoformat(self.last_online_at),
            'last_offline_at': safe_isoformat(self.last_offline_at),
            'last_status_change_at': safe_isoformat(self.last_status_change_at or self.last_offline_at or self.last_online_at),
            'last_seen_at': safe_isoformat(self.last_seen_at or self.last_online_at or self.updated_at),
            'last_success_at': safe_isoformat(self.last_success_at),
            'is_stale': self.is_stale,
            'lifecycle_status': getattr(self, 'lifecycle_status', 'ACTIVE') or 'ACTIVE',
            'poll_status': getattr(self, 'poll_status', 'SUCCESS') or 'SUCCESS',
            'vendor_raw_status': (
                self.status if (self.status or '').upper() in ('OFFLINE', 'LOS', 'DYING_GASP', 'POWER_OFF', 'DEACTIVATED', 'DOWN') and (not getattr(self, 'vendor_raw_status', None) or getattr(self, 'vendor_raw_status', '').upper() in ('ONLINE', 'UP', 'REGISTERED', 'WORKING'))
                else (getattr(self, 'vendor_raw_status', None) or self.status or 'OFFLINE')
            ),
            'registration_failure_count': getattr(self, 'registration_failure_count', 0) or 0,
            'last_down_reason': self.last_down_reason or self.offline_reason or '',
            'reason_source': getattr(self, 'reason_source', 'poll') or 'poll',
            'rx_power_baseline_dbm': safe_round(self.rx_power_baseline_dbm, 2),
            'rx_power_delta_db': safe_round(self.rx_power_delta_db, 2),
            'rx_power_trend': getattr(self, 'rx_power_trend', 'STABLE') or 'STABLE',
            'optical_sample_age_seconds': self.optical_sample_age_seconds,
            'last_optical_sample_at': safe_isoformat(self.last_optical_sample_at),
            'last_reboot_at': safe_isoformat(self.last_reboot_at),
            'reboot_count': getattr(self, 'reboot_count', 0) or 0,
            'service_profile_id': self.service_profile_id or '',
            'management_capability': self.management_capability,
            'downtime_seconds': self.downtime_seconds or 0,
            'outages_count': self.outages_count or 0,
            'longest_outage_minutes': getattr(self, 'longest_outage_minutes', 0) or 0,
            'repeat_failures_count': getattr(self, 'repeat_failures_count', 0) or 0,
            'customer_impact_minutes': getattr(self, 'customer_impact_minutes', 0) or 0,
            'mttr_minutes': round(getattr(self, 'mttr_minutes', 0.0) or 0.0, 1),
            'mtbf_hours': round(getattr(self, 'mtbf_hours', 0.0) or 0.0, 1),
            'availability_pct': round(self.availability_pct, 2) if self.availability_pct is not None else 100.0,
            'availability_coverage_pct': round(getattr(self, 'availability_coverage_pct', 100.0) or 100.0, 1),
            'latitude': self.latitude,
            'longitude': self.longitude,
            'updated_at': safe_isoformat(self.updated_at)
        }

class ONUOpticalMetric(BaseModel):
    __tablename__ = 'onu_optical_metrics'
    __mapper_args__ = {'confirm_deleted_rows': False}
    __table_args__ = (
        db.Index('idx_opt_metric_onu_created', 'onu_id', 'created_at'),
        db.Index('idx_opt_metric_created', 'created_at'),
        db.Index('idx_opt_metric_olt_created', 'olt_id', 'created_at'),
        db.CheckConstraint('rx_power_dbm >= -45.0 AND rx_power_dbm <= 10.0', name='ck_metric_rx_power_range'),
        {'extend_existing': True}
    )

    id = db.Column(db.BigInteger().with_variant(db.Integer, "sqlite"), primary_key=True, autoincrement=True)
    onu_id = db.Column(db.Integer, db.ForeignKey('olt_onus.id'), nullable=False, index=True)
    olt_id = db.Column(db.Integer, db.ForeignKey('network_devices.id'), nullable=False, index=True)
    rx_power_dbm = db.Column(db.Float, nullable=False)
    tx_power_dbm = db.Column(db.Float)
    olt_rx_power_dbm = db.Column(db.Float)
    rx_power_delta_db = db.Column(db.Float, nullable=True)
    temperature = db.Column(db.Float)
    voltage = db.Column(db.Float)
    bias_current = db.Column(db.Float, nullable=True)
    status = db.Column(db.String(30), default='ONLINE')
    source = db.Column(db.String(50), default='snmp_poll') # 'snmp_poll', 'snmp_trap', 'omci_bulk'
    quality = db.Column(db.String(20), default='GOOD') # 'GOOD', 'DEGRADED', 'OUT_OF_BOUNDS', 'ESTIMATED'
    sample_timestamp = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    @db.validates('rx_power_dbm')
    def validate_rx_power(self, key, value):
        if value is not None:
            v = float(value)
            if v < -45.0:
                return -45.0
            if v > 10.0:
                return 10.0
            return v
        return -45.0

    def to_dict(self):
        return {
            'id': self.id,
            'onu_id': self.onu_id,
            'olt_id': self.olt_id,
            'rx_power_dbm': round(self.rx_power_dbm, 2),
            'tx_power_dbm': round(self.tx_power_dbm, 2) if self.tx_power_dbm is not None else None,
            'olt_rx_power_dbm': round(self.olt_rx_power_dbm, 2) if self.olt_rx_power_dbm is not None else None,
            'rx_power_delta_db': safe_round(self.rx_power_delta_db, 2),
            'temperature': round(self.temperature, 1) if self.temperature is not None else None,
            'voltage': round(self.voltage, 2) if self.voltage is not None else None,
            'bias_current': safe_round(self.bias_current, 1),
            'status': self.status,
            'source': self.source or 'snmp_poll',
            'quality': self.quality or 'GOOD',
            'sample_timestamp': safe_isoformat(self.sample_timestamp or self.created_at),
            'created_at': safe_isoformat(self.created_at)
        }

    @classmethod
    def purge_expired(cls, session=None, retention_days=30):
        """Purge historical optical metrics exceeding rolling retention TTL (Defect 326)."""
        cutoff = datetime.utcnow() - timedelta(days=retention_days)
        q = cls.query.filter(cls.created_at < cutoff)
        return q.delete(synchronize_session='fetch')

class ONUEvent(BaseModel):
    __tablename__ = 'onu_events'
    __mapper_args__ = {'confirm_deleted_rows': False}

    id = db.Column(db.Integer, primary_key=True)
    onu_id = db.Column(db.Integer, db.ForeignKey('olt_onus.id'), nullable=False, index=True)
    olt_id = db.Column(db.Integer, db.ForeignKey('network_devices.id'), nullable=False, index=True)
    pon_port_id = db.Column(db.Integer, db.ForeignKey('olt_pon_ports.id'), nullable=True)
    event_type = db.Column(db.String(50), nullable=False) # status_change, los, power_off, dying_gasp, optical_warning, optical_critical, mass_outage
    status_from = db.Column(db.String(30))
    status_to = db.Column(db.String(30))
    reason = db.Column(db.String(255))
    duration_seconds = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    @classmethod
    def purge_expired(cls, session=None, retention_days=30):
        """Purge historical event logs exceeding rolling retention TTL (Defect 326)."""
        cutoff = datetime.utcnow() - timedelta(days=retention_days)
        q = cls.query.filter(cls.created_at < cutoff)
        return q.delete(synchronize_session='fetch')

    def to_dict(self):
        return {
            'id': self.id,
            'onu_id': self.onu_id,
            'onu_name': self.onu.name if self.onu else 'Unknown',
            'serial_number': self.onu.serial_number if self.onu else '',
            'olt_id': self.olt_id,
            'event_type': self.event_type,
            'status_from': self.status_from,
            'status_to': self.status_to,
            'reason': self.reason or '',
            'duration_seconds': self.duration_seconds or 0,
            'created_at': safe_isoformat(self.created_at)
        }

class OLTInterface(BaseModel):
    __tablename__ = 'olt_interfaces'

    id = db.Column(db.Integer, primary_key=True)
    olt_id = db.Column(db.Integer, db.ForeignKey('network_devices.id'), nullable=False, index=True)
    if_index = db.Column(db.Integer, nullable=False)
    name = db.Column(db.String(100), nullable=False) # e.g. 10GE 0/0/1
    if_type = db.Column(db.String(50), default='ethernet')
    speed_mbps = db.Column(db.Integer, default=10000)
    speed_bps = db.Column(db.BigInteger, default=10000000000) # Link speed in bits/sec (Defect 331)
    admin_status = db.Column(db.String(20), default='up')
    oper_status = db.Column(db.String(20), default='up')
    rx_bytes_sec = db.Column(db.BigInteger, default=0)
    tx_bytes_sec = db.Column(db.BigInteger, default=0)
    rx_delta_octets = db.Column(db.BigInteger, default=0)
    tx_delta_octets = db.Column(db.BigInteger, default=0)
    rx_errors = db.Column(db.Integer, default=0)
    tx_errors = db.Column(db.Integer, default=0)
    rx_discards = db.Column(db.Integer, default=0)
    tx_discards = db.Column(db.Integer, default=0)
    rx_power_dbm = db.Column(db.Float, nullable=True)
    tx_power_dbm = db.Column(db.Float, nullable=True)
    optical_loss_db = db.Column(db.Float, nullable=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow)

    @db.validates('rx_errors', 'tx_errors', 'rx_discards', 'tx_discards')
    def validate_non_negative_counters(self, key, value):
        if value is not None:
            try:
                return max(0, int(value))
            except (ValueError, TypeError):
                return 0
        return 0

    def to_dict(self):
        return {
            'id': self.id,
            'olt_id': self.olt_id,
            'if_index': self.if_index,
            'name': self.name,
            'if_type': self.if_type,
            'speed_mbps': self.speed_mbps,
            'speed_bps': self.speed_bps or (self.speed_mbps * 1000000 if self.speed_mbps else 10000000000),
            'admin_status': self.admin_status,
            'oper_status': self.oper_status,
            'rx_rate_mbps': round((self.rx_bytes_sec * 8) / 1000000, 2),
            'tx_rate_mbps': round((self.tx_bytes_sec * 8) / 1000000, 2),
            'rx_delta_octets': self.rx_delta_octets or 0,
            'tx_delta_octets': self.tx_delta_octets or 0,
            'rx_errors': self.rx_errors,
            'tx_errors': self.tx_errors,
            'rx_discards': self.rx_discards or 0,
            'tx_discards': self.tx_discards or 0,
            'rx_power_dbm': safe_round(self.rx_power_dbm, 2),
            'tx_power_dbm': safe_round(self.tx_power_dbm, 2),
            'optical_loss_db': safe_round(self.optical_loss_db, 2),
            'updated_at': safe_isoformat(self.updated_at)
        }

class OLTPonMacEntry(BaseModel):
    __tablename__ = 'olt_pon_mac_entries'
    __mapper_args__ = {'confirm_deleted_rows': False}
    __table_args__ = (
        db.Index('idx_olt_mac_lookup', 'olt_id', 'mac_address'),
        db.Index('idx_olt_mac_addr', 'mac_address'),
        db.Index('idx_olt_mac_vlan', 'vlan_id'),
        db.Index('idx_olt_pon_onu_mac', 'olt_id', 'pon_id', 'onu_index'),
        db.Index('idx_olt_mac_status_seen', 'status', 'last_seen_at'),
        db.CheckConstraint('vlan_id >= 1 AND vlan_id <= 4094', name='ck_olt_mac_vlan_bounds'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    olt_id = db.Column(db.Integer, db.ForeignKey('network_devices.id'), nullable=False, index=True)
    pon_port_id = db.Column(db.Integer, db.ForeignKey('olt_pon_ports.id'), nullable=True, index=True)
    onu_id = db.Column(db.Integer, db.ForeignKey('olt_onus.id', ondelete='SET NULL'), nullable=True, index=True)
    vlan_id = db.Column(db.Integer, default=1, index=True)
    mac_address = db.Column(db.String(50), nullable=False, index=True)
    mac_type = db.Column(db.String(20), default='Dynamic') # Dynamic, Static
    pon_id = db.Column(db.Integer, nullable=False, default=1, index=True)
    onu_index = db.Column(db.Integer, nullable=True, default=None, index=True)
    interface_index = db.Column(db.Integer, nullable=True)
    status = db.Column(db.String(20), default='ACTIVE', index=True) # ACTIVE, STALE
    gemport_index = db.Column(db.Integer, default=1)
    gemport_id = db.Column(db.Integer, default=None, nullable=True)
    first_seen_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_seen_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    last_seen = db.Column(db.DateTime, default=datetime.utcnow)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    pon_port = db.relationship('OLTPonPort', backref=db.backref('mac_entries', cascade='all, delete-orphan'), lazy=True)
    onu = db.relationship('OLTOnu', backref=db.backref('mac_entries', cascade='all, delete-orphan'), lazy=True)

    def to_dict(self):
        last_dt = self.last_seen_at or self.last_seen
        first_dt = self.first_seen_at or self.created_at
        p_name = self.pon_port.name if self.pon_port else (f"PON {self.pon_id}" if self.pon_id else 'Unknown')
        onu_sn = self.onu.serial_number if self.onu else ''
        if self.onu and (self.onu.name or self.onu.customer_name):
            onu_name = self.onu.name or self.onu.customer_name
        elif self.pon_id and self.onu_index:
            onu_name = f"GPON0/{self.pon_id}:{self.onu_index}"
        elif self.pon_id:
            onu_name = f"GPON0/{self.pon_id} (Learned)"
        else:
            onu_name = 'Learned Device'
        return {
            'id': self.id,
            'olt_id': self.olt_id,
            'olt_name': self.olt.name if self.olt else '',
            'pon_port_id': self.pon_port_id,
            'pon_name': p_name,
            'onu_id': self.onu_id,
            'onu_name': onu_name,
            'onu_serial': onu_sn,
            'vlan_id': self.vlan_id,
            'mac_address': (self.mac_address or '').lower(),
            'mac_type': self.mac_type or 'Dynamic',
            'status': self.status or 'ACTIVE',
            'pon_id': self.pon_id,
            'onu_index': self.onu_index,
            'pon_onu': f"{self.pon_id}:{self.onu_index}" if self.onu_index else f"{self.pon_id}:-",
            'interface_index': self.interface_index,
            'gemport_index': self.gemport_index or 1,
            'gemport_id': self.gemport_id,
            'gemport_display': f"{self.gemport_index or 1}:{self.gemport_id}" if self.gemport_id is not None else str(self.gemport_index or 1),
            'first_seen_at': first_dt.isoformat() if first_dt else None,
            'last_seen_at': last_dt.isoformat() if last_dt else None,
            'last_seen': last_dt.isoformat() if last_dt else None
        }

class OLTAlarm(BaseModel):
    __tablename__ = 'olt_alarms'
    __table_args__ = (
        db.Index('idx_olt_alarm_olt_created', 'olt_id', 'created_at'),
        db.Index('idx_olt_alarm_status_severity', 'is_resolved', 'severity'),
        db.Index('idx_olt_alarm_active', 'olt_id', 'is_resolved', 'severity'),
        db.Index('idx_olt_alarm_lookup_active', 'olt_id', 'source', 'alarm_type', 'is_resolved'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    olt_id = db.Column(db.Integer, db.ForeignKey('network_devices.id'), nullable=False, index=True)
    alarm_type = db.Column(db.String(100), nullable=False) # e.g. OLT_OFFLINE, SNMP_UNAVAILABLE, HIGH_CPU, HIGH_TEMP, PON_FAILURE, ONU_LOS
    severity = db.Column(db.String(20), default='warning') # critical, major, warning, info
    source = db.Column(db.String(100)) # e.g. System, GPON 0/1/1, Management Interface
    message = db.Column(db.String(1000), nullable=False)
    fingerprint = db.Column(db.String(100), index=True) # Used for deduplication
    count = db.Column(db.Integer, default=1)
    is_acknowledged = db.Column(db.Boolean, default=False)
    acknowledged_by = db.Column(db.String(100))
    acknowledged_at = db.Column(db.DateTime)
    acknowledgment_notes = db.Column(db.String(500), nullable=True)
    is_resolved = db.Column(db.Boolean, default=False)
    resolved_by = db.Column(db.String(100), nullable=True)
    resolution_reason = db.Column(db.String(500), nullable=True)
    resolved_at = db.Column(db.DateTime)
    is_escalated = db.Column(db.Boolean, default=False)
    escalated_at = db.Column(db.DateTime, nullable=True)
    escalation_level = db.Column(db.Integer, default=0)
    is_suppressed = db.Column(db.Boolean, default=False)
    suppressed_by_device_id = db.Column(db.Integer, db.ForeignKey('network_devices.id'), nullable=True, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @db.validates('severity')
    def validate_severity(self, key, value):
        val = str(value or 'warning').strip().lower()
        return val if val in {'critical', 'major', 'minor', 'warning', 'info'} else 'warning'

    @db.validates('message')
    def validate_message(self, key, value):
        if value is not None:
            return str(value).strip()[:1000]
        return ''

    def to_dict(self):
        return {
            'id': self.id,
            'olt_id': self.olt_id,
            'olt_name': self.olt.name if self.olt else 'Unknown',
            'alarm_type': self.alarm_type,
            'severity': self.severity,
            'source': self.source or 'System',
            'message': self.message,
            'count': self.count,
            'is_acknowledged': self.is_acknowledged,
            'acknowledged_by': self.acknowledged_by,
            'acknowledged_at': safe_isoformat(self.acknowledged_at),
            'acknowledgment_notes': self.acknowledgment_notes,
            'is_resolved': self.is_resolved,
            'resolved_by': self.resolved_by,
            'resolution_reason': self.resolution_reason,
            'resolved_at': safe_isoformat(self.resolved_at),
            'is_escalated': self.is_escalated,
            'escalated_at': safe_isoformat(self.escalated_at),
            'escalation_level': getattr(self, 'escalation_level', 0) or 0,
            'is_suppressed': bool(getattr(self, 'is_suppressed', False)),
            'suppressed_by_device_id': getattr(self, 'suppressed_by_device_id', None),
            'created_at': safe_isoformat(self.created_at),
            'updated_at': safe_isoformat(self.updated_at)
        }

class OLTEvent(BaseModel):
    __tablename__ = 'olt_events'

    id = db.Column(db.Integer, primary_key=True)
    olt_id = db.Column(db.Integer, db.ForeignKey('network_devices.id'), nullable=False, index=True)
    event_type = db.Column(db.String(50), nullable=False) # status_change, snmp_failure, config_change, maintenance, recovery
    severity = db.Column(db.String(20), default='info')
    description = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    def to_dict(self):
        return {
            'id': self.id,
            'olt_id': self.olt_id,
            'olt_name': self.olt.name if self.olt else 'Unknown',
            'event_type': self.event_type,
            'severity': self.severity,
            'description': self.description,
            'created_at': self.created_at.isoformat()
        }

class OLTDowntimeLog(BaseModel):
    __tablename__ = 'olt_downtime_logs'
    __table_args__ = (
        db.Index('idx_olt_dt_olt_started', 'olt_id', 'started_at'),
        db.Index('idx_olt_dt_olt_status', 'olt_id', 'status'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    olt_id = db.Column(db.Integer, db.ForeignKey('network_devices.id'), nullable=False, index=True)
    started_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    resolved_at = db.Column(db.DateTime)
    duration_seconds = db.Column(db.Integer, default=0)
    cause = db.Column(db.String(255), default='ICMP/SNMP Timeout')
    failure_code = db.Column(db.String(50), default='UNREACHABLE')
    status = db.Column(db.String(20), default='ongoing') # ongoing, resolved
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    @db.validates('resolved_at')
    def validate_resolved_at(self, key, value):
        if value and self.started_at and value < self.started_at:
            return self.started_at
        return value

    @db.validates('duration_seconds')
    def validate_duration_seconds(self, key, value):
        if value is not None:
            try:
                return max(0, int(value))
            except (ValueError, TypeError):
                return 0
        return 0

    def to_dict(self):
        duration_fmt = None
        if self.duration_seconds:
            hrs = self.duration_seconds // 3600
            mins = (self.duration_seconds % 3600) // 60
            secs = self.duration_seconds % 60
            duration_fmt = f"{hrs}h {mins}m {secs}s" if hrs > 0 else f"{mins}m {secs}s"
        
        return {
            'id': self.id,
            'olt_id': self.olt_id,
            'olt_name': self.olt.name if self.olt else 'Unknown',
            'started_at': safe_isoformat(self.started_at),
            'resolved_at': safe_isoformat(self.resolved_at),
            'duration_seconds': self.duration_seconds,
            'duration_formatted': duration_fmt,
            'cause': self.cause,
            'failure_code': getattr(self, 'failure_code', 'UNREACHABLE') or 'UNREACHABLE',
            'status': self.status
        }

class ONUDowntimeLog(BaseModel):
    __tablename__ = 'onu_downtime_logs'
    __mapper_args__ = {'confirm_deleted_rows': False}
    __table_args__ = (
        db.Index('idx_onu_dt_onu_status', 'onu_id', 'status'),
        db.Index('idx_onu_dt_olt_status', 'olt_id', 'status'),
        db.Index('idx_onu_dt_started', 'started_at'),
        db.Index('idx_onu_dt_onu_started', 'onu_id', 'started_at'),
        db.CheckConstraint('resolved_at IS NULL OR resolved_at >= started_at', name='ck_onu_dt_bounds'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    onu_id = db.Column(db.Integer, db.ForeignKey('olt_onus.id'), nullable=False, index=True)
    olt_id = db.Column(db.Integer, db.ForeignKey('network_devices.id'), nullable=False, index=True)
    pon_port_id = db.Column(db.Integer, db.ForeignKey('olt_pon_ports.id'), nullable=True, index=True)
    serial_number = db.Column(db.String(100), nullable=False, index=True)
    onu_name = db.Column(db.String(100), nullable=True)
    started_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)
    resolved_at = db.Column(db.DateTime, nullable=True)
    duration_seconds = db.Column(db.Integer, default=0)
    cause = db.Column(db.String(255), default='Offline')
    status = db.Column(db.String(20), default='ongoing', index=True) # ongoing, resolved
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    pon_port = db.relationship('OLTPonPort', foreign_keys=[pon_port_id], lazy=True)

    @db.validates('resolved_at')
    def validate_resolved_at(self, key, value):
        if value and self.started_at and value < self.started_at:
            return self.started_at
        return value

    def to_dict(self):
        duration_fmt = None
        if self.duration_seconds:
            hrs = self.duration_seconds // 3600
            mins = (self.duration_seconds % 3600) // 60
            secs = self.duration_seconds % 60
            duration_fmt = f"{hrs}h {mins}m {secs}s" if hrs > 0 else (f"{mins}m {secs}s" if mins > 0 else f"{secs}s")
        elif self.status == 'ongoing' and self.started_at:
            elapsed = int((datetime.utcnow() - self.started_at).total_seconds())
            hrs = elapsed // 3600
            mins = (elapsed % 3600) // 60
            secs = elapsed % 60
            duration_fmt = f"{hrs}h {mins}m {secs}s (Ongoing)" if hrs > 0 else (f"{mins}m {secs}s (Ongoing)" if mins > 0 else f"{secs}s (Ongoing)")

        p_name = self.pon_port.name if self.pon_port else (f"PON {self.pon_port_id}" if self.pon_port_id else 'Unknown')
        disp_name = self.onu_name or (self.onu.name if self.onu else '') or self.serial_number

        return {
            'id': self.id,
            'onu_id': self.onu_id,
            'olt_id': self.olt_id,
            'olt_name': self.olt.name if self.olt else 'Unknown',
            'pon_port_id': self.pon_port_id,
            'pon_name': p_name,
            'serial_number': self.serial_number,
            'onu_name': disp_name,
            'started_at': self.started_at.isoformat() if self.started_at else None,
            'resolved_at': self.resolved_at.isoformat() if self.resolved_at else None,
            'duration_seconds': self.duration_seconds,
            'duration_formatted': duration_fmt or None,
            'cause': self.cause or 'Unknown',
            'status': self.status
        }

class OLTMacOfflineLog(BaseModel):
    __tablename__ = 'olt_mac_offline_logs'
    __mapper_args__ = {'confirm_deleted_rows': False}
    __table_args__ = (
        db.Index('idx_mac_off_lookup', 'olt_id', 'mac_address', 'status'),
        db.Index('idx_mac_off_time', 'offline_at'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    olt_id = db.Column(db.Integer, db.ForeignKey('network_devices.id'), nullable=False, index=True)
    pon_port_id = db.Column(db.Integer, db.ForeignKey('olt_pon_ports.id'), nullable=True, index=True)
    onu_id = db.Column(db.Integer, db.ForeignKey('olt_onus.id'), nullable=True, index=True)
    customer_id = db.Column(db.String(100), nullable=True)
    mac_address = db.Column(db.String(50), nullable=False, index=True)
    vlan_id = db.Column(db.Integer, default=1)
    pon_id = db.Column(db.Integer, default=1)
    onu_index = db.Column(db.Integer, nullable=True)
    status = db.Column(db.String(20), default='offline', index=True) # offline, resolved
    offline_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)
    restored_at = db.Column(db.DateTime, nullable=True)
    duration_seconds = db.Column(db.Integer, default=0)
    reason = db.Column(db.String(255), default='Disappeared from CAM table / Aging Timeout')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    pon_port = db.relationship('OLTPonPort', foreign_keys=[pon_port_id], lazy=True)
    onu = db.relationship('OLTOnu', foreign_keys=[onu_id], backref=db.backref('mac_offline_logs', cascade='all, delete-orphan'), lazy=True)

    def to_dict(self):
        duration_fmt = None
        if self.duration_seconds:
            hrs = self.duration_seconds // 3600
            mins = (self.duration_seconds % 3600) // 60
            secs = self.duration_seconds % 60
            duration_fmt = f"{hrs}h {mins}m {secs}s" if hrs > 0 else (f"{mins}m {secs}s" if mins > 0 else f"{secs}s")
        elif self.status == 'offline' and self.offline_at:
            elapsed = int((datetime.utcnow() - self.offline_at).total_seconds())
            hrs = elapsed // 3600
            mins = (elapsed % 3600) // 60
            secs = elapsed % 60
            duration_fmt = f"{hrs}h {mins}m {secs}s (Offline)" if hrs > 0 else (f"{mins}m {secs}s (Offline)" if mins > 0 else f"{secs}s (Offline)")

        p_name = self.pon_port.name if self.pon_port else (f"PON {self.pon_id}" if self.pon_id else 'Unknown')
        onu_name = self.onu.name if self.onu else (f"GPON0/{self.pon_id}:{self.onu_index}" if (self.pon_id and self.onu_index) else '-')
        onu_sn = self.onu.serial_number if self.onu else ''

        return {
            'id': self.id,
            'olt_id': self.olt_id,
            'olt_name': self.olt.name if self.olt else '',
            'pon_port_id': self.pon_port_id,
            'pon_name': p_name,
            'onu_id': self.onu_id,
            'customer_id': getattr(self, 'customer_id', None) or (self.onu.customer_id if self.onu else None) or '',
            'onu_name': onu_name,
            'onu_serial': onu_sn,
            'mac_address': (self.mac_address or '').lower(),
            'vlan_id': self.vlan_id,
            'pon_id': self.pon_id,
            'onu_index': self.onu_index,
            'pon_onu': f"{self.pon_id}:{self.onu_index}" if self.onu_index else f"{self.pon_id}:-",
            'status': self.status,
            'offline_at': self.offline_at.isoformat() if self.offline_at else None,
            'restored_at': self.restored_at.isoformat() if self.restored_at else None,
            'duration_seconds': self.duration_seconds,
            'duration_formatted': duration_fmt or None,
            'reason': self.reason
        }

class OLTAuditLog(BaseModel):
    __tablename__ = 'olt_audit_logs'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer)
    user_name = db.Column(db.String(100), default='System')
    action = db.Column(db.String(100), nullable=False) # OLT added, OLT edited, OLT deleted, SNMP settings changed, Maintenance enabled, etc.
    olt_id = db.Column(db.Integer, index=True)
    details = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'user_name': self.user_name,
            'action': self.action,
            'olt_id': self.olt_id,
            'details': self.details,
            'created_at': self.created_at.isoformat()
        }

class OLTNotificationRule(BaseModel):
    __tablename__ = 'olt_notification_rules'

    id = db.Column(db.Integer, primary_key=True)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    name = db.Column(db.String(100), nullable=False)
    event_type = db.Column(db.String(50), default='OLT_OFFLINE')
    severity = db.Column(db.String(20), default='critical')
    min_duration_seconds = db.Column(db.Integer, default=120)
    channels_json = db.Column(db.Text, default='["in_app"]') # email, telegram, in_app
    recipients = db.Column(db.String(255))
    is_enabled = db.Column(db.Boolean, default=True)
    cooldown_seconds = db.Column(db.Integer, default=900) # 15 minutes cooldown
    last_triggered_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    @property
    def channels(self):
        return json.loads(self.channels_json) if self.channels_json else ['in_app']

    @channels.setter
    def channels(self, value):
        self.channels_json = json.dumps(value)

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'event_type': self.event_type,
            'severity': self.severity,
            'min_duration_seconds': self.min_duration_seconds,
            'channels': self.channels,
            'recipients': self.recipients,
            'is_enabled': self.is_enabled,
            'cooldown_seconds': self.cooldown_seconds,
            'last_triggered_at': self.last_triggered_at.isoformat() if self.last_triggered_at else None
        }

class IPPool(BaseModel):
    __tablename__ = 'ip_pools'

    id = db.Column(db.Integer, primary_key=True)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    name = db.Column(db.String(100), nullable=False)
    cidr = db.Column(db.String(50), nullable=False)
    gateway = db.Column(db.String(20))
    type = db.Column(db.String(20), default='public') # public, private, management
    total_ips = db.Column(db.Integer, default=0)
    used_ips = db.Column(db.Integer, default=0)
    description = db.Column(db.Text)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    allocations = db.relationship('IPAllocation', backref='pool', lazy=True)
    sub_pools = db.relationship('IPSubPool', backref='parent_pool', cascade='all, delete-orphan', lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'cidr': self.cidr,
            'gateway': self.gateway,
            'pool_type': self.type,
            'total_ips': self.total_ips,
            'used_ips': self.used_ips,
            'sub_pools_count': len(self.sub_pools) if hasattr(self, 'sub_pools') and self.sub_pools else 0,
            'utilization': round((self.used_ips / self.total_ips * 100) if self.total_ips > 0 else 0, 1),
            'description': self.description
        }

class IPSubPool(BaseModel):
    __tablename__ = 'ip_sub_pools'

    id = db.Column(db.Integer, primary_key=True)
    pool_id = db.Column(db.Integer, db.ForeignKey('ip_pools.id'), nullable=False)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    name = db.Column(db.String(100), nullable=False)
    cidr = db.Column(db.String(50), nullable=False)
    purpose = db.Column(db.String(100), nullable=False) # e.g. Servers / Hosting, Network Infrastructure, Customer Broadband, VoIP, Management
    gateway = db.Column(db.String(50))
    vlan_id = db.Column(db.Integer)
    total_ips = db.Column(db.Integer, default=0)
    used_ips = db.Column(db.Integer, default=0)
    description = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    allocations = db.relationship('IPAllocation', backref='sub_pool', cascade='all, delete-orphan', lazy=True)

    def to_dict(self):
        import ipaddress
        calc_total = self.total_ips or 0
        usable = calc_total
        netmask = ''
        net_addr = ''
        bcast_addr = ''
        first_usable = ''
        last_usable = ''
        prefixlen = 0
        try:
            net = ipaddress.ip_network(self.cidr, strict=False)
            calc_total = net.num_addresses
            prefixlen = net.prefixlen
            netmask = str(net.netmask)
            net_addr = str(net.network_address)
            if prefixlen >= 31:
                usable = calc_total
                bcast_addr = None
                first_usable = str(net.network_address)
                last_usable = str(net.broadcast_address)
            else:
                usable = calc_total
                bcast_addr = str(net.broadcast_address)
                first_usable = str(net.network_address)
                last_usable = str(net.broadcast_address)
        except Exception:
            pass

        used = self.used_ips or 0
        avail = max(0, usable - used)
        util = round((used / usable * 100) if usable > 0 else 0, 1)

        return {
            'id': self.id,
            'pool_id': self.pool_id,
            'pool_name': self.parent_pool.name if getattr(self, 'parent_pool', None) else 'Unknown',
            'parent_cidr': self.parent_pool.cidr if getattr(self, 'parent_pool', None) else '',
            'name': self.name,
            'cidr': self.cidr,
            'purpose': self.purpose or 'General',
            'gateway': self.gateway or '',
            'vlan_id': self.vlan_id,
            'total_ips': calc_total,
            'usable_ips': usable,
            'used_ips': used,
            'available_ips': avail,
            'utilization': util,
            'netmask': netmask,
            'network_address': net_addr,
            'broadcast_address': bcast_addr,
            'first_usable': first_usable,
            'last_usable': last_usable,
            'prefixlen': prefixlen,
            'description': self.description or '',
            'created_at': self.created_at.isoformat() if self.created_at else None
        }

class IPAllocation(BaseModel):
    __tablename__ = 'ip_allocations'

    id = db.Column(db.Integer, primary_key=True)
    pool_id = db.Column(db.Integer, db.ForeignKey('ip_pools.id', ondelete='CASCADE'), nullable=False)
    sub_pool_id = db.Column(db.Integer, db.ForeignKey('ip_sub_pools.id', ondelete='CASCADE'), nullable=True)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    ip_address = db.Column(db.String(20), nullable=False)

    @db.validates('ip_address')
    def validate_ip_address(self, key, value):
        if value:
            import ipaddress
            try:
                ipaddress.IPv4Address(value.strip())
                return value.strip()
            except ValueError:
                pass
        return value

    customer_name = db.Column(db.String(100))
    customer_phone = db.Column(db.String(50), nullable=True) # Phone number of customer
    assigned_to = db.Column(db.String(200)) # plain text assignment info (e.g. "Primary Web Server", "Core Switch Gi0/1")
    device_type = db.Column(db.String(50)) # e.g. "Server", "Router", "Switch", "Firewall", "Storage", "Other", "Customer"
    mac_address = db.Column(db.String(50))
    nas_address = db.Column(db.String(100))
    ccr_name = db.Column(db.String(100), nullable=True) # MikroTik CCR router routing this static IP
    description = db.Column(db.Text)
    amount = db.Column(db.Float, default=0.0) # static IP fee/amount for customer broadband
    expiry_date = db.Column(db.DateTime, nullable=True) # validity / expiration date for static IP allocation
    assigned_at = db.Column(db.DateTime, default=datetime.utcnow)
    status = db.Column(db.String(20), default='active') # active, reserved, released
    is_deleted = db.Column(db.Boolean, default=False, nullable=False)
    deleted_at = db.Column(db.DateTime, nullable=True)

    def to_dict(self):
        assigned_val = getattr(self, 'assigned_to', None) or self.customer_name or ''
        exp_val = None
        days_remaining = None
        total_validity_days = None
        if getattr(self, 'expiry_date', None):
            exp_val = self.expiry_date.strftime('%Y-%m-%d')
            today_d = datetime.utcnow().date()
            exp_d = self.expiry_date.date()
            days_remaining = (exp_d - today_d).days
            if getattr(self, 'assigned_at', None):
                assigned_d = self.assigned_at.date()
                total_validity_days = max(1, (exp_d - assigned_d).days)
        ccr_val = getattr(self, 'ccr_name', None) or getattr(self, 'nas_address', None) or ''
        return {
            'id': self.id,
            'pool_id': self.pool_id,
            'pool_name': self.pool.name if self.pool else 'Unknown',
            'sub_pool_id': getattr(self, 'sub_pool_id', None),
            'sub_pool_name': self.sub_pool.name if getattr(self, 'sub_pool', None) else None,
            'ip_address': self.ip_address,
            'customer_name': self.customer_name,
            'customer_phone': getattr(self, 'customer_phone', None) or '',
            'assigned_to': assigned_val,
            'device_type': getattr(self, 'device_type', None) or '',
            'mac_address': self.mac_address,
            'nas_address': getattr(self, 'nas_address', None) or '',
            'ccr_name': ccr_val,
            'description': getattr(self, 'description', None) or '',
            'amount': getattr(self, 'amount', 0.0) or 0.0,
            'validity_date': exp_val,
            'expiry_date': exp_val, # retained for backward compatibility
            'days_remaining': days_remaining,
            'total_validity_days': total_validity_days,
            'assigned_at': self.assigned_at.isoformat() if self.assigned_at else None,
            'status': self.status
        }

class NetworkIncident(BaseModel):
    __tablename__ = 'network_incidents'

    id = db.Column(db.Integer, primary_key=True)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    incident_number = db.Column(db.String(50), unique=True, nullable=False)
    title = db.Column(db.String(200), nullable=False)
    severity = db.Column(db.String(20), nullable=False) # critical, major, minor
    device_name = db.Column(db.String(100))
    description = db.Column(db.Text)
    root_cause = db.Column(db.Text)
    status = db.Column(db.String(20), default='active') # active, investigating, resolved
    started_at = db.Column(db.DateTime, default=datetime.utcnow)
    resolved_at = db.Column(db.DateTime)
    affected_count = db.Column(db.Integer, default=0)
    mttr_seconds = db.Column(db.Integer, default=0) # Mean Time To Repair in seconds (Defect 337)
    cmi = db.Column(db.Float, default=0.0) # Customer-Minutes-of-Interruption (Defect 378)
    ticket_reference = db.Column(db.String(100), nullable=True) # Defect 390
    overridden_by = db.Column(db.String(100), nullable=True) # Defect 396
    override_notes = db.Column(db.String(500), nullable=True)
    estimated_break_distance_m = db.Column(db.Float, nullable=True) # Defect 404

    def to_dict(self):
        duration = None
        mttr_val = self.mttr_seconds
        if self.resolved_at:
             diff = self.resolved_at - self.started_at
             hours = diff.total_seconds() / 3600
             duration = f"{round(hours, 1)}h"
             if not mttr_val:
                 mttr_val = max(0, int(diff.total_seconds()))
        
        return {
            'id': self.id,
            'incident_number': self.incident_number,
            'title': self.title,
            'severity': self.severity,
            'device_name': self.device_name,
            'description': self.description,
            'root_cause': self.root_cause,
            'status': self.status,
            'started_at': safe_isoformat(self.started_at),
            'resolved_at': safe_isoformat(self.resolved_at),
            'duration': duration,
            'mttr_seconds': mttr_val,
            'mttr_minutes': round(mttr_val / 60.0, 1) if mttr_val else 0.0,
            'cmi': safe_round(getattr(self, 'cmi', 0.0), 2) or 0.0,
            'ticket_reference': self.ticket_reference,
            'overridden_by': self.overridden_by,
            'override_notes': self.override_notes,
            'estimated_break_distance_m': safe_round(getattr(self, 'estimated_break_distance_m', None), 1),
            'affected_count': self.affected_count
        }


class LeasedLine(BaseModel):
    __tablename__ = 'leased_lines'

    id = db.Column(db.Integer, primary_key=True)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    name = db.Column(db.String(100), nullable=False)
    circuit_id = db.Column(db.String(100), unique=True, nullable=False, index=True)
    provider = db.Column(db.String(100), default='Tata Teleservices') # Tata, Airtel, Vodafone Idea, Reliance Jio, BSNL
    customer_name = db.Column(db.String(150), nullable=False)
    bandwidth_mbps = db.Column(db.Integer, default=100)
    endpoint_device_id = db.Column(db.Integer, db.ForeignKey('network_devices.id'), nullable=True, index=True)
    endpoint_a = db.Column(db.String(150), nullable=False) # e.g. Joitex Baner POP Station
    endpoint_b = db.Column(db.String(150), nullable=False) # e.g. Customer Enterprise HQ Hinjawadi
    ip_address = db.Column(db.String(50), nullable=False, index=True) # Point-to-point / CPE IP
    port_name = db.Column(db.String(100), default='sfp-sfpplus1') # Termination port
    monitoring_enabled = db.Column(db.Boolean, default=True)
    icmp_enabled = db.Column(db.Boolean, default=True)
    snmp_enabled = db.Column(db.Boolean, default=False)
    snmp_version = db.Column(db.String(10), default='v2c')
    _snmp_community = db.Column('snmp_community', db.String(500), default=lambda: encrypt_credential('public'))
    snmp_port = db.Column(db.Integer, default=161)

    def _get_snmp_community(self):
        val = getattr(self, '_snmp_community', None)
        return decrypt_credential(val) if val else 'public'

    def _set_snmp_community(self, val):
        self._snmp_community = encrypt_credential(val or 'public')

    snmp_community = db.synonym('_snmp_community', descriptor=property(_get_snmp_community, _set_snmp_community))

    # Monitoring intervals (seconds)
    health_interval = db.Column(db.Integer, default=15)
    interface_interval = db.Column(db.Integer, default=60)

    # Next scheduled execution timestamps
    next_health_poll = db.Column(db.DateTime, index=True)
    next_interface_poll = db.Column(db.DateTime)

    # Live Status & Metrics
    status = db.Column(db.String(30), default='ONLINE') # ONLINE, OFFLINE, DEGRADED, UNKNOWN
    consecutive_failures = db.Column(db.Integer, default=0)
    consecutive_successes = db.Column(db.Integer, default=0)
    latency_ms = db.Column(db.Float, default=0.0)
    packet_loss = db.Column(db.Float, default=0.0)
    last_polled_at = db.Column(db.DateTime)
    last_success_at = db.Column(db.DateTime)
    last_failure_at = db.Column(db.DateTime)

    # Interface metrics if SNMP is enabled on endpoint
    interface_status = db.Column(db.String(20), default='up') # up, down
    rx_rate_mbps = db.Column(db.Float, default=0.0)
    tx_rate_mbps = db.Column(db.Float, default=0.0)
    notes = db.Column(db.Text)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    is_deleted = db.Column(db.Boolean, default=False, nullable=False)
    deleted_at = db.Column(db.DateTime, nullable=True)

    # Relationship
    endpoint_device = db.relationship('NetworkDevice', backref='terminated_leased_lines', foreign_keys=[endpoint_device_id])

    @property
    def is_stale(self):
        last = to_utc_naive(self.last_polled_at)
        if not last:
            return True
        expected = (getattr(self, 'health_interval', 15) or 15) * 2
        return (datetime.utcnow() - last).total_seconds() > expected

    @property
    def data_age_seconds(self):
        last = to_utc_naive(self.last_polled_at)
        if not last:
            return None
        return max(0, int((datetime.utcnow() - last).total_seconds()))

    def get_schedules_dict(self):
        now = datetime.utcnow()
        def _calc(last_dt, next_dt, interval_sec):
            last_naive = to_utc_naive(last_dt)
            next_naive = to_utc_naive(next_dt)
            last_ago = max(0, int((now - last_naive).total_seconds())) if last_naive else None
            next_in = max(0, int((next_naive - now).total_seconds())) if next_naive else None
            return {
                'interval': interval_sec,
                'last_success': last_dt.isoformat() if last_dt else None,
                'last_success_ago_seconds': last_ago,
                'next_poll': next_dt.isoformat() if next_dt else None,
                'next_poll_in_seconds': next_in,
                'is_overdue': next_in == 0 and next_naive is not None and (now - next_naive).total_seconds() > 5
            }
        return {
            'health': _calc(self.last_success_at or self.last_polled_at, self.next_health_poll, self.health_interval or 15),
            'interfaces': _calc(self.last_polled_at, self.next_interface_poll, self.interface_interval or 60)
        }

    def to_dict(self, include_sensitive=False):
        return {
            'id': self.id,
            'name': self.name,
            'circuit_id': self.circuit_id,
            'provider': self.provider,
            'customer_name': self.customer_name,
            'bandwidth_mbps': self.bandwidth_mbps,
            'endpoint_device_id': self.endpoint_device_id,
            'endpoint_device_name': self.endpoint_device.name if self.endpoint_device else None,
            'endpoint_a': self.endpoint_a,
            'endpoint_b': self.endpoint_b,
            'ip_address': self.ip_address,
            'port_name': self.port_name,
            'monitoring_enabled': self.monitoring_enabled,
            'icmp_enabled': self.icmp_enabled,
            'snmp_enabled': self.snmp_enabled,
            'snmp_version': self.snmp_version,
            'snmp_port': self.snmp_port,
            'snmp_community': '••••••••' if not include_sensitive else self.snmp_community,
            'status': self.status or 'UNKNOWN',
            'consecutive_failures': self.consecutive_failures or 0,
            'consecutive_successes': self.consecutive_successes or 0,
            'latency_ms': round(self.latency_ms or 0.0, 1),
            'packet_loss': self.packet_loss or 0.0,
            'interface_status': self.interface_status or 'up',
            'rx_rate_mbps': round(self.rx_rate_mbps or 0.0, 2),
            'tx_rate_mbps': round(self.tx_rate_mbps or 0.0, 2),
            'is_stale': self.is_stale,
            'data_age_seconds': self.data_age_seconds,
            'last_polled_at': self.last_polled_at.isoformat() if self.last_polled_at else None,
            'last_success_at': self.last_success_at.isoformat() if self.last_success_at else None,
            'next_health_poll': self.next_health_poll.isoformat() if self.next_health_poll else None,
            'next_interface_poll': self.next_interface_poll.isoformat() if self.next_interface_poll else None,
            'schedules': self.get_schedules_dict(),
            'notes': self.notes or '',
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }


class DeviceInterfaceState(BaseModel):
    """Authoritative fast Current State table for network device interfaces."""
    __tablename__ = 'device_interface_states'
    __table_args__ = (
        db.UniqueConstraint('device_id', 'if_index', name='uq_device_interface'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    device_id = db.Column(db.Integer, db.ForeignKey('network_devices.id'), nullable=False, index=True)
    if_index = db.Column(db.Integer, nullable=False)
    name = db.Column(db.String(100), nullable=False) # e.g. ether1, Gi0/1, 10GE 0/0/1
    alias = db.Column(db.String(150)) # Description / alias
    mac_address = db.Column(db.String(50))
    speed_mbps = db.Column(db.Integer, default=1000)
    admin_status = db.Column(db.String(20), default='up') # up, down
    oper_status = db.Column(db.String(20), default='up') # up, down
    
    # Octet counters & Computed bandwidth
    in_octets = db.Column(db.BigInteger, default=0)
    out_octets = db.Column(db.BigInteger, default=0)
    rx_rate_mbps = db.Column(db.Float, default=0.0)
    tx_rate_mbps = db.Column(db.Float, default=0.0)
    in_errors = db.Column(db.Integer, default=0)
    out_errors = db.Column(db.Integer, default=0)
    in_discards = db.Column(db.Integer, default=0)
    out_discards = db.Column(db.Integer, default=0)

    # Optical DDM / SFP Diagnostics (dBm)
    rx_power = db.Column(db.Float, nullable=True)
    tx_power = db.Column(db.Float, nullable=True)

    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    is_deleted = db.Column(db.Boolean, default=False, nullable=False)
    deleted_at = db.Column(db.DateTime, nullable=True)

    def to_dict(self):
        return {
            'id': self.id,
            'device_id': self.device_id,
            'if_index': self.if_index,
            'name': self.name,
            'alias': self.alias or '',
            'mac_address': self.mac_address or '',
            'speed_mbps': self.speed_mbps,
            'admin_status': self.admin_status,
            'oper_status': self.oper_status,
            'rx_rate_mbps': round(self.rx_rate_mbps or 0.0, 2),
            'tx_rate_mbps': round(self.tx_rate_mbps or 0.0, 2),
            'in_errors': self.in_errors or 0,
            'out_errors': self.out_errors or 0,
            'in_discards': self.in_discards or 0,
            'out_discards': self.out_discards or 0,
            'rx_power': round(self.rx_power, 2) if self.rx_power is not None else None,
            'tx_power': round(self.tx_power, 2) if self.tx_power is not None else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }


class DeviceMetricHistory(BaseModel):
    """Scheduled time-series metric snapshots with automatic rolling retention."""
    __tablename__ = 'device_metric_history'
    __table_args__ = (
        db.Index('idx_dev_metric_ts', 'device_id', 'metric_type', 'created_at'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    device_id = db.Column(db.Integer, db.ForeignKey('network_devices.id'), nullable=False, index=True)
    metric_type = db.Column(db.String(50), nullable=False) # cpu, memory, temperature, latency, packet_loss
    value = db.Column(db.Float, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    def to_dict(self):
        return {
            'id': self.id,
            'device_id': self.device_id,
            'metric_type': self.metric_type,
            'value': round(self.value, 2),
            'created_at': self.created_at.isoformat()
        }


class InterfaceMetricHistory(BaseModel):
    """Scheduled time-series interface traffic rate snapshots."""
    __tablename__ = 'interface_metric_history'
    __table_args__ = (
        db.Index('idx_if_metric_ts', 'device_id', 'if_index', 'created_at'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    device_id = db.Column(db.Integer, db.ForeignKey('network_devices.id'), nullable=False, index=True)
    if_index = db.Column(db.Integer, nullable=False)
    rx_rate_mbps = db.Column(db.Float, default=0.0)
    tx_rate_mbps = db.Column(db.Float, default=0.0)
    in_errors = db.Column(db.Integer, default=0)
    out_errors = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    def to_dict(self):
        return {
            'id': self.id,
            'device_id': self.device_id,
            'if_index': self.if_index,
            'rx_rate_mbps': round(self.rx_rate_mbps or 0.0, 2),
            'tx_rate_mbps': round(self.tx_rate_mbps or 0.0, 2),
            'in_errors': self.in_errors or 0,
            'out_errors': self.out_errors or 0,
            'created_at': self.created_at.isoformat()
        }


class FiberJunction(BaseModel):
    """GIS Junction / Splitter / Joint Closure node."""
    __tablename__ = 'fiber_junctions'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    junction_code = db.Column(db.String(60), unique=True, nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    junction_type = db.Column(db.String(40), default='JOINT_CLOSURE') # JOINT_CLOSURE, SPLITTER_1_4, SPLITTER_1_8, SPLITTER_1_16, SPLITTER_1_32, FAT_BOX, ODF
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    address = db.Column(db.String(255), nullable=True)
    capacity_ports = db.Column(db.Integer, default=8)
    used_ports = db.Column(db.Integer, default=0)
    status = db.Column(db.String(30), default='ACTIVE') # ACTIVE, DAMAGED, MAINTENANCE
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'junction_code': self.junction_code,
            'name': self.name,
            'junction_type': self.junction_type,
            'latitude': self.latitude,
            'longitude': self.longitude,
            'address': self.address or '',
            'capacity_ports': self.capacity_ports or 0,
            'used_ports': self.used_ports or 0,
            'status': self.status or 'ACTIVE',
            'notes': self.notes or '',
            'created_at': safe_isoformat(self.created_at),
            'updated_at': safe_isoformat(self.updated_at)
        }


class FiberRoute(BaseModel):
    """GIS Optical Fiber Path / Cable Span."""
    __tablename__ = 'fiber_routes'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    route_code = db.Column(db.String(60), unique=True, nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    
    # Endpoints
    start_device_id = db.Column(db.Integer, db.ForeignKey('network_devices.id'), nullable=True)
    end_device_id = db.Column(db.Integer, db.ForeignKey('network_devices.id'), nullable=True)
    start_junction_id = db.Column(db.Integer, db.ForeignKey('fiber_junctions.id'), nullable=True)
    end_junction_id = db.Column(db.Integer, db.ForeignKey('fiber_junctions.id'), nullable=True)
    
    # Cable Specifications
    cable_type = db.Column(db.String(50), default='24F') # 96F, 48F, 24F, 12F, 6F, 2F_DROP, 4F_DROP
    fiber_core_count = db.Column(db.Integer, default=24)
    used_cores_count = db.Column(db.Integer, default=1)
    installation_type = db.Column(db.String(30), default='AERIAL') # AERIAL, UNDERGROUND, DUCT, SUBMARINE
    path_role = db.Column(db.String(30), default='PRIMARY') # PRIMARY, BACKUP, FEEDER, DISTRIBUTION, DROP
    
    # Path coordinates stored as JSON list of [lat, lng] coordinates
    geojson_path = db.Column(db.Text, default='[]')
    
    # Telemetry and Health
    total_length_meters = db.Column(db.Float, default=0.0)
    status = db.Column(db.String(30), default='HEALTHY') # HEALTHY, DEGRADED, CUT, MAINTENANCE
    optical_attenuation_db = db.Column(db.Float, default=0.0)
    fault_distance_meters = db.Column(db.Float, nullable=True)
    color = db.Column(db.String(30), default='#10b981') # UI line color
    
    # Associated OLT & PON Port for automated cut/loss correlation
    olt_id = db.Column(db.Integer, db.ForeignKey('network_devices.id'), nullable=True)
    pon_port_id = db.Column(db.Integer, db.ForeignKey('olt_pon_ports.id'), nullable=True)
    
    notes = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    start_device = db.relationship('NetworkDevice', foreign_keys=[start_device_id], lazy='joined')
    end_device = db.relationship('NetworkDevice', foreign_keys=[end_device_id], lazy='joined')
    start_junction = db.relationship('FiberJunction', foreign_keys=[start_junction_id], lazy='joined')
    end_junction = db.relationship('FiberJunction', foreign_keys=[end_junction_id], lazy='joined')
    olt = db.relationship('NetworkDevice', foreign_keys=[olt_id], lazy='joined')
    pon_port = db.relationship('OLTPonPort', foreign_keys=[pon_port_id], lazy='joined')

    def to_dict(self):
        try:
            path_coords = json.loads(self.geojson_path or '[]')
        except Exception:
            path_coords = []

        return {
            'id': self.id,
            'route_code': self.route_code,
            'name': self.name,
            'start_device_id': self.start_device_id,
            'start_device_name': self.start_device.name if self.start_device else None,
            'start_device_ip': self.start_device.ip_address if self.start_device else None,
            'start_device_ping': safe_round(self.start_device.last_response_time_ms, 1) if (self.start_device and self.start_device.last_response_time_ms) else None,
            'start_device_status': self.start_device.status if self.start_device else None,
            'end_device_id': self.end_device_id,
            'end_device_name': self.end_device.name if self.end_device else None,
            'end_device_ip': self.end_device.ip_address if self.end_device else None,
            'end_device_ping': safe_round(self.end_device.last_response_time_ms, 1) if (self.end_device and self.end_device.last_response_time_ms) else None,
            'end_device_status': self.end_device.status if self.end_device else None,
            'start_junction_id': self.start_junction_id,
            'start_junction_name': self.start_junction.name if self.start_junction else None,
            'end_junction_id': self.end_junction_id,
            'end_junction_name': self.end_junction.name if self.end_junction else None,
            'cable_type': self.cable_type or '24F',
            'fiber_core_count': self.fiber_core_count or 24,
            'used_cores_count': self.used_cores_count or 1,
            'installation_type': self.installation_type or 'AERIAL',
            'path_role': self.path_role or 'PRIMARY',
            'path_coordinates': path_coords,
            'total_length_meters': safe_round(self.total_length_meters, 1) or 0.0,
            'status': self.status or 'HEALTHY',
            'optical_attenuation_db': safe_round(self.optical_attenuation_db, 2) or 0.0,
            'fault_distance_meters': safe_round(self.fault_distance_meters, 1),
            'color': self.color or '#10b981',
            'olt_id': self.olt_id,
            'olt_name': self.olt.name if self.olt else None,
            'pon_port_id': self.pon_port_id,
            'pon_port_name': self.pon_port.name if self.pon_port else None,
            'notes': self.notes or '',
            'created_at': safe_isoformat(self.created_at),
            'updated_at': safe_isoformat(self.updated_at)
        }


class MaintenanceWindow(BaseModel):
    """Scheduled alert/monitoring maintenance windows (device-scoped, site-scoped, or global)."""
    __tablename__ = 'maintenance_windows'
    __table_args__ = (
        db.Index('idx_maint_win_active_time', 'is_active', 'start_time', 'end_time'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    device_id = db.Column(db.Integer, db.ForeignKey('network_devices.id', ondelete='CASCADE'), nullable=True, index=True)
    site = db.Column(db.String(100), nullable=True, index=True)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    title = db.Column(db.String(150), nullable=False)
    reason = db.Column(db.String(500))
    start_time = db.Column(db.DateTime, nullable=False, index=True)
    end_time = db.Column(db.DateTime, nullable=False, index=True)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    suppress_alerts = db.Column(db.Boolean, default=True, nullable=False)
    created_by = db.Column(db.String(100))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_deleted = db.Column(db.Boolean, default=False, nullable=False)
    deleted_at = db.Column(db.DateTime, nullable=True)

    device = db.relationship('NetworkDevice', foreign_keys=[device_id])

    def contains(self, when: Optional[datetime] = None) -> bool:
        if not self.is_active or self.is_deleted:
            return False
        ts = when or datetime.utcnow()
        return self.start_time <= ts <= self.end_time

    def to_dict(self):
        return {
            'id': self.id,
            'device_id': self.device_id,
            'device_name': self.device.name if self.device else None,
            'site': self.site,
            'title': self.title,
            'reason': self.reason or '',
            'start_time': safe_isoformat(self.start_time),
            'end_time': safe_isoformat(self.end_time),
            'is_active': bool(self.is_active),
            'suppress_alerts': bool(self.suppress_alerts),
            'is_currently_active': self.contains(),
            'created_by': self.created_by,
            'created_at': safe_isoformat(self.created_at),
        }


class DeviceConfigSnapshot(BaseModel):
    """Live running-configuration snapshots pulled via SSH (Paramiko) with unified diff history."""
    __tablename__ = 'device_config_snapshots'
    __table_args__ = (
        db.Index('idx_cfg_snap_dev_created', 'device_id', 'created_at'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    device_id = db.Column(db.Integer, db.ForeignKey('network_devices.id', ondelete='CASCADE'), nullable=False, index=True)
    vendor = db.Column(db.String(50))
    transport = db.Column(db.String(20), default='ssh')
    command_used = db.Column(db.String(200))
    config_text = db.Column(db.Text, nullable=False)
    sha256_hash = db.Column(db.String(64), nullable=False, index=True)
    line_count = db.Column(db.Integer, default=0)
    byte_size = db.Column(db.Integer, default=0)
    diff_from_prev = db.Column(db.Text)
    has_changes = db.Column(db.Boolean, default=True, nullable=False)
    status = db.Column(db.String(30), default='SUCCESS')
    error_message = db.Column(db.String(500))
    captured_by = db.Column(db.String(100))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    device = db.relationship('NetworkDevice', foreign_keys=[device_id])

    def to_dict(self, include_config: bool = False):
        data = {
            'id': self.id,
            'device_id': self.device_id,
            'device_name': self.device.name if self.device else None,
            'vendor': self.vendor,
            'transport': self.transport,
            'command_used': self.command_used,
            'sha256_hash': self.sha256_hash,
            'short_rev': (self.sha256_hash or '')[:12],
            'line_count': self.line_count,
            'byte_size': self.byte_size,
            'has_changes': bool(self.has_changes),
            'status': self.status,
            'error_message': self.error_message,
            'captured_by': self.captured_by,
            'created_at': safe_isoformat(self.created_at),
        }
        if include_config:
            data['config_text'] = self.config_text
            data['diff_from_prev'] = self.diff_from_prev or ''
        return data


class SNMPTrapEvent(BaseModel):
    """Persisted SNMPv1/v2c traps received on UDP trap listener."""
    __tablename__ = 'snmp_trap_events'
    __table_args__ = (
        db.Index('idx_trap_src_ts', 'source_ip', 'received_at'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    device_id = db.Column(db.Integer, db.ForeignKey('network_devices.id', ondelete='SET NULL'), nullable=True, index=True)
    source_ip = db.Column(db.String(50), nullable=False, index=True)
    snmp_version = db.Column(db.String(10), default='v2c')
    community = db.Column(db.String(100))
    trap_oid = db.Column(db.String(120), nullable=False, index=True)
    trap_name = db.Column(db.String(120))
    severity = db.Column(db.String(20), default='info')
    varbinds_json = db.Column(db.Text)
    summary = db.Column(db.String(500))
    received_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    device = db.relationship('NetworkDevice', foreign_keys=[device_id])

    def to_dict(self):
        try:
            varbinds = json.loads(self.varbinds_json or '[]')
        except Exception:
            varbinds = []
        return {
            'id': self.id,
            'device_id': self.device_id,
            'device_name': self.device.name if self.device else None,
            'source_ip': self.source_ip,
            'snmp_version': self.snmp_version,
            'trap_oid': self.trap_oid,
            'trap_name': self.trap_name or self.trap_oid,
            'severity': self.severity,
            'varbinds': varbinds,
            'summary': self.summary or '',
            'received_at': safe_isoformat(self.received_at),
        }


class SyslogMessage(BaseModel):
    """Ingested RFC 3164 / RFC 5424 Syslog messages correlated to monitored devices."""
    __tablename__ = 'syslog_messages'
    __table_args__ = (
        db.Index('idx_syslog_dev_ts', 'device_id', 'received_at'),
        db.Index('idx_syslog_sev_ts', 'severity', 'received_at'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    device_id = db.Column(db.Integer, db.ForeignKey('network_devices.id', ondelete='SET NULL'), nullable=True, index=True)
    source_ip = db.Column(db.String(50), nullable=False, index=True)
    facility = db.Column(db.Integer, default=1)
    severity = db.Column(db.Integer, default=6)
    severity_label = db.Column(db.String(20), default='info')
    hostname = db.Column(db.String(150))
    app_name = db.Column(db.String(100))
    message = db.Column(db.Text, nullable=False)
    raw_packet = db.Column(db.Text)
    received_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    device = db.relationship('NetworkDevice', foreign_keys=[device_id])

    def to_dict(self):
        return {
            'id': self.id,
            'device_id': self.device_id,
            'device_name': self.device.name if self.device else None,
            'source_ip': self.source_ip,
            'facility': self.facility,
            'severity': self.severity,
            'severity_label': self.severity_label,
            'hostname': self.hostname or '',
            'app_name': self.app_name or '',
            'message': self.message,
            'received_at': safe_isoformat(self.received_at),
        }


# ============================================================================
# Phase 4 Enterprise Models: Distributed Pollers, API Keys, Webhooks, Probes, Topology & Branding
# ============================================================================

class PollerNode(BaseModel):
    """Registered distributed poller worker node for multi-POP HA scheduling."""
    __tablename__ = 'poller_nodes'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    node_id = db.Column(db.String(100), unique=True, nullable=False, index=True)
    hostname = db.Column(db.String(120), nullable=False)
    site_scope = db.Column(db.String(120), nullable=True)  # e.g. "POP-1,POP-2" or None = all
    region = db.Column(db.String(64), default='default')
    status = db.Column(db.String(20), default='ONLINE', index=True)
    workers = db.Column(db.Integer, default=8)
    lock_backend = db.Column(db.String(32), default='sql')  # 'redis' or 'sql'
    version = db.Column(db.String(32), default='2.0')
    metrics_json = db.Column(db.Text, nullable=True)
    last_heartbeat = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    is_deleted = db.Column(db.Boolean, default=False, nullable=False)
    deleted_at = db.Column(db.DateTime, nullable=True)

    def to_dict(self):
        try:
            metrics = json.loads(self.metrics_json or '{}')
        except Exception:
            metrics = {}
        age_sec = (datetime.utcnow() - self.last_heartbeat).total_seconds() if self.last_heartbeat else 9999
        eff_status = 'OFFLINE' if age_sec > 180 else (self.status or 'ONLINE')
        return {
            'id': self.id,
            'node_id': self.node_id,
            'hostname': self.hostname,
            'site_scope': self.site_scope or 'ALL',
            'region': self.region or 'default',
            'status': eff_status,
            'workers': self.workers or 8,
            'lock_backend': self.lock_backend or 'sql',
            'version': self.version or '2.0',
            'metrics': metrics,
            'heartbeat_age_sec': round(age_sec, 1),
            'last_heartbeat': safe_isoformat(self.last_heartbeat),
        }


class PollerDeviceLease(BaseModel):
    """Distributed lease table preventing duplicate polling across multiple poller processes when Redis is absent."""
    __tablename__ = 'poller_device_leases'
    __table_args__ = (
        db.Index('idx_lease_expires', 'expires_at'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    device_id = db.Column(db.Integer, db.ForeignKey('network_devices.id', ondelete='CASCADE'), unique=True, nullable=False)
    owner_node_id = db.Column(db.String(100), nullable=False, index=True)
    acquired_at = db.Column(db.DateTime, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime, nullable=False, index=True)
    is_deleted = db.Column(db.Boolean, default=False, nullable=False)
    deleted_at = db.Column(db.DateTime, nullable=True)


class ApiKey(BaseModel):
    """Scoped machine-to-machine API key for OSS/BSS billing webhooks and automation."""
    __tablename__ = 'api_keys'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    name = db.Column(db.String(100), nullable=False)
    key_prefix = db.Column(db.String(20), nullable=False, index=True)
    key_hash = db.Column(db.String(64), unique=True, nullable=False, index=True)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    allowed_sites_json = db.Column(db.Text, nullable=True)
    scopes_json = db.Column(db.Text, nullable=True)
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    is_active = db.Column(db.Boolean, default=True, index=True)
    revoked = db.Column(db.Boolean, default=False)
    last_used_at = db.Column(db.DateTime, nullable=True)
    expires_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_deleted = db.Column(db.Boolean, default=False, nullable=False)
    deleted_at = db.Column(db.DateTime, nullable=True)

    @property
    def scopes(self):
        return json.loads(self.scopes_json) if self.scopes_json else ['network:read']

    @scopes.setter
    def scopes(self, value):
        self.scopes_json = json.dumps([str(x).strip() for x in (value or []) if str(x).strip()])

    @property
    def allowed_sites(self):
        return json.loads(self.allowed_sites_json) if self.allowed_sites_json else []

    @allowed_sites.setter
    def allowed_sites(self, value):
        self.allowed_sites_json = json.dumps([str(x).strip() for x in (value or []) if str(x).strip()])

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'key_prefix': self.key_prefix,
            'tenant_id': self.tenant_id,
            'allowed_sites': self.allowed_sites,
            'scopes': self.scopes,
            'is_active': bool(self.is_active and not self.revoked),
            'revoked': bool(self.revoked),
            'last_used_at': safe_isoformat(self.last_used_at),
            'expires_at': safe_isoformat(self.expires_at),
            'created_at': safe_isoformat(self.created_at),
        }


class WebhookIntegration(BaseModel):
    """Outbound signed webhook connectors for ITSM (Jira, ServiceNow, GLPI, PagerDuty, Slack) and Billing."""
    __tablename__ = 'webhook_integrations'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    name = db.Column(db.String(100), nullable=False)
    connector_type = db.Column(db.String(32), default='generic', index=True)  # generic|slack|pagerduty|jira|servicenow|glpi|billing
    target_url = db.Column(db.String(500), nullable=False)
    secret_token = db.Column(db.String(255), nullable=True)
    events_json = db.Column(db.Text, nullable=True)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    is_active = db.Column(db.Boolean, default=True)
    last_triggered_at = db.Column(db.DateTime, nullable=True)
    last_status_code = db.Column(db.Integer, nullable=True)
    last_error = db.Column(db.String(300), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_deleted = db.Column(db.Boolean, default=False, nullable=False)
    deleted_at = db.Column(db.DateTime, nullable=True)

    @property
    def events(self):
        return json.loads(self.events_json) if self.events_json else ['*']

    @events.setter
    def events(self, value):
        self.events_json = json.dumps([str(x).strip() for x in (value or ['*']) if str(x).strip()])

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'connector_type': self.connector_type,
            'target_url': self.target_url,
            'has_secret': bool(self.secret_token),
            'events': self.events,
            'tenant_id': self.tenant_id,
            'is_active': bool(self.is_active),
            'last_triggered_at': safe_isoformat(self.last_triggered_at),
            'last_status_code': self.last_status_code,
            'last_error': self.last_error or '',
            'created_at': safe_isoformat(self.created_at),
        }


class SyntheticProbe(BaseModel):
    """Synthetic HTTP/TCP/DNS/TLS certificate expiry active probes."""
    __tablename__ = 'synthetic_probes'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    probe_type = db.Column(db.String(16), nullable=False, default='http')  # http|tcp|dns|tls
    target = db.Column(db.String(300), nullable=False)
    expected_status = db.Column(db.Integer, default=200)
    tls_warn_days = db.Column(db.Integer, default=14)
    interval_seconds = db.Column(db.Integer, default=60)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    last_status = db.Column(db.String(20), default='PENDING')  # UP|WARNING|DOWN|PENDING
    last_latency_ms = db.Column(db.Float, nullable=True)
    tls_days_remaining = db.Column(db.Integer, nullable=True)
    last_error = db.Column(db.String(300), nullable=True)
    last_checked_at = db.Column(db.DateTime, nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_deleted = db.Column(db.Boolean, default=False, nullable=False)
    deleted_at = db.Column(db.DateTime, nullable=True)

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'probe_type': self.probe_type,
            'target': self.target,
            'expected_status': self.expected_status or 200,
            'tls_warn_days': self.tls_warn_days or 14,
            'interval_seconds': self.interval_seconds or 60,
            'tenant_id': self.tenant_id,
            'last_status': self.last_status or 'PENDING',
            'last_latency_ms': safe_round(self.last_latency_ms, 2),
            'tls_days_remaining': self.tls_days_remaining,
            'last_error': self.last_error or '',
            'last_checked_at': safe_isoformat(self.last_checked_at),
            'is_active': bool(self.is_active),
        }


class TopologyLink(BaseModel):
    """Discovered LLDP/CDP/Bridge/ARP L2/L3 adjacency links between network devices."""
    __tablename__ = 'topology_links'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    source_device_id = db.Column(db.Integer, db.ForeignKey('network_devices.id', ondelete='CASCADE'), nullable=True, index=True)
    target_device_id = db.Column(db.Integer, db.ForeignKey('network_devices.id', ondelete='SET NULL'), nullable=True, index=True)
    source_discovered_device_id = db.Column(db.Integer, nullable=True, index=True)
    target_discovered_device_id = db.Column(db.Integer, nullable=True, index=True)
    discovery_job_id = db.Column(db.Integer, nullable=True, index=True)
    source_port = db.Column(db.String(100), nullable=True)
    target_port = db.Column(db.String(100), nullable=True)
    target_sysname = db.Column(db.String(150), nullable=False)
    protocol = db.Column(db.String(24), default='LLDP')
    link_type = db.Column(db.String(32), default='physical_neighbor')  # physical_neighbor|bridge_forwarding|arp_inferred|routing_inferred
    confidence = db.Column(db.Float, default=0.95)
    is_confirmed = db.Column(db.Boolean, default=True, nullable=False)
    metadata_json = db.Column(db.Text, nullable=True)
    discovered_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    last_verified_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_deleted = db.Column(db.Boolean, default=False, nullable=False)
    deleted_at = db.Column(db.DateTime, nullable=True)

    source_device = db.relationship('NetworkDevice', foreign_keys=[source_device_id])
    target_device = db.relationship('NetworkDevice', foreign_keys=[target_device_id])

    def to_dict(self):
        return {
            'id': self.id,
            'source_device_id': self.source_device_id,
            'source_device_name': self.source_device.name if self.source_device else None,
            'target_device_id': self.target_device_id,
            'target_device_name': self.target_device.name if self.target_device else self.target_sysname,
            'source_discovered_device_id': self.source_discovered_device_id,
            'target_discovered_device_id': self.target_discovered_device_id,
            'discovery_job_id': self.discovery_job_id,
            'source_port': self.source_port or '',
            'target_port': self.target_port or '',
            'target_sysname': self.target_sysname,
            'protocol': self.protocol or 'LLDP',
            'link_type': self.link_type or ('physical_neighbor' if self.is_confirmed else 'arp_inferred'),
            'confidence': safe_round(self.confidence, 2) if self.confidence is not None else 0.95,
            'is_confirmed': bool(self.is_confirmed if self.is_confirmed is not None else True),
            'discovered_at': safe_isoformat(self.discovered_at),
            'last_verified_at': safe_isoformat(self.last_verified_at or self.discovered_at),
        }


class TenantBranding(BaseModel):
    """White-label branding settings for MSP / LCO multi-tenant portals and SLA PDF reports."""
    __tablename__ = 'tenant_branding'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    tenant_key = db.Column(db.String(64), unique=True, nullable=False, default='default', index=True)
    org_name = db.Column(db.String(120), default='OrbiNMS')
    primary_color = db.Column(db.String(20), default='#fc012e')
    logo_url = db.Column(db.String(300), default='/assets/images/joitex-icon.png')
    support_email = db.Column(db.String(120), default='noc@orbinms.local')
    footer_text = db.Column(db.String(200), default='Carrier Optical & IP Network Operations')
    custom_domain = db.Column(db.String(150), nullable=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    is_deleted = db.Column(db.Boolean, default=False, nullable=False)
    deleted_at = db.Column(db.DateTime, nullable=True)

    def to_dict(self):
        return {
            'id': self.id,
            'tenant_key': self.tenant_key,
            'org_name': self.org_name or 'OrbiNMS',
            'primary_color': self.primary_color or '#fc012e',
            'logo_url': self.logo_url or '/assets/images/joitex-icon.png',
            'support_email': self.support_email or 'noc@orbinms.local',
            'footer_text': self.footer_text or 'Carrier Optical & IP Network Operations',
            'custom_domain': self.custom_domain or '',
            'updated_at': safe_isoformat(self.updated_at),
        }


class DeviceWriteAuditLog(BaseModel):
    """Immutable audit log for all multi-vendor RW operations (SNMP SET, SSH CLI, REST API)."""
    __tablename__ = 'device_write_audit_logs'
    __table_args__ = (
        db.Index('idx_write_audit_dev_time', 'device_id', 'created_at'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    device_id = db.Column(db.Integer, db.ForeignKey('network_devices.id', ondelete='SET NULL'), nullable=True, index=True)
    device_name = db.Column(db.String(120), nullable=True)
    device_ip = db.Column(db.String(64), nullable=True)
    user_id = db.Column(db.Integer, nullable=True)
    user_name = db.Column(db.String(120), default='System')
    transport = db.Column(db.String(30), default='snmp_set') # snmp_set, ssh_cli, rest_api
    operation = db.Column(db.String(80), nullable=False)
    target_oid = db.Column(db.String(160), nullable=True)
    mib_symbol = db.Column(db.String(180), nullable=True)
    value_type = db.Column(db.String(40), nullable=True)
    old_value = db.Column(db.Text, nullable=True)
    new_value = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(30), default='success') # success, failed, dry_run, blocked
    reason = db.Column(db.Text, nullable=True)
    error_message = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    def to_dict(self):
        return {
            'id': self.id,
            'device_id': self.device_id,
            'device_name': self.device_name or '',
            'device_ip': self.device_ip or '',
            'user_id': self.user_id,
            'user_name': self.user_name or 'System',
            'transport': self.transport or 'snmp_set',
            'operation': self.operation,
            'target_oid': self.target_oid or '',
            'mib_symbol': self.mib_symbol or '',
            'value_type': self.value_type or '',
            'old_value': self.old_value,
            'new_value': self.new_value,
            'status': self.status,
            'reason': self.reason or '',
            'error_message': self.error_message or '',
            'created_at': safe_isoformat(self.created_at),
        }


class ONUTrafficMetric(BaseModel):
    """Per-ONU historical speed, peak burst, PPS, and byte-delta snapshots."""
    __tablename__ = 'onu_traffic_metrics'
    __mapper_args__ = {'confirm_deleted_rows': False}
    __table_args__ = (
        db.Index('idx_onu_tr_onu_created', 'onu_id', 'created_at'),
        db.Index('idx_onu_tr_olt_created', 'olt_id', 'created_at'),
        {'extend_existing': True}
    )

    id = db.Column(db.BigInteger().with_variant(db.Integer, "sqlite"), primary_key=True, autoincrement=True)
    onu_id = db.Column(db.Integer, db.ForeignKey('olt_onus.id', ondelete='CASCADE'), nullable=False, index=True)
    olt_id = db.Column(db.Integer, db.ForeignKey('network_devices.id', ondelete='CASCADE'), nullable=False, index=True)
    rx_rate_mbps = db.Column(db.Float, default=0.0)
    tx_rate_mbps = db.Column(db.Float, default=0.0)
    rx_peak_mbps = db.Column(db.Float, default=0.0)
    tx_peak_mbps = db.Column(db.Float, default=0.0)
    rx_pps = db.Column(db.Integer, default=0)
    tx_pps = db.Column(db.Integer, default=0)
    rx_peak_pps = db.Column(db.Integer, default=0)
    tx_peak_pps = db.Column(db.Integer, default=0)
    rx_bytes = db.Column(db.BigInteger, default=0)
    tx_bytes = db.Column(db.BigInteger, default=0)
    rx_delta_bytes = db.Column(db.BigInteger, default=0)
    tx_delta_bytes = db.Column(db.BigInteger, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    def to_dict(self):
        return {
            'id': self.id,
            'onu_id': self.onu_id,
            'olt_id': self.olt_id,
            'rx_rate_mbps': safe_round(self.rx_rate_mbps, 3) or 0.0,
            'tx_rate_mbps': safe_round(self.tx_rate_mbps, 3) or 0.0,
            'rx_peak_mbps': safe_round(self.rx_peak_mbps, 3) or 0.0,
            'tx_peak_mbps': safe_round(self.tx_peak_mbps, 3) or 0.0,
            'rx_pps': int(self.rx_pps or 0),
            'tx_pps': int(self.tx_pps or 0),
            'rx_peak_pps': int(self.rx_peak_pps or 0),
            'tx_peak_pps': int(self.tx_peak_pps or 0),
            'rx_bytes': int(self.rx_bytes or 0),
            'tx_bytes': int(self.tx_bytes or 0),
            'rx_delta_bytes': int(self.rx_delta_bytes or 0),
            'tx_delta_bytes': int(self.tx_delta_bytes or 0),
            'created_at': safe_isoformat(self.created_at),
        }


class OLTPonPerfMetric(BaseModel):
    """Per-PON port historical speed, utilization, data usage, packet mix, and error snapshots."""
    __tablename__ = 'olt_pon_perf_metrics'
    __mapper_args__ = {'confirm_deleted_rows': False}
    __table_args__ = (
        db.Index('idx_pon_perf_olt_port_ts', 'olt_id', 'pon_index', 'created_at'),
        db.Index('idx_pon_perf_created', 'created_at'),
        {'extend_existing': True}
    )

    id = db.Column(db.BigInteger().with_variant(db.Integer, "sqlite"), primary_key=True, autoincrement=True)
    olt_id = db.Column(db.Integer, db.ForeignKey('network_devices.id', ondelete='CASCADE'), nullable=False, index=True)
    pon_port_id = db.Column(db.Integer, db.ForeignKey('olt_pon_ports.id', ondelete='SET NULL'), nullable=True, index=True)
    pon_index = db.Column(db.Integer, nullable=False, default=1)
    port_name = db.Column(db.String(50), nullable=False, default='GPON0/1')
    down_speed_mbps = db.Column(db.Float, default=0.0)
    up_speed_mbps = db.Column(db.Float, default=0.0)
    down_max_mbps = db.Column(db.Float, default=0.0)
    up_max_mbps = db.Column(db.Float, default=0.0)
    down_util_pct = db.Column(db.Float, default=0.0)
    up_util_pct = db.Column(db.Float, default=0.0)
    down_bytes = db.Column(db.BigInteger, default=0)
    up_bytes = db.Column(db.BigInteger, default=0)
    down_delta_bytes = db.Column(db.BigInteger, default=0)
    up_delta_bytes = db.Column(db.BigInteger, default=0)
    unicast_pkts_delta = db.Column(db.BigInteger, default=0)
    broadcast_pkts_delta = db.Column(db.BigInteger, default=0)
    multicast_pkts_delta = db.Column(db.BigInteger, default=0)
    crc_errors_delta = db.Column(db.BigInteger, default=0)
    drops_delta = db.Column(db.BigInteger, default=0)
    collisions_delta = db.Column(db.BigInteger, default=0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    def to_dict(self):
        return {
            'id': self.id,
            'olt_id': self.olt_id,
            'pon_port_id': self.pon_port_id,
            'pon_index': self.pon_index,
            'port_name': self.port_name,
            'down_speed_mbps': safe_round(self.down_speed_mbps, 3) or 0.0,
            'up_speed_mbps': safe_round(self.up_speed_mbps, 3) or 0.0,
            'down_max_mbps': safe_round(self.down_max_mbps, 3) or 0.0,
            'up_max_mbps': safe_round(self.up_max_mbps, 3) or 0.0,
            'down_util_pct': safe_round(self.down_util_pct, 2) or 0.0,
            'up_util_pct': safe_round(self.up_util_pct, 2) or 0.0,
            'down_bytes': int(self.down_bytes or 0),
            'up_bytes': int(self.up_bytes or 0),
            'down_delta_bytes': int(self.down_delta_bytes or 0),
            'up_delta_bytes': int(self.up_delta_bytes or 0),
            'unicast_pkts_delta': int(self.unicast_pkts_delta or 0),
            'broadcast_pkts_delta': int(self.broadcast_pkts_delta or 0),
            'multicast_pkts_delta': int(self.multicast_pkts_delta or 0),
            'crc_errors_delta': int(self.crc_errors_delta or 0),
            'drops_delta': int(self.drops_delta or 0),
            'collisions_delta': int(self.collisions_delta or 0),
            'created_at': safe_isoformat(self.created_at),
        }


class OrbiInteractionLog(BaseModel):
    """Persisted Orbi assistant Q&A interactions and operator feedback for accuracy tuning."""
    __tablename__ = 'orbi_interaction_logs'
    __table_args__ = (
        db.Index('idx_orbi_log_user_created', 'user_id', 'created_at'),
        db.Index('idx_orbi_log_intent_fb', 'intent', 'feedback'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, nullable=True, index=True)
    username = db.Column(db.String(120), nullable=True)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    page_key = db.Column(db.String(64), nullable=True)
    device_id = db.Column(db.Integer, db.ForeignKey('network_devices.id', ondelete='SET NULL'), nullable=True, index=True)
    onu_id = db.Column(db.Integer, nullable=True)
    question = db.Column(db.Text, nullable=False)
    intent = db.Column(db.String(50), nullable=False)
    confidence = db.Column(db.Float, default=0.0)
    response_state = db.Column(db.String(24), default='idle')
    reply_summary = db.Column(db.String(600), nullable=True)
    feedback = db.Column(db.String(24), nullable=True)  # helpful, not_helpful
    actual_root_cause = db.Column(db.String(255), nullable=True)
    resolved_by_orbi = db.Column(db.Boolean, default=False, nullable=False)
    client = db.Column(db.String(20), nullable=True)  # web, mobile
    data_scope = db.Column(db.String(32), nullable=True)  # summary, on_demand_detail, playbook
    analyzer_used = db.Column(db.String(64), nullable=True)
    latency_ms = db.Column(db.Float, nullable=True)
    feedback_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'username': self.username or '',
            'tenant_id': self.tenant_id,
            'page_key': self.page_key or '',
            'device_id': self.device_id,
            'onu_id': self.onu_id,
            'question': self.question,
            'intent': self.intent,
            'confidence': safe_float(self.confidence),
            'response_state': self.response_state or 'idle',
            'reply_summary': self.reply_summary or '',
            'feedback': self.feedback,
            'actual_root_cause': self.actual_root_cause or '',
            'resolved_by_orbi': bool(self.resolved_by_orbi),
            'client': self.client or 'web',
            'data_scope': self.data_scope or 'summary',
            'analyzer_used': self.analyzer_used or '',
            'latency_ms': safe_float(self.latency_ms),
            'feedback_at': safe_isoformat(self.feedback_at),
            'created_at': safe_isoformat(self.created_at),
        }


class OltSnmpWalkSubmission(BaseModel):
    """One-time SNMP walk capture submitted by an ISP/operator per OLT for vendor onboarding."""
    __tablename__ = 'olt_snmp_walk_submissions'
    __table_args__ = (
        db.UniqueConstraint('olt_id', name='uq_olt_snmp_walk_once'),
        db.Index('ix_olt_walk_sub_tenant_vendor', 'tenant_id', 'vendor', 'status'),
        {'extend_existing': True},
    )

    id = db.Column(db.Integer, primary_key=True)
    olt_id = db.Column(db.Integer, db.ForeignKey('network_devices.id', ondelete='SET NULL'), nullable=True, index=True)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    submitted_by_user_id = db.Column(db.Integer, nullable=True)
    submitted_by_name = db.Column(db.String(120), nullable=True)
    isp_name = db.Column(db.String(160), nullable=True)
    olt_name = db.Column(db.String(160), nullable=True)
    vendor = db.Column(db.String(80), nullable=False, default='Unknown')
    model = db.Column(db.String(120), nullable=True)
    sys_object_id = db.Column(db.String(160), nullable=True)
    sys_descr = db.Column(db.String(500), nullable=True)
    enterprise_oid = db.Column(db.String(120), nullable=True)
    oid_count = db.Column(db.Integer, nullable=False, default=0)
    walk_source = db.Column(db.String(32), nullable=False, default='live_olt')  # live_olt | uploaded_file
    walk_payload = db.Column(db.Text, nullable=False)
    walk_sha256 = db.Column(db.String(64), nullable=False)
    status = db.Column(db.String(24), nullable=False, default='submitted')  # submitted | reviewed | verified
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    is_deleted = db.Column(db.Boolean, default=False, nullable=False)

    def get_walk_text(self) -> str:
        from app.utils.walk_storage import read_walk_text
        return read_walk_text(self.walk_payload)

    def iter_preview_lines(self, limit: int = 200):
        from app.utils.walk_storage import iter_walk_preview_lines
        return iter_walk_preview_lines(self.walk_payload, limit=limit)

    def stream_chunks(self, chunk_size: int = 65536):
        from app.utils.walk_storage import stream_walk_chunks
        return stream_walk_chunks(self.walk_payload, chunk_size=chunk_size)

    def to_dict(self, include_payload: bool = False):
        res = {
            'id': self.id,
            'olt_id': self.olt_id,
            'tenant_id': self.tenant_id,
            'submitted_by_user_id': self.submitted_by_user_id,
            'submitted_by_name': self.submitted_by_name or '',
            'isp_name': self.isp_name or '',
            'olt_name': self.olt_name or '',
            'vendor': self.vendor or '',
            'model': self.model or '',
            'sys_object_id': self.sys_object_id or '',
            'sys_descr': self.sys_descr or '',
            'enterprise_oid': self.enterprise_oid or '',
            'oid_count': int(self.oid_count or 0),
            'walk_source': self.walk_source or 'live_olt',
            'walk_sha256': self.walk_sha256 or '',
            'status': self.status or 'submitted',
            'created_at': safe_isoformat(self.created_at),
        }
        if include_payload:
            res['walk_payload'] = self.get_walk_text()
        return res




