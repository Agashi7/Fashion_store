import { afterEach, describe, expect, it, vi } from "vitest";
import { getSiteUrl } from "./site";
import robots from "@/app/robots";

afterEach(() => vi.unstubAllEnvs());

describe("site url", () => {
  it("uses NEXT_PUBLIC_SITE_URL when valid", () => {
    vi.stubEnv("NEXT_PUBLIC_SITE_URL", "https://shop.example.com");
    expect(getSiteUrl().origin).toBe("https://shop.example.com");
  });

  it("falls back to localhost when unset or malformed rather than crashing the layout", () => {
    vi.stubEnv("NEXT_PUBLIC_SITE_URL", "not a url");
    expect(getSiteUrl().origin).toBe("http://localhost:3000");
    vi.stubEnv("NEXT_PUBLIC_SITE_URL", "");
    expect(getSiteUrl().origin).toBe("http://localhost:3000");
  });
});

describe("robots", () => {
  it("blocks private areas and advertises the sitemap", () => {
    vi.stubEnv("NEXT_PUBLIC_SITE_URL", "https://shop.example.com");
    const result = robots();
    const rule = Array.isArray(result.rules) ? result.rules[0] : result.rules;
    expect(rule.disallow).toEqual(expect.arrayContaining(["/admin", "/account", "/cart", "/checkout"]));
    expect(result.sitemap).toBe("https://shop.example.com/sitemap.xml");
  });
});
