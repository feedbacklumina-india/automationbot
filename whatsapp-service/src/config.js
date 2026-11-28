const path = require("path");
const dotenv = require("dotenv");

dotenv.config({ path: path.resolve(__dirname, "../.env") });
dotenv.config({ path: path.resolve(__dirname, "../../.env") });

module.exports = {
  port: parseInt(process.env.PORT || "3000", 10),
  host: process.env.HOST || "0.0.0.0",
  apiSecret: process.env.API_SECRET || process.env.WHATSAPP_API_SECRET || "",
  allowedGroupId: process.env.ALLOWED_GROUP_ID || process.env.WHATSAPP_TARGET_GROUP_ID || "",
  authDir: path.resolve(__dirname, "..", process.env.AUTH_DIR || "auth_info"),
  logDir: path.resolve(__dirname, "..", process.env.LOG_DIR || "logs"),
  logLevel: process.env.LOG_LEVEL || "info",
  maxChunkLength: 3800,
  messageIntervalMs: parseInt(process.env.MESSAGE_INTERVAL_MS || "4000", 10),
  telegramBotToken: process.env.TELEGRAM_BOT_TOKEN || "",
  telegramChatId: process.env.TELEGRAM_CHAT_ID || "",
  autoScheduleEnabled: (process.env.AUTO_SCHEDULE_ENABLED || "false").trim().toLowerCase() === "true",
  pythonPipelineDir: path.resolve(__dirname, "../../python-pipeline"),
};
