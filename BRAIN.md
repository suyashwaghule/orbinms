# OrbiNMS - Persistent Project Brain & Architecture Memory

**Last Updated:** 2026-12-20  
**Production Domain:** `https://orbi.shyamsundarwaghule.online`  
**VPS Host:** `joitex@103.153.167.202` (`Ubuntu 24.04.4 LTS`, `/var/www/orbinms`)  
**GitHub Repository:** `https://github.com/suyashwaghule/orbinms.git` (`main`)

---

## 1. Platform Identity & Origin
- **OrbiNMS** is a standalone multi-vendor Network Management System extracted from `joitex_IVM` (`1ebc4c9`) and hardened for multi-device SNMP RO/RW monitoring, auto-discovery, L2/L3 topology mapping, GPON/EPON OLT telemetry, alerting, and PWA support.
- **Branding & Theme:** Default **Obsidian Protocol Dark Theme** (`#05070e` void canvas with subtle blueprint grid, `#0a0c16` technical panels, `#070811` nested/table surfaces, `#1f1a38` hairline borders, light toggleable) paired with **Orbital Violet** (`#7F03E5` logo violet / `#8304F3` / `#6904CA` / `#A855F7`, SVG badge `#6D28D9`) brand system and strict semantic alert/status separation (Emerald `#10B981`, Amber `#F59E0B`, Red `#EF4444`, Info `#0284C7`) across `index.html`, `assets/css/tokens.css`, `portals/css/tokens.css`, `assets/css/style.css`, `assets/css/dashboard.css`, `assets/css/login.css`, `assets/css/interactive-bg.css`, `assets/css/notification-policy.css`, `assets/css/orbi-assistant.css`, `assets/js/common.js`, `assets/js/login.js`, `assets/js/portal-selection.js`, `assets/js/modules/olt-telemetry-charts.js`, and all `portals/` HTML pages, using custom OrbiNMS logo/icon assets (`assets/images/orbinms-logo.png`, `assets/images/orbinms-icon.png`, `favicon_io/*`) and the 3D **Orbi** login & floating co-pilot mascot (`assets/js/modules/orbi-mascot-3d.js`).

---

## 2. Core Runtime Architecture

| Layer | Technology / Path | Notes |
| :--- | :--- | :--- |
| Web API & WebSocket Server | Flask + Flask-SocketIO (`backend/run.py`, `backend/app/__init__.py`) | Served on `127.0.0.1:5004` via Gunicorn (`--workers 1`, `GeventWebSocketWorker`) |
| Monitoring Daemon | `backend/monitor_service.py` (`orbinms-monitor.service`) | Runs scheduler, SNMP polling, trap receiver, syslog independently of API process |
| Production DB | PostgreSQL (`orbinms` DB, `orbinms_user`) | Co-exists on VPS without touching `joitex_ivm`, `examhub`, `ratadgaon_gp` |
| Dev / CI DB | SQLite (`backend/networkeye.db`) | Used for local runs and `.github/workflows/ci.yml` |
| Reverse Proxy | Nginx (`/etc/nginx/sites-available/orbinms`) | SSL via Let's Encrypt for `orbi.shyamsundarwaghule.online` -> `127.0.0.1:5004` |
| Container Stack (Alt) | `docker-compose.yml` | `timescale/timescaledb:latest-pg16`, `redis:7-alpine`, `api`, `monitor` |

---

## 3. Database Schema & Alembic Chain (`backend/migrations/versions/`)

Head revision chain (oldest -> newest):
1. `a0b29cc03e86` (`a0b29cc03e86_initial_schema.py`) — Core tables (`network_devices`, `olt_credentials`, `olt_alarms`, `olt_events`, `olt_downtime_logs`, auth/users, IPAM, notifications)
2. `b1d4e8f2a901` (`b1d4e8f2a901_phase2_ops_and_timescaledb.py`) — Ops tables, suppression/escalation, config changes (`51995e5` fixed PG boolean defaults)
3. `c4e91f3b7208` (`c4e91f3b7208_phase3_multitenant_rbac.py`) — Multi-tenant & RBAC schema
4. `d7f3a2c19e04` (`d7f3a2c19e04_phase4_enterprise_ecosystem.py`) — Enterprise locale/timezone, webhooks, API tokens, integrations
5. `e9a1c4b28f10` (`e9a1c4b28f10_auto_discovery_and_topology.py`) — Auto-discovery credentials, scopes, jobs, discovered devices, interfaces, links
6. `f1a2b3c4d5e6` (`f1a2b3c4d5e6_phase1_rw_creds_and_device_audit.py`) — `network_devices.device_category`, `network_devices.snmp_rw_community`, `olt_credentials.rw_community`, `device_write_audit_logs`
7. `a2b4c6d8e0f2` (`a2b4c6d8e0f2_pon_onu_telemetry_graphs.py`) — ONU traffic telemetry (`rx_peak_mbps`, `tx_peak_mbps`, `rx_pps`, `tx_pps`, `rx_peak_pps`, `tx_peak_pps`, `rx_packets`, `tx_packets`), `onu_optical_metrics.bias_current`, `onu_traffic_metrics`, and `olt_pon_perf_metrics`
8. `b3c5d7e9f1a2` (`b3c5d7e9f1a2_orbi_interaction_logs.py`) — `orbi_interaction_logs` (`OrbiInteractionLog` Q&A history, intent/confidence, operator feedback, `resolved_by_orbi` boolean)
9. `c4d6e8f0a2b3` (`c4d6e8f0a2b3_mobile_push_tokens.py`) — `mobile_push_tokens` (`MobilePushToken` Android/iOS/Web FCM registration, severity filter, active status)
10. `d5e7f9a1b3c4` (`d5e7f9a1b3c4_mobile_pairing_and_devices.py`) — `mobile_pairing_codes` (`MobilePairingCode` one-time SHA-256 hashed QR/text activation codes) and `mobile_paired_devices` (`MobilePairedDevice` never-expiring revocable persistent device refresh token sessions)

---

## 4. Major Functional Subsystems

### Backend Modules
- **Core Routes (`backend/app/routes/`):** `admin.py`, `auth.py` (login + rotating `refresh_token` + TOTP), `auth_utils.py`, `mobile.py` (`/api/mobile/bootstrap`, `/analytics/home`, `/onus/<id>/summary`, `/download` serving `downloads/orbinms-latest.apk`, `/app-info` with `download_qr_svg`, `/pairing/{create,status/<id>,exchange}` returning pure-SVG `qr_svg` + `qr_payload` + `ORBI-XXXX-XXXX` code, `/auth/{refresh,logout}`, `/devices/paired`, `/devices/paired/<id>/revoke`, `/devices/<id>`, `/olts/<id>/overview`, `/search`, `/push/*`, `/alerts`, `/alerts/<id>/ack`, `/devices` + FCM HTTP v1 in `services_notification.py`), `network.py`, `notifications.py`, with CORS mobile origins (`ALLOWED_ORIGINS`), `SameSite=Lax`, `ProxyFix`, Redis-ready `RATELIMIT_STORAGE_URI`, and per-JWT-user `_rate_limit_key()` in `backend/app/__init__.py` & `config.py`, plus single-flight `401 -> /api/auth/refresh -> retry` in `assets/js/auth.js` and `assets/js/components/api-client.js`
- **Network Domain Blueprints (`backend/app/routes/network_domains/`):**
  - `category_devices.py` — Unified category endpoints (Switches, Routers, Firewalls, Wireless, Power/UPS, Servers)
  - `mib_ops.py` — MIB browser, OID lookup, SNMP GET/SET read-write operations with `device_write_audit_logs`
  - `ops.py` — Operational tools
  - `assistant.py` — Orbi assistant endpoints (`/api/network/orbi/ask`, `/api/network/orbi/context-summary`, `/api/network/orbi/actions/execute`, `/api/network/orbi/feedback`, `/api/network/orbi/feedback/stats`, `/api/network/orbi/ai-config`, `/api/network/orbi/ai-tools`, `/api/network/orbi/ml/retrain`)
- **Orbi Predefined & ML/LLM Assistant (`backend/app/modules/orbi_assistant/`):**
  - `intent_engine.py` (NLU entity extraction & intent scoring), `analytics.py` (7-day rolling mean/std/P95/Z-score baselines & linear-regression optical drift slope), `playbooks.py` (stateful `snmp_unreachable`, `pon_mass_los`, `high_latency`, and `onu_auth_fail` troubleshooting wizards), `advisors.py` (IPAM overlap/duplicate/free-IP advisor, Auto-Discovery missed-SNMP advisor, LeasedLine & SyntheticProbe TLS advisor), `actions.py` (confirmation-gated, RBAC & `DeviceWriteAuditLog`-enforced operational actions), `ml_engine.py` (`IsolationForest` multi-metric anomaly detection, calibrated ONU optical failure risk + `LogisticRegression` training, periodic 15m `monitor_service.py` refresh), `llm_router.py` (credential sanitizer, OpenAI/Gemini-compatible tool schemas, encrypted `SystemSetting` config, deterministic fallback), and `diagnostics.py` (tenant-scoped live device/OLT/ONU health, root-cause correlation, vendor setup CLI, MIB lookup, proactive context summaries)
- **Auto-Discovery (`backend/app/modules/auto_discovery/`):**
  - Scanners & protocols: `ip_scanner.py`, `icmp_scanner.py`, `snmp_discovery.py`, `arp_discovery.py`, `bridge_mib_discovery.py`, `cdp_discovery.py`, `lldp_discovery.py`
  - Pipeline: `vendor_detector.py`, `device_identifier.py`, `device_synchronizer.py`, `topology_builder.py`, `discovery_controller.py`, `discovery_scheduler.py`, `discovery_tasks.py`
- **Monitoring Engine V2 (`backend/app/monitoring/v2/`):**
  - Core: `collector.py`, `classifier.py`, `scheduler.py`, `snmp_client.py`, `trap_receiver.py`, `mib_catalog.py`, `onu_provisioning.py`, `olt_ssh_provisioning.py`
  - Drivers (`vendors/`): `base.py`, `generic.py`, `syrotech.py`, `switch.py`, `switch_fingerprint.py`, `router.py`, `firewall.py`, `power.py`, `server.py`, `wireless.py`

### Frontend Category Portals (`portals/network/`)
- Category pages: `olt-details.html`, `onu-operations.html`, `switches.html`, `routers.html`, `mikrotik-ccr.html`, `firewalls.html`, `wireless.html`, `power-ups.html`, `servers.html`
- Discovery & Topology: `auto-discovery.html` (interactive 3D isometric wireframe hardware topology + sequence view & Cytoscape fallback via `assets/js/modules/isometric-topology.js` and `/api/auto-discovery/topology?include_monitored=true`), `gis-map.html`
- Operations & Admin: `dashboard.html`, `alerts.html`, `downtime.html`, `ip-management.html`, `leased-lines.html`, `services.html`, `workbench.html`, `mobile-app.html` (APK download link sharing, server-side SVG QR + random code activation, paired device management), `notifications.html`, `settings.html`
- Dedicated Mobile App SPA v3: `portals/mobile/index.html`, `assets/css/mobile/{tokens,base,components}.css`, `assets/js/mobile/core/{store,api,ui,charts,router,auth}.js`, `assets/js/mobile/screens/{home,devices,olt,infra,network-tools,ops}.js`, `assets/js/mobile/app.js` (bento card design system, subtle `#f3f4f7` Light / `#0b0d12` Dark themes, inline SVG sparklines, radial mini-gauges, optical signal meter, full ONU optical/laser/traffic/GB/downtime graphs, Per-PON & device rollup charts, alert severity donut & 24h spikes, IPAM donut & status pill grid, **native `@capacitor-mlkit/barcode-scanning` QR + code pairing** for activation/login only, persistent never-logged-out sessions until explicit Log Out or web revoke, zero desktop web-view links)
- Shared modular JS & PWA: `site.webmanifest`, `manifest.json`, `service-worker.js` (`orbinms-v23` precaching all Mobile App v3.2 modules and vendored Leaflet; Phase 15 route-level `AbortController`, automatic Chart.js teardown, shaped skeletons, `:focus-visible`, `prefers-reduced-motion`), auto-injected universal per-column filter & minimal UI tools (`assets/js/components/table-tools.js`, `assets/css/table-tools.css` — inline column filters, numeric operators, smart dropdowns, `Columns` visibility popover with `Essential`/`All` presets, default-hidden non-essential columns for OLT & wide portal tables, and full-dataset `OrbiOnuColumnFilterHook` on `onuMainTable`), mobile bottom navigation (`#orbiMobileBottomNav`), SocketIO `ORBINMS_API_BASE`, auto-injected Phase M1 helpers (`assets/js/mobile/mobile-cards.js` table-to-card transformer & `OrbiMobileSheet`, `assets/js/mobile/pull-to-refresh.js`), Phase M2/M3/M4 Capacitor Android shell (`mobile/`, `assets/js/mobile/capacitor-bridge.js`, `online.shyamsundarwaghule.orbinms`, FCM push + biometric lock + ML Kit QR pairing scan via `window.OrbiQrScanner` + GIS GPS pin, R8/ProGuard shrinking, externalized keystore release signing & `mobile/scripts/build-android.mjs`, `downloads/orbinms-latest.apk` `28.56 MB`) & touch/safe-area styling in `assets/js/common.js`, `assets/css/tokens.css`, `portals/css/tokens.css`, `assets/css/dashboard.css`, plus `assets/js/modules/category-devices.js`, `routers.js`, `workbench.js`, `olt-telemetry-charts.js`, `device-guide.js`, `isometric-topology.js`, `orbi-mascot-3d.js`, and `orbi-assistant.js` (auto-injected across portals via `assets/js/common.js`, mobile DPR throttling + `visibilitychange` WebGL pause, and 3D preview `portals/network/mascot-preview.html`)

### Vendor MIB Library (`mibs/`)
- Structured vendor MIBs under `mibs/vendors/`, standard RFC MIBs under `mibs/_standards/`, and catalog metadata under `mibs/_catalog/`.
- Documentation: [mibs/README.md](mibs/README.md), [mibs/VENDOR_MATRIX.md](mibs/VENDOR_MATRIX.md), [mibs/MIB_OID_ANALYSIS_REPORT.md](mibs/MIB_OID_ANALYSIS_REPORT.md).

---

## 5. Test Suite (`backend/tests/`)
- `test_auth_and_admin.py`
- `test_auto_discovery.py`
- `test_mikrotik_mib.py`
- `test_monitoring_v2.py`
- `test_network_crud_ipam_gis.py`
- `test_phase1_security_and_migrations.py`, `test_phase1_mib_catalog_and_rw.py`
- `test_phase2_ops_and_collectors.py`, `test_phase2_switches_and_routers.py`
- `test_phase3_vendors_radius_rbac.py`, `test_phase3_category_devices.py`
- `test_phase4_enterprise_ecosystem.py`, `test_phase4_discovery_servers_and_olt_rw.py`
- `test_phase5_e2e_scheduler_and_pwa.py`
- `test_pon_onu_telemetry_graphs.py`
- `test_olt_ssh_provisioning.py`
- `test_orbi_assistant.py`
- `test_mobile_api.py`
- `test_snmpsim_integration.py`
