# Scenario 1 — cloud startup

Run as the normal Docker user, never as root. The Debian infra entry point
must already have configured br-cloud at 172.30.99.2 and loaded its guard.

```bash
ansible-galaxy collection install -r requirements.yml
cd insecure
ansible-playbook up.yaml -K
```

The existing native Ansible cloud playbook deploys Mosquitto, Node-RED and
analytics, synchronizes flows and checks service health. Its existing cloud
image build and rootless Docker context behavior are retained.

After the Pi gateway starts, verify fresh MQTT telemetry:

```bash
ansible-playbook verify-live.yaml
```

This waits up to 45 seconds for a new non-retained gateway status and checks
that all four Modbus endpoints are connected with no reported errors. Do not
run the synthetic demo concurrently. This is a functional lab check, not
cryptographic proof of sender identity. Phone readings remain optional.
