"""Orbi predefined intelligent assistant API endpoints (Phase 1-4)."""

from datetime import datetime
import logging
import time
from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required
from sqlalchemy import func

from app import db
from app.models_network import OrbiInteractionLog
from app.modules.orbi_assistant import ask_orbi, get_context_summary
from app.modules.orbi_assistant.actions import execute_orbi_action
from app.modules.orbi_assistant.llm_router import get_ai_config, get_orbi_tool_definitions, save_ai_config
from app.modules.orbi_assistant.ml_engine import train_and_persist_fleet_models
from app.routes.auth_utils import admin_required, get_current_authenticated_user, is_global_tenant_user

assistant_bp = Blueprint("network_orbi_assistant", __name__)
logger = logging.getLogger("orbinms.orbi.routes")


@assistant_bp.route("/orbi/ask", methods=["POST"])
@jwt_required()
def orbi_ask():
    """Evaluate a natural-language question against Orbi's predefined expert & live DB engine."""
    payload = request.get_json(silent=True) or {}
    raw_message = payload.get("message")
    if raw_message is None or not str(raw_message).strip():
        raw_message = payload.get("question")
    if raw_message is None or not str(raw_message).strip():
        raw_message = payload.get("query")
    message = str(raw_message or "").strip()
    if not message:
        return jsonify({"success": False, "message": "Please enter a question for Orbi."}), 400
    if len(message) > 1000:
        message = message[:1000]

    raw_client = str(payload.get("client") or "").strip().lower()
    client_channel = raw_client if raw_client in ("mobile", "web") else "web"

    context = dict(payload.get("context")) if isinstance(payload.get("context"), dict) else {}
    context.setdefault("client", client_channel)
    session_state = payload.get("session_state") if isinstance(payload.get("session_state"), dict) else None
    user = get_current_authenticated_user()
    t0 = time.perf_counter()
    try:
        result = ask_orbi(message, context=context, user=user, session_state=session_state)
    except Exception:
        db.session.rollback()
        logger.exception("orbi_ask failed for message=%r page=%r client=%s", message[:120], context.get("page"), client_channel)
        return jsonify({
            "success": False,
            "error": "Internal server error occurred",
            "message": "Orbi hit an unexpected error analyzing that query. Please try again or check server logs.",
        }), 500
    latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)

    interaction_id = None
    try:
        log_row = OrbiInteractionLog(
            user_id=getattr(user, "id", None),
            username=getattr(user, "name", None) or getattr(user, "email", None) or "",
            tenant_id=getattr(user, "tenant_id", None),
            page_key=str(context.get("page") or context.get("screen") or context.get("path") or "")[:64],
            device_id=(result.get("resolved_device") or {}).get("id"),
            onu_id=(result.get("resolved_onu") or {}).get("id"),
            question=message,
            intent=str(result.get("intent") or "unknown")[:50],
            confidence=float(result.get("confidence") or 0.0),
            response_state=str(result.get("state") or "idle")[:24],
            reply_summary=str(result.get("reply") or "")[:600],
            client=client_channel,
            data_scope=str(result.get("data_scope") or "summary")[:32],
            analyzer_used=str(result.get("analyzer_used") or "")[:64],
            latency_ms=latency_ms,
        )
        db.session.add(log_row)
        db.session.commit()
        interaction_id = log_row.id
    except Exception:
        db.session.rollback()

    return jsonify({"success": True, "interaction_id": interaction_id, "client": client_channel, "latency_ms": latency_ms, **result}), 200


@assistant_bp.route("/orbi/context-summary", methods=["GET", "POST"])
@jwt_required()
def orbi_context_summary():
    """Return lightweight mascot state, proactive status banner, and page-specific prompts."""
    if request.method == "POST":
        payload = request.get_json(silent=True) or {}
        context = payload.get("context") if isinstance(payload.get("context"), dict) else {}
    else:
        context = {
            "page": request.args.get("page") or request.args.get("screen", ""),
            "path": request.args.get("path", ""),
            "device_id": request.args.get("device_id"),
            "olt_id": request.args.get("olt_id"),
            "onu_id": request.args.get("onu_id"),
            "onu_serial": request.args.get("onu_serial"),
            "client": request.args.get("client", "web"),
        }
    user = get_current_authenticated_user()
    summary = get_context_summary(context=context, user=user)
    return jsonify({"success": True, **summary}), 200


@assistant_bp.route("/orbi/actions/execute", methods=["POST"])
@jwt_required()
def orbi_execute_action():
    """Execute a confirmation-gated operational action proposed by Orbi."""
    payload = request.get_json(silent=True) or {}
    action_id = str(payload.get("action_id") or "").strip()
    confirmed = payload.get("confirmed") is True
    device_id = payload.get("device_id")
    onu_id = payload.get("onu_id")

    try:
        dev_int = int(device_id) if device_id is not None else None
        onu_int = int(onu_id) if onu_id is not None else None
    except (TypeError, ValueError):
        return jsonify({"success": False, "message": "Invalid device_id or onu_id."}), 400

    user = get_current_authenticated_user()
    body, status_code = execute_orbi_action(action_id, dev_int, onu_int, confirmed, user)
    return jsonify(body), status_code


@assistant_bp.route("/orbi/feedback", methods=["POST"])
@jwt_required()
def orbi_submit_feedback():
    """Record operator feedback (helpful / not_helpful / actual root cause) on an Orbi reply."""
    payload = request.get_json(silent=True) or {}
    interaction_id = payload.get("interaction_id")
    feedback = str(payload.get("feedback") or "").strip().lower()
    if feedback not in ("helpful", "not_helpful"):
        if isinstance(payload.get("helpful"), bool):
            feedback = "helpful" if payload["helpful"] else "not_helpful"
        elif payload.get("rating") in (1, "1"):
            feedback = "helpful"
        elif payload.get("rating") in (-1, "-1", 0, "0"):
            feedback = "not_helpful"
    if feedback not in ("helpful", "not_helpful"):
        return jsonify({"success": False, "message": "feedback must be 'helpful' or 'not_helpful'."}), 400

    try:
        row_id = int(interaction_id)
    except (TypeError, ValueError):
        return jsonify({"success": False, "message": "Valid interaction_id is required."}), 400

    row = db.session.get(OrbiInteractionLog, row_id)
    if not row:
        return jsonify({"success": False, "message": "Interaction not found."}), 404

    user = get_current_authenticated_user()
    if row.user_id and getattr(user, "id", None) != row.user_id and not is_global_tenant_user(user):
        return jsonify({"success": False, "message": "Forbidden"}), 403

    row.feedback = feedback
    row.resolved_by_orbi = bool(payload.get("resolved_by_orbi", feedback == "helpful"))
    actual = str(payload.get("actual_root_cause") or "").strip()
    if actual:
        row.actual_root_cause = actual[:255]
    row.feedback_at = datetime.utcnow()
    db.session.commit()
    return jsonify({"success": True, "item": row.to_dict()}), 200


@assistant_bp.route("/orbi/feedback/stats", methods=["GET"])
@jwt_required()
def orbi_feedback_stats():
    """Return aggregated Orbi interaction volume and operator helpfulness stats."""
    user = get_current_authenticated_user()
    q = OrbiInteractionLog.query
    tenant_id = getattr(user, "tenant_id", None)
    if tenant_id and not is_global_tenant_user(user):
        q = q.filter(OrbiInteractionLog.tenant_id == tenant_id)

    total = q.count()
    helpful = q.filter(OrbiInteractionLog.feedback == "helpful").count()
    not_helpful = q.filter(OrbiInteractionLog.feedback == "not_helpful").count()
    rated = helpful + not_helpful

    by_intent = (
        db.session.query(OrbiInteractionLog.intent, func.count(OrbiInteractionLog.id))
        .group_by(OrbiInteractionLog.intent)
        .all()
    )
    return jsonify({
        "success": True,
        "total_interactions": total,
        "helpful_count": helpful,
        "not_helpful_count": not_helpful,
        "helpfulness_pct": round((helpful / rated) * 100.0, 1) if rated else None,
        "intents": {intent: int(cnt) for intent, cnt in by_intent},
    }), 200


@assistant_bp.route("/orbi/ai-config", methods=["GET"])
@jwt_required()
def orbi_get_ai_config():
    """Return current Phase 5 AI provider configuration (API key masked) and ML summary."""
    return jsonify({"success": True, **get_ai_config(include_secret=False)}), 200


@assistant_bp.route("/orbi/ai-config", methods=["PUT"])
@jwt_required()
@admin_required()
def orbi_update_ai_config():
    """Configure Orbi Phase 5 LLM provider mode, endpoint, model, and encrypted API key."""
    payload = request.get_json(silent=True) or {}
    user = get_current_authenticated_user()
    updated_by = getattr(user, "name", None) or getattr(user, "email", None) or "Admin"
    try:
        cfg = save_ai_config(payload, updated_by=updated_by)
    except ValueError as exc:
        return jsonify({"success": False, "message": str(exc)}), 400
    return jsonify({"success": True, **cfg}), 200


@assistant_bp.route("/orbi/ai-tools", methods=["GET"])
@jwt_required()
def orbi_list_ai_tools():
    """Expose Orbi tool schemas compatible with OpenAI/Gemini tool-calling."""
    return jsonify({"success": True, "tools": get_orbi_tool_definitions()}), 200


@assistant_bp.route("/orbi/ml/retrain", methods=["POST"])
@jwt_required()
@admin_required()
def orbi_ml_retrain():
    """Run Phase 5 IsolationForest anomaly scan & optical failure risk model refresh on demand."""
    summary = train_and_persist_fleet_models(persist_artifacts=True)
    return jsonify({"success": True, "summary": summary}), 200
