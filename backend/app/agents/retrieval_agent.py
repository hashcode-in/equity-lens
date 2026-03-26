"""
Retrieval Agent — LangChain tool-using agent that can call
multiple retrieval strategies and decide whether results are
sufficient or require a follow-up query.

Used for multi-hop research questions that require iterative retrieval,
e.g.: "Compare NVDA's gross margins in Q3 2024 with their 5-year average."
"""
import logging
from typing import Optional

from langchain.agents import AgentExecutor, create_tool_calling_agent
from langchain.tools import tool
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_openai import ChatOpenAI

from app.config import get_settings

settings = get_settings()
logger = logging.getLogger(__name__)


def build_retrieval_tools(db_session):
    """
    Build LangChain tools bound to a specific DB session.
    Importing inline to avoid circular deps.
    """
    from app.rag.retriever import retrieve

    @tool
    async def vector_retrieve(query: str, ticker: Optional[str] = None) -> str:
        """Semantic search over financial documents. Best for open-ended qualitative questions."""
        chunks = await retrieve(db_session, query, "vector", ticker_filter=ticker)
        return _format_chunks(chunks)

    @tool
    async def keyword_retrieve(query: str, ticker: Optional[str] = None) -> str:
        """Keyword/fact lookup in financial documents. Best for precise numbers, dates, names."""
        chunks = await retrieve(db_session, query, "keyword", ticker_filter=ticker)
        return _format_chunks(chunks)

    @tool
    async def hybrid_retrieve(query: str, ticker: Optional[str] = None) -> str:
        """Hybrid semantic + keyword search. Best for mixed conceptual+factual queries."""
        chunks = await retrieve(db_session, query, "hybrid", ticker_filter=ticker)
        return _format_chunks(chunks)

    return [vector_retrieve, keyword_retrieve, hybrid_retrieve]


def _format_chunks(chunks) -> str:
    if not chunks:
        return "No relevant documents found."
    parts = []
    for c in chunks:
        header = f"[{c.ticker} | {c.doc_type} | {c.fiscal_period or ''} | p.{c.page_number}]"
        parts.append(f"{header}\n{c.content}")
    return "\n\n---\n\n".join(parts)


async def run_retrieval_agent(
    db_session,
    query: str,
    ticker: Optional[str] = None,
) -> str:
    """
    Run the multi-hop retrieval agent for complex research queries.
    Returns a fully-grounded research summary.
    """
    llm = ChatOpenAI(
        model=settings.openai_strong_model,
        temperature=0,
        api_key=settings.openai_api_key,
    )
    tools = build_retrieval_tools(db_session)

    prompt = ChatPromptTemplate.from_messages([
        ("system", (
            "You are a financial research analyst. Use the provided retrieval tools "
            "to find relevant information from SEC filings, earnings transcripts, and "
            "other financial documents. Synthesize a precise, grounded answer with "
            "citations to specific documents and sections. "
            "If initial results are insufficient, refine your query and try again."
        )),
        ("human", "{input}"),
        MessagesPlaceholder(variable_name="agent_scratchpad"),
    ])

    agent = create_tool_calling_agent(llm, tools, prompt)
    executor = AgentExecutor(
        agent=agent,
        tools=tools,
        max_iterations=4,
        verbose=(settings.app_env == "development"),
    )

    result = await executor.ainvoke({"input": query})
    return result.get("output", "")
