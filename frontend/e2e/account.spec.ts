import { expect, test } from "./fixtures";
import { ADMIN_PASSWORD, API, adminToken } from "./support";

// F83: what a signed-in customer sees about their own order, the phone-width
// account menu, and the storefront's handling of unwritten policy pages.

async function registerAndOrder(page: import("@playwright/test").Page, context: import("@playwright/test").BrowserContext) {
  const unique = Date.now().toString().slice(-8);
  const registered = await context.request.post("/api/v1/customers/register", {
    headers: { "X-Auth-Mode": "cookie", "X-CSRF-Protection": "1" },
    data: { name: "Account Customer", email: `acct-${unique}@example.com`, phone: `+9195${unique}`, password: "Sup3r-secret-pass" },
  });
  expect(registered.status()).toBe(201);
  await page.goto("/products/e2e-silk-saree");
  await page.getByRole("button", { name: "Add to Cart" }).click();
  await expect(page.getByText("Added to cart.")).toBeVisible();
  await page.goto("/checkout");
  await page.getByPlaceholder("Address line 1").fill("14 North Car Street");
  await page.getByPlaceholder("City").fill("Kovilpatti");
  await page.getByPlaceholder("Pincode").fill("628501");
  await page.getByRole("button", { name: "Check delivery & get total" }).click();
  await page.getByLabel(/Cash on Delivery/).check();
  await page.getByRole("button", { name: "Place Order" }).click();
  await expect(page.getByRole("heading", { name: "Order placed" })).toBeVisible();
}

test("the customer's order page shows the address, payment, GST split and tracking once assigned", async ({ page, context, request }) => {
  test.skip(!ADMIN_PASSWORD, "set E2E_ADMIN_PASSWORD to run (assigns the courier as staff)");
  await registerAndOrder(page, context);

  await page.goto("/account/orders");
  await page.locator('a[href^="/account/orders/"]').first().click();
  await expect(page).toHaveURL(/\/account\/orders\/.+/);
  const orderId = page.url().split("/").pop()!;

  await expect(page.getByText(/14 North Car Street, Kovilpatti, Tamil Nadu — 628501/)).toBeVisible();
  await expect(page.getByText("Cash on delivery", { exact: true })).toBeVisible();
  await expect(page.getByText("CGST")).toBeVisible();
  await expect(page.getByText("SGST")).toBeVisible();
  await expect(page.getByText(/Tracking details appear here/)).toBeVisible();
  // Readable dates: "2 Oct 2026, 9:15 am", never "2/10/2026, 9:15:11 am".
  await expect(page.getByText(/^Placed \d{1,2} [A-Z][a-z]{2} \d{4}, \d{1,2}:\d{2} [ap]m$/)).toBeVisible();
  await expect(page.locator("main")).not.toContainText(/\d{1,2}\/\d{1,2}\/\d{4}/);

  const token = await adminToken(request);
  const assigned = await request.patch(`${API}/api/v1/orders/admin/${orderId}/courier`, {
    headers: { Authorization: `Bearer ${token}` },
    data: { courier_partner: "DTDC", tracking_number: "D12345678" },
  });
  expect(assigned.ok()).toBeTruthy();
  await page.reload();
  await expect(page.getByText("DTDC")).toBeVisible();
  await expect(page.getByText("D12345678")).toBeVisible();

  // The address typed at checkout was saved as "Home", not "Checkout".
  await page.goto("/account/addresses");
  await expect(page.getByText("Home", { exact: true })).toBeVisible();
  await expect(page.getByText("Checkout", { exact: true })).toHaveCount(0);
});

test.describe("phone width", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("the account menu is one row and the page starts on the first screen", async ({ page, context }) => {
    await registerAndOrder(page, context);
    await page.goto("/account/wallet");
    const menu = page.getByRole("navigation").filter({ has: page.getByRole("link", { name: "Wallet" }) });
    const first = (await menu.getByRole("link", { name: "Orders" }).boundingBox())!;
    const second = (await menu.getByRole("link", { name: "Wallet" }).boundingBox())!;
    expect(Math.abs(first.y - second.y), "menu items side by side").toBeLessThan(4);
    const heading = (await page.getByRole("heading", { name: "Wallet" }).boundingBox())!;
    expect(heading.y, "page content within the first screen").toBeLessThan(600);
  });
});

test("footer links only to policy pages that exist", async ({ page, request }) => {
  const published: string[] = await (await request.get(`${API}/api/v1/pages`)).json();
  await page.goto("/");
  const footer = page.locator("footer");
  for (const slug of ["return-policy", "shipping-policy", "about-us", "privacy-policy", "terms-of-service"]) {
    await expect(footer.locator(`a[href="/pages/${slug}"]`)).toHaveCount(published.includes(slug) ? 1 : 0);
  }
});

test("an unknown address keeps the site header and search", async ({ page }) => {
  const response = await page.goto("/definitely-not-a-page");
  expect(response?.status()).toBe(404);
  await expect(page.getByRole("heading", { name: /couldn.t find that page/i })).toBeVisible();
  await expect(page.locator("header").getByRole("link", { name: "Kovilpatti Silks" })).toBeVisible();
  await expect(page.locator("header").getByRole("searchbox")).toBeVisible();
});
