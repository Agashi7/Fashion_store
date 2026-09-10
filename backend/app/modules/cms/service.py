"""Content & Marketing (Storefront) — Reconciled Spec Module 7.1/7.2.

Ref: Master Plan WP17.
"""
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.i18n import Language
from app.core.time import utcnow
from app.modules.cms.models import Banner, CmsPage
from app.modules.cms.schemas import (
    BannerCreateIn,
    BannerUpdateIn,
    CmsPageCreateIn,
    CmsPagePublicOut,
    CmsPageUpdateIn,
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
