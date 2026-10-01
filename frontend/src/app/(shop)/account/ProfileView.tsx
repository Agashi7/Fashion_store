"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import type { Customer } from "@/lib/api/account";
import { useT } from "@/lib/i18n/LangProvider";
import { useCustomerStore } from "@/store/customer-store";

export function ProfileView({ initialCustomer }: { initialCustomer: Customer | null }) {
  const t = useT();
  // The store takes over once the client has fetched/updated; until then the
  // server-rendered profile is what shows.
  const storeCustomer = useCustomerStore((state) => state.customer);
  const customer = storeCustomer ?? initialCustomer;
  const isLoading = useCustomerStore((state) => state.isLoading);
  const error = useCustomerStore((state) => state.error);
  const fetchMe = useCustomerStore((state) => state.fetchMe);
  const saveProfile = useCustomerStore((state) => state.saveProfile);
  const toggleMarketingConsent = useCustomerStore((state) => state.toggleMarketingConsent);

  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    fetchMe();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Seeds the edit form from the fetched profile the first time it
  // arrives — a render-time adjustment (not useEffect+setState) keyed
  // off the customer's id, same pattern as PurchasePanel's reset.
  const [seededFor, setSeededFor] = useState<string | null>(null);
  if (customer && seededFor !== customer.id) {
    setSeededFor(customer.id);
    setName(customer.name ?? "");
    setEmail(customer.email ?? "");
  }

  if (!customer) {
    return <p className="text-sm text-ink-soft">{isLoading ? t("acct.profile_loading") : t("acct.profile_error")}</p>;
  }

  async function handleSave() {
    setSaved(false);
    const ok = await saveProfile({ name, email });
    if (ok) setSaved(true);
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-4 sm:grid-cols-2">
        <Link
          href="/account/orders"
          className="flex flex-col gap-1 rounded-lg border border-line bg-surface p-5 transition-colors hover:border-accent"
        >
          <span className="font-serif text-lg font-semibold text-ink">{t("acct.order_tracking")}</span>
          <span className="text-sm text-ink-soft">{t("acct.order_tracking_sub")}</span>
        </Link>
        <Link
          href="/account/addresses"
          className="flex flex-col gap-1 rounded-lg border border-line bg-surface p-5 transition-colors hover:border-accent"
        >
          <span className="font-serif text-lg font-semibold text-ink">{t("acct.delivery_addresses")}</span>
          <span className="text-sm text-ink-soft">{t("acct.delivery_addresses_sub")}</span>
        </Link>
      </div>

      <div className="flex max-w-md flex-col gap-5">
        <h1 className="font-serif text-xl font-semibold text-ink">{t("acct.profile_title")}</h1>

        <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
          <label className="flex flex-col gap-1.5 text-sm text-ink">
            {t("acct.profile_name")}
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="rounded-md border border-line bg-bg px-3 py-2 focus:border-accent focus:outline-none"
            />
          </label>
          <label className="flex flex-col gap-1.5 text-sm text-ink">
            {t("acct.profile_email")}
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="rounded-md border border-line bg-bg px-3 py-2 focus:border-accent focus:outline-none"
            />
          </label>
          {/* Phone is the real login credential (OTP-based auth — see
              lib/auth) and isn't editable here; there's no password
              anywhere in this app's customer auth for the design's
              password field to map onto. */}
          <div className="text-sm text-ink-soft">{t("acct.profile_phone", { phone: customer.phone })}</div>
          <button
            type="button"
            onClick={handleSave}
            disabled={isLoading}
            className="self-start rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink disabled:opacity-50"
          >
            {t("acct.save_changes")}
          </button>
          {saved && <span className="text-sm text-good">{t("acct.saved")}</span>}
          {error && <span className="text-sm text-danger">{error}</span>}
        </div>

        <label className="flex items-center gap-2 rounded-lg border border-line bg-surface p-4 text-sm text-ink">
          <input
            type="checkbox"
            checked={customer.marketing_consent}
            onChange={(e) => toggleMarketingConsent(e.target.checked)}
          />
          {t("acct.marketing_consent")}
        </label>
      </div>
    </div>
  );
}
