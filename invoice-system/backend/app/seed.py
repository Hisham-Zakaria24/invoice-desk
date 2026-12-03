"""Create the first admin on startup; `python -m app.seed` also adds demo users for local testing."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from .core.config import settings
from .core.database import SessionLocal
from .core.security import hash_password
from .models import User


def ensure_admin(db: Session) -> None:
    if db.execute(select(User.id).limit(1)).first():
        return
    db.add(User(name="Admin", email=settings.first_admin_email.lower(), role="ADMIN",
                password_hash=hash_password(settings.first_admin_password)))
    db.commit()


def seed_demo(db: Session) -> None:
    ensure_admin(db)

    def get_or_make(name, email, role, manager=None):
        u = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
        if not u:
            u = User(name=name, email=email, role=role, password_hash=hash_password("Demo@12345"),
                     manager_id=manager.id if manager else None)
            db.add(u)
            db.flush()
        return u

    manager = get_or_make("Meera Manager", "manager@example.com", "MANAGER")
    get_or_make("Fiona Finance", "finance@example.com", "FINANCE")
    get_or_make("Uday Uploader", "uploader@example.com", "UPLOADER", manager)
    get_or_make("Uma Uploader", "uploader2@example.com", "UPLOADER", manager)
    db.commit()
    print("Demo users ready (password Demo@12345): manager@ finance@ uploader@ uploader2@example.com")


if __name__ == "__main__":
    from .core.database import Base, engine
    from . import models  # noqa: F401
    Base.metadata.create_all(engine)
    with SessionLocal() as s:
        seed_demo(s)
