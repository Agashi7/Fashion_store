/** Content & Marketing — Module 7 (WP17). `require_any_staff`
 * throughout: running a festival banner or fixing a typo on a policy
 * page is day-to-day content upkeep, not a financial action. */
import { staffApi } from "@/lib/api";
import type { ApiComponents } from "@/lib/api";

export type Banner = ApiComponents["schemas"]["BannerOut"];
export type BannerCreateInput = ApiComponents["schemas"]["BannerCreateIn"];
export type BannerUpdateInput = ApiComponents["schemas"]["BannerUpdateIn"];
export type CmsPage = ApiComponents["schemas"]["CmsPageAdminOut"];
export type CmsPageCreateInput = ApiComponents["schemas"]["CmsPageCreateIn"];
export type CmsPageUpdateInput = ApiComponents["schemas"]["CmsPageUpdateIn"];
export type ContactMessage = ApiComponents["schemas"]["ContactMessageOut"];

// --- Banners ---

export async function listBannersAdmin(): Promise<Banner[]> {
  const { data } = await staffApi.get<Banner[]>("/banners/admin");
  return data;
}

export async function createBanner(input: BannerCreateInput): Promise<Banner> {
  const { data } = await staffApi.post<Banner>("/banners/admin", input);
  return data;
}

export async function updateBanner(bannerId: string, input: BannerUpdateInput): Promise<Banner> {
  const { data } = await staffApi.patch<Banner>(`/banners/admin/${bannerId}`, input);
  return data;
}

export async function deleteBanner(bannerId: string): Promise<void> {
  await staffApi.delete(`/banners/admin/${bannerId}`);
}

// --- Static policy pages ---
// No DELETE on pages by design (backend comment: an owner could
// otherwise remove a launch-readiness policy page by accident) — the
// admin UI only ever offers create/edit, matching that.

export async function listPagesAdmin(): Promise<CmsPage[]> {
  const { data } = await staffApi.get<CmsPage[]>("/pages/admin");
  return data;
}

export async function createPage(input: CmsPageCreateInput): Promise<CmsPage> {
  const { data } = await staffApi.post<CmsPage>("/pages/admin", input);
  return data;
}

export async function updatePage(slug: string, input: CmsPageUpdateInput): Promise<CmsPage> {
  // A pentest pass found this unencoded: a slug containing "?" or "#"
  // (the backend used to accept either) turned this into a request
  // against a *different* page — encodeURIComponent keeps that byte
  // inside the path segment even for any pre-existing row saved before
  // the backend started rejecting that slug format.
  const { data } = await staffApi.patch<CmsPage>(`/pages/admin/${encodeURIComponent(slug)}`, input);
  return data;
}

// --- Contact Us submissions (F19) ---
// Same access level as banners/pages above — day-to-day content upkeep,
// not a financial action, so `require_any_staff` rather than Owner-only.

export async function listContactMessagesAdmin(limit = 100, offset = 0): Promise<ContactMessage[]> {
  const { data } = await staffApi.get<ContactMessage[]>("/contact/admin", { params: { limit, offset } });
  return data;
}

// A real COUNT from the backend, not "fetch the (now-capped) list and
// filter it client-side" — see cms/service.py::count_unread_contact_messages
// for why that stopped being safe to assume once the list itself got a cap.
export async function getContactUnreadCount(): Promise<number> {
  const { data } = await staffApi.get<{ unread_count: number }>("/contact/admin/unread-count");
  return data.unread_count;
}

export async function setContactMessageRead(messageId: string, isRead: boolean): Promise<ContactMessage> {
  const { data } = await staffApi.patch<ContactMessage>(`/contact/admin/${messageId}`, { is_read: isRead });
  return data;
}

export async function deleteContactMessage(messageId: string): Promise<void> {
  await staffApi.delete(`/contact/admin/${messageId}`);
}
