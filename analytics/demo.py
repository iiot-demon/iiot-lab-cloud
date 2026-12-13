"""Publish simulated snapshots to the local cloud MQTT broker.

Never sends commands to the PLC. Exercises normal, abnormal, and degraded
monitoring on the cloud itself, even before a Pi integration is available.
"""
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


def main():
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
        print("Cloud dashboard and analytics /state should now show degraded.")
    finally:
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()
