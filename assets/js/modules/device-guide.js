/**
 * OrbiNMS Contextual Device Monitoring & SNMP Setup Guide
 * Shared interactive documentation modal across all device category portals.
 */
(function (global) {
    'use strict';

    const GUIDES = {
        olt: {
            label: 'OLT Chassis',
            icon: 'bi-hdd-network',
            summary: 'GPON & EPON OLTs (SyROtech, V-SOL, Huawei SmartAX, ZTE ZXA10, BDCOM, C-Data)',
            deviceConfig: [
                {
                    vendor: 'SyROtech / V-SOL (Web GUI)',
                    where: 'System Configuration -> SNMP -> SNMPv1/v2 (and Network Security -> ACL if enabled)',
                    steps: [
                        'Add a Read-Only community (e.g., space) and optional Read-Write community (e.g., joitex_ivm).',
                        'In Trap Table, add OrbiNMS server IP with UDP port 162, SNMP Version 2c, and matching community.',
                        'Check System Configuration -> Network Security / ACL and allow UDP port 161 from your OrbiNMS server IP.',
                        'Click Save on the top bar so SNMP settings persist across OLT reboots.'
                    ],
                    cli: '# V-SOL / SyROtech CLI example\nconfigure terminal\nsnmp-server community space ro\nsnmp-server community joitex_ivm rw\nsnmp-server host 103.153.167.202 version 2c space\nwrite memory'
                },
                {
                    vendor: 'Huawei SmartAX (MA5600 / MA5800)',
                    where: 'CLI system-view (snmp-agent)',
                    steps: [
                        'Enable SNMPv2c / SNMPv3 agent and configure read/write views.',
                        'Permit UDP/161 on the management VLAN / sysman firewall policy.'
                    ],
                    cli: 'system-view\nsnmp-agent\nsnmp-agent sys-info version v2c\nsnmp-agent community read cipher space\nsnmp-agent community write cipher joitex_ivm\nsnmp-agent target-host trap address udp-domain 103.153.167.202 params securityname space v2c\nsave'
                },
                {
                    vendor: 'ZTE ZXA10 (C300 / C320 / C600)',
                    where: 'Global config mode (snmp-server)',
                    steps: [
                        'Set RO and RW communities and target trap server IP.',
                        'Verify management interface reaches OrbiNMS on UDP/161.'
                    ],
                    cli: 'configure terminal\nsnmp-server community space view all ro\nsnmp-server community joitex_ivm view all rw\nsnmp-server host 103.153.167.202 trap version 2c space\nwrite'
                }
            ],
            portalSteps: [
                'Click "Add Chassis" on OLT Management (or import directly from Auto-Discovery).',
                'Enter Chassis Name, Management IP, Vendor (e.g., SyROtech, V-SOL, Huawei, ZTE), and OLT Architecture (GPON or EPON).',
                'Enter SNMP Port (161), SNMP Version (v2c or v3), and Read-Only Community matching the OLT.',
                'Optional: Open Guarded RW modal -> store Encrypted SNMP RW Community and enable Write Privilege for port shut/no-shut or identity edits.',
                'Click Test Connectivity to verify ICMP + SNMP before saving.'
            ],
            shownInfo: [
                'Chassis health: CPU, Memory, Temperature, Uptime, Firmware, PON & Uplink SFP DDM optical TX power/temp/bias.',
                'PON & Uplink graphs: Per-PON Live Speed, Max Burst, % Utilization, Data Volume & Unicast/Broadcast/Multicast Mix, CRC Errors, Drops & Collisions.',
                'ONU Fleet & Table: Serial/MAC, Online/Offline/LOS status, optical Rx/Tx dBm, deterioration trend, distance, customer link, and live throughput.',
                'Per-ONU Graphs (Eye -> Deep Diagnostics): Live Speed + Peak Burst Overlay, PPS + Peak PPS, Hourly/Daily/Monthly Data Usage (GB/MB), and ONU Laser Health (Temp C / Voltage V / Bias mA).',
                'Guarded SNMP RW & OMCI operations with full audit logging in device_write_audit_logs.'
            ],
            troubleshooting: [
                'ICMP ONLINE but SNMP UNREACHABLE: Verify exact community spelling, check OLT Network Security / IP ACL allows OrbiNMS VPS IP on UDP/161, and verify SNMPv2c is enabled.',
                'No PON/ONU graphs yet: Historical graphs populate automatically after 2+ background polling cycles (default 60s) or clicking Poll Now.',
                'Quick VPS check: snmpget -v2c -c space -t 3 <OLT_IP> 1.3.6.1.2.1.1.1.0'
            ]
        },
        onu: {
            label: 'ONU Operations',
            icon: 'bi-sliders',
            summary: 'Subscriber GPON/EPON ONUs & ONTs managed through parent OLTs',
            deviceConfig: [
                {
                    vendor: 'Parent OLT + Subscriber ONU',
                    where: 'Configured automatically on the parent OLT SNMP + OMCI/OAM link',
                    steps: [
                        'ONUs do not need direct SNMP access on their LAN/WAN IP; OrbiNMS queries and controls ONUs through the parent OLT via OMCI (GPON) or CTC/OAM SNMP MIBs (EPON).',
                        'Ensure the parent OLT has Read-Only SNMP configured (and Read-Write community saved in OrbiNMS for ONU provisioning/reboot actions).'
                    ],
                    cli: '# Verify parent OLT responds to ONU table walk (SyROtech GPON)\nsnmpwalk -v2c -c space <OLT_IP> 1.3.6.1.4.1.37950.1.1.6.1.1'
                }
            ],
            portalSteps: [
                'First add and verify the parent OLT under OLT Management.',
                'Select the target OLT, PON Port, and ONU from the top Target Selection Strip.',
                'For remote provisioning (WAN/VLAN, WiFi, VoIP, Port admin, Reboot), ensure RW Community is enabled on the parent OLT.'
            ],
            shownInfo: [
                'Optical diagnostics: ONU Rx/Tx power (dBm), OLT Rx level, laser Temp/Voltage/Bias mA, fiber distance (m), and LOS/Dying-Gasp events.',
                'Traffic & Usage: Live Up/Down Mbps, Peak burst, PPS, and Hourly/Daily/Monthly GB consumption.',
                'OMCI/SNMP Write windows: WAN connection, Wi-Fi SSID/password, LAN port admin, MAC filtering, and NVRAM Flash Save.'
            ],
            troubleshooting: [
                'ONU metrics empty or stale: Run Fetch Live Settings on the ONU page or Poll Now on the parent OLT.',
                'Write operation disabled: Confirm your account role has write permission and parent OLT RW Community is saved.'
            ]
        },
        switch: {
            label: 'Switches',
            icon: 'bi-hdd-stack',
            summary: 'L2/L3 Managed Switches (Cisco Catalyst/NX-OS, Huawei, MikroTik, HP/Aruba, UniFi, TP-Link, Dell)',
            deviceConfig: [
                {
                    vendor: 'Cisco IOS / Catalyst',
                    where: 'Global Config Mode (snmp-server)',
                    steps: [
                        'Configure RO/RW community or SNMPv3 group/user.',
                        'Enable LLDP & CDP so OrbiNMS Auto-Discovery maps switch uplinks automatically.'
                    ],
                    cli: 'configure terminal\nsnmp-server community space RO\nsnmp-server community joitex_rw RW\nlldp run\ncdp run\nend\nwrite memory'
                },
                {
                    vendor: 'TP-Link JetStream / UniFi / D-Link (Web UI)',
                    where: 'System -> SNMP -> SNMP Config / Community Table',
                    steps: [
                        'Enable SNMP Agent globally (SNMPv2c or SNMPv3).',
                        'Add a Read community (and optional Read-Write community) and permit OrbiNMS IP if SNMP NMS IP filtering is active.'
                    ],
                    cli: '# Verify BRIDGE-MIB & IF-MIB reachability\nsnmpget -v2c -c space <SWITCH_IP> 1.3.6.1.2.1.1.1.0\nsnmpwalk -v2c -c space <SWITCH_IP> 1.3.6.1.2.1.17.1.4.1.2'
                }
            ],
            portalSteps: [
                'Click "Add Switch" on the Switches page (or import from Auto-Discovery).',
                'Provide Switch Name, Management IP, Vendor, Role (Core/Distribution/Access), SNMP Port (161), and RO Community.',
                'To control port admin status, interface descriptions (ifAlias), or PoE power, configure the RW Community and enable Write Privilege.'
            ],
            shownInfo: [
                'Port & Interface Matrix: ifAdminStatus/ifOperStatus, link speed, Rx/Tx Mbps, errors/discards, and SFP DOM optical readings.',
                'VLANs, PoE budget & per-port PoE power (POWER-ETHERNET-MIB), MAC/FDB mappings, and STP/LLDP neighbors.',
                'Guarded SNMP SET actions: Shut / No-Shut interfaces, edit port alias, and toggle PoE with Dry-Run preview and audit logs.'
            ],
            troubleshooting: [
                'Switch Ping works but no ports appear: Check SNMP community and verify standard IF-MIB (1.3.6.1.2.1.2.2) is permitted in SNMP views.',
                'PoE tab empty: Non-PoE switches do not expose POWER-ETHERNET-MIB (1.3.6.1.2.1.105).'
            ]
        },
        router: {
            label: 'Routers',
            icon: 'bi-router',
            summary: 'Core, Edge, BRAS & BGP Routers (Cisco IOS-XE, Juniper JunOS, Huawei NE/AR, Arista EOS, Nokia, VyOS)',
            deviceConfig: [
                {
                    vendor: 'Cisco IOS-XE / Arista EOS',
                    where: 'Global Config Mode -> snmp-server',
                    steps: [
                        'Configure RO/RW community and attach an ACL allowing OrbiNMS VPS IP.',
                        'Optionally enable SNMP traps for BGP state changes and linkDown/linkUp.'
                    ],
                    cli: 'configure terminal\nip access-list standard SNMP-NMS\n permit 103.153.167.202\nsnmp-server community space RO SNMP-NMS\nsnmp-server community joitex_rw RW SNMP-NMS\nsnmp-server enable traps bgp\nend\nwrite memory'
                },
                {
                    vendor: 'Juniper JunOS',
                    where: 'edit snmp',
                    steps: [
                        'Add community under [edit snmp] and allow management interface traffic in host-inbound-traffic.'
                    ],
                    cli: 'configure\nset snmp community space authorization read-only\nset snmp community joitex_rw authorization read-write\nset security zones security-zone trust host-inbound-traffic system-services snmp\ncommit'
                }
            ],
            portalSteps: [
                'Click "Add Router" on the Multi-Vendor Routers page.',
                'Fill Router Name, Management IP, Vendor, Role (Core, Edge, Border/BGP, BRAS/BNG, Distribution), and SNMP credentials.',
                'Optional: Enable SNMP Write Privilege + RW Community for interface Shut/No-Shut and ifAlias editing.',
                'Click "Inspect" on any router card/row to view Interfaces & Optics, BGP Peers, OSPF & VRRP, Hardware Health, and RW Audit Logs.'
            ],
            shownInfo: [
                'Interface throughput, speed, SFP TX/RX optical levels, and live SNMP polling.',
                'Routing telemetry: BGP4-MIB peers (Remote AS, Established uptime, In/Out updates), OSPF neighbors (Router ID, Full state), and VRRP groups (VRID, Master IP, Priority).',
                'System CPU, Memory, Temperature, Voltage, and Uptime plus audited interface RW actions.'
            ],
            troubleshooting: [
                'BGP/OSPF tabs empty: Router must allow BGP4-MIB (1.3.6.1.2.1.15) / OSPF-MIB (1.3.6.1.2.1.14) / VRRP-MIB (1.3.6.1.2.1.68) in its SNMP view.',
                'BGP peers using VRF or BGP4-V2: Ensure default routing-instance SNMP context or standard BGP4-MIB OIDs are exposed.'
            ]
        },
        mikrotik: {
            label: 'MikroTik CCR',
            icon: 'bi-cpu',
            summary: 'MikroTik Cloud Core Routers & RouterOS switches/gateways',
            deviceConfig: [
                {
                    vendor: 'MikroTik RouterOS v6 / v7 (WinBox & CLI)',
                    where: 'WinBox / WebFig -> IP -> SNMP (and IP -> Services for API)',
                    steps: [
                        'Open IP -> SNMP, check "Enabled", set Trap Version to 2, and open "Communities".',
                        'Add or edit community (set Read Access = yes; set Write Access = yes only if RW ops needed; add OrbiNMS server IP in Addresses).',
                        'Open IP -> Firewall -> Filter Rules (input chain) and permit UDP/161 (plus TCP/8728 or 8729 if RouterOS API is used) from OrbiNMS IP.'
                    ],
                    cli: '/snmp set enabled=yes trap-version=2 trap-community=space\n/snmp community add name=space addresses=103.153.167.202/32 read-access=yes write-access=no\n/ip firewall filter add chain=input src-address=103.153.167.202 protocol=udp dst-port=161 action=accept place-before=0'
                }
            ],
            portalSteps: [
                'Click "Add Router" on MikroTik CCR.',
                'Enter Device Name, IP Address, SNMP Community, SNMP Port (161), and optional RouterOS API credentials if enabled.',
                'Click Poll / Inspect to pull RouterOS CPU, RAM, board temperature, PSU voltage, PPPoE/active sessions, and interface speeds.'
            ],
            shownInfo: [
                'MIKROTIK-MIB telemetry: Board temperature, CPU frequency/load, free memory, PSU voltage, active PPPoE/Hotspot sessions, and Queue stats.',
                'Per-interface SFP DOM optics, Rx/Tx Mbps throughput, and link state alerts.'
            ],
            troubleshooting: [
                'SNMP timeout on CCR: Default RouterOS input firewall drops WAN UDP/161! Verify an input chain accept rule sits ABOVE any "drop all not from LAN" rule.',
                'No write access: Ensure Write Access is checked in /snmp community AND Addresses matches the OrbiNMS server IP.'
            ]
        },
        firewall: {
            label: 'Firewalls & VPN',
            icon: 'bi-shield-check',
            summary: 'Next-Gen Firewalls & VPN Concentrators (Fortinet FortiGate, Palo Alto PAN-OS, Check Point, Cisco ASA/FTD, Sophos, pfSense)',
            deviceConfig: [
                {
                    vendor: 'Fortinet FortiGate (GUI & CLI)',
                    where: 'System -> SNMP (and Network -> Interfaces -> Administrative Access)',
                    steps: [
                        'Enable SNMP Agent under System -> SNMP and create an SNMPv2c Community or SNMPv3 User.',
                        'Add the OrbiNMS server IP under Hosts in the SNMP community.',
                        'Edit the monitored interface (Network -> Interfaces) and check "SNMP" under Administrative Access.'
                    ],
                    cli: 'config system snmp sysinfo\n set status enable\nend\nconfig system snmp community\n edit 1\n  set name "space"\n  config hosts\n   edit 1\n    set ip 103.153.167.202 255.255.255.255\n   next\n  end\n next\nend'
                },
                {
                    vendor: 'Palo Alto PAN-OS / pfSense',
                    where: 'Device -> Setup -> Operations -> SNMP Setup (PAN-OS) | Services -> SNMP (pfSense)',
                    steps: [
                        'Configure SNMPv2c/v3 community and assign an Interface Management Profile permitting SNMP from OrbiNMS IP.'
                    ],
                    cli: '# Test FortiGate / PAN-OS SNMP reachability\nsnmpget -v2c -c space <FIREWALL_IP> 1.3.6.1.2.1.1.1.0'
                }
            ],
            portalSteps: [
                'Click "Add Firewall" on Firewalls & VPN.',
                'Enter Name, Management IP, Vendor (Fortinet, Palo Alto, Check Point, Cisco, Sophos, pfSense), RO Community, and SNMP Version.',
                'Click "Inspect" -> view Sessions, HA & VPN tab, Interfaces RO/RW, Hardware Health, and RW Audit Log.'
            ],
            shownInfo: [
                'Security telemetry: Active firewall session count, High-Availability mode/state, and IPSec Phase-2 VPN tunnel up/down table.',
                'Hardware & Link telemetry: CPU, Memory, Temperature, Interface traffic rates, and guarded Shut/No-Shut RW controls.'
            ],
            troubleshooting: [
                'Firewall responds to Ping/HTTPS but not SNMP: You MUST enable SNMP Administrative Access on the specific interface facing OrbiNMS AND list OrbiNMS IP under Trusted SNMP Hosts.'
            ]
        },
        wireless: {
            label: 'Wireless & PtP',
            icon: 'bi-wifi',
            summary: 'Wireless APs, Controllers & PtP Backhaul Radios (Ubiquiti UniFi/AirMAX, MikroTik Wireless, Cisco WLC, Cambium, Ruckus, Mimosa)',
            deviceConfig: [
                {
                    vendor: 'Ubiquiti AirMAX / EdgeOS / UniFi',
                    where: 'AirOS: Services -> SNMP | UniFi Controller: Settings -> System -> SNMP',
                    steps: [
                        'In AirMAX Web UI -> Services -> Enable SNMP Agent, set SNMP Community (RO), Contact, and Location.',
                        'In UniFi Network App -> Settings -> System -> Integrations/SNMP -> Enable SNMPv1/v2c or SNMPv3 across managed APs.'
                    ],
                    cli: '# Verify Ubiquiti / MikroTik Wireless SNMP\nsnmpget -v2c -c space <RADIO_IP> 1.3.6.1.2.1.1.1.0'
                }
            ],
            portalSteps: [
                'Click "Add Wireless Node" on Wireless APs & PtP.',
                'Enter Node Name, Management IP, Vendor, Model, Site/Tower, and SNMP RO Community.',
                'Click "Inspect" -> view Radios, SSIDs & RF tab, Interfaces RO/RW, and Hardware Health.'
            ],
            shownInfo: [
                'RF & Radio telemetry: Active Radios/VAPs, SSIDs, Band/Frequency (MHz), Signal RSSI / Noise Floor (dBm), Tx/Rx link rates, Connected Clients, and CCQ %.',
                'Interface throughput & link uptime plus optional RW interface alias/admin actions.'
            ],
            troubleshooting: [
                'PtP radio behind NAT / private tower subnet: Ensure OrbiNMS can reach the management IP directly (or over management VPN/routing) on UDP/161.'
            ]
        },
        power: {
            label: 'Power & UPS',
            icon: 'bi-lightning-charge',
            summary: 'Smart-UPS, Rectifiers & Switched Rack PDUs (APC PowerNet, Eaton XUPS, Vertiv/Liebert, Socomec, CyberPower, RFC 1628)',
            deviceConfig: [
                {
                    vendor: 'APC Network Management Card (NMC2 / NMC3) & Eaton',
                    where: 'Configuration -> Network -> SNMPv1 / SNMPv3 -> Access & Access Control',
                    steps: [
                        'Enable SNMPv1/v2c (or SNMPv3) on the UPS NMC web portal.',
                        'Under Access Control, assign Community Name (Read or Write+) and set NMS IP / Subnet (0.0.0.0 or OrbiNMS VPS IP).',
                        'Only grant Write+ access on the NMC if you intend to use OrbiNMS PDU outlet switching.'
                    ],
                    cli: '# Test RFC 1628 / APC UPS-MIB\nsnmpget -v2c -c space <UPS_IP> 1.3.6.1.2.1.33.1.2.4.0'
                }
            ],
            portalSteps: [
                'Click "Add UPS / PDU" on Power, UPS & Rack PDUs.',
                'Enter Unit Name, IP, Vendor (APC, Eaton, Vertiv, Socomec, CyberPower), and RO Community.',
                'Enable Outlet SNMP Write Privilege + RW Community only if remote outlet On/Off/Reboot control is required.',
                'Use Dry-Run RW toggle inside the Inspector before executing live outlet switches.'
            ],
            shownInfo: [
                'Battery Charge %, Battery Status, Output Load % & Source (Normal / On Battery / Bypass), Input Voltage/Frequency, Estimated Runtime (min), and Battery Temp C.',
                'Switched PDU Outlet table with per-outlet state and guarded On / Off / Reboot controls.'
            ],
            troubleshooting: [
                'APC NMC rejects SNMP: APC Access Control defaults to 0.0.0.0 Disabled on some cards — verify NMS IPv4 address matches your OrbiNMS server and Access Type is Read or Write+.'
            ]
        },
        server: {
            label: 'Servers',
            icon: 'bi-server',
            summary: 'Linux, Windows, ESXi, Proxmox, Synology & QNAP Servers (HOST-RESOURCES-MIB & UCD-SNMP-MIB)',
            deviceConfig: [
                {
                    vendor: 'Ubuntu / Debian / RHEL (net-snmp snmpd)',
                    where: '/etc/snmp/snmpd.conf',
                    steps: [
                        'Install snmpd: sudo apt update && sudo apt install -y snmpd',
                        'Edit /etc/snmp/snmpd.conf to bind UDP/161 on the server IP (not only 127.0.0.1) and permit full system/host views.',
                        'Restart snmpd and open UDP/161 in ufw / firewalld from OrbiNMS IP.'
                    ],
                    cli: '# /etc/snmp/snmpd.conf\nagentAddress udp:161\nrocommunity space 103.153.167.202\nsystem_mib\n# Restart & firewall\nsudo systemctl restart snmpd\nsudo ufw allow from 103.153.167.202 to any port 161 proto udp'
                },
                {
                    vendor: 'Synology DSM / Windows Server',
                    where: 'Synology: Control Panel -> Terminal & SNMP -> SNMP | Windows: Services -> SNMP Service -> Security',
                    steps: [
                        'Enable SNMP Service, add RO community (e.g., space), and allow packets from OrbiNMS IP.'
                    ],
                    cli: '# Verify HOST-RESOURCES-MIB\nsnmpget -v2c -c space <SERVER_IP> 1.3.6.1.2.1.25.1.1.0'
                }
            ],
            portalSteps: [
                'Click "Add Server" on Infrastructure Servers.',
                'Enter Hostname, IP Address, Role (RADIUS, DNS, DB, Compute, Storage), SNMP Port, and RO Community.',
                'Click the Inspect / Telemetry button on any server card to view live Storage Volumes, NAS Disk/RAID status, CPU/RAM load, and Interfaces.'
            ],
            shownInfo: [
                'CPU Utilization %, RAM Used/Total, Load Average, OS Uptime, and Service availability.',
                'Storage & Memory Volumes (HOST-RESOURCES-MIB), NAS Disk/RAID health & temperatures, and IF-MIB NIC throughput.'
            ],
            troubleshooting: [
                'Timeout from OrbiNMS on Linux servers: Default Ubuntu /etc/snmp/snmpd.conf only listens on agentAddress udp:127.0.0.1:161 — change to agentAddress udp:161 and restart snmpd.'
            ]
        },
        discovery: {
            label: 'Auto-Discovery',
            icon: 'bi-radar',
            summary: 'Automated Multi-Subnet IP Sweep, SNMP Fingerprinting & L2/L3 Topology Mapping',
            deviceConfig: [
                {
                    vendor: 'Target Devices Before Scanning',
                    where: 'Ensure target routers, switches & OLTs allow UDP/161 from OrbiNMS VPS',
                    steps: [
                        'Create one or more SNMP Credential Profiles via "SNMP Profiles" (e.g., space for SNMPv2c, or SNMPv3 USM authPriv).',
                        'For public IP CIDRs, verify they are authorized under "Authorized Scopes" (RFC1918 private subnets & CIDR targets entered by admin are auto-authorized).',
                        'Check ICMP/ARP/TCP/SNMP/LLDP/CDP/Bridge MIB/Routing Table methods on the Start Scan form.'
                    ],
                    cli: '# Pre-verify target OLT/router responds from OrbiNMS server\nsnmpget -v2c -c space <TARGET_IP> 1.3.6.1.2.1.1.1.0'
                }
            ],
            portalSteps: [
                'Go to "SNMP Profiles" -> add your RO community (e.g., space) or SNMPv3 credentials.',
                'Open "Start Scan & Jobs" -> enter Discovery Name, Target IP/CIDR/Range (e.g., 103.153.167.64/30), select your SNMP Credential Profile, and click Launch Discovery Scan.',
                'Inspect results under "Discovered Devices" -> click the + button or "Import Selected" to promote devices to active monitoring.',
                'Use "Show Ignored" toggle or "Re-include previously ignored IPs" on scan if you ever need to restore an ignored device.'
            ],
            shownInfo: [
                'Cytoscape interactive L2/L3 Topology Map showing confirmed LLDP/CDP links vs inferred ARP/Bridge-MIB connections.',
                'Vendor, Model, Confidence %, SNMP Responsiveness, ICMP/TCP availability, collected Interfaces, and LLDP/CDP/ARP neighbors.',
                'Diagnostic snmp_error signal inside Device Details (Eye icon) whenever SNMP fails on an active host.'
            ],
            troubleshooting: [
                'Active Hosts > 0 but SNMP OK: 0: Verify SNMP Credential Profile community matches the target device, check device ACLs/firewalls for UDP/161, and open Device Details (Eye icon) to read the snmp_error diagnostic.',
                'Device vanished after clicking Ignore: Turn on "Show Ignored" above the table (or set filter to Ignored) and click the Restore button.'
            ]
        }
    };

    const GUIDE_ORDER = [
        'olt', 'onu', 'switch', 'router', 'mikrotik',
        'firewall', 'wireless', 'power', 'server', 'discovery'
    ];

    function esc(v) {
        if (v === null || v === undefined) return '';
        return String(v)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function ensureStylesAndModal() {
        if (!document.getElementById('orbiGuideStyles')) {
            const st = document.createElement('style');
            st.id = 'orbiGuideStyles';
            st.textContent = [
                '.orbi-guide-card { background:#f8fafc; border:1px solid #e2e8f0; border-radius:10px; padding:0.9rem 1rem; }',
                '[data-theme="dark"] .orbi-guide-card { background:rgba(15,23,42,0.72); border-color:rgba(148,163,184,0.22); }',
                '.orbi-guide-pre { background:#0f172a; color:#e2e8f0; border-radius:8px; padding:0.65rem 0.85rem; font-size:0.78rem; margin:0; white-space:pre-wrap; word-break:break-word; }',
                '.orbi-guide-nav .btn.active { background:#7c3aed; border-color:#7c3aed; color:#ffffff; }'
            ].join('\n');
            document.head.appendChild(st);
        }

        if (!document.getElementById('orbiDeviceGuideModal')) {
            const wrap = document.createElement('div');
            wrap.innerHTML = `
                <div class="modal fade" id="orbiDeviceGuideModal" tabindex="-1" aria-hidden="true">
                    <div class="modal-dialog modal-xl modal-dialog-scrollable">
                        <div class="modal-content">
                            <div class="modal-header">
                                <div>
                                    <h5 class="modal-title fw-bold mb-0" id="orbiGuideModalTitle">Device Setup &amp; Monitoring Guide</h5>
                                    <small class="text-muted" id="orbiGuideModalSubtitle"></small>
                                </div>
                                <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button>
                            </div>
                            <div class="modal-body">
                                <div class="d-flex flex-wrap gap-1 mb-3 pb-2 border-bottom orbi-guide-nav" id="orbiGuideNavPills"></div>
                                <div id="orbiGuideModalBody"></div>
                            </div>
                            <div class="modal-footer">
                                <small class="text-muted me-auto">Tip: Always verify UDP port 161 firewall/ACL rules allow your OrbiNMS server IP.</small>
                                <button type="button" class="btn btn-secondary btn-sm" data-bs-dismiss="modal">Close</button>
                            </div>
                        </div>
                    </div>
                </div>`;
            document.body.appendChild(wrap.firstElementChild);
        }
    }

    function copyText(btn, text) {
        const prev = btn.innerHTML;
        const done = () => {
            btn.innerHTML = '<i class="bi bi-check2 me-1"></i>Copied';
            setTimeout(() => { btn.innerHTML = prev; }, 1400);
        };
        if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(text).then(done).catch(() => done());
        } else {
            done();
        }
    }

    function renderGuide(key) {
        const g = GUIDES[key] || GUIDES.olt;
        const titleEl = document.getElementById('orbiGuideModalTitle');
        const subEl = document.getElementById('orbiGuideModalSubtitle');
        const navEl = document.getElementById('orbiGuideNavPills');
        const bodyEl = document.getElementById('orbiGuideModalBody');
        if (!bodyEl) return;

        if (titleEl) {
            titleEl.innerHTML = `<i class="bi ${esc(g.icon)} text-primary me-2"></i>${esc(g.label)} Monitoring &amp; SNMP Setup Guide`;
        }
        if (subEl) subEl.textContent = g.summary;

        if (navEl) {
            navEl.innerHTML = GUIDE_ORDER.map((k) => {
                const item = GUIDES[k];
                const active = k === key ? 'active' : '';
                return `<button type="button" class="btn btn-outline-secondary btn-sm ${active}" data-guide-key="${k}"><i class="bi ${esc(item.icon)} me-1"></i>${esc(item.label)}</button>`;
            }).join('');
            navEl.querySelectorAll('button[data-guide-key]').forEach((b) => {
                b.addEventListener('click', () => renderGuide(b.getAttribute('data-guide-key')));
            });
        }

        const deviceBlocks = (g.deviceConfig || []).map((dc, idx) => `
            <div class="orbi-guide-card mb-2">
                <div class="d-flex justify-content-between align-items-start flex-wrap gap-2 mb-1">
                    <div>
                        <span class="badge bg-primary me-1">${esc(dc.vendor)}</span>
                        <span class="small fw-semibold">Where: <span class="text-primary">${esc(dc.where)}</span></span>
                    </div>
                    <button type="button" class="btn btn-outline-secondary btn-sm py-0 px-2 orbi-copy-cli" data-cli-idx="${idx}"><i class="bi bi-clipboard me-1"></i>Copy CLI</button>
                </div>
                <ol class="small mb-2 ps-3">
                    ${(dc.steps || []).map((s) => `<li>${esc(s)}</li>`).join('')}
                </ol>
                <pre class="orbi-guide-pre"><code>${esc(dc.cli || '')}</code></pre>
            </div>`).join('');

        bodyEl.innerHTML = `
            <div class="row g-3">
                <div class="col-12">
                    <h6 class="fw-bold mb-2"><i class="bi bi-1-circle text-primary me-1"></i>Where to Find &amp; Configure SNMP on the Device</h6>
                    ${deviceBlocks}
                </div>
                <div class="col-lg-6">
                    <div class="orbi-guide-card h-100">
                        <h6 class="fw-bold mb-2"><i class="bi bi-2-circle text-success me-1"></i>How to Configure in This Portal</h6>
                        <ol class="small mb-0 ps-3">
                            ${(g.portalSteps || []).map((s) => `<li class="mb-1">${esc(s)}</li>`).join('')}
                        </ol>
                    </div>
                </div>
                <div class="col-lg-6">
                    <div class="orbi-guide-card h-100">
                        <h6 class="fw-bold mb-2"><i class="bi bi-3-circle text-info me-1"></i>What Data, Graphs &amp; Controls Are Shown</h6>
                        <ul class="small mb-0 ps-3">
                            ${(g.shownInfo || []).map((s) => `<li class="mb-1">${esc(s)}</li>`).join('')}
                        </ul>
                    </div>
                </div>
                <div class="col-12">
                    <div class="orbi-guide-card">
                        <h6 class="fw-bold mb-2"><i class="bi bi-4-circle text-warning me-1"></i>Troubleshooting Checklist (SNMP Unreachable / No Data)</h6>
                        <ul class="small mb-0 ps-3">
                            ${(g.troubleshooting || []).map((s) => `<li class="mb-1 font-monospace">${esc(s)}</li>`).join('')}
                        </ul>
                    </div>
                </div>
            </div>`;

        bodyEl.querySelectorAll('.orbi-copy-cli').forEach((btn) => {
            const idx = Number(btn.getAttribute('data-cli-idx'));
            const cliText = (g.deviceConfig[idx] && g.deviceConfig[idx].cli) || '';
            btn.addEventListener('click', () => copyText(btn, cliText));
        });
    }

    function open(key) {
        ensureStylesAndModal();
        renderGuide(GUIDES[key] ? key : 'olt');
        const el = document.getElementById('orbiDeviceGuideModal');
        if (el && typeof global.bootstrap !== 'undefined') {
            global.bootstrap.Modal.getOrCreateInstance(el).show();
        }
    }

    global.OrbiDeviceGuide = { open, GUIDES };
})(window);
