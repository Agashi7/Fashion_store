import { expect, test } from "./fixtures";
import { ADMIN_IDENTIFIER, ADMIN_PASSWORD } from "./support";

// F78: sessions are httpOnly cookies; no token is ever readable by page script.
test.describe("cookie sessions", () => {
  test.skip(!ADMIN_PASSWORD, "set E2E_ADMIN_PASSWORD to run the session specs");

  async function signIn(page: import("@playwright/test").Page) {
    await page.goto("/admin/login");
    await page.getByLabel("Phone or email").fill(ADMIN_IDENTIFIER);
    await page.getByLabel("Password").fill(ADMIN_PASSWORD!);
    await page.getByRole("button", { name: "Sign In" }).click();
    await expect(page).not.toHaveURL(/\/admin\/login/);
    // Let the landing page finish its own API calls, so none of them can race
    // a cookie the spec is about to remove.
    await page.waitForLoadState("networkidle");
  }

  test("login stores httpOnly cookies and nothing token-like is reachable from script", async ({ page, context }) => {
    await signIn(page);

    const cookies = await context.cookies();
    const access = cookies.find((c) => c.name === "fs_staff_at");
    const refresh = cookies.find((c) => c.name === "fs_staff_rt");
    const indicator = cookies.find((c) => c.name === "fs_staff_auth");
    expect(access?.httpOnly).toBe(true);
    expect(access?.sameSite).toBe("Lax");
    expect(refresh?.httpOnly).toBe(true);
    expect(refresh?.path).toBe("/api/v1/staff/auth");
    expect(indicator?.httpOnly).toBe(false);

    const exposed = await page.evaluate(() => ({
      cookie: document.cookie,
      local: JSON.stringify({ ...window.localStorage }),
      session: JSON.stringify({ ...window.sessionStorage }),
    }));
    const tokenValue = access!.value;
    for (const place of Object.values(exposed)) expect(place).not.toContain(tokenValue);
    expect(exposed.cookie).not.toContain("fs_staff_at");
    expect(exposed.cookie).not.toContain("fs_staff_rt");
  });

  test("an expired access cookie is refreshed silently and the page keeps working", async ({ page, context }) => {
    await signIn(page);
    await context.clearCookies({ name: "fs_staff_at" }); // what expiry looks like to the browser
    const refreshed = page.waitForResponse((r) => r.url().endsWith("/api/v1/staff/auth/refresh") && r.status() === 200);
    await page.goto("/admin/orders");
    await refreshed;
    await expect(page.getByRole("table").or(page.getByText("No orders match these filters."))).toBeVisible();
    expect((await context.cookies()).some((c) => c.name === "fs_staff_at")).toBe(true);
  });

  test("a dead session sends the visitor back to login", async ({ page, context }) => {
    await signIn(page);
    await context.clearCookies({ name: "fs_staff_at" });
    await context.clearCookies({ name: "fs_staff_rt" });
    await page.goto("/admin/orders");
    await expect(page).toHaveURL(/\/admin\/login/);
  });

  test("logout revokes the session: replaying the old access cookie no longer works", async ({ page, context, request }) => {
    await signIn(page);
    const oldAccess = (await context.cookies()).find((c) => c.name === "fs_staff_at")!.value;

    await page.getByRole("button", { name: /log ?out|sign ?out/i }).first().click();
    await expect(page).toHaveURL(/\/admin\/login/);
    const names = (await context.cookies()).map((c) => c.name);
    expect(names).not.toContain("fs_staff_at");
    expect(names).not.toContain("fs_staff_auth");

    const replay = await request.get("/api/v1/staff/me", { headers: { Authorization: `Bearer ${oldAccess}` } });
    expect(replay.status()).toBe(401);
  });

  test("a cross-site style write (no CSRF header) is refused even with a valid session cookie", async ({ page, context }) => {
    await signIn(page);
    const status = await page.evaluate(async () => {
      const res = await fetch("/api/v1/staff/auth/refresh", { method: "POST", credentials: "include" });
      return res.status;
    });
    expect(status).toBe(403);
    expect((await context.cookies()).some((c) => c.name === "fs_staff_at")).toBe(true); // unaffected
  });

  test("a customer session (cookie mode) opens /account, survives a reload, and logging out ends it", async ({ page, context }) => {
    const unique = Date.now().toString().slice(-8);
    // The browser context's own request object shares its cookie jar with the page.
    const registered = await context.request.post("/api/v1/customers/register", {
      headers: { "X-Auth-Mode": "cookie", "X-CSRF-Protection": "1" },
      data: { name: "Cookie Customer", email: `cookie-${unique}@example.com`, phone: `+9197${unique}`, password: "Sup3r-secret-pass" },
    });
    expect(registered.status()).toBe(201);
    expect((await registered.json()).access_token).toBe("");

    await page.goto("/account/orders");
    await expect(page).toHaveURL(/\/account\/orders/);
    await page.reload();
    await expect(page).toHaveURL(/\/account\/orders/);
    await expect(page.getByRole("button", { name: "Log Out" })).toBeVisible();

    await page.getByRole("button", { name: "Log Out" }).click();
    await expect(page).toHaveURL(/localhost:3000\/?$/);
    expect((await context.cookies()).some((c) => c.name === "fs_customer_at")).toBe(false);
    await page.goto("/account/orders");
    await expect(page).toHaveURL(/\/login/);
  });

  test("account pages arrive server-rendered, and an expired access cookie is refreshed through the bridge", async ({ page, context }) => {
    const unique = Date.now().toString().slice(-8);
    const registered = await context.request.post("/api/v1/customers/register", {
      headers: { "X-Auth-Mode": "cookie", "X-CSRF-Protection": "1" },
      data: { name: "SSR Customer", email: `ssr-${unique}@example.com`, phone: `+9196${unique}`, password: "Sup3r-secret-pass" },
    });
    expect(registered.status()).toBe(201);

    // The raw HTML (no JavaScript run) already contains the data, not a "Loading…" shell.
    const html = await (await context.request.get("/account/orders")).text();
    expect(html).toContain("Your orders");
    expect(html).toContain("No orders yet.");
    expect(html).not.toContain("Loading…");
    const wallet = await (await context.request.get("/account/wallet")).text();
    expect(wallet).toContain("Balance");
    expect(await (await context.request.get("/account")).text()).toContain("SSR Customer");

    // Access cookie gone, refresh cookie still good: the server sends the browser through the
    // bridge, the browser refreshes, and the visitor lands back on the page they asked for.
    await context.clearCookies({ name: "fs_customer_at" });
    await page.goto("/account/orders");
    await expect(page).toHaveURL(/\/account\/orders$/);
    await expect(page.getByText("No orders yet.")).toBeVisible();
    expect((await context.cookies()).some((c) => c.name === "fs_customer_at")).toBe(true);
  });

  test("with the whole session gone the bridge ends at sign-in, remembering where the visitor was going", async ({ page, context }) => {
    const unique = Date.now().toString().slice(-8);
    await context.request.post("/api/v1/customers/register", {
      headers: { "X-Auth-Mode": "cookie", "X-CSRF-Protection": "1" },
      data: { name: "Gone Customer", email: `gone-${unique}@example.com`, phone: `+9195${unique}`, password: "Sup3r-secret-pass" },
    });
    await context.clearCookies({ name: "fs_customer_at" });
    await context.clearCookies({ name: "fs_customer_rt" }); // indicator remains: the proxy lets the request through
    await page.goto("/account/wallet");
    await expect(page).toHaveURL(/\/login\?next=%2Faccount%2Fwallet/);
  });

  test("the bridge refuses an off-site return address", async ({ page, context }) => {
    const unique = Date.now().toString().slice(-8);
    await context.request.post("/api/v1/customers/register", {
      headers: { "X-Auth-Mode": "cookie", "X-CSRF-Protection": "1" },
      data: { name: "Open Redirect", email: `or-${unique}@example.com`, phone: `+9194${unique}`, password: "Sup3r-secret-pass" },
    });
    await page.goto("/session/refresh?aud=customer&next=https%3A%2F%2Fevil.example%2Fsteal");
    await expect(page).toHaveURL(/localhost:3000\/account$/);
  });

  test("the admin shell, dashboard and orders queue arrive server-rendered", async ({ page, context }) => {
    await signIn(page);
    const dashboard = await (await context.request.get("/admin")).text();
    expect(dashboard).toContain("Revenue (7 days)"); // the owner's numbers, in the HTML
    expect(dashboard).not.toContain("Loading…");
    expect(dashboard).toContain("Orders"); // role-gated sidebar rendered with the profile
    const orders = await (await context.request.get("/admin/orders")).text();
    expect(orders).not.toContain("Loading…");
  });
});
