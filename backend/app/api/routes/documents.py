"""
Document management endpoints.

POST /documents/upload  — upload PDF, enqueue processing
GET  /documents         — list with filters
GET  /documents/{id}    — detail + chunk stats
DELETE /documents/{id}  — remove document and its chunks
"""
import os
import uuid
import logging
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.connection import get_db
from app.models.document import Document, DocumentChunk

settings = get_settings()
logger = logging.getLogger(__name__)
router = APIRouter()


class DocumentOut(BaseModel):
    id: str
    ticker: str
    company_name: str
    doc_type: str
    fiscal_period: Optional[str]
    filing_date: Optional[str]
    status: str
    page_count: Optional[int]
    chunk_count: Optional[int] = None

    class Config:
        from_attributes = True


@router.post("/upload", status_code=202)
async def upload_document(
    ticker: str = Form(...),
    company_name: str = Form(...),
    doc_type: str = Form(...),
    fiscal_period: Optional[str] = Form(None),
    source_url: Optional[str] = Form(None),
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
):
    """
    Accepts a PDF upload.
    Saves it to disk and enqueues an async Celery task for processing.
    Returns immediately with 202 Accepted + document ID.
    """
    if not file.filename.endswith(".pdf"):
        raise HTTPException(400, "Only PDF files are supported")

    # Save PDF
    doc_id = str(uuid.uuid4())
    store_dir = os.path.join(settings.document_store_path, ticker.upper())
    os.makedirs(store_dir, exist_ok=True)
    file_path = os.path.join(store_dir, f"{doc_id}.pdf")

    content = await file.read()
    with open(file_path, "wb") as f:
        f.write(content)

    # Persist document record
    doc = Document(
        id=uuid.UUID(doc_id),
        ticker=ticker.upper(),
        company_name=company_name,
        doc_type=doc_type,
        fiscal_period=fiscal_period,
        source_url=source_url,
        file_path=file_path,
        status="pending",
    )
    db.add(doc)
    await db.flush()

    # Enqueue processing
    from workers.tasks.document_processing import process_document
    process_document.delay(doc_id)

    logger.info("Document %s enqueued for processing (ticker=%s)", doc_id, ticker)
    return {"document_id": doc_id, "status": "pending", "message": "Document queued for processing"}


@router.get("", response_model=list[DocumentOut])
async def list_documents(
    ticker: Optional[str] = None,
    doc_type: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
):
    q = select(Document)
    if ticker:
        q = q.where(Document.ticker == ticker.upper())
    if doc_type:
        q = q.where(Document.doc_type == doc_type)
    if status:
        q = q.where(Document.status == status)
    q = q.order_by(Document.created_at.desc()).limit(limit).offset(offset)
    result = await db.execute(q)
    docs = result.scalars().all()

    # Attach chunk counts
    out = []
    for doc in docs:
        count_q = select(func.count()).where(DocumentChunk.document_id == doc.id)
        chunk_count = (await db.execute(count_q)).scalar()
        out.append(DocumentOut(
            id=str(doc.id),
            ticker=doc.ticker,
            company_name=doc.company_name,
            doc_type=doc.doc_type,
            fiscal_period=doc.fiscal_period,
            filing_date=doc.filing_date.isoformat() if doc.filing_date else None,
            status=doc.status,
            page_count=doc.page_count,
            chunk_count=chunk_count,
        ))
    return out


@router.get("/{document_id}", response_model=DocumentOut)
async def get_document(document_id: str, db: AsyncSession = Depends(get_db)):
    doc = await db.get(Document, uuid.UUID(document_id))
    if not doc:
        raise HTTPException(404, "Document not found")
    count_q = select(func.count()).where(DocumentChunk.document_id == doc.id)
    chunk_count = (await db.execute(count_q)).scalar()
    return DocumentOut(
        id=str(doc.id),
        ticker=doc.ticker,
        company_name=doc.company_name,
        doc_type=doc.doc_type,
        fiscal_period=doc.fiscal_period,
        filing_date=doc.filing_date.isoformat() if doc.filing_date else None,
        status=doc.status,
        page_count=doc.page_count,
        chunk_count=chunk_count,
    )


@router.delete("/{document_id}", status_code=204)
async def delete_document(document_id: str, db: AsyncSession = Depends(get_db)):
    doc = await db.get(Document, uuid.UUID(document_id))
    if not doc:
        raise HTTPException(404, "Document not found")
    await db.delete(doc)
