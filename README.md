# StockPulse News Bot 📊🇮🇳

A **₹0/month, cloud-hosted Indian Stock Market News Automation Bot** that scrapes NSE, BSE, Moneycontrol, Economic Times, Business Standard, and Google News, analyses each story locally, selects the **top 10–12 market developments**, and publishes a clean daily brief at **6:00 PM IST** to one WhatsApp group via **Baileys**.

## Architecture

1. **Python Intelligence Pipeline (`python-pipeline/`)** — scheduled daily on **GitHub Actions** (`12:30 UTC` / `6:00 PM IST`).
   - `scrapers/`: Collects NSE India announcements, BSE India announcements, Moneycontrol RSS, Economic Times RSS, Business Standard RSS, and Google News RSS.
   - `processing/filter.py`: Removes noise, generic stock-tip clickbait, stale news, and separates facts from speculation.
   - `processing/deduplicator.py`: Clusters duplicate news across publications and checks SQLite history so repeated stories are counted once.
   - `processing/analyzer.py`: Local rule-based & lexicon NLP extracts Company, Sector, Category, Sentiment, Importance (`1–10`), Potential Impact, Time Horizon, and "Why it matters".
   - `processing/ranker.py`: Ranks stories across financial significance, sector impact, source credibility, freshness, and market relevance, selecting 10–12 stories.
   - `reporting/formatter.py` & `sender.py`: Formats the WhatsApp brief and sends it via HTTPS to the Baileys service.
   - `storage/db.py`: SQLite persistence (`data/stockpulse.db`) for articles, daily reports, and delivery logs.

2. **Baileys WhatsApp Service (`whatsapp-service/`)** — runs continuously on **Oracle Cloud Always Free**.
   - Connects via WhatsApp QR code once (`npm run setup`) and stores credentials in `auth_info/`.
   - Auto-reconnects on temporary network drops.
   - Exposes `GET /health`, `GET /api/groups`, and `POST /api/send-report` protected by Bearer `API_SECRET`.

---

## Quick Local Test (No Phone Needed Yet)

### 1. Run the Python pipeline in dry-run mode
```powershell
cd python-pipeline
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py --dry-run --output ../reports/preview.txt
```

### 2. Run unit tests
```powershell
cd python-pipeline
pytest -v
```

### 3. Link WhatsApp & find your Group ID
```powershell
cd whatsapp-service
copy .env.example .env
# Edit .env and set a strong API_SECRET
npm install
npm run setup
```
Scan the terminal QR code in **WhatsApp → Linked Devices → Link a Device**.
The script prints all your groups with their `@g.us` IDs. Copy your target group ID into `.env` (`WHATSAPP_TARGET_GROUP_ID` / `ALLOWED_GROUP_ID`).

---

## Free Cloud Deployment (₹0/month)

See [DEPLOYMENT.md](DEPLOYMENT.md) for the complete step-by-step guide covering:
- Hosting `whatsapp-service` 24/7 on **Oracle Cloud Always Free**
- Getting a free HTTPS endpoint using **DuckDNS + Caddy** or **Cloudflare Tunnel**
- Configuring **GitHub Actions** secrets for automatic daily 6:00 PM IST delivery
