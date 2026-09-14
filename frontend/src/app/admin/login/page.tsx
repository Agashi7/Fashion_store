"use client";

import { Suspense, useState } from "react";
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

  async function handleSubmit() {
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
    <div className="flex min-h-screen items-center justify-center bg-bg px-4">
      <div className="flex w-full max-w-sm flex-col gap-4 rounded-lg border border-line bg-surface p-6">
        <div>
          <h1 className="text-lg font-semibold text-ink">Staff sign in</h1>
          <p className="text-sm text-ink-soft">Kovilpatti Silks — admin</p>
        </div>
        <label className="flex flex-col gap-1.5 text-sm text-ink">
          Phone or email
          <input
            value={identifier}
            onChange={(e) => setIdentifier(e.target.value)}
            className="rounded-md border border-line bg-bg px-3 py-2 focus:border-accent focus:outline-none"
          />
        </label>
        <label className="flex flex-col gap-1.5 text-sm text-ink">
          Password
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="rounded-md border border-line bg-bg px-3 py-2 focus:border-accent focus:outline-none"
          />
        </label>
        <button
          type="button"
          onClick={handleSubmit}
          disabled={isSubmitting || !identifier || !password}
          className="rounded-md bg-accent py-2.5 text-sm font-semibold text-accent-ink disabled:opacity-50"
        >
          {isSubmitting ? "Signing in…" : "Sign In"}
        </button>
        {error && <p className="text-sm text-danger">{error}</p>}
      </div>
    </div>
  );
}
