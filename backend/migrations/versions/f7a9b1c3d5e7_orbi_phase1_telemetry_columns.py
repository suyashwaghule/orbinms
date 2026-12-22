"""Add Phase 1 telemetry columns to orbi_interaction_logs

Revision ID: f7a9b1c3d5e7
Revises: e6f8a0b2c4d6
Create Date: 2026-12-22 04:15:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'f7a9b1c3d5e7'
down_revision = 'e6f8a0b2c4d6'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('orbi_interaction_logs') as batch_op:
        batch_op.add_column(sa.Column('client', sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column('data_scope', sa.String(length=32), nullable=True))
        batch_op.add_column(sa.Column('analyzer_used', sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column('latency_ms', sa.Float(), nullable=True))


def downgrade():
    with op.batch_alter_table('orbi_interaction_logs') as batch_op:
        batch_op.drop_column('latency_ms')
        batch_op.drop_column('analyzer_used')
        batch_op.drop_column('data_scope')
        batch_op.drop_column('client')
