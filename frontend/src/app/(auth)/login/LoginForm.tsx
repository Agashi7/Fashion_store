"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { GoogleSignInButton } from "@/components/shop/GoogleSignInButton";
import { errorMessage } from "@/lib/api/error-message";
import {
  completeGoogleSignup,
  loginWithGoogle,
  requestOtp,
  verifyOtp,
} from "@/lib/auth/customer-auth";
import { getGuestCartToken } from "@/lib/cart/guest-token";
import { useCartStore } from "@/store/cart-store";
import { useCustomerStore } from "@/store/customer-store";

type Mode = "otp-phone" | "otp-verify" | "google-phone";

// Same env var GoogleSignInButton itself checks — read here too so the
// "or" divider never renders with nothing underneath it in an
// environment with no real Google OAuth client configured (see
// .env.local.example).
const GOOGLE_SIGN_IN_AVAILABLE = Boolean(process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID);

export function LoginForm() {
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
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [otpSent, setOtpSent] = useState(false);

  // Set only when Google hands back a verified email with no matching
  // account — `mode === "google-phone"` needs both the token to complete
  // signup with and the email to show the shopper what account they're
  // about to create.
  const [googleSignup, setGoogleSignup] = useState<{ signupToken: string; email: string } | null>(null);
  // The phone must be proven with a code before it is attached to the
  // Google account — see completeGoogleSignup.
  const [googleOtp, setGoogleOtp] = useState("");
  const [googleOtpSent, setGoogleOtpSent] = useState(false);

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

  async function handleGoogleCredential(idToken: string) {
    setIsSubmitting(true);
    setError(null);
    try {
      const result = await loginWithGoogle(idToken, getGuestCartToken());
      if (result.status === "logged_in") {
        await afterLogin();
      } else {
        // Genuinely new shopper — Google never hands back a phone number,
        // and every account here needs one (WhatsApp order updates), so
        // one more step before the account actually exists.
        setGoogleSignup({ signupToken: result.signupToken, email: result.email });
        setMode("google-phone");
      }
    } catch (err) {
      setError(errorMessage(err, "Could not sign in with Google — please try again."));
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleSendGoogleOtp() {
    setIsSubmitting(true);
    setError(null);
    try {
      await requestOtp(phone);
      setGoogleOtpSent(true);
    } catch (err) {
      setError(errorMessage(err, "Could not send the code — check the number and try again."));
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleCompleteGoogleSignup() {
    if (!googleSignup) return;
    setIsSubmitting(true);
    setError(null);
    try {
      await completeGoogleSignup(googleSignup.signupToken, phone, googleOtp, getGuestCartToken());
      await afterLogin();
    } catch (err) {
      setError(errorMessage(err, "Could not finish creating your account — check the number and try again."));
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="flex w-full max-w-sm flex-col gap-6">
      <div>
        <h1 className="font-serif text-3xl font-semibold text-ink">
          {mode === "google-phone" ? "One more step" : "Welcome back"}
        </h1>
        <p className="mt-1.5 text-sm text-ink-soft">
          {mode === "otp-phone" && "Sign in or create an account with your phone number."}
          {mode === "otp-verify" && "Enter the code we sent you."}
          {mode === "google-phone" && "Add a phone number so we can reach you about orders."}
        </p>
      </div>

      {mode === "otp-phone" && (
        <div className="flex flex-col gap-3">
          <label className="flex flex-col gap-1.5 text-sm text-ink">
            Phone number
            <input
              type="tel"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="+91XXXXXXXXXX"
              className="rounded-md border border-line bg-surface px-3 py-2.5 focus:border-accent focus:outline-none"
            />
          </label>
          <button
            type="button"
            onClick={handleRequestOtp}
            disabled={isSubmitting || phone.trim().length < 10}
            className="rounded-md bg-ink py-2.5 text-sm font-semibold text-bg disabled:opacity-50"
          >
            {isSubmitting ? "Sending…" : "Continue"}
          </button>

          {GOOGLE_SIGN_IN_AVAILABLE && (
            <>
              <div className="flex items-center gap-3 py-1 text-xs text-ink-soft">
                <span className="h-px flex-1 bg-line" />
                or
                <span className="h-px flex-1 bg-line" />
              </div>
              <GoogleSignInButton onCredential={handleGoogleCredential} />
            </>
          )}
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
              className="rounded-md border border-line bg-surface px-3 py-2.5 tracking-widest focus:border-accent focus:outline-none"
            />
          </label>
          <button
            type="button"
            onClick={handleVerifyOtp}
            disabled={isSubmitting || otp.length < 4}
            className="rounded-md bg-ink py-2.5 text-sm font-semibold text-bg disabled:opacity-50"
          >
            {isSubmitting ? "Verifying…" : "Verify & Sign In"}
          </button>
          <button type="button" onClick={() => setMode("otp-phone")} className="text-xs text-ink-soft underline">
            Use a different number
          </button>
        </div>
      )}

      {mode === "google-phone" && googleSignup && (
        <div className="flex flex-col gap-3">
          <p className="rounded-md bg-bg px-3 py-2 text-xs text-ink-soft">
            Signing up as <span className="font-medium text-ink">{googleSignup.email}</span>
          </p>
          <label className="flex flex-col gap-1.5 text-sm text-ink">
            Phone number
            <input
              type="tel"
              value={phone}
              onChange={(e) => {
                setPhone(e.target.value);
                setGoogleOtpSent(false);
                setGoogleOtp("");
              }}
              placeholder="+91XXXXXXXXXX"
              className="rounded-md border border-line bg-surface px-3 py-2.5 focus:border-accent focus:outline-none"
            />
          </label>
          {!googleOtpSent ? (
            <button
              type="button"
              onClick={handleSendGoogleOtp}
              disabled={isSubmitting || phone.trim().length < 10}
              className="rounded-md bg-ink py-2.5 text-sm font-semibold text-bg disabled:opacity-50"
            >
              {isSubmitting ? "Sending…" : "Send Code"}
            </button>
          ) : (
            <>
              <label className="flex flex-col gap-1.5 text-sm text-ink">
                Code sent to your WhatsApp
                <input
                  inputMode="numeric"
                  value={googleOtp}
                  onChange={(e) => setGoogleOtp(e.target.value)}
                  className="rounded-md border border-line bg-surface px-3 py-2.5 focus:border-accent focus:outline-none"
                />
              </label>
              <button
                type="button"
                onClick={handleCompleteGoogleSignup}
                disabled={isSubmitting || googleOtp.trim().length < 4}
                className="rounded-md bg-ink py-2.5 text-sm font-semibold text-bg disabled:opacity-50"
              >
                {isSubmitting ? "Creating account…" : "Create Account"}
              </button>
            </>
          )}
          <button
            type="button"
            onClick={() => {
              setGoogleSignup(null);
              setGoogleOtp("");
              setGoogleOtpSent(false);
              setMode("otp-phone");
            }}
            className="text-xs text-ink-soft underline"
          >
            Cancel
          </button>
        </div>
      )}

      {error && <p className="text-sm text-danger">{error}</p>}
    </div>
  );
}
