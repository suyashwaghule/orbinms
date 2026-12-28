"""Add password_reset_tokens, multi-tenant isolation columns, and tenant-scoped active device endpoint uniqueness

Revision ID: e3a7c9d1b5f2
Revises: d2f6b8c4e9a1
Create Date: 2026-12-28 04:25:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'e3a7c9d1b5f2'
down_revision = 'd2f6b8c4e9a1'
branch_labels = None
depends_on = None


def _has_column(inspector, table_name, col_name):
    return col_name in {c['name'] for c in inspector.get_columns(table_name)}


def _has_index(inspector, table_name, index_name):
    return index_name in {ix['name'] for ix in inspector.get_indexes(table_name)}


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if 'password_reset_tokens' not in existing_tables:
        op.create_table(
            'password_reset_tokens',
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('token_hash', sa.String(length=64), nullable=False),
            sa.Column('user_id', sa.Integer(), nullable=False),
            sa.Column('expires_at', sa.DateTime(), nullable=False),
            sa.Column('used_at', sa.DateTime(), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(['user_id'], ['user.id'], ondelete='CASCADE'),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index('ix_password_reset_tokens_token_hash', 'password_reset_tokens', ['token_hash'], unique=True)
        op.create_index('ix_password_reset_tokens_user_id', 'password_reset_tokens', ['user_id'])
        op.create_index('ix_password_reset_tokens_expires_at', 'password_reset_tokens', ['expires_at'])

    for tbl in (
        'ip_sub_pools',
        'ip_allocations',
        'network_incidents',
        'leased_lines',
        'fiber_junctions',
        'fiber_routes',
    ):
        if tbl in existing_tables and not _has_column(inspector, tbl, 'tenant_id'):
            op.add_column(tbl, sa.Column('tenant_id', sa.String(length=64), nullable=True))
            op.create_index(f'ix_{tbl}_tenant_id', tbl, ['tenant_id'])

    if 'network_devices' in existing_tables:
        uqs = {uc['name'] for uc in inspector.get_unique_constraints('network_devices') if uc.get('name')}
        if 'uq_network_device_endpoint' in uqs:
            with op.batch_alter_table('network_devices') as batch_op:
                batch_op.drop_constraint('uq_network_device_endpoint', type_='unique')
        if not _has_index(inspector, 'network_devices', 'uq_netdev_active_tenant_endpoint'):
            op.create_index(
                'uq_netdev_active_tenant_endpoint',
                'network_devices',
                ['tenant_id', 'ip_address', 'snmp_port', 'management_port'],
                unique=True,
                sqlite_where=sa.text('is_deleted = 0'),
                postgresql_where=sa.text('is_deleted = false'),
            )


def downgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if 'network_devices' in existing_tables and _has_index(inspector, 'network_devices', 'uq_netdev_active_tenant_endpoint'):
        op.drop_index('uq_netdev_active_tenant_endpoint', table_name='network_devices')

    for tbl in (
        'fiber_routes',
        'fiber_junctions',
        'leased_lines',
        'network_incidents',
        'ip_allocations',
        'ip_sub_pools',
    ):
        if tbl in existing_tables and _has_column(inspector, tbl, 'tenant_id'):
            if _has_index(inspector, tbl, f'ix_{tbl}_tenant_id'):
                op.drop_index(f'ix_{tbl}_tenant_id', table_name=tbl)
            with op.batch_alter_table(tbl) as batch_op:
                batch_op.drop_column('tenant_id')

    if 'password_reset_tokens' in existing_tables:
        op.drop_table('password_reset_tokens')
