const fs = require("fs");
const path = require("path");
const pino = require("pino");
const qrcode = require("qrcode-terminal");
const {
  default: makeWASocket,
  DisconnectReason,
  fetchLatestBaileysVersion,
  useMultiFileAuthState,
  delay,
} = require("@whiskeysockets/baileys");

const config = require("./config");

const logger = pino({ level: config.logLevel });

class WhatsAppManager {
  constructor() {
    this.sock = null;
    this.isConnected = false;
    this.isConnecting = false;
    this.reconnectAttempts = 0;
    this.reconnectTimer = null;
    this.user = null;
    this.lastQr = null;
    this.onConnectedCallbacks = [];

    fs.mkdirSync(config.authDir, { recursive: true });
    fs.mkdirSync(config.logDir, { recursive: true });
  }

  async connect() {
    if (this.isConnecting) return;
    this.isConnecting = true;

    try {
      const { state, saveCreds } = await useMultiFileAuthState(config.authDir);
      const { version } = await fetchLatestBaileysVersion();

      const sock = makeWASocket({
        version,
        auth: state,
        logger: pino({ level: "silent" }),
        browser: ["StockPulse News Bot", "Chrome", "1.0.0"],
        markOnlineOnConnect: false,
        syncFullHistory: false,
        connectTimeoutMs: 60000,
        defaultQueryTimeoutMs: 60000,
      });

      this.sock = sock;

      sock.ev.on("creds.update", saveCreds);

      sock.ev.on("connection.update", (update) => {
        const { connection, lastDisconnect, qr } = update;

        if (qr) {
          this.lastQr = qr;
          console.log("\n========================================================");
          console.log("Scan this QR code in WhatsApp -> Linked Devices:");
          console.log("========================================================\n");
          qrcode.generate(qr, { small: true });
        }

        if (connection === "open") {
          this.isConnected = true;
          this.isConnecting = false;
          this.reconnectAttempts = 0;
          this.lastQr = null;
          this.user = sock.user || null;
          logger.info({ user: this.user }, "WhatsApp connected via Baileys");

          while (this.onConnectedCallbacks.length > 0) {
            const cb = this.onConnectedCallbacks.shift();
            cb();
          }
        }

        if (connection === "close") {
          this.isConnected = false;
          this.isConnecting = false;
          const statusCode = lastDisconnect?.error?.output?.statusCode;
          const isLoggedOut = statusCode === DisconnectReason.loggedOut;

          logger.warn({ statusCode, isLoggedOut }, "WhatsApp connection closed");

          if (isLoggedOut) {
            logger.error(
              "Session logged out from WhatsApp. Delete auth_info/ and re-run setup to scan a new QR code."
            );
            return;
          }

          this._scheduleReconnect();
        }
      });
    } catch (err) {
      this.isConnecting = false;
      logger.error({ err }, "Failed to initialize Baileys socket");
      this._scheduleReconnect();
    }
  }

  _scheduleReconnect() {
    if (this.reconnectTimer) return;
    this.reconnectAttempts += 1;
    const waitMs = Math.min(60000, 2000 * Math.pow(2, Math.min(this.reconnectAttempts - 1, 5)));
    logger.info({ waitMs, attempt: this.reconnectAttempts }, "Scheduling WhatsApp reconnect");

    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      this.connect();
    }, waitMs);
  }

  waitForConnection(timeoutMs = 120000) {
    if (this.isConnected) return Promise.resolve();
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        reject(new Error("Timed out waiting for WhatsApp connection."));
      }, timeoutMs);

      this.onConnectedCallbacks.push(() => {
        clearTimeout(timer);
        resolve();
      });
    });
  }

  async listGroups() {
    if (!this.sock || !this.isConnected) {
      throw new Error("WhatsApp client is not connected.");
    }
    const groupsMap = await this.sock.groupFetchAllParticipating();
    return Object.values(groupsMap).map((g) => ({
      id: g.id,
      subject: g.subject,
      size: Array.isArray(g.participants) ? g.participants.length : 0,
    }));
  }

  splitMessageSafely(message, maxLen = config.maxChunkLength) {
    if (message.length <= maxLen) {
      return [message];
    }

    const divider = "━━━━━━━━━━━━━━";
    const sections = message.split(divider);
    const chunks = [];
    let current = "";

    for (let i = 0; i < sections.length; i += 1) {
      const piece = i === 0 ? sections[i] : `${divider}${sections[i]}`;
      if ((current + piece).length <= maxLen) {
        current += piece;
      } else {
        if (current.trim()) {
          chunks.push(current.trim());
        }
        if (piece.length <= maxLen) {
          current = piece;
        } else {
          // Fallback line-by-line split for oversized section
          const lines = piece.split("\n");
          let sub = "";
          for (const line of lines) {
            if ((sub + "\n" + line).length <= maxLen) {
              sub = sub ? `${sub}\n${line}` : line;
            } else {
              if (sub.trim()) chunks.push(sub.trim());
              sub = line;
            }
          }
          current = sub;
        }
      }
    }

    if (current.trim()) {
      chunks.push(current.trim());
    }
    return chunks;
  }

  async sendGroupMessage(groupId, message, reportDate = "") {
    if (!message || !message.trim()) {
      throw new Error("Message body cannot be empty.");
    }
    const chunks = this.splitMessageSafely(message.trim());
    return this.sendGroupMessages(groupId, chunks, reportDate);
  }

  async sendGroupMessages(groupId, messages, reportDate = "") {
    if (!this.sock || !this.isConnected) {
      throw new Error("WhatsApp client is not connected.");
    }
    if (!groupId || !groupId.endsWith("@g.us")) {
      throw new Error("Invalid WhatsApp groupId. Expected JID ending with @g.us.");
    }
    if (config.allowedGroupId && config.allowedGroupId !== groupId) {
      throw new Error("Target groupId does not match ALLOWED_GROUP_ID safety lock.");
    }
    if (!Array.isArray(messages) || messages.length === 0) {
      throw new Error("Messages array cannot be empty.");
    }

    const chunks = [];
    for (const msg of messages) {
      if (typeof msg === "string" && msg.trim()) {
        chunks.push(...this.splitMessageSafely(msg.trim()));
      }
    }
    if (chunks.length === 0) {
      throw new Error("No non-empty messages to send.");
    }

    const messageIds = [];

    try {
      await this.sock.presenceSubscribe(groupId);
      await delay(500);

      for (let i = 0; i < chunks.length; i += 1) {
        await this.sock.sendPresenceUpdate("composing", groupId);
        await delay(500);
        const res = await this.sock.sendMessage(groupId, { text: chunks[i] });
        if (res?.key?.id) {
          messageIds.push(res.key.id);
        }
        if (i < chunks.length - 1) {
          await delay(config.messageIntervalMs);
        }
      }

      await this.sock.sendPresenceUpdate("paused", groupId);

      this._appendDeliveryLog({
        timestamp: new Date().toISOString(),
        reportDate,
        groupId,
        status: "sent",
        chunks: chunks.length,
        messageIds,
      });

      return { messageIds, chunks: chunks.length };
    } catch (err) {
      this._appendDeliveryLog({
        timestamp: new Date().toISOString(),
        reportDate,
        groupId,
        status: "failed",
        error: err.message,
      });
      throw err;
    }
  }

  async sendGroupPdf(groupId, pdfBuffer, fileName, caption = "", reportDate = "") {
    if (!this.sock || !this.isConnected) {
      throw new Error("WhatsApp client is not connected.");
    }
    if (!groupId || !groupId.endsWith("@g.us")) {
      throw new Error("Invalid WhatsApp groupId. Expected JID ending with @g.us.");
    }
    if (config.allowedGroupId && config.allowedGroupId !== groupId) {
      throw new Error("Target groupId does not match ALLOWED_GROUP_ID safety lock.");
    }
    if (!Buffer.isBuffer(pdfBuffer) || pdfBuffer.length === 0) {
      throw new Error("PDF buffer cannot be empty.");
    }

    try {
      await this.sock.presenceSubscribe(groupId);
      await delay(500);
      await this.sock.sendPresenceUpdate("composing", groupId);
      await delay(800);

      const res = await this.sock.sendMessage(groupId, {
        document: pdfBuffer,
        mimetype: "application/pdf",
        fileName: fileName || "The_Weekly_Express.pdf",
        caption: caption || "📰 The Weekly Express — Sunday Edition",
      });

      await this.sock.sendPresenceUpdate("paused", groupId);

      const messageIds = res?.key?.id ? [res.key.id] : [];
      this._appendDeliveryLog({
        timestamp: new Date().toISOString(),
        reportDate,
        groupId,
        status: "sent_pdf",
        fileName,
        messageIds,
      });

      return { messageIds, fileName };
    } catch (err) {
      this._appendDeliveryLog({
        timestamp: new Date().toISOString(),
        reportDate,
        groupId,
        status: "failed_pdf",
        error: err.message,
      });
      throw err;
    }
  }

  _appendDeliveryLog(entry) {
    try {
      const logFile = path.join(config.logDir, "deliveries.jsonl");
      fs.appendFileSync(logFile, JSON.stringify(entry) + "\n", "utf8");
    } catch (err) {
      logger.warn({ err }, "Could not write delivery log");
    }
  }

  async shutdown() {
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    try {
      this.sock?.ws?.close();
    } catch (_) {
      // ignore close error
    }
  }
}

module.exports = { WhatsAppManager };
