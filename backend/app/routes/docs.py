"""Documentation Portal & Contextual Micro-Help API backed by unified LocalKnowledgeBase."""

from flask import Blueprint, jsonify, request

from app import db, limiter
from app.models import OnboardingFrictionEvent
from app.modules.orbi_assistant.knowledge_base import kb_store

docs_bp = Blueprint("docs", __name__)

# Maps contextual '?' topic identifiers to canonical docs/<slug>#<anchor> + concise field notes
_CONTEXT_TOPICS = {
    "olt": ("vendor-setup-guides", "syrotech-v-sol-olt-gpon-epon-v1600g0", "OLT Setup & SNMP Guide"),
    "onu": ("ftth-olt-onu-operations", "how-onus-are-monitored-controlled", "ONU Operations & Optical Ranges"),
    "switch": ("vendor-setup-guides", "cisco-ios-catalyst-juniper-junos", "Managed Switch Setup"),
    "router": ("vendor-setup-guides", "cisco-ios-catalyst-juniper-junos", "Router & BGP SNMP Guide"),
    "mikrotik": ("vendor-setup-guides", "mikrotik-ccr-routeros-switches", "MikroTik CCR & Firewall Rules"),
    "firewall": ("vendor-setup-guides", "firewalls-wireless-radios-ups-linux-servers", "Firewall & Trusted Host ACLs"),
    "wireless": ("vendor-setup-guides", "firewalls-wireless-radios-ups-linux-servers", "Wireless & PtP Radios"),
    "power": ("vendor-setup-guides", "firewalls-wireless-radios-ups-linux-servers", "UPS / Rack PDU SNMP Setup"),
    "server": ("vendor-setup-guides", "firewalls-wireless-radios-ups-linux-servers", "Linux / Windows Server SNMP"),
    "discovery": ("auto-discovery-and-gis", "launching-a-subnet-auto-discovery-scan", "Auto-Discovery Subnet Scans"),
    "credential_vault": ("auto-discovery-and-gis", "reusable-credential-profiles-vault", "Credential Vault Profiles"),
    "preflight": ("monitoring-protocols", "smart-preflight-probe-diagnosis-codes", "Smart Preflight Diagnostics"),
    "monitoring_modes": ("monitoring-protocols", "choosing-the-right-monitoring-mode", "Ping vs SNMP RO vs RW vs CLI"),
    "ports_firewall": ("getting-started", "required-firewall-and-nat-ports", "Firewall & NAT Ports Reference"),
    "snmp_rw": ("guarded-snmp-write", "why-snmp-write-privilege-is-locked-by-default", "Guarded SNMP Write & Safety"),
    "optical_power": ("ftth-olt-onu-operations", "optical-power-ranges-health-thresholds-gpon-epon", "GPON Optical dBm Thresholds"),
    "alerts": ("alerts-notifications-mobile", "smart-alarm-hysteresis-mass-los-grouping", "Alerts, Mass LOS & Telegram"),
    "troubleshooting": ("troubleshooting-and-saas-admin", "common-error-fixes", "Troubleshooting Cookbook"),
    "saas_activation": ("getting-started", "first-time-account-activation-flow", "Account Activation & Tenant Privacy"),
}


@docs_bp.route("/index", methods=["GET"])
@limiter.exempt
def get_docs_index():
    books = kb_store.list_docs()
    categories = []
    seen = set()
    for b in books:
        c = b.get("category") or "General"
        if c not in seen:
            seen.add(c)
            categories.append(c)
    return jsonify({"success": True, "total": len(books), "categories": categories, "books": books}), 200


@docs_bp.route("/article/<string:slug>", methods=["GET"])
@limiter.exempt
def get_docs_article(slug: str):
    book = kb_store.get_doc(slug)
    if not book:
        return jsonify({"success": False, "error": f"Documentation book '{slug}' not found"}), 404
    return jsonify({"success": True, "book": book}), 200


@docs_bp.route("/search", methods=["GET"])
@limiter.exempt
def search_docs():
    q = (request.args.get("q") or "").strip()
    if not q:
        return jsonify({"success": True, "query": "", "total": 0, "results": []}), 200
    limit = min(max(int(request.args.get("limit", 12) or 12), 1), 30)
    hits = kb_store.search(q, limit=limit)
    results = []
    for h in hits:
        raw_lines = [ln.strip() for ln in (h.get("content") or "").splitlines() if ln.strip() and not ln.strip().startswith("```")]
        snippet = " ".join(ln.lstrip("-* ").strip() for ln in raw_lines[:2])[:220]
        results.append({
            "slug": h.get("slug") or "",
            "anchor": h.get("anchor") or "",
            "doc": h.get("doc") or "",
            "title": h.get("title") or "",
            "category": h.get("category") or "Docs",
            "source": h.get("source") or "",
            "snippet": snippet,
            "url": f"/portals/docs/index.html?doc={h.get('slug') or ''}#{h.get('anchor') or ''}" if h.get("slug") else "/portals/docs/index.html",
        })
    return jsonify({"success": True, "query": q, "total": len(results), "results": results}), 200


@docs_bp.route("/context/<string:topic_key>", methods=["GET"])
@limiter.exempt
def get_docs_context(topic_key: str):
    key = (topic_key or "olt").strip().lower()
    slug, anchor, title = _CONTEXT_TOPICS.get(key, ("getting-started", "five-minute-quickstart-checklist", "OrbiNMS Quick Guide"))
    book = kb_store.get_doc(slug)
    section = None
    if book and book.get("sections"):
        section = next((s for s in book["sections"] if s["id"] == anchor), None)
        if not section:
            section = book["sections"][0]

    return jsonify({
        "success": True,
        "topic": key,
        "title": title,
        "slug": slug,
        "anchor": section["id"] if section else anchor,
        "book_title": book["title"] if book else title,
        "markdown": section["content"] if section else "",
        "full_doc_url": f"/portals/docs/index.html?doc={slug}#{section['id'] if section else anchor}",
    }), 200


@docs_bp.route("/feedback", methods=["POST"])
@limiter.exempt
def submit_docs_feedback():
    """Record anonymous helpfulness vote for a documentation book."""
    data = request.get_json(silent=True) or {}
    slug = str(data.get("slug") or "").strip().lower()[:96]
    if not slug or kb_store.get_doc(slug) is None:
        return jsonify({"success": False, "error": "Valid documentation slug is required"}), 400
    helpful = bool(data.get("helpful", True))
    ev = OnboardingFrictionEvent(
        event_type="docs_helpful",
        doc_slug=slug,
        helpful=helpful,
        outcome="success" if helpful else "warning",
    )
    db.session.add(ev)
    db.session.commit()
    return jsonify({"success": True, "slug": slug, "helpful": helpful}), 201
