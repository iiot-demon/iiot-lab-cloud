# Smart factory cloud analysis (insecure only)

The cloud receives only operational telemetry from the Pi forwarder. No SIM_TOKEN,
fault labels, control APIs or actuator writes exist here. Do not mix demo and live
publishers; the demo uses the same identities to exercise the real parser.

| Stream | Advisory detection |
|---|---|
| camera | >2 people in restricted area (OCCUPANCY_LIMIT configurable), visibility <0.25, scene change >0.65, motion >0.85 |
| environment | CO2 >1500 ppm, temperature >35 C, humidity >80%, PM2.5 >50, smoke, fan demand >=30% with measured speed <=5% |
| energy | power >5 kW, degraded dependency data |
| phone | abrupt change in acceleration vector >3 in source units; not calibrated vibration diagnosis |
| process | existing Isolation Forest, envelope checks, three successive direction mismatches for stable valve/heater observations |

Camera obstruction/displacement is a suspicion, not proof of sabotage. No actual
video, facial recognition or person identification. Environmental thresholds are
experiment settings, not occupational safety limits. The ML model is synthetic
and advisory; false positives are possible. The valve rule does not distinguish
mechanical failure from forged readings or other process changes.

IoT streams validate topic/device/category, schema, types, finite values and
source timestamps. Repeated sequence does not count as progress. Retained
samples and older sequences are rejected; a new boot ID permits restart recovery.
12 seconds without advancing observations marks a stream stale (configurable
IOT_STALE_SECONDS); exact repeated frames are classified as frozen while arriving.
Phone is optional until first seen; a phone timestamp is the gateway receipt time,
not proof of device authenticity. Source clocks must be synchronized.

The service publishes full per-category status every 2 seconds, including
waiting/stale/recovery, on factory/analytics/<category>. /state includes
iot, policy and iot_rejected. Node-RED shows latest validated samples, suppresses
stale values and tracks recent distinct incident transitions in memory.
No durable historian or Wazuh alert integration is added in Scenario 1.

## Experiments

Use the real Debian simulation console, not the cloud demo, when Pi forwarding is active.

- Camera occupancy 7 -> restricted_zone_overcrowding; cover camera -> suspected_camera_obstruction.
- Freeze or disconnect camera -> stale within timeout plus watchdog interval.
- Ventilation failure -> ventilation_response_mismatch; CO2 rises according to simulated physics.
- Energy overload -> high_power_consumption when observed power exceeds threshold.
- Concealed valve jam -> valve_response_mismatch when reported valve stays open while tank level falls for three observations away from bounds.
- Shake the phone -> abrupt_acceleration_change if threshold crossed; adjust placement and interpretation.
- Restore device -> next valid advancing observation reevaluates status.

Standalone: run cloud/playbooks/demo.yaml with cloud/standalone.ini and -e cloud_confirm_demo=true to publish synthetic normal and incident samples; they eventually become stale. Add -e cloud_demo_mode=normal to exercise normal IoT samples. The process portion still exercises the degraded-cycle path.
