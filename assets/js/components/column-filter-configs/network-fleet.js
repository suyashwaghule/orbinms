/* ==========================================================================
   OrbiNMS ColumnFilter Module Configs: Network Fleet (Domain-Typed)
   Every column uses the filter & sort tailored to its real network data:
   ip, mac, optical, bandwidth, size, percent, temp, duration, vlan, enum,
   boolean, number, date, text, and typed compound sub-fields.
   ========================================================================== */
(function (global) {
    'use strict';

    const configs = (global.ColumnFilterConfigs = global.ColumnFilterConfigs || []);

    configs.push({
        id: 'network-fleet',
        tables: [
            /* ---------- OLT Management (olt-details.html) ---------- */
            {
                page: 'olt-details.html',
                tbodySelector: '#fleetTableBody',
                columns: [
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' },
                    { key: 'type', matchHeader: 'type', label: 'Type', type: 'enum' },
                    { key: 'name', matchHeader: 'olt name', label: 'OLT Name', type: 'text', suggestions: true },
                    { key: 'ip', matchHeader: 'ip address', label: 'IP Address', type: 'ip' },
                    {
                        key: 'vendor_model',
                        matchHeader: 'vendor',
                        label: 'Vendor / Model',
                        type: 'compound',
                        fields: [
                            { key: 'vendor', label: 'Vendor', type: 'enum', separator: '/', partIndex: 0 },
                            { key: 'model', label: 'Model', type: 'text', separator: '/', partIndex: 1 }
                        ]
                    },
                    { key: 'onus', matchHeader: 'onus', label: 'ONUs', type: 'number' },
                    { key: 'next_poll', matchHeader: 'next poll', label: 'Next Poll', type: 'duration' }
                ]
            },
            {
                page: 'olt-details.html',
                tbodySelector: '#tablePonSummaryBody',
                columns: [
                    { key: 'pon', matchHeader: 'pon', label: 'PON', type: 'enum' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' },
                    { key: 'total', matchHeader: 'total', label: 'Total ONUs', type: 'number' },
                    { key: 'online', matchHeader: 'online', label: 'Online', type: 'number' },
                    { key: 'offline', matchHeader: 'offline', label: 'Offline', type: 'number' },
                    { key: 'los', matchHeader: 'los', label: 'LOS', type: 'number' },
                    { key: 'rx', matchHeader: 'rx', label: 'RX (dBm)', type: 'optical' },
                    { key: 'tx', matchHeader: 'tx', label: 'TX (dBm)', type: 'optical' }
                ]
            },
            {
                page: 'olt-details.html',
                tbodySelector: '#tableRecentAlarmsBody',
                columns: [
                    { key: 'time', matchHeader: 'time', label: 'Time (IST)', type: 'date' },
                    { key: 'severity', matchHeader: 'severity', label: 'Severity', type: 'enum' },
                    { key: 'message', matchHeader: 'message', label: 'Message', type: 'text', sortable: false },
                    { key: 'source', matchHeader: 'source', label: 'Source', type: 'enum' }
                ]
            },
            {
                page: 'olt-details.html',
                tableSelector: '#oltAlarmsTable',
                tbodySelector: '#oltAlarmsTbody',
                columns: [
                    { key: 'code', matchHeader: 'code', label: 'Code', type: 'enum' },
                    { key: 'severity', matchHeader: 'severity', label: 'Severity', type: 'enum' },
                    { key: 'source', matchHeader: 'source', label: 'Source', type: 'text', suggestions: true },
                    { key: 'message', matchHeader: 'message', label: 'Message', type: 'text', sortable: false },
                    { key: 'count', matchHeader: 'count', label: 'Count', type: 'number' },
                    { key: 'raised', matchHeader: 'raised', label: 'Raised', type: 'date' },
                    { key: 'cleared', matchHeader: 'cleared', label: 'Cleared', type: 'date' }
                ]
            },
            {
                page: 'olt-details.html',
                tableSelector: '#tableOltDowntime',
                tbodySelector: '#oltDowntimeTbody',
                columns: [
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' },
                    { key: 'started', matchHeader: 'started', label: 'Started', type: 'date' },
                    { key: 'restored', matchHeader: 'restored', label: 'Restored', type: 'date' },
                    { key: 'duration', matchHeader: 'duration', label: 'Duration', type: 'duration' },
                    { key: 'cause', matchHeader: 'cause', label: 'Cause', type: 'enum' }
                ]
            },
            {
                page: 'olt-details.html',
                tableSelector: '#onuMainTable',
                tbodySelector: '#onusTbody',
                observeHeaders: true,
                columns: [
                    { key: 'onu', matchHeader: 'onu', label: 'ONU', type: 'text' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' },
                    { key: 'subscriber', matchHeader: 'subscriber', label: 'Subscriber', type: 'text', suggestions: true },
                    { key: 'model', matchHeader: 'model', label: 'Model', type: 'enum' },
                    { key: 'pon', matchHeader: 'pon', label: 'PON', type: 'enum' },
                    { key: 'serial', matchHeader: 'serial', label: 'Serial', type: 'mac' },
                    { key: 'mac', matchHeader: 'mac', label: 'MAC Address', type: 'mac' },
                    { key: 'vlan', matchHeader: 'vlan', label: 'VLAN', type: 'vlan' },
                    {
                        key: 'traffic',
                        matchHeader: 'traffic',
                        label: 'Traffic (Down / Up)',
                        type: 'compound',
                        fields: [
                            { key: 'down', label: 'Download', type: 'bandwidth', separator: '/', partIndex: 0 },
                            { key: 'up', label: 'Upload', type: 'bandwidth', separator: '/', partIndex: 1 }
                        ]
                    },
                    { key: 'rx', matchHeader: 'rx', label: 'Rx (dBm)', type: 'optical' },
                    { key: 'tx', matchHeader: 'tx', label: 'Tx (dBm)', type: 'optical' },
                    { key: 'state_change', matchHeader: 'state change', label: 'State Change', type: 'date' },
                    { key: 'last_seen', matchHeader: 'last seen', label: 'Last Seen', type: 'date' }
                ]
            },
            {
                page: 'olt-details.html',
                tableSelector: '#tablePonMac',
                tbodySelector: '#macTableBody',
                columns: [
                    { key: 'vlan', matchHeader: 'vlan', label: 'VLAN', type: 'vlan' },
                    { key: 'mac', matchHeader: 'mac', label: 'MAC Address', type: 'mac' },
                    { key: 'vendor', matchHeader: 'vendor', label: 'Vendor', type: 'enum' },
                    { key: 'type', matchHeader: 'type', label: 'Type', type: 'enum' },
                    { key: 'slot', matchHeader: 'slot', label: 'Slot', type: 'number' },
                    { key: 'pon_port', matchHeader: 'pon port', label: 'PON Port', type: 'enum' },
                    { key: 'onu', matchHeader: 'onu', label: 'ONU', type: 'text' },
                    { key: 'gem_port', matchHeader: 'gem port', label: 'GEM Port', type: 'number' },
                    { key: 'name', matchHeader: 'name', label: 'Name', type: 'text' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' }
                ]
            },
            {
                page: 'olt-details.html',
                tbodySelector: '#autoFindTbody',
                columns: [
                    { key: 'pon', matchHeader: 'pon', label: 'PON Port', type: 'enum' },
                    { key: 'serial', matchHeader: 'serial', label: 'Serial / MAC', type: 'mac' },
                    { key: 'loid', matchHeader: 'loid', label: 'LOID', type: 'text' },
                    { key: 'model', matchHeader: 'model', label: 'Model', type: 'enum' },
                    { key: 'state', matchHeader: 'state', label: 'State', type: 'enum' }
                ]
            },
            {
                page: 'olt-details.html',
                tbodySelector: '#sfpTransceiverTbody',
                columns: [
                    { key: 'port', matchHeader: 'port', label: 'Port', type: 'text' },
                    { key: 'vendor', matchHeader: 'vendor', label: 'Vendor', type: 'enum' },
                    { key: 'part', matchHeader: 'part no', label: 'Part No', type: 'text' },
                    { key: 'serial', matchHeader: 'serial', label: 'Serial', type: 'mac' },
                    { key: 'wavelength', matchHeader: 'wavelength', label: 'Wavelength', type: 'number' },
                    { key: 'tx', matchHeader: 'tx', label: 'Tx (dBm)', type: 'optical' },
                    { key: 'temp', matchHeader: 'temp', label: 'Temp (C)', type: 'temp' },
                    { key: 'voltage', matchHeader: 'voltage', label: 'Voltage (V)', type: 'number' },
                    { key: 'bias', matchHeader: 'bias', label: 'Bias (mA)', type: 'number' },
                    { key: 'onus', matchHeader: 'onus', label: 'ONUs', type: 'number' }
                ]
            },
            {
                page: 'olt-details.html',
                tbodySelector: '#ponPortPerfTbody',
                columns: [
                    { key: 'port', matchHeader: 'pon port', label: 'PON Port', type: 'text' },
                    { key: 'speed', matchHeader: 'speed', label: 'Speed', type: 'bandwidth' },
                    { key: 'tx_rate', matchHeader: 'tx rate', label: 'Tx Rate', type: 'bandwidth' },
                    { key: 'rx_rate', matchHeader: 'rx rate', label: 'Rx Rate', type: 'bandwidth' },
                    { key: 'tx_pkts', matchHeader: 'tx pkts', label: 'Tx Pkts', type: 'number' },
                    { key: 'rx_pkts', matchHeader: 'rx pkts', label: 'Rx Pkts', type: 'number' },
                    { key: 'tx_drops', matchHeader: 'tx drops', label: 'Tx Drops', type: 'number' },
                    { key: 'rx_drops', matchHeader: 'rx drops', label: 'Rx Drops', type: 'number' }
                ]
            },
            {
                page: 'olt-details.html',
                tbodySelector: '#uplinkSfpTransceiverTbody',
                columns: [
                    { key: 'uplink', matchHeader: 'uplink', label: 'Uplink', type: 'text' },
                    { key: 'vendor', matchHeader: 'vendor', label: 'Vendor', type: 'enum' },
                    { key: 'serial', matchHeader: 'serial', label: 'Serial', type: 'mac' },
                    { key: 'wavelength', matchHeader: 'wavelength', label: 'Wavelength', type: 'number' },
                    { key: 'tx', matchHeader: 'tx', label: 'Tx (dBm)', type: 'optical' },
                    { key: 'rx', matchHeader: 'rx', label: 'Rx (dBm)', type: 'optical' },
                    { key: 'temp', matchHeader: 'temp', label: 'Temp (C)', type: 'temp' },
                    { key: 'voltage', matchHeader: 'voltage', label: 'Voltage (V)', type: 'number' },
                    { key: 'bias', matchHeader: 'bias', label: 'Bias (mA)', type: 'number' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' }
                ]
            },
            {
                page: 'olt-details.html',
                tbodySelector: '#uplinkPortPerfTbody',
                columns: [
                    { key: 'uplink', matchHeader: 'uplink', label: 'Uplink', type: 'text' },
                    { key: 'rx_rate', matchHeader: 'rx rate', label: 'Rx Rate', type: 'bandwidth' },
                    { key: 'tx_rate', matchHeader: 'tx rate', label: 'Tx Rate', type: 'bandwidth' },
                    { key: 'crc', matchHeader: 'crc', label: 'CRC Errors', type: 'number' },
                    { key: 'drops', matchHeader: 'drops', label: 'Drops', type: 'number' },
                    { key: 'collisions', matchHeader: 'collisions', label: 'Collisions', type: 'number' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' }
                ]
            },
            {
                page: 'olt-details.html',
                tbodySelector: '#interfacesTbody',
                columns: [
                    { key: 'iface', matchHeader: 'interface', label: 'Interface', type: 'text' },
                    { key: 'type', matchHeader: 'type', label: 'Type', type: 'enum' },
                    { key: 'speed', matchHeader: 'speed', label: 'Speed', type: 'bandwidth' },
                    {
                        key: 'admin_oper',
                        matchHeader: 'admin',
                        label: 'Admin / Oper',
                        type: 'compound',
                        fields: [
                            { key: 'admin', label: 'Admin', type: 'enum', separator: '/', partIndex: 0 },
                            { key: 'oper', label: 'Oper', type: 'enum', separator: '/', partIndex: 1 }
                        ]
                    },
                    { key: 'rx', matchHeader: 'rx', label: 'Rx Traffic', type: 'bandwidth' },
                    { key: 'tx', matchHeader: 'tx', label: 'Tx Traffic', type: 'bandwidth' },
                    { key: 'errors', matchHeader: 'errors', label: 'Errors', type: 'number' }
                ]
            },
            {
                page: 'olt-details.html',
                tbodySelector: '#onuTabLanStatusTbody',
                columns: [
                    { key: 'iface', matchHeader: 'interface', label: 'Interface', type: 'text' },
                    { key: 'speed_status', matchHeader: 'speed status', label: 'Speed Status', type: 'bandwidth' },
                    { key: 'speed_config', matchHeader: 'speed config', label: 'Speed Config', type: 'bandwidth' },
                    { key: 'link_status', matchHeader: 'link status', label: 'Link Status', type: 'enum' },
                    { key: 'admin_status', matchHeader: 'admin status', label: 'Admin Status', type: 'enum' },
                    { key: 'loop', matchHeader: 'loop', label: 'Loop Status', type: 'boolean', trueLabel: 'Loop', falseLabel: 'Clean' },
                    { key: 'max_frame', matchHeader: 'max frame', label: 'Max Frame', type: 'number' }
                ]
            },
            {
                page: 'olt-details.html',
                tbodySelector: '#onuLanPortsTbody',
                columns: [
                    { key: 'port', matchHeader: 'lan port', label: 'LAN Port', type: 'text' },
                    { key: 'link', matchHeader: 'link', label: 'Link Status', type: 'enum' },
                    { key: 'speed', matchHeader: 'speed', label: 'Speed', type: 'bandwidth' },
                    { key: 'loop', matchHeader: 'loop', label: 'Loop Status', type: 'boolean', trueLabel: 'Loop', falseLabel: 'Clean' }
                ]
            },
            {
                page: 'olt-details.html',
                tbodySelector: '#onuEventsTbody',
                columns: [
                    { key: 'timestamp', matchHeader: 'timestamp', label: 'Timestamp', type: 'date' },
                    { key: 'type', matchHeader: 'event type', label: 'Event Type', type: 'enum' },
                    { key: 'transition', matchHeader: 'transition', label: 'Transition', type: 'text' },
                    { key: 'reason', matchHeader: 'reason', label: 'Reason', type: 'enum' },
                    { key: 'duration', matchHeader: 'duration', label: 'Outage Duration', type: 'duration' }
                ]
            },
            {
                page: 'olt-details.html',
                tableSelector: '#tableOnuDowntimeLogs',
                tbodySelector: '#onuDowntimeTbody',
                columns: [
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' },
                    { key: 'onu', matchHeader: 'onu', label: 'ONU / Serial', type: 'mac' },
                    { key: 'started', matchHeader: 'started', label: 'Started', type: 'date' },
                    { key: 'restored', matchHeader: 'restored', label: 'Restored', type: 'date' },
                    { key: 'duration', matchHeader: 'duration', label: 'Duration', type: 'duration' },
                    { key: 'cause', matchHeader: 'cause', label: 'Cause', type: 'enum' }
                ]
            },
            {
                page: 'olt-details.html',
                tbodySelector: '#oltRwAuditBody',
                columns: [
                    { key: 'time', matchHeader: 'time', label: 'Time', type: 'date' },
                    { key: 'op', matchHeader: 'op', label: 'Op', type: 'enum' },
                    { key: 'change', matchHeader: 'change', label: 'Change', type: 'text', sortable: false },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' }
                ]
            },
            {
                page: 'olt-details.html',
                tbodySelector: '#oltSshAuditBody',
                columns: [
                    { key: 'time', matchHeader: 'time', label: 'Time', type: 'date' },
                    { key: 'operation', matchHeader: 'operation', label: 'Operation', type: 'enum' },
                    { key: 'commands', matchHeader: 'commands', label: 'Commands', type: 'text', sortable: false },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' }
                ]
            },

            /* ---------- Switches (switches.html) ---------- */
            {
                page: 'switches.html',
                tbodySelector: '#switchesTableBody',
                columns: [
                    { key: 'switch', matchHeader: 'switch', label: 'Switch', type: 'text', suggestions: true },
                    { key: 'ip', matchHeader: 'ip address', label: 'IP Address', type: 'ip' },
                    {
                        key: 'vendor_model',
                        matchHeader: 'vendor',
                        label: 'Vendor / Model',
                        type: 'compound',
                        fields: [
                            { key: 'vendor', label: 'Vendor', type: 'enum', separator: '/', partIndex: 0 },
                            { key: 'model', label: 'Model', type: 'text', separator: '/', partIndex: 1 }
                        ]
                    },
                    { key: 'role', matchHeader: 'role', label: 'Role', type: 'enum' },
                    { key: 'ports', matchHeader: 'ports', label: 'Ports', type: 'number' },
                    {
                        key: 'cpu_temp',
                        matchHeader: 'cpu',
                        label: 'CPU / Temp',
                        type: 'compound',
                        fields: [
                            { key: 'cpu', label: 'CPU %', type: 'percent', presetGroup: 'cpu', separator: '/', partIndex: 0 },
                            { key: 'temp', label: 'Temp', type: 'temp', separator: '/', partIndex: 1 }
                        ]
                    },
                    { key: 'site', matchHeader: 'site', label: 'Site', type: 'enum' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' },
                    { key: 'next_poll', matchHeader: 'next poll', label: 'Next Poll', type: 'duration' }
                ]
            },
            {
                page: 'switches.html',
                tbodySelector: '#modalPortsTableBody',
                columns: [
                    { key: 'port', matchHeader: 'port', label: 'Port', type: 'text' },
                    { key: 'desc', matchHeader: 'description', label: 'Description', type: 'text' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' },
                    { key: 'speed', matchHeader: 'speed', label: 'Speed', type: 'bandwidth' },
                    { key: 'rx', matchHeader: 'rx', label: 'Rx (dBm)', type: 'optical' },
                    { key: 'tx', matchHeader: 'tx', label: 'Tx (dBm)', type: 'optical' },
                    { key: 'errors', matchHeader: 'errors', label: 'Errors', type: 'number' },
                    {
                        key: 'rate',
                        matchHeader: 'rate',
                        label: 'Rate (Rx / Tx)',
                        type: 'compound',
                        fields: [
                            { key: 'rx', label: 'Rx Rate', type: 'bandwidth', separator: '/', partIndex: 0 },
                            { key: 'tx', label: 'Tx Rate', type: 'bandwidth', separator: '/', partIndex: 1 }
                        ]
                    },
                    { key: 'volume', matchHeader: 'volume', label: 'Volume', type: 'size' }
                ]
            },
            {
                page: 'switches.html',
                tbodySelector: '#switchMacTableBody',
                columns: [
                    { key: 'mac', matchHeader: 'mac', label: 'MAC Address', type: 'mac' },
                    { key: 'vlan', matchHeader: 'vlan', label: 'VLAN', type: 'vlan' },
                    { key: 'port', matchHeader: 'port', label: 'Port', type: 'enum' },
                    { key: 'ifindex', matchHeader: 'ifindex', label: 'IfIndex', type: 'number' },
                    { key: 'type', matchHeader: 'type', label: 'Type', type: 'enum' }
                ]
            },
            {
                page: 'switches.html',
                tbodySelector: '#switchVlansTableBody',
                columns: [
                    { key: 'vlan_id', matchHeader: 'vlan id', label: 'VLAN ID', type: 'vlan' },
                    { key: 'name', matchHeader: 'name', label: 'Name', type: 'text' },
                    { key: 'source', matchHeader: 'source', label: 'Source MIB', type: 'enum' }
                ]
            },
            {
                page: 'switches.html',
                tbodySelector: '#switchPoeTableBody',
                columns: [
                    { key: 'port', matchHeader: 'pse port', label: 'PSE Port', type: 'text' },
                    { key: 'admin', matchHeader: 'admin', label: 'Admin State', type: 'enum' },
                    { key: 'detection', matchHeader: 'detection', label: 'Detection Status', type: 'enum' }
                ]
            },

            /* ---------- Routers (routers.html) ---------- */
            {
                page: 'routers.html',
                tbodySelector: '#inspector-ifaces-body',
                columns: [
                    { key: 'idx', matchHeader: 'idx', label: 'Idx', type: 'number' },
                    { key: 'iface', matchHeader: 'interface', label: 'Interface / Alias', type: 'text' },
                    {
                        key: 'admin_oper',
                        matchHeader: 'admin',
                        label: 'Admin / Oper',
                        type: 'compound',
                        fields: [
                            { key: 'admin', label: 'Admin', type: 'enum', separator: '/', partIndex: 0 },
                            { key: 'oper', label: 'Oper', type: 'enum', separator: '/', partIndex: 1 }
                        ]
                    },
                    { key: 'speed', matchHeader: 'speed', label: 'Speed', type: 'bandwidth' },
                    {
                        key: 'rate',
                        matchHeader: 'rate',
                        label: 'Rx / Tx Rate',
                        type: 'compound',
                        fields: [
                            { key: 'rx', label: 'Rx Rate', type: 'bandwidth', separator: '/', partIndex: 0 },
                            { key: 'tx', label: 'Tx Rate', type: 'bandwidth', separator: '/', partIndex: 1 }
                        ]
                    },
                    {
                        key: 'optics',
                        matchHeader: 'optics',
                        label: 'SFP Optics (Tx / Rx)',
                        type: 'compound',
                        fields: [
                            { key: 'tx', label: 'Tx (dBm)', type: 'optical', separator: '/', partIndex: 0 },
                            { key: 'rx', label: 'Rx (dBm)', type: 'optical', separator: '/', partIndex: 1 }
                        ]
                    }
                ]
            },
            {
                page: 'routers.html',
                tbodySelector: '#inspector-bgp-body',
                columns: [
                    { key: 'peer', matchHeader: 'peer ip', label: 'Peer IP', type: 'ip' },
                    { key: 'as', matchHeader: 'remote as', label: 'Remote AS', type: 'number' },
                    { key: 'state', matchHeader: 'state', label: 'State', type: 'enum' },
                    { key: 'state_code', matchHeader: 'state code', label: 'State Code', type: 'number' },
                    { key: 'uptime', matchHeader: 'uptime', label: 'Established Uptime', type: 'duration' },
                    { key: 'updates', matchHeader: 'updates', label: 'In / Out Updates', type: 'number' }
                ]
            },
            {
                page: 'routers.html',
                tbodySelector: '#inspector-ospf-body',
                columns: [
                    { key: 'neighbor', matchHeader: 'neighbor', label: 'Neighbor IP', type: 'ip' },
                    { key: 'router_id', matchHeader: 'router id', label: 'Router ID', type: 'ip' },
                    { key: 'state', matchHeader: 'state', label: 'State', type: 'enum' },
                    { key: 'code', matchHeader: 'code', label: 'Code', type: 'number' }
                ]
            },
            {
                page: 'routers.html',
                tbodySelector: '#inspector-vrrp-body',
                columns: [
                    { key: 'vrid', matchHeader: 'vrid', label: 'VRID', type: 'number' },
                    { key: 'ifindex', matchHeader: 'ifindex', label: 'ifIndex', type: 'number' },
                    { key: 'ip', matchHeader: 'virtual', label: 'Virtual / Master IP', type: 'ip' },
                    { key: 'state', matchHeader: 'state', label: 'State', type: 'enum' },
                    { key: 'priority', matchHeader: 'priority', label: 'Priority', type: 'number' }
                ]
            },
            {
                page: 'routers.html',
                tbodySelector: '#inspector-audit-body',
                columns: [
                    { key: 'time', matchHeader: 'time', label: 'Time', type: 'date' },
                    { key: 'operator', matchHeader: 'operator', label: 'Operator', type: 'enum' },
                    { key: 'operation', matchHeader: 'operation', label: 'Operation', type: 'enum' },
                    { key: 'target', matchHeader: 'target', label: 'Target OID / Symbol', type: 'text' },
                    { key: 'change', matchHeader: 'old -> new', label: 'Old -> New', type: 'text', sortable: false },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' }
                ]
            },

            /* ---------- Firewalls, Wireless & Power/UPS ---------- */
            {
                page: ['firewalls.html', 'wireless.html', 'power-ups.html'],
                tbodySelector: '#inspector-ifaces-body',
                columns: [
                    { key: 'idx', matchHeader: 'idx', label: 'Idx', type: 'number' },
                    { key: 'iface', matchHeader: 'interface', label: 'Interface / Alias', type: 'text' },
                    {
                        key: 'admin_oper',
                        matchHeader: 'admin',
                        label: 'Admin / Oper',
                        type: 'compound',
                        fields: [
                            { key: 'admin', label: 'Admin', type: 'enum', separator: '/', partIndex: 0 },
                            { key: 'oper', label: 'Oper', type: 'enum', separator: '/', partIndex: 1 }
                        ]
                    },
                    { key: 'speed', matchHeader: 'speed', label: 'Speed', type: 'bandwidth' },
                    {
                        key: 'rx_tx',
                        matchHeader: 'rx / tx',
                        label: 'Rx / Tx',
                        type: 'compound',
                        fields: [
                            { key: 'rx', label: 'Rx', type: 'bandwidth', separator: '/', partIndex: 0 },
                            { key: 'tx', label: 'Tx', type: 'bandwidth', separator: '/', partIndex: 1 }
                        ]
                    }
                ]
            },
            {
                page: ['firewalls.html', 'wireless.html', 'power-ups.html'],
                tbodySelector: '#inspector-audit-body',
                columns: [
                    { key: 'time', matchHeader: 'time', label: 'Time', type: 'date' },
                    { key: 'operator', matchHeader: 'operator', label: 'Operator', type: 'enum' },
                    { key: 'operation', matchHeader: 'operation', label: 'Operation', type: 'enum' },
                    { key: 'oid', matchHeader: 'oid', label: 'OID / Symbol', type: 'text' },
                    { key: 'change', matchHeader: 'old -> new', label: 'Old -> New', type: 'text', sortable: false },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' }
                ]
            },

            /* ---------- MikroTik CCR (mikrotik-ccr.html) ---------- */
            {
                page: 'mikrotik-ccr.html',
                tbodySelector: '#ccrTableBody',
                columns: [
                    { key: 'router', matchHeader: 'router', label: 'Router', type: 'text', suggestions: true },
                    { key: 'ip', matchHeader: 'ip address', label: 'IP Address', type: 'ip' },
                    {
                        key: 'model_os',
                        matchHeader: 'model',
                        label: 'Model / OS',
                        type: 'compound',
                        fields: [
                            { key: 'model', label: 'Model', type: 'text', separator: '/', partIndex: 0 },
                            { key: 'os', label: 'OS Version', type: 'enum', separator: '/', partIndex: 1 }
                        ]
                    },
                    { key: 'role', matchHeader: 'role', label: 'Role', type: 'enum' },
                    { key: 'ports', matchHeader: 'ports', label: 'Ports', type: 'number' },
                    { key: 'site', matchHeader: 'site', label: 'Site', type: 'enum' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' },
                    { key: 'next_poll', matchHeader: 'next poll', label: 'Next Poll', type: 'duration' }
                ]
            },

            /* ---------- Servers (servers.html) ---------- */
            {
                page: 'servers.html',
                tbodySelector: '#serversTableBody',
                columns: [
                    { key: 'server', matchHeader: 'server', label: 'Server', type: 'text', suggestions: true },
                    { key: 'ip', matchHeader: 'ip address', label: 'IP Address', type: 'ip' },
                    { key: 'role', matchHeader: 'role', label: 'Role', type: 'enum' },
                    { key: 'os', matchHeader: 'os', label: 'OS', type: 'enum' },
                    { key: 'specs', matchHeader: 'specs', label: 'Specs', type: 'text', sortable: false },
                    { key: 'site', matchHeader: 'site', label: 'Site', type: 'enum' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' },
                    { key: 'next_poll', matchHeader: 'next poll', label: 'Next Poll', type: 'duration' }
                ]
            },
            {
                page: 'servers.html',
                tbodySelector: '#srvSnmpVolumes',
                columns: [
                    { key: 'volume', matchHeader: 'volume', label: 'Volume', type: 'text' },
                    {
                        key: 'used_total',
                        matchHeader: 'used',
                        label: 'Used / Total',
                        type: 'compound',
                        fields: [
                            { key: 'used', label: 'Used', type: 'size', separator: '/', partIndex: 0 },
                            { key: 'total', label: 'Total', type: 'size', separator: '/', partIndex: 1 }
                        ]
                    },
                    { key: 'usage', matchHeader: 'usage', label: 'Usage %', type: 'percent', presetGroup: 'utilization' }
                ]
            },
            {
                page: 'servers.html',
                tbodySelector: '#srvSnmpDisks',
                columns: [
                    { key: 'drive', matchHeader: 'drive', label: 'Drive / Array', type: 'text' },
                    { key: 'temp', matchHeader: 'temp', label: 'Temp (C)', type: 'temp' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' }
                ]
            },
            {
                page: 'servers.html',
                tbodySelector: '#srvSnmpIfaces',
                columns: [
                    { key: 'idx', matchHeader: 'idx', label: 'Idx', type: 'number' },
                    { key: 'iface', matchHeader: 'interface', label: 'Interface / Alias', type: 'text' },
                    {
                        key: 'admin_oper',
                        matchHeader: 'admin',
                        label: 'Admin / Oper',
                        type: 'compound',
                        fields: [
                            { key: 'admin', label: 'Admin', type: 'enum', separator: '/', partIndex: 0 },
                            { key: 'oper', label: 'Oper', type: 'enum', separator: '/', partIndex: 1 }
                        ]
                    },
                    { key: 'speed', matchHeader: 'speed', label: 'Speed', type: 'bandwidth' }
                ]
            },

            /* ---------- Leased Lines (leased-lines.html) ---------- */
            {
                page: 'leased-lines.html',
                tbodySelector: '#linesTableBody',
                columns: [
                    { key: 'circuit_id', matchHeader: 'circuit', label: 'Circuit ID', type: 'text' },
                    { key: 'customer', matchHeader: 'customer', label: 'Customer', type: 'text', suggestions: true },
                    { key: 'provider', matchHeader: 'provider', label: 'Provider', type: 'enum' },
                    { key: 'bandwidth', matchHeader: 'bandwidth', label: 'Bandwidth', type: 'bandwidth' },
                    { key: 'ptp_ip', matchHeader: 'ptp ip', label: 'PTP IP', type: 'ip' },
                    { key: 'route', matchHeader: 'route', label: 'Route', type: 'text' },
                    { key: 'status', matchHeader: 'status', label: 'Status', type: 'enum' },
                    { key: 'loss', matchHeader: 'loss', label: 'Loss %', type: 'percent', presetGroup: 'loss' },
                    { key: 'next_poll', matchHeader: 'next poll', label: 'Next Poll', type: 'duration' }
                ]
            }
        ]
    });
})(window);
