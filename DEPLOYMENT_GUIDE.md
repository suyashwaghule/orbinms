# OrbiNMS - Production Deployment Guide

## 1. Production Infrastructure Matrix

| Component | Live Production Value |
| :--- | :--- |
| **Domain** | `https://orbi.shyamsundarwaghule.online` |
| **Server Host** | `103.153.167.202` (SSH user `joitex`, Ubuntu `24.04.4 LTS`) |
| **Application Root** | `/var/www/orbinms` |
| **Python Virtualenv** | `/var/www/orbinms/venv` |
| **Env Secrets File** | `/var/www/orbinms/backend/.env` (`chown joitex:www-data`, `chmod 640`) |
| **Internal Bind Port** | `127.0.0.1:5004` (`5000`, `5001`, `5003` are occupied by co-hosted apps including `joitex_ivm`) |
| **PostgreSQL Database** | `orbinms` (`orbinms_user` on `127.0.0.1:5432`) |
| **Systemd Units** | `orbinms.service` (Gunicorn `--workers 1` GeventWebSocket) & `orbinms-monitor.service` |
| **Nginx Config** | `/etc/nginx/sites-available/orbinms` |
| **Git Remote** | `https://github.com/suyashwaghule/orbinms.git` (`main` branch) |

---

## 2. Standard 1-Command Production Deploy

Whenever code is committed and pushed to `origin/main`:

```bash
cd /var/www/orbinms && bash deploy/deploy_production.sh
```

What [deploy/deploy_production.sh](deploy/deploy_production.sh) executes automatically:
1. `git fetch origin main && git reset --hard origin/main`
2. Sets `chown -R "${DEPLOY_USER}:www-data"`, directory permissions `775`, and `backend/.env` permissions `640`
3. Installs/updates Python packages from `backend/requirements.txt` inside `/var/www/orbinms/venv`
4. Runs `AUTO_RUN_MIGRATIONS=false DISABLE_BACKGROUND_WORKERS=true flask --app run.py db upgrade`
5. Updates `orbinms.service` (bound to `127.0.0.1:5004`) and `orbinms-monitor.service`, reloads systemd, and restarts both services
6. Preserves an existing `/etc/nginx/sites-available/orbinms` (to protect active Certbot SSL lines; pass `OVERWRITE_NGINX=true bash deploy/deploy_production.sh` only for fresh server installs)
7. Runs `sudo nginx -t && sudo systemctl reload nginx` and verifies `http://127.0.0.1:5004/api/healthz`

> **Security, Multi-Tenancy & IPC Hardening Note (2026-12-28):** Apply Alembic upgrade through `e3a7c9d1b5f2` (`password_reset_tokens`, `tenant_id` on IPAM/GIS/Incident/LeasedLine tables, and tenant-scoped active unique index `uq_netdev_active_tenant_endpoint`). Set an independent Fernet `CREDENTIAL_ENCRYPTION_KEY` in `backend/.env` (decoupled from `SECRET_KEY`; legacy `SECRET_KEY`-encrypted values remain readable via `MultiFernet`), optionally set `REDIS_URL` / `SOCKETIO_MESSAGE_QUEUE` to enable cross-process Socket.IO IPC + Gunicorn multi-worker scaling, and optionally set `METRICS_TOKEN` for remote Prometheus scrapes of `/metrics`. Service Worker bumped to `orbinms-v80` with extracted `assets/js/pages/*.js` bundles, clean 3-level OLT -> ONU drill-down UX (`Overview | ONUs | MACs | PON Optics | Alarms & Tools` on Level 2, 2-button `Reboot` + `Details` ONU table in `olt-onus.html`, and Dashboard-sidebar Specific ONU Page with `Overview & Graphs` landing view in `onu-operations.html`), restored all 5 per-ONU telemetry graphs + OLT Health/PON/SFP charts across `olt-details.html` and `olt-optics.html`, OLT Fleet sub-navbar hiding + strict Open-OLT -> Select-ONU gating across OLT sub-pages, workspace-local Left Side Nav Bar isolated pages across `onu-operations.html` (`W0`-`W9`) and `olt-tools.html` (`alarms`, `downtime`, `walk`, `rw`, `ssh`), and unified `device-subnav.js` Two-Tier Context Header + Split-Action Rail across all infrastructure categories.

> **Guided Setup, Documentation Center & SaaS Note (2026-12-27):** Standalone Documentation Center is served at `/portals/docs/index.html` backed by canonical `docs/*.md` synced with Orbi AI (`LocalKnowledgeBase`). Run Alembic upgrade through `d2f6b8c4e9a1` (`onboarding_friction_events`), `c1e5a9b3d7f4` (`discovery_credentials` `rw_community`, `ssh_port`, `ssh_username`, `ssh_password`, `default_monitoring_mode`), `b9d3f5a7c1e2` (`isp_tenants`, `user_activation_codes`, `command_center_audit_logs`), and `a8c2e4f6b0d1` (`olt_snmp_walk_submissions`). Optionally override default Super Admin credentials via `ORBINMS_SUPERADMIN_EMAIL` and `ORBINMS_SUPERADMIN_PASSWORD` in `backend/.env` before seeding; Super Admin signs in via `/` and is routed to `/portals/command-center/index.html` with strict privacy isolation from company operational APIs.

> **Navigation & Filter UX Note (2026-12-27):** Network views now use the Concept 10 zero-sidebar 9-dot `All Apps` Launchpad (`common.js?v=2.7.4`) opening switched devices and main modules in new tabs cleanly without double `shell.html` iframe wrapping, reusable Clickable KPIs + Slide-Over Right Filter Drawer (`filter-drawer.js?v=1.0.0`), full-width 6-KPI NOC Dashboard (`dashboard.html`), and Service Worker cache `orbinms-v66`.

> **Monitoring Driver Note (2026-12-26):** `V-SOL` (`37950`) OLT profiles in `backend/app/monitoring/v2/vendors/profiles.py` now route to `SyrotechAdapter` (matching `V1600G0` / `V2.2.3R` live GPON walk telemetry) with corrected fallback `cpu`/`mem`/`temp`/`onu_status`/`onu_tx_power` OIDs.

> **Frontend Cache & Migration Note (2026-12-27):** Service worker cache bumped to `orbinms-v62` (Concept 10 UISP-style Zero-Sidebar Full-Viewport layout with 9-Dot `All Apps` Launchpad (`Alt+A`), plus modular 2-Navbar System sub-pages across OLT Management 6-tab sub-nav + IPAM, Auto Discovery, GIS & Fiber Map, and Switches 3-tab sub-navs via `olt-subnav.js` & `module-subnav.js`; removed Practice Sandbox Lab & 60s Tour across UI/API, 2-step Guided ISP Onboarding & `?mode=activate` deep-link activation UX, single consolidated `+ Add <Device>` -> `GuidedDeviceWizard`, `orbinms-v47` skeleton UI, `ColumnFilter` v2.0.0, and `orbi-theme.css?v=1.0.6`). Ensure migrations through `d2f6b8c4e9a1` are applied via `AUTO_RUN_MIGRATIONS=false DISABLE_BACKGROUND_WORKERS=true flask --app run.py db upgrade`.

---

## 3. Manual / Step-by-Step Verification & Troubleshooting

```bash
# Check service status
sudo systemctl status orbinms orbinms-monitor --no-pager

# Tail live application or monitor logs
sudo journalctl -u orbinms -n 50 --no-pager
sudo journalctl -u orbinms-monitor -n 50 --no-pager

# Verify internal and public health endpoints
curl -s http://127.0.0.1:5004/api/healthz
curl -s https://orbi.shyamsundarwaghule.online/api/healthz

# Verify co-hosted ports remain undisturbed (5000, 5001, 5003, 5004, 5432)
sudo ss -tulpn | grep -E '5000|5001|5003|5004|5432'
```

---

## 4. Critical Production Gotchas
- **Do not use `sed -i` directly on `backend/.env` without resetting ownership/mode:** `sed -i` recreates the file owned by `joitex:joitex` and causes `PermissionError` in `www-data` services. Always restore `sudo chown joitex:www-data /var/www/orbinms/backend/.env && sudo chmod 640 /var/www/orbinms/backend/.env`.
- **Keep `--workers 1` in `orbinms.service`:** Required for `GeventWebSocketWorker` Socket.IO room consistency unless an external Redis message queue is enabled.
- **PostgreSQL Boolean Migration Rule:** Always verify `server_default=sa.false()` or `sa.true()` in new Alembic migrations before deploying.
- **Offline / Zero-CDN UI Assets:** All Orbital Violet (`#8304F3`) brand tokens, Bootstrap overrides, semantic status styles, and the global floating Orbi 3D assistant (`assets/js/modules/orbi-mascot-3d.js`, `orbi-assistant.js`, `assets/css/orbi-assistant.css`) rely strictly on vendored local assets (`assets/js/three.min.js` and `assets/vendor/`) with no external CDN links.

---

## 5. Mobile Client (`mobile_flutter/` — Production Ready v4.0.0+1)

The legacy Capacitor 7 + Vanilla JS mobile codebase (`mobile/`, `portals/mobile/`, `assets/css/mobile/`, `assets/js/mobile/`) was removed in Flutter Migration Phase 1. All 16 phases (0-15) of the clean-slate Flutter (Dart) mobile client in `mobile_flutter/` are complete per [FLUTTER_MIGRATION_PLAN.md](FLUTTER_MIGRATION_PLAN.md) and connect to the existing `/api/mobile/*` REST API and PostgreSQL database without backend rewrites.

- **Release Signing (Gitignored):** `mobile_flutter/android/app/build.gradle.kts` loads `mobile_flutter/android/key.properties` and `mobile_flutter/android/app/orbinms-release.keystore` (backed up externally at `D:\src\orbinms-signing-backup\`). Never commit keystores or `key.properties`.
- **Build Signed Split-ABI Release APKs:**
  ```powershell
  $env:PUB_CACHE = "D:\src\pub_cache"; $env:ANDROID_HOME = "D:\src\AndroidSdk"
  $env:Path = "D:\src\flutter\bin;D:\src\AndroidSdk\platform-tools;$env:Path"
  Set-Location "d:\live dev\orbinms\mobile_flutter"
  flutter build apk --release --split-per-abi --target-platform android-arm,android-arm64
  ```
- **Latest Signed Artifacts (v4.0.0+1, FCM enabled, cert SHA-256 `2b1135c6...a0f74`):**
  - `mobile_flutter/build/app/outputs/flutter-apk/app-arm64-v8a-release.apk` (`29.34 MB`, `30762059` bytes, SHA-256 `4974727BDA6502FE184265F663480816112E3B0EB083CD74C1C33C3F1A454EB6`) — includes Orbi AI Phases 0-4 (fixed mobile contract, rich cards/actions/playbooks, 20-row pagination, contextual `Ask Orbi` AppBar actions), IPAM Pools/Sub-Pools & JSON-array sync fix, `favicon_io` launcher/adaptive icons, interactive isometric Auto-Discovery topology, biometric loop fix, and Pulse dashboard upgrade. Upload to `/etc/orbinms/orbinms-latest.apk` (`ORBINMS_APK_PATH`) served by `GET /api/mobile/download`.
  - `mobile_flutter/build/app/outputs/flutter-apk/app-armeabi-v7a-release.apk` (`25.80 MB`, `27057857` bytes, SHA-256 `C7E1A43679A96EF9ABED9C8DC1DBF9B2D4F833C19BC4E3C24E6DD917DA5142E6`) — rebuilt with Orbi AI Phases 0-4 for 32-bit ARM Android phones.
  - `mobile_flutter/build/app/outputs/flutter-apk/app-x86_64-release.apk` (`31.59 MB`, `33121354` bytes, SHA-256 `693DB90850FC1E841670B53CF35FCB0BDACDE06249EAE542644D999D2352EF97`).
- **FCM Push Credentials:** `com.google.gms.google-services` (`4.6.0`) is applied conditionally when `mobile_flutter/android/app/google-services.json` (gitignored, backed up at `D:\src\orbinms-signing-backup\google-services.json`) is present. Set `FCM_SERVICE_ACCOUNT_JSON=/etc/orbinms/fcm-service-account.json` (plus optional `FCM_PROJECT_ID=orbinms`) in production `backend/.env` with `joitex:www-data` `640` permissions for live FCM HTTP v1 delivery.
- **CI Quality Gates:** `.github/workflows/ci.yml` enforces `ZERO_EMOJIS_OK`, `flutter analyze`, and `flutter test` alongside backend migrations and `pytest`.
- **Orbi AI (Phases 0-4 Complete):** Predefined/deterministic engine + ML + offline SQLite FTS5 KB runbooks (`backend/app/modules/orbi_assistant/kb/`), full 59-model read-only analyzers with `mobile_on_demand` disclosure gating (`20`-row mobile / `50`-row web pagination), 10 playbooks, calculators, shift handover/incident reports, and contextual `Ask Orbi` actions across Flutter screens. Zero external LLM calls required.
