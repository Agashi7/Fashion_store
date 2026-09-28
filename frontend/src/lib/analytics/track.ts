/**
 * F20 — best-effort analytics pings. Never throws, never blocks, never
 * shows the shopper anything: a failed or slow analytics call must not
 * be allowed to affect the real page (same principle as the WhatsApp
 * send task being fire-and-forget on the backend, notification_tasks.py).
 */
import { customerApi } from "@/lib/api";
import { getOrCreateVisitorId } from "@/lib/analytics/visitor-id";

// One visit per browser tab per session, not per page navigation — a
// "Shop Visitor" count means unique sessions, not raw page views, and
// this keeps a shopper browsing ten product pages from inflating it.
const SESSION_FLAG_KEY = "fs_visit_pinged";

export function pingVisit(): void {
  // A pentest pass found this had no guard at all around the
  // sessionStorage/localStorage access below (getOrCreateVisitorId's own
  // fix covers the localStorage side) — a browser blocking storage
  // (private mode, a locked-down corporate policy) threw here with
  // nothing catching it, reaching a page-level error boundary for
  // something that was only ever meant to be a best-effort ping.
  try {
    if (typeof window === "undefined") return;
    if (window.sessionStorage.getItem(SESSION_FLAG_KEY)) return;
    const visitorId = getOrCreateVisitorId();
    if (!visitorId) return;
    window.sessionStorage.setItem(SESSION_FLAG_KEY, "1");
    customerApi.post("/analytics/visit", { visitor_id: visitorId }).catch(() => {});
  } catch {
    // best-effort — see this file's own top comment
  }
}

/** Fired once, right after a real order confirms — the actual
 * conversion moment the admin dashboard's conversion-rate stat reads.
 * `orderId` is now required: the backend only counts a conversion tied
 * to a real order (analytics/service.py::record_order_placed's own
 * comment on why). */
export function pingOrderPlaced(orderId: string): void {
  try {
    if (typeof window === "undefined") return;
    const visitorId = getOrCreateVisitorId();
    if (!visitorId) return;
    customerApi.post("/analytics/order-placed", { visitor_id: visitorId, order_id: orderId }).catch(() => {});
  } catch {
    // best-effort — see this file's own top comment
  }
}
