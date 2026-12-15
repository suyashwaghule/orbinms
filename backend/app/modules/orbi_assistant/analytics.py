"""Pure-Python rolling statistical baselines, Z-scores, and optical drift slope analytics."""

from datetime import datetime, timedelta
import math
from typing import Any, Dict, List, Optional, Tuple

from app.models_network import (
    DeviceMetricHistory,
    InterfaceMetricHistory,
    NetworkDevice,
    OLTOnu,
    OLTPonPerfMetric,
    ONUOpticalMetric,
    ONUTrafficMetric,
)
from app.monitoring.v2.sla_reports import compute_95th_percentile


def _round_opt(val: Optional[float], digits: int = 2) -> Optional[float]:
    if val is None:
        return None
    return round(float(val), digits)


def compute_series_stats(
    values: List[float],
    current: Optional[float] = None,
    z_threshold: float = 2.0,
) -> Dict[str, Any]:
    """Compute mean, std-dev, 95th percentile, and Z-score anomaly flag for a numeric series."""
    clean = [float(v) for v in values if v is not None]
    if not clean:
        return {
            "count": 0,
            "mean": None,
            "std": None,
            "p95": None,
            "min": None,
            "max": None,
            "current": _round_opt(current),
            "z_score": None,
            "is_anomaly": False,
            "direction": "none",
        }

    n = len(clean)
    mean = sum(clean) / n
    variance = sum((x - mean) ** 2 for x in clean) / n
    std = math.sqrt(variance)
    p95 = compute_95th_percentile(clean)

    latest = float(current) if current is not None else clean[-1]
    z_score: Optional[float] = None
    is_anomaly = False
    direction = "normal"

    # Require >= 5 samples and meaningful variance before flagging sigma spikes
    if n >= 5 and std > 1e-4:
        z_score = (latest - mean) / std
        if abs(z_score) >= z_threshold:
            is_anomaly = True
            direction = "high" if z_score > 0 else "low"

    return {
        "count": n,
        "mean": round(mean, 2),
        "std": round(std, 2),
        "p95": round(p95, 2),
        "min": round(min(clean), 2),
        "max": round(max(clean), 2),
        "current": round(latest, 2),
        "z_score": round(z_score, 2) if z_score is not None else None,
        "is_anomaly": is_anomaly,
        "direction": direction,
    }


def _linear_regression_per_day(points: List[Tuple[datetime, float]]) -> Tuple[Optional[float], Optional[float]]:
    """Return (slope_per_day, r_squared) via ordinary least squares over timestamped samples."""
    if len(points) < 2:
        return None, None

    t0 = points[0][0]
    xs = [max(0.0, (ts - t0).total_seconds() / 86400.0) for ts, _ in points]
    ys = [float(val) for _, val in points]

    span_days = xs[-1] - xs[0]
    if span_days < 1e-4:
        return 0.0, 0.0

    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx <= 1e-9:
        return 0.0, 0.0

    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    syy = sum((y - my) ** 2 for y in ys)
    slope = sxy / sxx

    r_sq = (sxy * sxy) / (sxx * syy) if syy > 1e-9 else 0.0
    return round(slope, 3), round(min(1.0, max(0.0, r_sq)), 3)


def compute_device_baselines(device: NetworkDevice, days: int = 7) -> Dict[str, Any]:
    """Compute 7-day rolling baselines, P95, and sigma anomalies for a NetworkDevice."""
    since = datetime.utcnow() - timedelta(days=days)
    rows = (
        DeviceMetricHistory.query.filter(
            DeviceMetricHistory.device_id == device.id,
            DeviceMetricHistory.created_at >= since,
        )
        .order_by(DeviceMetricHistory.created_at.asc())
        .limit(1000)
        .all()
    )

    grouped: Dict[str, List[float]] = {}
    for row in rows:
        if row.value is not None:
            grouped.setdefault(row.metric_type, []).append(float(row.value))

    current_map = {
        "cpu": device.cpu_usage,
        "memory": device.memory_usage,
        "temperature": device.temperature,
        "latency": device.last_response_time_ms,
        "packet_loss": device.last_packet_loss,
    }

    metrics: Dict[str, Dict[str, Any]] = {}
    anomalies: List[str] = []

    for mtype, vals in grouped.items():
        stats = compute_series_stats(vals, current=current_map.get(mtype))
        metrics[mtype] = stats
        if stats["is_anomaly"] and stats["z_score"] is not None:
            anomalies.append(
                f"{mtype.upper()} is at {stats['current']} vs {days}d baseline mean {stats['mean']} "
                f"(P95 {stats['p95']}, {stats['z_score']:+.1f} sigma)."
            )

    # Interface throughput / error baseline
    iface_rows = (
        InterfaceMetricHistory.query.filter(
            InterfaceMetricHistory.device_id == device.id,
            InterfaceMetricHistory.created_at >= since,
        )
        .order_by(InterfaceMetricHistory.created_at.asc())
        .limit(1000)
        .all()
    )
    if iface_rows:
        rx_vals = [float(r.rx_rate_mbps or 0.0) for r in iface_rows]
        tx_vals = [float(r.tx_rate_mbps or 0.0) for r in iface_rows]
        err_vals = [float((r.in_errors or 0) + (r.out_errors or 0)) for r in iface_rows]
        metrics["iface_rx_mbps"] = compute_series_stats(rx_vals)
        metrics["iface_tx_mbps"] = compute_series_stats(tx_vals)
        err_stats = compute_series_stats(err_vals)
        metrics["iface_errors"] = err_stats
        if err_stats["is_anomaly"] and err_stats["direction"] == "high":
            anomalies.append(
                f"Interface error spike: {err_stats['current']} errors vs {days}d mean {err_stats['mean']} "
                f"({err_stats['z_score']:+.1f} sigma)."
            )

    # PON performance baseline for OLTs
    pon_rows = (
        OLTPonPerfMetric.query.filter(
            OLTPonPerfMetric.olt_id == device.id,
            OLTPonPerfMetric.created_at >= since,
        )
        .order_by(OLTPonPerfMetric.created_at.asc())
        .limit(1000)
        .all()
    )
    if pon_rows:
        pon_down = [float(p.down_speed_mbps or 0.0) for p in pon_rows]
        pon_crc = [float(p.crc_errors_delta or 0) for p in pon_rows]
        metrics["pon_down_mbps"] = compute_series_stats(pon_down)
        crc_stats = compute_series_stats(pon_crc)
        metrics["pon_crc_delta"] = crc_stats
        if crc_stats["is_anomaly"] and crc_stats["direction"] == "high":
            anomalies.append(
                f"PON CRC error burst ({crc_stats['current']} vs {days}d mean {crc_stats['mean']}, {crc_stats['z_score']:+.1f} sigma)."
            )

    return {
        "days": days,
        "metrics": metrics,
        "anomalies": anomalies,
    }


def compute_optical_drift_slope(onu: OLTOnu, days: int = 7, critical_rx_dbm: float = -28.0) -> Dict[str, Any]:
    """Compute optical Rx slope (dB/day), laser bias drift, and days-to-critical estimate."""
    since = datetime.utcnow() - timedelta(days=days)
    samples = (
        ONUOpticalMetric.query.filter(
            ONUOpticalMetric.onu_id == onu.id,
            ONUOpticalMetric.created_at >= since,
        )
        .order_by(ONUOpticalMetric.created_at.asc())
        .limit(500)
        .all()
    )

    rx_points: List[Tuple[datetime, float]] = [
        (s.sample_timestamp or s.created_at, float(s.rx_power_dbm))
        for s in samples
        if s.rx_power_dbm is not None and (s.sample_timestamp or s.created_at) is not None
    ]
    bias_points: List[Tuple[datetime, float]] = [
        (s.sample_timestamp or s.created_at, float(s.bias_current))
        for s in samples
        if s.bias_current is not None and (s.sample_timestamp or s.created_at) is not None
    ]

    if len(rx_points) < 2:
        return {
            "sample_count": len(rx_points),
            "slope_db_per_day": None,
            "bias_slope_ma_per_day": None,
            "r_squared": None,
            "projected_days_to_critical": None,
            "net_change_db": _round_opt(onu.rx_power_delta_db),
            "trend_class": "INSUFFICIENT_DATA",
            "rx_stats": compute_series_stats([p[1] for p in rx_points], current=onu.rx_power_dbm),
        }

    slope_db, r_sq = _linear_regression_per_day(rx_points)
    bias_slope, _ = _linear_regression_per_day(bias_points)
    net_change = round(rx_points[-1][1] - rx_points[0][1], 2)
    latest_rx = float(onu.rx_power_dbm) if onu.rx_power_dbm is not None else rx_points[-1][1]

    projected_days: Optional[float] = None
    if slope_db is not None and slope_db < -0.05 and latest_rx > critical_rx_dbm:
        projected_days = round((latest_rx - critical_rx_dbm) / abs(slope_db), 1)

    if net_change <= -2.5 or (slope_db is not None and slope_db <= -1.0):
        trend_class = "SHARP_DROP"
    elif slope_db is not None and slope_db <= -0.15:
        trend_class = "GRADUAL_DRIFT"
    else:
        trend_class = "STABLE"

    return {
        "sample_count": len(rx_points),
        "slope_db_per_day": slope_db,
        "bias_slope_ma_per_day": bias_slope,
        "r_squared": r_sq,
        "projected_days_to_critical": projected_days,
        "net_change_db": net_change,
        "trend_class": trend_class,
        "rx_stats": compute_series_stats([p[1] for p in rx_points], current=latest_rx),
    }


def compute_onu_traffic_baseline(onu: OLTOnu, days: int = 7) -> Dict[str, Any]:
    """Compute 7-day traffic P95 and Z-score anomalies for an ONU."""
    since = datetime.utcnow() - timedelta(days=days)
    rows = (
        ONUTrafficMetric.query.filter(
            ONUTrafficMetric.onu_id == onu.id,
            ONUTrafficMetric.created_at >= since,
        )
        .order_by(ONUTrafficMetric.created_at.asc())
        .limit(500)
        .all()
    )
    if not rows:
        return {"sample_count": 0, "rx_mbps": None, "tx_mbps": None}

    return {
        "sample_count": len(rows),
        "rx_mbps": compute_series_stats([float(r.rx_rate_mbps or 0.0) for r in rows], current=onu.rx_rate_mbps),
        "tx_mbps": compute_series_stats([float(r.tx_rate_mbps or 0.0) for r in rows], current=onu.tx_rate_mbps),
    }
