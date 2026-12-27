"""Add onboarding_friction_events table for anonymized funnel & docs feedback

Revision ID: d2f6b8c4e9a1
Revises: c1e5a9b3d7f4
Create Date: 2026-12-27 02:30:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'd2f6b8c4e9a1'
down_revision = 'c1e5a9b3d7f4'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'onboarding_friction_events',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('event_type', sa.String(length=48), nullable=False),
        sa.Column('step_name', sa.String(length=64), nullable=True),
        sa.Column('device_type', sa.String(length=48), nullable=True),
        sa.Column('vendor', sa.String(length=64), nullable=True),
        sa.Column('diagnosis_code', sa.String(length=64), nullable=True),
        sa.Column('outcome', sa.String(length=32), nullable=True),
        sa.Column('doc_slug', sa.String(length=96), nullable=True),
        sa.Column('helpful', sa.Boolean(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_onboarding_friction_events_event_type', 'onboarding_friction_events', ['event_type'])
    op.create_index('ix_onboarding_friction_events_device_type', 'onboarding_friction_events', ['device_type'])
    op.create_index('ix_onboarding_friction_events_vendor', 'onboarding_friction_events', ['vendor'])
    op.create_index('ix_onboarding_friction_events_diagnosis_code', 'onboarding_friction_events', ['diagnosis_code'])
    op.create_index('ix_onboarding_friction_events_doc_slug', 'onboarding_friction_events', ['doc_slug'])
    op.create_index('ix_onboarding_friction_events_created_at', 'onboarding_friction_events', ['created_at'])
    op.create_index('ix_onboarding_friction_events_is_deleted', 'onboarding_friction_events', ['is_deleted'])


def downgrade():
    op.drop_table('onboarding_friction_events')
