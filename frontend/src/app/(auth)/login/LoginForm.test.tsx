import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.hoisted(() => {
  process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID = "test-client-id"; // read at import time by LoginForm
});

const push = vi.fn();
const auth = {
  requestOtp: vi.fn(),
  verifyOtp: vi.fn(),
  loginWithGoogle: vi.fn(),
  completeGoogleSignup: vi.fn(),
};
let googleCredential: ((token: string) => void) | null = null;

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push }),
  useSearchParams: () => new URLSearchParams("next=/account/orders"),
}));
vi.mock("@/lib/auth/customer-auth", () => ({
  requestOtp: (...a: unknown[]) => auth.requestOtp(...a),
  verifyOtp: (...a: unknown[]) => auth.verifyOtp(...a),
  loginWithGoogle: (...a: unknown[]) => auth.loginWithGoogle(...a),
  completeGoogleSignup: (...a: unknown[]) => auth.completeGoogleSignup(...a),
}));
vi.mock("@/lib/cart/guest-token", () => ({ getGuestCartToken: () => "guest-tok" }));
vi.mock("@/components/shop/GoogleSignInButton", () => ({
  GoogleSignInButton: ({ onCredential }: { onCredential: (t: string) => void }) => {
    googleCredential = onCredential;
    return null;
  },
}));
vi.mock("@/store/cart-store", () => ({
  useCartStore: (select: (s: { fetchCart: () => Promise<void> }) => unknown) => select({ fetchCart: async () => {} }),
}));
vi.mock("@/store/customer-store", () => ({
  useCustomerStore: (select: (s: { fetchMe: () => Promise<void> }) => unknown) => select({ fetchMe: async () => {} }),
}));

import { LoginForm } from "./LoginForm";

beforeEach(() => {
  push.mockReset();
  Object.values(auth).forEach((fn) => fn.mockReset());
  googleCredential = null;
});

describe("phone OTP login", () => {
  it("keeps Continue disabled until the number looks complete", async () => {
    render(<LoginForm />);
    const button = screen.getByRole("button", { name: "Continue" });
    expect(button).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Phone number"), "9876543210");
    expect(button).toBeEnabled();
  });

  it("requests an OTP, verifies it with the guest cart token and follows ?next", async () => {
    auth.requestOtp.mockResolvedValue(undefined);
    auth.verifyOtp.mockResolvedValue({});
    render(<LoginForm />);
    await userEvent.type(screen.getByLabelText("Phone number"), "9876543210");
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(auth.requestOtp).toHaveBeenCalledWith("9876543210");

    await userEvent.type(await screen.findByLabelText("One-time code"), "12ab3456");
    expect(screen.getByLabelText("One-time code")).toHaveValue("123456"); // non-digits stripped
    await userEvent.click(screen.getByRole("button", { name: "Verify & Sign In" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/account/orders"));
    expect(auth.verifyOtp).toHaveBeenCalledWith("9876543210", "123456", "guest-tok");
  });

  it("shows the backend's message and stays on the form when OTP request fails", async () => {
    auth.requestOtp.mockRejectedValue({ response: { data: { detail: "Too many OTP requests" } } });
    render(<LoginForm />);
    await userEvent.type(screen.getByLabelText("Phone number"), "9876543210");
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByText("Too many OTP requests")).toBeInTheDocument();
    expect(screen.getByLabelText("Phone number")).toBeInTheDocument();
    expect(push).not.toHaveBeenCalled();
  });
});

describe("Google signup requires a proven phone", () => {
  async function reachPhoneStep() {
    auth.loginWithGoogle.mockResolvedValue({ status: "signup_required", signupToken: "S", email: "new@x.in", name: null });
    render(<LoginForm />);
    expect(googleCredential).not.toBeNull();
    await act(async () => googleCredential!("google-id-token"));
    expect(await screen.findByText("new@x.in")).toBeInTheDocument();
  }

  it("does not offer Create Account until a code has been sent", async () => {
    await reachPhoneStep();
    expect(screen.queryByRole("button", { name: "Create Account" })).not.toBeInTheDocument();
    expect(auth.completeGoogleSignup).not.toHaveBeenCalled();
  });

  it("sends an OTP, then completes signup with phone + code + guest token", async () => {
    auth.requestOtp.mockResolvedValue(undefined);
    auth.completeGoogleSignup.mockResolvedValue(undefined);
    await reachPhoneStep();
    await userEvent.type(screen.getByLabelText("Phone number"), "9876543210");
    await userEvent.click(screen.getByRole("button", { name: "Send Code" }));
    expect(auth.requestOtp).toHaveBeenCalledWith("9876543210");

    await userEvent.type(await screen.findByLabelText("Code sent to your WhatsApp"), "654321");
    await userEvent.click(screen.getByRole("button", { name: "Create Account" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/account/orders"));
    expect(auth.completeGoogleSignup).toHaveBeenCalledWith("S", "9876543210", "654321", "guest-tok");
  });

  it("editing the phone invalidates the code step", async () => {
    auth.requestOtp.mockResolvedValue(undefined);
    await reachPhoneStep();
    await userEvent.type(screen.getByLabelText("Phone number"), "9876543210");
    await userEvent.click(screen.getByRole("button", { name: "Send Code" }));
    await screen.findByLabelText("Code sent to your WhatsApp");
    await userEvent.type(screen.getByLabelText("Phone number"), "1");
    expect(screen.queryByLabelText("Code sent to your WhatsApp")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Send Code" })).toBeInTheDocument();
  });
});
