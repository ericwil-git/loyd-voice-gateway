#!/usr/bin/env bash
set -euo pipefail

STATE_FILE="/Users/loyd/Projects/loyd-voice-gateway/logs/watchdog.state"
LOG_FILE="/Users/loyd/Projects/loyd-voice-gateway/logs/watchdog.log"
FAIL_THRESHOLD=3
TARGET_TG="5555767759"

mkdir -p "$(dirname "$STATE_FILE")"

fail_count=0
alerted=0
if [[ -f "$STATE_FILE" ]]; then
  # shellcheck disable=SC1090
  source "$STATE_FILE" || true
fi

voice_ok=1
tunnel_ok=1

if ! curl -fsS --max-time 4 http://127.0.0.1:8000/healthz >/dev/null 2>&1; then
  voice_ok=0
fi

if ! pgrep -f "cloudflared tunnel run loyd-voice" >/dev/null 2>&1; then
  tunnel_ok=0
fi

now="$(date '+%Y-%m-%d %H:%M:%S')"

if [[ "$voice_ok" -eq 1 && "$tunnel_ok" -eq 1 ]]; then
  if [[ "$alerted" -eq 1 ]]; then
    openclaw message send --channel telegram --target "$TARGET_TG" --message "✅ Voice stack recovered (gateway + tunnel healthy)." >/dev/null 2>&1 || true
  fi
  fail_count=0
  alerted=0
  echo "$now healthy" >> "$LOG_FILE"
else
  fail_count=$((fail_count + 1))
  echo "$now unhealthy voice=$voice_ok tunnel=$tunnel_ok fail_count=$fail_count" >> "$LOG_FILE"
  if [[ "$fail_count" -ge "$FAIL_THRESHOLD" && "$alerted" -eq 0 ]]; then
    openclaw message send --channel telegram --target "$TARGET_TG" --message "⚠️ Voice stack issue detected. voice_ok=$voice_ok tunnel_ok=$tunnel_ok (3 consecutive checks)." >/dev/null 2>&1 || true
    alerted=1
  fi
fi

cat > "$STATE_FILE" <<EOF
fail_count=$fail_count
alerted=$alerted
EOF
