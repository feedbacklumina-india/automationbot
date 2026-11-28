#!/usr/bin/env bash
set -euo pipefail

# All-in-One "Set & Forget" Setup for Oracle Cloud Always Free (Ubuntu 22.04/24.04)
# Runs BOTH whatsapp-service (24/7 systemd) and python-pipeline (cron 9 AM - 7 PM IST)
# on the same VM at Rs 0/month with no domain, no open ports, and no 60-day GitHub pause.

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
echo "=== StockPulse All-in-One Free VM Setup ==="
echo "Repo directory: ${REPO_DIR}"

sudo apt-get update -y
sudo apt-get install -y curl git ca-certificates gnupg python3 python3-venv python3-pip openssl

# 1. Install Node.js 20 LTS if missing
if ! command -v node >/dev/null 2>&1; then
  curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
  sudo apt-get install -y nodejs
fi

# 2. Setup whatsapp-service
cd "${REPO_DIR}/whatsapp-service"
npm install --omit=dev

if [ ! -f .env ]; then
  cp .env.example .env
  SECRET=$(openssl rand -hex 24)
  sed -i "s/change-this-to-a-strong-random-secret/${SECRET}/" .env
  sed -i "s/^HOST=.*/HOST=127.0.0.1/" .env
  echo "Created whatsapp-service/.env with generated API_SECRET (bound to 127.0.0.1)."
fi

API_SECRET_VAL=$(grep '^API_SECRET=' .env | cut -d'=' -f2-)

# 3. Setup python-pipeline
cd "${REPO_DIR}/python-pipeline"
python3 -m venv .venv
"${REPO_DIR}/python-pipeline/.venv/bin/pip" install --upgrade pip -q
"${REPO_DIR}/python-pipeline/.venv/bin/pip" install -r requirements.txt -q

if [ ! -f "${REPO_DIR}/.env" ]; then
  cp "${REPO_DIR}/.env.example" "${REPO_DIR}/.env"
  sed -i "s|^WHATSAPP_API_URL=.*|WHATSAPP_API_URL=http://127.0.0.1:3000|" "${REPO_DIR}/.env"
  sed -i "s|^WHATSAPP_API_SECRET=.*|WHATSAPP_API_SECRET=${API_SECRET_VAL}|" "${REPO_DIR}/.env"
  sed -i "s|^MIN_STORIES=.*|MIN_STORIES=2|" "${REPO_DIR}/.env"
  sed -i "s|^MAX_STORIES=.*|MAX_STORIES=6|" "${REPO_DIR}/.env"
  sed -i "s|^LOOKBACK_HOURS=.*|LOOKBACK_HOURS=24|" "${REPO_DIR}/.env"
  echo "Created root .env pointing to http://127.0.0.1:3000."
fi

# 4. Install systemd service for Baileys
SERVICE_TMP="/tmp/stockpulse-whatsapp.service"
sed "s|/opt/stockpulse|${REPO_DIR}|g; s|User=ubuntu|User=${USER}|g" \
  "${REPO_DIR}/deploy/stockpulse-whatsapp.service" > "${SERVICE_TMP}"
sudo mv "${SERVICE_TMP}" /etc/systemd/system/stockpulse-whatsapp.service
sudo systemctl daemon-reload
sudo systemctl enable stockpulse-whatsapp

# 5. Install cron job: 9:00 AM, 11:00 AM, 1:00 PM, 3:00 PM, 5:00 PM, 7:00 PM IST
# (03:30, 05:30, 07:30, 09:30, 11:30, 13:30 UTC)
mkdir -p "${REPO_DIR}/logs"
CRON_CMD="30 3,5,7,9,11,13 * * * cd ${REPO_DIR}/python-pipeline && ${REPO_DIR}/python-pipeline/.venv/bin/python main.py >> ${REPO_DIR}/logs/pipeline.log 2>&1"
(crontab -l 2>/dev/null | grep -v "python-pipeline/main.py" || true; echo "${CRON_CMD}") | crontab -

echo ""
echo "=== Setup Complete! Final 3-step manual finish: ==="
echo "1. Pair WhatsApp once:  cd ${REPO_DIR}/whatsapp-service && npm run setup"
echo "   (Scan QR, copy your @g.us group ID, then press Ctrl+C)"
echo "2. Put that @g.us ID into:"
echo "   - ${REPO_DIR}/whatsapp-service/.env  (ALLOWED_GROUP_ID=...)"
echo "   - ${REPO_DIR}/.env                   (WHATSAPP_TARGET_GROUP_ID=...)"
echo "3. Start 24/7 service:  sudo systemctl start stockpulse-whatsapp"
