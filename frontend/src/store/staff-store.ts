"use client";

/**
 * The logged-in staff/owner's own profile — mirrors customer-store.ts.
 * `useIsAuthenticated("staff")` (lib/auth/tokens.ts) answers "is there a
 * token"; this holds the actual profile, most importantly `role`, which
 * every role-gated bit of the admin nav and pages below reads.
 */
import { create } from "zustand";
import { getMe } from "@/lib/api/staff";
import { errorMessage } from "@/lib/api/error-message";
import type { Staff } from "@/lib/api/staff";
import { logoutStaff } from "@/lib/auth/staff-auth";

interface StaffState {
  staff: Staff | null;
  isLoading: boolean;
  error: string | null;
  fetchMe: () => Promise<void>;
  logout: () => Promise<void>;
}

export const useStaffStore = create<StaffState>((set) => ({
  staff: null,
  isLoading: false,
  error: null,

  fetchMe: async () => {
    set({ isLoading: true, error: null });
    try {
      const staff = await getMe();
      set({ staff, isLoading: false });
    } catch (err) {
      set({ error: errorMessage(err), isLoading: false });
    }
  },

  logout: async () => {
    await logoutStaff();
    set({ staff: null });
  },
}));
