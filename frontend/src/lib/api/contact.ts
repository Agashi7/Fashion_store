/**
 * Contact Us submission form (F19) — public, unauthenticated, so this
 * goes through `customerApi` the same way the OTP request does before
 * a shopper is signed in (see lib/auth/customer-auth.ts's requestOtp).
 */
import { customerApi } from "@/lib/api";
import type { ApiComponents } from "@/lib/api";

export type ContactMessageInput = ApiComponents["schemas"]["ContactMessageIn"];

export async function submitContactMessage(input: ContactMessageInput): Promise<void> {
  await customerApi.post("/contact", input);
}
