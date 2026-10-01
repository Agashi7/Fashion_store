"use client";

import Link from "next/link";
import type { Order } from "@/lib/api/cart";
import { formatInr } from "@/lib/format";
import { useT } from "@/lib/i18n/LangProvider";
import type { PaymentStatus } from "./useCheckout";

/** The confirmation screen after an order is placed, including the Razorpay
 * states (opening / success / dismissed / failed) and the retry button. */
export function OrderPlacedPanel({
  order,
  paymentStatus,
  paymentError,
  onRetry,
}: {
  order: Order;
  paymentStatus: PaymentStatus;
  paymentError: string | null;
  onRetry: () => void;
}) {
  // F57 — wallet balance can fully cover an order, in which case
  // place_order already confirmed it and there's no gateway step left
  // (payment_status "paid") — that's not the "awaiting Razorpay" case
  // the rest of this block is written for. `cod_token_advance` needs
  // this exact same gateway UI as `prepaid_full` (see
  // handlePlaceOrder's own comment on why) — only the *messaging*
  // differs once payment succeeds, since a token-advance order still
  // has a COD remainder due on delivery.
  const t = useT();
  const isWalletCovered = order.wallet_amount_used >= order.total;
  const isTokenAdvance = order.payment_type === "cod_token_advance";
  const needsGatewayPayment =
    (order.payment_type === "prepaid_full" || isTokenAdvance) && !isWalletCovered;
  return (
    <div className="mx-auto flex max-w-md flex-col items-center gap-3 py-16 text-center">
      <h1 className="text-xl font-semibold text-ink">{t("co.order_placed")}</h1>
      <p className="text-sm text-ink-soft">
        {t("co.order_label")} <span className="font-mono text-ink">{order.id.slice(0, 8)}</span> — {formatInr(order.total)}
      </p>
      {order.wallet_amount_used > 0 && (
        <p className="text-sm text-good">{t("co.wallet_used", { amount: formatInr(order.wallet_amount_used) })}</p>
      )}

      {isWalletCovered && (
        <p className="rounded-md bg-good-soft px-4 py-3 text-sm text-good">
          {t("co.fully_wallet")}
        </p>
      )}
      {!needsGatewayPayment && !isWalletCovered && (
        <p className="text-sm text-ink">{t("co.pay_cod")}</p>
      )}

      {needsGatewayPayment && paymentStatus === "opening" && (
        <p className="text-sm text-ink-soft">{t("co.opening_payment")}</p>
      )}
      {needsGatewayPayment && paymentStatus === "success" && (
        <p className="rounded-md bg-good-soft px-4 py-3 text-sm text-good">
          {isTokenAdvance
            ? t("co.paid_advance")
            : t("co.paid_full")}
        </p>
      )}
      {needsGatewayPayment && (paymentStatus === "dismissed" || paymentStatus === "failed") && (
        <div className="flex flex-col items-center gap-2">
          <p className="rounded-md bg-warn-soft px-4 py-3 text-sm text-warn">
            {paymentStatus === "dismissed"
              ? t("co.payment_closed")
              : paymentError
                ? t("co.payment_failed_reason", { reason: paymentError })
                : t("co.payment_failed")}
          </p>
          <button
            type="button"
            onClick={() => onRetry()}
            className="rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink"
          >
            {t("co.retry_payment")}
          </button>
        </div>
      )}

      <Link href="/products" className="text-sm font-medium text-accent hover:underline">
        {t("cart.continue_shopping")}
      </Link>
    </div>
  );
}
