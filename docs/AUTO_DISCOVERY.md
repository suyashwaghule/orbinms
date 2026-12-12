# OrbiNMS Automatic Network Discovery & Network Topology Engine

## 1. Module Architecture (`backend/app/modules/auto_discovery/`)

| Module | Responsibility |
| :--- | :--- |
| `__init__.py` | Exposes `auto_discovery_bp` blueprint and `discovery_scheduler`. |
| `models.py` | SQLAlchemy models (`discovery_credentials`, `discovery_subnets`, `discovery_jobs`, `discovered_devices`, `discovery_interfaces`, `discovery_neighbors`, `discovery_history`). |
| `schemas.py` | Payload validation for scan targets, encrypted SNMPv2c/v3 profiles, subnet policies, and bulk imports. |
| `discovery_utils.py` | IP/CIDR/range parsing, authorized scope guardrails, MAC normalization, OUI supplementary lookup, secret redaction, history logging. |
| `icmp_scanner.py` | Concurrent ICMP ping (`SNMPClient.ping_icmp` + optional Scapy L3 ICMP) with controlled TCP fallback ports (`22, 80, 443, 8291, 8728, 23, 8080`). |
| `arp_discovery.py` | Local ARP sweep (Scapy `srp`, `/proc/net/arp`, `arp -a`) plus remote SNMP `ipNetToMediaTable` & `ipRouteTable`. |
| `ip_scanner.py` | Optional `python-nmap` (`-sn`) + concurrent ICMP/ARP/TCP liveness sweep with pause/cancel and real-time progress callbacks. |
| `snmp_discovery.py` | SNMPv2c and native PySNMP 6.x SNMPv3 (`noAuthNoPriv`, `authNoPriv`, `authPriv`) collector for MIB-II, `IF-MIB`, and `IP-MIB`. |
| `vendor_detector.py` | Extensible `VendorPlugin` registry (`Huawei`, `ZTE`, `FiberHome`, `VSOL/SyROtech`, `MikroTik`, `Cisco`, `TP-Link`, `Ubiquiti`, `Juniper`, `Nokia`) weighted by `sysObjectID`, `sysDescr`, enterprise MIBs, and supplementary OUI. |
| `device_identifier.py` | Multi-signal device classifier (`OLT`, `Router`, `Switch`, `Firewall`, `Wireless Access Point`, `Server`, `ONU/ONT`, `Network Appliance`, `Unknown Device`) with confidence scores and evidence trail. |
| `lldp_discovery.py` | IEEE 802.1AB `LLDP-MIB` (`1.0.8802.1.1.2`) + SyROtech enterprise LLDP fallback. |
| `cdp_discovery.py` | Cisco `CISCO-CDP-MIB` (`1.3.6.1.4.1.9.9.23`) neighbor table decoder. |
| `bridge_mib_discovery.py` | RFC `BRIDGE-MIB` & VLAN-aware `Q-BRIDGE-MIB` (`1.3.6.1.2.1.17`) FDB MAC-to-port and VLAN mapper. |
| `topology_builder.py` | NetworkX-backed relationship engine distinguishing confirmed L1/L2 links (`LLDP`, `CDP`, single-MAC `BRIDGE_MIB`) from inferred L3 (`ARP`/`ROUTING`) links and emitting Cytoscape.js graph JSON. |
| `device_synchronizer.py` | Duplicate-free manual/policy-driven importer into `NetworkDevice`, `OLTCredential`, `DeviceInterfaceState`, and `TopologyLink`. |
| `discovery_controller.py` & `discovery_tasks.py` | Multi-stage background scan pipeline emitting real-time Flask-SocketIO `discovery_progress` and `discovery_completed` events. |
| `discovery_scheduler.py` | Independent recurring scan scheduler + startup recovery marking interrupted jobs safely as `INTERRUPTED`. |
| `routes.py` | RBAC-protected, tenant-scoped REST API under `/api/auto-discovery`. |

## 2. Deployment & Dependencies

Install system & Python packages on the Ubuntu server:

```bash
cd /var/www/orbinms/backend
source ../venv/bin/activate
pip install -r requirements.txt
# Optional OS tools for Nmap fast host sweeps & raw ARP discovery:
sudo apt-get update && sudo apt-get install -y nmap iputils-ping
```

Run the Alembic migration (head advances from `d7f3a2c19e04` to `e9a1c4b28f10`):

```bash
cd /var/www/orbinms/backend
FLASK_APP=run.py ../venv/bin/flask db upgrade
```

Restart both web API and background monitor daemon:

```bash
sudo systemctl restart orbinms orbinms-monitor
```

## 3. Configuration & Security Guide

- **SNMP Credential Encryption**: Set `CREDENTIAL_ENCRYPTION_KEY` (valid 32-byte URL-safe base64 Fernet key) in `/var/www/orbinms/.env` or `/var/www/orbinms/backend/.env`. All discovery SNMPv2c communities and SNMPv3 auth/priv passwords are encrypted at rest with Fernet (`crypto_utils.py`) and never returned in API responses or written to logs.
- **Authorized Scope Protection**: Manual scans permit RFC1918 (`10/8`, `172.16/12`, `192.168/16`), CGNAT (`100.64/10`), and explicitly authorized subnets created via **Authorized Scopes** (`POST /api/auto-discovery/subnets`). External public IP targets outside registered authorized scopes return `403`.
- **Automatic Subnet Expansion**: Router routing table (`ipRouteTable`) discovery ignores default routes (`0.0.0.0/0`), loopbacks, and public prefixes, and prevents scanning loops via `already_known_cidrs`.
- **RBAC**: Read endpoints enforce `network:read` (or `admin`); start/cancel/import/credential endpoints enforce `network:write` (or `admin`).

## 4. Known Limitations

- Raw L2 Scapy `arping` requires `CAP_NET_RAW` or `root` on Linux; when running under unprivileged service users (`joitex`), ARP discovery gracefully falls back to `/proc/net/arp`, `arp -a`, and remote SNMP `ipNetToMediaTable`.
- Hosts in separate routed VLANs behind L3 hops without SNMP `LLDP-MIB`/`CDP-MIB`/`BRIDGE-MIB` support can only be inferred via L3 `ARP` (`is_confirmed=False`) and are visually dashed on the Cytoscape.js topology map so administrators never confuse L3 reachability with physical Ethernet links.
- Very large subnets broader than `/20` (>4096 hosts per job) are intentionally rejected per job to prevent accidental network flooding; split large supernets across scheduled `/24`–`/21` jobs.
