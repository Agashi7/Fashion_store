"""Dashboard + sales reporting endpoints — Module 8.

Owner-only throughout: Module 13.1 carves "financial reports" out of the
Staff role explicitly, and revenue is exactly what these show — unlike the
catalog endpoints (WP04), this isn't a judgment call.
"""
from datetime import date

from fastapi import APIRouter, Depends, Response

from app.api.deps import get_db, require_owner
from app.modules.reporting import service
from app.modules.reporting.schemas import DashboardSummaryOut, ReturnsReportOut, SalesReportOut

router = APIRouter(prefix="/reporting", tags=["reporting"], dependencies=[Depends(require_owner)])


@router.get("/dashboard", response_model=DashboardSummaryOut)
def dashboard_summary(db=Depends(get_db)) -> DashboardSummaryOut:
    return service.get_dashboard_summary(db)


@router.get("/sales", response_model=SalesReportOut)
def sales_report(
    db=Depends(get_db),
    date_from: date | None = None,
    date_to: date | None = None,
    category_id: str | None = None,
    product_id: str | None = None,
) -> SalesReportOut:
    return service.get_sales_report(db, date_from=date_from, date_to=date_to, category_id=category_id, product_id=product_id)


@router.get("/sales/export.csv")
def sales_report_csv(
    db=Depends(get_db),
    date_from: date | None = None,
    date_to: date | None = None,
    category_id: str | None = None,
    product_id: str | None = None,
) -> Response:
    report = service.get_sales_report(db, date_from=date_from, date_to=date_to, category_id=category_id, product_id=product_id)
    csv_text = service.render_sales_report_csv(report)
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=sales_report.csv"},
    )


_XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/sales/export.xlsx")
def sales_report_xlsx(
    db=Depends(get_db),
    date_from: date | None = None,
    date_to: date | None = None,
    category_id: str | None = None,
    product_id: str | None = None,
) -> Response:
    """Master Plan WP22 — Module 8.2 names "Excel/CSV" explicitly; WP09's
    Phase 2 baseline only ever shipped the CSV half."""
    report = service.get_sales_report(db, date_from=date_from, date_to=date_to, category_id=category_id, product_id=product_id)
    xlsx_bytes = service.render_sales_report_xlsx(report)
    return Response(
        content=xlsx_bytes,
        media_type=_XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": "attachment; filename=sales_report.xlsx"},
    )


@router.get("/returns", response_model=ReturnsReportOut)
def returns_report(db=Depends(get_db), date_from: date | None = None, date_to: date | None = None) -> ReturnsReportOut:
    """Master Plan WP22 — the Phase 2 baseline (WP09) had no returns/
    refunds visibility at all; a delivered-then-refunded order still
    counts as full revenue in the sales report above, so this is the
    only place that revenue gets a fuller picture."""
    return service.get_returns_report(db, date_from=date_from, date_to=date_to)


@router.get("/returns/export.csv")
def returns_report_csv(db=Depends(get_db), date_from: date | None = None, date_to: date | None = None) -> Response:
    report = service.get_returns_report(db, date_from=date_from, date_to=date_to)
    csv_text = service.render_returns_report_csv(report)
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=returns_report.csv"},
    )


@router.get("/returns/export.xlsx")
def returns_report_xlsx(db=Depends(get_db), date_from: date | None = None, date_to: date | None = None) -> Response:
    report = service.get_returns_report(db, date_from=date_from, date_to=date_to)
    xlsx_bytes = service.render_returns_report_xlsx(report)
    return Response(
        content=xlsx_bytes,
        media_type=_XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": "attachment; filename=returns_report.xlsx"},
    )
