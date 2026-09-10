import { createApiClient } from "./create-client";
import { getGuestCartToken } from "@/lib/cart/guest-token";

// (shop)/ code imports customerApi; (admin)/ code imports staffApi.
// Never the other audience's client — see create-client.ts's docstring.
export const customerApi = createApiClient("customer");
export const staffApi = createApiClient("staff");

// Every customer-audience request carries the guest cart token when one
// is stored, whether or not the shopper is logged in — see
// lib/cart/guest-token.ts's docstring for why that's always safe to send.
customerApi.interceptors.request.use((config) => {
  const guestCartToken = getGuestCartToken();
  if (guestCartToken) {
    config.headers.set("X-Guest-Cart-Token", guestCartToken);
  }
  return config;
});

export type { paths as ApiPaths, components as ApiComponents } from "./schema";
