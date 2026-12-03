import datetime as dt
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field

Role = Literal["UPLOADER", "MANAGER", "FINANCE", "ADMIN"]


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    email: str
    role: str
    manager_id: Optional[int] = None
    delegate_id: Optional[int] = None
    out_of_office: bool = False
    is_active: bool = True


class UserCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)
    role: Role = "UPLOADER"
    manager_id: Optional[int] = None
    delegate_id: Optional[int] = None


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Optional[str] = Field(None, min_length=1, max_length=120)
    password: Optional[str] = Field(None, min_length=8, max_length=72)
    role: Optional[Role] = None
    manager_id: Optional[int] = None
    delegate_id: Optional[int] = None
    out_of_office: Optional[bool] = None
    is_active: Optional[bool] = None


class SelfUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    out_of_office: Optional[bool] = None
    delegate_id: Optional[int] = None


class DirectoryEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    role: str


class InvoiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    status: str
    doc_type: str
    vendor_id: Optional[int] = None
    vendor_name: Optional[str] = None
    gstin: Optional[str] = None
    invoice_number: Optional[str] = None
    invoice_date: Optional[dt.date] = None
    subtotal: Optional[float] = None
    tax_amount: Optional[float] = None
    total_amount: Optional[float] = None
    currency: str = "INR"
    amount_base: Optional[float] = None
    confidence: Optional[float] = None
    extraction_provider: Optional[str] = None
    validation_errors: list = []
    duplicate_of_id: Optional[int] = None
    approval_chain: list = []
    current_level: int = 0
    cycle: int = 1
    retry_count: int = 0
    original_filename: str
    mime_type: str
    uploaded_by: int
    uploader_name: Optional[str] = None
    created_at: dt.datetime
    updated_at: dt.datetime
    pending_since: Optional[dt.datetime] = None
    approved_at: Optional[dt.datetime] = None
    paid_at: Optional[dt.datetime] = None
    payment_reference: Optional[str] = None


class ApprovalOut(BaseModel):
    id: int
    level: int
    cycle: int
    role: str
    decision: str
    comment: Optional[str] = None
    approver_name: str
    decided_at: dt.datetime


class InvoiceDetail(InvoiceOut):
    approvals: list[ApprovalOut] = []
    available_actions: list[str] = []


class InvoiceList(BaseModel):
    items: list[InvoiceOut]
    total: int
    page: int
    page_size: int


class InvoiceEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vendor_name: Optional[str] = Field(None, max_length=255)
    gstin: Optional[str] = Field(None, max_length=20)
    invoice_number: Optional[str] = Field(None, max_length=100)
    invoice_date: Optional[dt.date] = None
    subtotal: Optional[float] = None
    tax_amount: Optional[float] = None
    total_amount: Optional[float] = None
    currency: Optional[str] = Field(None, min_length=3, max_length=3)
    doc_type: Optional[Literal["INVOICE", "CREDIT_NOTE"]] = None


class DecisionIn(BaseModel):
    comment: Optional[str] = Field(None, max_length=2000)


class PaymentIn(BaseModel):
    payment_reference: Optional[str] = Field(None, max_length=100)


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    invoice_id: Optional[int] = None
    user_id: Optional[int] = None
    user_name: Optional[str] = None
    action: str
    old_value: Optional[dict] = None
    new_value: Optional[dict] = None
    timestamp: dt.datetime


class RuleIn(BaseModel):
    min_amount: float = Field(ge=0)
    max_amount: Optional[float] = Field(None, gt=0)
    chain: list[Literal["MANAGER", "FINANCE", "ADMIN"]]
