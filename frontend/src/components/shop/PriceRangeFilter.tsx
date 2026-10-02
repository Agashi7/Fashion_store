/** A plain GET form, not a slider — the design's draggable dual slider
 * needs the catalog's own min/max price bounds to scale against, and
 * nothing exposes those (no facet stat for price, unlike fabric/colour).
 * Two number inputs against the real `min_price`/`max_price` params
 * need no such bounds and no client JS. Every other currently-active
 * filter is carried forward as a hidden input so submitting this form
 * doesn't clear them. */
import { getT } from "@/lib/i18n/server";

export async function PriceRangeFilter({
  minPrice,
  maxPrice,
  hiddenParams,
}: {
  minPrice?: string;
  maxPrice?: string;
  hiddenParams: [string, string][];
}) {
  const { t } = await getT();
  return (
    <div className="flex flex-col gap-2">
      <h3 className="text-sm font-semibold text-ink">{t("plp.price")}</h3>
      {/* Visible short labels above the boxes, ₹ inside: the old in-box
          placeholders ("Min ₹") were clipped to a letter or two in Tamil in
          the 220px sidebar. The full names stay as each input's label. */}
      <form action="/products" className="grid grid-cols-2 gap-2">
        {hiddenParams.map(([key, value]) => (
          <input key={key} type="hidden" name={key} value={value} />
        ))}
        {(
          [
            ["min_price", "plp.min_short", "plp.min_price_label", minPrice],
            ["max_price", "plp.max_short", "plp.max_price_label", maxPrice],
          ] as const
        ).map(([name, shortKey, labelKey, value]) => (
          <label key={name} className="flex min-w-0 flex-col gap-1 text-xs text-ink-soft">
            <span aria-hidden="true">{t(shortKey)}</span>
            <span className="relative">
              <span aria-hidden="true" className="pointer-events-none absolute left-2 top-1/2 -translate-y-1/2 text-sm text-ink-soft">₹</span>
              <input
                id={name}
                type="number"
                name={name}
                min={0}
                aria-label={t(labelKey)}
                defaultValue={value}
                className="w-full min-w-0 rounded-md border border-line bg-bg py-1.5 pl-6 pr-2 text-sm text-ink focus:border-accent focus:outline-none"
              />
            </span>
          </label>
        ))}
        <button
          type="submit"
          className="col-span-2 rounded-md border border-line px-2.5 py-1.5 text-sm text-ink hover:border-accent"
        >
          {t("plp.go")}
        </button>
      </form>
    </div>
  );
}
