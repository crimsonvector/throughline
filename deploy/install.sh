#!/bin/bash
# Set up Throughline on a new Ubuntu 24.04 server that does nothing else.
# Paste it as the server's start-up script ("user data"), or run it as root.
# Running it again updates the code.
set -euo pipefail
umask 022

REPO=${REPO:-https://github.com/crimsonvector/throughline.git}
APP=/opt/throughline

[ "$(id -u)" = 0 ] || { echo "Run this as root." >&2; exit 1; }

export DEBIAN_FRONTEND=noninteractive
# A new server is often still installing its own updates, so wait for that to finish.
for try in {1..15}; do
    apt-get update -q && break
    [ "$try" -lt 15 ] || { echo "The package system stayed busy or unreachable." >&2; exit 1; }
    sleep 20
done
apt-get -o DPkg::Lock::Timeout=900 install -qy curl git python3-venv ufw unattended-upgrades

# Nothing here listens for visitors, so only SSH may come in.
ufw allow OpenSSH
ufw --force enable

id throughline >/dev/null 2>&1 ||
    useradd --system --home-dir /var/lib/throughline --shell /usr/sbin/nologin throughline

# Root owns the code, so the account that reads downloaded data can't change it.
if [ -d "$APP/.git" ]; then
    git -C "$APP" pull -q --ff-only
else
    git clone -q "$REPO" "$APP"
fi
[ -d "$APP/.venv" ] || python3 -m venv "$APP/.venv"
"$APP/.venv/bin/pip" install -q -e "$APP"

install -m 644 "$APP"/deploy/throughline.{service,timer} /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now throughline.timer
systemctl start --no-block throughline.service
echo "Throughline is installed. The first run takes a few minutes: journalctl -fu throughline"
