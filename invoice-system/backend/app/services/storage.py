"""Local file storage. Swap this class for S3 (boto3) in production; the rest of the app only uses these 3 calls."""
import hashlib
import os
import uuid

from ..core.config import settings

MAGIC = {b"%PDF": "application/pdf", b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg"}
EXT = {"application/pdf": ".pdf", "image/png": ".png", "image/jpeg": ".jpg"}


class UploadError(Exception):
    pass


def sniff_mime(head: bytes) -> str | None:
    for magic, mime in MAGIC.items():
        if head.startswith(magic):
            return mime
    return None


def save_upload(data: bytes) -> tuple[str, str, str]:
    """Returns (path, sha256, mime). Validates real content type, not the client-supplied name."""
    if not data:
        raise UploadError("File is empty")
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise UploadError(f"File is larger than {settings.max_upload_mb} MB")
    mime = sniff_mime(data[:8])
    if not mime:
        raise UploadError("Only PDF, PNG and JPEG files are accepted")
    digest = hashlib.sha256(data).hexdigest()
    os.makedirs(settings.upload_dir, exist_ok=True)
    path = os.path.join(settings.upload_dir, f"{uuid.uuid4().hex}{EXT[mime]}")
    with open(path, "wb") as fh:
        fh.write(data)
    return path, digest, mime


def sha256_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
