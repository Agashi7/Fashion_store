import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { expect, test } from "./fixtures";
import { ADMIN_IDENTIFIER, ADMIN_PASSWORD, STAFF_IDENTIFIER, adminLogin, guestCheckoutUntilQuote } from "./support";

// WCAG 2.1 A/AA automated checks (axe-core) on every main screen. Automated
// rules catch roughly a third of real accessibility problems, so a pass here
// is a floor, not a certificate — see the README for what is still manual.
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"];

async function scan(page: Page, label: string): Promise<string[]> {
  const results = await new AxeBuilder({ page }).withTags(TAGS).analyze();
  return results.violations.map((v) => {
    const nodes = v.nodes
      .slice(0, 4)
      .map((n) => `${n.target.join(" ")} :: ${(n.any[0]?.message ?? n.failureSummary ?? "").split("\n")[0].slice(0, 140)}`)
      .join("\n      ");
    return `[${label}] ${v.id} (${v.impact}): ${v.help} — ${v.nodes.length} node(s)\n      ${nodes}`;
  });
}

async function expectNoViolations(page: Page, label: string) {
  expect(await scan(page, label), `${label}: axe violations`).toEqual([]);
}

test.describe("storefront", () => {
  const pages: [string, string][] = [
    ["home", "/"],
    ["product list", "/products"],
    ["product detail", "/products/e2e-silk-saree"],
    ["search results", "/products?q=saree"],
    ["contact", "/contact"],
    ["login", "/login"],
    ["cart (empty)", "/cart"],
    ["not found", "/definitely-not-a-page"],
  ];
  for (const [label, path] of pages) {
    test(`${label} has no axe violations`, async ({ page }) => {
      await page.goto(path);
      await page.waitForLoadState("networkidle");
      await expectNoViolations(page, label);
    });
  }

  test("cart with an item and checkout have no axe violations", async ({ page }) => {
    await guestCheckoutUntilQuote(page);
    await page.waitForLoadState("networkidle");
    await expectNoViolations(page, "checkout");
    await page.goto("/cart");
    await expect(page.getByText("E2E Silk Saree")).toBeVisible();
    await expectNoViolations(page, "cart");
  });
});

test.describe("admin", () => {
  test.skip(!ADMIN_PASSWORD, "set E2E_ADMIN_PASSWORD to run the admin specs");

  const pages: [string, string][] = [
    ["dashboard", "/admin"],
    ["orders", "/admin/orders"],
    ["coupons", "/admin/coupons"],
    ["settings", "/admin/settings"],
    ["reports", "/admin/reporting"],
    ["order detail", "/admin/orders"],
    ["new product", "/admin/catalog/products/new"],
  ];

  test("login and the main screens have no axe violations", async ({ page }) => {
    await page.goto("/admin/login");
    await expectNoViolations(page, "admin login");
    await page.getByLabel("Phone or email").fill(ADMIN_IDENTIFIER);
    await page.getByLabel("Password").fill(ADMIN_PASSWORD!);
    await page.getByRole("button", { name: "Sign In" }).click();
    await expect(page).not.toHaveURL(/\/admin\/login/);
    const found: string[] = [];
    for (const [label, path] of pages) {
      await page.goto(path);
      await page.waitForLoadState("networkidle");
      if (label === "order detail") {
        // Open the first order, if any exist yet, instead of the list itself.
        const first = page.locator("tbody tr").first();
        if (await first.count()) {
          await first.click();
          await expect(page.getByText("Status history")).toBeVisible();
        }
      }
      found.push(...(await scan(page, `admin ${label}`)));
    }
    expect(found, "admin axe violations").toEqual([]);
  });

  test("the staff dashboard and the owner-only notice have no axe violations", async ({ page }) => {
    await adminLogin(page, STAFF_IDENTIFIER);
    const found: string[] = [];
    for (const [label, path] of [["staff dashboard", "/admin"], ["owner-only notice", "/admin/settings"]]) {
      await page.goto(path);
      await page.waitForLoadState("networkidle");
      found.push(...(await scan(page, label)));
    }
    expect(found, "staff axe violations").toEqual([]);
  });
});

test.describe("dark theme", () => {
  test.use({ colorScheme: "dark" });

  for (const [label, path] of [
    ["home", "/"],
    ["product list", "/products"],
    ["product detail", "/products/e2e-silk-saree"],
    ["login", "/login"],
  ] as const) {
    test(`${label} has no axe violations`, async ({ page }) => {
      await page.goto(path);
      await page.waitForLoadState("networkidle");
      await expectNoViolations(page, `dark ${label}`);
    });
  }
});

test.describe("keyboard", () => {
  test("the first Tab stop is a skip link that moves focus to the main content", async ({ page }) => {
    await page.goto("/products");
    await page.keyboard.press("Tab");
    const skip = page.getByRole("link", { name: "Skip to content" });
    await expect(skip).toBeFocused();
    await expect(skip).toBeVisible();
    await page.keyboard.press("Enter");
    await expect(page.locator("#main-content")).toBeFocused();
  });

  test("keyboard focus is visibly indicated on links", async ({ page }) => {
    await page.goto("/products");
    await page.keyboard.press("Tab");
    await page.keyboard.press("Tab"); // past the skip link, onto the brand link
    const outline = await page.evaluate(() => {
      const el = document.activeElement as HTMLElement;
      const style = getComputedStyle(el);
      return { width: style.outlineWidth, style: style.outlineStyle };
    });
    expect(outline.style).not.toBe("none");
    expect(parseFloat(outline.width)).toBeGreaterThan(0);
  });
});

test("the signed-in account area has no axe violations", async ({ page, context }) => {
  const unique = Date.now().toString().slice(-8);
  const registered = await context.request.post("/api/v1/customers/register", {
    headers: { "X-Auth-Mode": "cookie", "X-CSRF-Protection": "1" },
    data: { name: "A11y Customer", email: `a11y-${unique}@example.com`, phone: `+9192${unique}`, password: "Sup3r-secret-pass" },
  });
  expect(registered.status()).toBe(201);
  const found: string[] = [];
  for (const path of ["/account", "/account/orders", "/account/wallet", "/account/wishlist", "/account/addresses", "/account/data-request"]) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    found.push(...(await scan(page, `account ${path}`)));
  }
  expect(found, "account axe violations").toEqual([]);
});
