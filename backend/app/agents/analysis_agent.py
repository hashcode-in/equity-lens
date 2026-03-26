"""
Analysis Agent — synthesizes retrieved chunks into a grounded answer.
"""
import logging
from typing import Optional

from app.config import get_settings
from app.llm.client import llm_chat
from app.rag.retriever import RetrievedChunk

settings = get_settings()
logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = """You are EquityLens, an institutional-grade financial research AI.

RULES:
1. Only make claims that are directly supported by the provided context passages.
2. Cite every factual claim with [Source N] notation.
3. If context is insufficient, say so explicitly.
4. Present numbers precisely — include units, timeframes, and YoY comparisons where available.
5. Flag any material risks or contradictions in the data.
6. Do not speculate about future performance.

Format your response as:
## Answer
<grounded answer with inline [Source N] citations>

## Key Data Points
- <bullet list of the most important quantitative facts>

## Sources Used
<numbered list matching your citations>
"""


def _build_context(chunks: list[RetrievedChunk]) -> str:
    parts = []
    for i, c in enumerate(chunks, start=1):
        meta = f"{c.ticker} | {c.doc_type} | {c.fiscal_period or 'N/A'}"
        if c.section_header:
            meta += f" | {c.section_header}"
        if c.page_number:
            meta += f" | Page {c.page_number}"
        parts.append(f"[Source {i}] ({meta})\n{c.content}")
    return "\n\n".join(parts)


async def synthesize_answer(
    query: str,
    chunks: list[RetrievedChunk],
) -> tuple[str, dict]:
    context = _build_context(chunks)
    total_chars = sum(len(c.content) for c in chunks)
    use_strong = total_chars > 8_000

    answer, token_usage = await llm_chat(
        messages=[
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": f"Research Query: {query}\n\nContext Passages:\n{context}"},
        ],
        use_strong=use_strong,
        temperature=0.1,
        max_tokens=1500,
    )
    return answer, token_usage
