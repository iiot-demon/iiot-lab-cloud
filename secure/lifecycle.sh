#!/usr/bin/env bash
# Run as the existing cloud Docker user (supports rootless Docker).
set -Eeuo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
(( EUID != 0 )) || { echo "Run as your normal cloud Docker user, not sudo." >&2; exit 1; }
unset COMPOSE_PROJECT_NAME COMPOSE_PROFILES COMPOSE_FILE COMPOSE_ENV_FILES
export COMPOSE_DISABLE_ENV_FILE=1
compose=(docker compose --project-directory "$root" -f "$root/compose.secure.yaml")
preflight() {
  : "${IIOT_PKI_DIR:?Set the absolute private cloud certificate bundle path}"
  python3 "$root/secure/check-pki.py" cloud-broker cloud-health cloud-analytics cloud-nodered cloud-web
  local endpoint
  endpoint="${DOCKER_HOST:-$(docker context inspect "$(docker context show)" --format '{{.Endpoints.docker.Host}}')}"
  [[ $endpoint == unix://* ]] || { echo "Cloud Docker context must be a local Unix socket." >&2; return 1; }
  ip -4 -o addr show | grep -Fq ' 172.30.99.2/24 ' || { echo "Missing cloud overlay address" >&2; return 1; }
  [[ -z "$(docker ps -aq --filter label=com.docker.compose.project=iiot-cloud-s1)" ]] || { echo "Remove the insecure cloud stack with its down playbook first (retain volumes)." >&2; return 1; }
  "${compose[@]}" config --quiet
}
case "${1:-}" in
  preflight) preflight ;;
  up) exec ansible-playbook -i localhost, -c local "$root/hardening/playbooks/containers-up.yaml" ;;
  verify)
    ansible-playbook -i localhost, -c local "$root/hardening/playbooks/containers-verify.yaml"
    "${compose[@]}" ps
    "${compose[@]}" exec -T cloud-broker mosquitto_sub -h 127.0.0.1 -V mqttv5 -p 1883 \
      --cafile /run/iiot-pki/health/ca.pem --cert /run/iiot-pki/health/cert.pem --key /run/iiot-pki/health/key.pem \
      -R -C 1 -W 30 -t factory/ot/gateway/status | python3 -c '
import datetime,json,sys
d=json.load(sys.stdin)
age=(datetime.datetime.now(datetime.timezone.utc)-datetime.datetime.fromisoformat(d["timestamp"])).total_seconds()
assert d["source"]=="pi-gateway" and -5 <= age <= 30, "stale or unexpected gateway heartbeat"
assert set(d["connected"])=={"temperature","level","heater","valve"} and not d["errors"], "gateway reported device errors"
print("Fresh encrypted gateway telemetry verified for all four OT devices")
'
    ;;
  down) : "${IIOT_PKI_DIR:?Set bundle path}"; "${compose[@]}" down ;;
  *) echo "Usage: IIOT_PKI_DIR=/absolute/path bash secure/lifecycle.sh preflight|up|verify|down"; exit 2 ;;
esac
