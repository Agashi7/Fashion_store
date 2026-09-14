/**
 * Public storefront settings (F19) — `GET /settings/public` is a
 * narrow, safe subset of the Owner-only `/settings` (see admin-settings.ts):
 * just enough for the Contact page and its Google Maps embed, never the
 * GST number or masked bank details the full row also carries.
 *
 * Same plain-`fetch` + `revalidate` idiom as catalog.ts/banners.ts.
 */
import type { ApiComponents } from "@/lib/api";

const API_BASE_URL = `${process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000"}/api/v1`;
const REVALIDATE_SECONDS = 60;

export type StoreContact = ApiComponents["schemas"]["StoreContactPublicOut"];

export async function getPublicStoreContact(): Promise<StoreContact> {
  const res = await fetch(`${API_BASE_URL}/settings/public`, { next: { revalidate: REVALIDATE_SECONDS } });
  if (!res.ok) throw new Error(`GET /settings/public failed: ${res.status}`);
  return res.json() as Promise<StoreContact>;
}
