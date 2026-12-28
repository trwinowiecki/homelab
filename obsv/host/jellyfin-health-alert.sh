#!/usr/bin/bash
# Jellyfin container/HTTP pager for pve. Independent of CT 100 obsv.
# Webhook: /etc/pve/priv/discord-webhook (mode 0600, single line URL).
set -u

WEBHOOK_FILE="${WEBHOOK_FILE:-/etc/pve/priv/discord-webhook}"
STATE_FILE="${STATE_FILE:-/var/lib/jellyfin-health-alert.state}"
CTID="${CTID:-104}"
HEALTH_URL="${HEALTH_URL:-http://192.168.1.204:8096/health}"
REMINDER_SECS="${REMINDER_SECS:-21600}"

now_epoch() { date +%s; }

discord() {
  local content="$1"
  local url
  url="$(tr -d '\r\n' < "$WEBHOOK_FILE" 2>/dev/null || true)"
  if [[ -z "$url" ]]; then
    echo "jellyfin-health-alert: missing webhook file $WEBHOOK_FILE" >&2
    return 1
  fi
  curl -sS -o /dev/null -w "%{http_code}" -X POST "$url" \
    -H "Content-Type: application/json" \
    --data "$(printf '{"content":%s}' "$(python3 -c 'import json,sys; print(json.dumps(sys.argv[1]))' "$content")")" \
    || true
}

read_state() {
  down=0
  last_remind=0
  # shellcheck disable=SC1090
  [[ -f "$STATE_FILE" ]] && . "$STATE_FILE"
}

write_state() {
  cat > "$STATE_FILE" <<EOF
down=$down
last_remind=$last_remind
EOF
}

probe() {
  local reasons=()
  if ! pct status "$CTID" 2>/dev/null | grep -q 'status: running'; then
    reasons+=("CT ${CTID} is not running")
    printf '%s\n' "${reasons[@]}"
    return 1
  fi

  local inspect
  inspect="$(pct exec "$CTID" -- docker inspect jellyfin --format '{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' 2>/dev/null || true)"
  if [[ -z "$inspect" ]]; then
    reasons+=("jellyfin container is missing")
  else
    local status health
    read -r status health <<<"$inspect"
    if [[ "$status" != "running" ]]; then
      reasons+=("container status=${status}")
    fi
    if [[ "$health" != "healthy" && "$health" != "starting" && "$health" != "none" ]]; then
      reasons+=("container health=${health}")
    fi
  fi

  local http_code
  http_code="$(curl -sS -m 5 -o /dev/null -w "%{http_code}" "$HEALTH_URL" 2>/dev/null || echo 000)"
  if [[ "$http_code" != "200" ]]; then
    reasons+=("HTTP ${HEALTH_URL} returned ${http_code}")
  fi

  if ((${#reasons[@]})); then
    printf '%s\n' "${reasons[@]}"
    return 1
  fi
  return 0
}

read_state
epoch="$(now_epoch)"
fail_text=""
if ! fail_text="$(probe)"; then
  msg="**Jellyfin unhealthy** on CT ${CTID}: ${fail_text//$'\n'/; }"
  should_page=0
  if [[ "$down" != "1" ]]; then should_page=1; fi
  if [[ "$down" == "1" && $(( epoch - last_remind )) -ge REMINDER_SECS ]]; then should_page=1; fi
  if [[ "$should_page" == "1" ]]; then
    discord "$msg"
    last_remind="$epoch"
  fi
  down=1
  write_state
  exit 0
fi

if [[ "$down" == "1" ]]; then
  discord "**Jellyfin recovered** on CT ${CTID}."
  down=0
  last_remind=0
fi
write_state
exit 0
