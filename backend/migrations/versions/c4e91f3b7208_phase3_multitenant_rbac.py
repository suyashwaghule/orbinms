"""phase3 multitenant rbac columns

Revision ID: c4e91f3b7208
Revises: b1d4e8f2a901
Create Date: 2026-12-07 15:20:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'c4e91f3b7208'
down_revision = 'b1d4e8f2a901'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('user', schema=None) as batch_op:
        batch_op.add_column(sa.Column('tenant_id', sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column('allowed_sites_json', sa.Text(), nullable=True))
        batch_op.create_index('ix_user_tenant_id', ['tenant_id'])

    with op.batch_alter_table('network_devices', schema=None) as batch_op:
        batch_op.add_column(sa.Column('tenant_id', sa.String(length=64), nullable=True))
        batch_op.create_index('ix_network_devices_tenant_id', ['tenant_id'])

    with op.batch_alter_table('ip_pools', schema=None) as batch_op:
        batch_op.add_column(sa.Column('tenant_id', sa.String(length=64), nullable=True))
        batch_op.create_index('ix_ip_pools_tenant_id', ['tenant_id'])

    with op.batch_alter_table('maintenance_windows', schema=None) as batch_op:
        batch_op.add_column(sa.Column('tenant_id', sa.String(length=64), nullable=True))
        batch_op.create_index('ix_maintenance_windows_tenant_id', ['tenant_id'])


def downgrade():
    with op.batch_alter_table('maintenance_windows', schema=None) as batch_op:
        batch_op.drop_index('ix_maintenance_windows_tenant_id')
        batch_op.drop_column('tenant_id')

    with op.batch_alter_table('ip_pools', schema=None) as batch_op:
        batch_op.drop_index('ix_ip_pools_tenant_id')
        batch_op.drop_column('tenant_id')

    with op.batch_alter_table('network_devices', schema=None) as batch_op:
        batch_op.drop_index('ix_network_devices_tenant_id')
        batch_op.drop_column('tenant_id')

    with op.batch_alter_table('user', schema=None) as batch_op:
        batch_op.drop_index('ix_user_tenant_id')
        batch_op.drop_column('allowed_sites_json')
        batch_op.drop_column('tenant_id')
