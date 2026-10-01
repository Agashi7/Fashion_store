"use client";

import { useState, type ReactNode } from "react";

/** The PLP filter column. On desktop it is the sidebar, always open. On a
 * phone it used to push the products a full screen down; there it collapses
 * behind a "Filters" button that shows how many are applied. The filters are
 * server-rendered links — this only decides whether they are shown. */
export function FiltersDisclosure({
  activeCount,
  label,
  activeLabel,
  hideLabel,
  children,
}: {
  activeCount: number;
  label: string;
  activeLabel: string;
  hideLabel: string;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  return (
    <aside className="flex flex-col gap-4 lg:gap-6 lg:border-r lg:border-line lg:pr-6">
      <button
        type="button"
        aria-expanded={open}
        aria-controls="plp-filters"
        onClick={() => setOpen((v) => !v)}
        className="flex items-center justify-between rounded-md border border-line bg-surface px-4 py-2.5 text-sm font-medium text-ink lg:hidden"
      >
        <span className="flex items-center gap-2">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
            <polygon points="22 3 2 3 10 12.46 10 19 14 21 14 12.46 22 3" />
          </svg>
          {activeCount > 0 ? activeLabel : label}
        </span>
        <span className="text-xs text-ink-soft">{open ? hideLabel : ""}</span>
      </button>
      <div id="plp-filters" className={`${open ? "flex" : "hidden"} flex-col gap-6 lg:flex`}>
        {children}
      </div>
    </aside>
  );
}
