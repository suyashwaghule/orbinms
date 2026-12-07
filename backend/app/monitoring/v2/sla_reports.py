"""Executive SLA Calculator, 95th-Percentile Transit Billing, ReportLab PDF Generator & Sandbox Demo Seeder."""

import io
import math
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app import db
from app.models_network import (
    IPPool,
    IPSubPool,
    InterfaceMetricHistory,
    LeasedLine,
    MaintenanceWindow,
    NetworkDevice,
    OLTDowntimeLog,
    OLTOnu,
    OLTPonPort,
    SyntheticProbe,
    TenantBranding,
    TopologyLink,
)


def compute_95th_percentile(samples: List[float]) -> float:
    """Standard ISP 95th-percentile calculation: discard top 5% burst samples."""
    clean = sorted(float(x) for x in samples if x is not None and x >= 0)
    if not clean:
        return 0.0
    if len(clean) == 1:
        return round(clean[0], 2)
    idx = max(0, min(len(clean) - 1, int(math.ceil(0.95 * len(clean))) - 1))
    return round(clean[idx], 2)


def _overlap_seconds(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> int:
    start = max(a_start, b_start)
    end = min(a_end, b_end)
    if end <= start:
        return 0
    return int((end - start).total_seconds())


def compute_sla_summary(
    days: int = 30,
    target_sla_pct: float = 99.95,
    tenant_id: Optional[str] = None,
    device_ids: Optional[List[int]] = None,
) -> Dict[str, Any]:
    """Compute SLA availability (excluding active MaintenanceWindows) and P95 traffic Mbps per device."""
    days = max(1, min(365, int(days or 30)))
    now = datetime.utcnow()
    window_start = now - timedelta(days=days)
    total_window_sec = days * 86400

    dev_q = NetworkDevice.query.filter_by(is_deleted=False)
    if tenant_id:
        dev_q = dev_q.filter(NetworkDevice.tenant_id == tenant_id)
    if device_ids is not None:
        dev_q = dev_q.filter(NetworkDevice.id.in_(device_ids)) if device_ids else dev_q.filter(NetworkDevice.id == -1)
    devices = dev_q.order_by(NetworkDevice.id.asc()).all()

    mw_rows = MaintenanceWindow.query.filter(
        MaintenanceWindow.is_deleted == False,
        MaintenanceWindow.is_active == True,
        MaintenanceWindow.end_time >= window_start,
        MaintenanceWindow.start_time <= now,
    ).all()

    device_reports: List[Dict[str, Any]] = []
    breach_count = 0

    for dev in devices:
        logs = OLTDowntimeLog.query.filter(
            OLTDowntimeLog.olt_id == dev.id,
            OLTDowntimeLog.started_at <= now,
        ).all()

        unplanned_down_sec = 0
        maint_excused_sec = 0
        incidents = 0
        for log in logs:
            l_start = max(log.started_at or now, window_start)
            l_end = min(log.resolved_at or now, now)
            if l_end <= l_start:
                continue
            incidents += 1
            raw_sec = int((l_end - l_start).total_seconds())
            excused = 0
            for mw in mw_rows:
                applies = (
                    (mw.device_id is None and mw.site is None)
                    or (mw.device_id == dev.id)
                    or (mw.site and dev.site and mw.site.lower() == dev.site.lower())
                )
                if applies:
                    excused += _overlap_seconds(l_start, l_end, mw.start_time, mw.end_time)
            excused = min(raw_sec, excused)
            maint_excused_sec += excused
            unplanned_down_sec += max(0, raw_sec - excused)

        unplanned_down_sec = min(total_window_sec, unplanned_down_sec)
        sla_pct = round(((total_window_sec - unplanned_down_sec) / total_window_sec) * 100.0, 4)
        breached = sla_pct < float(target_sla_pct)
        if breached:
            breach_count += 1

        iface_samples = InterfaceMetricHistory.query.filter(
            InterfaceMetricHistory.device_id == dev.id,
            InterfaceMetricHistory.created_at >= window_start,
        ).all()
        p95_rx = compute_95th_percentile([m.rx_rate_mbps for m in iface_samples])
        p95_tx = compute_95th_percentile([m.tx_rate_mbps for m in iface_samples])

        device_reports.append({
            "device_id": dev.id,
            "name": dev.name,
            "ip_address": dev.ip_address,
            "site": dev.site or "-",
            "tenant_id": dev.tenant_id or "default",
            "incidents": incidents,
            "unplanned_downtime_min": round(unplanned_down_sec / 60.0, 2),
            "maintenance_excused_min": round(maint_excused_sec / 60.0, 2),
            "sla_pct": sla_pct,
            "target_sla_pct": target_sla_pct,
            "breached": breached,
            "p95_rx_mbps": p95_rx,
            "p95_tx_mbps": p95_tx,
            "p95_billable_mbps": round(max(p95_rx, p95_tx), 2),
            "sample_count": len(iface_samples),
        })

    avg_sla = round(
        sum(r["sla_pct"] for r in device_reports) / len(device_reports), 4
    ) if device_reports else 100.0

    return {
        "generated_at": now.isoformat() + "Z",
        "window_days": days,
        "target_sla_pct": target_sla_pct,
        "fleet_avg_sla_pct": avg_sla,
        "device_count": len(device_reports),
        "breach_count": breach_count,
        "devices": device_reports,
    }


def render_sla_pdf_bytes(summary: Dict[str, Any], branding: Optional[Dict[str, Any]] = None) -> bytes:
    """Render an executive white-label SLA & 95th-Percentile Compliance PDF via ReportLab."""
    b = branding or {}
    org_name = b.get("org_name") or "OrbiNMS"
    footer_text = b.get("footer_text") or "Carrier Optical & IP Network Operations"
    support_email = b.get("support_email") or "noc@orbinms.local"

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, title=f"{org_name} Executive SLA & P95 Compliance Report")
    styles = getSampleStyleSheet()
    story = [
        Paragraph(f"<b>{org_name} — Executive SLA &amp; 95th-Percentile Report</b>", styles["Title"]),
        Spacer(1, 8),
        Paragraph(
            f"Reporting Window: Last <b>{summary['window_days']} days</b> &nbsp;|&nbsp; "
            f"Target SLA: <b>{summary['target_sla_pct']}%</b> &nbsp;|&nbsp; "
            f"Fleet Average SLA: <b>{summary['fleet_avg_sla_pct']}%</b> &nbsp;|&nbsp; "
            f"Breaches: <b>{summary['breach_count']}</b>",
            styles["Normal"],
        ),
        Spacer(1, 14),
    ]

    rows = [[
        "Device",
        "Site",
        "Unplanned Down (m)",
        "Maint Excused (m)",
        "SLA %",
        "P95 Billable (Mbps)",
        "Status",
    ]]
    for d in summary.get("devices", []):
        rows.append([
            str(d["name"])[:24],
            str(d["site"])[:14],
            f"{d['unplanned_downtime_min']}",
            f"{d['maintenance_excused_min']}",
            f"{d['sla_pct']}%",
            f"{d['p95_billable_mbps']}",
            "BREACH" if d["breached"] else "COMPLIANT",
        ])
    if len(rows) == 1:
        rows.append(["No monitored devices in scope", "-", "0", "0", "100.0%", "0.0", "COMPLIANT"])

    tbl = Table(rows, repeatRows=1)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 16))
    story.append(Paragraph(f"<i>{footer_text} | Contact: {support_email} | Generated: {summary['generated_at']}</i>", styles["Normal"]))
    doc.build(story)
    return buf.getvalue()


def seed_sandbox_demo_topology() -> Dict[str, Any]:
    """One-click idempotent evaluator topology (Core CCR -> Switch -> Huawei/ZTE OLTs -> ONUs -> IPAM -> SLA samples)."""
    if NetworkDevice.query.filter_by(name="DEMO-CCR-CORE-01", is_deleted=False).first():
        return {"seeded": False, "message": "Sandbox demo topology already present."}

    now = datetime.utcnow()
    ccr = NetworkDevice(
        name="DEMO-CCR-CORE-01",
        ip_address="192.0.2.1",
        vendor="MikroTik",
        device_type="mikrotik_ccr",
        model="CCR2004-1G-12S+2XS",
        site="POP-CENTRAL",
        tenant_id="demo",
        status="ONLINE",
        cpu_usage=18.5,
        memory_usage=34.2,
    )
    db.session.add(ccr)
    db.session.flush()

    sw = NetworkDevice(
        name="DEMO-SW-AGG-01",
        ip_address="192.0.2.2",
        vendor="Arista",
        device_type="switch",
        model="DCS-7050SX3",
        site="POP-CENTRAL",
        tenant_id="demo",
        parent_device_id=ccr.id,
        status="ONLINE",
        cpu_usage=12.0,
        memory_usage=41.0,
    )
    db.session.add(sw)
    db.session.flush()

    olt1 = NetworkDevice(
        name="DEMO-OLT-HUAWEI-01",
        ip_address="192.0.2.11",
        vendor="Huawei",
        device_type="olt",
        model="MA5800-X7",
        site="POP-WEST",
        tenant_id="demo",
        parent_device_id=sw.id,
        status="ONLINE",
        cpu_usage=22.0,
        memory_usage=49.0,
    )
    olt2 = NetworkDevice(
        name="DEMO-OLT-ZTE-02",
        ip_address="192.0.2.12",
        vendor="ZTE",
        device_type="olt",
        model="ZXA10 C320",
        site="POP-EAST",
        tenant_id="demo",
        parent_device_id=sw.id,
        status="ONLINE",
        cpu_usage=16.0,
        memory_usage=38.0,
    )
    db.session.add_all([olt1, olt2])
    db.session.flush()

    pon1 = OLTPonPort(olt_id=olt1.id, port_id=1, name="GPON 0/1/0", admin_status="up", oper_status="up", registered_onus=2, online_onus=2)
    db.session.add(pon1)
    db.session.flush()

    db.session.add_all([
        OLTOnu(olt_id=olt1.id, pon_port_id=pon1.id, onu_index=1, serial_number="HWTC90000001", customer_name="Demo Enterprise HQ", status="ONLINE", rx_power_dbm=-18.4, tx_power_dbm=2.1, vlan_id=201),
        OLTOnu(olt_id=olt1.id, pon_port_id=pon1.id, onu_index=2, serial_number="HWTC90000002", customer_name="Demo FTTH Home", status="ONLINE", rx_power_dbm=-21.7, tx_power_dbm=1.9, vlan_id=101),
        TopologyLink(source_device_id=ccr.id, target_device_id=sw.id, source_port="sfp-sfpplus1", target_port="Ethernet1", target_sysname=sw.name, protocol="LLDP"),
        TopologyLink(source_device_id=sw.id, target_device_id=olt1.id, source_port="Ethernet2", target_port="XGigabitEthernet0/0/1", target_sysname=olt1.name, protocol="LLDP"),
        TopologyLink(source_device_id=sw.id, target_device_id=olt2.id, source_port="Ethernet3", target_port="gei_1/3/1", target_sysname=olt2.name, protocol="LLDP"),
        InterfaceMetricHistory(device_id=ccr.id, if_index=1, rx_rate_mbps=420.5, tx_rate_mbps=810.2, created_at=now - timedelta(hours=2)),
        InterfaceMetricHistory(device_id=ccr.id, if_index=1, rx_rate_mbps=615.0, tx_rate_mbps=1240.8, created_at=now - timedelta(hours=1)),
        OLTDowntimeLog(olt_id=olt1.id, started_at=now - timedelta(hours=5), resolved_at=now - timedelta(hours=4, minutes=55), duration_seconds=300, cause="Demo Fiber Splice Test", status="resolved"),
        SyntheticProbe(name="Demo Core DNS", probe_type="dns", target="localhost", expected_status=200, tenant_id="demo", last_status="UP"),
    ])

    if not TenantBranding.query.filter_by(tenant_key="default").first():
        db.session.add(TenantBranding(tenant_key="default", org_name="OrbiNMS"))

    if not IPPool.query.filter_by(cidr="100.64.200.0/22").first():
        pool = IPPool(name="Demo CGNAT Pool", cidr="100.64.200.0/22", tenant_id="demo")
        db.session.add(pool)
        db.session.flush()
        db.session.add(IPSubPool(pool_id=pool.id, name="POP-WEST PPPoE", cidr="100.64.200.0/24", purpose="Customer Broadband"))

    if not LeasedLine.query.filter_by(circuit_id="DEMO-ILL-10G-01").first():
        db.session.add(LeasedLine(name="Demo Tata 10G DIA", circuit_id="DEMO-ILL-10G-01", customer_name="Demo Corp", endpoint_a="POP-CENTRAL", endpoint_b="IDC-West", ip_address="192.0.2.254", bandwidth_mbps=10000, status="ONLINE"))

    db.session.commit()
    return {"seeded": True, "devices_created": 4, "message": "Sandbox demo topology seeded cleanly."}
