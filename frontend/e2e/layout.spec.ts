import { expect, test } from "./fixtures";
import { ADMIN_PASSWORD, adminLogin, guestCheckoutUntilQuote } from "./support";

// Phone-width layout guards: a control wider than the screen makes the whole
// page scroll sideways (a checkout State <select> once did exactly that).
test.use({ viewport: { width: 360, height: 800 } }); // a common small Android width

async function expectNoSidewaysScroll(page: import("@playwright/test").Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "page scrolls sideways").toBeLessThanOrEqual(0);
}

test("storefront pages fit a phone", async ({ page }) => {
  for (const path of ["/", "/products", "/products/e2e-silk-saree", "/contact", "/login", "/cart"]) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    await expectNoSidewaysScroll(page);
  }
});

test("checkout fits a phone", async ({ page }) => {
  await guestCheckoutUntilQuote(page);
  await expectNoSidewaysScroll(page);
});

test("the product filters collapse behind a button on a phone", async ({ page }) => {
  await page.goto("/products");
  const toggle = page.getByRole("button", { name: /^Filters/ });
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await expect(page.getByRole("heading", { name: "Price" })).toBeHidden();
  // The products are right there, not a screen of filters down.
  const firstCard = page.getByRole("link", { name: /E2E Silk Saree/ }).first();
  expect((await firstCard.boundingBox())!.y).toBeLessThan(700);
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  await expect(page.getByRole("heading", { name: "Price" })).toBeVisible();
});

test("the filters stay open on a desktop screen", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto("/products");
  await expect(page.getByRole("button", { name: /^Filters/ })).toBeHidden();
  await expect(page.getByRole("heading", { name: "Price" })).toBeVisible();
});

test("admin pages fit a phone", async ({ page }) => {
  test.skip(!ADMIN_PASSWORD, "set E2E_ADMIN_PASSWORD to run the admin specs");
  await adminLogin(page);
  for (const path of ["/admin", "/admin/orders", "/admin/reporting", "/admin/catalog", "/admin/catalog/products/new"]) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    await expectNoSidewaysScroll(page);
  }
});

test("the phone header stays one row with a cart badge and in Tamil", async ({ page }) => {
  await page.goto("/products/e2e-silk-saree");
  await page.getByRole("button", { name: "Add to Cart" }).click();
  await expect(page.getByText("Added to cart.")).toBeVisible();
  for (const path of ["/cart", "/?lang=ta"]) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    const header = page.locator("header").first();
    const logo = (await header.getByRole("link", { name: "Kovilpatti Silks" }).boundingBox())!;
    const cart = (await header.locator('a[href="/cart"]').boundingBox())!;
    // Same row: the cart icon is vertically level with the logo.
    expect(Math.abs(logo.y + logo.height / 2 - (cart.y + cart.height / 2)), `header row on ${path}`).toBeLessThan(12);
  }
});

test("checkout shows the total once when no wallet money is used", async ({ page }) => {
  await guestCheckoutUntilQuote(page);
  const summary = page.getByRole("heading", { name: "Order Summary" }).locator("..");
  await expect(summary.getByText("Total", { exact: true })).toHaveCount(1);
});

test("admin orders: all five status tabs are visible on a phone without scrolling the row", async ({ page }) => {
  test.skip(!ADMIN_PASSWORD, "set E2E_ADMIN_PASSWORD to run the admin specs");
  await adminLogin(page);
  await page.goto("/admin/orders");
  await page.waitForLoadState("networkidle");
  const row = page.getByRole("button", { name: "All", exact: true }).locator("..");
  const overflow = await row.evaluate((el) => el.scrollWidth - el.clientWidth);
  expect(overflow, "the tab row must not need horizontal scrolling").toBeLessThanOrEqual(0);
  await expect(page.getByRole("button", { name: "Cancelled" })).toBeInViewport({ ratio: 1 });
});

test("admin settings: an unset value says so instead of a bare dash", async ({ page }) => {
  test.skip(!ADMIN_PASSWORD, "set E2E_ADMIN_PASSWORD to run the admin specs");
  await adminLogin(page);
  await page.goto("/admin/settings");
  await expect(page.getByText("Not set yet").first()).toBeVisible();
  await expect(page.locator("main").getByText(/^—$/)).toHaveCount(0);
});
