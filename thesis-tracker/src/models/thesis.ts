export type ThesisStatus = "active" | "monitoring" | "invalidated" | "realized";

export interface InvestmentThesis {
  id: string;
  ticker: string;
  title: string;
  thesisText: string;
  keyAssumptions: string[];
  bearCase: string | null;
  bullCase: string | null;
  priceTarget: number | null;
  timeHorizon: string | null;
  status: ThesisStatus;
  convictionScore: number | null;
  createdBy: string | null;
  createdAt: Date;
  updatedAt: Date;
}

export function rowToThesis(row: Record<string, unknown>): InvestmentThesis {
  return {
    id: row.id as string,
    ticker: row.ticker as string,
    title: row.title as string,
    thesisText: row.thesis_text as string,
    keyAssumptions: (row.key_assumptions as string[]) ?? [],
    bearCase: (row.bear_case as string) ?? null,
    bullCase: (row.bull_case as string) ?? null,
    priceTarget: row.price_target ? Number(row.price_target) : null,
    timeHorizon: (row.time_horizon as string) ?? null,
    status: row.status as ThesisStatus,
    convictionScore: row.conviction_score ? Number(row.conviction_score) : null,
    createdBy: (row.created_by as string) ?? null,
    createdAt: new Date(row.created_at as string),
    updatedAt: new Date(row.updated_at as string),
  };
}
