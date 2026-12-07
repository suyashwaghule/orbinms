# OrbiNMS — Brutally Honest Technical & Commercial Market Assessment

> **Assessment Verdict:** **OrbiNMS is NOT a general-purpose or carrier-grade NMS yet.** It is an **ISP/FTTH-focused OLT/ONU operational console (predominantly Syrotech-specific) extracted out of a monolith (`joitex_IVM`)**, wrapped in oversized inline HTML templates and backed by a single-process Python poller. Even after the P0 defect fixes applied in this repository pass, placing OrbiNMS head-to-head against established market NMS platforms exposes severe architectural, protocol, scalability, frontend, security, and non-technical gaps.

---

## 1. Executive Reality Check: What OrbiNMS Actually Is vs. Market Expectations

| Dimension | Market Reality (LibreNMS, Zabbix, PRTG, NetBox+Grafana, SmartOLT, UISP) | OrbiNMS Current Reality (Observed in Codebase) |
|---|---|---|
| **Core Identity** | General network & infrastructure observability, or turnkey multi-vendor OLT provisioning SaaS | Extracted FTTH ISP internal toolset (`backend/` + `portals/network/`) hardcoded around **Syrotech** OLT MIB semantics |
| **Scale Ceiling** | 10,000–250,000+ sensors/interfaces across distributed pollers & dedicated TSDBs | Single-process `ThreadPoolExecutor(max_workers=8)` (`MONITOR_WORKERS`) storing metrics in transactional RDBMS tables |
| **Vendor Coverage** | Hundreds to thousands of OS/vendor MIB profiles + community templates | **2 active polling adapters** (`SyrotechAdapter`, `SwitchAdapter`) — `vendors/__init__.py` routes **every OLT** (`olt`, `gpon_olt`, `epon_olt`) exclusively to `SyrotechAdapter` |
| **Telemetry Pipelines** | Active SNMPv1/v2c/v3, ICMP, SNMP Traps, Syslog, NetFlow/sFlow/IPFIX, gNMI/Streaming Telemetry, WMI/SSH/API | Active ICMP + PySNMP polling + partial RouterOS/Linux hooks; **0 NetFlow/sFlow**, **0 Syslog**, **0 SNMP Trap daemon**, **0 SSH (`paramiko` unused)**, **0 Netconf/gNMI** |
| **Frontend Architecture** | Compiled SPA/component framework or modular UI with bundler, tests, and local assets | 14 unbundled static HTML files mixing inline CSS + inline JS (up to **12,443 lines / 738 KB** in `olt-details.html`), dependent on **external public CDNs** (`jsdelivr`, `unpkg`, `cdn.socket.io`) |
| **Commercial Readiness** | Containerized/HA deployments, upgrade migrations, docs, SLAs, multi-tenancy, OSS/BSS APIs | Runtime `ALTER TABLE` hacks (20 occurrences), **0 Alembic migrations**, **0 Docker/Helm**, **16 pytest tests**, hardcoded single-tenant assumptions |

---

## 2. Hard Telemetry Audit: Real Capabilities vs. Theater / Stubs

One of the worst habits in custom-built NMS codebases is **shipping fake-green endpoints that lie to operators**. Prior to the P0 cleanup pass in this session, OrbiNMS had multiple endpoints returning fabricated success payloads.

### A. What Was Fixed in the Current P0 Remediation Pass
1. **Default Admin Password Reset Vulnerability (`backend/app/seed.py`)**: Previously `seed_database()` unconditionally overwrote `existing.password_hash` with `"admin123"` on every server restart. Fixed so existing accounts are never reset.
2. **Bypassed 2FA (`backend/app/routes/auth.py`, `assets/js/auth.js`, `assets/js/login.js`)**: Previously `User.is_totp_enabled` and `totp_secret` existed and could be enrolled via `/api/auth/2fa/*`, but `/api/auth/login` ignored TOTP completely and issued JWTs on password alone. Fixed so enabled TOTP is enforced (`403 requires_totp` when missing, `401` when invalid).
3. **Spoofed SNMP Trap Subsystem (`backend/app/routes/network.py`)**: `/api/network/traps/status` previously returned `status: "OPERATIONAL", is_running: True` on port 162 even though no UDP trap listener exists anywhere in the repo, and `/traps/simulate` returned `200 accepted: True` while dropping nothing into the state engine. Fixed to honestly return `DISABLED`, `is_running: False`, `implemented: False`, and HTTP `501` for `/traps/simulate`.
4. **Spoofed RADIUS / CoA Service (`backend/app/services_radius.py`)**: `RADIUSProvisioningService.provision_subscriber()` and `disconnect_subscriber()` logged an INFO line and returned `success: True` without opening a single UDP socket to FreeRADIUS/BRAS. Fixed to return `success: False`, `implemented: False`, `dry_run: True`, `status: "NOT_IMPLEMENTED"`.
5. **Wildcard Socket.IO CORS (`backend/app/__init__.py`)**: Previously `socketio.init_app(app, cors_allowed_origins="*")` exposed live telemetry WebSockets cross-origin despite `ALLOWED_ORIGINS`. Scoped to `allowed_origins` and added an unauthenticated `/api/healthz` probe.
6. **Broken Celery Imports (`backend/app/celery_app.py`)**: Previously imported deleted/nonexistent `app.monitoring.worker`. Updated to call `monitoring.v2.collector.Collector` directly.
7. **Orphaned Admin Backend (`portals/network/settings.html`)**: `admin.py` exposed full User, Role, Gateway Settings, Backup, and Audit Log APIs with zero UI page in `portals/network/`. Added `settings.html` and wired RBAC/navigation links.

### B. Remaining Broken / Incomplete Engineering Promises (Unfixed Deep Gaps)
- **`paramiko` Dead Dependency (`backend/requirements.txt`)**: `paramiko` is installed (`0` references in `backend/app/**/*.py`). Consequently, **there is no live SSH telemetry, no CLI-based OLT ONU provisioning, no automated Switch/Router running-config diffing, and `/api/network/olts/<id>/backup` only exports metadata from SQL—not actual device configurations**. Compare that with **Oxidized / RANCID / LibreNMS / Unimus**, which pull real running configs over SSH/Telnet and maintain Git-backed diffs.
- **Documented Collector Extension Stubs (`backend/app/monitoring/v2/collector.py`)**: Lines 259, 277, 278, 279, 283, and 285 explicitly log unimplemented gaps:
  - **No Maintenance Windows**: The collector treats maintenance windows as a no-op pass-through (`Defect 259`). Operators get paged during scheduled fiber splices or upgrades.
  - **No Distributed Locking**: `_device_locks` is a local Python `threading.Lock` dict (`Defect 277`), making multi-poller horizontal scaling impossible without double-polling OLTs.
  - **No SFP Serial Cross-Reference / Hardware Card Replacement Detection / 3-Phase Power / Chassis Grounding**: Explicitly unimplemented stubs (`Defects 278, 279, 283, 285`).
- **Fake "External Services" Scope & Missing Synthetic Probes**: Zero BGP neighbor state machine (`BGP4-MIB`), zero OSPF/IS-IS adjacency tracking, zero DNS/TLS cert expiry/synthetic HTTP transaction checks (unlike Zabbix Web Scenarios, PRTG HTTP sensors, or Uptime Kuma/Prometheus Blackbox Exporter).

---

## 3. Codebase Pathology & Maintainability Audit (Why This Codebase Hurts to Scale)

These numbers are directly measured from the repository files on disk:

| File / Subsystem | Lines | Size | Strict Engineering Critique |
|---|---|---|---|
| `backend/app/routes/network.py` | **9,093** | **401 KB** | **196 `@network_bp.route` handlers jammed into one file.** Violates modularity, mixes SQL queries, SNMP synchronous calls, CSV exports, IPAM math, and GIS CRUD in single routes. Almost impossible to unit-test routes cleanly or split team ownership. |
| `portals/network/olt-details.html` | **12,443** | **738 KB** | **Single monolithic HTML file** embedding CSS, HTML modals, DOM templates, Chart.js logic, and business state in inline `<script>`. One syntax typo breaks the entire OLT console; no tree-shaking, no TS types, no component reuse. |
| `portals/network/gis-map.html` | **5,216** | **270 KB** | Same anti-pattern for Leaflet GIS routes/junctions. |
| `portals/network/ip-management.html` | **4,111** | **249 KB** | Same anti-pattern for IPAM pools/allocations. |
| `portals/network/onu-operations.html` | **3,979** | **239 KB** | Same anti-pattern for ONU troubleshooting/MAC tools. |
| `backend/app/services_notification.py` | **5,628** | **290 KB** | Giant procedural notification router coupling WhatsApp (Meta & TTBS), Telegram, SMTP, SMS, and daily digests with domain assumptions. |
| `backend/app/monitoring/v2/vendors/syrotech.py` | **5,280** | **269 KB** | Heavily tailored to one OLT vendor's quirks; non-Syrotech OLTs get forced through this adapter anyway (`vendors/__init__.py`). |
| `assets/js/common.js` | **2,936** | **132 KB** | Global helper script loaded across pages with session, theme, sidebar, header switcher, and toast logic intertwined. |
| `backend/app/models_network.py` | **2,422** | **120 KB** | Telemetry history, inventory, GIS, IPAM, audit, and downtime tables all mixed into one ORM file without partitioning. |

**Bottom line on code health:** A single 12,443-line HTML file and a 9,093-line Flask route file are textbook symptoms of rapid hackathon/monolith growth without architectural boundaries.

---

## 4. Deep Comparison Against Market NMS Platforms

### A. Feature & Protocol Matrix

| Capability | LibreNMS | Zabbix | PRTG | SmartOLT / OLTManager | NetBox + Prometheus + Grafana | **OrbiNMS** |
|---|---|---|---|---|---|---|
| **Multi-Vendor OLT Auto-Profiles (Huawei, ZTE, VSOL, CDATA, BDCOM, FiberHome)** | Partial (community OS YAML) | Via templates | Limited | **Best-in-class** (CLI + SNMP) | Manual exporters | **Poor** — hardcodes all OLTs to `SyrotechAdapter` |
| **ONU Remote Provisioning (VLAN/Service-Port/Speed/TR-069)** | Read-mostly | Scripted | No | **Full zero-touch CLI/TR-069** | No | **Very Weak** — mostly SNMP/optical read; no SSH CLI engine; RADIUS provisioning is dry-run stub |
| **SNMPv3 AuthPriv (Production Default)** | Yes | Yes | Yes | Depends on vendor | Yes (`snmp_exporter`) | **Partial** — `snmpv3` fields exist (8 refs in backend), but discovery/onboarding heavily assumes v2c |
| **SNMP Traps (Async UDP/162)** | Yes (`snmptrapd`) | Yes | Yes | Vendor-dependent | Alertmanager / snmptrapd | **Missing** (disabled/not implemented) |
| **Syslog Ingestion & Search** | Yes (Graylog/native) | Yes | Yes | No | Loki / Elasticsearch | **Missing** (0 references) |
| **Flow Analysis (NetFlow / sFlow / IPFIX)** | Yes (NfSen) | Limited | **Strong** | No | ElastiFlow / Kentik | **Missing** (0 references) |
| **Dedicated Time-Series Storage (TSDB / RRD)** | RRDtool / InfluxDB | TimescaleDB / History | Native fast DB | Cloud TSDB | Prometheus / VictoriaMetrics | **None** — relational `DeviceMetricHistory`, `InterfaceMetricHistory`, `ONUOpticalMetric` tables |
| **Topology Auto-Discovery (LLDP / CDP / STP / OSPF)** | **Yes (Auto map)** | Topology maps | Maps | PON tree only | LLDP plugins | **Manual** — requires manual GIS junction/route plotting & manual IP links |
| **Root Cause Analysis (Upstream Parent Dependency)** | **Yes** (`device_dependencies`) | **Yes** (Trigger deps) | **Yes** | PON mass-cut alert | Alertmanager inhibit | **Partial** — detects mass ONU cut per PON port, lacks L2/L3 BGP/Switch->OLT->Server parent graph |
| **SLA Reporting & Scheduled PDF Exports** | Yes | **Built-in SLAs** | **Scheduled PDF** | Uptime stats | Grafana Enterprise | **Basic UI logs** — downtime log table without contractual 99.95% SLA business-hours calculators |
| **Config Backup & Git Diffs** | **Oxidized native** | Scripted | Config sensors | **Scheduled CLI backup** | Oxidized + NetBox | **Fake/DB-only** — exports JSON DB metadata, zero running-config SSH pull |
| **Prometheus `/metrics` / OpenTelemetry** | Exporter | Prometheus / Zabbix | API | API | **Native standard** | **Missing** (0 references) |
| **Enterprise SSO (LDAP / SAML / OIDC)** | **Yes** | **Yes** | Active Directory | OAuth / SaaS SSO | **Yes** | **Missing** (0 references; local bcrypt + optional TOTP only) |
| **Offline / Air-Gapped NOC Support** | **100% local assets** | **100% local assets** | **100% local assets** | Cloud SaaS | **100% local assets** | **Broken offline** — all 14 portal HTMLs fetch CSS/JS/Chart.js/Leaflet/Socket.IO from public internet CDNs |

---

## 5. Missing Technical Features (Complete Breakdown)

1. **Time-Series Database & Query Performance**
   - Storing 15–60s optical power, interface counters, CPU/RAM across hundreds of switches and thousands of ONUs inside SQLite/PostgreSQL row-per-sample tables will rapidly bloat IOPS, lock vacuuming, and slow dashboard chart queries. Market NMS tools isolate high-cardinality telemetry into RRDtool, TimescaleDB hypertables, ClickHouse, or VictoriaMetrics with automatic downsampling (`1m -> 5m -> 1h -> 1d` rollups).
2. **Real Multi-Vendor Hardware Discovery & MIB Compiler**
   - Enterprise tools recognize hundreds of `sysObjectID` OIDs automatically via declarative YAML/MIB profiles (`os_detection`). OrbiNMS needs external community/enterprise OLT & router adapters (Huawei MA5600T/MA5800, ZTE C300/C320/C600, BDCOM GP3600/P3310, VSOL, C-Data, Juniper, Cisco IOS-XE/NX-OS, Arista, MikroTik RouterOS API v7/REST).
3. **True MikroTik & Linux Monitoring Transports**
   - `mikrotik-ccr.html` and `servers.html` rely primarily on basic SNMP rather than **MikroTik RouterOS REST/API (ports 8728/8729/443)** for PPPoE active sessions, BGP/OSPF prefixes, queues, Torch live traffic, or **Linux node_exporter / SSH agent telemetry** for disk I/O wait, systemd unit states, SMART health, and Docker/KVM metrics.
4. **Security Hardening Gaps Remaining**
   - **`JWT_COOKIE_CSRF_PROTECT = False`** in `backend/app/config.py`: Because OrbiNMS sets JWT access/refresh cookies on login, leaving cookie CSRF protection disabled leaves browser-cookie sessions exposed if SameSite or origin headers slip.
   - **No Secrets Vault / KMS**: Device SNMP community strings, OLT credentials, and gateway API tokens rely on local app key encryption (`crypto_utils.py`) rather than HashiCorp Vault / OS KMS / key rotation.
   - **No Per-Device / Per-POP Scoped RBAC**: RBAC guards portal actions (`network:read`, `network:write`), not tenant/site/POP isolation (e.g., Field Tech A only sees POP-West ONUs).
   - **No API Key / Machine-to-Machine Token Management**: Automation scripts or billing webhooks (WHMCS/FreeRADIUS/Splynx) cannot authenticate with scoped, revocable API tokens.
5. **Distributed Poller Architecture & High Availability**
   - `scheduler.py` states `Single-instance deployment; _device_locks is process-local`. If `monitor_service.py` crashes or runs across 2 containers behind NAT/VPN POPs, there is zero remote poller registration, zero Redis/Raft coordination, and zero automatic failover.
6. **Alert Hygiene: Flapping Suppression, Maintenance Windows, Escalation Chains**
   - `collector.py` confirms maintenance windows are **not implemented**.
   - Missing alert deduplication correlation across layers (if a core CCR router goes down, downstream switches, OLTs, and 2,000 ONUs shouldn't each blast NOC Telegram groups independently), escalation timers (`P2 -> SMS after 15m -> On-call voice call`), and PagerDuty/Opsgenie/Slack/Webhook integrations.
7. **Deployment, Schema Migrations & Automated Quality Gates**
   - **Zero Alembic Migrations (`0` hits)**: `backend/app/__init__.py` executes 20 ad-hoc `ALTER TABLE` statements during startup. This breaks repeatable rollbacks, CI database checks, and zero-downtime upgrades.
   - **Zero Containerization / CI-CD**: No `Dockerfile`, `docker-compose.yml`, Helm chart, or `.github/workflows` CI pipeline. Deployment relies on a manual shell script + raw `systemd` templates in `deploy/`.
   - **Minimal Test Coverage**: Only **16 pytest tests** total (all SQLite mocked/in-memory), **0 frontend/Playwright E2E tests**, **0 real SNMP simulator integration tests (`snmpsim`)**.

---

## 6. Missing Non-Technical, Product & Commercial Features

Technical features alone do not make an NMS competitive in the market. Here is why IT managers, ISPs, and MSPs reject tools like OrbiNMS at evaluation stage:

1. **Zero Documentation, Onboarding Wizard, or Demo Data**
   - No `README` architecture guide, no OpenAPI/Swagger API spec (`/apidocs`), no hardware compatibility list (HCL), no step-by-step OLT SNMP/CLI setup guide, and no one-click sandbox demo topology for evaluators to test without owning live Syrotech OLTs.
2. **Broken Air-Gapped / Restricted NOC Experience**
   - NOC management VLANs are often firewalled from the public internet. Loading Bootstrap, Icons, Chart.js, Leaflet, and Socket.IO from `cdn.jsdelivr.net` and `unpkg.com` causes unstyled, broken pages inside isolated operator networks.
3. **No Multi-Tenancy / MSP / Franchise Billing Separation**
   - Commercial ISP/MSP platforms (SmartOLT, UISP, Zabbix, SolarWinds) support multi-tenant customer portals, LCO/franchisee read-only optical views, and white-label reporting. OrbiNMS assumes a single flat organization.
4. **No Native ITSM / Ticketing / Billing Sync**
   - OrbiNMS was stripped out of `joitex_IVM`, leaving it isolated: no Jira, ServiceNow, Zendesk, GLPI, Freshdesk, FreeRADIUS/CoA live provisioning (`services_radius.py` is unimplemented), or ISP billing hooks (disconnect suspended subscribers on OLT automatically).
5. **No Compliance, Executive SLA PDFs, or Audit Reporting UI**
   - Enterprise buyers ask for scheduled monthly PDF availability/SLA reports, 95th-percentile bandwidth billing graphs (`95th percentile` for leased lines/peering), and SOC2/ISO-27001 compliant change diffs.
6. **Weak UX Consistency & Accessibility**
   - 14 HTML files have duplicated sidebars and inconsistent header structures (`notifications.html` vs `dashboard.html` vs `olt-details.html`), no keyboard navigation/command palette (`Cmd+K` instant search across ONUs/IPs/MACs), no customizable drag-and-drop NOC dashboards, and raw browser `window.prompt` / `confirm` dialogs in places.
7. **Zero Localization / Internationalization (i18n)**
   - Timezone handling (`now_ist()` hardcoded toward IST) and currency/date defaults reflect a single-region origin rather than UTC-first storage with per-operator locale rendering.

---

## 7. Prioritized Roadmap to Become Market-Competitive

If the goal is to turn OrbiNMS from a brittle internal monolith extract into a credible product, fix in this strict order—**do not add new UI widgets before fixing foundation items 1–4**:

1. **Phase 1 — Honest Architecture & Reliability (Weeks 1–4)**
   - Replace startup `ALTER TABLE` patching with **Alembic** migrations.
   - Package with **Docker + Compose** (API, `monitor_service`, PostgreSQL/TimescaleDB, Redis) and bundle **all JS/CSS/font/map assets locally** (zero public CDN dependency).
   - Enable `JWT_COOKIE_CSRF_PROTECT = True` with proper CSRF header wiring, and add OpenAPI docs + CI (`pytest` + `snmpsim` integration tests).
2. **Phase 2 — Real Network Data & Config Management (Weeks 5–10)**
   - Implement **Maintenance Windows**, **Parent-Child Root Cause Dependency Suppression**, and **Alert Deduplication/Escalation**.
   - Wire `paramiko` / Netmiko to pull real **Switch, Router & OLT running-configs** with Git diffing, plus real **`snmptrapd`/PySNMP UDP 162 trap receiver** and **Syslog collector**.
   - Move metric history out of OLTP tables into **TimescaleDB hypertables** (or Prometheus/VictoriaMetrics) with continuous rollups.
3. **Phase 3 — True Multi-Vendor & ISP Differentiation (Weeks 11–20)**
   - Refactor `vendors/` from a Syrotech-only factory into declarative vendor profiles supporting **Huawei, ZTE, BDCOM, VSOL, C-Data, MikroTik RouterOS API, Cisco/Arista/Juniper**.
   - Wire real **FreeRADIUS (`radclient`/SQL) provisioning & CoA disconnect** and CLI/SNMP zero-touch ONU provisioning.
   - Break up `routes/network.py` (9,093 lines) into domain blueprints and rewrite the 14 inline HTML monoliths (`olt-details.html` 12,443 lines) into a modular component frontend (React/Vue/Svelte or Vite TypeScript modules) with `Cmd+K` global search and multi-tenant RBAC.

---

## 8. Verified Current Baseline (Post-P0 Remediation)

Verified in repository after the latest fixes:
- **Backend Automated Suite (`python -m pytest backend/tests -v`)**: **16 passed, 0 failed** (including admin password preservation across `seed_database()`, enforced TOTP 2FA login flow, `/api/healthz`, honest `/api/network/traps/*` + RADIUS status checks, and `settings.html` delivery).
- **Standalone Monitoring Daemon**: `monitor_service.check_db_connection(monitor_service.app)` verified `True`; `celery_app` resolves against `monitoring.v2.collector.Collector`.
- **Live HTTP Serving**: `/` (`200`), `/api/healthz` (`200`), `/portals/network/dashboard.html` (`200`), `/portals/network/settings.html` (`200`), `/api/network/noc/summary` (`401` unauthenticated).
