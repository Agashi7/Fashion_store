import { expect, test } from "@playwright/test";

// Needs the fixtures from backend/scripts/e2e_seed.py (product "E2E Silk Saree").
const PRODUCT = "E2E Silk Saree";

test("home, listing and product page render with real titles", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveTitle(/Kovilpatti Silks/);

  await page.goto("/products");
  await expect(page).toHaveTitle(/Shop all .* \| Kovilpatti Silks/);
  await expect(page.getByRole("link", { name: new RegExp(PRODUCT) }).first()).toBeVisible();

  await page.goto("/products/e2e-silk-saree");
  await expect(page).toHaveTitle(`${PRODUCT} | Kovilpatti Silks`);
  await expect(page.locator('link[rel="canonical"]')).toHaveAttribute("href", /\/products\/e2e-silk-saree$/);
  await expect(page.getByRole("heading", { level: 1, name: PRODUCT })).toBeVisible();
});

test("private and search pages are noindex; unknown routes are a real 404", async ({ page }) => {
  await page.goto("/cart");
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute("content", /noindex/);

  await page.goto("/products?q=saree");
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute("content", /noindex/);

  const response = await page.goto("/definitely-not-a-page");
  expect(response?.status()).toBe(404);
  await expect(page.getByRole("heading", { name: /couldn.t find that page/i })).toBeVisible();

  const missingProduct = await page.goto("/products/does-not-exist");
  expect(missingProduct?.status()).toBe(404);
});

test("robots.txt and sitemap.xml are served", async ({ request }) => {
  const robots = await request.get("/robots.txt");
  expect(await robots.text()).toContain("Disallow: /admin");
  const sitemap = await request.get("/sitemap.xml");
  expect(await sitemap.text()).toContain("/products/e2e-silk-saree");
});

test("guest can add to cart and place a cash-on-delivery order", async ({ page }) => {
  await page.goto("/products/e2e-silk-saree");
  await page.getByRole("button", { name: "Add to Cart" }).click();

  await page.goto("/cart");
  await expect(page.getByText(PRODUCT)).toBeVisible();
  await page.getByRole("link", { name: "Proceed to Checkout" }).click();

  await expect(page).toHaveURL(/\/checkout/);
  await page.getByLabel("Phone number").fill("+919876543210");
  await page.getByPlaceholder("Address line 1").fill("12 Test Street");
  await page.getByPlaceholder("City").fill("Kovilpatti");
  await page.locator("select").first().selectOption("Tamil Nadu");
  await page.getByPlaceholder("Pincode").fill("628501");
  await page.getByRole("button", { name: "Check delivery & get total" }).click();

  await page.getByLabel(/Cash on Delivery/).check();
  await page.getByRole("button", { name: "Place Order" }).click();
  await expect(page.getByRole("heading", { name: "Order placed" })).toBeVisible();
});
