"use client";

import { useEffect, useState } from "react";
import * as accountApi from "@/lib/api/account";
import type { Address } from "@/lib/api/account";
import * as cartApi from "@/lib/api/cart";
import type { CheckoutQuote, InlineAddress, Order } from "@/lib/api/cart";
import { errorMessage } from "@/lib/api/error-message";
import { createPaymentOrder } from "@/lib/api/payments";
import { pingOrderPlaced } from "@/lib/analytics/track";
import { useIsAuthenticated } from "@/lib/auth/tokens";
import { openRazorpayCheckout, type RazorpayFailureResponse } from "@/lib/payments/razorpay";
import { useT } from "@/lib/i18n/LangProvider";
import { useCartStore } from "@/store/cart-store";

const EMPTY_ADDRESS: InlineAddress = { line1: "", line2: "", landmark: "", city: "", state: "Tamil Nadu", pincode: "" };

export type PaymentStatus = "idle" | "opening" | "success" | "dismissed" | "failed";

/** All of checkout's state and behaviour (quote, address book, placement,
 * Razorpay), separate from how it is laid out. The components in this folder
 * render slices of the returned object. */
export function useCheckout() {
  const t = useT();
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
      setQuoteError(errorMessage(err, t("co.err_quote")));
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
      setPlaceError(errorMessage(err, t("co.err_place")));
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
          setPaymentError(response.error?.description || t("co.payment_failed"));
        },
        onDismiss: () => setPaymentStatus((current) => (current === "opening" ? "dismissed" : current)),
      });
    } catch (err) {
      setPaymentStatus("failed");
      setPaymentError(errorMessage(err, t("co.err_payment_start")));
    }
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

  return {
    cart,
    loggedIn,
    savedAddresses,
    selectedAddressId,
    setSelectedAddressId,
    useInlineForm,
    setUseInlineForm,
    address,
    updateAddress,
    guestPhone,
    setGuestPhone,
    walletInput,
    setWalletInput,
    quote,
    setQuote,
    quoteError,
    isQuoting,
    deliveryMethod,
    setDeliveryMethod,
    isPlacing,
    placeError,
    placedOrder,
    paymentStatus,
    paymentError,
    handleGetQuote,
    handlePlaceOrder,
    initiatePayment,
    isUsingInlineAddress,
    canQuoteInline,
    requoteWithCurrentAddress,
  };
}

export type Checkout = ReturnType<typeof useCheckout>;
