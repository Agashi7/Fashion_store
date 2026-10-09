import type { TFunction } from "@/lib/i18n/translate";

/** A real entry point, not a decorative form: the phone number is handed to
 * /login, which starts the OTP flow already prefilled. Once signed in,
 * WhatsApp updates are the marketing-consent toggle on the account page (F5).
 * There is no public endpoint that would let an anonymous visitor opt in
 * directly, so this routes through the flow that genuinely exists. The
 * browser's own validation (10 digits) is the error state. */
export function Signup({ t }: { t: TFunction }) {
  return (
    <section className="home-reveal pt-24 sm:pt-32" aria-labelledby="home-signup">
      <div className="grid items-center gap-8 rounded-2xl bg-surface p-6 sm:p-10 lg:grid-cols-2 lg:gap-16 lg:p-14">
        <div>
          <h2 id="home-signup" className="font-display text-3xl font-semibold tracking-[-0.03em] text-ink text-balance sm:text-4xl">
            {t("home.signup_title")}
          </h2>
          <p className="mt-3 max-w-[40ch] text-ink-soft">{t("home.signup_body")}</p>
        </div>
        <form action="/login" className="flex flex-col gap-2">
          <label htmlFor="home-whatsapp" className="text-[15px] font-medium text-ink">
            {t("home.signup_placeholder")}
          </label>
          <div className="flex flex-col gap-3 sm:flex-row">
            <input
              id="home-whatsapp"
              type="tel"
              name="phone"
              inputMode="tel"
              autoComplete="tel"
              required
              pattern="[0-9]{10}"
              placeholder={t("home.signup_field_hint")}
              className="h-13 min-w-0 flex-1 rounded-xl border border-ink-soft bg-bg px-4 text-base text-ink placeholder:text-ink-soft focus:border-accent focus:outline-none"
            />
            <button
              type="submit"
              className="inline-flex h-13 items-center justify-center whitespace-nowrap rounded-xl bg-accent px-7 text-base font-semibold text-accent-ink transition-[transform,background-color] hover:bg-accent/90 active:scale-[0.97]"
            >
              {t("home.signup_join")}
            </button>
          </div>
        </form>
      </div>
    </section>
  );
}
