/** Review moderation queue — Module 6.2 (WP15). Submission itself is
 * customer-facing (no admin equivalent needed here). */
import { staffApi } from "@/lib/api";
import type { ApiComponents } from "@/lib/api";

export type Review = ApiComponents["schemas"]["ReviewOut"];
export type ReviewStatus = ApiComponents["schemas"]["ReviewStatus"];

export async function listReviews(status?: ReviewStatus): Promise<Review[]> {
  const { data } = await staffApi.get<Review[]>("/reviews/admin", { params: { status } });
  return data;
}

export async function moderateReview(reviewId: string, approve: boolean): Promise<Review> {
  const { data } = await staffApi.patch<Review>(`/reviews/admin/${reviewId}/moderate`, { approve });
  return data;
}
