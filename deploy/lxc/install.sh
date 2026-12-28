#!/usr/bin/env bash
set -euo pipefail

# Pipo KidTV idempotent installer for LXC smarthome (192.168.1.22)
# NEVER modifies or restarts phincomm-r1.service or pipo-karaoke.service.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd)"
APP_USER="pipo-kidtv"
OPT_ROOT="/opt/pipo-kidtv"
APP_DIR="${OPT_ROOT}/current"
ETC_DIR="/etc/pipo-kidtv"
DATA_DIR="/var/lib/pipo-kidtv"
NGINX_DEST="/etc/nginx/conf.d/pipo-kidtv.conf"
SYSTEMD_DEST="/etc/systemd/system/pipo-kidtv.service"
ADMIN_BIN="/usr/local/bin/pipo-kidtv-admin"

if [[ "$(id -u)" -ne 0 ]]; then
  echo "ERROR: Run install.sh as root." >&2
  exit 1
fi

echo "[1/6] Ensuring system user and directories..."
if ! id -u "${APP_USER}" >/dev/null 2>&1; then
  useradd --system --no-create-home --home-dir "${DATA_DIR}" --shell /usr/sbin/nologin "${APP_USER}"
fi
mkdir -p "${APP_DIR}" "${ETC_DIR}" "${DATA_DIR}/releases" "${DATA_DIR}/question-media"

echo "[2/6] Syncing server application code and built Parent Web PWA..."
rm -rf "${APP_DIR}/app" "${APP_DIR}/static"
cp -a "${REPO_ROOT}/server/app" "${APP_DIR}/app"
cp -f "${REPO_ROOT}/server/pyproject.toml" "${APP_DIR}/pyproject.toml"
if [[ -d "${REPO_ROOT}/server/static/parent" ]]; then
  mkdir -p "${APP_DIR}/static"
  cp -a "${REPO_ROOT}/server/static/parent" "${APP_DIR}/static/parent"
else
  echo "WARNING: server/static/parent not found — build parent-web first."
fi

echo "[3/6] Setting up Python venv and installing package..."
if [[ ! -x "${APP_DIR}/venv/bin/python" ]]; then
  python3 -m venv "${APP_DIR}/venv"
fi
"${APP_DIR}/venv/bin/pip" install --no-cache-dir --upgrade pip setuptools wheel >/dev/null
"${APP_DIR}/venv/bin/pip" install --no-cache-dir "${APP_DIR}" >/dev/null
chown -R "${APP_USER}:${APP_USER}" "${APP_DIR}/venv" "${DATA_DIR}"
chown -R root:"${APP_USER}" "${APP_DIR}/app" "${APP_DIR}/pyproject.toml"
if [[ -d "${APP_DIR}/static" ]]; then
  chown -R root:"${APP_USER}" "${APP_DIR}/static"
fi

echo "[4/6] Configuring ${ETC_DIR}/server.env and CLI wrapper..."
if [[ ! -f "${ETC_DIR}/server.env" ]]; then
  ADMIN_PASS="${PIPO_KIDTV_INITIAL_ADMIN_PASSWORD:-$(openssl rand -hex 8)}"
  PARENT_PIN="${PIPO_KIDTV_INITIAL_PARENT_PIN:-1234}"
  cat > "${ETC_DIR}/server.env" <<EOF
PIPO_KIDTV_DB_PATH=${DATA_DIR}/pipo_kidtv.db
PIPO_KIDTV_MEDIA_DIR=${DATA_DIR}/question-media
PIPO_KIDTV_STATIC_DIR=${APP_DIR}/static/parent
PIPO_KIDTV_APK_DIR=${DATA_DIR}/releases
PIPO_KIDTV_INITIAL_ADMIN_PASSWORD=${ADMIN_PASS}
PIPO_KIDTV_INITIAL_PARENT_PIN=${PARENT_PIN}
PIPO_KIDTV_LAN_HOST=${PIPO_LAN_HOST:-192.168.1.22}
PIPO_KIDTV_HTTP_PORT=8091
PIPO_KIDTV_HTTPS_PORT=8444
PIPO_KIDTV_TIMEZONE=Asia/Ho_Chi_Minh
PIPO_KIDTV_TV_DEVICE_IP=192.168.1.65
PIPO_KIDTV_TV_APK_VERSION_CODE=1
PIPO_KIDTV_TV_APK_VERSION_NAME=1.0.0
EOF
  chown root:"${APP_USER}" "${ETC_DIR}/server.env"
  chmod 640 "${ETC_DIR}/server.env"
else
  echo "Keeping existing ${ETC_DIR}/server.env."
  if ! grep -q '^PIPO_KIDTV_MEDIA_DIR=' "${ETC_DIR}/server.env"; then
    echo "PIPO_KIDTV_MEDIA_DIR=${DATA_DIR}/question-media" >> "${ETC_DIR}/server.env"
    echo "Added PIPO_KIDTV_MEDIA_DIR=${DATA_DIR}/question-media to ${ETC_DIR}/server.env."
  fi
fi

cat > "${ADMIN_BIN}" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
set -a
# shellcheck disable=SC1091
source /etc/pipo-kidtv/server.env
set +a
cd /opt/pipo-kidtv/current
exec su -s /bin/bash pipo-kidtv -c 'exec /opt/pipo-kidtv/current/venv/bin/pipo-kidtv-admin "$@"' _ "$@"
EOF
chmod 755 "${ADMIN_BIN}"

echo "[5/6] Installing and starting systemd service..."
cp -f "${SCRIPT_DIR}/pipo-kidtv.service" "${SYSTEMD_DEST}"
chmod 644 "${SYSTEMD_DEST}"
systemctl daemon-reload
systemctl enable pipo-kidtv.service >/dev/null
systemctl restart pipo-kidtv.service

BACKEND_OK=0
for _ in $(seq 1 20); do
  if curl -fsS http://127.0.0.1:18200/health >/dev/null 2>&1; then
    BACKEND_OK=1
    break
  fi
  sleep 1
done
if [[ "${BACKEND_OK}" -ne 1 ]]; then
  echo "ERROR: pipo-kidtv.service failed health check on 127.0.0.1:18200" >&2
  journalctl -u pipo-kidtv.service -n 30 --no-pager >&2 || true
  exit 1
fi

echo "[6/6] Installing Nginx site with syntax check and automatic rollback..."
BACKUP_CONF=""
if [[ -f "${NGINX_DEST}" ]]; then
  BACKUP_CONF="$(mktemp /tmp/pipo-kidtv-nginx-bak-XXXXXX.conf)"
  cp -f "${NGINX_DEST}" "${BACKUP_CONF}"
fi
cp -f "${SCRIPT_DIR}/pipo-kidtv.nginx.conf" "${NGINX_DEST}"
chmod 644 "${NGINX_DEST}"

if ! nginx -t; then
  echo "ERROR: nginx -t failed; rolling back ${NGINX_DEST}!" >&2
  if [[ -n "${BACKUP_CONF}" && -f "${BACKUP_CONF}" ]]; then
    cp -f "${BACKUP_CONF}" "${NGINX_DEST}"
    rm -f "${BACKUP_CONF}"
  else
    rm -f "${NGINX_DEST}"
  fi
  exit 1
fi
[[ -n "${BACKUP_CONF}" ]] && rm -f "${BACKUP_CONF}"

systemctl reload nginx

echo "=== DEPLOYMENT SUCCEEDED ==="
echo "pipo-kidtv.service: $(systemctl is-active pipo-kidtv.service)"
echo "HTTP:  http://192.168.1.22:8091"
echo "HTTPS: https://192.168.1.22:8444"
echo "TV Token: $(${ADMIN_BIN} show-tv-token)"
