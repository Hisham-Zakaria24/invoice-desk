import datetime as dt

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.config import settings
from ..core.database import get_db
from ..core.deps import get_current_user
from ..models import Invoice, User, Vendor, utcnow
from ..services import workflow
from ..services.state_machine import PENDING

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def _months_back(n: int) -> list[dt.date]:
    today, out = utcnow().date().replace(day=1), []
    y, m = today.year, today.month
    for _ in range(n):
        out.append(dt.date(y, m, 1))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out[::-1]


@router.get("/summary")
def summary(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    vis = workflow.visible_filter(user)
    counts = dict(db.execute(select(Invoice.status, func.count()).where(vis).group_by(Invoice.status)).all())

    months = _months_back(12)
    month = func.date_trunc("month", Invoice.invoice_date)
    spend_rows = db.execute(select(month, func.coalesce(func.sum(Invoice.amount_base), 0)).where(
        vis, Invoice.status.in_(["APPROVED", "PAID"]), Invoice.invoice_date >= months[0]).group_by(month)).all()
    spend = {r[0].date() if hasattr(r[0], "date") else r[0]: float(r[1]) for r in spend_rows}

    top = db.execute(select(Vendor.name, func.sum(Invoice.amount_base).label("total"), func.count())
                     .select_from(Invoice).join(Vendor, Vendor.id == Invoice.vendor_id)
                     .where(vis, Invoice.status.in_(["APPROVED", "PAID"]))
                     .group_by(Vendor.name).order_by(func.sum(Invoice.amount_base).desc()).limit(5)).all()

    avg_hours = db.execute(select(func.avg(func.extract("epoch", Invoice.approved_at - Invoice.created_at)) / 3600)
                           .where(vis, Invoice.approved_at.is_not(None))).scalar()
    overdue_cutoff = utcnow() - dt.timedelta(hours=settings.reminder_after_hours)
    overdue = db.execute(select(func.count()).where(vis, Invoice.status.in_(PENDING),
                                                    Invoice.pending_since < overdue_cutoff)).scalar_one()
    return {
        "base_currency": settings.base_currency,
        "status_counts": counts,
        "awaiting_me": len(workflow.inbox(db, user)),
        "overdue_count": overdue,
        "avg_approval_hours": round(float(avg_hours), 1) if avg_hours is not None else None,
        "monthly_spend": [{"month": m.isoformat(), "total": spend.get(m, 0.0)} for m in months],
        "top_vendors": [{"name": n, "total": float(t), "invoices": c} for n, t, c in top],
    }
