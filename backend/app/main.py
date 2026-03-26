import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST
from starlette.responses import Response

from app.config import get_settings
from app.api.routes import documents, research, theses, signals

settings = get_settings()
logging.basicConfig(level=settings.log_level)
logger = logging.getLogger(__name__)

# ─── Prometheus metrics ───────────────────────────────────────────────────────
REQUEST_COUNT = Counter(
    "equity_api_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "status_code"],
)
REQUEST_LATENCY = Histogram(
    "equity_api_request_duration_seconds",
    "HTTP request latency",
    ["method", "endpoint"],
)
RAG_QUERY_COUNT = Counter(
    "equity_rag_queries_total",
    "Total RAG queries",
    ["strategy"],
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("EquityLens API starting up — env=%s", settings.app_env)
    yield
    logger.info("EquityLens API shutting down")


app = FastAPI(
    title="EquityLens API",
    description="AI-powered financial research automation platform",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def instrument_requests(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    latency = time.perf_counter() - start

    endpoint = request.url.path
    REQUEST_COUNT.labels(request.method, endpoint, response.status_code).inc()
    REQUEST_LATENCY.labels(request.method, endpoint).observe(latency)
    return response


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/healthz")
def health():
    return {"status": "ok", "env": settings.app_env}


# ─── Routers ──────────────────────────────────────────────────────────────────
app.include_router(documents.router, prefix="/api/v1/documents", tags=["Documents"])
app.include_router(research.router, prefix="/api/v1/research", tags=["Research"])
app.include_router(theses.router, prefix="/api/v1/theses", tags=["Theses"])
app.include_router(signals.router, prefix="/api/v1/signals", tags=["Signals"])
