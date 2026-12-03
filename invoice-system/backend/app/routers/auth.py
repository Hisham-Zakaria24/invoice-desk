import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.config import settings
from ..core.database import get_db
from ..core.deps import client_ip, get_current_user
from ..core.security import create_access_token, verify_password
from ..models import User, utcnow
from ..schemas import DirectoryEntry, SelfUpdate, TokenOut, UserOut
from ..services import audit

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenOut)
def login(request: Request, form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.execute(select(User).where(User.email == form.username.strip().lower())).scalar_one_or_none()
    now = utcnow()
    if user and user.locked_until and user.locked_until > now:
        raise HTTPException(429, "Too many failed attempts. Try again in a few minutes.")
    if not user or not user.is_active or not verify_password(form.password, user.password_hash):
        if user:
            user.failed_attempts += 1
            if user.failed_attempts >= settings.max_failed_logins:
                user.locked_until = now + dt.timedelta(minutes=settings.lockout_minutes)
                user.failed_attempts = 0
                audit.log(db, invoice_id=None, user_id=user.id, action="LOGIN_LOCKED", ip=client_ip(request))
            db.commit()
        raise HTTPException(401, "Incorrect email or password")
    user.failed_attempts, user.locked_until = 0, None
    audit.log(db, invoice_id=None, user_id=user.id, action="LOGIN", ip=client_ip(request))
    db.commit()
    return TokenOut(access_token=create_access_token(user.id, user.role))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.patch("/me", response_model=UserOut)
def update_me(body: SelfUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Managers can mark themselves out of office and pick a backup approver."""
    data = body.model_dump(exclude_unset=True)
    if data.get("delegate_id") is not None:
        backup = db.get(User, data["delegate_id"])
        if not backup or not backup.is_active or backup.id == user.id:
            raise HTTPException(400, "Choose another active user as your backup")
    if data.get("out_of_office") and not (data.get("delegate_id") or user.delegate_id):
        raise HTTPException(400, "Choose a backup approver before going out of office")
    for k, v in data.items():
        setattr(user, k, v)
    audit.log(db, invoice_id=None, user_id=user.id, action="PROFILE_UPDATED", new=data)
    db.commit()
    return user


@router.get("/directory", response_model=list[DirectoryEntry])
def directory(db: Session = Depends(get_db), _: User = Depends(get_current_user)):
    return db.execute(select(User).where(User.is_active.is_(True)).order_by(User.name)).scalars().all()
