"""
Seed script — populates EquityLens with sample investment theses and signals.

Usage:
  python scripts/seed_data.py

Requires DATABASE_URL_SYNC in environment (or .env file).
"""
import os
import sys
import uuid
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), "../backend/.env"))

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend.app.config import get_settings
from backend.app.models.thesis import InvestmentThesis, Signal

settings = get_settings()
engine = create_engine(settings.database_url_sync)


SAMPLE_THESES = [
    {
        "ticker": "NVDA",
        "title": "NVDA — AI Infrastructure Buildout Supercycle",
        "thesis_text": (
            "NVIDIA is the primary beneficiary of the generational shift to AI compute. "
            "Its CUDA ecosystem creates an 8–10 year moat that AMD and custom silicon "
            "will struggle to breach. Data center revenue will compound at 40%+ annually "
            "through 2027 as hyperscalers, sovereign AI programs, and enterprises race to deploy "
            "training and inference capacity."
        ),
        "key_assumptions": [
            "Data center GPU demand sustains >35% CAGR through 2026",
            "CUDA ecosystem lock-in prevents meaningful AMD/custom silicon share loss",
            "Gross margins hold above 70% despite new product transitions",
            "Blackwell ramp is supply-constrained, not demand-constrained",
        ],
        "bull_case": "AI compute demand exceeds projections; NVDA takes 90%+ of training market. Stock 3x in 3 years.",
        "bear_case": "Hyperscalers successfully develop internal chips (TPU, Trainium) cutting NVDA TAM by 40%.",
        "price_target": 185.0,
        "time_horizon": "12-18 months",
        "conviction_score": 8,
        "created_by": "analyst_team",
    },
    {
        "ticker": "MSFT",
        "title": "MSFT — Azure + Copilot AI Monetization",
        "thesis_text": (
            "Microsoft's deep OpenAI partnership and enterprise distribution give it an unmatched "
            "path to monetize AI across 400M+ commercial seats. Azure AI services are driving "
            "incremental cloud workloads while Copilot introduces a $30/user/month pricing tier "
            "that could add $10B+ in ARR at scale."
        ),
        "key_assumptions": [
            "Azure grows 25-30% YoY through FY2026",
            "Copilot M365 attach rate reaches 20% of commercial seats by end of FY2025",
            "OpenAI partnership remains exclusive or near-exclusive for enterprise",
        ],
        "bull_case": "Copilot attach exceeds 30%; Azure takes cloud share from AWS. EPS $18 by FY2027.",
        "bear_case": "Copilot adoption disappoints; Azure growth decelerates below 20%. Multiple compression.",
        "price_target": 480.0,
        "time_horizon": "18-24 months",
        "conviction_score": 7,
        "created_by": "analyst_team",
    },
]


SAMPLE_SIGNALS = [
    {
        "ticker": "NVDA",
        "signal_type": "earnings_beat",
        "headline": "NVIDIA Q4 FY2025: Revenue $39.3B vs $38.2B est (+3%); Data Center $35.6B +93% YoY",
        "body": "NVIDIA crushed Q4 estimates. Data Center revenue of $35.6B grew 93% YoY. "
                "Blackwell demand described as 'insane'. Q1 guidance $43B +/- 2%.",
        "source": "NVDA IR",
    },
    {
        "ticker": "NVDA",
        "signal_type": "guidance_raise",
        "headline": "NVDA raises Q1 FY2026 revenue guide to $43B, above $42.2B consensus",
        "body": "Management commentary on Blackwell: 'We are supply-constrained, not demand-constrained.'",
        "source": "NVDA earnings call",
    },
    {
        "ticker": "NVDA",
        "signal_type": "insider_trade",
        "headline": "NVDA CFO Colette Kress sells 50,000 shares at $131.50 under 10b5-1 plan",
        "body": "Routine sale under pre-established trading plan. No discretionary component.",
        "source": "SEC Form 4",
    },
    {
        "ticker": "MSFT",
        "signal_type": "earnings_beat",
        "headline": "MSFT Q2 FY2025: Azure +31% CC, Copilot seats >100M, EPS $3.23 vs $3.10 est",
        "body": "Azure growth re-accelerated to 31% in constant currency. "
                "Copilot commercial daily active users tripled QoQ.",
        "source": "MSFT IR",
    },
    {
        "ticker": "MSFT",
        "signal_type": "analyst_upgrade",
        "headline": "Goldman Sachs upgrades MSFT to Conviction Buy, PT $520 — 'Copilot hitting inflection'",
        "body": "GS analyst cites enterprise survey data showing Copilot NPS of 72 vs 45 last quarter.",
        "source": "Goldman Sachs Research",
    },
]


def seed():
    with Session(engine) as db:
        # Clear existing seed data
        db.query(Signal).filter(Signal.source.in_(["NVDA IR", "MSFT IR", "SEC Form 4",
                                                    "NVDA earnings call", "Goldman Sachs Research"])).delete()
        db.query(InvestmentThesis).filter(InvestmentThesis.created_by == "analyst_team").delete()
        db.commit()

        # Insert theses
        for t in SAMPLE_THESES:
            thesis = InvestmentThesis(**t)
            db.add(thesis)

        db.flush()
        print(f"[+] Inserted {len(SAMPLE_THESES)} investment theses")

        # Insert signals (triggers CDC pg_notify automatically)
        for s in SAMPLE_SIGNALS:
            signal = Signal(**s)
            db.add(signal)

        db.commit()
        print(f"[+] Inserted {len(SAMPLE_SIGNALS)} signals")
        print("[+] PostgreSQL trigger will fire CDC notifications to Thesis Tracker")
        print("\nSeed complete. Run the API and verify:")
        print("  curl http://localhost:8000/api/v1/theses")
        print("  curl http://localhost:3001/stats")


if __name__ == "__main__":
    seed()
