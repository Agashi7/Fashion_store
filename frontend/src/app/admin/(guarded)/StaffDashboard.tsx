"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { DashboardError, DashboardSkeleton } from "@/components/admin/DashboardStates";
import { OrderPipeline } from "@/components/admin/OrderPipeline";
import { errorMessage } from "@/lib/api/error-message";
import { getStaffWorkload } from "@/lib/api/staff";
import type { Staff, StaffWorkload } from "@/lib/api/staff";

type Tone = "default" | "warn" | "danger";

interface Task {
  key: string;
  label: string;
  hint: string;
  /** The verb on the row's button; the row's accessible name is
   * "<action>: <label>" so a bare "Hand over" is never ambiguous. */
  action: string;
  count: number;
  href: string;
  tone: Tone;
}

// Ordered by urgency, not by page: orders the customer is waiting on first,
// then returns and stock-outs, then the housekeeping queues.
function buildTasks(w: StaffWorkload): Task[] {
  return [
    { key: "pack", label: "Orders to pack", hint: "Confirmed, waiting for you", action: "Start packing", count: w.to_pack_count, href: "/admin/orders?status=confirmed", tone: "default" },
    { key: "ship", label: "Packed, ready to ship", hint: "Hand over to the courier", action: "Hand over", count: w.packed_count, href: "/admin/orders?status=packed", tone: "default" },
    { key: "returns", label: "Returns to review", hint: "Customers are waiting", action: "Review returns", count: w.pending_returns_count, href: "/admin/returns", tone: "warn" },
    { key: "oos", label: "Out of stock", hint: "Active variants at zero", action: "Restock", count: w.out_of_stock_count, href: "/admin/catalog", tone: "danger" },
    { key: "reviews", label: "Reviews to moderate", hint: "Pending approval", action: "Moderate", count: w.pending_reviews_count, href: "/admin/reviews", tone: "default" },
    { key: "messages", label: "Unread messages", hint: "From the Contact page", action: "Read messages", count: w.unread_messages_count, href: "/admin/content/messages", tone: "default" },
  ];
}

const TONE_CLASS: Record<Tone, string> = {
  default: "text-ink",
  warn: "text-warn",
  danger: "text-danger",
};

const CARD = "rounded-lg border border-line bg-surface p-5";

/** The non-owner dashboard (F80, redesigned F85): a queue of what is waiting
 * on this person, most urgent first, built from the real counts the API lets
 * staff see. The first thing with work in it gets the one filled button.
 * Revenue and trends are owner-only and deliberately absent. */
export function StaffDashboard({ staff, initialWorkload }: { staff: Staff | null; initialWorkload: StaffWorkload | null }) {
  const [workload, setWorkload] = useState<StaffWorkload | null>(initialWorkload);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (initialWorkload !== null && attempt === 0) return; // server-rendered: already here
    let cancelled = false;
    getStaffWorkload()
      .then((next) => {
        if (!cancelled) setWorkload(next);
      })
      .catch((err) => {
        if (!cancelled) setError(errorMessage(err));
      });
    return () => {
      cancelled = true;
    };
  }, [initialWorkload, attempt]);

  if (error) {
    return (
      <DashboardError
        message={error}
        onRetry={() => {
          setError(null);
          setWorkload(null);
          setAttempt((n) => n + 1);
        }}
      />
    );
  }
  if (!workload) return <DashboardSkeleton variant="staff" />;

  const tasks = buildTasks(workload);
  const open = tasks.filter((t) => t.count > 0);
  const first = open[0] ?? null;
  const firstName = staff?.name?.split(" ")[0];

  return (
    <div className="flex flex-col gap-6">
      <section className="flex flex-col gap-1">
        <h2 className="font-serif text-3xl font-semibold text-ink">{firstName ? `Welcome, ${firstName}` : "Welcome"}</h2>
        <p className="text-sm text-ink-soft" data-testid="staff-summary">
          {first === null
            ? "You're all caught up. Nothing is waiting on you right now."
            : `${open.length} ${open.length === 1 ? "thing needs" : "things need"} your attention. Start with ${first.label.toLowerCase()}.`}
        </p>
      </section>

      <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-12">
        <section className="rounded-lg border border-line bg-surface lg:col-span-8" aria-labelledby="queue-title">
          <div className="px-5 pb-3 pt-5">
            <h2 id="queue-title" className="text-sm font-semibold text-ink">Your queue</h2>
            <p className="text-[13px] text-ink-soft">Most urgent first</p>
          </div>
          <ul>
            {tasks.map((task) => {
              const isFirst = first?.key === task.key;
              const isClear = task.count === 0;
              return (
                <li
                  key={task.key}
                  className={`grid grid-cols-[3.5rem_minmax(0,1fr)] items-center gap-x-4 gap-y-3 border-t border-line px-5 sm:grid-cols-[4.5rem_minmax(0,1fr)_auto] ${
                    isFirst ? "border-t-transparent bg-accent/10 py-5" : "py-4"
                  }`}
                >
                  <span
                    className={`font-semibold tracking-tight tabular-nums ${isFirst ? "text-4xl text-accent" : "text-3xl"} ${
                      isClear ? "text-ink-soft" : isFirst ? "" : TONE_CLASS[task.tone]
                    }`}
                  >
                    {task.count}
                  </span>
                  <span className="flex min-w-0 flex-col">
                    <span className={`font-semibold text-ink ${isFirst ? "text-base" : "text-sm"}`}>{task.label}</span>
                    <span className="text-[13px] text-ink-soft">{isClear ? "All clear" : task.hint}</span>
                  </span>
                  <Link
                    href={task.href}
                    aria-label={`${isClear ? "Open" : task.action}: ${task.label}`}
                    data-testid={`task-${task.key}`}
                    className={`col-span-full inline-flex min-h-11 items-center justify-center whitespace-nowrap rounded-lg px-5 text-sm font-semibold transition-transform active:scale-[0.97] sm:col-span-1 ${
                      isFirst
                        ? "bg-accent text-accent-ink"
                        : isClear
                          ? "text-ink-soft underline underline-offset-4 hover:text-ink"
                          : "border border-line text-ink hover:bg-bg"
                    }`}
                  >
                    {isClear ? "Open" : task.action}
                  </Link>
                </li>
              );
            })}
          </ul>
        </section>

        <div className="flex flex-col gap-4 lg:col-span-4">
          <section className={CARD} aria-labelledby="flow-title">
            <h2 id="flow-title" className="text-sm font-semibold text-ink">Where orders are now</h2>
            <p className="text-[13px] text-ink-soft">Confirmed and packed orders are yours to move.</p>
            <div className="mt-5">
              <OrderPipeline
                label="Order pipeline"
                stages={[
                  { key: "confirmed", label: "Confirmed", hint: "Waiting to be packed", count: workload.to_pack_count, active: true },
                  { key: "packed", label: "Packed", hint: "Ready for the courier", count: workload.packed_count, active: true },
                  { key: "transit", label: "In transit", hint: "With the courier", count: workload.in_transit_count },
                ]}
              />
            </div>
          </section>

          <section className={CARD} aria-labelledby="low-title">
            <div className="flex items-baseline justify-between gap-2">
              <h2 id="low-title" className="text-sm font-semibold text-ink">Running low</h2>
              <Link href="/admin/catalog" className="inline-flex min-h-11 items-center text-sm font-medium text-accent underline underline-offset-4 hover:text-ink">
                Open catalog
              </Link>
            </div>
            {workload.low_stock_variants.length === 0 ? (
              <p className="text-sm text-ink-soft">Nothing is running low on stock.</p>
            ) : (
              <ul className="flex flex-col text-sm">
                {workload.low_stock_variants.map((v) => (
                  <li key={v.variant_id} className="border-t border-line first:border-t-0">
                    <Link
                      href={`/admin/catalog/products/${v.product_id}`}
                      className="flex min-h-11 items-center justify-between gap-3 py-2 hover:text-accent"
                    >
                      <span className="min-w-0">
                        <span className="block truncate text-ink" title={v.product_name}>{v.product_name}</span>
                        <span className="block text-[13px] text-ink-soft">{v.size} / {v.color}</span>
                      </span>
                      <span className={`shrink-0 font-semibold tabular-nums ${v.stock_qty <= 1 ? "text-danger" : "text-warn"}`}>{v.stock_qty} left</span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
