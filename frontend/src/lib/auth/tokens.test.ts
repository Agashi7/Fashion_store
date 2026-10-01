import { afterEach, describe, expect, it, vi } from "vitest";
import { checkAuthOnMount, endSession, hasIndicator, isAuthenticated, notifySessionChanged, purgeLegacyTokens, useIsAuthenticated } from "./tokens";
import { act, renderHook } from "@testing-library/react";

function setIndicator(name: string, on: boolean) {
  document.cookie = `${name}=${on ? "1" : ""}; Path=/${on ? "" : "; Max-Age=0"}`;
}

afterEach(() => {
  setIndicator("fs_customer_auth", false);
  setIndicator("fs_staff_auth", false);
});

describe("session indicator", () => {
  it("is per audience", () => {
    setIndicator("fs_customer_auth", true);
    expect(isAuthenticated("customer")).toBe(true);
    expect(isAuthenticated("staff")).toBe(false);
  });

  it("parses a cookie header and ignores look-alikes", () => {
    expect(hasIndicator("a=b; fs_staff_auth=1; c=d", "staff")).toBe(true);
    expect(hasIndicator("xfs_staff_auth=1", "staff")).toBe(false);
    expect(hasIndicator("fs_staff_auth=0", "staff")).toBe(false);
    expect(hasIndicator(undefined, "staff")).toBe(false);
  });

  it("endSession clears only that audience and notifies subscribers", () => {
    setIndicator("fs_customer_auth", true);
    setIndicator("fs_staff_auth", true);
    const { result } = renderHook(() => useIsAuthenticated("customer"));
    expect(result.current).toBe(true);
    act(() => endSession("customer"));
    expect(result.current).toBe(false);
    expect(isAuthenticated("staff")).toBe(true);
  });

  it("the hook follows notifySessionChanged after a login sets the cookie", () => {
    const { result } = renderHook(() => useIsAuthenticated("customer"));
    expect(result.current).toBe(false);
    act(() => {
      setIndicator("fs_customer_auth", true);
      notifySessionChanged();
    });
    expect(result.current).toBe(true);
  });

  it("checkAuthOnMount reads the cookie directly", () => {
    const onResult = vi.fn();
    checkAuthOnMount("customer", onResult);
    setIndicator("fs_customer_auth", true);
    checkAuthOnMount("customer", onResult);
    expect(onResult.mock.calls).toEqual([[false], [true]]);
  });

  it("never writes tokens to web storage", () => {
    setIndicator("fs_customer_auth", true);
    notifySessionChanged();
    expect(window.localStorage.length).toBe(0);
    expect(window.sessionStorage.length).toBe(0);
  });
});

describe("legacy token purge", () => {
  it("removes the pre-F78 localStorage tokens and nothing else", () => {
    window.localStorage.setItem("fs_customer_access_token", "a");
    window.localStorage.setItem("fs_customer_refresh_token", "b");
    window.localStorage.setItem("fs_staff_access_token", "c");
    window.localStorage.setItem("fs_staff_refresh_token", "d");
    window.localStorage.setItem("fs_theme", "dark");
    purgeLegacyTokens();
    expect(window.localStorage.length).toBe(1);
    expect(window.localStorage.getItem("fs_theme")).toBe("dark");
  });
});
