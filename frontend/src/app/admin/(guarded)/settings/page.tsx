"use client";

import { useEffect, useState } from "react";
import {
  createServiceablePincode,
  getStoreSettings,
  listServiceablePincodes,
  updateBankDetails,
  updateServiceablePincode,
  updateStoreSettings,
} from "@/lib/api/admin-settings";
import type { BankDetailsInput, ServiceablePincode, StoreSettings } from "@/lib/api/admin-settings";
import { errorMessage } from "@/lib/api/error-message";

const EMPTY_BANK: BankDetailsInput = { account_holder_name: "", account_number: "", ifsc_code: "", bank_name: "" };
const EMPTY_PINCODE = { pincode: "", area_name: "", is_active: true, cod_enabled: true, cod_max_order_value_override: null as number | null, standard_delivery_days: 3 };

// Owner-only on the backend (require_owner) throughout — store-wide
// business/tax/COD/return-policy configuration and payout bank details,
// not day-to-day fulfillment work.
export default function StoreSettingsPage() {
  const [settings, setSettings] = useState<StoreSettings | null>(null);
  const [form, setForm] = useState<StoreSettings | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    getStoreSettings()
      .then((s) => {
        setSettings(s);
        setForm(s);
      })
      .catch((err) => setError(errorMessage(err, "Could not load store settings — you may not have permission.")));
  }, []);

  async function handleSave() {
    if (!form) return;
    setIsSaving(true);
    setError(null);
    setSaved(false);
    try {
      const updated = await updateStoreSettings({
        business_name: form.business_name,
        gst_number: form.gst_number,
        home_state: form.home_state,
        store_address: form.store_address,
        cancellation_cutoff_status: form.cancellation_cutoff_status,
        cod_max_order_value: form.cod_max_order_value,
        cod_token_advance_enabled: form.cod_token_advance_enabled,
        cod_token_advance_amount: form.cod_token_advance_amount,
        reviews_auto_publish: form.reviews_auto_publish,
        return_window_days: form.return_window_days,
        default_tax_rate_percent: form.default_tax_rate_percent,
      });
      setSettings(updated);
      setForm(updated);
      setSaved(true);
    } catch (err) {
      setError(errorMessage(err, "Could not save store settings."));
    } finally {
      setIsSaving(false);
    }
  }

  if (error && !settings) return <p className="text-sm text-danger">{error}</p>;
  if (!form) return <p className="text-sm text-ink-soft">Loading…</p>;

  return (
    <div className="flex max-w-2xl flex-col gap-8">
      <div className="flex flex-col gap-4">
        <h1 className="text-lg font-semibold text-ink">Store settings</h1>

        <div className="grid grid-cols-2 gap-3">
          <label className="flex flex-col gap-1.5 text-sm text-ink">
            Business name
            <input value={form.business_name} onChange={(e) => setForm({ ...form, business_name: e.target.value })} className="rounded-md border border-line bg-surface px-3 py-2" />
          </label>
          <label className="flex flex-col gap-1.5 text-sm text-ink">
            GST number
            <input value={form.gst_number ?? ""} onChange={(e) => setForm({ ...form, gst_number: e.target.value || null })} className="rounded-md border border-line bg-surface px-3 py-2" />
          </label>
          <label className="flex flex-col gap-1.5 text-sm text-ink">
            Home state
            <input value={form.home_state} onChange={(e) => setForm({ ...form, home_state: e.target.value })} className="rounded-md border border-line bg-surface px-3 py-2" />
          </label>
          {/* F19 — the storefront Contact page's address text and the
              query for its real Google Maps embed both read this. */}
          <label className="col-span-2 flex flex-col gap-1.5 text-sm text-ink">
            Store address (shown on the Contact page + its map)
            <input
              value={form.store_address ?? ""}
              onChange={(e) => setForm({ ...form, store_address: e.target.value || null })}
              placeholder="e.g. 12 Weavers Street, Kovilpatti, Tamil Nadu 628501"
              className="rounded-md border border-line bg-surface px-3 py-2"
            />
          </label>
          <label className="flex flex-col gap-1.5 text-sm text-ink">
            Default GST rate (%)
            <input type="number" min={0} step={0.5} value={form.default_tax_rate_percent} onChange={(e) => setForm({ ...form, default_tax_rate_percent: Number(e.target.value) })} className="rounded-md border border-line bg-surface px-3 py-2" />
          </label>
          <label className="flex flex-col gap-1.5 text-sm text-ink">
            Self-service cancellation cutoff status
            <input value={form.cancellation_cutoff_status} onChange={(e) => setForm({ ...form, cancellation_cutoff_status: e.target.value })} className="rounded-md border border-line bg-surface px-3 py-2" />
          </label>
          <label className="flex flex-col gap-1.5 text-sm text-ink">
            Return window (days)
            <input type="number" min={0} value={form.return_window_days} onChange={(e) => setForm({ ...form, return_window_days: Number(e.target.value) })} className="rounded-md border border-line bg-surface px-3 py-2" />
          </label>
          <label className="flex flex-col gap-1.5 text-sm text-ink">
            COD max order value (blank = no cap)
            <input
              type="number"
              min={0}
              value={form.cod_max_order_value ?? ""}
              onChange={(e) => setForm({ ...form, cod_max_order_value: e.target.value ? Number(e.target.value) : null })}
              className="rounded-md border border-line bg-surface px-3 py-2"
            />
          </label>
          <label className="flex flex-col gap-1.5 text-sm text-ink">
            COD token advance amount
            <input type="number" min={0} value={form.cod_token_advance_amount} onChange={(e) => setForm({ ...form, cod_token_advance_amount: Number(e.target.value) })} className="rounded-md border border-line bg-surface px-3 py-2" />
          </label>
        </div>

        <label className="flex items-center gap-2 text-sm text-ink">
          <input type="checkbox" checked={form.cod_token_advance_enabled} onChange={(e) => setForm({ ...form, cod_token_advance_enabled: e.target.checked })} />
          Require a token advance for COD orders
        </label>
        <label className="flex items-center gap-2 text-sm text-ink">
          <input type="checkbox" checked={form.reviews_auto_publish} onChange={(e) => setForm({ ...form, reviews_auto_publish: e.target.checked })} />
          Auto-publish reviews (skip the moderation queue)
        </label>

        <div className="flex items-center gap-3">
          <button type="button" onClick={handleSave} disabled={isSaving} className="self-start rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink disabled:opacity-50">
            {isSaving ? "Saving…" : "Save settings"}
          </button>
          {saved && !error && <span className="text-sm text-good">Saved.</span>}
        </div>
        {error && <p className="text-sm text-danger">{error}</p>}
      </div>

      <BankDetailsForm
        currentMasked={form.bank_details ?? null}
        onSaved={(updated) => {
          setSettings(updated);
          setForm(updated);
        }}
      />
      <PincodesSection />
    </div>
  );
}

function BankDetailsForm({
  currentMasked,
  onSaved,
}: {
  currentMasked: StoreSettings["bank_details"];
  onSaved: (updated: StoreSettings) => void;
}) {
  const [form, setForm] = useState<BankDetailsInput>(EMPTY_BANK);
  const [isSaving, setIsSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSave() {
    setIsSaving(true);
    setError(null);
    setSaved(false);
    try {
      const updated = await updateBankDetails(form);
      setForm(EMPTY_BANK);
      onSaved(updated);
      setSaved(true);
    } catch (err) {
      setError(errorMessage(err, "Could not save bank details."));
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
      <h2 className="text-sm font-semibold text-ink">Payout bank details</h2>
      <p className="text-xs text-ink-soft">
        {currentMasked
          ? `Currently on file: ${currentMasked.bank_name} · ${currentMasked.account_number_masked} · ${currentMasked.ifsc_code} — stored encrypted, never shown in full. Fill in the form below to replace it.`
          : "No bank details on file yet."}
      </p>
      <div className="grid grid-cols-2 gap-3">
        <input value={form.account_holder_name} onChange={(e) => setForm({ ...form, account_holder_name: e.target.value })} placeholder="Account holder name" className="rounded-md border border-line bg-bg px-3 py-2 text-sm" />
        <input value={form.bank_name} onChange={(e) => setForm({ ...form, bank_name: e.target.value })} placeholder="Bank name" className="rounded-md border border-line bg-bg px-3 py-2 text-sm" />
        <input value={form.account_number} onChange={(e) => setForm({ ...form, account_number: e.target.value })} placeholder="Account number" className="rounded-md border border-line bg-bg px-3 py-2 text-sm" />
        <input value={form.ifsc_code} onChange={(e) => setForm({ ...form, ifsc_code: e.target.value.toUpperCase() })} placeholder="IFSC code" className="rounded-md border border-line bg-bg px-3 py-2 text-sm" />
      </div>
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={handleSave}
          disabled={isSaving || !form.account_holder_name || !form.account_number || !form.ifsc_code || !form.bank_name}
          className="self-start rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink disabled:opacity-50"
        >
          {isSaving ? "Saving…" : "Update bank details"}
        </button>
        {saved && !error && <span className="text-sm text-good">Saved.</span>}
      </div>
      {error && <p className="text-xs text-danger">{error}</p>}
    </div>
  );
}

function PincodesSection() {
  const [pincodes, setPincodes] = useState<ServiceablePincode[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isAdding, setIsAdding] = useState(false);
  const [form, setForm] = useState(EMPTY_PINCODE);
  const [isSaving, setIsSaving] = useState(false);
  const [busyId, setBusyId] = useState<number | null>(null);

  async function load() {
    setPincodes(await listServiceablePincodes());
  }

  useEffect(() => {
    listServiceablePincodes()
      .then(setPincodes)
      .catch((err) => setError(errorMessage(err)));
  }, []);

  async function handleAdd() {
    setIsSaving(true);
    setError(null);
    try {
      await createServiceablePincode(form);
      setForm(EMPTY_PINCODE);
      setIsAdding(false);
      await load();
    } catch (err) {
      setError(errorMessage(err, "Could not add this pin code — check it isn't already listed."));
    } finally {
      setIsSaving(false);
    }
  }

  async function handleToggle(pin: ServiceablePincode, field: "is_active" | "cod_enabled") {
    setBusyId(pin.id);
    try {
      await updateServiceablePincode(pin.id, { [field]: !pin[field] });
      await load();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="flex flex-col gap-3">
      <h2 className="text-sm font-semibold text-ink">Serviceable pin codes</h2>
      {error && <p className="text-sm text-danger">{error}</p>}
      {pincodes === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {pincodes?.length === 0 && <p className="text-sm text-ink-soft">No pin codes added yet — checkout serviceability will fail for every address until at least one is added.</p>}

      <ul className="flex flex-col gap-2">
        {pincodes?.map((pin) => (
          <li key={pin.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-surface p-3 text-sm">
            <div className="flex flex-col gap-0.5">
              <span className="font-mono text-ink">{pin.pincode}</span>
              <span className="text-xs text-ink-soft">
                {pin.area_name ?? "—"} · {pin.standard_delivery_days}-day delivery
                {pin.cod_max_order_value_override != null ? ` · COD capped at ${INR.format(pin.cod_max_order_value_override)}` : ""}
              </span>
            </div>
            <div className="flex items-center gap-2">
              <button type="button" onClick={() => handleToggle(pin, "cod_enabled")} disabled={busyId === pin.id} className={`rounded-full px-2.5 py-1 text-xs ${pin.cod_enabled ? "bg-good-soft text-good" : "border border-line text-ink-soft"}`}>
                {pin.cod_enabled ? "COD on" : "COD off"}
              </button>
              <button type="button" onClick={() => handleToggle(pin, "is_active")} disabled={busyId === pin.id} className={`rounded-full px-2.5 py-1 text-xs ${pin.is_active ? "bg-good-soft text-good" : "bg-danger/10 text-danger"}`}>
                {pin.is_active ? "Serviceable" : "Disabled"}
              </button>
            </div>
          </li>
        ))}
      </ul>

      {isAdding ? (
        <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
          <div className="flex gap-2">
            <input value={form.pincode} onChange={(e) => setForm({ ...form, pincode: e.target.value })} placeholder="Pin code" maxLength={6} className="w-32 rounded-md border border-line bg-bg px-3 py-2 text-sm font-mono" />
            <input value={form.area_name ?? ""} onChange={(e) => setForm({ ...form, area_name: e.target.value })} placeholder="Area name (optional)" className="flex-1 rounded-md border border-line bg-bg px-3 py-2 text-sm" />
          </div>
          <div className="flex gap-2">
            <label className="flex flex-1 flex-col gap-1 text-xs text-ink-soft">
              Standard delivery (days)
              <input type="number" min={1} value={form.standard_delivery_days} onChange={(e) => setForm({ ...form, standard_delivery_days: Number(e.target.value) })} className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm" />
            </label>
            <label className="flex flex-1 flex-col gap-1 text-xs text-ink-soft">
              COD cap override (optional)
              <input
                type="number"
                min={0}
                value={form.cod_max_order_value_override ?? ""}
                onChange={(e) => setForm({ ...form, cod_max_order_value_override: e.target.value ? Number(e.target.value) : null })}
                className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
              />
            </label>
          </div>
          <label className="flex items-center gap-2 text-sm text-ink">
            <input type="checkbox" checked={form.cod_enabled} onChange={(e) => setForm({ ...form, cod_enabled: e.target.checked })} />
            COD available here
          </label>
          <div className="flex gap-2">
            <button type="button" onClick={handleAdd} disabled={isSaving || form.pincode.length !== 6} className="rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink disabled:opacity-50">
              {isSaving ? "Adding…" : "Add pin code"}
            </button>
            <button type="button" onClick={() => setIsAdding(false)} className="rounded-md border border-line px-4 py-2 text-sm text-ink-soft">
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <button type="button" onClick={() => setIsAdding(true)} className="self-start rounded-md border border-accent px-4 py-2 text-sm font-medium text-accent">
          + Add pin code
        </button>
      )}
    </div>
  );
}

const INR = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });
