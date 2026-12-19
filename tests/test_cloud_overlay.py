import unittest
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]

class CloudOverlayTests(unittest.TestCase):
    def load(self, name):
        return yaml.safe_load((ROOT / name).read_text())

    def test_insecure_entrypoints_and_live_heartbeat(self):
        self.assertIn("../cloud/host.ini", (ROOT / "insecure/ansible.cfg").read_text())
        self.assertEqual(self.load("insecure/up.yaml")[0]["ansible.builtin.import_playbook"],
                         "../cloud/playbooks/up.yaml")
        self.assertEqual(self.load("insecure/verify-live.yaml")[0]["ansible.builtin.import_playbook"],
                         "../cloud/playbooks/verify-live.yaml")
        live = self.load("cloud/playbooks/verify-live.yaml")[0]
        self.assertFalse(live["become"])
        command = live["tasks"][1]["ansible.builtin.command"]["argv"]
        self.assertIn("factory/ot/gateway/status", command)
        self.assertIn("'-R', '-C', '1', '-W', '45'", command)

    def test_inventory_and_vars(self):
        self.assertIn("cloud_mqtt_bind_ip=172.30.99.2", (ROOT / "cloud/host.ini").read_text())
        self.assertIn("cloud_require_overlay=true", (ROOT / "cloud/host.ini").read_text())
        values = self.load("cloud/vars.yml")
        self.assertIn("cloud_mqtt_bind_ip | default", values["cloud_cfg_mqtt_bind_ip"])
        self.assertEqual(values["cloud_environment"]["COMPOSE_DISABLE_ENV_FILE"], "1")
        self.assertEqual(values["cloud_compose_project"], "iiot-cloud-s1")

    def test_lifecycle_and_native_modules(self):
        for action in ("up", "verify", "down", "demo"):
            play = self.load("cloud/playbooks/" + action + ".yaml")[0]
            self.assertEqual(play["hosts"], "cloud")
            self.assertFalse(play["become"])
            self.assertTrue(play["gather_facts"])
            self.assertEqual(play["tasks"][0]["ansible.builtin.import_tasks"], "../tasks/preflight.yaml")
            for task in play["tasks"]:
                self.assertFalse(task.get("become", False))
        up = self.load("cloud/playbooks/up.yaml")[0]["tasks"]
        self.assertTrue(any("community.docker.docker_compose_v2" in t for t in up))
        self.assertTrue(any("community.docker.docker_compose_v2_run" in t for t in up))
        down = self.load("cloud/playbooks/down.yaml")[0]["tasks"][-1]
        self.assertFalse(down["community.docker.docker_compose_v2"]["remove_volumes"])

    def test_compose_run_compatible_with_older_cli(self):
        play = self.load("cloud/playbooks/up.yaml")[0]
        runs = [t["community.docker.docker_compose_v2_run"] for t in play["tasks"]
                if "community.docker.docker_compose_v2_run" in t]
        self.assertEqual(len(runs), 2)
        for run in runs:
            self.assertNotEqual(run.get("interactive"), False)
            self.assertFalse(run["tty"])
            self.assertTrue(run["cleanup"])

    def test_privilege_and_rootless_context(self):
        preflight = self.load("cloud/tasks/preflight.yaml")
        self.assertIn("user_uid", preflight[0]["ansible.builtin.assert"]["that"])
        self.assertTrue(all(not t.get("become") for t in preflight))
        guards = self.load("cloud/tasks/overlay.yaml")
        self.assertEqual([t["name"] for t in guards if t.get("become")], ["Require loaded cloud segmentation guard"])

    def test_guarded_overlay_does_not_probe_blocked_local_tcp(self):
        tasks = self.load("cloud/tasks/verify.yaml")
        wait = next(t for t in tasks if "ansible.builtin.wait_for" in t)
        self.assertEqual(wait["when"], "not (cloud_cfg_require_overlay | bool)")
        socket = next(t for t in tasks if t["name"] == "Require actual rootless MQTT host listening socket")
        self.assertEqual(socket["ansible.builtin.command"]["argv"], ["ss", "-H", "-ltn4"])
        self.assertIn("rootless", socket["when"])
        self.assertTrue(any("community.docker.docker_compose_v2_exec" in t for t in tasks))

    def test_no_legacy_deployment(self):
        self.assertFalse((ROOT / "lab.sh").exists())
        self.assertFalse((ROOT / ".env.example").exists())
        for path in (ROOT / "cloud").rglob("*.yaml"):
            text = path.read_text()
            self.assertNotIn("lab.sh", text)
            self.assertNotIn("argv: [bash", text)
