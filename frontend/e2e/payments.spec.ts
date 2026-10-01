import { expect, test } from "@playwright/test";
import {
  ADMIN_PASSWORD,
  WEBHOOK_SECRET,
  findOrder,
  guestCheckoutUntilQuote,
  sendRazorpayWebhook,
  stubRazorpayCheckout,
} from "./support";

// Needs: backend with RAZORPAY_API_BASE_URL pointing at scripts/fake_razorpay.py,
// RAZORPAY_WEBHOOK_SECRET == E2E_WEBHOOK_SECRET, and E2E_ADMIN_PASSWORD (see README).
test.describe("prepaid checkout (fake Razorpay)", () => {
  test.skip(!WEBHOOK_SECRET || !ADMIN_PASSWORD, "set E2E_WEBHOOK_SECRET and E2E_ADMIN_PASSWORD");

  async function placePrepaidOrder(page: import("@playwright/test").Page) {
    await stubRazorpayCheckout(page);
    await guestCheckoutUntilQuote(page);
    await page.getByLabel(/Pay Online/).check();
    await page.getByRole("button", { name: "Place Order" }).click();
    await expect(page.getByRole("heading", { name: "Order placed" })).toBeVisible();
    await page.waitForFunction(() => (window as unknown as { __rzp?: { opened: boolean } }).__rzp?.opened === true);
    const rzpOrderId = await page.evaluate(() => (window as unknown as { __rzp: { options: { order_id: string } } }).__rzp.options.order_id);
    const idPrefix = (await page.locator("span.font-mono").first().innerText()).trim();
    return { rzpOrderId, idPrefix };
  }

  test("widget opens with the backend's gateway order; a signed capture confirms the order", async ({ page, request }) => {
    const { rzpOrderId, idPrefix } = await placePrepaidOrder(page);
    expect(rzpOrderId).toMatch(/^order_fake/);

    const before = await findOrder(request, idPrefix);
    expect(before.status).toBe("placed"); // not confirmed by the browser's own say-so

    await page.evaluate(() => (window as unknown as { __rzp: { succeed: () => void } }).__rzp.succeed());
    await expect(page.getByText(/Payment received/)).toBeVisible();
    // The widget callback alone must NOT confirm the order — only the webhook does.
    expect((await findOrder(request, idPrefix)).status).toBe("placed");

    const res = await sendRazorpayWebhook(request, "payment.captured", {
      razorpayOrderId: rzpOrderId,
      paymentId: "pay_fake1",
      amountPaise: Math.round(before.total * 100),
    });
    expect(res.ok()).toBeTruthy();
    expect((await findOrder(request, idPrefix)).status).toBe("confirmed");
  });

  test("a capture for the wrong amount does not confirm the order", async ({ page, request }) => {
    const { rzpOrderId, idPrefix } = await placePrepaidOrder(page);
    const order = await findOrder(request, idPrefix);
    const res = await sendRazorpayWebhook(request, "payment.captured", {
      razorpayOrderId: rzpOrderId,
      paymentId: "pay_fake_short",
      amountPaise: Math.round(order.total * 100) - 100,
    });
    expect(res.ok()).toBeTruthy();
    expect((await findOrder(request, idPrefix)).status).toBe("placed");
  });

  test("a forged webhook signature is rejected", async ({ request }) => {
    const res = await request.post(`${process.env.E2E_API_URL ?? "http://localhost:8000"}/api/v1/payments/webhook`, {
      data: JSON.stringify({ event: "payment.captured", payload: {} }),
      headers: { "Content-Type": "application/json", "X-Razorpay-Signature": "0".repeat(64) },
    });
    expect(res.status()).toBe(400);
  });

  test("dismissing or failing the widget shows retry, and retry reopens it", async ({ page }) => {
    await placePrepaidOrder(page);

    await page.evaluate(() => (window as unknown as { __rzp: { dismiss: () => void } }).__rzp.dismiss());
    await expect(page.getByText(/Payment window closed/)).toBeVisible();

    await page.getByRole("button", { name: "Retry Payment" }).click();
    await page.waitForFunction(() => (window as unknown as { __rzp?: { opened: boolean } }).__rzp?.opened === true);
    await page.evaluate(() => (window as unknown as { __rzp: { fail: () => void } }).__rzp.fail());
    await expect(page.getByText(/Payment failed: Card declined/)).toBeVisible();
    await expect(page.getByRole("button", { name: "Retry Payment" })).toBeVisible();
  });
});
