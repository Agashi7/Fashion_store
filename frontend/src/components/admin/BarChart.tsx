"use client";

import { useState } from "react";
import { slotIndexAt, useChartWidth } from "@/components/admin/useChartWidth";
import { compactNumber } from "@/lib/format";

/** A small dependency-free SVG bar chart, matching the "no charting
 * library" convention `WeeklyLineChart`/`DonutChart` already
 * established — first built for the Reports redesign's real monthly
 * revenue chart. Values are real; an all-zero year (nothing sold yet)
 * renders as a row of empty bars rather than hiding or faking a shape.
 *
 * `formatValue` formats the tooltip and the gridline labels (money charts
 * pass a ₹ formatter); it is drawn at the real container width (F80), with
 * gridlines, and responds to touch as well as the mouse. */
export function BarChart({
  points,
  color = "var(--color-accent)",
  formatValue = compactNumber,
  formatAxis = compactNumber,
}: {
  points: { label: string; value: number }[];
  color?: string;
  formatValue?: (value: number) => string;
  /** Shorter form for the gridline labels (they have ~40px). */
  formatAxis?: (value: number) => string;
}) {
  const { ref, width } = useChartWidth();
  const [hoverIndex, setHoverIndex] = useState<number | null>(null);

  const height = 220;
  const padding = { top: 16, right: 12, bottom: 28, left: 44 };
  const innerW = width - padding.left - padding.right;
  const innerH = height - padding.top - padding.bottom;

  const maxValue = Math.max(1, ...points.map((p) => p.value));
  const slot = points.length > 0 ? innerW / points.length : 0;
  const barWidth = Math.max(4, Math.min(28, slot * 0.55));
  const grid = [0, 0.5, 1];

  return (
    <div ref={ref} className="w-full">
      <svg
        width={width}
        height={height}
        viewBox={`0 0 ${width} ${height}`}
        className="block max-w-full touch-pan-y"
        onPointerMove={(e) => {
          const box = e.currentTarget.getBoundingClientRect();
          setHoverIndex(slotIndexAt(e.clientX - padding.left, box.left, innerW, points.length));
        }}
        onPointerLeave={() => setHoverIndex(null)}
        role="img"
        aria-label="Bar chart"
      >
        {grid.map((g) => {
          const y = padding.top + innerH - g * innerH;
          return (
            <g key={g}>
              <line x1={padding.left} x2={width - padding.right} y1={y} y2={y} stroke="var(--color-line)" strokeDasharray={g === 0 ? undefined : "3 4"} />
              <text x={padding.left - 8} y={y + 4} textAnchor="end" fontSize="11" fill="var(--color-ink-soft)">
                {formatAxis(maxValue * g)}
              </text>
            </g>
          );
        })}
        {points.map((p, i) => {
          const barHeight = (p.value / maxValue) * innerH;
          const slotX = padding.left + i * slot;
          const barX = slotX + (slot - barWidth) / 2;
          const barY = padding.top + innerH - barHeight;
          const isHover = hoverIndex === i;
          return (
            <g key={i}>
              <rect x={barX} y={barY} width={barWidth} height={Math.max(barHeight, 1)} rx={3} fill={color} opacity={hoverIndex === null || isHover ? 1 : 0.35} />
              {isHover && (
                <g transform={`translate(${Math.min(Math.max(slotX + slot / 2, 36), width - 36)}, ${Math.max(barY - 12, 18)})`}>
                  <rect x="-34" y="-16" width="68" height="22" rx="4" fill="var(--color-ink)" />
                  <text x="0" y="-1" textAnchor="middle" fontSize="11" fill="var(--color-bg)">
                    {formatValue(p.value)}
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
    </div>
  );
}
