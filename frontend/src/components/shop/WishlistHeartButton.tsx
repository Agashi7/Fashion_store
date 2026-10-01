"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";
import { useT } from "@/lib/i18n/LangProvider";
import { useIsAuthenticated } from "@/lib/auth/tokens";
import { useWishlistGridStore } from "@/store/wishlist-grid-store";

/** The heart overlay on a PLP card. Keyed to `variantId` — the card's
 * `default_variant_id` (products/service.py::_default_variant_id), the
 * same "first in-stock, else first" pick the PDP itself defaults to.
 * Absent entirely when a product has no purchasable variant at all
 * (see ProductCard). */
export function WishlistHeartButton({ variantId }: { variantId: string }) {
  const t = useT();
  const loggedIn = useIsAuthenticated("customer");
  const router = useRouter();
  const pathname = usePathname();
  const items = useWishlistGridStore((state) => state.items);
  const busyVariantId = useWishlistGridStore((state) => state.busyVariantId);
  const ensureLoaded = useWishlistGridStore((state) => state.ensureLoaded);
  const toggle = useWishlistGridStore((state) => state.toggle);

  useEffect(() => {
    ensureLoaded(loggedIn);
  }, [loggedIn, ensureLoaded]);

  const isWishlisted = items?.some((item) => item.variant_id === variantId) ?? false;
  const isBusy = busyVariantId === variantId;

  async function handleClick(event: React.MouseEvent) {
    // The card itself is a Link to the PDP — the heart must swallow the
    // click rather than navigate.
    event.preventDefault();
    event.stopPropagation();
    if (!loggedIn) {
      router.push(`/login?next=${encodeURIComponent(pathname)}`);
      return;
    }
    await toggle(variantId);
  }

  return (
    <button
      type="button"
      onClick={handleClick}
      disabled={isBusy}
      aria-label={isWishlisted ? t("pdp.wishlist_remove") : t("pdp.wishlist_save")}
      aria-pressed={isWishlisted}
      className={`absolute right-2 top-2 z-10 rounded-full bg-surface/90 p-1.5 text-sm leading-none shadow-sm transition-colors hover:bg-surface disabled:opacity-50 ${
        isWishlisted ? "text-accent" : "text-ink-soft"
      }`}
    >
      {isWishlisted ? "♥" : "♡"}
    </button>
  );
}
