"use client";

import { useEffect, useRef, useState } from "react";

/** The charts draw at the width they are actually shown at. They used to be a
 * fixed 640-unit SVG scaled down with the container, which on a 360px phone
 * shrank every label to ~6px; measuring keeps axis text at a readable size. */
export function useChartWidth(fallback = 640) {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(fallback);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const update = () => setWidth(Math.max(240, Math.round(el.getBoundingClientRect().width)));
    update();
    const observer = new ResizeObserver(update);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  return { ref, width };
}

/** Nearest slot index for a pointer position, clamped to the chart. */
export function slotIndexAt(clientX: number, left: number, width: number, count: number): number {
  if (count <= 0) return 0;
  const ratio = (clientX - left) / Math.max(width, 1);
  return Math.min(count - 1, Math.max(0, Math.floor(ratio * count)));
}
