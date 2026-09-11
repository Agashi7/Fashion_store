"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { listCustomers } from "@/lib/api/admin-customers";
import type { CustomerListItem } from "@/lib/api/admin-customers";
import { errorMessage } from "@/lib/api/error-message";
import { formatInr } from "@/lib/format";

export default function CustomersPage() {
  const [search, setSearch] = useState("");
  const [customers, setCustomers] = useState<CustomerListItem[] | null>(null);
  const [total, setTotal] = useState(0);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listCustomers({ search: search || undefined, limit: 50 })
      .then(({ items, total }) => {
        setCustomers(items);
        setTotal(total);
      })
      .catch((err) => setError(errorMessage(err)));
  }, [search]);

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-lg font-semibold text-ink">Customers</h1>

      <input
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        placeholder="Search by name, phone, or email…"
        className="max-w-sm rounded-md border border-line bg-surface px-3 py-2 text-sm"
      />

      {error && <p className="text-sm text-danger">{error}</p>}
      {customers === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {customers?.length === 0 && <p className="text-sm text-ink-soft">No customers match this search.</p>}
      {customers && customers.length > 0 && <p className="text-xs text-ink-soft">{total} total</p>}

      <ul className="flex flex-col gap-2">
        {customers?.map((customer) => (
          <li key={customer.id}>
            <Link
              href={`/admin/customers/${customer.id}`}
              className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-surface p-4 text-sm hover:border-accent"
            >
              <div className="flex flex-col gap-0.5">
                <span className="text-ink">{customer.name ?? customer.phone}</span>
                <span className="text-xs text-ink-soft">
                  {customer.phone}
                  {customer.email ? ` · ${customer.email}` : ""}
                  {customer.is_guest ? " · guest" : ""}
                </span>
              </div>
              <span className="text-xs text-ink-soft">{customer.order_count} order{customer.order_count === 1 ? "" : "s"}</span>
              <span className="text-xs text-ink-soft">Wallet {formatInr(customer.wallet_balance)}</span>
              <span className="font-semibold text-ink">{formatInr(customer.lifetime_value)}</span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
