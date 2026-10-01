import { describe, expect, it } from "vitest";
import { buildHref, buildToggleHref } from "./plp-params";

describe("plp params", () => {
  it("keeps existing filters when adding another", () => {
    const current = new URLSearchParams("category_id=c1&fabric=silk");
    expect(buildHref(current, { size: "M" })).toBe("/products?category_id=c1&fabric=silk&size=M");
  });

  it("returns the bare listing when everything is cleared", () => {
    expect(buildHref(new URLSearchParams("size=M"), { size: undefined })).toBe("/products");
  });

  it("toggling a facet restarts pagination and toggles off when active", () => {
    const current = new URLSearchParams("offset=48&fabric=silk");
    expect(buildToggleHref(current, "size", "M", false)).toBe("/products?fabric=silk&size=M");
    expect(buildToggleHref(new URLSearchParams("size=M&offset=24"), "size", "M", true)).toBe("/products");
  });

  it("buildHref itself must not clear offset (pagination sets it)", () => {
    expect(buildHref(new URLSearchParams(), { offset: "24" })).toBe("/products?offset=24");
  });
});
