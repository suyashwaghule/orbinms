/* ==========================================================================
   OrbiNMS ColumnFilter Module Configs: Operations (Domain-Typed)
   Matches each column's actual data property:
   ip (CIDR/prefix), mac, vlan, percent, latency, duration, boolean,
   enum, date, number, text.
   ========================================================================== */
(function (global) {
    'use strict';

    const configs = (global.ColumnFilterConfigs = global.ColumnFilterConfigs || []);

    configs.push({
        id: 'operations',
        tables: [
            /* ---------- Auto-Discovery (auto-discovery.html) ---------- */
            {
                page: 'auto-discovery.html',
                tbodySelector: '#devicesTbody',
                columns: [
                    { key: 'name', matchHeader: 'device name', label: 'Device Name', type: 'text', suggestions: true },
                    { key: 'ip', matchHeader: 'ip address', label: 'IP Address', type: 'ip' },
                    { key: 'mac', matchHeader: 'mac address', label: 'MAC Address', type: 'mac' },
                    { key: 'vendor', matchHeader: 'vendor', label: 'Vendor', type: 'enum' },
                    { key: 'model', matchHeader: 'model', label: 'Model', type: 'text', suggestions: true },
                    { key: 'type', matchHeader: 'device type', label: 'Device Type', type: 'enum' },
                    { key: 'snmp', matchHeader: 'snmp', label: 'SNMP', type: 'enum' },
                    { key: 'availability', matchHeader: 'availability', label: 'Availability', type: 'enum' },
                    { key: 'method', matchHeader: 'method', label: 'Method', type: 'enum' },
                    { key: 'last_discovered', matchHeader: 'last discovered', label: 'Last Discovered', type: 'date' }
                ]
            },
            {
                page: 'auto-discovery.html',
                tbodySelector: '#jobsTbody',
                columns: [
                    { key: 'job', matchHeader: 'job name', label: 'Job Name', type: 'text' },
                    { key: 'targets', matchHeader: 'targets', label: 'Targets', type: 'ip' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' },
                    { key: 'stats', matchHeader: 'stats', label: 'Stats', type: 'text', sortable: false }
                ]
            },
            {
                page: 'auto-discovery.html',
                tbodySelector: '#historyTbody',
                columns: [
                    { key: 'time', matchHeader: 'time', label: 'Time', type: 'date' },
                    { key: 'event', matchHeader: 'event', label: 'Event', type: 'enum' },
                    { key: 'summary', matchHeader: 'summary', label: 'Summary', type: 'text', sortable: false },
                    { key: 'actor', matchHeader: 'actor', label: 'Actor', type: 'enum' }
                ]
            },
            {
                page: 'auto-discovery.html',
                tbodySelector: '#credListTbody',
                columns: [
                    { key: 'name', matchHeader: 'name', label: 'Name', type: 'text' },
                    { key: 'version', matchHeader: 'version', label: 'Version', type: 'enum' },
                    { key: 'details', matchHeader: 'details', label: 'Details', type: 'text', sortable: false },
                    { key: 'port', matchHeader: 'port', label: 'Port', type: 'number' }
                ]
            },
            {
                page: 'auto-discovery.html',
                tbodySelector: '#subnetListTbody',
                columns: [
                    { key: 'cidr', matchHeader: 'cidr', label: 'CIDR', type: 'ip' },
                    { key: 'source', matchHeader: 'source', label: 'Source', type: 'enum' },
                    { key: 'authorized', matchHeader: 'authorized', label: 'Authorized', type: 'boolean', trueLabel: 'Authorized', falseLabel: 'Unauthorized' },
                    { key: 'scans', matchHeader: 'scans', label: 'Scans', type: 'number' }
                ]
            },

            /* ---------- Downtime & Logs (downtime.html) ---------- */
            {
                page: 'downtime.html',
                tbodySelector: '#incidentsTbody',
                columns: [
                    { key: 'id', matchHeader: 'id', label: 'ID', type: 'number' },
                    { key: 'severity', matchHeader: 'severity', label: 'Severity', type: 'enum' },
                    { key: 'description', matchHeader: 'description', label: 'Description', type: 'text', sortable: false },
                    { key: 'device', matchHeader: 'device', label: 'Device', type: 'text', suggestions: true },
                    { key: 'started', matchHeader: 'started', label: 'Started', type: 'date' },
                    { key: 'resolved', matchHeader: 'resolved', label: 'Resolved', type: 'date' },
                    { key: 'duration', matchHeader: 'duration', label: 'Duration', type: 'duration' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' }
                ]
            },

            /* ---------- GIS Map Splice Matrix (gis-map.html) ---------- */
            {
                page: 'gis-map.html',
                tbodySelector: '#spliceMatrixTableBody',
                columns: [
                    { key: 'ingress', matchHeader: 'ingress', label: 'Ingress', type: 'text' },
                    { key: 'joint', matchHeader: 'splice joint', label: 'Splice Joint', type: 'text' },
                    { key: 'egress', matchHeader: 'egress', label: 'Egress Port', type: 'text' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' }
                ]
            },

            /* ---------- IPAM & Subnets (ip-management.html) ---------- */
            {
                page: 'ip-management.html',
                tbodySelector: '#poolsTableBody',
                columns: [
                    { key: 'name', matchHeader: 'pool name', label: 'Pool Name', type: 'text', suggestions: true },
                    { key: 'cidr', matchHeader: 'cidr', label: 'CIDR', type: 'ip' },
                    { key: 'gateway', matchHeader: 'gateway', label: 'Gateway', type: 'ip' },
                    { key: 'type', matchHeader: 'type', label: 'Type', type: 'enum' },
                    { key: 'sub_pools', matchHeader: 'sub-pools', label: 'Sub-Pools', type: 'number' },
                    { key: 'capacity', matchHeader: 'capacity', label: 'Capacity', type: 'number' },
                    { key: 'used', matchHeader: 'used', label: 'Used', type: 'number' },
                    { key: 'free', matchHeader: 'free', label: 'Free', type: 'number' },
                    { key: 'usage', matchHeader: 'usage', label: 'Usage %', type: 'percent', presetGroup: 'utilization' }
                ]
            },
            {
                page: 'ip-management.html',
                tbodySelector: '#subPoolsTableBody',
                columns: [
                    { key: 'name', matchHeader: 'sub-pool', label: 'Sub-Pool', type: 'text' },
                    { key: 'parent', matchHeader: 'parent pool', label: 'Parent Pool', type: 'enum' },
                    { key: 'cidr', matchHeader: 'cidr', label: 'CIDR', type: 'ip' },
                    { key: 'purpose', matchHeader: 'purpose', label: 'Purpose', type: 'enum' },
                    { key: 'gateway', matchHeader: 'gateway', label: 'Gateway', type: 'ip' },
                    { key: 'vlan', matchHeader: 'vlan', label: 'VLAN', type: 'vlan' },
                    { key: 'allocated', matchHeader: 'allocated', label: 'Allocated', type: 'number' },
                    { key: 'usage', matchHeader: 'usage', label: 'Usage %', type: 'percent', presetGroup: 'utilization' },
                    { key: 'desc', matchHeader: 'description', label: 'Description', type: 'text', sortable: false }
                ]
            },
            {
                page: 'ip-management.html',
                tbodySelector: '#availableIpsTbody',
                columns: [
                    { key: 'ip', matchHeader: 'ip address', label: 'IP Address', type: 'ip' },
                    { key: 'pool', matchHeader: 'pool', label: 'Pool', type: 'enum' },
                    { key: 'type', matchHeader: 'type', label: 'Type', type: 'enum' },
                    { key: 'cidr', matchHeader: 'cidr', label: 'CIDR', type: 'ip' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' }
                ]
            },
            {
                page: 'ip-management.html',
                tbodySelector: '#allocationsTbody',
                columns: [
                    { key: 'ip', matchHeader: 'ip address', label: 'IP Address', type: 'ip' },
                    { key: 'pool', matchHeader: 'pool', label: 'Pool', type: 'enum' },
                    { key: 'customer', matchHeader: 'customer', label: 'Customer', type: 'text', suggestions: true },
                    { key: 'nas', matchHeader: 'nas address', label: 'NAS Address', type: 'ip' },
                    { key: 'desc', matchHeader: 'description', label: 'Description', type: 'text', sortable: false },
                    { key: 'allocated_date', matchHeader: 'allocated date', label: 'Allocated Date', type: 'date' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' }
                ]
            },
            {
                page: 'ip-management.html',
                tbodySelector: '#spHostTbody',
                columns: [
                    { key: 'ip', matchHeader: 'ip address', label: 'IP Address', type: 'ip' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' },
                    { key: 'device', matchHeader: 'device', label: 'Device', type: 'text' },
                    { key: 'type', matchHeader: 'type', label: 'Type', type: 'enum' },
                    { key: 'notes', matchHeader: 'notes', label: 'Notes', type: 'text', sortable: false }
                ]
            },
            {
                page: 'ip-management.html',
                tbodySelector: '#ppHostTbody',
                columns: [
                    { key: 'ip', matchHeader: 'ip address', label: 'IP Address', type: 'ip' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' },
                    { key: 'sub_pool', matchHeader: 'sub-pool', label: 'Sub-Pool', type: 'enum' },
                    { key: 'assigned', matchHeader: 'assigned to', label: 'Assigned To', type: 'text' },
                    { key: 'type', matchHeader: 'type', label: 'Type', type: 'enum' },
                    { key: 'notes', matchHeader: 'notes', label: 'Notes', type: 'text', sortable: false }
                ]
            },

            /* ---------- External Services (services.html) ---------- */
            {
                page: 'services.html',
                tbodySelector: '#eventLogsBody',
                columns: [
                    { key: 'time', matchHeader: 'time', label: 'Time', type: 'date' },
                    { key: 'service', matchHeader: 'service', label: 'Service', type: 'enum' },
                    { key: 'host', matchHeader: 'host', label: 'Host', type: 'ip' },
                    { key: 'event', matchHeader: 'event', label: 'Event', type: 'enum' },
                    { key: 'latency', matchHeader: 'latency', label: 'Latency (ms)', type: 'latency' },
                    { key: 'notified', matchHeader: 'notified', label: 'Notified', type: 'boolean', trueLabel: 'Notified', falseLabel: 'Not Sent' }
                ]
            },

            /* ---------- Notification Policy (notifications.html) ---------- */
            {
                page: 'notifications.html',
                tbodySelector: '#rulesTableBody',
                columns: [
                    { key: 'event', matchHeader: 'event', label: 'Event', type: 'text', suggestions: true },
                    { key: 'trigger', matchHeader: 'trigger', label: 'Trigger', type: 'enum' },
                    { key: 'channels', matchHeader: 'channels', label: 'Channels', type: 'enum', matchMode: 'contains' },
                    { key: 'recipients', matchHeader: 'recipients', label: 'Recipients', type: 'text' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'boolean', trueLabel: 'Active', falseLabel: 'Disabled' }
                ]
            },
            {
                page: 'notifications.html',
                tbodySelector: '#logsTableBody',
                columns: [
                    { key: 'time', matchHeader: 'time', label: 'Time', type: 'date' },
                    { key: 'event', matchHeader: 'event', label: 'Event', type: 'enum' },
                    { key: 'channel', matchHeader: 'channel', label: 'Channel', type: 'enum' },
                    { key: 'recipient', matchHeader: 'recipient', label: 'Recipient', type: 'text' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' },
                    { key: 'operator', matchHeader: 'operator', label: 'Operator', type: 'enum' }
                ]
            },

            /* ---------- Mobile App (mobile-app.html) ---------- */
            {
                page: 'mobile-app.html',
                tableSelector: '#pairedDevicesTable',
                tbodySelector: '#pairedDevicesTbody',
                columns: [
                    { key: 'device', matchHeader: 'device', label: 'Device', type: 'text' },
                    { key: 'user', matchHeader: 'user', label: 'User', type: 'enum' },
                    { key: 'platform', matchHeader: 'platform', label: 'Platform', type: 'enum' },
                    { key: 'paired', matchHeader: 'paired', label: 'Paired', type: 'date' },
                    { key: 'last_active', matchHeader: 'last active', label: 'Last Active', type: 'date' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' }
                ]
            }
        ]
    });
})(window);
