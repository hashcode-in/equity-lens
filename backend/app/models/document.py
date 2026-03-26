import uuid
from datetime import datetime
from typing import Optional

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    UUID, Column, DateTime, Enum, ForeignKey,
    Integer, String, Text, func, text
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship

from app.db.connection import Base


class Document(Base):
    __tablename__ = "documents"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    ticker = Column(String(10), nullable=False, index=True)
    company_name = Column(String(255), nullable=False)
    doc_type = Column(
        Enum("sec_10k", "sec_10q", "sec_8k", "earnings_transcript",
             "earnings_release", "proxy_statement", "other",
             name="document_type"),
        nullable=False,
    )
    fiscal_period = Column(String(20))
    filing_date = Column(DateTime)
    source_url = Column(Text)
    file_path = Column(Text)
    raw_text = Column(Text)
    page_count = Column(Integer)
    status = Column(
        Enum("pending", "processing", "completed", "failed",
             name="processing_status"),
        nullable=False,
        default="pending",
        index=True,
    )
    metadata_ = Column("metadata", JSONB, default=dict)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), nullable=False)

    chunks = relationship("DocumentChunk", back_populates="document", cascade="all, delete-orphan")


class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id = Column(UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    chunk_index = Column(Integer, nullable=False)
    content = Column(Text, nullable=False)
    embedding = Column(Vector(1536))
    token_count = Column(Integer)
    page_number = Column(Integer)
    section_header = Column(String(512))
    chunk_type = Column(String(50), default="text")
    metadata_ = Column("metadata", JSONB, default=dict)
    created_at = Column(DateTime, server_default=func.now(), nullable=False)

    document = relationship("Document", back_populates="chunks")
