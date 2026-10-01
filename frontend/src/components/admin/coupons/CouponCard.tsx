"use client";

import type { Coupon } from "@/lib/api/admin-coupons";
import { DerivedStatus, INR, STATUS_LABEL, STATUS_STYLE, discountLabel } from "@/components/admin/coupons/coupon-utils";
import { CouponRowMenu } from "@/components/admin/coupons/CouponRowMenu";
import { formatDate } from "@/lib/format";

export function CouponCard({ coupon, status, onSaved }: { coupon: Coupon; status: DerivedStatus; onSaved: (updated: Coupon) => void }) {
  return (
    <li className="flex flex-col gap-1.5 rounded-lg border border-line p-3 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <span className="font-mono text-ink">{coupon.code}</span>
        <div className="flex items-center gap-2">
          <span className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium ${STATUS_STYLE[status]}`}>{STATUS_LABEL[status]}</span>
          <CouponRowMenu coupon={coupon} onSaved={onSaved} />
        </div>
      </div>
      <div className="flex flex-wrap gap-3 text-xs text-ink-soft">
        <span>{discountLabel(coupon)} off</span>
        {coupon.min_order_value != null && <span>min order {INR.format(coupon.min_order_value)}</span>}
        <span>
          used {coupon.used_count}
          {coupon.usage_limit != null ? ` / ${coupon.usage_limit}` : ""}
        </span>
        <span>{coupon.per_user_limit}/customer</span>
        <span>{coupon.expires_at ? `expires ${formatDate(coupon.expires_at)}` : "no expiry"}</span>
      </div>
    </li>
  );
}
