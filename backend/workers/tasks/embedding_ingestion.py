"""
Embedding ingestion worker.

Pipeline:
  1. Chunk text with RecursiveCharacterTextSplitter
  2. Separately handle extracted tables (no splitting)
  3. Batch-embed with OpenAI
  4. Bulk-upsert chunks + vectors into pgvector
  5. Mark document as completed
"""
import logging
import uuid
from typing import Optional

from sqlalchemy import create_engine, delete
from sqlalchemy.orm import Session

from app.config import get_settings
from app.llm.client import embed_texts_sync
from app.models.document import Document, DocumentChunk
from app.rag.chunker import Chunk, chunk_table, chunk_text
from workers.celery_app import app

settings = get_settings()
logger = logging.getLogger(__name__)

_engine = create_engine(settings.database_url_sync, pool_pre_ping=True)

EMBED_BATCH_SIZE = 100


@app.task(
    name="workers.tasks.embedding_ingestion.ingest_embeddings",
    bind=True,
    max_retries=3,
    default_retry_delay=60,
    queue="embedding_ingestion",
)
def ingest_embeddings(
    self,
    document_id: str,
    full_text: str,
    page_map: dict,
    tables: list[str],
):
    """
    Chunk → embed → upsert chunks into pgvector.
    """
    logger.info("Ingesting embeddings for document %s", document_id)

    try:
        # ── 1. Chunk text ───────────────────────────────────────────────────
        text_chunks: list[Chunk] = chunk_text(
            full_text,
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
            page_map={int(k): v for k, v in page_map.items()},
        )

        # ── 2. Wrap tables as unsplit chunks ────────────────────────────────
        table_chunks: list[Chunk] = [
            chunk_table(tbl, chunk_index=len(text_chunks) + i)
            for i, tbl in enumerate(tables)
        ]

        all_chunks = text_chunks + table_chunks
        logger.info("Document %s: %d text chunks + %d table chunks", document_id, len(text_chunks), len(table_chunks))

        # ── 3. Batch-embed ──────────────────────────────────────────────────
        embeddings = _embed_chunks(all_chunks)

        # ── 4. Upsert into PostgreSQL/pgvector ──────────────────────────────
        with Session(_engine) as db:
            # Delete existing chunks (re-ingestion idempotency)
            db.execute(
                delete(DocumentChunk).where(DocumentChunk.document_id == uuid.UUID(document_id))
            )

            rows = []
            for chunk, embedding in zip(all_chunks, embeddings):
                rows.append({
                    "id": uuid.uuid4(),
                    "document_id": uuid.UUID(document_id),
                    "chunk_index": chunk.chunk_index,
                    "content": chunk.content,
                    "embedding": embedding,
                    "token_count": chunk.token_count,
                    "page_number": chunk.page_number,
                    "section_header": chunk.section_header,
                    "chunk_type": chunk.chunk_type,
                    "metadata": chunk.metadata,
                })

            if rows:
                db.bulk_insert_mappings(DocumentChunk, rows)

            # Mark document complete
            doc = db.get(Document, uuid.UUID(document_id))
            if doc:
                doc.status = "completed"

            db.commit()
            logger.info(
                "Document %s: %d chunks ingested, status=completed",
                document_id, len(rows),
            )

    except Exception as exc:
        logger.exception("Embedding ingestion failed for document %s", document_id)
        with Session(_engine) as db:
            doc = db.get(Document, uuid.UUID(document_id))
            if doc:
                doc.status = "failed"
                db.commit()
        raise self.retry(exc=exc)


def _embed_chunks(chunks: list[Chunk]) -> list[Optional[list[float]]]:
    """
    Batch-embed chunks using the configured EMBEDDING_PROVIDER (sync path for Celery).
    Returns None for empty chunks (stored without a vector).
    """
    results: list[Optional[list[float]]] = [None] * len(chunks)
    non_empty = [(i, c) for i, c in enumerate(chunks) if c.content.strip()]

    if not non_empty:
        return results

    texts = [c.content for _, c in non_empty]
    vectors = embed_texts_sync(texts, batch_size=EMBED_BATCH_SIZE)

    for offset, (original_idx, _) in enumerate(non_empty):
        results[original_idx] = vectors[offset]

    logger.debug("Embedded %d chunks via %s", len(non_empty), settings.embedding_provider)
    return results
