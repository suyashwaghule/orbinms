<!-- doc: {"slug": "guarded-snmp-write", "category": "Control & Security", "order": 6, "subtitle": "Safe Read-Write SNMP SET actions, Dry-Run previews, PoE toggles, ONU reboots, and audit logs"} -->
# Guarded SNMP Write (RW) & Audit Safety

## Why SNMP Write Privilege Is Locked by Default
Monitoring (`SNMP RO`) never modifies device state. Enabling remote control (`port shut/no-shut`, `ifAlias` description edits, switched PDU outlet toggle, PoE power cycling, or ONU reboot) requires **three explicit safety layers**:
1. **Operator RBAC Permission:** User must hold `network:write` (or specific `network:reboot_onu` privilege).
2. **Per-Device Safety Lock (`write_privilege_enabled`):** Must be explicitly enabled on the device (or selected via `SNMP Read + Write` in Step 3 of the Guided Setup Wizard) along with a valid Read-Write community.
3. **Pre/Post SNMP Verification + Immutable Audit Log:** Every SET command runs a pre-GET, performs the SET (unless `dry_run=true`), verifies post-GET state, and records old/new values, operator identity, reason, and status inside `device_write_audit_logs`.

## Using Dry-Run Mode Before Live Changes
Before bouncing an uplink port or toggling PoE on a tower switch:
- Use the **Dry-Run** toggle inside Switch / Router / Firewall / Power / ONU inspectors (`POST ...` with `"dry_run": true`).
- OrbiNMS reads the live current OID value (`old_value`), logs a `dry_run` audit record, and previews the exact change without sending an SNMP SET packet.

## Where to Review Write Audit Logs
Inspect every `success`, `dry_run`, `blocked`, or `failed` write command inside:
- Each device inspector's **RW Audit Log** tab
- **Admin & Settings -> Ops Workbench -> RW Audit Logs**
- Or ask **Orbi AI**: *"Show last 20 write audit logs"*.
