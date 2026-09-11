"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { createCategory, flattenCategoryTree, getCategoryTree, updateCategory } from "@/lib/api/admin-catalog";
import type { CategoryCreateInput, CategoryTree } from "@/lib/api/admin-catalog";
import { errorMessage } from "@/lib/api/error-message";

const EMPTY: CategoryCreateInput = { name: "", slug: "", parent_id: null, sort_order: 0, is_active: true };

export default function CategoriesPage() {
  const [tree, setTree] = useState<CategoryTree[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isAdding, setIsAdding] = useState(false);
  const [form, setForm] = useState<CategoryCreateInput>(EMPTY);
  const [isSaving, setIsSaving] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  async function load() {
    try {
      setTree(await getCategoryTree());
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  useEffect(() => {
    getCategoryTree()
      .then(setTree)
      .catch((err) => setError(errorMessage(err)));
  }, []);

  async function handleAdd() {
    setIsSaving(true);
    setError(null);
    try {
      await createCategory(form);
      setForm(EMPTY);
      setIsAdding(false);
      await load();
    } catch (err) {
      setError(errorMessage(err, "Could not create this category — check the slug is unique."));
    } finally {
      setIsSaving(false);
    }
  }

  async function handleToggleActive(id: string, isActive: boolean) {
    setBusyId(id);
    try {
      await updateCategory(id, { is_active: !isActive });
      await load();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyId(null);
    }
  }

  const rows = tree ? flattenCategoryTree(tree) : [];

  return (
    <div className="flex max-w-2xl flex-col gap-4">
      <div className="flex items-center justify-between">
        <h1 className="text-lg font-semibold text-ink">Categories</h1>
        <Link href="/admin/catalog" className="text-sm text-accent underline">
          ← Back to catalog
        </Link>
      </div>

      {error && <p className="text-sm text-danger">{error}</p>}
      {tree === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}

      <ul className="flex flex-col gap-2">
        {rows.map(({ node, depth }) => (
          <li
            key={node.id}
            style={{ marginLeft: depth * 20 }}
            className="flex items-center justify-between rounded-lg border border-line bg-surface p-3 text-sm"
          >
            <div className="flex flex-col gap-0.5">
              <span className="text-ink">{node.name}</span>
              <span className="text-xs text-ink-soft">/{node.slug}</span>
            </div>
            <button
              type="button"
              onClick={() => handleToggleActive(node.id, node.is_active)}
              disabled={busyId === node.id}
              className={`rounded-full px-2.5 py-1 text-xs ${node.is_active ? "bg-good-soft text-good" : "bg-danger/10 text-danger"}`}
            >
              {node.is_active ? "Active" : "Disabled"}
            </button>
          </li>
        ))}
      </ul>

      {isAdding ? (
        <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
          <input
            value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })}
            placeholder="Name"
            className="rounded-md border border-line bg-bg px-3 py-2 text-sm"
          />
          <input
            value={form.slug}
            onChange={(e) => setForm({ ...form, slug: e.target.value })}
            placeholder="Slug"
            className="rounded-md border border-line bg-bg px-3 py-2 text-sm"
          />
          <select
            value={form.parent_id ?? ""}
            onChange={(e) => setForm({ ...form, parent_id: e.target.value || null })}
            className="rounded-md border border-line bg-bg px-3 py-2 text-sm"
          >
            <option value="">No parent (top level)</option>
            {rows.map(({ node, depth }) => (
              <option key={node.id} value={node.id}>
                {"—".repeat(depth)} {node.name}
              </option>
            ))}
          </select>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={handleAdd}
              disabled={isSaving || !form.name || !form.slug}
              className="rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink disabled:opacity-50"
            >
              {isSaving ? "Adding…" : "Add category"}
            </button>
            <button type="button" onClick={() => setIsAdding(false)} className="rounded-md border border-line px-4 py-2 text-sm text-ink-soft">
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <button
          type="button"
          onClick={() => setIsAdding(true)}
          className="self-start rounded-md border border-accent px-4 py-2 text-sm font-medium text-accent"
        >
          + Add category
        </button>
      )}
    </div>
  );
}
