"use client";

import { useId, useState } from "react";
import { useChartWidth } from "@/components/admin/useChartWidth";
import { compactNumber } from "@/lib/format";

/** A small dependency-free SVG line/area chart — this project has never
 * pulled in a charting library, and one real weekly series didn't seem
 * worth becoming the first. Values are real (see admin-analytics.ts /
 * backend app/modules/analytics), so an all-zero week (nothing has
 * happened yet, e.g. a fresh install) renders as a flat line at 0
 * rather than hiding or faking a shape.
 *
 * F80: drawn at the real container width (labels stay readable on a phone),
 * with gridlines + a value axis, `formatValue` for money, and touch support. */
export function WeeklyLineChart({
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
  const fillId = useId();
  const { ref, width } = useChartWidth();
  const [hoverIndex, setHoverIndex] = useState<number | null>(null);

  const height = 220;
  const padding = { top: 16, right: 16, bottom: 28, left: 44 };
  const innerW = width - padding.left - padding.right;
  const innerH = height - padding.top - padding.bottom;

  const isEmpty = points.every((p) => p.value === 0);
  const maxValue = Math.max(1, ...points.map((p) => p.value));
  const stepX = points.length > 1 ? innerW / (points.length - 1) : 0;
  const grid = [0, 0.5, 1];

  const coords = points.map((p, i) => ({
    x: padding.left + i * stepX,
    y: padding.top + innerH - (p.value / maxValue) * innerH,
  }));

  const linePath = coords.map((c, i) => `${i === 0 ? "M" : "L"} ${c.x} ${c.y}`).join(" ");
  const areaPath = `${linePath} L ${coords[coords.length - 1]?.x ?? 0} ${padding.top + innerH} L ${coords[0]?.x ?? 0} ${padding.top + innerH} Z`;

  return (
    <div ref={ref} className="w-full">
      <svg
        width={width}
        height={height}
        viewBox={`0 0 ${width} ${height}`}
        className="block max-w-full touch-pan-y"
        onPointerMove={(e) => {
          const box = e.currentTarget.getBoundingClientRect();
          // Points sit on the gridline ends, not in slots: nearest point wins.
          const nearest = stepX > 0 ? Math.round((e.clientX - box.left - padding.left) / stepX) : 0;
          setHoverIndex(Math.min(points.length - 1, Math.max(0, nearest)));
        }}
        onPointerLeave={() => setHoverIndex(null)}
        role="img"
        aria-label="Weekly trend"
      >
        <defs>
          <linearGradient id={fillId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={color} stopOpacity="0.35" />
            <stop offset="100%" stopColor={color} stopOpacity="0" />
          </linearGradient>
        </defs>

        {grid.map((g) => {
          const y = padding.top + innerH - g * innerH;
          return (
            <g key={g}>
              <line x1={padding.left} x2={width - padding.right} y1={y} y2={y} stroke="var(--color-line)" strokeDasharray={g === 0 ? undefined : "3 4"} />
              <text x={padding.left - 8} y={y + 4} textAnchor="end" fontSize="11" fill="var(--color-ink-soft)">
                {isEmpty && g > 0 ? "" : formatAxis(maxValue * g)}
              </text>
            </g>
          );
        })}

        <path d={areaPath} fill={`url(#${fillId})`} opacity={isEmpty ? 0 : 1} />
        <path d={linePath} fill="none" stroke={isEmpty ? "var(--color-line)" : color} strokeWidth="2" strokeDasharray={isEmpty ? "4 4" : undefined} />
        {isEmpty && (
          <text x={padding.left + innerW / 2} y={padding.top + innerH / 2 - 8} textAnchor="middle" fontSize="13" fill="var(--color-ink-soft)">
            Nothing to chart yet this week
          </text>
        )}

        {coords.map((c, i) => (
          <g key={i}>
            {hoverIndex === i && !isEmpty && (
              <>
                <line x1={c.x} y1={padding.top} x2={c.x} y2={padding.top + innerH} stroke={color} strokeOpacity="0.3" />
                <circle cx={c.x} cy={c.y} r="4" fill={color} />
                <g transform={`translate(${Math.min(Math.max(c.x, 40), width - 40)}, ${Math.max(c.y - 12, 18)})`}>
                  <rect x="-34" y="-16" width="68" height="22" rx="4" fill="var(--color-ink)" />
                  <text x="0" y="-1" textAnchor="middle" fontSize="11" fill="var(--color-bg)">
                    {formatValue(points[i].value)}
                  </text>
                </g>
              </>
            )}
            <text x={c.x} y={height - 8} textAnchor="middle" fontSize="11" fill="var(--color-ink-soft)">
              {points[i].label}
            </text>
          </g>
        ))}
      </svg>
    </div>
  );
}
