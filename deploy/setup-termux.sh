#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

# Setup script for running StockPulse 24/7 on an old Android phone via Termux (F-Droid)
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
echo "=== StockPulse Termux (Android) Setup ==="

pkg update -y
pkg install -y git nodejs-lts python openssl

# Try prebuilt python-lxml if available in Termux repo (optional; html.parser fallback exists)
pkg install -y python-lxml || true

cd "${REPO_DIR}/whatsapp-service"
npm install --omit=dev

if [ ! -f .env ]; then
  cp .env.example .env
  SECRET=$(openssl rand -hex 24)
  sed -i "s/change-this-to-a-strong-random-secret/${SECRET}/" .env
  sed -i "s/^HOST=.*/HOST=127.0.0.1/" .env
  sed -i "s/^AUTO_SCHEDULE_ENABLED=.*/AUTO_SCHEDULE_ENABLED=true/" .env
  echo "Created whatsapp-service/.env"
fi

API_SECRET_VAL=$(grep '^API_SECRET=' .env | cut -d'=' -f2-)

cd "${REPO_DIR}/python-pipeline"
python -m venv --system-site-packages .venv
"${REPO_DIR}/python-pipeline/.venv/bin/pip" install --upgrade pip -q || true
# Install pure-Python deps (skip lxml build failure on older Androids since html.parser fallback works)
"${REPO_DIR}/python-pipeline/.venv/bin/pip" install requests beautifulsoup4 feedparser python-dotenv python-dateutil reportlab pillow -q

if [ ! -f "${REPO_DIR}/.env" ]; then
  cp "${REPO_DIR}/.env.example" "${REPO_DIR}/.env"
  sed -i "s|^WHATSAPP_API_URL=.*|WHATSAPP_API_URL=http://127.0.0.1:3000|" "${REPO_DIR}/.env"
  sed -i "s|^WHATSAPP_API_SECRET=.*|WHATSAPP_API_SECRET=${API_SECRET_VAL}|" "${REPO_DIR}/.env"
  sed -i "s|^MIN_STORIES=.*|MIN_STORIES=2|" "${REPO_DIR}/.env"
  sed -i "s|^MAX_STORIES=.*|MAX_STORIES=6|" "${REPO_DIR}/.env"
  sed -i "s|^LOOKBACK_HOURS=.*|LOOKBACK_HOURS=24|" "${REPO_DIR}/.env"
  echo "Created root .env"
fi

echo ""
echo "=== Termux Setup Complete! ==="
echo "1. Acquire wakelock in Termux notification (so Android does not sleep)."
echo "2. Add your BULLS group ID, Telegram token & Chat ID to .env files."
echo "3. Pair WhatsApp once: cd ${REPO_DIR}/whatsapp-service && npm run setup"
echo "4. Run 24/7:          cd ${REPO_DIR}/whatsapp-service && npm start"
