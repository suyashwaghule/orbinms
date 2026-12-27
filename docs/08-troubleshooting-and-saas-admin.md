<!-- doc: {"slug": "troubleshooting-and-saas-admin", "category": "Troubleshooting & Admin", "order": 8, "subtitle": "Step-by-step error fixes, multi-tenant privacy isolation, RBAC matrix, and subscription behavior"} -->
# Troubleshooting Cookbook & SaaS Administration

## Common Error Fixes

| Symptom / Error | Root Cause | Exact Fix |
| :--- | :--- | :--- |
| Ping OK, SNMP Unreachable | UDP/161 blocked by ACL/firewall or community typo | Allow OrbiNMS VPS IP in OLT Network Security / MikroTik Input chain / FortiGate Trusted Hosts, verify RO community case |
| Device ONLINE, Empty PON / Optical Graphs | Needs 1-2 poll intervals after creation or Beta MIB gap | Wait 60-120s for background poller or click **Poll Now**; check vendor badge (`Verified` vs `Beta`) and submit OLT walk once |
| Linux Server Ping OK, SNMP Timeout | `snmpd` bound only to `127.0.0.1` | Set `agentAddress udp:161` in `/etc/snmp/snmpd.conf` and restart `snmpd` + allow UDP/161 in `ufw` |
| `Account pending activation` (`403`) | First-time user has not redeemed activation code | Switch to **Activate Account** on login screen, enter `ORBI-XXXX-XXXX`, and set your password |
| `Company subscription suspended` (`403`) | Company plan expired or suspended | Platform owner reactivates or renews company plan inside Orbi Command Center |

## Multi-Tenant Privacy & Super Admin Isolation
OrbiNMS enforces strict multi-tenant data separation:
- **Company Isolation:** Every company's OLTs, ONUs, switches, routers, discovery scans, alerts, credential profiles, and operator accounts are locked to its own `tenant_id`. Users from Company A receive `403` if accessing Company B resources.
- **Zero Super Admin Network Visibility:** The Super Admin (`role="super_admin"`) works exclusively inside **Orbi Command Center** (`/portals/command-center/index.html`) for ISP company onboarding, subscriptions, activation codes, and sanitized one-time OLT SNMP walk downloads. Super Admin receives `403 Forbidden` on all live company operational APIs and portals.

## Role-Based Access Control (RBAC) & Read-Only Mode
Company Administrators can assign granular per-page `:read` and `:write` permissions (e.g., `network:olt_details:read`, `network:olt_details:write`, `network:reboot_onu`). Operators with `:read` automatically enter **View Only** mode where create/edit/delete/reboot controls stay safely hidden on the UI and blocked server-side (`403`).
