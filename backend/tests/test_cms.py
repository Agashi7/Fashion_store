"""CMS — Master Plan WP17: banner scheduling (Module 7.1), static policy
pages with EN/TA fallback (Module 7.2).
"""
from datetime import timedelta

import pytest
from fastapi import HTTPException

from app.core.time import utcnow
from app.modules.cms import service as cms_service
from app.modules.cms.schemas import BannerCreateIn, BannerUpdateIn, CmsPageCreateIn, CmsPageUpdateIn


def _banner_payload(**overrides):
    now = utcnow()
    data = dict(
        image_url="https://example.com/banner.jpg", link_url="https://example.com/sale", title="Pongal Sale",
        start_date=now - timedelta(days=1), end_date=now + timedelta(days=1), sort_order=0, is_active=True,
    )
    data.update(overrides)
    return BannerCreateIn(**data)


def test_list_active_banners_filters_by_date_range(db_session):
    now = utcnow()
    current = cms_service.create_banner(db_session, _banner_payload(title="Current"))
    cms_service.create_banner(
        db_session, _banner_payload(title="Future", start_date=now + timedelta(days=5), end_date=now + timedelta(days=10))
    )
    cms_service.create_banner(
        db_session, _banner_payload(title="Past", start_date=now - timedelta(days=10), end_date=now - timedelta(days=5))
    )

    active = cms_service.list_active_banners(db_session)
    assert [b.id for b in active] == [current.id]


def test_list_active_banners_excludes_inactive(db_session):
    cms_service.create_banner(db_session, _banner_payload(title="Disabled", is_active=False))
    assert cms_service.list_active_banners(db_session) == []


def test_admin_list_banners_returns_all_regardless_of_date(db_session):
    now = utcnow()
    cms_service.create_banner(db_session, _banner_payload(title="Current"))
    cms_service.create_banner(
        db_session, _banner_payload(title="Future", start_date=now + timedelta(days=5), end_date=now + timedelta(days=10))
    )
    assert len(cms_service.list_banners_admin(db_session)) == 2


def test_create_banner_rejects_end_before_start(db_session):
    now = utcnow()
    with pytest.raises(HTTPException) as exc_info:
        cms_service.create_banner(
            db_session, _banner_payload(start_date=now, end_date=now - timedelta(days=1))
        )
    assert exc_info.value.status_code == 400


def test_update_banner_rejects_end_before_start(db_session):
    banner = cms_service.create_banner(db_session, _banner_payload())
    with pytest.raises(HTTPException) as exc_info:
        cms_service.update_banner(
            db_session, banner.id, BannerUpdateIn(start_date=utcnow() + timedelta(days=5))
        )
    assert exc_info.value.status_code == 400


def test_update_banner_fields(db_session):
    banner = cms_service.create_banner(db_session, _banner_payload())
    updated = cms_service.update_banner(db_session, banner.id, BannerUpdateIn(title="Updated Title", sort_order=3))
    assert updated.title == "Updated Title"
    assert updated.sort_order == 3


def test_delete_banner(db_session):
    banner = cms_service.create_banner(db_session, _banner_payload())
    cms_service.delete_banner(db_session, banner.id)
    with pytest.raises(HTTPException) as exc_info:
        cms_service.get_banner_or_404(db_session, banner.id)
    assert exc_info.value.status_code == 404


def test_create_and_get_public_page_english(db_session):
    cms_service.create_page(
        db_session, CmsPageCreateIn(slug="shipping-policy", title_en="Shipping Policy", content_en="We ship in 3-5 days.")
    )
    out = cms_service.get_public_page(db_session, "shipping-policy", "en")
    assert out.title == "Shipping Policy"
    assert out.content == "We ship in 3-5 days."


def test_get_public_page_tamil_falls_back_to_english_when_missing(db_session):
    cms_service.create_page(
        db_session, CmsPageCreateIn(slug="about-us", title_en="About Us", content_en="Our story.")
    )
    out = cms_service.get_public_page(db_session, "about-us", "ta")
    assert out.title == "About Us"
    assert out.content == "Our story."


def test_get_public_page_tamil_uses_tamil_when_present(db_session):
    cms_service.create_page(
        db_session, CmsPageCreateIn(
            slug="return-policy", title_en="Return Policy", content_en="7 day returns.",
            title_ta="திரும்பப் பெறும் கொள்கை", content_ta="7 நாட்கள் திரும்பப் பெறல்.",
        )
    )
    out = cms_service.get_public_page(db_session, "return-policy", "ta")
    assert out.title == "திரும்பப் பெறும் கொள்கை"
    assert out.content == "7 நாட்கள் திரும்பப் பெறல்."


def test_create_duplicate_slug_conflicts(db_session):
    cms_service.create_page(db_session, CmsPageCreateIn(slug="terms", title_en="Terms", content_en="x"))
    with pytest.raises(HTTPException) as exc_info:
        cms_service.create_page(db_session, CmsPageCreateIn(slug="terms", title_en="Terms Again", content_en="y"))
    assert exc_info.value.status_code == 409


def test_update_page_content(db_session):
    cms_service.create_page(db_session, CmsPageCreateIn(slug="contact-us", title_en="Contact Us", content_en="Old"))
    updated = cms_service.update_page(db_session, "contact-us", CmsPageUpdateIn(content_en="New content"))
    assert updated.content_en == "New content"
    assert updated.title_en == "Contact Us"  # untouched


def test_get_nonexistent_page_404s(db_session):
    with pytest.raises(HTTPException) as exc_info:
        cms_service.get_public_page(db_session, "does-not-exist", "en")
    assert exc_info.value.status_code == 404


def test_admin_list_pages(db_session):
    cms_service.create_page(db_session, CmsPageCreateIn(slug="privacy-policy", title_en="Privacy", content_en="x"))
    cms_service.create_page(db_session, CmsPageCreateIn(slug="terms-2", title_en="Terms", content_en="y"))
    pages = cms_service.list_pages_admin(db_session)
    assert {p.slug for p in pages} == {"privacy-policy", "terms-2"}
