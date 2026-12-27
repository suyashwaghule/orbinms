"""SQLAlchemy models for Automatic Network Discovery & Topology Engine."""

import json
import uuid
from datetime import datetime
from sqlalchemy.orm import synonym

from app import db
from app.crypto_utils import encrypt_credential, decrypt_credential
from app.models import BaseModel
from app.utils_time import format_iso_ist


def _safe_iso(dt):
    if dt is None:
        return None
    try:
        return format_iso_ist(dt)
    except Exception:
        return dt.isoformat()


def _safe_json_loads(raw, default):
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default


class DiscoveryCredential(BaseModel):
    """Encrypted SNMPv2c / SNMPv3 credential profile for network discovery."""
    __tablename__ = 'discovery_credentials'
    __table_args__ = {'extend_existing': True}

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, index=True)
    description = db.Column(db.String(255), nullable=True)
    snmp_version = db.Column(db.String(10), nullable=False, default='v2c')  # v2c|v3
    snmp_port = db.Column(db.Integer, nullable=False, default=161)

    _community = db.Column('community', db.String(255), nullable=True)
    _rw_community = db.Column('rw_community', db.String(255), nullable=True)
    v3_username = db.Column(db.String(120), nullable=True)
    v3_auth_proto = db.Column(db.String(20), default='SHA256')
    _v3_auth_password = db.Column('v3_auth_password', db.String(255), nullable=True)
    v3_priv_proto = db.Column(db.String(20), default='AES128')
    _v3_priv_password = db.Column('v3_priv_password', db.String(255), nullable=True)
    v3_sec_level = db.Column(db.String(20), default='authPriv')  # noAuthNoPriv|authNoPriv|authPriv
    v3_context_name = db.Column(db.String(100), nullable=True)
    ssh_port = db.Column(db.Integer, nullable=False, default=22)
    ssh_username = db.Column(db.String(120), nullable=True)
    _ssh_password = db.Column('ssh_password', db.String(255), nullable=True)
    default_monitoring_mode = db.Column(db.String(32), nullable=False, default='snmp_ro')

    is_default = db.Column(db.Boolean, default=False, nullable=False)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @property
    def community(self):
        return decrypt_credential(self._community)

    @community.setter
    def community(self, value):
        self._community = encrypt_credential(value) if value else None

    community = synonym('_community', descriptor=community)

    @property
    def rw_community(self):
        return decrypt_credential(self._rw_community)

    @rw_community.setter
    def rw_community(self, value):
        self._rw_community = encrypt_credential(value) if value else None

    rw_community = synonym('_rw_community', descriptor=rw_community)

    @property
    def ssh_password(self):
        return decrypt_credential(self._ssh_password)

    @ssh_password.setter
    def ssh_password(self, value):
        self._ssh_password = encrypt_credential(value) if value else None

    ssh_password = synonym('_ssh_password', descriptor=ssh_password)

    @property
    def v3_auth_password(self):
        return decrypt_credential(self._v3_auth_password)

    @v3_auth_password.setter
    def v3_auth_password(self, value):
        self._v3_auth_password = encrypt_credential(value) if value else None

    v3_auth_password = synonym('_v3_auth_password', descriptor=v3_auth_password)

    @property
    def v3_priv_password(self):
        return decrypt_credential(self._v3_priv_password)

    @v3_priv_password.setter
    def v3_priv_password(self, value):
        self._v3_priv_password = encrypt_credential(value) if value else None

    v3_priv_password = synonym('_v3_priv_password', descriptor=v3_priv_password)

    def to_dict(self):
        # Security: Never serialize plaintext SNMP communities or SNMPv3 keys.
        return {
            'id': self.id,
            'name': self.name,
            'description': self.description or '',
            'snmp_version': self.snmp_version or 'v2c',
            'snmp_port': int(self.snmp_port or 161),
            'has_community': bool(self._community),
            'has_rw_community': bool(self._rw_community),
            'v3_username': self.v3_username or '',
            'v3_auth_proto': self.v3_auth_proto or 'SHA256',
            'has_v3_auth_password': bool(self._v3_auth_password),
            'v3_priv_proto': self.v3_priv_proto or 'AES128',
            'has_v3_priv_password': bool(self._v3_priv_password),
            'v3_sec_level': self.v3_sec_level or 'authPriv',
            'v3_context_name': self.v3_context_name or '',
            'ssh_port': int(getattr(self, 'ssh_port', 22) or 22),
            'ssh_username': getattr(self, 'ssh_username', '') or '',
            'has_ssh_password': bool(getattr(self, '_ssh_password', None)),
            'default_monitoring_mode': getattr(self, 'default_monitoring_mode', 'snmp_ro') or 'snmp_ro',
            'is_default': bool(self.is_default),
            'tenant_id': self.tenant_id,
            'created_at': _safe_iso(self.created_at),
            'updated_at': _safe_iso(self.updated_at),
        }


class DiscoverySubnet(BaseModel):
    """Authorized discovery subnets and controlled routing-table expansion policies."""
    __tablename__ = 'discovery_subnets'
    __table_args__ = (
        db.UniqueConstraint('cidr', 'scope_key', name='uq_discovery_subnet_cidr_scope'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    cidr = db.Column(db.String(64), nullable=False, index=True)
    name = db.Column(db.String(120), nullable=True)
    site = db.Column(db.String(120), nullable=True, index=True)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    scope_key = db.Column(db.String(64), nullable=False, default='global')
    source = db.Column(db.String(32), nullable=False, default='manual')  # manual|routing_discovered
    discovered_via_device_id = db.Column(db.Integer, nullable=True)
    parent_subnet_id = db.Column(db.Integer, nullable=True)
    credential_id = db.Column(db.Integer, db.ForeignKey('discovery_credentials.id', ondelete='SET NULL'), nullable=True)

    is_authorized = db.Column(db.Boolean, default=True, nullable=False, index=True)
    auto_expand = db.Column(db.Boolean, default=False, nullable=False)
    max_hosts = db.Column(db.Integer, default=1024, nullable=False)
    scan_count = db.Column(db.Integer, default=0, nullable=False)
    last_scanned_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'cidr': self.cidr,
            'name': self.name or self.cidr,
            'site': self.site or '',
            'tenant_id': self.tenant_id,
            'source': self.source or 'manual',
            'discovered_via_device_id': self.discovered_via_device_id,
            'parent_subnet_id': self.parent_subnet_id,
            'credential_id': self.credential_id,
            'is_authorized': bool(self.is_authorized),
            'auto_expand': bool(self.auto_expand),
            'max_hosts': int(self.max_hosts or 1024),
            'scan_count': int(self.scan_count or 0),
            'last_scanned_at': _safe_iso(self.last_scanned_at),
            'created_at': _safe_iso(self.created_at),
        }


class DiscoveryJob(BaseModel):
    """Persistent state of an Auto Discovery scan job surviving worker restarts."""
    __tablename__ = 'discovery_jobs'
    __table_args__ = (
        db.Index('idx_disc_job_status_created', 'status', 'created_at'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    job_uuid = db.Column(db.String(64), unique=True, nullable=False, default=lambda: str(uuid.uuid4()))
    name = db.Column(db.String(150), nullable=False)
    targets_json = db.Column(db.Text, nullable=False)  # list of IP / CIDR / range strings
    snmp_version = db.Column(db.String(10), nullable=False, default='v2c')
    credential_id = db.Column(db.Integer, db.ForeignKey('discovery_credentials.id', ondelete='SET NULL'), nullable=True)
    scan_methods_json = db.Column(db.Text, nullable=False, default='["icmp","arp","tcp","snmp","lldp","cdp","bridge","routing"]')
    timeout_sec = db.Column(db.Float, nullable=False, default=2.5)
    retries = db.Column(db.Integer, nullable=False, default=1)
    max_concurrency = db.Column(db.Integer, nullable=False, default=32)
    schedule_cron = db.Column(db.String(64), nullable=True)
    schedule_interval_minutes = db.Column(db.Integer, nullable=True)
    next_run_at = db.Column(db.DateTime, nullable=True, index=True)
    auto_expand_subnets = db.Column(db.Boolean, default=False, nullable=False)
    auto_import_policy_json = db.Column(db.Text, nullable=True)

    status = db.Column(db.String(24), nullable=False, default='PENDING', index=True)  # PENDING|RUNNING|PAUSED|CANCELLED|COMPLETED|FAILED|INTERRUPTED
    current_phase = db.Column(db.String(64), nullable=False, default='QUEUED')
    current_subnet = db.Column(db.String(120), nullable=True)
    total_ips = db.Column(db.Integer, nullable=False, default=0)
    scanned_ips = db.Column(db.Integer, nullable=False, default=0)
    active_hosts = db.Column(db.Integer, nullable=False, default=0)
    snmp_responsive = db.Column(db.Integer, nullable=False, default=0)
    identified_devices = db.Column(db.Integer, nullable=False, default=0)
    failed_queries = db.Column(db.Integer, nullable=False, default=0)
    progress_pct = db.Column(db.Float, nullable=False, default=0.0)
    error_message = db.Column(db.String(500), nullable=True)

    site = db.Column(db.String(120), nullable=True)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    created_by = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=True)
    started_at = db.Column(db.DateTime, nullable=True)
    completed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @property
    def targets(self):
        return _safe_json_loads(self.targets_json, [])

    @targets.setter
    def targets(self, value):
        self.targets_json = json.dumps(list(value or []))

    @property
    def scan_methods(self):
        return _safe_json_loads(self.scan_methods_json, ['icmp', 'arp', 'tcp', 'snmp', 'lldp', 'cdp', 'bridge'])

    @scan_methods.setter
    def scan_methods(self, value):
        self.scan_methods_json = json.dumps(list(value or []))

    @property
    def auto_import_policy(self):
        return _safe_json_loads(self.auto_import_policy_json, {})

    @auto_import_policy.setter
    def auto_import_policy(self, value):
        self.auto_import_policy_json = json.dumps(value or {})

    def to_dict(self):
        return {
            'id': self.id,
            'job_uuid': self.job_uuid,
            'name': self.name,
            'targets': self.targets,
            'snmp_version': self.snmp_version,
            'credential_id': self.credential_id,
            'scan_methods': self.scan_methods,
            'timeout_sec': self.timeout_sec,
            'retries': self.retries,
            'max_concurrency': self.max_concurrency,
            'schedule_cron': self.schedule_cron or '',
            'schedule_interval_minutes': self.schedule_interval_minutes,
            'next_run_at': _safe_iso(self.next_run_at),
            'auto_expand_subnets': bool(self.auto_expand_subnets),
            'auto_import_policy': self.auto_import_policy,
            'status': self.status,
            'current_phase': self.current_phase,
            'current_subnet': self.current_subnet or '',
            'total_ips': int(self.total_ips or 0),
            'scanned_ips': int(self.scanned_ips or 0),
            'active_hosts': int(self.active_hosts or 0),
            'snmp_responsive': int(self.snmp_responsive or 0),
            'identified_devices': int(self.identified_devices or 0),
            'failed_queries': int(self.failed_queries or 0),
            'progress_pct': round(float(self.progress_pct or 0.0), 1),
            'error_message': self.error_message or '',
            'site': self.site or '',
            'tenant_id': self.tenant_id,
            'started_at': _safe_iso(self.started_at),
            'completed_at': _safe_iso(self.completed_at),
            'created_at': _safe_iso(self.created_at),
            'updated_at': _safe_iso(self.updated_at),
        }


class DiscoveredDevice(BaseModel):
    """Deduplicated inventory of automatically discovered network devices."""
    __tablename__ = 'discovered_devices'
    __table_args__ = (
        db.UniqueConstraint('ip_address', 'scope_key', name='uq_discovered_device_ip_scope'),
        db.Index('idx_disc_dev_vendor_type', 'vendor', 'device_type'),
        db.Index('idx_disc_dev_import_status', 'import_status', 'ignored'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    last_job_id = db.Column(db.Integer, db.ForeignKey('discovery_jobs.id', ondelete='SET NULL'), nullable=True, index=True)
    ip_address = db.Column(db.String(64), nullable=False, index=True)
    mac_address = db.Column(db.String(64), nullable=True, index=True)
    hostname = db.Column(db.String(150), nullable=True)
    sys_name = db.Column(db.String(150), nullable=True)
    sys_descr = db.Column(db.Text, nullable=True)
    sys_object_id = db.Column(db.String(200), nullable=True)
    sys_location = db.Column(db.String(255), nullable=True)
    sys_contact = db.Column(db.String(255), nullable=True)
    uptime_seconds = db.Column(db.BigInteger, nullable=True)

    vendor = db.Column(db.String(80), nullable=False, default='Unknown')
    model = db.Column(db.String(120), nullable=False, default='Unknown')
    device_type = db.Column(db.String(50), nullable=False, default='Unknown Device')
    classification_confidence = db.Column(db.Float, nullable=False, default=0.0)
    evidence_json = db.Column(db.Text, nullable=True)

    snmp_status = db.Column(db.String(32), nullable=False, default='UNPROBED')  # RESPONSIVE|UNREACHABLE|AUTH_FAILED|UNPROBED
    snmp_version_used = db.Column(db.String(10), nullable=True)
    credential_id = db.Column(db.Integer, db.ForeignKey('discovery_credentials.id', ondelete='SET NULL'), nullable=True)
    availability = db.Column(db.String(24), nullable=False, default='ONLINE')  # ONLINE|OFFLINE|PING_UNAVAILABLE
    latency_ms = db.Column(db.Float, nullable=True)
    discovery_method = db.Column(db.String(64), nullable=False, default='ICMP')
    subnet_cidr = db.Column(db.String(64), nullable=True, index=True)
    site = db.Column(db.String(120), nullable=True, index=True)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    scope_key = db.Column(db.String(64), nullable=False, default='global')

    monitoring_device_id = db.Column(db.Integer, db.ForeignKey('network_devices.id', ondelete='SET NULL'), nullable=True, index=True)
    import_status = db.Column(db.String(24), nullable=False, default='NEW')  # NEW|IMPORTED|IGNORED|SYNCED
    ignored = db.Column(db.Boolean, default=False, nullable=False)
    is_new = db.Column(db.Boolean, default=True, nullable=False)

    first_discovered_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    last_discovered_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)
    last_rescan_at = db.Column(db.DateTime, nullable=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    interfaces = db.relationship(
        'DiscoveryInterface',
        backref='discovered_device',
        lazy='dynamic',
        cascade='all, delete-orphan'
    )
    neighbors = db.relationship(
        'DiscoveryNeighbor',
        backref='discovered_device',
        lazy='dynamic',
        cascade='all, delete-orphan'
    )

    @property
    def evidence(self):
        return _safe_json_loads(self.evidence_json, [])

    @evidence.setter
    def evidence(self, value):
        self.evidence_json = json.dumps(list(value or []))

    def to_dict(self, include_details=False):
        from app.monitoring.v2.vendors.profiles import get_device_support_status
        support_info = get_device_support_status(
            vendor=self.vendor,
            device_type=self.device_type,
            sys_object_id=self.sys_object_id,
        )
        data = {
            'id': self.id,
            'last_job_id': self.last_job_id,
            'ip_address': self.ip_address,
            'mac_address': self.mac_address or '',
            'hostname': self.hostname or self.sys_name or self.ip_address,
            'sys_name': self.sys_name or '',
            'sys_descr': self.sys_descr or '',
            'sys_object_id': self.sys_object_id or '',
            'sys_location': self.sys_location or '',
            'sys_contact': self.sys_contact or '',
            'uptime_seconds': self.uptime_seconds,
            'vendor': self.vendor or 'Unknown',
            'model': self.model or 'Unknown',
            'device_type': self.device_type or 'Unknown Device',
            'support_tier': support_info['support_tier'],
            'support_label': support_info['support_label'],
            'classification_confidence': round(float(self.classification_confidence or 0.0), 2),
            'evidence': self.evidence,
            'snmp_status': self.snmp_status or 'UNPROBED',
            'snmp_version_used': self.snmp_version_used or '',
            'credential_id': self.credential_id,
            'availability': self.availability or 'OFFLINE',
            'latency_ms': round(float(self.latency_ms), 2) if self.latency_ms is not None else None,
            'discovery_method': self.discovery_method or 'ICMP',
            'subnet_cidr': self.subnet_cidr or '',
            'site': self.site or '',
            'tenant_id': self.tenant_id,
            'monitoring_device_id': self.monitoring_device_id,
            'import_status': self.import_status or 'NEW',
            'ignored': bool(self.ignored),
            'is_new': bool(self.is_new),
            'first_discovered_at': _safe_iso(self.first_discovered_at),
            'last_discovered_at': _safe_iso(self.last_discovered_at),
            'last_rescan_at': _safe_iso(self.last_rescan_at),
        }
        if include_details:
            data['interfaces'] = [
                i.to_dict() for i in self.interfaces.filter_by(is_deleted=False).order_by(DiscoveryInterface.if_index).all()
            ]
            data['neighbors'] = [
                n.to_dict() for n in self.neighbors.filter_by(is_deleted=False).all()
            ]
        return data


class DiscoveryInterface(BaseModel):
    """Discovered network interfaces (IF-MIB / IP-MIB) for a discovered device."""
    __tablename__ = 'discovery_interfaces'
    __table_args__ = (
        db.UniqueConstraint('discovered_device_id', 'if_index', name='uq_disc_iface_dev_idx'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    discovered_device_id = db.Column(db.Integer, db.ForeignKey('discovered_devices.id', ondelete='CASCADE'), nullable=False, index=True)
    if_index = db.Column(db.Integer, nullable=False)
    if_name = db.Column(db.String(100), nullable=True)
    if_descr = db.Column(db.String(160), nullable=True)
    if_alias = db.Column(db.String(200), nullable=True)
    mac_address = db.Column(db.String(64), nullable=True)
    ip_address = db.Column(db.String(64), nullable=True)
    subnet_mask = db.Column(db.String(64), nullable=True)
    oper_status = db.Column(db.String(24), default='unknown')
    admin_status = db.Column(db.String(24), default='unknown')
    speed_bps = db.Column(db.BigInteger, default=0)
    if_type = db.Column(db.Integer, nullable=True)
    vlan_id = db.Column(db.Integer, nullable=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        speed_mbps = round(float(self.speed_bps or 0) / 1_000_000.0, 2) if self.speed_bps else 0.0
        return {
            'id': self.id,
            'discovered_device_id': self.discovered_device_id,
            'if_index': self.if_index,
            'if_name': self.if_name or self.if_descr or f'if-{self.if_index}',
            'if_descr': self.if_descr or '',
            'if_alias': self.if_alias or '',
            'mac_address': self.mac_address or '',
            'ip_address': self.ip_address or '',
            'subnet_mask': self.subnet_mask or '',
            'oper_status': self.oper_status or 'unknown',
            'admin_status': self.admin_status or 'unknown',
            'speed_bps': int(self.speed_bps or 0),
            'speed_mbps': speed_mbps,
            'if_type': self.if_type,
            'vlan_id': self.vlan_id,
            'updated_at': _safe_iso(self.updated_at),
        }


class DiscoveryNeighbor(BaseModel):
    """Raw L2/L3 neighbor & FDB relationships collected from LLDP, CDP, Bridge MIB, ARP & Routing."""
    __tablename__ = 'discovery_neighbors'
    __table_args__ = (
        db.Index('idx_disc_nbr_dev_proto', 'discovered_device_id', 'protocol'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    discovered_device_id = db.Column(db.Integer, db.ForeignKey('discovered_devices.id', ondelete='CASCADE'), nullable=False, index=True)
    job_id = db.Column(db.Integer, db.ForeignKey('discovery_jobs.id', ondelete='SET NULL'), nullable=True)
    protocol = db.Column(db.String(24), nullable=False, index=True)  # LLDP|CDP|BRIDGE_MIB|ARP|ROUTING
    local_interface = db.Column(db.String(100), nullable=True)
    local_port_num = db.Column(db.Integer, nullable=True)
    remote_device_id_str = db.Column(db.String(160), nullable=True)
    remote_sys_name = db.Column(db.String(160), nullable=True)
    remote_port_id = db.Column(db.String(120), nullable=True)
    remote_port_desc = db.Column(db.String(160), nullable=True)
    remote_mgmt_ip = db.Column(db.String(64), nullable=True, index=True)
    remote_mac = db.Column(db.String(64), nullable=True, index=True)
    remote_platform = db.Column(db.String(160), nullable=True)
    remote_capabilities = db.Column(db.String(160), nullable=True)
    vlan_id = db.Column(db.Integer, nullable=True)
    confidence = db.Column(db.Float, nullable=False, default=0.9)
    is_confirmed = db.Column(db.Boolean, nullable=False, default=True)
    discovered_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'discovered_device_id': self.discovered_device_id,
            'job_id': self.job_id,
            'protocol': self.protocol,
            'local_interface': self.local_interface or '',
            'local_port_num': self.local_port_num,
            'remote_device_id_str': self.remote_device_id_str or '',
            'remote_sys_name': self.remote_sys_name or '',
            'remote_port_id': self.remote_port_id or '',
            'remote_port_desc': self.remote_port_desc or '',
            'remote_mgmt_ip': self.remote_mgmt_ip or '',
            'remote_mac': self.remote_mac or '',
            'remote_platform': self.remote_platform or '',
            'remote_capabilities': self.remote_capabilities or '',
            'vlan_id': self.vlan_id,
            'confidence': round(float(self.confidence or 0.0), 2),
            'is_confirmed': bool(self.is_confirmed),
            'discovered_at': _safe_iso(self.discovered_at),
        }


class DiscoveryHistory(BaseModel):
    """Immutable audit log & change history for discovery jobs, devices, and topology changes."""
    __tablename__ = 'discovery_history'
    __table_args__ = (
        db.Index('idx_disc_hist_created', 'created_at'),
        {'extend_existing': True}
    )

    id = db.Column(db.Integer, primary_key=True)
    job_id = db.Column(db.Integer, db.ForeignKey('discovery_jobs.id', ondelete='SET NULL'), nullable=True, index=True)
    discovered_device_id = db.Column(db.Integer, db.ForeignKey('discovered_devices.id', ondelete='SET NULL'), nullable=True, index=True)
    event_type = db.Column(db.String(48), nullable=False, index=True)
    summary = db.Column(db.String(300), nullable=False)
    details_json = db.Column(db.Text, nullable=True)
    actor = db.Column(db.String(100), nullable=True)
    tenant_id = db.Column(db.String(64), nullable=True, index=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    def to_dict(self):
        return {
            'id': self.id,
            'job_id': self.job_id,
            'discovered_device_id': self.discovered_device_id,
            'event_type': self.event_type,
            'summary': self.summary,
            'details': _safe_json_loads(self.details_json, {}),
            'actor': self.actor or 'system',
            'tenant_id': self.tenant_id,
            'created_at': _safe_iso(self.created_at),
        }
