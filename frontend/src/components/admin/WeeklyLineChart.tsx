"use client";

import { useState } from "react";

/** A small dependency-free SVG line/area chart — this project has never
 * pulled in a charting library, and one real weekly series didn't seem
 * worth becoming the first. Values are real (see admin-analytics.ts /
 * backend app/modules/analytics), so an all-zero week (nothing has
 * happened yet, e.g. a fresh install) renders as a flat line at 0
 * rather than hiding or faking a shape. */
export function WeeklyLineChart({
  points,
  color = "var(--color-accent)",
}: {
  points: { label: string; value: number }[];
  color?: string;
}) {
  const [hoverIndex, setHoverIndex] = useState<number | null>(null);

  const width = 640;
  const height = 220;
  const padding = { top: 16, right: 12, bottom: 28, left: 12 };
  const innerW = width - padding.left - padding.right;
  const innerH = height - padding.top - padding.bottom;

  const isEmpty = points.every((p) => p.value === 0);
  const maxValue = Math.max(1, ...points.map((p) => p.value));
  const stepX = points.length > 1 ? innerW / (points.length - 1) : 0;

  const coords = points.map((p, i) => ({
    x: padding.left + i * stepX,
    y: padding.top + innerH - (p.value / maxValue) * innerH,
  }));

  const linePath = coords.map((c, i) => `${i === 0 ? "M" : "L"} ${c.x} ${c.y}`).join(" ");
  const areaPath = `${linePath} L ${coords[coords.length - 1]?.x ?? 0} ${padding.top + innerH} L ${coords[0]?.x ?? 0} ${padding.top + innerH} Z`;

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      className="w-full"
      onMouseLeave={() => setHoverIndex(null)}
      role="img"
      aria-label="Weekly trend"
    >
      <defs>
        <linearGradient id="weekly-chart-fill" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor={color} stopOpacity="0.35" />
          <stop offset="100%" stopColor={color} stopOpacity="0" />
        </linearGradient>
      </defs>

      <path d={areaPath} fill="url(#weekly-chart-fill)" opacity={isEmpty ? 0 : 1} />
      <path d={linePath} fill="none" stroke={isEmpty ? "var(--color-line)" : color} strokeWidth="2" strokeDasharray={isEmpty ? "4 4" : undefined} />
      {isEmpty && (
        <text x={width / 2} y={padding.top + innerH / 2 - 8} textAnchor="middle" fontSize="13" fill="var(--color-ink-soft)">
          Nothing to chart yet this week
        </text>
      )}

      {coords.map((c, i) => (
        <g key={i}>
          <rect
            x={c.x - stepX / 2}
            y={padding.top}
            width={stepX || innerW}
            height={innerH}
            fill="transparent"
            onMouseEnter={() => setHoverIndex(i)}
          />
          {hoverIndex === i && !isEmpty && (
            <>
              <line x1={c.x} y1={padding.top} x2={c.x} y2={padding.top + innerH} stroke={color} strokeOpacity="0.3" />
              <circle cx={c.x} cy={c.y} r="4" fill={color} />
              <g transform={`translate(${Math.min(Math.max(c.x, 28), width - 28)}, ${Math.max(c.y - 12, 12)})`}>
                <rect x="-22" y="-14" width="44" height="20" rx="4" fill="var(--color-ink)" />
                <text x="0" y="0" textAnchor="middle" fontSize="11" fill="var(--color-bg)">
                  {points[i].value}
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
  );
}
