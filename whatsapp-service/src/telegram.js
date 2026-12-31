const dns = require("dns");
const fs = require("fs");
const https = require("https");
const path = require("path");
const { spawn } = require("child_process");
const pino = require("pino");
const config = require("./config");

if (typeof dns.setDefaultResultOrder === "function") {
  dns.setDefaultResultOrder("ipv4first");
}

function httpsJson(urlString, { method = "GET", body = null, timeoutMs = 35000 } = {}) {
  return new Promise((resolve, reject) => {
    const u = new URL(urlString);
    const payload = body ? JSON.stringify(body) : null;
    const req = https.request(
      {
        hostname: u.hostname,
        port: u.port || 443,
        path: `${u.pathname}${u.search}`,
        method,
        family: 4,
        timeout: timeoutMs,
        headers: payload
          ? {
              "Content-Type": "application/json",
              "Content-Length": Buffer.byteLength(payload),
            }
          : {},
      },
      (res) => {
        let raw = "";
        res.on("data", (chunk) => {
          raw += chunk;
        });
        res.on("end", () => {
          try {
            resolve(JSON.parse(raw));
          } catch (err) {
            reject(new Error(`Invalid JSON from Telegram (${res.statusCode}): ${raw.slice(0, 120)}`));
          }
        });
      }
    );
    req.on("timeout", () => {
      req.destroy(new Error("Telegram request timed out"));
    });
    req.on("error", reject);
    if (payload) req.write(payload);
    req.end();
  });
}

const logger = pino({ level: config.logLevel });

const AUTO_IST_HOURS = new Set([9, 11, 13, 15, 17, 19]);

class TelegramController {
  constructor(whatsappManager) {
    this.whatsappManager = whatsappManager;
    this.token = config.telegramBotToken;
    this.allowedChatId = config.telegramChatId ? String(config.telegramChatId).trim() : "";
    this.running = false;
    this.offset = 0;
    this.isPipelineBusy = false;
    this.autoEnabled = config.autoScheduleEnabled;
    this.lastRunSummary = "Not run yet";
    this.lastAutoSlotKey = "";
    this.scheduleTimer = null;
  }

  get apiBase() {
    return `https://api.telegram.org/bot${this.token}`;
  }

  start() {
    if (!this.token) {
      logger.info("Telegram remote control disabled (set TELEGRAM_BOT_TOKEN in whatsapp-service/.env to enable).");
      return;
    }

    this.running = true;
    logger.info("Telegram remote control bot started (long polling, no ports needed).");
    this._pollLoop();
    this._startAutoScheduler();
  }

  stop() {
    this.running = false;
    if (this.scheduleTimer) {
      clearInterval(this.scheduleTimer);
      this.scheduleTimer = null;
    }
  }

  _startAutoScheduler() {
    this.scheduleTimer = setInterval(() => {
      if (!this.autoEnabled || this.isPipelineBusy || !this.whatsappManager.isConnected) {
        return;
      }
      const istNow = new Date(Date.now() + 330 * 60 * 1000);
      const dayOfWeek = istNow.getUTCDay(); // 0 = Sunday
      const hour = istNow.getUTCHours();
      const minute = istNow.getUTCMinutes();
      const dateKey = istNow.toISOString().slice(0, 10);

      // Sunday 10:00 AM IST -> The Weekly Express PDF
      const weeklyKey = `weekly_${dateKey}`;
      if (dayOfWeek === 0 && hour === 10 && minute === 0 && this.lastAutoSlotKey !== weeklyKey) {
        this.lastAutoSlotKey = weeklyKey;
        this._executeWeeklyPdf({ chatId: this.allowedChatId || null, triggerLabel: "Sunday 10:00 AM IST" });
        return;
      }

      // Mon-Fri 3:45 PM IST -> Market Close Top 10 Gainers & Losers
      const closeKey = `close_${dateKey}`;
      if (dayOfWeek >= 1 && dayOfWeek <= 5 && hour === 15 && minute === 45 && this.lastAutoSlotKey !== closeKey) {
        this.lastAutoSlotKey = closeKey;
        this._executeMarketClose({ chatId: this.allowedChatId || null, triggerLabel: "Market Close 3:45 PM IST" });
        return;
      }

      const slotKey = `${dateKey}_${hour}`;
      if (AUTO_IST_HOURS.has(hour) && minute === 0 && this.lastAutoSlotKey !== slotKey) {
        this.lastAutoSlotKey = slotKey;
        this._executeAndReport({ dryRun: false, chatId: this.allowedChatId || null, triggerLabel: `Auto ${hour}:00 IST` });
      }
    }, 30000);
  }

  async _pollLoop() {
    while (this.running) {
      try {
        const url = `${this.apiBase}/getUpdates?timeout=25&offset=${this.offset}`;
        const data = await httpsJson(url, { timeoutMs: 35000 });
        if (data.ok && Array.isArray(data.result)) {
          for (const update of data.result) {
            this.offset = update.update_id + 1;
            await this._handleUpdate(update);
          }
        }
      } catch (err) {
        logger.warn({ err: err.message }, "Telegram poll warning (retrying in 5s)");
        await new Promise((r) => setTimeout(r, 5000));
      }
    }
  }

  async _tgCall(method, body) {
    return httpsJson(`${this.apiBase}/${method}`, {
      method: "POST",
      body,
      timeoutMs: 20000,
    });
  }

  _menuKeyboard() {
    const autoLabel = this.autoEnabled ? "🟢 Auto: ON" : "🔴 Auto: OFF";
    return {
      inline_keyboard: [
        [
          { text: "🚀 Send News", callback_data: "cb:send" },
          { text: "👀 Preview", callback_data: "cb:preview" },
        ],
        [
          { text: "📰 Weekly PDF", callback_data: "cb:weekly_pdf" },
          { text: "📉 Market Close", callback_data: "cb:market_close" },
        ],
        [
          { text: autoLabel, callback_data: "cb:toggle_auto" },
          { text: "📊 Status", callback_data: "cb:status" },
        ],
      ],
    };
  }

  async _sendMenu(chatId, text = null) {
    const autoBadge = this.autoEnabled ? "🟢 *ON* (2h News + 3:45 PM Close + Sun PDF)" : "🔴 *OFF* (Manual only)";
    const body = text || `⚡ *StockPulse Control*\nAuto: ${autoBadge}`;
    await this._tgCall("sendMessage", {
      chat_id: chatId,
      text: body,
      parse_mode: "Markdown",
      reply_markup: this._menuKeyboard(),
    });
  }

  _isAuthorized(chatId) {
    if (!this.allowedChatId) return true; // First-time discovery mode
    return String(chatId) === this.allowedChatId;
  }

  async _handleUpdate(update) {
    if (update.callback_query) {
      const cq = update.callback_query;
      const chatId = cq.message?.chat?.id;
      await this._tgCall("answerCallbackQuery", { callback_query_id: cq.id });
      if (!chatId || !this._isAuthorized(chatId)) {
        if (chatId) await this._tgCall("sendMessage", { chat_id: chatId, text: "⛔ Unauthorized Telegram account." });
        return;
      }
      await this._handleAction(chatId, cq.data);
      return;
    }

    const msg = update.message;
    if (!msg || !msg.text) return;
    const chatId = msg.chat.id;
    const cmd = msg.text.trim().split(/\s+/)[0].toLowerCase();

    if (!this.allowedChatId) {
      await this._tgCall("sendMessage", {
        chat_id: chatId,
        text: `👋 Your Telegram Chat ID is: ${chatId}\n\nSet TELEGRAM_CHAT_ID=${chatId} in whatsapp-service/.env to lock this bot to you only.`,
      });
    } else if (!this._isAuthorized(chatId)) {
      await this._tgCall("sendMessage", { chat_id: chatId, text: "⛔ Unauthorized Telegram account." });
      return;
    }

    if (cmd === "/start" || cmd === "/menu") {
      await this._sendMenu(chatId);
    } else if (cmd === "/preview") {
      await this._handleAction(chatId, "cb:preview");
    } else if (cmd === "/send") {
      await this._handleAction(chatId, "cb:send");
    } else if (cmd === "/status") {
      await this._handleAction(chatId, "cb:status");
    } else {
      await this._sendMenu(chatId, "Use the buttons below to control StockPulse:");
    }
  }

  async _handleAction(chatId, action) {
    if (action === "cb:status") {
      const waState = this.whatsappManager.isConnected ? "🟢 Connected" : "🔴 Disconnected";
      const autoState = this.autoEnabled ? "🟢 ON (9AM–7PM IST)" : "⚪ OFF (Manual)";
      const text = [
        "📊 *StockPulse Status*",
        `• WhatsApp: ${waState}`,
        `• Target Group: \`${config.allowedGroupId || "Not set"}\``,
        `• Auto Schedule: ${autoState}`,
        `• Last Run: ${this.lastRunSummary}`,
      ].join("\n");
      await this._sendMenu(chatId, text);
      return;
    }

    if (action === "cb:toggle_auto") {
      this.autoEnabled = !this.autoEnabled;
      const stateMsg = this.autoEnabled
        ? "✅ Auto-schedule turned *ON* (runs every 2h from 9 AM to 7 PM IST while running)."
        : "⏸️ Auto-schedule turned *OFF* (manual Telegram/click mode).";
      await this._sendMenu(chatId, stateMsg);
      return;
    }

    if (action === "cb:preview") {
      await this._executeAndReport({ dryRun: true, chatId, triggerLabel: "Telegram Preview" });
      return;
    }

    if (action === "cb:send") {
      if (!this.whatsappManager.isConnected) {
        await this._sendMenu(chatId, "🔴 WhatsApp is not connected yet. Check your terminal/QR status.");
        return;
      }
      await this._executeAndReport({ dryRun: false, chatId, triggerLabel: "Telegram Send" });
      return;
    }

    if (action === "cb:weekly_pdf") {
      if (!this.whatsappManager.isConnected) {
        await this._sendMenu(chatId, "🔴 WhatsApp is not connected yet. Check your terminal/QR status.");
        return;
      }
      await this._executeWeeklyPdf({ chatId, triggerLabel: "Telegram Weekly PDF" });
      return;
    }

    if (action === "cb:market_close") {
      if (!this.whatsappManager.isConnected) {
        await this._sendMenu(chatId, "🔴 WhatsApp is not connected yet. Check your terminal/QR status.");
        return;
      }
      await this._executeMarketClose({ chatId, triggerLabel: "Telegram Market Close" });
    }
  }

  async _executeMarketClose({ chatId, triggerLabel }) {
    if (this.isPipelineBusy) {
      if (chatId) {
        await this._tgCall("sendMessage", { chat_id: chatId, text: "⏳ Already running a task. Please wait a few seconds." });
      }
      return;
    }
    this.isPipelineBusy = true;
    if (chatId) {
      await this._tgCall("sendMessage", { chat_id: chatId, text: "📉 Fetching NSE Top 10 Gainers, Top 10 Losers & reasons..." });
    }
    try {
      const pyExe = this._resolvePythonExecutable();
      const result = await this._runCommand(pyExe, ["main.py", "--market-close"], config.pythonPipelineDir);
      const timeTag = new Date().toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata" });
      if (result.code !== 0) {
        this.lastRunSummary = `❌ Market Close failed (${triggerLabel} @ ${timeTag})`;
        if (chatId) {
          const snippet = (result.stderr || result.stdout || "Unknown error").slice(-500);
          await this._sendMenu(chatId, `❌ Market Close failed:\n\`${snippet}\``);
        }
        return;
      }
      this.lastRunSummary = `✅ Sent Market Close Top 10 (${triggerLabel} @ ${timeTag})`;
      if (chatId) {
        await this._sendMenu(chatId, "✅ *Market Close Top 10 Gainers & Losers* sent to *BULLS* on WhatsApp!");
      }
    } finally {
      this.isPipelineBusy = false;
    }
  }

  async _executeWeeklyPdf({ chatId, triggerLabel }) {
    if (this.isPipelineBusy) {
      if (chatId) {
        await this._tgCall("sendMessage", { chat_id: chatId, text: "⏳ Already running a task. Please wait a few seconds." });
      }
      return;
    }
    this.isPipelineBusy = true;
    if (chatId) {
      await this._tgCall("sendMessage", { chat_id: chatId, text: "📰 Generating *The Weekly Express* Sunday PDF & sending to BULLS...", parse_mode: "Markdown" });
    }
    try {
      const pyExe = this._resolvePythonExecutable();
      const result = await this._runCommand(pyExe, ["main.py", "--weekly"], config.pythonPipelineDir);
      const timeTag = new Date().toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata" });
      if (result.code !== 0) {
        this.lastRunSummary = `❌ Weekly PDF failed (${triggerLabel} @ ${timeTag})`;
        if (chatId) {
          const snippet = (result.stderr || result.stdout || "Unknown error").slice(-500);
          await this._sendMenu(chatId, `❌ Weekly PDF failed:\n\`${snippet}\``);
        }
        return;
      }
      this.lastRunSummary = `✅ Sent Weekly Express PDF (${triggerLabel} @ ${timeTag})`;
      if (chatId) {
        await this._sendMenu(chatId, "✅ *The Weekly Express* PDF has been sent to *BULLS* on WhatsApp!");
      }
    } finally {
      this.isPipelineBusy = false;
    }
  }

  _resolvePythonExecutable() {
    const winVenv = path.join(config.pythonPipelineDir, ".venv", "Scripts", "python.exe");
    const unixVenv = path.join(config.pythonPipelineDir, ".venv", "bin", "python");
    if (fs.existsSync(winVenv)) return winVenv;
    if (fs.existsSync(unixVenv)) return unixVenv;
    return process.platform === "win32" ? "python" : "python3";
  }

  async _executeAndReport({ dryRun, chatId, triggerLabel }) {
    if (this.isPipelineBusy) {
      if (chatId) {
        await this._tgCall("sendMessage", { chat_id: chatId, text: "⏳ Already fetching & processing news. Please wait a few seconds." });
      }
      return;
    }

    this.isPipelineBusy = true;
    if (chatId) {
      await this._tgCall("sendMessage", {
        chat_id: chatId,
        text: dryRun
          ? "🔍 Fetching live NSE, Business Standard, ET & Geopolitics news for preview..."
          : "🚀 Fetching live news & sending one-by-one to BULLS WhatsApp group...",
      });
    }

    try {
      const pyExe = this._resolvePythonExecutable();
      const previewFile = path.join(config.logDir, "telegram_latest_preview.txt");
      const args = ["main.py", "--output", previewFile];
      if (dryRun) args.push("--dry-run");

      const result = await this._runCommand(pyExe, args, config.pythonPipelineDir);
      const timeTag = new Date().toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata" });

      if (result.code !== 0) {
        this.lastRunSummary = `❌ Failed (${triggerLabel} @ ${timeTag})`;
        if (chatId) {
          const snippet = (result.stderr || result.stdout || "Unknown error").slice(-500);
          await this._sendMenu(chatId, `❌ Pipeline failed:\n\`${snippet}\``);
        }
        return;
      }

      const rawText = fs.existsSync(previewFile) ? fs.readFileSync(previewFile, "utf8") : "";
      const storyCount = (rawText.match(/🔗 https?:\/\//g) || []).length;
      this.lastRunSummary = `✅ ${dryRun ? "Previewed" : "Sent"} ${storyCount} stories (${triggerLabel} @ ${timeTag})`;

      if (chatId) {
        if (dryRun && rawText) {
          // Send preview cleanly to Telegram in safe chunks
          const parts = rawText.split("━━━━━━━━━━").map((s) => s.trim()).filter(Boolean);
          for (const part of parts.slice(0, 10)) {
            await this._tgCall("sendMessage", { chat_id: chatId, text: part.slice(0, 3800) });
          }
          await this._sendMenu(chatId, `👀 Preview complete (${storyCount} stories). Ready to send to BULLS?`);
        } else {
          await this._sendMenu(chatId, `✅ Sent *${storyCount} stories* one-by-one to *BULLS* on WhatsApp!`);
        }
      }
    } finally {
      this.isPipelineBusy = false;
    }
  }

  _runCommand(cmd, args, cwd) {
    return new Promise((resolve) => {
      const child = spawn(cmd, args, { cwd, windowsHide: true });
      let stdout = "";
      let stderr = "";
      child.stdout.on("data", (d) => {
        stdout += d.toString();
      });
      child.stderr.on("data", (d) => {
        stderr += d.toString();
      });
      child.on("close", (code) => {
        resolve({ code: code ?? 1, stdout, stderr });
      });
      child.on("error", (err) => {
        resolve({ code: 1, stdout, stderr: err.message });
      });
    });
  }
}

module.exports = { TelegramController };
