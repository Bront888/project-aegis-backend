import re
import secrets
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import Response
from pydantic import BaseModel

from app import config
from app.models import User
from app.security import get_current_active_user
from app.storage import FileNotFound, Storage, StorageError, get_storage

router = APIRouter(prefix="/uploads", tags=["Uploads"])

# Detected from file content, never from the client's filename or MIME type.
_SIGNATURES = (
    (b"%PDF-", "application/pdf", ".pdf"),
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
)
_PURPOSES = {"document": "docs", "profile_picture": "avatars"}
_KEY_RE = re.compile(r"^(docs|avatars)/[0-9a-f]{32}\.(pdf|jpg|png)$")

# Sign-up uploads happen before an account exists, so the endpoint is public.
# Basic per-IP throttle (per process) limits abuse; put a real rate limiter
# or WAF in front for production.
_WINDOW_SECONDS = 600
_MAX_PER_WINDOW = 30
_hits: dict[str, deque] = defaultdict(deque)


def _throttle(request: Request) -> None:
    ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    hits = _hits[ip]
    while hits and now - hits[0] > _WINDOW_SECONDS:
        hits.popleft()
    if len(hits) >= _MAX_PER_WINDOW:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many uploads, try again later")
    hits.append(now)


def _sniff(data: bytes) -> tuple[str, str]:
    for magic, content_type, ext in _SIGNATURES:
        if data.startswith(magic):
            return content_type, ext
    raise HTTPException(
        status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Only PDF, JPEG and PNG files are allowed"
    )


class UploadResponse(BaseModel):
    reference: str
    content_type: str
    size: int


@router.post("", response_model=UploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_file(
    request: Request,
    file: UploadFile = File(...),
    purpose: str = Form("document"),
    storage: Storage = Depends(get_storage),
):
    _throttle(request)
    if purpose not in _PURPOSES:
        raise HTTPException(422, "Unknown upload purpose")

    data = await file.read(config.MAX_UPLOAD_BYTES + 1)
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File is too large")
    if not data:
        raise HTTPException(422, "File is empty")

    content_type, ext = _sniff(data)
    if purpose == "profile_picture" and content_type == "application/pdf":
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Profile pictures must be images")

    key = f"{_PURPOSES[purpose]}/{secrets.token_hex(16)}{ext}"
    try:
        storage.save(key, data, content_type)
    except StorageError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Could not store the file") from exc

    return UploadResponse(reference=key, content_type=content_type, size=len(data))


@router.get("/{prefix}/{name}")
def download_file(
    prefix: str,
    name: str,
    current_user: User = Depends(get_current_active_user),
    storage: Storage = Depends(get_storage),
):
    key = f"{prefix}/{name}"
    if not _KEY_RE.match(key):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found")
    # Identity and licence documents: admins only. Avatars: any signed-in user.
    if prefix == "docs" and current_user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")
    try:
        data, content_type = storage.load(key)
    except FileNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "File not found") from exc
    except StorageError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Could not read the file") from exc
    return Response(
        content=data,
        media_type=content_type,
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )
