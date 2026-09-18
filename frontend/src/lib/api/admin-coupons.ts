/** Coupon admin CRUD — Module 12.1 (`(admin)/marketing/` route group in the
 * spec, though the router itself lives at `/coupons`). `require_any_staff`
 * throughout — creating a discount code is treated as day-to-day catalog/
 * marketing upkeep, not a financial control (unlike the broadcast/
 * reporting endpoints, which are owner-only).
 *
 * Known backend gap, not fixed here: `CouponOut` has no `category_ids`/
 * `product_ids` — a coupon's scope (set once at creation via
 * `CouponCreateIn`) is write-only from the admin UI's point of view; there
 * is no way to read back which categories/products a coupon is scoped to
 * once created, and `CouponUpdateIn` has no way to change scope after the
 * fact either. The create form still offers scoping (it's a real,
 * useful capability), but the list/edit view can only show and change the
 * commercial terms (value, limits, expiry, active) that `CouponOut`/
 * `CouponUpdateIn` actually expose.
 */
import { staffApi } from "@/lib/api";
import type { ApiComponents } from "@/lib/api";

export type Coupon = ApiComponents["schemas"]["CouponOut"];
export type CouponCreateInput = ApiComponents["schemas"]["CouponCreateIn"];
export type CouponUpdateInput = ApiComponents["schemas"]["CouponUpdateIn"];
export type DiscountType = ApiComponents["schemas"]["DiscountType"];
export type CouponAnalytics = ApiComponents["schemas"]["CouponAnalyticsOut"];

export async function listCoupons(): Promise<Coupon[]> {
  const { data } = await staffApi.get<Coupon[]>("/coupons");
  return data;
}

export async function createCoupon(input: CouponCreateInput): Promise<Coupon> {
  const { data } = await staffApi.post<Coupon>("/coupons", input);
  return data;
}

export async function updateCoupon(couponId: string, input: CouponUpdateInput): Promise<Coupon> {
  const { data } = await staffApi.patch<Coupon>(`/coupons/${couponId}`, input);
  return data;
}

// F29 — real figures behind the redesign's KPI row + charts: total
// discount given (Order.discount on coupon-redeemed orders, not a
// guessed percentage), the single most-redeemed coupon, a real
// day-bucketed redemption trend, and redemptions by discount type in
// place of the reference's platform breakdown (no platform concept
// exists in this single-storefront store).
export async function getCouponAnalytics(trendDays: 7 | 30 = 7): Promise<CouponAnalytics> {
  const { data } = await staffApi.get<CouponAnalytics>("/coupons/analytics", { params: { trend_days: trendDays } });
  return data;
}
