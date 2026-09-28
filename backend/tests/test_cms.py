"""CMS — Master Plan WP17: banner scheduling (Module 7.1), static policy
pages with EN/TA fallback (Module 7.2).
"""
from datetime import UTC, timedelta

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.core.time import utcnow
from app.modules.cms import service as cms_service
from app.modules.cms.schemas import (
    BannerCreateIn,
    BannerUpdateIn,
    CmsPageCreateIn,
    CmsPageUpdateIn,
    ContactMessageIn,
)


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


# --- Pentest follow-up: banner date timezone handling -----------------------


def test_banner_update_with_tz_aware_partial_date_does_not_crash(db_session):
    """A pentest pass found this: the admin editor always sends ISO
    strings ending in "Z" (parsed by Pydantic into a tz-aware datetime),
    while a date already on the row comes back from the DB naive. A
    partial update sending only one date compared the new tz-aware value
    against the other, still-naive one and raised an unhandled "can't
    compare offset-naive and offset-aware datetimes" 500."""
    banner = cms_service.create_banner(db_session, _banner_payload())
    tz_aware_end = utcnow().replace(tzinfo=UTC) + timedelta(days=2)
    updated = cms_service.update_banner(db_session, banner.id, BannerUpdateIn(end_date=tz_aware_end))
    assert updated.end_date.tzinfo is None  # normalized to naive UTC for storage
    assert updated.end_date == tz_aware_end.replace(tzinfo=None)


def test_banner_create_normalizes_tz_aware_dates_and_preserves_the_instant(db_session):
    now_aware = utcnow().replace(tzinfo=UTC)
    banner = cms_service.create_banner(
        db_session, _banner_payload(start_date=now_aware, end_date=now_aware + timedelta(days=1))
    )
    assert banner.start_date.tzinfo is None
    assert banner.start_date == now_aware.replace(tzinfo=None)


# --- Pentest follow-up: explicit-null rejection on NOT NULL columns --------


def test_banner_update_rejects_explicit_null_for_required_fields():
    with pytest.raises(ValidationError):
        BannerUpdateIn(title=None)
    with pytest.raises(ValidationError):
        BannerUpdateIn(image_url=None)
    with pytest.raises(ValidationError):
        BannerUpdateIn(sort_order=None)
    with pytest.raises(ValidationError):
        BannerUpdateIn(is_active=None)
    # Omitting a field entirely (never sending the key) must stay legal —
    # that's what makes a partial update actually partial.
    BannerUpdateIn(title="New title only")


def test_banner_update_link_url_stays_nullable():
    # link_url is nullable in the DB — clearing it back to null is the
    # legitimate way to remove a banner's click-through target.
    updated = BannerUpdateIn(link_url=None)
    assert updated.link_url is None


def test_cms_page_update_rejects_explicit_null_for_required_fields():
    with pytest.raises(ValidationError):
        CmsPageUpdateIn(title_en=None)
    with pytest.raises(ValidationError):
        CmsPageUpdateIn(content_en=None)
    # title_ta/content_ta stay genuinely nullable — this is how staff
    # clear a page's Tamil translation back out.
    CmsPageUpdateIn(title_ta=None, content_ta=None)


# --- Pentest follow-up: slug format / reserved-slug collisions -------------


@pytest.mark.parametrize(
    "bad_slug",
    ["Terms", "terms with spaces", "terms?draft", "terms#draft", "nested/page", "-leading-hyphen", "trailing-hyphen-", "admin"],
)
def test_page_slug_rejects_malformed_or_reserved_values(bad_slug):
    """"Terms" vs "terms" as separate pages, "terms?draft" silently
    aliasing the real "terms" page once the admin editor puts it
    unencoded into a URL, and "admin" permanently shadowed by the
    staff-only GET /pages/admin route were all real, pentest-found
    consequences of this format being unconstrained."""
    with pytest.raises(ValidationError):
        CmsPageCreateIn(slug=bad_slug, title_en="X", content_en="Y")


def test_page_slug_accepts_well_formed_kebab_case():
    page = CmsPageCreateIn(slug="shipping-policy-2", title_en="X", content_en="Y")
    assert page.slug == "shipping-policy-2"


def test_page_slug_over_100_chars_rejected():
    with pytest.raises(ValidationError):
        CmsPageCreateIn(slug="a" * 101, title_en="X", content_en="Y")


# --- Pentest follow-up: banner URL scheme + length limits -------------------


@pytest.mark.parametrize("bad_url", ["javascript:alert(1)", "data:text/html,x", "ftp://example.com/x", "not-a-url"])
def test_banner_create_rejects_non_http_image_url(bad_url):
    with pytest.raises(ValidationError):
        BannerCreateIn(image_url=bad_url, title="X", start_date=utcnow(), end_date=utcnow() + timedelta(days=1))


def test_banner_create_rejects_non_http_link_url():
    with pytest.raises(ValidationError):
        BannerCreateIn(
            image_url="https://example.com/a.jpg", link_url="javascript:alert(1)", title="X",
            start_date=utcnow(), end_date=utcnow() + timedelta(days=1),
        )


def test_banner_create_allows_missing_link_url():
    banner = BannerCreateIn(
        image_url="https://example.com/a.jpg", title="X", start_date=utcnow(), end_date=utcnow() + timedelta(days=1)
    )
    assert banner.link_url is None


def test_banner_title_over_200_chars_rejected():
    with pytest.raises(ValidationError):
        BannerCreateIn(
            image_url="https://example.com/a.jpg", title="x" * 201,
            start_date=utcnow(), end_date=utcnow() + timedelta(days=1),
        )


# --- Pentest follow-up: contact form rate-limit bypass + unbounded list ----


def _contact_payload(**overrides):
    data = dict(name="Test User", email="test@example.com", phone=None, message="Hello there.")
    data.update(overrides)
    return ContactMessageIn(**data)


def test_contact_rate_limit_by_ip_survives_rotating_email(db_session):
    """A pentest pass found the per-email limit was the *only* guard on
    this public, unauthenticated form — email is entirely caller-
    supplied, so rotating it on every submission (free for a scripted
    attacker) bypassed the 5/hour cap completely. This second, coarser
    limit keyed on the request's own IP catches that."""
    for i in range(20):
        cms_service.submit_contact_message(
            db_session, _contact_payload(email=f"attacker{i}@example.com"), client_ip="9.9.9.9"
        )
    with pytest.raises(HTTPException) as exc_info:
        cms_service.submit_contact_message(
            db_session, _contact_payload(email="attacker-new@example.com"), client_ip="9.9.9.9"
        )
    assert exc_info.value.status_code == 429

    # A different IP is unaffected — this isn't a single global cap.
    cms_service.submit_contact_message(db_session, _contact_payload(email="elsewhere@example.com"), client_ip="1.1.1.1")


def test_contact_rate_limit_still_applies_per_email(db_session):
    for _ in range(5):
        cms_service.submit_contact_message(db_session, _contact_payload(), client_ip=None)
    with pytest.raises(HTTPException) as exc_info:
        cms_service.submit_contact_message(db_session, _contact_payload(), client_ip=None)
    assert exc_info.value.status_code == 429


def test_list_contact_messages_admin_respects_limit_and_offset(db_session):
    for i in range(5):
        cms_service.submit_contact_message(db_session, _contact_payload(email=f"user{i}@example.com", message=f"msg-{i}"))
    page1 = cms_service.list_contact_messages_admin(db_session, limit=2, offset=0)
    page2 = cms_service.list_contact_messages_admin(db_session, limit=2, offset=2)
    assert len(page1) == 2
    assert len(page2) == 2
    assert {m.id for m in page1}.isdisjoint({m.id for m in page2})


def test_count_unread_contact_messages(db_session):
    """The admin NotificationBell needs the real total, not "fetch a
    page and filter" — a pentest pass found the list endpoint had no
    cap at all, and once it gets one (see the pagination test above),
    counting from one page would silently undercount."""
    first = cms_service.submit_contact_message(db_session, _contact_payload(email="a@example.com"))
    cms_service.submit_contact_message(db_session, _contact_payload(email="b@example.com"))
    assert cms_service.count_unread_contact_messages(db_session) == 2
    cms_service.set_contact_message_read(db_session, first.id, True)
    assert cms_service.count_unread_contact_messages(db_session) == 1
