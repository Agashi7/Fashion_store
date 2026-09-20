"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Pagination } from "@/components/admin/Pagination";
import { StaffAvatar } from "@/components/admin/StaffAvatar";
import { StatCard } from "@/components/admin/StatCard";
import { ToggleSwitch } from "@/components/admin/ToggleSwitch";
import { createStaff, getMe, listStaff, updateStaff } from "@/lib/api/staff";
import type { Staff, StaffCreateInput, StaffRole } from "@/lib/api/staff";
import { errorMessage } from "@/lib/api/error-message";

// Design reference: a search result for a generic Next.js admin
// template's "Manage Team" page (search → live demo, not a Figma file —
// this month's Figma MCP quota is exhausted and Figma Community pages
// 403 to a fetch). One real adaptation agreed with the user up front
// (via AskUserQuestion): the reference's "Email Verified" column relies
// on a verification concept Staff accounts don't have (only customers
// get OTP verification — staff just have an optional email + password),
// so it's replaced with the real, already-existing `is_active` toggle
// instead ("Status: Active/Disabled").
//
// Two further real, disclosed adaptations, not asked about since
// there's no reasonable alternative to weigh:
//   - No delete/remove-from-team endpoint exists (`staff/router.py` has
//     create + list + patch, no DELETE) — deactivating (is_active=false)
//     is the real mechanism for "this person shouldn't have access
//     anymore," so the kebab offers that, never a fabricated "Remove."
//   - `last_login_at` is a real field the reference didn't show at all —
//     surfaced as "Last active" since it's more informative than "Joined
//     At" alone for a small real team.
//
// A real bug found while verifying this page, not a Team-specific one:
// the kebab dropdown pattern reused from Coupons/Reviews (an absolutely-
// positioned panel inside a `<details>` inside a `overflow-x-auto`
// table wrapper) gets silently clipped whenever it's opened on the
// table's last visible row — `overflow-x: auto` forces the paired
// `overflow-y` to compute to `auto` too (CSS can't have one axis
// scroll and the other stay visible), so a panel that opens downward
// past the wrapper's bottom edge is clipped out of view even though
// it's genuinely in the DOM and "visible" by every property check.
// Reproduced here because Team's own kebab is the first one opened on
// a table's actual last row during this session's own live
// verification (a 1-row search result). Fixed here with the same
// portal-to-`document.body` technique already used for the PLP's quick
// view (F15) for an analogous overflow/clipping problem — the panel is
// positioned with `position: fixed` from the trigger's own
// `getBoundingClientRect()`, so no ancestor's overflow can clip it.
// Coupons/Reviews likely have the same latent bug on their own last
// row; flagged as a separate follow-up rather than widened into here.

const ROLE_LABEL: Record<StaffRole, string> = { owner: "Owner", staff: "Staff" };
const PAGE_SIZE = 10;
const EMPTY_CREATE: StaffCreateInput = { name: "", phone: "", email: null, password: "", role: "staff" };

function csvCell(value: string): string {
  return /[",\n]/.test(value) ? `"${value.replace(/"/g, '""')}"` : value;
}

function formatDate(value: string | null): string {
  if (!value) return "Never";
  return new Date(value).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

export default function StaffPage() {
  const [staff, setStaff] = useState<Staff[] | null>(null);
  const [me, setMe] = useState<Staff | null>(null);
  const [roleFilter, setRoleFilter] = useState<"all" | StaffRole>("all");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "inactive">("all");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const [isAdding, setIsAdding] = useState(false);
  const [form, setForm] = useState<StaffCreateInput>(EMPTY_CREATE);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Direct .then()/.catch() chain — calling a locally-declared async
  // function from an effect trips react-hooks/set-state-in-effect
  // regardless of it being async. Every mutation below (add/edit/role/
  // active) patches `staff` from its own real API response instead of
  // refetching, so no reusable `load()` is needed at all.
  useEffect(() => {
    listStaff()
      .then(setStaff)
      .catch((err) => setError(errorMessage(err, "Could not load the team — you may not have permission.")));
    // Owner-only too, but this only powers the "you can't edit your own
    // access" guard below — a 403 here just means that guard never
    // kicks in, not worth failing the whole page over.
    getMe()
      .then(setMe)
      .catch(() => {});
  }, []);

  const kpis = useMemo(() => {
    if (!staff) return null;
    return {
      total: staff.length,
      owners: staff.filter((s) => s.role === "owner").length,
      active: staff.filter((s) => s.is_active).length,
      inactive: staff.filter((s) => !s.is_active).length,
    };
  }, [staff]);

  const rows = useMemo(() => {
    if (!staff) return null;
    let filtered = staff;
    if (roleFilter !== "all") filtered = filtered.filter((s) => s.role === roleFilter);
    if (statusFilter !== "all") filtered = filtered.filter((s) => (statusFilter === "active" ? s.is_active : !s.is_active));
    const q = search.trim().toLowerCase();
    if (q) {
      filtered = filtered.filter(
        (s) => s.name.toLowerCase().includes(q) || s.phone.toLowerCase().includes(q) || (s.email ?? "").toLowerCase().includes(q)
      );
    }
    return filtered;
  }, [staff, roleFilter, statusFilter, search]);

  // A new filter/search invalidates the current page — adjusted here,
  // at render time (same pattern as the Customers page's own
  // search-reset).
  const pageSignature = `${roleFilter}|${statusFilter}|${search}`;
  const [pagedForSignature, setPagedForSignature] = useState(pageSignature);
  if (pagedForSignature !== pageSignature) {
    setPagedForSignature(pageSignature);
    setPage(0);
  }

  const totalPages = rows ? Math.max(1, Math.ceil(rows.length / PAGE_SIZE)) : 1;
  const pageRows = rows?.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE) ?? [];

  function handleSaved(updated: Staff) {
    setStaff((prev) => prev?.map((s) => (s.id === updated.id ? updated : s)) ?? prev);
  }

  async function handleAdd() {
    setIsSaving(true);
    setError(null);
    try {
      const created = await createStaff({ ...form, email: form.email || null });
      setStaff((prev) => (prev ? [...prev, created] : [created]));
      setForm(EMPTY_CREATE);
      setIsAdding(false);
    } catch (err) {
      setError(errorMessage(err, "Could not add this team member."));
    } finally {
      setIsSaving(false);
    }
  }

  function handleExport() {
    if (!rows || rows.length === 0) return;
    const header = ["Name", "Phone", "Email", "Role", "Status", "Joined", "Last active"];
    const csvRows = rows.map((s) => [
      s.name,
      s.phone,
      s.email ?? "",
      ROLE_LABEL[s.role],
      s.is_active ? "Active" : "Disabled",
      new Date(s.created_at).toISOString().slice(0, 10),
      s.last_login_at ? new Date(s.last_login_at).toISOString().slice(0, 10) : "Never",
    ]);
    const csv = [header, ...csvRows].map((row) => row.map(csvCell).join(",")).join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `team-${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    // No page-level <h1> — the admin topbar already shows "Team" for
    // this route (lib/admin/nav.ts's getPageTitle).
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <StatCard label="Total members" value={kpis ? String(kpis.total) : "…"} />
        <StatCard label="Owners" value={kpis ? String(kpis.owners) : "…"} />
        <StatCard label="Active" value={kpis ? String(kpis.active) : "…"} />
        <StatCard label="Disabled" value={kpis ? String(kpis.inactive) : "…"} />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by name, phone, or email…"
            className="w-64 rounded-md border border-line bg-surface px-3 py-1.5 text-sm"
          />
          <select value={roleFilter} onChange={(e) => setRoleFilter(e.target.value as "all" | StaffRole)} className="rounded-md border border-line bg-surface px-2 py-1.5 text-sm">
            <option value="all">All roles</option>
            <option value="owner">Owner</option>
            <option value="staff">Staff</option>
          </select>
          <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value as "all" | "active" | "inactive")} className="rounded-md border border-line bg-surface px-2 py-1.5 text-sm">
            <option value="all">All statuses</option>
            <option value="active">Active</option>
            <option value="inactive">Disabled</option>
          </select>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={handleExport}
            disabled={!rows || rows.length === 0}
            className="rounded-md border border-line px-3 py-1.5 text-sm text-ink-soft disabled:opacity-50"
          >
            Export CSV
          </button>
          {staff !== null && (
            <button
              type="button"
              onClick={() => setIsAdding((v) => !v)}
              className="rounded-md bg-accent px-3 py-1.5 text-sm font-semibold text-accent-ink"
            >
              {isAdding ? "Cancel" : "+ Add Member"}
            </button>
          )}
        </div>
      </div>

      {/* staff !== null means the list actually loaded — a good enough
          signal that this caller is really an owner, since the same
          require_owner guard covers both endpoints. Hides the add-team
          panel for a non-owner who reached this URL directly instead of
          leaving it clickable only to 403 on submit. */}
      {isAdding && staff !== null && (
        <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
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
          </div>
          <button
            type="button"
            onClick={handleAdd}
            disabled={isSaving || !form.name || !form.phone || form.password.length < 8}
            className="self-start rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink disabled:opacity-50"
          >
            {isSaving ? "Adding…" : "Add team member"}
          </button>
        </div>
      )}

      {error && <p className="text-sm text-danger">{error}</p>}
      {rows === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {rows?.length === 0 && <p className="text-sm text-ink-soft">No team members match this filter.</p>}

      {rows && rows.length > 0 && (
        <div className="rounded-lg border border-line bg-surface">
          {/* Below sm: a card per member. sm and up: the table, matching
              the reference. */}
          <ul className="flex flex-col gap-2 p-3 sm:hidden">
            {pageRows.map((s) => (
              <li key={s.id} className="flex flex-col gap-2 rounded-lg border border-line p-3 text-sm">
                <div className="flex items-center gap-2">
                  <StaffAvatar name={s.name} size={32} />
                  <div className="flex min-w-0 flex-1 flex-col">
                    <span className="truncate text-ink">{s.name}</span>
                    <span className="truncate text-xs text-ink-soft">{s.phone}</span>
                  </div>
                  <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${s.is_active ? "bg-good-soft text-good" : "bg-danger/10 text-danger"}`}>
                    {s.is_active ? "Active" : "Disabled"}
                  </span>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-ink-soft">
                  <span>{ROLE_LABEL[s.role]} · Joined {formatDate(s.created_at)}</span>
                  <span>Last active {formatDate(s.last_login_at)}</span>
                </div>
                <StaffRowMenu staff={s} isSelf={me?.id === s.id} onSaved={handleSaved} variant="card" />
              </li>
            ))}
          </ul>

          <div className="hidden overflow-x-auto sm:block">
            <table className="w-full min-w-[880px] text-left text-sm">
              <thead className="border-b border-line bg-bg text-xs text-ink-soft">
                <tr>
                  <th className="px-4 py-3 font-medium">Name</th>
                  <th className="px-4 py-3 font-medium">Email</th>
                  <th className="px-4 py-3 font-medium">Role</th>
                  <th className="px-4 py-3 font-medium">Status</th>
                  <th className="px-4 py-3 font-medium">Joined</th>
                  <th className="px-4 py-3 font-medium">Last active</th>
                  <th className="w-10 px-4 py-3" />
                </tr>
              </thead>
              <tbody>
                {pageRows.map((s) => (
                  <tr key={s.id} className="border-b border-line last:border-0">
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-3">
                        <StaffAvatar name={s.name} size={32} />
                        <div className="flex flex-col">
                          <span className="text-ink">
                            {s.name}
                            {me?.id === s.id && <span className="ml-1.5 text-xs text-ink-soft">(you)</span>}
                          </span>
                          <span className="text-[11px] text-ink-soft">{s.phone}</span>
                        </div>
                      </div>
                    </td>
                    <td className="px-4 py-3 text-ink-soft">{s.email ?? "—"}</td>
                    <td className="px-4 py-3 text-ink">{ROLE_LABEL[s.role]}</td>
                    <td className="px-4 py-3">
                      <span className={`inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium ${s.is_active ? "bg-good-soft text-good" : "bg-danger/10 text-danger"}`}>
                        {s.is_active ? "Active" : "Disabled"}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-ink-soft">{formatDate(s.created_at)}</td>
                    <td className="px-4 py-3 text-ink-soft">{formatDate(s.last_login_at)}</td>
                    <td className="px-4 py-3">
                      <StaffRowMenu staff={s} isSelf={me?.id === s.id} onSaved={handleSaved} variant="menu" />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <Pagination page={page} totalPages={totalPages} onChange={setPage} totalItems={rows.length} pageSize={PAGE_SIZE} />
        </div>
      )}
    </div>
  );
}

function StaffRowMenu({
  staff,
  isSelf,
  onSaved,
  variant,
}: {
  staff: Staff;
  isSelf: boolean;
  onSaved: (updated: Staff) => void;
  variant: "menu" | "card";
}) {
  const triggerRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{ top: number; left: number } | null>(null);
  const [mode, setMode] = useState<"menu" | "edit">("menu");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [editForm, setEditForm] = useState({ name: staff.name, email: staff.email ?? "" });

  // Portaled to document.body and positioned in fixed coordinates from
  // the trigger's own bounding rect — see the file-header note on why
  // an absolutely-positioned panel inside this table's overflow-x-auto
  // wrapper gets silently clipped on the last visible row.
  useEffect(() => {
    if (!open || variant !== "menu") return;
    function reposition() {
      const rect = triggerRef.current?.getBoundingClientRect();
      if (rect) setPos({ top: rect.bottom + 4, left: rect.right - 240 });
    }
    reposition();
    window.addEventListener("scroll", reposition, true);
    window.addEventListener("resize", reposition);
    return () => {
      window.removeEventListener("scroll", reposition, true);
      window.removeEventListener("resize", reposition);
    };
  }, [open, variant]);

  function closeMenu() {
    setOpen(false);
    setMode("menu");
  }

  useEffect(() => {
    if (!open) return;
    function handlePointerDown(e: MouseEvent) {
      const target = e.target as Node;
      if (panelRef.current?.contains(target) || triggerRef.current?.contains(target)) return;
      closeMenu();
    }
    function handleKey(e: KeyboardEvent) {
      if (e.key === "Escape") closeMenu();
    }
    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKey);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKey);
    };
  }, [open]);

  function openEdit() {
    setEditForm({ name: staff.name, email: staff.email ?? "" });
    setError(null);
    setMode("edit");
  }

  async function handleRoleChange(role: StaffRole) {
    setBusy(true);
    setError(null);
    try {
      onSaved(await updateStaff(staff.id, { role }));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleToggleActive() {
    setBusy(true);
    setError(null);
    try {
      onSaved(await updateStaff(staff.id, { is_active: !staff.is_active }));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleSaveEdit() {
    setBusy(true);
    setError(null);
    try {
      onSaved(await updateStaff(staff.id, { name: editForm.name, email: editForm.email || null }));
      closeMenu();
    } catch (err) {
      setError(errorMessage(err, "Could not save these changes."));
    } finally {
      setBusy(false);
    }
  }

  const menuBody =
    mode === "menu" ? (
      <div className="flex flex-col gap-1">
        <label className="flex items-center justify-between gap-2 px-1 py-1.5">
          <span className="text-ink">Role</span>
          <select
            value={staff.role}
            onChange={(e) => handleRoleChange(e.target.value as StaffRole)}
            disabled={busy || isSelf}
            className="rounded-md border border-line bg-bg px-2 py-1 text-xs disabled:opacity-50"
          >
            <option value="staff">Staff</option>
            <option value="owner">Owner</option>
          </select>
        </label>
        <div className="flex items-center justify-between gap-2 px-1 py-1.5">
          <span className="text-ink">Active</span>
          <ToggleSwitch checked={staff.is_active} onChange={handleToggleActive} disabled={busy || isSelf} label={`Toggle ${staff.name} active`} />
        </div>
        <button type="button" onClick={openEdit} className="rounded-md px-2 py-1.5 text-left text-ink hover:bg-bg">
          Edit name / email
        </button>
        {isSelf && <p className="px-1 pt-1 text-[11px] text-ink-soft">You can&apos;t change your own role or status — ask another owner.</p>}
      </div>
    ) : (
      <div className="flex flex-col gap-2">
        <label className="flex flex-col gap-1 text-xs text-ink-soft">
          Name
          <input value={editForm.name} onChange={(e) => setEditForm({ ...editForm, name: e.target.value })} className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm text-ink" />
        </label>
        <label className="flex flex-col gap-1 text-xs text-ink-soft">
          Email
          <input
            value={editForm.email}
            onChange={(e) => setEditForm({ ...editForm, email: e.target.value })}
            placeholder="(none)"
            className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm text-ink"
          />
        </label>
        <div className="flex gap-2">
          <button type="button" onClick={handleSaveEdit} disabled={busy || !editForm.name} className="rounded-md bg-accent px-3 py-1.5 text-xs font-semibold text-accent-ink disabled:opacity-50">
            {busy ? "Saving…" : "Save"}
          </button>
          <button type="button" onClick={() => setMode("menu")} className="rounded-md border border-line px-3 py-1.5 text-xs text-ink-soft">
            Cancel
          </button>
        </div>
      </div>
    );

  if (variant === "card") {
    return (
      <div className="border-t border-line pt-2">
        {menuBody}
        {error && <p className="mt-1 text-xs text-danger">{error}</p>}
      </div>
    );
  }

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        onClick={() => (open ? closeMenu() : setOpen(true))}
        className="flex h-7 w-7 items-center justify-center rounded-md text-ink-soft hover:bg-bg"
      >
        <MoreIcon />
      </button>
      {open &&
        pos &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            ref={panelRef}
            style={{ position: "fixed", top: pos.top, left: pos.left }}
            className="z-50 w-60 rounded-lg border border-line bg-surface p-3 text-sm shadow-lg"
          >
            {menuBody}
            {error && <p className="mt-1 text-xs text-danger">{error}</p>}
          </div>,
          document.body
        )}
    </>
  );
}

function MoreIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
      <circle cx="12" cy="5" r="1.6" />
      <circle cx="12" cy="12" r="1.6" />
      <circle cx="12" cy="19" r="1.6" />
    </svg>
  );
}
