"""Publish simulated snapshots to the local cloud MQTT broker.

Never sends commands to the process controller. Exercises normal, abnormal, and degraded
monitoring on the cloud itself, even before a Pi integration is available.
"""
import argparse
import uuid
import json
import os
import time
from datetime import datetime, timezone

import paho.mqtt.client as mqtt


def stamp():
    return datetime.now(timezone.utc).isoformat()


def snapshot(client, values, missing=()):
    names = ("temperature", "level", "heater", "valve")
    connected = []
    for name in names:
        if name not in missing:
            client.publish(f"factory/ot/{name}",
                           json.dumps({"value": values[name], "timestamp": stamp(),
                                       "source": name}), qos=1).wait_for_publish()
            connected.append(name)
    status = {
        "source": "pi-gateway", "timestamp": stamp(),
        "connected": connected,
        "errors": {name: "simulated_endpoint_down" for name in missing},
    }
    client.publish("factory/ot/gateway/status", json.dumps(status),
                   qos=1).wait_for_publish()
    print("Sent gateway cycle:", status, flush=True)


def iot_snapshot(client, boot, seq, incident=False):
    base = {"schema_version": 1, "boot_id": boot, "sequence": seq, "timestamp": stamp()}
    samples = {
        "camera": {"zone": "production-restricted", "person_count": 7 if incident else 1,
                   "motion_score": .9 if incident else .15, "visibility": .98, "scene_change": .05},
        "environment": {"zone": "production-restricted", "ambient_temperature_c": 24,
                        "humidity_pct": 50, "co2_ppm": 1800 if incident else 550,
                        "pm25_ug_m3": 8, "smoke_detected": False, "ventilation_command_pct": 85,
                        "ventilation_speed_pct": 0 if incident else 85},
        "energy": {"power_kw": 6.8 if incident else 2.0, "energy_kwh": .01 * seq,
                   "voltage_v": 230, "current_a": 29.6 if incident else 8.7, "inputs_valid": True},
    }
    for kind, sample in samples.items():
        client.publish(f"factory/ot/{kind}/{kind}-01",
                       json.dumps({**base, **sample, "category": kind, "device_id": kind+"-01"}),
                       qos=1).wait_for_publish()


def main():
    parser = argparse.ArgumentParser(description="Publish synthetic telemetry ONLY on an isolated cloud test broker")
    parser.add_argument("--mode", choices=("incident", "normal"), default="incident")
    args = parser.parse_args()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="iiot-cloud-demo-publisher")
    client.connect(os.getenv("MQTT_HOST", "cloud-broker"), int(os.getenv("MQTT_PORT", "1883")))
    client.loop_start()
    try:
        snapshot(client, {"temperature": 42.0, "level": 55.0,
                          "heater": True, "valve": False})
        time.sleep(0.6)
        snapshot(client, {"temperature": 42.1, "level": 54.9,
                          "heater": True, "valve": False})
        time.sleep(0.6)
        snapshot(client, {"temperature": 105.0, "level": 54.7,
                          "heater": True, "valve": False})
        time.sleep(0.6)
        snapshot(client, {"temperature": 43.0, "level": 54.5,
                          "heater": True, "valve": False}, missing=("heater",))
        boot = str(uuid.uuid4())
        iot_snapshot(client, boot, 1)
        time.sleep(.6)
        iot_snapshot(client, boot, 2, incident=args.mode == "incident")
        print("Cloud dashboard should show the synthetic process and IoT observations; streams become stale after publishing stops.")
    finally:
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()
