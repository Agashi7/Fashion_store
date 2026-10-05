"use client";

export const INR = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });

export function SettingsCard({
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

/** A read-only setting. An empty value reads "Not set yet" (muted) rather than a
 * bare dash that could mean anything. */
export function ViewField({ label, value }: { label: string; value: string | null | undefined }) {
  const empty = value == null || value.trim() === "";
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-xs text-ink-soft">{label}</span>
      <span className={`text-sm ${empty ? "text-ink-soft" : "text-ink"}`}>{empty ? "Not set yet" : value}</span>
    </div>
  );
}

export function EditField({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1 text-xs text-ink-soft">
      {label}
      {children}
    </label>
  );
}

export const inputClass = "rounded-md border border-line bg-bg px-3 py-2 text-sm text-ink";
