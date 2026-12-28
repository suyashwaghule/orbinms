"""Shared validation, pagination, CSV safety, tenant-guard, and error helpers for network domain blueprints."""

import ipaddress
import logging
import uuid
from flask import jsonify, request
from werkzeug.exceptions import HTTPException

logger = logging.getLogger("orbinms.network")


def register_network_tenant_guard(bp):
    """Attach centralized JSON media-type check + URL-arg tenant/IDOR guard to a /api/network blueprint."""

    @bp.before_request
    def _guard_network_blueprint():
        if request.method == "OPTIONS":
            return None
        if request.method in ("POST", "PUT", "PATCH"):
            if request.content_length and request.content_length > 0:
                c_type = request.headers.get("Content-Type", "")
                if c_type and not any(
                    allowed in c_type.lower()
                    for allowed in ("application/json", "multipart/form-data", "application/x-www-form-urlencoded")
                ):
                    return jsonify({"error": "Unsupported Media Type: Content-Type must be application/json", "status": 415}), 415

        view_args = request.view_args or {}
        if not view_args:
            return None
        from app import db
        from app.models_network import LeasedLine, NetworkDevice, NetworkIncident, OLTAlarm, OLTOnu
        from app.routes.auth_utils import can_access_device, get_current_authenticated_user

        user = get_current_authenticated_user()
        if user is None:
            return None

        path = (request.path or "").lower()
        target_dev_id = view_args.get("olt_id") or view_args.get("device_id")
        if target_dev_id is not None:
            dev = db.session.get(NetworkDevice, target_dev_id)
            if dev and not can_access_device(dev, user=user):
                return jsonify({"error": "Forbidden: outside company tenant scope"}), 403
        if "alarm_id" in view_args:
            alarm = db.session.get(OLTAlarm, view_args["alarm_id"])
            if alarm and alarm.olt_id:
                dev = db.session.get(NetworkDevice, alarm.olt_id)
                if dev and not can_access_device(dev, user=user):
                    return jsonify({"error": "Forbidden: outside company tenant scope"}), 403
        if "line_id" in view_args:
            line = db.session.get(LeasedLine, view_args["line_id"])
            if line and not can_access_device(line, user=user):
                return jsonify({"error": "Forbidden: outside company tenant scope"}), 403
        if "id" in view_args and isinstance(view_args["id"], int):
            rec_id = view_args["id"]
            if "/onus/" in path:
                onu = db.session.get(OLTOnu, rec_id)
                if onu and onu.olt_id:
                    dev = db.session.get(NetworkDevice, onu.olt_id)
                    if dev and not can_access_device(dev, user=user):
                        return jsonify({"error": "Forbidden: outside company tenant scope"}), 403
            elif "/incidents/" in path:
                inc = db.session.get(NetworkIncident, rec_id)
                if inc and not can_access_device(inc, user=user):
                    return jsonify({"error": "Forbidden: outside company tenant scope"}), 403
            elif any(seg in path for seg in ("/olts/", "/switches/", "/servers/", "/mikrotik-ccr/", "/services/", "/devices/", "/audit-logs")):
                dev = db.session.get(NetworkDevice, rec_id)
                if dev and not can_access_device(dev, user=user):
                    return jsonify({"error": "Forbidden: outside company tenant scope"}), 403
        return None


def generate_error_id() -> str:
    return f"ERR-{uuid.uuid4().hex[:8].upper()}"


def internal_error_response(e, message="Internal Server Error", status_code=500):
    if isinstance(e, HTTPException):
        raise e
    err_id = generate_error_id()
    logger.error(f"[{err_id}] {message}: {e}", exc_info=True)
    return jsonify({
        "error": message,
        "error_id": err_id,
        "message": str(message),
        "status": status_code,
    }), status_code


def validate_id_range(entity_id) -> bool:
    if entity_id is None:
        return False
    try:
        val = int(entity_id)
        return 1 <= val <= 2147483647
    except (ValueError, TypeError):
        return False


def validate_ipv4(ip_str):
    if not ip_str:
        return False, "IP address is required"
    try:
        ip_obj = ipaddress.ip_address(ip_str.strip())
        if ip_obj.version != 4:
            return False, "Only IPv4 addresses are supported"
        return True, None
    except ValueError:
        return False, f"Invalid IPv4 address format: '{ip_str}'"


def sanitize_csv_cell(val) -> str:
    if val is None:
        return ""
    s = str(val)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


def parse_pagination_params(default_page=1, default_per_page=50, max_per_page=1000):
    try:
        raw_page = request.args.get("page", type=int)
        page = max(1, raw_page if raw_page is not None else default_page)
    except (ValueError, TypeError):
        page = default_page

    try:
        raw_limit = request.args.get("per_page", type=int)
        if raw_limit is None:
            raw_limit = request.args.get("limit", type=int)
        if raw_limit is None:
            raw_limit = default_per_page
        else:
            raw_limit = int(raw_limit)
        per_page = max(1, min(raw_limit, max_per_page))
    except (ValueError, TypeError):
        per_page = default_per_page

    return page, per_page


def build_rfc5988_link_header(endpoint_url, page, per_page, total_pages):
    links = []
    if page > 1:
        links.append(f'<{endpoint_url}?page=1&per_page={per_page}>; rel="first"')
        links.append(f'<{endpoint_url}?page={page - 1}&per_page={per_page}>; rel="prev"')
    if total_pages and page < total_pages:
        links.append(f'<{endpoint_url}?page={page + 1}&per_page={per_page}>; rel="next"')
        links.append(f'<{endpoint_url}?page={total_pages}&per_page={per_page}>; rel="last"')
    return ", ".join(links)
