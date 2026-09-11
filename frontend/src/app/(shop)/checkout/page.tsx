"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import * as cartApi from "@/lib/api/cart";
import type { CheckoutQuote, InlineAddress, Order } from "@/lib/api/cart";
import { errorMessage } from "@/lib/api/error-message";
import { createPaymentOrder } from "@/lib/api/payments";
import { useIsAuthenticated } from "@/lib/auth/tokens";
import { formatInr } from "@/lib/format";
import { openRazorpayCheckout, type RazorpayFailureResponse } from "@/lib/payments/razorpay";
import { useCartStore } from "@/store/cart-store";

const EMPTY_ADDRESS: InlineAddress = { line1: "", line2: "", landmark: "", city: "", state: "Tamil Nadu", pincode: "" };

type PaymentStatus = "idle" | "opening" | "success" | "dismissed" | "failed";

export default function CheckoutPage() {
  const cart = useCartStore((state) => state.cart);
  const fetchCart = useCartStore((state) => state.fetchCart);

  const loggedIn = useIsAuthenticated("customer");
  const [address, setAddress] = useState<InlineAddress>(EMPTY_ADDRESS);
  const [guestPhone, setGuestPhone] = useState("");
  const [quote, setQuote] = useState<CheckoutQuote | null>(null);
  const [quoteError, setQuoteError] = useState<string | null>(null);
  const [isQuoting, setIsQuoting] = useState(false);
  const [deliveryMethod, setDeliveryMethod] = useState<"cod" | "prepaid">("cod");
  const [isPlacing, setIsPlacing] = useState(false);
  const [placeError, setPlaceError] = useState<string | null>(null);
  const [placedOrder, setPlacedOrder] = useState<Order | null>(null);
  const [paymentStatus, setPaymentStatus] = useState<PaymentStatus>("idle");
  const [paymentError, setPaymentError] = useState<string | null>(null);

  useEffect(() => {
    fetchCart();
    // Mount-only: reads the current cart once (auth state is its own
    // live-synced hook, see useIsAuthenticated).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function updateAddress<K extends keyof InlineAddress>(key: K, value: InlineAddress[K]) {
    setAddress((prev) => ({ ...prev, [key]: value }));
    setQuote(null); // any address edit invalidates the last quote — re-quote before placing
  }

  async function handleGetQuote() {
    setIsQuoting(true);
    setQuoteError(null);
    try {
      const result = await cartApi.getCheckoutQuote({ address });
      setQuote(result);
      if (!result.cod_eligible && deliveryMethod === "cod") setDeliveryMethod("prepaid");
    } catch (err) {
      setQuote(null);
      setQuoteError(errorMessage(err, "Could not get a quote for this address."));
    } finally {
      setIsQuoting(false);
    }
  }

  async function handlePlaceOrder() {
    setIsPlacing(true);
    setPlaceError(null);
    try {
      const order = await cartApi.placeOrder({
        address,
        deliveryMethod,
        guestPhone: loggedIn ? undefined : guestPhone,
      });
      setPlacedOrder(order);
      fetchCart(); // reflects the now-cleared (COD) or unchanged (prepaid) cart
      if (order.payment_type === "prepaid_full") {
        await initiatePayment(order);
      }
    } catch (err) {
      setPlaceError(errorMessage(err, "Could not place the order."));
    } finally {
      setIsPlacing(false);
    }
  }

  /** Module 3's Razorpay flow. PAY-3 makes this safely retryable: a
   * still-PLACED, still-unpaid order accepts a fresh
   * /payments/create-order call any number of times (payments/service.py
   * ::create_payment_order), so re-running this after a dismissed or
   * failed attempt is the correct retry, not a workaround. */
  async function initiatePayment(order: Order) {
    setPaymentStatus("opening");
    setPaymentError(null);
    try {
      const paymentOrder = await createPaymentOrder(order.id);
      await openRazorpayCheckout({
        razorpayOrderId: paymentOrder.razorpay_order_id,
        razorpayKeyId: paymentOrder.razorpay_key_id,
        amountPaise: paymentOrder.amount_paise,
        currency: paymentOrder.currency,
        orderReference: order.id,
        contactPhone: loggedIn ? undefined : guestPhone,
        onSuccess: () => setPaymentStatus("success"),
        onFailure: (response: RazorpayFailureResponse) => {
          setPaymentStatus("failed");
          setPaymentError(response.error?.description || "Payment failed.");
        },
        onDismiss: () => setPaymentStatus((current) => (current === "opening" ? "dismissed" : current)),
      });
    } catch (err) {
      setPaymentStatus("failed");
      setPaymentError(errorMessage(err, "Could not start the payment."));
    }
  }

  if (placedOrder) {
    const isPrepaid = placedOrder.payment_type === "prepaid_full";
    return (
      <div className="mx-auto flex max-w-md flex-col items-center gap-3 py-16 text-center">
        <h1 className="text-xl font-semibold text-ink">Order placed</h1>
        <p className="text-sm text-ink-soft">
          Order <span className="font-mono text-ink">{placedOrder.id.slice(0, 8)}</span> — {formatInr(placedOrder.total)}
        </p>

        {!isPrepaid && <p className="text-sm text-ink">Pay cash on delivery. We&rsquo;ll send updates as your order moves.</p>}

        {isPrepaid && paymentStatus === "opening" && (
          <p className="text-sm text-ink-soft">Opening the secure payment window…</p>
        )}
        {isPrepaid && paymentStatus === "success" && (
          <p className="rounded-md bg-good-soft px-4 py-3 text-sm text-good">
            Payment received — confirming your order. We&rsquo;ll message you on WhatsApp once it&rsquo;s confirmed.
          </p>
        )}
        {isPrepaid && (paymentStatus === "dismissed" || paymentStatus === "failed") && (
          <div className="flex flex-col items-center gap-2">
            <p className="rounded-md bg-warn-soft px-4 py-3 text-sm text-warn">
              {paymentStatus === "dismissed"
                ? "Payment window closed — nothing was charged. Your order is saved and awaiting payment."
                : `Payment failed${paymentError ? `: ${paymentError}` : "."}`}
            </p>
            <button
              type="button"
              onClick={() => initiatePayment(placedOrder)}
              className="rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink"
            >
              Retry Payment
            </button>
          </div>
        )}

        <Link href="/products" className="text-sm font-medium text-accent hover:underline">
          Continue shopping →
        </Link>
      </div>
    );
  }

  if (!cart || cart.items.length === 0) {
    return (
      <div className="flex flex-col items-center gap-3 py-16 text-center">
        <p className="text-ink">Your cart is empty — nothing to check out.</p>
        <Link href="/products" className="text-sm font-medium text-accent hover:underline">
          Continue shopping →
        </Link>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-6 md:flex-row md:items-start">
      <div className="flex flex-1 flex-col gap-5">
        {!loggedIn && (
          <div className="flex flex-col gap-1.5">
            <label className="text-xs font-medium text-ink-soft" htmlFor="guest-phone">
              Phone number
            </label>
            <input
              id="guest-phone"
              type="tel"
              value={guestPhone}
              onChange={(e) => setGuestPhone(e.target.value)}
              placeholder="+91XXXXXXXXXX"
              className="rounded-md border border-line bg-surface px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
            />
            <span className="text-xs text-ink-soft">We&rsquo;ll send order updates here — no OTP needed to check out as a guest.</span>
          </div>
        )}

        <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
          <h2 className="text-sm font-semibold text-ink">Delivery address</h2>
          <input
            value={address.line1}
            onChange={(e) => updateAddress("line1", e.target.value)}
            placeholder="Address line 1"
            className="rounded-md border border-line bg-bg px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
          />
          <input
            value={address.line2 ?? ""}
            onChange={(e) => updateAddress("line2", e.target.value)}
            placeholder="Address line 2 (optional)"
            className="rounded-md border border-line bg-bg px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
          />
          <input
            value={address.landmark ?? ""}
            onChange={(e) => updateAddress("landmark", e.target.value)}
            placeholder="Landmark"
            className="rounded-md border border-line bg-bg px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
          />
          <div className="flex gap-3">
            <input
              value={address.city}
              onChange={(e) => updateAddress("city", e.target.value)}
              placeholder="City"
              className="flex-1 rounded-md border border-line bg-bg px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
            />
            <input
              value={address.state}
              onChange={(e) => updateAddress("state", e.target.value)}
              placeholder="State"
              className="flex-1 rounded-md border border-line bg-bg px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
            />
          </div>
          <input
            value={address.pincode}
            onChange={(e) => updateAddress("pincode", e.target.value.replace(/\D/g, "").slice(0, 6))}
            placeholder="Pincode"
            className="w-32 rounded-md border border-line bg-bg px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
          />

          <button
            type="button"
            onClick={handleGetQuote}
            disabled={isQuoting || !address.line1 || !address.city || address.pincode.length !== 6}
            className="self-start rounded-md border border-accent px-4 py-2 text-sm font-medium text-accent disabled:cursor-not-allowed disabled:opacity-40"
          >
            {isQuoting ? "Checking…" : "Check delivery & get total"}
          </button>
          {quoteError && <p className="text-sm text-danger">{quoteError}</p>}
        </div>

        {quote && (
          <div className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-4">
            <h2 className="text-sm font-semibold text-ink">Payment method</h2>
            <label className="flex items-center gap-2 text-sm text-ink">
              <input
                type="radio"
                name="delivery-method"
                checked={deliveryMethod === "cod"}
                disabled={!quote.cod_eligible}
                onChange={() => setDeliveryMethod("cod")}
              />
              Cash on Delivery{!quote.cod_eligible && <span className="text-xs text-ink-soft">(not available for this order)</span>}
            </label>
            <label className="flex items-center gap-2 text-sm text-ink">
              <input type="radio" name="delivery-method" checked={deliveryMethod === "prepaid"} onChange={() => setDeliveryMethod("prepaid")} />
              Pay Online (UPI / Cards via Razorpay)
            </label>
          </div>
        )}
      </div>

      <div className="flex w-full flex-col gap-3 rounded-lg border border-line bg-surface p-4 md:w-72 md:shrink-0">
        <h2 className="text-sm font-semibold text-ink">Order summary</h2>
        {quote ? (
          <div className="flex flex-col gap-1 text-sm">
            <div className="flex justify-between text-ink-soft">
              <span>Subtotal</span>
              <span>{formatInr(quote.taxable_amount + quote.coupon_discount)}</span>
            </div>
            {quote.coupon_discount > 0 && (
              <div className="flex justify-between text-good">
                <span>Coupon ({quote.coupon_code})</span>
                <span>−{formatInr(quote.coupon_discount)}</span>
              </div>
            )}
            {quote.tax_type === "igst" ? (
              <div className="flex justify-between text-ink-soft">
                <span>IGST</span>
                <span>{formatInr(quote.igst_amount)}</span>
              </div>
            ) : (
              <>
                <div className="flex justify-between text-ink-soft">
                  <span>CGST</span>
                  <span>{formatInr(quote.cgst_amount)}</span>
                </div>
                <div className="flex justify-between text-ink-soft">
                  <span>SGST</span>
                  <span>{formatInr(quote.sgst_amount)}</span>
                </div>
              </>
            )}
            <div className="flex justify-between text-ink-soft">
              <span>Shipping</span>
              <span>{quote.shipping_fee > 0 ? formatInr(quote.shipping_fee) : "Free"}</span>
            </div>
            <div className="mt-1 flex justify-between border-t border-line pt-1 text-base font-semibold text-ink">
              <span>Total</span>
              <span>{formatInr(quote.total)}</span>
            </div>
            {quote.standard_delivery_days !== null && (
              <p className="pt-1 text-xs text-ink-soft">Delivers in {quote.standard_delivery_days} days.</p>
            )}
          </div>
        ) : (
          <p className="text-sm text-ink-soft">Enter your address and check delivery to see the total.</p>
        )}

        {placeError && <p className="text-sm text-danger">{placeError}</p>}

        <button
          type="button"
          onClick={handlePlaceOrder}
          disabled={!quote || !quote.serviceable || isPlacing || (!loggedIn && !guestPhone.trim())}
          className="w-full rounded-md bg-accent py-3 text-sm font-semibold text-accent-ink disabled:cursor-not-allowed disabled:opacity-50"
        >
          {isPlacing ? "Placing order…" : "Place Order"}
        </button>
      </div>
    </div>
  );
}
