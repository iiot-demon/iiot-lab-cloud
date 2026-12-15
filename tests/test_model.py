import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analytics"))
from model import ProcessAnalyzer, fit_model, normal_training_data, rule_violations, validate_value

NAMES = ("temperature", "level", "heater", "valve")


def cycle(model, values, missing=()):
    for name in NAMES:
        if name not in missing:
            model.ingest(f"factory/ot/{name}", {"value": values[name]})
    return model.ingest("factory/ot/gateway/status", {
        "connected": [name for name in NAMES if name not in missing],
        "errors": {name: "offline" for name in missing},
    })


class ModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fitted = fit_model(n=480)

    def setUp(self):
        self.engine = ProcessAnalyzer(model=self.fitted)
        self.good = {"temperature": 42.0, "level": 55.0,
                     "heater": True, "valve": False}

    def test_synthetic_training_shape_reproducible(self):
        a = normal_training_data(n=5, seed=13)
        b = normal_training_data(n=5, seed=13)
        self.assertEqual(a.shape, (5, 6))
        self.assertEqual(a.tolist(), b.tolist())

    def test_warmup_followed_by_scored_cycle(self):
        first = cycle(self.engine, self.good)
        second = cycle(self.engine, {**self.good, "temperature": 42.1})
        self.assertEqual(first["status"], "warming_up")
        self.assertIn(second["status"], ("normal", "anomaly"))
        self.assertIsInstance(second["ml_anomaly"], bool)
        self.assertIsInstance(second["rule_anomaly"], bool)
        self.assertIsInstance(second["score"], float)
        self.assertTrue(second["advisory_only"])

    def test_abrupt_temperature_injection_is_detected_by_rule(self):
        cycle(self.engine, self.good)
        detected = cycle(self.engine, {**self.good, "temperature": 105.0})
        self.assertEqual(detected["status"], "anomaly")
        self.assertTrue(detected["rule_anomaly"])
        self.assertIn("abrupt_temperature_change", detected["reasons"])

    def test_missing_modbus_endpoint_sets_degraded(self):
        cycle(self.engine, self.good)
        degraded = cycle(self.engine, self.good, missing=("heater",))
        self.assertEqual(degraded["status"], "degraded")
        self.assertEqual(degraded["missing"], ["heater"])
        self.assertIsNone(degraded["ml_anomaly"])
        self.assertEqual(cycle(self.engine, self.good)["status"], "warming_up")

    def test_missing_message_in_cycle_degrades(self):
        cycle(self.engine, self.good)
        for name in ("temperature", "level", "valve"):
            self.engine.ingest(f"factory/ot/{name}", {"value": self.good[name]})
        result = self.engine.ingest("factory/ot/gateway/status", {
            "connected": list(NAMES), "errors": {},
        })
        self.assertEqual(result["status"], "degraded")
        self.assertIn("heater", result["missing"])

    def test_invalid_sensor_value_cannot_be_scored(self):
        cycle(self.engine, self.good)
        for name in NAMES:
            self.engine.ingest(f"factory/ot/{name}", {
                "value": "malformed" if name == "temperature" else self.good[name]
            })
        result = self.engine.ingest("factory/ot/gateway/status", {
            "connected": list(NAMES), "errors": {},
        })
        self.assertEqual(result["status"], "degraded")

    def test_gateway_heartbeat_timeout_and_recovery(self):
        self.assertIsNone(self.engine.expire_gateway(now=100_000))
        cycle(self.engine, self.good)
        previous = self.engine.last_gateway_seen
        self.assertIsNone(self.engine.expire_gateway(after_seconds=12, now=previous + 11))
        event = self.engine.expire_gateway(after_seconds=12, now=previous + 13)
        self.assertEqual(event["status"], "stale")
        self.assertIn("gateway_heartbeat_timeout", event["reasons"])
        self.assertIsNone(self.engine.expire_gateway(after_seconds=12, now=previous + 15))
        self.assertEqual(cycle(self.engine, self.good)["status"], "warming_up")

    def test_concealed_valve_response_mismatch(self):
        for level in (50, 49.5, 49, 48.5):
            result = cycle(self.engine, {**self.good, "valve": True, "level": level})
        self.assertIn("valve_response_mismatch", result["reasons"])
        self.assertEqual(result["status"], "anomaly")

    def test_invalid_types(self):
        self.assertIsNone(validate_value("temperature", True))
        self.assertIsNone(validate_value("heater", 1))
        self.assertIsNone(validate_value("level", float("nan")))

    def test_low_level_heater_interlock_rule(self):
        values = {**self.good, "level": 2.0}
        self.assertIn("heater_on_with_low_level", rule_violations(values, 0, 0))


if __name__ == "__main__":
    unittest.main()
