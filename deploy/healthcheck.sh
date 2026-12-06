#!/usr/bin/env bash
# Asks the app for its detailed health report from this machine and exits non-zero unless every check is ok.
# warn means look at it today (a late backup, stuck calls); fail means the service is not working.
# Use it from a systemd timer (ringbook-health.timer, whose failures show in `systemctl --failed`), from cron with
# MAILTO set, or from a monitor that runs commands. For an external uptime monitor use the public GET /health instead.
#   RINGBOOK_HEALTH_URL   default http://127.0.0.1:8160/api/health (the port compose publishes on the host)
#   HEALTH_ALLOW_WARN=1   exit 0 on warn
set -euo pipefail
URL="${RINGBOOK_HEALTH_URL:-http://127.0.0.1:8160/api/health}"
PY="${PYTHON:-python3}"
BODY="$(curl -sS -m 10 -o - -w '\n%{http_code}' "$URL" || true)"
CODE="${BODY##*$'\n'}"
JSON="${BODY%$'\n'*}"
if [ "$CODE" != "200" ] && [ "$CODE" != "503" ]; then
  echo "health: no usable answer from $URL (HTTP ${CODE:-none})" >&2
  exit 2
fi
printf '%s' "$JSON" | "$PY" -c '
import json, os, sys
report = json.load(sys.stdin)
for c in report["checks"]:
    print("{:<5} {}: {}".format(c["status"], c["name"], c["detail"]))
print("overall:", report["status"])
allow = report["status"] == "warn" and os.getenv("HEALTH_ALLOW_WARN")
sys.exit(0 if report["status"] == "ok" or allow else 1)
'
