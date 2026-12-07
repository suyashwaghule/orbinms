"""phase4 enterprise ecosystem tables

Revision ID: d7f3a2c19e04
Revises: c4e91f3b7208
Create Date: 2026-12-07 15:30:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'd7f3a2c19e04'
down_revision = 'c4e91f3b7208'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('user', schema=None) as batch_op:
        batch_op.add_column(sa.Column('timezone', sa.String(length=64), nullable=True, server_default='UTC'))
        batch_op.add_column(sa.Column('locale', sa.String(length=32), nullable=True, server_default='en-US'))

    op.create_table(
        'poller_nodes',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('node_id', sa.String(length=100), nullable=False, unique=True),
        sa.Column('hostname', sa.String(length=120), nullable=False),
        sa.Column('site_scope', sa.String(length=120), nullable=True),
        sa.Column('region', sa.String(length=64), nullable=True),
        sa.Column('status', sa.String(length=20), nullable=True),
        sa.Column('workers', sa.Integer(), nullable=True),
        sa.Column('lock_backend', sa.String(length=32), nullable=True),
        sa.Column('version', sa.String(length=32), nullable=True),
        sa.Column('metrics_json', sa.Text(), nullable=True),
        sa.Column('last_heartbeat', sa.DateTime(), nullable=True),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_poller_nodes_node_id', 'poller_nodes', ['node_id'])

    op.create_table(
        'poller_device_leases',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('device_id', sa.Integer(), sa.ForeignKey('network_devices.id', ondelete='CASCADE'), nullable=False, unique=True),
        sa.Column('owner_node_id', sa.String(length=100), nullable=False),
        sa.Column('acquired_at', sa.DateTime(), nullable=True),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
    )
    op.create_index('idx_lease_expires', 'poller_device_leases', ['expires_at'])

    op.create_table(
        'api_keys',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('key_prefix', sa.String(length=20), nullable=False),
        sa.Column('key_hash', sa.String(length=64), nullable=False, unique=True),
        sa.Column('tenant_id', sa.String(length=64), nullable=True),
        sa.Column('allowed_sites_json', sa.Text(), nullable=True),
        sa.Column('scopes_json', sa.Text(), nullable=True),
        sa.Column('created_by', sa.Integer(), sa.ForeignKey('user.id'), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=True, server_default=sa.true()),
        sa.Column('revoked', sa.Boolean(), nullable=True, server_default=sa.false()),
        sa.Column('last_used_at', sa.DateTime(), nullable=True),
        sa.Column('expires_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_api_keys_key_hash', 'api_keys', ['key_hash'])

    op.create_table(
        'webhook_integrations',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('connector_type', sa.String(length=32), nullable=True),
        sa.Column('target_url', sa.String(length=500), nullable=False),
        sa.Column('secret_token', sa.String(length=255), nullable=True),
        sa.Column('events_json', sa.Text(), nullable=True),
        sa.Column('tenant_id', sa.String(length=64), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=True, server_default=sa.true()),
        sa.Column('last_triggered_at', sa.DateTime(), nullable=True),
        sa.Column('last_status_code', sa.Integer(), nullable=True),
        sa.Column('last_error', sa.String(length=300), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
    )

    op.create_table(
        'synthetic_probes',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('probe_type', sa.String(length=16), nullable=False),
        sa.Column('target', sa.String(length=300), nullable=False),
        sa.Column('expected_status', sa.Integer(), nullable=True),
        sa.Column('tls_warn_days', sa.Integer(), nullable=True),
        sa.Column('interval_seconds', sa.Integer(), nullable=True),
        sa.Column('tenant_id', sa.String(length=64), nullable=True),
        sa.Column('last_status', sa.String(length=20), nullable=True),
        sa.Column('last_latency_ms', sa.Float(), nullable=True),
        sa.Column('tls_days_remaining', sa.Integer(), nullable=True),
        sa.Column('last_error', sa.String(length=300), nullable=True),
        sa.Column('last_checked_at', sa.DateTime(), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=True, server_default=sa.true()),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
    )

    op.create_table(
        'topology_links',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('source_device_id', sa.Integer(), sa.ForeignKey('network_devices.id', ondelete='CASCADE'), nullable=False),
        sa.Column('target_device_id', sa.Integer(), sa.ForeignKey('network_devices.id', ondelete='SET NULL'), nullable=True),
        sa.Column('source_port', sa.String(length=100), nullable=True),
        sa.Column('target_port', sa.String(length=100), nullable=True),
        sa.Column('target_sysname', sa.String(length=150), nullable=False),
        sa.Column('protocol', sa.String(length=16), nullable=True),
        sa.Column('discovered_at', sa.DateTime(), nullable=True),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
    )

    op.create_table(
        'tenant_branding',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('tenant_key', sa.String(length=64), nullable=False, unique=True),
        sa.Column('org_name', sa.String(length=120), nullable=True),
        sa.Column('primary_color', sa.String(length=20), nullable=True),
        sa.Column('logo_url', sa.String(length=300), nullable=True),
        sa.Column('support_email', sa.String(length=120), nullable=True),
        sa.Column('footer_text', sa.String(length=200), nullable=True),
        sa.Column('custom_domain', sa.String(length=150), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
    )


def downgrade():
    op.drop_table('tenant_branding')
    op.drop_table('topology_links')
    op.drop_table('synthetic_probes')
    op.drop_table('webhook_integrations')
    op.drop_index('ix_api_keys_key_hash', table_name='api_keys')
    op.drop_table('api_keys')
    op.drop_index('idx_lease_expires', table_name='poller_device_leases')
    op.drop_table('poller_device_leases')
    op.drop_index('ix_poller_nodes_node_id', table_name='poller_nodes')
    op.drop_table('poller_nodes')
    with op.batch_alter_table('user', schema=None) as batch_op:
        batch_op.drop_column('locale')
        batch_op.drop_column('timezone')
