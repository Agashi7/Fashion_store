"use client";

import { formatInr } from "@/lib/format";
import { useT } from "@/lib/i18n/LangProvider";
import type { Checkout } from "./useCheckout";

/** Line items, GST-itemised totals and the Place Order button. */
export function OrderSummaryPanel({ checkout }: { checkout: Checkout }) {
  const t = useT();
  const { loggedIn, guestPhone, quote, isPlacing, placeError, handlePlaceOrder, isUsingInlineAddress } = checkout;
  const items = checkout.cart?.items ?? [];
  return (
    <div className="flex w-full flex-col gap-3 rounded-lg border border-line bg-surface p-4 lg:w-80 lg:shrink-0">
      <h2 className="text-sm font-semibold text-ink">{t("co.order_summary")}</h2>

      <ul className="flex flex-col gap-2 border-b border-line pb-3 text-sm">
        {items.map((item) => (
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
            <span>{t("cart.subtotal")}</span>
            <span>{formatInr(quote.taxable_amount + quote.coupon_discount)}</span>
          </div>
          {quote.coupon_discount > 0 && (
            <div className="flex justify-between text-good">
              <span>{t("co.coupon_line", { code: quote.coupon_code ?? "" })}</span>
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
            <span>{t("co.shipping")}</span>
            <span>{quote.shipping_fee > 0 ? formatInr(quote.shipping_fee) : t("co.free")}</span>
          </div>
          {/* The order total and the wallet deduction only appear when wallet
              money is used; otherwise the final line below already is the
              total, and showing it twice read as a mistake. */}
          {quote.wallet_amount_applied > 0 && (
            <>
              <div className="flex justify-between font-medium text-ink">
                <span>{t("co.total")}</span>
                <span>{formatInr(quote.total)}</span>
              </div>
              <div className="flex justify-between text-good">
                <span>{t("co.wallet_redeemed")}</span>
                <span>−{formatInr(quote.wallet_amount_applied)}</span>
              </div>
            </>
          )}
          <div className="mt-1 flex justify-between border-t border-line pt-1 text-base font-semibold text-ink">
            <span>{quote.wallet_amount_applied > 0 ? t("co.payable_now") : t("co.total")}</span>
            <span>{formatInr(quote.payable_total)}</span>
          </div>
          {quote.standard_delivery_days !== null && (
            <p className="pt-1 text-xs text-ink-soft">{t("co.delivers_in", { days: quote.standard_delivery_days })}</p>
          )}
        </div>
      ) : (
        <p className="text-sm text-ink-soft">
          {isUsingInlineAddress ? t("co.summary_prompt_inline") : t("co.summary_prompt_saved")}
        </p>
      )}

      {placeError && <p className="text-sm text-danger">{placeError}</p>}

      <button
        type="button"
        onClick={handlePlaceOrder}
        disabled={!quote || !quote.serviceable || isPlacing || (!loggedIn && !guestPhone.trim())}
        className="w-full rounded-md bg-accent py-3 text-sm font-semibold text-accent-ink disabled:cursor-not-allowed disabled:opacity-50"
      >
        {isPlacing ? t("co.placing") : t("co.place_order")}
      </button>
    </div>
  );
}
