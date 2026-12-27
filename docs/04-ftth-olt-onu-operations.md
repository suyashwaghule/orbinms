<!-- doc: {"slug": "ftth-olt-onu-operations", "category": "FTTH & PON", "order": 4, "subtitle": "GPON optical dBm thresholds, LOS vs Dying Gasp, ONU diagnostics, and one-time walk capture"} -->
# FTTH OLT & ONU Operations Guide

## Optical Power Ranges & Health Thresholds (GPON / EPON)
Optical Receive Power (`Rx dBm`) at the subscriber ONU determines link stability:
- **Optimal (`-8 dBm` to `-24 dBm`):** Healthy optical margin. Stable low packet loss.
- **High Signal Overload (`> -8 dBm`):** Laser receiver saturation risk; check attenuators or short patch cords.
- **Warning Margin (`-24.1 dBm` to `-27 dBm`):** Degraded splice, dirty connector, or macro-bend in drop fiber. Dispatch preventive maintenance before outage.
- **Critical Weak Signal (`< -27 dBm`):** High BER, packet drops, and imminent link flap / LOS.

## Understanding ONU Offline Reasons
OrbiNMS separates physical fiber cuts from subscriber power outages:
- **Power Off / Dying Gasp (`Dying Gasp`):** The ONU sent an IEEE 802.3ah / ITU-T G.984 Dying Gasp message right as AC/DC power was lost. Meaning: customer unplugged or local electricity outage — **not a fiber cut**.
- **LOS (Loss of Signal):** Sudden loss of optical carrier without Dying Gasp. Meaning: drop cable break, broken patch cord, unplugged fiber pigtail, or failed ONU laser.
- **Mass LOS (PON Outage Grouping):** When multiple ONUs on the same PON port drop into `LOS` simultaneously, OrbiNMS collapses noisy individual alarms into a single **Mass LOS** event pointing to the affected OLT + PON port + splitter/trunk segment.

## How ONUs Are Monitored & Controlled
Subscriber ONUs do not require public IPs or SNMP agents on their WAN/LAN interface. OrbiNMS polls and provisions ONUs strictly through their parent OLT using GPON OMCI or EPON OAM SNMP MIBs. Always add and verify the parent OLT first, then manage subscribers from **ONU Operations**.

## One-Time Per-OLT SNMP Walk Capture
To expand `Verified` support across all 14+ OLT vendors:
- When you register a reachable OLT (or click **Send Walk to OrbiNMS** inside OLT Details), OrbiNMS captures one read-only walk of `1.3.6.1.2.1.1` and the OLT enterprise OID subtree.
- SNMP community secrets (`RO`/`RW`) are automatically redacted before saving.
- Strictly capped at **1 submission per OLT** (`409 Conflict` if attempted twice) so your production OLT is never hammered repeatedly.
