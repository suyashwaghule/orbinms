# SNMP, Traps & Syslog Monitoring Basics

## Why Ping Works but SNMP Fails
ICMP ping only checks basic IP reachability. SNMP requires all four of these to match:
1. **SNMP agent enabled** on the device.
2. **Version match:** v1, v2c, or v3 (with matching auth/priv protocol and passphrases).
3. **Exact community string** (case-sensitive, e.g., `OrbiRead` != `orbiread`).
4. **UDP/161 allowed** through device ACLs, management VRF, or firewall input chain from the OrbiNMS server IP.

## Ports Used by OrbiNMS
- **ICMP:** Reachability & RTT latency (`15s` default poll interval).
- **UDP/161:** SNMP polling (RO/RW queries to devices).
- **UDP/162:** Incoming SNMP Traps (instant push alerts sent from device to OrbiNMS).
- **UDP/514:** Incoming Syslog messages (device logs pushed to OrbiNMS).
- **TCP/22:** SSH configuration backups and guarded OLT provisioning.

## SNMPv2c vs SNMPv3
- **SNMPv2c:** Fast and simple using a shared read-only community string. Restrict access strictly by source IP ACL on management VLANs.
- **SNMPv3 (authPriv):** Recommended on untrusted or routed networks — encrypts credentials and telemetry using SHA/SHA256 + AES.
