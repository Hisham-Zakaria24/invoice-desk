import datetime as dt

import pytest

from app.services import approval_logic as al
from app.services import audit_hash
from app.services import extraction as ex
from app.services import state_machine as sm
from app.services import validation as v

TODAY = dt.date(2026, 12, 3)
GOOD_GSTIN = "27AAPFU0939F1ZV"


def good(**kw):
    d = dict(vendor_name="ABC Traders", gstin=GOOD_GSTIN, invoice_number="INV-1", invoice_date="2026-11-20",
             subtotal=10000, tax_amount=1800, total_amount=11800, currency="INR", doc_type="INVOICE")
    d.update(kw)
    return d


def codes(issues):
    return {i.code for i in issues}


# ----- state machine
def test_happy_path_transitions():
    path = ["UPLOADED", "PROCESSING", "EXTRACTED", "PENDING_MANAGER", "PENDING_FINANCE", "APPROVED", "PAID"]
    for a, b in zip(path, path[1:]):
        assert sm.can_transition(a, b)


def test_cannot_skip_or_leave_terminal():
    assert not sm.can_transition("UPLOADED", "APPROVED")
    assert not sm.can_transition("PAID", "REJECTED")
    assert not sm.can_transition("REJECTED", "APPROVED")
    with pytest.raises(sm.InvalidTransition):
        sm.assert_transition("APPROVED", "PENDING_MANAGER")


def test_reject_and_resubmit_cycle():
    assert sm.can_transition("PENDING_FINANCE", "REJECTED")
    assert sm.can_transition("REJECTED", "RESUBMITTED")
    assert sm.can_transition("RESUBMITTED", "PENDING_MANAGER")


# ----- validation
def test_gstin_checksum():
    assert v.gstin_checksum_char(GOOD_GSTIN[:14]) == "V"
    assert codes(v.validate(good(), today=TODAY)) == set()
    assert "GSTIN_CHECKSUM" in codes(v.validate(good(gstin="27AAPFU0939F1ZX"), today=TODAY))
    assert "GSTIN_FORMAT" in codes(v.validate(good(gstin="BADGSTIN"), today=TODAY))


def test_math_mismatch_and_tolerance():
    assert "MATH_MISMATCH" in codes(v.validate(good(total_amount=12000), today=TODAY))
    assert "MATH_MISMATCH" not in codes(v.validate(good(total_amount=11800.5), today=TODAY))


def test_dates():
    assert "DATE_FUTURE" in codes(v.validate(good(invoice_date="2027-01-01"), today=TODAY))
    assert "DATE_TOO_OLD" in codes(v.validate(good(invoice_date="2025-01-01"), today=TODAY))
    assert "MISSING_DATE" in codes(v.validate(good(invoice_date=None), today=TODAY))


def test_credit_note_sign_rules():
    cn = good(doc_type="CREDIT_NOTE", subtotal=-10000, tax_amount=-1800, total_amount=-11800)
    assert codes(v.validate(cn, today=TODAY)) == set()
    assert "AMOUNT_SIGN" in codes(v.validate(good(doc_type="CREDIT_NOTE"), today=TODAY))
    assert "AMOUNT_SIGN" in codes(v.validate(good(total_amount=-5), today=TODAY))


def test_duplicate_and_review_decision():
    issues = v.validate(good(), today=TODAY, is_duplicate=True)
    assert "DUPLICATE_INVOICE" in codes(issues) and v.blocking(issues)
    assert v.needs_review([], 0.79) and not v.needs_review([], 0.93)
    assert v.needs_review(v.validate(good(gstin=None), today=TODAY), 0.99)  # warning routes to review


def test_unknown_currency():
    assert "UNKNOWN_CURRENCY" in codes(v.validate(good(currency="XYZ"), today=TODAY, known_currencies={"INR"}))


# ----- approval chain
def test_chain_bands_are_upper_inclusive():
    assert al.resolve_chain(0) == ["MANAGER"]
    assert al.resolve_chain(10_000) == ["MANAGER"]
    assert al.resolve_chain(10_000.01) == ["MANAGER", "FINANCE"]
    assert al.resolve_chain(100_000) == ["MANAGER", "FINANCE"]
    assert al.resolve_chain(250_000) == ["MANAGER", "FINANCE", "ADMIN"]
    assert al.resolve_chain(-250_000) == ["MANAGER", "FINANCE", "ADMIN"]  # credit notes use abs


def test_custom_rules_and_chain_validation():
    rules = [{"min_amount": 0, "max_amount": None, "chain": ["FINANCE"]}]
    assert al.resolve_chain(5, rules) == ["FINANCE"]
    with pytest.raises(ValueError):
        al.validate_chain(["MANAGER", "MANAGER"])
    with pytest.raises(ValueError):
        al.validate_chain(["INTERN"])


def test_fx():
    assert al.to_base_amount(100, "usd", {"USD": 83.0}) == 8300.0
    with pytest.raises(ValueError):
        al.to_base_amount(1, "JPY", {"USD": 83.0})


def ctx(**kw):
    base = dict(user_id=10, user_role="MANAGER", required_role="MANAGER", uploader_id=1, uploader_manager_id=10)
    base.update(kw)
    return al.ActContext(**base)


def test_permissions():
    assert al.can_user_act(ctx())[0]
    assert not al.can_user_act(ctx(uploader_id=10))[0]                       # conflict of interest
    assert not al.can_user_act(ctx(user_id=11, uploader_manager_id=10))[0]   # not their team
    assert al.can_user_act(ctx(user_id=11, acting_for={10}))[0]              # delegate while manager is out
    assert not al.can_user_act(ctx(required_role="FINANCE", user_role="MANAGER"))[0]
    assert al.can_user_act(ctx(required_role="FINANCE", user_role="FINANCE"))[0]
    assert not al.can_user_act(ctx(required_role="FINANCE", user_role="FINANCE", prior_approver_ids={10}))[0]
    assert al.can_user_act(ctx(user_role="ADMIN", uploader_manager_id=None))[0]  # no manager -> admin covers
    assert not al.can_user_act(ctx(user_role="ADMIN", uploader_manager_id=5))[0]


# ----- extraction parsing
def test_parse_helpers():
    assert ex.parse_amount("₹ 11,800.50") == 11800.5
    assert ex.parse_amount("(500)") == -500
    assert ex.parse_date("20/11/2026") == "2026-11-20"
    assert ex.parse_date("20 Nov 2026") == "2026-11-20"
    assert ex.parse_date("31/02/2026") is None


def test_parse_text_end_to_end():
    text = f"""ABC Traders
Tax Invoice
GSTIN: {GOOD_GSTIN}
Invoice No: INV-2026-045
Date: 20/11/2026
Subtotal: 10,000.00
Total GST: 1,800.00
Grand Total: Rs. 11,800.00"""
    data = ex.normalize(ex.parse_text(text))
    assert data["vendor_name"] == "ABC Traders" and data["invoice_number"] == "INV-2026-045"
    assert data["invoice_date"] == "2026-11-20" and data["total_amount"] == 11800.0
    assert data["gstin"] == GOOD_GSTIN
    assert codes(v.validate(data, today=TODAY)) == set()
    assert ex.compute_confidence(data) > 0.7


def test_confidence_drops_when_fields_missing():
    assert ex.compute_confidence({"vendor_name": "x"}) < 0.3


# ----- audit hash chain
def test_audit_chain_detects_tampering():
    rows, prev = [], audit_hash.GENESIS
    for i in range(1, 4):
        payload = {"action": "X", "n": i}
        h = audit_hash.compute_hash(prev, payload)
        rows.append({"id": i, "prev_hash": prev, "row_hash": h, "payload": payload})
        prev = h
    assert audit_hash.verify_rows(rows) == (True, None)
    rows[1]["payload"]["n"] = 99
    assert audit_hash.verify_rows(rows) == (False, 2)
