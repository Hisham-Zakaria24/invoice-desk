import csv
import io
import datetime as dt
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.orm import Session

from ..core.database import get_db
from ..core.deps import client_ip, require_role
from ..models import Invoice, User
from ..services import audit
from .invoices import filtered_query

router = APIRouter(prefix="/reports", tags=["reports"])

COLUMNS = ["id", "status", "doc_type", "vendor_name", "gstin", "invoice_number", "invoice_date", "currency",
           "subtotal", "tax_amount", "total_amount", "amount_base", "uploader", "created_at", "approved_at",
           "paid_at", "payment_reference"]


def safe_cell(value):
    """Stop spreadsheet formula injection: text starting with = + - @ would otherwise run as a formula in Excel."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def row_values(inv: Invoice) -> list:
    vals = []
    for c in COLUMNS:
        v = inv.uploader.name if c == "uploader" else getattr(inv, c)
        vals.append(safe_cell(v.isoformat() if isinstance(v, (dt.date, dt.datetime)) else (float(v) if hasattr(v, "as_tuple") else v)))
    return vals


@router.get("/export")
def export(request: Request, format: str = Query("csv", pattern="^(csv|xlsx)$"), status: Optional[str] = None,
           vendor_id: Optional[int] = None, q: Optional[str] = None, date_from: Optional[dt.date] = None,
           date_to: Optional[dt.date] = None, db: Session = Depends(get_db),
           user: User = Depends(require_role("FINANCE", "ADMIN"))):
    rows = db.execute(filtered_query(user, status, vendor_id, q, date_from, date_to)
                      .order_by(Invoice.created_at.desc()).limit(50_000)).scalars().all()
    audit.log(db, invoice_id=None, user_id=user.id, action="EXPORT",
              new={"format": format, "rows": len(rows), "status": status, "q": q}, ip=client_ip(request))
    db.commit()
    stamp = dt.date.today().isoformat()

    if format == "xlsx":
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.title = "Invoices"
        ws.append(COLUMNS)
        for r in rows:
            ws.append(row_values(r))
        buf = io.BytesIO()
        wb.save(buf)
        return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="invoices-{stamp}.xlsx"'})

    def stream():
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(COLUMNS)
        yield buf.getvalue()
        for r in rows:
            buf.seek(0), buf.truncate()
            w.writerow(row_values(r))
            yield buf.getvalue()

    return StreamingResponse(stream(), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="invoices-{stamp}.csv"'})
