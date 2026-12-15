#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENVFILE="$ROOT/.env"
COMPOSE=(docker compose --env-file "$ENVFILE" -f "$ROOT/compose.yaml")
usage() {
  cat <<'HELP'
Simulated IIoT cloud (run from the IT/cloud machine)
  cp .env.example .env            # edit IPs as required
  ./lab.sh validate               # read-only Compose and Node-RED JSON checks
  ./lab.sh deploy                 # build / start cloud broker, Node-RED, analytics
  ./lab.sh verify                 # check running services, broker, local HTTP API
  ./lab.sh demo [--mode normal]   # isolated synthetic telemetry, no commands
  ./lab.sh logs                   # follow logs
  ./lab.sh down                   # stop services, retain volumes

Default ports on 127.0.0.1: 1884 MQTT, 1880 Node-RED, 8008 analytics.
Cloud-to-Pi transport is a separate optional gateway-side forwarder.
HELP
}
check_env(){
  [[ -f "$ENVFILE" ]] || {
    echo "Missing .env: cp .env.example .env" >&2
    exit 1
  }
}
case "${1:-}" in
  validate)
    check_env
    "${COMPOSE[@]}" config --quiet
    python3 -m json.tool "$ROOT/node-red/flows.json" >/dev/null
    echo "Compose and Node-RED flows are syntactically valid." ;;
  deploy)
    check_env
    # Versioned dashboard is authoritative. Preserve prior edits before replacement.
    "${COMPOSE[@]}" build node-red analytics
    "${COMPOSE[@]}" stop node-red
    "${COMPOSE[@]}" run --rm --no-deps --entrypoint sh node-red -ec '
      if ! cmp -s /opt/iiot/flows.json /data/flows.json; then
        if [ -f /data/flows.json ]; then
          backup=$(mktemp /data/flows.json.backup.XXXXXXXX)
          cp /data/flows.json "$backup"
          echo "Previous flows backed up: $backup"
        fi
        cp /opt/iiot/flows.json /data/flows.json
      fi'
    "${COMPOSE[@]}" up -d ;;
  verify)
    check_env
    "${COMPOSE[@]}" ps
    "${COMPOSE[@]}" exec -T cloud-broker mosquitto_pub -h 127.0.0.1 -t iiot/cloud/verification -m ok
    "${COMPOSE[@]}" exec -T analytics python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=5).read().decode())"
    "${COMPOSE[@]}" exec -T node-red node -e "fetch('http://127.0.0.1:1880/iiot/status').then(async r=>{console.log(r.status,await r.text());if(!r.ok)process.exit(1)}).catch(e=>{console.error(e);process.exit(1)})"
    ;;
  demo)
    check_env
    shift
    "${COMPOSE[@]}" exec -T analytics python demo.py "$@" ;;
  logs)
    check_env
    "${COMPOSE[@]}" logs -f --tail=80 ;;
  down)
    check_env
    "${COMPOSE[@]}" down ;;
  help|-h|--help|"") usage ;;
  *) usage >&2; exit 2 ;;
esac
