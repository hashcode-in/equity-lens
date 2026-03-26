"""
Three retrieval strategies for EquityLens:

  1. vector   — pure cosine similarity via pgvector HNSW index
  2. keyword  — PostgreSQL full-text search (tsvector/tsquery) + trigram
  3. hybrid   — RRF-fused combination of vector + keyword ranks

The orchestrator agent selects the strategy per query.
"""
import logging
from dataclasses import dataclass
from typing import Optional

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.rag.embedder import embed_query

settings = get_settings()
logger = logging.getLogger(__name__)


@dataclass
class RetrievedChunk:
    chunk_id: str
    document_id: str
    ticker: str
    content: str
    score: float
    page_number: Optional[int]
    section_header: Optional[str]
    chunk_type: str
    doc_type: str
    fiscal_period: Optional[str]


# ─── Vector Retrieval ─────────────────────────────────────────────────────────
async def vector_search(
    db: AsyncSession,
    query: str,
    top_k: int = settings.top_k_results,
    ticker_filter: Optional[str] = None,
    doc_type_filter: Optional[str] = None,
) -> list[RetrievedChunk]:
    """
    Approximate nearest-neighbor search using the HNSW index.
    Cosine distance → similarity score in [0, 1].
    """
    query_vec = await embed_query(query)

    where_clauses = ["dc.embedding IS NOT NULL"]
    params: dict = {"embedding": str(query_vec), "top_k": top_k}

    if ticker_filter:
        where_clauses.append("d.ticker = :ticker")
        params["ticker"] = ticker_filter.upper()
    if doc_type_filter:
        where_clauses.append("d.doc_type = :doc_type")
        params["doc_type"] = doc_type_filter

    where_sql = " AND ".join(where_clauses)

    sql = text(f"""
        SELECT
            dc.id          AS chunk_id,
            dc.document_id,
            d.ticker,
            dc.content,
            1 - (dc.embedding <=> :embedding::vector) AS score,
            dc.page_number,
            dc.section_header,
            dc.chunk_type,
            d.doc_type,
            d.fiscal_period
        FROM document_chunks dc
        JOIN documents d ON d.id = dc.document_id
        WHERE {where_sql}
        ORDER BY dc.embedding <=> :embedding::vector
        LIMIT :top_k
    """)

    rows = (await db.execute(sql, params)).fetchall()
    return [RetrievedChunk(**dict(r._mapping)) for r in rows]


# ─── Keyword (BM25-style) Retrieval ─────────────────────────────────────────
async def keyword_search(
    db: AsyncSession,
    query: str,
    top_k: int = settings.top_k_results,
    ticker_filter: Optional[str] = None,
    doc_type_filter: Optional[str] = None,
) -> list[RetrievedChunk]:
    """
    PostgreSQL full-text search with ts_rank_cd, falling back to trigram
    similarity for queries that produce no plainto_tsquery tokens.
    """
    where_clauses = ["1=1"]
    params: dict = {"query": query, "top_k": top_k}

    if ticker_filter:
        where_clauses.append("d.ticker = :ticker")
        params["ticker"] = ticker_filter.upper()
    if doc_type_filter:
        where_clauses.append("d.doc_type = :doc_type")
        params["doc_type"] = doc_type_filter

    where_sql = " AND ".join(where_clauses)

    sql = text(f"""
        SELECT
            dc.id          AS chunk_id,
            dc.document_id,
            d.ticker,
            dc.content,
            ts_rank_cd(
                to_tsvector('english', dc.content),
                plainto_tsquery('english', :query)
            ) AS score,
            dc.page_number,
            dc.section_header,
            dc.chunk_type,
            d.doc_type,
            d.fiscal_period
        FROM document_chunks dc
        JOIN documents d ON d.id = dc.document_id
        WHERE {where_sql}
          AND to_tsvector('english', dc.content) @@ plainto_tsquery('english', :query)
        ORDER BY score DESC
        LIMIT :top_k
    """)

    rows = (await db.execute(sql, params)).fetchall()

    # If FTS returns nothing, fall back to trigram similarity
    if not rows:
        logger.debug("FTS returned 0 results; falling back to trigram search")
        rows = await _trigram_search(db, query, top_k, where_sql, params)

    return [RetrievedChunk(**dict(r._mapping)) for r in rows]


async def _trigram_search(db, query, top_k, where_sql, params):
    sql = text(f"""
        SELECT
            dc.id          AS chunk_id,
            dc.document_id,
            d.ticker,
            dc.content,
            similarity(dc.content, :query) AS score,
            dc.page_number,
            dc.section_header,
            dc.chunk_type,
            d.doc_type,
            d.fiscal_period
        FROM document_chunks dc
        JOIN documents d ON d.id = dc.document_id
        WHERE {where_sql}
          AND similarity(dc.content, :query) > 0.1
        ORDER BY score DESC
        LIMIT :top_k
    """)
    return (await db.execute(sql, params)).fetchall()


# ─── Hybrid Retrieval (Reciprocal Rank Fusion) ───────────────────────────────
async def hybrid_search(
    db: AsyncSession,
    query: str,
    top_k: int = settings.top_k_results,
    alpha: float = settings.hybrid_alpha,
    ticker_filter: Optional[str] = None,
    doc_type_filter: Optional[str] = None,
) -> list[RetrievedChunk]:
    """
    Fuses vector and keyword rankings using Reciprocal Rank Fusion (RRF).

    RRF score = alpha / (k + rank_vector) + (1 - alpha) / (k + rank_keyword)
    where k=60 is the RRF damping constant.

    `alpha` controls vector vs keyword weight (default 0.7 = 70% vector).
    """
    k_rrf = 60
    fetch_k = top_k * 3   # over-fetch to get better fusion coverage

    vec_results = await vector_search(db, query, fetch_k, ticker_filter, doc_type_filter)
    kw_results = await keyword_search(db, query, fetch_k, ticker_filter, doc_type_filter)

    # Build rank maps: chunk_id -> rank (1-indexed)
    vec_ranks: dict[str, int] = {r.chunk_id: i + 1 for i, r in enumerate(vec_results)}
    kw_ranks: dict[str, int] = {r.chunk_id: i + 1 for i, r in enumerate(kw_results)}

    all_chunks: dict[str, RetrievedChunk] = {}
    for r in vec_results + kw_results:
        all_chunks[r.chunk_id] = r

    # Compute RRF scores
    rrf_scores: dict[str, float] = {}
    for cid in all_chunks:
        vr = vec_ranks.get(cid, fetch_k + 1)
        kr = kw_ranks.get(cid, fetch_k + 1)
        rrf_scores[cid] = alpha / (k_rrf + vr) + (1 - alpha) / (k_rrf + kr)

    ranked = sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)[:top_k]

    results = []
    for cid, score in ranked:
        chunk = all_chunks[cid]
        chunk.score = score
        results.append(chunk)

    return results


# ─── Unified entry point ──────────────────────────────────────────────────────
async def retrieve(
    db: AsyncSession,
    query: str,
    strategy: str,
    top_k: int = settings.top_k_results,
    ticker_filter: Optional[str] = None,
    doc_type_filter: Optional[str] = None,
) -> list[RetrievedChunk]:
    """Route to the correct retrieval strategy."""
    if strategy == "vector":
        return await vector_search(db, query, top_k, ticker_filter, doc_type_filter)
    elif strategy == "keyword":
        return await keyword_search(db, query, top_k, ticker_filter, doc_type_filter)
    elif strategy == "hybrid":
        return await hybrid_search(db, query, top_k, ticker_filter=ticker_filter, doc_type_filter=doc_type_filter)
    else:
        raise ValueError(f"Unknown retrieval strategy: {strategy!r}")
