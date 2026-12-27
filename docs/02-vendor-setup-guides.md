<!-- doc: {"slug": "vendor-setup-guides", "category": "Hardware Guides", "order": 2, "subtitle": "Web GUI and copy-paste CLI SNMP configuration across OLT and infrastructure vendors"} -->
# Vendor Hardware & SNMP Setup Guides

## Understanding Verified vs Beta Badges
OrbiNMS marks every vendor profile with a support badge so engineers know what to expect on Day 1:
- **Verified:** Tested against real hardware MIB walks with full chassis health, PON/port metrics, optical DOM levels, and deep parser support (`SyROtech`, `V-SOL`, `MikroTik`, `Cisco`, `Arista`, `Juniper`, standard RFC switches/firewalls/UPS/servers).
- **Beta:** Recognizes vendor `sysObjectID`, tracks uptime/ICMP latency, system info, and standard `IF-MIB` ports cleanly, while enterprise-specific ONU/optics OIDs continue expanding (`Huawei`, `ZTE`, `BDCOM`, `C-Data`, `Dasan`, `FiberHome`, `Nokia`, `Calix`, `DZS / Zhone`, `Raisecom`, `Ubiquiti`, `ZyXEL`). Whenever you register a reachable OLT, OrbiNMS captures one sanitized SNMP walk to help promote Beta drivers to Verified.

## SyROtech & V-SOL OLT (GPON / EPON V1600G0)
- **Web GUI Path:** `System Configuration -> SNMP -> SNMPv1/v2` and verify `System Configuration -> Network Security / ACL` allows `UDP 161` from your OrbiNMS server IP. Always click **Save** on the top bar so configuration persists across reboots.
- **CLI Configuration:**
```text
configure terminal
snmp-server community space ro
snmp-server community orbi_rw rw
snmp-server host <ORBINMS_SERVER_IP> version 2c space
write memory
```
- **What OrbiNMS Collects:** Chassis CPU/RAM/Temp, PON & Uplink SFP optical TX/temp/bias, Per-PON Rx/Tx throughput, burst/PPS, CRC/drops, full ONU fleet table, and optical Rx/Tx dBm trends.

## Huawei SmartAX (MA5600 / MA5800) & ZTE ZXA10 (C300 / C320 / C600)
- **Huawei SmartAX (`system-view` CLI):**
```text
system-view
snmp-agent
snmp-agent sys-info version v2c
snmp-agent community read cipher space
snmp-agent community write cipher orbi_rw
snmp-agent target-host trap address udp-domain <ORBINMS_SERVER_IP> params securityname space v2c
save
```
- **ZTE ZXA10 (`configure terminal` CLI):**
```text
configure terminal
snmp-server community space view all ro
snmp-server community orbi_rw view all rw
snmp-server host <ORBINMS_SERVER_IP> trap version 2c space
write
```

## Dasan, BDCOM, C-Data & FiberHome OLTs
- **Dasan (`V5824G` / `V8240`):** Configure `snmp community ro` and permit `UDP 161` on management ACLs. Enterprise OID prefix `.1.3.6.1.4.1.6296`.
- **BDCOM (`P3310` / `GP3600`):** Set `snmp-server community <RO> RO` in global config and permit management VLAN access.
- **C-Data & FiberHome:** Enable SNMPv2c in Web GUI (`System -> SNMP`) or CLI (`snmp-server community`), verify read view covers `.1.3.6.1.2.1` and enterprise `.1.3.6.1.4.1` trees.

## MikroTik CCR & RouterOS Switches
- **WinBox / WebFig Path:** `IP -> SNMP -> Enabled (Trap Version 2) -> Communities` and `IP -> Firewall -> Filter Rules`.
- **RouterOS CLI (Permits Input Firewall UDP/161 above Drop Rules):**
```text
/snmp set enabled=yes trap-version=2 trap-community=space
/snmp community add name=space addresses=<ORBINMS_SERVER_IP>/32 read-access=yes write-access=no
/ip firewall filter add chain=input src-address=<ORBINMS_SERVER_IP> protocol=udp dst-port=161 action=accept place-before=0
```
- **Important:** RouterOS default firewall drops `UDP 161` on WAN/public interfaces unless an `input` accept rule sits above your drop rule.

## Cisco IOS / Catalyst & Juniper JunOS
- **Cisco IOS / IOS-XE:**
```text
configure terminal
ip access-list standard SNMP-NMS
 permit <ORBINMS_SERVER_IP>
snmp-server community space RO SNMP-NMS
snmp-server community orbi_rw RW SNMP-NMS
lldp run
cdp run
end
write memory
```
- **Juniper JunOS:**
```text
configure
set snmp community space authorization read-only
set security zones security-zone trust host-inbound-traffic system-services snmp
commit
```

## Firewalls, Wireless Radios, UPS & Linux Servers
- **Fortinet FortiGate:** Enable SNMP under `System -> SNMP`, list `<ORBINMS_SERVER_IP>` in Trusted Hosts, **and** edit `Network -> Interfaces` to check **SNMP** under Administrative Access.
- **Ubiquiti AirMAX / UniFi:** Enable SNMP Agent in `Services -> SNMP` (AirOS) or `Settings -> System -> SNMP` (UniFi).
- **APC / Eaton UPS:** In NMC Web UI -> `Configuration -> Network -> SNMP`, permit `<ORBINMS_SERVER_IP>` (replace `0.0.0.0` disabled ACLs).
- **Ubuntu / Debian Linux (`snmpd`):** Edit `/etc/snmp/snmpd.conf` to replace `agentAddress udp:127.0.0.1:161` with `agentAddress udp:161`, add `rocommunity space <ORBINMS_SERVER_IP>`, and run `sudo systemctl restart snmpd && sudo ufw allow from <ORBINMS_SERVER_IP> to any port 161 proto udp`.
