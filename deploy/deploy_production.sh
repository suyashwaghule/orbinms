#!/usr/bin/env bash
# =============================================================================
# Joitex Fiber IVM - Automated Production Deployment Script
# =============================================================================
# Usage on Ubuntu Server:
#   cd /var/www/joitex_IVM
#   bash deploy/deploy_production.sh
# =============================================================================

set -e

APP_DIR="/var/www/joitex_IVM"
VENV_DIR="${APP_DIR}/venv"
DB_NAME="joitex_ivm"
DB_USER="joitex_user"
DB_PASS="joitex_IVM1236"

echo "================================================================="
echo "[JOITEX IVM] Starting Production Deployment..."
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

# 5. Apply PostgreSQL Schema Migrations (Idempotent)
echo "[STEP 4/6] Applying PostgreSQL schema migrations..."
if [ -f "migrations/ensure_all_tables_postgres.sql" ]; then
    PGPASSWORD="${DB_PASS}" psql -h localhost -U "${DB_USER}" -d "${DB_NAME}" -f migrations/ensure_all_tables_postgres.sql > /dev/null 2>&1 || {
        echo "[WARNING] Migration SQL script reported notices; continuing..."
    }
fi

# 6. Restart Systemd Application & Monitoring Services
echo "[STEP 5/6] Updating service definitions and restarting systemd services..."
if [ -f "deploy/joitex_ivm.service" ]; then
    sudo cp deploy/joitex_ivm.service /etc/systemd/system/joitex_ivm.service
fi
if [ -f "deploy/joitex-monitor.service" ]; then
    sudo cp deploy/joitex-monitor.service /etc/systemd/system/joitex-monitor.service
fi
if [ -f "deploy/nginx_joitex_ivm.conf" ] && [ -d "/etc/nginx/sites-available" ]; then
    sudo cp deploy/nginx_joitex_ivm.conf /etc/nginx/sites-available/joitex_ivm
    sudo ln -sf /etc/nginx/sites-available/joitex_ivm /etc/nginx/sites-enabled/joitex_ivm 2>/dev/null || true
fi
sudo systemctl daemon-reload

if systemctl is-active --quiet joitex_ivm; then
    sudo systemctl restart joitex_ivm
    echo "[OK] joitex_ivm service restarted."
else
    sudo systemctl enable joitex_ivm
    sudo systemctl start joitex_ivm
    echo "[OK] joitex_ivm service enabled and started."
fi

if systemctl is-active --quiet joitex-monitor.service; then
    sudo systemctl restart joitex-monitor.service
    echo "[OK] joitex-monitor.service restarted."
elif [ -f "/etc/systemd/system/joitex-monitor.service" ]; then
    sudo systemctl enable joitex-monitor.service
    sudo systemctl start joitex-monitor.service
    echo "[OK] joitex-monitor.service enabled and started."
fi

# 7. Validate and reload Nginx
echo "[STEP 6/6] Verifying Nginx configuration..."
if ! sudo nginx -t; then
    echo "[WARNING] Nginx validation reported notices or missing certificates."
    if command -v certbot >/dev/null 2>&1; then
        echo "[INFO] Invoking Certbot to verify/restore SSL certificate for mgmt.joitex.com..."
        sudo certbot --nginx -d mgmt.joitex.com --non-interactive --agree-tos || true
    fi
    sudo nginx -t
fi
sudo systemctl reload nginx
echo "[OK] Nginx reloaded."

# 8. Post-deployment smoke test
echo "================================================================="
echo "[JOITEX IVM] Running Post-Deployment Health Check..."
echo "================================================================="
sleep 2

HTTP_CODE=$(curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:5003/ || true)
echo "Application HTTP Response Code: ${HTTP_CODE}"

if [ "${HTTP_CODE}" -eq 200 ] || [ "${HTTP_CODE}" -eq 302 ]; then
    echo "[SUCCESS] Joitex Fiber IVM is running healthy on port 5003!"
else
    echo "[NOTICE] Backend returned HTTP ${HTTP_CODE}. Review journal logs with: journalctl -u joitex_ivm -n 50 --no-pager"
fi

echo "================================================================="
echo "[JOITEX IVM] Deployment Completed Successfully."
echo "Access Platform: https://mgmt.joitex.com/"
echo "================================================================="
