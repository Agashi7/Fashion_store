import { describe, expect, it } from "vitest";
import { monthBounds, recentMonths } from "./months";

describe("admin month filter", () => {
  it("bounds a month by its calendar days, with no timezone drift", () => {
    expect(monthBounds("2026-10")).toEqual({ dateFrom: "2026-10-01", dateTo: "2026-10-31" });
    expect(monthBounds("2026-02")).toEqual({ dateFrom: "2026-02-01", dateTo: "2026-02-28" });
    expect(monthBounds("2028-02")).toEqual({ dateFrom: "2028-02-01", dateTo: "2028-02-29" });
    expect(monthBounds("")).toEqual({ dateFrom: "", dateTo: "" });
  });

  it("lists the last twelve months, newest first, across a year boundary", () => {
    const list = recentMonths(new Date("2026-02-10T12:00:00Z"));
    expect(list).toHaveLength(12);
    expect(list[0]).toEqual({ value: "2026-02", label: "February 2026" });
    expect(list[2]).toEqual({ value: "2025-12", label: "December 2025" });
    expect(list[11]).toEqual({ value: "2025-03", label: "March 2025" });
  });

  it("uses the Indian calendar day for 'now'", () => {
    // 20:00 UTC on 31 Oct is already 1 Nov in India.
    expect(recentMonths(new Date("2026-10-31T20:00:00Z"))[0].value).toBe("2026-11");
  });
});
