#!/usr/bin/env bash
set -euo pipefail

# Optional systemd unit installer for FirstGear.
# Does NOT modify existing cloudflared services.
# Usage: sudo ./deploy/systemd/install-systemd.sh [/opt/firstgear]

APP_DIR="${1:-/opt/firstgear}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ "${EUID}" -ne 0 ]]; then
  echo "Run as root: sudo $0 ${APP_DIR}" >&2
  exit 1
fi

if ! id -u firstgear >/dev/null 2>&1; then
  useradd --system --home-dir "${APP_DIR}" --shell /usr/sbin/nologin firstgear
fi

install -d -o firstgear -g firstgear -m 0750 /etc/firstgear /var/lib/firstgear /var/lib/firstgear/uploads /var/log/firstgear

for unit in firstgear.target firstgear-morth.service firstgear-backend.service firstgear-worker.service firstgear-frontend.service; do
  sed "s|/opt/firstgear|${APP_DIR}|g" "${SCRIPT_DIR}/${unit}" > "/etc/systemd/system/${unit}"
  chmod 0644 "/etc/systemd/system/${unit}"
done

systemctl daemon-reload
systemctl enable firstgear.target firstgear-morth.service firstgear-backend.service firstgear-worker.service firstgear-frontend.service

echo "Installed and enabled FirstGear systemd units for ${APP_DIR}."
echo "Ensure /etc/firstgear/{backend,frontend,morth}.env exist (chmod 600, owned by firstgear), then run:"
echo "  sudo systemctl start firstgear.target"
