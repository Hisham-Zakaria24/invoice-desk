"""Business validation for extracted invoice data. Pure python."""
import datetime as dt
import re
from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation

GSTIN_RE = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
VALID_STATE_CODES = {f"{i:02d}" for i in range(1, 39)} | {"97", "99"}


@dataclass
class Issue:
    code: str
    message: str
    severity: str  # "error" blocks submission until fixed; "warning" only routes to review

    def to_dict(self) -> dict:
        return asdict(self)


def normalize_gstin(value) -> str | None:
    if not value:
        return None
    cleaned = re.sub(r"[^A-Za-z0-9]", "", str(value)).upper()
    return cleaned or None


def gstin_checksum_char(first14: str) -> str:
    total = 0
    for i, ch in enumerate(first14):
        product = _CHARS.index(ch) * (1 if i % 2 == 0 else 2)
        total += product // 36 + product % 36
    return _CHARS[(36 - total % 36) % 36]


def gstin_issues(gstin: str) -> list[Issue]:
    if not GSTIN_RE.match(gstin):
        return [Issue("GSTIN_FORMAT", "GSTIN format is invalid (expected 15 characters)", "error")]
    out = []
    if gstin[:2] not in VALID_STATE_CODES:
        out.append(Issue("GSTIN_STATE", "GSTIN has an unknown state code", "error"))
    if gstin_checksum_char(gstin[:14]) != gstin[14]:
        out.append(Issue("GSTIN_CHECKSUM", "GSTIN check digit does not match", "error"))
    return out


def _dec(value) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def _date(value) -> dt.date | None:
    if isinstance(value, dt.datetime):
        return value.date()
    if isinstance(value, dt.date):
        return value
    if isinstance(value, str):
        try:
            return dt.date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def validate(
    data: dict,
    *,
    today: dt.date | None = None,
    is_duplicate: bool = False,
    known_currencies: set[str] | None = None,
    max_age_days: int = 365,
    tolerance: Decimal = Decimal("1.00"),
) -> list[Issue]:
    today = today or dt.date.today()
    issues: list[Issue] = []

    if not data.get("invoice_number"):
        issues.append(Issue("MISSING_INVOICE_NUMBER", "Invoice number is missing", "error"))
    if not (data.get("vendor_name") or data.get("gstin")):
        issues.append(Issue("MISSING_VENDOR", "Vendor name or GSTIN is missing", "error"))

    inv_date = _date(data.get("invoice_date"))
    if inv_date is None:
        issues.append(Issue("MISSING_DATE", "Invoice date is missing or unreadable", "error"))
    else:
        if inv_date > today:
            issues.append(Issue("DATE_FUTURE", "Invoice date is in the future", "error"))
        elif (today - inv_date).days > max_age_days:
            issues.append(Issue("DATE_TOO_OLD", f"Invoice is more than {max_age_days} days old", "warning"))

    currency = (data.get("currency") or "INR").upper()
    if known_currencies is not None and currency not in known_currencies:
        issues.append(Issue("UNKNOWN_CURRENCY", f"No exchange rate configured for {currency}", "error"))

    total, subtotal, tax = _dec(data.get("total_amount")), _dec(data.get("subtotal")), _dec(data.get("tax_amount"))
    is_credit = (data.get("doc_type") or "INVOICE") == "CREDIT_NOTE"
    if total is None:
        issues.append(Issue("MISSING_TOTAL", "Total amount is missing", "error"))
    else:
        if total == 0 or (total < 0) != is_credit:
            msg = "Credit notes must have a negative total" if is_credit else "Invoice total must be greater than zero"
            issues.append(Issue("AMOUNT_SIGN", msg, "error"))
        if subtotal is not None and tax is not None and abs(subtotal + tax - total) > tolerance:
            issues.append(Issue("MATH_MISMATCH", f"Subtotal + tax ({subtotal + tax}) does not equal total ({total})", "error"))
        if subtotal not in (None, 0) and tax is not None and not is_credit and abs(tax / subtotal) > Decimal("0.40"):
            issues.append(Issue("TAX_RATE_SUSPICIOUS", "Tax is more than 40% of the subtotal", "warning"))

    gstin = normalize_gstin(data.get("gstin"))
    if gstin:
        issues.extend(gstin_issues(gstin))
    elif currency == "INR":
        issues.append(Issue("MISSING_GSTIN", "No GSTIN found on an INR invoice", "warning"))

    if is_duplicate:
        issues.append(Issue("DUPLICATE_INVOICE", "An invoice with this vendor and number already exists", "error"))
    return issues


def needs_review(issues: list[Issue], confidence: float | None, threshold: float = 0.80) -> bool:
    return bool(issues) or confidence is None or confidence < threshold


def blocking(issues: list[dict] | list[Issue]) -> list:
    return [i for i in issues if (i["severity"] if isinstance(i, dict) else i.severity) == "error"]
