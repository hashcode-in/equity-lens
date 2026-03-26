-- Enable pgvector extension
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;  -- for trigram-based keyword search

-- ─── Documents ──────────────────────────────────────────────────────────────
CREATE TYPE document_type AS ENUM (
    'sec_10k', 'sec_10q', 'sec_8k', 'earnings_transcript',
    'earnings_release', 'proxy_statement', 'other'
);

CREATE TYPE processing_status AS ENUM (
    'pending', 'processing', 'completed', 'failed'
);

CREATE TABLE documents (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticker          VARCHAR(10) NOT NULL,
    company_name    VARCHAR(255) NOT NULL,
    doc_type        document_type NOT NULL,
    fiscal_period   VARCHAR(20),            -- e.g. "Q3 2024", "FY 2023"
    filing_date     DATE,
    source_url      TEXT,
    file_path       TEXT,
    raw_text        TEXT,
    page_count      INTEGER,
    status          processing_status NOT NULL DEFAULT 'pending',
    metadata        JSONB DEFAULT '{}',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_documents_ticker ON documents(ticker);
CREATE INDEX idx_documents_doc_type ON documents(doc_type);
CREATE INDEX idx_documents_status ON documents(status);
CREATE INDEX idx_documents_filing_date ON documents(filing_date DESC);

-- ─── Document Chunks (vector store) ─────────────────────────────────────────
CREATE TABLE document_chunks (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id     UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    chunk_index     INTEGER NOT NULL,
    content         TEXT NOT NULL,
    embedding       vector(1536),           -- OpenAI text-embedding-3-small
    token_count     INTEGER,
    page_number     INTEGER,
    section_header  VARCHAR(512),
    chunk_type      VARCHAR(50) DEFAULT 'text',  -- 'text' | 'table' | 'header'
    metadata        JSONB DEFAULT '{}',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- HNSW index for approximate nearest-neighbor vector search
CREATE INDEX idx_chunks_embedding_hnsw
    ON document_chunks USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

-- Full-text search index for keyword/BM25-style retrieval
CREATE INDEX idx_chunks_content_fts
    ON document_chunks USING GIN (to_tsvector('english', content));

-- Trigram index for fuzzy keyword matching
CREATE INDEX idx_chunks_content_trgm
    ON document_chunks USING GIN (content gin_trgm_ops);

CREATE INDEX idx_chunks_document_id ON document_chunks(document_id);

-- ─── Investment Theses ───────────────────────────────────────────────────────
CREATE TYPE thesis_status AS ENUM ('active', 'monitoring', 'invalidated', 'realized');

CREATE TABLE investment_theses (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticker          VARCHAR(10) NOT NULL,
    title           VARCHAR(512) NOT NULL,
    thesis_text     TEXT NOT NULL,
    key_assumptions JSONB DEFAULT '[]',     -- list of critical assumption strings
    bear_case       TEXT,
    bull_case       TEXT,
    price_target    NUMERIC(10, 2),
    time_horizon    VARCHAR(50),            -- "6-12 months", "2-3 years"
    status          thesis_status NOT NULL DEFAULT 'active',
    conviction_score SMALLINT CHECK (conviction_score BETWEEN 1 AND 10),
    created_by      VARCHAR(100),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_theses_ticker ON investment_theses(ticker);
CREATE INDEX idx_theses_status ON investment_theses(status);

-- ─── Signals (CDC source table) ──────────────────────────────────────────────
CREATE TYPE signal_type AS ENUM (
    'sec_filing', 'insider_trade', 'earnings_beat', 'earnings_miss',
    'guidance_raise', 'guidance_cut', 'analyst_upgrade', 'analyst_downgrade',
    'news_event', 'price_alert'
);

CREATE TABLE signals (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticker          VARCHAR(10) NOT NULL,
    signal_type     signal_type NOT NULL,
    headline        TEXT NOT NULL,
    body            TEXT,
    source          VARCHAR(255),
    signal_date     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    raw_data        JSONB DEFAULT '{}',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_signals_ticker ON signals(ticker);
CREATE INDEX idx_signals_type ON signals(signal_type);
CREATE INDEX idx_signals_date ON signals(signal_date DESC);

-- ─── Thesis Alerts ───────────────────────────────────────────────────────────
CREATE TABLE thesis_alerts (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    thesis_id       UUID NOT NULL REFERENCES investment_theses(id) ON DELETE CASCADE,
    signal_id       UUID NOT NULL REFERENCES signals(id) ON DELETE CASCADE,
    relevance_score NUMERIC(5, 4) NOT NULL CHECK (relevance_score BETWEEN 0 AND 1),
    impact          VARCHAR(20) CHECK (impact IN ('bullish', 'bearish', 'neutral', 'invalidating')),
    explanation     TEXT,
    notified_at     TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_alerts_thesis_id ON thesis_alerts(thesis_id);
CREATE INDEX idx_alerts_relevance ON thesis_alerts(relevance_score DESC);

-- ─── Research Sessions ───────────────────────────────────────────────────────
CREATE TABLE research_sessions (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticker          VARCHAR(10),
    query           TEXT NOT NULL,
    retrieval_strategy VARCHAR(20) NOT NULL,  -- 'vector' | 'hybrid' | 'keyword'
    response        TEXT,
    sources         JSONB DEFAULT '[]',       -- chunk IDs used
    latency_ms      INTEGER,
    token_usage     JSONB DEFAULT '{}',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ─── CDC: notify on new signals ──────────────────────────────────────────────
CREATE OR REPLACE FUNCTION notify_signal_inserted()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_notify(
        'new_signal',
        json_build_object(
            'id',          NEW.id,
            'ticker',      NEW.ticker,
            'signal_type', NEW.signal_type,
            'headline',    NEW.headline,
            'created_at',  NEW.created_at
        )::text
    );
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_signal_inserted
    AFTER INSERT ON signals
    FOR EACH ROW EXECUTE FUNCTION notify_signal_inserted();

-- ─── Auto-update updated_at ──────────────────────────────────────────────────
CREATE OR REPLACE FUNCTION update_updated_at()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN NEW.updated_at = NOW(); RETURN NEW; END;
$$;

CREATE TRIGGER trg_documents_updated_at
    BEFORE UPDATE ON documents
    FOR EACH ROW EXECUTE FUNCTION update_updated_at();

CREATE TRIGGER trg_theses_updated_at
    BEFORE UPDATE ON investment_theses
    FOR EACH ROW EXECUTE FUNCTION update_updated_at();
