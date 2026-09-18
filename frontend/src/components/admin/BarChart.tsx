"use client";

import { useState } from "react";

/** A small dependency-free SVG bar chart, matching the "no charting
 * library" convention `WeeklyLineChart`/`DonutChart` already
 * established — first built for the Reports redesign's real monthly
 * revenue chart. Values are real; an all-zero year (nothing sold yet)
 * renders as a row of empty bars rather than hiding or faking a shape. */
export function BarChart({ points, color = "var(--color-ink)" }: { points: { label: string; value: number }[]; color?: string }) {
  const [hoverIndex, setHoverIndex] = useState<number | null>(null);

  const width = 640;
  const height = 220;
  const padding = { top: 16, right: 12, bottom: 28, left: 12 };
  const innerW = width - padding.left - padding.right;
  const innerH = height - padding.top - padding.bottom;

  const maxValue = Math.max(1, ...points.map((p) => p.value));
  const slot = points.length > 0 ? innerW / points.length : 0;
  const barWidth = Math.max(4, slot * 0.55);

  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="w-full" onMouseLeave={() => setHoverIndex(null)} role="img" aria-label="Bar chart">
      {points.map((p, i) => {
        const barHeight = (p.value / maxValue) * innerH;
        const slotX = padding.left + i * slot;
        const barX = slotX + (slot - barWidth) / 2;
        const barY = padding.top + innerH - barHeight;
        const isHover = hoverIndex === i;
        return (
          <g key={i} onMouseEnter={() => setHoverIndex(i)}>
            <rect x={slotX} y={padding.top} width={slot} height={innerH} fill="transparent" />
            <rect x={barX} y={barY} width={barWidth} height={Math.max(barHeight, 1)} rx={3} fill={color} opacity={hoverIndex === null || isHover ? 1 : 0.35} />
            {isHover && (
              <g transform={`translate(${slotX + slot / 2}, ${Math.max(barY - 12, 12)})`}>
                <rect x="-24" y="-14" width="48" height="20" rx="4" fill="var(--color-ink)" />
                <text x="0" y="0" textAnchor="middle" fontSize="10" fill="var(--color-bg)">
                  {Math.round(p.value)}
                </text>
              </g>
            )}
            <text x={slotX + slot / 2} y={height - 8} textAnchor="middle" fontSize="11" fill="var(--color-ink-soft)">
              {p.label}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
