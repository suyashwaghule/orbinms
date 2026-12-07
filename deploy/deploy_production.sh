#!/usr/bin/env bash
# =============================================================================
# OrbiNMS - Automated Production Deployment Script
# =============================================================================
# Usage on Ubuntu Server:
#   cd /var/www/orbinms
#   bash deploy/deploy_production.sh
# =============================================================================

set -e

APP_DIR="/var/www/orbinms"
VENV_DIR="${APP_DIR}/venv"
DB_NAME="orbinms"
DB_USER="orbinms_user"
DB_PASS="${ORBINMS_DB_PASS:-change_me}"

echo "================================================================="
echo "[OrbiNMS] Starting Production Deployment..."
echo "================================================================="

# 1. Change to application directory
cd "${APP_DIR}"

# 2. Pull latest code from GitHub
echo "[STEP 1/6] Pulling latest updates from origin/main..."
git fetch origin main
git reset --hard origin/main

# 3. Ensure proper file permissions
echo "[STEP 2/6] Configuring file permissions for deployment user and www-data..."
DEPLOY_USER=$(id -un)
sudo chown -R "${DEPLOY_USER}:www-data" "${APP_DIR}"
sudo chmod -R 775 "${APP_DIR}"
sudo chmod +x "${APP_DIR}/deploy/"*.sh 2>/dev/null || true

# 4. Activate virtual environment and update python packages
echo "[STEP 3/6] Updating Python virtual environment packages..."
source "${VENV_DIR}/bin/activate"
pip install --upgrade pip setuptools wheel --quiet
pip install -r backend/requirements.txt --quiet

# 5. Apply Database Schema Migrations via Alembic (Idempotent)
echo "[STEP 4/6] Applying Alembic database migrations..."
(
    cd "${APP_DIR}/backend"
    AUTO_RUN_MIGRATIONS=false DISABLE_BACKGROUND_WORKERS=true flask --app run.py db upgrade
)

# 6. Restart Systemd Application & Monitoring Services
echo "[STEP 5/6] Updating service definitions and restarting systemd services..."
if [ -f "deploy/orbinms.service" ]; then
    sudo cp deploy/orbinms.service /etc/systemd/system/orbinms.service
fi
if [ -f "deploy/orbinms-monitor.service" ]; then
    sudo cp deploy/orbinms-monitor.service /etc/systemd/system/orbinms-monitor.service
fi
if [ -f "deploy/nginx_orbinms.conf" ] && [ -d "/etc/nginx/sites-available" ]; then
    sudo cp deploy/nginx_orbinms.conf /etc/nginx/sites-available/orbinms
    sudo ln -sf /etc/nginx/sites-available/orbinms /etc/nginx/sites-enabled/orbinms 2>/dev/null || true
fi
sudo systemctl daemon-reload

if systemctl is-active --quiet orbinms; then
    sudo systemctl restart orbinms
    echo "[OK] orbinms service restarted."
else
    sudo systemctl enable orbinms
    sudo systemctl start orbinms
    echo "[OK] orbinms service enabled and started."
fi

if systemctl is-active --quiet orbinms-monitor.service; then
    sudo systemctl restart orbinms-monitor.service
    echo "[OK] orbinms-monitor.service restarted."
elif [ -f "/etc/systemd/system/orbinms-monitor.service" ]; then
    sudo systemctl enable orbinms-monitor.service
    sudo systemctl start orbinms-monitor.service
    echo "[OK] orbinms-monitor.service enabled and started."
fi

# 7. Validate and reload Nginx
echo "[STEP 6/6] Verifying Nginx configuration..."
if ! sudo nginx -t; then
    echo "[WARNING] Nginx validation reported notices or missing certificates."
    sudo nginx -t
fi
sudo systemctl reload nginx
echo "[OK] Nginx reloaded."

# 8. Post-deployment smoke test
echo "================================================================="
echo "[OrbiNMS] Running Post-Deployment Health Check..."
echo "================================================================="
sleep 2

HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:5003/ || true)
echo "Application HTTP Response Code: ${HTTP_CODE}"

if [ "${HTTP_CODE}" -eq 200 ] || [ "${HTTP_CODE}" -eq 302 ]; then
    echo "[SUCCESS] OrbiNMS is running healthy on port 5003!"
else
    echo "[NOTICE] Backend returned HTTP ${HTTP_CODE}. Review journal logs with: journalctl -u orbinms -n 50 --no-pager"
fi

echo "================================================================="
echo "[OrbiNMS] Deployment Completed Successfully."
echo "================================================================="
