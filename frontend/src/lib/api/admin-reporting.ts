/** Sales & returns reporting — Module 8 (WP09/WP22). Owner-only
 * throughout, unlike catalog/order endpoints — revenue is explicitly
 * carved out of the Staff role (Module 13.1), not a judgment call. The
 * dashboard summary (today's orders/revenue, low stock, top sellers)
 * lives in lib/api/dashboard.ts (F6); this covers the fuller,
 * filterable sales/returns reports and their CSV/XLSX exports. */
import { staffApi } from "@/lib/api";
import type { ApiComponents } from "@/lib/api";

export type SalesReport = ApiComponents["schemas"]["SalesReportOut"];
export type ReturnsReport = ApiComponents["schemas"]["ReturnsReportOut"];

export interface ReportFilters {
  dateFrom?: string;
  dateTo?: string;
  categoryId?: string;
  productId?: string;
}

export async function getSalesReport(filters: ReportFilters = {}): Promise<SalesReport> {
  const { data } = await staffApi.get<SalesReport>("/reporting/sales", {
    params: { date_from: filters.dateFrom, date_to: filters.dateTo, category_id: filters.categoryId, product_id: filters.productId },
  });
  return data;
}

export async function getReturnsReport(filters: Pick<ReportFilters, "dateFrom" | "dateTo"> = {}): Promise<ReturnsReport> {
  const { data } = await staffApi.get<ReturnsReport>("/reporting/returns", {
    params: { date_from: filters.dateFrom, date_to: filters.dateTo },
  });
  return data;
}

export type ReportKind = "sales" | "returns";
export type ReportFormat = "csv" | "xlsx";

/** Both export endpoints need the staff Bearer token, so they're
 * fetched as blobs and handed back as object URLs — same pattern as
 * every other admin document download in this app. */
export async function exportReportUrl(kind: ReportKind, format: ReportFormat, filters: ReportFilters = {}): Promise<string> {
  const { data } = await staffApi.get<Blob>(`/reporting/${kind}/export.${format}`, {
    params: { date_from: filters.dateFrom, date_to: filters.dateTo, category_id: filters.categoryId, product_id: filters.productId },
    responseType: "blob",
  });
  return URL.createObjectURL(data);
}
