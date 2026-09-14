"""Content & Marketing (Storefront) — Reconciled Spec Module 7.1/7.2,
plus the Contact Us submission form (F19).

Ref: Master Plan WP17.
"""
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.i18n import Language
from app.core.redis import get_redis
from app.core.time import utcnow
from app.modules.cms.models import Banner, CmsPage, ContactMessage
from app.modules.cms.schemas import (
    BannerCreateIn,
    BannerUpdateIn,
    CmsPageCreateIn,
    CmsPagePublicOut,
    CmsPageUpdateIn,
    ContactMessageIn,
)

# --- Banners (Module 7.1 / 12.2) --------------------------------------------


def list_active_banners(db: Session) -> list[Banner]:
    """Scheduling needs no cron — just a date-range filter read at
    render time, per the spec's own Technical Implementation note."""
    now = utcnow()
    stmt = (
        select(Banner)
        .where(Banner.is_active.is_(True), Banner.start_date <= now, Banner.end_date >= now)
        .order_by(Banner.sort_order)
    )
    return list(db.execute(stmt).scalars().all())


def list_banners_admin(db: Session) -> list[Banner]:
    return list(db.execute(select(Banner).order_by(Banner.sort_order)).scalars().all())


def get_banner_or_404(db: Session, banner_id: str) -> Banner:
    banner = db.get(Banner, banner_id)
    if banner is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Banner not found")
    return banner


def create_banner(db: Session, payload: BannerCreateIn) -> Banner:
    if payload.end_date < payload.start_date:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "end_date cannot be before start_date")
    banner = Banner(**payload.model_dump())
    db.add(banner)
    db.commit()
    db.refresh(banner)
    return banner


def update_banner(db: Session, banner_id: str, payload: BannerUpdateIn) -> Banner:
    banner = get_banner_or_404(db, banner_id)
    data = payload.model_dump(exclude_unset=True)
    start_date = data.get("start_date", banner.start_date)
    end_date = data.get("end_date", banner.end_date)
    if end_date < start_date:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "end_date cannot be before start_date")
    for field, value in data.items():
        setattr(banner, field, value)
    db.commit()
    db.refresh(banner)
    return banner


def delete_banner(db: Session, banner_id: str) -> None:
    banner = get_banner_or_404(db, banner_id)
    db.delete(banner)
    db.commit()


# --- Static policy pages (Module 7.2) ---------------------------------------


def _resolve_language(page: CmsPage, lang: Language) -> tuple[str, str]:
    """CmsPage's title/content columns are `_en`/`_ta`, not the bare-
    field/`_ta` shape app.core.i18n.localized() assumes — a dedicated
    two-line fallback here is clearer than bending that helper to fit."""
    if lang == "ta" and page.title_ta and page.content_ta:
        return page.title_ta, page.content_ta
    return page.title_en, page.content_en


def get_page_or_404(db: Session, slug: str) -> CmsPage:
    page = db.execute(select(CmsPage).where(CmsPage.slug == slug)).scalar_one_or_none()
    if page is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Page not found")
    return page


def get_public_page(db: Session, slug: str, lang: Language) -> CmsPagePublicOut:
    page = get_page_or_404(db, slug)
    title, content = _resolve_language(page, lang)
    return CmsPagePublicOut(slug=page.slug, title=title, content=content, updated_at=page.updated_at)


def list_pages_admin(db: Session) -> list[CmsPage]:
    return list(db.execute(select(CmsPage).order_by(CmsPage.slug)).scalars().all())


def create_page(db: Session, payload: CmsPageCreateIn) -> CmsPage:
    if db.execute(select(CmsPage).where(CmsPage.slug == payload.slug)).scalar_one_or_none():
        raise HTTPException(status.HTTP_409_CONFLICT, "A page with this slug already exists")
    page = CmsPage(**payload.model_dump())
    db.add(page)
    db.commit()
    db.refresh(page)
    return page


def update_page(db: Session, slug: str, payload: CmsPageUpdateIn) -> CmsPage:
    page = get_page_or_404(db, slug)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(page, field, value)
    db.commit()
    db.refresh(page)
    return page


# --- Contact Us submissions (F19) -------------------------------------------

_CONTACT_RATE_PREFIX = "contact_rate:"
_CONTACT_MAX_PER_EMAIL_PER_WINDOW = 5
_CONTACT_RATE_LIMIT_WINDOW_SECONDS = 3600  # 1 hour


def _check_and_bump_contact_rate_limit(email: str) -> None:
    """Same shape as OTP's own per-phone rate limit (customers/service.py)
    — a public, unauthenticated write endpoint needs *some* abuse guard,
    and this app already has the Redis primitive for exactly this."""
    r = get_redis()
    key = f"{_CONTACT_RATE_PREFIX}{email.lower()}"
    count = r.incr(key)
    if count == 1:
        r.expire(key, _CONTACT_RATE_LIMIT_WINDOW_SECONDS)
    if count > _CONTACT_MAX_PER_EMAIL_PER_WINDOW:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many messages sent. Please try again later."
        )


def submit_contact_message(db: Session, payload: ContactMessageIn) -> ContactMessage:
    _check_and_bump_contact_rate_limit(payload.email)
    contact_message = ContactMessage(**payload.model_dump())
    db.add(contact_message)
    db.commit()
    db.refresh(contact_message)
    return contact_message


def list_contact_messages_admin(db: Session) -> list[ContactMessage]:
    stmt = select(ContactMessage).order_by(ContactMessage.created_at.desc())
    return list(db.execute(stmt).scalars().all())


def get_contact_message_or_404(db: Session, message_id: str) -> ContactMessage:
    contact_message = db.get(ContactMessage, message_id)
    if contact_message is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found")
    return contact_message


def set_contact_message_read(db: Session, message_id: str, is_read: bool) -> ContactMessage:
    contact_message = get_contact_message_or_404(db, message_id)
    contact_message.is_read = is_read
    db.commit()
    db.refresh(contact_message)
    return contact_message


def delete_contact_message(db: Session, message_id: str) -> None:
    contact_message = get_contact_message_or_404(db, message_id)
    db.delete(contact_message)
    db.commit()
