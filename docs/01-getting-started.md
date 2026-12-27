<!-- doc: {"slug": "getting-started", "category": "Fundamentals", "order": 1, "subtitle": "5-minute ISP quickstart, activation codes, firewall ports, and guided device onboarding"} -->
# Getting Started with OrbiNMS

## Five-Minute Quickstart Checklist
New to OrbiNMS? Follow these four steps in order to take your ISP network from zero to live monitoring without guesswork:
1. Activate your operator account using your one-time activation code on the Sign-In screen (`Activate Account` tab) and choose your login password.
2. Permit OrbiNMS server traffic on your OLT, router, and firewall ACLs (`UDP 161` for SNMP polling, `ICMP` for Ping, `UDP 162` for SNMP Traps, and optional `TCP 22` for CLI/SSH).
3. Click **Guided Add Device** in the left sidebar (or **Guided Setup** on any device page) to test live connectivity first and add your first OLT or router.
4. Configure Telegram personal alerts, notification rules, or pair the Android mobile app under **Admin & Settings**.

## Required Firewall and NAT Ports
If your devices sit behind a firewall or router ACL, allow traffic between the OrbiNMS monitoring server and your managed equipment:

| Port / Protocol | Direction | Purpose | Required When |
| :--- | :--- | :--- | :--- |
| `ICMP Echo` | OrbiNMS -> Device | Availability and latency ms | Recommended for all modes |
| `UDP 161` (SNMP) | OrbiNMS -> Device | CPU, RAM, optical dBm, ONUs, traffic graphs | SNMP RO / RW / CLI modes |
| `UDP 162` (Traps) | Device -> OrbiNMS | Instant LOS, Dying Gasp, linkUp/linkDown traps | Optional instant trap events |
| `UDP 514` (Syslog) | Device -> OrbiNMS | Real-time syslog event log streaming | Optional syslog diagnostics |
| `TCP 22` (SSH) | OrbiNMS -> Device | CLI backup, OLT/RouterOS SSH automation | Only in `SNMP + CLI` mode |
| `TCP 80/443/8080/8291` | Reference only | Web GUI / WinBox quick-launch port stored on card | Optional |

> **Tip for Devices Behind NAT:** Always test your public IP + forwarded UDP port using **Test Connection & Auto-Detect** inside Step 4 of the Guided Device Wizard before saving.

## First-Time Account Activation Flow
When the platform administrator registers your company and user account, you receive a single-use code shaped like `ORBI-XXXX-XXXX`.
- Open the OrbiNMS Sign-In page and select **Activate Account**.
- Enter your registered email, your one-time activation code, and create a password of at least 8 characters.
- Once redeemed, the code is permanently consumed and you are logged straight into your private company NOC workspace.

## Using the Guided Device Setup Wizard
The **Guided Add Device** wizard replaces complex standalone forms with 5 progressive steps:
- **Step 1 (Device Type):** Pick OLT, Router, MikroTik CCR, Switch, Firewall, Wireless AP, Server, UPS, or **Auto-Detect by IP**.
- **Step 2 (Brand & Support Tier):** Pick your vendor and immediately see whether it is **Verified** or **Beta**.
- **Step 3 (Monitoring Mode):** Choose *Ping Only*, *SNMP Read-Only*, *SNMP Read+Write*, or *SNMP + CLI/SSH*.
- **Step 4 (Credentials & Live Preflight):** Pick a saved Credential Profile (Vault) or enter secrets manually, read vendor CLI instructions on the right, and click **Test Connection & Auto-Detect**.
- **Step 5 (Save & Monitor):** Review summary details and start polling. Ping status arrives within 15 seconds; optical and traffic charts appear after 1-2 poll cycles (60 seconds).
