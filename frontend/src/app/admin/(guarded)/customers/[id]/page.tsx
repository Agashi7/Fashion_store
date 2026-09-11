"use client";

import Link from "next/link";
import { use, useEffect, useState } from "react";
import { adjustWallet, getCustomer, getCustomerWallet } from "@/lib/api/admin-customers";
import type { CustomerDetail, WalletAdjustInput, WalletStatement } from "@/lib/api/admin-customers";
import { errorMessage } from "@/lib/api/error-message";
import { formatInr } from "@/lib/format";
import { useStaffStore } from "@/store/staff-store";

const STATUS_LABEL: Record<string, string> = {
  placed: "Placed", confirmed: "Confirmed", packed: "Packed", shipped: "Shipped",
  out_for_delivery: "Out for delivery", delivered: "Delivered", cancelled: "Cancelled", returned: "Returned",
};

export default function CustomerDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const staff = useStaffStore((state) => state.staff);
  const [customer, setCustomer] = useState<CustomerDetail | null>(null);
  const [wallet, setWallet] = useState<WalletStatement | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function reloadWallet() {
    setWallet(await getCustomerWallet(id));
  }

  useEffect(() => {
    getCustomer(id)
      .then(setCustomer)
      .catch((err) => setError(errorMessage(err, "Could not load this customer.")));
    getCustomerWallet(id)
      .then(setWallet)
      .catch(() => {});
  }, [id]);

  if (error) return <p className="text-sm text-danger">{error}</p>;
  if (!customer) return <p className="text-sm text-ink-soft">Loading…</p>;

  return (
    <div className="flex max-w-2xl flex-col gap-5">
      <div className="flex items-center justify-between">
        <h1 className="text-lg font-semibold text-ink">{customer.name ?? customer.phone}</h1>
        <div className="flex gap-2 text-xs">
          {customer.is_guest && <span className="rounded-full border border-line px-2 py-1 text-ink-soft">Guest</span>}
          {customer.is_verified && <span className="rounded-full bg-good-soft px-2 py-1 text-good">Verified</span>}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="rounded-lg border border-line bg-surface p-4 text-sm">
          <h2 className="mb-2 font-medium text-ink">Contact</h2>
          <p className="text-ink-soft">{customer.phone}</p>
          {customer.email && <p className="text-ink-soft">{customer.email}</p>}
          <p className="mt-1 text-xs text-ink-soft">
            Joined {new Date(customer.created_at).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}
          </p>
        </div>
        <div className="rounded-lg border border-line bg-surface p-4 text-sm">
          <h2 className="mb-2 font-medium text-ink">Lifetime</h2>
          <p className="text-ink-soft">{customer.order_count} order{customer.order_count === 1 ? "" : "s"}</p>
          <p className="text-ink-soft">{formatInr(customer.lifetime_value)} lifetime value</p>
        </div>
      </div>

      <div className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-4">
        <h2 className="text-sm font-medium text-ink">Orders</h2>
        {customer.orders.length === 0 ? (
          <p className="text-sm text-ink-soft">No orders yet.</p>
        ) : (
          <ul className="flex flex-col gap-1">
            {customer.orders.map((order) => (
              <li key={order.id}>
                <Link href={`/admin/orders/${order.id}`} className="flex items-center justify-between rounded-md px-2 py-1.5 text-sm hover:bg-bg">
                  <span className="font-mono text-ink">{order.id.slice(0, 8)}</span>
                  <span className="text-xs text-ink-soft">{new Date(order.created_at).toLocaleDateString("en-IN")}</span>
                  <span className="rounded-full border border-line px-2 py-0.5 text-xs text-ink-soft">{STATUS_LABEL[order.status] ?? order.status}</span>
                  <span className="font-semibold text-ink">{formatInr(order.total)}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>

      <WalletSection customerId={id} wallet={wallet} canAdjust={staff?.role === "owner"} onAdjusted={reloadWallet} />
    </div>
  );
}

function WalletSection({
  customerId,
  wallet,
  canAdjust,
  onAdjusted,
}: {
  customerId: string;
  wallet: WalletStatement | null;
  canAdjust: boolean;
  onAdjusted: () => Promise<void>;
}) {
  const [form, setForm] = useState<WalletAdjustInput>({ type: "credit", amount: 0, reason: "" });
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleAdjust() {
    setIsSaving(true);
    setError(null);
    try {
      await adjustWallet(customerId, form);
      await onAdjusted();
      setForm({ type: "credit", amount: 0, reason: "" });
    } catch (err) {
      setError(errorMessage(err, "Could not apply this wallet adjustment."));
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-medium text-ink">Wallet</h2>
        <span className="text-lg font-semibold text-ink">{wallet ? formatInr(wallet.balance) : "…"}</span>
      </div>

      {wallet && wallet.entries.length > 0 && (
        <ul className="flex flex-col gap-1 text-sm">
          {wallet.entries.map((entry) => (
            <li key={entry.id} className="flex items-center justify-between">
              <span className="text-ink-soft">{entry.reason}</span>
              <span className={entry.type === "credit" ? "text-good" : "text-danger"}>
                {entry.type === "credit" ? "+" : "−"}
                {formatInr(entry.amount)}
              </span>
            </li>
          ))}
        </ul>
      )}

      {/* Adjusting is owner-only on the backend (require_owner) — a
          staff member (require_any_staff can only *view* the wallet
          above) never sees this form, rather than seeing it and hitting
          a 403 on submit. */}
      {canAdjust && (
        <div className="flex flex-wrap items-center gap-2 border-t border-line pt-3">
          <select value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value as "credit" | "debit" })} className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm">
            <option value="credit">Credit</option>
            <option value="debit">Debit</option>
          </select>
          <input
            type="number"
            value={form.amount || ""}
            onChange={(e) => setForm({ ...form, amount: Number(e.target.value) })}
            placeholder="Amount"
            className="w-28 rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
          />
          <input
            value={form.reason}
            onChange={(e) => setForm({ ...form, reason: e.target.value })}
            placeholder="Reason"
            className="flex-1 min-w-[140px] rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
          />
          <button
            type="button"
            onClick={handleAdjust}
            disabled={isSaving || form.amount <= 0 || !form.reason}
            className="rounded-md bg-accent px-3 py-1.5 text-sm font-semibold text-accent-ink disabled:opacity-50"
          >
            {isSaving ? "Applying…" : "Apply"}
          </button>
        </div>
      )}
      {error && <p className="text-xs text-danger">{error}</p>}
    </div>
  );
}
