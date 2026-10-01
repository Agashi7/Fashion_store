"use client";

import { useRouter } from "next/navigation";
import { updateProfile } from "@/lib/api/account";
import { hasIndicator } from "@/lib/auth/indicator";
import { LANG_COOKIE, LANG_COOKIE_MAX_AGE, type Lang } from "@/lib/i18n/lang";
import { useLang, useT } from "@/lib/i18n/LangProvider";

/** EN | தமிழ். Sets the language cookie and re-renders the server components;
 * for a signed-in customer it also saves the choice as their preferred language
 * (best effort — the cookie already did the job). */
export function LanguageSwitcher() {
  const router = useRouter();
  const current = useLang();
  const t = useT();

  function choose(next: Lang) {
    if (next === current) return;
    document.cookie = `${LANG_COOKIE}=${next}; Path=/; Max-Age=${LANG_COOKIE_MAX_AGE}; SameSite=Lax`;
    if (hasIndicator(document.cookie, "customer")) {
      void updateProfile({ preferredLanguage: next }).catch(() => {});
    }
    router.refresh();
  }

  return (
    <div role="group" aria-label={t("lang.switcher_label")} className="flex items-center overflow-hidden rounded-md border border-line text-xs">
      <button
        type="button"
        lang="en"
        aria-pressed={current === "en"}
        onClick={() => choose("en")}
        className={`px-2 py-1 ${current === "en" ? "bg-accent text-accent-ink" : "text-ink-soft hover:text-ink"}`}
      >
        EN
      </button>
      <button
        type="button"
        lang="ta"
        aria-pressed={current === "ta"}
        onClick={() => choose("ta")}
        className={`px-2 py-1 ${current === "ta" ? "bg-accent text-accent-ink" : "text-ink-soft hover:text-ink"}`}
      >
        தமிழ்
      </button>
    </div>
  );
}
