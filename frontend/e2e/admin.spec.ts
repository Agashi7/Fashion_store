import { expect, test } from "@playwright/test";

// Credentials of the Owner created by backend/scripts/e2e_seed.py.
const IDENTIFIER = process.env.E2E_ADMIN_IDENTIFIER ?? "e2e-owner@example.com";
const PASSWORD = process.env.E2E_ADMIN_PASSWORD;

test.describe("admin", () => {
  test.skip(!PASSWORD, "set E2E_ADMIN_PASSWORD to run the admin specs");

  test("wrong password is rejected, right password reaches the orders list", async ({ page }) => {
    await page.goto("/admin/login");
    await expect(page.locator('meta[name="robots"]')).toHaveAttribute("content", /noindex/);

    await page.getByLabel("Phone or email").fill(IDENTIFIER);
    await page.getByLabel("Password").fill("definitely-wrong");
    await page.getByRole("button", { name: "Sign In" }).click();
    await expect(page).toHaveURL(/\/admin\/login/);
    await expect(page.getByText(/could not sign in|invalid|incorrect/i)).toBeVisible();

    await page.getByLabel("Password").fill(PASSWORD!);
    await page.getByRole("button", { name: "Sign In" }).click();
    await expect(page).not.toHaveURL(/\/admin\/login/);

    await page.goto("/admin/orders");
    // A table when orders exist, the empty-state line when none do.
    await expect(page.getByRole("table").or(page.getByText("No orders match these filters."))).toBeVisible();
  });

  test("an anonymous visitor to /admin is sent to the admin login", async ({ page }) => {
    await page.goto("/admin/orders");
    await expect(page).toHaveURL(/\/admin\/login/);
  });
});
