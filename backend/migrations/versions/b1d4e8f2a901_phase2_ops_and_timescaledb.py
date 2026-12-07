"""phase2 ops models and timescaledb hypertables

Revision ID: b1d4e8f2a901
Revises: a0b29cc03e86
Create Date: 2026-12-07 14:40:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'b1d4e8f2a901'
down_revision = 'a0b29cc03e86'
branch_labels = None
depends_on = None


def upgrade():
    # 1. Maintenance windows table
    op.create_table(
        'maintenance_windows',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('device_id', sa.Integer(), nullable=True),
        sa.Column('site', sa.String(length=100), nullable=True),
        sa.Column('title', sa.String(length=150), nullable=False),
        sa.Column('reason', sa.String(length=500), nullable=True),
        sa.Column('start_time', sa.DateTime(), nullable=False),
        sa.Column('end_time', sa.DateTime(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.text('1')),
        sa.Column('suppress_alerts', sa.Boolean(), nullable=False, server_default=sa.text('1')),
        sa.Column('created_by', sa.String(length=100), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('is_deleted', sa.Boolean(), nullable=False, server_default=sa.text('0')),
        sa.Column('deleted_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['device_id'], ['network_devices.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_maint_win_active_time', 'maintenance_windows', ['is_active', 'start_time', 'end_time'])
    op.create_index('ix_maintenance_windows_device_id', 'maintenance_windows', ['device_id'])
    op.create_index('ix_maintenance_windows_site', 'maintenance_windows', ['site'])
    op.create_index('ix_maintenance_windows_start_time', 'maintenance_windows', ['start_time'])
    op.create_index('ix_maintenance_windows_end_time', 'maintenance_windows', ['end_time'])

    # 2. SSH config backup snapshots table
    op.create_table(
        'device_config_snapshots',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('device_id', sa.Integer(), nullable=False),
        sa.Column('vendor', sa.String(length=50), nullable=True),
        sa.Column('transport', sa.String(length=20), nullable=True),
        sa.Column('command_used', sa.String(length=200), nullable=True),
        sa.Column('config_text', sa.Text(), nullable=False),
        sa.Column('sha256_hash', sa.String(length=64), nullable=False),
        sa.Column('line_count', sa.Integer(), nullable=True),
        sa.Column('byte_size', sa.Integer(), nullable=True),
        sa.Column('diff_from_prev', sa.Text(), nullable=True),
        sa.Column('has_changes', sa.Boolean(), nullable=False, server_default=sa.text('1')),
        sa.Column('status', sa.String(length=30), nullable=True),
        sa.Column('error_message', sa.String(length=500), nullable=True),
        sa.Column('captured_by', sa.String(length=100), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['device_id'], ['network_devices.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_cfg_snap_dev_created', 'device_config_snapshots', ['device_id', 'created_at'])
    op.create_index('ix_device_config_snapshots_device_id', 'device_config_snapshots', ['device_id'])
    op.create_index('ix_device_config_snapshots_sha256_hash', 'device_config_snapshots', ['sha256_hash'])
    op.create_index('ix_device_config_snapshots_created_at', 'device_config_snapshots', ['created_at'])

    # 3. SNMP trap events table
    op.create_table(
        'snmp_trap_events',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('device_id', sa.Integer(), nullable=True),
        sa.Column('source_ip', sa.String(length=50), nullable=False),
        sa.Column('snmp_version', sa.String(length=10), nullable=True),
        sa.Column('community', sa.String(length=100), nullable=True),
        sa.Column('trap_oid', sa.String(length=120), nullable=False),
        sa.Column('trap_name', sa.String(length=120), nullable=True),
        sa.Column('severity', sa.String(length=20), nullable=True),
        sa.Column('varbinds_json', sa.Text(), nullable=True),
        sa.Column('summary', sa.String(length=500), nullable=True),
        sa.Column('received_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['device_id'], ['network_devices.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_trap_src_ts', 'snmp_trap_events', ['source_ip', 'received_at'])
    op.create_index('ix_snmp_trap_events_device_id', 'snmp_trap_events', ['device_id'])
    op.create_index('ix_snmp_trap_events_source_ip', 'snmp_trap_events', ['source_ip'])
    op.create_index('ix_snmp_trap_events_trap_oid', 'snmp_trap_events', ['trap_oid'])
    op.create_index('ix_snmp_trap_events_received_at', 'snmp_trap_events', ['received_at'])

    # 4. Syslog messages table
    op.create_table(
        'syslog_messages',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('device_id', sa.Integer(), nullable=True),
        sa.Column('source_ip', sa.String(length=50), nullable=False),
        sa.Column('facility', sa.Integer(), nullable=True),
        sa.Column('severity', sa.Integer(), nullable=True),
        sa.Column('severity_label', sa.String(length=20), nullable=True),
        sa.Column('hostname', sa.String(length=150), nullable=True),
        sa.Column('app_name', sa.String(length=100), nullable=True),
        sa.Column('message', sa.Text(), nullable=False),
        sa.Column('raw_packet', sa.Text(), nullable=True),
        sa.Column('received_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['device_id'], ['network_devices.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('idx_syslog_dev_ts', 'syslog_messages', ['device_id', 'received_at'])
    op.create_index('idx_syslog_sev_ts', 'syslog_messages', ['severity', 'received_at'])
    op.create_index('ix_syslog_messages_device_id', 'syslog_messages', ['device_id'])
    op.create_index('ix_syslog_messages_source_ip', 'syslog_messages', ['source_ip'])
    op.create_index('ix_syslog_messages_received_at', 'syslog_messages', ['received_at'])

    # 5. Parent-child RCA & alarm suppression/escalation columns
    with op.batch_alter_table('network_devices', schema=None) as batch_op:
        batch_op.add_column(sa.Column('parent_device_id', sa.Integer(), nullable=True))
        batch_op.create_index('ix_network_devices_parent_device_id', ['parent_device_id'])
        batch_op.create_foreign_key('fk_network_devices_parent', 'network_devices', ['parent_device_id'], ['id'])

    with op.batch_alter_table('olt_alarms', schema=None) as batch_op:
        batch_op.add_column(sa.Column('escalation_level', sa.Integer(), nullable=True, server_default='0'))
        batch_op.add_column(sa.Column('is_suppressed', sa.Boolean(), nullable=True, server_default=sa.text('0')))
        batch_op.add_column(sa.Column('suppressed_by_device_id', sa.Integer(), nullable=True))
        batch_op.create_index('ix_olt_alarms_suppressed_by_device_id', ['suppressed_by_device_id'])
        batch_op.create_foreign_key('fk_olt_alarms_suppressed_by', 'network_devices', ['suppressed_by_device_id'], ['id'])

    # 6. PostgreSQL TimescaleDB hypertables & continuous aggregate rollups (skipped on SQLite)
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        has_tsdb = bind.execute(
            sa.text("SELECT 1 FROM pg_available_extensions WHERE name = 'timescaledb'")
        ).scalar()
        if has_tsdb:
            op.execute("CREATE EXTENSION IF NOT EXISTS timescaledb CASCADE;")
            for tbl, ts_col in (
                ('device_metric_history', 'created_at'),
                ('interface_metric_history', 'created_at'),
                ('onu_optical_metrics', 'created_at'),
                ('olt_health_metrics', 'created_at'),
            ):
                op.execute(f"UPDATE {tbl} SET {ts_col} = NOW() WHERE {ts_col} IS NULL;")
                op.execute(f"ALTER TABLE {tbl} ALTER COLUMN {ts_col} SET NOT NULL;")
                op.execute(f"ALTER TABLE {tbl} DROP CONSTRAINT IF EXISTS {tbl}_pkey;")
                op.execute(f"ALTER TABLE {tbl} ADD PRIMARY KEY (id, {ts_col});")
                op.execute(f"SELECT create_hypertable('{tbl}', '{ts_col}', migrate_data => TRUE, if_not_exists => TRUE);")
                op.execute(f"SELECT add_retention_policy('{tbl}', INTERVAL '90 days', if_not_exists => TRUE);")

            op.execute("""
                CREATE MATERIALIZED VIEW IF NOT EXISTS device_metric_5m_rollup
                WITH (timescaledb.continuous) AS
                SELECT
                    time_bucket('5 minutes', created_at) AS bucket,
                    device_id,
                    metric_type,
                    AVG(value) AS avg_value,
                    MIN(value) AS min_value,
                    MAX(value) AS max_value,
                    COUNT(*) AS sample_count
                FROM device_metric_history
                GROUP BY bucket, device_id, metric_type
                WITH NO DATA;
            """)
            op.execute("""
                SELECT add_continuous_aggregate_policy('device_metric_5m_rollup',
                    start_offset => INTERVAL '1 day',
                    end_offset => INTERVAL '5 minutes',
                    schedule_interval => INTERVAL '5 minutes',
                    if_not_exists => TRUE);
            """)

            op.execute("""
                CREATE MATERIALIZED VIEW IF NOT EXISTS interface_metric_1h_rollup
                WITH (timescaledb.continuous) AS
                SELECT
                    time_bucket('1 hour', created_at) AS bucket,
                    device_id,
                    if_index,
                    AVG(rx_rate_mbps) AS avg_rx_mbps,
                    MAX(rx_rate_mbps) AS max_rx_mbps,
                    AVG(tx_rate_mbps) AS avg_tx_mbps,
                    MAX(tx_rate_mbps) AS max_tx_mbps,
                    SUM(in_errors) AS total_in_errors,
                    SUM(out_errors) AS total_out_errors
                FROM interface_metric_history
                GROUP BY bucket, device_id, if_index
                WITH NO DATA;
            """)
            op.execute("""
                SELECT add_continuous_aggregate_policy('interface_metric_1h_rollup',
                    start_offset => INTERVAL '7 days',
                    end_offset => INTERVAL '1 hour',
                    schedule_interval => INTERVAL '1 hour',
                    if_not_exists => TRUE);
            """)


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        op.execute("DROP MATERIALIZED VIEW IF EXISTS interface_metric_1h_rollup CASCADE;")
        op.execute("DROP MATERIALIZED VIEW IF EXISTS device_metric_5m_rollup CASCADE;")

    with op.batch_alter_table('olt_alarms', schema=None) as batch_op:
        batch_op.drop_constraint('fk_olt_alarms_suppressed_by', type_='foreignkey')
        batch_op.drop_index('ix_olt_alarms_suppressed_by_device_id')
        batch_op.drop_column('suppressed_by_device_id')
        batch_op.drop_column('is_suppressed')
        batch_op.drop_column('escalation_level')

    with op.batch_alter_table('network_devices', schema=None) as batch_op:
        batch_op.drop_constraint('fk_network_devices_parent', type_='foreignkey')
        batch_op.drop_index('ix_network_devices_parent_device_id')
        batch_op.drop_column('parent_device_id')

    op.drop_table('syslog_messages')
    op.drop_table('snmp_trap_events')
    op.drop_table('device_config_snapshots')
    op.drop_table('maintenance_windows')
