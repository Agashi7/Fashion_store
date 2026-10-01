"use client";

import { useEffect, useState } from "react";
import { useT } from "@/lib/i18n/LangProvider";

function parts(msRemaining: number) {
  const clamped = Math.max(0, msRemaining);
  return {
    days: Math.floor(clamped / 86_400_000),
    hours: Math.floor((clamped % 86_400_000) / 3_600_000),
    minutes: Math.floor((clamped % 3_600_000) / 60_000),
  };
}

/** Counts down to a real deadline passed in as an ISO string.
 *
 * The "Deal of the Month" section hands it the actual end of the current
 * month: the offer really is that month's best discount, and the month
 * really does end then, so the urgency it shows is true. Nothing here
 * invents a deadline — if a caller ever has no real end date, it should
 * not render this component at all rather than pass a made-up one.
 *
 * `suppressHydrationWarning` on the values: the server renders the
 * remaining time as of the request and the client re-computes it a moment
 * later, so the two legitimately differ by seconds. */
export function Countdown({ deadlineIso }: { deadlineIso: string }) {
  const t = useT();
  const deadline = new Date(deadlineIso).getTime();
  const [remaining, setRemaining] = useState(() => deadline - Date.now());

  useEffect(() => {
    const tick = () => setRemaining(deadline - Date.now());
    tick();
    const id = setInterval(tick, 30_000);
    return () => clearInterval(id);
  }, [deadline]);

  const { days, hours, minutes } = parts(remaining);
  const cells: [string, number][] = [
    [t("pdp.countdown_days"), days],
    [t("pdp.countdown_hours"), hours],
    [t("pdp.countdown_mins"), minutes],
  ];

  return (
    <div className="flex gap-2.5">
      {cells.map(([label, value]) => (
        <div key={label} className="min-w-14 rounded-lg border border-line bg-surface px-3.5 py-2.5 text-center">
          <div className="text-xl font-bold text-ink" suppressHydrationWarning>
            {String(value).padStart(2, "0")}
          </div>
          <div className="text-[10px] uppercase tracking-wide text-ink-soft">{label}</div>
        </div>
      ))}
    </div>
  );
}
