import datetime as dt
from decimal import Decimal
from typing import Optional

from sqlalchemy import (JSON, DDL, Boolean, DateTime, Float, ForeignKey, Index, Integer, Numeric, String, Text,
                        event, text)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .core.database import Base


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


TS = DateTime(timezone=True)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="UPLOADER")  # UPLOADER | MANAGER | FINANCE | ADMIN
    manager_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    delegate_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    out_of_office: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[Optional[dt.datetime]] = mapped_column(TS, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)


class Vendor(Base):
    __tablename__ = "vendors"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    name_normalized: Mapped[str] = mapped_column(String(255), index=True)
    gstin: Mapped[Optional[str]] = mapped_column(String(15), unique=True, nullable=True)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)  # new vendors start as "pending verification"
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)


class Invoice(Base):
    __tablename__ = "invoices"
    __table_args__ = (
        # DB-level duplicate guard. Rows flagged as duplicates are exempt so they can be stored, reviewed and rejected.
        Index("uq_vendor_invoice_number", "vendor_id", "invoice_number", unique=True,
              postgresql_where=text("duplicate_of_id IS NULL")),
        Index("ix_invoices_status_created", "status", "created_at"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    status: Mapped[str] = mapped_column(String(20), default="UPLOADED", index=True)
    doc_type: Mapped[str] = mapped_column(String(15), default="INVOICE")
    vendor_id: Mapped[Optional[int]] = mapped_column(ForeignKey("vendors.id"), nullable=True, index=True)
    vendor_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    gstin: Mapped[Optional[str]] = mapped_column(String(15), nullable=True)
    invoice_number: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, index=True)
    invoice_date: Mapped[Optional[dt.date]] = mapped_column(nullable=True)
    subtotal: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    tax_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    total_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    amount_base: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)  # in base currency

    file_path: Mapped[str] = mapped_column(String(500))
    file_hash: Mapped[str] = mapped_column(String(64), unique=True)
    original_filename: Mapped[str] = mapped_column(String(255))
    mime_type: Mapped[str] = mapped_column(String(50))

    extracted_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    extraction_provider: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    validation_errors: Mapped[list] = mapped_column(JSON, default=list)
    duplicate_of_id: Mapped[Optional[int]] = mapped_column(ForeignKey("invoices.id"), nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)

    approval_chain: Mapped[list] = mapped_column(JSON, default=list)  # e.g. ["MANAGER","FINANCE"]
    current_level: Mapped[int] = mapped_column(Integer, default=0)
    cycle: Mapped[int] = mapped_column(Integer, default=1)  # increments on each resubmission

    uploaded_by: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)
    updated_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow, onupdate=utcnow)
    pending_since: Mapped[Optional[dt.datetime]] = mapped_column(TS, nullable=True)
    last_reminded_at: Mapped[Optional[dt.datetime]] = mapped_column(TS, nullable=True)
    approved_at: Mapped[Optional[dt.datetime]] = mapped_column(TS, nullable=True)
    paid_at: Mapped[Optional[dt.datetime]] = mapped_column(TS, nullable=True)
    payment_reference: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    uploader: Mapped["User"] = relationship(foreign_keys=[uploaded_by], lazy="joined")
    approvals: Mapped[list["Approval"]] = relationship(order_by="Approval.id", back_populates="invoice")


class Approval(Base):
    __tablename__ = "approvals"
    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id"), index=True)
    approver_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    level: Mapped[int] = mapped_column(Integer)
    cycle: Mapped[int] = mapped_column(Integer, default=1)
    role: Mapped[str] = mapped_column(String(20))
    decision: Mapped[str] = mapped_column(String(10))  # APPROVED | REJECTED
    comment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    decided_at: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)

    invoice: Mapped["Invoice"] = relationship(back_populates="approvals")
    approver: Mapped["User"] = relationship(lazy="joined")


class ApprovalRule(Base):
    __tablename__ = "approval_rules"
    id: Mapped[int] = mapped_column(primary_key=True)
    min_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    max_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(14, 2), nullable=True)  # None = no upper limit
    chain: Mapped[list] = mapped_column(JSON)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[Optional[int]] = mapped_column(ForeignKey("invoices.id"), nullable=True, index=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)  # NULL = system
    action: Mapped[str] = mapped_column(String(40))
    old_value: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    new_value: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    ip_address: Mapped[Optional[str]] = mapped_column(String(45), nullable=True)
    prev_hash: Mapped[str] = mapped_column(String(64))
    row_hash: Mapped[str] = mapped_column(String(64))
    timestamp: Mapped[dt.datetime] = mapped_column(TS, default=utcnow)


# Append-only audit table: the database itself refuses UPDATE / DELETE (PostgreSQL).
event.listen(AuditLog.__table__, "after_create", DDL(
    "CREATE OR REPLACE FUNCTION audit_logs_immutable() RETURNS trigger AS $$ "
    "BEGIN RAISE EXCEPTION 'audit_logs is append-only'; END; $$ LANGUAGE plpgsql"
).execute_if(dialect="postgresql"))
event.listen(AuditLog.__table__, "after_create", DDL(
    "CREATE TRIGGER audit_logs_no_change BEFORE UPDATE OR DELETE ON audit_logs "
    "FOR EACH ROW EXECUTE FUNCTION audit_logs_immutable()"
).execute_if(dialect="postgresql"))
