FROM node:20-alpine

WORKDIR /app

# Install Python 3, pip, git, and build tools for lxml/pillow if needed
RUN apk add --no-cache python3 py3-pip git ca-certificates

# 1. Install Node.js (Baileys + Express + Telegram) dependencies
COPY whatsapp-service/package*.json ./whatsapp-service/
RUN cd whatsapp-service && npm install --omit=dev

# 2. Install Python pipeline dependencies
COPY python-pipeline/requirements.txt ./python-pipeline/
RUN pip3 install --no-cache-dir --break-system-packages -r python-pipeline/requirements.txt

# 3. Copy application source
COPY python-pipeline ./python-pipeline
COPY whatsapp-service/src ./whatsapp-service/src

RUN mkdir -p /app/whatsapp-service/auth_info /app/whatsapp-service/logs /app/data /app/reports \
    && chmod -R 777 /app/whatsapp-service/auth_info /app/whatsapp-service/logs /app/data /app/reports

# Hugging Face Spaces requires port 7860
ENV PORT=7860 \
    HOST=0.0.0.0 \
    AUTO_SCHEDULE_ENABLED=true \
    WHATSAPP_API_URL=http://127.0.0.1:7860 \
    MIN_STORIES=2 \
    MAX_STORIES=2 \
    LOOKBACK_HOURS=24 \
    SEND_MODE=one-by-one \
    DB_PATH=/app/data/stockpulse.db

EXPOSE 7860

CMD ["node", "whatsapp-service/src/index.js"]
