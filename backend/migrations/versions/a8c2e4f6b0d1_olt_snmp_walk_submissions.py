"""Add olt_snmp_walk_submissions table for one-time per-OLT SNMP walk capture

Revision ID: a8c2e4f6b0d1
Revises: f7a9b1c3d5e7
Create Date: 2026-12-27 00:20:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'a8c2e4f6b0d1'
down_revision = 'f7a9b1c3d5e7'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'olt_snmp_walk_submissions',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('olt_id', sa.Integer(), nullable=True),
        sa.Column('tenant_id', sa.String(length=64), nullable=True),
        sa.Column('submitted_by_user_id', sa.Integer(), nullable=True),
        sa.Column('submitted_by_name', sa.String(length=120), nullable=True),
        sa.Column('isp_name', sa.String(length=160), nullable=True),
        sa.Column('olt_name', sa.String(length=160), nullable=True),
        sa.Column('vendor', sa.String(length=80), nullable=False),
        sa.Column('model', sa.String(length=120), nullable=True),
        sa.Column('sys_object_id', sa.String(length=160), nullable=True),
        sa.Column('sys_descr', sa.String(length=500), nullable=True),
        sa.Column('enterprise_oid', sa.String(length=120), nullable=True),
        sa.Column('oid_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('walk_source', sa.String(length=32), nullable=False, server_default='live_olt'),
        sa.Column('walk_payload', sa.Text(), nullable=False),
        sa.Column('walk_sha256', sa.String(length=64), nullable=False),
        sa.Column('status', sa.String(length=24), nullable=False, server_default='submitted'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.ForeignKeyConstraint(['olt_id'], ['network_devices.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('olt_id', name='uq_olt_snmp_walk_once'),
    )
    op.create_index('ix_olt_snmp_walk_submissions_olt_id', 'olt_snmp_walk_submissions', ['olt_id'])
    op.create_index('ix_olt_snmp_walk_submissions_tenant_id', 'olt_snmp_walk_submissions', ['tenant_id'])
    op.create_index('ix_olt_snmp_walk_submissions_created_at', 'olt_snmp_walk_submissions', ['created_at'])
    op.create_index('ix_olt_walk_sub_tenant_vendor', 'olt_snmp_walk_submissions', ['tenant_id', 'vendor', 'status'])


def downgrade():
    op.drop_index('ix_olt_walk_sub_tenant_vendor', table_name='olt_snmp_walk_submissions')
    op.drop_index('ix_olt_snmp_walk_submissions_created_at', table_name='olt_snmp_walk_submissions')
    op.drop_index('ix_olt_snmp_walk_submissions_tenant_id', table_name='olt_snmp_walk_submissions')
    op.drop_index('ix_olt_snmp_walk_submissions_olt_id', table_name='olt_snmp_walk_submissions')
    op.drop_table('olt_snmp_walk_submissions')
