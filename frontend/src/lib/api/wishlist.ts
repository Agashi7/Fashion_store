/** Module 1.8 — registered shoppers only, no guest path (unlike cart). */
import { customerApi } from "@/lib/api";
import type { ApiComponents } from "@/lib/api";

export type WishlistItem = ApiComponents["schemas"]["WishlistItemOut"];

export async function listWishlist(): Promise<WishlistItem[]> {
  const { data } = await customerApi.get<WishlistItem[]>("/wishlist");
  return data;
}

export async function addToWishlist(input: {
  variantId: string;
  notifyOnRestock?: boolean;
  notifyOnDiscount?: boolean;
}): Promise<WishlistItem> {
  // A pentest pass found the backend previously couldn't tell "the
  // caller didn't touch this flag" from "the caller wants it off" —
  // coercing an omitted flag to `false` here silently reset a
  // previously-on alert on an already-wishlisted item. The API now
  // treats an omitted key as "leave it as-is" (still defaulting a
  // brand-new save to off), so only send the keys actually provided.
  const { data } = await customerApi.post<WishlistItem>("/wishlist", {
    variant_id: input.variantId,
    ...(input.notifyOnRestock !== undefined && { notify_on_restock: input.notifyOnRestock }),
    ...(input.notifyOnDiscount !== undefined && { notify_on_discount: input.notifyOnDiscount }),
  });
  return data;
}

export async function removeFromWishlist(wishlistId: string): Promise<void> {
  await customerApi.delete(`/wishlist/${wishlistId}`);
}

export async function moveWishlistItemToCart(wishlistId: string, quantity = 1): Promise<void> {
  await customerApi.post(`/wishlist/${wishlistId}/move-to-cart`, { quantity });
}
