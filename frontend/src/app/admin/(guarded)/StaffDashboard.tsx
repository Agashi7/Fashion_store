"use client";

import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { errorMessage } from "@/lib/api/error-message";
import { getStaffWorkload } from "@/lib/api/staff";
import type { Staff, StaffWorkload } from "@/lib/api/staff";

type Tone = "default" | "warn" | "danger";

interface Task {
  key: string;
  label: string;
  hint: string;
  count: number;
  href: string;
  tone: Tone;
  icon: ReactNode;
}

function buildTasks(w: StaffWorkload): Task[] {
  return [
    { key: "pack", label: "Orders to pack", hint: "Confirmed, waiting for you", count: w.to_pack_count, href: "/admin/orders?status=confirmed", tone: "default", icon: <PackIcon /> },
    { key: "ship", label: "Packed, ready to ship", hint: "Hand over to the courier", count: w.packed_count, href: "/admin/orders?status=packed", tone: "default", icon: <TruckIcon /> },
    { key: "returns", label: "Returns to review", hint: "Customers are waiting", count: w.pending_returns_count, href: "/admin/returns", tone: "warn", icon: <ReturnIcon /> },
    { key: "reviews", label: "Reviews to moderate", hint: "Pending approval", count: w.pending_reviews_count, href: "/admin/reviews", tone: "default", icon: <StarIcon /> },
    { key: "messages", label: "Unread messages", hint: "From the Contact page", count: w.unread_messages_count, href: "/admin/content/messages", tone: "default", icon: <MailIcon /> },
    { key: "oos", label: "Out of stock", hint: "Active variants at zero", count: w.out_of_stock_count, href: "/admin/catalog", tone: "danger", icon: <BoxIcon /> },
  ];
}

const TONE_CLASS: Record<Tone, string> = {
  default: "text-ink",
  warn: "text-warn",
  danger: "text-danger",
};

/** The non-owner dashboard (F80): a to-do list of what is waiting on this
 * person, built from the real counts the API lets staff see. Revenue and
 * trends are owner-only and deliberately absent. */
export function StaffDashboard({ staff, initialWorkload }: { staff: Staff | null; initialWorkload: StaffWorkload | null }) {
  const [workload, setWorkload] = useState<StaffWorkload | null>(initialWorkload);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (initialWorkload !== null) return; // server-rendered: already here
    getStaffWorkload()
      .then(setWorkload)
      .catch((err) => setError(errorMessage(err)));
  }, [initialWorkload]);

  if (error) return <p className="text-sm text-danger">{error}</p>;
  if (!workload) return <p className="text-sm text-ink-soft">Loading…</p>;

  const tasks = buildTasks(workload);
  const open = tasks.filter((t) => t.count > 0);
  const firstName = staff?.name?.split(" ")[0];

  return (
    <div className="flex flex-col gap-6">
      <section className="flex flex-col gap-1">
        <h2 className="font-serif text-2xl font-semibold text-ink">{firstName ? `Welcome, ${firstName}` : "Welcome"}</h2>
        <p className="text-sm text-ink-soft" data-testid="staff-summary">
          {open.length === 0
            ? "You're all caught up — nothing is waiting on you right now."
            : `${open.length} ${open.length === 1 ? "thing needs" : "things need"} your attention.`}
        </p>
      </section>

      <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {tasks.map((task) => (
          <li key={task.key}>
            <Link
              href={task.href}
              className="group flex h-full items-center gap-4 rounded-lg border border-line bg-surface p-4 transition-colors hover:border-accent"
            >
              <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-bg text-ink-soft group-hover:text-accent">
                {task.icon}
              </span>
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="text-sm font-medium text-ink">{task.label}</span>
                <span className="truncate text-xs text-ink-soft">{task.hint}</span>
              </span>
              <span className={`text-2xl font-semibold tabular-nums ${task.count > 0 ? TONE_CLASS[task.tone] : "text-ink-soft"}`}>
                {task.count}
              </span>
            </Link>
          </li>
        ))}
      </ul>

      <section className="rounded-lg border border-line bg-surface p-4">
        <div className="mb-3 flex items-center justify-between gap-2">
          <h2 className="text-sm font-medium text-ink">Running low</h2>
          <Link href="/admin/catalog" className="text-xs text-accent underline">
            Open catalog →
          </Link>
        </div>
        {workload.low_stock_variants.length === 0 ? (
          <p className="text-sm text-ink-soft">Nothing is running low on stock.</p>
        ) : (
          <ul className="flex flex-col divide-y divide-line text-sm">
            {workload.low_stock_variants.map((v) => (
              <li key={v.variant_id}>
                <Link
                  href={`/admin/catalog/products/${v.product_id}`}
                  className="flex items-center justify-between gap-3 py-2.5 hover:text-accent"
                >
                  <span className="min-w-0 truncate text-ink">
                    {v.product_name}
                    <span className="text-ink-soft"> — {v.size} / {v.color}</span>
                  </span>
                  <span className="shrink-0 font-medium text-warn">{v.stock_qty} left</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

const ICON = { width: 20, height: 20, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 1.8, "aria-hidden": true } as const;

function PackIcon() {
  return (
    <svg {...ICON}>
      <path d="M21 8 12 3 3 8l9 5 9-5Z" /><path d="M3 8v8l9 5 9-5V8" /><path d="M12 13v8" />
    </svg>
  );
}
function TruckIcon() {
  return (
    <svg {...ICON}>
      <rect x="1" y="6" width="14" height="10" rx="1" /><path d="M15 9h4l3 3v4h-7" /><circle cx="6" cy="18" r="2" /><circle cx="18" cy="18" r="2" />
    </svg>
  );
}
function ReturnIcon() {
  return (
    <svg {...ICON}>
      <path d="M1 4v6h6" /><path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10" />
    </svg>
  );
}
function StarIcon() {
  return (
    <svg {...ICON}>
      <polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2" />
    </svg>
  );
}
function MailIcon() {
  return (
    <svg {...ICON}>
      <rect x="3" y="5" width="18" height="14" rx="2" /><path d="m3 7 9 6 9-6" />
    </svg>
  );
}
function BoxIcon() {
  return (
    <svg {...ICON}>
      <path d="M21 8v13H3V8" /><path d="M1 3h22v5H1z" /><path d="M10 12h4" />
    </svg>
  );
}
