"""Invoice lifecycle. Pure python: no DB, no framework, easy to test."""


class Status:
    UPLOADED = "UPLOADED"
    PROCESSING = "PROCESSING"
    EXTRACTED = "EXTRACTED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    PENDING_MANAGER = "PENDING_MANAGER"
    PENDING_FINANCE = "PENDING_FINANCE"
    PENDING_ADMIN = "PENDING_ADMIN"
    APPROVED = "APPROVED"
    PAID = "PAID"
    REJECTED = "REJECTED"
    RESUBMITTED = "RESUBMITTED"
    FAILED = "FAILED"


PENDING = {Status.PENDING_MANAGER, Status.PENDING_FINANCE, Status.PENDING_ADMIN}
APPROVER_ROLES = ("MANAGER", "FINANCE", "ADMIN")

ALLOWED: dict[str, set[str]] = {
    Status.UPLOADED: {Status.PROCESSING},
    Status.PROCESSING: {Status.EXTRACTED, Status.FAILED},
    Status.FAILED: {Status.PROCESSING},
    Status.EXTRACTED: {Status.NEEDS_REVIEW} | PENDING,
    Status.NEEDS_REVIEW: {Status.REJECTED} | PENDING,
    Status.PENDING_MANAGER: {Status.PENDING_FINANCE, Status.PENDING_ADMIN, Status.APPROVED, Status.REJECTED},
    Status.PENDING_FINANCE: {Status.PENDING_ADMIN, Status.APPROVED, Status.REJECTED},
    Status.PENDING_ADMIN: {Status.APPROVED, Status.REJECTED},
    Status.APPROVED: {Status.PAID},
    Status.REJECTED: {Status.RESUBMITTED},
    Status.RESUBMITTED: PENDING,
    Status.PAID: set(),
}


class InvalidTransition(Exception):
    pass


def can_transition(current: str, new: str) -> bool:
    return new in ALLOWED.get(current, set())


def assert_transition(current: str, new: str) -> None:
    if not can_transition(current, new):
        raise InvalidTransition(f"Cannot move invoice from {current} to {new}")


def pending_status_for(role: str) -> str:
    if role not in APPROVER_ROLES:
        raise ValueError(f"Unknown approver role: {role}")
    return f"PENDING_{role}"
