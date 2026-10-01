import { beforeEach, describe, expect, it, vi } from "vitest";

const listProducts = vi.fn();
const getPublicPage = vi.fn();
vi.mock("@/lib/api/catalog", () => ({ listProducts: (...a: unknown[]) => listProducts(...a) }));
vi.mock("@/lib/api/cms", () => ({ getPublicPage: (...a: unknown[]) => getPublicPage(...a) }));

import sitemap from "./sitemap";

beforeEach(() => {
  listProducts.mockReset();
  getPublicPage.mockReset();
  getPublicPage.mockResolvedValue(null);
});

describe("sitemap", () => {
  it("lists products across pages and only published CMS pages", async () => {
    listProducts
      .mockResolvedValueOnce({ items: Array.from({ length: 100 }, (_, i) => ({ slug: `p${i}` })), total: 101 })
      .mockResolvedValueOnce({ items: [{ slug: "last" }], total: 101 });
    getPublicPage.mockImplementation(async (slug: string) =>
      slug === "about-us" ? { slug, updated_at: "2026-01-01T00:00:00Z" } : null,
    );
    const urls = (await sitemap()).map((e) => e.url);
    expect(urls.filter((u) => u.includes("/products/"))).toHaveLength(101);
    expect(urls.some((u) => u.endsWith("/products/last"))).toBe(true);
    expect(urls.filter((u) => u.includes("/pages/"))).toHaveLength(1);
  });

  it("still serves the static entries when the API is down", async () => {
    listProducts.mockRejectedValue(new Error("down"));
    getPublicPage.mockRejectedValue(new Error("down"));
    const urls = (await sitemap()).map((e) => e.url);
    expect(urls.length).toBe(3);
    expect(urls.some((u) => u.includes("/products/"))).toBe(false);
  });
});
