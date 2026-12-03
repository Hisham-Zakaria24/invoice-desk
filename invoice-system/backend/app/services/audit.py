from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..models import AuditLog, utcnow
from . import audit_hash


def _ts(ts) -> str:
    import datetime as dt
    return ts.astimezone(dt.timezone.utc).isoformat()


def _payload(*, invoice_id, user_id, action, old, new, ip, ts) -> dict:
    return {"invoice_id": invoice_id, "user_id": user_id, "action": action, "old": old, "new": new, "ip": ip, "ts": _ts(ts)}


def log(db: Session, *, invoice_id: int | None, user_id: int | None, action: str,
        old=None, new=None, ip: str | None = None) -> AuditLog:
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(7342001)"))  # serialise so the hash chain stays linear
    prev = db.execute(select(AuditLog.row_hash).order_by(AuditLog.id.desc()).limit(1)).scalar() or audit_hash.GENESIS
    old, new = audit_hash.to_jsonable(old), audit_hash.to_jsonable(new)
    ts = utcnow()
    entry = AuditLog(invoice_id=invoice_id, user_id=user_id, action=action, old_value=old, new_value=new,
                     ip_address=ip, prev_hash=prev, timestamp=ts,
                     row_hash=audit_hash.compute_hash(prev, _payload(invoice_id=invoice_id, user_id=user_id,
                                                                     action=action, old=old, new=new, ip=ip, ts=ts)))
    db.add(entry)
    db.flush()
    return entry


def verify_chain(db: Session) -> tuple[bool, int | None, int]:
    rows, count = [], 0
    for r in db.execute(select(AuditLog).order_by(AuditLog.id)).scalars():
        count += 1
        rows.append({"id": r.id, "prev_hash": r.prev_hash, "row_hash": r.row_hash,
                     "payload": _payload(invoice_id=r.invoice_id, user_id=r.user_id, action=r.action,
                                         old=r.old_value, new=r.new_value, ip=r.ip_address, ts=r.timestamp)})
    ok, broken = audit_hash.verify_rows(rows)
    return ok, broken, count
