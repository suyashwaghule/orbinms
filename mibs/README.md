# OrbiNMS Vendor-Wise SNMP MIB & OID Repository

Consolidated, deduplicated, and vendor-organized SNMP MIBs, resolved numeric OIDs, trap/notification definitions, and curated network monitoring assets extracted from six upstream repositories.

## Source Repositories Analyzed

| Repository | Contents | Contribution to `mibs/` |
|---|---|---|
| `cisco/cisco-mibs` | Official Cisco SMIv1/v2 MIBs (`v1/`, `v2/`, `ucs-mibs/`, `ucs-C-Series-mibs/`, `sdwan/`, `ME1200-MIBS/`, `IE1000-MIBS/`, `STRATIX2500-MIBS/`), `.oid` lookup tables, `.traps` files, `supportlists/`, `app_notes/` | 3,504 MIBs scanned; 16,813 `.oid` entries & 1,731 `.traps` entries parsed; `oid/`, `traps/`, `supportlists/`, and docs preserved in `vendors/cisco/extra/` |
| `opensolutions/OSS_SNMP` | Production PHP SNMP library with curated monitoring OID constants (`src/OSS_SNMP/MIBS/*.php`) and vendor OS/model fingerprinting rules (`src/OSS_SNMP/Platforms/vendor_*.php`) | Curated monitoring OIDs extracted into `monitoring_oids.json` & `_catalog/monitoring_essential_oids.json`; PHP MIB & platform fingerprint classes copied to `extra/oss_snmp/` |
| `remetremet/SNMP-OIDs` | Hardware-tested Markdown OID tables (`OIDs/*.md`) for switches, LTE routers, and printers | Parsed into `monitoring_oids.json` & `_catalog/monitoring_essential_oids.json`; source `.md` files copied to `vendors/<vendor>/extra/snmp_oids/` |
| `netdisco/netdisco-mibs` | Curated NMS MIB collection across 114 vendor directories + `rfc/`, `EXTRAS/indexes/`, and `EXTRAS/reports/*_oids` CSVs | 4,837 MIBs scanned; 436,992 additional OIDs loaded from `EXTRAS/reports/*_oids`; indexes copied to `_catalog/netdisco_indexes/` |
| `pysnmp/mibs` (`src/vendor`) | PySMI-validated SMI MIB corpus across 331 vendor directories, `index-frozen.csv`, `mib-sources.json`, and IANA PEN registries | 6,935 MIBs scanned (prioritized for SMI compliance); `pen_registry.csv`, `enterprise_arcs.txt`, `pysnmp_index_frozen.csv`, `pysnmp_mib_sources.json` copied to `_catalog/` |
| `mjuenema/SNMP-MIBs` (`mibs`) | Broad vendor & standard MIB archive (~537 directories + root MIBs) and precompiled PySMI JSON (`scripts/mibs.json.bz2`) | 10,826 MIBs scanned; 493,217 precompiled MIB objects loaded from `scripts/mibs.json.bz2` |

## Directory Structure

```text
mibs/
├── README.md
├── _standards/                          # Standard RFC / IETF / IANA / IEEE / Other MIBs
│   ├── rfc/                             # 528 RFC / IETF MIB files (.mib)
│   ├── iana/                            # 17 IANA registry MIB files (.mib)
│   ├── ieee/                            # 26 IEEE 802.1 / 802.3 / LLDP MIB files (.mib)
│   ├── other/                           # 67 ATM Forum, DOCSIS, SFLOW, T11, etc. MIB files (.mib)
│   ├── extra/oss_snmp/                  # Standard OSS_SNMP MIB classes (IF, Bridge, Entity, BGP, LLDP, etc.)
│   ├── standard_oids.json               # 42,577 resolved standard OIDs
│   └── standard_traps.json              # Standard trap/notification OIDs
├── _catalog/                            # Global cross-vendor indexes & registries
│   ├── repo_analysis.json               # Extraction metrics & source summary
│   ├── vendor_index.json                # All 520 vendor slugs, PENs, MIB/OID/trap counts, sources
│   ├── enterprise_oid_map.json          # 1.3.6.1.4.1.<PEN> -> vendor & IANA organization
│   ├── monitoring_essential_oids.json   # 488 curated monitoring OIDs (OSS_SNMP + SNMP-OIDs)
│   ├── trap_oids.json                   # 81,895 trap/notification OIDs across all vendors
│   ├── oid_index.tsv                    # Fast tab-separated index of all 1,661,148 OIDs
│   ├── pen_registry.csv                 # IANA Private Enterprise Number snapshot
│   ├── enterprise_arcs.txt              # Observed enterprise PEN arcs
│   ├── pysnmp_index_frozen.csv          # PySNMP module-to-OID prefix index
│   ├── pysnmp_mib_sources.json          # PySNMP MIB source metadata
│   └── netdisco_indexes/                # Netdisco mib_index.txt, rfclist, ianalist
└── vendors/
    └── <vendor_slug>/                   # Normalized lowercase vendor folder (520 folders)
        ├── mibs/                        # Deduplicated canonical ASN.1 MIB files (<MODULE>.mib)
        ├── oids.json                    # Resolved OIDs (oid, symbol, module, nodetype, syntax, access, status)
        ├── traps.json                   # Notification/trap OIDs (if present)
        ├── monitoring_oids.json         # Curated monitoring OIDs from OSS_SNMP / SNMP-OIDs (if present)
        └── extra/                       # Vendor-specific artifacts (.oid, .traps, supportlists, oss_snmp, snmp_oids)
```

## Extraction Summary

- **Total Canonical MIB Files**: **11,632** (638 standard MIBs + 10,994 vendor MIBs, deduplicated from 26,102 scanned MIB files)
- **Total Vendor Folders**: **520** (including `_unsorted` with 48 legacy/unclassified MIBs)
- **Total Resolved OIDs**: **1,661,148** (42,577 standard OIDs + 1,618,571 vendor OIDs)
- **Total Trap / Notification OIDs**: **81,895**
- **Curated Monitoring OIDs**: **488** (`OSS_SNMP` constants + `SNMP-OIDs` device tables)
- **Total Files / Disk Size**: 14,547 files (~1,450 MB)

## Usage Examples

### Lookup an OID in the global index (PowerShell / Python)
```powershell
Select-String -Path "mibs\_catalog\oid_index.tsv" -Pattern "1\.3\.6\.1\.4\.1\.9\.9\.109\.1\.1\.1\.1\.3"
```

### Load a vendor's OIDs or traps in Python
```python
import json

with open("mibs/vendors/cisco/oids.json", encoding="utf-8") as f:
    cisco_oids = json.load(f)

with open("mibs/vendors/mikrotik/traps.json", encoding="utf-8") as f:
    mikrotik_traps = json.load(f)
```

### Use with `net-snmp` / `pysmi`
Point `MIBDIRS` to `mibs/_standards/rfc;mibs/_standards/iana;mibs/_standards/ieee;mibs/vendors/<vendor>/mibs`.
