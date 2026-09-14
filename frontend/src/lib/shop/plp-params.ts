/** Shared query-param helpers for the PLP. `buildHref` applies exactly
 * the changes it's given — it must not also auto-clear `offset` itself:
 * `Pagination` calls this same function to *set* the offset, and an
 * unconditional clear here would wipe that out immediately after. Instead
 * every *filter*-changing caller (toggling a facet, in-stock/on-discount)
 * explicitly asks for `offset: undefined` alongside its own change —
 * changing what's filtered always restarts pagination, but only the
 * caller that isn't pagination itself knows that's what it wants. */
export function buildHref(current: URLSearchParams, changes: Record<string, string | undefined>): string {
  const next = new URLSearchParams(current);
  for (const [key, value] of Object.entries(changes)) {
    if (value === undefined) next.delete(key);
    else next.set(key, value);
  }
  const qs = next.toString();
  return qs ? `/products?${qs}` : "/products";
}

/** A single-select facet (fabric, colour, size) toggles off when the
 * same value is clicked again, and otherwise replaces whatever was
 * selected for that key — the backend only ever accepts one value per
 * field (ListingFilters.size/color/fabric are each `str | None`, not a
 * list), so this isn't a simplification of a multi-select UI, it's the
 * whole contract. Restarts pagination, same as any other filter change. */
export function buildToggleHref(current: URLSearchParams, key: string, value: string, isActive: boolean): string {
  return buildHref(current, { [key]: isActive ? undefined : value, offset: undefined });
}
