"""Fast SQLite-backed MIB, OID, Enterprise PEN, and Trap Catalog Service for OrbiNMS."""

import csv
import json
import logging
import os
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("orbinms.monitoring.mib_catalog")

_DEFAULT_CATALOG_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "mibs", "_catalog")
)

_CRITICAL_TRAP_WORDS = (
    "down", "fail", "fault", "critical", "fatal", "los", "dying", "overheat",
    "thermal", "trip", "alarm", "err", "exceed", "lost", "disconnect", "poweroff",
    "outage", "breach", "attack", "tamper",
)
_WARNING_TRAP_WORDS = (
    "warn", "high", "low", "degrad", "flap", "threshold", "congestion",
    "mismatch", "retry", "drop", "change", "reboot", "warm", "minor",
)
_CLEAR_TRAP_WORDS = ("up", "clear", "recover", "normal", "online", "restor", "ok")

WRITABLE_ACCESS_MODES = frozenset({"read-write", "read-create", "write-only"})
READ_ONLY_ACCESS_MODES = frozenset({"read-only", "not-accessible", "accessible-for-notify"})

_FALLBACK_CORE_OIDS: Tuple[Dict[str, Any], ...] = (
    {"oid": "1.3.6.1.2.1.1.4", "module": "SNMPv2-MIB", "symbol": "sysContact", "vendor": "standard", "nodetype": "scalar", "syntax": "DisplayString", "access": "read-write"},
    {"oid": "1.3.6.1.2.1.1.5", "module": "SNMPv2-MIB", "symbol": "sysName", "vendor": "standard", "nodetype": "scalar", "syntax": "DisplayString", "access": "read-write"},
    {"oid": "1.3.6.1.2.1.1.6", "module": "SNMPv2-MIB", "symbol": "sysLocation", "vendor": "standard", "nodetype": "scalar", "syntax": "DisplayString", "access": "read-write"},
    {"oid": "1.3.6.1.2.1.2.2.1.7", "module": "IF-MIB", "symbol": "ifAdminStatus", "vendor": "standard", "nodetype": "column", "syntax": "INTEGER", "access": "read-write"},
    {"oid": "1.3.6.1.2.1.2.2.1.10", "module": "IF-MIB", "symbol": "ifInOctets", "vendor": "standard", "nodetype": "column", "syntax": "Counter32", "access": "read-only"},
    {"oid": "1.3.6.1.2.1.31.1.1.1.18", "module": "IF-MIB", "symbol": "ifAlias", "vendor": "standard", "nodetype": "column", "syntax": "DisplayString", "access": "read-write"},
    {"oid": "1.3.6.1.2.1.105.1.1.1.3", "module": "POWER-ETHERNET-MIB", "symbol": "pethPsePortAdminEnable", "vendor": "standard", "nodetype": "column", "syntax": "TruthValue", "access": "read-write"},
    {"oid": "1.3.6.1.4.1.318.1.1.4.4.2.1.3", "module": "PowerNet-MIB", "symbol": "sPDUOutletCtl", "vendor": "apc", "nodetype": "column", "syntax": "INTEGER", "access": "read-write"},
)


def infer_trap_severity(symbol: str, default: str = "info") -> str:
    """Infer operational alert severity from a MIB trap/notification symbol name."""
    s = (symbol or "").lower()
    if any(w in s for w in _CRITICAL_TRAP_WORDS):
        return "critical"
    if any(w in s for w in _WARNING_TRAP_WORDS):
        return "warning"
    if any(w in s for w in _CLEAR_TRAP_WORDS):
        return "info"
    return default


class MibCatalogService:
    """Thread-safe lookup, search, and write-validation service over OrbiNMS mibs/_catalog/."""

    def __init__(self, catalog_dir: Optional[str] = None, db_path: Optional[str] = None):
        self.catalog_dir = os.path.abspath(catalog_dir or _DEFAULT_CATALOG_DIR)
        self.db_path = db_path or os.path.join(self.catalog_dir, "mib_catalog.sqlite")
        self._lock = threading.Lock()
        self._vendor_index: Optional[Dict[str, Any]] = None
        self._enterprise_map: Optional[Dict[str, Any]] = None
        self._repo_analysis: Optional[Dict[str, Any]] = None
        self._monitoring_essential: Optional[Dict[str, Any]] = None

    def _load_json_cached(self, attr: str, filename: str, default: Any) -> Any:
        cached = getattr(self, attr)
        if cached is not None:
            return cached
        with self._lock:
            cached = getattr(self, attr)
            if cached is not None:
                return cached
            path = os.path.join(self.catalog_dir, filename)
            if os.path.exists(path):
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                except Exception as exc:
                    logger.warning("Failed to load %s: %s", path, exc)
                    data = default
            else:
                data = default
            setattr(self, attr, data)
            return data

    def _get_vendor_index(self) -> Dict[str, Any]:
        return self._load_json_cached("_vendor_index", "vendor_index.json", {})

    def _get_enterprise_map(self) -> Dict[str, Any]:
        return self._load_json_cached("_enterprise_map", "enterprise_oid_map.json", {})

    def _get_repo_analysis(self) -> Dict[str, Any]:
        return self._load_json_cached("_repo_analysis", "repo_analysis.json", {})

    def _get_monitoring_essential(self) -> Dict[str, Any]:
        return self._load_json_cached("_monitoring_essential", "monitoring_essential_oids.json", {})

    def is_available(self) -> bool:
        return os.path.exists(self.db_path) or os.path.exists(os.path.join(self.catalog_dir, "oid_index.tsv"))

    def ensure_index(self, force_rebuild: bool = False) -> bool:
        """Build SQLite index from oid_index.tsv and trap_oids.json if missing or stale."""
        tsv_path = os.path.join(self.catalog_dir, "oid_index.tsv")
        traps_path = os.path.join(self.catalog_dir, "trap_oids.json")
        if not os.path.exists(tsv_path) and not os.path.exists(traps_path):
            return False

        with self._lock:
            if not force_rebuild and os.path.exists(self.db_path) and os.path.getsize(self.db_path) > 0:
                tsv_mtime = os.path.getmtime(tsv_path) if os.path.exists(tsv_path) else 0.0
                db_mtime = os.path.getmtime(self.db_path)
                if db_mtime >= tsv_mtime:
                    return True

            tmp_path = self.db_path + ".tmp"
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

            os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
            conn = sqlite3.connect(tmp_path)
            try:
                cur = conn.cursor()
                cur.execute("PRAGMA journal_mode=OFF")
                cur.execute("PRAGMA synchronous=OFF")
                cur.execute("PRAGMA temp_store=MEMORY")
                cur.execute(
                    """
                    CREATE TABLE oids (
                        oid TEXT NOT NULL,
                        oid_len INTEGER NOT NULL,
                        module TEXT NOT NULL,
                        symbol TEXT NOT NULL,
                        symbol_lc TEXT NOT NULL,
                        vendor TEXT NOT NULL,
                        nodetype TEXT NOT NULL,
                        syntax TEXT NOT NULL,
                        access TEXT NOT NULL
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE traps (
                        oid TEXT NOT NULL,
                        symbol TEXT NOT NULL,
                        symbol_lc TEXT NOT NULL,
                        module TEXT NOT NULL,
                        vendor TEXT NOT NULL,
                        nodetype TEXT NOT NULL,
                        status TEXT NOT NULL,
                        severity TEXT NOT NULL
                    )
                    """
                )

                if os.path.exists(tsv_path):
                    batch: List[Tuple[Any, ...]] = []
                    with open(tsv_path, "r", encoding="utf-8", errors="ignore") as f:
                        reader = csv.reader(f, delimiter="\t")
                        header = next(reader, None)
                        for row in reader:
                            if len(row) < 6:
                                continue
                            oid_s = row[0].strip().lstrip(".")
                            if not oid_s:
                                continue
                            mod_sym = row[1]
                            if "::" in mod_sym:
                                mod, sym = mod_sym.split("::", 1)
                            else:
                                mod, sym = "", mod_sym
                            batch.append((
                                oid_s,
                                oid_s.count(".") + 1,
                                mod,
                                sym,
                                sym.lower(),
                                row[2].strip(),
                                row[3].strip().lower(),
                                row[4].strip(),
                                row[5].strip().lower(),
                            ))
                            if len(batch) >= 20000:
                                cur.executemany(
                                    "INSERT INTO oids VALUES (?,?,?,?,?,?,?,?,?)", batch
                                )
                                batch.clear()
                    if batch:
                        cur.executemany("INSERT INTO oids VALUES (?,?,?,?,?,?,?,?,?)", batch)
                else:
                    # Seed essential core RFC & PDU writable/RO OIDs when full 180MB oid_index.tsv is absent (e.g. CI)
                    core_rows = [
                        (
                            r["oid"], r["oid"].count(".") + 1, r["module"], r["symbol"],
                            r["symbol"].lower(), r["vendor"], r["nodetype"], r["syntax"], r["access"]
                        )
                        for r in _FALLBACK_CORE_OIDS
                    ]
                    cur.executemany("INSERT INTO oids VALUES (?,?,?,?,?,?,?,?,?)", core_rows)

                if os.path.exists(traps_path):
                    with open(traps_path, "r", encoding="utf-8", errors="ignore") as f:
                        tdata = json.load(f)
                    trap_batch: List[Tuple[str, ...]] = []
                    for t in tdata.get("traps", []):
                        oid_s = str(t.get("oid", "")).strip().lstrip(".")
                        sym = str(t.get("symbol", "")).strip()
                        if not oid_s or not sym:
                            continue
                        trap_batch.append((
                            oid_s,
                            sym,
                            sym.lower(),
                            str(t.get("module", "")),
                            str(t.get("vendor", "")),
                            str(t.get("nodetype", "")),
                            str(t.get("status", "")),
                            infer_trap_severity(sym),
                        ))
                    if trap_batch:
                        cur.executemany(
                            "INSERT INTO traps VALUES (?,?,?,?,?,?,?,?)", trap_batch
                        )

                cur.execute("CREATE INDEX idx_oids_oid ON oids(oid)")
                cur.execute("CREATE INDEX idx_oids_vendor_acc ON oids(vendor, access)")
                cur.execute("CREATE INDEX idx_oids_sym_lc ON oids(symbol_lc)")
                cur.execute("CREATE INDEX idx_traps_oid ON traps(oid)")
                cur.execute("CREATE INDEX idx_traps_vendor ON traps(vendor)")
                cur.execute("CREATE INDEX idx_traps_sym_lc ON traps(symbol_lc)")
                conn.commit()
            finally:
                conn.close()

            if os.path.exists(self.db_path):
                os.replace(tmp_path, self.db_path)
            else:
                os.rename(tmp_path, self.db_path)
            return True

    def _connect(self) -> Optional[sqlite3.Connection]:
        if not self.ensure_index():
            return None
        conn = sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def lookup_oid(self, oid: str, max_trim: int = 4) -> Optional[Dict[str, Any]]:
        """Resolve a numeric OID (exact or stripping up to `max_trim` instance sub-IDs)."""
        clean = (oid or "").strip().lstrip(".")
        if not clean:
            return None
        conn = self._connect()
        if conn is None:
            return None
        try:
            parts = clean.split(".")
            cur = conn.cursor()
            for trim in range(0, min(max_trim + 1, len(parts))):
                candidate = ".".join(parts[: len(parts) - trim])
                row = cur.execute(
                    "SELECT oid, module, symbol, vendor, nodetype, syntax, access FROM oids WHERE oid = ? "
                    "ORDER BY CASE WHEN module IN ('IF-MIB','SNMPv2-MIB','IP-MIB','ENTITY-MIB','ENTITY-SENSOR-MIB','BRIDGE-MIB','Q-BRIDGE-MIB','HOST-RESOURCES-MIB','LLDP-MIB','BGP4-MIB','OSPF-MIB') THEN 0 "
                    "WHEN module LIKE 'RFC1%' THEN 2 ELSE 1 END LIMIT 1",
                    (candidate,),
                ).fetchone()
                if row:
                    # Prefer scalar/objecttype variable at parent when a .0 alias is an untyped objectidentity (e.g. sysUpTimeInstance)
                    if (
                        trim == 0
                        and clean.endswith(".0")
                        and not row["access"]
                        and row["nodetype"] in ("objectidentity", "objectidentifier", "node")
                        and len(parts) > 1
                    ):
                        parent_row = cur.execute(
                            "SELECT oid, module, symbol, vendor, nodetype, syntax, access FROM oids WHERE oid = ? "
                            "AND access != '' ORDER BY CASE WHEN module IN ('IF-MIB','SNMPv2-MIB','IP-MIB','ENTITY-MIB','ENTITY-SENSOR-MIB','BRIDGE-MIB','Q-BRIDGE-MIB','HOST-RESOURCES-MIB','LLDP-MIB','BGP4-MIB','OSPF-MIB') THEN 0 ELSE 1 END LIMIT 1",
                            (".".join(parts[:-1]),),
                        ).fetchone()
                        if parent_row:
                            row = parent_row
                            trim = 1
                    suffix = ".".join(parts[len(parts) - trim:]) if trim > 0 else ""
                    return {
                        "oid": row["oid"],
                        "requested_oid": clean,
                        "instance_suffix": suffix,
                        "module": row["module"],
                        "symbol": row["symbol"],
                        "fq_name": f"{row['module']}::{row['symbol']}" if row["module"] else row["symbol"],
                        "vendor": row["vendor"],
                        "nodetype": row["nodetype"],
                        "syntax": row["syntax"],
                        "access": row["access"],
                        "writable": row["access"] in WRITABLE_ACCESS_MODES,
                    }
            return None
        finally:
            conn.close()

    def lookup_trap(self, trap_oid: str) -> Optional[Dict[str, Any]]:
        """Resolve a trap/notification OID to module, symbol, vendor, and inferred severity."""
        clean = (trap_oid or "").strip().lstrip(".")
        if not clean:
            return None
        conn = self._connect()
        if conn is None:
            return None
        try:
            row = conn.execute(
                "SELECT oid, symbol, module, vendor, nodetype, status, severity FROM traps WHERE oid = ? LIMIT 1",
                (clean,),
            ).fetchone()
            if not row:
                return None
            return dict(row)
        finally:
            conn.close()

    def resolve_enterprise(self, sys_object_id: str) -> Optional[Dict[str, Any]]:
        """Resolve sysObjectID (1.3.6.1.4.1.<PEN>...) to vendor & IANA organization."""
        clean = (sys_object_id or "").strip().lstrip(".")
        if not clean.startswith("1.3.6.1.4.1."):
            return None
        parts = clean.split(".")
        if len(parts) < 7 or not parts[6].isdigit():
            return None
        prefix = f"1.3.6.1.4.1.{parts[6]}"
        ent_map = self._get_enterprise_map()
        if prefix in ent_map:
            return ent_map[prefix]
        return {"pen": int(parts[6]), "vendor": "", "iana_org": ""}

    def validate_write_target(
        self, oid: str, value: Any = None, value_type: Optional[str] = None
    ) -> Tuple[bool, Dict[str, Any], str]:
        """
        Validate an SNMP SET target OID against MIB metadata.
        Returns (allowed: bool, metadata: dict, reason: str).
        """
        info = self.lookup_oid(oid, max_trim=3)
        if not info:
            return True, {
                "known": False,
                "oid": (oid or "").strip().lstrip("."),
                "access": "unknown",
                "syntax": value_type or "",
            }, ""

        acc = (info.get("access") or "").lower()
        if acc in READ_ONLY_ACCESS_MODES:
            return False, {**info, "known": True}, (
                f"OID {info['fq_name']} ({info['oid']}) has access '{acc}' and is not writable"
            )
        return True, {**info, "known": True}, ""

    def search_oids(
        self,
        query: str = "",
        vendor: str = "",
        access: str = "",
        nodetype: str = "",
        writable_only: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> Dict[str, Any]:
        """Search indexed MIB OIDs by OID prefix, symbol, module, vendor, or access mode."""
        limit = min(max(int(limit or 50), 1), 200)
        offset = max(int(offset or 0), 0)
        conn = self._connect()
        if conn is None:
            q_l = (query or "").strip().lower()
            v_l = (vendor or "").strip().lower()
            acc_l = (access or "").strip().lower()
            matched = []
            for row in _FALLBACK_CORE_OIDS:
                is_w = row["access"] in WRITABLE_ACCESS_MODES
                if writable_only and not is_w:
                    continue
                if acc_l and row["access"] != acc_l:
                    continue
                if v_l and row["vendor"] != v_l:
                    continue
                if q_l and q_l not in row["symbol"].lower() and q_l not in row["module"].lower() and not row["oid"].startswith(q_l.lstrip(".")):
                    continue
                matched.append({
                    **row,
                    "fq_name": f"{row['module']}::{row['symbol']}",
                    "writable": is_w,
                })
            return {"total": len(matched), "items": matched[offset:offset + limit], "limit": limit, "offset": offset}

        where = []
        params: List[Any] = []
        q = (query or "").strip().lstrip(".")
        if q:
            if q[0].isdigit() and "." in q:
                where.append("oid LIKE ?")
                params.append(f"{q}%")
            else:
                q_lc = q.lower()
                where.append("(symbol_lc LIKE ? OR module LIKE ? OR oid LIKE ?)")
                params.extend([f"%{q_lc}%", f"%{q}%", f"{q}%"])

        if vendor:
            where.append("vendor = ?")
            params.append(vendor.strip().lower())
        if nodetype:
            where.append("nodetype = ?")
            params.append(nodetype.strip().lower())
        if writable_only:
            where.append("access IN ('read-write', 'read-create', 'write-only')")
        elif access:
            where.append("access = ?")
            params.append(access.strip().lower())

        clause = (" WHERE " + " AND ".join(where)) if where else ""
        try:
            cur = conn.cursor()
            total = cur.execute(f"SELECT COUNT(*) FROM oids{clause}", params).fetchone()[0]
            rows = cur.execute(
                f"SELECT oid, module, symbol, vendor, nodetype, syntax, access "
                f"FROM oids{clause} ORDER BY oid_len ASC, oid ASC LIMIT ? OFFSET ?",
                params + [limit, offset],
            ).fetchall()
            items = [
                {
                    "oid": r["oid"],
                    "module": r["module"],
                    "symbol": r["symbol"],
                    "fq_name": f"{r['module']}::{r['symbol']}" if r["module"] else r["symbol"],
                    "vendor": r["vendor"],
                    "nodetype": r["nodetype"],
                    "syntax": r["syntax"],
                    "access": r["access"],
                    "writable": r["access"] in WRITABLE_ACCESS_MODES,
                }
                for r in rows
            ]
            return {"total": total, "items": items, "limit": limit, "offset": offset}
        finally:
            conn.close()

    def search_traps(
        self, query: str = "", vendor: str = "", limit: int = 50, offset: int = 0
    ) -> Dict[str, Any]:
        """Search indexed trap/notification OIDs across vendors."""
        limit = min(max(int(limit or 50), 1), 200)
        offset = max(int(offset or 0), 0)
        conn = self._connect()
        if conn is None:
            q_l = (query or "").strip().lower()
            v_l = (vendor or "").strip().lower()
            acc_l = (access or "").strip().lower()
            matched = []
            for row in _FALLBACK_CORE_OIDS:
                is_w = row["access"] in WRITABLE_ACCESS_MODES
                if writable_only and not is_w:
                    continue
                if acc_l and row["access"] != acc_l:
                    continue
                if v_l and row["vendor"] != v_l:
                    continue
                if q_l and q_l not in row["symbol"].lower() and q_l not in row["module"].lower() and not row["oid"].startswith(q_l.lstrip(".")):
                    continue
                matched.append({
                    **row,
                    "fq_name": f"{row['module']}::{row['symbol']}",
                    "writable": is_w,
                })
            return {"total": len(matched), "items": matched[offset:offset + limit], "limit": limit, "offset": offset}

        where = []
        params: List[Any] = []
        q = (query or "").strip().lstrip(".")
        if q:
            if q[0].isdigit() and "." in q:
                where.append("oid LIKE ?")
                params.append(f"{q}%")
            else:
                where.append("(symbol_lc LIKE ? OR module LIKE ?)")
                params.extend([f"%{q.lower()}%", f"%{q}%"])
        if vendor:
            where.append("vendor = ?")
            params.append(vendor.strip().lower())

        clause = (" WHERE " + " AND ".join(where)) if where else ""
        try:
            cur = conn.cursor()
            total = cur.execute(f"SELECT COUNT(*) FROM traps{clause}", params).fetchone()[0]
            rows = cur.execute(
                f"SELECT oid, symbol, module, vendor, nodetype, status, severity "
                f"FROM traps{clause} ORDER BY vendor ASC, oid ASC LIMIT ? OFFSET ?",
                params + [limit, offset],
            ).fetchall()
            return {
                "total": total,
                "items": [dict(r) for r in rows],
                "limit": limit,
                "offset": offset,
            }
        finally:
            conn.close()

    def list_vendors(self, search: str = "", limit: int = 200, offset: int = 0) -> Dict[str, Any]:
        """List normalized vendors from vendor_index.json sorted by OID count."""
        vi = self._get_vendor_index()
        items = list(vi.values())
        s = (search or "").strip().lower()
        if s:
            items = [
                v for v in items
                if s in v.get("vendor", "").lower()
                or any(s == str(p) for p in v.get("pens", []))
            ]
        items.sort(key=lambda x: (-int(x.get("oid_count", 0)), -int(x.get("mib_count", 0))))
        total = len(items)
        limit = min(max(int(limit or 200), 1), 600)
        offset = max(int(offset or 0), 0)
        return {"total": total, "items": items[offset: offset + limit], "limit": limit, "offset": offset}

    def get_summary(self) -> Dict[str, Any]:
        """Return overall MIB/OID corpus summary and SQLite index readiness."""
        ra = dict(self._get_repo_analysis())
        ra["index_ready"] = os.path.exists(self.db_path)
        ra["catalog_dir"] = self.catalog_dir
        ra["essential_buckets"] = {k: len(v) for k, v in self._get_monitoring_essential().items()}
        return ra


mib_catalog = MibCatalogService()
