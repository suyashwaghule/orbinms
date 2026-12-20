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

> **Frontend Cache & Migration Note (2026-12-20):** Service worker cache bumped to `orbinms-v22` (precaches `table-tools.{css,js}`, all Mobile UI v3.1 bento SPA modules under `assets/css/mobile/*` and `assets/js/mobile/*`, and vendored Leaflet; mobile asset URLs bumped to `?v=3.1.0`). Run `AUTO_RUN_MIGRATIONS=false DISABLE_BACKGROUND_WORKERS=true flask --app run.py db upgrade` on production to apply migration `d5e7f9a1b3c4` (`mobile_pairing_codes`, `mobile_paired_devices`). Release APK (`downloads/orbinms-latest.apk`, `28.56 MB` with `@capacitor-mlkit/barcode-scanning` for QR login/pairing) is served via `GET /api/mobile/download`.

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

## 5. Android Mobile Build & Release (`mobile/`)

The Capacitor 7 Android workspace (`online.shyamsundarwaghule.orbinms`) lives in `mobile/` and bundles the offline frontend with R8 minification (`minifyEnabled true`, `shrinkResources true`, `mobile/android/app/proguard-rules.pro`).

1. **Optional Firebase Push Credentials (FCM HTTP v1):**
   - Place the Firebase Android `google-services.json` (gitignored) into `mobile/android/app/google-services.json` before building if FCM push delivery is required, and set `FCM_SERVICE_ACCOUNT_JSON` (either inline JSON string or path to your Firebase service-account JSON file) plus optional `FCM_PROJECT_ID` in production `backend/.env`.
2. **Release Signing Keystore (Never Commit):**
   - Copy `mobile/android/keystore.properties.example` to `mobile/android/keystore.properties` (gitignored) and fill `storeFile`, `storePassword`, `keyAlias`, `keyPassword`, OR export `ORBINMS_KEYSTORE_FILE`, `ORBINMS_KEYSTORE_PASSWORD`, `ORBINMS_KEY_ALIAS`, and `ORBINMS_KEY_PASSWORD`.
3. **Build Commands (from `mobile/`):**
   ```powershell
   npm run build:debug    # Syncs www/, syncs Capacitor plugins, outputs app-debug.apk
   npm run build:release  # Syncs assets and builds R8-shrunk release APK
   npm run bundle:release # Syncs assets and builds Play Store release AAB (app-release.aab)
   ```
   `mobile/scripts/build-android.mjs` automatically selects a compatible JDK 17-23 toolchain and local Android SDK path.
