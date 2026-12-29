from celery import Celery
from celery.signals import setup_logging

from backend.app.config import get_settings
from backend.app.logging_config import configure_logging

settings = get_settings()
celery_app = Celery(
    "relay",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["backend.app.workers.tasks"],
)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    beat_schedule={
        "redispatch-pending-deliveries": {
            "task": "backend.app.workers.tasks.dispatch_pending_deliveries",
            "schedule": settings.retry_dispatch_interval_seconds,
        }
    },
)


@setup_logging.connect
def configure_worker_logging(**_kwargs: object) -> None:
    del _kwargs
    configure_logging()
