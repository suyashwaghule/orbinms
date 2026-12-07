"""ITSM / Alert Outbound Webhooks (Slack, PagerDuty, Jira, ServiceNow, GLPI) & ISP Billing Lifecycle Hooks."""

import hashlib
import hmac
import json
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

import requests

from app import db
from app.models_network import OLTAuditLog, OLTOnu, WebhookIntegration
from app.services_radius import RADIUSProvisioningService

logger = logging.getLogger("orbinms.webhooks")


class WebhookDispatcher:
    """Formats signed webhook payloads for ITSM / Alerting / Billing connectors."""

    SUPPORTED_CONNECTORS = ("generic", "slack", "pagerduty", "jira", "servicenow", "glpi", "billing")

    @staticmethod
    def sign_payload(body_bytes: bytes, secret: str) -> str:
        digest = hmac.new(secret.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()
        return f"sha256={digest}"

    @classmethod
    def format_payload(cls, connector_type: str, event_name: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        ctype = (connector_type or "generic").strip().lower()
        title = payload.get("title") or payload.get("message") or event_name
        severity = str(payload.get("severity") or "warning").lower()

        if ctype == "slack":
            return {
                "text": f"*[OrbiNMS:{severity.upper()}]* {title}",
                "attachments": [{"color": "#fc012e" if severity in ("critical", "high") else "#f59e0b", "text": json.dumps(payload)}],
            }
        if ctype == "pagerduty":
            pd_sev = "critical" if severity in ("critical", "high") else ("warning" if severity == "warning" else "info")
            return {
                "event_action": "resolve" if "clear" in event_name or "recover" in event_name else "trigger",
                "dedup_key": str(payload.get("dedup_key") or f"orbinms-{event_name}-{payload.get('device_id', '0')}"),
                "payload": {
                    "summary": title,
                    "source": payload.get("device_name") or "OrbiNMS",
                    "severity": pd_sev,
                    "custom_details": payload,
                },
            }
        if ctype == "jira":
            return {
                "fields": {
                    "summary": f"[OrbiNMS] {title}",
                    "description": json.dumps(payload, indent=2),
                    "issuetype": {"name": "Incident"},
                }
            }
        if ctype == "servicenow":
            return {
                "short_description": f"[OrbiNMS] {title}",
                "description": json.dumps(payload),
                "severity": "1" if severity == "critical" else "2",
                "caller_id": "orbinms",
            }
        if ctype == "glpi":
            return {
                "input": {
                    "name": f"[OrbiNMS] {title}",
                    "content": json.dumps(payload),
                    "urgency": 5 if severity == "critical" else 3,
                }
            }
        return {
            "event": event_name,
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "data": payload,
        }

    @classmethod
    def deliver_single(
        cls,
        hook: WebhookIntegration,
        event_name: str,
        payload: Dict[str, Any],
        timeout: float = 5.0,
    ) -> Dict[str, Any]:
        body_obj = cls.format_payload(hook.connector_type, event_name, payload)
        body_bytes = json.dumps(body_obj, separators=(",", ":"), sort_keys=True).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "OrbiNMS-Webhook/2.0",
            "X-OrbiNMS-Event": event_name,
        }
        if hook.secret_token:
            headers["X-OrbiNMS-Signature"] = cls.sign_payload(body_bytes, hook.secret_token)

        hook.last_triggered_at = datetime.utcnow()
        try:
            resp = requests.post(hook.target_url, data=body_bytes, headers=headers, timeout=timeout)
            hook.last_status_code = resp.status_code
            hook.last_error = "" if resp.ok else f"HTTP {resp.status_code}: {resp.text[:180]}"
            db.session.commit()
            return {"webhook_id": hook.id, "delivered": bool(resp.ok), "status_code": resp.status_code}
        except Exception as exc:
            hook.last_status_code = None
            hook.last_error = str(exc)[:280]
            db.session.commit()
            return {"webhook_id": hook.id, "delivered": False, "error": str(exc)}

    @classmethod
    def dispatch_event(
        cls,
        event_name: str,
        payload: Dict[str, Any],
        tenant_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        q = WebhookIntegration.query.filter_by(is_deleted=False, is_active=True)
        if tenant_id:
            q = q.filter((WebhookIntegration.tenant_id == tenant_id) | (WebhookIntegration.tenant_id.is_(None)))
        hooks = q.all()
        results = []
        for h in hooks:
            events = h.events or ["*"]
            if "*" in events or event_name in events:
                results.append(cls.deliver_single(h, event_name, payload))
        return results


def process_billing_lifecycle_event(data: Dict[str, Any], actor_name: str = "billing-webhook") -> Dict[str, Any]:
    """
    Process ISP OSS/BSS lifecycle events (e.g. WHMCS/Splynx subscriber.suspended / subscriber.activated).
    Disconnects active PPPoE session via RADIUS CoA DM and optionally toggles linked OLTOnu status.
    """
    event = str(data.get("event") or "").strip().lower()
    username = str(data.get("username") or "").strip()
    serial = str(data.get("onu_serial") or "").strip()
    onu_id = data.get("onu_id")

    if event not in ("subscriber.suspended", "subscriber.activated", "subscriber.plan_changed"):
        return {"success": False, "error": f"Unsupported billing event '{event}'"}

    actions_taken: List[str] = []
    radius_result = None
    onu = None

    if event == "subscriber.suspended":
        if username:
            radius_result = RADIUSProvisioningService.disconnect_subscriber(
                username=username,
                coa_host=data.get("coa_host"),
                coa_port=int(data["coa_port"]) if data.get("coa_port") else None,
                radius_secret=data.get("radius_secret"),
                framed_ip=data.get("framed_ip"),
            )
            actions_taken.append(f"radius_disconnect:{radius_result.get('status')}")

        if onu_id:
            onu = db.session.get(OLTOnu, int(onu_id))
        elif serial:
            onu = OLTOnu.query.filter(OLTOnu.serial_number.ilike(serial), OLTOnu.is_deleted == False).first()
        if onu:
            onu.status = "SUSPENDED"
            db.session.commit()
            actions_taken.append(f"onu_marked_suspended:{onu.serial_number}")

    elif event == "subscriber.activated":
        if username and data.get("password"):
            radius_result = RADIUSProvisioningService.provision_subscriber(
                username=username,
                password=str(data["password"]),
                plan_name=str(data.get("plan_name", "default")),
                download_speed_mbps=int(data.get("download_speed_mbps", 100) or 100),
                upload_speed_mbps=int(data.get("upload_speed_mbps", 100) or 100),
                framed_ip=data.get("framed_ip"),
            )
            actions_taken.append(f"radius_provision:{radius_result.get('status')}")
        if serial or onu_id:
            onu = db.session.get(OLTOnu, int(onu_id)) if onu_id else OLTOnu.query.filter(OLTOnu.serial_number.ilike(serial), OLTOnu.is_deleted == False).first()
            if onu and onu.status == "SUSPENDED":
                onu.status = "ONLINE"
                db.session.commit()
                actions_taken.append(f"onu_reactivated:{onu.serial_number}")

    elif event == "subscriber.plan_changed" and username and data.get("password"):
        radius_result = RADIUSProvisioningService.provision_subscriber(
            username=username,
            password=str(data["password"]),
            plan_name=str(data.get("plan_name", "default")),
            download_speed_mbps=int(data.get("download_speed_mbps", 100) or 100),
            upload_speed_mbps=int(data.get("upload_speed_mbps", 100) or 100),
            framed_ip=data.get("framed_ip"),
        )
        actions_taken.append(f"radius_plan_updated:{radius_result.get('status')}")

    db.session.add(OLTAuditLog(
        user_name=actor_name,
        action=f"BILLING_{event.upper().replace('.', '_')}",
        olt_id=onu.olt_id if onu else None,
        details=json.dumps({
            "event": event,
            "target": username or serial or str(onu_id or "unknown"),
            "actions": actions_taken,
        }),
    ))
    db.session.commit()
    return {
        "success": True,
        "event": event,
        "username": username,
        "actions": actions_taken,
        "radius_result": radius_result,
    }
