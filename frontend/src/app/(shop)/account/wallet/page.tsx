import type { WalletStatement } from "@/lib/api/wallet";
import { serverGet } from "@/lib/api/server";
import { formatInr } from "@/lib/format";

// Read-only — wallet credits/debits are staff-issued only (store-credit
// refunds, goodwill adjustments); there's no customer-facing top-up or
// spend action here, just the statement.
export default async function WalletPage() {
  const statement = await serverGet<WalletStatement>("customer", "/wallet", { returnTo: "/account/wallet" });

  return (
    <div className="flex max-w-2xl flex-col gap-5">
      <h1 className="font-serif text-xl font-semibold text-ink">Wallet</h1>
      {statement && (
        <>
          <div className="rounded-lg border border-line bg-surface p-4">
            <span className="text-xs font-medium text-ink-soft">Balance</span>
            <div className="text-2xl font-semibold text-ink">{formatInr(statement.balance)}</div>
          </div>

          <div className="flex flex-col gap-2">
            <h2 className="text-sm font-medium text-ink">Transaction history</h2>
            {statement.entries.length === 0 ? (
              <p className="text-sm text-ink-soft">No wallet activity yet.</p>
            ) : (
              <ul className="flex flex-col gap-2">
                {statement.entries.map((entry) => (
                  <li key={entry.id} className="flex items-center justify-between rounded-lg border border-line bg-surface p-3 text-sm">
                    <div className="flex flex-col gap-0.5">
                      <span className="text-ink">{entry.reason}</span>
                      <span className="text-xs text-ink-soft">{new Date(entry.created_at).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" })}</span>
                    </div>
                    <span className={`font-semibold ${entry.type === "credit" ? "text-good" : "text-danger"}`}>
                      {entry.type === "credit" ? "+" : "−"}
                      {formatInr(entry.amount)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            {statement.total_entries > statement.entries.length && (
              <p className="text-xs text-ink-soft">
                Showing your {statement.entries.length} most recent of {statement.total_entries} transactions.
              </p>
            )}
          </div>
        </>
      )}
    </div>
  );
}
