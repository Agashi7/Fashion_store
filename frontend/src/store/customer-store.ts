"use client";

/**
 * The logged-in customer's own profile — separate from `useIsAuthenticated`
 * (lib/auth/tokens.ts, a pure "is there a token" check with no network
 * call) because most of `(shop)/account/` needs the actual profile data
 * (name, marketing_consent, wallet_balance), not just a yes/no. Account
 * pages call `fetchMe()` on mount; nothing calls it eagerly on every
 * page load the way the cart store does, since most of the storefront
 * never needs it.
 */
import { create } from "zustand";
import { getMe, setMarketingConsent, updateProfile } from "@/lib/api/account";
import { errorMessage } from "@/lib/api/error-message";
import type { Customer } from "@/lib/api/account";
import { clearTokens } from "@/lib/auth/tokens";

interface CustomerState {
  customer: Customer | null;
  isLoading: boolean;
  error: string | null;
  fetchMe: () => Promise<void>;
  saveProfile: (input: { name?: string; email?: string; preferredLanguage?: "en" | "ta" }) => Promise<boolean>;
  toggleMarketingConsent: (optedIn: boolean) => Promise<boolean>;
  logout: () => void;
}

export const useCustomerStore = create<CustomerState>((set) => ({
  customer: null,
  isLoading: false,
  error: null,

  fetchMe: async () => {
    set({ isLoading: true, error: null });
    try {
      const customer = await getMe();
      set({ customer, isLoading: false });
    } catch (err) {
      set({ error: errorMessage(err), isLoading: false });
    }
  },

  saveProfile: async (input) => {
    set({ isLoading: true, error: null });
    try {
      const customer = await updateProfile(input);
      set({ customer, isLoading: false });
      return true;
    } catch (err) {
      set({ error: errorMessage(err), isLoading: false });
      return false;
    }
  },

  toggleMarketingConsent: async (optedIn) => {
    set({ isLoading: true, error: null });
    try {
      const customer = await setMarketingConsent(optedIn);
      set({ customer, isLoading: false });
      return true;
    } catch (err) {
      set({ error: errorMessage(err), isLoading: false });
      return false;
    }
  },

  logout: () => {
    clearTokens("customer");
    set({ customer: null });
  },
}));
