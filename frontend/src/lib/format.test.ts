import { describe, expect, it } from "vitest";
import {
  compactInr,
  compactNumber,
  discountPercent,
  formatDate,
  formatDateTime,
  formatDayMonth,
  formatInr,
  isPhoneLike,
  paymentTypeLabel,
} from "./format";

describe("format", () => {
  it("formats rupees in Indian grouping", () => {
    expect(formatInr(1234567)).toContain("12,34,567");
  });

  it("shows whole rupees cleanly and always two decimals for paise", () => {
    expect(formatInr(4999)).toBe("₹4,999");
    expect(formatInr(499.5)).toBe("₹499.50");
    expect(formatInr(18893.7)).toBe("₹18,893.70");
    expect(formatInr(0)).toBe("₹0");
    // Float noise from summing line items must not leak into the display.
    expect(formatInr(0.1 + 0.2)).toBe("₹0.30");
    expect(formatInr(1799.9999999)).toBe("₹1,800");
  });

  it("formats dates and times in India time regardless of the viewer's zone", () => {
    // 12:33 UTC is 6:03 pm in Kolkata; 20:00 UTC on the 30th is 1:30 am on the 1st.
    expect(formatDateTime("2026-10-01T12:33:00Z")).toBe("1 Oct 2026, 6:03 pm");
    expect(formatDate("2026-09-30T20:00:00Z")).toBe("1 Oct 2026");
    expect(formatDayMonth("2026-09-30T20:00:00Z")).toBe("1 Oct");
    expect(formatDayMonth("2026-09-26T06:00:00Z")).toBe("26 Sep");
    expect(formatDate("2026-09-26T06:00:00Z")).toBe("26 Sep 2026");
  });

  it("recognises a phone number standing in for a guest's name", () => {
    expect(isPhoneLike("+919812345222")).toBe(true);
    expect(isPhoneLike("+91 98123 45222")).toBe(true);
    expect(isPhoneLike("Meena")).toBe(false);
    expect(isPhoneLike("Room 42")).toBe(false);
  });

  it("humanizes payment types", () => {
    expect(paymentTypeLabel("cod")).toBe("Cash on delivery");
    expect(paymentTypeLabel("prepaid_full")).toBe("Paid online");
    expect(paymentTypeLabel("something_new")).toBe("Something new");
  });

  it("computes discounts only when the variant is below base price", () => {
    expect(discountPercent(1000, 750)).toBe(25);
    expect(discountPercent(1000, 1000)).toBe(0);
    expect(discountPercent(1000, 1200)).toBe(0);
    expect(discountPercent(0, 0)).toBe(0);
  });

  it("shortens chart-axis numbers the Indian way, never with a 'T' for thousand", () => {
    expect(compactNumber(0)).toBe("0");
    expect(compactNumber(850)).toBe("850");
    expect(compactNumber(1200)).toBe("1.2k");
    expect(compactNumber(15200)).toBe("15.2k");
    expect(compactNumber(150000)).toBe("1.5L");
    expect(compactNumber(25000000)).toBe("2.5Cr");
    expect(compactInr(7600)).toBe("₹7.6k");
    expect(compactInr(20000)).toBe("₹20k");
  });
});
