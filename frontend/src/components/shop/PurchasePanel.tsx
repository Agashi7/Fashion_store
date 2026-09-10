"use client";

import { useMemo, useState } from "react";
import { discountPercent, formatInr } from "@/lib/format";
import type { ProductDetail } from "@/lib/api/catalog";

type Variant = ProductDetail["variants"][number];

/** Variant selection needs client state (the picked size/colour drives
 * the displayed price and stock warning), so this owns that plus the
 * price display and the cart button together — splitting the button
 * into a separate Server Component wouldn't work, since it needs to
 * know which variant is currently selected. */
export function PurchasePanel({ basePrice, variants }: { basePrice: number; variants: Variant[] }) {
  const firstAvailable = variants.find((v) => v.in_stock) ?? variants[0];
  const [selectedId, setSelectedId] = useState<string | undefined>(firstAvailable?.id);
  const selected = useMemo(() => variants.find((v) => v.id === selectedId) ?? firstAvailable, [variants, selectedId, firstAvailable]);

  const sizes = Array.from(new Set(variants.map((v) => v.size)));
  const colors = Array.from(new Set(variants.map((v) => v.color)));

  if (!selected) {
    return <p className="text-sm text-ink-soft">This product has no purchasable variants right now.</p>;
  }

  const discount = discountPercent(basePrice, selected.price);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-baseline gap-2">
        <span className="text-2xl font-semibold text-ink">{formatInr(selected.price)}</span>
        {discount > 0 && (
          <>
            <span className="text-sm text-ink-soft line-through">{formatInr(basePrice)}</span>
            <span className="rounded bg-good-soft px-2 py-0.5 text-xs font-semibold text-good">{discount}% off</span>
          </>
        )}
      </div>

      {sizes.length > 1 && (
        <div className="flex flex-col gap-1.5">
          <span className="text-xs font-medium text-ink-soft">Size</span>
          <div className="flex flex-wrap gap-2">
            {sizes.map((size) => {
              const variant = variants.find((v) => v.size === size && v.color === selected.color) ?? variants.find((v) => v.size === size);
              const isSelected = selected.size === size;
              return (
                <button
                  key={size}
                  type="button"
                  disabled={!variant}
                  onClick={() => variant && setSelectedId(variant.id)}
                  className={`rounded-md border px-3 py-1.5 text-sm ${
                    isSelected ? "border-accent bg-accent text-accent-ink" : "border-line text-ink hover:border-accent"
                  } disabled:cursor-not-allowed disabled:opacity-40`}
                >
                  {size}
                </button>
              );
            })}
          </div>
        </div>
      )}

      {colors.length > 1 && (
        <div className="flex flex-col gap-1.5">
          <span className="text-xs font-medium text-ink-soft">Colour — {selected.color}</span>
          <div className="flex flex-wrap gap-2">
            {colors.map((color) => {
              const variant = variants.find((v) => v.color === color && v.size === selected.size) ?? variants.find((v) => v.color === color);
              const isSelected = selected.color === color;
              return (
                <button
                  key={color}
                  type="button"
                  disabled={!variant}
                  onClick={() => variant && setSelectedId(variant.id)}
                  className={`rounded-md border px-3 py-1.5 text-sm ${
                    isSelected ? "border-accent bg-accent text-accent-ink" : "border-line text-ink hover:border-accent"
                  } disabled:cursor-not-allowed disabled:opacity-40`}
                >
                  {color}
                </button>
              );
            })}
          </div>
        </div>
      )}

      {!selected.in_stock ? (
        <p className="text-sm font-medium text-danger">Out of stock</p>
      ) : (
        selected.low_stock_message && <p className="text-sm font-medium text-warn">{selected.low_stock_message}</p>
      )}

      {/* Cart wiring lands in Phase F3 — shown, not hidden, so the page
          doesn't look broken, but honestly disabled rather than faking
          a working button. */}
      <button
        type="button"
        disabled
        title="Cart isn't wired up yet — coming in Phase F3"
        className="w-full cursor-not-allowed rounded-md bg-accent py-3 text-sm font-semibold text-accent-ink opacity-50"
      >
        Add to Cart — coming soon
      </button>
    </div>
  );
}
