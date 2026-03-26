"""
Research query endpoints.

POST /research/query       — single-turn RAG query
POST /research/deep-query  — multi-hop agent query (slower, more thorough)
GET  /research/sessions    — query history
"""
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.connection import get_db
from app.main import RAG_QUERY_COUNT
from app.models.thesis import ResearchSession
from app.rag.pipeline import RAGResponse, run_rag_pipeline

logger = logging.getLogger(__name__)
router = APIRouter()


class QueryRequest(BaseModel):
    query: str
    ticker: Optional[str] = None
    doc_type: Optional[str] = None
    force_strategy: Optional[str] = None   # "vector" | "keyword" | "hybrid"


class QueryResponse(BaseModel):
    answer: str
    strategy_used: str
    sources: list[dict]
    latency_ms: int
    token_usage: dict
    session_id: str


@router.post("/query", response_model=QueryResponse)
async def research_query(req: QueryRequest, db: AsyncSession = Depends(get_db)):
    """
    Standard RAG query — returns in < 3s for most queries.
    The orchestrator agent selects the retrieval strategy automatically.
    """
    if not req.query.strip():
        raise HTTPException(400, "Query cannot be empty")

    result: RAGResponse = await run_rag_pipeline(
        db,
        query=req.query,
        ticker=req.ticker,
        doc_type=req.doc_type,
        force_strategy=req.force_strategy,
    )

    RAG_QUERY_COUNT.labels(strategy=result.strategy_used).inc()

    return QueryResponse(
        answer=result.answer,
        strategy_used=result.strategy_used,
        sources=result.sources,
        latency_ms=result.latency_ms,
        token_usage=result.token_usage,
        session_id=result.session_id,
    )


@router.post("/deep-query", response_model=QueryResponse)
async def deep_research_query(req: QueryRequest, db: AsyncSession = Depends(get_db)):
    """
    Multi-hop research query using the tool-calling LangChain agent.
    Performs iterative retrieval for complex, multi-part questions.
    Typically 5-15s response time.
    """
    from app.agents.retrieval_agent import run_retrieval_agent

    if not req.query.strip():
        raise HTTPException(400, "Query cannot be empty")

    import time
    t0 = time.perf_counter()
    answer = await run_retrieval_agent(db, req.query, ticker=req.ticker)
    latency_ms = int((time.perf_counter() - t0) * 1000)

    RAG_QUERY_COUNT.labels(strategy="agent").inc()

    return QueryResponse(
        answer=answer,
        strategy_used="agent",
        sources=[],
        latency_ms=latency_ms,
        token_usage={},
        session_id="",
    )


@router.get("/sessions")
async def list_sessions(
    ticker: Optional[str] = None,
    limit: int = 20,
    db: AsyncSession = Depends(get_db),
):
    q = select(ResearchSession).order_by(ResearchSession.created_at.desc()).limit(limit)
    if ticker:
        q = q.where(ResearchSession.ticker == ticker.upper())
    result = await db.execute(q)
    sessions = result.scalars().all()
    return [
        {
            "id": str(s.id),
            "ticker": s.ticker,
            "query": s.query,
            "strategy": s.retrieval_strategy,
            "latency_ms": s.latency_ms,
            "created_at": s.created_at.isoformat(),
        }
        for s in sessions
    ]
