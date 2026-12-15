# OrbiNMS Changelog

All notable repository milestones on `main` (`https://github.com/suyashwaghule/orbinms.git`).

---

## [Unreleased] - 2026-12-15
### Added
- Built **Orbi**, OrbiNMS's 3D floating assistant mascot and Phase 1-5 predefined diagnostic, ML, and pluggable LLM engine (zero external CDNs, zero emojis, $0 offline):
  - **3D Robot Mascot (`assets/js/modules/orbi-mascot-3d.js`, `portals/network/mascot-preview.html`):** Procedural Three.js r128 glossy pearl-white robot in exact OrbiNMS logo purple (`#7F03E5` / `#6904CA` calibrated with `convertSRGBToLinear` + `THREE.NoToneMapping`), softly blended head antenna, large expressive situational eyes/smile on a conformal curved circular visor, curvy-tip single-piece arms, chest pulse shield, and 2D SVG fallback.
  - **Global Floating Button, Resizable Popup & Pop-Out Page Mascot (`assets/js/modules/orbi-assistant.js`, `assets/css/orbi-assistant.css`, auto-injected by `assets/js/common.js`):** Floating draggable Orbi launcher button on every portal page opening a mouse-resizable compact `340x430` theme-aware popup (left-edge, top-edge, and top-left corner resize with persisted dimensions) while 3D Orbi pops out directly onto the page (`orbi-page-stage`), waves with a special-typography greeting (`Orbi - Need a hand?`), and tucks behind the left edge of the chat window (`is-tucked`), featuring live 3D expressions, page-context starter chips, diagnostic metric cards, copyable vendor CLI blocks, inline confirmation prompts, and feedback controls.
  - **Backend Expert, ML & Pluggable LLM Engine (`backend/app/modules/orbi_assistant/`, `backend/app/routes/network_domains/assistant.py`, `backend/monitor_service.py`, migration `b3c5d7e9f1a2_orbi_interaction_logs.py`):** Registered `/api/network/orbi/*` (`ask`, `context-summary`, `actions/execute`, `feedback`, `feedback/stats`, `ai-config`, `ai-tools`, `ml/retrain`) with Phase 1 entity/intent NLU, multi-ONU PON/topology/trap/syslog/config-diff RCA, vendor setup CLI coaching, MIB lookup (fixed keyword `search_oids` dict unwrapping & alpha-only vendor token serial filtering); Phase 2 7-day rolling Z-score/P95 baselines (`analytics.py`), optical dB/day drift forecasting, and stateful troubleshooting playbooks (`playbooks.py`); Phase 3 IPAM/Auto-Discovery/LeasedLine/SyntheticProbe advisors (`advisors.py`) + 60s proactive watchdog; Phase 4 confirmation-gated audited operational actions (`actions.py`) + `OrbiInteractionLog` feedback loop; and Phase 5 `IsolationForest` anomaly scoring, ONU failure-risk prediction (`ml_engine.py` scheduled every 15m in `monitor_service.py`), credential-sanitized tool schemas, and encrypted pluggable `deterministic` / `openai_compatible` / `gemini` LLM router (`llm_router.py`) with automatic offline fallback.
  - **OrbiNMS Sign-In Showcase (`index.html`, `portals/index.html`, `assets/css/login.css`, `assets/js/login.js`, `assets/js/modules/orbi-mascot-3d.js`):** Replaced legacy `Joitex Fiber` login branding and small `PUNE` card with full **OrbiNMS** branding (`orbinms-icon.png`), special geometric-sans + italicized violet serif display typography (`OrbiNMS`), perspective violet floor grid, left-side 42U 3D Server Rack with a working Orbi behind the `OrbiNMS` typography, right-side interactive 3D Orbi mascot with a face-adjacent speech feedback bubble (tracks email typing, closes eyes and covers visor with both arms during password entry, peeks playfully when Show Password is toggled, shakes head on wrong credentials, and waves on sign-in), and Orbital Violet `#7F03E5` wave accents.
  - **Tests:** Added `backend/tests/test_orbi_assistant.py`.

## [Unreleased] - 2026-12-14
### Fixed & Added
- Unified OrbiNMS global UI color system around Orbital Violet (`#8304F3` / `#6904CA` / `#A855F7`) while strictly preserving standard semantic alert/health coding (Emerald `#10B981`, Amber `#F59E0B`, Red `#EF4444`, Info `#0284C7`):
  - Added centralized `--brand-*` and `--status-*` CSS tokens in `assets/css/tokens.css` and `portals/css/tokens.css`, plus Bootstrap `--bs-primary-*`, `.text-primary`, `.bg-primary-subtle`, `.nav-pills .active`, `.page-item.active`, and `.orbi-card-brand` / `.orbi-card-alert-*` helpers in `assets/css/style.css`.
  - Fixed `[data-portal] .btn-warning` / `.btn-outline-warning` clamping in `assets/css/dashboard.css` so warning buttons remain Amber (`#f59e0b`) and `.badge.bg-info` / `.text-info` remain semantic Info (`#0284c7`), and migrated legacy crimson/blue styles in `assets/css/notification-policy.css` and `assets/css/login.css`.
  - Updated `assets/js/common.js` (header module switcher, `ACTIVE` badge, FAB speed-dial & notification tray chrome) and `assets/js/modules/olt-telemetry-charts.js` primary series to Orbital Violet (`#8304f3` / `#a855f7` / `#6d28d9`) while preserving semantic alert/upstream/error series.
  - Migrated legacy blue/indigo/crimson brand accents across `portals/network/` (`olt-details.html`, `gis-map.html`, `auto-discovery.html`, `switches.html`, `routers.html`, `mikrotik-ccr.html`, `servers.html`, `services.html`, `leased-lines.html`, `ip-management.html`, `onu-operations.html`, `settings.html`) plus `portals/index.html` and `portals/select-portal.html`, leaving alert/outage cards, optical thresholds, TIA-598 fiber core #1, and severity timelines in standard status colors.
- Upgraded NOC Dashboard UI (`portals/network/dashboard.html`) to OrbiNMS `#8304F3` Orbital Violet brand styling and `orbinms-icon.png`:
  - Replaced legacy crimson (`#fc012e`), dark-navy (`#0f172a`), and green accents across the sidebar active link, `NOC LIVE` beacon, user avatar (`NA`), omnibar focus ring, KPI icon boxes & progress tracks (`Fleet Reachability`, `Subscriber ONUs`, `Optical Health`, `Active Incidents`), `Attention Nodes` filter pills & healthy halo, `Active Incidents` filter pills & `Alerts Hub`, `Optical Watchdog` tabs, `IPAM Subnets`, `Event Feed`, and spotlight search results.
  - Suppressed duplicate `.badge::before` dots inside NOC panels and cleaned up KPI/panel spacing.
- Upgraded OLT Fleet Operations UI in `portals/network/olt-details.html` to OrbiNMS Orbital Violet (`#8304f3` / `#6904ca`) brand styling and `orbinms-icon.png`:
  - Replaced legacy crimson (`#fc012e`), dark-slate (`#0f172a`), and remaining green/blue accents across `+ Add Chassis`, `FLEET OPERATIONAL` beacon, `Reachability` / `Attention Nodes` KPIs, `All/GPON/EPON` tabs, `Online` filter pill, OLT card `ONLINE` / latency pills, active detail tabs, ONU progress bars, and `Inspect` buttons with Orbital Violet (`#8304f3` / `#6904ca`) and neutral slate, and suppressed duplicate `.badge::before` dots inside OLT cards.
  - Added `.status-beacon-pill` styling, fixed overlapping pulse dots on OLT card titles, replaced collapsed status filter buttons with clean segmented `.olt-status-filter-pills`, and added clean icon badges and spacing inside `.olt-hud-cell` and `.olt-card`.
- Improved readability and visual clarity across all Per-PON and ONU telemetry graphs (`assets/js/modules/olt-telemetry-charts.js`, `portals/network/olt-details.html`):
  - Replaced large hollow legend circles with compact color bars, formatted unit-aware tooltips (`Gbps`/`Mbps`, `GB`/`MB`, `pps`, `°C`/`mA`/`V`), removed vertical X-grid clutter, and switched curves to monotone interpolation (`cubicInterpolationMode: 'monotone'`) to stop spline overshoots on sparse samples.
  - Displayed all Per-PON Speed/Burst/Utilization and Data Usage/Packet Mix series cleanly by default (no strikethrough hidden legends), with translucent bars behind crisp monotone lines, rounded `GB`/`MB` Y-axis ticks, integer-only ticks on the Error/Drop chart, and padded `yVoltage` on ONU Laser Health.
- Refined Unified ONU Details modal UX in `portals/network/olt-details.html`:
  - Restored all 14 default Connected ONUs table columns (`orbinms_onu_visible_cols_v3`) with full column toggle support.
  - Reordered `#onuDetailModal` so the default **Overview & Graphs** tab shows optical KPIs, live internet speed/peak burst/data usage/PPS/laser health & historical optical charts, quick terminal operations, and service/MAC/VLAN/state summary first, while deep fiber degradation/BER/FEC diagnostics (`Fiber & Error Diag`) and extended hardware/reliability metadata (collapsible accordion at the bottom) sit last.
- Added OLT-only interactive SSH provisioning subsystem (`backend/app/monitoring/v2/olt_ssh_provisioning.py`):
  - `OltSshExecutor` uses Paramiko `invoke_shell()` interactive PTY sessions (handling `enable` privilege escalation, pager disabling, `--More--` / `[y/n]` prompts, and CLI error detection, with `exec_command` fallback for non-PTY mocks) and upgraded `ZeroTouchONUProvisioner` (`backend/app/monitoring/v2/onu_provisioning.py`) to share it.
  - Added multi-vendor OLT CLI dialects (`syrotech`, `huawei`, `zte`, `bdcom`, `vsol`, `cdata`, `generic`) supporting `test_connection`, `show_autofind`, `vlan_setup`, `onu_authorize`, `onu_deprovision`, `save_config`, and `custom_cli`, with dry-run CLI preview, `write_privilege_enabled` enforcement, `OLTOnu` DB reconciliation, and `DeviceWriteAuditLog` / `OLTAuditLog` auditing.
  - Added API routes in `backend/app/routes/network_domains/ops.py`: `GET /api/network/olts/<id>/ssh-config`, `PUT /api/network/olts/<id>/ssh-credentials`, and `POST /api/network/olts/<id>/ssh-provision`.
  - Added **SSH Provision** console modal (`#oltSshProvisionModal`) and Auto-Find SSH handoff in `portals/network/olt-details.html`.
  - Added `backend/tests/test_olt_ssh_provisioning.py`.
- Added interactive **Setup Guide** button & shared modal (`assets/js/modules/device-guide.js`) across all 10 device/discovery pages (`olt-details.html`, `onu-operations.html`, `switches.html`, `routers.html`, `mikrotik-ccr.html`, `firewalls.html`, `wireless.html`, `power-ups.html`, `servers.html`, `auto-discovery.html`), showing vendor SNMP Web UI/CLI steps with copyable snippets, OrbiNMS portal configuration steps, displayed metrics/graphs/RW capabilities, and troubleshooting checklists.
- Hardened Auto-Discovery & `SNMPClient` for `GeventWebSocketWorker` and SyROtech/V-SOL OLTs (`backend/app/monitoring/v2/snmp_client.py`, `backend/app/modules/auto_discovery/snmp_discovery.py`, `discovery_controller.py`):
  - Dispatches `asyncio` `pysnmp` operations via `gevent.get_hub().threadpool` (with isolated loop lock fallback) when `gevent.monkey` is active so concurrent Gunicorn workers do not collide on thread-level `_asyncio` event loops.
  - Added `sysUpTime` / SyROtech enterprise scalar probe fallbacks, individual scalar fallback when embedded SNMP agents reject multi-OID batches, monitored `NetworkDevice` credential fallback in scans/rescans, and redacted `snmp_error` evidence diagnostics.
- Removed forced dark-mode utility classes (`bg-dark text-light`, `btn-close-white`, hardcoded dark-navy inline styles) on `portals/network/routers.html`, `firewalls.html`, `wireless.html`, `power-ups.html`, `assets/js/modules/routers.js`, and `assets/js/modules/category-devices.js`; added Light-mode default styling, `[data-theme="dark"]` dark overrides, and `#themeToggle` header buttons matching OrbiNMS Orbital Violet Light/Dark theme switching.
- Enhanced Auto-Discovery ignored device workflow (`portals/network/auto-discovery.html`, `backend/app/modules/auto_discovery/routes.py`, `discovery_controller.py`): added `Ignored` import filter, `Show Ignored` toggle with count badge, row/modal **Restore** button (`ignored: false`), and a **Re-include previously ignored IPs** switch on discovery scans.
- Added end-to-end OLT/PON & ONU Telemetry Graphs pipeline (`a2b4c6d8e0f2_pon_onu_telemetry_graphs.py`):
  - Models: Added `ONUTrafficMetric` (`onu_traffic_metrics`), `OLTPonPerfMetric` (`olt_pon_perf_metrics`), ONU speed/peak/PPS columns on `OLTOnu`, and `bias_current` on `ONUOpticalMetric` (`backend/app/models_network.py`).
  - Driver & Collector: Extended `SyrotechAdapter` (`get_onu_traffic_metrics()`, `get_pon_performance()`, optical `bias_current`), `Storage.save_onus()` / `save_optical()` / `save_pon_performance()`, `Collector.poll_traffic()`, and `RetentionPruner.prune()`.
  - APIs: Added `GET /api/network/onus/<id>/traffic-history` (live/peak Mbps, PPS/peak PPS, Hourly/Daily/Monthly GB usage) and `GET /api/network/olts/<id>/pon-performance-history` (speed, max burst, % utilization, data/packet mix, CRC errors, drops, collisions), plus laser health fields (`temperature`, `voltage`, `bias_current`, `has_laser_health`) in `GET /api/network/onus/<id>/optical-history`.
  - Frontend: Added Chart.js module `assets/js/modules/olt-telemetry-charts.js` and wired all 7 ONU + Per-PON telemetry charts into `portals/network/olt-details.html` with dark/light theme sync and IST timestamps.
  - Tests: Added `backend/tests/test_pon_onu_telemetry_graphs.py`.
- Updated favicon set (`favicon_io/*`, root `favicon.ico`), PWA icons, and sidebar/login/portal brand logos (`assets/images/orbinms-icon.png`, `orbinms-logo.png`, `joitex-icon.png`, `joitex-logo.png`, `logo.png`), plus favicons in `dashboard.html` and bumped ServiceWorker cache (`orbinms-v7`).
- Restored accidentally deleted closing lines of `formatOnuBytes()` and initial entries of `ONU_TABLE_COLUMNS` in `portals/network/olt-details.html` (fixing `Uncaught SyntaxError: Unexpected token ':'` at line 8744).
- Removed stale non-existent `<link href="/assets/css/orbinms-clean.css">` and `<script src="/assets/js/components/ui-shell.js">` references from `portals/network/gis-map.html`, `ip-management.html`, `notifications.html`, and `olt-details.html`.
- Added `--no-control-socket` to [deploy/orbinms.service](deploy/orbinms.service) to prevent Gunicorn 27 `PermissionError` on `/var/www/.gunicorn`.
- Aligned [deploy/orbinms.service](deploy/orbinms.service) (`127.0.0.1:5004`, `AUTO_RUN_MIGRATIONS=false`), [deploy/orbinms-monitor.service](deploy/orbinms-monitor.service) (`CAP_NET_BIND_SERVICE` / `CAP_NET_RAW`), and [deploy/nginx_orbinms.conf](deploy/nginx_orbinms.conf) (`orbi.shyamsundarwaghule.online`, port `5004`) with live production.
- Hardened [deploy/deploy_production.sh](deploy/deploy_production.sh) to preserve live Nginx SSL configurations unless `OVERWRITE_NGINX=true`, preserve `640` permissions on `backend/.env`, run Alembic upgrades idempotently, and verify `http://127.0.0.1:5004/api/healthz`.
- Added persistent project documentation: [AGENTS.md](AGENTS.md), [BRAIN.md](BRAIN.md), [CHANGELOG.md](CHANGELOG.md), and [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md).

---

## `c2cde23` - 2026-12-13
**Implement Phases 1-5 multi-vendor NMS RW/RO categories, MIB catalog, Orbital Violet theme & favicons**
- Phase 1: Added Alembic migration `f1a2b3c4d5e6_phase1_rw_creds_and_device_audit.py` (`device_category`, `snmp_rw_community`, `rw_community`, `device_write_audit_logs`), `backend/app/monitoring/v2/mib_catalog.py`, and `backend/app/routes/network_domains/mib_ops.py` with SNMP RW client enhancements.
- Phase 2: Added multi-vendor `router.py` & enhanced `switch.py` drivers plus `portals/network/routers.html` and `assets/js/modules/routers.js`.
- Phase 3: Added dedicated device category drivers (`firewall.py`, `power.py`, `wireless.py`), unified category API (`category_devices.py`), shared UI controller (`category-devices.js`), and category portals (`firewalls.html`, `wireless.html`, `power-ups.html`, `workbench.html`).
- Phase 4: Added `auto_discovery` module (`e9a1c4b28f10_auto_discovery_and_topology.py`, `arp/cdp/lldp/bridge_mib/icmp/snmp` scanners, `topology_builder.py`, `portals/network/auto-discovery.html`), `server.py` driver, and vendored `cytoscape.min.js`.
- Phase 5: Added `mib` catalog documentation (`mibs/README.md`, `mibs/VENDOR_MATRIX.md`, `mibs/MIB_OID_ANALYSIS_REPORT.md`), Orbital Violet theme updates, and OrbiNMS logo/favicon assets.
- Tests: Added `test_auto_discovery.py` and `test_phase1_mib_catalog_and_rw.py` through `test_phase5_e2e_scheduler_and_pwa.py`.

## `15a59e2` - 2026-12-08
**Fetch SyROtech ONU descriptions/models and live per-ONU traffic via MIB OIDs**

## `5b4b8c5` - 2026-12-08
**Compact Connected ONUs columns, add Online/Offline badges, remove Circuit ID**

## `620620c` - 2026-12-08
**Redesign Connected ONUs table with enterprise styling, pagination, and column controls**

## `51995e5` - 2026-12-08
**Fix PostgreSQL boolean defaults in phase2 migration**
- Updated Boolean column `server_default` expressions in `b1d4e8f2a901` for strict PostgreSQL compatibility.

## `2e9897d` - 2026-12-08
**Prepare OrbiNMS codebase for production deployment**
- Added initial systemd, Nginx, and automated deployment templates under `deploy/`.

## `1ebc4c9` - 2026-11-29
**Initial import of network monitoring module**
- Extracted OrbiNMS monitoring backend, V2 telemetry engine, and network portals into standalone repository.
