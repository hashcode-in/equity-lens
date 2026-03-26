"""
Signal ingestion endpoints.

POST /signals       — ingest a new market signal (SEC filing, insider trade, etc.)
GET  /signals       — list signals with filters
"""
import uuid
import logging
from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.connection import get_db
from app.models.thesis import Signal

logger = logging.getLogger(__name__)
router = APIRouter()


class SignalCreate(BaseModel):
    ticker: str
    signal_type: str
    headline: str
    body: Optional[str] = None
    source: Optional[str] = None
    raw_data: dict = {}


@router.post("", status_code=201)
async def ingest_signal(body: SignalCreate, db: AsyncSession = Depends(get_db)):
    """
    Ingest a new signal. The PostgreSQL trigger (trg_signal_inserted)
    fires pg_notify → the Thesis Tracker picks it up via CDC within milliseconds.
    """
    signal = Signal(
        ticker=body.ticker.upper(),
        signal_type=body.signal_type,
        headline=body.headline,
        body=body.body,
        source=body.source,
        raw_data=body.raw_data,
    )
    db.add(signal)
    await db.flush()
    logger.info("Signal ingested: %s for %s", body.signal_type, body.ticker)
    return {"signal_id": str(signal.id), "status": "ingested"}


@router.get("")
async def list_signals(
    ticker: Optional[str] = None,
    signal_type: Optional[str] = None,
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
):
    q = select(Signal).order_by(Signal.created_at.desc()).limit(limit)
    if ticker:
        q = q.where(Signal.ticker == ticker.upper())
    if signal_type:
        q = q.where(Signal.signal_type == signal_type)
    result = await db.execute(q)
    signals = result.scalars().all()
    return [
        {
            "id": str(s.id),
            "ticker": s.ticker,
            "signal_type": s.signal_type,
            "headline": s.headline,
            "source": s.source,
            "signal_date": s.signal_date.isoformat(),
        }
        for s in signals
    ]
