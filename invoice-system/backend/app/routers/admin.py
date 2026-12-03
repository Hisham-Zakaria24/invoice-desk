from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..core.database import get_db
from ..core.deps import client_ip, require_role
from ..core.security import hash_password
from ..models import ApprovalRule, AuditLog, User
from ..schemas import AuditOut, RuleIn, UserCreate, UserOut, UserUpdate
from ..services import approval_logic, audit
from ..services.workflow import load_rules

router = APIRouter(tags=["admin"])
admin_only = require_role("ADMIN")


# ----- users
@router.get("/users", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db), _: User = Depends(admin_only)):
    return db.execute(select(User).order_by(User.name)).scalars().all()


def _check_refs(db: Session, manager_id, delegate_id, self_id=None):
    for label, uid in (("manager", manager_id), ("backup", delegate_id)):
        if uid is not None:
            u = db.get(User, uid)
            if not u or not u.is_active or uid == self_id:
                raise HTTPException(400, f"Invalid {label} selected")


@router.post("/users", response_model=UserOut, status_code=201)
def create_user(body: UserCreate, request: Request, db: Session = Depends(get_db), admin: User = Depends(admin_only)):
    email = body.email.lower()
    if db.execute(select(User.id).where(User.email == email)).scalar():
        raise HTTPException(409, "A user with this email already exists")
    _check_refs(db, body.manager_id, body.delegate_id)
    user = User(name=body.name, email=email, password_hash=hash_password(body.password), role=body.role,
                manager_id=body.manager_id, delegate_id=body.delegate_id)
    db.add(user)
    db.flush()
    audit.log(db, invoice_id=None, user_id=admin.id, action="USER_CREATED",
              new={"user_id": user.id, "email": email, "role": body.role}, ip=client_ip(request))
    db.commit()
    return user


@router.patch("/users/{user_id}", response_model=UserOut)
def update_user(user_id: int, body: UserUpdate, request: Request, db: Session = Depends(get_db),
                admin: User = Depends(admin_only)):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    data = body.model_dump(exclude_unset=True)
    if user.id == admin.id and (data.get("is_active") is False or data.get("role", "ADMIN") != "ADMIN"):
        raise HTTPException(400, "You cannot remove your own admin access")
    _check_refs(db, data.get("manager_id"), data.get("delegate_id"), user.id)
    changed = {}
    for k, v in data.items():
        if k == "password":
            user.password_hash = hash_password(v)
            changed[k] = "reset"
        else:
            if getattr(user, k) != v:
                changed[k] = v
            setattr(user, k, v)
    audit.log(db, invoice_id=None, user_id=admin.id, action="USER_UPDATED", new={"user_id": user.id, **changed},
              ip=client_ip(request))
    db.commit()
    return user


# ----- approval rules
@router.get("/rules")
def get_rules(db: Session = Depends(get_db), _: User = Depends(admin_only)):
    return load_rules(db)


@router.put("/rules")
def put_rules(body: list[RuleIn], request: Request, db: Session = Depends(get_db), admin: User = Depends(admin_only)):
    """Replace all rules. Bands must be contiguous, start at 0 and end with no upper limit."""
    bands = sorted(body, key=lambda r: r.min_amount)
    if not bands or bands[0].min_amount != 0 or bands[-1].max_amount is not None:
        raise HTTPException(400, "Rules must start at 0 and the last rule must have no maximum")
    for a, b in zip(bands, bands[1:]):
        if a.max_amount is None or a.max_amount != b.min_amount:
            raise HTTPException(400, "Rules must be contiguous: each maximum must equal the next minimum")
    try:
        for b in bands:
            approval_logic.validate_chain(list(b.chain))
    except ValueError as e:
        raise HTTPException(400, str(e))
    db.execute(delete(ApprovalRule))
    for b in bands:
        db.add(ApprovalRule(min_amount=b.min_amount, max_amount=b.max_amount, chain=list(b.chain)))
    audit.log(db, invoice_id=None, user_id=admin.id, action="RULES_UPDATED",
              new={"rules": [r.model_dump() for r in bands]}, ip=client_ip(request))
    db.commit()
    return load_rules(db)


# ----- audit log
@router.get("/audit-logs", response_model=list[AuditOut])
def audit_logs(invoice_id: Optional[int] = None, user_id: Optional[int] = None, action: Optional[str] = None,
               limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0), db: Session = Depends(get_db),
               _: User = Depends(require_role("FINANCE", "ADMIN"))):
    stmt = select(AuditLog, User.name).outerjoin(User, User.id == AuditLog.user_id)
    if invoice_id:
        stmt = stmt.where(AuditLog.invoice_id == invoice_id)
    if user_id:
        stmt = stmt.where(AuditLog.user_id == user_id)
    if action:
        stmt = stmt.where(AuditLog.action == action.upper())
    rows = db.execute(stmt.order_by(AuditLog.id.desc()).limit(limit).offset(offset)).all()
    return [AuditOut(id=a.id, invoice_id=a.invoice_id, user_id=a.user_id, user_name=n or "System", action=a.action,
                     old_value=a.old_value, new_value=a.new_value, timestamp=a.timestamp) for a, n in rows]


@router.get("/audit-logs/verify")
def verify_audit(db: Session = Depends(get_db), _: User = Depends(admin_only)):
    ok, broken_id, count = audit.verify_chain(db)
    return {"ok": ok, "entries_checked": count, "first_broken_id": broken_id}
