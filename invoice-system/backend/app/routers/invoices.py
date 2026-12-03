import datetime as dt
import logging
import os
from contextlib import contextmanager
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.config import settings
from ..core.database import get_db
from ..core.deps import client_ip, get_current_user
from ..models import AuditLog, Invoice, User
from ..schemas import (ApprovalOut, AuditOut, DecisionIn, InvoiceDetail, InvoiceEdit, InvoiceList, InvoiceOut,
                       PaymentIn)
from ..services import audit, storage, workflow
from ..services.state_machine import InvalidTransition

log = logging.getLogger(__name__)
router = APIRouter(prefix="/invoices", tags=["invoices"])


@contextmanager
def handle(db: Session):
    try:
        yield
    except workflow.WorkflowForbidden as e:
        db.rollback()
        raise HTTPException(403, str(e))
    except (workflow.WorkflowError, InvalidTransition) as e:
        db.rollback()
        raise HTTPException(409, str(e))
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "This conflicts with an existing invoice (possible duplicate). Reload and try again.")


def filtered_query(user: User, status: Optional[str] = None, vendor_id: Optional[int] = None, q: Optional[str] = None,
                   date_from: Optional[dt.date] = None, date_to: Optional[dt.date] = None):
    stmt = select(Invoice).where(workflow.visible_filter(user))
    if status:
        stmt = stmt.where(Invoice.status == status.upper())
    if vendor_id:
        stmt = stmt.where(Invoice.vendor_id == vendor_id)
    if date_from:
        stmt = stmt.where(Invoice.invoice_date >= date_from)
    if date_to:
        stmt = stmt.where(Invoice.invoice_date <= date_to)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Invoice.invoice_number.ilike(like), Invoice.vendor_name.ilike(like),
                              Invoice.original_filename.ilike(like)))
    return stmt


def to_out(inv: Invoice) -> InvoiceOut:
    out = InvoiceOut.model_validate(inv)
    out.uploader_name = inv.uploader.name if inv.uploader else None
    return out


def to_detail(db: Session, inv: Invoice, user: User) -> InvoiceDetail:
    data = to_out(inv).model_dump()
    data["approvals"] = [ApprovalOut(id=a.id, level=a.level, cycle=a.cycle, role=a.role, decision=a.decision,
                                     comment=a.comment, approver_name=a.approver.name, decided_at=a.decided_at)
                         for a in inv.approvals]
    data["available_actions"] = workflow.available_actions(db, inv, user)
    return InvoiceDetail(**data)


def get_visible(db: Session, user: User, invoice_id: int, lock: bool = False) -> Invoice:
    stmt = select(Invoice).where(Invoice.id == invoice_id, workflow.visible_filter(user))
    if lock:
        stmt = stmt.with_for_update(of=Invoice)  # row lock: two approvers can't act on the same step at once
    inv = db.execute(stmt).scalar_one_or_none()
    if not inv:
        raise HTTPException(404, "Invoice not found")
    return inv


def _enqueue(invoice_id: int) -> None:
    try:
        from ..tasks.tasks import process_invoice_task
        process_invoice_task.delay(invoice_id)
    except Exception:
        log.exception("Could not queue extraction for invoice %s; it stays UPLOADED and can be retried", invoice_id)


@router.post("/upload", response_model=InvoiceOut, status_code=201)
async def upload(request: Request, file: UploadFile = File(...), db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    data = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    existing = db.execute(select(Invoice.id).where(Invoice.file_hash == storage.sha256_of(data))).scalar()
    if existing:
        raise HTTPException(409, f"This exact file was already uploaded as invoice #{existing}")
    try:
        path, digest, mime = storage.save_upload(data)
    except storage.UploadError as e:
        raise HTTPException(400, str(e))
    inv = Invoice(file_path=path, file_hash=digest, mime_type=mime, uploaded_by=user.id,
                  original_filename=os.path.basename(file.filename or "invoice")[:255])
    db.add(inv)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        os.remove(path)
        raise HTTPException(409, "This exact file was already uploaded")
    audit.log(db, invoice_id=inv.id, user_id=user.id, action="UPLOAD", new={"file": inv.original_filename,
                                                                           "sha256": digest}, ip=client_ip(request))
    db.commit()
    _enqueue(inv.id)  # after commit so the worker always finds the row
    db.refresh(inv)
    return to_out(inv)


@router.get("", response_model=InvoiceList)
def list_invoices(status: Optional[str] = None, vendor_id: Optional[int] = None, q: Optional[str] = None,
                  date_from: Optional[dt.date] = None, date_to: Optional[dt.date] = None,
                  page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100),
                  db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    stmt = filtered_query(user, status, vendor_id, q, date_from, date_to)
    total = db.execute(select(func.count()).select_from(stmt.order_by(None).subquery())).scalar_one()
    rows = db.execute(stmt.order_by(Invoice.created_at.desc()).offset((page - 1) * page_size)
                      .limit(page_size)).scalars().all()
    return InvoiceList(items=[to_out(r) for r in rows], total=total, page=page, page_size=page_size)


@router.get("/inbox", response_model=list[InvoiceOut])
def inbox(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Invoices waiting for *this* user's decision."""
    return [to_out(i) for i in workflow.inbox(db, user)]


@router.get("/{invoice_id}", response_model=InvoiceDetail)
def get_invoice(invoice_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return to_detail(db, get_visible(db, user, invoice_id), user)


@router.get("/{invoice_id}/audit", response_model=list[AuditOut])
def invoice_audit(invoice_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    get_visible(db, user, invoice_id)
    rows = db.execute(select(AuditLog, User.name).outerjoin(User, User.id == AuditLog.user_id)
                      .where(AuditLog.invoice_id == invoice_id).order_by(AuditLog.id)).all()
    return [AuditOut(id=a.id, invoice_id=a.invoice_id, user_id=a.user_id, user_name=name or "System", action=a.action,
                     old_value=a.old_value, new_value=a.new_value, timestamp=a.timestamp) for a, name in rows]


@router.get("/{invoice_id}/file")
def download_file(invoice_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    inv = get_visible(db, user, invoice_id)
    if not os.path.exists(inv.file_path):
        raise HTTPException(404, "The stored file is missing")
    return FileResponse(inv.file_path, media_type=inv.mime_type, filename=inv.original_filename,
                        content_disposition_type="inline")


@router.patch("/{invoice_id}", response_model=InvoiceDetail)
def edit_invoice(invoice_id: int, body: InvoiceEdit, request: Request, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    inv = get_visible(db, user, invoice_id, lock=True)
    if "edit" not in workflow.available_actions(db, inv, user):
        raise HTTPException(403, "This invoice cannot be edited right now")
    with handle(db):
        diff = workflow.apply_edit(inv, body.model_dump(exclude_unset=True))
        workflow.refresh_derived(db, inv)
        if diff:
            audit.log(db, invoice_id=inv.id, user_id=user.id, action="EDIT",
                      old={k: v[0] for k, v in diff.items()}, new={k: v[1] for k, v in diff.items()},
                      ip=client_ip(request))
        db.commit()
    db.refresh(inv)
    return to_detail(db, inv, user)


def _act(invoice_id: int, db: Session, user: User, fn) -> InvoiceDetail:
    inv = get_visible(db, user, invoice_id, lock=True)
    with handle(db):
        fn(inv)
        db.commit()
    db.refresh(inv)
    return to_detail(db, inv, user)


@router.post("/{invoice_id}/approve", response_model=InvoiceDetail)
def approve(invoice_id: int, request: Request, body: DecisionIn = DecisionIn(), db: Session = Depends(get_db),
            user: User = Depends(get_current_user)):
    return _act(invoice_id, db, user, lambda inv: workflow.decide(db, inv, user, "APPROVED", body.comment,
                                                                   client_ip(request)))


@router.post("/{invoice_id}/reject", response_model=InvoiceDetail)
def reject(invoice_id: int, body: DecisionIn, request: Request, db: Session = Depends(get_db),
           user: User = Depends(get_current_user)):
    return _act(invoice_id, db, user, lambda inv: workflow.decide(db, inv, user, "REJECTED", body.comment,
                                                                   client_ip(request)))


@router.post("/{invoice_id}/submit", response_model=InvoiceDetail)
def submit(invoice_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """After a human has reviewed/fixed an invoice that was held back, send it into the approval chain."""
    return _act(invoice_id, db, user, lambda inv: workflow.submit_reviewed(db, inv, user, client_ip(request)))


@router.post("/{invoice_id}/resubmit", response_model=InvoiceDetail)
def resubmit(invoice_id: int, request: Request, db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    return _act(invoice_id, db, user, lambda inv: workflow.resubmit(db, inv, user, client_ip(request)))


@router.post("/{invoice_id}/mark-paid", response_model=InvoiceDetail)
def mark_paid(invoice_id: int, request: Request, body: PaymentIn = PaymentIn(), db: Session = Depends(get_db),
              user: User = Depends(get_current_user)):
    return _act(invoice_id, db, user, lambda inv: workflow.mark_paid(db, inv, user, body.payment_reference,
                                                                      client_ip(request)))


@router.post("/{invoice_id}/retry", response_model=InvoiceDetail)
def retry(invoice_id: int, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    result = _act(invoice_id, db, user, lambda inv: workflow.request_retry(db, inv, user, client_ip(request)))
    _enqueue(invoice_id)
    return result
