/**
 * Razorpay Checkout widget loader + types — Module 3's payment flow.
 * The spec's own description: "Frontend opens the Razorpay Checkout
 * widget... the frontend's own success callback only updates the UI
 * optimistically — the webhook remains the sole source of truth."
 * There is no "confirm payment" endpoint to call after a successful
 * widget callback; app/modules/payments/router.py only exposes
 * `/create-order` (before) and `/webhook` (server-to-server, after) —
 * so this module's job ends at opening the widget and reporting what
 * the widget itself reported, never claiming the order is confirmed.
 */

export interface RazorpaySuccessResponse {
  razorpay_payment_id: string;
  razorpay_order_id: string;
  razorpay_signature: string;
}

export interface RazorpayFailureResponse {
  error: {
    code: string;
    description: string;
    reason: string;
  };
}

interface RazorpayOptions {
  key: string;
  amount: number;
  currency: string;
  order_id: string;
  name: string;
  description?: string;
  prefill?: { name?: string; contact?: string; email?: string };
  theme?: { color?: string };
  handler: (response: RazorpaySuccessResponse) => void;
  modal?: { ondismiss?: () => void };
}

interface RazorpayInstance {
  open: () => void;
  on: (event: "payment.failed", handler: (response: RazorpayFailureResponse) => void) => void;
}

declare global {
  interface Window {
    Razorpay?: new (options: RazorpayOptions) => RazorpayInstance;
  }
}

const SCRIPT_SRC = "https://checkout.razorpay.com/v1/checkout.js";
let loadPromise: Promise<void> | null = null;

function loadRazorpayScript(): Promise<void> {
  if (typeof window === "undefined") return Promise.reject(new Error("Razorpay can only load in the browser"));
  if (window.Razorpay) return Promise.resolve();
  if (loadPromise) return loadPromise;

  loadPromise = new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = SCRIPT_SRC;
    script.async = true;
    script.onload = () => resolve();
    script.onerror = () => {
      loadPromise = null;
      reject(new Error("Could not load the Razorpay payment script — check your connection and try again."));
    };
    document.body.appendChild(script);
  });
  return loadPromise;
}

export interface OpenRazorpayCheckoutInput {
  razorpayOrderId: string;
  razorpayKeyId: string;
  amountPaise: number;
  currency: string;
  orderReference: string;
  contactPhone?: string;
  onSuccess: (response: RazorpaySuccessResponse) => void;
  onFailure: (response: RazorpayFailureResponse) => void;
  onDismiss: () => void;
}

export async function openRazorpayCheckout(input: OpenRazorpayCheckoutInput): Promise<void> {
  await loadRazorpayScript();
  if (!window.Razorpay) throw new Error("Razorpay script loaded but window.Razorpay is unavailable.");

  const instance = new window.Razorpay({
    key: input.razorpayKeyId,
    amount: input.amountPaise,
    currency: input.currency,
    order_id: input.razorpayOrderId,
    name: "Kovilpatti Silks",
    description: `Order ${input.orderReference.slice(0, 8)}`,
    prefill: input.contactPhone ? { contact: input.contactPhone } : undefined,
    // Razorpay's widget is a cross-origin iframe/modal — it can't read
    // this app's CSS custom properties, so the accent color is a literal
    // duplicate of globals.css's --color-accent. Update both together if
    // the palette changes.
    theme: { color: "#0E6B73" },
    handler: input.onSuccess,
    modal: { ondismiss: input.onDismiss },
  });
  instance.on("payment.failed", input.onFailure);
  instance.open();
}
