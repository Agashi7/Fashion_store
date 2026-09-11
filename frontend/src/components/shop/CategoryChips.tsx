import Link from "next/link";
import type { CategoryTreeNode } from "@/lib/api/catalog";

/** Plain links, not a client component — Module 1.1's category browsing
 * stays crawlable and needs no JS: each chip is just `?category_id=`.
 * Renders only the top-level tree (no nested sub-category chips yet —
 * a reasonable follow-up once a category is selected, not needed for
 * a first pass at browsing/discovery). */
export function CategoryChips({
  categories,
  activeCategoryId,
}: {
  categories: CategoryTreeNode[];
  activeCategoryId?: string;
}) {
  if (categories.length === 0) return null;

  return (
    <nav className="flex flex-wrap gap-2" aria-label="Categories">
      <Link
        href="/products"
        className={`rounded-full border px-3 py-1 text-sm ${
          !activeCategoryId ? "border-accent bg-accent text-accent-ink" : "border-line text-ink-soft hover:border-accent"
        }`}
      >
        All
      </Link>
      {categories.map((category) => (
        <Link
          key={category.id}
          href={`/products?category_id=${category.id}`}
          className={`rounded-full border px-3 py-1 text-sm ${
            activeCategoryId === category.id
              ? "border-accent bg-accent text-accent-ink"
              : "border-line text-ink-soft hover:border-accent"
          }`}
        >
          {category.name}
        </Link>
      ))}
    </nav>
  );
}
