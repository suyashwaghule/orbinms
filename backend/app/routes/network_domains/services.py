"""External Transit & Cloud Service monitoring routes (extracted from monolithic network.py)."""

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required
from sqlalchemy import func

from app import db, limiter
from app.models_network import NetworkDevice, NetworkIncident
from app.monitoring.v2.snmp_client import SNMPClient
from app.routes.auth_utils import (
    apply_device_tenant_scope,
    get_current_authenticated_user,
    permission_required,
)
from .common import register_network_tenant_guard

logger = logging.getLogger(__name__)
services_bp = Blueprint("network_services", __name__)
register_network_tenant_guard(services_bp)


@services_bp.route("/services", methods=["GET"])
@jwt_required()
def get_services():
    """Retrieve list of external cloud & transit services monitored on ping basis."""
    try:
        query = apply_device_tenant_scope(
            NetworkDevice.query.filter(
                NetworkDevice.is_deleted == False,
                func.lower(NetworkDevice.device_type) == "service",
            ),
            NetworkDevice,
        )

        status = request.args.get("status")
        if status:
            query = query.filter(func.upper(NetworkDevice.status) == status.upper())

        search = request.args.get("search")
        if search:
            query = query.filter(
                (NetworkDevice.name.ilike(f"%{search}%")) |
                (NetworkDevice.ip_address.ilike(f"%{search}%")) |
                (NetworkDevice.role.ilike(f"%{search}%")) |
                (NetworkDevice.vendor.ilike(f"%{search}%")) |
                (NetworkDevice.location.ilike(f"%{search}%"))
            )

        sort_by = request.args.get("sort_by", "id")
        sort_dir = request.args.get("sort_dir", "asc")
        col = getattr(NetworkDevice, sort_by, NetworkDevice.id)
        query = query.order_by(col.desc() if sort_dir == "desc" else col.asc())

        services = query.all()
        return jsonify([s.to_dict() for s in services]), 200
    except Exception as e:
        logger.error(f"[Services Error] get_services failed: {e}", exc_info=True)
        return jsonify({"error": "Failed to retrieve cloud services due to an internal server error", "message": "Internal Server Error"}), 500


@services_bp.route("/services/seed-defaults", methods=["POST"])
@jwt_required()
@permission_required("network:write")
def seed_default_services():
    """Optional admin endpoint to load the 5 standard cloud monitors if empty."""
    try:
        default_services = [
            NetworkDevice(
                name="Google DNS & Cloud",
                ip_address="8.8.8.8",
                device_type="service",
                vendor="Google",
                model="Google Anycast Edge",
                role="Public DNS & Cloud Reachability",
                management_port=53,
                location="Global Anycast (AS15169)",
                site="Google Edge Mumbai / Global",
                status="ONLINE",
                last_response_time_ms=32.0,
                description="Primary Google Anycast DNS and transit reachability test.",
                created_at=datetime.utcnow(),
            ),
            NetworkDevice(
                name="Microsoft Azure Cloud",
                ip_address="4.2.2.2",
                device_type="service",
                vendor="Microsoft",
                model="Azure Global Anycast",
                role="Enterprise Cloud & Transit",
                management_port=53,
                location="Global Anycast (AS8075)",
                site="Microsoft Central India / Global",
                status="ONLINE",
                last_response_time_ms=54.0,
                description="Microsoft Level3/Azure Anycast DNS and cloud backbone gateway.",
                created_at=datetime.utcnow(),
            ),
            NetworkDevice(
                name="Cloudflare Anycast",
                ip_address="1.1.1.1",
                device_type="service",
                vendor="Cloudflare",
                model="Cloudflare 1.1.1.1 / Warp",
                role="Global CDN & Recursive DNS",
                management_port=53,
                location="Global Edge (AS13335)",
                site="Cloudflare Edge Mumbai",
                status="ONLINE",
                last_response_time_ms=6.0,
                description="Ultra-fast global recursive resolver and edge CDN routing.",
                created_at=datetime.utcnow(),
            ),
            NetworkDevice(
                name="Akamai Edge CDN",
                ip_address="akamai.com",
                device_type="service",
                vendor="Akamai",
                model="Akamai Intelligent Platform",
                role="Global Content Delivery Network",
                management_port=443,
                location="Global Edge (AS20940)",
                site="Akamai Edge Mumbai",
                status="ONLINE",
                last_response_time_ms=140.0,
                description="Global content distribution network and edge security delivery.",
                created_at=datetime.utcnow(),
            ),
            NetworkDevice(
                name="Hurricane Electric (BGP / HE.net)",
                ip_address="216.218.130.2",
                device_type="service",
                vendor="HE.net",
                model="BGP Route Server / Looking Glass",
                role="Tier 1 BGP Transit Backbone",
                management_port=23,
                location="Fremont, CA (AS6939 Peering)",
                site="Hurricane Electric Global Core",
                status="ONLINE",
                last_response_time_ms=145.0,
                description="Tier 1 BGP transit backbone, global IPv6/IPv4 peering reachability.",
                created_at=datetime.utcnow(),
            ),
        ]
        cur_user = get_current_authenticated_user()
        caller_tenant = getattr(cur_user, "tenant_id", None) if cur_user else None
        added = []
        for s in default_services:
            s.tenant_id = caller_tenant
            if not NetworkDevice.query.filter_by(ip_address=s.ip_address, device_type="service", tenant_id=caller_tenant, is_deleted=False).first():
                db.session.add(s)
                added.append(s.name)
        db.session.commit()
        return jsonify({"success": True, "added": added}), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Services Error] seed_default_services failed: {e}", exc_info=True)
        return jsonify({"error": "Failed to seed default services due to an internal server error", "message": "Internal Server Error"}), 500


@services_bp.route("/services", methods=["POST"])
@jwt_required()
@permission_required("network:write")
def create_service():
    """Register a new external transit or cloud service."""
    try:
        data = request.get_json(silent=True) or {}
        name = (data.get("name") or "").strip()
        ip_address = (data.get("ip_address") or data.get("host") or "").strip()

        if not name or not ip_address:
            return jsonify({"error": "Service Name and Host/IP are required."}), 400

        cur_user = get_current_authenticated_user()
        caller_tenant = getattr(cur_user, "tenant_id", None) if cur_user else None
        existing = NetworkDevice.query.filter_by(ip_address=ip_address, tenant_id=caller_tenant, is_deleted=False).first()
        if existing:
            return jsonify({"error": f"Service with host {ip_address} already exists ({existing.name})."}), 400

        service = NetworkDevice(
            tenant_id=caller_tenant,
            name=name,
            ip_address=ip_address,
            device_type="service",
            vendor=(data.get("vendor") or "Generic").strip(),
            model=(data.get("model") or "").strip(),
            role=(data.get("role") or "Cloud Transit / Service").strip(),
            management_port=int(data.get("management_port", 443) or 443),
            location=(data.get("location") or "").strip(),
            site=(data.get("site") or "").strip(),
            status=(data.get("status") or "ONLINE").upper(),
            description=(data.get("description") or "").strip(),
            created_at=datetime.utcnow(),
        )
        db.session.add(service)
        db.session.commit()
        return jsonify(service.to_dict()), 201
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Services Error] create_service failed: {e}", exc_info=True)
        return jsonify({"error": "Failed to create service due to an internal server error", "message": "Internal Server Error"}), 500


@services_bp.route("/services/<int:id>", methods=["GET"])
@jwt_required()
def get_service(id):
    service = NetworkDevice.query.filter_by(id=id, device_type="service", is_deleted=False).first_or_404()
    return jsonify(service.to_dict()), 200


@services_bp.route("/services/<int:id>", methods=["PUT"])
@jwt_required()
@permission_required("network:write")
def update_service(id):
    service = NetworkDevice.query.filter_by(id=id, device_type="service", is_deleted=False).first_or_404()
    data = request.get_json(silent=True) or {}
    if "name" in data and data["name"]:
        service.name = data["name"].strip()
    if "ip_address" in data and data["ip_address"]:
        new_ip = data["ip_address"].strip()
        if new_ip != service.ip_address:
            dup = NetworkDevice.query.filter_by(ip_address=new_ip, tenant_id=service.tenant_id, is_deleted=False).first()
            if dup:
                return jsonify({"error": f"Service with host {new_ip} already exists"}), 400
            service.ip_address = new_ip
    if "vendor" in data:
        service.vendor = data["vendor"].strip()
    if "model" in data:
        service.model = data["model"].strip()
    if "role" in data:
        service.role = data["role"].strip()
    if "management_port" in data:
        service.management_port = int(data["management_port"] or 443)
    if "location" in data:
        service.location = data["location"].strip()
    if "site" in data:
        service.site = data["site"].strip()
    if "status" in data:
        service.status = data["status"].upper()
    if "description" in data:
        service.description = data["description"].strip()

    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Network Error] update_service commit failed: {e}", exc_info=True)
        return jsonify({"error": "Failed to update service"}), 500
    return jsonify(service.to_dict()), 200


@services_bp.route("/services/<int:id>", methods=["DELETE"])
@jwt_required()
@permission_required("network:write")
def delete_service(id):
    service = NetworkDevice.query.filter_by(id=id, device_type="service", is_deleted=False).first_or_404()
    db.session.delete(service)
    try:
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        logger.error(f"[Network Error] delete_service commit failed: {e}", exc_info=True)
        return jsonify({"error": "Failed to delete service"}), 500
    return jsonify({"success": True, "message": f'Service "{service.name}" deleted successfully'}), 200


@services_bp.route("/services/<int:id>/ping", methods=["POST"])
@jwt_required()
@permission_required("network:read")
def ping_service(id):
    """Test reachability and response latency of an external service via ICMP & TCP."""
    service = NetworkDevice.query.filter_by(id=id, device_type="service", is_deleted=False).first_or_404()
    host = service.ip_address.strip()
    port = service.management_port or 443

    icmp_ok, icmp_ms, _ = SNMPClient.ping_icmp(host, timeout_ms=1500)
    tcp_ok, tcp_ms, _ = (False, 0.0, "") if icmp_ok else SNMPClient.check_tcp_port(host, port=port, timeout=1.5)

    is_online = icmp_ok or tcp_ok
    latency = icmp_ms if icmp_ok else (tcp_ms if tcp_ok else 0.0)

    now = datetime.utcnow()
    service.last_polled_at = now
    service.last_response_time_ms = latency
    alert_triggered = False

    if is_online:
        service.status = "ONLINE"
        service.last_online_at = now
        service.consecutive_failures = 0
        service.consecutive_successes = (service.consecutive_successes or 0) + 1
        service.last_packet_loss = 0.0
    else:
        service.status = "OFFLINE"
        service.last_offline_at = now
        service.consecutive_failures = (service.consecutive_failures or 0) + 1
        service.consecutive_successes = 0
        service.last_packet_loss = 100.0
        alert_triggered = True
        try:
            incident = NetworkIncident(
                tenant_id=service.tenant_id,
                incident_number=f"INC-SRV-{int(time.time())}",
                title=f"Service DOWN Alert: {service.name}",
                description=f"Ping check to {service.name} ({service.ip_address}) timed out. Packet loss 100%.",
                severity="critical",
                status="open",
                device_name=service.name,
                started_at=now,
            )
            db.session.add(incident)
        except Exception:
            db.session.rollback()

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        return jsonify({"error": "Failed to save service status"}), 500
    return jsonify({
        "success": True,
        "online": is_online,
        "status": service.status,
        "latency_ms": latency,
        "alert_triggered": alert_triggered,
        "message": f"{service.name} is {'ONLINE (' + str(latency) + 'ms)' if is_online else 'DOWN / OFFLINE'}",
        "service": service.to_dict(),
    }), 200


@services_bp.route("/services/ping-all", methods=["POST", "GET"])
@limiter.limit("10 per minute")
@jwt_required()
@permission_required("network:read")
def ping_all_services():
    """Ping all external services in parallel and return real-time statuses and down alerts."""
    services = apply_device_tenant_scope(
        NetworkDevice.query.filter(NetworkDevice.is_deleted == False, NetworkDevice.device_type == "service"),
        NetworkDevice,
    ).all()
    if not services:
        return jsonify({"success": True, "total": 0, "online": 0, "offline": 0, "services": [], "down_services": []}), 200

    def _probe_service(srv_id, host, port):
        icmp_ok, icmp_ms, _ = SNMPClient.ping_icmp(host, timeout_ms=1500)
        tcp_ok, tcp_ms, _ = (False, 0.0, "") if icmp_ok else SNMPClient.check_tcp_port(host, port=port or 443, timeout=1.5)
        is_online = icmp_ok or tcp_ok
        latency = icmp_ms if icmp_ok else (tcp_ms if tcp_ok else 0.0)
        return srv_id, is_online, latency

    futures = []
    with ThreadPoolExecutor(max_workers=min(10, len(services) or 1)) as executor:
        for s in services:
            futures.append(executor.submit(_probe_service, s.id, s.ip_address.strip(), s.management_port or 443))

    results_map = {}
    for f in futures:
        try:
            srv_id, is_online, latency = f.result(timeout=4.5)
            results_map[srv_id] = (is_online, latency)
        except Exception:
            pass

    online_count = 0
    offline_count = 0
    down_services = []
    now = datetime.utcnow()

    for s in services:
        if s.id in results_map:
            is_online, latency = results_map[s.id]
            s.last_polled_at = now
            s.last_response_time_ms = latency
            if is_online:
                s.status = "ONLINE"
                s.last_online_at = now
                s.consecutive_failures = 0
                s.last_packet_loss = 0.0
                online_count += 1
            else:
                s.status = "OFFLINE"
                s.last_offline_at = now
                s.consecutive_failures = (s.consecutive_failures or 0) + 1
                s.last_packet_loss = 100.0
                offline_count += 1
                down_services.append(s.name)

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        return jsonify({"error": "Failed to save service ping statuses"}), 500
    return jsonify({
        "success": True,
        "total": len(services),
        "online": online_count,
        "offline": offline_count,
        "down_services": down_services,
        "services": [s.to_dict() for s in services],
    }), 200


@services_bp.route("/services/<int:id>/simulate-down", methods=["POST"])
@jwt_required()
@permission_required("network:write")
def simulate_service_down(id):
    """Simulate a service going DOWN to test in-app alert, sound, and push notification."""
    service = NetworkDevice.query.filter_by(id=id, device_type="service", is_deleted=False).first_or_404()
    service.status = "OFFLINE"
    service.last_response_time_ms = 0.0
    service.last_packet_loss = 100.0
    service.last_offline_at = datetime.utcnow()
    service.consecutive_failures = (service.consecutive_failures or 0) + 1

    try:
        incident = NetworkIncident(
            tenant_id=service.tenant_id,
            incident_number=f"INC-SIM-{int(time.time())}",
            title=f"[SIMULATED] Service DOWN: {service.name}",
            description="Simulated outage triggered for testing operator alert notification.",
            severity="critical",
            status="open",
            device_name=service.name,
            started_at=datetime.utcnow(),
        )
        db.session.add(incident)
    except Exception:
        db.session.rollback()

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        return jsonify({"error": "Failed to update simulated outage"}), 500
    return jsonify({
        "success": True,
        "status": "OFFLINE",
        "alert_triggered": True,
        "message": f"SIMULATION: {service.name} marked as DOWN! Notification broadcast triggered.",
        "service": service.to_dict(),
    }), 200
