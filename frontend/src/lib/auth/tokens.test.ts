import { describe, expect, it, vi } from "vitest";
import { checkAuthOnMount, clearTokens, getAccessToken, getRefreshToken, isAuthenticated, setTokens } from "./tokens";

describe("token storage", () => {
  it("stores the two audiences under separate keys", () => {
    setTokens("customer", "c-access", "c-refresh");
    setTokens("staff", "s-access", "s-refresh");
    expect(getAccessToken("customer")).toBe("c-access");
    expect(getRefreshToken("customer")).toBe("c-refresh");
    expect(getAccessToken("staff")).toBe("s-access");
  });

  it("clearing one audience leaves the other signed in", () => {
    setTokens("customer", "a", "b");
    setTokens("staff", "c", "d");
    clearTokens("customer");
    expect(isAuthenticated("customer")).toBe(false);
    expect(getRefreshToken("customer")).toBeNull();
    expect(isAuthenticated("staff")).toBe(true);
  });

  it("checkAuthOnMount reads storage directly", () => {
    const onResult = vi.fn();
    checkAuthOnMount("customer", onResult);
    setTokens("customer", "a", "b");
    checkAuthOnMount("customer", onResult);
    expect(onResult.mock.calls).toEqual([[false], [true]]);
  });
});
