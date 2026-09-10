const inrFormatter = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 0,
  maximumFractionDigits: 2,
});

export function formatInr(amount: number): string {
  return inrFormatter.format(amount);
}

/** Mirrors products/service.py::_max_discount_percent's own logic
 * (variant price below the product's base_price) — the schema has no
 * separate MRP/compare-at field, so "discount" is always this
 * comparison, computed the same way client-side for the PDP's selected
 * variant as the backend already computes it for PLP cards. */
export function discountPercent(basePrice: number, variantPrice: number): number {
  if (basePrice <= 0 || variantPrice >= basePrice) return 0;
  return Math.round(((basePrice - variantPrice) / basePrice) * 100);
}
