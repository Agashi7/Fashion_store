/** Broadcast messaging — Module 12.3 (WP20). Owner-only: a broadcast
 * reaches every opted-in customer's WhatsApp at once and can't be
 * recalled once sending has begun — only a still-scheduled broadcast
 * can be cancelled. */
import { staffApi } from "@/lib/api";
import type { ApiComponents } from "@/lib/api";

export type Broadcast = ApiComponents["schemas"]["BroadcastOut"];
export type BroadcastCreateInput = ApiComponents["schemas"]["BroadcastCreateIn"];
export type BroadcastTargetSegment = ApiComponents["schemas"]["BroadcastTargetSegment"];
export type BroadcastStatus = ApiComponents["schemas"]["BroadcastStatus"];

// The only marketing-category WhatsApp template registered in
// whatsapp/templates.py (TEMPLATE_REGISTRY) as of this build —
// message_template is validated server-side against that registry, so
// this isn't a freeform text field; it's a fixed choice from the one
// real option, not a placeholder list.
export const MARKETING_TEMPLATES: { value: string; label: string }[] = [
  { value: "festival_sale_announcement", label: "Festival sale announcement" },
];

export async function listBroadcasts(): Promise<Broadcast[]> {
  const { data } = await staffApi.get<Broadcast[]>("/marketing/broadcasts");
  return data;
}

export async function createBroadcast(input: BroadcastCreateInput): Promise<Broadcast> {
  const { data } = await staffApi.post<Broadcast>("/marketing/broadcasts", input);
  return data;
}

export async function sendBroadcast(broadcastId: string): Promise<Broadcast> {
  const { data } = await staffApi.post<Broadcast>(`/marketing/broadcasts/${broadcastId}/send`);
  return data;
}

export async function cancelBroadcast(broadcastId: string): Promise<Broadcast> {
  const { data } = await staffApi.post<Broadcast>(`/marketing/broadcasts/${broadcastId}/cancel`);
  return data;
}
