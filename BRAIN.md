# OrbiNMS - Persistent Project Brain & Architecture Memory

**Last Updated:** 2026-12-28  
**Production Domain:** `https://orbi.shyamsundarwaghule.online`  
**VPS Host:** `joitex@103.153.167.202` (`Ubuntu 24.04.4 LTS`, `/var/www/orbinms`)  
**GitHub Repository:** `https://github.com/suyashwaghule/orbinms.git` (`main`)

---

## 1. Platform Identity & Origin
- **OrbiNMS** is a standalone multi-vendor Network Management System extracted from `joitex_IVM` (`1ebc4c9`) and hardened for multi-device SNMP RO/RW monitoring, auto-discovery, L2/L3 topology mapping, GPON/EPON OLT telemetry, alerting, and PWA support.
- **Branding & Theme:** Default **Light Theme** (`#faf8ff` canvas, `#ffffff` surfaces, dark toggleable **Obsidian Protocol Dark Theme**: `#05070e` void canvas with subtle blueprint grid, `#0a0c16` technical panels, `#070811` nested/table surfaces, `#1f1a38` hairline borders) paired with **Orbital Violet** (`#7F03E5` logo violet / `#8304F3` / `#6904CA` / `#A855F7`, SVG badge `#6D28D9`) brand system and strict semantic alert/status separation (Emerald `#10B981`, Amber `#F59E0B`, Red `#EF4444`, Info `#0284C7`) across `index.html`, `assets/css/tokens.css`, `portals/css/tokens.css`, `assets/css/style.css`, `assets/css/dashboard.css`, `assets/css/login.css`, `assets/css/interactive-bg.css`, `assets/css/notification-policy.css`, `assets/css/orbi-assistant.css`, `assets/js/common.js`, `assets/js/login.js`, `assets/js/portal-selection.js`, `assets/js/modules/olt-telemetry-charts.js`, and all `portals/` HTML pages, using custom OrbiNMS logo/icon assets (`assets/images/orbinms-logo.png`, `assets/images/orbinms-icon.png`, `favicon_io/*`) and the 3D **Orbi** login & floating co-pilot mascot (`assets/js/modules/orbi-mascot-3d.js`).

---

## 2. Core Runtime Architecture

| Layer | Technology / Path | Notes |
| :--- | :--- | :--- |
| Web API & WebSocket Server | Flask + Flask-SocketIO (`backend/run.py`, `backend/app/__init__.py`) | Served on `127.0.0.1:5004` via Gunicorn (`--workers 1`, `GeventWebSocketWorker`) |
| Monitoring Daemon | `backend/monitor_service.py` (`orbinms-monitor.service`) | Runs scheduler, SNMP polling, trap receiver, syslog independently of API process (`discovery_scheduler` disabled by default; opt-in via `ENABLE_DISCOVERY_SCHEDULER=true`) |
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
11. `e6f8a0b2c4d6` (`e6f8a0b2c4d6_mobile_push_quiet_hours_and_audit_reason.py`) — adds `quiet_hours_enabled` (`sa.false()`), `quiet_hours_start`, `quiet_hours_end` to `mobile_push_tokens` and optional `reason` to `device_write_audit_logs`
12. `f7a9b1c3d5e7` (`f7a9b1c3d5e7_orbi_phase1_telemetry_columns.py`) — adds nullable `client`, `data_scope`, `analyzer_used`, and `latency_ms` to `orbi_interaction_logs`
13. `a8c2e4f6b0d1` (`a8c2e4f6b0d1_olt_snmp_walk_submissions.py`) — creates `olt_snmp_walk_submissions` with `uq_olt_snmp_walk_once` (`olt_id` unique constraint) for one-time per-OLT ISP walk onboarding captures
14. `b9d3f5a7c1e2` (`b9d3f5a7c1e2_saas_tenants_and_activation_codes.py`) — creates `isp_tenants` (`IspTenant` subscription & quota registry), `user_activation_codes` (`UserActivationCode` SHA-256 hashed one-time activation codes), and `command_center_audit_logs` (`CommandCenterAuditLog`) using PostgreSQL-safe `sa.false()` defaults
15. `c1e5a9b3d7f4` (`c1e5a9b3d7f4_credential_profile_rw_and_ssh.py`) — adds encrypted `rw_community`, `ssh_port`, `ssh_username`, encrypted `ssh_password`, and `default_monitoring_mode` to `discovery_credentials` (`DiscoveryCredential`) for reusable multi-category credential profiles
16. `d2f6b8c4e9a1` (`d2f6b8c4e9a1_onboarding_telemetry_and_feedback.py`) — creates `onboarding_friction_events` (`OnboardingFrictionEvent`) for anonymized preflight failures, wizard funnel, sandbox adoption, tour completions, and docs helpfulness votes
17. `e3a7c9d1b5f2` (`e3a7c9d1b5f2_tenant_isolation_and_reset_tokens.py`) — creates `password_reset_tokens` (`PasswordResetToken`), adds `tenant_id` columns + indexes to `ip_sub_pools`, `ip_allocations`, `network_incidents`, `leased_lines`, `fiber_junctions`, and `fiber_routes`, and replaces `uq_network_device_endpoint` with tenant+active partial unique index `uq_netdev_active_tenant_endpoint`

---

## 4. Major Functional Subsystems

### Backend Modules
- **Core Routes (`backend/app/__init__.py` & `backend/app/routes/`):** Root Flask app (`backend/app/__init__.py`) serves `/robots.txt`, `/llms.txt`, `/.well-known/ard.json` (ARD v1.0 discovery manifest), `404` JSON responses for missing `.well-known/*` / `.txt` / `.json` / `.xml` / `.map` paths, strict allowlisted root PWA files in `serve_page` (blocking `/backend/*`, dotfiles, and repo internals), stdlib `gzip` compression (`>=512` bytes on compressible text/HTML/CSS/JS/JSON/SVG/manifest responses), fail-closed `verify_token_active_user` and `enforce_saas_tenant_privacy()` (`before_request` guard blocking `super_admin` from `/api/network/*`, `/api/auto-discovery/*`, `/api/notifications/*`, `/api/mobile/*`, `/api/admin/*` and enforcing `IspTenant.is_subscription_active()`), `/api/healthz` reading `PollerNode` heartbeats when the monitor runs externally, and `/metrics` guarded by loopback / `METRICS_TOKEN` / admin JWT. `NetworkDevice.to_dict()` (`models_network.py`) exposes non-secret `monitoring_profile`, `monitoring_mode`, `monitoring_method_label`, `access_level`, `access_level_label`, `is_read_only`, and `has_ssh_password` flags. Blueprint routes: `admin.py` (tenant-scoped `/api/admin/users`, global settings/roles/backups guarded against tenant-scoped admins), `auth.py` (login + `super_admin` -> `/portals/command-center/index.html` redirect + `POST /api/auth/activate-account` + persistent `PasswordResetToken` + tenant-bound `/register` + rotating `refresh_token` + TOTP), `auth_utils.py` (`is_super_admin`, `super_admin_required`, `is_tenant_subscription_active`, strict `is_global_tenant_user`), `command_center.py` (`/api/command-center/*`), `docs.py` (`/api/docs/*`), `mobile.py` (`/api/mobile/*`), `network.py`, `notifications.py`, with CORS mobile origins (`ALLOWED_ORIGINS`), `SameSite=Lax`, `ProxyFix`, Redis-backed `SocketIO` `message_queue` + `RATELIMIT_STORAGE_URI` when configured, `MultiFernet` credential key rotation (`crypto_utils.py`), and per-JWT-user `_rate_limit_key()` in `backend/app/__init__.py` & `config.py`.
- **Network Domain Blueprints (`backend/app/routes/network_domains/`):**
  - `category_devices.py` — Unified category endpoints (Switches, Routers, Firewalls, Wireless, Power/UPS, Servers)
  - `leased_lines.py` & `services.py` — Extracted tenant-scoped Enterprise Leased Lines and External Transit/Cloud Services blueprints guarded by `register_network_tenant_guard()` (`common.py`)
  - `ipam.py`, `gis.py`, `ops.py`, `enterprise.py` — Tenant-isolated IPAM, GIS fiber plant, and Phase 2/3 operations routes
  - `mib_ops.py` — MIB browser, OID lookup, SNMP GET/SET read-write operations with `device_write_audit_logs`, and one-time per-OLT unlimited `GETBULK` SNMP walk capture/upload stored as compressed `.txt.gz` on disk (`backend/app/utils/walk_storage.py`, 50 MB safety ceiling, `1.3.6.1.4.1` unknown-vendor fallback, background `capturing` -> `submitted` flow via `/api/network/olts/<id>/snmp-walk-submit`, `/snmp-walk-submission`, `/snmp-walk-submissions`)
  - `ops.py` — Operational tools
  - `guided_setup.py` — Unified 5-step Guided Device Setup Wizard (`POST /api/network/guided-devices`), live ICMP/SNMP/RW/SSH preflight diagnostics (`POST /api/network/preflight-probe`), tenant-scoped Credential Vault profiles (`/api/network/credential-profiles`), Dashboard Onboarding Checklist (`GET /api/network/onboarding-status`), and anonymized onboarding telemetry (`POST /api/network/onboarding-telemetry`) paired with `assets/js/modules/{guided-device-wizard,dashboard-onboarding,command-palette}.js` and `assets/css/{guided-wizard,command-palette}.css`
  - `assistant.py` — Orbi assistant endpoints (`/api/network/orbi/ask`, `/api/network/orbi/context-summary`, `/api/network/orbi/actions/execute`, `/api/network/orbi/feedback`, `/api/network/orbi/feedback/stats`, `/api/network/orbi/ai-config`, `/api/network/orbi/ai-tools`, `/api/network/orbi/ml/retrain`)
- **Orbi Predefined & ML/LLM Assistant (`backend/app/modules/orbi_assistant/`):**
  - `intent_engine.py` (NLU entity extraction, `timeline` + 11 Phase 2 on-demand intents + 7 Phase 3 KB/calculator/report/compare intents), `time_parser.py` (minute-precision relative & clock-range parser in IST/tenant TZ + `session_state` window reuse), `timeline.py` (unified minute-by-minute correlator across metrics, events, downtimes, MAC offline logs, incidents, traps, syslog, config snapshots, maintenance, audits, and notifications + freshness/poller checks + mobile=20/web=50 cursor pagination), `analyzers/` (`l2_and_config.py`, `fiber_and_discovery.py`, `platform_and_ops.py` — read-only, tenant-scoped, secret-redacted allow-list analyzers covering all 59 OrbiNMS models with strict `mobile_on_demand` disclosure gating), `kb/` + `knowledge_base.py` (offline SQLite FTS5 grass-roots runbooks with BM25 fallback & adaptive audience depth), `calculators.py` (Optical Link Budget, CIDR/Subnet, and Downtime SLA % calculators), `reports.py` (Compare mode, Shift Handover briefing, and Incident Post-Mortem draft), `analytics.py` (7-day rolling mean/std/P95/Z-score baselines & linear-regression optical drift slope), `playbooks.py` (10 stateful troubleshooting wizards: `snmp_unreachable`, `pon_mass_los`, `high_latency`, `onu_auth_fail`, `mac_flap_loop`, `onu_slow_speed`, `fiber_cut_locator`, `alert_not_received`, `config_rollback_check`, `poller_stale_data`), `advisors.py`, `actions.py`, `ml_engine.py`, `llm_router.py` (dormant pluggable hook), and `diagnostics.py`
- **Auto-Discovery (`backend/app/modules/auto_discovery/`):**
  - Scanners & protocols: `ip_scanner.py`, `icmp_scanner.py`, `snmp_discovery.py`, `arp_discovery.py`, `bridge_mib_discovery.py`, `cdp_discovery.py`, `lldp_discovery.py`
  - Pipeline & Lifecycle: `vendor_detector.py`, `device_identifier.py`, `device_synchronizer.py` (`import_discovered_device` with typed `device_config` + SNMP/CLI credentials, and `unmonitor_discovered_device` FK-safe removal resetting `DiscoveredDevice` to `NEW`), `topology_builder.py`, `discovery_controller.py`, `discovery_scheduler.py`, `discovery_tasks.py`, `routes.py` (`/api/auto-discovery/devices/<id>/import`, `/unmonitor`, `DELETE /monitor`)
- **Monitoring Engine V2 (`backend/app/monitoring/v2/`):**
  - Core: `collector.py`, `classifier.py`, `scheduler.py`, `snmp_client.py`, `trap_receiver.py`, `mib_catalog.py`, `onu_provisioning.py`, `olt_ssh_provisioning.py`
  - Drivers (`vendors/`): `base.py`, `generic.py`, `syrotech.py` (handles SyROtech and V-SOL `37950` GPON/EPON chassis including `V1600G0`), `profiles.py` (14 OLT vendors with `verified`/`beta` `support_tier` metadata + RFC device profiles), `profile_adapter.py`, `switch.py`, `switch_fingerprint.py`, `router.py`, `firewall.py`, `power.py`, `server.py`, `wireless.py`

### Frontend Category Portals (`portals/network/`)
- Category pages: `olt-details.html`, `onu-operations.html`, `switches.html`, `routers.html`, `mikrotik-ccr.html`, `firewalls.html`, `wireless.html`, `power-ups.html`, `servers.html`
- Discovery & Topology: `auto-discovery.html` (interactive 3D isometric wireframe hardware topology + sequence view & Cytoscape fallback via `assets/js/modules/isometric-topology.js` and `/api/auto-discovery/topology?include_monitored=true`), `gis-map.html`
- Operations & Admin: `dashboard.html` (minimal 3-row soft-violet NOC dashboard with compact Onboarding Progress pill bar, 4 minimal KPI tiles, Chart.js mixed stacked-bar + spline 24h Telemetry chart with `All | Crit | Warn` pills, Chart.js semi-doughnut Fleet Health arc paired with horizontal category progress bars, `OLT -> PON -> ONU` micro-pipeline + OLT list, Chart.js `ONU | Optics` rounded doughnut, and unified tabbed `Alarms | Events` feed), `alerts.html`, `downtime.html`, `ip-management.html`, `leased-lines.html`, `services.html`, and unified `admin-hub.html` (full-viewport two-pane **Admin & Settings** workspace inside the scrollable **System** group, organizing all 21 sub-modules from `settings.html`, `notifications.html`, `workbench.html`, and `mobile-app.html` into 5 searchable categories with hidden inner `.nav-tabs`, live theme sync, `2FA` shortcut, RBAC filtering, and legacy URL auto-redirect + `?standalone=1` escape hatch)
- Dedicated Mobile Client: **Flutter (Dart) app (`mobile_flutter/`, `4.0.0+1`)** — **ALL 16 phases (0-15) COMPLETE** per [FLUTTER_MIGRATION_PLAN.md](FLUTTER_MIGRATION_PLAN.md). Includes core infrastructure, Design System v4 (4 AA-verified themes, offline Inter + JetBrains Mono), Native Hardware & Security Layer (BiometricGuard, FLAG_SECURE, PushService, QR, GPS, WakeLock, DiagnosticsLog), Auth/QR Activation/Universal Search, CustomPainter Chart & Optical Engine, **Pulse** (Tab 1), **Network Fleet & Leased Lines** (Tab 2), **Alerts & Downtime Logs** (Tab 3), **Flagship OLT Detail & ONU Detail + Live 3s Splice Mode**, **Category-Specific Device Details** (Switch faceplate, UPS, Router/MikroTik, Firewall, Wireless, Server, biometric RW audit flow), **Clustered GIS Fiber Map** (Tab 4), **Tools Suite** (Tab 5: IPAM, Discovery, Services, Notifications, 5-tab Ops Workbench, full-screen Orbi AI Assistant), and **Settings/Diagnostics/Paired Devices/Semver Update Checker** (`lib/features/settings/`). CI Flutter job wired in `.github/workflows/ci.yml`. Signed split-ABI release APKs verified (`arm64-v8a` `28.53 MB`, `armeabi-v7a` `24.94 MB`). Backend `/api/mobile/*` and PostgreSQL/SQLite schema remain 100% preserved.
- Shared modular JS & PWA: `site.webmanifest`, `manifest.json`, `service-worker.js` (`orbinms-v77`, caching extracted `assets/js/pages/{olt-details,gis-map,ip-management,onu-operations}.js` and `assets/js/modules/device-subnav.js`), workspace-local Left Side Nav Bar & isolated single-panel pages (`.orbi-local-workspace` / `.orbi-local-rail` in `assets/css/olt-shared.css`) across `portals/network/onu-operations.html` (`Window 0`–`Window 9` as 10 isolated `?section=` pages) and `portals/network/olt-tools.html` (5 isolated pages: `alarms`, `downtime`, `walk`, `rw`, `ssh`) with reference gallery `portals/network/olt-pages-demos.html`, GPU-composited Skeleton UI (`window.OrbiSkeleton` + `.orbi-skel*` shimmer + `.orbi-shell-skeleton` workspace overlay + `.admin-hub-loading` skeleton) across initial loads, shell page transitions, and manual refreshes, persistent zero-reload Network App Shell (`portals/network/shell.html` keeping sidebar, Orbi 3D mascot, and Quick Portal switcher mounted across `?shell=1` page swaps with `history.pushState` URL sync), unified **Two-Tier Context Header + Split-Action Rail** device sub-navbars (`assets/css/orbi-theme.css` `.orbi-ctx-subnav` across `assets/js/modules/olt-subnav.js`, `assets/js/modules/module-subnav.js`, and `assets/js/modules/device-subnav.js` covering all 9 infrastructure categories + IPAM/Discovery/GIS with `All Apps > Category > Active Device (IP)` breadcrumbs, live reachability/latency + RW/RO lock badges, workflow tabs left, and `Poll Now` / Write / Guide actions right, plus 10-concept interactive reference at `portals/network/subnav-demos.html`), grouped collapsible Network sidebar (`Overview`, `Infrastructure`, `Network Tools`, `System` persisted in `localStorage` `orbi_nav_groups_v1` in `assets/js/common.js` with canonical CSS in `assets/css/dashboard.css`), unified soft-violet theme stylesheet (`assets/css/orbi-theme.css` linked across all `portals/network/*.html` pages matching `dashboard.html` with standardized single-header/single-search/toolbar layouts), domain-aware 3-layer in-column table filter & sort system (`window.ColumnFilter` v2.0.0: `ip`, `mac`, `optical`, `bandwidth`, `size`, `percent`, `temp`, `latency`, `duration`, `http`, `vlan`, `boolean`, `enum`, `number`, `date`, `compound` across `assets/css/column-filter.css`, `assets/js/components/column-filter.js`, `assets/js/components/column-filter-configs/{network-fleet,operations,admin-workbench}.js`, `assets/js/components/column-filter-registry.js` covering 80 configured tables), auto-injected universal per-column filter & minimal UI tools (`assets/js/components/table-tools.js`, `assets/css/table-tools.css`), mobile bottom navigation (`#orbiMobileBottomNav`), SocketIO `ORBINMS_API_BASE`, and touch/safe-area styling in `assets/js/common.js`, `assets/css/tokens.css`, `portals/css/tokens.css`, `assets/css/dashboard.css`, plus `assets/js/modules/category-devices.js`, `routers.js`, `workbench.js`, `olt-telemetry-charts.js`, `device-guide.js`, `isometric-topology.js`, `orbi-mascot-3d.js`, and `orbi-assistant.js` (auto-injected across portals via `assets/js/common.js`, mobile DPR throttling + `visibilitychange` WebGL pause, and 3D preview `portals/network/mascot-preview.html`). All desktop HTML pages declare `data-theme="light" data-bs-theme="light"` on `<html>` with a synchronous pre-paint `<head>` script (`orbinms_light_default_v1` one-time migration + `orbi-theme-preload` transition guard + `color-scheme` + `#f4f2fc` / `#070912` canvas background) so light mode is default and dark mode stays consistent with zero inversion flash across page transitions.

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
- `test_olt_vendor_badges_and_walk_submission.py`
- `test_command_center_and_multitenant_saas.py`
- `test_guided_setup_and_credentials.py`
- `test_docs_portal_and_kb_sync.py`
- `test_onboarding_sandbox_and_funnel.py`
- `test_olt_ssh_provisioning.py`
- `test_orbi_assistant.py`, `test_orbi_eval_suite.py`
- `test_mobile_api.py`
- `test_snmpsim_integration.py`
- `test_system_audit_hardening.py`
