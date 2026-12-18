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
            self.assertFalse(play["become"])
            self.assertTrue(play["gather_facts"])
            self.assertEqual(play["tasks"][0]["ansible.builtin.import_tasks"], "../tasks/vxlan-docker.yml")
            for task in play["tasks"]:
                if task.get("become"):
                    self.assertIn(task["name"], {
                        "Require active segmentation guard (infra ovs-host up first)",
                        "Require guard",
                        "Recover env ownership from previous rootful deployment",
                    })

    def test_rootless_preflight(self):
        tasks = yaml.safe_load((ROOT / "ansible/tasks/vxlan-docker.yml").read_text())
        self.assertIn("user_uid", tasks[0]["ansible.builtin.assert"]["that"])
        self.assertEqual(tasks[1]["ansible.builtin.command"]["argv"], ["docker", "info"])
        self.assertTrue(all(not task.get("become") for task in tasks))

    def test_env_recovery_is_scoped(self):
        play = yaml.safe_load((ROOT / "ansible/playbooks/vxlan-up.yml").read_text())[0]
        task = next(t for t in play["tasks"] if t["name"] == "Recover env ownership from previous rootful deployment")
        self.assertTrue(task["become"])
        self.assertEqual(task["ansible.builtin.file"]["path"], "{{ cloud_root }}/.env")
        self.assertFalse(task["ansible.builtin.file"]["follow"])
        self.assertIn("cloud_env.stat.uid == 0", task["when"])
