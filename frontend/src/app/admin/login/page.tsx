"use client";

import Link from "next/link";
import { Suspense, useState, type FormEvent } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { loginStaff } from "@/lib/auth/staff-auth";
import { errorMessage } from "@/lib/api/error-message";

// A sibling of admin/(guarded)/, not nested under it — nesting this under
// the guarded layout would redirect straight back here on every load,
// same reasoning as (auth)/login vs (shop)/account (see F5/F18 notes).
// useSearchParams() needs a Suspense boundary, same as the customer
// login page.
export default function AdminLoginPage() {
  return (
    <Suspense fallback={null}>
      <AdminLoginForm />
    </Suspense>
  );
}

function AdminLoginForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const next = searchParams.get("next") || "/admin";

  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [showPassword, setShowPassword] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setIsSubmitting(true);
    setError(null);
    try {
      await loginStaff(identifier, password);
      router.push(next);
    } catch (err) {
      setError(errorMessage(err, "Could not sign in — check your phone/email and password."));
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <div className="flex min-h-dvh flex-col lg:flex-row">
      {/* Brand panel — the same dark, woven field the storefront uses where it
          has no photo, so the admin reads as part of the same house. */}
      <div className="weave relative flex flex-col justify-between bg-panel-dark px-6 py-8 text-white lg:w-[44%] lg:px-12 lg:py-12">
        <span className="font-serif text-2xl font-semibold">Kovilpatti Silks</span>
        <div className="mt-10 hidden flex-col gap-3 lg:flex">
          <p className="font-serif text-4xl font-semibold leading-tight">Run the shop,<br />one order at a time.</p>
          <p className="max-w-sm text-sm text-white/75">
            Orders, catalogue, returns and customers — everything the store needs, in one place.
          </p>
        </div>
        <Link href="/" className="mt-6 hidden text-sm text-white/75 underline-offset-4 hover:text-white hover:underline lg:inline">
          ← Back to the shop
        </Link>
      </div>

      <div className="flex flex-1 items-center justify-center bg-bg px-4 py-10 sm:px-10">
        <form onSubmit={handleSubmit} className="flex w-full max-w-sm flex-col gap-5">
          <div className="flex flex-col gap-1">
            <h1 className="font-serif text-3xl font-semibold text-ink">Staff sign in</h1>
            <p className="text-sm text-ink-soft">Use the phone number or email your owner set up for you.</p>
          </div>
          <label className="flex flex-col gap-1.5 text-sm font-medium text-ink">
            Phone or email
            <input
              value={identifier}
              onChange={(e) => setIdentifier(e.target.value)}
              autoComplete="username"
              className="rounded-md border border-line bg-surface px-3 py-2.5 font-normal focus:border-accent focus:outline-none"
            />
          </label>
          <label className="flex flex-col gap-1.5 text-sm font-medium text-ink">
            Password
            <span className="relative">
              <input
                type={showPassword ? "text" : "password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete="current-password"
                className="w-full rounded-md border border-line bg-surface py-2.5 pl-3 pr-16 font-normal focus:border-accent focus:outline-none"
              />
              <button
                type="button"
                onClick={() => setShowPassword((v) => !v)}
                aria-pressed={showPassword}
                className="absolute right-2 top-1/2 -translate-y-1/2 rounded px-2 py-1 text-xs font-medium text-ink-soft hover:text-ink"
              >
                {showPassword ? "Hide" : "Show"}
              </button>
            </span>
          </label>
          <button
            type="submit"
            disabled={isSubmitting || !identifier || !password}
            className="rounded-md bg-accent py-3 text-sm font-semibold text-accent-ink hover:opacity-90 disabled:opacity-50"
          >
            {isSubmitting ? "Signing in…" : "Sign In"}
          </button>
          {error && (
            <p role="alert" className="rounded-md bg-danger/10 px-3 py-2 text-sm text-danger">
              {error}
            </p>
          )}
          <Link href="/" className="text-center text-sm text-ink-soft underline-offset-4 hover:text-ink hover:underline lg:hidden">
            ← Back to the shop
          </Link>
        </form>
      </div>
    </div>
  );
}
