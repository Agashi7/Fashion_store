"""F20: storefront analytics (visit/order-placed events) and the real
customer-overview series the admin Customers page redesign is built on.
Order-seeding helpers mirror test_reporting.py's own (not shared/exported
there, same "each test file keeps its own small helper" convention).
"""
from datetime import timedelta

from app.core.security import TokenAudience, TokenType, create_token, hash_password
from app.core.time import ist_last_n_days_utc_bounds
from app.modules.analytics import service as analytics_service
from app.modules.analytics.models import AnalyticsEvent, AnalyticsEventType
from app.modules.cart import service as cart_service
from app.modules.customers.models import Customer
from app.modules.orders import service as order_service
from app.modules.orders.schemas import PlaceOrderIn
from app.modules.products import service as product_service
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn
from app.modules.settings import service as settings_service
from app.modules.settings.schemas import ServiceablePincodeIn
from app.modules.staff.models import Staff, StaffRole


def _staff_token(db_session, phone="+919666700099") -> str:
    staff = Staff(name="Boss", phone=phone, password_hash=hash_password("x"), role=StaffRole.OWNER)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role="owner")


def _make_customer(db_session, phone) -> Customer:
    customer = Customer(phone=phone, is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def _seed_product(db_session, slug, price=500):
    category = product_service.create_category(db_session, CategoryCreateIn(name=f"Cat-{slug}", slug=f"cat-{slug}"))
    return product_service.create_product(
        db_session,
        ProductCreateIn(
            name=f"Product {slug}", slug=slug, category_id=category.id, base_price=price, low_stock_threshold=2,
            variants=[VariantIn(size="M", color="Red", sku=f"SKU-{slug}", price=price, stock_qty=50)],
        ),
    )


def _place_cod_order(db_session, customer, product, pincode="628501"):
    if settings_service.check_serviceability(db_session, pincode).serviceable is False:
        settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode=pincode))
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=product.variants[0].id, quantity=1)
    return order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(delivery_method="cod", address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode=pincode)),
    )


def test_record_visit_event(db_session):
    analytics_service.record_event(db_session, visitor_id="visitor-abc-1", event_type=AnalyticsEventType.VISIT)
    overview = analytics_service.get_customer_overview(db_session, days=1)
    assert overview.daily[-1].visitors == 1
    assert overview.unique_visitors_period == 1


def test_visit_events_deduplicate_by_visitor_for_unique_count(db_session):
    analytics_service.record_event(db_session, visitor_id="visitor-dup", event_type=AnalyticsEventType.VISIT)
    analytics_service.record_event(db_session, visitor_id="visitor-dup", event_type=AnalyticsEventType.VISIT)
    analytics_service.record_event(db_session, visitor_id="visitor-other", event_type=AnalyticsEventType.VISIT)
    overview = analytics_service.get_customer_overview(db_session, days=1)
    assert overview.daily[-1].visitors == 2  # distinct visitor_ids, not raw event count


def test_analytics_rate_limit_max_20_per_visitor_per_hour(db_session):
    import pytest
    from fastapi import HTTPException

    for _ in range(20):
        analytics_service.record_event(db_session, visitor_id="visitor-spam", event_type=AnalyticsEventType.VISIT)
    with pytest.raises(HTTPException) as exc_info:
        analytics_service.record_event(db_session, visitor_id="visitor-spam", event_type=AnalyticsEventType.VISIT)
    assert exc_info.value.status_code == 429


def test_conversion_rate_from_visit_and_order_events(db_session):
    for vid in ["v1", "v2", "v3", "v4"]:
        analytics_service.record_event(db_session, visitor_id=vid, event_type=AnalyticsEventType.VISIT)
    analytics_service.record_event(db_session, visitor_id="v1", event_type=AnalyticsEventType.ORDER_PLACED)

    overview = analytics_service.get_customer_overview(db_session, days=1)
    assert overview.unique_visitors_period == 4
    assert overview.conversion_rate_period == 25.0  # 1 of 4 visitors converted


def test_conversion_rate_is_zero_with_no_visitors(db_session):
    overview = analytics_service.get_customer_overview(db_session, days=1)
    assert overview.unique_visitors_period == 0
    assert overview.conversion_rate_period == 0.0


def test_customer_overview_new_active_repeat_customers(db_session):
    c1 = _make_customer(db_session, "+919666700001")
    c2 = _make_customer(db_session, "+919666700002")  # not a new signup "today" in this test's own accounting sense —
    # created_at is still "now" for both since both rows are created during this test; distinguishing "new" isn't
    # the point of this test, order activity is.
    product = _seed_product(db_session, "ov1")

    _place_cod_order(db_session, c1, product)
    _place_cod_order(db_session, c1, product)  # c1 now has 2 orders -> repeat customer
    _place_cod_order(db_session, c2, product)  # c2 has 1 order -> active but not repeat

    overview = analytics_service.get_customer_overview(db_session, days=1)
    today = overview.daily[-1]
    assert today.active_customers == 2  # c1 and c2 both ordered today
    assert today.repeat_customers == 1  # only c1 has 2+ orders overall
    assert overview.total_customers >= 2


def test_customer_overview_new_customers_counts_real_signups_only(db_session):
    _make_customer(db_session, "+919666700003")
    guest = Customer(phone="+919666700004", is_guest=True, is_verified=False)
    db_session.add(guest)
    db_session.commit()

    overview = analytics_service.get_customer_overview(db_session, days=1)
    # Only the verified (real) signup counts as "new" — the guest row from an
    # unclaimed cart/checkout isn't a real account yet.
    assert overview.daily[-1].new_customers == 1


def test_analytics_endpoints_via_http(client, db_session):
    token = _staff_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.post("/api/v1/analytics/visit", json={"visitor_id": "http-visitor-1"})
    assert resp.status_code == 204, resp.text

    resp = client.post("/api/v1/analytics/order-placed", json={"visitor_id": "http-visitor-1"})
    assert resp.status_code == 204, resp.text

    resp = client.get("/api/v1/analytics/customer-overview", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "daily" in body and len(body["daily"]) == 7  # default window
    assert body["unique_visitors_period"] >= 1


def test_analytics_customer_overview_requires_staff_auth(client):
    resp = client.get("/api/v1/analytics/customer-overview")
    assert resp.status_code == 401


def test_analytics_visit_rejects_short_visitor_id(client):
    resp = client.post("/api/v1/analytics/visit", json={"visitor_id": "short"})
    assert resp.status_code == 422


# --- F20c: period-over-period KPI change (the reference cards' "↑14.4%") ---


def _yesterday_ist(db_session):
    """A timestamp inside the IST calendar day immediately before
    "today" — the previous-period bucket every `days=1` test below
    compares against."""
    period_start = ist_last_n_days_utc_bounds(1)[0][1]
    return period_start - timedelta(hours=12)


def test_percent_change_helper():
    # F21 moved this from analytics/service.py's own private copy into
    # app/core/stats.py, since reporting's dashboard summary needed the
    # exact same real period-over-period logic.
    from app.core.stats import percent_change

    assert percent_change(23, 20) == 15.0
    assert percent_change(10, 20) == -50.0
    assert percent_change(5, 0) == 100.0  # went from nothing to something
    assert percent_change(0, 0) is None  # no baseline either period — not "0% change"


def test_total_customers_change_percent_reflects_growth_since_period_start(db_session):
    for i in range(2):
        c = _make_customer(db_session, f"+91966670010{i}")
        c.created_at = _yesterday_ist(db_session)
        db_session.commit()
    _make_customer(db_session, "+919666700103")  # created "now" — inside today's period

    overview = analytics_service.get_customer_overview(db_session, days=1)
    assert overview.total_customers == 3
    assert overview.total_customers_change_percent == 50.0  # (3 - 2) / 2 * 100


def test_new_customers_change_percent_compares_adjacent_periods(db_session):
    prev = _make_customer(db_session, "+919666700110")
    prev.created_at = _yesterday_ist(db_session)
    db_session.commit()

    for i in range(2):
        _make_customer(db_session, f"+91966670012{i}")  # created "now" — 2 new this period

    overview = analytics_service.get_customer_overview(db_session, days=1)
    assert overview.new_customers_change_percent == 100.0  # 2 vs 1 previous


def test_unique_visitors_change_percent_compares_adjacent_periods(db_session):
    yesterday = _yesterday_ist(db_session)
    db_session.add(AnalyticsEvent(visitor_id="prev-visitor", event_type=AnalyticsEventType.VISIT, created_at=yesterday))
    db_session.commit()

    analytics_service.record_event(db_session, visitor_id="today-visitor-1", event_type=AnalyticsEventType.VISIT)
    analytics_service.record_event(db_session, visitor_id="today-visitor-2", event_type=AnalyticsEventType.VISIT)

    overview = analytics_service.get_customer_overview(db_session, days=1)
    assert overview.unique_visitors_change_percent == 100.0  # 2 vs 1 previous


def test_change_percent_is_none_with_no_data_in_either_period(db_session):
    overview = analytics_service.get_customer_overview(db_session, days=1)
    assert overview.new_customers_change_percent is None
    assert overview.unique_visitors_change_percent is None


def test_customer_overview_http_includes_change_percent_fields(client, db_session):
    token = _staff_token(db_session)
    resp = client.get("/api/v1/analytics/customer-overview", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    for field in ("total_customers_change_percent", "new_customers_change_percent", "unique_visitors_change_percent"):
        assert field in body
