"use client";

/**
 * Cart state — the spec names this explicitly ("cart/checkout remain
 * Client Components with Zustand"). Every action calls the real backend
 * (lib/api/cart.ts) and replaces `cart` with whatever it returns — every
 * cart endpoint responds with the full, authoritative CartOut, so there's
 * no local optimistic-update bookkeeping to keep in sync; the server is
 * the only source of truth for prices, stock, and coupon validity.
 */
import { create } from "zustand";
import * as cartApi from "@/lib/api/cart";
import type { Cart } from "@/lib/api/cart";

function errorMessage(err: unknown): string {
  if (err && typeof err === "object" && "response" in err) {
    const response = (err as { response?: { data?: { detail?: string } } }).response;
    if (response?.data?.detail) return response.data.detail;
  }
  return "Something went wrong — please try again.";
}

interface CartState {
  cart: Cart | null;
  isLoading: boolean;
  error: string | null;
  fetchCart: () => Promise<void>;
  addItem: (variantId: string, quantity: number) => Promise<boolean>;
  updateItem: (itemId: string, quantity: number) => Promise<boolean>;
  removeItem: (itemId: string) => Promise<boolean>;
  applyCoupon: (code: string) => Promise<boolean>;
  removeCoupon: () => Promise<boolean>;
}

export const useCartStore = create<CartState>((set) => ({
  cart: null,
  isLoading: false,
  error: null,

  fetchCart: async () => {
    set({ isLoading: true, error: null });
    try {
      const cart = await cartApi.fetchCart();
      set({ cart, isLoading: false });
    } catch (err) {
      set({ error: errorMessage(err), isLoading: false });
    }
  },

  addItem: async (variantId, quantity) => {
    set({ isLoading: true, error: null });
    try {
      const cart = await cartApi.addCartItem(variantId, quantity);
      set({ cart, isLoading: false });
      return true;
    } catch (err) {
      set({ error: errorMessage(err), isLoading: false });
      return false;
    }
  },

  updateItem: async (itemId, quantity) => {
    set({ isLoading: true, error: null });
    try {
      const cart = await cartApi.updateCartItem(itemId, quantity);
      set({ cart, isLoading: false });
      return true;
    } catch (err) {
      set({ error: errorMessage(err), isLoading: false });
      return false;
    }
  },

  removeItem: async (itemId) => {
    set({ isLoading: true, error: null });
    try {
      const cart = await cartApi.removeCartItem(itemId);
      set({ cart, isLoading: false });
      return true;
    } catch (err) {
      set({ error: errorMessage(err), isLoading: false });
      return false;
    }
  },

  applyCoupon: async (code) => {
    set({ isLoading: true, error: null });
    try {
      const cart = await cartApi.applyCoupon(code);
      set({ cart, isLoading: false });
      return true;
    } catch (err) {
      set({ error: errorMessage(err), isLoading: false });
      return false;
    }
  },

  removeCoupon: async () => {
    set({ isLoading: true, error: null });
    try {
      const cart = await cartApi.removeCoupon();
      set({ cart, isLoading: false });
      return true;
    } catch (err) {
      set({ error: errorMessage(err), isLoading: false });
      return false;
    }
  },
}));

export function cartItemCount(cart: Cart | null): number {
  return cart?.items.reduce((sum, item) => sum + item.quantity, 0) ?? 0;
}
