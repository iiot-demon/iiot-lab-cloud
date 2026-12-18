import unittest
from pathlib import Path
import yaml
ROOT = Path(__file__).resolve().parents[1]
class CloudOverlayTests(unittest.TestCase):
    def test_debian_cloud(self):
        compose = yaml.safe_load((ROOT / "compose.yaml").read_text())
        self.assertEqual(compose["networks"]["default"]["driver_opts"]["com.docker.network.bridge.name"], "br-iiot-cloud")
        self.assertIn("cloud_bind_ip=172.30.99.2", (ROOT / "ansible/inventory.vxlan.ini").read_text())
        for action in ("up", "verify", "down"):
            play = yaml.safe_load((ROOT / "ansible/playbooks" / ("vxlan-" + action + ".yml")).read_text())[0]
            self.assertEqual(play["hosts"], "cloud")
            self.assertTrue(play["become"])
