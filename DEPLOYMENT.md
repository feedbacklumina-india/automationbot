# Free Cloud Deployment Guide (₹0/month)

## Part 1: Deploy Baileys WhatsApp Service on Oracle Cloud Always Free

1. **Create an Oracle Cloud Always Free VM**
   - Shape: `VM.Standard.E2.1.Micro` (1 GB RAM) or `VM.Standard.A1.Flex` (ARM, 1–24 GB RAM).
   - OS: Ubuntu 22.04 or 24.04.
   - In Oracle Cloud Console → Networking → Virtual Cloud Networks → Security Lists, open ingress TCP ports `80` and `443` (or keep them closed if using Cloudflare Tunnel).

2. **Install & Pair WhatsApp on the VM**
   ```bash
   git clone <your-repo-url> /opt/stockpulse
   cd /opt/stockpulse
   chmod +x deploy/setup-oracle-vm.sh
   ./deploy/setup-oracle-vm.sh
   ```
   Then pair your WhatsApp account once:
   ```bash
   cd /opt/stockpulse/whatsapp-service
   npm run setup
   ```
   Scan the QR code from WhatsApp → Linked Devices. Note your target group ID (`120363...@g.us`) and put it into `whatsapp-service/.env` as `ALLOWED_GROUP_ID`. Press `Ctrl+C` once paired.

3. **Run 24/7 with HTTPS (Pick Option A or Option B — both ₹0/month)**

   ### Option A: DuckDNS + Caddy (Docker Compose)
   1. Register a free subdomain at DuckDNS (e.g. `stockpulse-bot.duckdns.org`) pointing to your Oracle VM public IP.
   2. Run:
      ```bash
      cd /opt/stockpulse/deploy
      DOMAIN_NAME=stockpulse-bot.duckdns.org docker compose up -d
      ```
   3. Your HTTPS URL is `https://stockpulse-bot.duckdns.org`.

   ### Option B: Systemd + Cloudflare Tunnel (No open ports needed)
   1. Install the systemd service:
      ```bash
      sudo cp /opt/stockpulse/deploy/stockpulse-whatsapp.service /etc/systemd/system/
      sudo systemctl daemon-reload
      sudo systemctl enable --now stockpulse-whatsapp
      ```
   2. Run a free Cloudflare Tunnel (`cloudflared`) pointing to `http://localhost:3000`.

---

## Part 2: Configure GitHub Actions Scheduler (6:00 PM IST)

1. Push this repository to a **private** GitHub repository (important: keep your repo private, never commit `.env` or `auth_info/`).
2. In GitHub → **Settings → Secrets and variables → Actions**, add:
   - `WHATSAPP_API_URL`: e.g. `https://stockpulse-bot.duckdns.org`
   - `WHATSAPP_API_SECRET`: exact `API_SECRET` from `whatsapp-service/.env`
   - `WHATSAPP_TARGET_GROUP_ID`: e.g. `120363000000000000@g.us`
3. Test immediately via **Actions → StockPulse Daily Market Brief → Run workflow** (`dry_run: true` first, then `dry_run: false`).
4. From then on, GitHub Actions runs automatically every day at **12:30 UTC (6:00 PM IST)** even when your laptop and phone are switched off.

---

## Operational Notes & Caveats

- **SQLite History**: The workflow caches `data/stockpulse.db` across GitHub Actions runs so stories sent today are filtered out tomorrow.
- **GitHub Actions Cron**: Free scheduled workflows can occasionally trigger a few minutes past 6:00 PM IST during peak UTC hours.
- **Baileys Risk**: Baileys uses WhatsApp Web's multi-device protocol (unofficial). To keep your account safe, only send one consolidated report per day to your single group (`ALLOWED_GROUP_ID` lock is built in).
