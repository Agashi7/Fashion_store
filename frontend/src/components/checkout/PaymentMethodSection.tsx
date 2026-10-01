"use client";

import { useT } from "@/lib/i18n/LangProvider";
import type { Checkout } from "./useCheckout";

/** COD / online payment choice (renders once there is a quote). */
export function PaymentMethodSection({ checkout }: { checkout: Checkout }) {
  const t = useT();
  const { quote, deliveryMethod, setDeliveryMethod } = checkout;
  if (!quote) return null;
  return (
    <div className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-4">
      <h2 className="text-sm font-semibold text-ink">{t("co.payment_method")}</h2>
      <label className="flex items-center gap-2 text-sm text-ink">
        <input
          type="radio"
          name="delivery-method"
          checked={deliveryMethod === "cod"}
          disabled={!quote.cod_eligible}
          onChange={() => setDeliveryMethod("cod")}
        />
        {t("co.cod")}{!quote.cod_eligible && <span className="text-xs text-ink-soft"> {t("co.cod_unavailable")}</span>}
      </label>
      <label className="flex items-center gap-2 text-sm text-ink">
        <input type="radio" name="delivery-method" checked={deliveryMethod === "prepaid"} onChange={() => setDeliveryMethod("prepaid")} />
        {t("co.pay_online")}
      </label>
    </div>
  );
}
