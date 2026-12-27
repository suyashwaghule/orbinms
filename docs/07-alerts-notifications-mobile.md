<!-- doc: {"slug": "alerts-notifications-mobile", "category": "Alerting & Mobile", "order": 7, "subtitle": "Alarm hysteresis, Mass LOS grouping, Telegram alerts, quiet hours, and Flutter app QR pairing"} -->
# Alerts, Notifications & Mobile App

## Smart Alarm Hysteresis & Mass LOS Grouping
To prevent noisy alert storms during brief packet blips:
- OrbiNMS uses multi-poll hysteresis before flipping an OLT or router to `OFFLINE` and raising a critical outage alarm.
- Parent-child Root Cause Analysis (RCA) suppresses downstream device flood alerts when an upstream parent router/OLT goes down.
- Under **Active Alerts**, simultaneous PON drops collapse into **Mass LOS** groups with 1-click **Bulk Acknowledge**.

## Personal Telegram Alerts & Quiet Hours
1. Open **Profile / Telegram Alerts** (or **Admin & Settings -> Notification Policy**).
2. Click **Generate Telegram Link** to receive a 1-click `https://t.me/<bot>?start=link_<token>` deep-link (or enter your Chat ID manually).
3. Configure **Quiet Hours** and minimum severity filters (`Critical`, `Warning`, `Info`) so night-time low-priority notices do not wake on-call engineers.

## Pairing the OrbiNMS Android Mobile App
1. Open **Admin & Settings -> Mobile App** to download the latest APK and generate a **one-time QR / text pairing code**.
2. Scan the QR code inside the OrbiNMS Flutter app to establish a revocable persistent device session (plus optional biometric lock).
3. Revoke any lost phone instantly from **Admin & Settings -> Paired Devices**.
