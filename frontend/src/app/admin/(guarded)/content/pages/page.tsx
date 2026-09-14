"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { createPage, listPagesAdmin, updatePage } from "@/lib/api/admin-cms";
import type { CmsPage, CmsPageCreateInput } from "@/lib/api/admin-cms";
import { errorMessage } from "@/lib/api/error-message";

const EMPTY: CmsPageCreateInput = { slug: "", title_en: "", title_ta: "", content_en: "", content_ta: "" };

// No DELETE endpoint exists for pages by design (see lib/api/admin-cms.ts)
// — this is create + edit only.
export default function CmsPagesPage() {
  const [pages, setPages] = useState<CmsPage[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedSlug, setSelectedSlug] = useState<string | null>(null);
  const [isCreating, setIsCreating] = useState(false);
  const [createForm, setCreateForm] = useState<CmsPageCreateInput>(EMPTY);
  const [isSaving, setIsSaving] = useState(false);

  async function load() {
    setPages(await listPagesAdmin());
  }

  useEffect(() => {
    listPagesAdmin()
      .then(setPages)
      .catch((err) => setError(errorMessage(err)));
  }, []);

  async function handleCreate() {
    setIsSaving(true);
    setError(null);
    try {
      await createPage(createForm);
      setCreateForm(EMPTY);
      setIsCreating(false);
      await load();
    } catch (err) {
      setError(errorMessage(err, "Could not create this page — check the slug is unique."));
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <div className="flex max-w-2xl flex-col gap-4">
      <div className="flex items-center justify-between">
        <h1 className="text-lg font-semibold text-ink">Policy pages</h1>
        <div className="flex items-center gap-4">
          <Link href="/admin/content" className="text-sm text-accent underline">
            ← Banners
          </Link>
          <Link href="/admin/content/messages" className="text-sm text-accent underline">
            Contact messages →
          </Link>
        </div>
      </div>

      {error && <p className="text-sm text-danger">{error}</p>}
      {pages === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}

      <ul className="flex flex-col gap-2">
        {pages?.map((page) => (
          <li key={page.id}>
            <button
              type="button"
              onClick={() => setSelectedSlug(selectedSlug === page.slug ? null : page.slug)}
              className={`flex w-full items-center justify-between rounded-lg border p-3 text-left text-sm ${
                selectedSlug === page.slug ? "border-accent" : "border-line bg-surface hover:border-accent"
              }`}
            >
              <span className="text-ink">{page.title_en}</span>
              <span className="text-xs text-ink-soft">/{page.slug}</span>
            </button>
            {selectedSlug === page.slug && <PageEditForm page={page} onSaved={load} />}
          </li>
        ))}
      </ul>

      {isCreating ? (
        <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
          <input value={createForm.slug} onChange={(e) => setCreateForm({ ...createForm, slug: e.target.value })} placeholder="Slug (e.g. shipping-policy)" className="rounded-md border border-line bg-bg px-3 py-2 text-sm font-mono" />
          <input value={createForm.title_en} onChange={(e) => setCreateForm({ ...createForm, title_en: e.target.value })} placeholder="Title (English)" className="rounded-md border border-line bg-bg px-3 py-2 text-sm" />
          <textarea value={createForm.content_en} onChange={(e) => setCreateForm({ ...createForm, content_en: e.target.value })} placeholder="Content (English)" rows={5} className="rounded-md border border-line bg-bg px-3 py-2 text-sm" />
          <div className="flex gap-2">
            <button type="button" onClick={handleCreate} disabled={isSaving || !createForm.slug || !createForm.title_en || !createForm.content_en} className="rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink disabled:opacity-50">
              {isSaving ? "Creating…" : "Create page"}
            </button>
            <button type="button" onClick={() => setIsCreating(false)} className="rounded-md border border-line px-4 py-2 text-sm text-ink-soft">
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <button type="button" onClick={() => setIsCreating(true)} className="self-start rounded-md border border-accent px-4 py-2 text-sm font-medium text-accent">
          + Add page
        </button>
      )}
    </div>
  );
}

function PageEditForm({ page, onSaved }: { page: CmsPage; onSaved: () => Promise<void> }) {
  const [titleEn, setTitleEn] = useState(page.title_en);
  const [contentEn, setContentEn] = useState(page.content_en);
  const [titleTa, setTitleTa] = useState(page.title_ta ?? "");
  const [contentTa, setContentTa] = useState(page.content_ta ?? "");
  const [isSaving, setIsSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Render-time reseed if a different page gets selected while this
  // form is mounted — same pattern as the catalog product form.
  const [seededFor, setSeededFor] = useState(page.id);
  if (seededFor !== page.id) {
    setSeededFor(page.id);
    setTitleEn(page.title_en);
    setContentEn(page.content_en);
    setTitleTa(page.title_ta ?? "");
    setContentTa(page.content_ta ?? "");
  }

  async function handleSave() {
    setIsSaving(true);
    setError(null);
    setSaved(false);
    try {
      await updatePage(page.slug, { title_en: titleEn, content_en: contentEn, title_ta: titleTa || null, content_ta: contentTa || null });
      await onSaved();
      setSaved(true);
    } catch (err) {
      setError(errorMessage(err, "Could not save this page."));
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <div className="mt-2 flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
      <label className="flex flex-col gap-1.5 text-sm text-ink">
        Title (English)
        <input value={titleEn} onChange={(e) => setTitleEn(e.target.value)} className="rounded-md border border-line bg-bg px-3 py-2" />
      </label>
      <label className="flex flex-col gap-1.5 text-sm text-ink">
        Content (English)
        <textarea value={contentEn} onChange={(e) => setContentEn(e.target.value)} rows={6} className="rounded-md border border-line bg-bg px-3 py-2" />
      </label>
      <label className="flex flex-col gap-1.5 text-sm text-ink">
        Title (Tamil, optional)
        <input value={titleTa} onChange={(e) => setTitleTa(e.target.value)} className="rounded-md border border-line bg-bg px-3 py-2" />
      </label>
      <label className="flex flex-col gap-1.5 text-sm text-ink">
        Content (Tamil, optional)
        <textarea value={contentTa} onChange={(e) => setContentTa(e.target.value)} rows={6} className="rounded-md border border-line bg-bg px-3 py-2" />
      </label>
      <div className="flex items-center gap-3">
        <button type="button" onClick={handleSave} disabled={isSaving} className="self-start rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink disabled:opacity-50">
          {isSaving ? "Saving…" : "Save changes"}
        </button>
        {saved && !error && <span className="text-sm text-good">Saved.</span>}
      </div>
      {error && <p className="text-sm text-danger">{error}</p>}
    </div>
  );
}
