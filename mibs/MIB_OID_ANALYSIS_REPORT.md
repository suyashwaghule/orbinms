# OrbiNMS SNMP MIB & OID Deep Analysis Report

Comprehensive technical breakdown of all SNMP MIB definitions, numeric OIDs, read/write access permissions, variable syntaxes, node classes, traps, hardware models, and monitoring capabilities consolidated in `mibs/` and root workspace MIB files.

## 1. Executive Corpus Overview

| Metric | Count | Share / Notes |
|---|---:|---|
| Source MIB Files Scanned (4 MIB repos) | 26,102 | `cisco-mibs` (3,504), `pysnmp-mibs` (6,935), `netdisco-mibs` (4,837), `SNMP-MIBs` (10,826) |
| Canonical Deduplicated MIB Files | 11,632 | 638 standard (`_standards/`) + 10,994 vendor (`vendors/`) |
| Normalized Vendor Folders | 520 | Including `_unsorted` (48 legacy/unclassified MIBs) |
| Total Resolved Numeric OIDs | 1,661,148 | 42,577 standard (`2.56%`) + 1,618,571 vendor (`97.44%`) |
| Total Trap / Notification OIDs | 81,895 | Extracted from `NOTIFICATION-TYPE`, SMIv1 `TRAP-TYPE`, & Cisco `.traps` |
| Curated Essential Monitoring OIDs | 488 | Extracted from `OSS_SNMP` (`const OID_*`) & `SNMP-OIDs` device tables |
| Registered IANA PEN Prefixes Mapped | 516 vendors | Mapped in `_catalog/enterprise_oid_map.json` + `_catalog/pen_registry.csv` |

## 2. Root Workspace OLT & Router MIBs (Active OrbiNMS Assets)

In addition to the `mibs/` archive, the workspace root contains four active device MIBs directly referenced by OrbiNMS polling adapters:

| File | Module Name | Size (KB) | `OBJECT-TYPE` | Notifications | Read-Only (`RO`) | Writable (`RW`/`RC`) | Role in OrbiNMS |
|---|---|---:|---:|---:|---:|---:|---|
| `EPON_New.my` | `EPON` | 1,266.0 | 4,963 | 2 | 1,408 | 2,968 | SyROtech / EPON OLT chassis, PON, LLID & ONU provisioning |
| `GPON_New-Olt.my` | `GPONSwitch` | 1,542.5 | 4,718 | 2 | 1,417 | 2,678 | GPON OLT switch system, uplink ports, VLANs, ACL, QoS |
| `GPON_New-Pon.my` | `GPON` | 793.3 | 2,609 | 0 | 406 | 1,916 | GPON PON ports, ONT/ONU optical stats, line/service profiles |
| `mikrotik.mib` | `MIKROTIK-MIB` | 135.0 | 552 | 3 | 451 | 5 | MikroTik RouterOS / SwOS health, optical DOM, PoE, scripts |

## 3. Read / Write Access Permission Breakdown

Understanding `MAX-ACCESS` / `ACCESS` across all `1,661,148` extracted OIDs separates safe telemetry polling targets (`read-only`) from SNMP `SET` provisioning/configuration controls (`read-write` / `read-create`):

| Access Mode | OID Count | % of Total | Operational Meaning |
|---|---:|---:|---|
| `read-only` | 674,927 | 40.63% | Safe `SNMP GET / GETBULK / WALK` telemetry & status metrics |
| `read-write` | 257,668 | 15.51% | Writable scalar/column configuration variables (`SNMP SET`) |
| `read-create` | 139,833 | 8.42% | Dynamic table row creation/deletion (`RowStatus`, VLANs, profiles, ACLs) |
| `write-only` | 520 | 0.03% | Legacy SMIv1 action triggers / password/reset setters |
| **Total Writable (`RW + RC + WO`)** | **398,021** | **23.96%** | **All provisioning & state-changing OIDs** |
| `not-accessible` | 242,098 | 14.57% | Table containers, `Entry` rows, and index columns (non-pollable directly) |
| `accessible-for-notify` | 24,857 | 1.50% | Payload varbinds carried exclusively inside SNMP traps/notifications |
| `<unspecified>` (branch/module/trap nodes) | 321,245 | 19.34% | `MODULE-IDENTITY`, `OBJECT IDENTIFIER`, `NOTIFICATION-TYPE`, `TRAP-TYPE`, groups |

## 4. Object Class (`nodetype`) & Lifecycle Status Distribution

| Node Type / SMI Construct | OID Count | % of Total | Description |
|---|---:|---:|---|
| `objecttype` | 933,328 | 56.19% | SMIv1/v2 `OBJECT-TYPE` variables (from precompiled/ASN.1 definitions) |
| `column` | 211,489 | 12.73% | Table column variables (`SEQUENCE` members) indexed per port/ONU/entity |
| `scalar` | 125,065 | 7.53% | Single-instance `.0` device metrics & global settings |
| `node` | 117,310 | 7.06% | Structural OID tree branches & `.oid` registry nodes |
| `objectidentity` | 91,067 | 5.48% | `OBJECT-IDENTITY` hardware/product/subsystem registrations |
| `notificationtype` | 74,663 | 4.49% | SMIv2 `NOTIFICATION-TYPE` trap/alert definitions |
| `objectidentifier` | 40,115 | 2.41% | `OBJECT IDENTIFIER` hierarchy anchors |
| `table` | 21,173 | 1.27% | SNMP `SEQUENCE OF` conceptual tables |
| `row` | 21,148 | 1.27% | SNMP table `Entry` row definitions |
| `moduleidentity` | 8,067 | 0.49% | `MODULE-IDENTITY` root OIDs (one per SMIv2 MIB module) |
| `traptype` | 6,956 | 0.42% | SMIv1 `TRAP-TYPE` legacy enterprise traps |
| `objectgroup` | 6,127 | 0.37% | `OBJECT-GROUP` conformance groupings |
| `modulecompliance` | 2,084 | 0.13% | `MODULE-COMPLIANCE` capability specs |
| `agentcapabilities` | 1,845 | 0.11% | `AGENT-CAPABILITIES` vendor platform support claims |
| `notificationgroup` | 711 | 0.04% | `NOTIFICATION-GROUP` trap conformance sets |

### MIB Lifecycle Status

| Status | OID Count | % of Total |
|---|---:|---:|
| `current` | 1,217,814 | 73.31% |
| `<unspecified>` | 239,025 | 14.39% |
| `mandatory` | 165,849 | 9.98% |
| `obsolete` | 19,838 | 1.19% |
| `deprecated` | 15,084 | 0.91% |
| `optional` | 3,537 | 0.21% |

## 5. Variable Data Types (`SYNTAX`) Top 20

| Data Syntax | OID Count | % of Total | Typical Network Monitoring Usage |
|---|---:|---:|---|
| `<unspecified>` | 416,763 | 25.09% | Structural nodes, tables, rows, notifications, or non-typed OID anchors |
| `INTEGER` | 347,270 | 20.91% | Enumerated states (`up(1)/down(2)`), status flags, numeric metrics |
| `Integer32` | 132,356 | 7.97% | Signed 32-bit values (optical dBm, temperatures, signed counters/thresholds) |
| `Unsigned32` | 105,542 | 6.35% | Unsigned 32-bit IDs, port speeds, timers, frequencies, capacities |
| `DisplayString` | 93,782 | 5.65% | ASCII text labels, chassis/model names, firmware versions, descriptions |
| `OCTET` | 81,267 | 4.89% | `OCTET STRING` (MAC addresses, bitmasks, hex serials, binary payloads) |
| `Counter32` | 68,749 | 4.14% | 32-bit monotonic packet/error/drop counters (wrap-aware delta calculation) |
| `Counter64` | 51,817 | 3.12% | 64-bit high-capacity byte/packet counters (`ifHCInOctets`, 10G/40G/100G links) |
| `SEQUENCE` | 41,960 | 2.53% | Conceptual table/row structural definitions |
| `Gauge32` | 30,669 | 1.85% | Instantaneous gauges (CPU %, active sessions, memory utilization, queue depth) |
| `IpAddress` | 24,727 | 1.49% | IPv4 addresses (next-hop, management IP, trap targets, peers) |
| `SnmpAdminString` | 21,847 | 1.32% | UTF-8 human-readable names, interface aliases, admin labels |
| `TruthValue` | 17,143 | 1.03% | Boolean switches (`true(1)` / `false(2)`) for feature toggles |
| `RowStatus` | 10,489 | 0.63% | SNMPv2 table row lifecycle control (`active(1)`, `createAndGo(4)`, `destroy(6)`) |
| `TimeTicks` | 7,352 | 0.44% | 1/100th-second uptime & state-change timestamps (`sysUpTime`, `ifLastChange`) |
| `Counter` | 7,118 | 0.43% | SMIv1 32-bit monotonic counter |
| `CounterBasedGauge64` | 6,590 | 0.40% | MIB textual convention / structured value |
| `Unsigned64` | 5,720 | 0.34% | MIB textual convention / structured value |
| `DateAndTime` | 4,932 | 0.30% | MIB textual convention / structured value |
| `BITS` | 4,334 | 0.26% | Bitfield flags (port capabilities, alarm masks, VLAN port bitmaps) |
| `MacAddress` | 4,184 | 0.25% | IEEE 802 6-byte MAC address (`xx:xx:xx:xx:xx:xx`) |
| `InetAddress` | 3,556 | 0.21% | IPv4 / IPv6 / DNS address (paired with `InetAddressType`) |

## 6. Standard MIBs (`mibs/_standards/`) Breakdown

- **Buckets:** `rfc/` (528 MIBs), `iana/` (17 MIBs), `ieee/` (26 MIBs), `other/` (67 MIBs) — **638 standard MIBs** totaling **42,577 OIDs**.
- **Access Split:** `15,572` `read-only`, `6,981` writable (`2,944` `read-write` + `4,037` `read-create`), `7,989` `not-accessible`, `146` `accessible-for-notify`.
- **Key Standard Modules Included:** `SNMPv2-MIB` (System), `IF-MIB` (32/64-bit Interfaces), `IP-MIB` (ARP/Routes), `ENTITY-MIB` & `ENTITY-SENSOR-MIB`, `HOST-RESOURCES-MIB` (CPU/RAM/Storage), `BRIDGE-MIB` & `Q-BRIDGE-MIB` (MAC FDB & VLANs), `LLDP-MIB` & `IEEE8021-*` / `IEEE8023-*`, `BGP4-MIB`, `OSPF-MIB`, `VRRP-MIB`, `RMON-MIB`, `MAU-MIB`, `POWER-ETHERNET-MIB`, `UPS-MIB`, `SFLOW-MIB`, `DOCS-IF-MIB`.

## 7. Vendor-Wise MIB & OID Inventory (Key Network & Infrastructure Vendors)

Summary of major networking, optical/OLT, wireless, security, power, and server vendors in `mibs/vendors/` (all 520 vendors are tabulated in [VENDOR_MATRIX.md](file:///d:/live%20dev/orbinms/mibs/VENDOR_MATRIX.md)):

| Vendor | PEN(s) | MIBs | Total OIDs | Read-Only (`RO`) | Writable (`RW`/`RC`) | Traps | Curated Mon OIDs | Sample Hardware / Product Coverage |
|---|---|---:|---:|---:|---:|---:|---:|---|
| `cisco` | 2, 9, 11, 23, 119 (+42) | 1,775 | 196,736 | 94,286 | 19,168 | 5,597 | 38 | 202 supportlists (`cat9200/9300/9400/9500`, `cat2960/3560/3750/3850/4000/6500`, `nexus3000/5000/7000/9000`, `asr1000/9000`, `isr4000`, `ncs4000/5500/6000`, `asa`, `ftd`, `wlc`, `ucs`, `me3400`, `ie3000`) + 170 product MIBs |
| `ciscosb` | 9 | 116 | 6,905 | 2,220 | 2,420 | 139 | 7 | `SF200`, `SF300`, `SG300`, `CBS`/`RL` Small Business switches (`Switch-Cisco-SF200.md`) |
| `huawei` | 43, 1872, 2011, 29599, 34774 | 669 | 65,506 | 18,483 | 16,074 | 7,001 | 22 | `Quidway` routers, `AR18`/`AR28`, `Eudemon`, `MA5200`/`MA5600`/`MA5800` OLT, `CE`/`S`-series (`38` product/chassis MIBs) |
| `h3c` | 2011, 25506 | 525 | 36,279 | 5,874 | 5,182 | 1,882 | 0 | `S5130`, `S5500`, `S3600`, `S7003`/`S7006`, `AR18` (`5,104` model/entity OIDs across `18` product MIBs) |
| `juniper` | 2636, 3224, 4874, 8239, 10923 (+1) | 527 | 34,227 | 14,327 | 3,954 | 806 | 8 | `SRX5000`, `EX`/`QFX`/`MX`/`PTX`, `Trapeze` wireless controllers, `NetScreen`/`ScreenOS`, `Unisphere` (`37` chassis/product MIBs) |
| `hp` | 11, 16, 23, 110, 232 (+7) | 482 | 51,998 | 19,653 | 10,190 | 3,744 | 50 | `ProCurve 1810G`, `1920G`, `LaserJet P2055`, `ColorLaserJet MFP M479`, `HP-ICF-OID` (`1,101` model OIDs, `43` product MIBs) |
| `hpe` | 47196 | 36 | 621 | 254 | 48 | 12 | 0 | HPE Synergy / Comware / ProLiant (`36` MIBs) |
| `aruba` | 12028, 14823, 47196 | 67 | 5,148 | 2,051 | 346 | 687 | 0 | `ArubaOS`, `ArubaOS-CX`, `WLSX` wireless controllers, `AirWave AMP` (`8` product MIBs) |
| `3com` | 43, 114, 170, 327, 429 (+2) | 199 | 16,829 | 3,507 | 3,525 | 466 | 0 | `LANplex`, `SuperStack`, `A3COM` switching (`1,916` model OIDs) |
| `arista` | 30065 | 31 | 1,500 | 394 | 7 | 12 | 0 | `Arista AWE5310`, `AWE5510`, `Questone D3020`, EOS switches (`ARISTA-PRODUCTS-MIB`, `592` model OIDs) |
| `dlink` | 171, 1038, 1751, 2272 | 272 | 48,419 | 12,302 | 20,950 | 488 | 11 | `DGS-1100`, `DWR-921`, `DES-1210`, `DES-1228ME`, `DES-3010F`, `DES-3200`, `DES-3828` (`Switch-Dlink-DGS1100.md`, `LTE-router-Dlink-DWR921.md`) |
| `tplink` | 11863 | 98 | 2,356 | 626 | 806 | 34 | 0 | `TL-SG3210`, `TL-SG3218`, `TL-SL3218PE`, `TL-SL3226P`, `TL-SL3452`, JetStream (`132` model OIDs) |
| `netgear` | 674, 4413, 4526 | 95 | 7,275 | 1,938 | 3,153 | 128 | 0 | `ProSAFE` / `M-Series` / `GSM` / `FSM` (`7` product/chassis MIBs) |
| `ubiquiti` | 4413, 4526, 10002, 41112 | 59 | 4,364 | 1,545 | 1,468 | 54 | 0 | `EdgeSwitch`, `UniFi AP/Switch`, `AirFiber LTU` (`UBNT-AFLTU-MIB`, `40` product/module MIBs) |
| `mikrotik` | 14988 | 1 | 499 | 367 | 3 | 2 | 0 | `RouterOS` / `CRS` / `CCR` / `RB` (`MIKROTIK-MIB`) |
| `extreme` | 388, 838, 1588, 1916, 1991 (+2) | 117 | 14,990 | 4,919 | 3,665 | 888 | 36 | `ExtremeXOS` / `Summit` / `BlackDiamond` (`13` product/chassis MIBs) |
| `brocade` | 1588, 1991 | 61 | 1,291 | 472 | 72 | 23 | 0 | `VDX 2740`, `VDX 6740`, `VDX 8770`, FC/SAN fabrics (`15` product OIDs) |
| `foundry` | 1588, 1991 | 59 | 679 | 269 | 154 | 29 | 19 | `VDX 6720`, `VDX 6730`, `VDX 6746`, `FastIron` / `NetIron` / `NOS` |
| `dell` | 9, 89, 343, 674, 3183 (+6) | 205 | 17,786 | 7,792 | 2,625 | 1,703 | 0 | `PowerConnect`, `E1200`/`E600`/`E300`, `C300`, `iDRAC` (`15` product/chassis MIBs) |
| `force10` | 6027 | 25 | 2,268 | 1,252 | 146 | 137 | 0 | `Force10 E-Series` (`E1200/E600/E300`), `C-Series` (`C300`), `S-Series`, `M-Series` |
| `allied-telesis` | 207, 353 | 83 | 6,116 | 2,641 | 773 | 213 | 0 | `CentreCOM AR300/AR720`, `AlliedWare Plus` (`308` model OIDs) |
| `nokia` | 23, 637, 868, 6486, 6527 (+2) | 309 | 61,151 | 24,128 | 17,483 | 2,294 | 0 | `7710`/`7750 SR` (`TiMetra` `tmnxChassisComp7710`, `84` chassis model OIDs) |
| `alcatel` | 11, 637, 6486, 6527, 7483 | 275 | 38,330 | 13,653 | 10,044 | 2,947 | 0 | `OmniSwitch` (`AOS7`, `IND1` chassis/supervision, `15` product MIBs) |
| `nortel` | 18, 45, 171, 562, 930 (+6) | 281 | 57,726 | 22,883 | 12,288 | 461 | 0 | `BayStack`, `Passport`/`RapidCity`, `SynOptics`, `Wellfleet`, `Centillion` |
| `ciena` | 1271, 6141 | 130 | 14,771 | 7,837 | 2,258 | 365 | 0 | `CN5410`, `CN5430`, `OME6500`, `PN8500`, `PN8700`, `WWP` (`117` model OIDs) |
| `adtran` | 664 | 34 | 1,978 | 1,099 | 278 | 37 | 0 | `TA5000` / `Total Access` / `NetVanta` (`ADTRAN-MIB`) |
| `calix` | 6066, 6321 | 40 | 6,200 | 2,249 | 1,932 | 211 | 0 | `Calix C7` (`OC3`/`OC12`/`OC48` shelves & cards, `44` model OIDs) |
| `fortinet` | 12356, 15983, 123560 | 48 | 7,577 | 3,887 | 576 | 467 | 0 | `FortiGate`, `FortiSwitch`, `FortiAP` (`6` product MIBs) |
| `paloalto` | 25461 | 7 | 1,514 | 278 | 0 | 669 | 0 | `PA-4050`, `PA-5450`, `PA-7000` (`118` model/card OIDs) |
| `checkpoint` | 94, 2620, 6983, 14125 | 7 | 3,259 | 2,457 | 3 | 50 | 0 | `Check Point Gaia` / `FireWall-1` (`3` product MIBs) |
| `f5` | 3375, 12276 | 16 | 9,813 | 7,199 | 173 | 303 | 0 | `BIG-IP LTM` / `GTM` / `APM` |
| `citrix` | 3845, 5951 | 5 | 4,124 | 3,354 | 4 | 236 | 0 | `NetScaler ADC` (`NS-ROOT-MIB`) |
| `zte` | 3902 | 8 | 1,055 | 408 | 126 | 103 | 0 | `ZXA10` / `ZTE` enterprise & optical access |
| `bdcom` | 3320, 11606 | 15 | 618 | 246 | 205 | 10 | 0 | `BDCOM` `GPON`/`EPON` OLT & Carrier Ethernet (`NMS-GPON-MIB`, `NMS-EPON-*`) |
| `vsol` | 37950 | 1 | 5,698 | 1,569 | 3,005 | 1 | 0 | `V1600D` EPON/GPON OLT & ONU (`V1600D.mib`) |
| `cdata` | 17409, 22764, 33826, 34592 | 31 | 4,684 | 1,208 | 1,680 | 78 | 0 | `NSCRTV-HFCEMS` / `C-DATA` OLT & HFC/optical access (`3` product MIBs) |
| `ruckus` | 25053 | 38 | 2,776 | 1,201 | 369 | 483 | 0 | `ZoneDirector` / `VF2825` / `VF7811` / `SCG200` (`110` model OIDs) |
| `cambium` | 161, 1166, 2076, 6404, 17713 (+1) | 21 | 6,853 | 3,297 | 2,137 | 242 | 0 | `ePMP` / `PTP` / `cnPilot` / `PMP450` |
| `mimosa` | 43356 | 4 | 209 | 135 | 0 | 4 | 0 | `B5` / `C5` / `A5` PtP/PtMP radios (`MIMOSA-NETWORKS-BFIVE-MIB`) |
| `teltonika` | 48690 | 5 | 654 | 484 | 1 | 20 | 0 | `RUT` / `RutOS` industrial LTE/5G routers (`TELTONIKA-MIB`) |
| `apc` | 318, 705, 5528, 52674 | 8 | 10,300 | 4,301 | 2,357 | 592 | 0 | `Smart-UPS`, `Symmetra`, `Rack PDU`, `NetBotz` (`POWERNET-MIB`) |
| `eaton` | 534, 705, 935, 1918 | 13 | 2,812 | 884 | 1,027 | 268 | 0 | `Powerware` / `Eaton UPS & ePDU` (`XUPS-MIB`) |
| `vertiv` | 476, 6302, 13400, 21239 | 7 | 2,127 | 1,471 | 362 | 128 | 0 | `Vertiv` / `Liebert` UPS & cooling |
| `liebert` | 476 | 12 | 2,862 | 431 | 263 | 36 | 0 | `Liebert` `GP` / `NXL` / `CRV` power & thermal |
| `net-snmp` | 2021, 8072, 15601 | 20 | 578 | 275 | 56 | 7 | 0 | `Linux` / `Net-SNMP` / `UCD-SNMP` hosts |
| `vmware` | 6876, 45346, 68760 | 34 | 2,615 | 230 | 0 | 1,580 | 0 | `ESXi`, `NSX Edge/Manager/Controller`, `DVS`, `HCX` (`20` product OIDs) |
| `synology` | 6574 | 4 | 213 | 152 | 0 | 0 | 0 | `Synology DSM` NAS (`SYNOLOGY-DISK-MIB`, `RAID`, `SYSTEM`) |
| `qnap` | 24681 | 1 | 315 | 227 | 0 | 1 | 0 | `QNAP QTS` NAS (`NAS-MIB`) |
| `metaswitch` | 6368, 7146, 19444 | 1 | 91,722 | 23,610 | 60,192 | 2 | 0 | `METASWITCH-MIB` |
| `lancom` | 2356 | 10 | 46,582 | 22,889 | 14,191 | 418 | 0 | `LANCOM-1711-PLUS-MIB`, `LANCOM-1751-MIB`, `LANCOM-L310-MIB` |
| `ibm` | 1, 2, 334, 4484, 14851 (+2) | 83 | 45,427 | 26,449 | 8,697 | 1,281 | 0 | `BLADE-MIB`, `BLADESPPALT-MIB`, `CLIENT-MIB` |
| `alaxala` | 21839 | 40 | 32,394 | 20,154 | 2,311 | 823 | 0 | `AX-AXRP-MIB`, `AX-BFD-MIB`, `AX-BFD-TC-MIB` |
| `dasan` | 6296, 6321 | 84 | 27,781 | 11,283 | 8,035 | 3,373 | 0 | `DASAN-ACCESS-MIB`, `DASAN-ACCESS-SLOT-H248-MIB`, `DASAN-ACCESS-SLOT-MGCP-MIB` |
| `icr-os` | 30140 | 8 | 26,414 | 26,059 | 3 | 0 | 0 | `CONEL-GPS-MIB`, `CONEL-INFO-MIB`, `CONEL-IO-MIB` |
| `adva` | 9, 629, 2544, 4515, 6926 (+4) | 63 | 23,969 | 11,087 | 6,435 | 889 | 0 | `ADVA-FSP3000ALM-MIB`, `ADVA-FSPR7-CAP-MIB`, `ADVA-FSPR7-CFM-EXTENSION-MIB` |
| `teldat` | 2007 | 181 | 23,498 | 2,043 | 456 | 4,513 | 0 | `TELDAT-CFG-CommonInfo-MIB`, `TELDAT-CFG-FastCFG-MIB`, `TELDAT-CFG-INTERF-IEC101GW-MIB` |
| `edgecore` | 52, 259, 21839 | 12 | 22,691 | 4,841 | 8,405 | 507 | 0 | `ECS2100-MIB`, `ECS3510-MIB`, `ECS4100-52T-MIB` |
| `fs` | 52, 13464, 17409, 27975, 40989 (+1) | 78 | 18,241 | 6,719 | 5,499 | 224 | 0 | `ADMIN-MASTER-MIB`, `ERRP-MIB`, `FS-AC-MGMT-MIB` |

## 8. Hardware Models & Curated Monitoring Artifacts

### 8.1 Cisco Hardware Supportlists (`vendors/cisco/extra/supportlists/` — 202 files)
Every supportlist maps exact Cisco OS/hardware platforms to supported MIB modules. Highlighted platforms:

| Platform Family | Included Supportlist Files |
|---|---|
| **Catalyst Switching** | `cat2950`, `cat2955`, `cat2960`, `cat2970`, `cat3550`, `cat3560`, `cat3560e`, `cat3650`, `cat3750`, `cat3750e`, `cat3750me`, `cat3850`, `cat4000`, `cat9200`, `cat9200_cx`, `cat9300`, `cat9400`, `cat9500`, `wsc2900xl`–`wsc6513` |
| **Nexus Data Center** | `nexus1000v`, `nexus1010`, `nexus3000`, `nexus31128PQ`, `nexus3164`, `nexus3232C`, `nexus3264Q`, `nexus3548`, `nexus4000`, `nexus5000`, `nexus6000`, `nexus7000`, `nexus9000` |
| **Carrier / Core Routing** | `asr1000`, `asr9000`, `asr903`, `isr4000`, `isr4451`, `ncs1000`, `ncs1001`, `ncs4000`, `ncs5500`, `ncs6000`, `crs1`, `xr12000`, `c7600`, `c10000`, `c12000`, `me2400`, `me3400` |
| **Security / Wireless / Compute** | `asa`, `ftd`, `pix`, `fwsm`, `vpn3000`, `wlc`, `wlse`, `ct5760`, `ucs`, `fxos`, `ie3000`, `ace`, `ubr7200`, `ons15501/15530/15540` |

### 8.2 `OSS_SNMP` & `SNMP-OIDs` Curated Monitoring Variables (`488` OIDs)

| Bucket | Curated OIDs | Source(s) & Covered Variables |
|---|---:|---|
| `standard` | 189 | `OSS_SNMP` (`BGP`, `Bridge`, `Entity`, `Host`, `Iface`, `Ip`, `LAG`, `LLDP`, `MAU`, `RFC1213`, `Routes`, `SNMP`, `System`, `Vdsl2Line`) |
| `asterisk` | 62 | `OSS_SNMP` (`Asterisk/Channels`, `Indications`) |
| `hp` | 50 | `OSS_SNMP` (`HP/ProCurve/Chassis`) + `SNMP-OIDs` (`Switch-HP-1920G`, `Switch-HP-ProCurve-1810G`, `LaserJet-P2055`, `ColorLaserJetPro-M479`) |
| `epson` | 44 | `SNMP-OIDs` (`Printer-Epson-Aculaser-C1100.md`, `Printer-Epson-WorkForce-M300.md`) |
| `cisco` | 38 | `OSS_SNMP` (`Cisco/CDP`, `MST`, `PAGP`, `RSTP`, `SMST`, `VTP`, `VlanMembership`) + platform detector (`vendor_cisco.php`) |
| `extreme` | 36 | `OSS_SNMP` (`Extreme/Chassis`, `Port`, `SwMonitor/Cpu`, `SwMonitor/Memory`, `System/Common`, `Vlan`) |
| `huawei` | 22 | `OSS_SNMP` (`Huawei/System`) + platform detector (`vendor_huawei.php`) |
| `foundry` | 19 | `OSS_SNMP` (`Foundry/Chassis`) |
| `dlink` | 11 | `SNMP-OIDs` (`Switch-Dlink-DGS1100.md`, `LTE-router-Dlink-DWR921.md`) |
| `juniper` | 8 | `OSS_SNMP` (`Juniper`) + platform detector (`vendor_juniper.php`) |
| `ciscosb` | 7 | `SNMP-OIDs` (`Switch-Cisco-SF200.md` — covers SF200/SF300/SG300) |
| `mrv` | 2 | `OSS_SNMP` (`MRV/System`) + platform detector (`vendor_mrv.php`) |

## 9. Verified Read-Write (`SNMP SET`) Provisioning & Control OIDs

Examples of real writable (`read-write` / `read-create`) variables extracted per vendor for provisioning, port/radio tuning, alarm thresholds, and operational actions:

| Vendor | Module | Symbol | Numeric OID | Access | Syntax |
|---|---|---|---|---|---|
| `bdcom` | `NMS-GPON-MIB` | `gponOnuAuthenticationMode` | `1.3.6.1.4.1.11606.10.10.1.1.1.1` | `read-write` | `INTEGER{` |
| `bdcom` | `NMS-GPON-MIB` | `gponBroadcastGEMPort` | `1.3.6.1.4.1.11606.10.10.1.1.1.2` | `read-write` | `INTEGER` |
| `vsol` | `V1600D` | `upLinkPortPriEn` | `1.3.6.1.4.1.37950.1.1.5.10.1.1.1.1.10` | `read-write` | `INTEGER` |
| `vsol` | `V1600D` | `upLinkPortPriValue` | `1.3.6.1.4.1.37950.1.1.5.10.1.1.1.1.11` | `read-write` | `Integer32 (0..7)` |
| `mikrotik` | `MIKROTIK-MIB` | `mtxrSystemReboot` | `1.3.6.1.4.1.14988.1.1.7.1` | `read-write` | `Integer32` |
| `mikrotik` | `MIKROTIK-MIB` | `mtxrUSBPowerReset` | `1.3.6.1.4.1.14988.1.1.7.2` | `read-write` | `Integer32` |
| `arista` | `ARISTA-XCVR-DWDM-MIB` | `aristaXcvrDwdmAdminFrequency` | `1.3.6.1.4.1.30065.3.19.1.1.10` | `read-write` | `Unsigned32` |
| `arista` | `ARISTA-XCVR-DWDM-MIB` | `aristaXcvrDwdmAdminChannel` | `1.3.6.1.4.1.30065.3.19.1.1.6` | `read-write` | `Unsigned32` |
| `ubiquiti` | `UBNT-AFLTU-MIB` | `afLTURole` | `1.3.6.1.4.1.41112.1.10.1.2.1` | `read-write` | `INTEGER` |
| `ubiquiti` | `UBNT-AFLTU-MIB` | `afLTUTxRateAuto` | `1.3.6.1.4.1.41112.1.10.1.2.10` | `read-write` | `INTEGER` |
| `tplink` | `TPLINK-SYSINFO-MIB` | `tpSysInfoHostName` | `1.3.6.1.4.1.11863.6.1.1.2` | `read-write` | `OCTET` |
| `tplink` | `TPLINK-SYSINFO-MIB` | `tpSysInfoLocation` | `1.3.6.1.4.1.11863.6.1.1.3` | `read-write` | `OCTET` |
| `fortinet` | `FORTINET-FORTIAP-MIB` | `fapWtpWanMode` | `1.3.6.1.4.1.12356.120.2.1` | `read-write` | `INTEGER` |
| `fortinet` | `FORTINET-FORTIAP-MIB` | `fapWtpApAcDiscoveryType` | `1.3.6.1.4.1.12356.120.2.10` | `read-write` | `INTEGER` |
| `dlink` | `MSTP-MIB` | `dot1sStpName` | `1.3.6.1.2.1.17.8.1.1.1` | `read-write` | `DisplayString` |
| `dlink` | `MSTP-MIB` | `dot1sStpInstAdminEnable` | `1.3.6.1.2.1.17.8.1.1.10.1.11` | `read-write` | `TruthValue` |
| `huawei` | `HUAWEI-POWER-MIB` | `hwPowerWiringCheckSwitch` | `1.3.6.1.4.1.1872.2.5.1.3.1.24.1.1.1.11` | `read-write` | `INTEGER` |
| `huawei` | `HUAWEI-POWER-MIB` | `hwPowerBluetoothSwitch` | `1.3.6.1.4.1.1872.2.5.1.3.1.24.1.1.1.14` | `read-write` | `INTEGER` |
| `cdata` | `NSCRTV-HFCEMS-PROPERTY-MIB` | `alarmEnable` | `1.3.6.1.4.1.17409.1.1.1.1.2` | `read-write` | `OCTET STRING` |
| `cdata` | `NSCRTV-HFCEMS-PROPERTY-MIB` | `analogAlarmHIHI` | `1.3.6.1.4.1.17409.1.1.1.1.4` | `read-write` | `INTEGER` |
| `hp` | `HP-ICF-BFD-MIB` | `hpicfBfdSessApplicationID` | `1.3.6.1.2.1.222.1.6.1.1` | `read-create` | `INTEGER` |
| `hp` | `HP-ICF-BFD-MIB` | `hpicfBfdSessStaus` | `1.3.6.1.2.1.222.1.6.1.2` | `read-create` | `INTEGER` |
| `juniper` | `TRAPEZE-NETWORKS-AP-CONFIG-MIB` | `trpzApConfRadioSnoopFilterRowStatus` | `1.3.6.1.4.1.14525.4.14.1.11.1.1` | `read-create` | `INTEGER` |
| `juniper` | `TRAPEZE-NETWORKS-AP-CONFIG-MIB` | `trpzApConfRp32ServpRowStatus` | `1.3.6.1.4.1.14525.4.14.1.15.1.3` | `read-create` | `INTEGER` |

## 10. Functional Monitoring Variable Domains Across Vendors

| Monitoring Domain | Vendors Covering Domain | Representative Key Vendors |
|---|---:|---|
| **CPU/Memory/System** | 370 | `cisco`, `ciscosb`, `huawei`, `h3c`, `juniper`, `hp`, `hpe`, `aruba`, `3com`, `arista` |
| **Discovery/LLDP/CDP** | 207 | `cisco`, `ciscosb`, `huawei`, `h3c`, `juniper`, `hp`, `hpe`, `aruba`, `3com`, `arista` |
| **Environment/Temp/Fan/PSU** | 400 | `cisco`, `ciscosb`, `huawei`, `h3c`, `juniper`, `hp`, `hpe`, `aruba`, `3com`, `arista` |
| **Interfaces/Traffic** | 412 | `cisco`, `ciscosb`, `huawei`, `h3c`, `juniper`, `hp`, `hpe`, `aruba`, `3com`, `arista` |
| **L2/VLAN/STP/MAC** | 372 | `cisco`, `ciscosb`, `huawei`, `h3c`, `juniper`, `hp`, `hpe`, `aruba`, `3com`, `arista` |
| **Optical/SFP/DOM** | 219 | `cisco`, `ciscosb`, `huawei`, `h3c`, `juniper`, `hp`, `hpe`, `aruba`, `3com`, `arista` |
| **PON/OLT/ONU** | 399 | `cisco`, `ciscosb`, `huawei`, `h3c`, `juniper`, `hp`, `hpe`, `aruba`, `3com`, `arista` |
| **PoE** | 307 | `cisco`, `ciscosb`, `huawei`, `h3c`, `juniper`, `hp`, `aruba`, `3com`, `arista`, `dlink` |
| **Power/UPS/PDU** | 367 | `cisco`, `ciscosb`, `huawei`, `h3c`, `juniper`, `hp`, `hpe`, `aruba`, `3com`, `arista` |
| **QoS/DiffServ** | 198 | `cisco`, `ciscosb`, `huawei`, `h3c`, `juniper`, `hp`, `hpe`, `aruba`, `3com`, `arista` |
| **Routing/BGP/OSPF/VRRP** | 319 | `cisco`, `ciscosb`, `huawei`, `h3c`, `juniper`, `hp`, `hpe`, `aruba`, `3com`, `arista` |
| **Security/Firewall/AAA** | 335 | `cisco`, `ciscosb`, `huawei`, `h3c`, `juniper`, `hp`, `hpe`, `aruba`, `3com`, `arista` |
| **Storage/RAID/Disk** | 232 | `cisco`, `ciscosb`, `huawei`, `h3c`, `juniper`, `hp`, `aruba`, `3com`, `arista`, `dlink` |
| **Wireless/AP/Radio** | 422 | `cisco`, `ciscosb`, `huawei`, `h3c`, `juniper`, `hp`, `hpe`, `aruba`, `3com`, `arista` |

## 11. Complete 520-Vendor Table

See [VENDOR_MATRIX.md](file:///d:/live%20dev/orbinms/mibs/VENDOR_MATRIX.md) for the complete vendor-by-vendor inventory covering all **520** folders, PENs, RO/RW/NA access splits, trap counts, and source repositories.
