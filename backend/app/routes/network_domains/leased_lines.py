"""Enterprise Leased Line Circuit routes (extracted from monolithic network.py)."""

import logging
from concurrent.futures import ThreadPoolExecutor
from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import jwt_required

from app import db, limiter
from app.models_network import LeasedLine
from app.monitoring.v2.collector import Collector
from app.routes.auth_utils import (
    admin_required,
    apply_device_tenant_scope,
    get_current_authenticated_user,
    permission_required,
)
from .common import register_network_tenant_guard

logger = logging.getLogger(__name__)
leased_lines_bp = Blueprint("network_leased_lines", __name__)
register_network_tenant_guard(leased_lines_bp)


@leased_lines_bp.route("/leased-lines", methods=["GET"])
@jwt_required()
def list_leased_lines():
    """List all enterprise leased lines with their health, latency, and throughput metrics."""
    try:
        base_q = apply_device_tenant_scope(LeasedLine.query.filter(LeasedLine.is_deleted == False), LeasedLine)
        lines = base_q.order_by(LeasedLine.created_at.desc()).all()
        unpolled = [l for l in lines if l.last_polled_at is None or l.status in ("PENDING", "UNKNOWN")]
        if unpolled or request.args.get("auto_ping") == "true":
            target_list = lines if request.args.get("auto_ping") == "true" else unpolled
            app_obj = current_app._get_current_object()
            with ThreadPoolExecutor(max_workers=min(10, len(target_list) or 1)) as ex:
                list(ex.map(lambda item: Collector.poll_leased_line(app_obj, item.id), target_list))
            lines = base_q.order_by(LeasedLine.created_at.desc()).all()

        return jsonify({"items": [l.to_dict() for l in lines], "total": len(lines)}), 200
    except Exception as e:
        logger.error(f"[LeasedLine Error] list_leased_lines failed: {e}", exc_info=True)
        return jsonify({"error": "Failed to list leased lines", "message": "Internal Server Error"}), 500


@leased_lines_bp.route("/leased-lines", methods=["POST"])
@jwt_required()
@permission_required("network:write")
def create_leased_line():
    """Register a new enterprise leased line circuit."""
    data = request.get_json() or {}
    try:
        name = (data.get("name") or "").strip()
        circuit_id = (data.get("circuit_id") or "").strip()
        if not name or not circuit_id:
            return jsonify({"error": "Circuit Name and Circuit ID are required"}), 400

        if LeasedLine.query.filter_by(circuit_id=circuit_id).first():
            return jsonify({"error": f"Circuit ID '{circuit_id}' is already registered"}), 409

        bw_raw = data.get("bandwidth_mbps") or data.get("bandwidth") or 100
        try:
            bw_mbps = int("".join(c for c in str(bw_raw) if c.isdigit()) or 100)
        except Exception:
            bw_mbps = 100

        customer_name = (data.get("customer_name") or data.get("customer") or "").strip() or name
        cur_user = get_current_authenticated_user()
        caller_tenant = getattr(cur_user, "tenant_id", None) if cur_user else None

        line = LeasedLine(
            tenant_id=caller_tenant,
            name=name,
            circuit_id=circuit_id,
            provider=(data.get("provider") or "Tata Teleservices").strip(),
            customer_name=customer_name,
            bandwidth_mbps=bw_mbps,
            endpoint_a=(data.get("endpoint_a") or "Joitex Baner Hub").strip(),
            endpoint_b=(data.get("endpoint_b") or "Customer Location").strip(),
            endpoint_device_id=data.get("endpoint_device_id"),
            ip_address=(data.get("ip_address") or "").strip(),
            port_name=(data.get("port_name") or "sfp-sfpplus1").strip(),
            snmp_community=(data.get("snmp_community") or "public").strip(),
            monitoring_enabled=bool(data.get("monitoring_enabled", True)),
            icmp_enabled=bool(data.get("icmp_enabled", True)),
            snmp_enabled=bool(data.get("snmp_enabled", False)),
            health_interval=int(data.get("health_interval", 15)),
            notes=(data.get("notes") or "").strip(),
            status="UNKNOWN",
        )
        db.session.add(line)
        db.session.commit()
        return jsonify({"success": True, "item": line.to_dict()}), 201
    except Exception as e:
        db.session.rollback()
        logger.error(f"[LeasedLine Error] create_leased_line failed: {e}", exc_info=True)
        return jsonify({"error": "Failed to create leased line", "message": "Internal Server Error"}), 500


@leased_lines_bp.route("/leased-lines/<int:line_id>", methods=["GET"])
@jwt_required()
def get_leased_line(line_id):
    """Retrieve single leased line circuit details."""
    line = LeasedLine.query.get_or_404(line_id)
    return jsonify(line.to_dict()), 200


@leased_lines_bp.route("/leased-lines/<int:line_id>", methods=["PUT"])
@jwt_required()
@permission_required("network:write")
def update_leased_line(line_id):
    """Update enterprise leased line circuit configuration."""
    line = LeasedLine.query.get_or_404(line_id)
    data = request.get_json() or {}
    try:
        for field in [
            "name", "provider", "endpoint_a", "endpoint_b",
            "ip_address", "port_name", "snmp_community", "notes",
        ]:
            if field in data:
                setattr(line, field, str(data[field]).strip())
        if "customer_name" in data:
            line.customer_name = str(data["customer_name"]).strip()
        elif "customer" in data:
            line.customer_name = str(data["customer"]).strip()
        if "bandwidth_mbps" in data:
            try:
                line.bandwidth_mbps = int(data["bandwidth_mbps"])
            except Exception:
                pass
        elif "bandwidth" in data:
            try:
                line.bandwidth_mbps = int("".join(c for c in str(data["bandwidth"]) if c.isdigit()) or 100)
            except Exception:
                pass
        if "endpoint_device_id" in data:
            line.endpoint_device_id = data["endpoint_device_id"]
        if "monitoring_enabled" in data:
            line.monitoring_enabled = bool(data["monitoring_enabled"])
        if "icmp_enabled" in data:
            line.icmp_enabled = bool(data["icmp_enabled"])
        if "snmp_enabled" in data:
            line.snmp_enabled = bool(data["snmp_enabled"])
        if "health_interval" in data:
            line.health_interval = int(data["health_interval"])

        db.session.commit()
        return jsonify({"success": True, "item": line.to_dict()}), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"[LeasedLine Error] update_leased_line failed: {e}", exc_info=True)
        return jsonify({"error": "Failed to update leased line", "message": "Internal Server Error"}), 500


@leased_lines_bp.route("/leased-lines/<int:line_id>", methods=["DELETE"])
@jwt_required()
@admin_required()
def delete_leased_line(line_id):
    """Delete an enterprise leased line circuit."""
    line = LeasedLine.query.get_or_404(line_id)
    try:
        db.session.delete(line)
        db.session.commit()
        return jsonify({"success": True, "message": "Leased line deleted successfully"}), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"[LeasedLine Error] delete_leased_line failed: {e}", exc_info=True)
        return jsonify({"error": "Failed to delete leased line", "message": "Internal Server Error"}), 500


@leased_lines_bp.route("/leased-lines/<int:line_id>/poll", methods=["POST"])
@jwt_required()
@permission_required("network:read")
def poll_leased_line(line_id):
    """Trigger on-demand synchronous health poll for a leased line circuit."""
    line = LeasedLine.query.get_or_404(line_id)
    try:
        Collector.poll_leased_line(current_app._get_current_object(), line.id)
        db.session.refresh(line)
        return jsonify({
            "success": True,
            "item": line.to_dict(),
            "name": line.name or line.circuit_id,
            "circuit_id": line.circuit_id,
            "status": line.status,
            "latency_ms": line.latency_ms,
        }), 200
    except Exception as e:
        db.session.rollback()
        logger.error(f"[LeasedLine Error] poll_leased_line failed: {e}", exc_info=True)
        return jsonify({"error": "Failed to poll leased line", "message": "Internal Server Error"}), 500


@leased_lines_bp.route("/leased-lines/ping-all", methods=["POST", "GET"])
@limiter.limit("60 per minute")
@jwt_required()
@permission_required("network:read")
def ping_all_leased_lines():
    """Ping all enterprise leased lines in parallel and update live statuses."""
    base_q = apply_device_tenant_scope(LeasedLine.query.filter(LeasedLine.is_deleted == False), LeasedLine)
    lines = base_q.filter_by(monitoring_enabled=True).all()
    if not lines:
        lines = base_q.all()
    if not lines:
        return jsonify({"success": True, "total": 0, "online": 0, "offline": 0, "items": []}), 200

    app_obj = current_app._get_current_object()

    def _probe_line(lid):
        try:
            return Collector.poll_leased_line(app_obj, lid)
        except Exception:
            return None

    with ThreadPoolExecutor(max_workers=min(20, len(lines) or 1)) as executor:
        futures = [executor.submit(_probe_line, l.id) for l in lines]
        for f in futures:
            try:
                f.result(timeout=4.0)
            except Exception:
                pass

    refreshed = base_q.order_by(LeasedLine.created_at.desc()).all()
    online_count = sum(1 for l in refreshed if (l.status or "").upper() == "ONLINE")
    offline_count = sum(1 for l in refreshed if (l.status or "").upper() != "ONLINE")
    return jsonify({
        "success": True,
        "total": len(refreshed),
        "online": online_count,
        "offline": offline_count,
        "items": [l.to_dict() for l in refreshed],
    }), 200
