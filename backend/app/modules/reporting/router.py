"""Dashboard + sales reporting endpoints — Module 8.

Owner-only throughout: Module 13.1 carves "financial reports" out of the
Staff role explicitly, and revenue is exactly what these show — unlike the
catalog endpoints (WP04), this isn't a judgment call.
"""
from datetime import date

from fastapi import APIRouter, Depends, Response

from app.api.deps import get_db, require_owner
from app.modules.reporting import service
from app.modules.reporting.schemas import DashboardSummaryOut, SalesReportOut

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
