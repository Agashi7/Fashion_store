"use client";

import { useEffect, useState } from "react";
import { useCustomerStore } from "@/store/customer-store";

export default function ProfilePage() {
  const customer = useCustomerStore((state) => state.customer);
  const isLoading = useCustomerStore((state) => state.isLoading);
  const error = useCustomerStore((state) => state.error);
  const fetchMe = useCustomerStore((state) => state.fetchMe);
  const saveProfile = useCustomerStore((state) => state.saveProfile);
  const toggleMarketingConsent = useCustomerStore((state) => state.toggleMarketingConsent);
  const logout = useCustomerStore((state) => state.logout);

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
    return <p className="text-sm text-ink-soft">{isLoading ? "Loading your profile…" : "Could not load your profile."}</p>;
  }

  async function handleSave() {
    setSaved(false);
    const ok = await saveProfile({ name, email });
    if (ok) setSaved(true);
  }

  return (
    <div className="flex max-w-md flex-col gap-5">
      <h1 className="text-lg font-semibold text-ink">Profile</h1>

      <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
        <label className="flex flex-col gap-1.5 text-sm text-ink">
          Name
          <input value={name} onChange={(e) => setName(e.target.value)} className="rounded-md border border-line bg-bg px-3 py-2 focus:border-accent focus:outline-none" />
        </label>
        <label className="flex flex-col gap-1.5 text-sm text-ink">
          Email
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} className="rounded-md border border-line bg-bg px-3 py-2 focus:border-accent focus:outline-none" />
        </label>
        <div className="text-sm text-ink-soft">Phone: {customer.phone} (not editable)</div>
        <button
          type="button"
          onClick={handleSave}
          disabled={isLoading}
          className="self-start rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink disabled:opacity-50"
        >
          Save changes
        </button>
        {saved && <span className="text-sm text-good">Saved.</span>}
        {error && <span className="text-sm text-danger">{error}</span>}
      </div>

      <label className="flex items-center gap-2 rounded-lg border border-line bg-surface p-4 text-sm text-ink">
        <input
          type="checkbox"
          checked={customer.marketing_consent}
          onChange={(e) => toggleMarketingConsent(e.target.checked)}
        />
        Send me WhatsApp updates about sales and new arrivals
      </label>

      <button type="button" onClick={logout} className="self-start text-sm text-ink-soft underline">
        Sign out
      </button>
    </div>
  );
}
