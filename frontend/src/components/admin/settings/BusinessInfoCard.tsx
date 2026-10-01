"use client";

import { useState } from "react";
import { updateStoreSettings } from "@/lib/api/admin-settings";
import type { StoreSettings, StoreSettingsUpdateInput } from "@/lib/api/admin-settings";
import { errorMessage } from "@/lib/api/error-message";
import { EditField, SettingsCard, ViewField, inputClass } from "@/components/admin/settings/SettingsCard";

export function BusinessInfoCard({ settings, onSaved }: { settings: StoreSettings; onSaved: (updated: StoreSettings) => void }) {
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
