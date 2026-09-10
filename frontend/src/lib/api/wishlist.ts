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
  const { data } = await customerApi.post<WishlistItem>("/wishlist", {
    variant_id: input.variantId,
    notify_on_restock: input.notifyOnRestock ?? false,
    notify_on_discount: input.notifyOnDiscount ?? false,
  });
  return data;
}

export async function removeFromWishlist(wishlistId: string): Promise<void> {
  await customerApi.delete(`/wishlist/${wishlistId}`);
}

export async function moveWishlistItemToCart(wishlistId: string, quantity = 1): Promise<void> {
  await customerApi.post(`/wishlist/${wishlistId}/move-to-cart`, { quantity });
}
