"""Advanced reporting/export — Master Plan WP22 (the Phase 2 baseline,
WP09, is covered by test_reporting.py). Two additions: real .xlsx export
for the existing sales report, and a new Returns & Refunds report.
"""
import io

from openpyxl import load_workbook

from app.core.security import TokenAudience, TokenType, create_token, hash_password
from app.modules.cart import service as cart_service
from app.modules.customers.models import Customer
from app.modules.orders import service as order_service
from app.modules.orders.models import Order, OrderStatus
from app.modules.orders.schemas import PlaceOrderIn
from app.modules.products import service as product_service
from app.modules.products.schemas import CategoryCreateIn, ProductCreateIn, VariantIn
from app.modules.reporting import service as reporting_service
from app.modules.returns import service as returns_service
from app.modules.returns.models import ReturnReason
from app.modules.settings import service as settings_service
from app.modules.settings.schemas import ServiceablePincodeIn
from app.modules.staff.models import Staff, StaffRole


def _staff_token(db_session, role=StaffRole.OWNER, phone="+919666700099") -> str:
    staff = Staff(name="Boss", phone=phone, password_hash=hash_password("x"), role=role)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return create_token(subject=staff.id, audience=TokenAudience.STAFF, token_type=TokenType.ACCESS, role=role.value)


def _make_customer(db_session, phone="+919666700001") -> Customer:
    customer = Customer(phone=phone, is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    return customer


def _make_staff_id(db_session, phone="+919666799001") -> str:
    staff = Staff(name="Returns Clerk", phone=phone, password_hash="x", role=StaffRole.STAFF)
    db_session.add(staff)
    db_session.commit()
    db_session.refresh(staff)
    return staff.id


def _seed_variant(db_session, slug, price=500, stock=10):
    category = product_service.create_category(db_session, CategoryCreateIn(name=f"Cat-{slug}", slug=f"cat-{slug}"))
    product = product_service.create_product(
        db_session,
        ProductCreateIn(
            name=f"Product {slug}", slug=slug, category_id=category.id, base_price=price,
            variants=[VariantIn(size="M", color="Red", sku=f"SKU-{slug}", price=price, stock_qty=stock)],
        ),
    )
    return product.variants[0]


def _place_cod_order(db_session, customer, variant, qty=1, pincode="629101"):
    settings_service.create_pincode(db_session, ServiceablePincodeIn(pincode=pincode))
    cart = cart_service.get_or_create_cart(db_session, customer=customer, guest_session_token=None)
    cart_service.add_item(db_session, cart, variant_id=variant.id, quantity=qty)
    return order_service.place_order(
        db_session, cart=cart, customer=customer,
        payload=PlaceOrderIn(
            delivery_method="cod",
            address=dict(line1="X", city="Kovilpatti", state="Tamil Nadu", pincode=pincode),
        ),
    )


def _advance_to_delivered(db_session, order: Order) -> Order:
    for target in (OrderStatus.PACKED, OrderStatus.SHIPPED, OrderStatus.OUT_FOR_DELIVERY, OrderStatus.DELIVERED):
        order_service.transition_order_status(db_session, order, target)
    db_session.commit()
    db_session.refresh(order)
    return order


# ---------------------------------------------------------------------
# Sales report .xlsx export
# ---------------------------------------------------------------------

def test_sales_report_xlsx_export_contains_rows_and_total(db_session):
    customer = _make_customer(db_session)
    variant = _seed_variant(db_session, "xlsx1", price=250)
    _place_cod_order(db_session, customer, variant)

    report = reporting_service.get_sales_report(db_session)
    xlsx_bytes = reporting_service.render_sales_report_xlsx(report)

    workbook = load_workbook(io.BytesIO(xlsx_bytes))
    sheet = workbook.active
    values = [[cell.value for cell in row] for row in sheet.iter_rows()]

    header, data_row = values[0], values[1]
    assert header[0] == "order_id"
    assert data_row[3] == "Product xlsx1"  # product_name column
    assert data_row[9] == 250.0  # line_total column
    # Blank separator row, then the bold TOTAL row.
    assert values[-1][6] == "TOTAL"
    assert values[-1][7] == 1  # total_quantity
    assert values[-1][9] == 250.0  # total_revenue


def test_owner_can_download_sales_xlsx_via_http(client, db_session):
    owner_token = _staff_token(db_session)
    resp = client.get(
        "/api/v1/reporting/sales/export.xlsx", headers={"Authorization": f"Bearer {owner_token}"}
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    # A genuine .xlsx is a zip archive — sanity-check the magic bytes rather
    # than just trusting the content-type header.
    assert resp.content[:2] == b"PK"


# ---------------------------------------------------------------------
# Returns & Refunds report
# ---------------------------------------------------------------------

def test_returns_report_includes_unresolved_requests_with_no_refund_amount(db_session):
    customer = _make_customer(db_session, phone="+919666700002")
    variant = _seed_variant(db_session, "ret1")
    order = _place_cod_order(db_session, customer, variant)
    order = _advance_to_delivered(db_session, order)
    returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=order.items[0].id,
        reason=ReturnReason.SIZE_FIT, photo_url=None,
    )

    report = reporting_service.get_returns_report(db_session)
    assert report.total_requests == 1
    assert report.rows[0].status == "requested"
    assert report.rows[0].refund_amount is None
    assert report.total_refunded_amount == 0.0
    assert report.requests_by_reason == {"size_fit": 1}


def test_returns_report_computes_refund_amount_for_refunded_cod_return(db_session):
    customer = _make_customer(db_session, phone="+919666700003")
    variant = _seed_variant(db_session, "ret2", price=800)
    order = _place_cod_order(db_session, customer, variant)
    order = _advance_to_delivered(db_session, order)
    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=order.items[0].id,
        reason=ReturnReason.DAMAGED, photo_url=None,
    )
    staff_id = _make_staff_id(db_session)
    returns_service.resolve_return(
        db_session, ret.id, approve=True, refund_type=None, note=None, gateway=None, staff_id=staff_id
    )
    db_session.commit()

    report = reporting_service.get_returns_report(db_session)
    assert report.total_requests == 1
    row = report.rows[0]
    assert row.status == "refunded"
    assert row.refund_type == "store_credit"
    # The only line on the order — its refund (no discount here, plus
    # its full share of GST) equals the order's own total exactly.
    expected = float(order.total)
    assert row.refund_amount == expected
    assert report.total_refunded_amount == expected
    assert report.refunded_amount_by_type == {"store_credit": expected}


def test_returns_report_rejected_request_has_no_refund_amount(db_session):
    customer = _make_customer(db_session, phone="+919666700004")
    variant = _seed_variant(db_session, "ret3")
    order = _place_cod_order(db_session, customer, variant)
    order = _advance_to_delivered(db_session, order)
    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=order.items[0].id,
        reason=ReturnReason.CHANGED_MIND, photo_url=None,
    )
    staff_id = _make_staff_id(db_session, phone="+919666799002")
    returns_service.resolve_return(
        db_session, ret.id, approve=False, refund_type=None, note="Outside window", gateway=None, staff_id=staff_id
    )
    db_session.commit()

    report = reporting_service.get_returns_report(db_session)
    assert report.rows[0].status == "rejected"
    assert report.rows[0].refund_amount is None
    assert report.total_refunded_amount == 0.0


def test_returns_report_csv_and_xlsx_exports(db_session):
    customer = _make_customer(db_session, phone="+919666700005")
    variant = _seed_variant(db_session, "ret4", price=300)
    order = _place_cod_order(db_session, customer, variant)
    order = _advance_to_delivered(db_session, order)
    ret = returns_service.request_return(
        db_session, order=order, customer_id=customer.id, order_item_id=order.items[0].id,
        reason=ReturnReason.QUALITY_ISSUE, photo_url=None,
    )
    staff_id = _make_staff_id(db_session, phone="+919666799003")
    returns_service.resolve_return(
        db_session, ret.id, approve=True, refund_type=None, note=None, gateway=None, staff_id=staff_id
    )
    db_session.commit()

    report = reporting_service.get_returns_report(db_session)

    csv_text = reporting_service.render_returns_report_csv(report)
    assert "Product ret4" in csv_text
    assert "TOTAL REFUNDED" in csv_text
    # No discount on this order — the refund is the order's own total
    # (list price + GST), not the pre-tax 300.00.
    assert f"{float(order.total):.2f}" in csv_text

    xlsx_bytes = reporting_service.render_returns_report_xlsx(report)
    workbook = load_workbook(io.BytesIO(xlsx_bytes))
    values = [[cell.value for cell in row] for row in workbook.active.iter_rows()]
    assert values[1][2] == "Product ret4"  # product_name column
    assert values[-1][7] == "TOTAL REFUNDED"
    assert values[-1][8] == float(order.total)


def test_owner_can_access_returns_report_via_http(client, db_session):
    owner_token = _staff_token(db_session, phone="+919666700006")
    headers = {"Authorization": f"Bearer {owner_token}"}

    resp = client.get("/api/v1/reporting/returns", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["total_requests"] == 0

    resp = client.get("/api/v1/reporting/returns/export.csv", headers=headers)
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")

    resp = client.get("/api/v1/reporting/returns/export.xlsx", headers=headers)
    assert resp.status_code == 200
    assert resp.content[:2] == b"PK"


def test_returns_endpoints_require_owner_role(client, db_session):
    staff_token = _staff_token(db_session, role=StaffRole.STAFF, phone="+919666700007")
    resp = client.get("/api/v1/reporting/returns", headers={"Authorization": f"Bearer {staff_token}"})
    assert resp.status_code == 403

    resp = client.get("/api/v1/reporting/returns")
    assert resp.status_code == 401
