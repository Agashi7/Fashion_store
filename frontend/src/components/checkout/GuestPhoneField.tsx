"use client";

import { useT } from "@/lib/i18n/LangProvider";
import type { Checkout } from "./useCheckout";

/** Guest checkout: the phone number order updates go to. */
export function GuestPhoneField({ checkout }: { checkout: Checkout }) {
  const t = useT();
  const { guestPhone, setGuestPhone } = checkout;
  return (
    <div className="flex flex-col gap-1.5 rounded-lg border border-line bg-surface p-4">
      <label className="text-xs font-medium text-ink-soft" htmlFor="guest-phone">
        {t("co.phone_number")}
      </label>
      <input
        id="guest-phone"
        type="tel"
        value={guestPhone}
        onChange={(e) => setGuestPhone(e.target.value)}
        placeholder="+91XXXXXXXXXX"
        className="rounded-md border border-line bg-bg px-3 py-2 text-sm text-ink focus:border-accent focus:outline-none"
      />
      <span className="text-xs text-ink-soft">{t("co.guest_note")}</span>
    </div>
  );
}
