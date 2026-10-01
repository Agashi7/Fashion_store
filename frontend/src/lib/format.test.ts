import { describe, expect, it } from "vitest";
import { discountPercent, formatInr } from "./format";

describe("format", () => {
  it("formats rupees in Indian grouping", () => {
    expect(formatInr(1234567)).toContain("12,34,567");
    expect(formatInr(499.5)).toContain("499.5");
  });

  it("computes discounts only when the variant is below base price", () => {
    expect(discountPercent(1000, 750)).toBe(25);
    expect(discountPercent(1000, 1000)).toBe(0);
    expect(discountPercent(1000, 1200)).toBe(0);
    expect(discountPercent(0, 0)).toBe(0);
  });
});
