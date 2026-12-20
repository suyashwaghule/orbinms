"""Add mobile_pairing_codes and mobile_paired_devices tables for QR/code mobile activation

Revision ID: d5e7f9a1b3c4
Revises: c4d6e8f0a2b3
Create Date: 2026-12-20 14:30:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'd5e7f9a1b3c4'
down_revision = 'c4d6e8f0a2b3'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'mobile_pairing_codes',
        sa.Column('id', sa.Integer(), primary_key=True, nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id', ondelete='CASCADE'), nullable=False),
        sa.Column('tenant_id', sa.String(length=64), nullable=True),
        sa.Column('code_hash', sa.String(length=128), nullable=False),
        sa.Column('code_hint', sa.String(length=8), nullable=True),
        sa.Column('server_url', sa.String(length=255), nullable=True),
        sa.Column('created_by_ip', sa.String(length=64), nullable=True),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.Column('is_used', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('used_at', sa.DateTime(), nullable=True),
        sa.Column('paired_device_id', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.UniqueConstraint('code_hash', name='uq_mobile_pairing_code_hash'),
    )
    op.create_index('idx_mobile_pairing_user_used', 'mobile_pairing_codes', ['user_id', 'is_used'], unique=False)
    op.create_index('idx_mobile_pairing_expires', 'mobile_pairing_codes', ['expires_at'], unique=False)

    op.create_table(
        'mobile_paired_devices',
        sa.Column('id', sa.Integer(), primary_key=True, nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id', ondelete='CASCADE'), nullable=False),
        sa.Column('tenant_id', sa.String(length=64), nullable=True),
        sa.Column('device_name', sa.String(length=120), nullable=False, server_default='Mobile Device'),
        sa.Column('device_model', sa.String(length=120), nullable=True),
        sa.Column('platform', sa.String(length=20), nullable=False, server_default='android'),
        sa.Column('app_version', sa.String(length=32), nullable=True),
        sa.Column('device_token_hash', sa.String(length=128), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('paired_at', sa.DateTime(), nullable=True),
        sa.Column('last_active_at', sa.DateTime(), nullable=True),
        sa.Column('last_ip', sa.String(length=64), nullable=True),
        sa.Column('revoked_at', sa.DateTime(), nullable=True),
        sa.Column('revoked_by', sa.Integer(), nullable=True),
        sa.UniqueConstraint('device_token_hash', name='uq_mobile_paired_token_hash'),
    )
    op.create_index('idx_mobile_paired_user_active', 'mobile_paired_devices', ['user_id', 'is_active'], unique=False)
    op.create_index('idx_mobile_paired_tenant_active', 'mobile_paired_devices', ['tenant_id', 'is_active'], unique=False)


def downgrade():
    op.drop_index('idx_mobile_paired_tenant_active', table_name='mobile_paired_devices')
    op.drop_index('idx_mobile_paired_user_active', table_name='mobile_paired_devices')
    op.drop_table('mobile_paired_devices')
    op.drop_index('idx_mobile_pairing_expires', table_name='mobile_pairing_codes')
    op.drop_index('idx_mobile_pairing_user_used', table_name='mobile_pairing_codes')
    op.drop_table('mobile_pairing_codes')
