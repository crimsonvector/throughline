#!/bin/bash
# Tell an outside watcher that a run started, or how it ended:
#   alert.sh start | end
# The watcher also notices silence, which this server can't report by itself.
# systemd sets SERVICE_RESULT and EXIT_STATUS at the end of a run, and reads
# ALERT_URL from /etc/throughline/alert.env. Without an address, nothing is sent.
set -euo pipefail

[ -n "${ALERT_URL:-}" ] || exit 0

path="" note=""
if [ "$1" = start ]; then
    path=/start
elif [ "${SERVICE_RESULT:-unknown}" != success ]; then
    path=/fail
    note="${SERVICE_RESULT:-unknown}, status ${EXIT_STATUS:-unknown}"
fi

# A signal lost to a brief outage would look like a failed run, so try a few times.
exec curl -fsS -o /dev/null --max-time 10 --retry 3 --retry-all-errors \
    --data-raw "$note" "$ALERT_URL$path"
