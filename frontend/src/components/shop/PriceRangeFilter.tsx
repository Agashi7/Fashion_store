/** A plain GET form, not a slider — the design's draggable dual slider
 * needs the catalog's own min/max price bounds to scale against, and
 * nothing exposes those (no facet stat for price, unlike fabric/colour).
 * Two number inputs against the real `min_price`/`max_price` params
 * need no such bounds and no client JS. Every other currently-active
 * filter is carried forward as a hidden input so submitting this form
 * doesn't clear them. */
export function PriceRangeFilter({
  minPrice,
  maxPrice,
  hiddenParams,
}: {
  minPrice?: string;
  maxPrice?: string;
  hiddenParams: [string, string][];
}) {
  return (
    <div className="flex flex-col gap-2">
      <h3 className="text-sm font-semibold text-ink">Price</h3>
      <form action="/products" className="flex items-center gap-2">
        {hiddenParams.map(([key, value]) => (
          <input key={key} type="hidden" name={key} value={value} />
        ))}
        <label className="sr-only" htmlFor="min_price">
          Minimum price
        </label>
        <input
          id="min_price"
          type="number"
          name="min_price"
          min={0}
          placeholder="Min ₹"
          defaultValue={minPrice}
          className="w-full min-w-0 rounded-md border border-line bg-bg px-2 py-1.5 text-sm text-ink placeholder:text-ink-soft focus:border-accent focus:outline-none"
        />
        <span className="text-ink-soft">–</span>
        <label className="sr-only" htmlFor="max_price">
          Maximum price
        </label>
        <input
          id="max_price"
          type="number"
          name="max_price"
          min={0}
          placeholder="Max ₹"
          defaultValue={maxPrice}
          className="w-full min-w-0 rounded-md border border-line bg-bg px-2 py-1.5 text-sm text-ink placeholder:text-ink-soft focus:border-accent focus:outline-none"
        />
        <button
          type="submit"
          className="shrink-0 rounded-md border border-line px-2.5 py-1.5 text-sm text-ink hover:border-accent"
        >
          Go
        </button>
      </form>
    </div>
  );
}
