"use client";

import { formatInr } from "@/lib/format";
import { useT } from "@/lib/i18n/LangProvider";
import type { Checkout } from "./useCheckout";

/** Store-credit redemption (renders only when the quote shows a balance). */
export function WalletSection({ checkout }: { checkout: Checkout }) {
  const t = useT();
  const { walletInput, setWalletInput, quote, isQuoting, requoteWithCurrentAddress } = checkout;
  if (!quote || quote.wallet_balance <= 0) return null;
  return (
    <div className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-4">
      <h2 className="text-sm font-semibold text-ink">{t("co.wallet_balance")}</h2>
      <p className="text-xs text-ink-soft">
        {t("co.wallet_blurb", { amount: formatInr(quote.wallet_balance) })}
      </p>
      <div className="flex gap-2">
        <input
          type="number"
          min={0}
          max={quote.wallet_balance}
          value={walletInput}
          onChange={(e) => setWalletInput(e.target.value)}
          placeholder="0"
          aria-label={t("co.wallet_balance")}
          className="w-32 rounded-md border border-line bg-bg px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
        />
        <button
          type="button"
          onClick={requoteWithCurrentAddress}
          disabled={isQuoting}
          className="rounded-md border border-accent px-4 py-2 text-sm font-medium text-accent disabled:cursor-not-allowed disabled:opacity-40"
        >
          {t("common.apply")}
        </button>
      </div>
      {quote.wallet_amount_applied > 0 && (
        <p className="text-xs text-good">
          {t(quote.payable_total === 0 ? "co.wallet_redeemed_full" : "co.wallet_redeemed_partial", { amount: formatInr(quote.wallet_amount_applied) })}
        </p>
      )}
    </div>
  );
}
