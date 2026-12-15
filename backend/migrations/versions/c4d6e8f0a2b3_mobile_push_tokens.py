"""Add mobile_push_tokens table for FCM Android/mobile outage push alerts

Revision ID: c4d6e8f0a2b3
Revises: b3c5d7e9f1a2
Create Date: 2026-12-15 19:55:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'c4d6e8f0a2b3'
down_revision = 'b3c5d7e9f1a2'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'mobile_push_tokens',
        sa.Column('id', sa.Integer(), primary_key=True, nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('user.id', ondelete='CASCADE'), nullable=False),
        sa.Column('tenant_id', sa.String(length=64), nullable=True),
        sa.Column('device_token', sa.String(length=512), nullable=False),
        sa.Column('platform', sa.String(length=20), nullable=False, server_default='android'),
        sa.Column('device_name', sa.String(length=120), nullable=True),
        sa.Column('app_version', sa.String(length=32), nullable=True),
        sa.Column('min_severity', sa.String(length=20), nullable=False, server_default='CRITICAL'),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column('last_seen_at', sa.DateTime(), nullable=True),
        sa.Column('last_pushed_at', sa.DateTime(), nullable=True),
        sa.Column('last_error', sa.String(length=255), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
        sa.UniqueConstraint('device_token', name='uq_mobile_push_device_token'),
    )
    op.create_index('idx_mobile_push_user_active', 'mobile_push_tokens', ['user_id', 'is_active'], unique=False)
    op.create_index('idx_mobile_push_tenant_active', 'mobile_push_tokens', ['tenant_id', 'is_active'], unique=False)


def downgrade():
    op.drop_index('idx_mobile_push_tenant_active', table_name='mobile_push_tokens')
    op.drop_index('idx_mobile_push_user_active', table_name='mobile_push_tokens')
    op.drop_table('mobile_push_tokens')
