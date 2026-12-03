from celery import Celery

from ..core.config import settings

celery_app = Celery("invoice", broker=settings.redis_url, backend=settings.redis_url, include=["app.tasks.tasks"])
celery_app.conf.update(
    task_always_eager=settings.celery_eager,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    timezone="UTC",
    beat_schedule={"remind-pending-approvals": {"task": "app.tasks.tasks.remind_pending", "schedule": 3600.0}},
)
