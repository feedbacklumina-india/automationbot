#!/usr/bin/env bash
set -euo pipefail

# Setup script for Oracle Cloud Always Free (Ubuntu 22.04/24.04)
echo "=== StockPulse WhatsApp Service - Oracle VM Setup ==="

sudo apt-get update -y
sudo apt-get install -y curl git ca-certificates gnupg

# Install Node.js 20 LTS if missing
if ! command -v node >/dev/null 2>&1; then
  curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
  sudo apt-get install -y nodejs
fi

# Open ports 80 & 443 in OS firewall (also allow in Oracle VCN Security List!)
if command -v ufw >/dev/null 2>&1; then
  sudo ufw allow 22/tcp
  sudo ufw allow 80/tcp
  sudo ufw allow 443/tcp
fi

echo "Installing npm dependencies..."
cd "$(dirname "$0")/../whatsapp-service"
npm install --omit=dev

if [ ! -f .env ]; then
  cp .env.example .env
  SECRET=$(openssl rand -hex 32)
  sed -i "s/change-this-to-a-strong-random-secret/${SECRET}/" .env
  echo "Generated .env with random API_SECRET."
fi

echo ""
echo "Next steps:"
echo "1. Run 'npm run setup' inside whatsapp-service/ and scan the QR code from WhatsApp."
echo "2. Copy your target group ID (@g.us) into whatsapp-service/.env (ALLOWED_GROUP_ID)."
echo "3. Install systemd unit or Docker Compose + DuckDNS/Caddy (or Cloudflare Tunnel) for free HTTPS."
