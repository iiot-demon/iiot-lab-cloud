"""MQTT subscribed process monitor with simple read-only HTTP endpoints."""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import paho.mqtt.client as mqtt
from transport_tls import mqtt_tls

from model import ProcessAnalyzer
from iot import IoTAnalyzer, TOPICS

LOG = logging.getLogger("cloud-analytics")
LOCK = threading.RLock()
ANALYZER = ProcessAnalyzer()
IOT = IoTAnalyzer(timeout=float(os.getenv('IOT_STALE_SECONDS', '12')),
                  policy={'occupancy_limit': int(os.getenv('OCCUPANCY_LIMIT', '2'))})
MQTT_CONNECTED = False


class APIHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        with LOCK:
            status = dict(ANALYZER.last)
            state = {"last": status, "processed_cycles": ANALYZER.cycles,
                     "mqtt_connected": MQTT_CONNECTED,
                     "iot": {k: IOT.snapshot(k) for k in IOT.streams},
                     "iot_rejected": IOT.rejected, "policy": IOT.policy}
        if self.path == "/health":
            obj = {"status": "ok", "model": "isolation_forest",
                   "mqtt_connected": state["mqtt_connected"], "factory_analytics_version": 2}
            code = 200
        elif self.path == "/state":
            obj, code = state, 200
        else:
            obj, code = {"error": "not_found"}, 404
        raw = json.dumps(obj, allow_nan=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, fmt, *args):
        LOG.info("HTTP: " + fmt, *args)


def on_connect(client, userdata, flags, reason_code, properties):
    global MQTT_CONNECTED
    if reason_code.is_failure:
        LOG.error("MQTT rejected: %s", reason_code)
        return
    with LOCK:
        MQTT_CONNECTED = True
    client.subscribe("factory/ot/#", qos=0)
    with LOCK:
        for kind in IOT.streams:
            publish_iot(client, IOT.snapshot(kind))
        client.publish("factory/analytics/process", json.dumps(ANALYZER.last), qos=0)
    LOG.info("Connected to cloud broker, subscribed to factory/ot/#")


def on_disconnect(client, userdata, disconnect_flags, reason_code, properties):
    global MQTT_CONNECTED
    with LOCK:
        MQTT_CONNECTED = False
    LOG.warning("Disconnected from cloud broker: %s", reason_code)


def publish_iot(client, event):
    client.publish('factory/analytics/' + event['category'], json.dumps(event, allow_nan=False), qos=0, retain=False)


def on_message(client, userdata, message):
    try:
        payload = json.loads(message.payload.decode("utf-8"))
    except (UnicodeError, ValueError):
        LOG.warning("Ignoring malformed MQTT JSON on %s", message.topic)
        return
    if message.topic in TOPICS:
        with LOCK:
            event = IOT.ingest(message.topic, payload, retained=message.retain)
            if event is not None:
                publish_iot(client, event)
        return
    if message.retain:
        return
    try:
        with LOCK:
            event = ANALYZER.ingest(message.topic, payload)
    except (KeyError, TypeError, ValueError) as exc:
        LOG.error("Malformed process sample %s: %s", message.topic, exc)
        return
    if event is not None:
        client.publish("factory/analytics/process", json.dumps(event), qos=0)
        LOG.info("cycle=%d status=%s reasons=%s score=%s",
                 ANALYZER.cycles, event["status"], event["reasons"], event["score"])


def watchdog(client):
    silence_seconds = max(3.0, float(os.getenv("GATEWAY_STALE_SECONDS", "12")))
    while True:
        time.sleep(2)
        with LOCK:
            event = ANALYZER.expire_gateway(after_seconds=silence_seconds)
            IOT.expire()
            # Refresh complete state even if Node-RED restarted during an outage.
            if MQTT_CONNECTED:
                for kind in IOT.streams:
                    publish_iot(client, IOT.snapshot(kind))
                client.publish("factory/analytics/process", json.dumps(ANALYZER.last), qos=0)
        if event is not None:
            LOG.warning("No complete gateway heartbeat for %.1fs", silence_seconds)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    LOG.info("Trained %s using deterministic synthetic normal process samples",
             ANALYZER.last["model_version"])
    http_host = os.getenv("ANALYTICS_HTTP_HOST", "0.0.0.0")
    http_port = int(os.getenv("ANALYTICS_HTTP_PORT", "8000"))
    server = ThreadingHTTPServer((http_host, http_port), APIHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="iiot-cloud-analytics")
    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    mqtt_tls(client)
    client.connect_async(os.getenv("MQTT_HOST", "cloud-broker"),
                         int(os.getenv("MQTT_PORT", "1883")), 30)
    threading.Thread(target=watchdog, args=(client,), daemon=True).start()
    LOG.info("HTTP API listening on %s:%d", http_host, http_port)
    try:
        client.loop_forever(retry_first_connection=True)
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
