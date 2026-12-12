"""PON and ONU time-series telemetry tables and laser bias field

Revision ID: a2b4c6d8e0f2
Revises: f1a2b3c4d5e6
Create Date: 2026-12-13 01:25:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'a2b4c6d8e0f2'
down_revision = 'f1a2b3c4d5e6'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('olt_onus') as batch_op:
        batch_op.add_column(sa.Column('rx_peak_mbps', sa.Float(), nullable=True, server_default='0'))
        batch_op.add_column(sa.Column('tx_peak_mbps', sa.Float(), nullable=True, server_default='0'))
        batch_op.add_column(sa.Column('rx_pps', sa.Integer(), nullable=True, server_default='0'))
        batch_op.add_column(sa.Column('tx_pps', sa.Integer(), nullable=True, server_default='0'))
        batch_op.add_column(sa.Column('rx_peak_pps', sa.Integer(), nullable=True, server_default='0'))
        batch_op.add_column(sa.Column('tx_peak_pps', sa.Integer(), nullable=True, server_default='0'))
        batch_op.add_column(sa.Column('rx_packets', sa.BigInteger(), nullable=True, server_default='0'))
        batch_op.add_column(sa.Column('tx_packets', sa.BigInteger(), nullable=True, server_default='0'))

    with op.batch_alter_table('onu_optical_metrics') as batch_op:
        batch_op.add_column(sa.Column('bias_current', sa.Float(), nullable=True))

    op.create_table(
        'onu_traffic_metrics',
        sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), primary_key=True, autoincrement=True, nullable=False),
        sa.Column('onu_id', sa.Integer(), sa.ForeignKey('olt_onus.id', ondelete='CASCADE'), nullable=False),
        sa.Column('olt_id', sa.Integer(), sa.ForeignKey('network_devices.id', ondelete='CASCADE'), nullable=False),
        sa.Column('rx_rate_mbps', sa.Float(), nullable=True, server_default='0'),
        sa.Column('tx_rate_mbps', sa.Float(), nullable=True, server_default='0'),
        sa.Column('rx_peak_mbps', sa.Float(), nullable=True, server_default='0'),
        sa.Column('tx_peak_mbps', sa.Float(), nullable=True, server_default='0'),
        sa.Column('rx_pps', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('tx_pps', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('rx_peak_pps', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('tx_peak_pps', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('rx_bytes', sa.BigInteger(), nullable=True, server_default='0'),
        sa.Column('tx_bytes', sa.BigInteger(), nullable=True, server_default='0'),
        sa.Column('rx_delta_bytes', sa.BigInteger(), nullable=True, server_default='0'),
        sa.Column('tx_delta_bytes', sa.BigInteger(), nullable=True, server_default='0'),
        sa.Column('created_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_onu_traffic_metrics_onu_id', 'onu_traffic_metrics', ['onu_id'])
    op.create_index('ix_onu_traffic_metrics_olt_id', 'onu_traffic_metrics', ['olt_id'])
    op.create_index('ix_onu_traffic_metrics_created_at', 'onu_traffic_metrics', ['created_at'])
    op.create_index('idx_onu_tr_onu_created', 'onu_traffic_metrics', ['onu_id', 'created_at'])
    op.create_index('idx_onu_tr_olt_created', 'onu_traffic_metrics', ['olt_id', 'created_at'])

    op.create_table(
        'olt_pon_perf_metrics',
        sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), primary_key=True, autoincrement=True, nullable=False),
        sa.Column('olt_id', sa.Integer(), sa.ForeignKey('network_devices.id', ondelete='CASCADE'), nullable=False),
        sa.Column('pon_port_id', sa.Integer(), sa.ForeignKey('olt_pon_ports.id', ondelete='SET NULL'), nullable=True),
        sa.Column('pon_index', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('port_name', sa.String(length=50), nullable=False, server_default='GPON0/1'),
        sa.Column('down_speed_mbps', sa.Float(), nullable=True, server_default='0'),
        sa.Column('up_speed_mbps', sa.Float(), nullable=True, server_default='0'),
        sa.Column('down_max_mbps', sa.Float(), nullable=True, server_default='0'),
        sa.Column('up_max_mbps', sa.Float(), nullable=True, server_default='0'),
        sa.Column('down_util_pct', sa.Float(), nullable=True, server_default='0'),
        sa.Column('up_util_pct', sa.Float(), nullable=True, server_default='0'),
        sa.Column('down_bytes', sa.BigInteger(), nullable=True, server_default='0'),
        sa.Column('up_bytes', sa.BigInteger(), nullable=True, server_default='0'),
        sa.Column('down_delta_bytes', sa.BigInteger(), nullable=True, server_default='0'),
        sa.Column('up_delta_bytes', sa.BigInteger(), nullable=True, server_default='0'),
        sa.Column('unicast_pkts_delta', sa.BigInteger(), nullable=True, server_default='0'),
        sa.Column('broadcast_pkts_delta', sa.BigInteger(), nullable=True, server_default='0'),
        sa.Column('multicast_pkts_delta', sa.BigInteger(), nullable=True, server_default='0'),
        sa.Column('crc_errors_delta', sa.BigInteger(), nullable=True, server_default='0'),
        sa.Column('drops_delta', sa.BigInteger(), nullable=True, server_default='0'),
        sa.Column('collisions_delta', sa.BigInteger(), nullable=True, server_default='0'),
        sa.Column('created_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_olt_pon_perf_metrics_olt_id', 'olt_pon_perf_metrics', ['olt_id'])
    op.create_index('ix_olt_pon_perf_metrics_pon_port_id', 'olt_pon_perf_metrics', ['pon_port_id'])
    op.create_index('ix_olt_pon_perf_metrics_created_at', 'olt_pon_perf_metrics', ['created_at'])
    op.create_index('idx_pon_perf_olt_port_ts', 'olt_pon_perf_metrics', ['olt_id', 'pon_index', 'created_at'])
    op.create_index('idx_pon_perf_created', 'olt_pon_perf_metrics', ['created_at'])


def downgrade():
    op.drop_index('idx_pon_perf_created', table_name='olt_pon_perf_metrics')
    op.drop_index('idx_pon_perf_olt_port_ts', table_name='olt_pon_perf_metrics')
    op.drop_index('ix_olt_pon_perf_metrics_created_at', table_name='olt_pon_perf_metrics')
    op.drop_index('ix_olt_pon_perf_metrics_pon_port_id', table_name='olt_pon_perf_metrics')
    op.drop_index('ix_olt_pon_perf_metrics_olt_id', table_name='olt_pon_perf_metrics')
    op.drop_table('olt_pon_perf_metrics')

    op.drop_index('idx_onu_tr_olt_created', table_name='onu_traffic_metrics')
    op.drop_index('idx_onu_tr_onu_created', table_name='onu_traffic_metrics')
    op.drop_index('ix_onu_traffic_metrics_created_at', table_name='onu_traffic_metrics')
    op.drop_index('ix_onu_traffic_metrics_olt_id', table_name='onu_traffic_metrics')
    op.drop_index('ix_onu_traffic_metrics_onu_id', table_name='onu_traffic_metrics')
    op.drop_table('onu_traffic_metrics')

    with op.batch_alter_table('onu_optical_metrics') as batch_op:
        batch_op.drop_column('bias_current')

    with op.batch_alter_table('olt_onus') as batch_op:
        batch_op.drop_column('tx_packets')
        batch_op.drop_column('rx_packets')
        batch_op.drop_column('tx_peak_pps')
        batch_op.drop_column('rx_peak_pps')
        batch_op.drop_column('tx_pps')
        batch_op.drop_column('rx_pps')
        batch_op.drop_column('tx_peak_mbps')
        batch_op.drop_column('rx_peak_mbps')
