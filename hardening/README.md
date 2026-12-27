# Workload hardening


## Scenario 2 container hardening

Container deployment is included in the existing secure lifecycle. To run it
directly, use the same local user/daemon and private PKI bundle as the secure
launcher. Prepare network and PKI first. Requires Ansible Core, Docker Compose
v2, and the same existing workload dependencies. Use Debian/Pi cgroup v2.


On Debian, in the cloud checkout, as the existing cloud Docker user:

    IIOT_PKI_DIR="$HOME/.local/share/iiot-pki/cloud" ansible-playbook -i localhost, -c local hardening/playbooks/containers-up.yaml
    IIOT_PKI_DIR="$HOME/.local/share/iiot-pki/cloud" ansible-playbook -i localhost, -c local hardening/playbooks/containers-verify.yaml

Use the existing secure lifecycle verify command to also check fresh gateway
telemetry. Mosquitto runs as 1883, Node-RED as 1000, analytics as 21201.
Rootless Docker uses its existing UID mapping. Missing delegated resource
controllers are reported, so the requested limits are not claimed as enforced
when the daemon cannot provide them. No Docker daemon or systemd login changes.


Every long-running secure container drops all Linux capabilities, uses
no-new-privileges, a read-only root filesystem, a bounded noexec /tmp and
bounded Docker logs. Docker's default seccomp and (where supported)
docker-default AppArmor profiles remain in force. The verifier checks actual
PID 1 security flags and cgroup v2 limits, in addition to Compose and Docker
inspect. No new custom seccomp/AppArmor profiles, privileged application
containers or Docker socket mounts are required. Broker and Node-RED data
volumes remain writable as required by those services.

The source PKI bundle remains private and unchanged. Ansible makes copies
under its private .container-runtime directory, with per-service paths and
0400 files owned by that service's container UID. It uses a short-lived,
networkless Python helper with only CHOWN and DAC_OVERRIDE for correct UID
translation under either rootful or rootless Docker. No keys are passed in
environment variables or exposed to other workloads. Changed credential
generations recreate their consumers. Stop the secure stack before removing
or replacing the bundle; the down command preserves named volumes and PKI.
Do not recursively chmod/chown the bundle to make startup work.


Cloud runtime verification is on demand; logs are bounded. The host timer is
installed for the OT and gateway deployments only. The existing cloud user
does not receive any extra privileges.


Secure broker configuration, ACLs and Node-RED startup/settings are built into
read-only images instead of bind-mounting repository files. This avoids host
UID/mode differences on rootless Docker. Private PKI files are never built
into images; the per-service staging step is unchanged.
