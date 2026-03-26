/**
 * Signal Processor — scores incoming signals against all active investment
 * theses for the same ticker using an LLM relevance evaluation.
 *
 * Scoring rubric (returned by LLM):
 *   relevance_score  [0.0, 1.0]  — how directly this signal affects the thesis
 *   impact           bullish | bearish | neutral | invalidating
 *   explanation      one-sentence rationale
 *
 * Any alert above ALERT_RELEVANCE_THRESHOLD is persisted and forwarded.
 */
import { config } from "../config";
import { query } from "../db/connection";
import { llmChat } from "../llm/client";
import { AlertImpact, SignalNotification, ThesisAlert } from "../models/signal";
import { InvestmentThesis, rowToThesis } from "../models/thesis";
import { alertService } from "./alertService";
import { logger } from "../utils/logger";
import { metrics } from "../utils/metrics";

const SCORING_PROMPT = `You are an equity analyst scoring the relevance of a market signal to an investment thesis.

Respond ONLY with JSON matching this exact schema:
{
  "relevance_score": <float 0.0–1.0>,
  "impact": "bullish" | "bearish" | "neutral" | "invalidating",
  "explanation": "<one concise sentence>"
}

Scoring guide:
- 0.9–1.0: signal directly confirms or invalidates a key assumption
- 0.7–0.9: signal materially changes the thesis risk/reward
- 0.5–0.7: signal is relevant but not thesis-altering
- 0.0–0.5: signal is only loosely connected`;

export async function processSignal(notification: SignalNotification): Promise<void> {
  const startTime = Date.now();

  // Fetch all active theses for this ticker
  const theses = await getActiveTheses(notification.ticker);
  if (theses.length === 0) {
    logger.debug("No active theses for ticker", { ticker: notification.ticker });
    return;
  }

  // Fetch full signal from DB
  const signals = await query<Record<string, unknown>>(
    "SELECT * FROM signals WHERE id = $1",
    [notification.id]
  );
  if (!signals.length) return;
  const signal = signals[0];

  // Score signal against each thesis concurrently
  const scoringPromises = theses.map((thesis) => scoreSignalAgainstThesis(thesis, signal, notification));
  const results = await Promise.allSettled(scoringPromises);

  let alertsFired = 0;
  for (const result of results) {
    if (result.status === "fulfilled" && result.value) {
      alertsFired++;
    }
  }

  const latencyMs = Date.now() - startTime;
  metrics.signalProcessingLatency.observe(latencyMs / 1000);
  metrics.alertsFired.inc(alertsFired);

  logger.info("Signal processed", {
    signalId: notification.id,
    ticker: notification.ticker,
    thesesChecked: theses.length,
    alertsFired,
    latencyMs,
  });
}

async function scoreSignalAgainstThesis(
  thesis: InvestmentThesis,
  signal: Record<string, unknown>,
  notification: SignalNotification
): Promise<ThesisAlert | null> {
  const userMessage = buildScoringPrompt(thesis, signal);

  try {
    const content = await llmChat(
      [
        { role: "system", content: SCORING_PROMPT },
        { role: "user", content: userMessage },
      ],
      { jsonMode: true, maxTokens: 150 }
    );
    const parsed = JSON.parse(content) as {
      relevance_score: number;
      impact: AlertImpact;
      explanation: string;
    };

    const relevanceScore = Math.min(1, Math.max(0, parsed.relevance_score ?? 0));

    if (relevanceScore < config.ALERT_RELEVANCE_THRESHOLD) {
      return null;
    }

    // Persist alert
    const alert: ThesisAlert = {
      thesisId: thesis.id,
      signalId: notification.id,
      relevanceScore,
      impact: parsed.impact ?? "neutral",
      explanation: parsed.explanation ?? "",
    };

    await persistAlert(alert);
    await alertService.dispatch(alert, thesis, signal);

    return alert;
  } catch (err) {
    logger.error("Scoring LLM call failed", { thesisId: thesis.id, err });
    return null;
  }
}

function buildScoringPrompt(thesis: InvestmentThesis, signal: Record<string, unknown>): string {
  return `INVESTMENT THESIS:
Title: ${thesis.title}
Ticker: ${thesis.ticker}
Thesis: ${thesis.thesisText}
Key Assumptions: ${thesis.keyAssumptions.join("; ")}
Time Horizon: ${thesis.timeHorizon ?? "N/A"}

INCOMING SIGNAL:
Type: ${signal.signal_type}
Headline: ${signal.headline}
Body: ${signal.body ?? "(no additional detail)"}
Source: ${signal.source ?? "unknown"}`;
}

async function getActiveTheses(ticker: string): Promise<InvestmentThesis[]> {
  const rows = await query<Record<string, unknown>>(
    `SELECT * FROM investment_theses
     WHERE ticker = $1 AND status IN ('active', 'monitoring')`,
    [ticker.toUpperCase()]
  );
  return rows.map(rowToThesis);
}

async function persistAlert(alert: ThesisAlert): Promise<void> {
  await query(
    `INSERT INTO thesis_alerts (thesis_id, signal_id, relevance_score, impact, explanation)
     VALUES ($1, $2, $3, $4, $5)`,
    [alert.thesisId, alert.signalId, alert.relevanceScore, alert.impact, alert.explanation]
  );
}
