import { beforeEach, describe, expect, it, vi } from "vitest";

const post = vi.fn();
vi.mock("@/lib/api", () => ({ customerApi: { post: (...args: unknown[]) => post(...args) } }));

import { completeGoogleSignup, loginWithGoogle, logoutCustomer, verifyOtp } from "./customer-auth";
import { getAccessToken, getRefreshToken, setTokens } from "./tokens";

beforeEach(() => {
  post.mockReset();
});

describe("verifyOtp", () => {
  it("stores the returned tokens and forwards the guest cart token", async () => {
    post.mockResolvedValue({ data: { access_token: "A", refresh_token: "R" } });
    await verifyOtp("+919876543210", "123456", "guest-1");
    expect(post).toHaveBeenCalledWith("/customers/otp/verify", {
      phone: "+919876543210",
      otp: "123456",
      guest_session_token: "guest-1",
    });
    expect(getAccessToken("customer")).toBe("A");
    expect(getRefreshToken("customer")).toBe("R");
  });

  it("stores nothing when verification fails", async () => {
    post.mockRejectedValue(new Error("401"));
    await expect(verifyOtp("+919876543210", "000000")).rejects.toThrow();
    expect(getAccessToken("customer")).toBeNull();
  });
});

describe("Google sign-in", () => {
  it("returns signup_required without storing tokens for a brand-new account", async () => {
    post.mockResolvedValue({ data: { signup_token: "S", email: "a@b.c", name: null } });
    const result = await loginWithGoogle("id-token");
    expect(result).toEqual({ status: "signup_required", signupToken: "S", email: "a@b.c", name: null });
    expect(getAccessToken("customer")).toBeNull();
  });

  it("logs an existing account straight in", async () => {
    post.mockResolvedValue({ data: { access_token: "A", refresh_token: "R" } });
    expect(await loginWithGoogle("id-token")).toEqual({ status: "logged_in" });
    expect(getAccessToken("customer")).toBe("A");
  });

  it("completing signup sends the proven OTP with the phone", async () => {
    post.mockResolvedValue({ data: { access_token: "A", refresh_token: "R" } });
    await completeGoogleSignup("S", "+919876543210", "654321");
    expect(post).toHaveBeenCalledWith("/customers/oauth/google/complete", {
      signup_token: "S",
      phone: "+919876543210",
      otp: "654321",
      guest_session_token: null,
    });
  });
});

describe("logoutCustomer", () => {
  it("revokes the refresh token server-side and clears storage", async () => {
    setTokens("customer", "A", "R");
    post.mockResolvedValue({});
    await logoutCustomer();
    expect(post).toHaveBeenCalledWith("/customers/logout", { refresh_token: "R" });
    expect(getAccessToken("customer")).toBeNull();
  });

  it("clears storage even when the server call fails", async () => {
    setTokens("customer", "A", "R");
    post.mockRejectedValue(new Error("network"));
    await logoutCustomer();
    expect(getAccessToken("customer")).toBeNull();
    expect(getRefreshToken("customer")).toBeNull();
  });
});
