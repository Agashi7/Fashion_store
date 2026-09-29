"use client";

import { useEffect, useMemo, useState } from "react";
import { Pagination } from "@/components/admin/Pagination";
import { StatCard } from "@/components/admin/StatCard";
import { ToggleSwitch } from "@/components/admin/ToggleSwitch";
import {
  createCategory,
  flattenCategoryTree,
  getAdminCategoryTree,
  listAdminProductsPage,
  updateCategory,
} from "@/lib/api/admin-catalog";
import type { CategoryCreateInput, CategoryTree, CategoryUpdateInput } from "@/lib/api/admin-catalog";
import { errorMessage } from "@/lib/api/error-message";

// Continued in the shell's own established visual language (no usable
// reference turned up — the searches for a categories/tree admin screen
// returned design-system articles and gated template galleries, not a
// live page to work from, unlike F35's and F36's demos).
//
// Two real bugs were found and fixed while building this, both in the
// backend, both reproduced against a live server first:
//   1. `/categories/tree` hardcodes `is_active` at every level. This
//      page read that endpoint *and* offered a deactivate toggle, so
//      disabling a category made it vanish from the only list the page
//      could see — a one-way door with no way to re-enable it. Same
//      shape as the `GET /products` gap F7 closed with
//      `GET /products/admin`; closed here with `GET /categories/admin`.
//   2. `update_category` set `parent_id` blind, with no cycle check.
//      This page newly exposes re-parenting for every category (the old
//      one only set a parent at creation time), which would have made
//      that reachable: pointing a category at itself or at one of its
//      own descendants detaches the whole branch from the tree. Guarded
//      server-side now, and the parent picker below also refuses to
//      offer a category's own subtree.
//
// The Tamil fields (`name_ta`, `description_ta`) are edited here and
// read back through `CategoryOut`; the public `/categories/tree` also
// takes `lang=ta` and falls back to English where a Tamil value is blank.

const PAGE_SIZE = 12;
const EMPTY_CREATE: CategoryCreateInput = { name: "", slug: "", parent_id: null, sort_order: 0, is_active: true };

const inputClass = "rounded-md border border-line bg-bg px-3 py-2 text-sm text-ink";

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1 text-xs text-ink-soft">
      {label}
      {children}
    </label>
  );
}

/** Every id in this category's own subtree, itself included — the set a
 * parent picker must never offer (see the cycle note above). */
function subtreeIds(node: CategoryTree): string[] {
  return [node.id, ...(node.children ?? []).flatMap(subtreeIds)];
}

export default function CategoriesPage() {
  const [tree, setTree] = useState<CategoryTree[] | null>(null);
  const [productCounts, setProductCounts] = useState<Record<string, number>>({});
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const [isAdding, setIsAdding] = useState(false);
  const [form, setForm] = useState<CategoryCreateInput>(EMPTY_CREATE);
  const [isSaving, setIsSaving] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Direct .then()/.catch() chain — calling a locally-declared async
  // function from an effect trips react-hooks/set-state-in-effect.
  useEffect(() => {
    getAdminCategoryTree()
      .then(setTree)
      .catch((err) => setError(errorMessage(err, "Could not load categories — you may not have permission.")));
  }, []);

  // Real per-category product counts. One `limit=1` call each, read off
  // the paginated endpoint's own `total` — the same cheap-count trick
  // F24's Catalog KPI row already uses, and exact regardless of how big
  // the catalog gets (unlike counting a single fetched page client-side).
  useEffect(() => {
    if (!tree) return;
    const ids = flattenCategoryTree(tree).map(({ node }) => node.id);
    let cancelled = false;
    Promise.all(
      ids.map((id) =>
        listAdminProductsPage({ categoryId: id, limit: 1 })
          .then((page) => [id, page.total] as const)
          .catch(() => [id, 0] as const)
      )
    ).then((entries) => {
      if (!cancelled) setProductCounts(Object.fromEntries(entries));
    });
    return () => {
      cancelled = true;
    };
  }, [tree]);

  const flat = useMemo(() => (tree ? flattenCategoryTree(tree) : null), [tree]);

  const kpis = useMemo(() => {
    if (!flat || !tree) return null;
    return {
      total: flat.length,
      topLevel: tree.length,
      active: flat.filter(({ node }) => node.is_active).length,
      disabled: flat.filter(({ node }) => !node.is_active).length,
    };
  }, [flat, tree]);

  // Search flattens the hierarchy on purpose: a name match deep in the
  // tree should be findable without expanding its ancestors, so matched
  // rows render at depth 0 rather than hiding under absent parents.
  const rows = useMemo(() => {
    if (!flat) return null;
    const q = search.trim().toLowerCase();
    if (!q) return flat;
    return flat
      .filter(({ node }) => node.name.toLowerCase().includes(q) || node.slug.toLowerCase().includes(q))
      .map(({ node }) => ({ node, depth: 0 }));
  }, [flat, search]);

  const pageSignature = search;
  const [pagedForSignature, setPagedForSignature] = useState(pageSignature);
  if (pagedForSignature !== pageSignature) {
    setPagedForSignature(pageSignature);
    setPage(0);
  }

  const totalPages = rows ? Math.max(1, Math.ceil(rows.length / PAGE_SIZE)) : 1;
  const pageRows = rows?.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE) ?? [];

  async function reload() {
    setTree(await getAdminCategoryTree());
  }

  async function handleAdd() {
    setIsSaving(true);
    setError(null);
    try {
      await createCategory({ ...form, parent_id: form.parent_id || null });
      setForm(EMPTY_CREATE);
      setIsAdding(false);
      await reload();
    } catch (err) {
      setError(errorMessage(err, "Could not create this category — check the slug is unique."));
    } finally {
      setIsSaving(false);
    }
  }

  return (
    // No page-level <h1> — the admin topbar already shows "Categories"
    // for this route (lib/admin/nav.ts's getPageTitle).
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <StatCard label="Total categories" value={kpis ? String(kpis.total) : "…"} />
        <StatCard label="Top level" value={kpis ? String(kpis.topLevel) : "…"} />
        <StatCard label="Active" value={kpis ? String(kpis.active) : "…"} />
        <StatCard label="Disabled" value={kpis ? String(kpis.disabled) : "…"} />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search by name or slug…"
          className="w-64 rounded-md border border-line bg-surface px-3 py-1.5 text-sm"
        />
        {tree !== null && (
          <button
            type="button"
            onClick={() => setIsAdding((v) => !v)}
            className="rounded-md bg-accent px-3 py-1.5 text-sm font-semibold text-accent-ink"
          >
            {isAdding ? "Cancel" : "+ Add category"}
          </button>
        )}
      </div>

      {isAdding && tree !== null && (
        <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Field label="Name">
              <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className={inputClass} />
            </Field>
            <Field label="Name (Tamil)">
              <input value={form.name_ta ?? ""} onChange={(e) => setForm({ ...form, name_ta: e.target.value || null })} className={inputClass} />
            </Field>
            <Field label="Slug">
              <input value={form.slug} onChange={(e) => setForm({ ...form, slug: e.target.value })} className={inputClass} />
            </Field>
            <Field label="Parent">
              <select value={form.parent_id ?? ""} onChange={(e) => setForm({ ...form, parent_id: e.target.value || null })} className={inputClass}>
                <option value="">— none (top level) —</option>
                {flat?.map(({ node, depth }) => (
                  <option key={node.id} value={node.id}>
                    {"— ".repeat(depth)}
                    {node.name}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Sort order">
              <input type="number" value={form.sort_order ?? 0} onChange={(e) => setForm({ ...form, sort_order: Number(e.target.value) })} className={inputClass} />
            </Field>
          </div>
          <button
            type="button"
            onClick={handleAdd}
            disabled={isSaving || !form.name || !form.slug}
            className="self-start rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink disabled:opacity-50"
          >
            {isSaving ? "Adding…" : "Add category"}
          </button>
        </div>
      )}

      {error && <p className="text-sm text-danger">{error}</p>}
      {rows === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {rows?.length === 0 && <p className="text-sm text-ink-soft">No categories match this search.</p>}

      {rows && rows.length > 0 && (
        <div className="rounded-lg border border-line bg-surface">
          <ul className="flex flex-col">
            {pageRows.map(({ node, depth }) => (
              <CategoryRow
                key={node.id}
                node={node}
                depth={depth}
                productCount={productCounts[node.id]}
                allCategories={flat ?? []}
                isEditing={editingId === node.id}
                onEdit={() => setEditingId(editingId === node.id ? null : node.id)}
                onSaved={reload}
              />
            ))}
          </ul>
          <Pagination page={page} totalPages={totalPages} onChange={setPage} totalItems={rows.length} pageSize={PAGE_SIZE} />
        </div>
      )}
    </div>
  );
}

function CategoryRow({
  node,
  depth,
  productCount,
  allCategories,
  isEditing,
  onEdit,
  onSaved,
}: {
  node: CategoryTree;
  depth: number;
  productCount: number | undefined;
  allCategories: { node: CategoryTree; depth: number }[];
  isEditing: boolean;
  onEdit: () => void;
  onSaved: () => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState({
    name: node.name,
    name_ta: node.name_ta ?? "",
    slug: node.slug,
    parent_id: node.parent_id ?? "",
    sort_order: node.sort_order,
    description: node.description ?? "",
    description_ta: node.description_ta ?? "",
    banner_image_url: node.banner_image_url ?? "",
    meta_title: node.meta_title ?? "",
    meta_description: node.meta_description ?? "",
  });

  // Never offer this category's own subtree as a parent — that's the
  // cycle the backend now rejects outright (see the file header).
  const ownSubtree = useMemo(() => new Set(subtreeIds(node)), [node]);

  function startEdit() {
    setForm({
      name: node.name,
      name_ta: node.name_ta ?? "",
      slug: node.slug,
      parent_id: node.parent_id ?? "",
      sort_order: node.sort_order,
      description: node.description ?? "",
      description_ta: node.description_ta ?? "",
      banner_image_url: node.banner_image_url ?? "",
      meta_title: node.meta_title ?? "",
      meta_description: node.meta_description ?? "",
    });
    setError(null);
    onEdit();
  }

  async function patch(input: CategoryUpdateInput, failure: string) {
    setBusy(true);
    setError(null);
    try {
      await updateCategory(node.id, input);
      await onSaved();
    } catch (err) {
      setError(errorMessage(err, failure));
    } finally {
      setBusy(false);
    }
  }

  async function handleSave() {
    await patch(
      {
        name: form.name,
        name_ta: form.name_ta || null,
        slug: form.slug,
        parent_id: form.parent_id || null,
        sort_order: form.sort_order,
        description: form.description || null,
        description_ta: form.description_ta || null,
        banner_image_url: form.banner_image_url || null,
        meta_title: form.meta_title || null,
        meta_description: form.meta_description || null,
      },
      "Could not save this category."
    );
  }

  return (
    <li className="border-b border-line last:border-0">
      <div className="flex flex-wrap items-center justify-between gap-2 p-3 text-sm">
        <div className="flex min-w-0 items-center gap-2" style={{ paddingLeft: depth * 20 }}>
          {depth > 0 && <span className="text-ink-soft">└</span>}
          <div className="flex min-w-0 flex-col">
            <span className="truncate text-ink">{node.name}</span>
            <span className="truncate font-mono text-[11px] text-ink-soft">/{node.slug}</span>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-xs text-ink-soft">{productCount == null ? "…" : `${productCount} product${productCount === 1 ? "" : "s"}`}</span>
          <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${node.is_active ? "bg-good-soft text-good" : "bg-danger/10 text-danger"}`}>
            {node.is_active ? "Active" : "Disabled"}
          </span>
          <ToggleSwitch
            checked={node.is_active}
            onChange={() => patch({ is_active: !node.is_active }, "Could not change this category's status.")}
            disabled={busy}
            label={`Toggle ${node.name} active`}
          />
          <button type="button" onClick={startEdit} className="rounded-md border border-line px-3 py-1.5 text-xs font-medium text-ink hover:border-accent hover:text-accent">
            {isEditing ? "Close" : "Edit"}
          </button>
        </div>
      </div>

      {isEditing && (
        <div className="flex flex-col gap-3 border-t border-line bg-bg p-4">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Field label="Name">
              <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className={inputClass} />
            </Field>
            <Field label="Slug">
              <input value={form.slug} onChange={(e) => setForm({ ...form, slug: e.target.value })} className={inputClass} />
            </Field>
            <Field label="Parent">
              <select value={form.parent_id} onChange={(e) => setForm({ ...form, parent_id: e.target.value })} className={inputClass}>
                <option value="">— none (top level) —</option>
                {allCategories
                  .filter(({ node: option }) => !ownSubtree.has(option.id))
                  .map(({ node: option, depth: optionDepth }) => (
                    <option key={option.id} value={option.id}>
                      {"— ".repeat(optionDepth)}
                      {option.name}
                    </option>
                  ))}
              </select>
            </Field>
            <Field label="Sort order">
              <input type="number" value={form.sort_order} onChange={(e) => setForm({ ...form, sort_order: Number(e.target.value) })} className={inputClass} />
            </Field>
            <div className="sm:col-span-2">
              <Field label="Name (Tamil)">
                <input value={form.name_ta} onChange={(e) => setForm({ ...form, name_ta: e.target.value })} className={inputClass} />
              </Field>
            </div>
            <div className="sm:col-span-2 lg:col-span-4">
              <Field label="Description">
                <input value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} className={inputClass} />
              </Field>
            </div>
            <div className="sm:col-span-2 lg:col-span-4">
              <Field label="Description (Tamil)">
                <input value={form.description_ta} onChange={(e) => setForm({ ...form, description_ta: e.target.value })} className={inputClass} />
              </Field>
            </div>
            <div className="sm:col-span-2">
              <Field label="Banner image URL">
                <input value={form.banner_image_url} onChange={(e) => setForm({ ...form, banner_image_url: e.target.value })} className={inputClass} />
              </Field>
            </div>
            <Field label="Meta title">
              <input value={form.meta_title} onChange={(e) => setForm({ ...form, meta_title: e.target.value })} className={inputClass} />
            </Field>
            <Field label="Meta description">
              <input value={form.meta_description} onChange={(e) => setForm({ ...form, meta_description: e.target.value })} className={inputClass} />
            </Field>
          </div>
          <div className="flex items-center gap-2">
            <button type="button" onClick={handleSave} disabled={busy || !form.name || !form.slug} className="rounded-md bg-accent px-4 py-2 text-xs font-semibold text-accent-ink disabled:opacity-50">
              {busy ? "Saving…" : "Save"}
            </button>
            <button type="button" onClick={onEdit} className="rounded-md border border-line px-4 py-2 text-xs text-ink-soft">
              Cancel
            </button>
          </div>
        </div>
      )}
      {error && <p className="px-3 pb-3 text-xs text-danger">{error}</p>}
    </li>
  );
}
