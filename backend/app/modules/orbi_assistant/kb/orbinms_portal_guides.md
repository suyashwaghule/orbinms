# OrbiNMS Portal & Mobile Quick Guides

## Where Do I Click?
- **Add an OLT:** `OLT Management` -> `Add Chassis` (enter IP, vendor, GPON/EPON, SNMP RO, optional RW/SSH) -> `Test Connectivity` -> `Save`.
- **Inspect or Reboot an ONU:** `ONU Operations` -> select OLT, PON port, and ONU in the top strip. Live optical/traffic graphs update every 1-2 minutes.
- **Run Auto-Discovery:** `Auto-Discovery` -> add SNMP RO profile -> add subnet scope (e.g. `10.0.0.0/24`) -> `Start Scan` -> review and click `Import`.
- **Track Fiber Cuts on Map:** `GIS Fiber Map` -> add junctions/splitters and fiber routes linked to OLT PON ports.
- **Check Alerts & Downtime:** `Alerts Hub` for active alarms (supports Mass LOS grouping and bulk ack); `Downtime Logs` for outage duration and cause history.
- **Configure Mobile Push Alerts:** `Mobile App` -> scan pairing QR or enter one-time code in Flutter app -> set severity & quiet hours in Mobile Settings.
- **Check Traps, Syslog, MIBs & Audit Trail:** `Ops Workbench` (5 tabs: Traps, Syslog, Maintenance Windows, MIB Lookup, RW Audit Logs).
- **Desktop-Only Data on Mobile:** Mobile keeps screens fast and clean. Ask Orbi AI directly in chat for MAC tables, config diffs, minute-by-minute telemetry, traps/syslog, fiber routes, discovery neighbors, notification delivery logs, or audit trails.
