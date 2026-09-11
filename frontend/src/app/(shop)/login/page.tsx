"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import {
  loginWithEmail,
  registerWithEmail,
  requestOtp,
  verifyOtp,
} from "@/lib/auth/customer-auth";
import { errorMessage } from "@/lib/api/error-message";
import { getGuestCartToken } from "@/lib/cart/guest-token";
import { useCartStore } from "@/store/cart-store";
import { useCustomerStore } from "@/store/customer-store";

type Mode = "otp-phone" | "otp-verify" | "email-login" | "email-register";

// useSearchParams() opts a prerendered route into client-side rendering up
// to its nearest Suspense boundary — wrapping here keeps that scoped to
// just this form rather than the whole page.
export default function LoginPage() {
  return (
    <Suspense fallback={null}>
      <LoginForm />
    </Suspense>
  );
}

function LoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const next = searchParams.get("next") || "/account";
  const fetchMe = useCustomerStore((state) => state.fetchMe);
  const fetchCart = useCartStore((state) => state.fetchCart);

  const [mode, setMode] = useState<Mode>("otp-phone");
  // The home page's WhatsApp-updates form (F13) submits its number here
  // rather than to an opt-in endpoint of its own — there is no public
  // one — so the OTP flow picks up already filled in. Seeded once as
  // initial state, not synced: the shopper owns the field after that.
  const [phone, setPhone] = useState(() => searchParams.get("phone") ?? "");
  const [otp, setOtp] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [otpSent, setOtpSent] = useState(false);

  async function afterLogin() {
    await Promise.all([fetchMe(), fetchCart()]); // fetchCart picks up the just-merged guest cart
    router.push(next);
  }

  async function handleRequestOtp() {
    setIsSubmitting(true);
    setError(null);
    try {
      await requestOtp(phone);
      setOtpSent(true);
      setMode("otp-verify");
    } catch (err) {
      setError(errorMessage(err, "Could not send the OTP — check the number and try again."));
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleVerifyOtp() {
    setIsSubmitting(true);
    setError(null);
    try {
      await verifyOtp(phone, otp, getGuestCartToken());
      await afterLogin();
    } catch (err) {
      setError(errorMessage(err, "That code didn't work — check it and try again."));
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleEmailLogin() {
    setIsSubmitting(true);
    setError(null);
    try {
      await loginWithEmail(email, password, getGuestCartToken());
      await afterLogin();
    } catch (err) {
      setError(errorMessage(err, "Could not sign in — check your email and password."));
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleRegister() {
    setIsSubmitting(true);
    setError(null);
    try {
      await registerWithEmail({ name, email, phone, password });
      await afterLogin();
    } catch (err) {
      setError(errorMessage(err, "Could not create your account."));
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="mx-auto flex max-w-sm flex-col gap-5 py-10">
      <h1 className="text-xl font-semibold text-ink">
        {mode === "email-register" ? "Create an account" : "Sign in"}
      </h1>

      {mode === "otp-phone" && (
        <div className="flex flex-col gap-3">
          <label className="flex flex-col gap-1.5 text-sm text-ink">
            Phone number
            <input
              type="tel"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="+91XXXXXXXXXX"
              className="rounded-md border border-line bg-surface px-3 py-2 focus:border-accent focus:outline-none"
            />
          </label>
          <button
            type="button"
            onClick={handleRequestOtp}
            disabled={isSubmitting || phone.trim().length < 10}
            className="rounded-md bg-accent py-2.5 text-sm font-semibold text-accent-ink disabled:opacity-50"
          >
            {isSubmitting ? "Sending…" : "Send OTP"}
          </button>
        </div>
      )}

      {mode === "otp-verify" && (
        <div className="flex flex-col gap-3">
          <p className="text-sm text-ink-soft">
            {otpSent && `We sent a code to ${phone} on WhatsApp.`}
          </p>
          <label className="flex flex-col gap-1.5 text-sm text-ink">
            One-time code
            <input
              type="text"
              inputMode="numeric"
              value={otp}
              onChange={(e) => setOtp(e.target.value.replace(/\D/g, ""))}
              placeholder="123456"
              className="rounded-md border border-line bg-surface px-3 py-2 tracking-widest focus:border-accent focus:outline-none"
            />
          </label>
          <button
            type="button"
            onClick={handleVerifyOtp}
            disabled={isSubmitting || otp.length < 4}
            className="rounded-md bg-accent py-2.5 text-sm font-semibold text-accent-ink disabled:opacity-50"
          >
            {isSubmitting ? "Verifying…" : "Verify & Sign In"}
          </button>
          <button type="button" onClick={() => setMode("otp-phone")} className="text-xs text-ink-soft underline">
            Use a different number
          </button>
        </div>
      )}

      {mode === "email-login" && (
        <div className="flex flex-col gap-3">
          <label className="flex flex-col gap-1.5 text-sm text-ink">
            Email
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} className="rounded-md border border-line bg-surface px-3 py-2 focus:border-accent focus:outline-none" />
          </label>
          <label className="flex flex-col gap-1.5 text-sm text-ink">
            Password
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} className="rounded-md border border-line bg-surface px-3 py-2 focus:border-accent focus:outline-none" />
          </label>
          <button
            type="button"
            onClick={handleEmailLogin}
            disabled={isSubmitting || !email || !password}
            className="rounded-md bg-accent py-2.5 text-sm font-semibold text-accent-ink disabled:opacity-50"
          >
            {isSubmitting ? "Signing in…" : "Sign In"}
          </button>
        </div>
      )}

      {mode === "email-register" && (
        <div className="flex flex-col gap-3">
          <label className="flex flex-col gap-1.5 text-sm text-ink">
            Name
            <input value={name} onChange={(e) => setName(e.target.value)} className="rounded-md border border-line bg-surface px-3 py-2 focus:border-accent focus:outline-none" />
          </label>
          <label className="flex flex-col gap-1.5 text-sm text-ink">
            Phone
            <input type="tel" value={phone} onChange={(e) => setPhone(e.target.value)} className="rounded-md border border-line bg-surface px-3 py-2 focus:border-accent focus:outline-none" />
          </label>
          <label className="flex flex-col gap-1.5 text-sm text-ink">
            Email
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} className="rounded-md border border-line bg-surface px-3 py-2 focus:border-accent focus:outline-none" />
          </label>
          <label className="flex flex-col gap-1.5 text-sm text-ink">
            Password
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} className="rounded-md border border-line bg-surface px-3 py-2 focus:border-accent focus:outline-none" />
          </label>
          <button
            type="button"
            onClick={handleRegister}
            disabled={isSubmitting || !name || !phone || !email || password.length < 8}
            className="rounded-md bg-accent py-2.5 text-sm font-semibold text-accent-ink disabled:opacity-50"
          >
            {isSubmitting ? "Creating account…" : "Create Account"}
          </button>
        </div>
      )}

      {error && <p className="text-sm text-danger">{error}</p>}

      <div className="flex flex-col items-center gap-1 border-t border-line pt-4 text-xs text-ink-soft">
        {mode !== "otp-phone" && mode !== "otp-verify" ? (
          <button type="button" onClick={() => setMode("otp-phone")} className="underline">
            Sign in with phone (OTP) instead
          </button>
        ) : (
          <button type="button" onClick={() => setMode("email-login")} className="underline">
            Sign in with email instead
          </button>
        )}
        {mode !== "email-register" ? (
          <button type="button" onClick={() => setMode("email-register")} className="underline">
            New here? Create an account
          </button>
        ) : (
          <button type="button" onClick={() => setMode("email-login")} className="underline">
            Already have an account? Sign in
          </button>
        )}
      </div>
    </div>
  );
}
