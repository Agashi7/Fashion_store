"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import * as accountApi from "@/lib/api/account";
import type { Address } from "@/lib/api/account";
import * as cartApi from "@/lib/api/cart";
import type { CheckoutQuote, InlineAddress, Order } from "@/lib/api/cart";
import { errorMessage } from "@/lib/api/error-message";
import { createPaymentOrder } from "@/lib/api/payments";
import { pingOrderPlaced } from "@/lib/analytics/track";
import { useIsAuthenticated } from "@/lib/auth/tokens";
import { formatInr } from "@/lib/format";
import { openRazorpayCheckout, type RazorpayFailureResponse } from "@/lib/payments/razorpay";
import { INDIAN_STATES } from "@/lib/shop/indian-states";
import { useCartStore } from "@/store/cart-store";

const EMPTY_ADDRESS: InlineAddress = { line1: "", line2: "", landmark: "", city: "", state: "Tamil Nadu", pincode: "" };

type PaymentStatus = "idle" | "opening" | "success" | "dismissed" | "failed";

export default function CheckoutPage() {
  const cart = useCartStore((state) => state.cart);
  const fetchCart = useCartStore((state) => state.fetchCart);

  const loggedIn = useIsAuthenticated("customer");

  // Module 2.3's saved address book already exists (`/account/addresses`)
  // and the checkout API already accepts an `address_id` alongside the
  // inline `address` it's always used — this page just never offered the
  // picker. `undefined` = still loading, `[]` = loaded, none saved yet.
  const [savedAddresses, setSavedAddresses] = useState<Address[] | undefined>(undefined);
  const [selectedAddressId, setSelectedAddressId] = useState<string | null>(null);
  const [useInlineForm, setUseInlineForm] = useState(false);

  const [address, setAddress] = useState<InlineAddress>(EMPTY_ADDRESS);
  const [guestPhone, setGuestPhone] = useState("");
  // F57 — how much wallet balance the shopper has typed in to redeem.
  // Not trusted as the amount actually applied: `quote.wallet_amount_applied`
  // (server-clamped to the real balance and the order total) is what
  // gets shown and what's sent at placement — this is only the input.
  const [walletInput, setWalletInput] = useState("");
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

  // Clears the stale address list the moment login state flips — a
  // render-time adjustment (same pattern as PurchasePanel's own
  // wishlist reset on the PDP) rather than a branch inside the fetch
  // effect below, which the set-state-in-effect rule flags for any
  // synchronous (non-callback) setState.
  const [addressesLoadedFor, setAddressesLoadedFor] = useState(loggedIn);
  if (addressesLoadedFor !== loggedIn) {
    setAddressesLoadedFor(loggedIn);
    setSavedAddresses(undefined);
  }

  useEffect(() => {
    if (!loggedIn) return;
    accountApi
      .listAddresses()
      .then((addresses) => {
        setSavedAddresses(addresses);
        const defaultAddress = addresses.find((a) => a.is_default) ?? addresses[0];
        if (defaultAddress) {
          setSelectedAddressId(defaultAddress.id);
        } else {
          setUseInlineForm(true);
        }
      })
      .catch(() => {
        setSavedAddresses([]);
        setUseInlineForm(true);
      });
  }, [loggedIn]);

  // A saved address is already validated data — fetch its quote the
  // moment it's selected rather than making the shopper click "Check
  // delivery" again for something already on file.
  useEffect(() => {
    if (selectedAddressId) void handleGetQuote({ addressId: selectedAddressId });
    // handleGetQuote is stable enough for this — see its own definition.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedAddressId]);

  function updateAddress<K extends keyof InlineAddress>(key: K, value: InlineAddress[K]) {
    setAddress((prev) => ({ ...prev, [key]: value }));
    setQuote(null); // any address edit invalidates the last quote — re-quote before placing
  }

  async function handleGetQuote(target?: { addressId: string }) {
    setIsQuoting(true);
    setQuoteError(null);
    try {
      // Passing the phone a guest has typed so far lets the quote's coupon
      // discount honor the same per-account usage limit place_order
      // enforces — otherwise a guest could see a discount here that
      // payment goes on to reject as already used.
      const walletAmount = Number(walletInput) || 0;
      const result = target
        ? await cartApi.getCheckoutQuote({ addressId: target.addressId, guestPhone: loggedIn ? undefined : guestPhone, walletAmount })
        : await cartApi.getCheckoutQuote({ address, guestPhone: loggedIn ? undefined : guestPhone, walletAmount });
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
        addressId: isUsingInlineAddress ? undefined : (selectedAddressId ?? undefined),
        address: isUsingInlineAddress ? address : undefined,
        deliveryMethod,
        guestPhone: loggedIn ? undefined : guestPhone,
        // The last quote's server-clamped figure, not the raw text
        // input — what's shown as "will be redeemed" is exactly what
        // gets sent, so there's no gap between preview and placement.
        walletAmount: quote?.wallet_amount_applied ?? 0,
      });
      setPlacedOrder(order);
      fetchCart(); // reflects the now-cleared (COD/fully-wallet-covered) or unchanged (prepaid, partly owed) cart
      // F57 — wallet balance can cover an order in full, in which case
      // place_order already confirmed it with nothing left to charge
      // through the gateway (payment_status "paid") — only open
      // Razorpay when there's actually a remainder to collect.
      //
      // A pentest pass found `cod_token_advance` orders were missing
      // from this condition entirely: the order sits at PLACED,
      // awaiting exactly the same online-advance payment a prepaid_full
      // order awaits (orders/service.py::place_order — a token advance
      // requires a real gateway payment, only the *rest* is COD), but
      // this page never opened Razorpay for it, so there was no way to
      // actually pay the advance from checkout at all.
      const needsGatewayPayment =
        (order.payment_type === "prepaid_full" || order.payment_type === "cod_token_advance") &&
        order.payment_status !== "paid";
      if (needsGatewayPayment) {
        await initiatePayment(order);
      } else {
        // A COD order (or any order wallet covered in full) is
        // CONFIRMED the moment it's placed (no payment step) — that's
        // the real conversion. An order still awaiting a gateway
        // payment isn't one yet; see initiatePayment's onSuccess for
        // that case instead.
        pingOrderPlaced(order.id);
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
        onSuccess: () => {
          setPaymentStatus("success");
          pingOrderPlaced(order.id); // the real conversion moment for a gateway-paid order
        },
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
    // F57 — wallet balance can fully cover an order, in which case
    // place_order already confirmed it and there's no gateway step left
    // (payment_status "paid") — that's not the "awaiting Razorpay" case
    // the rest of this block is written for. `cod_token_advance` needs
    // this exact same gateway UI as `prepaid_full` (see
    // handlePlaceOrder's own comment on why) — only the *messaging*
    // differs once payment succeeds, since a token-advance order still
    // has a COD remainder due on delivery.
    const isWalletCovered = placedOrder.wallet_amount_used >= placedOrder.total;
    const isTokenAdvance = placedOrder.payment_type === "cod_token_advance";
    const needsGatewayPayment =
      (placedOrder.payment_type === "prepaid_full" || isTokenAdvance) && !isWalletCovered;
    return (
      <div className="mx-auto flex max-w-md flex-col items-center gap-3 py-16 text-center">
        <h1 className="text-xl font-semibold text-ink">Order placed</h1>
        <p className="text-sm text-ink-soft">
          Order <span className="font-mono text-ink">{placedOrder.id.slice(0, 8)}</span> — {formatInr(placedOrder.total)}
        </p>
        {placedOrder.wallet_amount_used > 0 && (
          <p className="text-sm text-good">{formatInr(placedOrder.wallet_amount_used)} redeemed from your wallet.</p>
        )}

        {isWalletCovered && (
          <p className="rounded-md bg-good-soft px-4 py-3 text-sm text-good">
            Fully paid with your wallet balance — nothing left to pay.
          </p>
        )}
        {!needsGatewayPayment && !isWalletCovered && (
          <p className="text-sm text-ink">Pay cash on delivery. We&rsquo;ll send updates as your order moves.</p>
        )}

        {needsGatewayPayment && paymentStatus === "opening" && (
          <p className="text-sm text-ink-soft">Opening the secure payment window…</p>
        )}
        {needsGatewayPayment && paymentStatus === "success" && (
          <p className="rounded-md bg-good-soft px-4 py-3 text-sm text-good">
            {isTokenAdvance
              ? "Advance received — confirming your order. The rest is payable on delivery."
              : "Payment received — confirming your order. We’ll message you on WhatsApp once it’s confirmed."}
          </p>
        )}
        {needsGatewayPayment && (paymentStatus === "dismissed" || paymentStatus === "failed") && (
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

  // Real bug caught in live verification: `useInlineForm` only ever
  // gets set (true or false) inside the logged-in saved-address effect
  // above, which never runs for a guest — so a guest's checkout, which
  // renders the inline form via the `savedAddresses === undefined`
  // fallback below, was placing orders with `useInlineForm` still at
  // its default `false`, sending neither an address_id nor an inline
  // address and failing with "Provide either address_id or an inline
  // address" every time. A guest is *always* on the inline form; only a
  // logged-in shopper can ever be on the saved-address picker.
  const isUsingInlineAddress = !loggedIn || useInlineForm;
  const canQuoteInline = address.line1 && address.city && address.pincode.length === 6;

  /** Re-quotes against whichever address is currently selected — the
   * same target resolution the address-driven callers above already
   * use — so applying a wallet amount re-runs against the right
   * address without duplicating that branch. */
  function requoteWithCurrentAddress() {
    if (!isUsingInlineAddress && selectedAddressId) {
      void handleGetQuote({ addressId: selectedAddressId });
    } else if (isUsingInlineAddress && canQuoteInline) {
      void handleGetQuote();
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <nav aria-label="Breadcrumb" className="flex items-center gap-1.5 text-[13px] text-ink-soft">
        <Link href="/" className="hover:text-accent">
          Home
        </Link>
        <span aria-hidden="true">/</span>
        <Link href="/cart" className="hover:text-accent">
          Cart
        </Link>
        <span aria-hidden="true">/</span>
        <span className="text-ink">Checkout</span>
      </nav>

      <h1 className="font-serif text-2xl font-semibold text-ink">Checkout</h1>

      <div className="flex flex-col gap-6 lg:flex-row lg:items-start">
        <div className="flex flex-1 flex-col gap-5">
          {!loggedIn && (
            <div className="flex flex-col gap-1.5 rounded-lg border border-line bg-surface p-4">
              <label className="text-xs font-medium text-ink-soft" htmlFor="guest-phone">
                Phone number
              </label>
              <input
                id="guest-phone"
                type="tel"
                value={guestPhone}
                onChange={(e) => setGuestPhone(e.target.value)}
                placeholder="+91XXXXXXXXXX"
                className="rounded-md border border-line bg-bg px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
              />
              <span className="text-xs text-ink-soft">We&rsquo;ll send order updates here — no OTP needed to check out as a guest.</span>
            </div>
          )}

          <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
            <h2 className="text-sm font-semibold text-ink">Delivery address</h2>

            {loggedIn && savedAddresses !== undefined && savedAddresses.length > 0 && !useInlineForm && (
              <div className="flex flex-col gap-2">
                {savedAddresses.map((saved) => (
                  <label
                    key={saved.id}
                    className={`flex cursor-pointer items-start gap-2.5 rounded-md border p-3 text-sm ${
                      selectedAddressId === saved.id ? "border-accent bg-accent/5" : "border-line"
                    }`}
                  >
                    <input
                      type="radio"
                      name="saved-address"
                      className="mt-1"
                      checked={selectedAddressId === saved.id}
                      onChange={() => setSelectedAddressId(saved.id)}
                    />
                    <span className="flex flex-col gap-0.5">
                      <span className="flex items-center gap-2 font-medium text-ink">
                        {saved.label}
                        {saved.is_default && (
                          <span className="rounded bg-line px-1.5 py-0.5 text-[10px] font-semibold uppercase text-ink-soft">
                            Default
                          </span>
                        )}
                      </span>
                      <span className="text-ink-soft">
                        {saved.line1}
                        {saved.line2 ? `, ${saved.line2}` : ""}, {saved.city}, {saved.state} {saved.pincode}
                      </span>
                    </span>
                  </label>
                ))}
                <button
                  type="button"
                  onClick={() => {
                    setUseInlineForm(true);
                    setSelectedAddressId(null);
                    setQuote(null);
                  }}
                  className="w-fit text-sm font-medium text-accent hover:underline"
                >
                  + Use a new address
                </button>
              </div>
            )}

            {(useInlineForm || savedAddresses === undefined || savedAddresses.length === 0) && (
              <>
                {loggedIn && savedAddresses !== undefined && savedAddresses.length > 0 && (
                  <button
                    type="button"
                    onClick={() => {
                      setUseInlineForm(false);
                      const defaultAddress = savedAddresses.find((a) => a.is_default) ?? savedAddresses[0];
                      setSelectedAddressId(defaultAddress.id);
                    }}
                    className="w-fit text-sm font-medium text-accent hover:underline"
                  >
                    ← Use a saved address
                  </button>
                )}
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
                  <select
                    value={address.state}
                    onChange={(e) => updateAddress("state", e.target.value)}
                    className="flex-1 rounded-md border border-line bg-bg px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
                  >
                    {INDIAN_STATES.map((state) => (
                      <option key={state} value={state}>
                        {state}
                      </option>
                    ))}
                  </select>
                </div>
                <input
                  value={address.pincode}
                  onChange={(e) => updateAddress("pincode", e.target.value.replace(/\D/g, "").slice(0, 6))}
                  placeholder="Pincode"
                  className="w-32 rounded-md border border-line bg-bg px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
                />

                <button
                  type="button"
                  onClick={() => handleGetQuote()}
                  disabled={isQuoting || !canQuoteInline}
                  className="self-start rounded-md border border-accent px-4 py-2 text-sm font-medium text-accent disabled:cursor-not-allowed disabled:opacity-40"
                >
                  {isQuoting ? "Checking…" : "Check delivery & get total"}
                </button>
              </>
            )}
            {quoteError && <p className="text-sm text-danger">{quoteError}</p>}
            {isQuoting && !isUsingInlineAddress && <p className="text-sm text-ink-soft">Checking delivery…</p>}
          </div>

          {quote && quote.wallet_balance > 0 && (
            <div className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-4">
              <h2 className="text-sm font-semibold text-ink">Wallet balance</h2>
              <p className="text-xs text-ink-soft">
                You have {formatInr(quote.wallet_balance)} in store credit — redeem some or all of it against this order.
              </p>
              <div className="flex gap-2">
                <input
                  type="number"
                  min={0}
                  max={quote.wallet_balance}
                  value={walletInput}
                  onChange={(e) => setWalletInput(e.target.value)}
                  placeholder="0"
                  className="w-32 rounded-md border border-line bg-bg px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
                />
                <button
                  type="button"
                  onClick={requoteWithCurrentAddress}
                  disabled={isQuoting}
                  className="rounded-md border border-accent px-4 py-2 text-sm font-medium text-accent disabled:cursor-not-allowed disabled:opacity-40"
                >
                  Apply
                </button>
              </div>
              {quote.wallet_amount_applied > 0 && (
                <p className="text-xs text-good">
                  {formatInr(quote.wallet_amount_applied)} will be redeemed
                  {quote.payable_total === 0 ? " — this order is fully covered, nothing left to pay." : "."}
                </p>
              )}
            </div>
          )}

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

        <div className="flex w-full flex-col gap-3 rounded-lg border border-line bg-surface p-4 lg:w-80 lg:shrink-0">
          <h2 className="text-sm font-semibold text-ink">Order Summary</h2>

          <ul className="flex flex-col gap-2 border-b border-line pb-3 text-sm">
            {cart.items.map((item) => (
              <li key={item.id} className="flex justify-between gap-2">
                <span className="text-ink-soft">
                  {item.product_name} <span className="text-ink">× {item.quantity}</span>
                </span>
                <span className="shrink-0 font-medium text-ink">{formatInr(item.line_total)}</span>
              </li>
            ))}
          </ul>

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
              {/* Real bug caught in live verification: the backend's
                  actual values (settings/tax.py) are "intra_state" and
                  "inter_state", never "igst" — this comparison always
                  fell through to CGST/SGST, mislabelling every
                  interstate order's IGST as a ₹0 CGST + ₹0 SGST split. */}
              {quote.tax_type === "inter_state" ? (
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
              <div className="flex justify-between font-medium text-ink">
                <span>Total</span>
                <span>{formatInr(quote.total)}</span>
              </div>
              {quote.wallet_amount_applied > 0 && (
                <div className="flex justify-between text-good">
                  <span>Wallet redeemed</span>
                  <span>−{formatInr(quote.wallet_amount_applied)}</span>
                </div>
              )}
              <div className="mt-1 flex justify-between border-t border-line pt-1 text-base font-semibold text-ink">
                <span>{quote.wallet_amount_applied > 0 ? "Payable now" : "Total"}</span>
                <span>{formatInr(quote.payable_total)}</span>
              </div>
              {quote.standard_delivery_days !== null && (
                <p className="pt-1 text-xs text-ink-soft">Delivers in {quote.standard_delivery_days} days.</p>
              )}
            </div>
          ) : (
            <p className="text-sm text-ink-soft">
              {isUsingInlineAddress ? "Enter your address and check delivery to see the total." : "Select an address to see the total."}
            </p>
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
    </div>
  );
}
