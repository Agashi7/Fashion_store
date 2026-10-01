import Link from "next/link";

interface FacetOption {
  value: string;
  href: string;
  isActive: boolean;
  count?: number;
}

/** A single sidebar filter section — fabric and colour (real counts from
 * `GET /products/facets`) and size (a fixed vocabulary, so no count —
 * see lib/shop/sizes.ts) all render through this one component. Plain
 * links, not real `<input type="checkbox">`s: the backend only accepts
 * one value per field, so a genuine multi-select checkbox would promise
 * something the filter can't do — `aria-current` on the link marks the
 * active one instead (`aria-pressed` is not valid on a link). */
export function FacetFilterList({ title, options }: { title: string; options: FacetOption[] }) {
  if (options.length === 0) return null;

  return (
    <div className="flex flex-col gap-2">
      <h3 className="text-sm font-semibold text-ink">{title}</h3>
      <ul className="flex flex-col gap-1">
        {options.map((option) => (
          <li key={option.value}>
            <Link
              href={option.href}
              aria-current={option.isActive ? "true" : undefined}
              className={`flex items-center justify-between gap-2 rounded px-2 py-1 text-sm ${
                option.isActive ? "font-medium text-accent" : "text-ink-soft hover:text-ink"
              }`}
            >
              <span className="flex items-center gap-2">
                <span
                  aria-hidden="true"
                  className={`h-3.5 w-3.5 shrink-0 rounded-sm border ${
                    option.isActive ? "border-accent bg-accent" : "border-line"
                  }`}
                />
                {option.value}
              </span>
              {option.count !== undefined && <span className="text-xs text-ink-soft">({option.count})</span>}
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
