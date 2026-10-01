"use client";

import type { Checkout } from "./useCheckout";

/** COD / online payment choice (renders once there is a quote). */
export function PaymentMethodSection({ checkout }: { checkout: Checkout }) {
  const { quote, deliveryMethod, setDeliveryMethod } = checkout;
  if (!quote) return null;
  return (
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
  );
}
