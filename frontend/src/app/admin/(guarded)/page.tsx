"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useStaffStore } from "@/store/staff-store";
import { getDashboardSummary } from "@/lib/api/dashboard";
import type { DashboardSummary } from "@/lib/api/dashboard";
import { listAdminOrders } from "@/lib/api/admin-orders";
import { errorMessage } from "@/lib/api/error-message";
import { formatInr } from "@/lib/format";

// /reporting is require_owner, not require_any_staff (Module 13.1 carves
// financial reports out of the Staff role explicitly) — so this renders
// two different dashboards rather than one that 403s for half its
// audience: the owner gets the real summary, staff gets a fulfillment
// shortcut with a plain order count they *are* allowed to see.
export default function AdminDashboardPage() {
  const staff = useStaffStore((state) => state.staff);

  if (!staff) return <p className="text-sm text-ink-soft">Loading…</p>;

  return staff.role === "owner" ? <OwnerDashboard /> : <StaffDashboard />;
}

function OwnerDashboard() {
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getDashboardSummary()
      .then(setSummary)
      .catch((err) => setError(errorMessage(err)));
  }, []);

  if (error) return <p className="text-sm text-danger">{error}</p>;
  if (!summary) return <p className="text-sm text-ink-soft">Loading…</p>;

  return (
    <div className="flex flex-col gap-6">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <StatCard label="Today's orders" value={String(summary.today_orders_count)} />
        <StatCard label="Today's revenue" value={formatInr(summary.today_revenue)} />
        <StatCard label="Pending to pack" value={String(summary.pending_to_pack_count)} href="/admin/orders?status=confirmed" />
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <div className="rounded-lg border border-line bg-surface p-4">
          <h2 className="mb-3 text-sm font-medium text-ink">Low stock</h2>
          {summary.low_stock_variants.length === 0 ? (
            <p className="text-sm text-ink-soft">Nothing low on stock.</p>
          ) : (
            <ul className="flex flex-col gap-2 text-sm">
              {summary.low_stock_variants.map((v) => (
                <li key={v.variant_id} className="flex justify-between">
                  <span className="text-ink">
                    {v.product_name} — {v.size}/{v.color}
                  </span>
                  <span className="font-medium text-warn">{v.stock_qty} left</span>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-lg border border-line bg-surface p-4">
          <h2 className="mb-3 text-sm font-medium text-ink">Top selling</h2>
          {summary.top_selling_products.length === 0 ? (
            <p className="text-sm text-ink-soft">No sales yet.</p>
          ) : (
            <ul className="flex flex-col gap-2 text-sm">
              {summary.top_selling_products.map((p) => (
                <li key={p.product_id} className="flex justify-between">
                  <span className="text-ink">{p.product_name}</span>
                  <span className="text-ink-soft">
                    {p.units_sold} sold · {formatInr(p.revenue)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}

function StaffDashboard() {
  const [pendingCount, setPendingCount] = useState<number | null>(null);

  useEffect(() => {
    listAdminOrders({ status: "confirmed" })
      .then((orders) => setPendingCount(orders.length))
      .catch(() => setPendingCount(null));
  }, []);

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-lg font-semibold text-ink">Fulfillment</h1>
      <Link
        href="/admin/orders?status=confirmed"
        className="flex max-w-sm flex-col gap-1 rounded-lg border border-line bg-surface p-4 hover:border-accent"
      >
        <span className="text-xs font-medium text-ink-soft">Confirmed, ready to pack</span>
        <span className="text-2xl font-semibold text-ink">{pendingCount ?? "…"}</span>
      </Link>
      <Link href="/admin/orders" className="self-start text-sm text-accent underline">
        View all orders →
      </Link>
    </div>
  );
}

function StatCard({ label, value, href }: { label: string; value: string; href?: string }) {
  const content = (
    <div className="rounded-lg border border-line bg-surface p-4">
      <span className="text-xs font-medium text-ink-soft">{label}</span>
      <div className="text-2xl font-semibold text-ink">{value}</div>
    </div>
  );
  return href ? (
    <Link href={href} className="hover:border-accent">
      {content}
    </Link>
  ) : (
    content
  );
}
