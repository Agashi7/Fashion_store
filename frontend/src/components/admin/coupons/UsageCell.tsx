"use client";

import type { Coupon } from "@/lib/api/admin-coupons";

export function UsageCell({ coupon }: { coupon: Coupon }) {
  if (coupon.usage_limit == null) {
    return <span className="text-ink-soft">{coupon.used_count} · No limit</span>;
  }
  const pct = Math.min(100, (coupon.used_count / coupon.usage_limit) * 100);
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 w-20 overflow-hidden rounded-full bg-line">
        <div className="h-full rounded-full bg-accent" style={{ width: `${pct}%` }} />
      </div>
      <span className="text-xs text-ink-soft">
        {coupon.used_count}/{coupon.usage_limit}
      </span>
    </div>
  );
}
