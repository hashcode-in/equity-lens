"""
End-to-end RAG pipeline.

Flow:
  1. Orchestrator agent classifies the query and selects a retrieval strategy
  2. Retriever fetches relevant chunks
  3. Analysis agent synthesizes a grounded answer with source citations
  4. Session is persisted to the DB for audit / analytics
"""
import logging
import time
import uuid
from dataclasses import dataclass
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.thesis import ResearchSession
from app.rag.retriever import RetrievedChunk, retrieve

settings = get_settings()
logger = logging.getLogger(__name__)


@dataclass
class RAGResponse:
    answer: str
    strategy_used: str
    sources: list[dict]
    latency_ms: int
    token_usage: dict
    session_id: str


async def run_rag_pipeline(
    db: AsyncSession,
    query: str,
    ticker: Optional[str] = None,
    doc_type: Optional[str] = None,
    force_strategy: Optional[str] = None,
) -> RAGResponse:
    """
    Run the full RAG pipeline for a research query.

    Parameters
    ----------
    force_strategy : override agent strategy selection (for testing / debugging)
    """
    from app.agents.orchestrator import orchestrate_query

    t0 = time.perf_counter()

    # Step 1: Agent classifies query → picks strategy
    strategy, agent_reasoning = await orchestrate_query(query, ticker, doc_type, force_strategy)
    logger.info("Query strategy=%s reasoning=%s", strategy, agent_reasoning)

    # Step 2: Retrieve chunks
    chunks: list[RetrievedChunk] = await retrieve(
        db,
        query,
        strategy=strategy,
        ticker_filter=ticker,
        doc_type_filter=doc_type,
    )

    if not chunks:
        return RAGResponse(
            answer="No relevant documents found in the knowledge base for this query.",
            strategy_used=strategy,
            sources=[],
            latency_ms=int((time.perf_counter() - t0) * 1000),
            token_usage={},
            session_id=str(uuid.uuid4()),
        )

    # Step 3: Synthesize answer
    from app.agents.analysis_agent import synthesize_answer
    answer, token_usage = await synthesize_answer(query, chunks)

    latency_ms = int((time.perf_counter() - t0) * 1000)

    sources = [
        {
            "chunk_id": c.chunk_id,
            "document_id": c.document_id,
            "ticker": c.ticker,
            "doc_type": c.doc_type,
            "fiscal_period": c.fiscal_period,
            "section": c.section_header,
            "page": c.page_number,
            "score": round(c.score, 4),
        }
        for c in chunks
    ]

    # Step 4: Persist session
    session = ResearchSession(
        ticker=ticker,
        query=query,
        retrieval_strategy=strategy,
        response=answer,
        sources=sources,
        latency_ms=latency_ms,
        token_usage=token_usage,
    )
    db.add(session)
    await db.flush()
    session_id = str(session.id)

    return RAGResponse(
        answer=answer,
        strategy_used=strategy,
        sources=sources,
        latency_ms=latency_ms,
        token_usage=token_usage,
        session_id=session_id,
    )
