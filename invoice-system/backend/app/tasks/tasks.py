import logging

from ..core.config import settings
from ..core.database import SessionLocal
from ..models import utcnow
from ..services import audit, notify, pipeline, workflow
from .celery_app import celery_app

log = logging.getLogger(__name__)


@celery_app.task(name="app.tasks.tasks.process_invoice", bind=True, max_retries=settings.max_extraction_retries)
def process_invoice_task(self, invoice_id: int) -> None:
    with SessionLocal() as db:
        try:
            pipeline.process_invoice(db, invoice_id)
        except pipeline.ExtractionFailed as exc:
            log.warning("Extraction failed for invoice %s (attempt %s): %s", invoice_id, self.request.retries + 1, exc)
            if settings.celery_eager or self.request.retries >= self.max_retries:
                pipeline.mark_failed(db, invoice_id, str(exc))
                return
            raise self.retry(exc=exc, countdown=2 ** (self.request.retries + 1))  # 2s, 4s, 8s


@celery_app.task(name="app.tasks.tasks.send_email", autoretry_for=(Exception,), retry_backoff=True, max_retries=3)
def send_email_task(to: str, subject: str, body: str) -> None:
    notify.send_email_now(to, subject, body)


@celery_app.task(name="app.tasks.tasks.remind_pending")
def remind_pending() -> int:
    """Hourly: nudge approvers on invoices stuck for more than REMINDER_AFTER_HOURS (at most once a day each)."""
    count = 0
    with SessionLocal() as db:
        for inv in workflow.overdue_candidates(db):
            approvers = workflow.eligible_approvers(db, inv)
            workflow._notify(approvers, f"Reminder: invoice #{inv.id} is waiting for you", notify.invoice_link(inv.id))
            inv.last_reminded_at = utcnow()
            audit.log(db, invoice_id=inv.id, user_id=None, action="REMINDER_SENT",
                      new={"to": [u.email for u in approvers]})
            count += 1
        db.commit()
    return count
