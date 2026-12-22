/* ==========================================================================
   OrbiNMS ColumnFilter Module Configs: Admin, Workbench & ONU Operations
   Domain-typed per column property: http, latency, size, percent (sla),
   boolean, vlan, bandwidth, mac, ip, date, enum, number, text.
   ========================================================================== */
(function (global) {
    'use strict';

    const configs = (global.ColumnFilterConfigs = global.ColumnFilterConfigs || []);

    configs.push({
        id: 'admin-workbench',
        tables: [
            /* ---------- System Settings (settings.html) ---------- */
            {
                page: 'settings.html',
                tbodySelector: '#ssoLogsBody',
                columns: [
                    { key: 'time', matchHeader: 'time', label: 'Time', type: 'date' },
                    { key: 'source', matchHeader: 'source', label: 'Source', type: 'enum' },
                    { key: 'client_ip', matchHeader: 'client ip', label: 'Client IP', type: 'ip' },
                    { key: 'outcome', matchHeader: 'outcome', label: 'Outcome', type: 'enum' },
                    { key: 'http', matchHeader: 'http', label: 'HTTP', type: 'http' },
                    { key: 'latency', matchHeader: 'latency', label: 'Latency (ms)', type: 'latency' },
                    { key: 'detail', matchHeader: 'detail', label: 'Detail', type: 'text', sortable: false }
                ]
            },
            {
                page: 'settings.html',
                tbodySelector: '#usersTableBody',
                columns: [
                    { key: 'name', matchHeader: 'name', label: 'Name', type: 'text' },
                    { key: 'email', matchHeader: 'email', label: 'Email', type: 'text' },
                    { key: 'role', matchHeader: 'role', label: 'Role', type: 'enum' },
                    { key: 'tenant', matchHeader: 'tenant', label: 'Tenant / Sites', type: 'text' },
                    { key: 'perms', matchHeader: 'permissions', label: 'Permissions', type: 'text', sortable: false },
                    { key: 'tfa', matchHeader: '2fa', label: '2FA', type: 'boolean', trueLabel: 'Enabled', falseLabel: 'Off' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' }
                ]
            },
            {
                page: 'settings.html',
                tbodySelector: '#rolesTableBody',
                columns: [
                    { key: 'role', matchHeader: 'role', label: 'Role', type: 'text' },
                    { key: 'desc', matchHeader: 'description', label: 'Description', type: 'text', sortable: false },
                    { key: 'perms', matchHeader: 'permissions', label: 'Permissions', type: 'text', sortable: false },
                    { key: 'type', matchHeader: 'type', label: 'Type', type: 'enum' }
                ]
            },
            {
                page: 'settings.html',
                tbodySelector: '#backupsTableBody',
                columns: [
                    { key: 'filename', matchHeader: 'filename', label: 'Filename', type: 'text' },
                    { key: 'tier', matchHeader: 'tier', label: 'Tier', type: 'enum' },
                    { key: 'size', matchHeader: 'size', label: 'Size', type: 'size' },
                    { key: 'created', matchHeader: 'created', label: 'Created', type: 'date' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' }
                ]
            },
            {
                page: 'settings.html',
                tbodySelector: '#auditTableBody',
                columns: [
                    { key: 'time', matchHeader: 'time', label: 'Time', type: 'date' },
                    { key: 'actor', matchHeader: 'actor', label: 'Actor', type: 'enum' },
                    { key: 'module', matchHeader: 'module', label: 'Module', type: 'enum' },
                    { key: 'action', matchHeader: 'action', label: 'Action', type: 'enum' },
                    { key: 'record', matchHeader: 'record', label: 'Record', type: 'text' },
                    { key: 'ip', matchHeader: 'ip', label: 'IP', type: 'ip' }
                ]
            },

            /* ---------- Ops Workbench (workbench.html) ---------- */
            {
                page: 'workbench.html',
                tbodySelector: '#vendorProfilesBody',
                columns: [
                    { key: 'vendor', matchHeader: 'vendor', label: 'Vendor', type: 'enum' },
                    { key: 'family', matchHeader: 'family', label: 'Family', type: 'enum' },
                    { key: 'adapter', matchHeader: 'adapter', label: 'Adapter', type: 'text' },
                    { key: 'models', matchHeader: 'models', label: 'Supported Models', type: 'text', sortable: false },
                    { key: 'sysobj', matchHeader: 'sysobjectid', label: 'sysObjectID Prefixes', type: 'mac' },
                    { key: 'provisioning', matchHeader: 'provisioning', label: 'Provisioning', type: 'enum' }
                ]
            },
            {
                page: 'workbench.html',
                tbodySelector: '#mwTableBody',
                columns: [
                    { key: 'title', matchHeader: 'title', label: 'Title', type: 'text' },
                    { key: 'scope', matchHeader: 'scope', label: 'Scope', type: 'text' },
                    { key: 'start', matchHeader: 'start', label: 'Start', type: 'date' },
                    { key: 'end', matchHeader: 'end', label: 'End', type: 'date' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' }
                ]
            },
            {
                page: 'workbench.html',
                tbodySelector: '#cfgSnapshotsBody',
                columns: [
                    { key: 'rev', matchHeader: 'rev', label: 'Rev', type: 'number' },
                    { key: 'command', matchHeader: 'command', label: 'Command', type: 'text' },
                    { key: 'delta', matchHeader: 'delta', label: 'Delta', type: 'number' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' },
                    { key: 'captured', matchHeader: 'captured', label: 'Captured', type: 'date' }
                ]
            },
            {
                page: 'workbench.html',
                tbodySelector: '#trapsBody',
                columns: [
                    { key: 'source', matchHeader: 'source', label: 'Source', type: 'ip' },
                    { key: 'trap', matchHeader: 'trap', label: 'Trap', type: 'enum' },
                    { key: 'severity', matchHeader: 'severity', label: 'Severity', type: 'enum' },
                    { key: 'summary', matchHeader: 'summary', label: 'Summary', type: 'text', sortable: false },
                    { key: 'time', matchHeader: 'time', label: 'Time', type: 'date' }
                ]
            },
            {
                page: 'workbench.html',
                tbodySelector: '#syslogBody',
                columns: [
                    { key: 'source', matchHeader: 'source', label: 'Source', type: 'ip' },
                    { key: 'level', matchHeader: 'level', label: 'Level', type: 'enum' },
                    { key: 'app', matchHeader: 'app', label: 'App', type: 'enum' },
                    { key: 'message', matchHeader: 'message', label: 'Message', type: 'text', sortable: false },
                    { key: 'time', matchHeader: 'time', label: 'Time', type: 'date' }
                ]
            },
            {
                page: 'workbench.html',
                tbodySelector: '#pollersBody',
                columns: [
                    { key: 'node', matchHeader: 'node', label: 'Node', type: 'text' },
                    { key: 'host', matchHeader: 'host', label: 'Host', type: 'ip' },
                    { key: 'site', matchHeader: 'site', label: 'Site', type: 'enum' },
                    { key: 'backend', matchHeader: 'backend', label: 'Backend', type: 'enum' },
                    { key: 'workers', matchHeader: 'workers', label: 'Workers', type: 'number' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' },
                    { key: 'heartbeat', matchHeader: 'heartbeat', label: 'Heartbeat', type: 'date' }
                ]
            },
            {
                page: 'workbench.html',
                tbodySelector: '#slaBody',
                columns: [
                    { key: 'device', matchHeader: 'device', label: 'Device', type: 'text', suggestions: true },
                    { key: 'site', matchHeader: 'site', label: 'Site', type: 'enum' },
                    { key: 'down', matchHeader: 'down', label: 'Down (m)', type: 'number' },
                    { key: 'excused', matchHeader: 'excused', label: 'Excused (m)', type: 'number' },
                    { key: 'sla', matchHeader: 'sla %', label: 'SLA %', type: 'percent', presetGroup: 'sla' },
                    { key: 'p95', matchHeader: 'p95', label: 'P95 (Mbps)', type: 'bandwidth' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' }
                ]
            },
            {
                page: 'workbench.html',
                tbodySelector: '#apiKeysBody',
                columns: [
                    { key: 'name', matchHeader: 'name', label: 'Name', type: 'text' },
                    { key: 'prefix', matchHeader: 'prefix', label: 'Prefix', type: 'text' },
                    { key: 'tenant', matchHeader: 'tenant', label: 'Tenant', type: 'enum' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' }
                ]
            },
            {
                page: 'workbench.html',
                tbodySelector: '#webhooksBody',
                columns: [
                    { key: 'name', matchHeader: 'name', label: 'Name', type: 'text' },
                    { key: 'type', matchHeader: 'type', label: 'Type', type: 'enum' },
                    { key: 'last_http', matchHeader: 'last http', label: 'Last HTTP', type: 'http' }
                ]
            },
            {
                page: 'workbench.html',
                tbodySelector: '#probesBody',
                columns: [
                    { key: 'probe', matchHeader: 'probe', label: 'Probe', type: 'text' },
                    { key: 'type', matchHeader: 'type', label: 'Type', type: 'enum' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' },
                    { key: 'latency', matchHeader: 'latency', label: 'Latency (ms)', type: 'latency' }
                ]
            },
            {
                page: 'workbench.html',
                tbodySelector: '#topologyBody',
                columns: [
                    { key: 'source', matchHeader: 'source', label: 'Source', type: 'text' },
                    { key: 'local_port', matchHeader: 'local port', label: 'Local Port', type: 'text' },
                    { key: 'neighbor', matchHeader: 'neighbor', label: 'Neighbor', type: 'text' },
                    { key: 'remote_port', matchHeader: 'remote port', label: 'Remote Port', type: 'text' },
                    { key: 'protocol', matchHeader: 'protocol', label: 'Protocol', type: 'enum' }
                ]
            },
            {
                page: 'workbench.html',
                tbodySelector: '#mibOidsBody',
                columns: [
                    { key: 'symbol', matchHeader: 'symbol', label: 'Module::Symbol', type: 'text' },
                    { key: 'oid', matchHeader: 'oid', label: 'OID', type: 'mac' },
                    { key: 'vendor', matchHeader: 'vendor', label: 'Vendor', type: 'enum' },
                    { key: 'syntax', matchHeader: 'syntax', label: 'Syntax', type: 'enum' },
                    { key: 'access', matchHeader: 'access', label: 'Access', type: 'enum' }
                ]
            },
            {
                page: 'workbench.html',
                tbodySelector: '#rwAuditBody',
                columns: [
                    { key: 'time', matchHeader: 'time', label: 'Time', type: 'date' },
                    { key: 'device', matchHeader: 'device', label: 'Device', type: 'text', suggestions: true },
                    { key: 'operator', matchHeader: 'operator', label: 'Operator', type: 'enum' },
                    { key: 'oid', matchHeader: 'oid', label: 'OID / Op', type: 'text' },
                    { key: 'change', matchHeader: 'old -> new', label: 'Old -> New', type: 'text', sortable: false },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' }
                ]
            },

            /* ---------- ONU Operations (onu-operations.html) ---------- */
            {
                page: 'onu-operations.html',
                tbodySelector: '#deepWanTbody',
                columns: [
                    { key: 'wan', matchHeader: 'wan #', label: 'WAN #', type: 'number' },
                    { key: 'name', matchHeader: 'name', label: 'Name', type: 'text' },
                    { key: 'mode', matchHeader: 'mode', label: 'Mode', type: 'enum' },
                    { key: 'service', matchHeader: 'service', label: 'Service', type: 'enum' },
                    { key: 'vlan', matchHeader: 'vlan', label: 'VLAN', type: 'vlan' },
                    { key: 'username', matchHeader: 'username', label: 'Username', type: 'text' },
                    { key: 'password', matchHeader: 'password', label: 'Password', type: 'text', sortable: false },
                    { key: 'mtu', matchHeader: 'mtu', label: 'MTU', type: 'number' },
                    { key: 'ip', matchHeader: 'ip address', label: 'IP Address', type: 'ip' }
                ]
            },
            {
                page: 'onu-operations.html',
                tbodySelector: '#deepWifiRadioTbody',
                columns: [
                    { key: 'radio', matchHeader: 'radio', label: 'Radio', type: 'enum' },
                    { key: 'state', matchHeader: 'state', label: 'State', type: 'enum' },
                    { key: 'standard', matchHeader: 'standard', label: 'Standard', type: 'enum' },
                    { key: 'channel', matchHeader: 'channel', label: 'Channel', type: 'number' },
                    { key: 'width', matchHeader: 'width', label: 'Width', type: 'enum' },
                    { key: 'rf_power', matchHeader: 'rf power', label: 'RF Power', type: 'number' }
                ]
            },
            {
                page: 'onu-operations.html',
                tbodySelector: '#deepWifiSsidTbody',
                columns: [
                    { key: 'idx', matchHeader: 'ssid idx', label: 'SSID Idx', type: 'number' },
                    { key: 'name', matchHeader: 'ssid name', label: 'SSID Name', type: 'text' },
                    { key: 'broadcast', matchHeader: 'broadcast', label: 'Broadcast', type: 'boolean', trueLabel: 'Broadcast', falseLabel: 'Hidden' },
                    { key: 'security', matchHeader: 'security', label: 'Security / Auth', type: 'enum' },
                    { key: 'wpa', matchHeader: 'wpa passphrase', label: 'WPA Passphrase', type: 'text', sortable: false }
                ]
            },
            {
                page: 'onu-operations.html',
                tbodySelector: '#deepLanTbody',
                columns: [
                    { key: 'port', matchHeader: 'port', label: 'Port', type: 'text' },
                    { key: 'admin', matchHeader: 'admin', label: 'Admin', type: 'enum' },
                    { key: 'link', matchHeader: 'link', label: 'Link', type: 'enum' },
                    { key: 'speed', matchHeader: 'speed', label: 'Speed/Duplex', type: 'bandwidth' },
                    { key: 'loop', matchHeader: 'loop', label: 'Loop Detect', type: 'boolean', trueLabel: 'Loop', falseLabel: 'Clean' },
                    { key: 'max_frame', matchHeader: 'max frame', label: 'Max Frame', type: 'number' }
                ]
            },
            {
                page: 'onu-operations.html',
                tbodySelector: '#deepMacTbody',
                columns: [
                    { key: 'mac', matchHeader: 'mac', label: 'Learned MAC', type: 'mac' },
                    { key: 'vlan', matchHeader: 'vlan', label: 'VLAN', type: 'vlan' },
                    { key: 'type', matchHeader: 'type', label: 'Type', type: 'enum' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' }
                ]
            },
            {
                page: 'onu-operations.html',
                tbodySelector: '#lanPortsPreconfigTbody',
                columns: [
                    { key: 'port', matchHeader: 'port', label: 'Port', type: 'text' },
                    { key: 'admin', matchHeader: 'admin', label: 'Admin', type: 'enum' },
                    { key: 'link', matchHeader: 'link', label: 'Link', type: 'enum' },
                    { key: 'speed', matchHeader: 'speed', label: 'Speed', type: 'bandwidth' },
                    { key: 'auto_neg', matchHeader: 'auto-neg', label: 'Auto-Neg', type: 'boolean', trueLabel: 'Auto', falseLabel: 'Manual' },
                    { key: 'isolation', matchHeader: 'isolation', label: 'Isolation', type: 'boolean', trueLabel: 'Isolated', falseLabel: 'Open' }
                ]
            },
            {
                page: 'onu-operations.html',
                tbodySelector: '#wanPreconfigTbody',
                columns: [
                    { key: 'idx', matchHeader: 'idx', label: 'Idx', type: 'number' },
                    { key: 'mode', matchHeader: 'mode', label: 'Mode', type: 'enum' },
                    { key: 'type', matchHeader: 'type', label: 'Type', type: 'enum' },
                    { key: 'vlan', matchHeader: 'vlan', label: 'VLAN', type: 'vlan' },
                    { key: 'user', matchHeader: 'pppoe user', label: 'PPPoE User', type: 'text' },
                    { key: 'password', matchHeader: 'password', label: 'Password', type: 'text', sortable: false },
                    { key: 'mtu', matchHeader: 'mtu', label: 'MTU', type: 'number' },
                    { key: 'load', matchHeader: 'load', label: 'Load', type: 'text' }
                ]
            },
            {
                page: 'onu-operations.html',
                tableSelector: '#autoFindTable',
                tbodySelector: '#autoFindTbody',
                columns: [
                    { key: 'pon', matchHeader: 'pon port', label: 'PON Port', type: 'enum' },
                    { key: 'serial', matchHeader: 'serial', label: 'Serial', type: 'mac' },
                    { key: 'model', matchHeader: 'model', label: 'Model', type: 'enum' },
                    { key: 'discovered', matchHeader: 'discovered', label: 'Discovered', type: 'date' }
                ]
            }
        ]
    });
})(window);
