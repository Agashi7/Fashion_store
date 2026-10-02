"""Content & Marketing endpoints — Reconciled Spec Module 7.1 (banners)
and 7.2 (static policy pages). `require_any_staff` rather than
Owner-only, matching products/router.py's reasoning: Module 13.1 only
carves financial reports and payment/settings out of the Staff role,
and running a festival banner or fixing a typo on the Shipping Policy
page is day-to-day content upkeep, not a financial action.

No DELETE on pages: About Us / Shipping / Return / Privacy / Terms are
launch-readiness items (Master Plan Gate G2 checklist) an owner could
otherwise remove by accident, leaving the store non-compliant with
nothing but a 404. Staff can always overwrite a page's content; there's
no legitimate reason to delete one of the six policy slugs outright.
"""
from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_any_staff
from app.core.i18n import Language
from app.core.rate_limit import client_ip
from app.modules.audit.service import record_audit
from app.modules.cms import service
from app.modules.cms.schemas import (
    BannerCreateIn,
    BannerOut,
    BannerUpdateIn,
    CmsPageAdminOut,
    CmsPageCreateIn,
    CmsPagePublicOut,
    CmsPageUpdateIn,
    ContactMessageIn,
    ContactMessageOut,
    ContactMessageUpdateIn,
)
from app.modules.staff.models import Staff

router = APIRouter(tags=["cms"])


# --- Banners -----------------------------------------------------------


@router.get("/banners", response_model=list[BannerOut])
def list_active_banners(db: Session = Depends(get_db)) -> list[BannerOut]:
    return [BannerOut.model_validate(row) for row in service.list_active_banners(db)]


@router.get("/banners/admin", response_model=list[BannerOut], dependencies=[Depends(require_any_staff)])
def admin_list_banners(db: Session = Depends(get_db)) -> list[BannerOut]:
    return [BannerOut.model_validate(row) for row in service.list_banners_admin(db)]


@router.post("/banners/admin", response_model=BannerOut, status_code=status.HTTP_201_CREATED)
def admin_create_banner(
    payload: BannerCreateIn, db: Session = Depends(get_db), acting_staff: Staff = Depends(require_any_staff)
) -> BannerOut:
    banner = service.create_banner(db, payload)
    record_audit(
        db, staff=acting_staff, action="banner.create", entity_type="banner", entity_id=banner.id,
        after=payload.model_dump(mode="json"),
    )
    db.commit()
    return BannerOut.model_validate(banner)


@router.patch("/banners/admin/{banner_id}", response_model=BannerOut)
def admin_update_banner(
    banner_id: str,
    payload: BannerUpdateIn,
    db: Session = Depends(get_db),
    acting_staff: Staff = Depends(require_any_staff),
) -> BannerOut:
    before_row = service.get_banner_or_404(db, banner_id)
    before_snapshot = {
        "title": before_row.title,
        "image_url": before_row.image_url,
        "link_url": before_row.link_url,
        "start_date": before_row.start_date.isoformat(),
        "end_date": before_row.end_date.isoformat(),
        "sort_order": before_row.sort_order,
        "is_active": before_row.is_active,
    }
    banner = service.update_banner(db, banner_id, payload)
    record_audit(
        db, staff=acting_staff, action="banner.update", entity_type="banner", entity_id=banner.id,
        before=before_snapshot, after=payload.model_dump(exclude_unset=True, mode="json"),
    )
    db.commit()
    return BannerOut.model_validate(banner)


@router.delete("/banners/admin/{banner_id}", status_code=status.HTTP_204_NO_CONTENT)
def admin_delete_banner(
    banner_id: str, db: Session = Depends(get_db), acting_staff: Staff = Depends(require_any_staff)
) -> None:
    before_row = service.get_banner_or_404(db, banner_id)  # 404 before the audit row would reference a deleted id
    # A pentest pass found a deleted banner's audit row recorded only its
    # id — with the row itself gone, there was no way to see afterwards
    # what was actually deleted.
    before_snapshot = {
        "title": before_row.title, "image_url": before_row.image_url, "link_url": before_row.link_url,
        "start_date": before_row.start_date.isoformat(), "end_date": before_row.end_date.isoformat(),
        "sort_order": before_row.sort_order, "is_active": before_row.is_active,
    }
    record_audit(
        db, staff=acting_staff, action="banner.delete", entity_type="banner", entity_id=banner_id,
        before=before_snapshot,
    )
    service.delete_banner(db, banner_id)
    db.commit()


# --- Static policy pages -------------------------------------------------


@router.get("/pages/admin", response_model=list[CmsPageAdminOut], dependencies=[Depends(require_any_staff)])
def admin_list_pages(db: Session = Depends(get_db)) -> list[CmsPageAdminOut]:
    return [CmsPageAdminOut.model_validate(row) for row in service.list_pages_admin(db)]


@router.post("/pages/admin", response_model=CmsPageAdminOut, status_code=status.HTTP_201_CREATED)
def admin_create_page(
    payload: CmsPageCreateIn, db: Session = Depends(get_db), acting_staff: Staff = Depends(require_any_staff)
) -> CmsPageAdminOut:
    page = service.create_page(db, payload)
    record_audit(
        db, staff=acting_staff, action="cms_page.create", entity_type="cms_page", entity_id=page.id,
        after={"slug": page.slug},
    )
    db.commit()
    return CmsPageAdminOut.model_validate(page)


@router.patch("/pages/admin/{slug}", response_model=CmsPageAdminOut)
def admin_update_page(
    slug: str,
    payload: CmsPageUpdateIn,
    db: Session = Depends(get_db),
    acting_staff: Staff = Depends(require_any_staff),
) -> CmsPageAdminOut:
    # A pentest pass found policy-page edits kept no record of the prior
    # text — a staff member could quietly rewrite Terms or the Return
    # Policy with nothing showing what it said before. The audit trail
    # already has before/after columns for exactly this (see
    # products.router.py's own update_product for the same shape); this
    # page's update just never populated `before` until now.
    before_row = service.get_page_or_404(db, slug)
    before_snapshot = {
        "title_en": before_row.title_en,
        "title_ta": before_row.title_ta,
        "content_en": before_row.content_en,
        "content_ta": before_row.content_ta,
    }
    page = service.update_page(db, slug, payload)
    record_audit(
        db, staff=acting_staff, action="cms_page.update", entity_type="cms_page", entity_id=page.id,
        before=before_snapshot, after=payload.model_dump(exclude_unset=True),
    )
    db.commit()
    return CmsPageAdminOut.model_validate(page)


@router.get("/pages", response_model=list[str])
def list_published_page_slugs(db: Session = Depends(get_db)) -> list[str]:
    """F83 — the slugs that exist, so the storefront links only to policy
    pages the owner has actually written (its footer used to link to five
    fixed slugs, which were 404s on a store that hadn't added them yet)."""
    return [page.slug for page in service.list_pages_admin(db)]


@router.get("/pages/{slug}", response_model=CmsPagePublicOut)
def get_page(slug: str, db: Session = Depends(get_db), lang: Language = Query(default="en")) -> CmsPagePublicOut:
    return service.get_public_page(db, slug, lang)


# --- Contact Us submissions (F19) -------------------------------------------


@router.post("/contact", response_model=ContactMessageOut, status_code=status.HTTP_201_CREATED)
def submit_contact_message(payload: ContactMessageIn, request: Request, db: Session = Depends(get_db)) -> ContactMessageOut:
    return ContactMessageOut.model_validate(service.submit_contact_message(db, payload, client_ip=client_ip(request)))


@router.get("/contact/admin", response_model=list[ContactMessageOut], dependencies=[Depends(require_any_staff)])
def admin_list_contact_messages(
    db: Session = Depends(get_db),
    limit: int = Query(default=100, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[ContactMessageOut]:
    return [ContactMessageOut.model_validate(row) for row in service.list_contact_messages_admin(db, limit=limit, offset=offset)]


@router.get("/contact/admin/unread-count", dependencies=[Depends(require_any_staff)])
def admin_contact_unread_count(db: Session = Depends(get_db)) -> dict:
    return {"unread_count": service.count_unread_contact_messages(db)}


@router.patch("/contact/admin/{message_id}", response_model=ContactMessageOut)
def admin_update_contact_message(
    message_id: str,
    payload: ContactMessageUpdateIn,
    db: Session = Depends(get_db),
    acting_staff: Staff = Depends(require_any_staff),
) -> ContactMessageOut:
    contact_message = service.set_contact_message_read(db, message_id, payload.is_read)
    record_audit(
        db, staff=acting_staff, action="contact_message.mark_read", entity_type="contact_message",
        entity_id=contact_message.id, after={"is_read": contact_message.is_read},
    )
    db.commit()
    return ContactMessageOut.model_validate(contact_message)


@router.delete("/contact/admin/{message_id}", status_code=status.HTTP_204_NO_CONTENT)
def admin_delete_contact_message(
    message_id: str, db: Session = Depends(get_db), acting_staff: Staff = Depends(require_any_staff)
) -> None:
    before_row = service.get_contact_message_or_404(db, message_id)  # 404 before the audit row references a deleted id
    # A pentest pass found this had the same gap as banner.delete: only
    # the id survived deletion, with nothing to show what was removed.
    before_snapshot = {"name": before_row.name, "email": before_row.email, "message": before_row.message}
    record_audit(
        db, staff=acting_staff, action="contact_message.delete", entity_type="contact_message", entity_id=message_id,
        before=before_snapshot,
    )
    service.delete_contact_message(db, message_id)
    db.commit()
