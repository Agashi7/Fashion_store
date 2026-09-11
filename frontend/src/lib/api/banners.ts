/**
 * Public storefront banners — Module 7.1. `GET /banners` (no auth) is
 * already filtered server-side to `is_active` rows within their
 * `start_date`/`end_date` window and ordered by `sort_order`
 * (cms/service.py::list_active_banners) — nothing left for the caller
 * to filter or sort. Same plain-`fetch` + `revalidate` idiom as
 * catalog.ts, since this is public Server Component data too.
 */
import type { ApiComponents } from "@/lib/api";

const API_BASE_URL = `${process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000"}/api/v1`;
const REVALIDATE_SECONDS = 60;

export type Banner = ApiComponents["schemas"]["BannerOut"];

export async function listActiveBanners(): Promise<Banner[]> {
  const res = await fetch(`${API_BASE_URL}/banners`, { next: { revalidate: REVALIDATE_SECONDS } });
  if (!res.ok) {
    throw new Error(`GET /banners failed: ${res.status}`);
  }
  return res.json() as Promise<Banner[]>;
}
