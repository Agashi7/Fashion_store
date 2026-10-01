import { describe, expect, it } from "vitest";
import { loginUrl, refreshBridgeUrl, safeNextPath } from "./redirects";

describe("safeNextPath", () => {
  it("keeps same-origin paths inside the audience's own area, query included", () => {
    expect(safeNextPath("/account/orders?page=2", "customer")).toBe("/account/orders?page=2");
    expect(safeNextPath("/admin/orders/123", "staff")).toBe("/admin/orders/123");
    expect(safeNextPath("/account", "customer")).toBe("/account");
  });

  it.each([
    "https://evil.example/account",
    "//evil.example/account",
    "/\\evil.example",
    "/accountant",
    "/products",
    "javascript:alert(1)",
    "",
    null,
    undefined,
  ])("falls back for %s", (value) => {
    expect(safeNextPath(value as string | null | undefined, "customer")).toBe("/account");
  });

  it("does not let one audience be sent into the other's area", () => {
    expect(safeNextPath("/admin/orders", "customer")).toBe("/account");
    expect(safeNextPath("/account/orders", "staff")).toBe("/admin");
  });
});

describe("url builders", () => {
  it("encode the return path", () => {
    expect(loginUrl("customer", "/account/orders?x=1")).toBe("/login?next=%2Faccount%2Forders%3Fx%3D1");
    expect(loginUrl("staff", "/admin/orders")).toBe("/admin/login?next=%2Fadmin%2Forders");
    expect(refreshBridgeUrl("staff", "/admin/orders")).toBe("/session/refresh?aud=staff&next=%2Fadmin%2Forders");
  });
});
