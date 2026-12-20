"""Add push quiet hours to mobile_push_tokens and reason to device_write_audit_logs

Revision ID: e6f8a0b2c4d6
Revises: d5e7f9a1b3c4
Create Date: 2026-12-20 22:20:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'e6f8a0b2c4d6'
down_revision = 'd5e7f9a1b3c4'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('mobile_push_tokens') as batch_op:
        batch_op.add_column(sa.Column('quiet_hours_enabled', sa.Boolean(), nullable=False, server_default=sa.false()))
        batch_op.add_column(sa.Column('quiet_hours_start', sa.String(length=5), nullable=True))
        batch_op.add_column(sa.Column('quiet_hours_end', sa.String(length=5), nullable=True))

    with op.batch_alter_table('device_write_audit_logs') as batch_op:
        batch_op.add_column(sa.Column('reason', sa.Text(), nullable=True))


def downgrade():
    with op.batch_alter_table('device_write_audit_logs') as batch_op:
        batch_op.drop_column('reason')

    with op.batch_alter_table('mobile_push_tokens') as batch_op:
        batch_op.drop_column('quiet_hours_end')
        batch_op.drop_column('quiet_hours_start')
        batch_op.drop_column('quiet_hours_enabled')
