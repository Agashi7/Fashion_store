import AxeBuilder from "@axe-core/playwright";
import { en } from "../src/lib/i18n/messages/en";
import { ta } from "../src/lib/i18n/messages/ta";
import { expect, test } from "./fixtures";

test.describe("Tamil storefront", () => {
  test("?lang=ta sets the cookie, drops the parameter and renders Tamil chrome", async ({ page, context }) => {
    await page.goto("/products?lang=ta");
    await expect(page).toHaveURL(/\/products$/); // parameter consumed
    expect((await context.cookies()).find((c) => c.name === "fs_lang")?.value).toBe("ta");
    await expect(page.locator("html")).toHaveAttribute("lang", "ta");
    await expect(page.getByPlaceholder("புடவைகள், குர்தாக்கள் தேடுங்கள்...")).toBeVisible();
    await expect(page.getByRole("heading", { name: "பொருட்கள்" })).toBeVisible();
    // Footer (Contact is always linked; policy pages only once written, F83).
    await expect(page.locator("footer").getByRole("link", { name: ta["footer.contact"] })).toBeVisible();
  });

  test("an unknown ?lang value is ignored", async ({ page, context }) => {
    await page.goto("/products?lang=fr");
    await expect(page.locator("html")).toHaveAttribute("lang", "en");
    expect((await context.cookies()).some((c) => c.name === "fs_lang")).toBe(false);
  });

  test("the switcher flips language in place, persists it, and flips back", async ({ page, context }) => {
    await page.goto("/");
    await expect(page.locator("html")).toHaveAttribute("lang", "en");
    await page.getByRole("button", { name: "தமிழ்" }).click();
    await expect(page.locator("html")).toHaveAttribute("lang", "ta");
    await expect(page.getByRole("heading", { name: "புதிய வரவுகள்" })).toBeVisible();
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("lang", "ta"); // persisted
    expect((await context.cookies()).find((c) => c.name === "fs_lang")?.value).toBe("ta");

    await page.getByRole("button", { name: "EN" }).click();
    await expect(page.locator("html")).toHaveAttribute("lang", "en");
    await expect(page.getByRole("heading", { name: "New Arrivals" })).toBeVisible();
  });

  test("listing and product content are Tamil where the backend has translations", async ({ page }) => {
    await page.goto("/products?lang=ta");
    await expect(page.getByRole("link", { name: /E2E பட்டுப் புடவை/ }).first()).toBeVisible();
    await page.goto("/products?lang=en");
    await expect(page.getByRole("link", { name: /E2E Silk Saree/ }).first()).toBeVisible();
  });

  // Catches a string that was never moved into the catalog: any English catalog
  // sentence still showing on a Tamil page is untranslated UI text.
  const LONG_ENGLISH = Object.entries(en)
    .filter(([key, value]) => value.length >= 14 && /[A-Za-z]{4}/.test(value) && value !== (ta as Record<string, string>)[key])
    .map(([key, value]) => ({ key, value: value.replace(/\{\w+\}[\s\S]*/, "").trim() }))
    .filter(({ value }) => value.length >= 10);

  async function expectNoEnglishLeak(page: import("@playwright/test").Page, label: string) {
    const text = await page.locator("body").innerText();
    const leaked = LONG_ENGLISH.filter(({ value }) => text.includes(value)).map(({ key }) => key);
    expect(leaked, `${label}: English UI strings on a Tamil page`).toEqual([]);
  }

  test("main storefront pages show no untranslated English UI strings", async ({ page }) => {
    await page.goto("/?lang=ta");
    for (const path of ["/", "/products", "/products/e2e-silk-saree", "/contact", "/login", "/cart"]) {
      await page.goto(path);
      await page.waitForLoadState("networkidle");
      await expectNoEnglishLeak(page, path);
    }
  });

  test("a guest completes a cash-on-delivery order entirely in Tamil", async ({ page }) => {
    await page.goto("/?lang=ta");
    await page.goto("/products/e2e-silk-saree");
    await expect(page.getByRole("heading", { level: 1, name: /E2E பட்டுப் புடவை/ })).toBeVisible();
    await page.getByRole("button", { name: ta["pdp.add_to_cart"] }).click();
    await expect(page.getByText(ta["pdp.added"])).toBeVisible();

    await page.goto("/cart");
    await expect(page.getByRole("heading", { name: ta["cart.title"] })).toBeVisible();
    await expectNoEnglishLeak(page, "cart with item");
    await page.getByRole("link", { name: ta["cart.checkout"] }).click();

    await expect(page.getByRole("heading", { name: ta["co.title"] })).toBeVisible();
    await page.getByLabel(ta["co.phone_number"]).fill(`+9198${Math.floor(10000000 + Math.random() * 89999999)}`);
    await page.getByPlaceholder(ta["co.line1"]).fill("12 சோதனைத் தெரு");
    await page.getByPlaceholder(ta["co.city"]).fill("கோவில்பட்டி");
    await page.getByLabel(ta["co.state"]).selectOption("Tamil Nadu");
    await page.getByPlaceholder(ta["co.pincode"]).fill("628501");
    await page.getByRole("button", { name: ta["co.check_delivery"] }).click();
    await page.getByLabel(new RegExp(ta["co.cod"])).check();
    await expectNoEnglishLeak(page, "checkout with quote");
    await page.getByRole("button", { name: ta["co.place_order"] }).click();
    await expect(page.getByRole("heading", { name: ta["co.order_placed"] })).toBeVisible();
  });

  test("Tamil pages have no axe violations", async ({ page }) => {
    await page.goto("/?lang=ta");
    const found: string[] = [];
    for (const path of ["/", "/products", "/products/e2e-silk-saree", "/contact", "/login"]) {
      await page.goto(path);
      await page.waitForLoadState("networkidle");
      const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
      found.push(...results.violations.map((v) => `[${path}] ${v.id}: ${v.nodes[0]?.target.join(" ")}`));
    }
    expect(found).toEqual([]);
  });

  test("the Tamil font is actually loaded for Tamil text", async ({ page }) => {
    await page.goto("/products?lang=ta");
    await page.waitForLoadState("networkidle");
    const loaded = await page.evaluate(async () => {
      await document.fonts.ready;
      return [...document.fonts].some((f) => f.family.includes("Noto Sans Tamil") && f.status === "loaded");
    });
    expect(loaded).toBe(true);
  });
});
