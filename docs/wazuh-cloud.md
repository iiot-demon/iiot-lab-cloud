# Wazuh Cloud — managed service integration (not local emulation)

This repo intentionally **does not** deploy a Wazuh manager or indexer. A real managed Wazuh Cloud subscription is provisioned separately. Node-RED is the process monitoring dashboard; Wazuh is for cybersecurity/host events. Keep those data planes distinct.

Integration plan:

1. Create a Wazuh Cloud deployment in the provider control plane.
2. Obtain the provider-generated Wazuh **agent enrollment command** for Raspberry Pi ARM64 and for selected Linux hosts. Store enrollment credentials outside Git. Validate network reachability to the provider.
3. Enroll the Pi host agent via `iiot-lab-gateway` operational runbook; the gateway already produces JSONL events at `/opt/iiot-lab-gateway/runtime/security/events.jsonl`.
4. Add Wazuh agent localfile JSON collection of those security events and verify event transport to the managed deployment.
5. Create appropriate custom rule(s) and dashboards for `iiot_invalid_udp_packet`, access-denial events, unexpected service restarts and network alerts.
6. In the future, correlate ML *advisory* alerts with Wazuh findings using a deliberate dedicated alert mapping. Don't ship raw plant data or phone sensor streams to SIEM by default.

No enrollment, Wazuh dashboard or rule set is claimed operational in this repository. A subscription, credentials and manual provisioning are required.
