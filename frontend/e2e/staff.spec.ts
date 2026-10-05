import { expect, test } from "./fixtures";
import { ADMIN_PASSWORD, STAFF_IDENTIFIER, adminLogin, guestCheckoutUntilQuote } from "./support";

// The non-owner (Staff) experience: a to-do style dashboard, and a clear
// explanation — not raw 403 errors — on owner-only sections.
test.describe("staff account", () => {
  test.skip(!ADMIN_PASSWORD, "set E2E_ADMIN_PASSWORD to run the admin specs");

  test.beforeEach(async ({ page }) => {
    // The e2e seed gives the staff account the owner's password.
    await adminLogin(page, STAFF_IDENTIFIER);
  });

  test("dashboard shows the workload, never revenue", async ({ page }) => {
    await page.goto("/admin");
    await expect(page.getByRole("heading", { name: /^Welcome/ })).toBeVisible();
    await expect(page.getByRole("link", { name: /Orders to pack/ })).toBeVisible();
    await expect(page.getByRole("link", { name: /Returns to review/ })).toBeVisible();
    await expect(page.getByRole("link", { name: /Reviews to moderate/ })).toBeVisible();
    await expect(page.getByRole("link", { name: /Unread messages/ })).toBeVisible();
    await expect(page.getByText(/Revenue/)).toHaveCount(0);
  });

  for (const [path, section] of [
    ["/admin/settings", "Settings"],
    ["/admin/reporting", "Reports"],
    ["/admin/staff", "Team"],
    ["/admin/audit-log", "Audit log"],
  ] as const) {
    test(`${section} explains it is owner-only`, async ({ page }) => {
      await page.goto(path);
      await expect(page.getByRole("heading", { name: `${section} is for the store owner` })).toBeVisible();
      await expect(page.getByText("Insufficient role")).toHaveCount(0);
      await page.getByRole("link", { name: "Back to dashboard" }).click();
      await expect(page).toHaveURL(/\/admin$/);
    });
  }

  test("the sidebar offers no owner-only sections", async ({ page }) => {
    await page.goto("/admin");
    const nav = page.getByRole("navigation");
    await expect(nav.getByRole("link", { name: "Orders" })).toBeVisible();
    for (const hidden of ["Settings", "Reports", "Team", "Audit log", "Marketing", "Compliance"]) {
      await expect(nav.getByRole("link", { name: hidden })).toHaveCount(0);
    }
  });
});

test.describe("admin topbar search follows the page", () => {
  test.skip(!ADMIN_PASSWORD, "set E2E_ADMIN_PASSWORD to run the admin specs");

  test("orders, customers and products each search themselves", async ({ page }) => {
    await adminLogin(page);

    await page.goto("/admin/orders");
    const search = page.getByRole("searchbox");
    await expect(search).toHaveAttribute("placeholder", /orders/i);
    await search.fill("e2e");
    await search.press("Enter");
    await expect(page).toHaveURL(/\/admin\/orders\?q=e2e/);
    // The page's own filter box picked the text up.
    await expect(page.getByPlaceholder(/search/i).last()).toHaveValue("e2e");

    await page.goto("/admin/customers");
    await expect(search).toHaveAttribute("placeholder", /customers/i);
    await search.fill("zzz-nobody");
    await search.press("Enter");
    await expect(page).toHaveURL(/\/admin\/customers\?q=zzz-nobody/);
    await expect(page.getByPlaceholder(/search/i).last()).toHaveValue("zzz-nobody");

    await page.goto("/admin/catalog");
    await expect(search).toHaveAttribute("placeholder", /products/i);
    await search.fill("saree");
    await search.press("Enter");
    await expect(page).toHaveURL(/\/admin\/catalog\?q=saree/);
    await expect(page.getByPlaceholder("Search by name…")).toHaveValue("saree");
  });
});

test.describe("guest and cash-on-delivery orders read naturally", () => {
  test.skip(!ADMIN_PASSWORD, "set E2E_ADMIN_PASSWORD to run the admin specs");

  test("guests show as Guest and COD payment as due on delivery", async ({ page }) => {
    // Every e2e checkout is a nameless guest paying cash on delivery.
    await guestCheckoutUntilQuote(page);
    await page.getByLabel(/Cash on Delivery/).check();
    await page.getByRole("button", { name: "Place Order" }).click();
    await expect(page.getByRole("heading", { name: "Order placed" })).toBeVisible();

    await adminLogin(page);
    await page.goto("/admin/orders");
    const firstRow = page.locator("tbody tr").first();
    await expect(firstRow.getByText(/^Guest/)).toBeVisible();
    await expect(firstRow.getByText("Due on delivery")).toBeVisible();
  });

  test("the customers list does not repeat 'Guest' in both the name and status columns", async ({ page }) => {
    await adminLogin(page);
    await page.goto("/admin/customers");
    await page.waitForLoadState("networkidle");
    const guestRow = page.locator("tbody tr").filter({ hasText: "Guest" }).first();
    await expect(guestRow).toBeVisible();
    await expect(guestRow.getByText("Guest", { exact: true })).toHaveCount(1); // the status only
    await expect(guestRow.getByText("No name given")).toBeVisible();
  });
});
