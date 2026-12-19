# IIoT Lab Cloud

Simulated IT/cloud layer: Mosquitto, Node-RED dashboard, and advisory anomaly detection. The cloud consumes telemetry only; it does not control OT devices or host Wazuh Manager.

## Complete insecure startup

From the normal Docker user on Debian, after infra configures the overlays:

```bash
cd insecure
ansible-playbook up.yaml -K
```

Once the Pi is running, use `ansible-playbook verify-live.yaml` to check new gateway telemetry. See [insecure startup](insecure/README.md).

## Ansible lifecycle

Requirements: Linux, Docker Engine with Compose v2 plugin, Ansible Core, and the community.docker collection. Run as the normal Docker user (supports rootless). Install collection:

```bash
ansible-galaxy collection install -r requirements.yml
```

For the Debian VXLAN lab, configure the existing OVS overlays on both machines first (see [cloud VXLAN](docs/cloud-vxlan.md)).

```bash
ansible-playbook -i cloud/host.ini cloud/playbooks/up.yaml -K
ansible-playbook -i cloud/host.ini cloud/playbooks/verify.yaml -K
ansible-playbook -i cloud/host.ini cloud/playbooks/down.yaml
```

Standalone test (all ports loopback): replace inventory with `cloud/standalone.ini`. For remote deployment copy `cloud/remote.ini.example` and adjust target/project path. The lifecycle uses native Compose modules with the current Docker context; override with `cloud_docker_context` if needed. No Bash lifecycle script or .env file is required. Ansible ignores old .env files, and does not delete them. Configure addresses and port settings in inventory or extra vars (defaults in cloud/vars.yml). MQTT on untrusted networks is prohibited; see [integration](docs/integration.md).

Node-RED: http://127.0.0.1:1880/iiot; analytics: http://127.0.0.1:8008/health. Existing `iiot-cloud-s1` named volumes and project name are preserved. Ansible compares the versioned flow with the persistent copy, stops Node-RED only for a differing flow, backs up the old contents, and writes the new flow atomically. Export custom editor changes before migration if required.

Synthetic demo (only after disabling live Pi forwarding):

```bash
ansible-playbook -i cloud/standalone.ini cloud/playbooks/demo.yaml -e cloud_confirm_demo=true
```

## Live data contracts

- `factory/ot/temperature`: `{"value":20.0,"timestamp":"...","source":"temperature"}`
- `factory/ot/level`: `{"value":30.0,"timestamp":"...","source":"level"}`
- `factory/ot/heater`: `{"value":true,...}`
- `factory/ot/valve`: `{"value":false,...}`
- `factory/ot/gateway/status`: `{"source":"pi-gateway","timestamp":"...","connected":["temperature","level","heater","valve"],"errors":{}}`
- `factory/ot/phone/accelerometer`: optional Android sensor data
- `factory/analytics/process`: `{"status":"normal|anomaly|degraded|stale|warming_up", "ml_anomaly":..., "rule_anomaly":..., "score":..., "reasons":[...], ...}`

The gateway sends Modbus readings independently of process control. The cloud does **not** send actuator commands or protect real machinery. If any endpoint (e.g. the heater) is unavailable, analysis reports `degraded` rather than pretending a complete model prediction was obtained. After 12 seconds without an expected gateway/status heartbeat, analytics reports `stale` (once per outage) and the dashboard marks the gateway silent. The dashboard retains a short in-memory history of anomalies/outages.

## Smart factory analytics (Scenario 1)

The cloud forwarder already forwards factory/ot/# unchanged. The new device topics are factory/ot/camera/camera-01, factory/ot/environment/environment-01 and factory/ot/energy/energy-01. The existing phone topic is optional. Independent device streams are analyzed without waiting for a Modbus cycle. The analytics service publishes factory/analytics/{camera,environment,energy,vibration}, and /state exposes an iot map, policy and rejected count. The dashboard displays validated observations, stream freshness and deduplicated incident/recovery transitions.

See [analytics and experiment contract](docs/analytics.md). The camera sends synthetic features, not actual video. Occupancy, environmental and tamper-suspicion limits are illustrative. No commands or ground truth are consumed. Process Isolation Forest is retained and now uses tank-like synthetic response deltas; sustained direction mismatch rules flag possible actuator faults.

## Experiment design

Compare the deliberately insecure Scenario 1 with authenticated MQTT, a WireGuard tunnel and segmented management in Scenario 2. Perturb sensor values and interrupt upstream connectivity; measure detection latency, false positives and whether local process control continues.

**Isolation Forest is an advisory model trained on synthetic normal-operation data.** It is neither an intrusion detector nor a safety-rated controller. Cybersecurity event correlation belongs in Wazuh/Suricata; see [docs/wazuh-cloud.md](docs/wazuh-cloud.md).


License: educational lab. No default credentials for Wazuh Cloud are included.
