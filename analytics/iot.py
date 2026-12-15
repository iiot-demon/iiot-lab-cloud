"""Read-only analytics for independently timed factory device streams.

Thresholds are lab policies, not occupational limits or evidence of sabotage.
No simulator ground truth or command channel is consumed.
"""
import math
import time
from datetime import datetime, timezone

TOPICS = {
    "factory/ot/camera/camera-01": "camera",
    "factory/ot/environment/environment-01": "environment",
    "factory/ot/energy/energy-01": "energy",
    "factory/ot/phone/accelerometer": "vibration",
}
EXPECTED = ("camera", "environment", "energy")
POLICY = {"occupancy_limit": 2, "visibility_min": .25, "scene_change_max": .65,
          "motion_max": .85, "co2_max_ppm": 1500, "temperature_max_c": 35,
          "humidity_max_pct": 80, "pm25_max_ug_m3": 50, "power_max_kw": 5.0,
          "vibration_delta_max": 3.0}


def utc():
    return datetime.now(timezone.utc)


def number(value, low, high):
    if (type(value) not in (int, float) or not math.isfinite(value)
            or not low <= value <= high):
        raise ValueError("invalid numeric field")
    return value


def boolean(value):
    if type(value) is not bool:
        raise ValueError("invalid boolean field")
    return value


def parse_stamp(value):
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("timestamp must have timezone")
    return stamp


def observations(kind, p):
    def n(key, low, high):
        return number(p[key], low, high)
    if kind == "camera":
        count = p["person_count"]
        if count is not None and (type(count) is not int or not 0 <= count <= 10):
            raise ValueError("invalid occupancy")
        motion = p["motion_score"]
        if motion is not None:
            number(motion, 0, 1)
        if p.get("zone") != "production-restricted":
            raise ValueError("unknown camera zone")
        return {"person_count": count, "motion_score": motion,
                "visibility": n("visibility", 0, 1), "scene_change": n("scene_change", 0, 1)}
    if kind == "environment":
        if p.get("zone") != "production-restricted":
            raise ValueError("unknown environmental zone")
        return {key: n(key, lo, hi) for key, lo, hi in (
            ("ambient_temperature_c", -50, 100), ("humidity_pct", 0, 100),
            ("co2_ppm", 0, 10000), ("pm25_ug_m3", 0, 1000),
            ("ventilation_command_pct", 0, 100), ("ventilation_speed_pct", 0, 100)
        )} | {"smoke_detected": boolean(p["smoke_detected"])}
    if kind == "energy":
        return {key: n(key, lo, hi) for key, lo, hi in (
            ("power_kw", 0, 1000), ("energy_kwh", 0, 1e12),
            ("voltage_v", 0, 1000), ("current_a", 0, 10000)
        )} | {"inputs_valid": boolean(p["inputs_valid"])}
    return {axis: n(axis, -1000, 1000) for axis in ("x", "y", "z")}


def rules(kind, s, policy):
    reasons = []
    if kind == "camera":
        if s["visibility"] < policy["visibility_min"]:
            reasons.append("suspected_camera_obstruction")
        elif s["person_count"] is None:
            reasons.append("occupancy_unknown")
        elif s["person_count"] > policy["occupancy_limit"]:
            reasons.append("restricted_zone_overcrowding")
        if s["scene_change"] > policy["scene_change_max"]:
            reasons.append("suspected_camera_displacement")
        if s["motion_score"] is not None and s["motion_score"] > policy["motion_max"]:
            reasons.append("unusual_motion")
    elif kind == "environment":
        for key, limit, code in (
            ("co2_ppm", "co2_max_ppm", "high_co2"),
            ("ambient_temperature_c", "temperature_max_c", "high_ambient_temperature"),
            ("humidity_pct", "humidity_max_pct", "high_humidity"),
            ("pm25_ug_m3", "pm25_max_ug_m3", "high_particulate_matter"),
        ):
            if s[key] > policy[limit]:
                reasons.append(code)
        if s["smoke_detected"]:
            reasons.append("smoke_detected")
        if s["ventilation_command_pct"] >= 30 and s["ventilation_speed_pct"] <= 5:
            reasons.append("ventilation_response_mismatch")
    elif kind == "energy":
        if not s["inputs_valid"]:
            reasons.append("energy_inputs_unavailable")
        if s["power_kw"] > policy["power_max_kw"]:
            reasons.append("high_power_consumption")
    elif s.get("acceleration_delta") is not None:
        if s["acceleration_delta"] > policy["vibration_delta_max"]:
            reasons.append("abrupt_acceleration_change")
    return reasons


class IoTAnalyzer:
    def __init__(self, timeout=12, policy=None, clock=time.monotonic, wall=utc):
        self.timeout = max(3, timeout)
        self.policy = {**POLICY, **(policy or {})}
        self.clock, self.wall = clock, wall
        self.started = clock()
        self.streams = {k: {"last_progress": None, "last_receipt": None,
                            "boot": None, "sequence": None, "stamp": None,
                            "retired": [], "sample": None, "reasons": [],
                            "status": "waiting"} for k in (*EXPECTED, "vibration")}
        self.rejected = 0

    def snapshot(self, kind):
        s = self.streams[kind]
        now = self.clock()
        return {"category": kind, "status": s["status"], "reasons": list(s["reasons"]),
                "sample": s["sample"], "sequence": s["sequence"],
                "source_timestamp": s["stamp"].isoformat() if s["stamp"] else None,
                "age_seconds": round(now - s["last_progress"], 1) if s["last_progress"] is not None else None,
                "timestamp": self.wall().isoformat(), "advisory_only": True}

    def reject(self):
        self.rejected += 1
        return None

    def ingest(self, topic, payload, retained=False):
        kind = TOPICS.get(topic)
        if not kind:
            return None
        if retained or not isinstance(payload, dict):
            return self.reject()
        try:
            if kind == "vibration":
                stamp = parse_stamp(payload["received_at"])
                boot, seq = None, None
            else:
                if type(payload["schema_version"]) is not int or payload["schema_version"] != 1:
                    raise ValueError("schema mismatch")
                if payload["category"] != kind or payload["device_id"] != topic.rsplit("/", 1)[1]:
                    raise ValueError("identity mismatch")
                boot, seq = payload["boot_id"], payload["sequence"]
                if not isinstance(boot, str) or not 0 < len(boot) <= 128 or type(seq) is not int or seq <= 0:
                    raise ValueError("invalid boot or sequence")
                stamp = parse_stamp(payload["timestamp"])
            sample = observations(kind, payload)
            age = (self.wall() - stamp).total_seconds()
            if age < -5 or age > self.timeout:
                old = self.streams[kind]
                if kind != "vibration" and old["boot"] == boot and old["sequence"] == seq and old["stamp"] == stamp:
                    old["last_receipt"] = self.clock()
                    return None
                raise ValueError("source timestamp outside freshness window")
        except (ValueError, KeyError, TypeError, OverflowError):
            return self.reject()

        s = self.streams[kind]
        now = self.clock()
        if kind != "vibration":
            if boot in s["retired"]:
                return self.reject()
            if s["boot"] == boot and s["sequence"] is not None:
                if seq < s["sequence"] or stamp < s["stamp"]:
                    return self.reject()
                if seq == s["sequence"]:
                    # Same frame: useful for distinguishing frozen replay from silence,
                    # but must not refresh progress or overwrite data.
                    if stamp == s["stamp"]:
                        s["last_receipt"] = now
                    return None
            elif s["boot"] is not None:
                if stamp < s["stamp"]:
                    return self.reject()
                s["retired"] = (s["retired"] + [s["boot"]])[-16:]
        else:
            if s["stamp"] is not None and stamp <= s["stamp"]:
                return self.reject()
            sample["magnitude"] = round(math.sqrt(sum(sample[a] ** 2 for a in "xyz")), 3)
            sample["acceleration_delta"] = (
                round(math.sqrt(sum((sample[a] - s["sample"][a]) ** 2 for a in "xyz")), 3)
                if s["sample"] is not None and s["last_progress"] is not None
                and now - s["last_progress"] <= self.timeout else None)
        reasons = rules(kind, sample, self.policy)
        status = "anomaly" if reasons else "normal"
        if reasons == ["energy_inputs_unavailable"] or reasons == ["occupancy_unknown"]:
            status = "degraded"
        s.update(last_progress=now, last_receipt=now, boot=boot, sequence=seq,
                 stamp=stamp, sample=sample, reasons=reasons, status=status)
        return self.snapshot(kind)

    def expire(self):
        now = self.clock()
        events = []
        for kind, s in self.streams.items():
            if s["last_progress"] is None and kind == "vibration":
                continue  # optional phone: never connected is not an incident
            since = s["last_progress"] if s["last_progress"] is not None else self.started
            if now - since < self.timeout:
                continue
            # Repeated fresh-enough copies stop advancing sequence before they age out.
            frozen = (s["last_receipt"] is not None and s["last_progress"] is not None
                      and s["last_receipt"] > s["last_progress"]
                      and now - s["last_receipt"] < self.timeout)
            reason = "telemetry_frozen" if frozen else "telemetry_timeout"
            if s["status"] == "stale" and s["reasons"] == [reason]:
                continue
            s.update(status="stale", reasons=[reason])
            events.append(self.snapshot(kind))
        return events
