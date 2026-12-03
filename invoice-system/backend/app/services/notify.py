import logging
import smtplib
from email.message import EmailMessage

from ..core.config import settings

log = logging.getLogger(__name__)


def send_email_now(to: str, subject: str, body: str) -> None:
    if not settings.smtp_host:
        log.info("EMAIL (smtp not configured) to=%s subject=%s\n%s", to, subject, body)
        return
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = settings.smtp_from, to, subject
    msg.set_content(body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as s:
        s.starttls()
        if settings.smtp_user:
            s.login(settings.smtp_user, settings.smtp_password)
        s.send_message(msg)


def queue_email(to: str, subject: str, body: str) -> None:
    """Never let a mail problem break a business action."""
    try:
        from ..tasks.tasks import send_email_task
        send_email_task.delay(to, subject, body)
    except Exception:
        log.exception("Could not queue email to %s", to)


def invoice_link(invoice_id: int) -> str:
    return f"{settings.frontend_url}/invoices/{invoice_id}"
