"""
Recursive text chunker for financial documents.

Financial docs have a predictable hierarchy:
  Part / Item > Section > Paragraph > Sentence

We preserve section headers in metadata so that retrieval can
surface "which part of the 10-K did this come from?"
"""
import re
from dataclasses import dataclass, field
from typing import Optional

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.config import get_settings

settings = get_settings()

# Section headers common in SEC filings and earnings transcripts
_SECTION_HEADER_RE = re.compile(
    r"^(ITEM\s+\d+[A-Z]?[\.\:]|PART\s+[IVX]+|"
    r"(?:MANAGEMENT'?S?\s+DISCUSSION|RISK\s+FACTORS|"
    r"FINANCIAL\s+STATEMENTS|NOTES\s+TO|SIGNATURES))",
    re.IGNORECASE | re.MULTILINE,
)


@dataclass
class Chunk:
    content: str
    chunk_index: int
    page_number: Optional[int] = None
    section_header: Optional[str] = None
    chunk_type: str = "text"   # "text" | "table" | "header"
    token_count: int = 0
    metadata: dict = field(default_factory=dict)


def _detect_section(text: str, position: int, full_text: str) -> Optional[str]:
    """Return the most recent section header before `position` in `full_text`."""
    preceding = full_text[:position]
    matches = list(_SECTION_HEADER_RE.finditer(preceding))
    if matches:
        return matches[-1].group(0).strip()
    return None


def chunk_text(
    full_text: str,
    chunk_size: int = settings.chunk_size,
    chunk_overlap: int = settings.chunk_overlap,
    page_map: Optional[dict[int, int]] = None,   # char_offset -> page_number
) -> list[Chunk]:
    """
    Split `full_text` into overlapping chunks using LangChain's
    RecursiveCharacterTextSplitter with financial-document separators.
    """
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n\n", "\n\n", "\n", ". ", " ", ""],
        length_function=len,
        add_start_index=True,
    )

    raw_chunks = splitter.create_documents([full_text])
    chunks: list[Chunk] = []

    for idx, doc in enumerate(raw_chunks):
        start_index: int = doc.metadata.get("start_index", 0)
        section = _detect_section(doc.page_content, start_index, full_text)
        page = _resolve_page(start_index, page_map) if page_map else None
        chunk_type = _classify_chunk(doc.page_content)

        chunks.append(
            Chunk(
                content=doc.page_content,
                chunk_index=idx,
                page_number=page,
                section_header=section,
                chunk_type=chunk_type,
                token_count=_rough_token_count(doc.page_content),
                metadata={"start_index": start_index},
            )
        )

    return chunks


def chunk_table(table_markdown: str, chunk_index: int, page_number: Optional[int] = None, section_header: Optional[str] = None) -> Chunk:
    """Wrap an extracted table as a single chunk (tables should not be split)."""
    return Chunk(
        content=table_markdown,
        chunk_index=chunk_index,
        page_number=page_number,
        section_header=section_header,
        chunk_type="table",
        token_count=_rough_token_count(table_markdown),
    )


def _rough_token_count(text: str) -> int:
    # ~4 chars per token is a reasonable approximation
    return max(1, len(text) // 4)


def _resolve_page(char_offset: int, page_map: dict[int, int]) -> int:
    """Return the page number for a given character offset using the page map."""
    sorted_offsets = sorted(page_map.keys())
    page = 1
    for offset in sorted_offsets:
        if offset <= char_offset:
            page = page_map[offset]
        else:
            break
    return page


def _classify_chunk(text: str) -> str:
    # Heuristic: if >30% of lines start with | it's a table
    lines = text.strip().split("\n")
    if not lines:
        return "text"
    pipe_lines = sum(1 for l in lines if l.strip().startswith("|"))
    if pipe_lines / len(lines) > 0.3:
        return "table"
    return "text"
