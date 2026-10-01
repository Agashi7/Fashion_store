"use client";

import { useState } from "react";
import { ToggleSwitch } from "@/components/admin/ToggleSwitch";
import { updateStoreSettings } from "@/lib/api/admin-settings";
import type { StoreSettings } from "@/lib/api/admin-settings";
import { errorMessage } from "@/lib/api/error-message";
import { EditField, INR, SettingsCard, ViewField, inputClass } from "@/components/admin/settings/SettingsCard";

export function CodPolicyCard({ settings, onSaved }: { settings: StoreSettings; onSaved: (updated: StoreSettings) => void }) {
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
