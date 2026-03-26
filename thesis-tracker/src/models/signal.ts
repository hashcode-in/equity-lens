export type SignalType =
  | "sec_filing"
  | "insider_trade"
  | "earnings_beat"
  | "earnings_miss"
  | "guidance_raise"
  | "guidance_cut"
  | "analyst_upgrade"
  | "analyst_downgrade"
  | "news_event"
  | "price_alert";

export interface Signal {
  id: string;
  ticker: string;
  signalType: SignalType;
  headline: string;
  body: string | null;
  source: string | null;
  signalDate: Date;
  rawData: Record<string, unknown>;
  createdAt: Date;
}

/** Payload delivered via pg_notify on the 'new_signal' channel */
export interface SignalNotification {
  id: string;
  ticker: string;
  signal_type: SignalType;
  headline: string;
  created_at: string;
}

export type AlertImpact = "bullish" | "bearish" | "neutral" | "invalidating";

export interface ThesisAlert {
  thesisId: string;
  signalId: string;
  relevanceScore: number;
  impact: AlertImpact;
  explanation: string;
}
