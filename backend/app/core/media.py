"""Cloudinary upload wrapper.

Ref: Master Plan WP04-T17 — "Bulk image upload from the product editor."
A thin wrapper so the rest of the app depends on this module, not the
`cloudinary` SDK directly — swapping media providers later touches one file.
"""
import cloudinary
import cloudinary.uploader

from app.core.config import get_settings

_configured = False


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
