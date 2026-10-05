"use client";

import { useState } from "react";
import { createServiceablePincode, updateServiceablePincode } from "@/lib/api/admin-settings";
import type { ServiceablePincode } from "@/lib/api/admin-settings";
import { errorMessage } from "@/lib/api/error-message";
import { EditField, INR } from "@/components/admin/settings/SettingsCard";

const EMPTY_PINCODE = {
  pincode: "",
  area_name: "",
  is_active: true,
  cod_enabled: true,
  cod_max_order_value_override: null as number | null,
  standard_delivery_days: 3,
};

export function PincodesCard({ pincodes, onChanged }: { pincodes: ServiceablePincode[] | null; onChanged: (pincodes: ServiceablePincode[]) => void }) {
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
                  {pin.area_name ?? "No area name"} · {pin.standard_delivery_days}-day delivery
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
