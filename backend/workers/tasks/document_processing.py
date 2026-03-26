"""
Document processing worker.

Pipeline per document:
  1. Parse PDF pages with pdfplumber (text extraction)
  2. Extract tables with camelot-py (lattice + stream modes)
  3. Build page → character-offset map for section attribution
  4. Chain the embedding ingestion task
"""
import logging
import os
import uuid
from typing import Optional

import pdfplumber
from celery import chain
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.document import Document
from workers.celery_app import app

settings = get_settings()
logger = logging.getLogger(__name__)

# Sync engine for Celery (no async in worker context)
_engine = create_engine(settings.database_url_sync, pool_pre_ping=True)


def _get_sync_session():
    return Session(_engine)


@app.task(
    name="workers.tasks.document_processing.process_document",
    bind=True,
    max_retries=3,
    default_retry_delay=30,
    queue="document_processing",
)
def process_document(self, document_id: str):
    """
    Main entry task — parses PDF, then chains embedding ingestion.
    """
    logger.info("Processing document %s", document_id)

    with _get_sync_session() as db:
        doc = db.get(Document, uuid.UUID(document_id))
        if not doc:
            logger.error("Document %s not found", document_id)
            return

        if not doc.file_path or not os.path.exists(doc.file_path):
            logger.error("File not found for document %s: %s", document_id, doc.file_path)
            doc.status = "failed"
            db.commit()
            return

        try:
            doc.status = "processing"
            db.commit()

            full_text, page_map, tables = _parse_pdf(doc.file_path)

            doc.raw_text = full_text
            doc.page_count = len(page_map)
            db.commit()

            # Chain: after parsing, kick off embedding ingestion
            ingest_embeddings.apply_async(
                args=[document_id, full_text, page_map, tables],
                queue="embedding_ingestion",
            )

            logger.info(
                "Document %s parsed: %d pages, %d chars, %d tables",
                document_id, doc.page_count, len(full_text), len(tables),
            )

        except Exception as exc:
            logger.exception("Failed to process document %s", document_id)
            doc.status = "failed"
            db.commit()
            raise self.retry(exc=exc)


def _parse_pdf(file_path: str) -> tuple[str, dict[int, int], list[str]]:
    """
    Returns:
      full_text  — concatenated text of all pages
      page_map   — {char_offset: page_number}
      tables     — list of markdown-formatted table strings
    """
    full_text_parts = []
    page_map: dict[int, int] = {}
    tables: list[str] = []
    char_offset = 0

    with pdfplumber.open(file_path) as pdf:
        for page_num, page in enumerate(pdf.pages, start=1):
            page_map[char_offset] = page_num

            # Text extraction
            text = page.extract_text(x_tolerance=3, y_tolerance=3) or ""
            full_text_parts.append(text)
            char_offset += len(text) + 1   # +1 for newline separator

            # Table extraction with pdfplumber
            for table in page.extract_tables():
                if table:
                    md = _table_to_markdown(table, page_num)
                    if md:
                        tables.append(md)

    full_text = "\n".join(full_text_parts)
    return full_text, page_map, tables


def _table_to_markdown(table: list[list[Optional[str]]], page_num: int) -> str:
    """Convert pdfplumber table (list of rows) to markdown with page annotation."""
    if not table or not table[0]:
        return ""

    # Clean cells
    cleaned = []
    for row in table:
        cleaned.append([str(cell or "").replace("\n", " ").strip() for cell in row])

    header = cleaned[0]
    separator = ["---"] * len(header)
    rows = cleaned[1:]

    lines = [
        f"<!-- Table from page {page_num} -->",
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(separator) + " |",
    ]
    for row in rows:
        # Pad row to header length
        padded = row + [""] * (len(header) - len(row))
        lines.append("| " + " | ".join(padded[:len(header)]) + " |")

    return "\n".join(lines)


# Import here to avoid circular at module load
from workers.tasks.embedding_ingestion import ingest_embeddings
