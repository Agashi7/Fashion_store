import Link from "next/link";

/** Shared KPI tile + trend badge — first built for the Customers page
 * (F20/F20c), pulled out here once the Dashboard redesign (F21) needed
 * the exact same "value + real ↑14.4%" shape, mirroring the backend's
 * own `percent_change` extraction into app/core/stats.py for the same
 * reason. */
export function StatCard({
  label,
  value,
  hint,
  href,
  changePercent,
}: {
  label: string;
  value: string;
  // A short qualifier under the figure ("incl. GST") so a number never has
  // to be guessed at — Dashboard and Reports once disagreed on "revenue".
  hint?: string;
  href?: string;
  // Real period-over-period change from the backend. `null`/`undefined`
  // means no real baseline to compare against, not "no change" — so
  // nothing renders rather than a fabricated 0%.
  changePercent?: number | null;
}) {
  const content = (
    <div className="rounded-lg border border-line bg-surface p-4">
      <span className="text-xs font-medium text-ink-soft">{label}</span>
      <div className="flex items-baseline gap-2">
        <span className="text-2xl font-semibold text-ink">{value}</span>
        {changePercent != null && <TrendBadge percent={changePercent} />}
      </div>
      {hint && <span className="text-[11px] text-ink-soft">{hint}</span>}
    </div>
  );
  return href ? (
    <Link href={href} className="block hover:border-accent">
      {content}
    </Link>
  ) : (
    content
  );
}

export function TrendBadge({ percent }: { percent: number }) {
  const isUp = percent >= 0;
  return (
    <span className={`inline-flex items-center gap-0.5 text-xs font-medium ${isUp ? "text-good" : "text-danger"}`}>
      <svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" className={isUp ? "" : "rotate-180"}>
        <polyline points="18 15 12 9 6 15" />
      </svg>
      {Math.abs(percent)}%
    </span>
  );
}
