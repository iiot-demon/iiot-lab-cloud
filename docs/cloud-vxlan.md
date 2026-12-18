# Local Debian cloud VXLAN lab

Existing OT: br-sim / vxlan0 / VNI 100 / 172.30.88.0/24. New cloud: br-cloud / vxlan1 / VNI 200 / 172.30.99.0/24. Same underlay Pi 192.168.10.1 and Debian 192.168.10.2, UDP 4789. Cloud addresses: Pi .1, Debian .2. MTU 1450. Do not mix the legacy routed workflow with this workflow. Use rootful Docker, OVS, Ansible, systemd and nftables. The physical NIC must remain outside OVS. Adjust the underlay NIC inventory to the actual name on each host. Preserve SSH recovery via Wi-Fi.

## Start (from each repository checkout)

1. Debian: in iiot-lab-infra, run `ansible-playbook -i ovs-host/inventory.ini ovs-host/playbooks/up.yaml -K` then the matching verify.yaml. Keep existing OT services running or start using ot/playbooks/up.yaml.
2. Pi: in iiot-lab-gateway, run `ansible-playbook -i ovs-host/host.ini ovs-host/playbooks/up.yaml -K` then the matching verify.yaml. Start the core gateway with `ansible-playbook -i gateway/host.ini gateway/playbooks/up.yaml -K` if not already running.
3. Debian: in iiot-lab-cloud, run `ansible-playbook -i ansible/inventory.vxlan.ini ansible/playbooks/vxlan-up.yml -K` then vxlan-verify.yml. If migrating an existing cloud stack, stop it first with its old `./lab.sh down` (volumes retained). Browse http://127.0.0.1:1880/iiot on Debian (or SSH local port forwarding).
4. Pi: in iiot-lab-gateway run `ansible-playbook -i gateway/host.ini gateway/playbooks/cloud-up.yaml -K` then cloud-verify.yaml.

## End to end

From Debian run `sudo docker compose exec cloud-broker mosquitto_sub -h 127.0.0.1 -t factory/ot/# -v` in the cloud checkout. Observe live telemetry from the Pi; do not use synthetic demo concurrently. Check on Pi `ip route get 172.30.99.2` (br-cloud), and on Debian `ip route get 172.30.99.1` (br-cloud). Both sides can inspect `sudo nft list table inet iiot_cloud_guard`. From OT device namespaces direct TCP to the cloud broker must fail; from Pi forwarder it must succeed. Verify at runtime before claiming isolation. The guard blocks inter-overlay routing and restricts inbound cloud broker traffic to Pi's cloud overlay source; it is not protection against root, spoofing by privileged components or a compromised shared kernel. Plain MQTT remains intentionally unauthenticated in the isolated lab.

## Stop (reverse order)

Pi cloud-down.yaml, Debian vxlan-down.yml, then stop optional phone/core gateway and OT services if removing networks. Both ovs-host down.yaml playbooks require `-e confirm_network_down=true`. No physical network configuration is changed. Do not disable guards while the cloud stack is active.
