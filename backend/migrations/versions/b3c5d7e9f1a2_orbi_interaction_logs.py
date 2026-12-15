"""Add orbi_interaction_logs table for Orbi Phase 4 feedback and tuning

Revision ID: b3c5d7e9f1a2
Revises: a2b4c6d8e0f2
Create Date: 2026-12-15 04:40:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'b3c5d7e9f1a2'
down_revision = 'a2b4c6d8e0f2'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'orbi_interaction_logs',
        sa.Column('id', sa.Integer(), primary_key=True, nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('username', sa.String(length=120), nullable=True),
        sa.Column('tenant_id', sa.String(length=64), nullable=True),
        sa.Column('page_key', sa.String(length=64), nullable=True),
        sa.Column('device_id', sa.Integer(), sa.ForeignKey('network_devices.id', ondelete='SET NULL'), nullable=True),
        sa.Column('onu_id', sa.Integer(), nullable=True),
        sa.Column('question', sa.Text(), nullable=False),
        sa.Column('intent', sa.String(length=50), nullable=False),
        sa.Column('confidence', sa.Float(), nullable=True, server_default='0'),
        sa.Column('response_state', sa.String(length=24), nullable=True, server_default='idle'),
        sa.Column('reply_summary', sa.String(length=600), nullable=True),
        sa.Column('feedback', sa.String(length=24), nullable=True),
        sa.Column('actual_root_cause', sa.String(length=255), nullable=True),
        sa.Column('resolved_by_orbi', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('feedback_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
    )
    op.create_index('idx_orbi_log_user_created', 'orbi_interaction_logs', ['user_id', 'created_at'], unique=False)
    op.create_index('idx_orbi_log_intent_fb', 'orbi_interaction_logs', ['intent', 'feedback'], unique=False)


def downgrade():
    op.drop_index('idx_orbi_log_intent_fb', table_name='orbi_interaction_logs')
    op.drop_index('idx_orbi_log_user_created', table_name='orbi_interaction_logs')
    op.drop_table('orbi_interaction_logs')
