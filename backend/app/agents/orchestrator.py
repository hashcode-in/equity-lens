"""
LLM-orchestrated query router — selects vector / keyword / hybrid per query.
"""
import json
import logging
from typing import Optional

from app.config import get_settings
from app.llm.client import llm_chat

settings = get_settings()
logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """You are EquityLens, a financial research AI assistant.
Your job is to classify incoming research queries and select the optimal retrieval strategy.

Retrieval strategies:
- "vector"  : Best for open-ended semantic questions, thesis analysis, risk factors, qualitative topics
- "keyword" : Best for precise fact lookups — specific numbers, dates, names, or exact financial metrics
- "hybrid"  : Best when the query mixes conceptual reasoning with specific data points

Respond ONLY with valid JSON in this exact schema:
{
  "strategy": "vector" | "keyword" | "hybrid",
  "reasoning": "<one sentence explaining why>",
  "extracted_ticker": "<ticker if mentioned, else null>",
  "extracted_doc_type": "sec_10k" | "sec_10q" | "earnings_transcript" | null
}
"""


async def orchestrate_query(
    query: str,
    ticker_hint: Optional[str] = None,
    doc_type_hint: Optional[str] = None,
    force_strategy: Optional[str] = None,
) -> tuple[str, str]:
    if force_strategy:
        return force_strategy, "strategy forced by caller"

    user_message = f"Query: {query}"
    if ticker_hint:
        user_message += f"\nTicker context: {ticker_hint}"
    if doc_type_hint:
        user_message += f"\nDocument type context: {doc_type_hint}"

    try:
        content, _ = await llm_chat(
            messages=[
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": user_message},
            ],
            json_mode=True,
            max_tokens=200,
        )
        parsed = json.loads(content)
        strategy = parsed.get("strategy", "hybrid")
        if strategy not in ("vector", "keyword", "hybrid"):
            logger.warning("LLM returned invalid strategy %r; defaulting to hybrid", strategy)
            strategy = "hybrid"
        return strategy, parsed.get("reasoning", "")

    except Exception as e:
        logger.error("Orchestrator LLM call failed: %s — defaulting to hybrid", e)
        return "hybrid", f"fallback due to error: {e}"
