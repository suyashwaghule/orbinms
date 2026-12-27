<!-- doc: {"slug": "monitoring-protocols", "category": "Monitoring Engine", "order": 3, "subtitle": "Choosing Ping vs SNMP RO vs RW vs CLI, polling intervals, and smart preflight checks"} -->
# Monitoring Protocols & Telemetry Intervals

## Choosing the Right Monitoring Mode
Inside Step 3 of the Guided Setup Wizard, pick the lightest mode that satisfies your operational needs:
- **Ping Only (`ICMP`):** Sends lightweight ICMP pings every 15 seconds. Requires zero device credentials. Shows online/offline uptime, packet loss, and latency ms. Use for unmanaged endpoints or CPE bridges without SNMP.
- **SNMP Read-Only (`snmp_ro`, Recommended):** Polls standard and vendor MIBs safely without making any configuration changes. Collects CPU, memory, temperatures, interface speeds, SFP DOM levels, PON optical power, BGP/OSPF peers, and ONU tables.
- **SNMP Read + Write (`snmp_rw`):** Everything in Read-Only plus guarded remote actions (port shut/no-shut, PoE toggle, ONU reboot, interface `ifAlias` description edits).
- **SNMP + CLI / SSH (`snmp_cli`):** Combines SNMP telemetry with SSH/Telnet automation for running device config snapshots and vendor CLI provisioning.

## Background Polling Intervals
OrbiNMS V2 runs priority-queued polling threads in the dedicated monitor service:
- **Availability (`ICMP` Ping):** Every **15s** (with automatic 45s backoff when a device stays `OFFLINE` so healthy equipment is never starved).
- **Chassis Health (CPU / RAM / Temp / Uptime):** Every **30s**.
- **Switch / Router / Firewall / Server Interfaces:** Every **60s**.
- **ONU Status & PON Traffic Speeds:** Every **60s**.
- **Optical Power (`Rx/Tx dBm`, Bias mA, Temp):** Every **120s**.
- **PON MAC Table:** Every **180s**.
- **Full Structural Discovery Refresh:** Every **1800s** (30 minutes).

## Smart Preflight Probe Diagnosis Codes
When clicking **Test Connection & Auto-Detect** (`POST /api/network/preflight-probe`), OrbiNMS checks ICMP, SNMP `sysDescr`/`sysObjectID`, optional RW verification (`sysName.0`), and SSH TCP reachability before creating the device:
- **`READY`:** Ping and SNMP succeeded cleanly and vendor profile matched.
- **`READY_ICMP_ONLY`:** Ping Only target is reachable.
- **`ICMP_BLOCKED_SNMP_OK`:** Device drops ICMP pings due to host firewall, but SNMP responds cleanly. Monitoring works normally using SNMP reachability fallback.
- **`SNMP_TIMEOUT_OR_ACL`:** Ping succeeded, meaning the device is reachable on IP, but `UDP 161` timed out. Fix exact community string casing or allow OrbiNMS server IP in the device SNMP ACL / firewall input chain.
- **`SNMP_V3_AUTH_FAIL`:** Host is up, but SNMPv3 username, security level (`authPriv`), or SHA/AES algorithms did not match.
- **`RW_COMMUNITY_FAILED`:** Read-Only monitoring works, but your Read-Write community was rejected. Monitoring can still be saved as Read-Only.
- **`SSH_PORT_UNREACHABLE`:** SNMP works, but TCP port `22` (or custom SSH port) refused/timed out.
