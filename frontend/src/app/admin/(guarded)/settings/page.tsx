"use client";

import { useEffect, useState } from "react";
import { StatCard } from "@/components/admin/StatCard";
import { ToggleSwitch } from "@/components/admin/ToggleSwitch";
import {
  createServiceablePincode,
  getStoreSettings,
  listServiceablePincodes,
  updateBankDetails,
  updateServiceablePincode,
  updateStoreSettings,
} from "@/lib/api/admin-settings";
import type { BankDetailsInput, ServiceablePincode, StoreSettings, StoreSettingsUpdateInput } from "@/lib/api/admin-settings";
import { errorMessage } from "@/lib/api/error-message";

// Design reference: a web-searched live TailAdmin demo's "User Profile"
// page (Figma MCP quota exhausted, Figma Community 403s — both
// confirmed dead ends earlier this session) — a real, publicly
// reachable page screenshotted directly rather than guessed from a
// description. Its pattern (a card per section, each read-only with an
// "Edit" button that swaps the card into a form) maps cleanly onto the
// real `StoreSettingsOut` shape, which already splits naturally into
// business info / policies / COD policy / bank details, plus the
// pre-existing serviceable-pincodes list below.
//
// No backend changes needed — every field here was already exposed by
// `StoreSettingsOut`/`StoreSettingsUpdateIn` (F10); this phase is
// frontend-only.

const CANCELLATION_STATUSES = ["placed", "confirmed", "packed", "shipped", "out_for_delivery", "delivered", "cancelled", "returned"];
const INR = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });

const EMPTY_BANK: BankDetailsInput = { account_holder_name: "", account_number: "", ifsc_code: "", bank_name: "" };
const EMPTY_PINCODE = {
  pincode: "",
  area_name: "",
  is_active: true,
  cod_enabled: true,
  cod_max_order_value_override: null as number | null,
  standard_delivery_days: 3,
};

// Owner-only on the backend (require_owner) throughout — store-wide
// business/tax/COD/return-policy configuration and payout bank
// details, not day-to-day fulfillment work.
export default function StoreSettingsPage() {
  const [settings, setSettings] = useState<StoreSettings | null>(null);
  const [pincodes, setPincodes] = useState<ServiceablePincode[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getStoreSettings()
      .then(setSettings)
      .catch((err) => setError(errorMessage(err, "Could not load store settings — you may not have permission.")));
    listServiceablePincodes()
      .then(setPincodes)
      .catch(() => {});
  }, []);

  if (error && !settings) return <p className="text-sm text-danger">{error}</p>;
  if (!settings) return <p className="text-sm text-ink-soft">Loading…</p>;

  return (
    // No page-level <h1> — the admin topbar already shows "Settings"
    // for this route (lib/admin/nav.ts's getPageTitle).
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <StatCard label="Default GST rate" value={`${settings.default_tax_rate_percent}%`} />
        <StatCard label="Return window" value={`${settings.return_window_days}d`} />
        <StatCard label="Serviceable pin codes" value={pincodes ? String(pincodes.length) : "…"} />
        <StatCard label="COD-enabled pin codes" value={pincodes ? String(pincodes.filter((p) => p.cod_enabled).length) : "…"} />
      </div>

      <BusinessInfoCard settings={settings} onSaved={setSettings} />
      <PolicyCard settings={settings} onSaved={setSettings} />
      <CodPolicyCard settings={settings} onSaved={setSettings} />
      <BankDetailsCard settings={settings} onSaved={setSettings} />
      <PincodesCard pincodes={pincodes} onChanged={setPincodes} />
    </div>
  );
}

function SettingsCard({
  title,
  editing,
  onEdit,
  onCancel,
  onSave,
  canSave,
  isSaving,
  saved,
  error,
  children,
}: {
  title: string;
  editing: boolean;
  onEdit: () => void;
  onCancel: () => void;
  onSave: () => void;
  canSave: boolean;
  isSaving: boolean;
  saved: boolean;
  error: string | null;
  children: React.ReactNode;
}) {
  return (
    <div className="rounded-lg border border-line bg-surface p-4">
      <div className="mb-3 flex items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-ink">{title}</h2>
        {editing ? (
          <div className="flex items-center gap-2">
            {saved && !error && <span className="text-xs text-good">Saved.</span>}
            <button type="button" onClick={onCancel} className="rounded-md border border-line px-3 py-1.5 text-xs text-ink-soft">
              Cancel
            </button>
            <button type="button" onClick={onSave} disabled={isSaving || !canSave} className="rounded-md bg-accent px-3 py-1.5 text-xs font-semibold text-accent-ink disabled:opacity-50">
              {isSaving ? "Saving…" : "Save"}
            </button>
          </div>
        ) : (
          <button type="button" onClick={onEdit} className="rounded-md border border-line px-3 py-1.5 text-xs font-medium text-ink hover:border-accent hover:text-accent">
            Edit
          </button>
        )}
      </div>
      {children}
      {error && <p className="mt-2 text-xs text-danger">{error}</p>}
    </div>
  );
}

function ViewField({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-xs text-ink-soft">{label}</span>
      <span className="text-sm text-ink">{value}</span>
    </div>
  );
}

function EditField({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1 text-xs text-ink-soft">
      {label}
      {children}
    </label>
  );
}

const inputClass = "rounded-md border border-line bg-bg px-3 py-2 text-sm text-ink";

function BusinessInfoCard({ settings, onSaved }: { settings: StoreSettings; onSaved: (updated: StoreSettings) => void }) {
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState({
    business_name: settings.business_name,
    gst_number: settings.gst_number ?? "",
    home_state: settings.home_state,
    store_address: settings.store_address ?? "",
    default_tax_rate_percent: settings.default_tax_rate_percent,
  });

  function startEdit() {
    setForm({
      business_name: settings.business_name,
      gst_number: settings.gst_number ?? "",
      home_state: settings.home_state,
      store_address: settings.store_address ?? "",
      default_tax_rate_percent: settings.default_tax_rate_percent,
    });
    setError(null);
    setSaved(false);
    setEditing(true);
  }

  async function handleSave() {
    setBusy(true);
    setError(null);
    try {
      const payload: StoreSettingsUpdateInput = {
        business_name: form.business_name,
        gst_number: form.gst_number || null,
        home_state: form.home_state,
        store_address: form.store_address || null,
        default_tax_rate_percent: form.default_tax_rate_percent,
      };
      onSaved(await updateStoreSettings(payload));
      setSaved(true);
      setEditing(false);
    } catch (err) {
      setError(errorMessage(err, "Could not save business info."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <SettingsCard
      title="Business info"
      editing={editing}
      onEdit={startEdit}
      onCancel={() => setEditing(false)}
      onSave={handleSave}
      canSave={Boolean(form.business_name && form.home_state)}
      isSaving={busy}
      saved={saved}
      error={error}
    >
      {editing ? (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <EditField label="Business name">
            <input value={form.business_name} onChange={(e) => setForm({ ...form, business_name: e.target.value })} className={inputClass} />
          </EditField>
          <EditField label="GST number">
            <input value={form.gst_number} onChange={(e) => setForm({ ...form, gst_number: e.target.value })} className={inputClass} />
          </EditField>
          <EditField label="Home state">
            <input value={form.home_state} onChange={(e) => setForm({ ...form, home_state: e.target.value })} className={inputClass} />
          </EditField>
          <EditField label="Default GST rate (%)">
            <input
              type="number"
              min={0}
              step={0.5}
              value={form.default_tax_rate_percent}
              onChange={(e) => setForm({ ...form, default_tax_rate_percent: Number(e.target.value) })}
              className={inputClass}
            />
          </EditField>
          <div className="sm:col-span-2">
            <EditField label="Store address (shown on the Contact page + its map)">
              <input
                value={form.store_address}
                onChange={(e) => setForm({ ...form, store_address: e.target.value })}
                placeholder="e.g. 12 Weavers Street, Kovilpatti, Tamil Nadu 628501"
                className={inputClass}
              />
            </EditField>
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <ViewField label="Business name" value={settings.business_name} />
          <ViewField label="GST number" value={settings.gst_number ?? "—"} />
          <ViewField label="Home state" value={settings.home_state} />
          <ViewField label="Default GST rate" value={`${settings.default_tax_rate_percent}%`} />
          <div className="col-span-2 sm:col-span-4">
            <ViewField label="Store address" value={settings.store_address ?? "—"} />
          </div>
        </div>
      )}
    </SettingsCard>
  );
}

function PolicyCard({ settings, onSaved }: { settings: StoreSettings; onSaved: (updated: StoreSettings) => void }) {
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState({
    cancellation_cutoff_status: settings.cancellation_cutoff_status,
    return_window_days: settings.return_window_days,
    reviews_auto_publish: settings.reviews_auto_publish,
  });

  function startEdit() {
    setForm({
      cancellation_cutoff_status: settings.cancellation_cutoff_status,
      return_window_days: settings.return_window_days,
      reviews_auto_publish: settings.reviews_auto_publish,
    });
    setError(null);
    setSaved(false);
    setEditing(true);
  }

  async function handleSave() {
    setBusy(true);
    setError(null);
    try {
      onSaved(await updateStoreSettings(form));
      setSaved(true);
      setEditing(false);
    } catch (err) {
      setError(errorMessage(err, "Could not save these policies."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <SettingsCard title="Order & review policies" editing={editing} onEdit={startEdit} onCancel={() => setEditing(false)} onSave={handleSave} canSave isSaving={busy} saved={saved} error={error}>
      {editing ? (
        <div className="flex flex-col gap-3">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <EditField label="Self-service cancellation cutoff status">
              <select
                value={form.cancellation_cutoff_status}
                onChange={(e) => setForm({ ...form, cancellation_cutoff_status: e.target.value })}
                className={inputClass}
              >
                {CANCELLATION_STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </EditField>
            <EditField label="Return window (days)">
              <input
                type="number"
                min={0}
                value={form.return_window_days}
                onChange={(e) => setForm({ ...form, return_window_days: Number(e.target.value) })}
                className={inputClass}
              />
            </EditField>
          </div>
          <label className="flex items-center justify-between gap-2 rounded-md border border-line bg-bg px-3 py-2">
            <span className="text-sm text-ink">Auto-publish reviews (skip the moderation queue)</span>
            <ToggleSwitch checked={form.reviews_auto_publish} onChange={() => setForm({ ...form, reviews_auto_publish: !form.reviews_auto_publish })} label="Auto-publish reviews" />
          </label>
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
          <ViewField label="Cancellation cutoff status" value={settings.cancellation_cutoff_status} />
          <ViewField label="Return window" value={`${settings.return_window_days} days`} />
          <ViewField label="Auto-publish reviews" value={settings.reviews_auto_publish ? "On" : "Off"} />
        </div>
      )}
    </SettingsCard>
  );
}

function CodPolicyCard({ settings, onSaved }: { settings: StoreSettings; onSaved: (updated: StoreSettings) => void }) {
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState({
    cod_max_order_value: settings.cod_max_order_value,
    cod_token_advance_enabled: settings.cod_token_advance_enabled,
    cod_token_advance_amount: settings.cod_token_advance_amount,
  });

  function startEdit() {
    setForm({
      cod_max_order_value: settings.cod_max_order_value,
      cod_token_advance_enabled: settings.cod_token_advance_enabled,
      cod_token_advance_amount: settings.cod_token_advance_amount,
    });
    setError(null);
    setSaved(false);
    setEditing(true);
  }

  async function handleSave() {
    setBusy(true);
    setError(null);
    try {
      onSaved(await updateStoreSettings(form));
      setSaved(true);
      setEditing(false);
    } catch (err) {
      setError(errorMessage(err, "Could not save the COD policy."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <SettingsCard title="Cash on delivery policy" editing={editing} onEdit={startEdit} onCancel={() => setEditing(false)} onSave={handleSave} canSave isSaving={busy} saved={saved} error={error}>
      {editing ? (
        <div className="flex flex-col gap-3">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <EditField label="COD max order value (blank = no cap)">
              <input
                type="number"
                min={0}
                value={form.cod_max_order_value ?? ""}
                onChange={(e) => setForm({ ...form, cod_max_order_value: e.target.value ? Number(e.target.value) : null })}
                className={inputClass}
              />
            </EditField>
            <EditField label="Token advance amount">
              <input
                type="number"
                min={0}
                value={form.cod_token_advance_amount}
                onChange={(e) => setForm({ ...form, cod_token_advance_amount: Number(e.target.value) })}
                className={inputClass}
              />
            </EditField>
          </div>
          <label className="flex items-center justify-between gap-2 rounded-md border border-line bg-bg px-3 py-2">
            <span className="text-sm text-ink">Require a token advance for COD orders</span>
            <ToggleSwitch
              checked={form.cod_token_advance_enabled}
              onChange={() => setForm({ ...form, cod_token_advance_enabled: !form.cod_token_advance_enabled })}
              label="Require COD token advance"
            />
          </label>
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
          <ViewField label="COD max order value" value={settings.cod_max_order_value != null ? INR.format(settings.cod_max_order_value) : "No cap"} />
          <ViewField label="Token advance required" value={settings.cod_token_advance_enabled ? "Yes" : "No"} />
          <ViewField label="Token advance amount" value={INR.format(settings.cod_token_advance_amount)} />
        </div>
      )}
    </SettingsCard>
  );
}

function BankDetailsCard({ settings, onSaved }: { settings: StoreSettings; onSaved: (updated: StoreSettings) => void }) {
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState<BankDetailsInput>(EMPTY_BANK);

  function startEdit() {
    setForm(EMPTY_BANK);
    setError(null);
    setSaved(false);
    setEditing(true);
  }

  async function handleSave() {
    setBusy(true);
    setError(null);
    try {
      onSaved(await updateBankDetails(form));
      setForm(EMPTY_BANK);
      setSaved(true);
      setEditing(false);
    } catch (err) {
      setError(errorMessage(err, "Could not save bank details."));
    } finally {
      setBusy(false);
    }
  }

  const masked = settings.bank_details;

  return (
    <SettingsCard
      title="Payout bank details"
      editing={editing}
      onEdit={startEdit}
      onCancel={() => setEditing(false)}
      onSave={handleSave}
      canSave={Boolean(form.account_holder_name && form.account_number && form.ifsc_code && form.bank_name)}
      isSaving={busy}
      saved={saved}
      error={error}
    >
      {editing ? (
        <div className="flex flex-col gap-3">
          {/* bank_details is write-only from the API — StoreSettingsOut
              only ever returns a masked account number, so there's
              nothing real to prefill this form with; it's always blank. */}
          <p className="text-xs text-ink-soft">Stored encrypted, never shown in full. Filling this in replaces whatever is currently on file.</p>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <EditField label="Account holder name">
              <input value={form.account_holder_name} onChange={(e) => setForm({ ...form, account_holder_name: e.target.value })} className={inputClass} />
            </EditField>
            <EditField label="Bank name">
              <input value={form.bank_name} onChange={(e) => setForm({ ...form, bank_name: e.target.value })} className={inputClass} />
            </EditField>
            <EditField label="Account number">
              <input value={form.account_number} onChange={(e) => setForm({ ...form, account_number: e.target.value })} className={inputClass} />
            </EditField>
            <EditField label="IFSC code">
              <input value={form.ifsc_code} onChange={(e) => setForm({ ...form, ifsc_code: e.target.value.toUpperCase() })} className={inputClass} />
            </EditField>
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
          <ViewField label="Bank" value={masked?.bank_name ?? "—"} />
          <ViewField label="Account number" value={masked?.account_number_masked ?? "No bank details on file yet"} />
          <ViewField label="IFSC code" value={masked?.ifsc_code ?? "—"} />
        </div>
      )}
    </SettingsCard>
  );
}

function PincodesCard({ pincodes, onChanged }: { pincodes: ServiceablePincode[] | null; onChanged: (pincodes: ServiceablePincode[]) => void }) {
  const [error, setError] = useState<string | null>(null);
  const [isAdding, setIsAdding] = useState(false);
  const [form, setForm] = useState(EMPTY_PINCODE);
  const [isSaving, setIsSaving] = useState(false);
  const [busyId, setBusyId] = useState<number | null>(null);

  async function handleAdd() {
    setIsSaving(true);
    setError(null);
    try {
      const created = await createServiceablePincode(form);
      onChanged([...(pincodes ?? []), created]);
      setForm(EMPTY_PINCODE);
      setIsAdding(false);
    } catch (err) {
      setError(errorMessage(err, "Could not add this pin code — check it isn't already listed."));
    } finally {
      setIsSaving(false);
    }
  }

  async function handleToggle(pin: ServiceablePincode, field: "is_active" | "cod_enabled") {
    setBusyId(pin.id);
    try {
      const updated = await updateServiceablePincode(pin.id, { [field]: !pin[field] });
      onChanged((pincodes ?? []).map((p) => (p.id === updated.id ? updated : p)));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="rounded-lg border border-line bg-surface p-4">
      <div className="mb-3 flex items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-ink">Serviceable pin codes</h2>
        {!isAdding && (
          <button type="button" onClick={() => setIsAdding(true)} className="rounded-md border border-line px-3 py-1.5 text-xs font-medium text-ink hover:border-accent hover:text-accent">
            + Add pin code
          </button>
        )}
      </div>

      {error && <p className="mb-2 text-xs text-danger">{error}</p>}
      {pincodes === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {pincodes?.length === 0 && !isAdding && (
        <p className="text-sm text-ink-soft">No pin codes added yet — checkout serviceability will fail for every address until at least one is added.</p>
      )}

      {pincodes && pincodes.length > 0 && (
        // A real store accumulates dozens of these — a single tall
        // column pushes every card above it off-screen, so they wrap
        // into two columns once there's genuinely room. The breakpoint
        // is `xl` rather than `lg` because these measure the viewport
        // while the content area is ~240px narrower (the sidebar): at
        // `lg` each card gets ~370px, too tight for a long area name
        // plus both status pills, which then wrap into ragged rows.
        <ul className="grid grid-cols-1 gap-2 xl:grid-cols-2">
          {pincodes.map((pin) => (
            <li key={pin.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line p-3 text-sm">
              <div className="flex flex-col gap-0.5">
                <span className="font-mono text-ink">{pin.pincode}</span>
                <span className="text-xs text-ink-soft">
                  {pin.area_name ?? "—"} · {pin.standard_delivery_days}-day delivery
                  {pin.cod_max_order_value_override != null ? ` · COD capped at ${INR.format(pin.cod_max_order_value_override)}` : ""}
                </span>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => handleToggle(pin, "cod_enabled")}
                  disabled={busyId === pin.id}
                  className={`rounded-full px-2.5 py-1 text-xs ${pin.cod_enabled ? "bg-good-soft text-good" : "border border-line text-ink-soft"}`}
                >
                  {pin.cod_enabled ? "COD on" : "COD off"}
                </button>
                <button
                  type="button"
                  onClick={() => handleToggle(pin, "is_active")}
                  disabled={busyId === pin.id}
                  className={`rounded-full px-2.5 py-1 text-xs ${pin.is_active ? "bg-good-soft text-good" : "bg-danger/10 text-danger"}`}
                >
                  {pin.is_active ? "Serviceable" : "Disabled"}
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}

      {isAdding && (
        <div className="mt-3 flex flex-col gap-3 rounded-lg border border-line bg-bg p-4">
          <div className="flex gap-2">
            <input value={form.pincode} onChange={(e) => setForm({ ...form, pincode: e.target.value })} placeholder="Pin code" maxLength={6} className="w-32 rounded-md border border-line bg-surface px-3 py-2 text-sm font-mono" />
            <input
              value={form.area_name ?? ""}
              onChange={(e) => setForm({ ...form, area_name: e.target.value })}
              placeholder="Area name (optional)"
              className="flex-1 rounded-md border border-line bg-surface px-3 py-2 text-sm"
            />
          </div>
          <div className="flex gap-2">
            <EditField label="Standard delivery (days)">
              <input
                type="number"
                min={1}
                value={form.standard_delivery_days}
                onChange={(e) => setForm({ ...form, standard_delivery_days: Number(e.target.value) })}
                className="rounded-md border border-line bg-surface px-2 py-1.5 text-sm text-ink"
              />
            </EditField>
            <EditField label="COD cap override (optional)">
              <input
                type="number"
                min={0}
                value={form.cod_max_order_value_override ?? ""}
                onChange={(e) => setForm({ ...form, cod_max_order_value_override: e.target.value ? Number(e.target.value) : null })}
                className="rounded-md border border-line bg-surface px-2 py-1.5 text-sm text-ink"
              />
            </EditField>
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
      )}
    </div>
  );
}
