"""OrbiNMS OpenAPI 3.0.3 specification generator and offline Swagger UI."""

from flask import Blueprint, current_app, jsonify, Response

openapi_bp = Blueprint("openapi", __name__)

_TAG_PREFIXES = (
    ("/api/auth", "Authentication"),
    ("/api/admin", "Administration"),
    ("/api/network", "Network & Monitoring"),
    ("/api/notifications", "Notifications"),
    ("/api/mobile", "Mobile"),
    ("/api/healthz", "System"),
)


def _route_tag(path: str) -> str:
    for prefix, tag in _TAG_PREFIXES:
        if path == prefix or path.startswith(prefix + "/"):
            return tag
    return "System"


def _flask_path_to_openapi(rule_path: str) -> tuple[str, list[dict]]:
    """Convert Flask converter paths like /api/olts/<int:id> to OpenAPI /api/olts/{id}."""
    params = []
    out_parts = []
    for segment in rule_path.split("/"):
        if segment.startswith("<") and segment.endswith(">"):
            inner = segment[1:-1]
            if ":" in inner:
                conv, name = inner.split(":", 1)
            else:
                conv, name = "string", inner
            schema_type = "integer" if conv in ("int",) else ("number" if conv == "float" else "string")
            params.append({
                "name": name,
                "in": "path",
                "required": True,
                "schema": {"type": schema_type},
            })
            out_parts.append("{" + name + "}")
        else:
            out_parts.append(segment)
    return "/".join(out_parts), params


def build_openapi_spec() -> dict:
    """Introspect registered Flask /api/* routes into an OpenAPI 3.0.3 document."""
    paths = {}
    for rule in sorted(current_app.url_map.iter_rules(), key=lambda r: r.rule):
        if not rule.rule.startswith("/api/"):
            continue
        if rule.rule == "/api/openapi.json":
            continue

        oa_path, path_params = _flask_path_to_openapi(rule.rule)
        view_fn = current_app.view_functions.get(rule.endpoint)
        doc = (getattr(view_fn, "__doc__", None) or "").strip()
        summary = doc.splitlines()[0].strip() if doc else rule.endpoint.replace(".", " - ").replace("_", " ").title()
        tag = _route_tag(rule.rule)
        is_public = rule.rule in ("/api/healthz", "/api/auth/login", "/api/auth/logout", "/api/notifications/webhook/whatsapp")

        path_item = paths.setdefault(oa_path, {})
        for method in sorted(rule.methods or ()):
            if method in ("HEAD", "OPTIONS"):
                continue
            op = {
                "tags": [tag],
                "summary": summary[:120],
                "operationId": f"{method.lower()}_{rule.endpoint.replace('.', '_')}",
                "responses": {
                    "200": {"description": "Successful response"},
                    "401": {"description": "Authentication required"},
                },
            }
            if doc and len(doc.splitlines()) > 1:
                op["description"] = doc
            if path_params:
                op["parameters"] = path_params
            if method in ("POST", "PUT", "PATCH"):
                op["requestBody"] = {
                    "required": False,
                    "content": {
                        "application/json": {
                            "schema": {"type": "object"}
                        }
                    },
                }
            if not is_public:
                op["security"] = [{"BearerAuth": []}, {"CookieAuth": []}]
            path_item[method.lower()] = op

    return {
        "openapi": "3.0.3",
        "info": {
            "title": "OrbiNMS Network Monitoring API",
            "version": "2.4.0",
            "description": "REST API for OrbiNMS OLT/ONU, Switch, Router, Server, IPAM, GIS, Alerting, and Administration.",
        },
        "servers": [{"url": "/"}],
        "components": {
            "securitySchemes": {
                "BearerAuth": {
                    "type": "http",
                    "scheme": "bearer",
                    "bearerFormat": "JWT",
                },
                "CookieAuth": {
                    "type": "apiKey",
                    "in": "cookie",
                    "name": "access_token_cookie",
                },
            }
        },
        "paths": paths,
    }


@openapi_bp.route("/api/openapi.json", methods=["GET"])
def get_openapi_json():
    """Serve OpenAPI 3.0.3 JSON specification for all OrbiNMS API endpoints."""
    return jsonify(build_openapi_spec()), 200


@openapi_bp.route("/apidocs", methods=["GET"])
@openapi_bp.route("/apidocs/", methods=["GET"])
def get_apidocs_ui():
    """Serve locally bundled Swagger UI referencing /api/openapi.json (no external CDNs)."""
    html = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>OrbiNMS API Documentation</title>
  <link rel="icon" type="image/x-icon" href="/favicon_io/favicon.ico">
  <link rel="stylesheet" href="/assets/vendor/swagger-ui/swagger-ui.css">
  <style>body { margin: 0; background: #fafafa; }</style>
</head>
<body>
  <div id="swagger-ui"></div>
  <script src="/assets/vendor/swagger-ui/swagger-ui-bundle.js"></script>
  <script>
    window.addEventListener('DOMContentLoaded', () => {
      SwaggerUIBundle({
        url: '/api/openapi.json',
        dom_id: '#swagger-ui',
        presets: [SwaggerUIBundle.presets.apis, SwaggerUIBundle.SwaggerUIStandalonePreset],
        layout: 'BaseLayout',
        requestInterceptor: (req) => {
          const m = document.cookie.match(/(?:^|; )csrf_access_token=([^;]+)/);
          if (m && !req.headers['X-CSRF-TOKEN'] && ['POST', 'PUT', 'PATCH', 'DELETE'].includes((req.method || 'GET').toUpperCase())) {
            req.headers['X-CSRF-TOKEN'] = decodeURIComponent(m[1]);
          }
          return req;
        }
      });
    });
  </script>
</body>
</html>"""
    return Response(html, mimetype="text/html")
