import { createHmac } from "node:crypto";
import { expect, type APIRequestContext, type Page } from "@playwright/test";

export const API = process.env.E2E_API_URL ?? "http://localhost:8000";
export const ADMIN_IDENTIFIER = process.env.E2E_ADMIN_IDENTIFIER ?? "e2e-owner@example.com";
export const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD;
export const WEBHOOK_SECRET = process.env.E2E_WEBHOOK_SECRET;

/** Fills the guest checkout form up to (not including) the payment choice. */
/** A fresh number per run: order placement is rate-limited per phone, so a
 * fixed one would make re-runs against the same database flaky. */
export function randomPhone(): string {
  return `+9198${Math.floor(10000000 + Math.random() * 89999999)}`;
}

export async function guestCheckoutUntilQuote(page: Page, phone = randomPhone()) {
  await page.goto("/products/e2e-silk-saree");
  await page.getByRole("button", { name: "Add to Cart" }).click();
  await page.goto("/cart");
  await page.getByRole("link", { name: "Proceed to Checkout" }).click();
  await expect(page).toHaveURL(/\/checkout/);
  await page.getByLabel("Phone number").fill(phone);
  await page.getByPlaceholder("Address line 1").fill("12 Test Street");
  await page.getByPlaceholder("City").fill("Kovilpatti");
  await page.locator("select").first().selectOption("Tamil Nadu");
  await page.getByPlaceholder("Pincode").fill("628501");
  await page.getByRole("button", { name: "Check delivery & get total" }).click();
}

/** A staff access token, obtained the way the admin login page does. */
export async function adminToken(request: APIRequestContext): Promise<string> {
  const res = await request.post(`${API}/api/v1/staff/auth/login`, {
    data: { identifier: ADMIN_IDENTIFIER, password: ADMIN_PASSWORD },
  });
  expect(res.ok()).toBeTruthy();
  return (await res.json()).access_token;
}

export interface AdminOrder {
  id: string;
  status: string;
  total: number;
  payment_status?: string;
}

export async function findOrder(request: APIRequestContext, idPrefix: string): Promise<AdminOrder> {
  const token = await adminToken(request);
  const res = await request.get(`${API}/api/v1/orders/admin`, {
    headers: { Authorization: `Bearer ${token}` },
    params: { limit: 100 },
  });
  expect(res.ok()).toBeTruthy();
  const order = (await res.json()).find((o: AdminOrder) => o.id.startsWith(idPrefix));
  expect(order, `order ${idPrefix} not in the admin queue`).toBeTruthy();
  return order;
}

/** Plays Razorpay: a correctly signed webhook delivery to the backend. */
export async function sendRazorpayWebhook(
  request: APIRequestContext,
  event: "payment.captured" | "payment.failed",
  input: { razorpayOrderId: string; paymentId: string; amountPaise: number },
) {
  const body = JSON.stringify({
    event,
    payload: {
      payment: { entity: { id: input.paymentId, order_id: input.razorpayOrderId, amount: input.amountPaise, status: "captured" } },
    },
  });
  const signature = createHmac("sha256", WEBHOOK_SECRET!).update(body).digest("hex");
  return request.post(`${API}/api/v1/payments/webhook`, {
    data: body,
    headers: { "Content-Type": "application/json", "X-Razorpay-Signature": signature },
  });
}

/** Replaces Razorpay's hosted checkout.js with a controllable stand-in:
 * `window.__rzp.succeed()` / `.fail()` drive the same callbacks the real
 * widget would, and `window.__rzp.options` exposes what the app asked for. */
export async function stubRazorpayCheckout(page: Page) {
  await page.route("https://checkout.razorpay.com/v1/checkout.js", (route) =>
    route.fulfill({
      contentType: "application/javascript",
      body: `
        window.Razorpay = function (options) {
          var failed = null;
          window.__rzp = {
            options: options,
            opened: false,
            succeed: function () {
              options.handler({ razorpay_payment_id: "pay_fake1", razorpay_order_id: options.order_id, razorpay_signature: "sig" });
            },
            fail: function () {
              failed && failed({ error: { code: "BAD_REQUEST_ERROR", description: "Card declined (fake)", reason: "payment_failed" } });
            },
            dismiss: function () { options.modal && options.modal.ondismiss && options.modal.ondismiss(); },
          };
          this.on = function (event, handler) { if (event === "payment.failed") failed = handler; };
          this.open = function () { window.__rzp.opened = true; };
        };`,
    }),
  );
}

export const STAFF_IDENTIFIER = process.env.E2E_STAFF_IDENTIFIER ?? "e2e-staff@example.com";

/** Signs in through the admin login page (owner by default). */
export async function adminLogin(page: Page, identifier = ADMIN_IDENTIFIER, password = ADMIN_PASSWORD!) {
  await page.goto("/admin/login");
  await page.getByLabel("Phone or email").fill(identifier);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).not.toHaveURL(/\/admin\/login/);
}
