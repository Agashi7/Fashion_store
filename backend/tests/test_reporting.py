"""Reporting — Master Plan WP09 done-when: "Owner sees the day at a
glance."
"""
import io
from datetime import date, datetime, timedelta

from app.core.security import TokenAudience, TokenType, create_token, hash_password
from app.core.time import ist_last_n_days_utc_bounds, utcnow
from app.modules.analytics.models import AnalyticsEvent, AnalyticsEventType
from app.modules.cart import service as cart_service
from app.modules.coupons import service as coupon_service
from app.modules.coupons.models import DiscountType
from app.modules.coupons.schemas import CouponCreateIn
from app.modules.customers.models import Customer
from app.modules.orders import service as order_service
from app.modules.orders.models import OrderStatus
from app.modules.orders.schemas import PlaceOrderIn
from app.modules.products import service as product_service
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn
from app.modules.reporting import service as reporting_service
from app.modules.returns import service as returns_service
from app.modules.returns.models import ReturnReason
from app.modules.settings import service as settings_service
from app.modules.settings.schemas import ServiceablePincodeIn
from app.modules.staff.models import Staff, StaffRole


def _staff_token(db_session, role=StaffRole.OWNER, phone="+919666600099") -> str:
    staff = Staff(name="Boss", phone=phone, password_hash=hash_password("x"), role=role)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role=role.value)


def _make_customer(db_session, phone="+919666600001") -> Customer:
    customer = Customer(phone=phone, is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def _seed_category_product(db_session, slug, price, stock=10, threshold=5):
    category = product_service.create_category(db_session, CategoryCreateIn(name=f"Cat-{slug}", slug=f"cat-{slug}"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name=f"Product {slug}", slug=slug, category_id=category.id, base_price=price,
            low_stock_threshold=threshold,
            variants=[VariantIn(size="M", color="Red", sku=f"SKU-{slug}", price=price, stock_qty=stock)],
        ),
    )
    return category, product


def _place_cod_order(db_session, customer, product, qty=1, pincode="628501"):
    if settings_service.check_serviceability(db_session, pincode).serviceable is False:
        settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode=pincode))
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=product.variants[0].id, quantity=qty)
    return order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method="cod",
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode=pincode),
        ),
    )


def _place_prepaid_order(db_session, customer, product, qty=1, pincode="628502"):
    """Stays PLACED — a prepaid order only reaches CONFIRMED once the
    gateway webhook actually confirms payment (never called here)."""
    if settings_service.check_serviceability(db_session, pincode).serviceable is False:
        settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode=pincode))
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=product.variants[0].id, quantity=qty)
    order = order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method="prepaid",
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode=pincode),
        ),
    )
    assert order.status == OrderStatus.PLACED
    return order


def _advance_to_delivered(db_session, order):
    for target in (OrderStatus.PACKED, OrderStatus.SHIPPED, OrderStatus.OUT_FOR_DELIVERY, OrderStatus.DELIVERED):
        order_service.transition_order_status(db_session, order, target)
    db_session.commit()
    db_session.refresh(order)
    return order


def test_dashboard_counts_todays_confirmed_orders_and_revenue(db_session):
    customer = _make_customer(db_session)
    _, product = _seed_category_product(db_session, "dash1", price=500)
    order = _place_cod_order(db_session, customer, product)  # CONFIRMED immediately (plain COD)

    summary = reporting_service.get_dashboard_summary(db_session)
    assert summary.today_orders_count == 1
    assert summary.today_revenue == float(order.total)


def test_dashboard_excludes_cancelled_orders_from_revenue(db_session):
    customer = _make_customer(db_session, phone="+919666600002")
    _, product = _seed_category_product(db_session, "dash2", price=500)
    order = _place_cod_order(db_session, customer, product)
    order_service.self_service_cancel(db_session, order, customer_id=customer.id)

    summary = reporting_service.get_dashboard_summary(db_session)
    assert summary.today_orders_count == 0
    assert summary.today_revenue == 0.0


def test_dashboard_pending_to_pack_counts_confirmed_orders(db_session):
    customer = _make_customer(db_session, phone="+919666600003")
    _, product = _seed_category_product(db_session, "dash3", price=500)
    order = _place_cod_order(db_session, customer, product)
    assert order.status.value == "confirmed"

    summary = reporting_service.get_dashboard_summary(db_session)
    assert summary.pending_to_pack_count == 1

    order_service.transition_order_status(db_session, order, OrderStatus.PACKED)
    db_session.commit()

    summary = reporting_service.get_dashboard_summary(db_session)
    assert summary.pending_to_pack_count == 0


def test_dashboard_pipeline_counts_packed_in_transit_and_delivered(db_session):
    customer = _make_customer(db_session, phone="+919666600041")
    _, product = _seed_category_product(db_session, "dash-pipeline", price=500, stock=20)
    packed = _place_cod_order(db_session, customer, product)
    shipped = _place_cod_order(db_session, customer, product)
    out_for_delivery = _place_cod_order(db_session, customer, product)
    delivered = _place_cod_order(db_session, customer, product)
    waiting = _place_cod_order(db_session, customer, product)

    for order, path in (
        (packed, (OrderStatus.PACKED,)),
        (shipped, (OrderStatus.PACKED, OrderStatus.SHIPPED)),
        (out_for_delivery, (OrderStatus.PACKED, OrderStatus.SHIPPED, OrderStatus.OUT_FOR_DELIVERY)),
    ):
        for target in path:
            order_service.transition_order_status(db_session, order, target)
    db_session.commit()
    _advance_to_delivered(db_session, delivered)

    summary = reporting_service.get_dashboard_summary(db_session)
    assert waiting.status == OrderStatus.CONFIRMED
    assert summary.pending_to_pack_count == 1
    assert summary.packed_count == 1
    # Shipped plus out for delivery: everything currently with the courier.
    assert summary.in_transit_count == 2
    assert summary.delivered_period_count == 1


def test_dashboard_delivered_count_ignores_deliveries_outside_the_window(db_session):
    from app.modules.orders.models import OrderStatusLog

    customer = _make_customer(db_session, phone="+919666600042")
    _, product = _seed_category_product(db_session, "dash-delivered-old", price=500, stock=20)
    order = _advance_to_delivered(db_session, _place_cod_order(db_session, customer, product))
    log = db_session.query(OrderStatusLog).filter_by(order_id=order.id, status=OrderStatus.DELIVERED).one()
    log.changed_at = utcnow() - timedelta(days=30)
    db_session.commit()

    assert reporting_service.get_dashboard_summary(db_session).delivered_period_count == 0


def test_dashboard_low_stock_alert(db_session):
    _seed_category_product(db_session, "lowstock", price=200, stock=3, threshold=5)
    _seed_category_product(db_session, "healthy", price=200, stock=50, threshold=5)

    summary = reporting_service.get_dashboard_summary(db_session)
    names = {v.product_name for v in summary.low_stock_variants}
    assert "Product lowstock" in names
    assert "Product healthy" not in names


def test_dashboard_top_selling_products_ranked_by_units(db_session):
    customer = _make_customer(db_session, phone="+919666600004")
    _, popular = _seed_category_product(db_session, "popular", price=100, stock=20)
    _, rare = _seed_category_product(db_session, "rare", price=100, stock=20)
    _place_cod_order(db_session, customer, popular, qty=5, pincode="628501")
    _place_cod_order(db_session, customer, rare, qty=1, pincode="628501")

    summary = reporting_service.get_dashboard_summary(db_session)
    assert summary.top_selling_products[0].product_name == "Product popular"
    assert summary.top_selling_products[0].units_sold == 5


def test_sales_report_filters_by_category_and_product(db_session):
    customer = _make_customer(db_session, phone="+919666600005")
    cat_a, product_a = _seed_category_product(db_session, "reportA", price=300)
    cat_b, product_b = _seed_category_product(db_session, "reportB", price=400)
    _place_cod_order(db_session, customer, product_a, pincode="628501")
    _place_cod_order(db_session, customer, product_b, pincode="628501")

    report = reporting_service.get_sales_report(db_session, category_id=cat_a.id)
    assert len(report.rows) == 1
    assert report.rows[0].product_name == "Product reportA"

    report = reporting_service.get_sales_report(db_session, product_id=product_b.id)
    assert len(report.rows) == 1
    assert report.rows[0].product_name == "Product reportB"

    report_all = reporting_service.get_sales_report(db_session)
    assert len(report_all.rows) == 2
    assert report_all.total_revenue == 700.0


def test_sales_report_csv_export_contains_rows_and_total(db_session):
    customer = _make_customer(db_session, phone="+919666600006")
    _, product = _seed_category_product(db_session, "csvtest", price=150)
    _place_cod_order(db_session, customer, product, pincode="628501")

    report = reporting_service.get_sales_report(db_session)
    csv_text = reporting_service.render_sales_report_csv(report)
    assert "Product csvtest" in csv_text
    assert "TOTAL" in csv_text
    assert "150.00" in csv_text


def test_sales_report_total_orders_and_average_order_value(db_session):
    customer = _make_customer(db_session, phone="+919666600007")
    _, product = _seed_category_product(db_session, "aov", price=200)
    _place_cod_order(db_session, customer, product, qty=2, pincode="628501")
    _place_cod_order(db_session, customer, product, qty=1, pincode="628501")

    report = reporting_service.get_sales_report(db_session)
    assert report.total_orders == 2  # 2 real orders, not 2 rows worth of quantity
    assert report.total_revenue == 600.0
    assert report.average_order_value == 300.0


def test_sales_report_change_percent_is_none_without_a_date_range(db_session):
    customer = _make_customer(db_session, phone="+919666600008")
    _, product = _seed_category_product(db_session, "nodatechange", price=100)
    _place_cod_order(db_session, customer, product, pincode="628501")

    report = reporting_service.get_sales_report(db_session)  # no date_from/date_to
    assert report.revenue_change_percent is None
    assert report.orders_change_percent is None
    assert report.average_order_value_change_percent is None


def test_sales_report_change_percent_compares_adjacent_equal_length_periods(db_session):
    customer = _make_customer(db_session, phone="+919666600009")
    _, product = _seed_category_product(db_session, "trendchange", price=100)
    order = _place_cod_order(db_session, customer, product, pincode="628501")

    today = utcnow().date()
    # A real order exists only "today" — a 1-day window on it compares
    # against the 1-day window immediately before, which has none.
    report = reporting_service.get_sales_report(db_session, date_from=today, date_to=today)
    assert report.total_revenue == 100.0
    assert report.revenue_change_percent == 100.0  # 0 -> a real number is a real +100%
    assert report.orders_change_percent == 100.0
    assert order.id in {r.order_id for r in report.rows}


def test_sales_report_monthly_revenue_covers_the_real_current_year(db_session):
    customer = _make_customer(db_session, phone="+919666600010")
    _, product = _seed_category_product(db_session, "monthly", price=500)
    _place_cod_order(db_session, customer, product, pincode="628501")

    report = reporting_service.get_sales_report(db_session)
    assert len(report.monthly_revenue) == 12
    assert all(m.month.startswith(str(utcnow().year)) for m in report.monthly_revenue)
    assert sum(m.revenue for m in report.monthly_revenue) > 0  # the real order lands in some real month


def test_sales_report_revenue_by_category_reflects_a_real_order(db_session):
    customer = _make_customer(db_session, phone="+919666600011")
    category, product = _seed_category_product(db_session, "catbreakdown", price=250)
    _place_cod_order(db_session, customer, product, pincode="628501")

    report = reporting_service.get_sales_report(db_session)
    match = next((c for c in report.revenue_by_category if c.category_id == category.id), None)
    assert match is not None
    assert match.order_count == 1
    assert match.revenue == 250.0


def test_reporting_endpoints_require_owner_role(client, db_session):
    staff_token = _staff_token(db_session, role=StaffRole.STAFF, phone="+919666600007")
    resp = client.get("/api/v1/reporting/dashboard", headers={"Authorization": f"Bearer {staff_token}"})
    assert resp.status_code == 403

    resp = client.get("/api/v1/reporting/dashboard")
    assert resp.status_code == 401


def test_owner_can_access_dashboard_and_csv_via_http(client, db_session):
    owner_token = _staff_token(db_session)

    resp = client.get("/api/v1/reporting/dashboard", headers={"Authorization": f"Bearer {owner_token}"})
    assert resp.status_code == 200

    resp = client.get("/api/v1/reporting/sales/export.csv", headers={"Authorization": f"Bearer {owner_token}"})
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")


# --- F21: the redesigned Dashboard's real 7-day figures ---------------------


def _in_previous_period_ts():
    """A timestamp inside the 7-day period immediately before the current
    one (see `ist_last_n_days_utc_bounds(7)`) — the previous-period bucket
    every change_percent test below compares against, same technique as
    test_analytics.py's own `_yesterday_ist` for the 1-day case."""
    period_start = ist_last_n_days_utc_bounds(7)[0][1]
    return period_start - timedelta(days=1)


def test_dashboard_period_totals_equal_sum_of_daily_series(db_session):
    customer = _make_customer(db_session, phone="+919666600010")
    _, product = _seed_category_product(db_session, "dash-period", price=300)
    order = _place_cod_order(db_session, customer, product)  # total includes real tax/shipping, not just price

    summary = reporting_service.get_dashboard_summary(db_session)
    assert len(summary.daily) == 7
    assert summary.revenue_period == sum(d.revenue for d in summary.daily)
    assert summary.orders_period == sum(d.orders for d in summary.daily)
    assert summary.orders_period == 1
    assert summary.revenue_period == float(order.total)


def test_dashboard_change_percent_is_none_with_no_data_in_either_period(db_session):
    summary = reporting_service.get_dashboard_summary(db_session)
    assert summary.revenue_change_percent is None
    assert summary.orders_change_percent is None
    assert summary.cancelled_orders_change_percent is None


def test_dashboard_revenue_and_orders_change_percent_compares_adjacent_periods(db_session):
    prev_customer = _make_customer(db_session, phone="+919666600011")
    _, product = _seed_category_product(db_session, "dash-prev", price=200)
    prev_order = _place_cod_order(db_session, prev_customer, product)
    prev_order.created_at = _in_previous_period_ts()
    db_session.commit()

    today_customer = _make_customer(db_session, phone="+919666600012")
    order_a = _place_cod_order(db_session, today_customer, product)
    order_b = _place_cod_order(db_session, today_customer, product)  # 2 orders "now" vs 1 previous
    expected_today_revenue = float(order_a.total) + float(order_b.total)

    summary = reporting_service.get_dashboard_summary(db_session)
    assert summary.orders_period == 2
    assert summary.orders_change_percent == 100.0  # 2 vs 1 previous
    assert summary.revenue_period == expected_today_revenue
    # Same product/price both periods, so 2 orders vs 1 is exactly double revenue too.
    assert summary.revenue_change_percent == 100.0


def test_dashboard_cancelled_orders_period_counts_cancelled_only(db_session):
    customer = _make_customer(db_session, phone="+919666600013")
    _, product = _seed_category_product(db_session, "dash-cancel", price=250)
    order = _place_cod_order(db_session, customer, product)
    order_service.self_service_cancel(db_session, order, customer_id=customer.id)

    summary = reporting_service.get_dashboard_summary(db_session)
    assert summary.cancelled_orders_period == 1
    # Cancelled orders never counted as real revenue/orders, here either.
    assert summary.orders_period == 0
    assert summary.revenue_period == 0.0


def test_dashboard_active_visitors_last_30_min_excludes_older_events(db_session):
    db_session.add(AnalyticsEvent(visitor_id="stale-visitor", event_type=AnalyticsEventType.VISIT, created_at=utcnow() - timedelta(hours=2)))
    db_session.commit()

    from app.modules.analytics import service as analytics_service

    analytics_service.record_visit(db_session, visitor_id="live-visitor-1")
    analytics_service.record_visit(db_session, visitor_id="live-visitor-2")

    summary = reporting_service.get_dashboard_summary(db_session)
    assert summary.active_visitors_last_30_min == 2  # the 2-hour-old one is excluded


def test_dashboard_sales_by_state_groups_by_delivery_state(db_session):
    _, product = _seed_category_product(db_session, "dash-state", price=100)

    tn_customer = _make_customer(db_session, phone="+919666600014")
    _place_cod_order(db_session, tn_customer, product)  # state="Tamil Nadu" (helper default)

    kl_customer = _make_customer(db_session, phone="+919666600015")
    if settings_service.check_serviceability(db_session, "600001").serviceable is False:
        settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode="600001"))
    cart = cart_service.get_or_create_cart(db_session, customer=kl_customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=product.variants[0].id, quantity=1)
    order_service.place_order(
        db_session, cart=cart, customer=kl_customer,
        payload=PlaceOrderIn(
            delivery_method="cod",
            address=dict(line1="Y", city="Chennai", state="Kerala", pincode="600001"),
        ),
    )

    summary = reporting_service.get_dashboard_summary(db_session)
    states = {row.state: row.order_count for row in summary.sales_by_state}
    assert states.get("Tamil Nadu") == 1
    assert states.get("Kerala") == 1


def test_dashboard_recent_orders_includes_customer_name_and_status(db_session):
    customer = _make_customer(db_session, phone="+919666600016")
    customer.name = "Real Customer"
    db_session.commit()
    _, product = _seed_category_product(db_session, "dash-recent", price=999)
    order = _place_cod_order(db_session, customer, product)

    summary = reporting_service.get_dashboard_summary(db_session)
    recent = next(r for r in summary.recent_orders if r.id == order.id)
    assert recent.customer_name == "Real Customer"
    assert recent.status == OrderStatus.CONFIRMED.value
    assert recent.total == float(order.total)


def test_dashboard_http_includes_f21_fields(client, db_session):
    owner_token = _staff_token(db_session)
    resp = client.get("/api/v1/reporting/dashboard", headers={"Authorization": f"Bearer {owner_token}"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    for field in (
        "revenue_period", "revenue_change_percent", "orders_period", "orders_change_percent",
        "cancelled_orders_period", "cancelled_orders_change_percent", "active_visitors_last_30_min",
        "daily", "sales_by_state", "recent_orders",
    ):
        assert field in body
    assert len(body["daily"]) == 7


# --- MEDIUM (pentest follow-up): an unpaid order counted as a real -----
# --- sale everywhere revenue is aggregated -------------------------------


def test_dashboard_excludes_unpaid_prepaid_orders_from_revenue(db_session):
    """A pentest pass found a prepaid order still sitting at PLACED —
    the gateway webhook hasn't confirmed payment yet — counted as real
    today_revenue/today_orders_count, identical to a CONFIRMED one."""
    customer = _make_customer(db_session, phone="+919666600020")
    _, product = _seed_category_product(db_session, "unpaid1", price=500)
    _place_prepaid_order(db_session, customer, product)

    summary = reporting_service.get_dashboard_summary(db_session)
    assert summary.today_orders_count == 0
    assert summary.today_revenue == 0.0


def test_sales_report_excludes_unpaid_prepaid_orders(db_session):
    customer = _make_customer(db_session, phone="+919666600021")
    _, product = _seed_category_product(db_session, "unpaid2", price=700)
    _place_prepaid_order(db_session, customer, product)

    report = reporting_service.get_sales_report(db_session)
    assert report.rows == []
    assert report.total_revenue == 0.0
    assert report.total_orders == 0


def test_sales_report_still_includes_returned_orders(db_session):
    """A completed, later-refunded sale is still a real sale here — only
    an order payment was never confirmed for (PLACED) is excluded. The
    Returns & Refunds report is where the refund gets reconciled back
    out, not this one (see _COUNTS_AS_SALE's own comment)."""
    customer = _make_customer(db_session, phone="+919666600022")
    _, product = _seed_category_product(db_session, "returned1", price=300)
    order = _place_cod_order(db_session, customer, product)
    order = _advance_to_delivered(db_session, order)
    order_service.transition_order_status(db_session, order, OrderStatus.RETURNED)
    db_session.commit()

    report = reporting_service.get_sales_report(db_session)
    assert len(report.rows) == 1
    assert report.total_revenue == 300.0


# --- MEDIUM (pentest follow-up): report date filters compared against --
# --- raw UTC midnight instead of the IST calendar day --------------------


def test_sales_report_date_filter_uses_ist_calendar_day_not_utc(db_session):
    """An order at 2024-06-02 00:30 IST (2024-06-01 19:00 UTC) is on the
    *2nd* by the owner's own calendar. A pentest pass found the raw-UTC
    filter placed it under the 1st instead — misfiling anything placed
    in the evening IST into the wrong day's report."""
    customer = _make_customer(db_session, phone="+919666600023")
    _, product = _seed_category_product(db_session, "istbound", price=100)
    order = _place_cod_order(db_session, customer, product, pincode="628501")
    order.created_at = datetime(2024, 6, 1, 19, 0, 0)  # 00:30 IST on the 2nd
    db_session.commit()

    report_2nd = reporting_service.get_sales_report(db_session, date_from=date(2024, 6, 2), date_to=date(2024, 6, 2))
    assert order.id in {r.order_id for r in report_2nd.rows}

    report_1st = reporting_service.get_sales_report(db_session, date_from=date(2024, 6, 1), date_to=date(2024, 6, 1))
    assert order.id not in {r.order_id for r in report_1st.rows}


def test_returns_report_date_filter_uses_ist_calendar_day_not_utc(db_session):
    customer = _make_customer(db_session, phone="+919666600024")
    _, product = _seed_category_product(db_session, "istbound-rtn", price=100)
    order = _place_cod_order(db_session, customer, product, pincode="628501")
    order = _advance_to_delivered(db_session, order)
    item = order.items[0]
    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=item.id,
        reason=ReturnReason.OTHER, photo_url=None,
    )
    ret.requested_at = datetime(2024, 6, 1, 19, 0, 0)  # 00:30 IST on the 2nd
    db_session.commit()

    report_2nd = reporting_service.get_returns_report(db_session, date_from=date(2024, 6, 2), date_to=date(2024, 6, 2))
    assert ret.id in {r.return_id for r in report_2nd.rows}

    report_1st = reporting_service.get_returns_report(db_session, date_from=date(2024, 6, 1), date_to=date(2024, 6, 1))
    assert ret.id not in {r.return_id for r in report_1st.rows}


# --- LOW (pentest follow-up): the returns/refunds report ignored the ----
# --- coupon discount, overstating every refund on a discounted order -----


def test_returns_report_refund_amount_subtracts_coupon_discount(db_session):
    """The same exploit shape as returns/service.py's own
    test_return_refund_excludes_coupon_discount, but for this report's
    own refund_amount: a Rs 2000 order (2 x Rs 1000) with a flat Rs 400
    coupon actually refunds (2000 - 400) + GST, not the pre-discount
    Rs 2000 — this report must show the same real figure
    resolve_return itself credited, via the same shared
    line_refund_amount function, not a second, drifting computation."""
    customer = _make_customer(db_session, phone="+919666600025")
    category = product_service.create_category(db_session, CategoryCreateIn(name="Cat-rtnrep", slug="cat-rtnrep"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="Item", slug="rtnrep", category_id=category.id, base_price=1000,
            variants=[VariantIn(size="M", color="Red", sku="SKU-rtnrep", price=1000, stock_qty=5)],
        ),
    )
    coupon_service.create_coupon(
        db_session, CouponCreateIn(code="RTNREP-FLAT400", discount_type=DiscountType.FLAT, value=400, per_user_limit=5)
    )
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode="628503"))
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=product.variants[0].id, quantity=2)
    cart_service.apply_coupon(db_session, cart, code="RTNREP-FLAT400", customer_id=customer.id)
    order = order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method="cod",
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode="628503"),
        ),
    )
    order = _advance_to_delivered(db_session, order)
    item = order.items[0]
    assert float(item.discount_amount) == 400.0

    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=item.id,
        reason=ReturnReason.OTHER, photo_url=None,
    )
    staff = Staff(name="Reports Clerk", phone="+919666699025", password_hash=hash_password("x"), role=StaffRole.STAFF)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    returns_service.resolve_return(
        db_session, ret.id, approve=True, refund_type=None, note=None, gateway=None, staff_id=staff.id,
    )

    report = reporting_service.get_returns_report(db_session)
    row = next(r for r in report.rows if r.return_id == ret.id)
    assert row.refund_amount < 2000.0  # never the full pre-discount 2000
    # The only line on the order — its refund (post-discount + its full
    # share of GST, matching resolve_return's own tax-inclusive math)
    # equals the order's own total exactly.
    assert row.refund_amount == float(order.total)
    assert report.total_refunded_amount == float(order.total)


# --- LOW (pentest follow-up): CSV/XLSX exports had no formula-injection -
# --- guard on staff-controlled product/category/size/color text ----------


def test_sales_report_csv_export_sanitizes_formula_injection(db_session):
    customer = _make_customer(db_session, phone="+919666600026")
    category = product_service.create_category(db_session, CategoryCreateIn(name="=1+1", slug="cat-formula"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="=1+1", slug="formula-item", category_id=category.id, base_price=100,
            variants=[VariantIn(size="=2+2", color="Red", sku="SKU-formula", price=100, stock_qty=5)],
        ),
    )
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode="628504"))
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=product.variants[0].id, quantity=1)
    order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method="cod",
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode="628504"),
        ),
    )

    report = reporting_service.get_sales_report(db_session)
    csv_text = reporting_service.render_sales_report_csv(report)
    assert "'=1+1" in csv_text
    assert "'=2+2" in csv_text
    # The raw, un-defused formula must never appear — every occurrence
    # of "=1+1" in the export is the sanitized "'=1+1" form.
    assert ",=1+1," not in csv_text and ",=1+1\r\n" not in csv_text

    xlsx_bytes = reporting_service.render_sales_report_xlsx(report)
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(xlsx_bytes))
    values = [cell.value for row in wb.active.iter_rows() for cell in row if cell.value is not None]
    assert any(isinstance(v, str) and v.startswith("'=1+1") for v in values)


def test_returns_report_csv_export_sanitizes_formula_injection(db_session):
    customer = _make_customer(db_session, phone="+919666600027")
    category = product_service.create_category(db_session, CategoryCreateIn(name="Cat-formularet", slug="cat-formularet"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name="=cmd|'/c calc'!A1", slug="formula-ret", category_id=category.id, base_price=100,
            variants=[VariantIn(size="M", color="Red", sku="SKU-formularet", price=100, stock_qty=5)],
        ),
    )
    order = _place_cod_order(db_session, customer, product, pincode="628505")
    order = _advance_to_delivered(db_session, order)
    item = order.items[0]
    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=item.id,
        reason=ReturnReason.OTHER, photo_url=None,
    )

    report = reporting_service.get_returns_report(db_session)
    row = next(r for r in report.rows if r.return_id == ret.id)
    assert row.product_name == "=cmd|'/c calc'!A1"  # unsanitized in the API response itself

    csv_text = reporting_service.render_returns_report_csv(report)
    assert "'=cmd|'/c calc'!A1" in csv_text


# --- LOW (pentest follow-up): an extreme date crashed reports/exports ---
# --- with a raw 500 instead of a clean result -----------------------------


def test_sales_report_handles_extreme_date_without_crashing(db_session):
    customer = _make_customer(db_session, phone="+919666600028")
    _, product = _seed_category_product(db_session, "extremedate", price=100)
    _place_cod_order(db_session, customer, product, pincode="628501")

    report = reporting_service.get_sales_report(db_session, date_to=date(9999, 12, 31))
    assert len(report.rows) == 1  # doesn't crash, and doesn't lose the real order either

    csv_text = reporting_service.render_sales_report_csv(report)
    assert "TOTAL" in csv_text
    reporting_service.render_sales_report_xlsx(report)  # doesn't crash either


def test_returns_report_handles_extreme_date_without_crashing(db_session):
    report = reporting_service.get_returns_report(db_session, date_to=date(9999, 12, 31))
    assert report.rows == []
    reporting_service.render_returns_report_csv(report)
    reporting_service.render_returns_report_xlsx(report)  # doesn't crash either


def test_reporting_endpoints_handle_extreme_date_via_http(client, db_session):
    owner_token = _staff_token(db_session, phone="+919666600029")
    headers = {"Authorization": f"Bearer {owner_token}"}
    resp = client.get(
        "/api/v1/reporting/sales", params={"date_to": "9999-12-31"}, headers=headers
    )
    assert resp.status_code == 200, resp.text
    resp = client.get(
        "/api/v1/reporting/sales/export.xlsx", params={"date_to": "9999-12-31"}, headers=headers
    )
    assert resp.status_code == 200, resp.text


# --- F80: the non-financial staff workload ---------------------------------


def test_staff_workload_counts_work_without_any_amounts(client, db_session):
    from app.modules.cms.models import ContactMessage
    from app.modules.returns.models import Return, ReturnStatus
    from app.modules.reviews.models import Review, ReviewStatus

    customer = _make_customer(db_session, phone="+919666600031")
    _category, product = _seed_category_product(db_session, "workload-saree", 800, stock=2, threshold=5)
    order = _place_cod_order(db_session, customer, product, qty=1)
    assert order.status == OrderStatus.CONFIRMED
    item = order.items[0]
    db_session.add_all([
        Review(
            order_item_id=item.id, customer_id=customer.id, product_id=product.id, rating=4,
            review_text="Nice", status=ReviewStatus.PENDING,
        ),
        Return(order_id=order.id, order_item_id=item.id, reason=ReturnReason.SIZE_FIT, status=ReturnStatus.REQUESTED),
        ContactMessage(name="A", email="a@example.com", message="Hello"),
        ContactMessage(name="B", email="b@example.com", message="Seen", is_read=True),
    ])
    db_session.commit()

    token = _staff_token(db_session, role=StaffRole.STAFF, phone="+919666600032")
    resp = client.get("/api/v1/staff/workload", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["to_pack_count"] == 1
    assert body["in_transit_count"] == 0
    assert body["pending_returns_count"] == 1
    assert body["pending_reviews_count"] == 1
    assert body["unread_messages_count"] == 1
    # Stock 2 → 1 after the order, below the threshold of 5.
    assert [v["stock_qty"] for v in body["low_stock_variants"]] == [1]
    # Revenue is owner-only (Module 13.1): no amount may leak through here.
    assert not any("revenue" in key or "total" in key or "amount" in key for key in body)


def test_staff_workload_requires_a_staff_session(client, db_session):
    assert client.get("/api/v1/staff/workload").status_code == 401
