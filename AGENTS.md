# OrbiNMS - Agent Operating Rules & Engineering Guardrails

**Role:** Authoritative instructions for AI coding agents working in `D:\live dev\orbinms`.
**Repository:** `https://github.com/suyashwaghule/orbinms.git` (`main` branch)

---

## 1. Golden Rules (Mandatory)

### Rule 1: Zero Emojis Policy
- **NEVER** include emojis or Unicode pictographs anywhere in frontend HTML/JS/CSS, backend source files, logs, shell scripts, documentation, or git commit messages.
- Exception: outbound notification formatting templates where explicitly required.
- Use Font Awesome icons, SVG icons, or plain text badges in UI components.

### Rule 2: Persistent Memory Synchronization
- Whenever you change database schemas, API routes, deployment configs, monitoring drivers, or UI architecture, update [BRAIN.md](BRAIN.md), [CHANGELOG.md](CHANGELOG.md), and [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md) before finishing.

### Rule 3: Database & Alembic Migration Safety
- **PostgreSQL is production (`orbinms` DB); SQLite (`backend/networkeye.db`) is only for local dev/CI tests.**
- Every `sa.Boolean()` column with a `server_default` in `backend/migrations/versions/*.py` **MUST** use `sa.false()` or `sa.true()` — never `'0'` or `'1'` string literals (PostgreSQL rejects integer/string defaults on `BOOLEAN`).
- Always run migrations explicitly on production with `AUTO_RUN_MIGRATIONS=false DISABLE_BACKGROUND_WORKERS=true flask --app run.py db upgrade`.

### Rule 4: Production Server Co-Hosting Safety
- OrbiNMS shares VPS `103.153.167.202` with existing applications (`joitex_ivm` on port `5003`, `examhub`, `ratadgaon_gp`, `sentinel` across ports `5000`, `5001`, `5003`).
- **OrbiNMS MUST bind strictly to `127.0.0.1:5004`** (`orbinms.service`) and serve `https://orbi.shyamsundarwaghule.online`. Never revert bind ports to `5003` or overwrite live Nginx SSL configurations unprompted.
- Gunicorn **MUST** stay at `--workers 1` with `geventwebsocket.gunicorn.workers.GeventWebSocketWorker` so Socket.IO sessions do not split across workers without a Redis broker.
- `/var/www/orbinms/backend/.env` must keep `640` permissions and `www-data` group readability so both `orbinms.service` and `orbinms-monitor.service` can read it.

### Rule 5: Frontend Offline / Zero-CDN Integrity
- Do not introduce external CDN URLs (`cdn.jsdelivr.net`, `unpkg.com`, `cdnjs.cloudflare.com`, external Google Fonts `<link>` tags) in HTML pages — [.github/workflows/ci.yml](.github/workflows/ci.yml) enforces local vendored assets under `assets/vendor/`.

### Rule 6: SNMP Write (RW) Auditability
- Any SNMP SET / device mutation must enforce operator role checks, validate parameters, and persist an immutable entry in `device_write_audit_logs` via `mib_ops` / `category_devices` audit helpers.

---

## 2. Verification Commands

Run locally from repo root (`D:\live dev\orbinms`) after edits:

```powershell
# Alembic migration smoke test (fresh SQLite)
$env:FLASK_APP="run.py"; $env:AUTO_RUN_MIGRATIONS="false"; $env:DISABLE_BACKGROUND_WORKERS="true"
python -m flask --app backend/run.py db upgrade

# Full pytest suite
$env:PYTHONPATH="backend"; python -m pytest backend/tests -v
```
