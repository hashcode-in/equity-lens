"""
Celery application configuration.

Two queues:
  document_processing  — PDF parsing, table extraction
  embedding_ingestion  — chunk embedding + pgvector upsert

Workers can be scaled independently:
  celery -A workers.celery_app worker -Q document_processing --concurrency=2
  celery -A workers.celery_app worker -Q embedding_ingestion  --concurrency=4
"""
from celery import Celery
from celery.signals import worker_ready
from kombu import Exchange, Queue
import logging

from app.config import get_settings

settings = get_settings()
logger = logging.getLogger(__name__)

app = Celery("equitylens")

app.config_from_object({
    "broker_url": settings.celery_broker_url,
    "result_backend": settings.celery_result_backend,
    "task_serializer": "json",
    "result_serializer": "json",
    "accept_content": ["json"],
    "timezone": "UTC",
    "enable_utc": True,

    # Queue definitions
    "task_queues": (
        Queue("document_processing", Exchange("document_processing"), routing_key="document_processing"),
        Queue("embedding_ingestion", Exchange("embedding_ingestion"), routing_key="embedding_ingestion"),
    ),
    "task_default_queue": "document_processing",

    # Retry / visibility
    "task_acks_late": True,
    "task_reject_on_worker_lost": True,
    "task_max_retries": 3,

    # Observability
    "worker_send_task_events": True,
    "task_send_sent_event": True,

    # Routes
    "task_routes": {
        "workers.tasks.document_processing.*": {"queue": "document_processing"},
        "workers.tasks.embedding_ingestion.*": {"queue": "embedding_ingestion"},
    },
})

# Autodiscover tasks
app.autodiscover_tasks(["workers.tasks"])


@worker_ready.connect
def on_worker_ready(sender, **kwargs):
    logger.info("EquityLens Celery worker ready — queues: document_processing, embedding_ingestion")
