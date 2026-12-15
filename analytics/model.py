"""Reproducible, deliberately small process-anomaly model.

The model is trained on generated *normal* tank operation; it is an advisory
process monitor, NOT a cybersecurity intrusion detector or safety controller.
"""
from __future__ import annotations

import math
import time
from datetime import datetime, timezone

import numpy as np
from sklearn.ensemble import IsolationForest

SENSORS = ("temperature", "level", "heater", "valve")
MODEL_VERSION = "iforest-synthetic-v2"


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def normal_training_data(n: int = 1800, seed: int = 2026) -> np.ndarray:
    """Normal-operation synthetic examples; scales are per ~2s gateway cycle."""
    rng = np.random.default_rng(seed)
    t = rng.uniform(19.0, 55.0, size=n)
    l = rng.uniform(12.0, 92.0, size=n)
    heater = np.where(t < 44.0, 1, np.where(t > 51.0, 0, rng.integers(0, 2, n)))
    valve = np.where(l < 30.0, 1, np.where(l > 72.0, 0, rng.integers(0, 2, n)))
    # Match the educational tank's approximate 2 s physical response.
    delta_t = 2 * (0.8 * heater - 0.02 * (t - 20)) + rng.normal(0, 0.18, n)
    delta_l = 2 * (2 * valve - 0.25) + rng.normal(0, 0.2, n)
    return np.column_stack((t, l, heater, valve, delta_t, delta_l))


def fit_model(n: int = 1800) -> IsolationForest:
    return IsolationForest(
        n_estimators=90, contamination=0.03, random_state=2026, n_jobs=1
    ).fit(normal_training_data(n))


def validate_value(name, value):
    if name in ("temperature", "level"):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        if not math.isfinite(float(value)):
            return None
        return float(value)
    if name in ("heater", "valve"):
        return value if isinstance(value, bool) else None
    return None


def rule_violations(current: dict, delta_t: float, delta_l: float) -> list[str]:
    reasons = []
    t, l = current["temperature"], current["level"]
    if not (0 <= t <= 90):
        reasons.append("temperature_outside_test_envelope")
    if not (0 <= l <= 100):
        reasons.append("level_outside_physical_range")
    if current["heater"] and l <= 5:
        reasons.append("heater_on_with_low_level")
    if abs(delta_t) > 4:
        reasons.append("abrupt_temperature_change")
    if abs(delta_l) > 8:
        reasons.append("abrupt_level_change")
    return reasons


class ProcessAnalyzer:
    """One feature vector per gateway/status marker; requires a complete cycle."""

    def __init__(self, model=None):
        self.model = model if model is not None else fit_model()
        self.latest = {}
        self.seen_this_cycle = set()
        self.previous = None
        self.last = {"status": "waiting", "model_version": MODEL_VERSION,
                     "timestamp": now_iso(), "reason": "Awaiting gateway data"}
        self.cycles = 0
        self.last_gateway_seen = None
        self.timeout_reported = False
        self.mismatch = {'valve': 0, 'heater': 0}

    def expire_gateway(self, after_seconds: float = 12.0, now=None):
        """One stale alert if a previously active gateway goes silent."""
        clock = time.monotonic() if now is None else now
        if self.last_gateway_seen is None or self.timeout_reported:
            return None
        if clock - self.last_gateway_seen < after_seconds:
            return None
        self.timeout_reported = True
        self.previous = None
        self.mismatch = {'valve': 0, 'heater': 0}
        self.seen_this_cycle.clear()
        self.last = {
            "status": "stale", "timestamp": now_iso(),
            "model_version": MODEL_VERSION, "ml_anomaly": None,
            "rule_anomaly": None, "score": None, "missing": list(SENSORS),
            "reasons": ["gateway_heartbeat_timeout"],
            "source": "simulated-cloud-analytics", "advisory_only": True,
        }
        return self.last

    def ingest(self, topic: str, payload: dict):
        if not isinstance(payload, dict):
            return None
        prefix = "factory/ot/"
        if not topic.startswith(prefix):
            return None
        name = topic[len(prefix):]
        if name in SENSORS:
            value = validate_value(name, payload.get("value"))
            if value is not None:
                self.latest[name] = value
                self.seen_this_cycle.add(name)
            else:
                self.latest.pop(name, None)
                self.seen_this_cycle.discard(name)
            return None
        if name != "gateway/status":
            return None
        return self._finish_cycle(payload)

    def _finish_cycle(self, gateway_status: dict):
        self.cycles += 1
        self.last_gateway_seen = time.monotonic()
        self.timeout_reported = False
        timestamp = now_iso()
        available = gateway_status.get("connected")
        if not isinstance(available, list):
            available = []
        errors = gateway_status.get("errors", {})
        if not isinstance(errors, dict):
            errors = {}
        missing = sorted(
            set(SENSORS) - self.seen_this_cycle
            | (set(SENSORS) - set(available))
        )
        self.seen_this_cycle.clear()
        if missing or errors:
            self.previous = None  # warm up again after a communications outage
            self.mismatch = {'valve': 0, 'heater': 0}
            self.last = {
                "status": "degraded", "timestamp": timestamp,
                "model_version": MODEL_VERSION, "ml_anomaly": None,
                "rule_anomaly": None, "score": None, "missing": missing,
                "errors": errors,
                "reasons": ["incomplete_gateway_cycle"],
                "source": "simulated-cloud-analytics",
                "advisory_only": True,
            }
            return self.last
        current = {name: self.latest[name] for name in SENSORS}
        if self.previous is None:
            self.previous = current
            self.last = {
                "status": "warming_up", "timestamp": timestamp,
                "model_version": MODEL_VERSION, "ml_anomaly": None,
                "rule_anomaly": None, "score": None,
                "reasons": ["need_previous_complete_cycle"],
                "sample": current, "source": "simulated-cloud-analytics",
                "advisory_only": True,
            }
            return self.last
        delta_t = current["temperature"] - self.previous["temperature"]
        delta_l = current["level"] - self.previous["level"]
        # Directional consistency over three stable actuator observations.
        # Avoid tank boundaries and transitions; do not infer a specific cause.
        valve_bad = (current["valve"] == self.previous["valve"]
                     and 2 < current["level"] < 98
                     and ((current["valve"] and delta_l < -0.15)
                          or (not current["valve"] and delta_l > 0.25)))
        heater_bad = (current["heater"] == self.previous["heater"]
                      and current["level"] > 5 and 23 < current["temperature"] < 48
                      and ((current["heater"] and delta_t < -0.15)
                           or (not current["heater"] and delta_t > 0.15)))
        for key, bad in (("valve", valve_bad), ("heater", heater_bad)):
            self.mismatch[key] = self.mismatch[key] + 1 if bad else 0
        self.previous = current
        vector = np.array([[
            current["temperature"], current["level"],
            float(current["heater"]), float(current["valve"]),
            delta_t, delta_l,
        ]], dtype=float)
        score = float(self.model.decision_function(vector)[0])
        ml_anomaly = bool(self.model.predict(vector)[0] == -1)
        violations = rule_violations(current, delta_t, delta_l)
        violations += [key + '_response_mismatch' for key, count in self.mismatch.items() if count >= 3]
        reasons = list(violations)
        if ml_anomaly:
            reasons.append("isolation_forest_outlier")
        anomaly = ml_anomaly or bool(violations)
        self.last = {
            "status": "anomaly" if anomaly else "normal",
            "timestamp": timestamp, "model_version": MODEL_VERSION,
            "ml_anomaly": ml_anomaly, "rule_anomaly": bool(violations),
            "score": score, "reasons": reasons, "sample": current,
            "delta_temperature": delta_t, "delta_level": delta_l,
            "source": "simulated-cloud-analytics", "advisory_only": True,
        }
        return self.last
