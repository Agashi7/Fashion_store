import { expect, test } from "./fixtures";
import { ADMIN_PASSWORD, adminLogin, guestCheckoutUntilQuote } from "./support";

// Phone-width layout guards: a control wider than the screen makes the whole
// page scroll sideways (a checkout State <select> once did exactly that).
test.use({ viewport: { width: 390, height: 844 } });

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
