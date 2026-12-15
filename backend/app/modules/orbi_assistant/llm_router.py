"""Pluggable LLM router, credential sanitizer, and tool-schema registry for Phase 5."""

import json
import logging
import re
from typing import Any, Dict, List

import requests

from app import db
from app.crypto_utils import decrypt_credential, encrypt_credential
from app.models import SystemSetting

logger = logging.getLogger("orbinms.orbi.llm")

VALID_AI_MODES = frozenset({"deterministic", "openai_compatible", "gemini"})

_SECRET_PATTERNS = [
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"(community\s*[=:]\s*|snmp-server\s+community\s+|rocommunity\s+)([^\s\"']+)", re.IGNORECASE), r"\1[REDACTED]"),
    (re.compile(r"(password|secret|api_key|token)\s*[=:]\s*([^\s\"']+)", re.IGNORECASE), r"\1=[REDACTED]"),
]


def sanitize_for_external_llm(text: str) -> str:
    """Redact credentials, SNMP communities, and tokens before external LLM transmission."""
    cleaned = str(text or "")
    for pat, repl in _SECRET_PATTERNS:
        cleaned = pat.sub(repl, cleaned)
    return cleaned


def get_orbi_tool_definitions() -> List[Dict[str, Any]]:
    """Return OpenAI/Gemini-compatible tool schemas backed by Orbi Phases 1-4 analyzers."""
    return [
        {
            "type": "function",
            "function": {
                "name": "diagnose_device_health",
                "description": "Inspect live CPU, memory, latency, interface errors, 7-day Z-score baselines, and IsolationForest ML anomaly scores for a network device.",
                "parameters": {
                    "type": "object",
                    "properties": {"device_query": {"type": "string"}, "window_hours": {"type": "integer"}},
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "diagnose_onu_optical",
                "description": "Inspect GPON/EPON ONU Rx/Tx power, laser bias, 7-day dB/day drift slope, and ML failure risk probability.",
                "parameters": {
                    "type": "object",
                    "properties": {"onu_serial": {"type": "string"}, "window_hours": {"type": "integer"}},
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "trace_root_cause",
                "description": "Correlate topology parent/child blast radius, PON mass-LOS, SNMP traps, syslog, and config snapshots.",
                "parameters": {
                    "type": "object",
                    "properties": {"target": {"type": "string"}, "window_hours": {"type": "integer"}},
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "lookup_mib_oid",
                "description": "Look up SNMP OID symbol, MIB module, access mode, and trap severity from OrbiNMS mib_catalog.sqlite.",
                "parameters": {
                    "type": "object",
                    "properties": {"oid_or_keyword": {"type": "string"}},
                    "required": ["oid_or_keyword"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "audit_ipam_and_discovery",
                "description": "Check IPAM subnet exhaustion, CIDR overlaps, duplicate IPs, free IP suggestions, or Auto-Discovery SNMP misses.",
                "parameters": {
                    "type": "object",
                    "properties": {"domain": {"type": "string", "enum": ["ipam", "discovery", "services"]}},
                    "required": ["domain"],
                },
            },
        },
    ]


def get_ai_config(include_secret: bool = False) -> Dict[str, Any]:
    """Read Orbi Phase 5 AI provider settings from SystemSetting without leaking raw API keys."""
    mode = str(SystemSetting.get_value("orbi_ai_mode", "deterministic") or "deterministic").strip().lower()
    if mode not in VALID_AI_MODES:
        mode = "deterministic"
    endpoint = str(SystemSetting.get_value("orbi_ai_endpoint", "") or "").strip()
    model = str(SystemSetting.get_value("orbi_ai_model", "") or "").strip()
    enc_key = SystemSetting.get_value("orbi_ai_api_key", "") or ""
    raw_key = decrypt_credential(enc_key) if enc_key else ""
    ml_summary = SystemSetting.get_value("orbi_ml_last_summary", None)

    cfg: Dict[str, Any] = {
        "mode": mode,
        "endpoint": endpoint,
        "model": model,
        "has_api_key": bool(raw_key),
        "ml_summary": ml_summary if isinstance(ml_summary, dict) else None,
        "tools_count": len(get_orbi_tool_definitions()),
    }
    if include_secret:
        cfg["api_key"] = raw_key
    return cfg


def save_ai_config(payload: Dict[str, Any], updated_by: str = "Admin") -> Dict[str, Any]:
    """Validate and persist Orbi AI provider configuration with encrypted API key storage."""
    mode = str(payload.get("mode") or "deterministic").strip().lower()
    if mode not in VALID_AI_MODES:
        raise ValueError(f"mode must be one of: {', '.join(sorted(VALID_AI_MODES))}")

    endpoint = str(payload.get("endpoint") or "").strip()[:300]
    model = str(payload.get("model") or "").strip()[:120]

    SystemSetting.set_value("orbi_ai_mode", mode, category="orbi_ai", updated_by=updated_by)
    SystemSetting.set_value("orbi_ai_endpoint", endpoint, category="orbi_ai", updated_by=updated_by)
    SystemSetting.set_value("orbi_ai_model", model, category="orbi_ai", updated_by=updated_by)

    if "api_key" in payload:
        raw_key = str(payload.get("api_key") or "").strip()
        encrypted = encrypt_credential(raw_key) if raw_key else ""
        SystemSetting.set_value("orbi_ai_api_key", encrypted, category="orbi_ai", updated_by=updated_by)

    db.session.commit()
    return get_ai_config(include_secret=False)


def _call_openai_compatible(cfg: Dict[str, Any], system_prompt: str, user_prompt: str) -> str:
    endpoint = cfg["endpoint"] or "https://api.openai.com/v1/chat/completions"
    model = cfg["model"] or "gpt-4o-mini"
    headers = {"Content-Type": "application/json"}
    if cfg.get("api_key"):
        headers["Authorization"] = f"Bearer {cfg['api_key']}"

    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.2,
        "max_tokens": 350,
    }
    resp = requests.post(endpoint, headers=headers, json=body, timeout=12)
    resp.raise_for_status()
    data = resp.json()
    return str(data["choices"][0]["message"]["content"]).strip()


def _call_gemini(cfg: Dict[str, Any], system_prompt: str, user_prompt: str) -> str:
    api_key = cfg.get("api_key") or ""
    if not api_key:
        raise ValueError("Gemini mode requires an API key")
    model = cfg["model"] or "gemini-2.0-flash"
    endpoint = cfg["endpoint"] or f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"parts": [{"text": user_prompt}]}],
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 350},
    }
    resp = requests.post(endpoint, params={"key": api_key}, json=body, timeout=12)
    resp.raise_for_status()
    data = resp.json()
    return str(data["candidates"][0]["content"]["parts"][0]["text"]).strip()


def maybe_enhance_with_llm(question: str, diagnostic_result: Dict[str, Any]) -> Dict[str, Any]:
    """Optionally synthesize a conversational answer via configured LLM while keeping verified telemetry facts."""
    cfg = get_ai_config(include_secret=True)
    mode = cfg["mode"]
    if mode == "deterministic":
        diagnostic_result["ai_provider"] = "deterministic"
        return diagnostic_result

    # OpenAI-compatible requires an explicit local/remote endpoint or API key; Gemini requires API key
    if mode == "gemini" and not cfg.get("api_key"):
        diagnostic_result["ai_provider"] = "deterministic"
        return diagnostic_result
    if mode == "openai_compatible" and not cfg.get("endpoint") and not cfg.get("api_key"):
        diagnostic_result["ai_provider"] = "deterministic"
        return diagnostic_result

    facts = {
        "intent": diagnostic_result.get("intent"),
        "state": diagnostic_result.get("state"),
        "deterministic_summary": sanitize_for_external_llm(diagnostic_result.get("reply", "")),
        "cards": diagnostic_result.get("cards", []),
    }
    system_prompt = (
        "You are Orbi, the OrbiNMS network operations assistant. "
        "Explain the verified telemetry facts and ML risk findings clearly and concisely in 2-4 sentences. "
        "Do not invent metrics or credentials not present in the provided JSON facts."
    )
    user_prompt = (
        f"Operator question: {sanitize_for_external_llm(question)}\n"
        f"Verified OrbiNMS facts: {sanitize_for_external_llm(json.dumps(facts)[:3000])}"
    )

    try:
        if mode == "gemini":
            synthesized = _call_gemini(cfg, system_prompt, user_prompt)
        else:
            synthesized = _call_openai_compatible(cfg, system_prompt, user_prompt)
        if synthesized:
            diagnostic_result["reply"] = synthesized
            diagnostic_result["ai_provider"] = mode
            return diagnostic_result
    except Exception as exc:
        logger.warning("LLM enhancement failed (%s); falling back to deterministic+ML reply: %s", mode, exc)

    diagnostic_result["ai_provider"] = "deterministic_fallback"
    return diagnostic_result
