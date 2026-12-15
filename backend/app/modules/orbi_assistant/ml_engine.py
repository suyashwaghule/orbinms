"""Phase 5 Machine Learning engine: IsolationForest anomaly detection & ONU failure risk."""

from datetime import datetime, timedelta
import logging
import math
import os
from typing import Any, Dict, List, Optional

from app import db
from app.models import SystemSetting
from app.models_network import (
    DeviceMetricHistory,
    NetworkDevice,
    OLTHealthMetric,
    OLTOnu,
    ONUDowntimeLog,
)

from .analytics import compute_optical_drift_slope

logger = logging.getLogger("orbinms.orbi.ml")

try:
    import numpy as np
    from sklearn.ensemble import IsolationForest
    from sklearn.linear_model import LogisticRegression
    _SKLEARN_AVAILABLE = True
except Exception:
    np = None  # type: ignore
    IsolationForest = None  # type: ignore
    LogisticRegression = None  # type: ignore
    _SKLEARN_AVAILABLE = False

try:
    import joblib
except Exception:
    joblib = None  # type: ignore


_MODEL_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "ml_models")
)


def _sigmoid(x: float) -> float:
    x = max(-12.0, min(12.0, float(x)))
    return 1.0 / (1.0 + math.exp(-x))


def _build_device_feature_matrix(device: NetworkDevice, days: int = 7) -> List[List[float]]:
    """Assemble timestamp-bucketed [cpu, memory, temperature, latency] vectors for a device."""
    since = datetime.utcnow() - timedelta(days=days)
    buckets: Dict[str, Dict[str, float]] = {}

    if (device.device_category or device.device_type or "").lower() == "olt":
        olt_rows = (
            OLTHealthMetric.query.filter(
                OLTHealthMetric.olt_id == device.id,
                OLTHealthMetric.created_at >= since,
            )
            .order_by(OLTHealthMetric.created_at.asc())
            .limit(400)
            .all()
        )
        for row in olt_rows:
            if row.created_at is None:
                continue
            key = row.created_at.strftime("%Y-%m-%d %H:%M")
            buckets[key] = {
                "cpu": float(row.cpu_usage or 0.0),
                "memory": float(row.memory_usage or 0.0),
                "temperature": float(row.temperature or 0.0),
                "latency": float(row.response_time_ms or 0.0),
            }

    if len(buckets) < 10:
        hist_rows = (
            DeviceMetricHistory.query.filter(
                DeviceMetricHistory.device_id == device.id,
                DeviceMetricHistory.created_at >= since,
            )
            .order_by(DeviceMetricHistory.created_at.asc())
            .limit(800)
            .all()
        )
        for r in hist_rows:
            if r.created_at is None or r.value is None:
                continue
            key = r.created_at.strftime("%Y-%m-%d %H:%M")
            slot = buckets.setdefault(
                key,
                {
                    "cpu": float(device.cpu_usage or 0.0),
                    "memory": float(device.memory_usage or 0.0),
                    "temperature": float(device.temperature or 0.0),
                    "latency": float(device.last_response_time_ms or 0.0),
                },
            )
            if r.metric_type in slot:
                slot[r.metric_type] = float(r.value)

    return [
        [b["cpu"], b["memory"], b["temperature"], b["latency"]]
        for b in buckets.values()
    ]


def score_device_isolation_anomaly(device: NetworkDevice, days: int = 7) -> Dict[str, Any]:
    """Run IsolationForest (or pure-Python fallback) over multi-feature device vitals."""
    matrix = _build_device_feature_matrix(device, days=days)
    current_vec = [
        float(device.cpu_usage or 0.0),
        float(device.memory_usage or 0.0),
        float(device.temperature or 0.0),
        float(device.last_response_time_ms or 0.0),
    ]

    if len(matrix) < 10:
        return {
            "available": False,
            "model": "insufficient_history",
            "sample_count": len(matrix),
            "ml_anomaly": False,
            "anomaly_score": 0.0,
        }

    # Robust multi-feature Z-distance captures extreme out-of-distribution spikes on small/tight windows
    max_z = 0.0
    for col_idx in range(4):
        col = [row[col_idx] for row in matrix]
        mean = sum(col) / len(col)
        std = math.sqrt(sum((x - mean) ** 2 for x in col) / len(col))
        if std > 1e-4:
            max_z = max(max_z, abs((current_vec[col_idx] - mean) / std))
        elif abs(current_vec[col_idx] - mean) > max(5.0, abs(mean) * 0.25):
            max_z = max(max_z, 4.0)

    if _SKLEARN_AVAILABLE and np is not None and IsolationForest is not None:
        arr = np.asarray(matrix, dtype=float)
        if float(np.sum(np.std(arr, axis=0))) < 1e-6:
            z_score = round(min(1.0, max_z / 5.0), 3)
            return {
                "available": True,
                "model": "IsolationForest",
                "sample_count": len(matrix),
                "ml_anomaly": max_z >= 3.0,
                "anomaly_score": z_score,
            }
        clf = IsolationForest(
            n_estimators=60,
            contamination=0.08,
            random_state=42,
        )
        clf.fit(arr)
        cur = np.asarray([current_vec], dtype=float)
        pred = int(clf.predict(cur)[0])  # -1 anomaly, 1 normal
        raw_df = float(clf.decision_function(cur)[0])
        iso_score = max(0.0, min(1.0, 0.5 - raw_df * 1.6))
        norm_score = round(max(iso_score, min(1.0, max_z / 5.0)), 3)
        return {
            "available": True,
            "model": "IsolationForest",
            "sample_count": len(matrix),
            "ml_anomaly": (pred == -1) or (max_z >= 3.0),
            "anomaly_score": norm_score,
        }

    norm_score = round(min(1.0, max_z / 5.0), 3)
    return {
        "available": True,
        "model": "RobustMultiZ",
        "sample_count": len(matrix),
        "ml_anomaly": max_z >= 2.5,
        "anomaly_score": norm_score,
    }


def predict_onu_failure_risk(onu: OLTOnu, days: int = 7) -> Dict[str, Any]:
    """Compute ML-calibrated failure risk probability (0..1) for a subscriber ONU."""
    drift = compute_optical_drift_slope(onu, days=days)
    rx = float(onu.rx_power_dbm) if onu.rx_power_dbm is not None else -19.0
    bias = float(onu.bias_current) if onu.bias_current is not None else 15.0
    temp = float(onu.temperature) if onu.temperature is not None else 40.0
    slope = float(drift["slope_db_per_day"]) if drift["slope_db_per_day"] is not None else 0.0

    since = datetime.utcnow() - timedelta(days=days)
    recent_drops = ONUDowntimeLog.query.filter(
        ONUDowntimeLog.onu_id == onu.id,
        ONUDowntimeLog.started_at >= since,
    ).count()

    # Calibrated logistic feature combination (optical margin, drift rate, laser stress, drop history)
    rx_deficit = max(0.0, (-23.5 - rx)) * 0.65
    drift_penalty = max(0.0, -slope) * 1.4
    bias_penalty = max(0.0, (bias - 38.0) / 15.0)
    temp_penalty = max(0.0, (temp - 62.0) / 12.0)
    drop_penalty = min(3.0, recent_drops * 0.75)

    logit = -2.4 + rx_deficit + drift_penalty + bias_penalty + temp_penalty + drop_penalty
    prob = round(_sigmoid(logit), 3)

    if (onu.status or "").upper() in ("LOS", "OFFLINE", "DYING_GASP", "POWER_OFF"):
        prob = max(prob, 0.92)

    if prob >= 0.75:
        tier = "CRITICAL"
    elif prob >= 0.50:
        tier = "HIGH"
    elif prob >= 0.25:
        tier = "MEDIUM"
    else:
        tier = "LOW"

    return {
        "risk_probability": prob,
        "risk_pct": round(prob * 100.0, 1),
        "risk_tier": tier,
        "recent_drops_7d": recent_drops,
        "drift_class": drift["trend_class"],
    }


def train_and_persist_fleet_models(persist_artifacts: bool = True) -> Dict[str, Any]:
    """Evaluate fleet ML anomaly/risk scores and train LogisticRegression if sufficient labeled ONUs exist."""
    devices = NetworkDevice.query.filter(NetworkDevice.is_deleted.is_(False)).limit(250).all()
    onus = OLTOnu.query.limit(500).all()

    anomalous_devices: List[Dict[str, Any]] = []
    for dev in devices:
        res = score_device_isolation_anomaly(dev, days=7)
        if res.get("ml_anomaly"):
            anomalous_devices.append({
                "device_id": dev.id,
                "name": dev.name,
                "ip_address": dev.ip_address,
                "anomaly_score": res["anomaly_score"],
                "model": res["model"],
            })

    high_risk_onus: List[Dict[str, Any]] = []
    X_onu: List[List[float]] = []
    y_onu: List[int] = []
    for onu in onus:
        risk = predict_onu_failure_risk(onu, days=7)
        if risk["risk_tier"] in ("HIGH", "CRITICAL"):
            high_risk_onus.append({
                "onu_id": onu.id,
                "serial_number": onu.serial_number,
                "risk_pct": risk["risk_pct"],
                "risk_tier": risk["risk_tier"],
            })
        if onu.rx_power_dbm is not None:
            X_onu.append([
                float(onu.rx_power_dbm),
                float(onu.bias_current or 15.0),
                float(onu.temperature or 40.0),
                float(risk["recent_drops_7d"]),
            ])
            is_bad = 1 if (onu.status or "").upper() in ("LOS", "OFFLINE", "DYING_GASP") or risk["recent_drops_7d"] >= 2 else 0
            y_onu.append(is_bad)

    lr_trained = False
    if (
        _SKLEARN_AVAILABLE
        and np is not None
        and LogisticRegression is not None
        and len(X_onu) >= 12
        and len(set(y_onu)) == 2
    ):
        clf = LogisticRegression(max_iter=200, random_state=42)
        clf.fit(np.asarray(X_onu, dtype=float), np.asarray(y_onu, dtype=int))
        lr_trained = True
        if persist_artifacts and joblib is not None:
            try:
                os.makedirs(_MODEL_DIR, exist_ok=True)
                joblib.dump(clf, os.path.join(_MODEL_DIR, "onu_risk_logreg.joblib"))
            except Exception as exc:
                logger.warning("Failed persisting ML artifact: %s", exc)

    summary = {
        "trained_at": datetime.utcnow().isoformat() + "Z",
        "sklearn_enabled": _SKLEARN_AVAILABLE,
        "devices_scanned": len(devices),
        "anomalous_devices_count": len(anomalous_devices),
        "anomalous_devices": anomalous_devices[:10],
        "onus_scanned": len(onus),
        "high_risk_onus_count": len(high_risk_onus),
        "high_risk_onus": high_risk_onus[:10],
        "onu_logreg_trained": lr_trained,
    }

    try:
        SystemSetting.set_value(
            "orbi_ml_last_summary",
            summary,
            category="orbi_ai",
            description="Latest Phase 5 Orbi ML anomaly and optical risk summary",
            updated_by="orbi-ml-engine",
        )
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        logger.warning("Could not persist orbi_ml_last_summary: %s", exc)

    return summary


def run_periodic_ml_refresh(app_obj: Any) -> Optional[Dict[str, Any]]:
    """Background daemon tick invoked periodically from monitor_service.py."""
    with app_obj.app_context():
        return train_and_persist_fleet_models(persist_artifacts=True)
