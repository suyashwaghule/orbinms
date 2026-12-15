"""Stateful guided troubleshooting playbooks for Orbi interactive triage."""

from typing import Any, Dict, List, Optional

from app.models_network import NetworkDevice, OLTOnu


PLAYBOOK_CATALOG: Dict[str, Dict[str, str]] = {
    "snmp_unreachable": {
        "title": "SNMP Unreachable Troubleshooter",
        "trigger_words": "snmp unreachable,snmp timeout,snmp fail,snmp not working,icmp ok snmp,troubleshoot snmp",
    },
    "pon_mass_los": {
        "title": "PON & Optical LOS Triage",
        "trigger_words": "pon los,mass los,troubleshoot los,optical los wizard,onu dropping,fiber cut triage",
    },
    "high_latency": {
        "title": "High Latency & Packet Loss Isolation",
        "trigger_words": "high latency,packet loss wizard,troubleshoot latency,ping spikes,jitter triage",
    },
    "onu_auth_fail": {
        "title": "ONU Auth & Provisioning Debugger",
        "trigger_words": "onu auth,onu not registering,autofind fail,provision fail,troubleshoot onu provision",
    },
}


def detect_playbook_trigger(text: str) -> Optional[str]:
    """Return matching playbook ID if the user requests a guided troubleshooter."""
    low = (text or "").lower()
    for pb_id, meta in PLAYBOOK_CATALOG.items():
        for kw in meta["trigger_words"].split(","):
            if kw.strip() in low:
                return pb_id
    if "playbook" in low or "wizard" in low or "troubleshoot" in low:
        if "snmp" in low:
            return "snmp_unreachable"
        if "los" in low or "pon" in low or "optical" in low or "fiber" in low:
            return "pon_mass_los"
        if "latency" in low or "packet loss" in low or "ping" in low or "slow" in low:
            return "high_latency"
        if "onu" in low or "provision" in low or "auth" in low:
            return "onu_auth_fail"
    return None


def _is_exit_command(text: str) -> bool:
    low = (text or "").strip().lower()
    return low in {"exit", "exit playbook", "cancel", "stop", "quit", "done", "close playbook"}


def _dev_label(device: Optional[NetworkDevice]) -> str:
    if device:
        return f"{device.name} ({device.ip_address})"
    return "the target device"


def _step_payload(
    playbook_id: str,
    step: str,
    step_num: int,
    total_steps: int,
    reply: str,
    state: str = "idle",
    cards: Optional[List[Dict[str, Any]]] = None,
    suggestions: Optional[List[str]] = None,
    actions: Optional[List[Dict[str, Any]]] = None,
    completed: bool = False,
) -> Dict[str, Any]:
    pb_meta = PLAYBOOK_CATALOG.get(playbook_id, {})
    return {
        "state": state,
        "reply": reply,
        "cards": cards or [],
        "suggestions": suggestions or [],
        "actions": actions or [],
        "playbook_state": None
        if completed
        else {
            "playbook_id": playbook_id,
            "title": pb_meta.get("title", playbook_id),
            "step": step,
            "step_num": step_num,
            "total_steps": total_steps,
        },
    }


def _run_snmp_unreachable(
    step: str, msg_low: str, device: Optional[NetworkDevice]
) -> Dict[str, Any]:
    ip = device.ip_address if device else "<DEVICE_IP>"
    ver = (device.snmp_version if device and device.snmp_version else "v2c").lower()
    label = _dev_label(device)

    if step == "start":
        live_hint = ""
        if device:
            live_hint = f" Current OrbiNMS status for {label} is {device.status} (RTT {round(device.last_response_time_ms or 0, 1)} ms, loss {round(device.last_packet_loss or 0, 1)}%)."
        return _step_payload(
            "snmp_unreachable",
            "ping_check",
            1,
            4,
            f"Starting SNMP Unreachable Troubleshooter for {label}.{live_hint} Step 1: Does ICMP ping reach {ip} from the OrbiNMS server?",
            state="warning",
            suggestions=["Ping works, SNMP fails", "Ping also fails", "Exit playbook"],
        )

    if step == "ping_check":
        if "also fails" in msg_low or "no" in msg_low or "ping fail" in msg_low or "unreachable" in msg_low:
            return _step_payload(
                "snmp_unreachable",
                "done",
                4,
                4,
                f"Root cause is L3/ICMP reachability before SNMP. Verify gateway/VLAN routing, interface admin state, or power on {label}.",
                state="critical",
                cards=[
                    {
                        "type": "steps",
                        "title": "L3 Reachability Checklist",
                        "steps": [
                            f"Verify management IP {ip} and default gateway on the device.",
                            "Check upstream switch trunk VLAN and STP port state.",
                            "Run traceroute from OrbiNMS host to locate where packets drop.",
                        ],
                    }
                ],
                suggestions=["Check fleet overview", "Troubleshoot high latency"],
                completed=True,
            )
        return _step_payload(
            "snmp_unreachable",
            "cred_check",
            2,
            4,
            f"Good — ICMP works, so the device is online at L3. Step 2: Confirm SNMP {ver} is enabled on {label} and its RO community/v3 username matches OrbiNMS exactly (case-sensitive). Did you verify credentials match?",
            suggestions=["Credentials match, still failing", "Found typo / fixed community", "Exit playbook"],
        )

    if step == "cred_check":
        if "fixed" in msg_low or "typo" in msg_low:
            return _step_payload(
                "snmp_unreachable",
                "done",
                4,
                4,
                f"Update the saved community in OrbiNMS for {label} and click Test Connectivity / Poll Now to clear SNMP_UNAVAILABLE.",
                state="healthy",
                suggestions=[f"Check health of {device.name}" if device else "Show fleet overview"],
                completed=True,
            )
        return _step_payload(
            "snmp_unreachable",
            "acl_check",
            3,
            4,
            f"Step 3: Most remaining SNMP timeouts are caused by device ACLs/firewalls blocking UDP/161 from the OrbiNMS server IP, or SNMPv1/v2c toggle disabled. Run the diagnostic snmpget below from the server — what does it return?",
            cards=[
                {
                    "type": "cli",
                    "title": "Verify UDP/161 Reachability",
                    "code": f"snmpget -v2c -c <RO_COMMUNITY> -t 3 {ip} 1.3.6.1.2.1.1.1.0",
                }
            ],
            suggestions=["Timeout (No Response)", "sysDescr returned OK", "Exit playbook"],
        )

    # Step 4 completion
    if "ok" in msg_low or "returned" in msg_low:
        return _step_payload(
            "snmp_unreachable",
            "done",
            4,
            4,
            f"SNMP agent on {label} responds cleanly! Ensure OrbiNMS device SNMP port ({device.snmp_port if device else 161}) and version ({ver}) match, then trigger Poll Now.",
            state="healthy",
            suggestions=[f"Check health of {device.name}" if device else "Show fleet overview"],
            completed=True,
        )

    return _step_payload(
        "snmp_unreachable",
        "done",
        4,
        4,
        f"Timeout confirms UDP/161 is filtered on {label} or an upstream firewall. Permit UDP/161 from the OrbiNMS server IP in the device SNMP ACL / input firewall chain.",
        state="warning",
        cards=[
            {
                "type": "steps",
                "title": "Common ACL Fixes by Vendor",
                "steps": [
                    "SyROtech / V-SOL: System Configuration -> Network Security / ACL -> Allow OrbiNMS IP on UDP/161.",
                    "MikroTik: /ip firewall filter allow chain=input protocol=udp dst-port=161 src-address=<ORBINMS_IP>.",
                    "Linux snmpd: set agentAddress udp:161 and rocommunity <COMM> <ORBINMS_IP> in /etc/snmp/snmpd.conf.",
                ],
            }
        ],
        suggestions=[f"Show {device.vendor if device and device.vendor else 'OLT'} setup guide"],
        completed=True,
    )


def _run_pon_mass_los(
    step: str, msg_low: str, device: Optional[NetworkDevice], onu: Optional[OLTOnu]
) -> Dict[str, Any]:
    if step == "start":
        extra = ""
        if onu:
            extra = f" Active ONU {onu.serial_number} is {onu.status} (Rx {onu.rx_power_dbm if onu.rx_power_dbm is not None else '-'} dBm)."
        elif device:
            extra = f" {device.name} currently reports {device.los_onus or 0} LOS ONUs out of {device.total_onus or 0}."
        return _step_payload(
            "pon_mass_los",
            "scope_check",
            1,
            4,
            f"Starting PON & Optical LOS Triage.{extra} Step 1: Are multiple ONUs on the same PON port offline, or just one subscriber ONU?",
            state="warning",
            suggestions=["Multiple ONUs on same PON", "Only one ONU", "Exit playbook"],
        )

    if step == "scope_check":
        if "one" in msg_low or "single" in msg_low:
            return _step_payload(
                "pon_mass_los",
                "single_reason",
                2,
                4,
                "Step 2 (Single ONU): Check the offline reason / trap history. Does OrbiNMS show Dying Gasp / Power Off, or LOS?",
                suggestions=["Dying Gasp / Power Off", "LOS (Loss of Signal)", "Exit playbook"],
            )
        return _step_payload(
            "pon_mass_los",
            "pon_sfp_check",
            2,
            4,
            "Step 2 (Multiple ONUs on same PON): Inspect the parent PON port SFP Tx power & temperature on OLT Management. Is the PON SFP Tx normal (typically +2 to +7 dBm) or low/down?",
            suggestions=["PON SFP Tx is normal", "PON SFP Tx low or port down", "Exit playbook"],
        )

    if step == "single_reason":
        if "dying" in msg_low or "power" in msg_low:
            return _step_payload(
                "pon_mass_los",
                "done",
                4,
                4,
                "Confirmed subscriber-side power outage (Dying Gasp). Fiber path is likely intact; confirm AC power / ONT adapter at customer premises.",
                state="healthy",
                suggestions=["Show fleet overview"],
                completed=True,
            )
        return _step_payload(
            "pon_mass_los",
            "done",
            4,
            4,
            "Single-ONU LOS indicates drop fiber break, tight macro-bend, dirty SC/APC connector, or failed ONU optical transceiver. Clean/reseat patch cord and verify Rx (-8 to -27 dBm).",
            state="warning",
            suggestions=["Diagnose optical signal", "Open ONU Operations"],
            actions=[{"label": "Open ONU Operations", "href": "/portals/network/onu-operations.html"}],
            completed=True,
        )

    if step == "pon_sfp_check":
        if "low" in msg_low or "down" in msg_low:
            return _step_payload(
                "pon_mass_los",
                "done",
                4,
                4,
                "Fault isolated to the OLT PON port or SFP module (low/zero Tx or high SFP temp). Reseat or swap the PON SFP module and verify port admin status.",
                state="critical",
                actions=[{"label": "Open OLT Management", "href": "/portals/network/olt-details.html"}],
                completed=True,
            )
        return _step_payload(
            "pon_mass_los",
            "done",
            4,
            4,
            "OLT PON SFP Tx is healthy while multiple ONUs are LOS — this isolates the fault to the outdoor feeder fiber, ODF patch cord, or optical splitter feeding that PON port.",
            state="critical",
            cards=[
                {
                    "type": "steps",
                    "title": "Feeder / Splitter Field Dispatch Steps",
                    "steps": [
                        "Measure ODF output power with an optical power meter to confirm OLT patch cord.",
                        "Run OTDR from ODF toward the primary splitter to pinpoint the break distance.",
                        "Compare ONU distances on the affected PON port to narrow down which branch splitter failed.",
                    ],
                }
            ],
            actions=[{"label": "Open GIS Fiber Map", "href": "/portals/network/gis-map.html"}],
            completed=True,
        )

    return _step_payload("pon_mass_los", "done", 4, 4, "PON triage completed.", completed=True)


def _run_high_latency(step: str, msg_low: str, device: Optional[NetworkDevice]) -> Dict[str, Any]:
    label = _dev_label(device)
    if step == "start":
        return _step_payload(
            "high_latency",
            "hop_check",
            1,
            3,
            f"Starting High Latency & Packet Loss Isolation for {label}. Step 1: Are sibling devices behind the same upstream switch/router also showing high latency or loss?",
            state="warning",
            suggestions=["Yes, whole branch affected", "No, only this device", "Exit playbook"],
        )

    if step == "hop_check":
        if "yes" in msg_low or "branch" in msg_low or "whole" in msg_low:
            return _step_payload(
                "high_latency",
                "done",
                3,
                3,
                "Shared upstream bottleneck detected. Inspect the parent router/switch uplink utilization, BGP/PPPoE backhaul saturation, or CRC errors on the trunk port.",
                state="warning",
                suggestions=["Show fleet overview"],
                completed=True,
            )
        return _step_payload(
            "high_latency",
            "local_check",
            2,
            3,
            f"Isolated to {label}. Step 2: Check CPU saturation (>80% delays ICMP replies) and interface error/discard counters. Which is elevated?",
            suggestions=["CPU / Temp high", "Interface errors / congestion", "Exit playbook"],
        )

    if "cpu" in msg_low or "temp" in msg_low:
        return _step_payload(
            "high_latency",
            "done",
            3,
            3,
            f"Control-plane CPU or thermal throttling on {label} causes ICMP jitter/drops even when forwarding works. Inspect top processes/queues or cooling airflow.",
            state="warning",
            completed=True,
        )

    return _step_payload(
        "high_latency",
        "done",
        3,
        3,
        f"Interface errors/congestion on {label} indicate duplex mismatch, failing SFP/cable, or link saturation above 85%. Check interface speed/duplex and optical Rx.",
        state="warning",
        completed=True,
    )


def _run_onu_auth_fail(step: str, msg_low: str, device: Optional[NetworkDevice]) -> Dict[str, Any]:
    if step == "start":
        return _step_payload(
            "onu_auth_fail",
            "optical_check",
            1,
            3,
            "Starting ONU Auth & Provisioning Debugger. Step 1: Does the unconfigured ONU appear in OLT Autofind / Unregistered list with optical Rx between -8 and -27 dBm?",
            suggestions=["Visible in Autofind, fails auth", "Not visible in Autofind", "Exit playbook"],
        )

    if step == "optical_check":
        if "not visible" in msg_low:
            return _step_payload(
                "onu_auth_fail",
                "done",
                3,
                3,
                "If absent from Autofind: verify fiber continuity, clean patch cord, confirm PON port is enabled, and verify GPON vs EPON transceiver compatibility.",
                state="warning",
                completed=True,
            )
        return _step_payload(
            "onu_auth_fail",
            "profile_check",
            2,
            3,
            "Step 2: When an ONU appears in Autofind but fails authorization, check whether the configured Line/Service Profile name and SN/Password auth mode exist on the OLT and whether the ONU index slot is free.",
            suggestions=["Profiles exist, still failing", "Fixed profile / index mismatch", "Exit playbook"],
        )

    return _step_payload(
        "onu_auth_fail",
        "done",
        3,
        3,
        "Verify OLT SSH/RW credentials and run Show Autofind / Dry-Run Preview in OLT SSH Provisioning to inspect the exact CLI response before committing.",
        state="healthy" if "fixed" in msg_low else "warning",
        actions=[{"label": "Open OLT Management", "href": "/portals/network/olt-details.html"}],
        completed=True,
    )


def run_playbook_step(
    playbook_id: str,
    step: str,
    user_message: str,
    device: Optional[NetworkDevice] = None,
    onu: Optional[OLTOnu] = None,
) -> Dict[str, Any]:
    """Execute one step of an interactive troubleshooting playbook."""
    if _is_exit_command(user_message):
        return _step_payload(
            playbook_id,
            "done",
            1,
            1,
            "Exited troubleshooting playbook. Ask me anything else or select a quick prompt.",
            state="idle",
            suggestions=["Show fleet overview", "How do I add an OLT?"],
            completed=True,
        )

    msg_low = (user_message or "").lower()
    if playbook_id == "snmp_unreachable":
        return _run_snmp_unreachable(step, msg_low, device)
    if playbook_id == "pon_mass_los":
        return _run_pon_mass_los(step, msg_low, device, onu)
    if playbook_id == "high_latency":
        return _run_high_latency(step, msg_low, device)
    if playbook_id == "onu_auth_fail":
        return _run_onu_auth_fail(step, msg_low, device)

    return _step_payload(
        playbook_id,
        "done",
        1,
        1,
        "Unknown playbook requested. Switching back to standard diagnostics.",
        completed=True,
    )
