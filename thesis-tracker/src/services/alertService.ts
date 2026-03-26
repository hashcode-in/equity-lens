/**
 * Alert dispatch service.
 *
 * Currently logs structured alerts and marks them as notified in DB.
 * In production, extend dispatchChannel to push to:
 *   - Slack webhook
 *   - Email (SendGrid / SES)
 *   - WebSocket push to dashboard
 */
import { query } from "../db/connection";
import { ThesisAlert } from "../models/signal";
import { InvestmentThesis } from "../models/thesis";
import { logger } from "../utils/logger";
import { metrics } from "../utils/metrics";

class AlertService {
  async dispatch(
    alert: ThesisAlert,
    thesis: InvestmentThesis,
    signal: Record<string, unknown>
  ): Promise<void> {
    const severity = this._severity(alert.relevanceScore, alert.impact);

    logger.info("THESIS ALERT FIRED", {
      severity,
      ticker: thesis.ticker,
      thesisTitle: thesis.title,
      signalType: signal.signal_type,
      headline: signal.headline,
      relevanceScore: alert.relevanceScore,
      impact: alert.impact,
      explanation: alert.explanation,
    });

    metrics.alertsByImpact.inc({ impact: alert.impact });

    // Mark as notified
    await query(
      `UPDATE thesis_alerts SET notified_at = NOW()
       WHERE thesis_id = $1 AND signal_id = $2`,
      [alert.thesisId, alert.signalId]
    );

    // If impact is "invalidating", flag thesis for review
    if (alert.impact === "invalidating") {
      await query(
        `UPDATE investment_theses SET status = 'monitoring' WHERE id = $1 AND status = 'active'`,
        [alert.thesisId]
      );
      logger.warn("Thesis moved to 'monitoring' due to invalidating signal", {
        thesisId: alert.thesisId,
        ticker: thesis.ticker,
      });
    }
  }

  private _severity(score: number, impact: string): "LOW" | "MEDIUM" | "HIGH" | "CRITICAL" {
    if (impact === "invalidating") return "CRITICAL";
    if (score >= 0.85) return "HIGH";
    if (score >= 0.70) return "MEDIUM";
    return "LOW";
  }
}

export const alertService = new AlertService();
