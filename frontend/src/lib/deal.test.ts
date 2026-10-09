import { describe, expect, it } from "vitest";
import { endOfMonthIso, lastMomentOf } from "./deal";
import { formatDayMonth } from "./format";

describe("endOfMonthIso", () => {
  it("is midnight at the start of next month, India time", () => {
    // 1 Nov 00:00 IST is 31 Oct 18:30 UTC.
    expect(endOfMonthIso(new Date("2026-10-09T12:00:00Z"))).toBe("2026-10-31T18:30:00.000Z");
  });

  it("rolls over with the Indian calendar, not the UTC one", () => {
    // 31 Oct 19:00 UTC is already 1 Nov in India, so the deal that matters ends with November.
    expect(endOfMonthIso(new Date("2026-10-31T19:00:00Z"))).toBe("2026-11-30T18:30:00.000Z");
  });

  it("carries across the new year", () => {
    expect(endOfMonthIso(new Date("2026-12-20T00:00:00Z"))).toBe("2026-12-31T18:30:00.000Z");
  });

  it("names the last day of the month when formatted", () => {
    expect(formatDayMonth(lastMomentOf(endOfMonthIso(new Date("2026-10-09T12:00:00Z"))))).toBe("31 Oct");
  });
});
