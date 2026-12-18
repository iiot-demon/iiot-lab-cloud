# Cross-repository integration and secure progression

## Deployment topology

The recommended first implementation runs `iiot-lab-cloud` on the **Arch host (IT side)** while `iiot-lab-infra` runs in a Debian VirtualBox VM and `iiot-lab-gateway` runs on Raspberry Pi:

| Component | Network | Example |
|---|---|---|
| Arch cloud host Wi-Fi `wlo1` | home/IT | `192.168.0.166` |
| Pi upstream `wlan0` | home/IT | `192.168.0.62` |
| Pi OT `eth0` | OT Ethernet | `192.168.10.1` |
| Debian bridged NIC | OT Ethernet | `192.168.10.3` |
| Cloud MQTT broker | TCP | `192.168.0.166:1884` (when explicitly enabled on that interface) |
| Cloud Node-RED | loopback only | `127.0.0.1:1880` |
| Cloud anomaly HTTP | loopback only | `127.0.0.1:8008` |

This is a **logical IT/cloud simulation**, not hardware isolation. Because Pi `wlan0` and Arch `wlo1` share home Wi-Fi, do not run offensive experiments against the home network.

## First: prove the cloud standalone

```bash
ansible-galaxy collection install -r requirements.yml
ansible-playbook -i cloud/standalone.ini cloud/playbooks/up.yaml
ansible-playbook -i cloud/standalone.ini cloud/playbooks/verify.yaml
ansible-playbook -i cloud/standalone.ini cloud/playbooks/demo.yaml -e cloud_confirm_demo=true
curl http://127.0.0.1:8008/state
curl http://127.0.0.1:1880/iiot/status
```

Open `http://127.0.0.1:1880/iiot` in a browser on the cloud/IT host.

## Second: connect Raspberry Pi

1. On the cloud host, run the cloud up playbook with `-e cloud_mqtt_bind_ip=192.168.0.166` (or set the isolated interface IP in the inventory); verify `ss -lnt | grep 1884`. This expands MQTT exposure to the home LAN, intentionally insecure; only use temporarily on a controlled segment. Do not expose port 1884 on the public router.
2. On Pi, confirm `ping -c 5 192.168.0.166` and that the cloud TCP port is reachable with `nc -vz 192.168.0.166 1884`.
3. On Pi, edit `/opt/iiot-lab-gateway/config/gateway.env` and set `CLOUD_MQTT_HOST=192.168.0.166`, `CLOUD_MQTT_PORT=1884`.
4. Update `iiot-lab-gateway` Git checkout on Debian, run the Ansible deployment again to install the new `cloud_forwarder.py`, then activate the gateway's optional Compose `cloud` profile with the provided Ansible cloud-forwarder playbook. It forwards only `factory/ot/#`, **not** `factory/analytics/#`, so no feedback loop forms.
5. On the cloud host, watch `docker compose exec -T cloud-broker mosquitto_sub -h 127.0.0.1 -t 'factory/#' -v -W 20`, or use the dashboard.

The cloud broker listens on 1883 **inside** its Compose network; TCP 1884 is the host publication. Node-RED and analytics use Docker DNS `cloud-broker:1883`. Modbus never crosses into cloud; only process telemetry does.

For **Scenario 2**, replace this plaintext bridge with a WireGuard tunnel and authenticate cloud MQTT publishers using per-client credentials and ACL. Constrain VPN peer subnets, implement host firewall and keep cloud-to-OT actuator commands disabled by design. Integrating a VPN tunnel is a distinct gateway networking change and is not included in the running Scenario 1.

## Node-RED flow persistence

The versioned flows are copied into /opt/iiot/flows.json in the image. The Ansible up playbook compares flows using a one-shot Node-RED container, stops Node-RED for a differing /data/flows.json, backs up the old file, atomically installs the versioned flow and starts the stack. No volume deletion. Export custom editor changes before deploying.

## Experiments

Run synthetic demo only with the real gateway forwarder stopped. For live experiments use the Debian fault console instead. See [analytics contract](analytics.md).

- MQTT manipulation: publish an outlier temperature to the *isolated simulated cloud broker*; verify anomaly event and compare ML vs explicit range checks.
- Availability: stop the gateway cloud-forwarder or disconnect the Pi uplink; after 12 seconds cloud analytics reports `stale` and the dashboard marks the gateway silent, while the local Debian process-control loop continues. Stop `analytics` or `cloud-broker` separately to test monitoring-service failure.
- Completeness: stop a Debian OT device and verify `degraded` analytics status instead of an invented prediction.
- Leakage: ensure Wazuh receives security alerts, not raw accelerometer or all process samples.
