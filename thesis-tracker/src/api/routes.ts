/**
 * Express routes for the Thesis Tracker service.
 */
import { Router, Request, Response } from "express";
import { query } from "../db/connection";
import { register } from "../utils/metrics";
import { logger } from "../utils/logger";

export const router = Router();

// ─── Health ──────────────────────────────────────────────────────────────────
router.get("/healthz", (_req: Request, res: Response) => {
  res.json({ status: "ok", service: "thesis-tracker" });
});

// ─── Prometheus metrics ───────────────────────────────────────────────────────
router.get("/metrics", async (_req: Request, res: Response) => {
  res.set("Content-Type", register.contentType);
  res.end(await register.metrics());
});

// ─── Theses ───────────────────────────────────────────────────────────────────
router.get("/theses", async (req: Request, res: Response) => {
  const { ticker, status } = req.query;
  let sql = "SELECT * FROM investment_theses WHERE 1=1";
  const params: unknown[] = [];

  if (ticker) {
    params.push((ticker as string).toUpperCase());
    sql += ` AND ticker = $${params.length}`;
  }
  if (status) {
    params.push(status);
    sql += ` AND status = $${params.length}`;
  }
  sql += " ORDER BY created_at DESC LIMIT 100";

  const rows = await query(sql, params);
  res.json(rows);
});

// ─── Alerts ───────────────────────────────────────────────────────────────────
router.get("/alerts", async (req: Request, res: Response) => {
  const { ticker, min_score, limit = 50 } = req.query;

  let sql = `
    SELECT
      ta.*,
      it.ticker, it.title AS thesis_title,
      s.signal_type, s.headline, s.source, s.signal_date
    FROM thesis_alerts ta
    JOIN investment_theses it ON it.id = ta.thesis_id
    JOIN signals s ON s.id = ta.signal_id
    WHERE 1=1
  `;
  const params: unknown[] = [];

  if (ticker) {
    params.push((ticker as string).toUpperCase());
    sql += ` AND it.ticker = $${params.length}`;
  }
  if (min_score) {
    params.push(Number(min_score));
    sql += ` AND ta.relevance_score >= $${params.length}`;
  }

  params.push(Number(limit));
  sql += ` ORDER BY ta.created_at DESC LIMIT $${params.length}`;

  const rows = await query(sql, params);
  res.json(rows);
});

// ─── Stats ────────────────────────────────────────────────────────────────────
router.get("/stats", async (_req: Request, res: Response) => {
  const [thesesCount, signalsCount, alertsCount, recentAlerts] = await Promise.all([
    query("SELECT COUNT(*) AS count FROM investment_theses WHERE status IN ('active','monitoring')"),
    query("SELECT COUNT(*) AS count FROM signals WHERE created_at > NOW() - INTERVAL '24 hours'"),
    query("SELECT COUNT(*) AS count FROM thesis_alerts WHERE created_at > NOW() - INTERVAL '24 hours'"),
    query(`
      SELECT relevance_score, impact, created_at
      FROM thesis_alerts
      ORDER BY created_at DESC
      LIMIT 5
    `),
  ]);

  res.json({
    activeTheses: Number((thesesCount[0] as Record<string, unknown>).count),
    signalsLast24h: Number((signalsCount[0] as Record<string, unknown>).count),
    alertsLast24h: Number((alertsCount[0] as Record<string, unknown>).count),
    recentAlerts,
  });
});
