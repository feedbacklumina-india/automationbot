const crypto = require("crypto");
const express = require("express");
const config = require("./config");

function safeCompareSecret(provided, expected) {
  if (!provided || !expected) return false;
  const a = Buffer.from(provided, "utf8");
  const b = Buffer.from(expected, "utf8");
  if (a.length !== b.length) return false;
  return crypto.timingSafeEqual(a, b);
}

function requireBearerAuth(req, res, next) {
  if (!config.apiSecret) {
    return res.status(500).json({ ok: false, error: "Server API_SECRET is not configured." });
  }
  const authHeader = req.headers.authorization || "";
  const token = authHeader.startsWith("Bearer ") ? authHeader.slice(7).trim() : "";
  if (!safeCompareSecret(token, config.apiSecret)) {
    return res.status(401).json({ ok: false, error: "Unauthorized" });
  }
  return next();
}

function createServer(whatsappManager) {
  const app = express();
  app.use(express.json({ limit: "15mb" }));

  const startedAt = Date.now();

  app.get("/health", (req, res) => {
    const connected = whatsappManager.isConnected;
    const strict = req.query.strict === "1";
    const status = strict && !connected ? 503 : 200;

    res.status(status).json({
      ok: connected,
      connected,
      user: whatsappManager.user ? { id: whatsappManager.user.id, name: whatsappManager.user.name } : null,
      uptimeSeconds: Math.floor((Date.now() - startedAt) / 1000),
    });
  });

  app.get("/api/groups", requireBearerAuth, async (req, res) => {
    try {
      const groups = await whatsappManager.listGroups();
      res.json({ ok: true, groups });
    } catch (err) {
      res.status(503).json({ ok: false, error: err.message });
    }
  });

  app.post("/api/send-report", requireBearerAuth, async (req, res) => {
    const { groupId, message, messages, reportDate } = req.body || {};
    const targetGroup = groupId || config.allowedGroupId;

    if (!targetGroup || (!message && (!Array.isArray(messages) || messages.length === 0))) {
      return res.status(400).json({
        ok: false,
        error: "Request body must include groupId (or ALLOWED_GROUP_ID) and message or messages[].",
      });
    }

    try {
      const result = Array.isArray(messages) && messages.length > 0
        ? await whatsappManager.sendGroupMessages(targetGroup, messages, reportDate || "")
        : await whatsappManager.sendGroupMessage(targetGroup, message, reportDate || "");
      return res.json({
        ok: true,
        groupId: targetGroup,
        reportDate: reportDate || null,
        ...result,
      });
    } catch (err) {
      const status = err.message.includes("not connected") ? 503 : 400;
      return res.status(status).json({ ok: false, error: err.message });
    }
  });

  app.post("/api/send-pdf", requireBearerAuth, async (req, res) => {
    const { groupId, pdfBase64, fileName, caption, reportDate } = req.body || {};
    const targetGroup = groupId || config.allowedGroupId;

    if (!targetGroup || !pdfBase64) {
      return res.status(400).json({
        ok: false,
        error: "Request body must include groupId (or ALLOWED_GROUP_ID) and pdfBase64.",
      });
    }

    try {
      const pdfBuffer = Buffer.from(pdfBase64, "base64");
      const result = await whatsappManager.sendGroupPdf(
        targetGroup,
        pdfBuffer,
        fileName || "The_Weekly_Express.pdf",
        caption || "",
        reportDate || ""
      );
      return res.json({
        ok: true,
        groupId: targetGroup,
        reportDate: reportDate || null,
        ...result,
      });
    } catch (err) {
      const status = err.message.includes("not connected") ? 503 : 400;
      return res.status(status).json({ ok: false, error: err.message });
    }
  });

  return app;
}

module.exports = { createServer, requireBearerAuth };
