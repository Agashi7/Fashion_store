import { describe, expect, it } from "vitest";
import { assertProductionApiBaseUrl } from "./api-base-url";

describe("assertProductionApiBaseUrl", () => {
  it("accepts a plain HTTPS origin", () => {
    expect(() => assertProductionApiBaseUrl("https://api.example.com")).not.toThrow();
  });

  it.each([undefined, "", "http://api.example.com", "https://api.example.com/", "https://api.example.com/v1", "https://u:p@api.example.com", "https://api.example.com?x=1"])(
    "rejects %s",
    (value) => {
      expect(() => assertProductionApiBaseUrl(value)).toThrow();
    },
  );

  it("rejects loopback http unless the e2e opt-in is given, and never other http hosts", () => {
    expect(() => assertProductionApiBaseUrl("http://localhost:8000")).toThrow();
    expect(() => assertProductionApiBaseUrl("http://localhost:8000", true)).not.toThrow();
    expect(() => assertProductionApiBaseUrl("http://127.0.0.1:8000", true)).not.toThrow();
    expect(() => assertProductionApiBaseUrl("http://api.example.com", true)).toThrow();
  });
});
