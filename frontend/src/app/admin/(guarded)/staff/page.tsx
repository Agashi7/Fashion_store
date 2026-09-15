"use client";

import { useEffect, useState } from "react";
import { createStaff, listStaff, updateStaff } from "@/lib/api/staff";
import type { Staff, StaffCreateInput, StaffRole } from "@/lib/api/staff";
import { errorMessage } from "@/lib/api/error-message";

const EMPTY: StaffCreateInput = { name: "", phone: "", email: null, password: "", role: "staff" };

// Owner-only on the backend (require_owner) — a staff account landing
// here via a typed URL just sees the resulting 403 as a plain message,
// same as the nav already hiding this link for them.
export default function StaffPage() {
  const [staff, setStaff] = useState<Staff[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isAdding, setIsAdding] = useState(false);
  const [form, setForm] = useState<StaffCreateInput>(EMPTY);
  const [isSaving, setIsSaving] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  async function load() {
    try {
      setStaff(await listStaff());
    } catch (err) {
      setError(errorMessage(err, "Could not load the team — you may not have permission."));
    }
  }

  // Direct .then()/.catch() chain, not a call to `load()` — calling a
  // locally-declared async function from an effect trips
  // react-hooks/set-state-in-effect regardless of it being async; see
  // the (shop)/account pages for the same pattern. `load()` itself
  // stays for reuse from the handlers below.
  useEffect(() => {
    listStaff()
      .then(setStaff)
      .catch((err) => setError(errorMessage(err, "Could not load the team — you may not have permission.")));
  }, []);

  async function handleAdd() {
    setIsSaving(true);
    setError(null);
    try {
      await createStaff({ ...form, email: form.email || null });
      setForm(EMPTY);
      setIsAdding(false);
      await load();
    } catch (err) {
      setError(errorMessage(err, "Could not add this staff member."));
    } finally {
      setIsSaving(false);
    }
  }

  async function handleRoleChange(id: string, role: StaffRole) {
    setBusyId(id);
    try {
      await updateStaff(id, { role });
      await load();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyId(null);
    }
  }

  async function handleToggleActive(id: string, isActive: boolean) {
    setBusyId(id);
    try {
      await updateStaff(id, { is_active: !isActive });
      await load();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyId(null);
    }
  }

  return (
    // No page-level <h1> — the admin topbar already shows "Team" for
    // this route (lib/admin/nav.ts's getPageTitle).
    <div className="flex max-w-2xl flex-col gap-4">

      {error && <p className="text-sm text-danger">{error}</p>}
      {staff === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}

      <ul className="flex flex-col gap-2">
        {staff?.map((s) => (
          <li key={s.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-surface p-4 text-sm">
            <div className="flex flex-col gap-0.5">
              <span className="text-ink">{s.name}</span>
              <span className="text-xs text-ink-soft">
                {s.phone}
                {s.email ? ` · ${s.email}` : ""}
              </span>
            </div>
            <div className="flex items-center gap-2">
              <select
                value={s.role}
                onChange={(e) => handleRoleChange(s.id, e.target.value as StaffRole)}
                disabled={busyId === s.id}
                className="rounded-md border border-line bg-bg px-2 py-1 text-xs"
              >
                <option value="staff">Staff</option>
                <option value="owner">Owner</option>
              </select>
              <button
                type="button"
                onClick={() => handleToggleActive(s.id, s.is_active)}
                disabled={busyId === s.id}
                className={`rounded-full px-2.5 py-1 text-xs ${
                  s.is_active ? "bg-good-soft text-good" : "bg-danger/10 text-danger"
                }`}
              >
                {s.is_active ? "Active" : "Disabled"}
              </button>
            </div>
          </li>
        ))}
      </ul>

      {/* staff !== null means the list actually loaded — a good enough
          signal that this caller is really an owner, since the same
          require_owner guard covers both endpoints. Hides the add-staff
          action for a non-owner who reached this URL directly instead of
          leaving it clickable only to 403 on submit. */}
      {staff !== null && isAdding ? (
        <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
          <input
            value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })}
            placeholder="Name"
            className="rounded-md border border-line bg-bg px-3 py-2 text-sm"
          />
          <input
            value={form.phone}
            onChange={(e) => setForm({ ...form, phone: e.target.value })}
            placeholder="Phone"
            className="rounded-md border border-line bg-bg px-3 py-2 text-sm"
          />
          <input
            value={form.email ?? ""}
            onChange={(e) => setForm({ ...form, email: e.target.value })}
            placeholder="Email (optional)"
            className="rounded-md border border-line bg-bg px-3 py-2 text-sm"
          />
          <input
            type="password"
            value={form.password}
            onChange={(e) => setForm({ ...form, password: e.target.value })}
            placeholder="Temporary password"
            className="rounded-md border border-line bg-bg px-3 py-2 text-sm"
          />
          <select
            value={form.role}
            onChange={(e) => setForm({ ...form, role: e.target.value as StaffRole })}
            className="rounded-md border border-line bg-bg px-3 py-2 text-sm"
          >
            <option value="staff">Staff</option>
            <option value="owner">Owner</option>
          </select>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={handleAdd}
              disabled={isSaving || !form.name || !form.phone || form.password.length < 8}
              className="rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink disabled:opacity-50"
            >
              {isSaving ? "Adding…" : "Add staff member"}
            </button>
            <button type="button" onClick={() => setIsAdding(false)} className="rounded-md border border-line px-4 py-2 text-sm text-ink-soft">
              Cancel
            </button>
          </div>
        </div>
      ) : staff !== null ? (
        <button
          type="button"
          onClick={() => setIsAdding(true)}
          className="self-start rounded-md border border-accent px-4 py-2 text-sm font-medium text-accent"
        >
          + Add staff member
        </button>
      ) : null}
    </div>
  );
}
