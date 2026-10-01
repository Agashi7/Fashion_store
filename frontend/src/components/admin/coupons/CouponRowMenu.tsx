"use client";

import { useState } from "react";
import { RowMenu } from "@/components/admin/RowMenu";
import { ToggleSwitch } from "@/components/admin/ToggleSwitch";
import { updateCoupon } from "@/lib/api/admin-coupons";
import type { Coupon, CouponUpdateInput } from "@/lib/api/admin-coupons";
import { errorMessage } from "@/lib/api/error-message";

type EditFormState = Pick<CouponUpdateInput, "min_order_value" | "expires_at" | "usage_limit" | "per_user_limit">;

function editFormFor(coupon: Coupon): EditFormState {
  return {
    min_order_value: coupon.min_order_value,
    expires_at: coupon.expires_at,
    usage_limit: coupon.usage_limit,
    per_user_limit: coupon.per_user_limit,
  };
}

// Real Active toggle + a real Edit form (the backend already accepted
// updates to these fields via CouponUpdateIn — this just exposes it) in
// place of the reference's Active/Edit/Delete kebab menu. No Delete:
// there is no delete endpoint, and a coupon is tied to real
// redemption/order history, so removing one outright isn't safe to add
// as a UI shortcut.
export function CouponRowMenu({ coupon, onSaved }: { coupon: Coupon; onSaved: (updated: Coupon) => void }) {
  const [mode, setMode] = useState<"menu" | "edit">("menu");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [editForm, setEditForm] = useState<EditFormState>(() => editFormFor(coupon));

  function openEdit() {
    setEditForm(editFormFor(coupon));
    setError(null);
    setMode("edit");
  }

  async function handleToggleActive() {
    setBusy(true);
    setError(null);
    try {
      const updated = await updateCoupon(coupon.id, { is_active: !coupon.is_active });
      onSaved(updated);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveEdit(close: () => void) {
    setBusy(true);
    setError(null);
    try {
      const updated = await updateCoupon(coupon.id, editForm);
      onSaved(updated);
      setMode("menu");
      close();
    } catch (err) {
      setError(errorMessage(err, "Could not save these changes."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <RowMenu label={`Actions for ${coupon.code}`} width={256} onClose={() => setMode("menu")}>
      {(close) => (
        <div className="p-3">
        {mode === "menu" ? (
          <div className="flex flex-col gap-1">
            <div className="flex items-center justify-between gap-2 px-1 py-1.5">
              <span className="text-ink">Active</span>
              <ToggleSwitch checked={coupon.is_active} onChange={handleToggleActive} disabled={busy} label={`Toggle ${coupon.code} active`} />
            </div>
            <button type="button" onClick={openEdit} className="rounded-md px-2 py-1.5 text-left text-ink hover:bg-bg">
              Edit
            </button>
          </div>
        ) : (
          <div className="flex flex-col gap-2">
            <label className="flex flex-col gap-1 text-xs text-ink-soft">
              Min order value
              <input
                type="number"
                min={0}
                value={editForm.min_order_value ?? ""}
                onChange={(e) => setEditForm({ ...editForm, min_order_value: e.target.value ? Number(e.target.value) : null })}
                className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm text-ink"
              />
            </label>
            <label className="flex flex-col gap-1 text-xs text-ink-soft">
              Expires
              <input
                type="date"
                value={editForm.expires_at ? editForm.expires_at.slice(0, 10) : ""}
                onChange={(e) => setEditForm({ ...editForm, expires_at: e.target.value ? new Date(e.target.value).toISOString() : null })}
                className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm text-ink"
              />
            </label>
            <label className="flex flex-col gap-1 text-xs text-ink-soft">
              Usage limit
              <input
                type="number"
                min={1}
                value={editForm.usage_limit ?? ""}
                onChange={(e) => setEditForm({ ...editForm, usage_limit: e.target.value ? Number(e.target.value) : null })}
                className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm text-ink"
              />
            </label>
            <label className="flex flex-col gap-1 text-xs text-ink-soft">
              Per-customer limit
              <input
                type="number"
                min={1}
                value={editForm.per_user_limit ?? 1}
                onChange={(e) => setEditForm({ ...editForm, per_user_limit: Number(e.target.value) })}
                className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm text-ink"
              />
            </label>
            <div className="flex gap-2 pt-1">
              <button
                type="button"
                onClick={() => handleSaveEdit(close)}
                disabled={busy}
                className="rounded-md bg-accent px-3 py-1.5 text-xs font-semibold text-accent-ink disabled:opacity-50"
              >
                {busy ? "Saving…" : "Save"}
              </button>
              <button type="button" onClick={() => setMode("menu")} className="rounded-md border border-line px-3 py-1.5 text-xs text-ink-soft">
                Cancel
              </button>
            </div>
          </div>
        )}
        {error && <p className="mt-2 text-xs text-danger">{error}</p>}
        </div>
      )}
    </RowMenu>
  );
}
