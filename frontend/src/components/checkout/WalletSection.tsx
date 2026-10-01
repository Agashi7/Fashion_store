"use client";

import { formatInr } from "@/lib/format";
import type { Checkout } from "./useCheckout";

/** Store-credit redemption (renders only when the quote shows a balance). */
export function WalletSection({ checkout }: { checkout: Checkout }) {
  const { walletInput, setWalletInput, quote, isQuoting, requoteWithCurrentAddress } = checkout;
  if (!quote || quote.wallet_balance <= 0) return null;
  return (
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
  );
}
