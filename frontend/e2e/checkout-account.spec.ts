import { expect, test } from "./fixtures";

// Signed-in checkout: the saved-address picker, auto-quote and placement.
test("a signed-in customer checks out with a saved address, quote fetched automatically", async ({ page, context }) => {
  const unique = Date.now().toString().slice(-8);
  const headers = { "X-Auth-Mode": "cookie", "X-CSRF-Protection": "1" };
  const registered = await context.request.post("/api/v1/customers/register", {
    headers,
    data: { name: "Saved Address", email: `saved-${unique}@example.com`, phone: `+9193${unique}`, password: "Sup3r-secret-pass" },
  });
  expect(registered.status()).toBe(201);
  const address = await context.request.post("/api/v1/customers/me/addresses", {
    headers: { ...headers, Origin: "http://localhost:3000" },
    data: { label: "Home", line1: "7 Saved Lane", city: "Kovilpatti", state: "Tamil Nadu", pincode: "628501", is_default: true },
  });
  expect(address.status()).toBe(201);

  await page.goto("/products/e2e-silk-saree");
  await page.getByRole("button", { name: "Add to Cart" }).click();
  await page.goto("/checkout");

  // The default address is pre-selected and the total appears without clicking anything.
  await expect(page.getByText("7 Saved Lane")).toBeVisible();
  await expect(page.getByText("Payable now").or(page.getByText("Total").last())).toBeVisible();
  await expect(page.getByRole("button", { name: "Place Order" })).toBeEnabled();

  await page.getByLabel(/Cash on Delivery/).check();
  await page.getByRole("button", { name: "Place Order" }).click();
  await expect(page.getByRole("heading", { name: "Order placed" })).toBeVisible();
});
