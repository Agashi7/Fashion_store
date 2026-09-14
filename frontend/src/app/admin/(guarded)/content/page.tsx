"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { createBanner, deleteBanner, listBannersAdmin, updateBanner } from "@/lib/api/admin-cms";
import type { Banner, BannerCreateInput } from "@/lib/api/admin-cms";
import { errorMessage } from "@/lib/api/error-message";

// Datetime-local inputs work in the browser's local time and have no
// seconds/timezone suffix; the backend wants an ISO datetime. new
// Date(value).toISOString() round-trips it correctly either way.
function toIsoOrNull(localValue: string): string | null {
  return localValue ? new Date(localValue).toISOString() : null;
}
function toLocalInputValue(iso: string): string {
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

const emptyForm = (): BannerCreateInput => ({
  image_url: "",
  link_url: "",
  title: "",
  start_date: new Date().toISOString(),
  end_date: new Date(Date.now() + 30 * 24 * 60 * 60 * 1000).toISOString(),
  sort_order: 0,
  is_active: true,
});

export default function ContentPage() {
  const [banners, setBanners] = useState<Banner[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isAdding, setIsAdding] = useState(false);
  const [form, setForm] = useState<BannerCreateInput>(emptyForm());
  const [isSaving, setIsSaving] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  async function load() {
    setBanners(await listBannersAdmin());
  }

  useEffect(() => {
    listBannersAdmin()
      .then(setBanners)
      .catch((err) => setError(errorMessage(err)));
  }, []);

  async function handleAdd() {
    setIsSaving(true);
    setError(null);
    try {
      await createBanner(form);
      setForm(emptyForm());
      setIsAdding(false);
      await load();
    } catch (err) {
      setError(errorMessage(err, "Could not create this banner."));
    } finally {
      setIsSaving(false);
    }
  }

  async function handleToggleActive(banner: Banner) {
    setBusyId(banner.id);
    try {
      await updateBanner(banner.id, { is_active: !banner.is_active });
      await load();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusyId(null);
    }
  }

  async function handleDelete(banner: Banner) {
    setBusyId(banner.id);
    try {
      await deleteBanner(banner.id);
      await load();
    } catch (err) {
      setError(errorMessage(err, "Could not delete this banner."));
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="flex max-w-2xl flex-col gap-4">
      <div className="flex items-center justify-between">
        <h1 className="text-lg font-semibold text-ink">Banners</h1>
        <div className="flex items-center gap-4">
          <Link href="/admin/content/pages" className="text-sm text-accent underline">
            Policy pages →
          </Link>
          <Link href="/admin/content/messages" className="text-sm text-accent underline">
            Contact messages →
          </Link>
        </div>
      </div>

      {error && <p className="text-sm text-danger">{error}</p>}
      {banners === null && !error && <p className="text-sm text-ink-soft">Loading…</p>}
      {banners?.length === 0 && <p className="text-sm text-ink-soft">No banners yet.</p>}

      <ul className="flex flex-col gap-3">
        {banners?.map((banner) => (
          <li key={banner.id} className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-4 text-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-col gap-0.5">
                <span className="text-ink">{banner.title}</span>
                <span className="text-xs text-ink-soft">
                  {new Date(banner.start_date).toLocaleDateString("en-IN")} – {new Date(banner.end_date).toLocaleDateString("en-IN")}
                  {banner.link_url ? ` · links to ${banner.link_url}` : ""}
                </span>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => handleToggleActive(banner)}
                  disabled={busyId === banner.id}
                  className={`rounded-full px-2.5 py-1 text-xs ${banner.is_active ? "bg-good-soft text-good" : "bg-danger/10 text-danger"}`}
                >
                  {banner.is_active ? "Active" : "Disabled"}
                </button>
                <button type="button" onClick={() => handleDelete(banner)} disabled={busyId === banner.id} className="text-xs text-danger underline">
                  Delete
                </button>
              </div>
            </div>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={banner.image_url} alt="" className="h-20 w-full rounded-md border border-line object-cover" />
          </li>
        ))}
      </ul>

      {isAdding ? (
        <div className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
          <input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} placeholder="Title" className="rounded-md border border-line bg-bg px-3 py-2 text-sm" />
          <input value={form.image_url} onChange={(e) => setForm({ ...form, image_url: e.target.value })} placeholder="Image URL (e.g. a Cloudinary link)" className="rounded-md border border-line bg-bg px-3 py-2 text-sm" />
          <input value={form.link_url ?? ""} onChange={(e) => setForm({ ...form, link_url: e.target.value })} placeholder="Link URL (optional)" className="rounded-md border border-line bg-bg px-3 py-2 text-sm" />
          <div className="flex gap-2">
            <label className="flex flex-1 flex-col gap-1 text-xs text-ink-soft">
              Starts
              <input type="datetime-local" value={toLocalInputValue(form.start_date)} onChange={(e) => setForm({ ...form, start_date: toIsoOrNull(e.target.value) ?? form.start_date })} className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm" />
            </label>
            <label className="flex flex-1 flex-col gap-1 text-xs text-ink-soft">
              Ends
              <input type="datetime-local" value={toLocalInputValue(form.end_date)} onChange={(e) => setForm({ ...form, end_date: toIsoOrNull(e.target.value) ?? form.end_date })} className="rounded-md border border-line bg-bg px-2 py-1.5 text-sm" />
            </label>
          </div>
          <div className="flex gap-2">
            <button type="button" onClick={handleAdd} disabled={isSaving || !form.title || !form.image_url} className="rounded-md bg-accent px-4 py-2 text-sm font-semibold text-accent-ink disabled:opacity-50">
              {isSaving ? "Adding…" : "Add banner"}
            </button>
            <button type="button" onClick={() => setIsAdding(false)} className="rounded-md border border-line px-4 py-2 text-sm text-ink-soft">
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <button type="button" onClick={() => setIsAdding(true)} className="self-start rounded-md border border-accent px-4 py-2 text-sm font-medium text-accent">
          + Add banner
        </button>
      )}
    </div>
  );
}
