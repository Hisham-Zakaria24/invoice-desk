"""Approval chain rules and permission checks. Pure python."""
from dataclasses import dataclass, field

from .state_machine import APPROVER_ROLES

DEFAULT_RULES = [
    {"min_amount": 0, "max_amount": 10_000, "chain": ["MANAGER"]},
    {"min_amount": 10_000, "max_amount": 100_000, "chain": ["MANAGER", "FINANCE"]},
    {"min_amount": 100_000, "max_amount": None, "chain": ["MANAGER", "FINANCE", "ADMIN"]},
]


def to_base_amount(amount: float, currency: str, fx_rates: dict[str, float]) -> float:
    rate = fx_rates.get((currency or "").upper())
    if rate is None:
        raise ValueError(f"No exchange rate for currency {currency!r}")
    return round(float(amount) * rate, 2)


def validate_chain(chain: list[str]) -> list[str]:
    if not chain:
        raise ValueError("Approval chain cannot be empty")
    if len(set(chain)) != len(chain):
        raise ValueError("Approval chain cannot repeat a role")
    for role in chain:
        if role not in APPROVER_ROLES:
            raise ValueError(f"Invalid role in chain: {role}")
    return chain


def resolve_chain(amount_base: float, rules: list[dict] | None = None) -> list[str]:
    """Rules are contiguous bands: the first band whose max covers the amount wins
    (upper bound inclusive, so 10,000 is still the lowest band)."""
    bands = sorted(rules or DEFAULT_RULES, key=lambda r: float(r["min_amount"]))
    amount = abs(float(amount_base))
    for band in bands:
        mx = band.get("max_amount")
        if mx is None or amount <= float(mx):
            return validate_chain(list(band["chain"]))
    return validate_chain(list(bands[-1]["chain"]))


@dataclass
class ActContext:
    user_id: int
    user_role: str
    required_role: str
    uploader_id: int | None
    uploader_manager_id: int | None
    prior_approver_ids: set[int] = field(default_factory=set)
    acting_for: set[int] = field(default_factory=set)  # managers (out of office) who delegated to this user


def can_user_act(c: ActContext) -> tuple[bool, str]:
    if c.uploader_id is not None and c.uploader_id == c.user_id:
        return False, "You cannot approve or reject an invoice you uploaded"
    if c.user_id in c.prior_approver_ids:
        return False, "You already approved this invoice at an earlier level"

    if c.required_role == "MANAGER":
        mgr = c.uploader_manager_id
        if mgr is not None and (c.user_id == mgr or mgr in c.acting_for):
            return True, ""
        if mgr is None and c.user_role == "ADMIN":
            return True, ""
        return False, "Only the uploader's manager (or their delegate) can act at this level"

    if c.user_role == c.required_role:
        return True, ""
    return False, f"This step needs a {c.required_role.title()} user"
