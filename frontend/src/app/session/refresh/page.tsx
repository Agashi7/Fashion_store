"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect } from "react";
import { refreshSession } from "@/lib/api/create-client";
import { loginUrl, safeNextPath } from "@/lib/auth/redirects";
import { useT } from "@/lib/i18n/LangProvider";

// A server-rendered page that found the access cookie expired lands here.
// The refresh cookie is only sent to the API's auth endpoints, so the
// browser refreshes the session and sends the visitor straight back.
const LOOP_KEY = "fs_refresh_bridge_at";
const LOOP_WINDOW_MS = 10_000;

function Bridge() {
  const t = useT();
  const router = useRouter();
  const params = useSearchParams();
  const audience = params.get("aud") === "staff" ? "staff" : "customer";
  const next = safeNextPath(params.get("next"), audience);

  useEffect(() => {
    // A refresh that "succeeds" yet leaves the page unauthorised (a deactivated
    // account) would bounce between here and the page forever: a second visit
    // within seconds goes to sign-in instead.
    let recent = false;
    try {
      const last = Number(window.sessionStorage.getItem(LOOP_KEY) ?? "0");
      recent = Date.now() - last < LOOP_WINDOW_MS;
      window.sessionStorage.setItem(LOOP_KEY, String(Date.now()));
    } catch {
      // storage unavailable: skip the loop guard
    }
    if (recent) {
      router.replace(loginUrl(audience, next));
      return;
    }
    refreshSession(audience).then(
      () => router.replace(next),
      () => router.replace(loginUrl(audience, next)),
    );
  }, [audience, next, router]);

  return <p className="p-8 text-center text-sm text-ink-soft">{t("session.restoring")}</p>;
}

export default function SessionRefreshPage() {
  return (
    <Suspense fallback={null}>
      <Bridge />
    </Suspense>
  );
}
