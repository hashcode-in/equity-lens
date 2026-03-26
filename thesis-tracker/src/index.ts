/**
 * EquityLens Thesis Tracker
 *
 * Entry point — wires together:
 *   - Express API server
 *   - CDC service (PostgreSQL LISTEN/NOTIFY)
 *   - Signal processor
 */
import express from "express";
import { config } from "./config";
import { pool } from "./db/connection";
import { router } from "./api/routes";
import { CdcService } from "./services/cdcService";
import { processSignal } from "./services/signalProcessor";
import { logger } from "./utils/logger";

async function main() {
  // ── Verify DB connectivity ───────────────────────────────────────────────
  await pool.query("SELECT 1");
  logger.info("Database connection verified");

  // ── Express app ──────────────────────────────────────────────────────────
  const app = express();
  app.use(express.json());
  app.use(router);

  const server = app.listen(config.PORT, () => {
    logger.info(`Thesis Tracker listening on port ${config.PORT}`);
  });

  // ── CDC service ──────────────────────────────────────────────────────────
  const cdc = new CdcService(processSignal);
  await cdc.start();

  // ── Graceful shutdown ────────────────────────────────────────────────────
  const shutdown = async (signal: string) => {
    logger.info(`Received ${signal}, shutting down...`);
    cdc.stop();
    server.close(() => {
      pool.end().then(() => {
        logger.info("Thesis Tracker stopped cleanly");
        process.exit(0);
      });
    });
  };

  process.on("SIGTERM", () => shutdown("SIGTERM"));
  process.on("SIGINT", () => shutdown("SIGINT"));
}

main().catch((err) => {
  logger.error("Fatal startup error", { err });
  process.exit(1);
});
