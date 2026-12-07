"""Shared validation, pagination, CSV safety, and error helpers for network domain blueprints."""

import ipaddress
import logging
import uuid
from flask import jsonify, request
from werkzeug.exceptions import HTTPException

logger = logging.getLogger("orbinms.network")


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
