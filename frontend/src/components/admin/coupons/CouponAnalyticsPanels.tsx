"use client";

import { DonutChart } from "@/components/admin/DonutChart";
import { StatCard } from "@/components/admin/StatCard";
import { WeeklyLineChart } from "@/components/admin/WeeklyLineChart";
import type { CouponAnalytics } from "@/lib/api/admin-coupons";
import { INR, TREND_DAY_OPTIONS, trendPoints } from "./coupon-utils";

/** The four KPI cards plus the redemption-trend and discount-type charts. */
export function CouponAnalyticsPanels({
  kpis,
  analytics,
  trendDays,
  onTrendDaysChange,
}: {
  kpis: { active: number; redemptions: number } | null;
  analytics: CouponAnalytics | null;
  trendDays: 7 | 30;
  onTrendDaysChange: (days: 7 | 30) => void;
}) {
  const flatDonutTotal = analytics ? analytics.discount_type_breakdown.reduce((sum, b) => sum + b.redemptions, 0) : 0;

  return (
    <>
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <StatCard label="Active Coupons" value={kpis ? String(kpis.active) : "…"} />
        <StatCard label="Total Redemptions" value={kpis ? String(kpis.redemptions) : "…"} />
        <StatCard label="Total Discount Given" value={analytics ? INR.format(analytics.total_discount_given) : "…"} />
        <StatCard
          label="Top Coupon"
          value={analytics ? (analytics.top_coupon ? `${analytics.top_coupon.code} · ${analytics.top_coupon.redemptions}×` : "—") : "…"}
        />
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-lg border border-line bg-surface p-4">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-medium text-ink">Redemption Trends</h2>
            <div className="flex gap-1 rounded-md border border-line p-0.5">
              {TREND_DAY_OPTIONS.map((d) => (
                <button
                  key={d}
                  type="button"
                  onClick={() => onTrendDaysChange(d)}
                  className={`rounded px-2.5 py-1 text-xs font-medium ${
                    trendDays === d ? "bg-accent text-accent-ink" : "text-ink-soft hover:text-ink"
                  }`}
                >
                  Last {d} days
                </button>
              ))}
            </div>
          </div>
          {analytics ? <WeeklyLineChart points={trendPoints(analytics.redemption_trend)} /> : <p className="text-sm text-ink-soft">Loading…</p>}
        </div>

        <div className="rounded-lg border border-line bg-surface p-4">
          <h2 className="mb-4 text-sm font-medium text-ink">Redemptions by Discount Type</h2>
          {analytics ? (
            flatDonutTotal === 0 ? (
              <p className="text-sm text-ink-soft">No redemptions yet.</p>
            ) : (
              <DonutChart
                centerLabel="Redemptions"
                centerValue={String(flatDonutTotal)}
                segments={[
                  {
                    label: "Flat ₹",
                    value: analytics.discount_type_breakdown.find((b) => b.discount_type === "flat")?.redemptions ?? 0,
                    color: "var(--color-accent)",
                  },
                  {
                    label: "Percent %",
                    value: analytics.discount_type_breakdown.find((b) => b.discount_type === "percent")?.redemptions ?? 0,
                    color: "var(--color-good)",
                  },
                ]}
              />
            )
          ) : (
            <p className="text-sm text-ink-soft">Loading…</p>
          )}
        </div>
      </div>
    </>
  );
}
