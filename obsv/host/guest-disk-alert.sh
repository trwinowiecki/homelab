#!/usr/bin/bash
# Guest rootfs pager for pve. df inside each CT, not thin-pool Data%.
# Webhook: /etc/pve/priv/discord-webhook (mode 0600, single line URL).
set -u

WEBHOOK_FILE="${WEBHOOK_FILE:-/etc/pve/priv/discord-webhook}"
STATE_DIR="${STATE_DIR:-/var/lib}"
CTIDS="${CTIDS:-100 104}"
WARN_PCT="${WARN_PCT:-85}"
RECOVER_PCT="${RECOVER_PCT:-80}"
REMINDER_SECS="${REMINDER_SECS:-21600}"
DF_FAIL_SECS="${DF_FAIL_SECS:-3600}"

now_epoch() { date +%s; }

discord() {
  local content="$1"
  local url
  url="$(tr -d '\r\n' < "$WEBHOOK_FILE" 2>/dev/null || true)"
  if [[ -z "$url" ]]; then
    echo "guest-disk-alert: missing webhook file $WEBHOOK_FILE" >&2
    return 1
  fi
  curl -sS -o /dev/null -w "%{http_code}" -X POST "$url" \
    -H "Content-Type: application/json" \
    --data "$(printf '{"content":%s}' "$(python3 -c 'import json,sys; print(json.dumps(sys.argv[1]))' "$content")")" \
    || true
}

hint_for_ct() {
  case "$1" in
    100) echo "Check /arrstack/downloads and docker logs." ;;
    104) echo "Check /arrstack/jellyfin/config/cache/transcodes and docker logs." ;;
    *) echo "Check guest disk usage and docker logs." ;;
  esac
}

check_ct() {
  local ctid="$1"
  local state_file="${STATE_DIR}/ct${ctid}-disk-alert.state"
  local over=0 last_remind=0 last_df_fail=0
  # shellcheck disable=SC1090
  [[ -f "$state_file" ]] && . "$state_file"

  local df_line
  df_line="$(pct exec "$ctid" -- df -P / 2>/dev/null | awk 'NR==2 {print $2, $3, $4, $5}')"
  if [[ -z "$df_line" ]]; then
    local epoch
    epoch="$(now_epoch)"
    if (( epoch - last_df_fail >= DF_FAIL_SECS )); then
      discord "**CT ${ctid} disk:** could not read \`df /\` inside the guest."
      last_df_fail="$epoch"
      cat > "$state_file" <<EOF
over=$over
last_remind=$last_remind
last_df_fail=$last_df_fail
EOF
    fi
    return 0
  fi

  local size_kb used_kb avail_kb use_pct
  read -r size_kb used_kb avail_kb use_pct <<<"$df_line"
  use_pct="${use_pct%%%}"
  local epoch
  epoch="$(now_epoch)"
  last_df_fail=0

  local high ok
  high=$(awk -v u="$use_pct" -v w="$WARN_PCT" 'BEGIN { print (u+0 >= w+0) ? 1 : 0 }')
  ok=$(awk -v u="$use_pct" -v w="$RECOVER_PCT" 'BEGIN { print (u+0 < w+0) ? 1 : 0 }')

  local msg
  msg="**CT ${ctid} rootfs** \`/\` at ${use_pct}% (warn ${WARN_PCT}%). Used ${used_kb}K / ${size_kb}K, avail ${avail_kb}K. Thin-pool Data% can lag until \`pct fstrim ${ctid}\`."

  if [[ "$high" == "1" ]]; then
    local should_page=0
    if [[ "$over" != "1" ]]; then should_page=1; fi
    if [[ "$over" == "1" && $(( epoch - last_remind )) -ge REMINDER_SECS ]]; then should_page=1; fi
    if [[ "$should_page" == "1" ]]; then
      discord "$msg $(hint_for_ct "$ctid")"
      last_remind="$epoch"
    fi
    over=1
  else
    if [[ "$over" == "1" && "$ok" == "1" ]]; then
      discord "**CT ${ctid} rootfs recovered** at ${use_pct}%."
      over=0
      last_remind=0
    fi
  fi

  cat > "$state_file" <<EOF
over=$over
last_remind=$last_remind
last_df_fail=$last_df_fail
EOF
}

for ctid in $CTIDS; do
  check_ct "$ctid"
done
exit 0
