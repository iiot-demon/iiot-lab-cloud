# IIoT Lab Cloud

Simulated IT/cloud layer for the IIoT security lab. This repo runs a **separate cloud-side MQTT broker**, Node-RED's dashboard and a real, small process anomaly detection model. It does not host the local process controller or Wazuh Manager.

## Components and trust boundary

```text
Debian OT plant (192.168.10.3:15020/21/30/31)
       | read-only Modbus
Raspberry Pi (eth0: 192.168.10.1)
       | gateway local Mosquitto publishes factory/ot/#
       | optional MQTT forwarder — OUTBOUND over Pi wlan0 (home Wi-Fi for lab)
       v
IT / simulated cloud on Arch host (e.g. wlan0/wlo1: 192.168.0.166)
  ├─ cloud-broker: separate Mosquitto on host TCP 1884 (inside container 1883)
  ├─ node-red: browser dashboard at http://127.0.0.1:1880/iiot
  └─ analytics: scikit-learn Isolation Forest process anomaly detector
                with GET http://127.0.0.1:8008/health and /state

Wazuh Cloud (separate managed SaaS): security logs from gateway/hosts, NOT raw plant telemetry.
```

**Important:** this is a simulated cloud, not a public hosting service. In Scenario 1 the cloud broker is intentionally anonymous/plaintext. It is **bound only to 127.0.0.1 by default**. Only publish it on a lab-facing interface after controlling who can reach that interface. Never expose it to the public internet or port-forward it on your home router.

## Quick start on the cloud/IT machine

Requirements: Linux, Docker Engine with `docker compose` plugin. Do **not** run this Compose stack inside the Debian OT VM if you want to test OT/IT separation.

```bash
git clone https://github.com/iiot-demon/iiot-lab-cloud.git
cd iiot-lab-cloud
cp .env.example .env
./lab.sh validate
./lab.sh deploy
./lab.sh verify
```

Open [the Node-RED dashboard](http://127.0.0.1:1880/iiot), or the Node-RED editor at [http://127.0.0.1:1880](http://127.0.0.1:1880) **only from the cloud machine itself** (ports default to loopback).

At first the dashboard has no telemetry. Inject harmless synthetic readings to prove the whole cloud pipeline without needing the Pi:

```bash
./lab.sh demo
curl -fsS http://127.0.0.1:8008/state
```

The test publisher sends a normal cycle, then an abnormal temperature cycle to `factory/ot/#`. The real ML service listens for `factory/ot/gateway/status` (the end-of-snapshot marker) and publishes analysis on `factory/analytics/process`. Browser polls Node-RED's `/iiot/status`.

## Connect Raspberry Pi gateway (Scenario 1)

The current gateway's Mosquitto listens on Pi OT IP `192.168.10.1:1883`. The cloud must **not** try to subscribe to that OT address. Instead, a dedicated optional container on the Pi subscribes to the local broker and forwards `factory/ot/#` to the separate cloud broker via the Pi's upstream `wlan0`.

For the first physically controlled lab test on Arch, set its real home-Wi-Fi IPv4 as the cloud broker bind, e.g.:

```dotenv
CLOUD_MQTT_BIND_IP=192.168.0.166
```

Restart the cloud broker after changing this setting: `./lab.sh deploy`.

Then, in the gateway repo on Debian, update the Pi's `/opt/iiot-lab-gateway/config/gateway.env` with `CLOUD_MQTT_HOST=192.168.0.166`, `CLOUD_MQTT_PORT=1884`. Enable the **optional cloud profile** as documented in [docs/integration.md](docs/integration.md).

**Warning:** this temporary Scenario 1 path places an anonymous, unencrypted MQTT port on your home LAN. Use this only briefly on a controlled lab segment, ideally with source-IP restrictions (Pi only), then switch to WireGuard+authenticated MQTT for Scenario 2. Docker-published ports may bypass some host firewall tooling; verify rules from another host. Safer alternatives: a dedicated isolated IT VM/network, or an SSH/WireGuard tunnel and `CLOUD_MQTT_BIND_IP=127.0.0.1`.

## Live data contracts

- `factory/ot/temperature`: `{"value":20.0,"timestamp":"...","source":"temperature"}`
- `factory/ot/level`: `{"value":30.0,"timestamp":"...","source":"level"}`
- `factory/ot/heater`: `{"value":true,...}`
- `factory/ot/valve`: `{"value":false,...}`
- `factory/ot/gateway/status`: `{"source":"pi-gateway","timestamp":"...","connected":["temperature","level","heater","valve"],"errors":{}}`
- `factory/ot/phone/accelerometer`: optional Android sensor data
- `factory/analytics/process`: `{"status":"normal|anomaly|degraded|stale|warming_up", "ml_anomaly":..., "rule_anomaly":..., "score":..., "reasons":[...], ...}`

The gateway sends Modbus readings independently of process control. The cloud does **not** send actuator commands or protect real machinery. If any endpoint (e.g. the heater) is unavailable, analysis reports `degraded` rather than pretending a complete model prediction was obtained. After 12 seconds without an expected gateway/status heartbeat, analytics reports `stale` (once per outage) and the dashboard marks the gateway silent. The dashboard retains a short in-memory history of anomalies/outages.

## Experiment design

Compare the deliberately insecure Scenario 1 with authenticated MQTT, a WireGuard tunnel and segmented management in Scenario 2. Perturb sensor values and interrupt upstream connectivity; measure detection latency, false positives and whether local process control continues.

**Isolation Forest is an advisory model trained on synthetic normal-operation data.** It is neither an intrusion detector nor a safety-rated controller. Cybersecurity event correlation belongs in Wazuh/Suricata; see [docs/wazuh-cloud.md](docs/wazuh-cloud.md).

## Commands

```bash
./lab.sh validate      # validate Compose and local files
./lab.sh deploy        # cloud-broker, Node-RED, analytics
./lab.sh verify        # Compose status, broker publish, HTTP health
./lab.sh demo          # publish synthetic OT snapshots for testing
./lab.sh logs          # follow logs
./lab.sh down          # stop containers without deleting volumes
```

Node-RED flows are versioned in `node-red/flows.json`. On **first deployment**, Docker seeds the named Node-RED /data volume with those flows; subsequent updates to Git don't automatically overwrite user-edited flows in an existing volume. See [docs/integration.md](docs/integration.md) for controlled flow updates.

License: educational lab. No default credentials or tokens for Wazuh Cloud are included.

## Optional Ansible deployment from Debian

If you want Debian to provision the **separate IT/cloud host** using SSH (same approach as the Raspberry Pi), Ansible playbooks are included under `ansible/`. Example target: `yhwach@192.168.0.166` (Arch's Wi-Fi), with a working Docker Compose installation accessible to that SSH user. This does not reconfigure host networking, install Docker or expose cloud ports by default.

```bash
# On Debian VM, in the cloud repository checkout:
cp ansible/inventory.example.ini ansible/inventory.ini
ansible -i ansible/inventory.ini cloud -m ping
ansible-playbook -i ansible/inventory.ini ansible/playbooks/deploy.yml
ansible-playbook -i ansible/inventory.ini ansible/playbooks/verify.yml
```

The playbook installs cloud app files into `~/iiot-project/iiot-lab-cloud` on the IT host. It copies `.env.example` to `.env` only if missing. To attach the Pi, edit the remote host's `.env` and re-run deployment. Use the direct `./lab.sh` deployment *or* the Ansible-managed deployment, not two separately deployed instances of the stack on the same host.
