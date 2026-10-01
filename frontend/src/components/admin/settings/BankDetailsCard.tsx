"use client";

import { useState } from "react";
import { updateBankDetails } from "@/lib/api/admin-settings";
import type { BankDetailsInput, StoreSettings } from "@/lib/api/admin-settings";
import { errorMessage } from "@/lib/api/error-message";
import { EditField, SettingsCard, ViewField, inputClass } from "@/components/admin/settings/SettingsCard";

const EMPTY_BANK: BankDetailsInput = { account_holder_name: "", account_number: "", ifsc_code: "", bank_name: "" };

export function BankDetailsCard({ settings, onSaved }: { settings: StoreSettings; onSaved: (updated: StoreSettings) => void }) {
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
