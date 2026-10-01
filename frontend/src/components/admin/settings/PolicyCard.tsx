"use client";

import { useState } from "react";
import { ToggleSwitch } from "@/components/admin/ToggleSwitch";
import { updateStoreSettings } from "@/lib/api/admin-settings";
import type { StoreSettings } from "@/lib/api/admin-settings";
import { errorMessage } from "@/lib/api/error-message";
import { EditField, SettingsCard, ViewField, inputClass } from "@/components/admin/settings/SettingsCard";
import { ORDER_STATUS_LABEL } from "@/components/admin/OrderStatusPill";

const CANCELLATION_STATUSES = ["placed", "confirmed", "packed", "shipped", "out_for_delivery", "delivered", "cancelled", "returned"];

export function PolicyCard({ settings, onSaved }: { settings: StoreSettings; onSaved: (updated: StoreSettings) => void }) {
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
            <EditField label="Customers can cancel until the order is">
              <select
                value={form.cancellation_cutoff_status}
                onChange={(e) => setForm({ ...form, cancellation_cutoff_status: e.target.value })}
                className={inputClass}
              >
                {CANCELLATION_STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {ORDER_STATUS_LABEL[s] ?? s}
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
          <ViewField label="Customers can cancel" value={`Until the order is ${(ORDER_STATUS_LABEL[settings.cancellation_cutoff_status] ?? settings.cancellation_cutoff_status).toLowerCase()}`} />
          <ViewField label="Return window" value={`${settings.return_window_days} days`} />
          <ViewField label="Auto-publish reviews" value={settings.reviews_auto_publish ? "On" : "Off"} />
        </div>
      )}
    </SettingsCard>
  );
}
