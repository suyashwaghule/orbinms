<!-- doc: {"slug": "auto-discovery-and-gis", "category": "Discovery & GIS", "order": 5, "subtitle": "Reusable Credential Vault profiles, subnet sweep scanning, topology mapping, and GIS fiber routes"} -->
# Auto-Discovery, Credential Vault & GIS Topology

## Reusable Credential Profiles (Vault)
Instead of re-typing SNMP communities and SSH credentials on every OLT, switch, or router:
- Save encrypted **Credential Profiles** once inside Step 4 of the Guided Device Wizard (`Save these credentials as a reusable profile`) or under **Auto-Discovery -> SNMP Profiles**.
- Profiles store encrypted SNMPv1/v2c RO & RW communities, SNMPv3 Auth/Priv credentials, SSH port/username/password, and default monitoring mode.
- Profiles are strictly company-isolated (`tenant_id`), and plaintext secrets are never sent back to browser APIs.

## Launching a Subnet Auto-Discovery Scan
1. Open **Auto-Discovery** (`portals/network/auto-discovery.html`).
2. Add or verify an **SNMP Credential Profile** containing your network's RO community.
3. Click **Start Scan & Jobs**, enter target IP/CIDR (e.g., `10.10.0.0/24` or `103.153.167.64/29`), pick scan methods (`ICMP`, `SNMP`, `LLDP`, `CDP`, `Bridge-MIB`, `ARP`), and launch.
4. Discovered hosts appear with Vendor, Model, Confidence %, and `Verified` / `Beta` support badges.
5. Click **Monitor (`+`)** to open the guided monitoring modal where you confirm Device Type and credentials before importing into active monitoring (or click **Unmonitor** anytime to revert cleanly without deleting historical topology links).

## L2/L3 Isometric Topology & GIS Fiber Map
- **Isometric Hardware Topology:** Automatically builds upstream/downstream links using confirmed LLDP (`1.0.8802.1.1.2`), CDP, ARP, and Bridge-MIB FDB correlations.
- **GIS & Fiber Map:** Plot POPs, fiber junctions/splitters (`1:8`, `1:16`, `1:32`), and duct routes linked to OLT PON ports so Mass LOS outages highlight affected streets and splice enclosures on the map.
