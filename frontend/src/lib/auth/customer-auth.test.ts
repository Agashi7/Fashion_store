import { beforeEach, describe, expect, it, vi } from "vitest";

const post = vi.fn();
vi.mock("@/lib/api", () => ({ customerApi: { post: (...args: unknown[]) => post(...args) } }));

import { completeGoogleSignup, loginWithGoogle, logoutCustomer, verifyOtp } from "./customer-auth";
import * as tokens from "./tokens";

beforeEach(() => {
  post.mockReset();
  vi.restoreAllMocks();
});

describe("verifyOtp", () => {
  it("forwards the guest cart token, announces the session change and keeps tokens out of storage", async () => {
    const changed = vi.spyOn(tokens, "notifySessionChanged");
    post.mockResolvedValue({ data: { access_token: "", refresh_token: "", token_type: "bearer" } });
    await verifyOtp("+919876543210", "123456", "guest-1");
    expect(post).toHaveBeenCalledWith("/customers/otp/verify", {
      phone: "+919876543210",
      otp: "123456",
      guest_session_token: "guest-1",
    });
    expect(changed).toHaveBeenCalledOnce();
    expect(window.localStorage.length).toBe(0);
  });

  it("announces nothing when verification fails", async () => {
    const changed = vi.spyOn(tokens, "notifySessionChanged");
    post.mockRejectedValue(new Error("401"));
    await expect(verifyOtp("+919876543210", "000000")).rejects.toThrow();
    expect(changed).not.toHaveBeenCalled();
  });
});

describe("Google sign-in", () => {
  it("returns signup_required without a session for a brand-new account", async () => {
    const changed = vi.spyOn(tokens, "notifySessionChanged");
    post.mockResolvedValue({ data: { signup_token: "S", email: "a@b.c", name: null } });
    const result = await loginWithGoogle("id-token");
    expect(result).toEqual({ status: "signup_required", signupToken: "S", email: "a@b.c", name: null });
    expect(changed).not.toHaveBeenCalled();
  });

  it("logs an existing account straight in (cookie mode answers with blank body tokens)", async () => {
    const changed = vi.spyOn(tokens, "notifySessionChanged");
    post.mockResolvedValue({ data: { access_token: "", refresh_token: "", token_type: "bearer" } });
    expect(await loginWithGoogle("id-token")).toEqual({ status: "logged_in" });
    expect(changed).toHaveBeenCalledOnce();
  });

  it("completing signup sends the proven OTP with the phone", async () => {
    post.mockResolvedValue({ data: { access_token: "", refresh_token: "", token_type: "bearer" } });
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
  it("asks the server to revoke the session (it reads the cookies itself) and ends it locally", async () => {
    const ended = vi.spyOn(tokens, "endSession");
    post.mockResolvedValue({});
    await logoutCustomer();
    expect(post).toHaveBeenCalledWith("/customers/logout");
    expect(ended).toHaveBeenCalledWith("customer");
  });

  it("ends the session locally even when the server call fails", async () => {
    const ended = vi.spyOn(tokens, "endSession");
    post.mockRejectedValue(new Error("network"));
    await logoutCustomer();
    expect(ended).toHaveBeenCalledWith("customer");
  });
});
