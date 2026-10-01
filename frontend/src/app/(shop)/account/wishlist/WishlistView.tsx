"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { errorMessage } from "@/lib/api/error-message";
import { useT } from "@/lib/i18n/LangProvider";
import { formatInr } from "@/lib/format";
import { listWishlist, moveWishlistItemToCart, removeFromWishlist } from "@/lib/api/wishlist";
import type { WishlistItem } from "@/lib/api/wishlist";

export function WishlistView({ initialItems }: { initialItems: WishlistItem[] | null }) {
  const t = useT();
  const [items, setItems] = useState<WishlistItem[] | null>(initialItems);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  async function load() {
    try {
      setItems(await listWishlist());
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  // The initial fetch is a direct .then()/.catch() chain rather than a
  // call to `load()` above — calling a locally-declared async function
  // (even though it awaits internally) trips
  // react-hooks/set-state-in-effect, while chaining the promise inline
  // is the pattern the rule accepts. `load()` itself stays for reuse
  // from the action handlers below.
  useEffect(() => {
    if (initialItems !== null) return; // server-rendered: already here
    listWishlist()
      .then(setItems)
      .catch((err) => setError(errorMessage(err)));
  }, [initialItems]);

  async function handleRemove(id: string) {
    setBusyId(id);
    try {
      await removeFromWishlist(id);
      await load();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyId(null);
    }
  }

  async function handleMoveToCart(id: string) {
    setBusyId(id);
    try {
      await moveWishlistItemToCart(id);
      await load();
    } catch (err) {
      setError(errorMessage(err, t("acct.err_wishlist_move")));
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="flex max-w-2xl flex-col gap-4">
      <h1 className="font-serif text-xl font-semibold text-ink">{t("acct.wishlist_title")}</h1>
      {error && <p className="text-sm text-danger">{error}</p>}
      {items === null && !error && <p className="text-sm text-ink-soft">{t("common.loading")}</p>}
      {items?.length === 0 && <p className="text-sm text-ink-soft">{t("acct.wishlist_empty")}</p>}
      <ul className="flex flex-col gap-3">
        {items?.map((item) => (
          <li key={item.id} className="flex items-center justify-between rounded-lg border border-line bg-surface p-4 text-sm">
            <div className="flex flex-col gap-0.5">
              <Link href={`/products/${item.product_slug}`} className="text-ink hover:underline">
                {item.product_name}
              </Link>
              <span className="text-xs text-ink-soft">
                {item.size} / {item.color} · {formatInr(item.price)} {!item.in_stock && `· ${t("acct.wishlist_oos")}`}
              </span>
            </div>
            <div className="flex items-center gap-3 text-xs">
              <button
                type="button"
                onClick={() => handleMoveToCart(item.id)}
                disabled={busyId === item.id || !item.in_stock}
                className="rounded-md bg-accent px-3 py-1.5 font-semibold text-accent-ink disabled:opacity-40"
              >
                {t("acct.move_to_cart")}
              </button>
              <button type="button" onClick={() => handleRemove(item.id)} disabled={busyId === item.id} className="text-ink-soft underline">
                {t("common.remove")}
              </button>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}
