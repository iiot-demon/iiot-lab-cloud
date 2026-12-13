import json
import unittest
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]


class StructureTests(unittest.TestCase):
    def test_services_are_separate_from_ot(self):
        compose = yaml.safe_load((ROOT / "compose.yaml").read_text())
        self.assertEqual(set(compose["services"]), {"cloud-broker", "node-red", "analytics"})
        self.assertIn("CLOUD_MQTT_BIND_IP:-127.0.0.1",
                      compose["services"]["cloud-broker"]["ports"][0])
        self.assertIn("NODE_RED_BIND_IP:-127.0.0.1", compose["services"]["node-red"]["ports"][0])

    def test_node_red_flow_endpoints(self):
        nodes = json.loads((ROOT / "node-red/flows.json").read_text())
        mqtt_inputs = [n for n in nodes if n.get("type") == "mqtt in"]
        self.assertIn("factory/ot/#", {n.get("topic") for n in mqtt_inputs})
        self.assertIn("factory/analytics/#", {n.get("topic") for n in mqtt_inputs})
        http_endpoints = {n.get("url") for n in nodes if n.get("type") == "http in"}
        self.assertIn("/iiot", http_endpoints)
        self.assertIn("/iiot/status", http_endpoints)
        html = next(n["template"] for n in nodes if n.get("id") == "html-template")
        self.assertIn("Recent anomalies and outages", html)
        self.assertIn("Gateway silent", html)
        ids = {n["id"] for n in nodes}
        self.assertEqual(len(ids), len(nodes))
        for node in nodes:
            for outputs in node.get("wires", []):
                for target in outputs:
                    self.assertIn(target, ids, f"dangling Node-RED wire: {target}")

    def test_explicit_secure_not_implemented(self):
        secure = yaml.safe_load((ROOT / "scenarios/secure.yml").read_text())
        self.assertEqual(secure["status"], "planned_not_deployable")


if __name__ == "__main__":
    unittest.main()
