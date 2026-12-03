"""Background processing of an uploaded file: extract -> validate -> review or approval."""
import datetime as dt
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import settings
from ..models import Invoice
from . import workflow
from .audit_hash import to_jsonable
from .extraction import extract_invoice
from .state_machine import Status
from .validation import needs_review


class ExtractionFailed(Exception):
    pass


def _dec(v):
    return None if v is None else Decimal(str(v)).quantize(Decimal("0.01"))


def process_invoice(db: Session, invoice_id: int) -> None:
    inv = db.execute(select(Invoice).where(Invoice.id == invoice_id).with_for_update(of=Invoice)).scalar_one_or_none()
    if inv is None:
        return
    if inv.status == Status.UPLOADED:
        workflow.transition(db, inv, Status.PROCESSING, action="PROCESSING_STARTED")
    elif inv.status != Status.PROCESSING:
        return  # already handled (duplicate task delivery)
    db.commit()

    try:
        result = extract_invoice(inv.file_path, inv.mime_type)
    except Exception as exc:
        db.rollback()
        raise ExtractionFailed(str(exc)) from exc

    d = result.data
    inv.extracted_json = to_jsonable(d)
    inv.extraction_provider, inv.confidence = result.provider, result.confidence
    inv.vendor_name, inv.gstin, inv.invoice_number = d.get("vendor_name"), d.get("gstin"), d.get("invoice_number")
    inv.invoice_date = dt.date.fromisoformat(d["invoice_date"]) if d.get("invoice_date") else None
    inv.currency, inv.doc_type = d.get("currency") or "INR", d.get("doc_type") or "INVOICE"
    sign = -1 if inv.doc_type == "CREDIT_NOTE" else 1  # credit notes are stored as negative amounts
    for f in ("subtotal", "tax_amount", "total_amount"):
        val = _dec(d.get(f))
        setattr(inv, f, None if val is None else abs(val) * sign)

    issues = workflow.refresh_derived(db, inv)
    workflow.transition(db, inv, Status.EXTRACTED, action="EXTRACTED",
                        extra={"confidence": result.confidence, "provider": result.provider})

    if needs_review(issues, result.confidence, settings.confidence_threshold):
        workflow.transition(db, inv, Status.NEEDS_REVIEW, action="NEEDS_REVIEW",
                            extra={"issues": [i.code for i in issues]})
        workflow._notify([inv.uploader], f"Invoice #{inv.id} needs a quick review",
                         f"Some fields need checking.\n{workflow.notify.invoice_link(inv.id)}")
    else:
        workflow.start_approval(db, inv)
    db.commit()


def mark_failed(db: Session, invoice_id: int, error: str) -> None:
    inv = db.execute(select(Invoice).where(Invoice.id == invoice_id).with_for_update(of=Invoice)).scalar_one_or_none()
    if inv is None or inv.status != Status.PROCESSING:
        return
    inv.retry_count += 1
    workflow.transition(db, inv, Status.FAILED, action="EXTRACTION_FAILED", extra={"error": error[:500]})
    workflow._notify([inv.uploader], f"Invoice #{inv.id} could not be read",
                     f"Automatic extraction failed. You can retry or enter the data manually.\n"
                     f"{workflow.notify.invoice_link(inv.id)}")
    db.commit()
