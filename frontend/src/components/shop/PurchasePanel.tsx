"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { swatchColor } from "@/lib/colors";
import { discountPercent, formatInr } from "@/lib/format";
import { useT } from "@/lib/i18n/LangProvider";
import { useCartStore } from "@/store/cart-store";
import type { ProductDetail } from "@/lib/api/catalog";
import { useIsAuthenticated } from "@/lib/auth/tokens";
import { addToWishlist, listWishlist, removeFromWishlist } from "@/lib/api/wishlist";
import type { WishlistItem } from "@/lib/api/wishlist";

type Variant = ProductDetail["variants"][number];

/** Variant selection needs client state (the picked size/colour drives
 * the displayed price and stock warning), so this owns that plus the
 * price display and the cart button together — splitting the button
 * into a separate Server Component wouldn't work, since it needs to
 * know which variant is currently selected. */
export function PurchasePanel({
  basePrice,
  variants,
  description,
}: {
  basePrice: number;
  variants: Variant[];
  /** Server-rendered description markup, slotted in between the price
   * and the selectors — see the comment at its render site below. */
  description?: ReactNode;
}) {
  const t = useT();
  const firstAvailable = variants.find((v) => v.in_stock) ?? variants[0];
  const [selectedId, setSelectedId] = useState<string | undefined>(firstAvailable?.id);
  const [quantity, setQuantity] = useState(1);
  const [justAdded, setJustAdded] = useState(false);
  // Resets quantity/justAdded when the variant selection changes — done
  // as a render-time state adjustment (React's own recommended pattern
  // for "reset state when a derived value changes"), not a useEffect,
  // which eslint-plugin-react-hooks' set-state-in-effect rule correctly
  // flags as a needless extra render (same class of issue F1's locale
  // provider hit).
  const [resetKey, setResetKey] = useState(selectedId);
  if (resetKey !== selectedId) {
    setResetKey(selectedId);
    setQuantity(1);
    setJustAdded(false);
  }
  const addItem = useCartStore((state) => state.addItem);
  const isLoading = useCartStore((state) => state.isLoading);
  const error = useCartStore((state) => state.error);
  const selected = useMemo(() => variants.find((v) => v.id === selectedId) ?? firstAvailable, [variants, selectedId, firstAvailable]);

  // Wishlist heart — registered shoppers only (module 1.8 has no guest
  // path). The list is fetched once on mount when logged in and kept in
  // local state; toggling re-derives against `selected` on every variant
  // switch instead of re-fetching, since a heart follows the exact
  // size/colour variant, not the product as a whole.
  const router = useRouter();
  const pathname = usePathname();
  const loggedIn = useIsAuthenticated("customer");
  const [wishlist, setWishlist] = useState<WishlistItem[] | null>(null);
  const [isWishlistBusy, setIsWishlistBusy] = useState(false);
  // Guards against a real race: the mount-time GET below can still be
  // in flight when the shopper clicks the heart (a plausible ordering —
  // toggling doesn't wait for the initial list). If that GET resolves
  // *after* the toggle's own state update, its `.then(setWishlist)`
  // would silently overwrite the just-added/removed entry with the
  // stale pre-toggle snapshot — the backend has the change, but the
  // heart flips back to empty. Once any toggle has happened, later
  // background fetches for this mount no longer get to clobber it.
  const hasToggledWishlist = useRef(false);

  // Clears the stale list the moment login state flips — a render-time
  // adjustment (same pattern as the variant-reset above) rather than an
  // extra branch inside the effect, which the set-state-in-effect rule
  // flags for any synchronous (non-callback) setState.
  const [wishlistLoadedFor, setWishlistLoadedFor] = useState(loggedIn);
  if (wishlistLoadedFor !== loggedIn) {
    setWishlistLoadedFor(loggedIn);
    setWishlist(null);
  }

  useEffect(() => {
    if (!loggedIn) return;
    hasToggledWishlist.current = false;
    listWishlist()
      .then((data) => {
        if (!hasToggledWishlist.current) setWishlist(data);
      })
      .catch(() => {
        if (!hasToggledWishlist.current) setWishlist([]);
      });
  }, [loggedIn]);

  const wishlistEntry = useMemo(() => wishlist?.find((item) => item.variant_id === selected?.id), [wishlist, selected]);

  async function handleToggleWishlist() {
    if (!loggedIn) {
      router.push(`/login?next=${encodeURIComponent(pathname)}`);
      return;
    }
    if (!selected) return;
    hasToggledWishlist.current = true;
    setIsWishlistBusy(true);
    try {
      if (wishlistEntry) {
        await removeFromWishlist(wishlistEntry.id);
        setWishlist((current) => current?.filter((item) => item.id !== wishlistEntry.id) ?? current);
      } else {
        const created = await addToWishlist({ variantId: selected.id });
        setWishlist((current) => [...(current ?? []), created]);
      }
    } catch {
      // Best-effort — the heart just doesn't flip; no dedicated error UI
      // for a low-stakes toggle like this one.
    } finally {
      setIsWishlistBusy(false);
    }
  }

  const sizes = Array.from(new Set(variants.map((v) => v.size)));
  const colors = Array.from(new Set(variants.map((v) => v.color)));

  if (!selected) {
    return <p className="text-sm text-ink-soft">{t("pdp.no_variants")}</p>;
  }

  const discount = discountPercent(basePrice, selected.price);
  const maxQuantity = Math.max(1, selected.stock_qty);

  async function handleAddToCart() {
    if (!selected) return;
    setJustAdded(false);
    const ok = await addItem(selected.id, quantity);
    if (ok) setJustAdded(true);
  }

  return (
    <div className="flex flex-col gap-5">
      <div className="flex items-baseline justify-between gap-2">
        <div className="flex items-baseline gap-2.5">
          <span className="text-[1.75rem] font-semibold text-ink">{formatInr(selected.price)}</span>
          {discount > 0 && (
            <>
              <span className="text-sm text-ink-soft line-through">{formatInr(basePrice)}</span>
              <span className="rounded bg-good-soft px-2 py-0.5 text-xs font-semibold text-good">{t("pdp.off", { percent: discount })}</span>
            </>
          )}
        </div>
        <button
          type="button"
          onClick={handleToggleWishlist}
          disabled={isWishlistBusy}
          aria-label={wishlistEntry ? t("pdp.wishlist_remove") : t("pdp.wishlist_save")}
          aria-pressed={Boolean(wishlistEntry)}
          className="shrink-0 rounded-full border border-line p-2 text-lg leading-none text-ink-soft transition-colors hover:border-accent disabled:opacity-50"
        >
          {wishlistEntry ? "♥" : "♡"}
        </button>
      </div>

      {/* The design puts the description between price and the selectors,
          but price is variant-derived client state that lives here — so
          the page passes its server-rendered description through as a
          slot rather than this component re-fetching or re-deriving it. */}
      {description}

      {colors.length > 1 && (
        <div className="flex flex-col gap-2">
          <span className="text-sm text-ink-soft">
            {t("pdp.colour_label")} <span className="font-semibold text-ink">{selected.color}</span>
          </span>
          <div className="flex flex-wrap gap-2.5">
            {colors.map((color) => {
              const variant = variants.find((v) => v.color === color && v.size === selected.size) ?? variants.find((v) => v.color === color);
              const isSelected = selected.color === color;
              const swatch = swatchColor(color);
              return (
                <button
                  key={color}
                  type="button"
                  disabled={!variant}
                  onClick={() => variant && setSelectedId(variant.id)}
                  aria-label={color}
                  aria-pressed={isSelected}
                  title={color}
                  className={`rounded-lg border-2 transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${
                    isSelected ? "border-ink" : "border-line hover:border-accent"
                  } ${swatch ? "h-10 w-10" : "px-3 py-2 text-sm text-ink"}`}
                  style={swatch ? { backgroundColor: swatch } : undefined}
                >
                  {/* A swatch only when the colour name resolves to a real
                      colour — otherwise the name itself, never a guess
                      (see lib/colors.ts). */}
                  {swatch ? "" : color}
                </button>
              );
            })}
          </div>
        </div>
      )}

      {sizes.length > 1 && (
        <div className="flex flex-col gap-2">
          <span className="text-sm text-ink-soft">
            {t("pdp.size_label")} <span className="font-semibold text-ink">{selected.size}</span>
          </span>
          <div className="flex flex-wrap gap-2.5">
            {sizes.map((size) => {
              const variant = variants.find((v) => v.size === size && v.color === selected.color) ?? variants.find((v) => v.size === size);
              const isSelected = selected.size === size;
              return (
                <button
                  key={size}
                  type="button"
                  disabled={!variant}
                  onClick={() => variant && setSelectedId(variant.id)}
                  aria-pressed={isSelected}
                  className={`min-w-12 rounded-lg border-2 px-3 py-2 text-sm transition-colors disabled:cursor-not-allowed disabled:opacity-40 ${
                    isSelected ? "border-ink font-semibold text-ink" : "border-line text-ink hover:border-accent"
                  }`}
                >
                  {size}
                </button>
              );
            })}
          </div>
        </div>
      )}

      {!selected.in_stock ? (
        <p className="text-sm font-medium text-danger">{t("pdp.out_of_stock")}</p>
      ) : (
        selected.low_stock_message && <p className="text-sm font-medium text-warn">{selected.low_stock_message}</p>
      )}

      {selected.in_stock && (
        <div className="flex items-center gap-3">
          <span className="text-xs font-medium text-ink-soft">{t("pdp.qty")}</span>
          <div className="flex items-center rounded-md border border-line">
            <button
              type="button"
              onClick={() => setQuantity((q) => Math.max(1, q - 1))}
              disabled={quantity <= 1}
              className="px-3 py-1.5 text-sm text-ink disabled:opacity-30"
              aria-label={t("pdp.decrease_qty")}
            >
              −
            </button>
            <span className="min-w-8 text-center text-sm text-ink">{quantity}</span>
            <button
              type="button"
              onClick={() => setQuantity((q) => Math.min(maxQuantity, q + 1))}
              disabled={quantity >= maxQuantity}
              className="px-3 py-1.5 text-sm text-ink disabled:opacity-30"
              aria-label={t("pdp.increase_qty")}
            >
              +
            </button>
          </div>
        </div>
      )}

      <button
        type="button"
        onClick={handleAddToCart}
        disabled={!selected.in_stock || isLoading}
        className="w-full rounded-md bg-accent py-3 text-sm font-semibold text-accent-ink transition-opacity disabled:cursor-not-allowed disabled:opacity-50"
      >
        {isLoading ? t("pdp.adding") : selected.in_stock ? t("pdp.add_to_cart") : t("pdp.out_of_stock")}
      </button>

      {error && <p className="text-sm text-danger">{error}</p>}
      {justAdded && !error && (
        <p className="text-sm text-good">
          {t("pdp.added")} <Link href="/cart" className="font-medium underline">{t("pdp.view_cart")}</Link>
        </p>
      )}
    </div>
  );
}
