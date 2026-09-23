"""Cloudinary upload wrapper.

Ref: Master Plan WP04-T17 — "Bulk image upload from the product editor."
A thin wrapper so the rest of the app depends on this module, not the
`cloudinary` SDK directly — swapping media providers later touches one file.
"""
import cloudinary
import cloudinary.uploader
from fastapi import HTTPException, UploadFile, status

from app.core.config import get_settings

_configured = False

# A pentest pass found the return-request and review photo uploads
# (unlike customers/router.py's avatar upload, which already checks this)
# had no content-type or size check before reading the whole file into
# memory and handing it to Cloudinary — DoS-shaped (an unbounded read),
# and happy to store a 12MB `.exe` renamed to look like a photo. Same
# 5MB-image cap as the avatar upload; shared here so every caller gets
# the same check instead of three slightly-different copies of it.
MAX_UPLOAD_IMAGE_SIZE_BYTES = 5 * 1024 * 1024


async def read_and_validate_image_upload(
    file: UploadFile, *, max_size_bytes: int = MAX_UPLOAD_IMAGE_SIZE_BYTES
) -> bytes:
    """Reads at most `max_size_bytes + 1` bytes — an oversized upload is
    never fully buffered just to reject it — and rejects anything whose
    declared content-type isn't `image/*` before that read even starts."""
    if file.content_type is None or not file.content_type.startswith("image/"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "File must be an image")
    contents = await file.read(max_size_bytes + 1)
    if len(contents) > max_size_bytes:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"Image must be {max_size_bytes // (1024 * 1024)}MB or smaller"
        )
    return contents


def _ensure_configured() -> None:
    global _configured
    if _configured:
        return
    settings = get_settings()
    cloudinary.config(
        cloud_name=settings.CLOUDINARY_CLOUD_NAME,
        api_key=settings.CLOUDINARY_API_KEY,
        api_secret=settings.CLOUDINARY_API_SECRET,
        secure=True,
    )
    _configured = True


def upload_image(file_bytes: bytes, *, folder: str) -> str:
    """Uploads raw image bytes and returns the resulting secure URL."""
    _ensure_configured()
    result = cloudinary.uploader.upload(file_bytes, folder=folder, resource_type="image")
    return result["secure_url"]
