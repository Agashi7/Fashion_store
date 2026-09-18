"use client";

import type { ReactNode } from "react";

/** A small dependency-free SVG donut chart, matching the "no charting
 * library" convention `WeeklyLineChart` already established — first
 * built for the Coupons redesign's real discount-type breakdown.
 * Segments are real counts (see admin-coupons.ts's `CouponAnalytics`);
 * an all-zero breakdown renders as a plain unfilled ring rather than
 * hiding or faking a shape. */
export function DonutChart({
  segments,
  centerLabel,
  centerValue,
  legend,
}: {
  segments: { label: string; value: number; color: string }[];
  centerLabel: string;
  centerValue: string;
  // Overrides the default label+value list — the Reports page's own
  // "Sales by categories" legend needs a real 2-column (orders/amount)
  // table the default single-value list can't express.
  legend?: ReactNode;
}) {
  const total = segments.reduce((sum, s) => sum + s.value, 0);
  const size = 160;
  const radius = 60;
  const strokeWidth = 22;
  const circumference = 2 * Math.PI * radius;
  const center = size / 2;

  let offset = 0;
  const arcs = segments.map((segment) => {
    const fraction = total > 0 ? segment.value / total : 0;
    const dash = fraction * circumference;
    const arc = { ...segment, dash, offset };
    offset += dash;
    return arc;
  });

  return (
    <div className="flex flex-wrap items-center gap-6">
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={`${centerLabel}: ${centerValue}`}>
        <circle cx={center} cy={center} r={radius} fill="none" stroke="var(--color-line)" strokeWidth={strokeWidth} />
        {total > 0 &&
          arcs.map((arc, i) => (
            <circle
              key={i}
              cx={center}
              cy={center}
              r={radius}
              fill="none"
              stroke={arc.color}
              strokeWidth={strokeWidth}
              strokeDasharray={`${arc.dash} ${circumference - arc.dash}`}
              strokeDashoffset={-arc.offset}
              transform={`rotate(-90 ${center} ${center})`}
            />
          ))}
        <text x={center} y={center - 4} textAnchor="middle" fontSize="20" fontWeight="600" fill="var(--color-ink)">
          {centerValue}
        </text>
        <text x={center} y={center + 14} textAnchor="middle" fontSize="10" fill="var(--color-ink-soft)">
          {centerLabel}
        </text>
      </svg>
      {legend ?? (
        <ul className="flex flex-col gap-2 text-sm">
          {segments.map((segment) => (
            <li key={segment.label} className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ backgroundColor: segment.color }} />
              <span className="text-ink-soft">{segment.label}</span>
              <span className="font-medium text-ink">{segment.value}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
