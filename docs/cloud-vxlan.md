# Local Debian cloud VXLAN lab

Existing OT: br-sim / vxlan0 / VNI 100 / 172.30.88.0/24. New cloud: br-cloud / vxlan1 / VNI 200 / 172.30.99.0/24. Same underlay Pi 192.168.10.1 and Debian 192.168.10.2, UDP 4789. Cloud addresses: Pi .1, Debian .2. MTU 1450. Do not mix the legacy routed workflow with this workflow. Use OVS, Ansible, systemd and nftables. The cloud stack supports the invoking user's rootless Docker context (or a rootful daemon accessible to that user). OT and gateway workflows have their own rootful requirements. The physical NIC must remain outside OVS. Adjust the underlay NIC inventory to the actual name on each host. Preserve SSH recovery via Wi-Fi.

## Start (from each repository checkout)

1. Debian: in iiot-lab-infra, run `ansible-playbook -i ovs-host/inventory.ini ovs-host/playbooks/up.yaml -K` then the matching verify.yaml. Keep existing OT services running or start using ot/playbooks/up.yaml.
2. Pi: in iiot-lab-gateway, run `ansible-playbook -i ovs-host/host.ini ovs-host/playbooks/up.yaml -K` then the matching verify.yaml. Start the core gateway with `ansible-playbook -i gateway/host.ini gateway/playbooks/up.yaml -K` if not already running.
3. Debian: in iiot-lab-cloud, run `ansible-playbook -i cloud/host.ini cloud/playbooks/up.yaml -K` then cloud/playbooks/verify.yaml with the same inventory. Install the collection with ansible-galaxy collection install -r requirements.yml. If the previous stack uses an incompatible default network, run cloud/playbooks/down.yaml first (volumes retained). Browse http://127.0.0.1:1880/iiot on Debian (or SSH local port forwarding).
4. Pi: in iiot-lab-gateway run `ansible-playbook -i gateway/host.ini gateway/playbooks/cloud-up.yaml -K` then cloud-verify.yaml.

## Rootless cloud deployment

Run the Debian cloud playbooks as the logged-in Docker user (e.g. vboxuser), never with sudo. Use -K only to allow Ansible to inspect nftables. Older .env files are ignored and may be archived manually. Docker CLI uses your existing context; do not point it to the root daemon. Check `docker info`, `docker context ls` and `systemctl --user status docker` before deployment. For persistence after logout, configure the user Docker service and user lingering if desired.

RootlessKit places the cloud Docker bridge inside a separate namespace. The host prerouting guard restricts incoming connections to 172.30.99.2:1884 before the rootless port proxy, but the host FORWARD rules referring to br-iiot-cloud cannot enforce rootless container egress. This workflow does not claim complete rootless isolation. Verify direct OT-to-cloud denial and Pi-to-cloud access on the live lab; use a separate VM or a separately designed namespace egress policy for a stronger boundary. See https://docs.docker.com/engine/security/rootless/troubleshoot/.

## End to end

The guarded Debian cloud playbook checks the configured Docker port publication, the actual host socket when using rootless Docker, and MQTT/HTTP inside the stack. A Debian-local TCP attempt to its own cloud IP is intentionally blocked by the guard; only the Pi-side gateway verification can prove VXLAN connectivity. Standalone mode still checks TCP locally.

From Debian run `docker compose exec cloud-broker mosquitto_sub -h 127.0.0.1 -t factory/ot/# -v` in the cloud checkout. Observe live telemetry from the Pi; do not use synthetic demo concurrently. Check on Pi `ip route get 172.30.99.2` (br-cloud), and on Debian `ip route get 172.30.99.1` (br-cloud). Both sides can inspect `sudo nft list table inet iiot_cloud_guard`. From OT device namespaces direct TCP to the cloud broker must fail; from Pi forwarder it must succeed. Verify at runtime before claiming isolation. The guard blocks inter-overlay routing and restricts inbound cloud broker traffic to Pi's cloud overlay source; it is not protection against root, spoofing by privileged components or a compromised shared kernel. Plain MQTT remains intentionally unauthenticated in the isolated lab.

## Stop (reverse order)

Pi cloud-down.yaml, Debian cloud/playbooks/down.yaml, then stop optional phone/core gateway and OT services if removing networks. Both ovs-host down.yaml playbooks require `-e confirm_network_down=true`. No physical network configuration is changed. Do not disable guards while the cloud stack is active.
