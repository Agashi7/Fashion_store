"use client";

import Link from "next/link";
import { useEffect } from "react";
import { useT } from "@/lib/i18n/LangProvider";
import { cartItemCount, useCartStore } from "@/store/cart-store";

/** Fetches the cart once on mount so the header badge reflects whatever
 * was already in progress (a returning guest's stored cart token, or a
 * logged-in customer's account cart) without the shopper having to visit
 * the cart page first. */
export function CartLink() {
  const t = useT();
  const cart = useCartStore((state) => state.cart);
  const fetchCart = useCartStore((state) => state.fetchCart);

  useEffect(() => {
    fetchCart();
  }, [fetchCart]);

  const count = cartItemCount(cart);

  return (
    <Link href="/cart" className="relative flex items-center gap-1.5 text-sm font-medium text-ink">
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <circle cx="9" cy="21" r="1" />
        <circle cx="20" cy="21" r="1" />
        <path d="M1 1h4l2.68 13.39a2 2 0 0 0 2 1.61h9.72a2 2 0 0 0 2-1.61L23 6H6" />
      </svg>
      <span className="sr-only sm:not-sr-only">{t("cart.link_label")}</span>
      {count > 0 && (
        <span className="absolute -right-2 -top-1.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-accent px-1 text-[10px] font-semibold text-accent-ink sm:static">
          {count}
        </span>
      )}
    </Link>
  );
}
