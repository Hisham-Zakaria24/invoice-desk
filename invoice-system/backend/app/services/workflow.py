"""All DB-aware business rules for the invoice lifecycle. Routers and Celery tasks call only this module."""
import datetime as dt
import re
from decimal import Decimal

from sqlalchemy import or_, select, true
from sqlalchemy.orm import Session

from ..core.config import settings
from ..models import Approval, ApprovalRule, Invoice, User, Vendor, utcnow
from . import audit, notify
from .approval_logic import DEFAULT_RULES, ActContext, can_user_act, resolve_chain, to_base_amount
from .state_machine import PENDING, InvalidTransition, Status, assert_transition, pending_status_for  # noqa: F401
from .validation import blocking, normalize_gstin, validate


class WorkflowError(Exception):
    """Request conflicts with the invoice's current state (HTTP 409)."""


class WorkflowForbidden(Exception):
    """User is not allowed to do this (HTTP 403)."""


# ---------- visibility ----------
def visible_filter(user: User):
    if user.role in ("FINANCE", "ADMIN"):
        return true()
    if user.role == "MANAGER":
        my_team = select(User.id).where(User.manager_id == user.id)
        covered = select(User.id).where(User.manager_id.in_(
            select(User.id).where(User.delegate_id == user.id, User.out_of_office.is_(True))))
        return or_(Invoice.uploaded_by == user.id, Invoice.uploaded_by.in_(my_team), Invoice.uploaded_by.in_(covered))
    return Invoice.uploaded_by == user.id


# ---------- helpers ----------
def load_rules(db: Session) -> list[dict]:
    rows = db.execute(select(ApprovalRule).order_by(ApprovalRule.min_amount)).scalars().all()
    if not rows:
        return DEFAULT_RULES
    return [{"min_amount": float(r.min_amount), "max_amount": None if r.max_amount is None else float(r.max_amount),
             "chain": r.chain} for r in rows]


def normalize_name(name: str) -> str:
    n = re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip()
    return re.sub(r"\b(pvt|private|ltd|limited|llp|inc|co)\b", "", n).strip()


def match_or_create_vendor(db: Session, name: str | None, gstin: str | None) -> Vendor | None:
    gstin = normalize_gstin(gstin)
    if gstin:
        v = db.execute(select(Vendor).where(Vendor.gstin == gstin)).scalar_one_or_none()
        if v:
            return v
    if name:
        norm = normalize_name(name)
        v = db.execute(select(Vendor).where(Vendor.name_normalized == norm)).scalars().first()
        if v and not (v.gstin and gstin and v.gstin != gstin):
            return v
    if not name and not gstin:
        return None
    v = Vendor(name=name or gstin, name_normalized=normalize_name(name or gstin), gstin=gstin, verified=False)
    db.add(v)
    db.flush()
    return v


def invoice_data(inv: Invoice) -> dict:
    return {"vendor_name": inv.vendor_name, "gstin": inv.gstin, "invoice_number": inv.invoice_number,
            "invoice_date": inv.invoice_date, "subtotal": inv.subtotal, "tax_amount": inv.tax_amount,
            "total_amount": inv.total_amount, "currency": inv.currency, "doc_type": inv.doc_type}


def refresh_derived(db: Session, inv: Invoice):
    """Re-match vendor, recompute base amount, duplicate flag and validation issues from the current fields."""
    with db.no_autoflush:
        vendor = match_or_create_vendor(db, inv.vendor_name, inv.gstin)
        inv.vendor_id = vendor.id if vendor else None
        try:
            inv.amount_base = (to_base_amount(float(inv.total_amount), inv.currency, settings.fx_rates)
                               if inv.total_amount is not None else None)
        except ValueError:
            inv.amount_base = None
        dup = None
        if inv.vendor_id and inv.invoice_number:
            dup = db.execute(select(Invoice.id).where(
                Invoice.vendor_id == inv.vendor_id, Invoice.invoice_number == inv.invoice_number,
                Invoice.id != inv.id, Invoice.duplicate_of_id.is_(None)).limit(1)).scalar()
        inv.duplicate_of_id = dup
        issues = validate(invoice_data(inv), is_duplicate=bool(dup), known_currencies=set(settings.fx_rates))
        inv.validation_errors = [i.to_dict() for i in issues]
    return issues


def transition(db: Session, inv: Invoice, new_status: str, *, user_id: int | None = None,
               action: str = "STATUS_CHANGE", extra: dict | None = None, ip: str | None = None) -> None:
    assert_transition(inv.status, new_status)
    old, now = inv.status, utcnow()
    inv.status = new_status
    inv.updated_at = now
    inv.pending_since = now if new_status in PENDING else None
    inv.last_reminded_at = None
    if new_status == Status.APPROVED:
        inv.approved_at = now
    audit.log(db, invoice_id=inv.id, user_id=user_id, action=action, old={"status": old},
              new={"status": new_status, **(extra or {})}, ip=ip)


def _notify(users, subject: str, body: str) -> None:
    for u in users:
        notify.queue_email(u.email, subject, body)


def eligible_approvers(db: Session, inv: Invoice) -> list[User]:
    role = inv.approval_chain[inv.current_level]
    q = select(User).where(User.is_active.is_(True))
    if role == "MANAGER":
        mid = inv.uploader.manager_id
        if mid is None:
            q = q.where(User.role == "ADMIN")
        else:
            ids = {mid}
            mgr = db.get(User, mid)
            if mgr and mgr.out_of_office and mgr.delegate_id:
                ids.add(mgr.delegate_id)
            q = q.where(User.id.in_(ids))
    else:
        q = q.where(User.role == role)
    prior = {a.approver_id for a in inv.approvals if a.cycle == inv.cycle and a.decision == "APPROVED"}
    return [u for u in db.execute(q).scalars() if u.id != inv.uploaded_by and u.id not in prior]


def build_context(db: Session, inv: Invoice, user: User) -> ActContext:
    required = inv.approval_chain[inv.current_level]
    prior = {a.approver_id for a in inv.approvals if a.cycle == inv.cycle and a.decision == "APPROVED"}
    acting_for = set(db.execute(select(User.id).where(
        User.delegate_id == user.id, User.out_of_office.is_(True), User.is_active.is_(True))).scalars())
    return ActContext(user.id, user.role, required, inv.uploaded_by, inv.uploader.manager_id, prior, acting_for)


def _can_manage(inv: Invoice, user: User) -> bool:
    return user.id == inv.uploaded_by or user.role in ("FINANCE", "ADMIN")


def available_actions(db: Session, inv: Invoice, user: User) -> list[str]:
    acts: list[str] = []
    has_block = bool(blocking(inv.validation_errors or [])) or bool(inv.duplicate_of_id)
    if inv.status == Status.NEEDS_REVIEW and _can_manage(inv, user):
        acts += ["edit", "reject"] + ([] if has_block else ["submit"])
    elif inv.status == Status.REJECTED and (user.id == inv.uploaded_by or user.role == "ADMIN"):
        acts += ["edit"] + ([] if has_block else ["resubmit"])
    elif inv.status in PENDING and inv.approval_chain:
        if can_user_act(build_context(db, inv, user))[0]:
            acts += ["approve", "reject"]
    elif inv.status == Status.APPROVED and user.role in ("FINANCE", "ADMIN"):
        acts.append("mark_paid")
    elif inv.status == Status.FAILED and _can_manage(inv, user):
        acts.append("retry")
    return acts


# ---------- lifecycle ----------
def start_approval(db: Session, inv: Invoice, *, user_id: int | None = None, ip: str | None = None) -> None:
    if inv.duplicate_of_id:
        raise WorkflowError(f"This looks like a duplicate of invoice #{inv.duplicate_of_id}. Reject it instead.")
    if blocking(inv.validation_errors or []):
        raise WorkflowError("Fix the highlighted errors before sending this invoice for approval")
    chain = resolve_chain(float(inv.amount_base or 0), load_rules(db))
    inv.approval_chain, inv.current_level = chain, 0
    transition(db, inv, pending_status_for(chain[0]), user_id=user_id, action="SUBMIT_FOR_APPROVAL",
               extra={"chain": chain}, ip=ip)
    _notify(eligible_approvers(db, inv), f"Invoice #{inv.id} needs your approval",
            f"{inv.vendor_name or 'Unknown vendor'} - {inv.currency} {inv.total_amount}\n{notify.invoice_link(inv.id)}")


def submit_reviewed(db: Session, inv: Invoice, user: User, ip: str | None = None) -> None:
    if inv.status != Status.NEEDS_REVIEW:
        raise WorkflowError("Only invoices in review can be submitted")
    if not _can_manage(inv, user):
        raise WorkflowForbidden("You cannot submit this invoice")
    refresh_derived(db, inv)
    start_approval(db, inv, user_id=user.id, ip=ip)


def resubmit(db: Session, inv: Invoice, user: User, ip: str | None = None) -> None:
    if inv.status != Status.REJECTED:
        raise WorkflowError("Only rejected invoices can be resubmitted")
    if not (user.id == inv.uploaded_by or user.role == "ADMIN"):
        raise WorkflowForbidden("Only the uploader can resubmit this invoice")
    refresh_derived(db, inv)
    if inv.duplicate_of_id or blocking(inv.validation_errors or []):
        raise WorkflowError("Fix the highlighted errors before resubmitting")
    transition(db, inv, Status.RESUBMITTED, user_id=user.id, action="RESUBMIT", ip=ip)
    inv.cycle += 1
    start_approval(db, inv, user_id=user.id, ip=ip)


def decide(db: Session, inv: Invoice, user: User, decision: str, comment: str | None = None,
           ip: str | None = None) -> None:
    comment = (comment or "").strip() or None
    if decision == "REJECTED" and not comment:
        raise WorkflowError("A comment is required when rejecting an invoice")

    if inv.status == Status.NEEDS_REVIEW:
        if decision != "REJECTED":
            raise WorkflowError("Submit a reviewed invoice for approval instead of approving it")
        if not _can_manage(inv, user):
            raise WorkflowForbidden("You cannot reject this invoice")
        role, level = "REVIEW", 0
    elif inv.status in PENDING and inv.approval_chain:
        level = inv.current_level
        role = inv.approval_chain[level]
        if inv.status != pending_status_for(role):
            raise WorkflowError("Invoice state is inconsistent, please reload")
        ok, reason = can_user_act(build_context(db, inv, user))
        if not ok:
            raise WorkflowForbidden(reason)
    else:
        raise WorkflowError("This invoice is not waiting for a decision (it may already have been handled)")

    db.add(Approval(invoice_id=inv.id, approver_id=user.id, level=level, cycle=inv.cycle, role=role,
                    decision=decision, comment=comment))
    db.flush()
    audit.log(db, invoice_id=inv.id, user_id=user.id, action="APPROVE" if decision == "APPROVED" else "REJECT",
              new={"level": level, "role": role, "comment": comment}, ip=ip)

    if decision == "REJECTED":
        transition(db, inv, Status.REJECTED, user_id=user.id, extra={"comment": comment}, ip=ip)
        _notify([inv.uploader], f"Invoice #{inv.id} was rejected", f"Reason: {comment}\n{notify.invoice_link(inv.id)}")
        return

    nxt = level + 1
    if nxt < len(inv.approval_chain):
        inv.current_level = nxt
        transition(db, inv, pending_status_for(inv.approval_chain[nxt]), user_id=user.id, ip=ip)
        _notify(eligible_approvers(db, inv), f"Invoice #{inv.id} needs your approval", notify.invoice_link(inv.id))
    else:
        transition(db, inv, Status.APPROVED, user_id=user.id, ip=ip)
        finance = db.execute(select(User).where(User.role == "FINANCE", User.is_active.is_(True))).scalars().all()
        _notify([inv.uploader, *finance], f"Invoice #{inv.id} is fully approved", notify.invoice_link(inv.id))


def mark_paid(db: Session, inv: Invoice, user: User, reference: str | None, ip: str | None = None) -> None:
    if user.role not in ("FINANCE", "ADMIN"):
        raise WorkflowForbidden("Only Finance can mark invoices as paid")
    transition(db, inv, Status.PAID, user_id=user.id, action="MARK_PAID", extra={"reference": reference}, ip=ip)
    inv.paid_at, inv.payment_reference = utcnow(), reference


def request_retry(db: Session, inv: Invoice, user: User, ip: str | None = None) -> None:
    if inv.status != Status.FAILED:
        raise WorkflowError("Only failed extractions can be retried")
    if not _can_manage(inv, user):
        raise WorkflowForbidden("You cannot retry this invoice")
    inv.retry_count = 0
    transition(db, inv, Status.PROCESSING, user_id=user.id, action="RETRY_EXTRACTION", ip=ip)


def inbox(db: Session, user: User, limit: int = 200) -> list[Invoice]:
    candidates = db.execute(select(Invoice).where(Invoice.status.in_(PENDING), visible_filter(user))
                            .order_by(Invoice.pending_since).limit(500)).scalars().all()
    return [i for i in candidates if i.approval_chain and can_user_act(build_context(db, i, user))[0]][:limit]


def apply_edit(inv: Invoice, changes: dict) -> dict:
    """Apply user edits to an invoice; returns {field: [old, new]} for the audit log."""
    diff = {}
    for key, value in changes.items():
        if key == "gstin":
            value = normalize_gstin(value)
        elif key == "currency" and value:
            value = value.upper()
        elif key in ("subtotal", "tax_amount", "total_amount") and value is not None:
            value = Decimal(str(value)).quantize(Decimal("0.01"))
        elif isinstance(value, str):
            value = value.strip() or None
        old = getattr(inv, key)
        if old != value:
            diff[key] = [old, value]
            setattr(inv, key, value)
    return diff


def overdue_candidates(db: Session) -> list[Invoice]:
    now = utcnow()
    cutoff = now - dt.timedelta(hours=settings.reminder_after_hours)
    again = now - dt.timedelta(hours=24)
    return db.execute(select(Invoice).where(
        Invoice.status.in_(PENDING), Invoice.pending_since < cutoff,
        or_(Invoice.last_reminded_at.is_(None), Invoice.last_reminded_at < again))).scalars().all()
