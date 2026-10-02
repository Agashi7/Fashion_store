"use client";

import { useEffect, useState } from "react";
import { cancelOrder, getOrder, requestReturn } from "@/lib/api/orders";
import type { Order, ReturnReason } from "@/lib/api/orders";
import { errorMessage } from "@/lib/api/error-message";
import { formatDateTime, formatInr } from "@/lib/format";
import { LOCALE } from "@/lib/i18n/lang";
import { useLang, useT } from "@/lib/i18n/LangProvider";
import { ORDER_STATUS_KEY } from "@/lib/i18n/order-status";
import type { MessageKey } from "@/lib/i18n/translate";

// Client-side guess at what's still cancellable — the real cutoff is
// server-configured (store_settings.cancellation_cutoff_status) and not
// exposed to the storefront, so this only decides whether to SHOW the
// button; the backend's own rejection is what actually enforces it, and
// its error message is what the shopper sees if this guess is wrong.
const CANCELLABLE_STATUSES = new Set(["placed", "confirmed", "packed"]);

const RETURN_REASONS: { value: ReturnReason; label: MessageKey }[] = [
  { value: "size_fit", label: "acct.reason_size_fit" },
  { value: "damaged", label: "acct.reason_damaged" },
  { value: "wrong_item", label: "acct.reason_wrong_item" },
  { value: "quality_issue", label: "acct.reason_quality" },
  { value: "changed_mind", label: "acct.reason_changed_mind" },
  { value: "other", label: "acct.reason_other" },
];

export function OrderDetailView({ id, initialOrder }: { id: string; initialOrder: Order | null }) {
  const t = useT();
  const lang = useLang();
  const [order, setOrder] = useState<Order | null>(initialOrder);
  const [error, setError] = useState<string | null>(null);
  const [isCancelling, setIsCancelling] = useState(false);
  const [returnFormFor, setReturnFormFor] = useState<string | null>(null);

  // Direct .then()/.catch() chain rather than a locally-declared async
  // function called from the effect — see the wishlist page for why
  // (react-hooks/set-state-in-effect). handleCancel below sets `order`
  // straight from cancelOrder's response, so there's no separate reload
  // to share with it.
  useEffect(() => {
    if (initialOrder !== null) return; // server-rendered: already here
    getOrder(id)
      .then(setOrder)
      .catch((err) => setError(errorMessage(err, t("acct.err_load_order"))));
  }, [id, initialOrder, t]);

  async function handleCancel() {
    setIsCancelling(true);
    setError(null);
    try {
      const updated = await cancelOrder(id);
      setOrder(updated);
    } catch (err) {
      setError(errorMessage(err, t("acct.err_cancel_order")));
    } finally {
      setIsCancelling(false);
    }
  }

  if (!order) {
    return <p className="text-sm text-ink-soft">{error ?? t("common.loading")}</p>;
  }

  const locale = LOCALE[lang];
  const address = order.shipping_address;
  const paymentKey: MessageKey | null =
    order.payment_type === "cod"
      ? "acct.pay_cod"
      : order.payment_type === "prepaid_full"
        ? "acct.pay_online"
        : order.payment_type === "cod_token_advance"
          ? "acct.pay_cod_advance"
          : null;

  return (
    <div className="flex max-w-2xl flex-col gap-5">
      <div className="flex items-start justify-between gap-3">
        <div className="flex flex-col gap-0.5">
          <h1 className="text-lg font-semibold text-ink">
            {t("co.order_label")} <span className="font-mono">{order.id.slice(0, 8)}</span>
          </h1>
          <span className="text-xs text-ink-soft">{t("acct.placed_on", { date: formatDateTime(order.created_at, locale) })}</span>
        </div>
        <span className="rounded-full border border-line px-2.5 py-1 text-xs text-ink-soft">
          {ORDER_STATUS_KEY[order.status] ? t(ORDER_STATUS_KEY[order.status]) : order.status}
        </span>
      </div>

      <ul className="flex flex-col gap-3">
        {order.items.map((item) => (
          <li key={item.id} className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-4 text-sm sm:flex-row sm:items-center sm:justify-between">
            <div className="flex flex-col gap-0.5">
              <span className="text-ink">{item.product_name}</span>
              <span className="text-xs text-ink-soft">
                {item.size} / {item.color} · {t("acct.qty", { count: item.quantity })}
              </span>
            </div>
            <div className="flex items-center gap-3">
              <span className="font-semibold text-ink">{formatInr(item.line_total)}</span>
              {order.status === "delivered" && (
                <button
                  type="button"
                  onClick={() => setReturnFormFor(returnFormFor === item.id ? null : item.id)}
                  className="text-xs text-accent underline"
                >
                  {t("acct.return_exchange")}
                </button>
              )}
            </div>
            {returnFormFor === item.id && (
              <ReturnRequestForm
                orderId={order.id}
                orderItemId={item.id}
                onDone={() => setReturnFormFor(null)}
              />
            )}
          </li>
        ))}
      </ul>

      <div className="flex flex-col gap-1 rounded-lg border border-line bg-surface p-4 text-sm">
        <div className="flex justify-between text-ink-soft">
          <span>{t("cart.subtotal")}</span>
          <span>{formatInr(order.subtotal)}</span>
        </div>
        {order.discount > 0 && (
          <div className="flex justify-between text-good">
            <span>{order.coupon_code ? t("acct.discount_coupon", { code: order.coupon_code }) : t("acct.discount")}</span>
            <span>−{formatInr(order.discount)}</span>
          </div>
        )}
        {(order.tax_type === "inter_state"
          ? [["IGST", order.igst_amount]]
          : [["CGST", order.cgst_amount], ["SGST", order.sgst_amount]]
        ).map(([label, amount]) => (
          <div key={label as string} className="flex justify-between text-ink-soft">
            <span>{label}</span>
            <span>{formatInr(amount as number)}</span>
          </div>
        ))}
        <div className="mt-1 flex justify-between border-t border-line pt-1 text-base font-semibold text-ink">
          <span>{t("co.total")}</span>
          <span>{formatInr(order.total)}</span>
        </div>
        {order.wallet_amount_used > 0 && (
          <div className="flex justify-between text-xs text-ink-soft">
            <span>{t("acct.paid_from_wallet")}</span>
            <span>−{formatInr(order.wallet_amount_used)}</span>
          </div>
        )}
        {paymentKey && (
          <div className="mt-1 flex justify-between text-xs text-ink-soft">
            <span>{t("acct.payment")}</span>
            <span>{t(paymentKey)}</span>
          </div>
        )}
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="rounded-lg border border-line bg-surface p-4 text-sm">
          <h2 className="mb-1.5 font-medium text-ink">{t("co.delivery_address")}</h2>
          <p className="text-ink-soft">
            {address.line1}
            {address.line2 ? `, ${address.line2}` : ""}
            {address.landmark ? ` (${address.landmark})` : ""}, {address.city}, {address.state} — {address.pincode}
          </p>
        </div>
        <div className="rounded-lg border border-line bg-surface p-4 text-sm">
          <h2 className="mb-1.5 font-medium text-ink">{t("acct.tracking")}</h2>
          {order.courier_partner ? (
            <div className="flex flex-col gap-0.5 text-ink-soft">
              <span className="text-ink">{order.courier_partner}</span>
              {(order.tracking_number || order.awb_number) && (
                <span>
                  {t("acct.tracking_number")}:{" "}
                  <span className="select-all font-mono text-ink">{order.tracking_number || order.awb_number}</span>
                </span>
              )}
            </div>
          ) : (
            <p className="text-ink-soft">{t("acct.tracking_pending")}</p>
          )}
        </div>
      </div>

      <div className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-4 text-sm">
        <h2 className="font-medium text-ink">{t("acct.status_history")}</h2>
        <ul className="flex flex-col gap-1 text-ink-soft">
          {order.status_history.map((log, i) => (
            <li key={i} className="flex justify-between gap-3">
              <span>{ORDER_STATUS_KEY[log.status] ? t(ORDER_STATUS_KEY[log.status]) : log.status}</span>
              <span className="shrink-0">{formatDateTime(log.changed_at, locale)}</span>
            </li>
          ))}
        </ul>
      </div>

      {CANCELLABLE_STATUSES.has(order.status) && (
        <button
          type="button"
          onClick={handleCancel}
          disabled={isCancelling}
          className="self-start rounded-md border border-danger px-4 py-2 text-sm font-medium text-danger disabled:opacity-50"
        >
          {isCancelling ? t("acct.cancelling") : t("acct.cancel_order")}
        </button>
      )}

      {error && <p className="text-sm text-danger">{error}</p>}
    </div>
  );
}

function ReturnRequestForm({ orderId, orderItemId, onDone }: { orderId: string; orderItemId: string; onDone: () => void }) {
  const t = useT();
  const [reason, setReason] = useState<ReturnReason>("size_fit");
  const [photo, setPhoto] = useState<File | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  async function handleSubmit() {
    setIsSubmitting(true);
    setError(null);
    try {
      await requestReturn({ orderId, orderItemId, reason, photo });
      setDone(true);
    } catch (err) {
      setError(errorMessage(err, t("acct.err_return")));
    } finally {
      setIsSubmitting(false);
    }
  }

  if (done) {
    return <p className="w-full text-sm text-good">{t("acct.return_submitted")}</p>;
  }

  return (
    <div className="flex w-full flex-col gap-2 border-t border-line pt-3">
      <select aria-label={t("acct.return_reason")} value={reason} onChange={(e) => setReason(e.target.value as ReturnReason)} className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm">
        {RETURN_REASONS.map((r) => (
          <option key={r.value} value={r.value}>
            {t(r.label)}
          </option>
        ))}
      </select>
      <input type="file" aria-label={t("acct.return_photo")} accept="image/*" onChange={(e) => setPhoto(e.target.files?.[0] ?? null)} className="text-xs text-ink-soft" />
      <div className="flex gap-2">
        <button type="button" onClick={handleSubmit} disabled={isSubmitting} className="rounded-md bg-accent px-3 py-1.5 text-xs font-semibold text-accent-ink disabled:opacity-50">
          {isSubmitting ? t("acct.submitting") : t("acct.submit_request")}
        </button>
        <button type="button" onClick={onDone} className="rounded-md border border-line px-3 py-1.5 text-xs text-ink-soft">
          {t("login.cancel")}
        </button>
      </div>
      {error && <p className="text-xs text-danger">{error}</p>}
    </div>
  );
}
