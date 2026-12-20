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

> **Frontend Cache & Migration Note (2026-12-20):** Service worker cache bumped to `orbinms-v24` (removed deleted legacy mobile SPA entries; desktop portal assets only). Run `AUTO_RUN_MIGRATIONS=false DISABLE_BACKGROUND_WORKERS=true flask --app run.py db upgrade` on production to ensure migrations through `e6f8a0b2c4d6` (`mobile_push_tokens` quiet hours, `device_write_audit_logs.reason`) are applied. Existing `/api/mobile/*` backend routes and DB schema remain intact for the upcoming Flutter (`mobile_flutter/`) client.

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
  - `mobile_flutter/build/app/outputs/flutter-apk/app-arm64-v8a-release.apk` (`29.04 MB`, `30445459` bytes, SHA-256 `47B69919A8E351AFC3E27C5AA6F2CE2148C11F93EF7EAB63F541C05284B2F836`) — includes IPAM Pools/Sub-Pools & JSON-array sync fix, `favicon_io` launcher/adaptive icons, interactive isometric Auto-Discovery topology, biometric loop fix, and Pulse dashboard upgrade. Upload to `/etc/orbinms/orbinms-latest.apk` (`ORBINMS_APK_PATH`) served by `GET /api/mobile/download`.
  - `mobile_flutter/build/app/outputs/flutter-apk/app-armeabi-v7a-release.apk` (`24.94 MB`, previous build before biometric/Pulse fix, SHA-256 `192890348D9A0AC9FB026496C575E7CA296BCB5A6D552E991F7474C2CBB1007F`) — rebuild if legacy 32-bit Android phones need these fixes.
- **FCM Push Credentials:** `com.google.gms.google-services` (`4.6.0`) is applied conditionally when `mobile_flutter/android/app/google-services.json` (gitignored, backed up at `D:\src\orbinms-signing-backup\google-services.json`) is present. Set `FCM_SERVICE_ACCOUNT_JSON=/etc/orbinms/fcm-service-account.json` (plus optional `FCM_PROJECT_ID=orbinms`) in production `backend/.env` with `joitex:www-data` `640` permissions for live FCM HTTP v1 delivery.
- **CI Quality Gates:** `.github/workflows/ci.yml` enforces `ZERO_EMOJIS_OK`, `flutter analyze`, and `flutter test` alongside backend migrations and `pytest`.
