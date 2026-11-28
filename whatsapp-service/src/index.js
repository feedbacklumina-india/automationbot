const config = require("./config");
const { WhatsAppManager } = require("./whatsapp");
const { createServer } = require("./server");
const { TelegramController } = require("./telegram");

async function main() {
  const args = new Set(process.argv.slice(2));
  const isSetup = args.has("--setup");
  const isListGroups = args.has("--list-groups");

  const manager = new WhatsAppManager();
  await manager.connect();

  if (isSetup || isListGroups) {
    console.log("Waiting for WhatsApp connection (scan QR if prompted)...");
    await manager.waitForConnection(180000);
    const groups = await manager.listGroups();
    console.log("\nConnected! Your WhatsApp groups:\n");
    if (groups.length === 0) {
      console.log("  (No groups found on this account)");
    } else {
      for (const g of groups) {
        console.log(`  - ${g.subject} (${g.size} members) => ${g.id}`);
      }
    }
    console.log("\nCopy the target group's @g.us ID into WHATSAPP_TARGET_GROUP_ID / ALLOWED_GROUP_ID.");
    if (isListGroups) {
      await manager.shutdown();
      process.exit(0);
    }
  }

  const app = createServer(manager);
  const server = app.listen(config.port, config.host, () => {
    console.log(`StockPulse WhatsApp API listening on http://${config.host}:${config.port}`);
  });

  const telegram = new TelegramController(manager);
  telegram.start();

  const gracefulExit = async () => {
    console.log("\nShutting down StockPulse WhatsApp service...");
    telegram.stop();
    server.close();
    await manager.shutdown();
    process.exit(0);
  };

  process.on("SIGINT", gracefulExit);
  process.on("SIGTERM", gracefulExit);
}

main().catch((err) => {
  console.error("Fatal startup error:", err);
  process.exit(1);
});
