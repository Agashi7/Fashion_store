from datetime import date, datetime

from app.core.time import ist_date_to_utc_bounds
from app.modules.reporting import service
from tests.test_reporting import _make_customer, _place_cod_order, _seed_category_product


def test_ist_new_year_is_not_reported_in_previous_utc_year(db_session, monkeypatch):
    customer = _make_customer(db_session)
    _, product = _seed_category_product(db_session, "boundary", 100)
    order = _place_cod_order(db_session, customer, product)
    order.created_at = datetime(2025, 12, 31, 19)  # Jan 1 00:30 IST
    db_session.commit()
    monkeypatch.setattr(service, "utcnow", lambda: datetime(2025, 12, 31, 20))
    months = service._current_year_monthly_revenue(db_session)
    assert months[0].month == "2026-01"
    assert months[0].revenue == float(order.total)
    assert service._current_year_revenue_by_category(db_session)[0].order_count == 1


def test_minimum_report_date_does_not_underflow():
    start, end = ist_date_to_utc_bounds(date.min)
    assert start == datetime.min
    assert end > start
