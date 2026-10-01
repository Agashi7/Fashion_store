"use client";

import type { Coupon, CouponAnalytics, CouponCreateInput } from "@/lib/api/admin-coupons";

// Design reference: a user-provided screenshot of a multi-platform
// loyalty/fintech admin's "Coupon" screen (platforms like "Al Rajhi",
// "BenefitPay"). Real, honest adaptations agreed with the user up front
// (via AskUserQuestion) rather than assumed:
//   - No "platform" concept exists in this single-storefront store, so
//     every platform-specific element (chips, the "All Platform" filter,
//     the "Top Platform" KPI, the Platform Distribution donut) is
//     dropped rather than faked.
//   - "Revenue Impact" is rebuilt as a real "Total Discount Given" —
//     summed from the real Order.discount on every order that actually
//     redeemed a coupon (coupons/service.py::get_coupon_analytics),
//     not a guessed percentage of face value.
//   - "Top Platform" becomes "Top Coupon" — the single real
//     most-redeemed code.
//   - The Platform Distribution donut becomes a real Discount Type
//     distribution (flat vs percent, by redemption count).
//   - The kebab menu's Delete is dropped — there is no delete endpoint,
//     and a coupon is tied to real redemption/order history, so removing
//     one isn't safe to add lightly. Edit is real: the backend already
//     accepted updates to min order value/expiry/usage limits/
//     per-customer limit, just never exposed from this UI before.
export const INR = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });

// Derived, not stored — a coupon carries only `is_active`/`expires_at`,
// same fields the checkout-time validator (coupons/service.py) itself
// checks. "Disabled" wins over "Expired" when both are true (an admin
// who disabled a coupon meant to disable it, whether or not it also
// happens to be past its date).
export type DerivedStatus = "active" | "expired" | "disabled";

export function deriveStatus(coupon: Coupon, now: number): DerivedStatus {
  if (!coupon.is_active) return "disabled";
  if (coupon.expires_at && new Date(coupon.expires_at).getTime() < now) return "expired";
  return "active";
}

export const STATUS_LABEL: Record<DerivedStatus, string> = { active: "Active", expired: "Expired", disabled: "Disabled" };

export const STATUS_STYLE: Record<DerivedStatus, string> = {
  active: "bg-good-soft text-good",
  expired: "bg-warn-soft text-warn",
  disabled: "bg-danger/10 text-danger",
};

export const STATUS_FILTER_OPTIONS: (DerivedStatus | "all")[] = ["all", "active", "expired", "disabled"];

export const TREND_DAY_OPTIONS = [7, 30] as const;

export const PAGE_SIZE = 10;

export const emptyForm = (): CouponCreateInput => ({
  code: "",
  discount_type: "flat",
  value: 0,
  min_order_value: null,
  expires_at: null,
  usage_limit: null,
  per_user_limit: 1,
  is_active: true,
  category_ids: [],
  product_ids: [],
});

export function discountLabel(coupon: Coupon): string {
  return coupon.discount_type === "percent" ? `${coupon.value}%` : INR.format(coupon.value);
}

// Beyond ~10 points the line chart's per-point x-axis labels overlap —
// thin them out rather than render illegible text; every real data point
// still plots, just not every one gets its own label.
export function trendPoints(trend: CouponAnalytics["redemption_trend"]): { label: string; value: number }[] {
  const showEvery = trend.length > 10 ? Math.ceil(trend.length / 8) : 1;
  return trend.map((p, i) => ({
    label: i % showEvery === 0 ? new Date(p.date).toLocaleDateString("en-IN", { day: "numeric", month: "short" }) : "",
    value: p.redemptions,
  }));
}
