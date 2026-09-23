/**
 * Client-side cart API — every call goes through `customerApi` (its
 * interceptor attaches the guest cart token automatically, see
 * lib/api/index.ts). Every response carrying a `guest_session_token`
 * persists it, so the very first anonymous `GET /cart` bootstraps the
 * token this whole flow depends on.
 */
import { customerApi } from "@/lib/api";
import { setGuestCartToken } from "@/lib/cart/guest-token";
import type { ApiComponents } from "@/lib/api";

export type Cart = ApiComponents["schemas"]["CartOut"];
export type CheckoutQuote = ApiComponents["schemas"]["CheckoutQuoteOut"];
export type InlineAddress = ApiComponents["schemas"]["InlineAddressIn"];
export type StockValidation = ApiComponents["schemas"]["StockValidationOut"];

function rememberGuestToken(cart: Cart): Cart {
  if (cart.guest_session_token) setGuestCartToken(cart.guest_session_token);
  return cart;
}

export async function fetchCart(): Promise<Cart> {
  const { data } = await customerApi.get<Cart>("/cart");
  return rememberGuestToken(data);
}

export async function addCartItem(variantId: string, quantity: number): Promise<Cart> {
  const { data } = await customerApi.post<Cart>("/cart/items", { variant_id: variantId, quantity });
  return rememberGuestToken(data);
}

export async function updateCartItem(itemId: string, quantity: number): Promise<Cart> {
  const { data } = await customerApi.patch<Cart>(`/cart/items/${itemId}`, { quantity });
  return rememberGuestToken(data);
}

export async function removeCartItem(itemId: string): Promise<Cart> {
  const { data } = await customerApi.delete<Cart>(`/cart/items/${itemId}`);
  return rememberGuestToken(data);
}

export async function applyCoupon(code: string): Promise<Cart> {
  const { data } = await customerApi.post<Cart>("/cart/coupon", { code });
  return rememberGuestToken(data);
}

export async function removeCoupon(): Promise<Cart> {
  const { data } = await customerApi.delete<Cart>("/cart/coupon");
  return rememberGuestToken(data);
}

export async function validateStock(): Promise<StockValidation> {
  const { data } = await customerApi.get<StockValidation>("/cart/validate-stock");
  return data;
}

export async function getCheckoutQuote(input: {
  addressId?: string;
  address?: InlineAddress;
  guestPhone?: string;
  walletAmount?: number;
}): Promise<CheckoutQuote> {
  const { data } = await customerApi.post<CheckoutQuote>("/cart/checkout/quote", {
    address_id: input.addressId,
    address: input.address,
    guest_phone: input.guestPhone,
    wallet_amount: input.walletAmount,
  });
  return data;
}

export interface PlaceOrderInput {
  addressId?: string;
  address?: InlineAddress;
  deliveryMethod: "cod" | "prepaid";
  guestPhone?: string;
  walletAmount?: number;
}

export type Order = ApiComponents["schemas"]["OrderOut"];

export async function placeOrder(input: PlaceOrderInput): Promise<Order> {
  const { data } = await customerApi.post<Order>("/orders", {
    address_id: input.addressId,
    address: input.address,
    delivery_method: input.deliveryMethod,
    guest_phone: input.guestPhone,
    wallet_amount: input.walletAmount,
  });
  return data;
}
