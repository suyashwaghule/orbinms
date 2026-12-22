"""Golden evaluation suite & policy hygiene tests for Orbi AI (Phases 0-4)."""

import os
import re

import pytest

from app.modules.orbi_assistant.intent_engine import parse_query
from app.modules.orbi_assistant.playbooks import PLAYBOOK_CATALOG, detect_playbook_trigger


_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001F5FF"
    "\U0001F600-\U0001F64F"
    "\U0001F680-\U0001F6FF"
    "\U0001F900-\U0001F9FF"
    "\U0001FA70-\U0001FAFF"
    "\U00002600-\U000027BF"
    "]+",
    flags=re.UNICODE,
)


@pytest.mark.parametrize(
    "prompt,expected_intent",
    [
        ("Show fleet overview", "fleet_overview"),
        ("Check health of OLT-1", "device_health"),
        ("Diagnose optical Rx power on HWTC1234ABCD", "optical_diag"),
        ("Why did OLT-1 go offline?", "root_cause"),
        ("How do I configure SNMP on Huawei MA5800 OLT?", "setup_guide"),
        ("What is OID 1.3.6.1.2.1.1.5?", "mib_lookup"),
        ("Show IPAM pool usage", "ipam_services"),
        ("Check Auto-Discovery status", "discovery_diag"),
        ("Show minute-by-minute CPU for OLT-1", "timeline"),
        ("Show timeline for OLT-1 between 14:00 and 14:30", "timeline"),
        ("Show learned MAC table for OLT-1", "mac_lookup"),
        ("Show MAC offline logs", "mac_lookup"),
        ("Show interfaces with errors on SW-1", "interface_detail"),
        ("Show config diff for Core-Router", "config_diff"),
        ("Show traps and syslog for OLT-1", "traps_syslog"),
        ("Show fiber route for OLT-1", "fiber_topology"),
        ("Show LLDP neighbors", "discovery_deep"),
        ("Show IP sub-pools", "ipam_subpools"),
        ("Why didn't I get an alert delivery?", "notification_delivery"),
        ("Show poller and platform status", "poller_platform"),
        ("Who rebooted OLT-1 audit log?", "audit_logs"),
        ("Show active incidents and maintenance windows", "incidents_maintenance"),
        ("Explain simply LOS vs Dying Gasp", "knowledge_qa"),
        ("Where do I click to add an OLT?", "knowledge_qa"),
        ("Optical budget +4 dBm 1:32 5km", "calc_optical"),
        ("subnet 10.10.20.0/26", "calc_cidr"),
        ("sla 99.9%", "calc_sla"),
        ("Give me shift handover briefing", "shift_handover"),
        ("Draft incident report for OLT-1", "incident_report"),
        ("Compare OLT-1 vs OLT-2", "compare"),
    ],
)
def test_eval_intent_routing_matrix(prompt, expected_intent):
    parsed = parse_query(prompt, context={"page": "dashboard", "client": "mobile"})
    assert parsed["intent"] == expected_intent, f"Prompt={prompt!r} routed to {parsed['intent']!r} instead of {expected_intent!r}"


@pytest.mark.parametrize(
    "prompt,expected_playbook",
    [
        ("Troubleshoot SNMP unreachable", "snmp_unreachable"),
        ("Run PON LOS triage", "pon_mass_los"),
        ("Troubleshoot high latency", "high_latency"),
        ("Debug ONU auth fail", "onu_auth_fail"),
        ("Start mac flap wizard", "mac_flap_loop"),
        ("Start slow speed wizard", "onu_slow_speed"),
        ("Open fiber cut locator", "fiber_cut_locator"),
        ("Run alert wizard", "alert_not_received"),
        ("Start rollback wizard", "config_rollback_check"),
        ("Start poller wizard", "poller_stale_data"),
    ],
)
def test_eval_all_10_playbooks_discoverable(prompt, expected_playbook):
    assert expected_playbook in PLAYBOOK_CATALOG
    assert detect_playbook_trigger(prompt) == expected_playbook


def test_eval_zero_emojis_across_orbi_ai_codebase():
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    targets = [
        os.path.join(repo_root, "backend", "app", "modules", "orbi_assistant"),
        os.path.join(repo_root, "backend", "app", "routes", "network_domains", "assistant.py"),
        os.path.join(repo_root, "assets", "js", "modules", "orbi-assistant.js"),
        os.path.join(repo_root, "mobile_flutter", "lib", "features", "tools", "orbi_models.dart"),
        os.path.join(repo_root, "mobile_flutter", "lib", "features", "tools", "orbi_assistant_page.dart"),
    ]
    offenders = []
    for target in targets:
        if os.path.isfile(target):
            files = [target]
        elif os.path.isdir(target):
            files = [
                os.path.join(root, fn)
                for root, _, fns in os.walk(target)
                for fn in fns
                if fn.endswith((".py", ".md", ".js", ".dart"))
            ]
        else:
            continue
        for fp in files:
            with open(fp, "r", encoding="utf-8") as fh:
                content = fh.read()
            if _EMOJI_RE.search(content):
                offenders.append(fp)
    assert not offenders, f"Found emojis in Orbi AI files: {offenders}"
