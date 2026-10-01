import { describe, expect, it } from "vitest";
import { en } from "./messages/en";
import { ta } from "./messages/ta";
import { parseLang, resolveLang } from "./lang";
import { makeT, translate } from "./translate";

const placeholders = (text: string) => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();

describe("message catalogs", () => {
  const keys = Object.keys(en);

  it("Tamil defines exactly the English keys", () => {
    expect(Object.keys(ta).sort()).toEqual([...keys].sort());
  });

  it("no Tamil string is blank or still English-only", () => {
    for (const key of keys) {
      const value = (ta as Record<string, string>)[key];
      expect(value.trim(), key).not.toBe("");
    }
    // Strings that must actually be translated: anything with a Latin sentence in en should
    // contain Tamil script in ta (brand names / symbols are the only allowed exceptions).
    const allowedSame = new Set(["pdp.rating_summary", "contact.required"]);
    for (const key of keys) {
      const english = (en as Record<string, string>)[key];
      const tamil = (ta as Record<string, string>)[key];
      if (allowedSame.has(key)) continue;
      if (/[A-Za-z]{3}/.test(english)) expect(/[஀-௿]/.test(tamil), `${key} has no Tamil script`).toBe(true);
    }
  });

  it("both languages use the same {placeholders} for every key", () => {
    for (const key of keys) {
      expect(placeholders((ta as Record<string, string>)[key]), key).toEqual(placeholders((en as Record<string, string>)[key]));
    }
  });
});

describe("translate", () => {
  it("fills placeholders and leaves unknown ones visible", () => {
    expect(translate("en", "home.buy_now", { price: "₹500" })).toBe("Buy Now — ₹500");
    expect(translate("ta", "home.buy_now", { price: "₹500" })).toContain("₹500");
    expect(translate("en", "home.buy_now")).toBe("Buy Now — {price}");
  });

  it("makeT binds a language", () => {
    expect(makeT("ta")("nav.on_sale")).toBe(ta["nav.on_sale"]);
    expect(makeT("en")("nav.on_sale")).toBe("On Sale");
  });
});

describe("language resolution", () => {
  it("accepts only en/ta", () => {
    expect(parseLang("ta")).toBe("ta");
    expect(parseLang("fr")).toBeNull();
    expect(parseLang(undefined)).toBeNull();
  });

  it("a URL parameter beats the cookie, which beats the default", () => {
    expect(resolveLang("ta", "en")).toBe("ta");
    expect(resolveLang(null, "ta")).toBe("ta");
    expect(resolveLang("fr", "ta")).toBe("ta");
    expect(resolveLang(null, null)).toBe("en");
  });
});
