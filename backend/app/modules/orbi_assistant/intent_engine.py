"""Multi-stage NLU entity extraction and intent scoring engine for Orbi."""

import re
from typing import Any, Dict, List, Optional, Tuple


_IPV4_RE = re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d\d?)\b")
_OID_RE = re.compile(r"\b1\.3\.6\.1(?:\.\d+)+\b")
_MAC_COLON_RE = re.compile(r"\b(?:[0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}\b")
_MAC_DOT_RE = re.compile(r"\b[0-9a-fA-F]{4}\.[0-9a-fA-F]{4}\.[0-9a-fA-F]{4}\b")
_ONU_SERIAL_RE = re.compile(
    r"\b(?:HWTC|ZTEG|VSOL|SYRO|BDCM|CDTC|ALCL|FHTT|GPON|EPON|MONU|TPLG|UBNT)[A-Za-z0-9]{4,14}\b",
    re.IGNORECASE,
)
_QUOTED_NAME_RE = re.compile(r"['\"]([^'\"]{2,60})['\"]")
_WINDOW_RE = re.compile(r"\b(?:last|past)?\s*(\d{1,3})\s*(h|hr|hrs|hour|hours|d|day|days|m|min|mins|minute|minutes)\b", re.IGNORECASE)

VENDOR_ALIASES: Dict[str, str] = {
    "syrotech": "syrotech",
    "vsol": "vsol",
    "v-sol": "vsol",
    "huawei": "huawei",
    "ma5600": "huawei",
    "ma5800": "huawei",
    "zte": "zte",
    "zxa10": "zte",
    "c300": "zte",
    "c320": "zte",
    "bdcom": "bdcom",
    "cdata": "cdata",
    "c-data": "cdata",
    "mikrotik": "mikrotik",
    "routeros": "mikrotik",
    "ccr": "mikrotik",
    "cisco": "cisco",
    "catalyst": "cisco",
    "ubiquiti": "ubiquiti",
    "unifi": "ubiquiti",
    "aruba": "aruba",
    "hp": "aruba",
    "dell": "dell",
    "tp-link": "tplink",
    "tplink": "tplink",
    "fortinet": "fortinet",
    "fortigate": "fortinet",
    "pfsense": "pfsense",
    "apc": "apc",
    "eaton": "eaton",
    "linux": "linux",
    "ubuntu": "linux",
    "windows": "windows",
}

CATEGORY_ALIASES: Dict[str, str] = {
    "olt": "olt",
    "gpon": "olt",
    "epon": "olt",
    "chassis": "olt",
    "pon": "olt",
    "onu": "onu",
    "ont": "onu",
    "subscriber": "onu",
    "switch": "switch",
    "switches": "switch",
    "router": "router",
    "routers": "router",
    "bgp": "router",
    "ospf": "router",
    "firewall": "firewall",
    "firewalls": "firewall",
    "wireless": "wireless",
    "ap": "wireless",
    "wifi": "wireless",
    "ups": "power",
    "power": "power",
    "pdu": "power",
    "server": "server",
    "servers": "server",
    "discovery": "discovery",
    "autodiscovery": "discovery",
    "auto-discovery": "discovery",
}

INTENT_RULES: Dict[str, List[Tuple[str, float]]] = {
    "mib_lookup": [
        ("oid", 3.5),
        ("mib", 3.5),
        ("snmpget", 2.8),
        ("snmpwalk", 2.8),
        ("varbind", 2.8),
        ("trap oid", 3.2),
        ("enterprise", 1.8),
        ("symbol", 2.0),
    ],
    "setup_guide": [
        ("how to", 3.0),
        ("how do i", 3.0),
        ("setup", 3.2),
        ("set up", 3.2),
        ("configure", 3.0),
        ("config", 2.2),
        ("add device", 3.5),
        ("add olt", 3.5),
        ("add switch", 3.5),
        ("add router", 3.5),
        ("enable snmp", 3.4),
        ("snmpv2", 2.6),
        ("snmpv3", 2.6),
        ("community", 2.4),
        ("ssh provision", 2.8),
        ("cli", 2.2),
        ("onboard", 2.8),
        ("zero touch", 2.8),
        ("provision", 2.5),
        ("guide", 2.6),
        ("steps", 2.2),
        ("acl", 2.0),
        ("trap host", 2.6),
    ],
    "root_cause": [
        ("why", 2.6),
        ("root cause", 3.8),
        ("rca", 3.6),
        ("blast radius", 3.8),
        ("caused", 3.0),
        ("reason", 2.5),
        ("went down", 3.2),
        ("dropped", 2.8),
        ("offline", 2.6),
        ("unreachable", 2.8),
        ("flapping", 3.0),
        ("flap", 2.8),
        ("dying gasp", 3.4),
        ("dying_gasp", 3.4),
        ("outage", 3.2),
        ("impact", 2.4),
        ("affected", 2.4),
        ("syslog", 2.3),
        ("trap", 2.0),
        ("what happened", 3.2),
    ],
    "optical_diag": [
        ("optical", 3.5),
        ("rx power", 3.6),
        ("tx power", 3.4),
        ("rx_power", 3.6),
        ("dbm", 3.5),
        ("attenuation", 3.2),
        ("splitter", 2.8),
        ("fiber", 2.6),
        ("laser", 3.2),
        ("bias", 3.0),
        ("los", 2.6),
        ("pon port", 2.8),
        ("pon", 2.0),
        ("onu", 2.4),
        ("ont", 2.4),
        ("signal", 2.6),
        ("weak", 2.4),
        ("degrad", 2.6),
    ],
    "device_health": [
        ("health", 3.2),
        ("status", 2.4),
        ("analyze", 3.0),
        ("analyse", 3.0),
        ("diagnose", 3.2),
        ("check", 2.2),
        ("inspect", 2.6),
        ("cpu", 3.0),
        ("memory", 2.8),
        ("ram", 2.4),
        ("temp", 2.6),
        ("temperature", 2.8),
        ("latency", 2.8),
        ("packet loss", 3.0),
        ("ping", 2.2),
        ("interface", 2.6),
        ("crc", 3.0),
        ("errors", 2.5),
        ("discard", 2.6),
        ("traffic", 2.2),
        ("bandwidth", 2.2),
        ("slow", 2.4),
        ("uptime", 2.2),
        ("details", 1.8),
    ],
    "ipam_services": [
        ("ipam", 3.8),
        ("ip pool", 3.8),
        ("subpool", 3.4),
        ("subnet", 3.2),
        ("cidr", 3.2),
        ("free ip", 3.6),
        ("overlap", 3.4),
        ("duplicate ip", 3.6),
        ("allocation", 2.8),
        ("leased line", 3.6),
        ("circuit", 2.8),
        ("probe", 3.0),
        ("synthetic", 3.2),
        ("ssl", 2.6),
        ("tls", 2.6),
        ("service", 2.0),
    ],
    "discovery_diag": [
        ("discovery miss", 4.2),
        ("missed my device", 4.2),
        ("discovery status", 3.8),
        ("auto-discovery status", 3.8),
        ("discovered device", 3.6),
        ("ready to import", 3.4),
        ("snmp missed", 3.6),
        ("ignored host", 3.4),
        ("scan result", 3.2),
    ],
    "fleet_overview": [
        ("overview", 3.4),
        ("summary", 3.2),
        ("fleet", 3.2),
        ("dashboard", 2.8),
        ("all devices", 3.0),
        ("how many", 2.4),
        ("active alarms", 3.0),
        ("alarms", 2.4),
        ("alerts", 2.4),
        ("incidents", 2.6),
        ("attention", 2.6),
        ("help", 2.0),
        ("capabilities", 2.6),
        ("what can you do", 3.4),
    ],
}

PAGE_CONTEXT_DEFAULTS: Dict[str, Dict[str, Any]] = {
    "olt-details": {"category": "olt", "default_intent": "device_health"},
    "onu-operations": {"category": "onu", "default_intent": "optical_diag"},
    "switches": {"category": "switch", "default_intent": "device_health"},
    "routers": {"category": "router", "default_intent": "device_health"},
    "mikrotik-ccr": {"category": "router", "vendor": "mikrotik", "default_intent": "device_health"},
    "firewalls": {"category": "firewall", "default_intent": "device_health"},
    "wireless": {"category": "wireless", "default_intent": "device_health"},
    "power-ups": {"category": "power", "default_intent": "device_health"},
    "servers": {"category": "server", "default_intent": "device_health"},
    "auto-discovery": {"category": "discovery", "default_intent": "setup_guide"},
    "ip-management": {"default_intent": "ipam_services"},
    "leased-lines": {"default_intent": "ipam_services"},
    "services": {"default_intent": "ipam_services"},
    "alerts": {"default_intent": "fleet_overview"},
    "downtime": {"default_intent": "root_cause"},
    "dashboard": {"default_intent": "fleet_overview"},
}


def _extract_window_hours(text: str) -> int:
    m = _WINDOW_RE.search(text or "")
    if m:
        val = int(m.group(1))
        unit = m.group(2).lower()
        if unit.startswith("d"):
            return min(val * 24, 720)
        if unit.startswith("m"):
            return max(1, (val + 59) // 60)
        return min(max(1, val), 720)
    low = (text or "").lower()
    if "week" in low or "7d" in low:
        return 168
    if "month" in low or "30d" in low:
        return 720
    if "today" in low:
        return 24
    return 24


def _normalize_page_key(context: Optional[Dict[str, Any]]) -> str:
    ctx = context or {}
    raw = str(ctx.get("page") or ctx.get("path") or "").lower()
    for key in PAGE_CONTEXT_DEFAULTS:
        if key in raw:
            return key
    return "dashboard"


def parse_query(message: str, context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Extract entities and rank candidate operational intents for a user message."""
    text = (message or "").strip()
    low = text.lower()
    ctx = context or {}
    page_key = _normalize_page_key(ctx)
    page_defaults = PAGE_CONTEXT_DEFAULTS.get(page_key, {})

    ips = _IPV4_RE.findall(text)
    oids = _OID_RE.findall(text)
    macs = _MAC_COLON_RE.findall(text) + _MAC_DOT_RE.findall(text)
    onu_serials = [m.upper() for m in _ONU_SERIAL_RE.findall(text) if any(ch.isdigit() for ch in m)]
    quoted_names = _QUOTED_NAME_RE.findall(text)

    vendor: Optional[str] = None
    for token, canonical in VENDOR_ALIASES.items():
        if re.search(rf"\b{re.escape(token)}\b", low):
            vendor = canonical
            break
    if not vendor and page_defaults.get("vendor"):
        vendor = page_defaults["vendor"]

    category: Optional[str] = None
    for token, canonical in CATEGORY_ALIASES.items():
        if re.search(rf"\b{re.escape(token)}\b", low):
            category = canonical
            break
    if not category and page_defaults.get("category"):
        category = page_defaults["category"]

    scores: Dict[str, float] = {k: 0.0 for k in INTENT_RULES}
    for intent, patterns in INTENT_RULES.items():
        for phrase, weight in patterns:
            if phrase in low:
                scores[intent] += weight

    # Entity-driven boosts
    if oids:
        scores["mib_lookup"] += 6.0
    if onu_serials:
        scores["optical_diag"] += 3.2
        scores["device_health"] += 1.5
    if ips and scores["setup_guide"] < 2.0 and scores["root_cause"] < 2.0:
        scores["device_health"] += 2.5
    if quoted_names and max(scores.values()) < 2.0:
        scores["device_health"] += 2.0

    # Page context nudge when query is short/general
    default_intent = page_defaults.get("default_intent")
    if default_intent and default_intent in scores:
        scores[default_intent] += 0.6

    # Pick winning intent
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    best_intent, best_score = ranked[0]

    # Greeting / capability check
    if best_score <= 1.2 and any(g in low for g in ("hi", "hello", "hey", "who are you", "orbi")):
        best_intent = "greeting"

    return {
        "raw": text,
        "intent": best_intent,
        "confidence": round(min(1.0, best_score / 8.0), 2),
        "scores": ranked[:3],
        "page_key": page_key,
        "entities": {
            "ips": ips,
            "oids": oids,
            "macs": macs,
            "onu_serials": onu_serials,
            "quoted_names": quoted_names,
            "vendor": vendor,
            "category": category,
            "window_hours": _extract_window_hours(text),
        },
        "context": ctx,
    }
