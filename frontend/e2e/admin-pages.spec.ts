import { expect, test } from "./fixtures";
import { ADMIN_IDENTIFIER, ADMIN_PASSWORD } from "./support";

// Smoke + core-interaction coverage for the two large admin screens, so they
// can be restructured safely.
test.describe("admin coupons and settings", () => {
  test.skip(!ADMIN_PASSWORD, "set E2E_ADMIN_PASSWORD to run the admin specs");

  test.beforeEach(async ({ page }) => {
    await page.goto("/admin/login");
    await page.getByLabel("Phone or email").fill(ADMIN_IDENTIFIER);
    await page.getByLabel("Password").fill(ADMIN_PASSWORD!);
    await page.getByRole("button", { name: "Sign In" }).click();
    await expect(page).not.toHaveURL(/\/admin\/login/);
  });

  test("coupons: create one, see it listed, edit its limits and disable it", async ({ page }) => {
    const code = `E2E${Date.now().toString().slice(-7)}`;
    await page.goto("/admin/coupons");
    await expect(page.getByText("Active Coupons")).toBeVisible();

    await page.getByRole("button", { name: "+ Create New Coupon" }).click();
    await page.getByPlaceholder("Code (e.g. DIWALI200)").fill(code);
    await page.getByLabel("Discount amount (₹)").fill("50");
    await page.getByRole("button", { name: "Create coupon" }).click();

    const row = page.getByRole("row", { name: new RegExp(code) });
    await expect(row).toBeVisible();
    await expect(row.getByText("Active", { exact: true })).toBeVisible();

    await row.getByRole("button", { name: `Actions for ${code}` }).click();
    await page.getByRole("button", { name: "Edit" }).click();
    await page.getByLabel("Usage limit").fill("5");
    await page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(row.getByText("0/5")).toBeVisible();

    await row.getByRole("button", { name: `Actions for ${code}` }).click();
    await page.getByRole("switch", { name: `Toggle ${code} active` }).click();
    await expect(row.getByText("Disabled")).toBeVisible();

    // Search narrows the table.
    await page.getByPlaceholder("Search coupons…").fill("NO-SUCH-CODE");
    await expect(page.getByText("No coupons match this filter.")).toBeVisible();
  });

  test("settings: every card renders, a card can be edited and cancelled, a pin code can be added", async ({ page }) => {
    await page.goto("/admin/settings");
    await expect(page.getByText("Default GST rate").first()).toBeVisible();
    for (const title of ["Business info", "Serviceable pin codes"]) {
      await expect(page.getByRole("heading", { name: title })).toBeVisible();
    }

    // Edit → Cancel round-trips without saving.
    await page.getByRole("button", { name: "Edit" }).first().click();
    await expect(page.getByRole("button", { name: "Save" }).first()).toBeVisible();
    await page.getByRole("button", { name: "Cancel" }).first().click();
    await expect(page.getByRole("button", { name: "Edit" }).first()).toBeVisible();

    const pin = `6${Date.now().toString().slice(-5)}`;
    await page.getByRole("button", { name: "+ Add pin code" }).click();
    await page.getByPlaceholder("Pin code").fill(pin);
    await page.getByRole("button", { name: "Add pin code", exact: true }).last().click();
    await expect(page.getByText(pin)).toBeVisible();
  });
});
