"""Phase 1: RW SNMP credentials, device_category, and device_write_audit_logs

Revision ID: f1a2b3c4d5e6
Revises: e9a1c4b28f10
Create Date: 2026-12-12 23:25:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'f1a2b3c4d5e6'
down_revision = 'e9a1c4b28f10'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('network_devices') as batch_op:
        batch_op.add_column(sa.Column('device_category', sa.String(length=40), nullable=True))
        batch_op.add_column(sa.Column('snmp_rw_community', sa.String(length=500), nullable=True))
        batch_op.create_index('ix_network_devices_device_category', ['device_category'])

    with op.batch_alter_table('olt_credentials') as batch_op:
        batch_op.add_column(sa.Column('rw_community', sa.String(length=500), nullable=True))

    op.create_table(
        'device_write_audit_logs',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('device_id', sa.Integer(), sa.ForeignKey('network_devices.id', ondelete='SET NULL'), nullable=True),
        sa.Column('device_name', sa.String(length=120), nullable=True),
        sa.Column('device_ip', sa.String(length=64), nullable=True),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('user_name', sa.String(length=120), nullable=True, server_default='System'),
        sa.Column('transport', sa.String(length=30), nullable=True, server_default='snmp_set'),
        sa.Column('operation', sa.String(length=80), nullable=False),
        sa.Column('target_oid', sa.String(length=160), nullable=True),
        sa.Column('mib_symbol', sa.String(length=180), nullable=True),
        sa.Column('value_type', sa.String(length=40), nullable=True),
        sa.Column('old_value', sa.Text(), nullable=True),
        sa.Column('new_value', sa.Text(), nullable=True),
        sa.Column('status', sa.String(length=30), nullable=True, server_default='success'),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_device_write_audit_logs_device_id', 'device_write_audit_logs', ['device_id'])
    op.create_index('ix_device_write_audit_logs_created_at', 'device_write_audit_logs', ['created_at'])
    op.create_index('idx_write_audit_dev_time', 'device_write_audit_logs', ['device_id', 'created_at'])


def downgrade():
    op.drop_index('idx_write_audit_dev_time', table_name='device_write_audit_logs')
    op.drop_index('ix_device_write_audit_logs_created_at', table_name='device_write_audit_logs')
    op.drop_index('ix_device_write_audit_logs_device_id', table_name='device_write_audit_logs')
    op.drop_table('device_write_audit_logs')

    with op.batch_alter_table('olt_credentials') as batch_op:
        batch_op.drop_column('rw_community')

    with op.batch_alter_table('network_devices') as batch_op:
        batch_op.drop_index('ix_network_devices_device_category')
        batch_op.drop_column('snmp_rw_community')
        batch_op.drop_column('device_category')
