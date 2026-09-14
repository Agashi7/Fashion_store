/**
 * `product_variants.size` is a free-text column (products/models.py) —
 * an admin could type anything. There's no facet endpoint for it (unlike
 * fabric/color, see products/service.py::get_product_facets) because,
 * unlike colour, apparel sizing genuinely is a small, standard,
 * industry-wide vocabulary — this list isn't a guess at what our
 * catalog happens to contain, it's the real set sizes are drawn from.
 * Picking one that has no matches here behaves exactly like typing an
 * unmatched value into any other filter: zero results, not an error.
 */
export const STANDARD_SIZES = ["Free Size", "S", "M", "L", "XL", "XXL"] as const;
