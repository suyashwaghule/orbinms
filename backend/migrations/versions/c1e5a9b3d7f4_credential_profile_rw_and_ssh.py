"""Add rw_community, ssh fields, and default_monitoring_mode to discovery_credentials

Revision ID: c1e5a9b3d7f4
Revises: b9d3f5a7c1e2
Create Date: 2026-12-27 02:05:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'c1e5a9b3d7f4'
down_revision = 'b9d3f5a7c1e2'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('discovery_credentials', schema=None) as batch_op:
        batch_op.add_column(sa.Column('rw_community', sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column('ssh_port', sa.Integer(), nullable=False, server_default='22'))
        batch_op.add_column(sa.Column('ssh_username', sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column('ssh_password', sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column('default_monitoring_mode', sa.String(length=32), nullable=False, server_default='snmp_ro'))


def downgrade():
    with op.batch_alter_table('discovery_credentials', schema=None) as batch_op:
        batch_op.drop_column('default_monitoring_mode')
        batch_op.drop_column('ssh_password')
        batch_op.drop_column('ssh_username')
        batch_op.drop_column('ssh_port')
        batch_op.drop_column('rw_community')
