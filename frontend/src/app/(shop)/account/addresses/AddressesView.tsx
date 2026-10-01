"use client";

import { useEffect, useState } from "react";
import * as accountApi from "@/lib/api/account";
import type { Address, AddressInput } from "@/lib/api/account";
import { errorMessage } from "@/lib/api/error-message";

const EMPTY: AddressInput = { label: "Home", line1: "", line2: "", landmark: "", city: "", state: "Tamil Nadu", pincode: "", is_default: false };

export function AddressesView({ initialAddresses }: { initialAddresses: Address[] | null }) {
  const [addresses, setAddresses] = useState<Address[] | null>(initialAddresses);
  const [error, setError] = useState<string | null>(null);
  const [isAdding, setIsAdding] = useState(false);
  const [form, setForm] = useState<AddressInput>(EMPTY);
  const [isSaving, setIsSaving] = useState(false);

  async function load() {
    try {
      setAddresses(await accountApi.listAddresses());
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  // Direct .then()/.catch() chain, not a call to `load()` — see the
  // wishlist page for why (react-hooks/set-state-in-effect flags calling
  // a locally-declared async function from an effect). `load()` stays
  // for reuse from the handlers below.
  useEffect(() => {
    if (initialAddresses !== null) return; // server-rendered: already here
    accountApi
      .listAddresses()
      .then(setAddresses)
      .catch((err) => setError(errorMessage(err)));
  }, [initialAddresses]);

  async function handleAdd() {
    setIsSaving(true);
    setError(null);
    try {
      await accountApi.createAddress(form);
      setForm(EMPTY);
      setIsAdding(false);
      await load();
    } catch (err) {
      setError(errorMessage(err, "Could not save this address."));
    } finally {
      setIsSaving(false);
    }
  }

  async function handleDelete(id: string) {
    setError(null);
    try {
      await accountApi.deleteAddress(id);
      await load();
    } catch (err) {
      setError(errorMessage(err, "Could not delete this address."));
    }
  }

  async function handleSetDefault(id: string) {
    setError(null);
    try {
      await accountApi.updateAddress(id, { is_default: true });
      await load();
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  return (
    <div className="flex max-w-lg flex-col gap-5">
      <h1 className="font-serif text-xl font-semibold text-ink">Addresses</h1>

      {addresses === null ? (
        <p className="text-sm text-ink-soft">Loading…</p>
      ) : addresses.length === 0 ? (
        <p className="text-sm text-ink-soft">No saved addresses yet.</p>
      ) : (
        <ul className="flex flex-col gap-3">
          {addresses.map((addr) => (
            <li key={addr.id} className="flex flex-col gap-1 rounded-lg border border-line bg-surface p-4 text-sm">
              <div className="flex items-center justify-between">
                <span className="font-medium text-ink">{addr.label}</span>
                {addr.is_default && <span className="rounded bg-good-soft px-2 py-0.5 text-xs text-good">Default</span>}
              </div>
              <span className="text-ink-soft">
                {addr.line1}
                {addr.line2 ? `, ${addr.line2}` : ""}
                {addr.landmark ? ` (near ${addr.landmark})` : ""}, {addr.city}, {addr.state} — {addr.pincode}
              </span>
              <div className="flex gap-3 pt-1 text-xs">
                {!addr.is_default && (
                  <button type="button" onClick={() => handleSetDefault(addr.id)} className="text-accent underline">
                    Set as default
                  </button>
                )}
                <button type="button" onClick={() => handleDelete(addr.id)} className="text-danger underline">
                  Delete
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}

      {isAdding ? (
        <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
          <input value={form.label} onChange={(e) => setForm({ ...form, label: e.target.value })} placeholder="Label (e.g. Home, Work)" className="rounded-md border border-line bg-bg px-3 py-2 text-sm focus:border-accent focus:outline-none" />
          <input value={form.line1} onChange={(e) => setForm({ ...form, line1: e.target.value })} placeholder="Address line 1" className="rounded-md border border-line bg-bg px-3 py-2 text-sm focus:border-accent focus:outline-none" />
          <input value={form.line2 ?? ""} onChange={(e) => setForm({ ...form, line2: e.target.value })} placeholder="Address line 2 (optional)" className="rounded-md border border-line bg-bg px-3 py-2 text-sm focus:border-accent focus:outline-none" />
          <input value={form.landmark ?? ""} onChange={(e) => setForm({ ...form, landmark: e.target.value })} placeholder="Landmark" className="rounded-md border border-line bg-bg px-3 py-2 text-sm focus:border-accent focus:outline-none" />
          <div className="flex gap-3">
            <input value={form.city} onChange={(e) => setForm({ ...form, city: e.target.value })} placeholder="City" className="flex-1 rounded-md border border-line bg-bg px-3 py-2 text-sm focus:border-accent focus:outline-none" />
            <input value={form.state} onChange={(e) => setForm({ ...form, state: e.target.value })} placeholder="State" className="flex-1 rounded-md border border-line bg-bg px-3 py-2 text-sm focus:border-accent focus:outline-none" />
          </div>
          <input
            value={form.pincode}
            onChange={(e) => setForm({ ...form, pincode: e.target.value.replace(/\D/g, "").slice(0, 6) })}
            placeholder="Pincode"
            className="w-32 rounded-md border border-line bg-bg px-3 py-2 text-sm focus:border-accent focus:outline-none"
          />
          <label className="flex items-center gap-2 text-sm text-ink">
            <input type="checkbox" checked={form.is_default} onChange={(e) => setForm({ ...form, is_default: e.target.checked })} />
            Set as default
          </label>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={handleAdd}
              disabled={isSaving || !form.line1 || !form.city || form.pincode.length !== 6}
              className="rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink disabled:opacity-50"
            >
              {isSaving ? "Saving…" : "Save address"}
            </button>
            <button type="button" onClick={() => setIsAdding(false)} className="rounded-md border border-line px-4 py-2 text-sm text-ink-soft">
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <button type="button" onClick={() => setIsAdding(true)} className="self-start rounded-md border border-accent px-4 py-2 text-sm font-medium text-accent">
          + Add a new address
        </button>
      )}

      {error && <p className="text-sm text-danger">{error}</p>}
    </div>
  );
}
