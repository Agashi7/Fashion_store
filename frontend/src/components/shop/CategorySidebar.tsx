import Link from "next/link";
import type { CategoryTreeNode } from "@/lib/api/catalog";
import { buildHref } from "@/lib/shop/plp-params";

/** The E-Shop design's sidebar category list, now with room to show the
 * real nested tree — `CategoryChips` (the top-row version this replaces)
 * only ever rendered the top level, by its own admission. Always
 * expanded rather than collapsible: this catalog's tree is small enough
 * that hiding children would cost more clicks than it saves.
 *
 * Built through `buildHref` against the page's current params, same as
 * every other sidebar filter — switching category keeps whatever
 * fabric/colour/size/sort is already selected rather than discarding it,
 * and restarts pagination the same way any other filter change does. */
export function CategorySidebar({
  categories,
  activeCategoryId,
  currentParams,
}: {
  categories: CategoryTreeNode[];
  activeCategoryId?: string;
  currentParams: URLSearchParams;
}) {
  const hrefFor = (categoryId: string | undefined) =>
    buildHref(currentParams, { category_id: categoryId, offset: undefined });

  return (
    <div className="flex flex-col gap-2">
      <h3 className="text-sm font-semibold text-ink">Categories</h3>
      <nav aria-label="Categories" className="flex flex-col gap-1 text-sm">
        <Link
          href={hrefFor(undefined)}
          className={`rounded px-2 py-1 ${!activeCategoryId ? "bg-accent/10 font-medium text-accent" : "text-ink-soft hover:text-ink"}`}
        >
          All
        </Link>
        {categories.map((category) => (
          <div key={category.id} className="flex flex-col">
            <Link
              href={hrefFor(category.id)}
              className={`rounded px-2 py-1 ${
                activeCategoryId === category.id ? "bg-accent/10 font-medium text-accent" : "text-ink-soft hover:text-ink"
              }`}
            >
              {category.name}
            </Link>
            {category.children && category.children.length > 0 && (
              <div className="ml-3 flex flex-col border-l border-line pl-2">
                {category.children.map((child) => (
                  <Link
                    key={child.id}
                    href={hrefFor(child.id)}
                    className={`rounded px-2 py-1 text-[13px] ${
                      activeCategoryId === child.id ? "bg-accent/10 font-medium text-accent" : "text-ink-soft hover:text-ink"
                    }`}
                  >
                    {child.name}
                  </Link>
                ))}
              </div>
            )}
          </div>
        ))}
      </nav>
    </div>
  );
}
