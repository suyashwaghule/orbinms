"""Enterprise Phase 4 Routes: Pollers, M2M API Keys, ITSM/Billing Webhooks, Probes, Topology, SLA/P95 PDF, Branding, Sandbox & LCO Overview."""

import os
import secrets
from datetime import datetime, timedelta
from flask import Blueprint, Response, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from app import db
from app.models_network import (
    ApiKey,
    NetworkDevice,
    OLTOnu,
    PollerNode,
    SyntheticProbe,
    TenantBranding,
    TopologyLink,
    WebhookIntegration,
)
from app.monitoring.v2.probes_and_topology import discover_device_topology, execute_synthetic_probe
from app.monitoring.v2.sla_reports import compute_sla_summary, render_sla_pdf_bytes, seed_sandbox_demo_topology
from app.routes.auth_utils import (
    admin_required,
    apply_device_tenant_scope,
    auth_or_apikey_required,
    can_access_device,
    get_current_authenticated_user,
    hash_api_key,
)
from app.services_webhooks import WebhookDispatcher, process_billing_lifecycle_event

enterprise_bp = Blueprint("network_enterprise", __name__)


# ===========================================================================
# Distributed Pollers & HA Coordination
# ===========================================================================

@enterprise_bp.route("/pollers", methods=["GET"])
@auth_or_apikey_required("network:read")
def list_pollers():
    from app.monitoring.v2.scheduler import monitoring_scheduler
    nodes = PollerNode.query.filter_by(is_deleted=False).order_by(PollerNode.last_heartbeat.desc()).all()
    return jsonify({
        "success": True,
        "local_scheduler": monitoring_scheduler.get_status(),
        "pollers": [n.to_dict() for n in nodes],
    }), 200


@enterprise_bp.route("/pollers/heartbeat", methods=["POST"])
@auth_or_apikey_required("network:write")
def poller_heartbeat():
    from app.monitoring.v2.distributed_lock import DistributedCoordinator
    from flask import current_app
    data = request.get_json(silent=True) or {}
    node_id = str(data.get("node_id") or "").strip() or None
    coord = DistributedCoordinator(node_id=node_id)
    node = coord.heartbeat(
        current_app._get_current_object(),
        workers=int(data.get("workers", 8) or 8),
        site_scope=data.get("site_scope"),
        region=str(data.get("region", "default") or "default"),
        metrics=data.get("metrics"),
    )
    return jsonify({"success": True, "poller": node}), 200


@enterprise_bp.route("/pollers/claim", methods=["POST"])
@auth_or_apikey_required("network:write")
def poller_claim_device():
    from app.monitoring.v2.distributed_lock import DistributedCoordinator
    from flask import current_app
    data = request.get_json(silent=True) or {}
    device_id = data.get("device_id")
    node_id = str(data.get("node_id") or "").strip() or None
    ttl = int(data.get("ttl_seconds", 90) or 90)
    if not device_id:
        return jsonify({"error": "device_id is required"}), 400
    coord = DistributedCoordinator(node_id=node_id)
    acquired = coord.acquire_device_lease(current_app._get_current_object(), int(device_id), ttl_seconds=ttl)
    return jsonify({"success": True, "device_id": int(device_id), "node_id": coord.node_id, "acquired": acquired, "lock_backend": coord.backend_name}), 200


# ===========================================================================
# Scoped M2M API Keys
# ===========================================================================

@enterprise_bp.route("/api-keys", methods=["GET"])
@jwt_required()
@admin_required()
def list_api_keys():
    keys = ApiKey.query.filter_by(is_deleted=False).order_by(ApiKey.created_at.desc()).all()
    return jsonify({"success": True, "api_keys": [k.to_dict() for k in keys]}), 200


@enterprise_bp.route("/api-keys", methods=["POST"])
@jwt_required()
@admin_required()
def create_api_key():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "name is required"}), 400

    raw_secret = f"orbi_live_{secrets.token_urlsafe(24)}"
    uid = get_jwt_identity()
    expires_days = data.get("expires_days")
    exp_dt = (datetime.utcnow() + timedelta(days=int(expires_days))) if expires_days else None

    row = ApiKey(
        name=name[:100],
        key_prefix=raw_secret[:14],
        key_hash=hash_api_key(raw_secret),
        tenant_id=(str(data["tenant_id"]).strip() if data.get("tenant_id") else None),
        created_by=int(uid) if uid and str(uid).isdigit() else None,
        expires_at=exp_dt,
    )
    row.scopes = data.get("scopes") or ["network:read", "network:write"]
    row.allowed_sites = data.get("allowed_sites") or []
    db.session.add(row)
    db.session.commit()
    return jsonify({
        "success": True,
        "api_key": row.to_dict(),
        "plaintext_token": raw_secret,
        "warning": "Store this token now; it will not be shown again.",
    }), 201


@enterprise_bp.route("/api-keys/<int:key_id>", methods=["DELETE"])
@jwt_required()
@admin_required()
def revoke_api_key(key_id):
    row = ApiKey.query.filter_by(id=key_id, is_deleted=False).first_or_404()
    row.revoked = True
    row.is_active = False
    db.session.commit()
    return jsonify({"success": True, "revoked_id": key_id}), 200


# ===========================================================================
# ITSM Webhooks & ISP Billing Lifecycle Hooks
# ===========================================================================

@enterprise_bp.route("/webhooks", methods=["GET"])
@auth_or_apikey_required("network:read")
def list_webhooks():
    hooks = WebhookIntegration.query.filter_by(is_deleted=False).order_by(WebhookIntegration.created_at.desc()).all()
    return jsonify({
        "success": True,
        "connectors": list(WebhookDispatcher.SUPPORTED_CONNECTORS),
        "webhooks": [h.to_dict() for h in hooks],
    }), 200


@enterprise_bp.route("/webhooks", methods=["POST"])
@jwt_required()
@admin_required()
def create_webhook():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name") or "").strip()
    target_url = str(data.get("target_url") or "").strip()
    ctype = str(data.get("connector_type") or "generic").strip().lower()
    if not name or not target_url:
        return jsonify({"error": "name and target_url are required"}), 400
    if ctype not in WebhookDispatcher.SUPPORTED_CONNECTORS:
        return jsonify({"error": f"connector_type must be one of {WebhookDispatcher.SUPPORTED_CONNECTORS}"}), 400

    hook = WebhookIntegration(
        name=name[:100],
        connector_type=ctype,
        target_url=target_url[:500],
        secret_token=data.get("secret_token") or None,
        tenant_id=(str(data["tenant_id"]).strip() if data.get("tenant_id") else None),
    )
    hook.events = data.get("events") or ["*"]
    db.session.add(hook)
    db.session.commit()
    return jsonify({"success": True, "webhook": hook.to_dict()}), 201


@enterprise_bp.route("/webhooks/<int:hook_id>/test", methods=["POST"])
@jwt_required()
@admin_required()
def test_webhook(hook_id):
    hook = WebhookIntegration.query.filter_by(id=hook_id, is_deleted=False).first_or_404()
    payload = request.get_json(silent=True) or {
        "title": "OrbiNMS Diagnostic Webhook Event",
        "severity": "warning",
        "device_name": "TEST-OLT-01",
    }
    res = WebhookDispatcher.deliver_single(hook, "diagnostic.test", payload)
    return jsonify({"success": res.get("delivered", False), "delivery": res, "webhook": hook.to_dict()}), (200 if res.get("delivered") else 502)


@enterprise_bp.route("/webhooks/<int:hook_id>", methods=["DELETE"])
@jwt_required()
@admin_required()
def delete_webhook(hook_id):
    hook = WebhookIntegration.query.filter_by(id=hook_id, is_deleted=False).first_or_404()
    hook.is_deleted = True
    db.session.commit()
    return jsonify({"success": True}), 200


@enterprise_bp.route("/webhooks/billing/event", methods=["POST"])
@auth_or_apikey_required("network:write")
def billing_lifecycle_webhook():
    """Inbound Billing/CRM hook (WHMCS/Splynx): disconnect suspended PPPoE sessions or reactivate ONUs."""
    user = get_current_authenticated_user()
    data = request.get_json(silent=True) or {}
    actor = getattr(user, "name", None) or "billing-api"
    res = process_billing_lifecycle_event(data, actor_name=actor)
    return jsonify(res), (200 if res.get("success") else 400)


# ===========================================================================
# Synthetic Probes (HTTP/TCP/DNS/TLS) & LLDP/CDP Topology Graph
# ===========================================================================

@enterprise_bp.route("/probes", methods=["GET"])
@auth_or_apikey_required("network:read")
def list_probes():
    user = get_current_authenticated_user()
    q = SyntheticProbe.query.filter_by(is_deleted=False)
    if user and getattr(user, "tenant_id", None):
        q = q.filter((SyntheticProbe.tenant_id == user.tenant_id) | (SyntheticProbe.tenant_id.is_(None)))
    probes = q.order_by(SyntheticProbe.id.desc()).all()
    return jsonify({"success": True, "probes": [p.to_dict() for p in probes]}), 200


@enterprise_bp.route("/probes", methods=["POST"])
@auth_or_apikey_required("network:write")
def create_probe():
    user = get_current_authenticated_user()
    data = request.get_json(silent=True) or {}
    name = str(data.get("name") or "").strip()
    target = str(data.get("target") or "").strip()
    ptype = str(data.get("probe_type") or "http").strip().lower()
    if not name or not target:
        return jsonify({"error": "name and target are required"}), 400
    if ptype not in ("http", "tcp", "dns", "tls"):
        return jsonify({"error": "probe_type must be http, tcp, dns, or tls"}), 400

    probe = SyntheticProbe(
        name=name[:120],
        probe_type=ptype,
        target=target[:300],
        expected_status=int(data.get("expected_status", 200) or 200),
        tls_warn_days=int(data.get("tls_warn_days", 14) or 14),
        interval_seconds=int(data.get("interval_seconds", 60) or 60),
        tenant_id=data.get("tenant_id") or getattr(user, "tenant_id", None),
    )
    db.session.add(probe)
    db.session.commit()
    if data.get("run_immediately"):
        execute_synthetic_probe(probe, commit=True)
    return jsonify({"success": True, "probe": probe.to_dict()}), 201


@enterprise_bp.route("/probes/<int:probe_id>/run", methods=["POST"])
@auth_or_apikey_required("network:write")
def run_probe_now(probe_id):
    probe = SyntheticProbe.query.filter_by(id=probe_id, is_deleted=False).first_or_404()
    res = execute_synthetic_probe(probe, commit=True)
    return jsonify({"success": True, "probe": res}), 200


@enterprise_bp.route("/probes/<int:probe_id>", methods=["DELETE"])
@auth_or_apikey_required("network:write")
def delete_probe(probe_id):
    probe = SyntheticProbe.query.filter_by(id=probe_id, is_deleted=False).first_or_404()
    probe.is_deleted = True
    db.session.commit()
    return jsonify({"success": True}), 200


@enterprise_bp.route("/topology", methods=["GET"])
@auth_or_apikey_required("network:read")
def get_topology_graph():
    devs = apply_device_tenant_scope(NetworkDevice.query.filter_by(is_deleted=False), NetworkDevice).all()
    dev_ids = {d.id for d in devs}
    links = TopologyLink.query.filter_by(is_deleted=False).all()
    scoped_links = [l.to_dict() for l in links if not dev_ids or l.source_device_id in dev_ids]
    nodes = [{
        "id": d.id,
        "name": d.name,
        "ip_address": d.ip_address,
        "vendor": d.vendor,
        "device_type": d.device_type,
        "status": d.status,
        "site": d.site,
        "parent_device_id": d.parent_device_id,
    } for d in devs]
    return jsonify({"success": True, "nodes": nodes, "links": scoped_links}), 200


@enterprise_bp.route("/topology/discover", methods=["POST"])
@auth_or_apikey_required("network:write")
def trigger_lldp_discovery():
    data = request.get_json(silent=True) or {}
    dev_id = data.get("device_id")
    if not dev_id:
        return jsonify({"error": "device_id is required"}), 400
    dev = NetworkDevice.query.filter_by(id=int(dev_id), is_deleted=False).first_or_404()
    if not can_access_device(dev):
        return jsonify({"error": "Forbidden"}), 403
    discovered = discover_device_topology(dev, commit=True)
    return jsonify({"success": True, "device_id": dev.id, "links": discovered}), 200


# ===========================================================================
# Executive SLA Calculator, 95th-Percentile & ReportLab Compliance PDF
# ===========================================================================

@enterprise_bp.route("/sla/summary", methods=["GET"])
@auth_or_apikey_required("network:read")
def get_sla_summary_api():
    days = int(request.args.get("days", 30) or 30)
    target = float(request.args.get("target_sla", 99.95) or 99.95)
    devs = apply_device_tenant_scope(NetworkDevice.query.filter_by(is_deleted=False), NetworkDevice).all()
    summary = compute_sla_summary(days=days, target_sla_pct=target, device_ids=[d.id for d in devs])
    return jsonify({"success": True, **summary}), 200


@enterprise_bp.route("/sla/report.pdf", methods=["GET"])
@auth_or_apikey_required("network:read")
def download_sla_pdf():
    days = int(request.args.get("days", 30) or 30)
    target = float(request.args.get("target_sla", 99.95) or 99.95)
    user = get_current_authenticated_user()
    tenant_key = getattr(user, "tenant_id", None) or "default"
    brand = TenantBranding.query.filter_by(tenant_key=tenant_key, is_deleted=False).first() or TenantBranding.query.filter_by(tenant_key="default", is_deleted=False).first()
    devs = apply_device_tenant_scope(NetworkDevice.query.filter_by(is_deleted=False), NetworkDevice).all()
    summary = compute_sla_summary(days=days, target_sla_pct=target, device_ids=[d.id for d in devs])
    pdf_bytes = render_sla_pdf_bytes(summary, brand.to_dict() if brand else None)
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="orbinms_sla_{days}d.pdf"'},
    )


# ===========================================================================
# White-Label Branding, LCO Optical Read-Only View & One-Click Sandbox Demo
# ===========================================================================

@enterprise_bp.route("/branding", methods=["GET"])
def get_branding():
    tenant_key = (request.args.get("tenant_key") or "default").strip()
    brand = TenantBranding.query.filter_by(tenant_key=tenant_key, is_deleted=False).first()
    if not brand and tenant_key != "default":
        brand = TenantBranding.query.filter_by(tenant_key="default", is_deleted=False).first()
    return jsonify({
        "success": True,
        "branding": brand.to_dict() if brand else {
            "tenant_key": tenant_key,
            "org_name": "OrbiNMS",
            "primary_color": "#fc012e",
            "logo_url": "/assets/images/joitex-icon.png",
            "support_email": "noc@orbinms.local",
            "footer_text": "Carrier Optical & IP Network Operations",
            "custom_domain": "",
        },
    }), 200


@enterprise_bp.route("/branding", methods=["PUT"])
@jwt_required()
@admin_required()
def update_branding():
    data = request.get_json(silent=True) or {}
    tenant_key = str(data.get("tenant_key") or "default").strip()[:64]
    brand = TenantBranding.query.filter_by(tenant_key=tenant_key, is_deleted=False).first()
    if not brand:
        brand = TenantBranding(tenant_key=tenant_key)
        db.session.add(brand)
    for field in ("org_name", "primary_color", "logo_url", "support_email", "footer_text", "custom_domain"):
        if field in data:
            setattr(brand, field, data[field])
    db.session.commit()
    return jsonify({"success": True, "branding": brand.to_dict()}), 200


@enterprise_bp.route("/demo/seed", methods=["POST"])
@jwt_required()
@admin_required()
def seed_sandbox_demo_api():
    return jsonify({"success": True, **seed_sandbox_demo_topology()}), 200


@enterprise_bp.route("/lco/overview", methods=["GET"])
@auth_or_apikey_required("network:read")
def lco_franchisee_overview():
    """Tenant / LCO-scoped read-only optical health portal summary."""
    user = get_current_authenticated_user()
    devs = apply_device_tenant_scope(NetworkDevice.query.filter_by(is_deleted=False), NetworkDevice).all()
    dev_ids = [d.id for d in devs]
    onus = OLTOnu.query.filter(OLTOnu.is_deleted == False, OLTOnu.olt_id.in_(dev_ids)).all() if dev_ids else []
    online_onus = sum(1 for o in onus if (o.status or "").upper() == "ONLINE")
    low_rx = sum(1 for o in onus if o.rx_power_dbm is not None and o.rx_power_dbm <= -26.0)
    return jsonify({
        "success": True,
        "tenant_id": getattr(user, "tenant_id", None) or "global",
        "allowed_sites": getattr(user, "allowed_sites", None) or [],
        "device_count": len(devs),
        "total_onus": len(onus),
        "online_onus": online_onus,
        "low_rx_warning_count": low_rx,
        "onus": [{
            "id": o.id,
            "olt_id": o.olt_id,
            "serial_number": o.serial_number,
            "customer_name": o.customer_name,
            "status": o.status,
            "rx_power_dbm": o.rx_power_dbm,
            "vlan_id": o.vlan_id,
        } for o in onus[:200]],
    }), 200
