import { describe, expect, it } from "vitest";
import { getPageTitle, getSearchTarget, isOwnerOnlyPath } from "./nav";

describe("admin nav", () => {
  it("knows which routes are owner-only, including nested ones", () => {
    for (const path of ["/admin/settings", "/admin/reporting", "/admin/staff", "/admin/audit-log", "/admin/marketing", "/admin/compliance"]) {
      expect(isOwnerOnlyPath(path)).toBe(true);
    }
    expect(isOwnerOnlyPath("/admin/staff/abc")).toBe(true);
    for (const path of ["/admin", "/admin/orders", "/admin/orders/1", "/admin/catalog", "/admin/returns", "/admin/coupons"]) {
      expect(isOwnerOnlyPath(path)).toBe(false);
    }
    // A prefix is not a path segment: /admin/staffing is not /admin/staff.
    expect(isOwnerOnlyPath("/admin/staffing")).toBe(false);
  });

  it("points the topbar search at what is on screen", () => {
    expect(getSearchTarget("/admin/customers").href).toBe("/admin/customers");
    expect(getSearchTarget("/admin/customers/42").placeholder).toMatch(/customers/i);
    expect(getSearchTarget("/admin/catalog").href).toBe("/admin/catalog");
    expect(getSearchTarget("/admin/catalog/products/new").placeholder).toMatch(/products/i);
    expect(getSearchTarget("/admin/catalog/categories").href).toBe("/admin/orders");
    expect(getSearchTarget("/admin").href).toBe("/admin/orders");
  });

  it("titles nested pages after their section", () => {
    expect(getPageTitle("/admin/orders/abc")).toBe("Orders");
    expect(getPageTitle("/admin/catalog/categories")).toBe("Categories");
  });
});
