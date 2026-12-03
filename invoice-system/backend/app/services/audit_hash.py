"""Hash chaining for the audit log: each row commits to the previous one, so edits are detectable."""
import hashlib
import json

GENESIS = "0" * 64


def to_jsonable(obj):
    return json.loads(json.dumps(obj, default=str))


def compute_hash(prev_hash: str, payload: dict) -> str:
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256((prev_hash + body).encode()).hexdigest()


def verify_rows(rows: list[dict]) -> tuple[bool, int | None]:
    """rows: ordered dicts with id, prev_hash, row_hash, payload. Returns (ok, first_broken_id)."""
    prev = GENESIS
    for r in rows:
        if r["prev_hash"] != prev or compute_hash(prev, r["payload"]) != r["row_hash"]:
            return False, r["id"]
        prev = r["row_hash"]
    return True, None
