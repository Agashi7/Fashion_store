"""Content & Marketing (Storefront) — Reconciled Spec Module 7.1/7.2,
plus the Contact Us submission form (F19).

Ref: Master Plan WP17.
"""
from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.i18n import Language
from app.core.rate_limit import bump_and_check
from app.core.time import to_naive_utc, utcnow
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
    # Pydantic parses an ISO string ending in "Z" (what the admin editor
    # always sends) into a tz-aware datetime; the DB column is naive UTC.
    # Normalizing both sides here before comparing/storing closes a
    # pentest-found crash and a ~5.5h IST display drift — see
    # to_naive_utc's own docstring.
    start_date = to_naive_utc(payload.start_date)
    end_date = to_naive_utc(payload.end_date)
    if end_date < start_date:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "end_date cannot be before start_date")
    data = payload.model_dump()
    data["start_date"] = start_date
    data["end_date"] = end_date
    banner = Banner(**data)
    db.add(banner)
    db.flush()  # RBAC-3: caller (router) commits this together with its audit row
    db.refresh(banner)
    return banner


def update_banner(db: Session, banner_id: str, payload: BannerUpdateIn) -> Banner:
    banner = get_banner_or_404(db, banner_id)
    data = payload.model_dump(exclude_unset=True)
    if "start_date" in data:
        data["start_date"] = to_naive_utc(data["start_date"])
    if "end_date" in data:
        data["end_date"] = to_naive_utc(data["end_date"])
    start_date = data.get("start_date", banner.start_date)
    end_date = data.get("end_date", banner.end_date)
    if end_date < start_date:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "end_date cannot be before start_date")
    for field, value in data.items():
        setattr(banner, field, value)
    db.flush()  # RBAC-3
    db.refresh(banner)
    return banner


def delete_banner(db: Session, banner_id: str) -> None:
    banner = get_banner_or_404(db, banner_id)
    db.delete(banner)
    db.flush()  # RBAC-3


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
    db.flush()  # RBAC-3: caller (router) commits this together with its audit row
    db.refresh(page)
    return page


def update_page(db: Session, slug: str, payload: CmsPageUpdateIn) -> CmsPage:
    page = get_page_or_404(db, slug)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(page, field, value)
    db.flush()  # RBAC-3
    db.refresh(page)
    return page


# --- Contact Us submissions (F19) -------------------------------------------

_CONTACT_RATE_PREFIX = "contact_rate:"
_CONTACT_MAX_PER_EMAIL_PER_WINDOW = 5
# A pentest pass found the per-email limit above was the *only* guard on
# this public, unauthenticated form — `email` is entirely caller-
# supplied, so rotating it on every submission (free for a scripted
# attacker; the real form never does this) bypassed it completely. This
# second, coarser limit keyed on the request's own IP catches that —
# same pairing analytics/service.py already uses for its own visitor_id.
_CONTACT_IP_RATE_PREFIX = "contact_rate_ip:"
_CONTACT_MAX_PER_IP_PER_WINDOW = 20
_CONTACT_RATE_LIMIT_WINDOW_SECONDS = 3600  # 1 hour


def _check_and_bump_contact_rate_limit(email: str, ip: str | None) -> None:
    count = bump_and_check(_CONTACT_RATE_PREFIX, email.lower(), window_seconds=_CONTACT_RATE_LIMIT_WINDOW_SECONDS)
    if count > _CONTACT_MAX_PER_EMAIL_PER_WINDOW:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many messages sent. Please try again later."
        )
    if ip:
        ip_count = bump_and_check(_CONTACT_IP_RATE_PREFIX, ip, window_seconds=_CONTACT_RATE_LIMIT_WINDOW_SECONDS)
        if ip_count > _CONTACT_MAX_PER_IP_PER_WINDOW:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS, "Too many messages sent from this network. Please try again later."
            )


def submit_contact_message(db: Session, payload: ContactMessageIn, client_ip: str | None = None) -> ContactMessage:
    _check_and_bump_contact_rate_limit(payload.email, client_ip)
    contact_message = ContactMessage(**payload.model_dump())
    db.add(contact_message)
    db.commit()
    db.refresh(contact_message)
    return contact_message


def list_contact_messages_admin(db: Session, *, limit: int = 100, offset: int = 0) -> list[ContactMessage]:
    stmt = select(ContactMessage).order_by(ContactMessage.created_at.desc()).offset(offset).limit(limit)
    return list(db.execute(stmt).scalars().all())


def count_unread_contact_messages(db: Session) -> int:
    """A real COUNT, not "fetch everything and filter" — the admin
    NotificationBell needs the true unread count even once the list
    endpoint above is capped, especially since finding #11's whole point
    was that this table can no longer be assumed small."""
    stmt = select(func.count()).select_from(ContactMessage).where(ContactMessage.is_read.is_(False))
    return db.scalar(stmt) or 0


def get_contact_message_or_404(db: Session, message_id: str) -> ContactMessage:
    contact_message = db.get(ContactMessage, message_id)
    if contact_message is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Message not found")
    return contact_message


def set_contact_message_read(db: Session, message_id: str, is_read: bool) -> ContactMessage:
    contact_message = get_contact_message_or_404(db, message_id)
    contact_message.is_read = is_read
    db.flush()  # RBAC-3: caller (router) commits this together with its audit row
    db.refresh(contact_message)
    return contact_message


def delete_contact_message(db: Session, message_id: str) -> None:
    contact_message = get_contact_message_or_404(db, message_id)
    db.delete(contact_message)
    db.flush()  # RBAC-3
