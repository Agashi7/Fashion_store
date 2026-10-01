import { describe, expect, it } from "vitest";
import { errorMessage } from "./error-message";

describe("errorMessage", () => {
  it("returns the backend's string detail", () => {
    expect(errorMessage({ response: { data: { detail: "Invalid OTP" } } })).toBe("Invalid OTP");
  });

  it("falls back for a validation-array detail rather than rendering an object", () => {
    expect(errorMessage({ response: { data: { detail: [{ msg: "bad" }] } } }, "fallback")).toBe("fallback");
  });

  it("falls back for network errors and non-errors", () => {
    expect(errorMessage(new Error("boom"), "fallback")).toBe("fallback");
    expect(errorMessage(null, "fallback")).toBe("fallback");
    expect(errorMessage(undefined)).toMatch(/something went wrong/i);
  });
});
