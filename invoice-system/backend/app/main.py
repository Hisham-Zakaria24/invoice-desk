import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from . import models  # noqa: F401  (register tables)
from .core.config import settings
from .core.database import Base, SessionLocal, engine
from .routers import admin, auth, dashboard, invoices, reports
from .seed import ensure_admin

log = logging.getLogger("invoice")


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.secret_key == "change-me-in-production":
        log.warning("SECRET_KEY is the default value. Set a long random SECRET_KEY before deploying.")
    Base.metadata.create_all(engine)  # use Alembic migrations once the schema stabilises
    with SessionLocal() as db:
        ensure_admin(db)
    yield


app = FastAPI(title="Smart Invoice Processing API", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    return response


for r in (auth.router, invoices.router, dashboard.router, reports.router, admin.router):
    app.include_router(r, prefix="/api")


@app.get("/api/health")
def health():
    return {"status": "ok"}
