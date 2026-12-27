# Secure transport application layer
The opt-in PKI profile belongs to this workload repository. See the parent
[PKI provisioning and startup guide](https://github.com/iiot-demon/iiot-project/blob/main/pki/README.md).
Provision a private host-specific bundle, deploy existing host/OVS layers, and
stop insecure app containers before running `bash secure/lifecycle.sh up`.
Use `preflight`, `verify` and `down` for lifecycle checks. Refer to the parent
guide for privilege requirements, explicit bundle variables, limitations and
safe rollback. This is not the final fully segmented security scenario.

The secure up/verify lifecycle now delegates container policy to the local
[Ansible hardening playbooks](../hardening/README.md).
