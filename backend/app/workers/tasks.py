import logging

from backend.app.celery_app import celery_app
from backend.app.services.delivery_service import pending_delivery_ids, perform_delivery

logger = logging.getLogger(__name__)


@celery_app.task(name="backend.app.workers.tasks.deliver_webhook")
def deliver_webhook(delivery_id: str) -> dict[str, str]:
    return perform_delivery(delivery_id)


@celery_app.task(name="backend.app.workers.tasks.dispatch_pending_deliveries")
def dispatch_pending_deliveries() -> int:
    queued_ids = pending_delivery_ids()
    for delivery_id in queued_ids:
        deliver_webhook.delay(delivery_id)
    if queued_ids:
        logger.info("pending_deliveries_dispatched", extra={"status": len(queued_ids)})
    return len(queued_ids)
