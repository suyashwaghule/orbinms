"""auto discovery and network topology tables

Revision ID: e9a1c4b28f10
Revises: d7f3a2c19e04
Create Date: 2026-12-08 02:30:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'e9a1c4b28f10'
down_revision = 'd7f3a2c19e04'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'discovery_credentials',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('description', sa.String(length=255), nullable=True),
        sa.Column('snmp_version', sa.String(length=10), nullable=False, server_default='v2c'),
        sa.Column('snmp_port', sa.Integer(), nullable=False, server_default='161'),
        sa.Column('community', sa.String(length=255), nullable=True),
        sa.Column('v3_username', sa.String(length=120), nullable=True),
        sa.Column('v3_auth_proto', sa.String(length=20), nullable=True, server_default='SHA256'),
        sa.Column('v3_auth_password', sa.String(length=255), nullable=True),
        sa.Column('v3_priv_proto', sa.String(length=20), nullable=True, server_default='AES128'),
        sa.Column('v3_priv_password', sa.String(length=255), nullable=True),
        sa.Column('v3_sec_level', sa.String(length=20), nullable=True, server_default='authPriv'),
        sa.Column('v3_context_name', sa.String(length=100), nullable=True),
        sa.Column('is_default', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('tenant_id', sa.String(length=64), nullable=True),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('user.id'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_discovery_credentials_name', 'discovery_credentials', ['name'])
    op.create_index('ix_discovery_credentials_tenant_id', 'discovery_credentials', ['tenant_id'])

    op.create_table(
        'discovery_subnets',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('cidr', sa.String(length=64), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=True),
        sa.Column('site', sa.String(length=120), nullable=True),
        sa.Column('tenant_id', sa.String(length=64), nullable=True),
        sa.Column('scope_key', sa.String(length=64), nullable=False, server_default='global'),
        sa.Column('source', sa.String(length=32), nullable=False, server_default='manual'),
        sa.Column('discovered_via_device_id', sa.Integer(), nullable=True),
        sa.Column('parent_subnet_id', sa.Integer(), nullable=True),
        sa.Column('credential_id', sa.Integer(), sa.ForeignKey('discovery_credentials.id', ondelete='SET NULL'), nullable=True),
        sa.Column('is_authorized', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('auto_expand', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('max_hosts', sa.Integer(), nullable=False, server_default='1024'),
        sa.Column('scan_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('last_scanned_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
        sa.UniqueConstraint('cidr', 'scope_key', name='uq_discovery_subnet_cidr_scope'),
    )
    op.create_index('ix_discovery_subnets_cidr', 'discovery_subnets', ['cidr'])
    op.create_index('ix_discovery_subnets_site', 'discovery_subnets', ['site'])
    op.create_index('ix_discovery_subnets_tenant_id', 'discovery_subnets', ['tenant_id'])

    op.create_table(
        'discovery_jobs',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('job_uuid', sa.String(length=64), nullable=False, unique=True),
        sa.Column('name', sa.String(length=150), nullable=False),
        sa.Column('targets_json', sa.Text(), nullable=False),
        sa.Column('snmp_version', sa.String(length=10), nullable=False, server_default='v2c'),
        sa.Column('credential_id', sa.Integer(), sa.ForeignKey('discovery_credentials.id', ondelete='SET NULL'), nullable=True),
        sa.Column('scan_methods_json', sa.Text(), nullable=False),
        sa.Column('timeout_sec', sa.Float(), nullable=False, server_default='2.5'),
        sa.Column('retries', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('max_concurrency', sa.Integer(), nullable=False, server_default='32'),
        sa.Column('schedule_cron', sa.String(length=64), nullable=True),
        sa.Column('schedule_interval_minutes', sa.Integer(), nullable=True),
        sa.Column('next_run_at', sa.DateTime(), nullable=True),
        sa.Column('auto_expand_subnets', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('auto_import_policy_json', sa.Text(), nullable=True),
        sa.Column('status', sa.String(length=24), nullable=False, server_default='PENDING'),
        sa.Column('current_phase', sa.String(length=64), nullable=False, server_default='QUEUED'),
        sa.Column('current_subnet', sa.String(length=120), nullable=True),
        sa.Column('total_ips', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('scanned_ips', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('active_hosts', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('snmp_responsive', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('identified_devices', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('failed_queries', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('progress_pct', sa.Float(), nullable=False, server_default='0'),
        sa.Column('error_message', sa.String(length=500), nullable=True),
        sa.Column('site', sa.String(length=120), nullable=True),
        sa.Column('tenant_id', sa.String(length=64), nullable=True),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('user.id'), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=True),
        sa.Column('completed_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
    )
    op.create_index('idx_disc_job_status_created', 'discovery_jobs', ['status', 'created_at'])
    op.create_index('ix_discovery_jobs_status', 'discovery_jobs', ['status'])
    op.create_index('ix_discovery_jobs_tenant_id', 'discovery_jobs', ['tenant_id'])

    op.create_table(
        'discovered_devices',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('last_job_id', sa.Integer(), sa.ForeignKey('discovery_jobs.id', ondelete='SET NULL'), nullable=True),
        sa.Column('ip_address', sa.String(length=64), nullable=False),
        sa.Column('mac_address', sa.String(length=64), nullable=True),
        sa.Column('hostname', sa.String(length=150), nullable=True),
        sa.Column('sys_name', sa.String(length=150), nullable=True),
        sa.Column('sys_descr', sa.Text(), nullable=True),
        sa.Column('sys_object_id', sa.String(length=200), nullable=True),
        sa.Column('sys_location', sa.String(length=255), nullable=True),
        sa.Column('sys_contact', sa.String(length=255), nullable=True),
        sa.Column('uptime_seconds', sa.BigInteger(), nullable=True),
        sa.Column('vendor', sa.String(length=80), nullable=False, server_default='Unknown'),
        sa.Column('model', sa.String(length=120), nullable=False, server_default='Unknown'),
        sa.Column('device_type', sa.String(length=50), nullable=False, server_default='Unknown Device'),
        sa.Column('classification_confidence', sa.Float(), nullable=False, server_default='0'),
        sa.Column('evidence_json', sa.Text(), nullable=True),
        sa.Column('snmp_status', sa.String(length=32), nullable=False, server_default='UNPROBED'),
        sa.Column('snmp_version_used', sa.String(length=10), nullable=True),
        sa.Column('credential_id', sa.Integer(), sa.ForeignKey('discovery_credentials.id', ondelete='SET NULL'), nullable=True),
        sa.Column('availability', sa.String(length=24), nullable=False, server_default='ONLINE'),
        sa.Column('latency_ms', sa.Float(), nullable=True),
        sa.Column('discovery_method', sa.String(length=64), nullable=False, server_default='ICMP'),
        sa.Column('subnet_cidr', sa.String(length=64), nullable=True),
        sa.Column('site', sa.String(length=120), nullable=True),
        sa.Column('tenant_id', sa.String(length=64), nullable=True),
        sa.Column('scope_key', sa.String(length=64), nullable=False, server_default='global'),
        sa.Column('monitoring_device_id', sa.Integer(), sa.ForeignKey('network_devices.id', ondelete='SET NULL'), nullable=True),
        sa.Column('import_status', sa.String(length=24), nullable=False, server_default='NEW'),
        sa.Column('ignored', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('is_new', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('first_discovered_at', sa.DateTime(), nullable=False),
        sa.Column('last_discovered_at', sa.DateTime(), nullable=False),
        sa.Column('last_rescan_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
        sa.UniqueConstraint('ip_address', 'scope_key', name='uq_discovered_device_ip_scope'),
    )
    op.create_index('ix_discovered_devices_ip_address', 'discovered_devices', ['ip_address'])
    op.create_index('ix_discovered_devices_mac_address', 'discovered_devices', ['mac_address'])
    op.create_index('idx_disc_dev_vendor_type', 'discovered_devices', ['vendor', 'device_type'])
    op.create_index('idx_disc_dev_import_status', 'discovered_devices', ['import_status', 'ignored'])

    op.create_table(
        'discovery_interfaces',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('discovered_device_id', sa.Integer(), sa.ForeignKey('discovered_devices.id', ondelete='CASCADE'), nullable=False),
        sa.Column('if_index', sa.Integer(), nullable=False),
        sa.Column('if_name', sa.String(length=100), nullable=True),
        sa.Column('if_descr', sa.String(length=160), nullable=True),
        sa.Column('if_alias', sa.String(length=200), nullable=True),
        sa.Column('mac_address', sa.String(length=64), nullable=True),
        sa.Column('ip_address', sa.String(length=64), nullable=True),
        sa.Column('subnet_mask', sa.String(length=64), nullable=True),
        sa.Column('oper_status', sa.String(length=24), nullable=True, server_default='unknown'),
        sa.Column('admin_status', sa.String(length=24), nullable=True, server_default='unknown'),
        sa.Column('speed_bps', sa.BigInteger(), nullable=True, server_default='0'),
        sa.Column('if_type', sa.Integer(), nullable=True),
        sa.Column('vlan_id', sa.Integer(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
        sa.UniqueConstraint('discovered_device_id', 'if_index', name='uq_disc_iface_dev_idx'),
    )
    op.create_index('ix_discovery_interfaces_discovered_device_id', 'discovery_interfaces', ['discovered_device_id'])

    op.create_table(
        'discovery_neighbors',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('discovered_device_id', sa.Integer(), sa.ForeignKey('discovered_devices.id', ondelete='CASCADE'), nullable=False),
        sa.Column('job_id', sa.Integer(), sa.ForeignKey('discovery_jobs.id', ondelete='SET NULL'), nullable=True),
        sa.Column('protocol', sa.String(length=24), nullable=False),
        sa.Column('local_interface', sa.String(length=100), nullable=True),
        sa.Column('local_port_num', sa.Integer(), nullable=True),
        sa.Column('remote_device_id_str', sa.String(length=160), nullable=True),
        sa.Column('remote_sys_name', sa.String(length=160), nullable=True),
        sa.Column('remote_port_id', sa.String(length=120), nullable=True),
        sa.Column('remote_port_desc', sa.String(length=160), nullable=True),
        sa.Column('remote_mgmt_ip', sa.String(length=64), nullable=True),
        sa.Column('remote_mac', sa.String(length=64), nullable=True),
        sa.Column('remote_platform', sa.String(length=160), nullable=True),
        sa.Column('remote_capabilities', sa.String(length=160), nullable=True),
        sa.Column('vlan_id', sa.Integer(), nullable=True),
        sa.Column('confidence', sa.Float(), nullable=False, server_default='0.9'),
        sa.Column('is_confirmed', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('discovered_at', sa.DateTime(), nullable=True),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
    )
    op.create_index('idx_disc_nbr_dev_proto', 'discovery_neighbors', ['discovered_device_id', 'protocol'])

    op.create_table(
        'discovery_history',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('job_id', sa.Integer(), sa.ForeignKey('discovery_jobs.id', ondelete='SET NULL'), nullable=True),
        sa.Column('discovered_device_id', sa.Integer(), sa.ForeignKey('discovered_devices.id', ondelete='SET NULL'), nullable=True),
        sa.Column('event_type', sa.String(length=48), nullable=False),
        sa.Column('summary', sa.String(length=300), nullable=False),
        sa.Column('details_json', sa.Text(), nullable=True),
        sa.Column('actor', sa.String(length=100), nullable=True),
        sa.Column('tenant_id', sa.String(length=64), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
    )
    op.create_index('idx_disc_hist_created', 'discovery_history', ['created_at'])

    with op.batch_alter_table('topology_links', schema=None) as batch_op:
        batch_op.alter_column('source_device_id', existing_type=sa.Integer(), nullable=True)
        batch_op.add_column(sa.Column('source_discovered_device_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('target_discovered_device_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('discovery_job_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('link_type', sa.String(length=32), nullable=True, server_default='physical_neighbor'))
        batch_op.add_column(sa.Column('confidence', sa.Float(), nullable=True, server_default='0.95'))
        batch_op.add_column(sa.Column('is_confirmed', sa.Boolean(), nullable=False, server_default=sa.true()))
        batch_op.add_column(sa.Column('metadata_json', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('last_verified_at', sa.DateTime(), nullable=True))


def downgrade():
    with op.batch_alter_table('topology_links', schema=None) as batch_op:
        batch_op.drop_column('last_verified_at')
        batch_op.drop_column('metadata_json')
        batch_op.drop_column('is_confirmed')
        batch_op.drop_column('confidence')
        batch_op.drop_column('link_type')
        batch_op.drop_column('discovery_job_id')
        batch_op.drop_column('target_discovered_device_id')
        batch_op.drop_column('source_discovered_device_id')
        batch_op.alter_column('source_device_id', existing_type=sa.Integer(), nullable=False)

    op.drop_table('discovery_history')
    op.drop_table('discovery_neighbors')
    op.drop_table('discovery_interfaces')
    op.drop_table('discovered_devices')
    op.drop_table('discovery_jobs')
    op.drop_table('discovery_subnets')
    op.drop_table('discovery_credentials')
