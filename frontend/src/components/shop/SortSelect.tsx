"use client";

import { useRouter, useSearchParams } from "next/navigation";
import type { SortOption } from "@/lib/api/catalog";

const OPTIONS: { value: SortOption; label: string }[] = [
  { value: "newest", label: "Newest" },
  { value: "price_asc", label: "Price: Low to High" },
  { value: "price_desc", label: "Price: High to Low" },
  { value: "discount_desc", label: "Biggest Discount" },
  { value: "popularity", label: "Popularity" },
];

/** The one client-side enhancement on an otherwise server-rendered PLP —
 * navigates on change rather than requiring a submit button, same
 * pattern any major e-commerce PLP uses for its sort control. Every
 * other filter on this page (category, search, in-stock/discount) stays
 * a plain link/form, so this is the only place JS is load-bearing. */
export function SortSelect({ current }: { current: SortOption }) {
  const router = useRouter();
  const searchParams = useSearchParams();

  function onChange(value: string) {
    const params = new URLSearchParams(searchParams.toString());
    params.set("sort", value);
    params.delete("offset"); // a new sort order restarts pagination
    router.push(`/products?${params.toString()}`);
  }

  return (
    <select
      value={current}
      onChange={(e) => onChange(e.target.value)}
      className="rounded-md border border-line bg-surface px-2 py-1.5 text-sm text-ink focus:border-accent focus:outline-none"
      aria-label="Sort products"
    >
      {OPTIONS.map((opt) => (
        <option key={opt.value} value={opt.value}>
          {opt.label}
        </option>
      ))}
    </select>
  );
}
