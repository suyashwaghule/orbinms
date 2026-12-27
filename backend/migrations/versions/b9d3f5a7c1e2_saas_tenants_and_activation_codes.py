"""Add isp_tenants, user_activation_codes, and command_center_audit_logs tables

Revision ID: b9d3f5a7c1e2
Revises: a8c2e4f6b0d1
Create Date: 2026-12-27 01:30:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'b9d3f5a7c1e2'
down_revision = 'a8c2e4f6b0d1'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'isp_tenants',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('tenant_id', sa.String(length=64), nullable=False),
        sa.Column('company_name', sa.String(length=160), nullable=False),
        sa.Column('contact_email', sa.String(length=120), nullable=True),
        sa.Column('plan', sa.String(length=32), nullable=False, server_default='starter'),
        sa.Column('status', sa.String(length=24), nullable=False, server_default='active'),
        sa.Column('max_olts', sa.Integer(), nullable=False, server_default='10'),
        sa.Column('max_users', sa.Integer(), nullable=False, server_default='10'),
        sa.Column('expires_at', sa.DateTime(), nullable=True),
        sa.Column('notes', sa.String(length=500), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('tenant_id'),
    )
    op.create_index('ix_isp_tenants_tenant_id', 'isp_tenants', ['tenant_id'])
    op.create_index('ix_isp_tenants_status', 'isp_tenants', ['status'])
    op.create_index('ix_isp_tenants_is_deleted', 'isp_tenants', ['is_deleted'])

    op.create_table(
        'user_activation_codes',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('code_hash', sa.String(length=64), nullable=False),
        sa.Column('code_preview', sa.String(length=32), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('tenant_id', sa.String(length=64), nullable=True),
        sa.Column('email', sa.String(length=120), nullable=False),
        sa.Column('created_by_user_id', sa.Integer(), nullable=True),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.Column('used_at', sa.DateTime(), nullable=True),
        sa.Column('is_revoked', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['user.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code_hash'),
    )
    op.create_index('ix_user_activation_codes_code_hash', 'user_activation_codes', ['code_hash'])
    op.create_index('ix_user_activation_codes_user_id', 'user_activation_codes', ['user_id'])
    op.create_index('ix_user_activation_codes_tenant_id', 'user_activation_codes', ['tenant_id'])
    op.create_index('ix_user_activation_codes_email', 'user_activation_codes', ['email'])
    op.create_index('ix_user_activation_codes_is_deleted', 'user_activation_codes', ['is_deleted'])

    op.create_table(
        'command_center_audit_logs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('actor_user_id', sa.Integer(), nullable=True),
        sa.Column('actor_email', sa.String(length=120), nullable=True),
        sa.Column('action', sa.String(length=64), nullable=False),
        sa.Column('target_tenant_id', sa.String(length=64), nullable=True),
        sa.Column('target_user_email', sa.String(length=120), nullable=True),
        sa.Column('details', sa.String(length=500), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_command_center_audit_logs_target_tenant_id', 'command_center_audit_logs', ['target_tenant_id'])
    op.create_index('ix_command_center_audit_logs_created_at', 'command_center_audit_logs', ['created_at'])
    op.create_index('ix_command_center_audit_logs_is_deleted', 'command_center_audit_logs', ['is_deleted'])


def downgrade():
    op.drop_index('ix_command_center_audit_logs_is_deleted', table_name='command_center_audit_logs')
    op.drop_index('ix_command_center_audit_logs_created_at', table_name='command_center_audit_logs')
    op.drop_index('ix_command_center_audit_logs_target_tenant_id', table_name='command_center_audit_logs')
    op.drop_table('command_center_audit_logs')

    op.drop_index('ix_user_activation_codes_is_deleted', table_name='user_activation_codes')
    op.drop_index('ix_user_activation_codes_email', table_name='user_activation_codes')
    op.drop_index('ix_user_activation_codes_tenant_id', table_name='user_activation_codes')
    op.drop_index('ix_user_activation_codes_user_id', table_name='user_activation_codes')
    op.drop_index('ix_user_activation_codes_code_hash', table_name='user_activation_codes')
    op.drop_table('user_activation_codes')

    op.drop_index('ix_isp_tenants_is_deleted', table_name='isp_tenants')
    op.drop_index('ix_isp_tenants_status', table_name='isp_tenants')
    op.drop_index('ix_isp_tenants_tenant_id', table_name='isp_tenants')
    op.drop_table('isp_tenants')
