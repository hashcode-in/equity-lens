"""
Investment thesis CRUD endpoints.

POST   /theses          — create thesis
GET    /theses          — list (filter by ticker, status)
GET    /theses/{id}     — detail with alerts
PATCH  /theses/{id}     — update status/conviction/text
DELETE /theses/{id}     — soft delete (sets status=invalidated)
GET    /theses/{id}/alerts — alerts triggered for this thesis
"""
import uuid
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.connection import get_db
from app.models.thesis import InvestmentThesis, ThesisAlert, Signal

logger = logging.getLogger(__name__)
router = APIRouter()


class ThesisCreate(BaseModel):
    ticker: str
    title: str
    thesis_text: str
    key_assumptions: list[str] = Field(default_factory=list)
    bear_case: Optional[str] = None
    bull_case: Optional[str] = None
    price_target: Optional[float] = None
    time_horizon: Optional[str] = None
    conviction_score: Optional[int] = Field(None, ge=1, le=10)
    created_by: Optional[str] = None


class ThesisUpdate(BaseModel):
    title: Optional[str] = None
    thesis_text: Optional[str] = None
    key_assumptions: Optional[list[str]] = None
    bear_case: Optional[str] = None
    bull_case: Optional[str] = None
    price_target: Optional[float] = None
    time_horizon: Optional[str] = None
    status: Optional[str] = None
    conviction_score: Optional[int] = Field(None, ge=1, le=10)


class ThesisOut(BaseModel):
    id: str
    ticker: str
    title: str
    thesis_text: str
    key_assumptions: list
    bear_case: Optional[str]
    bull_case: Optional[str]
    price_target: Optional[float]
    time_horizon: Optional[str]
    status: str
    conviction_score: Optional[int]
    created_by: Optional[str]
    created_at: str
    updated_at: str


@router.post("", response_model=ThesisOut, status_code=201)
async def create_thesis(body: ThesisCreate, db: AsyncSession = Depends(get_db)):
    thesis = InvestmentThesis(**body.model_dump())
    db.add(thesis)
    await db.flush()
    return _thesis_out(thesis)


@router.get("", response_model=list[ThesisOut])
async def list_theses(
    ticker: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
):
    q = select(InvestmentThesis).order_by(InvestmentThesis.created_at.desc()).limit(limit)
    if ticker:
        q = q.where(InvestmentThesis.ticker == ticker.upper())
    if status:
        q = q.where(InvestmentThesis.status == status)
    result = await db.execute(q)
    return [_thesis_out(t) for t in result.scalars().all()]


@router.get("/{thesis_id}", response_model=ThesisOut)
async def get_thesis(thesis_id: str, db: AsyncSession = Depends(get_db)):
    thesis = await db.get(InvestmentThesis, uuid.UUID(thesis_id))
    if not thesis:
        raise HTTPException(404, "Thesis not found")
    return _thesis_out(thesis)


@router.patch("/{thesis_id}", response_model=ThesisOut)
async def update_thesis(thesis_id: str, body: ThesisUpdate, db: AsyncSession = Depends(get_db)):
    thesis = await db.get(InvestmentThesis, uuid.UUID(thesis_id))
    if not thesis:
        raise HTTPException(404, "Thesis not found")
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(thesis, field, value)
    return _thesis_out(thesis)


@router.delete("/{thesis_id}", status_code=204)
async def delete_thesis(thesis_id: str, db: AsyncSession = Depends(get_db)):
    thesis = await db.get(InvestmentThesis, uuid.UUID(thesis_id))
    if not thesis:
        raise HTTPException(404, "Thesis not found")
    thesis.status = "invalidated"   # soft delete


@router.get("/{thesis_id}/alerts")
async def get_thesis_alerts(thesis_id: str, limit: int = 20, db: AsyncSession = Depends(get_db)):
    q = (
        select(ThesisAlert, Signal)
        .join(Signal, ThesisAlert.signal_id == Signal.id)
        .where(ThesisAlert.thesis_id == uuid.UUID(thesis_id))
        .order_by(ThesisAlert.created_at.desc())
        .limit(limit)
    )
    rows = (await db.execute(q)).all()
    return [
        {
            "alert_id": str(alert.id),
            "relevance_score": float(alert.relevance_score),
            "impact": alert.impact,
            "explanation": alert.explanation,
            "created_at": alert.created_at.isoformat(),
            "signal": {
                "id": str(signal.id),
                "signal_type": signal.signal_type,
                "headline": signal.headline,
                "source": signal.source,
                "signal_date": signal.signal_date.isoformat(),
            },
        }
        for alert, signal in rows
    ]


def _thesis_out(t: InvestmentThesis) -> ThesisOut:
    return ThesisOut(
        id=str(t.id),
        ticker=t.ticker,
        title=t.title,
        thesis_text=t.thesis_text,
        key_assumptions=t.key_assumptions or [],
        bear_case=t.bear_case,
        bull_case=t.bull_case,
        price_target=float(t.price_target) if t.price_target else None,
        time_horizon=t.time_horizon,
        status=t.status,
        conviction_score=t.conviction_score,
        created_by=t.created_by,
        created_at=t.created_at.isoformat(),
        updated_at=t.updated_at.isoformat(),
    )
