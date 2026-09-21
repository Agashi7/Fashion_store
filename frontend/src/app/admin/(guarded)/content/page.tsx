"use client";

import { useEffect, useState } from "react";
import { ContentSubNav } from "@/components/admin/ContentSubNav";
import { SplitEditorLayout } from "@/components/admin/SplitEditorLayout";
import { Thumb } from "@/components/admin/Thumb";
import { createBanner, deleteBanner, listBannersAdmin, updateBanner } from "@/lib/api/admin-cms";
import type { Banner, BannerCreateInput, BannerUpdateInput } from "@/lib/api/admin-cms";
import { errorMessage } from "@/lib/api/error-message";

// Design reference: a user-provided screenshot of Shopify's visual
// theme editor — a drag-and-drop section/block builder with a live
// storefront canvas, undo/redo, and an "Add block" section tree. This
// store's real Content module has none of that behind it (no sections,
// no blocks, no theme history) — it's Banners + Policy Pages + Contact
// Messages CRUD. Per the user's own explicit choice (asked up front,
// since faking a page builder with nothing real behind it would betray
// the "never fabricate" rule), this borrows only the reference's real,
// buildable spirit: a two-pane "pick an item, see it live" layout,
// where the "live" half is a real preview built from the exact fields
// being edited, not a fake canvas.
function toIsoOrNull(localValue: string): string | null {
  return localValue ? new Date(localValue).toISOString() : null;
}
function toLocalInputValue(iso: string): string {
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
const DATE = (iso: string) => new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });

type BannerForm = { title: string; image_url: string; link_url: string; start_date: string; end_date: string; is_active: boolean };

function emptyForm(): BannerForm {
  return {
    title: "",
    image_url: "",
    link_url: "",
    start_date: new Date().toISOString(),
    end_date: new Date(Date.now() + 30 * 24 * 60 * 60 * 1000).toISOString(),
    is_active: true,
  };
}
function formFrom(banner: Banner): BannerForm {
  return {
    title: banner.title,
    image_url: banner.image_url,
    link_url: banner.link_url ?? "",
    start_date: banner.start_date,
    end_date: banner.end_date,
    is_active: banner.is_active,
  };
}

export default function ContentBannersPage() {
  const [banners, setBanners] = useState<Banner[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | "new" | null>(null);

  useEffect(() => {
    listBannersAdmin()
      .then(setBanners)
      .catch((err) => setError(errorMessage(err)));
  }, []);

  const selectedBanner = selectedId && selectedId !== "new" ? (banners?.find((b) => b.id === selectedId) ?? null) : null;

  function handleSaved(updated: Banner) {
    setBanners((prev) => {
      if (!prev) return prev;
      const exists = prev.some((b) => b.id === updated.id);
      return exists ? prev.map((b) => (b.id === updated.id ? updated : b)) : [updated, ...prev];
    });
    setSelectedId(updated.id);
  }
  function handleDeleted(bannerId: string) {
    setBanners((prev) => prev?.filter((b) => b.id !== bannerId) ?? prev);
    setSelectedId(null);
  }

  return (
    // No page-level <h1> — the admin topbar already shows "Content" for
    // this route and its siblings (lib/admin/nav.ts's getPageTitle).
    <div className="flex flex-col gap-4">
      <ContentSubNav />

      {error && <p className="text-sm text-danger">{error}</p>}
      {banners === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}

      {banners && (
        <SplitEditorLayout
          sidebar={
            <>
              <button
                type="button"
                onClick={() => setSelectedId("new")}
                className="mb-1 rounded-md border border-accent px-3 py-1.5 text-sm font-medium text-accent"
              >
                + Add banner
              </button>
              {banners.length === 0 && <p className="px-2 text-sm text-ink-soft">No banners yet.</p>}
              <ul className="flex flex-col gap-1">
                {banners.map((banner) => (
                  <li key={banner.id}>
                    <button
                      type="button"
                      onClick={() => setSelectedId(banner.id)}
                      className={`flex w-full items-center gap-2 rounded-md p-2 text-left text-sm ${
                        selectedId === banner.id ? "bg-accent/10" : "hover:bg-bg"
                      }`}
                    >
                      <Thumb url={banner.image_url} alt={banner.title} size={36} />
                      <div className="flex min-w-0 flex-1 flex-col">
                        <span className="truncate text-ink">{banner.title}</span>
                        <span className="text-xs text-ink-soft">
                          {DATE(banner.start_date)} – {DATE(banner.end_date)}
                        </span>
                      </div>
                      <span className={`h-2 w-2 shrink-0 rounded-full ${banner.is_active ? "bg-good" : "bg-danger"}`} title={banner.is_active ? "Active" : "Disabled"} />
                    </button>
                  </li>
                ))}
              </ul>
            </>
          }
        >
          {selectedId === "new" ? (
            <BannerEditor key="new" banner={null} onSaved={handleSaved} onDeleted={handleDeleted} />
          ) : selectedBanner ? (
            <BannerEditor key={selectedBanner.id} banner={selectedBanner} onSaved={handleSaved} onDeleted={handleDeleted} />
          ) : (
            <div className="flex h-64 items-center justify-center rounded-lg border border-dashed border-line text-sm text-ink-soft">
              Select a banner to edit, or add a new one.
            </div>
          )}
        </SplitEditorLayout>
      )}
    </div>
  );
}

function BannerPreview({ title, imageUrl }: { title: string; imageUrl: string }) {
  // A staff member pastes a URL here by hand, so a typo'd or dead one is
  // the expected case, not the exotic one — and this preview exists
  // precisely to show them what shoppers will get. Falling back to the
  // same "No image yet" panel tells them the URL doesn't resolve (F40);
  // a broken-image glyph looks like the preview itself is broken.
  const [failedSrc, setFailedSrc] = useState<string | null>(null);
  const showImage = Boolean(imageUrl) && failedSrc !== imageUrl;

  return (
    <div className="relative h-56 w-full overflow-hidden rounded-xl bg-line">
      {showImage ? (
        // Arbitrary staff-entered URLs (any Cloudinary/CDN host), same
        // reason the original Banners page used a plain <img> here too
        // rather than next/image's configured-remote-hosts allowlist.
        // eslint-disable-next-line @next/next/no-img-element
        <img src={imageUrl} alt="" onError={() => setFailedSrc(imageUrl)} className="h-full w-full object-cover" />
      ) : (
        <div className="flex h-full items-center justify-center text-sm text-ink-soft">No image yet</div>
      )}
      <span className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/55 to-transparent p-4 text-sm tracking-wide text-white">
        {title || "Banner title"}
      </span>
      <span className="absolute left-3 top-3 rounded-full bg-black/40 px-2 py-0.5 text-[10px] font-medium uppercase tracking-wide text-white">
        Preview
      </span>
    </div>
  );
}

function BannerEditor({
  banner,
  onSaved,
  onDeleted,
}: {
  banner: Banner | null;
  onSaved: (updated: Banner) => void;
  onDeleted: (bannerId: string) => void;
}) {
  const [form, setForm] = useState<BannerForm>(banner ? formFrom(banner) : emptyForm());
  const [isSaving, setIsSaving] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSave() {
    setIsSaving(true);
    setError(null);
    try {
      if (banner) {
        const payload: BannerUpdateInput = {
          title: form.title,
          image_url: form.image_url,
          link_url: form.link_url || null,
          start_date: form.start_date,
          end_date: form.end_date,
          is_active: form.is_active,
        };
        onSaved(await updateBanner(banner.id, payload));
      } else {
        const payload: BannerCreateInput = {
          title: form.title,
          image_url: form.image_url,
          link_url: form.link_url || null,
          start_date: form.start_date,
          end_date: form.end_date,
          is_active: form.is_active,
          sort_order: 0,
        };
        onSaved(await createBanner(payload));
      }
    } catch (err) {
      setError(errorMessage(err, "Could not save this banner."));
    } finally {
      setIsSaving(false);
    }
  }

  async function handleDelete() {
    if (!banner) return;
    setIsDeleting(true);
    setError(null);
    try {
      await deleteBanner(banner.id);
      onDeleted(banner.id);
    } catch (err) {
      setError(errorMessage(err, "Could not delete this banner."));
      setIsDeleting(false);
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <BannerPreview title={form.title} imageUrl={form.image_url} />

      <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
        <label className="flex flex-col gap-1.5 text-sm text-ink">
          Title
          <input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} className="rounded-md border border-line bg-bg px-3 py-2" />
        </label>
        <label className="flex flex-col gap-1.5 text-sm text-ink">
          Image URL (e.g. a Cloudinary link)
          <input value={form.image_url} onChange={(e) => setForm({ ...form, image_url: e.target.value })} className="rounded-md border border-line bg-bg px-3 py-2" />
        </label>
        <label className="flex flex-col gap-1.5 text-sm text-ink">
          Link URL (optional)
          <input value={form.link_url} onChange={(e) => setForm({ ...form, link_url: e.target.value })} className="rounded-md border border-line bg-bg px-3 py-2" />
        </label>
        <div className="flex flex-wrap gap-2">
          <label className="flex min-w-[180px] flex-1 flex-col gap-1 text-xs text-ink-soft">
            Starts
            <input
              type="datetime-local"
              value={toLocalInputValue(form.start_date)}
              onChange={(e) => setForm({ ...form, start_date: toIsoOrNull(e.target.value) ?? form.start_date })}
              className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
            />
          </label>
          <label className="flex min-w-[180px] flex-1 flex-col gap-1 text-xs text-ink-soft">
            Ends
            <input
              type="datetime-local"
              value={toLocalInputValue(form.end_date)}
              onChange={(e) => setForm({ ...form, end_date: toIsoOrNull(e.target.value) ?? form.end_date })}
              className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm"
            />
          </label>
        </div>
        <button
          type="button"
          onClick={() => setForm({ ...form, is_active: !form.is_active })}
          className={`self-start rounded-full px-2.5 py-1 text-xs ${form.is_active ? "bg-good-soft text-good" : "bg-danger/10 text-danger"}`}
        >
          {form.is_active ? "Active" : "Disabled"}
        </button>

        {error && <p className="text-sm text-danger">{error}</p>}

        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={handleSave}
            disabled={isSaving || !form.title || !form.image_url}
            className="rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink disabled:opacity-50"
          >
            {isSaving ? "Saving…" : banner ? "Save changes" : "Create banner"}
          </button>
          {banner && (
            <button type="button" onClick={handleDelete} disabled={isDeleting} className="text-sm text-danger underline disabled:opacity-50">
              {isDeleting ? "Deleting…" : "Delete banner"}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
