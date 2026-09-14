"use client";

/**
 * Shared wishlist membership for the F15 PLP grid — module 1.8,
 * registered shoppers only (matches PurchasePanel's own wishlist
 * behaviour on the PDP). A dedicated store rather than reusing
 * PurchasePanel's local state: a grid of ~24 cards sharing one
 * membership set needs a single `GET /wishlist`, not one per card. The
 * PDP's own heart is left as-is — it only ever needs the one variant
 * currently selected, so per-component state is the simpler fit there.
 *
 * `ensureLoaded` is safe to call from every card's mount effect: the
 * `isLoading` guard is set synchronously before the first `await`, and
 * React flushes sibling mount effects synchronously in the same commit,
 * so the second card's call already sees `isLoading: true` and returns
 * without firing a second request.
 */
import { create } from "zustand";
import { addToWishlist, listWishlist, removeFromWishlist } from "@/lib/api/wishlist";
import { errorMessage } from "@/lib/api/error-message";
import type { WishlistItem } from "@/lib/api/wishlist";

interface WishlistGridState {
  items: WishlistItem[] | null;
  loadedFor: boolean | null;
  isLoading: boolean;
  busyVariantId: string | null;
  error: string | null;
  ensureLoaded: (loggedIn: boolean) => Promise<void>;
  toggle: (variantId: string) => Promise<boolean>;
}

export const useWishlistGridStore = create<WishlistGridState>((set, get) => ({
  items: null,
  loadedFor: null,
  isLoading: false,
  busyVariantId: null,
  error: null,

  ensureLoaded: async (loggedIn) => {
    const state = get();
    if (state.isLoading) return;
    if (state.loadedFor === loggedIn && state.items !== null) return;
    if (!loggedIn) {
      set({ items: [], loadedFor: false });
      return;
    }
    set({ isLoading: true, error: null });
    try {
      const items = await listWishlist();
      set({ items, isLoading: false, loadedFor: true });
    } catch (err) {
      set({ error: errorMessage(err), isLoading: false, items: [], loadedFor: true });
    }
  },

  toggle: async (variantId) => {
    const existing = get().items?.find((item) => item.variant_id === variantId);
    set({ busyVariantId: variantId, error: null });
    try {
      if (existing) {
        await removeFromWishlist(existing.id);
        set((state) => ({
          items: state.items?.filter((item) => item.id !== existing.id) ?? state.items,
          busyVariantId: null,
        }));
      } else {
        const created = await addToWishlist({ variantId });
        set((state) => ({ items: [...(state.items ?? []), created], busyVariantId: null }));
      }
      return true;
    } catch (err) {
      set({ error: errorMessage(err), busyVariantId: null });
      return false;
    }
  },
}));
