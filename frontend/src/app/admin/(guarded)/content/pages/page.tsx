"use client";

import { useEffect, useState } from "react";
import { ContentSubNav } from "@/components/admin/ContentSubNav";
import { SplitEditorLayout } from "@/components/admin/SplitEditorLayout";
import { createPage, listPagesAdmin, updatePage } from "@/lib/api/admin-cms";
import type { CmsPage, CmsPageCreateInput } from "@/lib/api/admin-cms";
import { errorMessage } from "@/lib/api/error-message";

const EMPTY: CmsPageCreateInput = { slug: "", title_en: "", title_ta: "", content_en: "", content_ta: "" };
type Lang = "en" | "ta";

// No DELETE endpoint exists for pages by design (see lib/api/admin-cms.ts)
// — this is create + edit only.
export default function CmsPagesPage() {
  const [pages, setPages] = useState<CmsPage[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedSlug, setSelectedSlug] = useState<string | "new" | null>(null);
  const [createForm, setCreateForm] = useState<CmsPageCreateInput>(EMPTY);
  const [isSaving, setIsSaving] = useState(false);

  useEffect(() => {
    listPagesAdmin()
      .then(setPages)
      .catch((err) => setError(errorMessage(err)));
  }, []);

  async function handleCreate() {
    setIsSaving(true);
    setError(null);
    try {
      const created = await createPage(createForm);
      setPages((prev) => (prev ? [created, ...prev] : [created]));
      setCreateForm(EMPTY);
      setSelectedSlug(created.slug);
    } catch (err) {
      setError(errorMessage(err, "Could not create this page — check the slug is unique."));
    } finally {
      setIsSaving(false);
    }
  }

  function handleSaved(updated: CmsPage) {
    setPages((prev) => prev?.map((p) => (p.id === updated.id ? updated : p)) ?? prev);
  }

  const selectedPage = selectedSlug && selectedSlug !== "new" ? (pages?.find((p) => p.slug === selectedSlug) ?? null) : null;

  return (
    // No page-level <h1> — the admin topbar already shows "Content" for
    // this route and its siblings (lib/admin/nav.ts's getPageTitle).
    <div className="flex flex-col gap-4">
      <ContentSubNav />

      {error && <p className="text-sm text-danger">{error}</p>}
      {pages === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}

      {pages && (
        <SplitEditorLayout
          sidebar={
            <>
              <button
                type="button"
                onClick={() => setSelectedSlug("new")}
                className="mb-1 rounded-md border border-accent px-3 py-1.5 text-sm font-medium text-accent"
              >
                + Add page
              </button>
              {pages.length === 0 && <p className="px-2 text-sm text-ink-soft">No pages yet.</p>}
              <ul className="flex flex-col gap-1">
                {pages.map((page) => (
                  <li key={page.id}>
                    <button
                      type="button"
                      onClick={() => setSelectedSlug(page.slug)}
                      className={`flex w-full flex-col items-start gap-0.5 rounded-md p-2 text-left text-sm ${
                        selectedSlug === page.slug ? "bg-accent/10" : "hover:bg-bg"
                      }`}
                    >
                      <span className="truncate text-ink">{page.title_en}</span>
                      <span className="text-xs text-ink-soft">/{page.slug}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </>
          }
        >
          {selectedSlug === "new" ? (
            <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
              <label className="flex flex-col gap-1.5 text-sm text-ink">
                Slug
                <input
                  value={createForm.slug}
                  onChange={(e) => setCreateForm({ ...createForm, slug: e.target.value })}
                  placeholder="e.g. shipping-policy"
                  className="rounded-md border border-line bg-bg px-3 py-2 font-mono"
                />
              </label>
              <label className="flex flex-col gap-1.5 text-sm text-ink">
                Title (English)
                <input value={createForm.title_en} onChange={(e) => setCreateForm({ ...createForm, title_en: e.target.value })} className="rounded-md border border-line bg-bg px-3 py-2" />
              </label>
              <label className="flex flex-col gap-1.5 text-sm text-ink">
                Content (English)
                <textarea
                  value={createForm.content_en}
                  onChange={(e) => setCreateForm({ ...createForm, content_en: e.target.value })}
                  rows={6}
                  className="rounded-md border border-line bg-bg px-3 py-2"
                />
              </label>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={handleCreate}
                  disabled={isSaving || !createForm.slug || !createForm.title_en || !createForm.content_en}
                  className="rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink disabled:opacity-50"
                >
                  {isSaving ? "Creating…" : "Create page"}
                </button>
                <button type="button" onClick={() => setSelectedSlug(null)} className="rounded-md border border-line px-4 py-2 text-sm text-ink-soft">
                  Cancel
                </button>
              </div>
            </div>
          ) : selectedPage ? (
            <PageEditor key={selectedPage.id} page={selectedPage} onSaved={handleSaved} />
          ) : (
            <div className="flex h-64 items-center justify-center rounded-lg border border-dashed border-line text-sm text-ink-soft">
              Select a page to edit, or add a new one.
            </div>
          )}
        </SplitEditorLayout>
      )}
    </div>
  );
}

// Renders exactly what the storefront's own `(shop)/pages/[slug]` view
// renders — same font-serif h1 + whitespace-pre-line body, so this is a
// genuine preview of the real page, not an approximation. Content is
// always plain text, never HTML, matching the storefront's own
// deliberate choice not to interpret markup a staff member typed.
function PagePreview({ title, content, lang }: { title: string; content: string; lang: Lang }) {
  return (
    <div className="rounded-lg border border-line bg-bg p-6">
      <span className="mb-3 inline-block rounded-full bg-black/40 px-2 py-0.5 text-[10px] font-medium uppercase tracking-wide text-white">Preview</span>
      {title || content ? (
        <>
          <h1 className="font-serif text-3xl font-semibold text-ink">{title || "Untitled page"}</h1>
          <div className="mt-4 whitespace-pre-line text-sm leading-relaxed text-ink-soft">
            {content || (lang === "ta" ? "No Tamil content yet." : "No content yet.")}
          </div>
        </>
      ) : (
        <p className="text-sm text-ink-soft">Nothing to preview yet.</p>
      )}
    </div>
  );
}

function PageEditor({ page, onSaved }: { page: CmsPage; onSaved: (updated: CmsPage) => void }) {
  const [titleEn, setTitleEn] = useState(page.title_en);
  const [contentEn, setContentEn] = useState(page.content_en);
  const [titleTa, setTitleTa] = useState(page.title_ta ?? "");
  const [contentTa, setContentTa] = useState(page.content_ta ?? "");
  const [previewLang, setPreviewLang] = useState<Lang>("en");
  const [isSaving, setIsSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSave() {
    setIsSaving(true);
    setError(null);
    setSaved(false);
    try {
      const updated = await updatePage(page.slug, { title_en: titleEn, content_en: contentEn, title_ta: titleTa || null, content_ta: contentTa || null });
      onSaved(updated);
      setSaved(true);
    } catch (err) {
      setError(errorMessage(err, "Could not save this page."));
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center justify-between gap-2">
        <span className="font-mono text-xs text-ink-soft">/{page.slug}</span>
        <div className="flex gap-1 rounded-md border border-line p-0.5">
          {(["en", "ta"] as const).map((lang) => (
            <button
              key={lang}
              type="button"
              onClick={() => setPreviewLang(lang)}
              className={`rounded px-2.5 py-1 text-xs font-medium ${previewLang === lang ? "bg-accent text-accent-ink" : "text-ink-soft hover:text-ink"}`}
            >
              {lang === "en" ? "English" : "Tamil"}
            </button>
          ))}
        </div>
      </div>

      <PagePreview title={previewLang === "en" ? titleEn : titleTa} content={previewLang === "en" ? contentEn : contentTa} lang={previewLang} />

      <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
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
    </div>
  );
}
