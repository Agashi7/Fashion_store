import { expect, test } from "@playwright/test";

test("customer login page: titled, noindex, and the OTP step gates on a plausible number", async ({ page }) => {
  await page.goto("/login");
  await expect(page).toHaveTitle(/Log in/);
  await expect(page.locator('meta[name="robots"]')).toHaveAttribute("content", /noindex/);

  const continueButton = page.getByRole("button", { name: "Continue" });
  await expect(continueButton).toBeDisabled();
  await page.getByLabel("Phone number").fill("9876543210");
  await expect(continueButton).toBeEnabled();
});

test("an account page redirects an anonymous visitor to login", async ({ page }) => {
  await page.goto("/account/orders");
  await expect(page).toHaveURL(/\/login\?next=%2Faccount%2Forders/);
});
